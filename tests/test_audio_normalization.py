import random
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from scipy.io import wavfile

from evaluate_dataset import make_query_clip, to_mono_float32
from fingerprint import FingerprintDB


class AudioNormalizationTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "audio.wav"
        self.channels = np.array([
            [-1.0, -0.5],
            [0.25, 0.75],
            [0.0, 0.0],
            [0.5, -0.5],
        ], dtype=np.float32)
        self.expected = np.array([-0.75, 0.5, 0.0, 0.0], dtype=np.float32)

    def integer_formats(self):
        for dtype, scale in ((np.int16, 32768), (np.int32, 2147483648)):
            yield dtype, (self.channels.astype(np.float64) * scale).astype(dtype)

    def assert_normalized(self, actual):
        self.assertEqual(actual.dtype, np.float32)
        self.assertEqual(actual.ndim, 1)
        np.testing.assert_array_equal(actual, self.expected)

    def test_evaluator_normalizes_integer_stereo(self):
        for dtype, audio in self.integer_formats():
            with self.subTest(dtype=dtype):
                self.assert_normalized(to_mono_float32(audio))

    def test_query_loader_normalizes_integer_stereo(self):
        for dtype, audio in self.integer_formats():
            with self.subTest(dtype=dtype):
                wavfile.write(self.path, 44100, audio)
                sr, actual = FingerprintDB._load_audio_mono_float32(self.path)
                self.assertEqual(sr, 44100)
                self.assert_normalized(actual)

    def test_indexer_receives_normalized_integer_stereo(self):
        for dtype, audio in self.integer_formats():
            with self.subTest(dtype=dtype):
                wavfile.write(self.path, 44100, audio)
                with patch("fingerprint._compute_constellation_map",
                           return_value=np.empty((0, 2), dtype=np.int64)) as compute:
                    FingerprintDB().add_track(str(self.path))
                self.assert_normalized(compute.call_args.args[0])
                self.assertEqual(compute.call_args.args[1], 44100)

    def test_recognition_paths_receive_normalized_integer_stereo(self):
        for dtype, audio in self.integer_formats():
            for method in ("recognise", "recognise_topk"):
                with self.subTest(dtype=dtype, method=method):
                    wavfile.write(self.path, 44100, audio)
                    with patch("fingerprint._compute_constellation_map",
                               return_value=np.empty((0, 2), dtype=np.int64)) as compute:
                        getattr(FingerprintDB(), method)(str(self.path))
                    self.assert_normalized(compute.call_args.args[0])

    def test_integer_stereo_query_clips_preserve_amplitude(self):
        for dtype, audio in self.integer_formats():
            with self.subTest(dtype=dtype):
                wavfile.write(self.path, 44100, audio)
                query = Path(make_query_clip(str(self.path), 1, random.Random(42)))
                self.addCleanup(query.unlink, missing_ok=True)
                sr, actual = wavfile.read(query)
                self.assertEqual(sr, 44100)
                self.assertEqual(actual.dtype, np.int16)
                np.testing.assert_array_equal(actual, (self.expected * 32767).astype(np.int16))

    def test_integer_mono_behavior_is_unchanged(self):
        for dtype, stereo in self.integer_formats():
            with self.subTest(dtype=dtype):
                mono = stereo[:, 0]
                self.assertEqual(to_mono_float32(mono).dtype, np.float32)
                np.testing.assert_array_equal(to_mono_float32(mono), self.channels[:, 0])
                wavfile.write(self.path, 44100, mono)
                _, actual = FingerprintDB._load_audio_mono_float32(self.path)
                np.testing.assert_array_equal(actual, self.channels[:, 0])

    def test_float_audio_is_not_integer_scaled(self):
        for dtype in (np.float32, np.float64):
            with self.subTest(dtype=dtype):
                self.assert_normalized(to_mono_float32(self.channels.astype(dtype)))
                mono = self.channels[:, 0].astype(dtype)
                np.testing.assert_array_equal(to_mono_float32(mono), self.channels[:, 0])

    def test_conversion_does_not_modify_input(self):
        for dtype, audio in self.integer_formats():
            with self.subTest(dtype=dtype):
                original = audio.copy()
                to_mono_float32(audio)
                np.testing.assert_array_equal(audio, original)


if __name__ == "__main__":
    unittest.main()
