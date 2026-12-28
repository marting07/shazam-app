"""Paired five-second stress tests on a fresh sample of the local catalog."""

import argparse
import json
import os
from pathlib import Path
import random
import subprocess
from time import monotonic

import numpy as np
from scipy import signal

import fingerprint as fp
from lab_catalog import Catalog, RATE, WIDTH, ZERO, SHIFT, TIME_BITS, MAX_TRACKS
from lab_confidence import (LENGTH, ORIGINAL, evaluate, manifest_id, read_audio, select_tracks)
from lab_experiment import Settings, degrade


CONDITIONS = ("clean", "ambient", "speech", "mp3", "distance", "speed")


def mix(audio, interference, snr):
    level = np.linalg.norm(interference)
    if not level:
        raise ValueError("Interference must be non-silent")
    scale = np.linalg.norm(audio) / level * 10**(-snr/20)
    return (audio + scale*interference).astype(np.float32)


def mp3_roundtrip(audio):
    base = ["ffmpeg", "-nostdin", "-v", "error"]
    pcm = ["-f", "f32le", "-ar", str(RATE), "-ac", "1"]
    encoded = subprocess.run(base+pcm+["-i", "pipe:0", "-codec:a", "libmp3lame", "-b:a",
                                      "64k", "-f", "mp3", "pipe:1"],
                             input=audio.astype("<f4").tobytes(), check=True, capture_output=True, timeout=20)
    decoded = subprocess.run(base+["-f", "mp3", "-i", "pipe:0"]+pcm+["pipe:1"],
                             input=encoded.stdout, check=True, capture_output=True, timeout=20)
    samples = np.frombuffer(decoded.stdout, dtype="<f4")
    # Non-seekable MP3 streams can include encoder delay and end padding.
    if len(samples) < len(audio):
        raise ValueError("Truncated MP3 round trip")
    delay = int(np.argmax(signal.correlate(samples, audio, mode="valid", method="fft")))
    return samples[delay:delay+len(audio)]


def accelerate(audio):
    speed = signal.resample_poly(audio, 50, 51)
    return np.pad(speed, (0, LENGTH-len(speed)))


def variants(audio, speech, seed):
    if audio.shape != (LENGTH,) or speech.ndim != 1 or len(speech) < LENGTH:
        raise ValueError("Expected a five-second mono query and at least five seconds of voice")
    rng = np.random.default_rng(seed)
    noise = signal.sosfilt(signal.butter(2, 900, fs=RATE, output="sos"),
                           rng.standard_normal(LENGTH))
    offset = rng.integers(0, len(speech)-LENGTH+1)
    distant = degrade(audio, Settings(reverb=85, cutoff=3500))/4
    return dict(clean=audio, ambient=mix(audio, noise, 10),
                speech=mix(audio, speech[offset:offset+LENGTH], 5),
                mp3=mp3_roundtrip(audio), distance=mix(distant, noise, 10),
                speed=accelerate(audio))


