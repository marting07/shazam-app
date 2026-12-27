import contextlib
import csv
import io
import random
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from evaluate_dataset import build_expected_from_loaded_db, main, parse_args
from fingerprint import FingerprintDB


class EvaluationCoverageTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.db = FingerprintDB()
        self.db.metadata = {
            0: {"title": "Present", "filename": "nested/present.wav"},
            1: {"title": "Missing file", "filename": "missing.wav"},
            2: {"title": "Missing metadata"},
        }
        (self.root / "nested").mkdir()
        (self.root / "nested/present.wav").touch()

    def select(self, **kwargs):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            selected = build_expected_from_loaded_db(
                self.db, str(self.root), 100, random.Random(42), **kwargs
            )
        return selected, output.getvalue()

    def test_unresolved_tracks_are_reported_separately(self):
        selected, output = self.select()
        self.assertEqual(list(selected), [0])
        self.assertIn("Database tracks: 3", output)
        self.assertIn("Resolved audio files: 1/3 (33.33%)", output)
        self.assertIn("Missing filename metadata: 1", output)
        self.assertIn("Missing audio files: 1", output)
        self.assertIn("Not selected by --max-tracks: 0", output)
        self.assertIn("Query tracks selected: 1", output)
        self.assertIn("WARNING", output)

    def test_coverage_csv_contains_every_track_and_exclusion_reason(self):
        path = self.root / "results/coverage.csv"
        self.select(coverage_csv=str(path))
        with path.open(newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 3)
        self.assertEqual([row["status"] for row in rows],
                         ["selected", "missing_file", "missing_filename"])
        self.assertEqual(rows[0]["filename"], "nested/present.wav")
        self.assertEqual(rows[2]["filename"], "")

    def test_strict_mode_fails_even_if_one_track_is_resolved(self):
        path = self.root / "coverage.csv"
        with contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError, "Strict coverage failed"):
                self.select(strict_coverage=True, coverage_csv=str(path))
        self.assertTrue(path.is_file())

    def test_intentional_sampling_is_allowed_in_strict_mode(self):
        self.db.metadata = {}
        for tid in range(5):
            filename = f"{tid}.wav"
            (self.root / filename).touch()
            self.db.metadata[tid] = {"filename": filename}
        output = io.StringIO()
        path = self.root / "coverage.csv"
        with contextlib.redirect_stdout(output):
            selected = build_expected_from_loaded_db(
                self.db, str(self.root), 2, random.Random(42),
                strict_coverage=True, coverage_csv=str(path),
            )
        self.assertEqual(set(selected), set(random.Random(42).sample(list(range(5)), 2)))
        self.assertIn("Missing audio files: 0", output.getvalue())
        self.assertIn("Not selected by --max-tracks: 3", output.getvalue())
        self.assertNotIn("WARNING", output.getvalue())
        with path.open(newline="") as stream:
            statuses = [row["status"] for row in csv.DictReader(stream)]
        self.assertEqual(statuses.count("selected"), 2)
        self.assertEqual(statuses.count("not_selected"), 3)

    def test_no_resolved_files_reports_coverage_before_error(self):
        self.db.metadata.pop(0)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            with self.assertRaisesRegex(RuntimeError, "did not resolve"):
                build_expected_from_loaded_db(self.db, str(self.root), 100, random.Random(42))
        self.assertIn("Resolved audio files: 0/2 (0.00%)", output.getvalue())

    def test_empty_database_reports_zero_coverage_without_dividing_by_zero(self):
        self.db.metadata = {}
        with contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(RuntimeError):
                self.select()

    def test_non_positive_sample_limit_is_rejected(self):
        for limit in (0, -1):
            with self.subTest(limit=limit):
                with self.assertRaisesRegex(ValueError, "max_tracks"):
                    build_expected_from_loaded_db(self.db, str(self.root), limit, random.Random(42))

    def test_strict_cli_does_not_start_recognition(self):
        db_path = self.root / "database.pkl"
        self.db.save(db_path)
        argv = ["evaluate_dataset.py", "--music-dir", str(self.root),
                "--db-path", str(db_path), "--strict-coverage"]
        with patch("sys.argv", argv), contextlib.redirect_stdout(io.StringIO()):
            with patch("evaluate_dataset.make_query_clip") as query:
                with self.assertRaisesRegex(RuntimeError, "Strict coverage failed"):
                    main()
                query.assert_not_called()

    def test_permissive_cli_reports_actual_accuracy_denominator(self):
        db_path = self.root / "database.pkl"
        self.db.save(db_path)
        query_path = self.root / "query.wav"
        query_path.touch()
        argv = ["evaluate_dataset.py", "--music-dir", str(self.root),
                "--db-path", str(db_path)]
        output = io.StringIO()
        with patch("sys.argv", argv), contextlib.redirect_stdout(output):
            with patch("evaluate_dataset.make_query_clip", return_value=str(query_path)) as query:
                with patch.object(FingerprintDB, "recognise_topk", return_value=[(0, 100)]):
                    main()
                query.assert_called_once()
        self.assertIn("Database tracks: 3", output.getvalue())
        self.assertIn("WARNING", output.getvalue())
        self.assertIn("Tracks evaluated: 1", output.getvalue())
        self.assertIn("Accuracy denominator: 1 evaluated query tracks", output.getvalue())
        self.assertIn("Queries completed: 1/1", output.getvalue())
        self.assertIn("Top-1 accuracy: 100.00%", output.getvalue())
        self.assertFalse(query_path.exists())

    def test_strict_mode_checks_whole_index_before_sampling(self):
        (self.root / "second.wav").touch()
        self.db.metadata[3] = {"filename": "second.wav"}
        with contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError, "Strict coverage failed: 2/4"):
                build_expected_from_loaded_db(
                    self.db, str(self.root), 1, random.Random(42), strict_coverage=True,
                )

    def test_cli_rejects_non_positive_sample_limits(self):
        for limit in ("0", "-1"):
            with self.subTest(limit=limit):
                argv = ["evaluate_dataset.py", "--music-dir", str(self.root), "--max-tracks", limit]
                with patch("sys.argv", argv), contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as error:
                        parse_args()
                self.assertEqual(error.exception.code, 2)

    def test_cli_accepts_coverage_flags(self):
        argv = ["evaluate_dataset.py", "--music-dir", str(self.root),
                "--strict-coverage", "--coverage-csv", "coverage.csv"]
        with patch("sys.argv", argv):
            args = parse_args()
        self.assertTrue(args.strict_coverage)
        self.assertEqual(args.coverage_csv, "coverage.csv")

    def test_cli_rejects_overlapping_diagnostic_output_paths(self):
        argv = ["evaluate_dataset.py", "--music-dir", str(self.root),
                "--coverage-csv", "coverage.csv", "--failures-csv", "./coverage.csv"]
        with patch("sys.argv", argv), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as error:
                parse_args()
        self.assertEqual(error.exception.code, 2)

    def test_diagnostics_preserve_inputs_and_link_targets(self):
        db = self.root / "index.pkl"
        self.db.save(db)
        original = db.read_bytes()
        link = self.root / "link.csv"
        link.symlink_to(db)
        alias = self.root / "alias.csv"
        alias.hardlink_to(db)
        for option in ("--coverage-csv", "--failures-csv"):
            for output in (db, link, alias, self.root / "nested/present.wav"):
                argv = ["evaluate_dataset.py", "--music-dir", str(self.root),
                        "--db-path", str(db), option, str(output)]
                with self.subTest(option=option, output=output), patch("sys.argv", argv):
                    with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                        parse_args()
                self.assertEqual(db.read_bytes(), original)

    def test_ci_rejects_wrong_and_rejected_queries(self):
        db = self.root / "index.pkl"
        self.db.save(db)
        argv = ["evaluate_dataset.py", "--music-dir", str(self.root),
                "--db-path", str(db), "--require-all-correct"]
        for candidates in ([], [(0, 1)], [(1, 100)]):
            with patch("sys.argv", argv), contextlib.redirect_stdout(io.StringIO()):
                with patch("evaluate_dataset.make_query_clip", return_value=str(self.root / "query.wav")), \
                        patch.object(FingerprintDB, "recognise_topk", return_value=candidates):
                    with self.assertRaisesRegex(SystemExit, "0/1 correct"):
                        main()


if __name__ == "__main__":
    unittest.main()
