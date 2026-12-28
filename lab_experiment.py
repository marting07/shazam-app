"""Bounded one-second experiments. No index writes or production parameter changes."""

import base64
from collections import Counter
from dataclasses import dataclass
from math import gcd

import numpy as np
from scipy import ndimage, signal

import fingerprint as fp


MAX_PEAKS = 1500
SOURCE_RATE = fp.FINGERPRINT_SAMPLE_RATE


@dataclass(frozen=True)
class Settings:
    source: str = "tones"
    rate: int = 44100
    size: int = 2048
    hop: int = 256
    padding: int = 1
    window: str = "hann"
    frequency: int = 880
    spacing: int = 70
    phase: int = 0
    amplitude: float = 0.7
    noise: int = 0
    reverb: int = 0
    cutoff: int = 0
    clipping: int = 0
    method: str = "fixed"
    threshold: int = -50
    margin: int = 15
    quota: int = 3
    radius: int = 3
    fan: int = 6
    minimum: int = 1
    maximum: int = 25
    band: int = 80
    freq_step: int = 1
    time_step: int = 1


def at_rate(clip, rate):
    if rate == SOURCE_RATE:
        return clip.copy()
    divisor = gcd(rate, SOURCE_RATE)
    return signal.resample_poly(clip, rate // divisor, SOURCE_RATE // divisor)


def samples(cfg, clip, rate):
    if cfg.source == "clip":
        return at_rate(clip, rate)
    t = np.arange(rate) / rate
    phase = np.deg2rad(cfg.phase)

    def tone(f):
        return np.sin(2 * np.pi * f * t + phase)

    wave = tone(cfg.frequency)
    if cfg.source == "tones":
        wave = (wave + 0.65 * tone(cfg.frequency + cfg.spacing)) / 1.65
    elif cfg.source == "pulses":
        wave *= sum(np.exp(-0.5 * ((t - center) / 0.008)**2) for center in (0.45, 0.50))
    return (cfg.amplitude * wave).astype(np.float32)


def degrade(clean, cfg):
    """A short room response, bandwidth limit, hard clipping, then sensor noise."""
    audio = clean.copy()
    if cfg.reverb:
        for ms, gain in ((23, .55), (41, .36), (67, .24), (109, .16), (173, .08)):
            delay = round(ms * cfg.rate / 1000)
            audio[delay:] += clean[:-delay] * (gain * cfg.reverb / 100)
    if cfg.cutoff:
        sos = signal.butter(4, cfg.cutoff, fs=cfg.rate, output="sos")
        audio = signal.sosfilt(sos, audio).astype(np.float32)
    if cfg.clipping:
        ceiling = np.max(np.abs(audio)) * (1 - cfg.clipping / 100)
        np.clip(audio, -ceiling, ceiling, out=audio)
    if cfg.noise:
        audio += np.random.default_rng(42).normal(0, cfg.noise/1000, len(audio))
    return audio


def occurrences(peaks, groups):
    return Counter((t, token) for (t, _), group in zip(peaks, groups) for _, token in group)


def spectrum(audio, cfg):
    _, _, z = signal.stft(audio, fs=cfg.rate, nperseg=cfg.size, window=cfg.window,
                          noverlap=cfg.size-cfg.hop, nfft=cfg.size*cfg.padding)
    return 20 * np.log10(np.abs(z) + 1e-10)


def select_peaks(db, cfg):
    maxima = db == ndimage.maximum_filter(db, size=3)
    mask = maxima & (db > cfg.threshold)
    if cfg.method == "adaptive":
        mask &= db > np.median(db, axis=0) + cfg.margin
    elif cfg.method == "prominence":
        # Local contrast proxy, not 1-D topographic prominence.
        mask &= db - ndimage.uniform_filter(db, size=9) >= cfg.margin
    mask &= ~ndimage.binary_erosion(mask, structure=np.ones((3, 3)))
    f, t = np.where(mask)
    order = np.argsort(-db[f, t], kind="stable")
    keep = []
    regions = Counter()
    blocked = np.zeros_like(mask)
    for i in order:
        x, y = int(t[i]), int(f[i])
        if cfg.method == "regions":
            tile = x // 8, y // 32
            if regions[tile] >= cfg.quota:
                continue
            regions[tile] += 1
        elif cfg.method == "suppress":
            if blocked[y, x]:
                continue
            r = cfg.radius
            blocked[max(0, y-r):y+r+1, max(0, x-r):x+r+1] = True
        keep.append((x, y))
        if len(keep) > MAX_PEAKS:
            break
    return sorted(keep[:MAX_PEAKS]), {
        "maxima": int(maxima.sum()), "above": int((maxima & (db > cfg.threshold)).sum()),
        "limited": len(keep) > MAX_PEAKS,
    }


def pair_peaks(peaks, cfg):
    """Earliest eligible targets, frequency ascending on ties. Units: grid cells."""
    points = np.asarray(peaks, dtype=int).reshape(-1, 2)
    times, bins = points.T
    pairs = []
    counts = Counter()
    raw = set()
    for i, (t, f) in enumerate(peaks):
        lo = max(i+1, int(times.searchsorted(t + cfg.minimum)))
        hi = int(times.searchsorted(t + cfg.maximum, side="right"))
        targets = np.flatnonzero(np.abs(bins[lo:hi] - f) <= cfg.band)[:cfg.fan] + lo
        group = []
        for j in targets.tolist():
            t2, f2 = peaks[j]
            raw.add((f, f2, t2-t))
            fields = f // cfg.freq_step, f2 // cfg.freq_step, (t2-t) // cfg.time_step
            token = (fields[0] << 24) | (fields[1] << 12) | fields[2]
            counts[token] += 1
            group.append([j, token])
        pairs.append(group)
    total = sum(counts.values())
    return pairs, {"total": total, "distinct": len(counts), "repeated": total-len(counts),
                   "merged": len(raw)-len(counts), "packedBytes": total * 5}


def reference(audio):
    points = fp._compute_constellation_map(audio, SOURCE_RATE)
    hashes = fp._generate_hashes(points)
    return {"peaks": len(points), "pairs": len(hashes), "distinct": len({h for h, _ in hashes})}


def index_tracks(cfg, tracks):
    """Build the lab's in-memory inverted index. Preserve every occurrence."""
    postings, catalog = {}, []
    for track_id, (name, audio) in enumerate(tracks):
        peaks, stats = select_peaks(spectrum(audio, cfg), cfg)
        groups, summary = pair_peaks(peaks, cfg)
        for (time, _), group in zip(peaks, groups):
            for _, token in group:
                postings.setdefault(token, []).append((track_id, time))
        catalog.append({"name": name, "seconds": len(audio)/cfg.rate,
                        "count": summary["total"], "limited": stats["limited"]})
    return catalog, postings


def query_index(data, index):
    """Send only the postings needed by this query, once per distinct key."""
    catalog, postings = index
    keys = {token for group in data["pairs"] for _, token in group}
    return {"catalog": catalog, "keys": len(postings),
            "postings": {str(h): postings[h] for h in keys if h in postings}}


def experiment(cfg, clip, baseline=None):
    clean = samples(cfg, clip, cfg.rate)
    audio = degrade(clean, cfg)
    db = spectrum(audio, cfg)
    peaks, stats = select_peaks(db, cfg)
    pairs, summary = pair_peaks(peaks, cfg)
    original, clean_stats = peaks, stats
    count = retained = summary["total"]
    if not np.array_equal(clean, audio):
        original, clean_stats = select_peaks(spectrum(clean, cfg), cfg)
        groups, _ = pair_peaks(original, cfg)
        before = occurrences(original, groups)
        count = before.total()
        retained = (before & occurrences(peaks, pairs)).total()
    clean_cells, selected = set(original), set(peaks)

    def envelope(wave):
        return np.sqrt(np.mean(wave.reshape(50, -1).astype(float)**2, axis=1)).tolist()
    # Pool only the display. The detector always uses the complete grid.
    width, height = min(640, db.shape[1]), min(384, db.shape[0])
    image = db
    for axis, size in enumerate((height, width)):
        indices = np.arange(size)*image.shape[axis] // size
        image = np.maximum.reduceat(image, indices, axis=axis)
    pixels = np.clip((image+100)*2.55, 0, 255).astype(np.uint8)
    # For stationary tones avoid leakage caused by the zero-padded edge frames.
    profile = db[:, db.shape[1]//2] if cfg.source in ("tone", "tones") else db.max(axis=1)
    start = int(0.45 * cfg.rate)-128 if cfg.source == "pulses" else 0
    return {
        "reference": baseline if baseline is not None else reference(samples(cfg, clip, SOURCE_RATE)),
        "signal": audio[start:start+256].tolist(), "start": start, "spectrum": profile.tolist(),
        "image": base64.b64encode(pixels.tobytes()).decode("ascii"),
        "width": width, "height": height, "frames": db.shape[1], "bins": db.shape[0],
        "peaks": peaks, "pairs": pairs, "summary": summary,
        "stress": {"before": envelope(clean), "after": envelope(audio),
                   "original": count, "retained": retained},
        "lost": sorted(clean_cells - selected),
        "added": [i for i, point in enumerate(peaks) if point not in clean_cells],
        "stats": {**stats, "clean": len(original), "cleanLimited": clean_stats["limited"],
                  "survived": len(selected & clean_cells),
                  "bands": np.histogram([f for t, f in peaks], bins=4, range=(0, db.shape[0]))[0].tolist()},
    }