def paired_search(catalog, queries, expected):
    """Sort all six sets of keys once; vote in separate, flattened histograms."""
    if not 1 <= len(queries) <= len(CONDITIONS) or any(len(q) > LENGTH for q in queries):
        raise ValueError("Expected up to six queries of at most five seconds")
    # Keep every repeated (key, anchor) in its own query's slice of the grid.
    parts = []
    for i, audio in enumerate(queries):
        peaks = fp._compute_constellation_map(audio, RATE)
        hashes = fp._generate_hashes(peaks)
        if hashes:
            keys, times = np.asarray(hashes, dtype=np.int64).T
            parts.append(np.column_stack((keys, i*len(catalog.names)*WIDTH + ZERO-times)))
    votes = np.zeros((len(queries), len(catalog.names), WIDTH), dtype=np.int32)
    if parts:
        combined = np.concatenate(parts)
        keys, bases = combined[combined[:, 0].argsort()].T
        lo, hi = catalog.index.searchsorted(np.column_stack((keys, keys+1)).astype(np.uint64) << SHIFT).T
        lengths = hi-lo
        owners = bases // (len(catalog.names)*WIDTH)
        if np.bincount(owners, weights=lengths).max() > 50_000_000:
            raise ValueError("Paired vote budget exceeded")
        for first in range(0, len(keys), 1024):
            batch = slice(first, first+1024)
            n = lengths[batch]
            if not n.any():
                continue
            if n.sum() > 4_000_000:
                raise ValueError("Oversized posting batch")
            locations = np.repeat(lo[batch] - (np.cumsum(n)-n), n) + np.arange(n.sum())
            packed = catalog.index[locations]
            tracks = ((packed >> TIME_BITS) & (MAX_TRACKS-1)).astype(np.int64)
            times = (packed & ((1 << TIME_BITS)-1)).astype(np.int64)
            if tracks.max() >= len(catalog.names) or times.max() >= WIDTH-ZERO:
                raise ValueError("Invalid catalog posting")
            cells = np.repeat(bases[batch], n) + tracks*WIDTH + times
            np.add.at(votes.ravel(), cells, 1)
    rows = []
    for hist in votes:
        scores = hist.max(axis=1)
        order = np.argsort(-scores, kind="stable")
        first = order[0]
        rows.append(dict(score=int(scores[first]), votes=int(hist[first].sum()),
                         second=int(scores[order[1]]) if len(order)>1 else 0,
                         known=expected is not None, correct=bool(scores[first] and first == expected)))
    return rows


def sample(names, known, unknown, prior, size, seed):
    previous = select_tracks(names, known, unknown, prior["size"], random.Random(prior["seed"]))
    excluded = {p.stem for p in previous}
    # Draw a larger pool, then take an equal number per class after exclusion.
    rng = random.Random(seed)
    pool = select_tracks(names, known, unknown, prior["size"]+(size+1)//2, rng)
    groups = [[p for p in pool[i::2] if p.stem not in excluded][:size] for i in (0, 1)]
    return [p for pair in zip(*groups) for p in pair]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("catalog", "known", "unknown", "speech", "confidence", "output"):
        parser.add_argument("--"+key, type=Path, required=True)
    parser.add_argument("--seed", type=int, default=1101)
    parser.add_argument("--per-class", type=int, default=30)
    args = parser.parse_args()
    if not 1 <= args.per_class <= 512 or args.output.exists():
        parser.error("Use 1 to 512 tracks per class and a new output path")
    catalog = Catalog(args.catalog)
    prior = json.loads(args.confidence.read_text())
    if prior["manifest"] != manifest_id(args.catalog):
        parser.error("Prior report belongs to a different catalog")
    rule = prior["margin"], prior["concentration"]
    paths = sample(catalog.names, args.known, args.unknown, prior, args.per_class, args.seed)
    speech = read_audio(args.speech)
    rows = {key: [] for key in CONDITIONS}
    started = monotonic()
    print(f"pid={os.getpid()} tracks={len(paths)} rule={rule}")
    for i, path in enumerate(paths):
        audio = read_audio(path)
        seed = args.seed+i
        start = random.Random(seed).randint(0, len(audio)-LENGTH)
        queries = variants(audio[start:start+LENGTH], speech, seed)
        expected = catalog.names.index(path.stem) if path.stem in catalog.names else None
        results = paired_search(catalog, list(queries.values()), expected)
        for key, result in zip(queries, results):
            rows[key].append(result)
        print(f"{i+1}/{len(paths)} {path.stem} start={start} scores={[r['score'] for r in results]} "
              f"elapsed={monotonic()-started:.1f}s", flush=True)
    outcomes = {k: [evaluate(v, ORIGINAL), evaluate(v, rule)] for k, v in rows.items()}
    report = dict(manifest=prior["manifest"], margin=rule[0], concentration=rule[1],
                  size=args.per_class, seed=args.seed, outcomes=outcomes)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream)
    print(json.dumps(report))


if __name__ == "__main__":
    main()
