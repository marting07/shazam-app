import unittest

import numpy as np

import fingerprint as fp
from lab_live import LiveCatalog, MAX_SAMPLES, RATE, STEP, pcm_samples, reference_slice


class LiveTests(unittest.TestCase):
    def test_pcm_accepts_complete_half_seconds_only(self):
        for size in (0, 1, STEP, STEP * 2 + 1, 2 * MAX_SAMPLES + 2):
            with self.subTest(size=size), self.assertRaises(ValueError):
                pcm_samples(bytes(size))
        data = np.zeros(MAX_SAMPLES, dtype="<i2")
        data[:2] = [-32768, 16384]
        query = pcm_samples(data.tobytes())
        self.assertEqual(query.dtype, np.float32)
        self.assertEqual(query.shape, (MAX_SAMPLES,))
        np.testing.assert_array_equal(query[:2], [-1, .5])

    def test_reference_covers_selected_start_and_short_demo(self):
        audio = np.zeros(60 * RATE, dtype=np.float32)
        excerpt, left = reference_slice(audio, 58 * RATE)
        self.assertEqual(left, 30 * RATE)
        self.assertEqual(len(excerpt), 30 * RATE)
        catalog = LiveCatalog([("silent", excerpt, left)], 58 * RATE)
        self.assertEqual(len(catalog.demo), 2 * RATE)
        data = catalog.analyze(catalog.demo)
        self.assertEqual(data["scores"], [0])
        self.assertIsNone(data["leader"])
        self.assertIsNone(data["offset"])
        self.assertFalse(data["histogram"])
        self.assertFalse(data["peaks"])

    def test_prefix_scores_match_engine_without_double_counting(self):
        rng = np.random.default_rng(54)
        tracks = [(str(i), rng.normal(0, .06, 2*RATE).astype(np.float32), 0) for i in range(2)]
        start = fp.FINGERPRINT_HOP_LENGTH * 23
        catalog = LiveCatalog(tracks, start)
        for size in (STEP, 2*STEP, STEP):
            query = catalog.demo[:size]
            data = catalog.analyze(query)
            self.assertEqual(data["leader"], 0)
            self.assertEqual(data["offset"], 23)
            peaks = fp._compute_constellation_map(query, RATE)
            scores = catalog.db._score_tracks(fp._generate_hashes(peaks))
            self.assertEqual(data["scores"], [scores.get(i, 0) for i in range(2)])
            self.assertEqual(max(dict(data["histogram"]).values()), scores[0])
            self.assertLessEqual(len(data["peaks"]), 3000)
            self.assertNotIn("audio", data)
