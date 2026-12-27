"""
fingerprint.py
================

This module implements a simple audio fingerprinting system inspired by
the Shazam algorithm.  The implementation follows the high‑level
description in Avery Li‑Chun Wang's paper on Shazam's industrial
strength audio search algorithm (https://doi.org/10.5281/zenodo.1416340).
It does not depend on any specialised audio fingerprinting libraries.

The core idea is to transform audio into a constellation map of
time–frequency peaks, then generate robust hash tokens by pairing
these peaks.  Each hash encodes two frequencies and the time
difference between them.  When querying, matching
hashes between an unknown sample and a database of known tracks
produce a scatterplot of time offsets; a significant cluster of
offsets implies a match.

Usage:

  from fingerprint import FingerprintDB

  db = FingerprintDB()
  db.add_track("/path/to/song.wav", metadata={...})
  db.save("fingerprints.pkl")

  # later, load the database and recognise a sample
  db = FingerprintDB.load("fingerprints.pkl")
  track_id, score = db.recognise("/path/to/sample.wav")
  print(db.metadata[track_id], score)

This code is designed to be educational rather than maximally
optimised.  It trades performance for clarity and readability.
"""

from __future__ import annotations

import os
import pickle
import tempfile
from math import gcd
from typing import BinaryIO
import numpy as np
from scipy.io import wavfile
from scipy.signal import resample_poly, stft
from scipy.ndimage import maximum_filter, generate_binary_structure, binary_erosion


FINGERPRINT_SAMPLE_RATE = 44100
FINGERPRINT_WINDOW_SIZE = 4096
FINGERPRINT_HOP_LENGTH = 512
FINGERPRINT_FAN_VALUE = 10
FINGERPRINT_AMP_MIN = -50
HASH_MIN_TIME_DELTA = 0
HASH_MAX_TIME_DELTA = 200
HASH_FREQUENCY_BITS = 12
HASH_TIME_DELTA_BITS = 12
DB_MAGIC = b"MINISHAZAM_DB\n"
DB_FORMAT_VERSION = 2


def _fingerprint_config() -> dict[str, int]:
    return {
        "sample_rate": FINGERPRINT_SAMPLE_RATE,
        "window_size": FINGERPRINT_WINDOW_SIZE,
        "hop_length": FINGERPRINT_HOP_LENGTH,
        "fan_value": FINGERPRINT_FAN_VALUE,
        "amp_min": FINGERPRINT_AMP_MIN,
        "min_time_delta": HASH_MIN_TIME_DELTA,
        "max_time_delta": HASH_MAX_TIME_DELTA,
        "frequency_bits": HASH_FREQUENCY_BITS,
        "time_delta_bits": HASH_TIME_DELTA_BITS,
    }


def to_mono_float32(audio: np.ndarray) -> np.ndarray:
    """Scale PCM16/PCM32 samples and mix channels into mono float32."""
    # Mixing integer channels first loses the dtype needed for PCM scaling.
    if audio.dtype == np.int16:
        audio = audio.astype(np.float32) / 32768.0
    elif audio.dtype == np.int32:
        audio = audio.astype(np.float32) / 2147483648.0
    else:
        audio = audio.astype(np.float32)
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    return audio


