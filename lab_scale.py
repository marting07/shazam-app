"""Resumable, paired evaluation of the three lab rules, one track at a time."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import random
import subprocess
from time import perf_counter

import numpy as np
from scipy import signal

import fingerprint as fp
from lab_adaptive import SPEEDS, VERSION, compensate, decide, fresh_sample
from lab_catalog import Catalog, RATE
from lab_confidence import (LENGTH, ORIGINAL, evaluate, features, manifest_id,
                            read_audio, select_tracks)
from lab_robustness import CONDITIONS, sample, variants


CASES = (*CONDITIONS, "slow1", "fast1", "pitchDown", "pitchUp")


def pitch(audio, semitones):
    """Change pitch, then compensate the tempo using ffmpeg's overlap-add filter."""
    rate = round(RATE * 2**(semitones/12))
    filters = f"asetrate={rate},aresample={RATE},atempo={RATE/rate:.10f}"
    command = ["ffmpeg", "-nostdin", "-v", "error", "-f", "f32le", "-ar", str(RATE),
               "-ac", "1", "-i", "pipe:0", "-af", filters, "-f", "f32le", "pipe:1"]
    data = subprocess.run(command, input=audio.astype("<f4").tobytes(), capture_output=True,
                          check=True, timeout=30).stdout
    result = np.frombuffer(data, dtype="<f4")
    if abs(len(result)-LENGTH) > RATE//5 or not np.isfinite(result).all():
        raise ValueError("Invalid pitch transformation")
    return fit_length(result)


def fit_length(audio):
    return np.pad(audio[:LENGTH], (0, max(0, LENGTH-len(audio))))


def cases(audio, speech, seed):
    yield from variants(audio, speech, seed).items()
    yield "slow1", fit_length(signal.resample_poly(audio, 100, 99))
    yield "fast1", fit_length(signal.resample_poly(audio, 100, 101))
    yield "pitchDown", pitch(audio, -1)
    yield "pitchUp", pitch(audio, 1)


def measure(catalog, clip, source, rule):
    def search(audio):
        peaks = fp._compute_constellation_map(audio, RATE)
        return features(catalog.search(fp._generate_hashes(peaks), source))

    started = perf_counter()
    raw = search(clip)
    first = perf_counter()
    choice = decide(raw, rule, lambda: (search(compensate(clip, p)) for p in SPEEDS))
    ended = perf_counter()
    return dict(raw=raw, selected=choice[1] if choice else dict(raw, score=0),
                speed=choice[0] if choice else None, firstMs=round(1000*(first-started), 2),
                totalMs=round(1000*(ended-started), 2))


def summarize(tracks, rule):
    outcomes = {}
    for key in CASES:
        rows = [t[key] for t in tracks]
        raw = [r["raw"] for r in rows]
        selected = [r["selected"] for r in rows]
        outcomes[key] = [evaluate(raw, ORIGINAL), evaluate(raw, rule), evaluate(selected, ORIGINAL)]
    latency = {}
    for name in ("firstMs", "totalMs"):
        values = [row[name] for t in tracks for row in t.values()]
        latency[name] = np.round(np.percentile(values, [50, 95]), 2).tolist()
    return dict(outcomes=outcomes, latency=latency)


def previous_ids(catalog, args):
    prior, stress, pilot = [json.loads(p.read_text()) for p in
                            (args.confidence, args.robustness, args.adaptive)]
    if (prior["manifest"] != manifest_id(args.catalog) or pilot["version"] != VERSION
            or any(r[k] != prior[k] for r in (stress, pilot)
                   for k in ("manifest", "margin", "concentration"))):
        raise ValueError("Incompatible catalog or reports")
    dirs = catalog.names, args.known, args.unknown
    previous = select_tracks(*dirs, prior["size"], random.Random(prior["seed"]))
    previous += sample(*dirs, prior, stress["size"], stress["seed"])
    previous += fresh_sample(*dirs, prior, stress, pilot["size"], pilot["seed"])
    return {p.stem for p in previous}, (prior["margin"], prior["concentration"])


def cohort(catalog, args):
    excluded, rule = previous_ids(catalog, args)
    paths = select_tracks(catalog.names, args.known, args.unknown,
                          (args.per_class+1)//2, random.Random(args.seed),
                          exclude=excluded)[:2*args.per_class]
    return paths, rule


def save(path, value):
    pending = path.with_suffix(".tmp")
    pending.write_text(json.dumps(value), encoding="utf-8")
    pending.replace(path)


def run(args, folder):
    catalog = Catalog(args.catalog)
    paths, rule = cohort(catalog, args)
    speech = read_audio(args.speech)
    plan = dict(version=VERSION, cases=list(CASES), seed=args.seed, rule=list(rule),
                manifest=manifest_id(args.catalog), voice=hashlib.sha256(speech.tobytes()).hexdigest(),
                inputs=[[p.stem, p.stat().st_size, p.stat().st_mtime_ns] for p in paths])
    plan_path = folder/"plan.json"
    if args.resume:
        if json.loads(plan_path.read_text()) != plan:
            raise ValueError("Plan changed; use a new output directory")
    else:
        save(plan_path, plan)
    tracks = []
    for i, path in enumerate(paths):
        checkpoint = folder/f"track-{i:04}.json"
        if checkpoint.exists():
            tracks.append(json.loads(checkpoint.read_text()))
        else:
            audio = read_audio(path)
            seed = args.seed+i
            start = random.Random(seed).randint(0, len(audio)-LENGTH)
            print(f"{i+1}/{len(paths)} {path.stem} start={start}", flush=True)
            results = {}
            for key, clip in cases(audio[start:start+LENGTH], speech, seed):
                results[key] = measure(catalog, clip, path.stem, rule)
                print(f"  {key} {results[key]['totalMs']} ms", flush=True)
            save(checkpoint, results)
            tracks.append(results)
        if len(tracks) % 2 == 0:
            report = dict(manifest=plan["manifest"], version=VERSION, seed=args.seed,
                          margin=rule[0], concentration=rule[1], size=len(tracks)//2,
                          target=args.per_class, **summarize(tracks, rule))
            save(folder/"report.json", report)
        save(folder/"status.json", dict(pid=os.getpid(), completed=len(tracks), total=len(paths)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("catalog", "known", "unknown", "speech", "confidence", "robustness", "adaptive", "output"):
        parser.add_argument("--"+key, type=Path, required=True)
    parser.add_argument("--seed", type=int, default=1301)
    parser.add_argument("--per-class", type=int, default=100)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.per_class <= 512:
        parser.error("Use 1 to 512 tracks per class")
    if not args.resume:
        args.output.mkdir(parents=True, mode=0o700)
    run(args, args.output)


if __name__ == "__main__":
    main()
