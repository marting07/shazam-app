"""Open-set comparison for an existing, trusted packed laboratory catalog."""

import argparse
import hashlib
import json
from pathlib import Path
import random
import subprocess

import numpy as np
from scipy import signal

import fingerprint as fp
from lab_catalog import Catalog, RATE


LENGTH = 5 * RATE
ORIGINAL = (0, 0)


def features(result):
    rows = result["candidates"]
    leader = rows[0] if rows else None
    return dict(score=leader["score"] if leader else 0, votes=leader["votes"] if leader else 0,
                second=rows[1]["score"] if len(rows) > 1 else 0,
                known=result["expected"] is not None,
                correct=bool(leader and leader["id"] == result["expected"]))


def accepts(row, rule):
    margin, concentration = rule
    score = row["score"]
    return (score >= 5 and 100 * (score - row["second"]) >= margin * score
            and 100 * score >= concentration * row["votes"])


def evaluate(rows, rule):
    totals = dict(correct=0, wrong=0, missed=0, falseAccept=0, rejected=0)
    for row in rows:
        yes = accepts(row, rule)
        if row["known"]:
            key = ("correct" if row["correct"] else "wrong") if yes else "missed"
        else:
            key = "falseAccept" if yes else "rejected"
        totals[key] += 1
    return totals


def fit(training):
    def loss(rule):
        stats = evaluate(training, rule)
        return (stats["falseAccept"] + stats["wrong"] + stats["missed"],
                stats["falseAccept"], stats["wrong"], rule)
    return min(((m, c) for m in (10, 25, 50, 75, 90) for c in (.5, 1, 2, 5, 10, 20)), key=loss)


def summarize(training, test):
    rule = fit(training)
    return dict(margin=rule[0], concentration=rule[1],
                training=[evaluate(training, r) for r in (ORIGINAL, rule)],
                test=[evaluate(test, r) for r in (ORIGINAL, rule)])


def read_audio(path):
    if path.suffix == ".mp3":
        command = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-t", "60",
                   "-ac", "1", "-ar", str(RATE), "-f", "s16le", "pipe:1"]
        data = subprocess.run(command, check=True, capture_output=True, timeout=30).stdout
        audio = fp.to_mono_float32(np.frombuffer(data, dtype="<i2"))
    else:
        _, audio = fp.FingerprintDB._load_audio_mono_float32(str(path))
    if not LENGTH <= len(audio) <= RATE * 60 or not np.isfinite(audio).all():
        raise ValueError("Expected 5 to 60 seconds of finite audio")
    return audio


def select_tracks(names, known_dir, unknown_dir, size, rng, *, exclude=()):
    def files(folder, extensions):
        paths = {}
        for p in sorted(folder.rglob("*")):
            if p.suffix in extensions and p.is_file():
                if p.stem in paths:
                    raise ValueError("Duplicate track ID")
                paths[p.stem] = p
        return paths

    known = files(known_dir, {".wav"})
    unknown = files(unknown_dir, {".wav", ".mp3"})
    indexed = set(names)
    present = rng.sample(sorted(indexed.intersection(known).difference(exclude)), 2*size)
    absent = rng.sample(sorted((unknown.keys() - indexed).difference(exclude)), 2*size)
    return [path for a, b in zip(present, absent) for path in (known[a], unknown[b])]


def run(catalog, paths, rng):
    rows = []
    for i, path in enumerate(paths, 1):
        audio = read_audio(path)
        start = rng.randint(0, len(audio)-LENGTH)
        query = audio[start:start+LENGTH]
        peaks = fp._compute_constellation_map(query, RATE)
        result = catalog.search(fp._generate_hashes(peaks), path.stem)
        row = features(result)
        rows.append(row)
        print(f"{i}/{len(paths)} {path.stem} start={start} {row} ms={result['ms']}", flush=True)
    mid = len(rows)//2
    return summarize(rows[:mid], rows[mid:])


def manifest_id(folder):
    return hashlib.sha256((folder / "manifest.json").read_bytes()).hexdigest()


def compare_excerpt(source, other, start):
    """Locate the strongest normalized alignment of a fixed five-second excerpt."""
    query = read_audio(source)[start:start+LENGTH].astype(float)
    reference = read_audio(other).astype(float)
    if start < 0 or len(query) != LENGTH or not query.any():
        raise ValueError("Choose five non-silent seconds inside the first track")
    products = signal.correlate(reference, query, mode="valid", method="fft")
    energy = np.r_[0., np.cumsum(reference**2)]
    scale = np.linalg.norm(query) * np.sqrt(energy[LENGTH:] - energy[:-LENGTH])
    similarity = np.divide(products, scale, out=np.zeros_like(products), where=scale > 0)
    best = int(np.argmax(np.abs(similarity)))
    return dict(source=source.stem, other=other.stem, start=start/RATE, match=best/RATE,
                identical=np.array_equal(query, reference[best:best+LENGTH]),
                cosine=float(np.clip(similarity[best], -1, 1)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("catalog", "known", "unknown", "output"):
        parser.add_argument("--"+key, type=Path, required=True)
    parser.add_argument("--seed", type=int, default=1042)
    parser.add_argument("--per-class", type=int, default=12, help="Per class and split")
    args = parser.parse_args()
    if args.per_class < 1 or args.output.exists():
        parser.error("Use a positive sample size and a new output file")
    catalog = Catalog(args.catalog)
    rng = random.Random(args.seed)
    paths = select_tracks(catalog.names, args.known, args.unknown, args.per_class, rng)
    report = run(catalog, paths, rng)
    report.update(manifest=manifest_id(args.catalog), seed=args.seed, size=args.per_class)
    print(json.dumps(report))
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream)


if __name__ == "__main__":
    main()
