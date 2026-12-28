from importlib.util import find_spec
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import numpy as np
from scipy import signal
from scipy.io import wavfile

import build_lab_catalog
from evaluate_tuning import outcome, sources
from lab_live import LiveCatalog
from lab_scale import CASES, fit_length
from lab_tuning import LENGTH, RATE, VERSION, TuningIndex, build, manifest_id, shift_bands


def fixture():
    t = np.arange(7*RATE)/RATE
    x = signal.chirp(t, 600, 7, 3800, method="quadratic")
    y = signal.chirp(t, 3000, 7, 350)
    return ((x+y)*.22).astype(np.float32)


class TuningTests(unittest.TestCase):
    def test_no_frequency_wrap(self):
        data = np.array([[1, 2, 3, 4]])
        np.testing.assert_array_equal(shift_bands(data, 1), [[2, 3, 4, 0]])
        np.testing.assert_array_equal(shift_bands(data, -2), [[0, 0, 1, 2]])

    def test_real_search_speed_silence_and_ambiguous_matches(self):
        audio = fixture()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wavfile.write(root/"a.wav", RATE, audio)
            wavfile.write(root/"b.wav", RATE, audio[::-1].copy())
            with patch("builtins.print"):
                build_lab_catalog.build(root, root/"catalog")
                build(root/"catalog", root, root/"index")
            idx = TuningIndex(root/"catalog", root/"index")
            silent = idx.search(np.zeros(LENGTH))
            self.assertFalse(silent["accepted"])
            self.assertFalse(silent["candidates"])
            with self.assertRaises(ValueError):
                idx.search(audio[:RATE])
            for percent in (-1.5, 1.5):
                clip = fit_length(signal.resample_poly(audio[RATE:RATE+LENGTH], 1000, int(1000+10*percent)))
                result = idx.search(clip)
                self.assertEqual(outcome(result, "a"), "correct")
                self.assertEqual(outcome(result, None), "falseAccept")
                best = result["candidates"][0]
                self.assertAlmostEqual(best["speed"], percent, delta=.8)
                self.assertAlmostEqual(best["offset"], 1, delta=.08)
            with patch.object(idx, "track", return_value=idx.track(0)):
                with patch.object(idx, "shortlist", return_value=[(0, 20), (1, 20)]):
                    self.assertFalse(idx.search(audio[RATE:RATE+LENGTH])["accepted"])
            (root/"index"/"frames.bin").write_bytes(b"")
            with self.assertRaises(ValueError):
                TuningIndex(root/"catalog", root/"index")

    def test_replay_requires_unchanged_balanced_source_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            inputs = []
            for name in ("known", "absent"):
                path = folder/(name+".wav")
                path.touch()
                inputs.append([name, 0, path.stat().st_mtime_ns])
            plan = dict(inputs=inputs)
            self.assertEqual(len(sources(plan, folder, folder, ["known"])), 2)
            with self.assertRaises(ValueError):
                sources(plan, folder, folder, ["known", "absent"])
            inputs[1][1] = 5
            with self.assertRaises(ValueError):
                sources(plan, folder, folder, ["known"])

    @unittest.skipUnless(find_spec("fastapi") and find_spec("uvicorn"), "Install lab dependencies")
    def test_demo_accepts_bounded_settings_not_paths(self):
        from lab_server import TuningRequest, create_app
        audio = fixture()
        catalog = LiveCatalog([("track", audio, 0)])
        index = Mock()
        index.search.return_value = {"accepted": False}
        app = create_app(audio[:RATE], live_catalog=catalog, tuning=index)
        endpoint = next(r.endpoint for r in app.routes if r.path == "/api/tuning")
        self.assertEqual(endpoint(TuningRequest(kind="pitch", tenths=11)).status_code, 400)
        with self.assertRaises(ValueError):
            TuningRequest(kind="speed", tenths=41)
        with self.assertRaises(ValueError):
            TuningRequest(kind="speed", tenths=2, path="local.wav")
        self.assertEqual(endpoint(TuningRequest(kind="speed", tenths=13)), {"accepted": False})
        index.search.assert_called_once()
        self.assertEqual(index.search.call_args.args[0].shape, (LENGTH,))

    @unittest.skipUnless(find_spec("fastapi") and find_spec("uvicorn"), "Install lab dependencies")
    def test_report_rejects_different_or_incomplete_baseline(self):
        from lab_server import TuningReport
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"manifest.json").write_text(json.dumps({}))
            stats = dict(correct=1, wrong=0, missed=0, falseAccept=0, rejected=1)
            r = TuningReport(version=VERSION, seed=14, size=1, manifest=manifest_id(root),
                             outcomes={k: stats for k in CASES}, latency=[10., 20.])
            baseline = dict(size=1, target=1, seed=14)
            self.assertNotIn("manifest", r.checked(root, baseline))
            for change in (dict(target=2), dict(seed=10)):
                with self.assertRaises(ValueError):
                    r.checked(root, baseline | change)
