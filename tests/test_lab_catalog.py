import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
from scipy.io import wavfile

from build_lab_catalog import build, pack, SHIFT, TIME_BITS
import fingerprint as fp
from lab_catalog import Catalog, WIDTH, ZERO
from lab_live import LiveCatalog, RATE


class CatalogTests(unittest.TestCase):
    def test_directory_handles_duplicate_runs_crossing_pages_and_final_page(self):
        catalog = Catalog.__new__(Catalog)
        for n in (1, 2048, 4096, 4100):
            catalog._blocks = None
            keys = np.array([0, 2, 3, 3, 4, 6, 7], dtype=np.int64)
            catalog.index = np.array([2, *([3]*n), 6], dtype=np.uint64) << SHIFT
            lo, hi = catalog._bounds(keys)
            np.testing.assert_array_equal(lo, catalog.index.searchsorted(keys.astype(np.uint64) << SHIFT))
            np.testing.assert_array_equal(hi, catalog.index.searchsorted((keys+1).astype(np.uint64) << SHIFT))
            np.testing.assert_array_equal(catalog._bounds(keys)[1], hi)

    def test_vote_splits_one_run_and_skips_missing_keys_at_boundary(self):
        catalog = Catalog.__new__(Catalog)
        catalog.index = np.zeros(500001, dtype=np.uint64)
        votes = np.zeros((1, WIDTH), dtype=np.int32)
        catalog._vote(votes, np.array([0, 0, 0, 1]), np.array([500001, 0, 0, 2]),
                      np.array([0, 1, 2, 3]))
        self.assertEqual(votes[0, ZERO], 500001)
        self.assertEqual(votes[0, ZERO-3], 1)
        self.assertEqual(votes.sum(), 500002)

    def test_pack_matches_reference_including_repeats_and_bounds(self):
        peaks = np.array([[0, 2048], [0, 100], [0, 100], [200, 1], [201, 20], [201, 20]])
        expected = [(h << SHIFT) | (1023 << TIME_BITS) | t for h, t in fp._generate_hashes(peaks)]
        self.assertCountEqual(pack(peaks, 1023).tolist(), expected)
        self.assertEqual(pack(peaks[:0], 0).size, 0)
        with self.assertRaises(ValueError):
            pack(peaks, 1024)

    def test_packed_scores_equal_original_including_ties_and_negative_offsets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "catalog"
            audio = np.random.default_rng(84).normal(0, 1900, RATE).astype(np.int16)
            db = fp.FingerprintDB()
            for name, wave in (("a", audio), ("b", audio), ("silent", np.zeros_like(audio))):
                path = root / (name + ".wav")
                wavfile.write(path, RATE, wave)
                db.add_track(str(path))
            build(root, folder, expected=3)
            catalog = Catalog(folder)
            self.assertFalse(catalog.index.flags.writeable)
            self.assertEqual(catalog.empty, [2])
            query = [(key, t + 3) for key, hits in db.hash_table.items() for i, t in hits if i == 0]
            query += query[:25] + [(1, 42)]
            expected = db._score_tracks(query)
            result = catalog.search(query, "b")
            self.assertEqual(result["expected"], 1)
            self.assertEqual([c["id"] for c in result["candidates"]], [0, 1])
            self.assertEqual({c["id"]: c["score"] for c in result["candidates"]}, expected)
            self.assertEqual(result["candidates"][0]["offset"], -3)
            for candidate in result["candidates"]:
                peak = (candidate["offset"] - result["profileStart"]) // result["profileStep"]
                self.assertEqual(candidate["profile"][peak], candidate["score"])
                self.assertEqual(max(candidate["profile"]), candidate["score"])
            self.assertEqual(catalog.search([])["candidates"], [])
            clip = fp.to_mono_float32(audio)
            live = LiveCatalog([("a", clip, 0)])
            self.assertNotIn("catalog", live.analyze(clip))
            mic = live.analyze(clip, catalog)["catalog"]
            self.assertIsNone(mic["expected"])
            self.assertEqual(mic["candidates"][0]["score"], live.analyze(clip)["scores"][0])

    def test_reject_incomplete_or_incompatible_index_and_refuse_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wavfile.write(root / "a.wav", RATE, np.zeros(RATE, dtype=np.int16))
            with self.assertRaises(ValueError):
                build(root, root / "out", expected=999)
            with self.assertRaises(FileExistsError):
                build(root, root)
            meta = dict(names=["one"], counts=[1], version=1, config=fp._fingerprint_config())
            (root / "postings.bin").write_bytes(b"")
            for change in ({}, {"config": {}}, {"names": ["../path"]}):
                (root / "manifest.json").write_text(json.dumps(meta | change))
                with self.assertRaises(ValueError):
                    Catalog(root)
