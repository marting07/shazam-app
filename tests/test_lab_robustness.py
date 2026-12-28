import asyncio
from importlib.util import find_spec
from pathlib import Path
import random
import shutil
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from scipy.io import wavfile

import fingerprint as fp
from build_lab_catalog import build
from lab_catalog import Catalog, RATE
from lab_confidence import LENGTH, features, manifest_id, select_tracks
from lab_live import LiveCatalog, STEP
from lab_robustness import CONDITIONS, mix, mp3_roundtrip, paired_search, sample, variants


class RobustnessTests(unittest.TestCase):
    def test_conditions_have_fixed_duration_and_measured_noise_levels(self):
        rng = np.random.default_rng(12)
        clean = rng.normal(0, .03, LENGTH).astype(np.float32)
        voices = rng.normal(0, .15, LENGTH*2).astype(np.float32)
        with patch("lab_robustness.mp3_roundtrip", side_effect=lambda x: x):
            a = variants(clean, voices, 21)
            b = variants(clean, voices, 21)
        self.assertEqual(tuple(a), CONDITIONS)
        for key, audio in a.items():
            self.assertEqual(audio.shape, (LENGTH,))
            np.testing.assert_array_equal(audio, b[key])
        for key, expected in (("ambient", 10), ("speech", 5)):
            snr = 20*np.log10(np.linalg.norm(clean)/np.linalg.norm(a[key]-clean))
            self.assertAlmostEqual(snr, expected, places=3)
        self.assertLess(np.linalg.norm(a["distance"]), np.linalg.norm(clean))
        self.assertFalse(a["speed"][-100:].any())
        self.assertFalse(mix(np.zeros_like(clean), voices[:LENGTH], 5).any())
        with self.assertRaises(ValueError):
            mix(clean, np.zeros_like(clean), 0)
        with self.assertRaises(ValueError):
            variants(clean, voices[:RATE], 21)

    @unittest.skipUnless(shutil.which("ffmpeg"), "Optional local MP3 codec")
    def test_actual_mp3_delay_compensation(self):
        clean = np.random.default_rng(7).normal(0, .05, LENGTH).astype(np.float32)
        result = mp3_roundtrip(clean)
        self.assertEqual(result.shape, clean.shape)
        self.assertFalse(np.array_equal(clean, result))
        self.assertGreater(np.dot(result, clean), np.dot(result, np.roll(clean, 1)))

    def test_paired_scoring_matches_individual_queries(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rng = np.random.default_rng(78)
            tracks = []
            for i in range(3):
                raw = rng.normal(0, 2400, 2*RATE).astype(np.int16)
                wavfile.write(root / f"{i}.wav", RATE, raw)
                tracks.append(fp.to_mono_float32(raw))
            build(root, root / "index")
            catalog = Catalog(root / "index")
            clips = [tracks[0][:RATE], tracks[1][512:RATE+512], np.zeros(RATE),
                     tracks[2][-RATE:], tracks[1][:RATE], tracks[0][:RATE]]
            expected = []
            for clip in clips:
                peaks = fp._compute_constellation_map(clip, RATE)
                expected.append(features(catalog.search(fp._generate_hashes(peaks), "0")))
            self.assertEqual(paired_search(catalog, clips, 0), expected)
            self.assertTrue(expected[0]["correct"])
            self.assertFalse(expected[1]["correct"])
            self.assertEqual(expected[2]["votes"], 0)
            self.assertFalse(paired_search(catalog, clips[:1], None)[0]["known"])
            with self.assertRaises(ValueError):
                paired_search(catalog, [np.zeros(LENGTH+1)], None)

    @unittest.skipUnless(find_spec("fastapi") and find_spec("uvicorn"), "Install lab dependencies")
    def test_demo_api_selects_only_prepared_prefixes(self):
        from lab_server import create_app
        silent = np.zeros(LENGTH, dtype=np.float32)
        voice = np.random.default_rng(12).normal(0, .03, LENGTH).astype(np.float32)
        live = LiveCatalog([("demo", silent, 0)])
        with self.assertRaises(ValueError):
            create_app(silent[:RATE], demo_speech=voice)
        with patch("lab_server.variants", return_value=dict(clean=silent, speech=voice)):
            app = create_app(silent[:RATE], live_catalog=live, demo_speech=voice)
        demo = next(r.endpoint for r in app.routes if r.path == "/api/live/demo")
        self.assertEqual(asyncio.run(demo(1))["peakCount"], 0)
        with patch.object(live, "analyze", wraps=live.analyze) as analyze:
            result = asyncio.run(demo(1, "speech"))
            np.testing.assert_array_equal(analyze.call_args.args[0], voice[:STEP])
        self.assertEqual(result["seconds"], STEP/RATE)
        self.assertNotIn("audio", result)
        self.assertEqual(asyncio.run(demo(1, "not-prepared")).status_code, 400)
        self.assertEqual(asyncio.run(demo(11, "speech")).status_code, 400)

    def test_balanced_sample_excludes_prior_groups(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for i in range(30):
                (root / f"{i}.wav").touch()
            names = [str(i) for i in range(15)]
            prior = dict(size=3, seed=1042)
            previous = select_tracks(names, root, root, 3, random.Random(1042))
            paths = sample(names, root, root, prior, 7, 1101)
            self.assertEqual(len(set(paths)), 14)
            self.assertFalse(set(previous).intersection(paths))
            self.assertEqual(sum(p.stem in names for p in paths), 7)
            self.assertEqual(paths, sample(names, root, root, prior, 7, 1101))

    @unittest.skipUnless(find_spec("fastapi") and find_spec("uvicorn"), "Install lab dependencies")
    def test_report_rejects_missing_condition_wrong_rule_and_counts(self):
        from lab_server import RobustnessReport
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder/"manifest.json").write_text("{}")
            stats = dict(correct=1, missed=0, wrong=0, falseAccept=1, rejected=0)
            prior = dict(margin=10, concentration=5)
            report = RobustnessReport(**prior, manifest=manifest_id(folder), size=1, seed=0,
                                      outcomes={k: [stats, stats] for k in CONDITIONS})
            self.assertNotIn("manifest", report.checked(folder, prior))
            with self.assertRaises(ValueError):
                report.checked(folder, dict(margin=25, concentration=5))
            report.outcomes["speed"][0].wrong = 1
            with self.assertRaises(ValueError):
                report.checked(folder, prior)
            del report.outcomes["speed"]
            with self.assertRaises(ValueError):
                report.checked(folder, prior)
