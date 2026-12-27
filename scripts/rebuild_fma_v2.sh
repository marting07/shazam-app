#!/bin/bash
set -Eeuo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
RUN_ID="${RUN_ID:-$(date +%Y%m%d_%H%M%S)_$$}"
MUSIC_DIR="${MUSIC_DIR:-data/subsets/fma_small_1000_wav}"
PREFIX="data/results/fma_small_999_v2_${RUN_ID}"
DB_OUT="data/db/fma_small_999_v2_${RUN_ID}.pkl"
LOG="${PREFIX}.log"
STATUS="${PREFIX}_status.txt"
EVAL_OUT="${PREFIX}_eval.txt"
FAILURES="${PREFIX}_failures.csv"
COVERAGE="${PREFIX}_coverage.csv"

mkdir -p data/db data/results
if [[ -e "$DB_OUT" || -e "$STATUS" || -e "$LOG" ]]; then
    echo "Run ID already exists; choose a new RUN_ID." >&2
    exit 1
fi
exec >> "$LOG" 2>&1

write_status() {
    {
        echo "state=$1"
        echo "pid=$$"
        echo "db_path=$DB_OUT"
        echo "music_dir=$MUSIC_DIR"
        echo "log=$LOG"
        echo "eval_out=$EVAL_OUT"
        echo "failures_csv=$FAILURES"
        echo "coverage_csv=$COVERAGE"
    } > "${STATUS}.tmp"
    mv "${STATUS}.tmp" "$STATUS"
}

on_exit() {
    local rc=$?
    if [[ "$rc" -ne 0 ]]; then
        write_status "failed_rc_${rc}"
        echo "Run failed with exit code $rc"
    fi
}
trap on_exit EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

write_status "building"
echo "Building version 2 index; existing databases will not be overwritten."
echo "Command: .venv/bin/python -u build_db.py --music-dir $MUSIC_DIR --output $DB_OUT"
.venv/bin/python -u build_db.py --music-dir "$MUSIC_DIR" --output "$DB_OUT"

write_status "evaluating"
echo "Evaluating the saved database, without rebuilding it."
echo "Command: .venv/bin/python -u evaluate_dataset.py --music-dir $MUSIC_DIR --db-path $DB_OUT --max-tracks 999 --clip-seconds 5 --min-score 5 --strict-coverage --coverage-csv $COVERAGE --failures-csv $FAILURES"
.venv/bin/python -u evaluate_dataset.py \
    --music-dir "$MUSIC_DIR" --db-path "$DB_OUT" \
    --max-tracks 999 --clip-seconds 5 --min-score 5 \
    --strict-coverage --coverage-csv "$COVERAGE" \
    --failures-csv "$FAILURES" > "$EVAL_OUT"
cat "$EVAL_OUT"
write_status "completed"
echo "Version 2 build and evaluation completed."