def _compute_constellation_map(
    audio: np.ndarray,
    sr: int,
    window_size: int = FINGERPRINT_WINDOW_SIZE,
    hop_length: int = FINGERPRINT_HOP_LENGTH,
    fan_value: int = FINGERPRINT_FAN_VALUE,
    amp_min: float = FINGERPRINT_AMP_MIN
) -> np.ndarray:
    """
    Compute a sparse constellation map of spectrogram peaks.

    Parameters
    ----------
    audio : np.ndarray
        1‑D numpy array containing the mono audio signal.
    sr : int
        Sample rate of the audio signal.
    window_size : int
        Size of the FFT window for the short‑time Fourier transform.
    hop_length : int
        Hop length between successive FFT windows.
    fan_value : int
        Unused here but kept for API compatibility; pairing uses this later.
    amp_min : float
        Minimum amplitude (in dB) for a peak to be considered.

    Returns
    -------
    peaks : np.ndarray of shape (N, 2)
        Array of time‑frequency peak coordinates.  Each row is
        (time_index, frequency_index).
    """
    # Compute the magnitude spectrogram
    _, _, Zxx = stft(audio, fs=sr, nperseg=window_size, noverlap=window_size - hop_length)
    magnitude = np.abs(Zxx)
    # Convert to decibels
    mags_db = 20 * np.log10(magnitude + 1e-10)

    # Use a neighbourhood structure to detect local maxima.  A peak is a point
    # that is greater than all other points in its neighbourhood.  This
    # approach follows the description of selecting spectrogram peaks as
    # candidate features.
    struct = generate_binary_structure(2, 2)
    neighbourhood = maximum_filter(mags_db, footprint=struct) == mags_db
    # Apply a threshold to remove low‑energy points
    threshold = mags_db > amp_min
    local_max = neighbourhood & threshold
    # Erode the peak mask to sharpen the peaks
    eroded = binary_erosion(local_max, structure=struct)
    peaks_mask = local_max ^ eroded

    # Get peak indices
    freq_idx, time_idx = np.where(peaks_mask)
    peaks = np.stack((time_idx, freq_idx), axis=-1)
    return peaks


def _generate_hashes(
    peaks: np.ndarray,
    fan_value: int = FINGERPRINT_FAN_VALUE,
    min_time_delta: int = HASH_MIN_TIME_DELTA,
    max_time_delta: int = HASH_MAX_TIME_DELTA
) -> list[tuple[int, int]]:
    """
    Generate hash tokens from a constellation map.

    For each peak (anchor point), pair it with up to `fan_value`
    neighbouring peaks ahead in time within [min_time_delta, max_time_delta] bins.
    Each pair yields a hash composed of (f1, f2, dt), where f1 and f2 are
    frequency bin indices and dt is the difference in time bins.

    Parameters
    ----------
    peaks : np.ndarray of shape (N, 2)
        Sorted array of (time_index, frequency_index) pairs.
    fan_value : int
        Number of pairs to form for each anchor point.
    min_time_delta : int
        Minimum time difference between anchor and target peaks (in bins).
    max_time_delta : int
        Maximum time difference between anchor and target peaks (in bins).

    Returns
    -------
    hashes : list of tuples (hash_val, offset)
        Each element contains a 36-bit integer hash and the time index of
        the anchor peak.  The offset is used later to align matches.
    """
    if not 0 <= min_time_delta <= max_time_delta < (1 << HASH_TIME_DELTA_BITS):
        raise ValueError("Time delta limits must satisfy 0 <= min <= max <= 4095.")
    if np.any(peaks[:, 1] < 0) or np.any(peaks[:, 1] >= (1 << HASH_FREQUENCY_BITS)):
        raise ValueError("Peak frequency bins must be in the range 0..4095.")
    # Sort peaks by time to ensure monotonic order for pairing
    peaks = peaks[np.argsort(peaks[:, 0])]
    hashes: list[tuple[int, int]] = []
    # For each anchor point, pair with subsequent points within the target zone
    for i in range(len(peaks)):
        anchor_time, anchor_freq = peaks[i]
        # Consider candidate points ahead in time
        for j in range(1, fan_value + 1):
            if i + j >= len(peaks):
                break
            target_time, target_freq = peaks[i + j]
            dt = target_time - anchor_time
            if dt < min_time_delta:
                continue
            if dt > max_time_delta:
                break
            # Twelve bits preserve all 2049 bins from the default FFT, including Nyquist.
            hash_val = (
                int(anchor_freq) << (HASH_FREQUENCY_BITS + HASH_TIME_DELTA_BITS)
                | int(target_freq) << HASH_TIME_DELTA_BITS
                | int(dt)
            )
            hashes.append((hash_val, int(anchor_time)))
    return hashes


