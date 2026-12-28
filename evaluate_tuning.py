"""Replay a completed phase 13 plan against the independent tuning index."""

import argparse
import hashlib
import json
from pathlib import Path
import random
from time import perf_counter

import numpy as np

import lab_hybrid
import lab_coherence
from lab_catalog import Catalog
from lab_confidence import LENGTH, manifest_id, read_audio, select_tracks
from lab_scale import CASES, cases, previous_ids, save
from lab_tuning import TuningIndex, VERSION


def sources(plan, known, unknown, names):
    groups = []
    for folder, extensions in ((known, {".wav"}), (unknown, {".wav", ".mp3"})):
        files = {}
        for path in folder.rglob("*"):
            if path.suffix in extensions and path.is_file():
                if path.stem in files:
                    raise ValueError("Duplicate source ID")
                files[path.stem] = path
        groups.append(files)
    paths = []
    for i, (name, size, modified) in enumerate(plan["inputs"]):
        path = groups[i % 2].get(name)
        if (not path or (name in names) != (i % 2 == 0)
                or path.stat().st_size != size or path.stat().st_mtime_ns != modified):
            raise ValueError("Sources differ from phase 13")
        paths.append(path)
    if len(set(paths)) != len(paths):
        raise ValueError("Duplicate plan entry")
    return paths


def outcome(result, expected):
    if expected is None:
        return "falseAccept" if result["accepted"] else "rejected"
    if not result["accepted"]:
        return "missed"
    return "correct" if result["candidates"][0]["name"] == expected else "wrong"


def run(args):
    plan = json.loads((args.study/"plan.json").read_text())
    baseline = json.loads((args.study/"report.json").read_text())
    speech = read_audio(args.speech)
    if (plan["manifest"] != manifest_id(args.catalog) or plan["manifest"] != baseline["manifest"]
            or plan["voice"] != hashlib.sha256(speech.tobytes()).hexdigest()
            or plan["cases"] != list(CASES) or plan["seed"] != baseline["seed"]
            or not 1 <= baseline["size"] == baseline["target"] <= 512
            or len(plan["inputs"]) != 2*baseline["size"]):
        raise ValueError("Expected matching inputs and complete phase 13 study")
    started = perf_counter()
    index = TuningIndex(args.catalog, args.index)
    paths = sources(plan, args.known, args.unknown, index.names)
    seed_base = plan["seed"]
    reports = args.holdout_reports or args.fresh_reports or args.coherence_reports
    if reports:
        args.confidence, args.robustness, args.adaptive = reports
        excluded, _ = previous_ids(index, args)
        excluded.update(p.stem for p in paths)
        seed_base = 1401
        paths = select_tracks(index.names, args.known, args.unknown, 15, random.Random(seed_base),
                              exclude=excluded)
        if args.fresh_reports or args.coherence_reports:
            excluded.update(p.stem for p in paths)
            seed_base = 1501
            paths = select_tracks(index.names, args.known, args.unknown, 15, random.Random(seed_base),
                                  exclude=excluded)
        if args.coherence_reports:
            excluded.update(p.stem for p in paths)
            seed_base = 1601
            paths = select_tracks(index.names, args.known, args.unknown, 50, random.Random(seed_base),
                                  exclude=excluded)
    catalog = Catalog(args.catalog) if args.hybrid else None
    args.output.mkdir(parents=True, mode=0o700)
    save(args.output/"inputs.json", [p.stem for p in paths])
    totals = {k: dict(correct=0, wrong=0, missed=0, falseAccept=0, rejected=0) for k in CASES}
    spectral = {k: v.copy() for k, v in totals.items()}
    verified = {k: v.copy() for k, v in totals.items()}
    reasons = {}
    times = []
    for i, path in enumerate(paths):
        audio = read_audio(path)
        seed = seed_base+i
        start = random.Random(seed).randint(0, len(audio)-LENGTH)
        rows = {}
        for k, clip in cases(audio[start:start+LENGTH], speech, seed):
            expected = path.stem if i%2 == 0 else None
            if catalog:
                result = lab_hybrid.search(index, catalog, clip)
                base = result["spectral"]
                spectral[k][outcome(base, expected)] += 1
                key = result["reason"]
                reasons[key] = reasons.get(key, 0)+1
                result["outcome"] = outcome(dict(base, accepted=result["accepted"]), expected)
                if args.coherence_reports:
                    check = lab_coherence.verify(index, clip, base, result)
                    check["outcome"] = outcome(dict(base, accepted=check["accepted"]), expected)
                    verified[k][check["outcome"]] += 1
                    result["verification"] = check
            else:
                result = index.search(clip)
                result["outcome"] = outcome(result, expected)
            totals[k][result["outcome"]] += 1
            times.append(result["totalMs"])
            rows[k] = result
        save(args.output/f"track-{i:04}.json", rows)
        if (i+1)%10 == 0 or i+1 == len(paths):
            print(f"{i+1}/{len(paths)} tracks, {len(times)} queries, {perf_counter()-started:.1f}s", flush=True)
    report = dict(version=VERSION, manifest=plan["manifest"],
         seed=seed_base, size=len(paths)//2, outcomes=totals,
         latency=np.round(np.percentile(times, [50, 95]), 2).tolist())
    if catalog:
        report.update(hybridVersion=lab_hybrid.VERSION, spectral=spectral, reasons=reasons,
                      tail=np.round(np.percentile(times, [99, 100]), 2).tolist())
    if args.coherence_reports:
        report.update(coherenceVersion=lab_coherence.VERSION, threshold=lab_coherence.THRESHOLD,
                      verified=verified)
    save(args.output/"report.json", report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hybrid", action="store_true", help="Compare spectral and conditional voting")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--holdout-reports", type=Path, nargs=3,
                        metavar=("CONFIDENCE", "ROBUSTNESS", "ADAPTIVE"),
                        help="Test 30+30 fresh IDs instead of replaying phase 13")
    group.add_argument("--fresh-reports", type=Path, nargs=3,
                       metavar=("CONFIDENCE", "ROBUSTNESS", "ADAPTIVE"),
                       help="Test 30+30 new IDs excluding the phase 14 holdout too")
    group.add_argument("--coherence-reports", type=Path, nargs=3,
                       metavar=("CONFIDENCE", "ROBUSTNESS", "ADAPTIVE"),
                       help="Compare hybrid and coherence on 100+100 IDs excluding phases 10-15")
    for name in ("catalog", "index", "study", "known", "unknown", "speech", "output"):
        parser.add_argument("--"+name, type=Path, required=True)
    args = parser.parse_args()
    if args.coherence_reports:
        args.hybrid = True
    run(args)
