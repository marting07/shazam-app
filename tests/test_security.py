from io import BytesIO
from pathlib import Path
import pickle
import random
import tempfile
import unittest
from unittest.mock import Mock, patch

import numpy as np
from scipy.io import wavfile

from app import capture_and_recognise
from evaluate_dataset import build_expected_from_loaded_db
from fingerprint import DB_MAGIC, FingerprintDB


class SecurityTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.file = self.root / "local.pkl"
        self.db = FingerprintDB()

    def test_header_and_payload_refuse_class_references(self):
        for header in (True, False):
            with self.subTest(header=header):
                self.db.save(self.file)
                with self.file.open("r+b") as stream:
                    stream.seek(len(DB_MAGIC))
                    if not header:
                        pickle.load(stream)
                    stream.truncate()
                    pickle.dump(Path("local"), stream)
                with self.assertRaisesRegex(ValueError, "Invalid database"):
                    FingerprintDB.load(self.file)

    def test_invalid_payload_and_trailing_data_rejected(self):
        for suffix in (b"extra data", b""):
            self.db.save(self.file)
            with self.file.open("r+b") as stream:
                if suffix:
                    stream.seek(0, 2)
                    stream.write(suffix)
                else:
                    stream.seek(len(DB_MAGIC))
                    pickle.load(stream)
                    stream.truncate()
                    pickle.dump({"metadata": []}, stream)
            with self.assertRaisesRegex(ValueError, "Invalid database"):
                FingerprintDB.load(self.file)

    def test_metadata_cannot_select_outside_wavs_or_other_files(self):
        music = self.root / "music"
        music.mkdir()
        outside = self.root / "outside.wav"
        outside.touch()
        (music / "link.wav").symlink_to(outside)
        for name in (str(outside), "../outside.wav", "link.wav", "other.txt"):
            self.db.metadata = {0: {"filename": name}}
            with self.subTest(name=name), self.assertRaises(ValueError):
                build_expected_from_loaded_db(self.db, str(music), 10, random.Random(42))

    @patch("app.sd.wait")
    @patch("app.sd.rec")
    def test_capture_recognises_in_memory_without_opening_files(self, rec, wait):
        rec.return_value = np.zeros((220500, 1), dtype=np.float32)
        with patch("builtins.open", side_effect=AssertionError("opened a file")):
            self.assertEqual(capture_and_recognise(self.db), (None, 0))
        wait.assert_called_once()

    @patch("app.sd.wait")
    @patch("app.sd.rec")
    def test_capture_closes_buffer_on_recognition_failure(self, rec, wait):
        rec.return_value = np.array([[-1.2], [0.5], [1.3]], dtype=np.float32)

        def inspect(stream):
            self.assertIsInstance(stream, BytesIO)
            rate, pcm = wavfile.read(stream)
            self.assertEqual(rate, 44100)
            np.testing.assert_array_equal(pcm, [-32767, 16383, 32767])
            raise RuntimeError("recognition failed")

        db = Mock()
        db.recognise.side_effect = inspect
        with self.assertRaisesRegex(RuntimeError, "recognition failed"):
            capture_and_recognise(db)
        self.assertTrue(db.recognise.call_args.args[0].closed)
