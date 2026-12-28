from importlib.util import find_spec
from pathlib import Path
import random
import tempfile
import unittest

import numpy as np
from scipy.io import wavfile

from lab_confidence import (LENGTH, ORIGINAL, RATE, accepts, compare_excerpt, evaluate,
                            features, manifest_id, select_tracks, summarize)


def row(score, runner, votes, known=True, correct=True):
    return dict(score=score, second=runner, votes=votes, known=known, correct=correct)


class DecisionTests(unittest.TestCase):
    def test_boundary_ties_and_silence(self):
        rule = (25, 1)
        self.assertTrue(accepts(row(12, 9, 1200), rule))
        self.assertFalse(accepts(row(12, 10, 1200), rule))
        self.assertFalse(accepts(row(12, 9, 1201), rule))
        self.assertFalse(accepts(row(4, 0, 4), rule))
        self.assertTrue(accepts(row(5, 5, 10), ORIGINAL))
        self.assertFalse(accepts(row(5, 5, 10), rule))
        silent = features(dict(candidates=[], expected=0))
        self.assertFalse(accepts(silent, ORIGINAL))
        self.assertTrue(silent["known"])
        self.assertFalse(silent["correct"])

    def test_held_out_labels_never_choose_the_rule(self):
        train = [row(8, 6, 16), row(8, 7, 16, False, False)]
        test = [row(8, 7, 16), row(8, 6, 16, False, False)]
        a, b = summarize(train, test), summarize(train, train)
        self.assertEqual((a["margin"], a["concentration"]), (25, .5))
        self.assertEqual(a["training"], b["training"])
        self.assertEqual(a["test"][1]["missed"], 1)
        self.assertEqual(a["test"][1]["falseAccept"], 1)
        wrong = evaluate([row(10, 1, 10, correct=False)], ORIGINAL)
        self.assertEqual(wrong["wrong"], 1)
        self.assertEqual(wrong["falseAccept"], 0)

    def test_unknown_ids_are_absent_and_disjoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for i in range(8):
                (root / f"{i}.wav").touch()
            indexed = ["0", "1", "2", "3"]
            paths = select_tracks(indexed, root, root, 2, random.Random(2))
            self.assertEqual(len(set(paths)), 8)
            self.assertEqual({p.stem for p in paths[::2]}, set(indexed))
            self.assertFalse({p.stem for p in paths[1::2]} & set(indexed))

    def test_excerpt_alignment_is_gain_invariant(self):
        with tempfile.TemporaryDirectory() as tmp:
            x, y = Path(tmp)/"x.wav", Path(tmp)/"y.wav"
            wave = np.random.default_rng(2).integers(-2000, 2000, LENGTH, dtype=np.int16)
            wavfile.write(x, RATE, wave)
            wavfile.write(y, RATE, np.pad(wave*2, (300, 600)))
            match = compare_excerpt(x, y, 0)
            self.assertAlmostEqual(match["cosine"], 1)
            self.assertFalse(match["identical"])
            self.assertTrue(compare_excerpt(x, x, 0)["identical"])
            self.assertEqual(match["match"], 300/RATE)
            self.assertEqual(match["source"], "x")
            with self.assertRaises(ValueError):
                compare_excerpt(x, y, 1)

    @unittest.skipUnless(find_spec("fastapi") and find_spec("uvicorn"), "Install lab dependencies")
    def test_report_belongs_to_catalog_and_counts_must_balance(self):
        from lab_server import ConfidenceReport
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            manifest = folder / "manifest.json"
            manifest.write_text("{}")
            rows = [row(10, 2, 100), row(4, 3, 200, False, False)]
            report = ConfidenceReport(**summarize(rows, rows), manifest=manifest_id(folder), size=1, seed=1)
            self.assertNotIn("manifest", report.checked(folder))
            report.size = 2
            with self.assertRaises(ValueError):
                report.checked(folder)
            report.size = 1
            manifest.write_text("[]")
            with self.assertRaises(ValueError):
                report.checked(folder)
