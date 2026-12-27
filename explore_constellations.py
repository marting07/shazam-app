"""Generate an offline, interactive explanation of a MiniShazam query."""

import argparse
import base64
from collections import Counter
import json
from pathlib import Path
import random

import numpy as np
from scipy.fft import fft
from scipy.signal import stft, windows

import educational_dsp as edu
import fingerprint as fp
from evaluate_dataset import make_query_clip


def trace_candidate(db, hashes, track_id):
    # Keep multiplicity: several different hashes can vote at the same coordinates.
    dots = Counter()
    offsets = Counter()
    for token, query_time in hashes:
        for candidate, ref_time in db.hash_table.get(token, ()):
            if candidate == track_id:
                dots[query_time, ref_time] += 1
                offsets[ref_time - query_time] += 1
    return {
        "dots": [[q, t, n] for (q, t), n in dots.items()],
        "hist": offsets.most_common(),
    }


def recognition(db, names, peaks):
    """Hold the reference index and pairing policy constant across both queries."""
    tracks = [{"id": i, "name": name} for i, name in names.items()]

    hashes = fp._generate_hashes(peaks)
    scores = db._score_tracks(hashes)
    for track in tracks:
        track.update(trace_candidate(db, hashes, track["id"]))
        track["hits"] = {
            str(token): [t for candidate, t in db.hash_table.get(token, ())
                         if candidate == track["id"]]
            for token in {h for h, _ in hashes}
        }
        track["score"] = scores.get(track["id"], 0)
        if track["score"] != max((n for _, n in track["hist"]), default=0):
            raise RuntimeError("Offset histogram disagrees with the engine")

    return {"tracks": tracks, "peaks": peaks.tolist(), "hashes": hashes}


def heatmap(db_scale):
    # Only the rendered image is quantized. Comparisons use the original spectra.
    pixels = np.clip((db_scale + 85) * 3, 0, 255).astype(np.uint8)
    return base64.b64encode(pixels.tobytes()).decode("ascii")


def compare_series(manual, reference):
    manual = np.asarray(manual)
    error = np.abs(manual - reference)
    return {
        "manual": np.abs(manual).tolist(), "reference": np.abs(reference).tolist(),
        "error": error.tolist(), "max": float(error.max()),
    }


