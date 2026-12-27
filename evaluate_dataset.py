"""
Evaluate recognition accuracy on a real WAV dataset.

This script builds an in-memory fingerprint index from WAV files and then
queries short excerpts sampled from each track to estimate top-1 accuracy.
"""

from __future__ import annotations

import argparse
import csv
import os
import random
import statistics
import tempfile
import time
from typing import List
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.io.wavfile import write as wavwrite

from batch_runtime import suspended_cyclic_gc
from fingerprint import FingerprintDB, to_mono_float32


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Evaluate MiniShazam on a WAV dataset.")
    parser.add_argument(
        "--music-dir",
        required=True,
        help="Directory containing WAV files (recursive scan).",
    )
    parser.add_argument(
        "--clip-seconds",
        type=float,
        default=5.0,
        help="Query clip length in seconds.",
    )
    parser.add_argument(
        "--max-tracks",
        type=int,
        default=100,
        help="Maximum number of tracks to evaluate.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed for deterministic sampling.",
    )
    parser.add_argument(
        "--min-score",
        type=int,
        default=5,
        help="Minimum score considered a valid match.",
    )
    parser.add_argument(
        "--db-path",
        default=None,
        help="Optional path to prebuilt fingerprint DB (.pkl). If set, skips index rebuilding.",
    )
    parser.add_argument(
        "--failures-csv",
        default=None,
        help="Optional CSV output path for per-track failures.",
    )
    parser.add_argument(
        "--coverage-csv",
        default=None,
        help="Optional CSV describing planned query selection and unresolved indexed tracks.",
    )
    parser.add_argument(
        "--strict-coverage",
        action="store_true",
        help="Fail before queries if any indexed track lacks a filename or an existing audio file.",
    )
    parser.add_argument("--require-all-correct", action="store_true",
                        help="Exit unsuccessfully if any evaluated query is rejected or misidentified.")
    args = parser.parse_args()
    if args.max_tracks <= 0:
        parser.error("--max-tracks must be positive.")
    outputs = set()
    for name in (args.coverage_csv, args.failures_csv):
        if not name:
            continue
        path = Path(name)
        if path.suffix.lower() != ".csv" or path.is_symlink():
            parser.error("Diagnostic outputs must be .csv files, not symbolic links.")
        if path.exists() and (not path.is_file() or path.stat().st_nlink > 1):
            parser.error("Refusing to overwrite a shared or non-regular output file.")
        resolved = path.resolve()
        if args.db_path and resolved == Path(args.db_path).resolve():
            parser.error("Diagnostic output cannot overwrite the input database.")
        if resolved in outputs:
            parser.error("--coverage-csv and --failures-csv must use different output paths.")
        outputs.add(resolved)
    return args


def list_wav_files(music_dir: str) -> List[str]:
    files: List[str] = []
    for root, _, names in os.walk(music_dir):
        for name in names:
            if name.lower().endswith(".wav"):
                files.append(os.path.join(root, name))
    return sorted(files)


def make_query_clip(path: str, clip_seconds: float, rng: random.Random) -> str:
    sr, audio = wavfile.read(path)
    audio = to_mono_float32(audio)
    clip_len = max(1, int(sr * clip_seconds))
    if len(audio) <= clip_len:
        clip = audio
    else:
        start = rng.randint(0, len(audio) - clip_len)
        clip = audio[start:start + clip_len]

    clip_i16 = np.int16(np.clip(clip, -1.0, 1.0) * 32767)
    fd, tmp_path = tempfile.mkstemp(prefix="query_", suffix=".wav")
    os.close(fd)
    wavwrite(tmp_path, sr, clip_i16)
    return tmp_path


def percentile(values: list[int], p: float) -> float:
    if not values:
        return 0.0
    sorted_vals = sorted(values)
    idx = int(round((p / 100.0) * (len(sorted_vals) - 1)))
    idx = max(0, min(idx, len(sorted_vals) - 1))
    return float(sorted_vals[idx])


def print_score_summary(label: str, scores: list[int]) -> None:
    if not scores:
        print(f"{label}: n=0")
        return
    med = statistics.median(scores)
    p90 = percentile(scores, 90.0)
    print(
        f"{label}: n={len(scores)} min={min(scores)} median={med:.2f} p90={p90:.2f} max={max(scores)}"
    )


