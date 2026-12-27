import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from explore_constellations import analyse, main, trace_candidate
from fingerprint import FingerprintDB


class ConstellationTests(unittest.TestCase):
    def test_output_cannot_overwrite_template_through_symlink(self):
        template = Path(__file__).resolve().parents[1] / "docs/constellations.template.html"
        with tempfile.TemporaryDirectory() as folder:
            link = Path(folder) / "viewer.html"
            link.symlink_to(template)
            argv = ["explore_constellations.py", "a.wav", "b.wav", "--output", str(link)]
            with patch("sys.argv", argv), patch("sys.stderr"), self.assertRaises(SystemExit):
                main()

    def test_histogram_preserves_repeated_coordinates_and_negative_offsets(self):
        db = FingerprintDB()
        db.hash_table = {101: [(0, 4), (1, 5), (0, 7)], 102: [(0, 4)]}
        hashes = [(101, 6), (102, 6)]
        result = trace_candidate(db, hashes, 0)
        self.assertEqual(result["dots"], [[6, 4, 2], [6, 7, 1]])
        self.assertEqual(result["hist"], [(-2, 2), (1, 1)])
        self.assertEqual(result["hist"][0][1], db._score_tracks(hashes)[0])

    def test_silence_has_no_anchors_or_votes(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "silence.wav"
            wavfile.write(path, 44100, np.zeros(44100, dtype=np.int16))
            result = analyse(path, [path])
        self.assertEqual(result["peaks"], [])
        self.assertEqual(result["hashes"], [])
        self.assertEqual(result["tracks"][0]["hist"], [])
        self.assertEqual(result["tracks"][0]["score"], 0)
        self.assertEqual(result["lessons"]["stft"]["max"], 0)
        self.assertEqual(result["lessons"]["commonPeaks"], 0)
        self.assertEqual(result["manual"]["pixels"], result["pixels"])

    def test_different_manual_peaks_recompute_pairs_and_votes(self):
        path = Path(__file__).resolve().parents[1] / "music_db" / "song_a.wav"
        with patch("educational_dsp.local_peaks", return_value=[]):
            result = analyse(path, [path])
        self.assertGreater(result["tracks"][0]["score"], 0)
        self.assertEqual(result["manual"]["tracks"][0]["score"], 0)
        self.assertEqual(result["manual"]["hashes"], [])
        self.assertEqual(result["lessons"]["commonHashes"], 0)
        self.assertLess(result["lessons"]["fftVsDft"], 1e-10)
        self.assertEqual(len(result["lessons"]["stft"]["perFrame"]), result["frames"])

    def test_each_pair_links_real_peaks_and_votes_match_recognition(self):
        path = Path(__file__).resolve().parents[1] / "music_db" / "song_a.wav"
        result = analyse(path, [path])
        coords = set(map(tuple, result["peaks"]))
        self.assertTrue(result["hashes"])
        for token, time in result["hashes"]:
            self.assertIn((time, token >> 24), coords)
            self.assertIn((time + (token & 4095), (token >> 12) & 4095), coords)
            self.assertIn(time, result["tracks"][0]["hits"][str(token)])
        db = FingerprintDB()
        db.add_track(str(path))
        offset, votes = result["tracks"][0]["hist"][0]
        self.assertEqual(offset, 0)
        self.assertEqual(votes, db.recognise(str(path))[1])
