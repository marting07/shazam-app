"""Compare phase 17 density settings with paired local queries and exact vote offsets."""

import argparse
from collections import Counter
import json
from pathlib import Path
import random
from time import perf_counter

import numpy as np

from lab_collisions import (HOP, MAX_TRACKS, QUOTAS, RATE, SECONDS, SEED, SHIFT, TIME_BITS,
                            VERSION, decode, landmarks, pack)
from lab_robustness import mix
from lab_scale import save


MASK = (1 << TIME_BITS)-1
SIZES = (300, 500, 999)
SAMPLE = 100


def count_keys(data):
    # Never split a run across chunks: postings are ordered by key, track, anchor.
    first = distinct = shared = 0
    while first < len(data):
        last = min(first+1_000_000, len(data))
        boundary = (int(data[last-1]) >> SHIFT)+1
        last = int(data.searchsorted(np.uint64(boundary << SHIFT)))
        part = data[first:last]
        keys = part >> SHIFT
        starts = np.r_[0, np.flatnonzero(keys[1:] != keys[:-1])+1]
        ends = np.r_[starts[1:]-1, len(keys)-1]
        distinct += len(starts)
        shared += int(np.count_nonzero((part[starts] >> TIME_BITS) != (part[ends] >> TIME_BITS)))
        first = last
    return distinct, shared


def lookup(data, query, block=500_000):
    keys = query >> SHIFT
    lo = data.searchsorted(keys << SHIFT)
    lengths = data.searchsorted((keys+1) << SHIFT)-lo
    total = int(lengths.sum())
    # One common key may span many chunks. Accumulate in a fixed-size histogram
    # so votes for the same offset survive across both key and chunk boundaries.
    before = 1+3*RATE//HOP
    width = before+2+SECONDS*RATE//HOP
    hist = np.zeros(MAX_TRACKS*width, dtype=np.int32)
    ends = np.cumsum(lengths)
    starts = ends-lengths
    anchors = (query & MASK).astype(int)
    for first in range(0, total, block):
        last = min(first+block, total)
        group = slice(ends.searchsorted(first, side="right"), ends.searchsorted(last)+1)
        counts = np.minimum(ends[group], last)-np.maximum(starts[group], first)
        at = np.arange(first, last)+np.repeat(lo[group]-starts[group], counts)
        entries = data[at]
        tracks = ((entries >> TIME_BITS) & (MAX_TRACKS-1)).astype(int)
        delta = (entries & MASK).astype(int)-np.repeat(anchors[group], counts)
        if delta.min() < -before or delta.max() >= width-before:
            raise ValueError("Invalid posting offset")
        np.add.at(hist, tracks*width+delta+before, 1)
    scores = hist.reshape(MAX_TRACKS, width).max(axis=1)
    ids = np.flatnonzero(scores)
    return ids, scores[ids], lo, lengths


def judge(tracks, votes, expected, size):
    scores = np.zeros(size, dtype=int)
    valid = tracks < size
    np.maximum.at(scores, tracks[valid], votes[valid])
    hit = int(scores[expected])
    scores[expected] = 0
    other = int(scores.max())
    if max(hit, other) < 5 or hit == other:
        outcome = "missed"
    elif hit > other:
        outcome = "correct"
    else:
        outcome = "wrong" if np.count_nonzero(scores == other) == 1 else "missed"
    false_accept = other >= 5 and np.count_nonzero(scores == other) == 1
    return outcome, bool(false_accept)


