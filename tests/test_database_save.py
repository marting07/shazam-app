import os
import pickle
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fingerprint import FingerprintDB


class DatabaseSaveTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.destination = self.root / "fingerprints.pkl"
        self.db = FingerprintDB()
        self.db.hash_table = {123: [(0, 5)]}
        self.db.metadata = {0: {"title": "Example", "filename": "example.wav"}}
        self.db._next_track_id = 1

    def assert_database_equal(self, loaded):
        self.assertEqual(loaded.hash_table, self.db.hash_table)
        self.assertEqual(loaded.metadata, self.db.metadata)
        self.assertEqual(loaded._next_track_id, self.db._next_track_id)

    def assert_no_temporary_files(self):
        expected = [self.destination] if self.destination.exists() else []
        self.assertEqual(list(self.root.iterdir()), expected)

    def test_new_database_round_trip(self):
        self.db.save(self.destination)
        self.assert_database_equal(FingerprintDB.load(self.destination))
        self.assert_no_temporary_files()

    def test_successful_overwrite(self):
        self.db.save(self.destination)
        self.db.metadata[0]["title"] = "Updated"
        self.db.save(self.destination)
        self.assert_database_equal(FingerprintDB.load(self.destination))
        self.assert_no_temporary_files()

    def test_replacement_publishes_complete_file_from_same_directory(self):
        self.db.save(self.destination)
        original = self.destination.read_bytes()
        self.db.metadata[0]["title"] = "Updated"
        replace = os.replace

        def inspect_and_replace(source, destination):
            self.assertEqual(Path(source).parent, self.root)
            self.assertEqual(Path(destination), self.destination)
            self.assertEqual(self.destination.read_bytes(), original)
            self.assert_database_equal(FingerprintDB.load(source))
            replace(source, destination)

        with patch("fingerprint.os.replace", side_effect=inspect_and_replace) as mocked:
            self.db.save(self.destination)
            mocked.assert_called_once()

        self.assert_database_equal(FingerprintDB.load(self.destination))
        self.assert_no_temporary_files()

    def test_partial_serialization_failure_preserves_existing_database(self):
        self.db.save(self.destination)
        original = self.destination.read_bytes()

        def fail_after_write(payload, stream):
            stream.write(b"partial pickle")
            raise OSError("simulated disk failure")

        with patch("fingerprint.pickle.dump", side_effect=fail_after_write):
            with self.assertRaisesRegex(OSError, "simulated disk failure"):
                self.db.save(self.destination)

        self.assertEqual(self.destination.read_bytes(), original)
        self.assert_database_equal(FingerprintDB.load(self.destination))
        self.assert_no_temporary_files()

    def test_failed_new_save_does_not_publish_partial_database(self):
        def fail_after_write(payload, stream):
            stream.write(b"partial pickle")
            raise OSError("simulated disk failure")

        with patch("fingerprint.pickle.dump", side_effect=fail_after_write):
            with self.assertRaises(OSError):
                self.db.save(self.destination)

        self.assertFalse(self.destination.exists())
        self.assert_no_temporary_files()

    def test_payload_failure_after_header_preserves_existing_database(self):
        self.db.save(self.destination)
        original = self.destination.read_bytes()
        dump = pickle.dump

        def fail_on_payload(payload, stream):
            if "hash_table" in payload:
                stream.write(b"partial index")
                raise OSError("payload failed")
            dump(payload, stream)

        with patch("fingerprint.pickle.dump", side_effect=fail_on_payload):
            with self.assertRaisesRegex(OSError, "payload failed"):
                self.db.save(self.destination)

        self.assertEqual(self.destination.read_bytes(), original)
        self.assert_database_equal(FingerprintDB.load(self.destination))
        self.assert_no_temporary_files()

    def test_fsync_failure_preserves_existing_database(self):
        self.db.save(self.destination)
        original = self.destination.read_bytes()
        with patch("fingerprint.os.fsync", side_effect=OSError("flush failed")):
            with self.assertRaisesRegex(OSError, "flush failed"):
                self.db.save(self.destination)

        self.assertEqual(self.destination.read_bytes(), original)
        self.assert_no_temporary_files()

    def test_replace_failure_preserves_existing_database(self):
        self.db.save(self.destination)
        original = self.destination.read_bytes()
        with patch("fingerprint.os.replace", side_effect=OSError("replace failed")):
            with self.assertRaisesRegex(OSError, "replace failed"):
                self.db.save(self.destination)

        self.assertEqual(self.destination.read_bytes(), original)
        self.assert_no_temporary_files()

    def test_keyboard_interrupt_preserves_existing_database(self):
        self.db.save(self.destination)
        original = self.destination.read_bytes()
        with patch("fingerprint.pickle.dump", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.db.save(self.destination)

        self.assertEqual(self.destination.read_bytes(), original)
        self.assert_no_temporary_files()

    def test_legacy_pickle_requires_rebuild_after_hash_format_change(self):
        with self.destination.open("wb") as stream:
            pickle.dump({
                "hash_table": self.db.hash_table,
                "metadata": self.db.metadata,
                "_next_track_id": self.db._next_track_id,
            }, stream)

        with self.assertRaisesRegex(ValueError, "[Rr]ebuild"):
            FingerprintDB.load(self.destination)


if __name__ == "__main__":
    unittest.main()
