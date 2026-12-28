from importlib.util import find_spec
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import numpy as np

from coherence_study import peaks, sweep
from lab_coherence import THRESHOLD, VERSION, aligned, correlation, verify
from lab_confidence import manifest_id


class CoherenceTests(unittest.TestCase):
    def test_alignment_applies_tempo_offset_and_pitch_without_wrapping(self):
        query = np.zeros((101, 12))
        query[:, 5] = 1
        ref = np.arange(120)[:, None]
        x, y = aligned(query, ref, dict(offset=.5, speed=2, semitones=1))
        self.assertEqual((y[0, 0], y[-1, 0]), (10, 112))
        self.assertEqual(x[:, 1].sum(), 101)
        self.assertFalse(x[:, -4:].any())
        _, clipped = aligned(query, ref, dict(offset=-.5, speed=0, semitones=0))
        self.assertEqual(len(clipped), 91)
        self.assertEqual(clipped[0, 0], 0)

    def test_static_energy_cannot_explain_shared_changes(self):
        rng = np.random.default_rng(61)
        x = rng.normal(size=(101, 240))
        self.assertAlmostEqual(correlation(x, 2*x+100), 1)
        self.assertLess(abs(correlation(x, x[::-1])), .05)
        self.assertEqual(correlation(x, np.ones_like(x)), 0)
        self.assertEqual(correlation(x[:79], x[:79]), 0)
        self.assertEqual(peaks(np.zeros_like(x)), [])
        self.assertLessEqual(len(peaks(x)), 350)

    def test_filter_only_vetoes_unconfirmed_acceptances(self):
        index = Mock(names=["a"])
        index.track.return_value = np.zeros((101, 240))
        leader = dict(name="a", offset=0, speed=0, semitones=0)
        with patch("lab_coherence.spectrum", return_value=index.track.return_value):
            for gap, reason, accepted in ((.15, "spectral", False), (.16, "spectral", True),
                                          (.1, "confirmed", True), (.3, "weak", False)):
                result = verify(index, None, dict(candidates=[leader], gap=gap),
                                dict(accepted=reason != "weak", reason=reason))
                self.assertEqual(result["accepted"], accepted)
        self.assertFalse(verify(index, None, dict(candidates=[]), {})["accepted"])

    def test_roc_distinguishes_wrong_ids_from_absent_tracks(self):
        rows = sweep([("correct", .16), ("falseAccept", .15), ("wrong", .25), ("correct", 1.)])
        self.assertEqual(len(rows), 101)
        self.assertEqual(rows[0], [2, 1, 1])
        self.assertEqual(rows[THRESHOLD], [2, 1, 0])
        self.assertEqual(rows[-1], [1, 0, 0])

    @unittest.skipUnless(find_spec("fastapi") and find_spec("uvicorn"), "Install lab dependencies")
    def test_report_rejects_increasing_roc_invalid_peaks_and_paths(self):
        from lab_server import CoherenceReport
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"manifest.json").write_text("{}")
            item = dict(source="a", target="b", condition="speed", gap=.12, speed=1.,
                        semitones=.1, score=.12, correlation=.2, confirmed=False,
                        falseAccept=True, accepted=False, query=[[0, 50]], reference=[])
            report = dict(version=VERSION, manifest=manifest_id(root), threshold=THRESHOLD,
                          perClass=1000, curve=[[1, 0, 0]]*101, design=[[1, 0, 1]]*101, examples=[item])

            def check(**updates):
                return CoherenceReport.model_validate_json(json.dumps(report | updates)).checked(root)

            self.assertNotIn("manifest", check())
            for update in (dict(examples=[item | dict(target="../music")]),
                           dict(examples=[item | dict(reference=[[101, 5]])]),
                           dict(curve=report["curve"][:100]+[[2, 0, 0]]),
                           dict(design=[[301, 0, 0]]*101), dict(manifest="other")):
                with self.assertRaises(ValueError):
                    check(**update)
