"""Build a local memory-mappable lab index without loading a pickle."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from time import monotonic

import numpy as np

import fingerprint as fp


FORMAT = 1
TRACK_BITS = 10
TIME_BITS = 16
SHIFT = TRACK_BITS + TIME_BITS
MAX_TRACKS = 1 << TRACK_BITS


def pack(peaks, track):
    """Vectorized v2 pairing, preserving argsort's tie ordering and duplicates."""
    if not 0 <= track < MAX_TRACKS or np.any(peaks < 0) or np.any(peaks[:, 0] >= 1 << TIME_BITS):
        raise ValueError("Track or anchor outside packed range")
    t, f = peaks[np.argsort(peaks[:, 0])].astype(np.uint64).T
    rows = []
    for k in range(1, min(len(peaks), fp.FINGERPRINT_FAN_VALUE + 1)):
        dt = t[k:] - t[:-k]
        valid = (dt >= fp.HASH_MIN_TIME_DELTA) & (dt <= fp.HASH_MAX_TIME_DELTA)
        keys = (f[:-k] << 24) | (f[k:] << 12) | dt
        rows.append(((keys << SHIFT) | (track << TIME_BITS) | t[:-k])[valid])
    return np.concatenate(rows) if rows else np.empty(0, dtype=np.uint64)


def extract(path, track):
    rate, audio = fp.FingerprintDB._load_audio_mono_float32(str(path))
    if not rate <= len(audio) <= 60 * rate or not np.isfinite(audio).all():
        raise ValueError(f"Expected 1 to 60 seconds of finite audio: {path.name}")
    peaks = fp._compute_constellation_map(audio, rate)
    return pack(peaks, track)


def build(source, output, expected=None):
    files = sorted(p for p in source.rglob("*.wav") if p.is_file())
    if not 1 <= len(files) <= MAX_TRACKS or expected is not None and len(files) != expected:
        raise ValueError(f"Found {len(files)} WAVs; expected {expected or '1..1024'}")
    names = [p.stem for p in files]
    if len(set(names)) != len(files):
        raise ValueError("WAV stems must be unique")
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    started = monotonic()
    path = output / "postings.bin"
    counts = []
    with path.open("xb") as stream, ThreadPoolExecutor(max_workers=2) as pool:
        for first in range(0, len(files), 4):
            batch = files[first:first+4]
            for values in pool.map(extract, batch, range(first, first+len(batch))):
                values.astype("<u8", copy=False).tofile(stream)
                counts.append(len(values))
                if len(counts) % 25 == 0 or len(counts) == len(files):
                    print(f"{len(counts)}/{len(files)} WAVs; {sum(counts)} postings; "
                          f"{monotonic()-started:.1f}s", flush=True)
    if not sum(counts):
        raise ValueError("No fingerprints found")
    index = np.memmap(path, mode="r+", dtype="<u8")
    index.sort()
    index.flush()
    # Publish the manifest last; incomplete builds cannot be opened.
    manifest = dict(version=FORMAT, config=fp._fingerprint_config(), names=names, counts=counts)
    temporary = output / "manifest.tmp"
    temporary.write_text(json.dumps(manifest), encoding="utf-8")
    temporary.replace(output / "manifest.json")
    print(f"Ready: {len(files)} tracks, {len(index)} postings in {monotonic()-started:.1f}s")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--music-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--expect", type=int)
    args = parser.parse_args()
    build(args.music_dir, args.output, args.expect)
