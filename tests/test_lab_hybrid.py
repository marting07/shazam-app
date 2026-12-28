from importlib.util import find_spec
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from lab_confidence import manifest_id
from lab_hybrid import VERSION, decide
from lab_scale import CASES
from lab_tuning import VERSION as TUNING_VERSION


def spectral(score=.20, gap=.06, accepted=False):
    return dict(accepted=accepted, gap=gap, candidates=[dict(name="a", score=score)])


def catalog(name="a", score=40, second=20, votes=8000):
    return dict(expected=999, candidates=[dict(id=0, name=name, score=score, votes=votes),
                                         dict(id=1, name="other", score=second)])


class HybridTests(unittest.TestCase):
    def test_no_voting_for_clear_matches_weak_queries_or_silence(self):
        lookup = Mock()
        self.assertTrue(decide(spectral(.4, .09, True), lookup)["accepted"])
        for row in (spectral(.199), spectral(gap=.059), dict(accepted=False, candidates=[], gap=0)):
            self.assertEqual(decide(row, lookup), dict(accepted=False, reason="weak"))
        lookup.assert_not_called()

    def test_confirmation_needs_same_leader_and_all_three_limits(self):
        lookup = Mock(return_value=catalog())
        self.assertTrue(decide(spectral(), lookup)["accepted"])
        lookup.assert_called_once_with()
        for row, reason in [(catalog("b"), "conflict"), (catalog(score=39, second=1, votes=60), "votes"),
                            (catalog(second=21), "votes"), (catalog(votes=8001), "votes"),
                            (dict(candidates=[]), "votes"), (dict(error="limit"), "unavailable")]:
            with self.subTest(row=row):
                result = decide(spectral(), lambda: row)
                self.assertFalse(result["accepted"])
                self.assertEqual(result["reason"], reason)

    @unittest.skipUnless(find_spec("fastapi") and find_spec("uvicorn"), "Install lab dependencies")
    def test_study_requires_matching_spectral_counts_and_complete_decisions(self):
        from lab_server import HybridReport
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"manifest.json").write_text(json.dumps({}))
            row = dict(correct=1, wrong=0, missed=0, falseAccept=0, rejected=1)
            counts = {k: row for k in CASES}
            report = HybridReport(version=TUNING_VERSION, hybridVersion=VERSION,
                                  manifest=manifest_id(root), seed=5, size=1, spectral=counts,
                                  outcomes=counts, latency=[1., 2.], tail=[3., 4.],
                                  reasons=dict(spectral=10, weak=10))
            baseline = dict(seed=5, size=1, target=1, outcomes=counts)
            self.assertNotIn("manifest", report.comparison(root, baseline))
            with self.assertRaises(ValueError):
                report.comparison(root)
            with self.assertRaises(ValueError):
                report.comparison(root, baseline | dict(outcomes={}))
            report.reasons["weak"] -= 1
            with self.assertRaises(ValueError):
                report.comparison(root, baseline)