def trace(data, query, lo, lengths, names, expected, start):
    # A bounded, deliberately selected teaching sample, not the full evaluation.
    seen, rows = set(), []
    for i in np.argsort(query & MASK, kind="stable"):
        n = int(lengths[i])
        key = int(query[i]) >> SHIFT
        if key in seen or not 2 <= n <= 16:
            continue
        hits = [[int(v) >> TIME_BITS & (MAX_TRACKS-1), int(v) & MASK]
                for v in data[lo[i]:lo[i]+n]]
        if len({t for t, _ in hits}) < 2 or not any(t == expected for t, _ in hits):
            continue
        seen.add(key)
        rows.append(dict(key=key, anchor=int(query[i]) & MASK, hits=hits))
        if len(rows) == 32:
            break
    used = sorted({t for r in rows for t, _ in r["hits"]})
    for r in rows:
        r["hits"] = [[used.index(t), a] for t, a in r["hits"]]
    if len(rows) < 8:
        return None
    return dict(names=[names[t] for t in used], source=used.index(expected), start=start, rows=rows)


def run(args):
    meta = json.loads((args.index/"manifest.json").read_text())
    tracks = meta["tracks"]
    if (meta["version"], meta["rate"], meta["hop"], meta["seconds"], meta["quotas"], meta["seed"]) != (
            VERSION, RATE, HOP, SECONDS, list(QUOTAS), SEED) or not 999 < len(tracks) <= MAX_TRACKS:
        raise ValueError("Expected phase 17 index with at least 1000 entries")
    paths = {p.stem: p for p in args.music.rglob("*.mp3")}
    names = [t["name"] for t in tracks]
    if sorted(names) != sorted(paths):
        raise ValueError("Source IDs differ from index")
    eligible = [i for i, t in enumerate(tracks[:SIZES[0]]) if t["status"] == "ok" and min(t["counts"])]
    sample = random.Random(SEED+1).sample(eligible, SAMPLE)
    args.output.mkdir(mode=0o700, parents=True, exist_ok=False)
    save(args.output/"sample.json", [names[i] for i in sample])
    sizes = (*SIZES, len(tracks))
    outputs, indexes = [], []
    for j, quota in enumerate(QUOTAS):
        data = np.memmap(args.index/f"q{quota}.bin", mode="r", dtype="<u8")
        counts = [t["counts"][j] if t["counts"] else 0 for t in tracks]
        if len(data) != sum(counts):
            raise ValueError("Invalid posting count")
        distinct, shared = count_keys(data)
        indexes.append(data)
        groups = []
        for size in sizes:
            groups.append(dict(size=size, indexed=sum(n > 0 for n in counts[:size]),
                               postings=sum(counts[:size]), clean=Counter(), noise=Counter()))
        outputs.append(dict(quota=quota, distinct=distinct, shared=shared, sizes=groups,
                            peaks=sum(t["peaks"][j] for t in tracks if t["peaks"])))
        print(f"q={quota}: {len(data)} postings, {shared}/{distinct} shared keys", flush=True)
    demo = None
    started = perf_counter()
    for count, i in enumerate(sample, 1):
        audio = decode(paths[names[i]])
        rng = np.random.default_rng(SEED+i)
        start = int(rng.integers(RATE, 4*RATE))
        clip = audio[start:start+3*RATE]
        noise = mix(clip, rng.standard_normal(len(clip)), 5)
        for condition, samples in (("clean", clip), ("noise", noise)):
            for j, points in enumerate(landmarks(samples)):
                query = pack(points, 0)
                ids, votes, lo, lengths = lookup(indexes[j], query)
                for group in outputs[j]["sizes"]:
                    outcome, false = judge(ids, votes, i, group["size"])
                    group[condition][outcome] += 1
                    group[condition]["falseAccept"] += int(false)
                if demo is None and condition == "clean" and j == 1:
                    demo = trace(indexes[j], query, lo, lengths, names, i, start)
        if count%10 == 0:
            print(f"{count}/{SAMPLE} sources in {perf_counter()-started:.1f}s", flush=True)
    if not demo:
        raise ValueError("No shared-key trace available")
    save(args.output/"report.json", dict(version=VERSION, sample=SAMPLE, total=len(tracks),
         statuses=Counter(t["status"] for t in tracks), densities=outputs, demo=demo))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("music", "index", "output"):
        parser.add_argument("--"+name, type=Path, required=True)
    run(parser.parse_args())