class FingerprintDB:
    """
    Simple in‑memory fingerprint database.

    The database holds a mapping from hash tokens to lists of (track_id, offset)
    pairs and a metadata dictionary containing user‑provided metadata for each
    track.  When adding a track, its constellation map and hashes are computed
    and inserted into the index.  During recognition, the index is queried
    against an unknown sample to accumulate offset votes per track as described
    in the Shazam paper.
    """

    def __init__(self):
        self.hash_table: dict[int, list[tuple[int, int]]] = {}
        self.metadata: dict[int, dict] = {}
        self._next_track_id = 0

    def add_track(self, filepath: str, metadata: dict | None = None) -> int:
        """
        Add an audio track to the fingerprint database.

        Parameters
        ----------
        filepath : str
            Path to the audio file (WAV format) to add.
        metadata : dict, optional
            Arbitrary metadata about the track (e.g. title, artist, album).  If
            omitted, a default metadata dict containing the filename will be
            stored.

        Returns
        -------
        track_id : int
            Internal identifier assigned to the new track.
        """
        track_id = self._next_track_id
        self._next_track_id += 1
        sr, audio = self._load_audio_mono_float32(filepath)
        # Compute constellation map
        peaks = _compute_constellation_map(audio, sr)
        # Generate hashes
        hashes = _generate_hashes(peaks)
        # Insert into hash table
        for h, offset in hashes:
            self.hash_table.setdefault(h, []).append((track_id, offset))
        # Store metadata
        if metadata is None:
            metadata = {"title": os.path.basename(filepath)}
        self.metadata[track_id] = metadata
        return track_id

    @staticmethod
    def _load_audio_mono_float32(filepath: str | BinaryIO) -> tuple[int, np.ndarray]:
        """
        Load WAV audio as mono float32 at the fingerprint sample rate.
        """
        sr, audio = wavfile.read(filepath)
        if sr <= 0:
            raise ValueError("WAV sample rate must be positive.")
        audio = to_mono_float32(audio)
        if sr != FINGERPRINT_SAMPLE_RATE:
            # A reduced ratio avoids unnecessarily large resampling filters.
            divisor = gcd(sr, FINGERPRINT_SAMPLE_RATE)
            audio = resample_poly(
                audio, FINGERPRINT_SAMPLE_RATE // divisor, sr // divisor
            )
        return FINGERPRINT_SAMPLE_RATE, audio

    def _score_tracks(self, hashes: list[tuple[int, int]]) -> dict[int, int]:
        """
        Score candidate tracks from query hashes.

        Returns a mapping of track_id -> best offset-cluster score.
        """
        votes: dict[int, dict[int, int]] = {}
        for h, offset in hashes:
            matches = self.hash_table.get(h)
            if not matches:
                continue
            for track_id, db_offset in matches:
                dt = db_offset - offset
                votes.setdefault(track_id, {}).setdefault(dt, 0)
                votes[track_id][dt] += 1

        return {
            track_id: max(offsets.values())
            for track_id, offsets in votes.items()
            if offsets
        }

    def recognise(self, filepath: str | BinaryIO) -> tuple[int | None, int]:
        """
        Recognise an unknown audio sample.

        This function fingerprints the sample and queries the database to
        accumulate offset votes per candidate track.  The track with the
        largest cluster of consistent offsets is returned along with its score
        (the number of matching hashes in the largest offset bin).

        Parameters
        ----------
        filepath : str
            Path to the audio file (WAV format) to identify.

        Returns
        -------
        track_id : int or None
            The identified track ID, or None if no significant match was found.
        best_score : int
            The highest number of aligned matching hashes for the identified track.
        """
        sr, audio = self._load_audio_mono_float32(filepath)
        peaks = _compute_constellation_map(audio, sr)
        hashes = _generate_hashes(peaks)
        scored = self._score_tracks(hashes)
        if not scored:
            return None, 0
        best_track = max(scored.items(), key=lambda item: item[1])[0]
        return best_track, scored[best_track]

    def recognise_topk(self, filepath: str, k: int = 5) -> list[tuple[int, int]]:
        """
        Recognise an unknown sample and return the top-k candidates.

        Parameters
        ----------
        filepath : str or binary stream
            WAV path or seekable WAV stream to identify.
        k : int
            Number of ranked candidates to return.

        Returns
        -------
        list of (track_id, score)
            Sorted descending by score, then track_id for determinism.
        """
        if k <= 0:
            return []
        sr, audio = self._load_audio_mono_float32(filepath)
        peaks = _compute_constellation_map(audio, sr)
        hashes = _generate_hashes(peaks)
        scored = self._score_tracks(hashes)
        ranked = sorted(scored.items(), key=lambda item: (-item[1], item[0]))
        return ranked[:k]

    def save(self, filename: str) -> None:
        """
        Save using an atomic replacement, preserving the old DB on failure.
        """
        destination = os.path.abspath(filename)
        temporary_path = None
        try:
            # Keep the temporary file on the same filesystem for atomic replace.
            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=os.path.dirname(destination),
                prefix=f".{os.path.basename(destination)}.",
                suffix=".tmp",
                delete=False,
            ) as f:
                temporary_path = f.name
                f.write(DB_MAGIC)
                pickle.dump({
                    'format_version': DB_FORMAT_VERSION,
                    'fingerprint_config': _fingerprint_config(),
                }, f)
                pickle.dump({
                    'hash_table': self.hash_table,
                    'metadata': self.metadata,
                    '_next_track_id': self._next_track_id,
                }, f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temporary_path, destination)
        finally:
            if temporary_path is not None:
                try:
                    os.unlink(temporary_path)
                except FileNotFoundError:
                    pass

    @classmethod
    def load(cls, filename: str) -> FingerprintDB:
        """
        Load a trusted, compatible database; reject legacy indexes before loading them.
        """
        rebuild = "Rebuild from WAV files with build_db.py using a new output path."
        with open(filename, "rb") as f:
            if f.read(len(DB_MAGIC)) != DB_MAGIC:
                raise ValueError(f"Incompatible database format (legacy or unrecognized). {rebuild}")
            try:
                header = _IndexReader(f).load()
            except (EOFError, pickle.UnpicklingError, ValueError, OverflowError) as exc:
                raise ValueError(f"Invalid database header. {rebuild}") from exc
            if (
                not isinstance(header, dict)
                or type(header.get('format_version')) is not int
                or header['format_version'] != DB_FORMAT_VERSION
            ):
                raise ValueError(f"Unsupported database format version. {rebuild}")
            if header.get('fingerprint_config') != _fingerprint_config():
                raise ValueError(f"Incompatible fingerprint configuration. {rebuild}")
            try:
                data = _IndexReader(f).load()
            except (EOFError, pickle.UnpicklingError, ValueError, OverflowError) as exc:
                raise ValueError(f"Invalid database payload. {rebuild}") from exc
            if (not isinstance(data, dict)
                    or not isinstance(data.get("hash_table"), dict)
                    or not isinstance(data.get("metadata"), dict)
                    or type(data.get("_next_track_id")) is not int
                    or data["_next_track_id"] < 0
                    or any(type(key) is not int or not isinstance(meta, dict)
                           for key, meta in data["metadata"].items())
                    or f.read(1)):
                raise ValueError(f"Invalid database structure. {rebuild}")
        obj = cls()
        obj.hash_table = data['hash_table']
        obj.metadata = data['metadata']
        obj._next_track_id = data['_next_track_id']
        return obj


class _IndexReader(pickle.Unpickler):
    """Local v2 indexes only need built-in data, never imported Python objects."""

    def find_class(self, module, name):
        raise pickle.UnpicklingError("Global references are forbidden in indexes")
