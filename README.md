# MiniShazam (Python)

A simplified Shazam-style music recognizer built for learning and prototyping.

Before contributing, review the [publication safeguards](SECURITY.md) and
[licensing notes](docs/licencias.md). The project has no explicit license yet.

[Guía en español y auditoría del motor](docs/auditoria.md) · [Figuras del artículo de Wang](https://labrosa.ee.columbia.edu/~dpwe/papers/Wang03-shazam.pdf#page=2)

## Interactive lab (optional)

After the base setup, activate the project environment and run:

```bash
python -m pip install --require-hashes --only-binary=:all: -r requirements-lab.txt
python -m pip check
python lab_server.py
```

Open [the local lab](http://127.0.0.1:8765/). Stop it with Ctrl+C. It starts with
two generated tones. **Entrada → WAV local** uses one second from the trusted
file chosen at startup (default: `music_db/song_a.wav`). For an existing FMA subset:

```bash
python lab_server.py --wav data/subsets/fma_small_1000_wav/000/000200.wav --start 5.294 \
  --compare data/subsets/fma_small_1000_wav/000/000825.wav \
  --compare data/subsets/fma_small_1000_wav/000/000256.wav \
  --calibration-dir data/subsets/fma_small_1000_wav
```

The [interactive guide](docs/lab.md) covers sampling, windows, peak selection,
noise survival, pairing, an in-memory inverted index and step-by-step vote replay.
Choose **WAV local**, then **Votos → Final**. Exclude the source in
**Índice** to investigate accidental matches. **Ruido** changes the query only.
**ROC** runs a separate reference-engine experiment with 24 local tracks
(synthetic sweeps if you omit `--calibration-dir`). The lab does not read or write
production databases or estimate catalog-wide accuracy. The original app and
offline viewer do not need the optional packages.

Open [En vivo](http://127.0.0.1:8765/#listen) for the separate live catalog.
It indexes up to 30 seconds each of the startup WAV and comparison tracks, not
the calibration directory. **Demo sin micrófono** analyzes the selected WAV
without playback or capture. **Iniciar micrófono** requests browser permission
and sends up to five seconds of mono PCM to the loopback server for in-memory
analysis. Stop at any time or hide the tab. Use a browser with AudioWorklet
support. Keep the server local; never expose it through a tunnel.

### Full catalog (optional)

To compare the final live query against the entire local WAV subset, build a
separate packed index in a **new** directory under `data/`. This does not
load or replace a production pickle. For the 999-track subset:

```bash
python build_lab_catalog.py --music-dir data/subsets/fma_small_1000_wav \
  --output data/db/lab_catalog_999_v1 --expect 999
python lab_server.py --wav data/subsets/fma_small_1000_wav/000/000200.wav \
  --start 5.294 --catalog data/db/lab_catalog_999_v1
```

Open [Catálogo](http://127.0.0.1:8765/#catalog) and select **Probar demo**.
Use **Retirar la pista de la demo** to see the strongest competing matches.
The demo identifies the expected track by filename stem, not by audio verification.
Use unique stems and rebuild after changing the WAVs. The builder accepts
1 to 1024 trusted WAVs, 1 to 60 seconds each. Omit `--expect` for other sizes.
The initial disk read can take several seconds. See the [guide](docs/lab.md)
for the scoring limits and how to interpret a simulated exclusion.

### Confidence experiment (optional)

Use [phase 10](http://127.0.0.1:8765/#discrimination) to compare the five-vote
baseline with a rule requiring a relative lead and concentrated votes. For a
reproducible study, use trusted local files, an existing compact catalog and
a **new** report path. MP3 inputs require ffmpeg. No audio is downloaded.

```bash
python lab_confidence.py --catalog data/db/lab_catalog_999_v1 \
  --known data/subsets/fma_small_1000_wav --unknown data/public/fma_small \
  --seed 1042 --per-class 12 --output data/results/confidence.json
python lab_server.py --catalog data/db/lab_catalog_999_v1 \
  --confidence-report data/results/confidence.json \
  --wav data/subsets/fma_small_1000_wav/000/000200.wav --start 5.294
```

To inspect a pair independently, append `--inspect-pair FIRST.wav SECOND.wav`
and `--start-sample N` to the server command. This aligns a five-second
excerpt starting at sample N (44.1 kHz). The desktop app is unchanged.

### Acoustic robustness (optional)

[Phase 11](http://127.0.0.1:8765/#robustness) tests both rules on the same
five-second excerpts, without refitting. Keep the phase 10 catalog, source
directories and file IDs unchanged so the sampler can exclude the prior groups.
Use a trusted local voice clip (5 to 60 seconds, with permission), ffmpeg with
libmp3lame, and a new report path. The example runs 360 queries on 60 tracks.

```bash
python -u lab_robustness.py --catalog data/db/lab_catalog_999_v1 \
  --known data/subsets/fma_small_1000_wav --unknown data/public/fma_small \
  --confidence data/results/confidence.json --speech data/results/voice.wav \
  --seed 1101 --per-class 30 --output data/results/robustness.json
python lab_server.py --catalog data/db/lab_catalog_999_v1 \
  --confidence-report data/results/confidence.json \
  --robustness-report data/results/robustness.json --demo-speech data/results/voice.wav \
  --wav data/subsets/fma_small_1000_wav/000/000200.wav --start 5.294
```

Omit `--demo-speech` to view the report without preparing demo variants.
The [guide](docs/lab.md#11--robustez-acústica) explains the simulations and
confidence intervals. Neither the experiment nor the demo uses a microphone.

### Adaptive recognition (optional)

[Phase 12](http://127.0.0.1:8765/#adaptive) compares three decisions on
new IDs. Use the same directories, catalog and reports from phases 10 and 11.
The small pilot below tests four known and four absent tracks in six conditions.
Retries can triple the number of catalog searches. Choose a new output path.

```bash
python -u lab_adaptive.py --catalog data/db/lab_catalog_999_v1 \
  --known data/subsets/fma_small_1000_wav --unknown data/public/fma_small \
  --confidence data/results/confidence.json --robustness data/results/robustness.json \
  --speech data/results/voice.wav --seed 1201 --per-class 4 \
  --output data/results/adaptive.json
```

Append `--adaptive-report data/results/adaptive.json` to the phase 11
server command. Leave five seconds after `--start`. The speed demo does not
require `--demo-speech`. See the [guide](docs/lab.md#12--reconocimiento-adaptativo)
for the decision thresholds, limitations and manual microphone check.

### Scale study (optional)

[Phase 13](http://127.0.0.1:8765/#scale) evaluates 100 new known and 100
new absent IDs under ten conditions. Keep the earlier files, directories and
reports unchanged. Use a new output directory and ffmpeg with libmp3lame and
atempo in PATH. The full run can take hours.

```bash
python -u lab_scale.py --catalog data/db/lab_catalog_999_v1 \
  --known data/subsets/fma_small_1000_wav --unknown data/public/fma_small \
  --confidence data/results/confidence.json --robustness data/results/robustness.json \
  --adaptive data/results/adaptive.json --speech data/results/voice.wav \
  --per-class 100 --seed 1301 --output data/results/scale
```

Run only one writer per output directory. After an interruption, confirm that
the process has stopped and repeat the command with `--resume`. The plan
checks file IDs, sizes and timestamps, the voice input, catalog manifest,
rule version and sampling settings. Keep the same code and tools throughout.
Each completed track gets a checkpoint. `status.json` reports completed tracks,
not process liveness. `report.json` updates after every balanced pair.

Add `--scale-report data/results/scale/report.json` to the phase 12 server
command. Use **Actualizar** to reread the aggregate report. See the
[guide](docs/lab.md#13--evaluación-a-escala) for latency definitions.

### Spectral alignment (optional)

[Phase 14](http://127.0.0.1:8765/#tuning) adds an experimental log-frequency
index. Keep the phase 09 WAV directory and catalog unchanged. Use new output
directories. The speed demo needs five seconds of audio after `--start`.
Pitch shifts also require ffmpeg with atempo.

```bash
python lab_tuning.py --catalog data/db/lab_catalog_999_v1 \
  --music data/subsets/fma_small_1000_wav --output data/db/tuning_999_v1
python lab_server.py --catalog data/db/lab_catalog_999_v1 \
  --tuning-index data/db/tuning_999_v1 \
  --wav data/subsets/fma_small_1000_wav/000/000200.wav --start 5.294
```

To replay the completed phase 13 study with the same inputs and seed:

```bash
python -u evaluate_tuning.py --catalog data/db/lab_catalog_999_v1 \
  --index data/db/tuning_999_v1 --study data/results/scale \
  --known data/subsets/fma_small_1000_wav --unknown data/public/fma_small \
  --speech data/results/voice.wav --output data/results/tuning
```

Add `--tuning-index data/db/tuning_999_v1 --tuning-report data/results/tuning/report.json`
to the full phase 13 server command to display both studies. For a separate
30+30 track test, repeat the evaluation with a **different output directory**
and append `--holdout-reports data/results/confidence.json data/results/robustness.json data/results/adaptive.json`.
This excludes the IDs sampled in phases 10 through 13 using the same source
directories. Do not use that report as a paired comparison. See the
[guide](docs/lab.md#14--alineación-espectral) for scoring and timing details.

[Phase 15](http://127.0.0.1:8765/#hybrid) compares spectral matching with
conditional fingerprint confirmation. The same catalog and tuning index enable
the interactive comparison. Choose a five-second demo or start a capture
yourself in phase 08. The desktop recognizer is unchanged.

For paired results, repeat the phase 14 evaluation with `--hybrid` and
`--output data/results/hybrid`. For the independent sample, keep `--hybrid`,
change the output to `data/results/hybrid-fresh` and add
`--fresh-reports data/results/confidence.json data/results/robustness.json data/results/adaptive.json`.
Keep the original directories and reports unchanged to reproduce the exclusions.
Add `--hybrid-report data/results/hybrid/report.json --hybrid-validation data/results/hybrid-fresh/report.json`
to the full phase 14 server command. See the [decision rules](docs/lab.md#15--decisión-híbrida).

[Phase 16](http://127.0.0.1:8765/#coherence) overlays aligned spectral peaks
from phase 15 errors and a correct control. It compares the hybrid with an
experimental filter on 100 new catalog tracks and 100 new absent IDs.
Repeat the phase 14 evaluation with `--output data/results/coherence-validation`
and append `--coherence-reports data/results/confidence.json data/results/robustness.json data/results/adaptive.json`.
Then prepare the two partial ROC curves from trusted local studies:

```bash
python coherence_study.py --catalog data/db/lab_catalog_999_v1 \
  --index data/db/tuning_999_v1 --known data/subsets/fma_small_1000_wav \
  --unknown data/public/fma_small --speech data/results/voice.wav \
  --examples data/results/hybrid-fresh --validation data/results/coherence-validation \
  --output data/results/coherence.json
```

Add `--coherence-report data/results/coherence.json` to the phase 15 server.
Use the same input directories, speech and indices throughout. The threshold
slider only explores saved counts. See the [guide](docs/lab.md#16--coherencia-temporal)
before interpreting design and validation results.

[Phase 17](http://127.0.0.1:8765/#collisions) replays shared keys and
compares three peak budgets on eight-second excerpts, **not full songs**.
Use the local FMA Small tree with ffmpeg on PATH. These are experimental
indexes, incompatible with the original catalog. Use new output folders.

```bash
python -u lab_collisions.py --music data/public/fma_small \
  --output data/db/collisions17 --workers 4
python -u collision_study.py --music data/public/fma_small \
  --index data/db/collisions17 --output data/results/collisions17
python lab_server.py --collision-report data/results/collisions17/report.json
```

Alternatively append the last flag to an existing lab command. The study
expects 1,000 to 8,192 distinct MP3 IDs and at least 100 eligible sources in
the first 300 shuffled files. Keep the same inputs between steps. See the
[experiment guide](docs/lab.md#17--colisiones-y-escala) for sampling and metrics.

## Offline viewer

After setup, generate an interactive, offline map of peaks, pairs and offset votes:

```bash
python explore_constellations.py music_db/song_a.wav music_db/song_b.wav
```

Open `data/results/constelaciones.html`. The first WAV supplies the query.
Both files are indexed locally. Use `--output` to keep multiple examples.

**Comparar motores** walks through the direct DFT, radix-2 FFT, periodic Hann,
STFT, peaks and alignment votes. Click either plot or move the shared cursor.
The first two steps use the same 128 samples near the largest absolute value.
The STFT and recognition steps use the whole query (up to five seconds).
Use **Primer pico distinto** when available to inspect a disagreement.
Switch engines above the full constellation map to inspect individual pairs
and the votes they cast. See the [Spanish walkthrough](docs/auditoria.md).

Open **Fourier** to add real cosine components in descending energy order or
inspect bit reversal and each FFT butterfly. The DFT and FFT lessons link to
the selected frequency. The Python transforms run during generation. The browser
calculates partial sums and displays the stored FFT states without a server.

The lab needs at least 4096 query samples at 44100 Hz. It embeds a 128-sample
excerpt, track names and derived data. Keep generated HTML private under `data/`.

It fingerprints audio by:
1. Computing spectrogram peak constellations
2. Hashing peak pairs into compact tokens
3. Matching by time-offset vote clustering

## Project Layout

- `fingerprint.py`: core fingerprinting + matching engine
- `educational_dsp.py`: standard-library transforms and peak detection for the lab
- `explore_constellations.py`: compares both query paths against one local index
- `build_db.py`: builds a fingerprint index (`.pkl`) from WAV files
- `app.py`: PyQt6 desktop app that records from microphone and identifies a song
- `prepare_fma.py`: converts MP3 dataset files to WAV recursively (ffmpeg)
- `evaluate_dataset.py`: quick benchmark utility for real WAV datasets
- `music_db/`: sample synthetic tracks + generated fingerprint DB

## Setup

Use CPython 3.13 (tested). The pinned runtime dependencies require Python
3.11 or later and compatible binary wheels. On Linux install PortAudio and
the Qt runtime system libraries. FFmpeg is needed only for MP3 conversion.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --require-hashes --only-binary=:all: -r requirements.txt
python -m pip check
```

## Quick Start (Synthetic Demo)

```bash
python build_db.py
python app.py
```

Press **Start Recording**, play one of the indexed songs, and check the match result.
The desktop app processes microphone input in memory. Batch evaluation still
creates temporary query clips from the input dataset.

This is an experimental recognizer. In a small test using three indexed tracks,
all 20 queries with other track IDs exceeded the app's acceptance threshold.
Treat matches for unknown recordings as unverified. See the [evaluation
method and limitations](docs/auditoria.md).

## Test With Real Music (Public Dataset)

Recommended dataset for first integration: **FMA small** (Free Music Archive).

Why FMA small:
- Public, research-friendly source
- Big enough to stress-test matching quality
- Small enough for local iteration

### Integration Workflow

1. Download FMA small audio locally (MP3 files).
2. Convert MP3 to WAV (16-bit PCM, mono preferred) with `prepare_fma.py`.
3. Build fingerprints from the WAV directory.
4. Run app or run batch evaluation.

Example conversion command (first 500 tracks):

```bash
python prepare_fma.py \
  --input-dir /absolute/path/to/fma_small \
  --output-dir /absolute/path/to/fma_wav \
  --max-files 500 \
  --skip-existing
```

Build DB from any folder (recursive):

```bash
python build_db.py --music-dir /absolute/path/to/fma_wav --output /absolute/path/to/fma_fingerprints.pkl
```

Run desktop app with that database:

```bash
python app.py --db-path /absolute/path/to/fma_fingerprints.pkl
```

Database saves write and flush a temporary file alongside the destination before
atomically replacing it. A failed save leaves an existing database unchanged;
atomic saving itself does not change the fingerprints. See the version 2
migration below for the required hash-format rebuild.
Allow free disk space for both the old database and its replacement. A forcibly
killed process can leave a hidden `.fingerprints.pkl.*.tmp` file behind.

## Regression Tests

```bash
python -m unittest discover -s tests -v
```

The save tests use temporary fixtures, not the downloaded datasets.
Audio normalization tests cover PCM16/PCM32 mono and stereo inputs and query
clip amplitude. The indexer, query loader, and evaluator share the same
normalization: scale integer samples before averaging channels.
Mono samples are unchanged by normalization. Indexes built with the old integer
stereo normalization also need rebuilding to use corrected fingerprints.

Indexing and both recognition paths use a fixed 44.1 kHz fingerprint sample
rate. Other-rate WAVs are normalized to mono and resampled with a polyphase
filter; 44.1 kHz audio bypasses resampling and remains unchanged. Evaluation
clips keep their source rate on disk and are resampled by the recognition loader.
Sample-rate tests cover cross-rate indexing and queries, duration preservation,
and the unchanged 44.1 kHz path. Resampling leaves 44.1 kHz samples unchanged;
old indexes containing tracks fingerprinted at other rates need rebuilding too.
Resampling cannot recover high frequencies absent from a low-rate recording.

## Version 2 Migration

Frequency hashes now use 12 bits per frequency bin and 12 bits for the time
delta (36-bit Python integers). The previous 10-bit frequency fields aliased
bins separated by 1024, losing information from the default 4096-point FFT.
Out-of-range bins and time-delta settings are rejected rather than truncated.

All old indexes, including existing 44.1 kHz FMA and synthetic-demo databases,
must be rebuilt from their WAV sources. The old tokens cannot be converted
losslessly. Saved files have a small version/configuration header, validated
before loading the large index. Unsupported formats or fingerprint settings
produce an explicit rebuild error. The restricted pickle reader rejects global
class/function references in both streams. Use plain data for metadata and
load only trusted, locally generated indexes. This format has no authentication
or memory limit. Evaluation requires relative WAV paths inside the dataset.

Keep old indexes and rebuild to a new filename:

```bash
mkdir -p data/db data/results
python build_db.py \
  --music-dir data/subsets/fma_small_1000_wav \
  --output data/db/fma_small_999_v2.pkl
python evaluate_dataset.py \
  --music-dir data/subsets/fma_small_1000_wav \
  --db-path data/db/fma_small_999_v2.pkl --max-tracks 999 \
  --failures-csv data/results/fma_small_999_v2_failures.csv
python app.py --db-path data/db/fma_small_999_v2.pkl
```

For a long build followed by evaluation, use `bash scripts/rebuild_fma_v2.sh`.
It uses unique output filenames, logs reproducible commands, records status in
`data/results/`, and evaluates the saved index without rebuilding it a second
time. `RUN_ID` and `MUSIC_DIR` can be overridden as environment variables.
It enables strict coverage and writes both coverage and recognition-failure
CSVs. Build logs report completed tracks and per-track time; evaluation reports
completed-query counts every 25 queries and at the end.
The batch build and evaluation commands temporarily suspend automatic cyclic
garbage collection to avoid rescanning the large, cycle-free posting index.
Reference-count cleanup remains active and the prior GC setting is restored
on exit, including errors. This does not compact the index or guarantee it
fits in memory, and it does not change the desktop app or the engine API's GC
behavior. It is intended for these single-purpose batch runs, not long-lived
services with arbitrary cyclic objects.
Hash-format tests cover the full FFT bin range, packing boundaries, and
incompatible database rejection. Re-run the benchmark before comparing new
scores or accuracy with the old-format results.

## Evaluate Real-Dataset Recognition

`evaluate_dataset.py` creates random short query clips per track and reports:
- Top-1 accuracy (with rejection threshold)
- Top-3 / Top-5 hit rate
- Score distribution summaries

```bash
python evaluate_dataset.py --music-dir /absolute/path/to/fma_wav --max-tracks 200 --clip-seconds 5 --min-score 5
```

Faster repeat evaluations using a prebuilt DB:

```bash
python evaluate_dataset.py \
  --music-dir /absolute/path/to/fma_wav \
  --db-path /absolute/path/to/fma_fingerprints.pkl \
  --max-tracks 500 \
  --clip-seconds 5 \
  --min-score 5
```

Export per-track failure diagnostics:

```bash
python evaluate_dataset.py \
  --music-dir /absolute/path/to/fma_wav \
  --db-path /absolute/path/to/fma_fingerprints.pkl \
  --max-tracks 500 \
  --failures-csv /absolute/path/to/failures.csv
```

Outputs:
- indexed-track coverage, missing filenames/files, and planned query count
- resolved tracks not selected by `--max-tracks` (intentional sampling)
- `Tracks evaluated`
- `Accuracy denominator` (evaluated queries, not the entire index)
- `Top-1 accuracy`
- `Top-3 hit rate`
- `Top-5 hit rate`
- `Rejected` (queries below confidence threshold)
- score stats (`min`, `median`, `p90`, `max`)

### Coverage And Missing Tracks

Evaluation always reports how many indexed tracks resolve to existing files.
By default, unresolved entries produce a warning and are excluded from the
accuracy denominator; they are not counted as recognition failures. Deliberate
`--max-tracks` sampling is reported separately from these exclusions.

For a complete-index check with per-track diagnostics:

```bash
python evaluate_dataset.py \
  --music-dir data/subsets/fma_small_1000_wav \
  --db-path data/db/fma_small_999_v2.pkl --max-tracks 999 \
  --strict-coverage \
  --coverage-csv data/results/fma_small_999_v2_coverage.csv \
  --failures-csv data/results/fma_small_999_v2_failures.csv
```

`--strict-coverage` checks every indexed track, including tracks outside an
intentional query sample. Missing filename metadata or missing files cause a
nonzero exit before any recognition queries; sampling a complete index is
allowed. Coverage checks file existence, not whether audio will decode.

The optional coverage CSV has one row per indexed track with `track_id`,
`title`, `filename`, and `status`: `selected`, `not_selected`, `missing_filename`,
or `missing_file`. These are planned selections, not proof that queries ran;
the CSV is also written when strict coverage prevents evaluation. Recognition
failures remain in the separate `--failures-csv` output. Use distinct regular
`.csv` files without hard links or symlinks. The CI demo also supplies
`--require-all-correct` to fail on any rejection or incorrect top-1 result.
With no `--db-path`, coverage describes the newly built index; discovered WAVs
not indexed because of `--max-tracks` are reported separately.

These accuracy results still measure clean excerpts of indexed songs, not
microphone accuracy or rejection of songs outside the index.

## Integration Assessment (Current Codebase)

Current status:
- Core fingerprint flow is already compatible with real music in WAV format.
- Main blocker is data prep (MP3 -> WAV) and dataset scale/performance.

Expected constraints:
- Fingerprint build time grows roughly linearly with track count.
- Pickled in-memory hash table will become large with bigger datasets.
- Accuracy depends on parameters (`window_size`, `hop_length`, `amp_min`, `fan_value`) and clip quality.

Recommended next improvements:
1. Add persistent/indexed storage (SQLite or key-value) instead of only pickle.
2. Add parallel DB building for large corpora.
3. Calibrate decision threshold using evaluation results before UI-only testing.
