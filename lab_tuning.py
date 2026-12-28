"""Independent log-frequency index for the local tuning experiment."""

import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np
from scipy import fft, ndimage

import fingerprint as fp
from lab_catalog import Catalog, RATE
from lab_confidence import LENGTH, manifest_id


VERSION = 1
FRAME = RATE // 20
WINDOW = 8192
BINS = 240
STEPS = 48
POOL = 20
STRIDE = 5


def unit(x):
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-6)


def spectrum(audio):
    """Log-spaced bands with local spectral whitening, one row every 50 ms."""
    if audio.ndim != 1 or not RATE <= len(audio) <= RATE*60 or not np.isfinite(audio).all():
        raise ValueError("Expected 1 to 60 seconds of finite mono audio")
    pad = WINDOW//2
    x = np.pad(audio.astype(np.float32), pad)
    frames = np.lib.stride_tricks.sliding_window_view(x, WINDOW)[::FRAME]
    amplitudes = np.abs(fft.rfft(frames * np.hanning(WINDOW).astype(np.float32)))
    positions = 180 * 2**(np.arange(BINS)/STEPS) * WINDOW/RATE
    left = positions.astype(int)
    fraction = (positions-left).astype(np.float32)
    bands = amplitudes[:, left]*(1-fraction) + amplitudes[:, left+1]*fraction
    values = np.log1p(10*bands)
    return unit(values - ndimage.gaussian_filter1d(values, 4, axis=1))


def descriptors(frames):
    sums = np.cumsum(np.pad(frames, ((1, 0), (0, 0))), axis=0)
    return unit((sums[POOL:]-sums[:-POOL])[::STRIDE])


def build(catalog_dir, music, output):
    catalog = Catalog(catalog_dir)
    files = sorted(music.rglob("*.wav"))
    if [p.stem for p in files] != catalog.names:
        raise ValueError("Use the exact WAV directory used to build the catalog")
    output.mkdir(mode=0o700, parents=True)
    counts = []
    start = perf_counter()
    with (output/"frames.bin").open("xb") as stream:
        for i, path in enumerate(files, 1):
            _, audio = fp.FingerprintDB._load_audio_mono_float32(str(path))
            rows = spectrum(audio)
            np.rint(rows*127).astype(np.int8).tofile(stream)
            counts.append(len(rows))
            if i % 100 == 0 or i == len(files):
                print(f"{i}/{len(files)} tracks in {perf_counter()-start:.1f}s", flush=True)
    meta = dict(version=VERSION, manifest=manifest_id(catalog_dir), counts=counts)
    (output/"metadata.json").write_text(json.dumps(meta), encoding="utf-8")


def shift_bands(rows, shift):
    shifted = np.roll(rows, -shift, axis=1)
    if shift > 0:
        shifted[:, -shift:] = 0
    elif shift < 0:
        shifted[:, :-shift] = 0
    return shifted


def refine(curve, index):
    """Parabolic sub-bin estimate around a discrete maximum."""
    if index == 0 or index == len(curve)-1:
        return float(index)
    a, b, c = map(float, curve[index-1:index+2])
    curvature = a-2*b+c
    return index + .5*(a-c)/curvature if curvature < -1e-8 else float(index)


