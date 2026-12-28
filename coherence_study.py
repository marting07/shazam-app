"""Prepare a local ROC sweep and bounded peak maps from trusted lab runs."""

import argparse
from collections import Counter
import json
from pathlib import Path
import random

import numpy as np
from scipy.ndimage import maximum_filter

import lab_coherence as check
from lab_confidence import LENGTH, manifest_id, read_audio
from lab_scale import CASES, cases
from lab_tuning import TuningIndex, spectrum


def sweep(rows):
    # A threshold of zero reproduces phase 15, including fingerprint confirmations.
    counts = []
    for step in range(101):
        kept = Counter(outcome for outcome, score in rows if score >= step/100)
        counts.append([kept[k] for k in ("correct", "wrong", "falseAccept")])
    return counts


def peaks(matrix):
    mask = (matrix == maximum_filter(matrix, size=(3, 5))) & (matrix > .04)
    points = np.argwhere(mask)
    order = np.argsort(-matrix[mask], kind="stable")[:350]
    return points[order].tolist()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def validation(folder, manifest):
    report = read(folder/"report.json")
    ids = read(folder/"inputs.json")
    if (report["manifest"] != manifest or report["seed"] != 1601 or report["size"] != 100
            or report["coherenceVersion"] != check.VERSION or report["threshold"] != check.THRESHOLD
            or len(ids) != 200 or len(set(ids)) != len(ids)):
        raise ValueError("Expected completed phase 16 evaluation")
    rows = []
    for i in range(len(ids)):
        track = read(folder/f"track-{i:04}.json")
        if set(track) != set(CASES):
            raise ValueError("Incomplete track")
        for row in track.values():
            if row["accepted"]:
                score = 1. if row["reason"] == "confirmed" else row["verification"]["score"]
                rows.append((row["outcome"], score))
    curve = sweep(rows)
    for key, step in (("outcomes", 0), ("verified", check.THRESHOLD)):
        totals = [sum(report[key][k][field] for k in CASES)
                  for field in ("correct", "wrong", "falseAccept")]
        if curve[step] != totals:
            raise ValueError("Inconsistent ROC counts")
    return curve, set(ids)


def examples(args, index, excluded):
    folder = args.examples
    report = read(folder/"report.json")
    names = read(folder/"inputs.json")
    if (report["seed"] != 1501 or report["manifest"] != manifest_id(args.catalog)
            or len(names) != 60 or len(set(names)) != 60 or excluded.intersection(names)):
        raise ValueError("Expected separate phase 15 validation examples")
    known = {p.stem: p for p in args.known.rglob("*.wav")}
    unknown = {p.stem: p for p in args.unknown.rglob("*") if p.suffix in (".mp3", ".wav")}
    voice = read_audio(args.speech)
    errors, control, rows = [], [], []
    for i, name in enumerate(names):
        track = read(folder/f"track-{i:04}.json")
        if set(track) != set(CASES) or (name in index.names) != (i%2 == 0):
            raise ValueError("Inconsistent phase 15 inputs")
        if not any(row["accepted"] for row in track.values()):
            continue
        seed = report["seed"]+i
        audio = read_audio((unknown if i%2 else known)[name])
        start = random.Random(seed).randint(0, len(audio)-LENGTH)
        for key, clip in cases(audio[start:start+LENGTH], voice, seed):
            result = track[key]
            if not result["accepted"]:
                continue
            spectral = result["spectral"]
            best = spectral["candidates"][0]
            replay = index.search(clip)
            if (not replay["candidates"] or replay["candidates"][0]["name"] != best["name"]
                    or abs(replay["candidates"][0]["score"]-best["score"]) > .001):
                raise ValueError("Example differs from saved phase 15 query")
            evidence = check.verify(index, clip, spectral, result)
            rows.append((result["outcome"], 1. if result["reason"] == "confirmed" else evidence["score"]))
            if (result["outcome"] != "falseAccept"
                    and (control or key != "speed" or result["outcome"] != "correct")):
                continue
            ref = index.track(index.names.index(best["name"]))
            x, y = check.aligned(spectrum(clip), ref, best)
            item = dict(source=name, target=best["name"], condition=key, speed=best["speed"],
                        semitones=best["semitones"], gap=spectral["gap"], query=peaks(x),
                        reference=peaks(y), confirmed=result["reason"] == "confirmed",
                        falseAccept=result["outcome"] == "falseAccept",
                        **evidence)
            if result["outcome"] == "falseAccept":
                if len(errors) < 12:
                    errors.append(item)
            else:
                control.append(item)
    return errors+control, sweep(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("catalog", "index", "known", "unknown", "speech", "validation", "examples", "output"):
        parser.add_argument("--"+name, type=Path, required=True)
    args = parser.parse_args()
    manifest = manifest_id(args.catalog)
    curve, excluded = validation(args.validation, manifest)
    index = TuningIndex(args.catalog, args.index)
    items, design = examples(args, index, excluded)
    if not items:
        parser.error("No examples available")
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(dict(version=check.VERSION, manifest=manifest, threshold=check.THRESHOLD,
                       perClass=100*len(CASES), curve=curve, design=design, examples=items), out,
                  allow_nan=False)


if __name__ == "__main__":
    main()
