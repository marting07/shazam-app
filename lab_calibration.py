"""Small open-set experiment using the unmodified reference fingerprint engine."""

import numpy as np
from scipy import signal

import fingerprint as fp


RATE = fp.FINGERPRINT_SAMPLE_RATE
CATALOG_SIZE = 6
TRACKS = 4 * CATALOG_SIZE
LEVELS = (None, 20, 10, 0)


def calibration_tracks(directory):
    """Select once at startup. Paths are never supplied by the web client."""
    rng = np.random.default_rng(730)
    if directory is None:
        t = np.arange(2 * RATE) / RATE
        return [sum(.07 * signal.chirp(t, rng.uniform(200, 900), 2, rng.uniform(900, 3300))
                    for _ in range(5)).astype(np.float32) for _ in range(TRACKS)]

    paths = sorted({p.resolve() for p in directory.rglob("*.wav")
                    if p.is_file() and p.resolve().is_relative_to(directory.resolve())})
    if len(paths) < TRACKS:
        raise ValueError(f"Calibration needs at least {TRACKS} distinct WAV files")
    tracks = []
    for i in rng.choice(len(paths), TRACKS, replace=False):
        _, audio = fp.FingerprintDB._load_audio_mono_float32(str(paths[i]))
        start = max(0, len(audio)//2 - RATE)
        sample = audio[start:start + 2*RATE].copy()
        if len(sample) != 2*RATE or not np.isfinite(sample).all() or not sample.any():
            raise ValueError("Calibration requires two seconds of finite, non-silent audio")
        if any(np.array_equal(sample, previous) for previous in tracks):
            raise ValueError("Duplicate calibration excerpts")
        tracks.append(sample)
    return tracks


def hashes(audio):
    peaks = fp._compute_constellation_map(audio, RATE)
    if len(peaks) > 12000:
        raise ValueError("Peak budget exceeded")
    return fp._generate_hashes(peaks)


def trials(tracks, seed):
    db = fp.FingerprintDB()
    for track_id, audio in enumerate(tracks[:CATALOG_SIZE]):
        for key, offset in hashes(audio):
            db.hash_table.setdefault(key, []).append((track_id, offset))

    rng = np.random.default_rng(seed)
    rows = []
    for track_id, audio in enumerate(tracks):
        start = rng.integers(0, RATE+1)
        query = audio[start:start+RATE]
        noise = rng.standard_normal(RATE)
        noise *= np.linalg.norm(query) / np.linalg.norm(noise)
        for snr in LEVELS:
            sample = query if snr is None else (query + noise * 10**(-snr/20)).astype(np.float32)
            keys = hashes(sample)
            if sum(len(db.hash_table.get(h, ())) for h, _ in keys) > 1_000_000:
                raise ValueError("Vote budget exceeded")
            scores = db._score_tracks(keys)
            winner = max(scores, key=scores.get, default=None)
            rows.append((track_id < CATALOG_SIZE, scores.get(winner, 0), winner == track_id, snr))
    return rows


def counts(rows, threshold):
    tp = fp_count = tn = fn = correct = 0
    for known, score, right, _ in rows:
        accepted = score >= threshold
        if known:
            tp += accepted
            fn += not accepted
            correct += accepted and right
        else:
            fp_count += accepted
            tn += not accepted
    return dict(threshold=threshold, tp=tp, fp=fp_count, tn=tn, fn=fn, correct=correct)


def summarize(training, held_out):
    # Every positive integer threshold between two consecutive changes is equivalent.
    thresholds = sorted({1, 5} | {score + 1 for _, score, _, _ in training})
    curve = [counts(training, t) for t in thresholds]
    best = min(curve, key=lambda p: (p["fp"] + p["fn"], p["fp"], p["threshold"]))
    threshold = best["threshold"]
    return {"curve": curve, "recommended": threshold, "test": counts(held_out, threshold),
            "levels": [{"snr": level, **counts([r for r in held_out if r[3] == level], threshold)}
                       for level in LEVELS]}


def calibrate(tracks):
    if len(tracks) != TRACKS:
        raise ValueError("Expected two balanced splits")
    half = TRACKS // 2
    return summarize(trials(tracks[:half], 731), trials(tracks[half:], 732))
