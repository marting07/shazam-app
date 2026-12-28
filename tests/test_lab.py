from dataclasses import asdict, replace
from importlib.util import find_spec
import unittest

import numpy as np

import fingerprint as fp
from lab_calibration import (TRACKS, calibrate, calibration_tracks, counts, summarize)
from lab_experiment import (MAX_PEAKS, SOURCE_RATE, Settings, degrade, experiment, index_tracks,
                            pair_peaks, query_index, samples, select_peaks, spectrum)


class ExperimentTests(unittest.TestCase):
    def test_effects_are_causal_and_leave_the_source_unchanged(self):
        cfg = Settings(rate=8000)
        impulse = np.zeros(cfg.rate, dtype=np.float32)
        impulse[0] = 1
        reflected = degrade(impulse, replace(cfg, reverb=100))
        self.assertAlmostEqual(reflected[184], .55)
        self.assertEqual(np.count_nonzero(reflected), 6)
        self.assertEqual(degrade(impulse, replace(cfg, clipping=75)).max(), .25)
        self.assertEqual(np.count_nonzero(impulse), 1)
        tone = samples(replace(cfg, source="tone", frequency=3200), None, cfg.rate)
        filtered = degrade(tone, replace(cfg, cutoff=500))
        self.assertLess(np.linalg.norm(filtered), .01 * np.linalg.norm(tone))

    def test_survival_uses_anchor_time_and_counts_repetitions(self):
        for rate in (8000, 16000, 22050, 44100):
            cfg = Settings(rate=rate)
            clean = experiment(cfg, None)
            self.assertEqual(clean["stress"]["retained"], clean["summary"]["total"])
            self.assertEqual(clean["stress"]["before"], clean["stress"]["after"])
            noisy = experiment(replace(cfg, reverb=60, cutoff=1500, clipping=70, noise=25), None)
            self.assertEqual(clean["reference"], noisy["reference"])
            self.assertEqual(noisy["stress"]["before"], clean["stress"]["before"])
            self.assertNotEqual(noisy["stress"]["after"], clean["stress"]["before"])
            self.assertEqual(noisy["stress"]["original"], clean["summary"]["total"])
            self.assertLessEqual(noisy["stress"]["retained"], noisy["summary"]["total"])

    def test_alias_and_padding(self):
        for rate, expected in ((8000, 2000), (16000, 6000)):
            cfg = Settings(source="tone", rate=rate, frequency=6000, size=1024)
            audio = samples(cfg, None, rate)
            normal = spectrum(audio, cfg)
            padded = spectrum(audio, replace(cfg, padding=4))
            self.assertEqual(np.argmax(normal[:, 2]) * rate / cfg.size, expected)
            self.assertEqual(padded.shape[0], 2049)
            np.testing.assert_allclose(normal[:, 2].max(), padded[:, 2].max(), atol=1e-4)

    def test_fixed_grid_agrees_with_unmodified_reference(self):
        cfg = Settings(size=4096, hop=512, source="clip")
        audio = np.random.default_rng(12).normal(0, .03, SOURCE_RATE).astype(np.float32)
        points = fp._compute_constellation_map(audio, SOURCE_RATE)
        expected = fp._generate_hashes(points)
        data = experiment(cfg, audio)
        self.assertEqual(data["peaks"], sorted(map(tuple, points)))
        self.assertEqual(data["reference"]["pairs"], len(expected))
        noisy = experiment(replace(cfg, noise=40, method="adaptive"), audio)
        self.assertEqual(data["reference"], noisy["reference"])
        self.assertLessEqual(noisy["stats"]["survived"], noisy["stats"]["clean"])
        self.assertEqual(len(noisy["lost"]) + noisy["stats"]["survived"], noisy["stats"]["clean"])
        self.assertEqual(len(noisy["added"]) + noisy["stats"]["survived"], len(noisy["peaks"]))

    def test_noise_is_repeatable_and_selection_bounded(self):
        cfg = Settings(noise=200, size=256, hop=32, padding=4, threshold=-100)
        first = experiment(cfg, None)
        self.assertEqual(first, experiment(cfg, None))
        self.assertTrue(first["stats"]["limited"])
        self.assertEqual(len(first["peaks"]), MAX_PEAKS)
        self.assertEqual(sum(first["stats"]["bands"]), MAX_PEAKS)

    def test_selectors_and_silent_input(self):
        db = np.full((40, 10), -45.)
        db[1, 1], db[3, 1], db[3, 9] = -30, -15, -20
        base = Settings(threshold=-40, quota=1, radius=2, margin=18)
        for method in ("regions", "suppress", "adaptive", "prominence"):
            with self.subTest(method=method):
                peaks, _ = select_peaks(db, replace(base, method=method))
                self.assertEqual(peaks, [(1, 3), (9, 3)])
        data = experiment(Settings(amplitude=0), None)
        self.assertEqual(data["pairs"], [])
        self.assertEqual(data["stats"]["clean"], 0)
        self.assertEqual(data["summary"]["total"], 0)

    def test_zone_includes_boundaries_and_skips_ineligible_candidates(self):
        cfg = Settings(minimum=2, maximum=4, band=3, fan=2)
        peaks = [(0, 10), (1, 10), (2, 2), (2, 7), (4, 13), (4, 14), (5, 10)]
        groups, summary = pair_peaks(peaks, cfg)
        self.assertEqual(groups[0], [[3, (10 << 24) | (7 << 12) | 2],
                                     [4, (10 << 24) | (13 << 12) | 4]])
        self.assertLessEqual(max(map(len, groups)), 2)
        self.assertEqual(summary["merged"], 0)

    def test_repetition_and_quantization_are_distinct(self):
        cfg = Settings(fan=1, freq_step=4, time_step=2)
        groups, summary = pair_peaks([(0, 8), (1, 9), (2, 8), (3, 9)], cfg)
        self.assertEqual(groups[0][0][1], (2 << 24) | (2 << 12))
        self.assertEqual(summary, {"total": 3, "distinct": 1, "repeated": 2,
                                   "merged": 1, "packedBytes": 15})


