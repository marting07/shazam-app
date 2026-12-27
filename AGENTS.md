# Shazam App AGENTS

## Purpose

Python MiniShazam prototype: fingerprint tracks, build an index, and identify songs from mic/query clips.

## Core Files

- Fingerprinting engine: `fingerprint.py`
- Build DB: `build_db.py`
- Desktop app: `app.py`
- Dataset prep (MP3 -> WAV): `prepare_fma.py`
- Batch evaluation: `evaluate_dataset.py`
- Long-run helper: `scripts/rebuild_fma_v2.sh`

## Dataset State

- FMA small is optional. For local testing, extract it under `data/public/fma_small/`.
- Working WAV subset flow is under `data/subsets/` (for example `fma_small_1000_wav`).
- Keep all large data outputs in `data/` and out of git (`.gitignore` already covers this).

## Typical Workflow

1. Create/activate `.venv`, install `requirements.txt`.
2. Convert MP3 dataset audio to WAV with `prepare_fma.py`.
3. Build fingerprint database with `build_db.py`.
4. Run evaluation with `evaluate_dataset.py`.
5. Optionally run detached overnight benchmark script for 999-track sweeps.

## Run Examples

- `python prepare_fma.py --input-dir /abs/path/fma_small --output-dir /abs/path/fma_wav --max-files 1000 --skip-existing`
- `python build_db.py --music-dir /abs/path/fma_wav --output data/db/fma_small_1000.pkl`
- `python app.py --db-path data/db/fma_small_1000.pkl`
- `python evaluate_dataset.py --music-dir /abs/path/fma_wav --max-tracks 500 --clip-seconds 5 --min-score 5`
- `bash scripts/rebuild_fma_v2.sh`

## Workflow Decisions

- Follow [SECURITY.md](SECURITY.md) before staging or publishing. Keep raw data,
  generated outputs, recordings and credentials local. Review explicit paths
  and get the owner's approval before any public push or pull request.

- Use `data/results/*.txt` for benchmark summaries and `data/results/*.log` for long-run logs.
- Each long run records its PID and state in `data/results/fma_small_999_v2_*_status.txt`.
- Current benchmark progression is 300 -> 500 -> 999 tracks; keep command lines reproducible and saved in `data/results/`.
