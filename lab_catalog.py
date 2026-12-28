"""Read-only, bounded voting over a packed lab catalog."""

import json
from time import perf_counter

import numpy as np

from build_lab_catalog import FORMAT, MAX_TRACKS, SHIFT, TIME_BITS
import fingerprint as fp


HOP = fp.FINGERPRINT_HOP_LENGTH
RATE = fp.FINGERPRINT_SAMPLE_RATE
ZERO = (5 * RATE + HOP - 1) // HOP
WIDTH = ZERO + (60 * RATE + HOP - 1) // HOP + 1


class Catalog:
    def __init__(self, folder):
        meta = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        if (not isinstance(meta, dict) or meta.get("version") != FORMAT
                or meta.get("config") != fp._fingerprint_config()):
            raise ValueError("Incompatible lab catalog; rebuild it from local WAVs")
        names, counts = meta.get("names"), meta.get("counts")
        path = folder / "postings.bin"
        if (not isinstance(names, list) or not 1 <= len(names) <= MAX_TRACKS
                or any(not isinstance(s, str) or not s or "/" in s or "\\" in s for s in names)
                or len(set(names)) != len(names) or not isinstance(counts, list)
                or len(counts) != len(names) or any(type(c) is not int or c < 0 for c in counts)
                or not sum(counts) or path.stat().st_size != 8 * sum(counts)):
            raise ValueError("Incomplete or invalid lab catalog")
        self.names = names
        self.empty = [i for i, n in enumerate(counts) if not n]
        self.index = np.memmap(path, dtype="<u8", mode="r")
        self._blocks = None

    def _bounds(self, keys):
        # Search a compact directory first, then visit matching pages in order.
        block = 2048
        if self._blocks is None:
            self._blocks = np.asarray(self.index[block-1::block]).copy()
        unique, inverse = np.unique(keys, return_inverse=True)
        targets = (np.column_stack((unique, unique+1)).astype(np.uint64) << SHIFT).ravel()
        pages = self._blocks.searchsorted(targets)
        limits = np.flatnonzero(np.diff(pages)) + 1
        result = np.empty(len(targets), dtype=np.int64)
        start = 0
        for end in (*limits, len(targets)):
            offset = int(pages[start])*block
            values = self.index[offset:offset+block]
            result[start:end] = offset + values.searchsorted(targets[start:end])
            start = end
        return result.reshape(-1, 2)[inverse].T

    def search(self, hashes, source=None):
        started = perf_counter()
        votes = np.zeros((len(self.names), WIDTH), dtype=np.int32)
        if hashes:
            keys, times = np.asarray(hashes, dtype=np.int64).T
            # Walk mapped pages in key order instead of jumping between tracks.
            order = keys.argsort()
            keys, times = keys[order], times[order]
            lo, hi = self._bounds(keys)
            self._vote(votes, lo, hi, times)
        scores = votes.max(axis=1)
        ranking = np.argsort(-scores, kind="stable")
        candidates = []
        for i in ranking:
            if not scores[i]:
                break
            # Keep three profiles so excluding the demo still leaves two competitors.
            if len(candidates) < 3:
                bins = np.arange(0, WIDTH, 32)
                profile = np.maximum.reduceat(votes[i], bins).tolist()
            else:
                profile = None
            candidates.append(dict(id=int(i), name=self.names[i], score=int(scores[i]),
                                   offset=int(votes[i].argmax())-ZERO, votes=int(votes[i].sum()),
                                   profile=profile))
        expected = self.names.index(source) if source in self.names else None
        return dict(candidates=candidates, expected=expected, count=len(self.names),
                    empty=self.empty, profileStart=-ZERO, profileStep=32,
                    ms=round(1000 * (perf_counter()-started), 1))

    def _vote(self, votes, lo, hi, times):
        # Walk runs of consecutive postings; split even a single oversized run.
        lengths = hi-lo
        ends = np.cumsum(lengths)
        total = int(ends[-1])
        if total > 50_000_000:
            raise ValueError("Catalog vote budget exceeded")
        starts = ends - lengths
        for first in range(0, total, 500_000):
            last = min(first+500_000, total)
            group = slice(ends.searchsorted(first, side="right"), ends.searchsorted(last)+1)
            counts = np.minimum(ends[group], last) - np.maximum(starts[group], first)
            locations = np.repeat(lo[group]-starts[group], counts) + np.arange(first, last)
            values = self.index[locations]
            tracks = (values >> TIME_BITS) & (MAX_TRACKS - 1)
            offsets = (values & ((1 << TIME_BITS)-1)).astype(np.int64) - np.repeat(times[group], counts) + ZERO
            if tracks.max() >= len(votes) or offsets.min() < 0 or offsets.max() >= WIDTH:
                raise ValueError("Invalid catalog posting")
            np.add.at(votes.ravel(), tracks.astype(np.int64)*WIDTH + offsets, 1)
