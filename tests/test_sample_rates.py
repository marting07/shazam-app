import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from scipy.io import wavfile
from scipy.signal import resample_poly

from fingerprint import FingerprintDB


class SampleRateTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)

    def write_signal(self, rate, filename="audio.wav", seconds=4):
        t = np.arange(seconds * rate) / rate
        signal = (
            0.3 * np.sin(2 * np.pi * (300 * t + 150 * t ** 2))
            + 0.2 * np.sin(2 * np.pi * (1400 * t - 50 * t ** 2))
            + 0.1 * np.sin(2 * np.pi * 2200 * t)
        )
        audio = (signal * 32767).astype(np.int16)
        path = self.root / filename
        wavfile.write(path, rate, audio)
        return path, audio

    def test_native_rate_samples_are_bit_identical(self):
        path, audio = self.write_signal(44100)
        sr, actual = FingerprintDB._load_audio_mono_float32(path)
        self.assertEqual(sr, 44100)
        np.testing.assert_array_equal(actual, audio.astype(np.float32) / 32768.0)

    def test_loader_preserves_duration_at_canonical_rate(self):
        for rate in (8000, 16000, 22050, 48000):
            with self.subTest(rate=rate):
                path, _ = self.write_signal(rate, seconds=1)
                sr, actual = FingerprintDB._load_audio_mono_float32(path)
                self.assertEqual(sr, 44100)
                self.assertEqual(len(actual), 44100)
                self.assertEqual(actual.ndim, 1)
                self.assertEqual(actual.dtype, np.float32)
                self.assertTrue(np.isfinite(actual).all())

    def test_stereo_is_normalized_before_resampling(self):
        _, audio = self.write_signal(48000, seconds=1)
        stereo = np.stack((audio, audio // 2), axis=1)
        path = self.root / "stereo.wav"
        wavfile.write(path, 48000, stereo)
        sr, actual = FingerprintDB._load_audio_mono_float32(path)
        expected = resample_poly((stereo.astype(np.float32) / 32768.0).mean(axis=1), 147, 160)
        self.assertEqual(sr, 44100)
        np.testing.assert_array_equal(actual, expected)

    def test_indexer_and_both_query_paths_use_canonical_rate(self):
        path, _ = self.write_signal(48000, seconds=1)
        for method in ("add_track", "recognise", "recognise_topk"):
            with self.subTest(method=method):
                with patch("fingerprint._compute_constellation_map",
                           return_value=np.empty((0, 2), dtype=np.int64)) as compute:
                    getattr(FingerprintDB(), method)(str(path))
                audio, sr = compute.call_args.args
                self.assertEqual(sr, 44100)
                self.assertEqual(len(audio), 44100)

    def test_invalid_sample_rate_is_rejected(self):
        for rate in (0, -1):
            with self.subTest(rate=rate):
                with patch("fingerprint.wavfile.read",
                           return_value=(rate, np.zeros(10, dtype=np.int16))):
                    with self.assertRaisesRegex(ValueError, "sample rate"):
                        FingerprintDB._load_audio_mono_float32("unused.wav")

    def test_different_rate_queries_recognize_native_rate_track(self):
        path, _ = self.write_signal(44100, "reference.wav")
        db = FingerprintDB()
        db.add_track(str(path))
        for rate in (8000, 16000, 22050, 48000):
            with self.subTest(rate=rate):
                path, audio = self.write_signal(rate, f"query_{rate}.wav")
                wavfile.write(path, rate, audio[rate:3 * rate])
                track, score = db.recognise(str(path))
                self.assertEqual(track, 0)
                self.assertGreaterEqual(score, 50)
                self.assertEqual(db.recognise_topk(str(path))[0], (track, score))

    def test_different_rate_index_recognizes_native_rate_query(self):
        reference, _ = self.write_signal(48000, "reference.wav")
        db = FingerprintDB()
        db.add_track(str(reference))
        query, audio = self.write_signal(44100, "query.wav")
        wavfile.write(query, 44100, audio[44100:3 * 44100])
        track, score = db.recognise(str(query))
        self.assertEqual(track, 0)
        self.assertGreaterEqual(score, 50)


if __name__ == "__main__":
    unittest.main()