def build_expected_from_loaded_db(
    db: FingerprintDB,
    music_dir: str,
    max_tracks: int,
    rng: random.Random,
    *,
    strict_coverage: bool = False,
    coverage_csv: str | None = None,
) -> dict[int, str]:
    """Report full index coverage before returning a reproducible query subset."""
    if max_tracks <= 0:
        raise ValueError("max_tracks must be positive.")
    expected: dict[int, str] = {}
    rows: list[dict[str, str]] = []
    missing_filename = 0
    missing_file = 0
    root = Path(music_dir).resolve()
    for track_id, meta in db.metadata.items():
        filename = meta.get("filename")
        if not filename:
            status = "missing_filename"
            missing_filename += 1
        else:
            if not isinstance(filename, str) or Path(filename).is_absolute():
                raise ValueError("Expected a relative WAV filename in database metadata")
            resolved_path = (root / filename).resolve()
            if not resolved_path.is_relative_to(root) or resolved_path.suffix.lower() != ".wav":
                raise ValueError("Database filename must reference a WAV inside --music-dir")
            wav_path = str(resolved_path)
            if os.path.isfile(wav_path):
                expected[track_id] = wav_path
                status = "selected"
            else:
                status = "missing_file"
                missing_file += 1
        rows.append({
            "track_id": str(track_id),
            "title": str(meta.get("title", "")),
            "filename": str(filename or ""),
            "status": status,
        })

    resolved = len(expected)
    track_ids = list(expected.keys())
    if len(track_ids) > max_tracks:
        sampled = set(rng.sample(track_ids, max_tracks))
        expected = {tid: expected[tid] for tid in track_ids if tid in sampled}
    for row in rows:
        if row["status"] == "selected" and int(row["track_id"]) not in expected:
            row["status"] = "not_selected"

    total = len(db.metadata)
    coverage = (resolved / total) * 100.0 if total else 0.0
    print(f"Database tracks: {total}", flush=True)
    print(f"Resolved audio files: {resolved}/{total} ({coverage:.2f}%)", flush=True)
    print(f"Missing filename metadata: {missing_filename}", flush=True)
    print(f"Missing audio files: {missing_file}", flush=True)
    print(f"Not selected by --max-tracks: {resolved - len(expected)}", flush=True)
    print(f"Query tracks selected: {len(expected)}", flush=True)
    if coverage_csv:
        write_coverage_csv(coverage_csv, rows)
        print(f"Coverage details written to: {os.path.abspath(coverage_csv)}", flush=True)
    excluded = missing_filename + missing_file
    if excluded:
        print(
            f"WARNING: {excluded} indexed tracks are unresolved. Accuracy applies only "
            "to selected, resolved tracks. Use --coverage-csv for details or "
            "--strict-coverage to fail.",
            flush=True,
        )
        if strict_coverage:
            raise RuntimeError(
                f"Strict coverage failed: {excluded}/{total} indexed tracks are unresolved; "
                "no recognition queries were run."
            )
    if not expected:
        raise RuntimeError(
            "Loaded DB metadata did not resolve to WAV files under --music-dir."
        )
    return expected


def write_coverage_csv(path: str, rows: list[dict[str, str]]) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["track_id", "title", "filename", "status"])
        writer.writeheader()
        writer.writerows(rows)


def write_failures_csv(path: str, rows: list[dict[str, str]]) -> None:
    fieldnames = [
        "expected_track_id",
        "expected_title",
        "expected_file",
        "predicted_top1_id",
        "predicted_top1_title",
        "top1_score",
        "rejected",
        "top3_hit",
        "top5_hit",
        "candidates_top5",
    ]
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    with suspended_cyclic_gc():
        _run()