class CalibrationTests(unittest.TestCase):
    def test_wrong_identity_is_not_an_unknown_query(self):
        rows = [(True, 5, False, None), (True, 6, True, 20), (True, 0, False, 10),
                (False, 5, False, 0), (False, 1, False, 0)]
        self.assertEqual(counts(rows, 5), dict(threshold=5, tp=2, fn=1, fp=1, tn=1, correct=1))

    def test_threshold_never_uses_the_test_scores(self):
        train = [(True, 8, True, None), (False, 4, False, 20)]
        test = [(True, 3, True, None), (False, 10, False, 20)]
        a, b = summarize(train, train), summarize(train, test)
        self.assertEqual(a["curve"], b["curve"])
        self.assertEqual(a["recommended"], 5)
        self.assertEqual(b["test"], dict(threshold=5, tp=0, fn=1, fp=1, tn=0, correct=0))
        tied = [(True, 1, False, 10), (False, 1, False, 0)]
        self.assertEqual(summarize(tied, test)["recommended"], 2)

    def test_two_balanced_groups_and_fixed_test_threshold(self):
        tracks = calibration_tracks(None)
        self.assertEqual(len(tracks), TRACKS)
        result = calibrate(tracks)
        self.assertIn(5, [row["threshold"] for row in result["curve"]])
        for level in result["levels"]:
            self.assertEqual(level["threshold"], result["recommended"])
            self.assertEqual(level["tp"] + level["fn"], 6)
            self.assertEqual(level["tn"] + level["fp"], 6)
        for key in ("tp", "fp", "tn", "fn", "correct"):
            self.assertEqual(sum(row[key] for row in result["levels"]), result["test"][key])


class IndexTests(unittest.TestCase):
    def test_repeated_postings_and_offsets_agree_with_original_scorer(self):
        data = {"pairs": [[[1, 101], [2, 101]], [[2, 102]], []]}
        postings = {101: [(0, 4), (0, 4), (1, 8)], 102: [(0, 8), (1, 12)], 999: [(1, 0)]}
        index = query_index(data, ([], postings))
        self.assertEqual(index["keys"], 3)
        self.assertEqual(set(index["postings"]), {"101", "102"})
        self.assertEqual(index["postings"]["101"], postings[101])
        db = fp.FingerprintDB()
        db.hash_table = postings
        self.assertEqual(db._score_tracks([(101, 6), (101, 6), (102, 10)]), {0: 5, 1: 3})

    def test_index_keeps_identical_candidates_and_no_hit_queries(self):
        cfg = Settings()
        audio = samples(cfg, None, cfg.rate)
        catalog, postings = index_tracks(cfg, [("A", audio), ("B", audio)])
        data = experiment(cfg, None)
        pairs = [(h, t) for (t, _), group in zip(data["peaks"], data["pairs"]) for _, h in group]
        self.assertEqual([item["count"] for item in catalog], [len(pairs)]*2)
        db = fp.FingerprintDB()
        db.hash_table = postings
        scores = db._score_tracks(pairs)
        self.assertGreaterEqual(scores[0], len(pairs))
        self.assertEqual(scores[0], scores[1])
        empty = index_tracks(cfg, [("silence", np.zeros_like(audio))])
        self.assertEqual(query_index(data, empty)["postings"], {})

    def test_offset_from_longer_reference(self):
        cfg = Settings(source="clip", size=4096, hop=512)
        audio = np.random.default_rng(42).normal(0, .06, SOURCE_RATE*2).astype(np.float32)
        start = cfg.hop*24
        query = experiment(cfg, audio[start:start+SOURCE_RATE])
        index = query_index(query, index_tracks(cfg, [("A", audio)]))
        votes = {}
        for (time, _), group in zip(query["peaks"], query["pairs"]):
            for _, token in group:
                for _, reference in index["postings"].get(str(token), []):
                    delta = reference-time
                    votes[delta] = votes.get(delta, 0)+1
        self.assertEqual(max(votes, key=votes.get), 24)


@unittest.skipUnless(find_spec("fastapi") and find_spec("uvicorn"), "Install requirements-lab.txt")
class LabApiTests(unittest.TestCase):
    def test_shell_and_parameter_limits(self):
        from lab_server import CalibrationRequest, Parameters, create_app
        app = create_app(np.zeros(SOURCE_RATE, dtype=np.float32))
        self.assertEqual({route.path for route in app.routes},
                         {"/", "/lab.js", "/lab.css", "/lab-mic.js", "/api/defaults", "/api/experiment",
                          "/api/calibration", "/api/live", "/api/live/demo", "/api/scale", "/api/tuning"})
        with self.assertRaises(ValueError):
            CalibrationRequest(path="audio.wav")
        valid = asdict(Settings())
        self.assertEqual(Parameters(**valid).model_dump(), valid)
        for change in ({"path": "audio.wav"}, {"hop": 0}, {"size": 4096, "padding": 4},
                       {"minimum": 30}, {"threshold": 0}, {"source": "other"},
                       {"fan": 1000}, {"amplitude": float("nan")}, {"reverb": 101},
                       {"clipping": -1}, {"cutoff": 4000}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                Parameters(**(valid | change))
