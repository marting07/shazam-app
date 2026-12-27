import pickle
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

import fingerprint
from fingerprint import FingerprintDB, _generate_hashes


class HashPackingTests(unittest.TestCase):
    def token(self, first, second, delta=10):
        peaks = np.array([[0, first], [delta, second]], dtype=np.int64)
        return _generate_hashes(peaks, max_time_delta=4095)[0][0]

    def test_frequencies_separated_by_1024_do_not_alias(self):
        self.assertNotEqual(self.token(100, 200), self.token(1124, 1224))

    def test_all_default_fft_bins_are_distinct_in_each_field(self):
        self.assertEqual(len({self.token(freq, 100) for freq in range(2049)}), 2049)
        self.assertEqual(len({self.token(100, freq) for freq in range(2049)}), 2049)

    def test_frequency_boundaries_and_time_fields_do_not_overlap(self):
        values = (0, 1023, 1024, 2047, 2048, 4095)
        tokens = {self.token(first, second, delta)
                  for first in values for second in values for delta in (0, 1, 4095)}
        self.assertEqual(len(tokens), len(values) ** 2 * 3)
        self.assertEqual(self.token(4095, 4095, 4095), (1 << 36) - 1)
        self.assertIs(type(self.token(2048, 2048)), int)

    def test_out_of_range_frequencies_are_rejected_not_truncated(self):
        for first, second in ((-1, 100), (4096, 100), (100, -1), (100, 4096)):
            with self.subTest(first=first, second=second):
                with self.assertRaisesRegex(ValueError, "frequency"):
                    self.token(first, second)

    def test_out_of_range_time_delta_configuration_is_rejected(self):
        peaks = np.array([[0, 100], [1, 200]], dtype=np.int64)
        for minimum, maximum in ((-1, 200), (0, 4096), (20, 10)):
            with self.subTest(minimum=minimum, maximum=maximum):
                with self.assertRaisesRegex(ValueError, "[Tt]ime delta"):
                    _generate_hashes(peaks, min_time_delta=minimum, max_time_delta=maximum)

    def test_anchor_offset_and_target_zone_are_preserved(self):
        peaks = np.array([[50, 100], [60, 200], [300, 300]], dtype=np.int64)
        hashes = _generate_hashes(peaks)
        self.assertEqual(hashes, [(self.token(100, 200), 50)])


class DatabaseFormatTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "database.pkl"
        self.db = FingerprintDB()
        self.db.hash_table = {123: [(0, 5)]}
        self.db.metadata = {0: {"title": "Example"}}
        self.db._next_track_id = 1

    def read_header(self):
        with self.path.open("rb") as stream:
            self.assertEqual(stream.read(len(fingerprint.DB_MAGIC)), fingerprint.DB_MAGIC)
            return pickle.load(stream)

    def write_header(self, header):
        with self.path.open("wb") as stream:
            stream.write(fingerprint.DB_MAGIC)
            pickle.dump(header, stream)
            # Invalid configuration must be rejected before this payload is read.
            stream.write(b"not a valid pickle payload")

    def test_save_records_format_and_fingerprint_configuration(self):
        self.db.save(self.path)
        header = self.read_header()
        self.assertEqual(header["format_version"], 2)
        self.assertEqual(header["fingerprint_config"]["sample_rate"], 44100)
        self.assertEqual(header["fingerprint_config"]["frequency_bits"], 12)
        self.assertEqual(header["fingerprint_config"]["time_delta_bits"], 12)
        loaded = FingerprintDB.load(self.path)
        self.assertEqual(loaded.hash_table, self.db.hash_table)
        self.assertEqual(loaded.metadata, self.db.metadata)
        self.assertEqual(loaded._next_track_id, self.db._next_track_id)

    def test_legacy_rejected_before_unpickling_large_index(self):
        with self.path.open("wb") as stream:
            pickle.dump({"hash_table": {}, "metadata": {}, "_next_track_id": 0}, stream)
        with patch("fingerprint.pickle.load") as load:
            with self.assertRaisesRegex(ValueError, "[Rr]ebuild"):
                FingerprintDB.load(self.path)
            load.assert_not_called()

    def test_unsupported_versions_are_rejected(self):
        self.db.save(self.path)
        header = self.read_header()
        for version in (None, 1, 3, "2", 2.0):
            with self.subTest(version=version):
                self.write_header({**header, "format_version": version})
                with self.assertRaisesRegex(ValueError, "[Rr]ebuild"):
                    FingerprintDB.load(self.path)

    def test_incompatible_or_missing_configuration_is_rejected(self):
        self.db.save(self.path)
        header = self.read_header()
        for key, value in (("sample_rate", 48000), ("frequency_bits", 10),
                           ("window_size", 2048), ("hop_length", 1024)):
            with self.subTest(key=key):
                config = {**header["fingerprint_config"], key: value}
                self.write_header({**header, "fingerprint_config": config})
                with self.assertRaisesRegex(ValueError, "[Rr]ebuild"):
                    FingerprintDB.load(self.path)
        self.write_header({"format_version": 2})
        with self.assertRaisesRegex(ValueError, "[Rr]ebuild"):
            FingerprintDB.load(self.path)

    def test_corrupt_or_non_mapping_header_is_rejected(self):
        self.path.write_bytes(fingerprint.DB_MAGIC)
        with self.assertRaisesRegex(ValueError, "[Rr]ebuild"):
            FingerprintDB.load(self.path)
        self.write_header([])
        with self.assertRaisesRegex(ValueError, "[Rr]ebuild"):
            FingerprintDB.load(self.path)


if __name__ == "__main__":
    unittest.main()
