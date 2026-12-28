import json
from importlib.util import find_spec
from pathlib import Path
import shutil
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np

from lab_scale import CASES, LENGTH, RATE, VERSION, cases, manifest_id, measure, run


class ScaleTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("ffmpeg"), "Optional local pitch filter")
    def test_fixed_length_and_direction_of_tone_shifts(self):
        clip = .1*np.sin(2*np.pi*440*np.arange(LENGTH)/RATE).astype(np.float32)
        with patch("lab_robustness.mp3_roundtrip", return_value=clip):
            outputs = dict(cases(clip, clip, 17))
        self.assertEqual(tuple(outputs), CASES)
        for key, expected in (("slow1", 435.6), ("fast1", 444.4),
                              ("pitchDown", 415.3), ("pitchUp", 466.2)):
            self.assertEqual(len(outputs[key]), LENGTH)
            frequency = np.argmax(np.abs(np.fft.rfft(outputs[key])))/5
            self.assertAlmostEqual(frequency, expected, delta=.4)

    def test_retries_keep_original_decision_separate(self):
        def result(score, winner):
            return dict(expected=1, candidates=[dict(id=winner, score=score, votes=500)])

        catalog = SimpleNamespace(search=Mock(side_effect=[
            result(6, 0), result(7, 0), result(80, 1)]))
        row = measure(catalog, np.zeros(LENGTH), "a", (10, 5))
        self.assertEqual(row["speed"], 2)
        self.assertFalse(row["raw"]["correct"])
        self.assertTrue(row["selected"]["correct"])
        self.assertGreaterEqual(row["totalMs"], row["firstMs"])

    def test_resume_reuses_completed_tracks_without_mixing_plans(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"manifest.json").write_text("{}")
            files = [root/"a.wav", root/"b.wav"]
            for f in files:
                f.touch()
            args = SimpleNamespace(catalog=root, speech=files[0], seed=1, per_class=1, resume=False)
            clip = np.zeros(LENGTH)
            def fake(catalog, audio, source, rule):
                stats = dict(known=source=="a", correct=True, score=10, second=0, votes=20)
                return dict(raw=stats, selected=stats, firstMs=1, totalMs=3)

            with (patch("lab_scale.Catalog"), patch("lab_scale.cohort", return_value=(files, (10, 5))),
                  patch("lab_scale.read_audio", return_value=clip),
                  patch("lab_scale.cases", return_value=list(dict.fromkeys(CASES, clip).items())),
                  patch("lab_scale.measure", side_effect=fake) as scoring, patch("builtins.print")):
                run(args, root)
                self.assertEqual(scoring.call_count, 2*len(CASES))
                args.resume = True
                run(args, root)
                self.assertEqual(scoring.call_count, 2*len(CASES))
                saved = json.loads((root/"report.json").read_text())
                self.assertEqual(saved["outcomes"]["clean"][2]["falseAccept"], 1)
                self.assertEqual(saved["latency"]["totalMs"], [3, 3])
                args.seed += 1
                with self.assertRaises(ValueError):
                    run(args, root)

    @unittest.skipUnless(find_spec("fastapi") and find_spec("uvicorn"), "Install lab dependencies")
    def test_partial_report_and_refresh_limits(self):
        from lab_server import ScaleReport, create_app
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"manifest.json").write_text("{}")
            rule = dict(margin=10, concentration=5)
            row = dict(correct=1, wrong=0, missed=0, falseAccept=0, rejected=1)
            report = ScaleReport(**rule, manifest=manifest_id(root), version=VERSION, seed=13,
                                 size=1, target=100, outcomes={k: [row]*3 for k in CASES},
                                 latency=dict(firstMs=[10., 20.], totalMs=[20., 50.]))
            reader = Mock(side_effect=[FileNotFoundError, report.checked(root, rule), ValueError])
            app = create_app(np.zeros(RATE), scale_reader=reader)
            endpoint = next(r.endpoint for r in app.routes if r.path == "/api/scale")
            self.assertIsNone(endpoint())
            self.assertNotIn("manifest", endpoint())
            self.assertEqual(endpoint().status_code, 422)
            for change in (dict(target=0), dict(latency={}), dict(outcomes={}),
                           dict(latency=dict(firstMs=[8., 2.], totalMs=[9., 10.]))):
                with self.assertRaises(ValueError):
                    report.model_copy(update=change).checked(root, rule)
