from collections import Counter
from importlib.util import find_spec
import json
from pathlib import Path
import re
import unittest

import numpy as np

import fingerprint as fp
from collision_study import SAMPLE, SIZES, count_keys, judge, lookup, trace
from lab_collisions import MAX_TRACKS, QUOTAS, RATE, SHIFT, TIME_BITS, VERSION, landmarks, pack


def entry(key, track, anchor):
    return (key << SHIFT) | (track << TIME_BITS) | anchor


class CollisionTests(unittest.TestCase):
    def test_lab_ids_are_unique_and_links_resolve(self):
        html = (Path(__file__).resolve().parents[1]/"docs/lab.html").read_text(encoding="utf-8")
        ids = re.findall(r'\bid="([^"]+)"', html)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertFalse(set(re.findall(r'href="#([^"]+)"', html))-set(ids))

    def test_packing_uses_thirteen_bits_without_changing_reference_pairs(self):
        peaks = np.array([[4, 0], [4, 44], [15, 240], [205, 4], [212, 7]])
        items = pack(peaks, MAX_TRACKS-1)
        self.assertEqual(sorted((int(v)>>SHIFT, int(v)&4095) for v in items),
                         sorted(fp._generate_hashes(peaks)))
        self.assertTrue(all((int(v)>>TIME_BITS)&8191 == 8191 for v in items))
        with self.assertRaises(ValueError):
            pack(peaks, MAX_TRACKS)

    def test_density_caps_and_silence(self):
        noise = np.random.default_rng(1).standard_normal(RATE).astype(np.float32)
        for quota, peaks in zip(QUOTAS, landmarks(noise), strict=True):
            bins = peaks[:, 0]*fp.FINGERPRINT_HOP_LENGTH*4//RATE
            self.assertLessEqual(np.bincount(bins).max(), quota)
        self.assertFalse(any(len(p) for p in landmarks(np.zeros(RATE))))

    def test_blocks_preserve_duplicates_and_distinguish_repetition_from_collision(self):
        rows = [(2, 17, 4), (2, 17, 4), (2, 17, 8), (2, 7999, 2), (3, 17, 9), (3, 17, 9)]
        query = [(1, 0), (2, 3), (2, 3), (4, 9), (3, 8)]
        data = np.array([entry(*v) for v in rows], dtype=np.uint64)
        keys = np.array([entry(k, 0, t) for k, t in query], dtype=np.uint64)
        self.assertEqual(count_keys(data), (2, 1))
        reference = Counter((i, t-a) for k, i, t in rows for q, a in query if k == q)
        for block in (1, 3, 4, 50):
            ids, scores, _, _ = lookup(data, keys, block)
            self.assertEqual(dict(zip(ids, scores)), {17: reference[17, 1], 7999: reference[7999, -1]})

    def test_exclusion_and_ties(self):
        tracks = np.arange(3)
        for scores, expected in [([8, 7, 6], ("correct", True)), ([8, 7, 7], ("correct", False)),
                                 ([4, 4, 1], ("missed", False)), ([5, 5, 1], ("missed", True)),
                                 ([4, 5, 1], ("wrong", True))]:
            self.assertEqual(judge(tracks, np.array(scores), 0, 3), expected)

    @unittest.skipUnless(find_spec("fastapi"), "Install lab dependencies")
    def test_report_rejects_paths_and_invalid_postings(self):
        from collision_report import CollisionReport
        data = np.array([entry(k, i, k+5) for k in range(8) for i in range(2)], dtype=np.uint64)
        keys = np.array([entry(k, 0, k) for k in range(8)], dtype=np.uint64)
        demo = trace(data, keys, np.arange(0, 16, 2), np.full(8, 2), ["a", "b"], 0, 2560)
        outcomes = dict(correct=SAMPLE, falseAccept=0)
        groups = [dict(size=n, indexed=n, postings=n*2, clean=outcomes, noise=outcomes)
                  for n in (*SIZES, 1000)]
        report = dict(version=VERSION, sample=SAMPLE, total=1000, statuses=dict(ok=1000), demo=demo,
                      densities=[dict(quota=q, distinct=100, shared=20, peaks=1000, sizes=groups)
                                 for q in QUOTAS])

        def check():
            return CollisionReport.model_validate_json(json.dumps(report)).checked()

        self.assertEqual(check()["sample"], SAMPLE)
        demo["names"][1] = "../b"
        with self.assertRaises(ValueError):
            check()
        demo["names"][1] = "b"
        demo["rows"][0]["hits"][1][0] = 9
        with self.assertRaises(ValueError):
            check()
