"""Stateless, bounded prefix recognition against trusted local references."""

from collections import Counter

import numpy as np

import fingerprint as fp


RATE = fp.FINGERPRINT_SAMPLE_RATE
HOP = fp.FINGERPRINT_HOP_LENGTH
STEP = RATE // 2
MAX_SAMPLES = 5 * RATE
REFERENCE_SIZE = 30 * RATE


def pcm_samples(body):
    if not 0 < len(body) <= 2 * MAX_SAMPLES or len(body) % (2 * STEP):
        raise ValueError("Expected half-second blocks of mono PCM16")
    return fp.to_mono_float32(np.frombuffer(body, dtype="<i2"))


def reference_slice(audio, start=0):
    left = min(start, max(0, len(audio) - REFERENCE_SIZE))
    excerpt = audio[left:left + REFERENCE_SIZE].copy()
    if len(excerpt) < RATE or not np.isfinite(excerpt).all():
        raise ValueError("Invalid live reference")
    return excerpt, left


class LiveCatalog:
    def __init__(self, tracks, start=0):
        self.db = fp.FingerprintDB()
        self.tracks = []
        for track_id, (name, audio, left) in enumerate(tracks):
            peaks = fp._compute_constellation_map(audio, RATE)
            if len(peaks) > 75000:
                raise ValueError("Too many live reference peaks; use a shorter WAV")
            for key, time in fp._generate_hashes(peaks):
                self.db.hash_table.setdefault(key, []).append((track_id, time))
            self.tracks.append(dict(name=name, start=left/RATE, end=(left+len(audio))/RATE))
        _, source, left = tracks[0]
        query = source[start-left:start-left+MAX_SAMPLES]
        self.demo = query[:len(query)//STEP*STEP].copy()

    def analyze(self, query, catalog=None, source=None):
        peaks = fp._compute_constellation_map(query, RATE)
        if len(peaks) > 25000:
            raise ValueError("Peak limit exceeded")
        hashes = fp._generate_hashes(peaks)
        postings = self.db.hash_table
        if sum(len(postings.get(key, ())) for key, _ in hashes) > 1_000_000:
            raise ValueError("Vote limit exceeded")
        scores = self.db._score_tracks(hashes)
        leader = max(scores, key=scores.get, default=None)
        # Reconstruct only the leader's histogram, keeping the engine's tie order.
        histogram = Counter(t - anchor for key, anchor in hashes
                            for track, t in postings.get(key, ()) if track == leader)
        offset = max(histogram, key=histogram.get, default=None)
        stride = max(1, (len(peaks) + 2999) // 3000)
        result = dict(seconds=len(query)/RATE, peakCount=len(peaks), pairs=len(hashes),
                    peaks=peaks[::stride].tolist(), histogram=sorted(histogram.items()),
                    offset=offset, leader=leader, scores=[scores.get(i, 0) for i in range(len(self.tracks))])
        if catalog is not None:
            try:
                result["catalog"] = catalog.search(hashes, source)
            except ValueError:
                result["catalog"] = {"error": "Catálogo inválido o límite de votos excedido."}
        return result
