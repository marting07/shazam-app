"""Local phase 17 experiment. Separate packed layout, not a v1 lab catalog."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import random
import subprocess
from time import perf_counter

import numpy as np
from scipy import signal
from scipy.ndimage import maximum_filter

import fingerprint as fp
from lab_catalog import HOP, RATE
from lab_scale import save


VERSION = 1
SECONDS = 8
QUOTAS = (4, 12, 24)
TIME_BITS = 12
TRACK_BITS = 13
SHIFT = TIME_BITS + TRACK_BITS
MAX_TRACKS = 1 << TRACK_BITS
WINDOW = fp.FINGERPRINT_WINDOW_SIZE
SEED = 1701


def decode(path):
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-threads", "1", "-i", str(path),
           "-t", str(SECONDS), "-ac", "1", "-ar", str(RATE), "-f", "s16le", "pipe:1"]
    pcm = subprocess.run(cmd, capture_output=True, check=True, timeout=30).stdout
    audio = fp.to_mono_float32(np.frombuffer(pcm, dtype="<i2"))
    return audio[:SECONDS*RATE]


def landmarks(audio):
    # Same Hann grid as the reference, but keep the strongest maxima per quarter-second.
    _, _, z = signal.stft(audio, fs=RATE, nperseg=WINDOW, noverlap=WINDOW-HOP)
    mag = np.abs(z[:1+5500*WINDOW//RATE])
    f, t = np.nonzero((mag == maximum_filter(mag, size=3)) & (mag > 10**(-50/20)))
    groups = t*HOP*4//RATE
    order = np.lexsort((f, t, -mag[f, t], groups))
    _, starts, counts = np.unique(groups[order], return_index=True, return_counts=True)
    ranks = np.arange(len(order))-np.repeat(starts, counts)
    for quota in QUOTAS:
        keep = order[ranks < quota]
        yield np.column_stack((t[keep], f[keep]))


def pack(peaks, track):
    if not 0 <= track < MAX_TRACKS or np.any(peaks < 0) or np.any(peaks >= 1 << TIME_BITS):
        raise ValueError("Landmark outside packed range")
    t, f = peaks[np.argsort(peaks[:, 0])].astype(np.uint64).T
    rows = []
    for k in range(1, min(len(peaks), fp.FINGERPRINT_FAN_VALUE+1)):
        dt = t[k:]-t[:-k]
        key = (f[:-k] << 24) | (f[k:] << 12) | dt
        valid = (dt <= fp.HASH_MAX_TIME_DELTA) & (dt >= fp.HASH_MIN_TIME_DELTA)
        rows.append(((key << SHIFT) | (track << TIME_BITS) | t[:-k])[valid])
    return np.concatenate(rows) if rows else np.empty(0, dtype=np.uint64)


def extract(item):
    i, path = item
    try:
        audio = decode(path)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return "decode", []
    if len(audio) != SECONDS*RATE:
        return "short", []
    groups = [(len(p), pack(p, i)) for p in landmarks(audio)]
    return ("ok" if len(groups[-1][1]) else "silent"), groups


def build(root, folder, workers):
    paths = sorted(p for p in root.rglob("*.mp3") if p.is_file())
    if not 1 <= len(paths) <= MAX_TRACKS or len({p.stem for p in paths}) != len(paths):
        raise ValueError("Expected 1..8192 uniquely named MP3 files")
    random.Random(SEED).shuffle(paths)
    folder.mkdir(parents=True, mode=0o700, exist_ok=False)
    started = perf_counter()
    tracks = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for first in range(0, len(paths), 64):
            batch = paths[first:first+64]
            results = list(pool.map(extract, enumerate(batch, first)))
            for path, (status, groups) in zip(batch, results, strict=True):
                tracks.append(dict(name=path.stem, status=status,
                                   peaks=[n for n, _ in groups], counts=[len(a) for _, a in groups]))
            for j, q in enumerate(QUOTAS):
                with (folder/f"q{q}.bin").open("ab") as stream:
                    for _, groups in results:
                        if groups:
                            groups[j][1].astype("<u8", copy=False).tofile(stream)
            print(f"{len(tracks)}/{len(paths)} decoded or skipped; {perf_counter()-started:.1f}s", flush=True)
    for q in QUOTAS:
        path = folder/f"q{q}.bin"
        if not path.stat().st_size:
            raise ValueError("No usable fingerprints")
        data = np.memmap(path, mode="r+", dtype="<u8")
        data.sort()
        data.flush()
        print(f"q={q}: {len(data)} postings sorted; {perf_counter()-started:.1f}s", flush=True)
        del data
    save(folder/"manifest.json", dict(version=VERSION, rate=RATE, hop=HOP, seconds=SECONDS,
                                      quotas=QUOTAS, seed=SEED, tracks=tracks))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--music", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, choices=range(1, 7), default=4)
    args = parser.parse_args()
    build(args.music, args.output, args.workers)