class TuningIndex:
    def __init__(self, catalog_dir, folder):
        self.names = Catalog(catalog_dir).names
        meta = json.loads((folder/"metadata.json").read_text())
        counts = meta["counts"]
        path = folder/"frames.bin"
        if (meta["version"] != VERSION or meta["manifest"] != manifest_id(catalog_dir)
                or not isinstance(counts, list) or len(counts) != len(self.names)
                or any(type(n) != int or not 21 <= n <= 1201 for n in counts)
                or path.stat().st_size != sum(counts)*BINS):
            raise ValueError("Incompatible tuning index")
        self.frames = np.memmap(path, mode="r", dtype=np.int8, shape=(sum(counts), BINS))
        self.starts = np.cumsum([0]+counts)
        # Score five consecutive one-second descriptors without crossing track boundaries.
        chunks, owners, offsets, local = [], [], [], []
        base = 0
        for i, n in enumerate(counts):
            if n < 101:
                continue
            rows = descriptors(self.track(i))
            local.extend(range(len(rows)-16))
            offsets.extend(range(base, base+len(rows)-16))
            base += len(rows)
            owners.extend([i]*(len(rows)-16))
            chunks.append(rows)
        if not chunks:
            raise ValueError("No five-second references")
        self.pool = np.ascontiguousarray(np.concatenate(chunks))
        self.owners = np.array(owners)
        self.offsets = np.array(offsets)
        self.local = np.array(local)

    def track(self, i):
        return self.frames[self.starts[i]:self.starts[i+1]].astype(np.float32)/127

    def shortlist(self, query):
        q = descriptors(query)[::4]
        probes = np.concatenate([shift_bands(q, s) for s in range(-5, 6)])
        response = (self.pool @ probes.T).reshape(len(self.pool), 11, 5)
        scores = sum(response[self.offsets+4*j, :, j] for j in range(5)).max(axis=1)
        best = np.full(len(self.names), -np.inf)
        np.maximum.at(best, self.owners, scores)
        for i in np.argsort(-best, kind="stable")[:6]:
            if not np.isfinite(best[i]):
                break
            j = np.flatnonzero((self.owners == i) & (scores == best[i]))[0]
            yield int(i), int(self.local[j])*STRIDE

    def align(self, query, i, start):
        ref = self.track(i)
        t = np.arange(len(query))
        # Only compute the diagonal strip that a bounded time warp can reach.
        indices = start+t[:, None]+np.arange(-9, 10)
        strip = ref[indices.clip(0, len(ref)-1)]
        strip[(indices < 0) | (indices >= len(ref))] = 0
        shifted = np.stack([shift_bands(query, s) for s in range(-6, 7)])
        correlations = np.einsum("stb,tdb->std", shifted, strip)
        rates = np.linspace(-.04, .04, 33)
        centers = np.arange(-6, 6.01, .5)
        delta = centers[:, None, None] + rates[:, None]*(t-50)
        slots = np.rint(9+delta).astype(int)
        scores = correlations[:, t, slots].mean(axis=-1)
        f, center, speed = np.unravel_index(scores.argmax(), scores.shape)
        # Fit a continuous line through sub-frame peaks near the winning path.
        line = slots[center, speed]
        near = line[:, None] + np.arange(-1, 2)
        local = correlations[f, t[:, None], near]
        best = near[t, local.argmax(axis=1)].clip(1, 17)
        left, peak, right = correlations[f, t[:, None], best[:, None]+np.arange(-1, 2)].T
        curvature = 2*peak-left-right
        weights = np.maximum(0, curvature)*np.maximum(0, peak)**2
        positions = best-9 + (.5*(right-left)/np.maximum(curvature, 1e-6)).clip(-.5, .5)
        slope, intercept = rates[speed], centers[center]-50*rates[speed]
        if np.count_nonzero(weights) >= 20:
            fit = np.polyfit(t, positions, 1, w=np.sqrt(weights))
            if abs(fit[0]-slope) <= .02:
                slope, intercept = fit
        bands = refine(scores[:, center, speed], int(f))-6
        return dict(name=self.names[i], score=float(scores[f, center, speed]),
                    speed=round(float(np.clip(100*slope, -4, 4)), 3),
                    semitones=round(12*bands/STEPS, 3),
                    offset=round(float(start+intercept)*FRAME/RATE, 3))

    def search(self, audio):
        if audio.shape != (LENGTH,):
            raise ValueError("Expected a five-second query")
        started = perf_counter()
        query = spectrum(audio)
        picks = list(self.shortlist(query)) if np.count_nonzero(query) else []
        split = perf_counter()
        rows = sorted((self.align(query, i, start) for i, start in picks),
                      key=lambda row: -row["score"])
        gap = rows[0]["score"] - (rows[1]["score"] if len(rows)>1 else 0) if rows else 0
        accept = bool(rows and rows[0]["score"] >= .40 and gap >= .09)
        return dict(accepted=accept, candidates=rows, gap=gap,
                    shortlistMs=round(1000*(split-started), 2),
                    totalMs=round(1000*(perf_counter()-started), 2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("catalog", "music", "output"):
        parser.add_argument("--"+name, type=Path, required=True)
    args = parser.parse_args()
    build(args.catalog, args.music, args.output)
