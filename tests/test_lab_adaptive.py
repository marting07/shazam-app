import asyncio
from importlib.util import find_spec
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import Mock, patch

import numpy as np
from scipy import signal

from lab_adaptive import (SPEEDS, VERSION, compensate, decide, direct, fresh_sample,
                          live_decision, run)
from lab_confidence import LENGTH, RATE, manifest_id, select_tracks
from lab_live import LiveCatalog
from lab_robustness import CONDITIONS, sample


RULE = (10, 5)
WEAK = dict(score=21, second=20, votes=8374)
STRONG = dict(score=40, second=20, votes=4000)


class AdaptiveTests(unittest.TestCase):
    def test_gate_boundaries_and_early_exit(self):
        search = Mock(side_effect=AssertionError("Unexpected retry"))
        diluted = dict(STRONG, votes=8000)
        self.assertEqual(decide(diluted, RULE, search), (0, diluted))
        self.assertFalse(direct(dict(diluted, votes=8001), RULE))
        self.assertFalse(direct(dict(diluted, second=21), RULE))
        self.assertIsNone(decide(dict(score=0, second=0, votes=0), RULE, search))

    def test_unique_correction_or_abstention(self):
        for known in (True, False):
            row = dict(WEAK, known=known, correct=known)
            self.assertEqual(decide(row, RULE, lambda: [STRONG, WEAK]), (-2, STRONG))
            self.assertEqual(decide(row, RULE, lambda: [WEAK, STRONG]), (2, STRONG))
            self.assertIsNone(decide(row, RULE, lambda: [STRONG, STRONG]))
            self.assertIsNone(decide(row, RULE, lambda: [WEAK, dict(STRONG, votes=4001)]))

    def test_inverse_speed_restores_time_and_frequency(self):
        t = np.arange(LENGTH)/RATE
        source = np.sin(2*np.pi*700*t) * np.exp(-((t-2)/.1)**2)
        for p in SPEEDS:
            changed = signal.resample_poly(source, 100, 100+p)[:LENGTH]
            restored = compensate(np.pad(changed, (0, LENGTH-len(changed))), p)
            self.assertEqual(len(restored), LENGTH)
            self.assertGreater(np.corrcoef(source, restored)[0, 1], .999)
        with self.assertRaises(ValueError):
            compensate(source, 3)

    def test_no_reuse_of_either_prior_sample(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for i in range(60):
                (root / f"{i}.wav").touch()
            names = [str(i) for i in range(30)]
            prior, study = dict(size=4, seed=1042), dict(size=6, seed=1101)
            previous = select_tracks(names, root, root, 4, random.Random(1042))
            previous += sample(names, root, root, prior, 6, 1101)
            paths = fresh_sample(names, root, root, prior, study, 5, 1201)
            self.assertEqual(len(set(paths)), 10)
            self.assertFalse(set(paths).intersection(previous))
            self.assertTrue(all((p.stem in names) == (i%2 == 0) for i, p in enumerate(paths)))

    def test_live_records_all_attempts_without_query_audio(self):
        def result(r):
            a = dict(id=0, name="a", votes=r["votes"], score=r["score"])
            b = dict(id=1, name="b", votes=r["second"], score=r["second"])
            return dict(candidates=[a, b], expected=None)

        catalog = Mock()
        catalog.search.side_effect = [result(WEAK), result(STRONG)]
        data = live_decision(catalog, np.zeros(LENGTH), result(WEAK), RULE)
        self.assertEqual(data["selected"], 2)
        self.assertEqual([r["percent"] for r in data["trials"]], [0, -2, 2])
        self.assertEqual(set(data), {"selected", "trials"})

    def test_evaluate_uses_corrected_candidate_and_preserves_baselines(self):
        clip = np.zeros(LENGTH)
        raw = dict(WEAK, known=True, correct=False)
        fixed = dict(STRONG, known=True, correct=True)
        catalog = Mock(names=["a"])
        with (patch("lab_adaptive.read_audio", return_value=clip),
              patch("lab_adaptive.variants", return_value=dict.fromkeys(CONDITIONS, clip)),
              patch("lab_adaptive.paired_search", side_effect=[[raw]*6]+[[raw, fixed]]*6)):
            outcome = run(catalog, [Path("a.wav")], clip, 1, RULE)
        for base, experimental, adaptive in outcome.values():
            self.assertEqual((base["wrong"], experimental["missed"], adaptive["correct"]), (1, 1, 1))

    @unittest.skipUnless(find_spec("fastapi") and find_spec("uvicorn"), "Install lab dependencies")
    def test_live_speed_without_speech_and_opt_in_only_on_final_block(self):
        from lab_server import create_app
        silent = np.zeros(LENGTH, dtype=np.float32)
        live = LiveCatalog([("a", silent, 0)])
        catalog = Mock(names=["a"])
        catalog.search.return_value = dict(candidates=[], expected=0)
        for report in (None, dict(margin=10, concentration=5)):
            app = create_app(silent[:RATE], live_catalog=live, catalog_index=catalog, adaptive=report)
            info = next(r.endpoint for r in app.routes if r.path == "/api/live" and "GET" in r.methods)()
            demo = next(r.endpoint for r in app.routes if r.path == "/api/live/demo")
            self.assertEqual("speed" in info["demos"], bool(report))
            self.assertNotIn("adaptive", asyncio.run(demo(9)))
            final = asyncio.run(demo(10, "speed" if report else "clean"))
            self.assertEqual("adaptive" in final, bool(report))
            if report:
                self.assertIsNone(final["adaptive"]["selected"])
        self.assertEqual(catalog.search.call_count, 2)

    @unittest.skipUnless(find_spec("fastapi") and find_spec("uvicorn"), "Install lab dependencies")
    def test_report_requires_matching_version_and_three_rules(self):
        from lab_server import AdaptiveReport
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder/"manifest.json").write_text("{}")
            stats = dict(correct=1, missed=0, wrong=0, falseAccept=0, rejected=1)
            prior = dict(margin=10, concentration=5)
            report = AdaptiveReport(**prior, version=VERSION, manifest=manifest_id(folder),
                                    size=1, seed=12, outcomes={k: [stats]*3 for k in CONDITIONS})
            self.assertNotIn("manifest", report.checked(folder, prior))
            report.version += 1
            with self.assertRaises(ValueError):
                report.checked(folder, prior)
            report.version = VERSION
            report.outcomes["clean"].pop()
            with self.assertRaises(ValueError):
                report.checked(folder, prior)
