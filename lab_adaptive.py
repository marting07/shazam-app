"""Blind speed hypotheses, shared by the live lab and held-out evaluation."""

import argparse
import json
from pathlib import Path
import random

import numpy as np
from scipy import signal

import fingerprint as fp
from lab_catalog import Catalog, RATE
from lab_confidence import (LENGTH, ORIGINAL, accepts, evaluate, features, manifest_id, read_audio,
                            select_tracks)
from lab_robustness import CONDITIONS, paired_search, sample, variants


SPEEDS = (-2, 2)
VERSION = 1


def compensate(audio, percent):
    if percent not in SPEEDS or len(audio) != LENGTH:
        raise ValueError("Expected five seconds and a supported speed hypothesis")
    result = signal.resample_poly(audio, 100 + percent, 100)[:LENGTH]
    return np.pad(result, (0, LENGTH - len(result)))


def direct(row, rule):
    # A dominant peak can survive attenuation even when many votes are scattered.
    return accepts(row, rule) or (row["score"] >= 40 and accepts(row, (50, .5)))


def decide(row, rule, search):
    """Return the selected speed and evidence, or abstain on competing corrections."""
    if direct(row, rule):
        return 0, row
    if not row["score"]:
        return None
    candidates = [(p, r) for p, r in zip(SPEEDS, search(), strict=True)
                  if r["score"] >= 40 and accepts(r, (50, 1))]
    return candidates[0] if len(candidates) == 1 else None


def live_decision(catalog, audio, result, rule):
    trials = []

    def record(percent, data):
        row = features(data)
        leader = data["candidates"][0]["name"] if row["score"] else None
        trials.append(dict(percent=percent, leader=leader, score=row["score"],
                           second=row["second"], votes=row["votes"]))
        return row

    def retry():
        for p in SPEEDS:
            peaks = fp._compute_constellation_map(compensate(audio, p), RATE)
            if len(peaks) > 25000:
                raise ValueError("Peak limit exceeded")
            yield record(p, catalog.search(fp._generate_hashes(peaks)))

    selected = decide(record(0, result), rule, retry)
    return dict(selected=selected[0] if selected else None, trials=trials)


def fresh_sample(names, known, unknown, prior, study, size, seed):
    calibration = select_tracks(names, known, unknown, prior["size"], random.Random(prior["seed"]))
    stress = sample(names, known, unknown, prior, study["size"], study["seed"])
    exclude = {p.stem for p in calibration + stress}
    return select_tracks(names, known, unknown, (size+1)//2, random.Random(seed),
                         exclude=exclude)[:2*size]


def run(catalog, paths, speech, seed, rule):
    base = {k: [] for k in CONDITIONS}
    adaptive = {k: [] for k in CONDITIONS}
    for i, path in enumerate(paths):
        audio = read_audio(path)
        start = random.Random(seed+i).randint(0, len(audio)-LENGTH)
        clips = variants(audio[start:start+LENGTH], speech, seed+i)
        expected = catalog.names.index(path.stem) if path.stem in catalog.names else None
        raw = paired_search(catalog, list(clips.values()), expected)
        choices = []
        for (key, clip), row in zip(clips.items(), raw, strict=True):
            def retry():
                return paired_search(catalog, [compensate(clip, p) for p in SPEEDS], expected)

            selected = decide(row, rule, retry)
            base[key].append(row)
            # Use the same evaluator for all three rules. Abstentions have no winning votes.
            adaptive[key].append(selected[1] if selected else dict(row, score=0))
            choices.append(selected[0] if selected else None)
        print(f"{i+1}/{len(paths)} {path.stem} start={start} choices={choices}", flush=True)
    return {k: [evaluate(base[k], ORIGINAL), evaluate(base[k], rule), evaluate(adaptive[k], ORIGINAL)]
            for k in CONDITIONS}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("catalog", "known", "unknown", "speech", "confidence", "robustness", "output"):
        parser.add_argument("--"+name, type=Path, required=True)
    parser.add_argument("--seed", type=int, default=1201)
    parser.add_argument("--per-class", type=int, default=4)
    args = parser.parse_args()
    if not 1 <= args.per_class <= 512 or args.output.exists():
        parser.error("Use 1 to 512 tracks per class and a new report path")
    prior = json.loads(args.confidence.read_text())
    study = json.loads(args.robustness.read_text())
    if (prior["manifest"] != manifest_id(args.catalog)
            or any(prior[k] != study[k] for k in ("manifest", "margin", "concentration"))):
        parser.error("Expected matching catalog and rules")
    catalog = Catalog(args.catalog)
    paths = fresh_sample(catalog.names, args.known, args.unknown, prior, study, args.per_class, args.seed)
    rule = prior["margin"], prior["concentration"]
    outcomes = run(catalog, paths, read_audio(args.speech), args.seed, rule)
    report = dict(version=VERSION, manifest=prior["manifest"], seed=args.seed, size=args.per_class,
                  margin=rule[0], concentration=rule[1], outcomes=outcomes)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream)


if __name__ == "__main__":
    main()