def _run() -> None:
    args = parse_args()
    music_dir = os.path.abspath(args.music_dir)
    rng = random.Random(args.seed)

    if not os.path.isdir(music_dir):
        raise FileNotFoundError(f"Music directory not found: {music_dir}")

    if args.db_path:
        db_path = os.path.abspath(args.db_path)
        if not os.path.isfile(db_path):
            raise FileNotFoundError(f"Fingerprint DB not found: {db_path}")
        print(f"Loading database from {db_path}...", flush=True)
        db = FingerprintDB.load(db_path)
    else:
        all_files = list_wav_files(music_dir)
        if not all_files:
            raise RuntimeError(f"No .wav files found under: {music_dir}")
        discovered = len(all_files)
        if len(all_files) > args.max_tracks:
            all_files = rng.sample(all_files, args.max_tracks)

        print(f"Source WAV files discovered: {discovered}", flush=True)
        print(f"Source WAV files not indexed by --max-tracks: {discovered - len(all_files)}", flush=True)
        print(f"Building database with {len(all_files)} tracks...", flush=True)
        db = FingerprintDB()
        for wav_path in all_files:
            rel = os.path.relpath(wav_path, music_dir)
            db.add_track(
                wav_path,
                {"title": os.path.splitext(os.path.basename(wav_path))[0], "filename": rel}
            )

    expected_by_id = build_expected_from_loaded_db(
        db, music_dir, args.max_tracks, rng,
        strict_coverage=args.strict_coverage, coverage_csv=args.coverage_csv,
    )
    if args.db_path:
        print(f"Using {len(expected_by_id)} tracks from loaded DB for evaluation...", flush=True)

    print("Running recognition queries...", flush=True)
    attempts = 0
    correct_top1 = 0
    correct_top3 = 0
    correct_top5 = 0
    rejected = 0
    top1_scores_all: list[int] = []
    top1_scores_accepted: list[int] = []
    failure_rows: list[dict[str, str]] = []
    query_start = time.monotonic()

    for track_id, wav_path in expected_by_id.items():
        query_path = make_query_clip(wav_path, args.clip_seconds, rng)
        try:
            candidates = db.recognise_topk(query_path, k=5)
        finally:
            try:
                os.remove(query_path)
            except OSError:
                pass

        attempts += 1
        predicted_id = candidates[0][0] if candidates else None
        score = candidates[0][1] if candidates else 0
        top_ids_3 = [cid for cid, _ in candidates[:3]]
        top_ids_5 = [cid for cid, _ in candidates[:5]]
        top1_scores_all.append(score)

        if track_id in top_ids_3:
            correct_top3 += 1
        if track_id in top_ids_5:
            correct_top5 += 1

        is_rejected = predicted_id is None or score < args.min_score
        if is_rejected:
            rejected += 1
            is_top1_correct = False
        else:
            top1_scores_accepted.append(score)
            is_top1_correct = predicted_id == track_id
            if is_top1_correct:
                correct_top1 += 1

        if not is_top1_correct:
            expected_meta = db.metadata.get(track_id, {})
            predicted_meta = db.metadata.get(predicted_id, {}) if predicted_id is not None else {}
            failure_rows.append({
                "expected_track_id": str(track_id),
                "expected_title": str(expected_meta.get("title", "")),
                "expected_file": os.path.relpath(wav_path, music_dir),
                "predicted_top1_id": "" if predicted_id is None else str(predicted_id),
                "predicted_top1_title": str(predicted_meta.get("title", "")),
                "top1_score": str(score),
                "rejected": str(is_rejected),
                "top3_hit": str(track_id in top_ids_3),
                "top5_hit": str(track_id in top_ids_5),
                "candidates_top5": "|".join([f"{cid}:{cscore}" for cid, cscore in candidates[:5]]),
            })

        if attempts % 25 == 0 or attempts == len(expected_by_id):
            print(
                f"Queries completed: {attempts}/{len(expected_by_id)}; "
                f"elapsed={time.monotonic() - query_start:.1f}s",
                flush=True,
            )

    top1_accuracy = (correct_top1 / attempts) * 100.0 if attempts else 0.0
    top3_accuracy = (correct_top3 / attempts) * 100.0 if attempts else 0.0
    top5_accuracy = (correct_top5 / attempts) * 100.0 if attempts else 0.0
    rejection_rate = (rejected / attempts) * 100.0 if attempts else 0.0

    print(f"Tracks evaluated: {attempts}")
    print(f"Accuracy denominator: {attempts} evaluated query tracks")
    print(f"Top-1 accuracy: {top1_accuracy:.2f}%")
    print(f"Top-3 hit rate: {top3_accuracy:.2f}%")
    print(f"Top-5 hit rate: {top5_accuracy:.2f}%")
    print(f"Rejected (score < {args.min_score}): {rejection_rate:.2f}%")
    print_score_summary("Top-1 score stats (all queries)", top1_scores_all)
    print_score_summary("Top-1 score stats (accepted queries)", top1_scores_accepted)

    if args.failures_csv:
        write_failures_csv(args.failures_csv, failure_rows)
        print(f"Failure details written to: {os.path.abspath(args.failures_csv)}")
    if args.require_all_correct and correct_top1 != attempts:
        raise SystemExit(f"Recognition check failed: {correct_top1}/{attempts} correct.")


if __name__ == "__main__":
    main()
