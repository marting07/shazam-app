"""Generate an offline, interactive explanation of a MiniShazam query."""

import argparse
import base64
from collections import Counter
import json
from pathlib import Path
import random

import numpy as np
from scipy.signal import stft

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


def analyse(query, references):
    db = fp.FingerprintDB()
    tracks = []
    for path in references:
        track_id = db.add_track(str(path))
        tracks.append({"id": track_id, "name": path.stem})

    sr, audio = db._load_audio_mono_float32(str(query))
    peaks = fp._compute_constellation_map(audio, sr)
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

    # The display uses quantized magnitudes. Peaks and pairs above use full precision.
    window, hop = fp.FINGERPRINT_WINDOW_SIZE, fp.FINGERPRINT_HOP_LENGTH
    _, _, z = stft(audio, fs=sr, nperseg=window, noverlap=window - hop)
    db_scale = 20 * np.log10(np.abs(z) + 1e-10)
    pixels = np.clip((db_scale + 85) * 3, 0, 255).astype(np.uint8)
    return {
        "tracks": tracks, "peaks": peaks.tolist(), "hashes": hashes,
        "sr": sr, "hop": hop, "window": window, "threshold": fp.FINGERPRINT_AMP_MIN,
        "frames": z.shape[1], "rows": z.shape[0], "seconds": len(audio) / sr,
        "pixels": base64.b64encode(pixels.tobytes()).decode("ascii"),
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
    for track in data["tracks"]:
        print(track["name"], track["hist"][:3])


if __name__ == "__main__":
    main()
