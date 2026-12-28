from dataclasses import asdict, replace
from importlib.util import find_spec
import unittest

import numpy as np

import fingerprint as fp
from lab_experiment import (MAX_PEAKS, SOURCE_RATE, Settings, experiment, pair_peaks,
                            samples, select_peaks, spectrum)


class ExperimentTests(unittest.TestCase):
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


@unittest.skipUnless(find_spec("fastapi") and find_spec("uvicorn"), "Install requirements-lab.txt")
class LabApiTests(unittest.TestCase):
    def test_shell_and_parameter_limits(self):
        from lab_server import Parameters, create_app
        app = create_app(np.zeros(SOURCE_RATE, dtype=np.float32))
        self.assertEqual({route.path for route in app.routes},
                         {"/", "/lab.js", "/lab.css", "/api/defaults", "/api/experiment"})
        valid = asdict(Settings())
        self.assertEqual(Parameters(**valid).model_dump(), valid)
        for change in ({"path": "audio.wav"}, {"hop": 0}, {"size": 4096, "padding": 4},
                       {"minimum": 30}, {"threshold": 0}, {"source": "other"},
                       {"fan": 1000}, {"amplitude": float("nan")}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                Parameters(**(valid | change))