def transform_lessons(audio, window):
    # Both transforms see the same unwindowed samples around the largest excursion.
    length = 128
    start = min(max(int(np.argmax(np.abs(audio))) - length // 2, 0), len(audio) - length)
    excerpt = audio[start:start + length].tolist()
    reference = fft(excerpt)
    trace = {}
    direct, fast = edu.dft(excerpt), edu.fft(excerpt, trace=trace)
    # Rank by energy in the real signal, including both conjugate bins.
    components = sorted(edu.real_components(direct),
                        key=lambda term: term[1] * abs(direct[term[0]]), reverse=True)
    return {
        "start": start, "length": length,
        "samples": excerpt, "components": components,
        "order": trace["order"],
        "stages": [[[z.real, z.imag] for z in row] for row in trace["stages"]],
        "dft": compare_series(direct, reference),
        "fft": compare_series(fast, reference),
        "fftVsDft": float(np.max(np.abs(np.subtract(fast, direct)))),
        "hann": compare_series(edu.hann(window), windows.hann(window, sym=False)),
    }


def peak_detail(columns, t, f):
    """Show how close a disputed maximum is to its strongest neighbour."""
    neighbours = [columns[i][j] for i in range(max(0, t-1), min(len(columns), t+2))
                  for j in range(max(0, f-1), min(len(columns[i]), f+2)) if (i, j) != (t, f)]
    return [float(columns[t][f]), float(max(neighbours))]


def analyse(query, references):
    db = fp.FingerprintDB()
    names = {db.add_track(str(path)): path.stem for path in references}
    sr, audio = db._load_audio_mono_float32(str(query))
    window, hop = fp.FINGERPRINT_WINDOW_SIZE, fp.FINGERPRINT_HOP_LENGTH
    if len(audio) < window:
        raise ValueError(f"Lab query needs at least {window} samples after resampling")
    peaks = fp._compute_constellation_map(audio, sr)
    result = recognition(db, names, peaks)
    _, _, z = stft(audio, fs=sr, nperseg=window, noverlap=window - hop)
    db_scale = 20 * np.log10(np.abs(z) + 1e-10)

    lessons = transform_lessons(audio, window)
    columns = []
    errors = np.empty(z.shape)
    for t, frame in enumerate(edu.stft(audio.tolist(), window, hop)):
        columns.append(edu.decibels(frame))
        errors[:, t] = np.abs(frame - z[:, t])
    if len(columns) != z.shape[1]:
        raise RuntimeError("STFT frame counts disagree")
    manual_peaks = np.asarray(edu.local_peaks(columns, fp.FINGERPRINT_AMP_MIN),
                              dtype=np.intp).reshape(-1, 2)
    lessons["stft"] = {
        "max": float(errors.max()), "perFrame": errors.max(axis=0).tolist(),
        "rms": float(np.sqrt(np.mean(errors ** 2))),
    }
    alternate = recognition(db, names, manual_peaks)
    common = Counter(result["hashes"]) & Counter(alternate["hashes"])
    lessons["commonHashes"] = sum(common.values())
    ref_coords = set(map(tuple, result["peaks"]))
    manual_coords = set(map(tuple, alternate["peaks"]))
    lessons["commonPeaks"] = len(ref_coords & manual_coords)
    if ref_coords != manual_coords:
        t, f = min(ref_coords ^ manual_coords)
        lessons["difference"] = {
            "frame": t, "bin": f, "inManual": (t, f) in manual_coords,
            "manual": peak_detail(columns, t, f), "reference": peak_detail(db_scale.T, t, f),
        }
    # Both runs have finished. Avoid serializing thousands of identical votes.
    if alternate == result:
        alternate = {}
    alternate["pixels"] = heatmap(np.asarray(columns).T)
    return {
        **result, "manual": alternate, "lessons": lessons,
        "sr": sr, "hop": hop, "window": window, "threshold": fp.FINGERPRINT_AMP_MIN,
        "frames": z.shape[1], "rows": z.shape[0], "seconds": len(audio) / sr,
        "pixels": heatmap(db_scale),
        "frequencyBits": fp.HASH_FREQUENCY_BITS, "deltaBits": fp.HASH_TIME_DELTA_BITS,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="WAV from which to extract a 5 s query")
    parser.add_argument("comparison", type=Path, help="Second candidate WAV")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--output", type=Path, default=Path("data/results/constelaciones.html"))
    args = parser.parse_args()
    if args.output.suffix.lower() != ".html":
        parser.error("Use an .html output path")
    template = Path(__file__).with_name("docs") / "constellations.template.html"
    if args.output.exists() and args.output.samefile(template):
        parser.error("Choose an output path different from the source template")
    query = Path(make_query_clip(str(args.source), 5, random.Random(args.seed)))
    try:
        data = analyse(query, [args.source, args.comparison])
    finally:
        query.unlink(missing_ok=True)
    payload = json.dumps(data, separators=(",", ":")).replace("<", r"\u003c")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(template.read_text(encoding="utf-8").replace("__TRACE__", payload),
                           encoding="utf-8")
    print(args.output.resolve())
    print(f"{len(data['peaks'])} peaks, {len(data['hashes'])} hashes")
    print("Max complex STFT error:", data["lessons"]["stft"]["max"])
    print("Shared peaks:", data["lessons"]["commonPeaks"],
          "shared pairs:", data["lessons"]["commonHashes"])
    for track in data["tracks"]:
        print(track["name"], track["hist"][:3])


if __name__ == "__main__":
    main()
