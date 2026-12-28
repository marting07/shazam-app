"""Loopback-only interactive laboratory. No filesystem API or persistence."""

import argparse
import subprocess
from dataclasses import asdict, replace
from functools import lru_cache
from pathlib import Path
from threading import Lock
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from starlette.concurrency import run_in_threadpool
import numpy as np
from pydantic import BaseModel, ConfigDict, Field, model_validator
import uvicorn

import fingerprint as fp
import lab_coherence
import lab_hybrid
from collision_report import CollisionReport
from lab_adaptive import VERSION, live_decision
from lab_calibration import calibrate, calibration_tracks
from lab_catalog import Catalog
from lab_confidence import compare_excerpt, manifest_id, read_audio
from lab_robustness import CONDITIONS, accelerate, variants
from lab_scale import CASES, fit_length, pitch
from lab_tuning import TuningIndex, VERSION as TUNING_VERSION
from scipy import signal
from lab_live import MAX_SAMPLES, STEP, LiveCatalog, pcm_samples, reference_slice
from lab_experiment import (SOURCE_RATE, Settings, at_rate, experiment, index_tracks,
                            query_index, reference, samples)


ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "docs"


class Parameters(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    source: Literal["tone", "tones", "pulses", "clip"]
    rate: Literal[8000, 16000, 22050, 44100]
    size: Literal[256, 512, 1024, 2048, 4096]
    hop: int = Field(ge=32, le=4096)
    padding: Literal[1, 2, 4]
    window: Literal["boxcar", "hann", "hamming", "blackman"]
    frequency: int = Field(ge=40, le=16000)
    spacing: int = Field(ge=1, le=2000)
    phase: int = Field(ge=-180, le=180)
    amplitude: float = Field(ge=0, le=1)
    noise: int = Field(ge=0, le=200)
    reverb: int = Field(ge=0, le=100)
    cutoff: int = Field(ge=0, le=3900)
    clipping: int = Field(ge=0, le=95)
    method: Literal["fixed", "adaptive", "prominence", "regions", "suppress"]
    threshold: int = Field(ge=-100, le=-10)
    margin: int = Field(ge=1, le=50)
    quota: int = Field(ge=1, le=20)
    radius: int = Field(ge=1, le=12)
    fan: int = Field(ge=1, le=20)
    minimum: int = Field(ge=0, le=200)
    maximum: int = Field(ge=0, le=200)
    band: int = Field(ge=0, le=2048)
    freq_step: Literal[1, 2, 4, 8, 16]
    time_step: Literal[1, 2, 4, 8, 16]

    @model_validator(mode="after")
    def validate_grid(self):
        if not self.size // 8 <= self.hop <= self.size:
            raise ValueError("Salto fuera de los límites de la ventana")
        if self.size * self.padding > 4096:
            raise ValueError("La FFT admite hasta 4096 muestras")
        if self.minimum > self.maximum:
            raise ValueError("Zona temporal invertida")
        return self


class CalibrationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Outcomes(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    correct: int = Field(ge=0)
    wrong: int = Field(ge=0)
    missed: int = Field(ge=0)
    falseAccept: int = Field(ge=0)
    rejected: int = Field(ge=0)


class EvaluationReport(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    manifest: str
    seed: int
    size: int = Field(ge=1, le=512)
    margin: int = Field(ge=1, le=100)
    concentration: float = Field(gt=0, le=100)

    def validate_counts(self, folder, rows):
        if self.manifest != manifest_id(folder):
            raise ValueError("Report does not match catalog manifest")
        for row in rows:
            if (row.correct + row.wrong + row.missed != self.size
                    or row.falseAccept + row.rejected != self.size):
                raise ValueError("Inconsistent confidence report")
        return self.model_dump(exclude={"manifest"})


class ConfidenceReport(EvaluationReport):
    training: list[Outcomes] = Field(min_length=2, max_length=2)
    test: list[Outcomes] = Field(min_length=2, max_length=2)

    def checked(self, folder):
        return self.validate_counts(folder, self.training + self.test)


class RobustnessReport(EvaluationReport):
    outcomes: dict[str, list[Outcomes]]

    def checked(self, folder, confidence, count=2, cases=CONDITIONS):
        if set(self.outcomes) != set(cases) or any(len(v) != count for v in self.outcomes.values()):
            raise ValueError("Unexpected decisions per condition")
        if (self.margin, self.concentration) != (confidence["margin"], confidence["concentration"]):
            raise ValueError("Decision rules differ between reports")
        return self.validate_counts(folder, (r for pair in self.outcomes.values() for r in pair))


class AdaptiveReport(RobustnessReport):
    version: int

    def checked(self, folder, confidence, cases=CONDITIONS):
        if self.version != VERSION:
            raise ValueError("Unsupported adaptive rule version")
        return super().checked(folder, confidence, 3, cases)


class ScaleReport(AdaptiveReport):
    target: int = Field(ge=1, le=512)
    latency: dict[str, list[float]]

    def checked(self, folder, confidence):
        if self.size > self.target or set(self.latency) != {"firstMs", "totalMs"}:
            raise ValueError("Invalid progress or latency metrics")
        for pair in self.latency.values():
            if len(pair) != 2 or not 0 <= pair[0] <= pair[1] < float("inf"):
                raise ValueError("Expected median and p95 in milliseconds")
        return super().checked(folder, confidence, CASES)


class TuningReport(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: int
    manifest: str
    seed: int
    size: int
    outcomes: dict[str, Outcomes]
    latency: list[float]

    def checked(self, folder, baseline):
        if (self.version != TUNING_VERSION or self.manifest != manifest_id(folder)
                or self.seed != baseline["seed"] or not self.size == baseline["size"] == baseline["target"]
                or set(self.outcomes) != set(CASES) or len(self.latency) != 2
                or not 0 <= self.latency[0] <= self.latency[1] < float("inf")):
            raise ValueError("Expected matching completed studies")
        for row in self.outcomes.values():
            if (row.correct+row.wrong+row.missed != self.size
                    or row.falseAccept+row.rejected != self.size):
                raise ValueError("Invalid tuning counts")
        return dict(self.model_dump(exclude={"manifest"}), baseline=baseline)


class HybridReport(TuningReport):
    hybridVersion: int
    spectral: dict[str, Outcomes]
    reasons: dict[Literal["spectral", "weak", "conflict", "confirmed", "votes"], int]
    tail: list[float]

    def comparison(self, folder, baseline=None):
        if baseline is None:
            if self.seed != 1501 or self.size != 30:
                raise ValueError("Expected the fresh phase 15 sample")
            baseline = dict(seed=self.seed, size=self.size, target=self.size)
        data = self.checked(folder, baseline)
        if (self.hybridVersion != lab_hybrid.VERSION or set(self.spectral) != set(CASES)
                or ("outcomes" in baseline and data["spectral"] != baseline["outcomes"])
                or any(n < 0 for n in self.reasons.values())
                or sum(self.reasons.values()) != 2*self.size*len(CASES)
                or len(self.tail) != 2 or not self.latency[1] <= self.tail[0] <= self.tail[1] < float("inf")):
            raise ValueError("Inconsistent hybrid report")
        accepted = 0
        for k, row in self.spectral.items():
            final = self.outcomes[k]
            if (row.correct+row.wrong+row.missed != self.size or row.falseAccept+row.rejected != self.size
                    or row.correct > final.correct or row.wrong > final.wrong or row.falseAccept > final.falseAccept):
                raise ValueError("Inconsistent spectral counts")
            accepted += row.correct + row.wrong + row.falseAccept
        total = sum(r.correct+r.wrong+r.falseAccept for r in self.outcomes.values())
        if accepted != self.reasons.get("spectral", 0) or total-accepted != self.reasons.get("confirmed", 0):
            raise ValueError("Inconsistent confirmations")
        return {k: data[k] for k in ("size", "spectral", "outcomes", "reasons", "latency", "tail")}


class PeakExample(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    source: str = Field(min_length=1, max_length=255, pattern=r"^[^/\\]+$")
    target: str = Field(min_length=1, max_length=255, pattern=r"^[^/\\]+$")
    condition: str
    speed: float = Field(ge=-4, le=4)
    semitones: float = Field(ge=-2, le=2)
    gap: float = Field(ge=0, le=2)
    score: float = Field(ge=0, le=2)
    correlation: float = Field(ge=-1, le=1)
    confirmed: bool
    accepted: bool
    falseAccept: bool
    query: list[tuple[int, int]] = Field(max_length=350)
    reference: list[tuple[int, int]] = Field(max_length=350)


class CoherenceReport(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: int
    manifest: str
    threshold: int
    perClass: int
    curve: list[tuple[int, int, int]] = Field(min_length=101, max_length=101)
    design: list[tuple[int, int, int]] = Field(min_length=101, max_length=101)
    examples: list[PeakExample] = Field(min_length=1, max_length=13)

    def checked(self, folder):
        if (self.manifest != manifest_id(folder) or self.version != lab_coherence.VERSION
                or self.threshold != lab_coherence.THRESHOLD or self.perClass != 100*len(CASES)):
            raise ValueError("Incompatible coherence study")
        for curve, size in ((self.curve, self.perClass), (self.design, 30*len(CASES))):
            previous = (size,)*3
            for row in curve:
                if row[0]+row[1] > size or any(not 0 <= n <= p for n, p in zip(row, previous)):
                    raise ValueError("Invalid ROC counts")
                previous = row
        for item in self.examples:
            if (item.condition not in CASES or item.falseAccept != (item.source != item.target)
                    or item.accepted != (item.confirmed or item.score >= self.threshold/100)
                    or any(not (0 <= t <= 100 and 0 <= f < 240) for t, f in item.query+item.reference)):
                raise ValueError("Invalid coherence example")
        return self.model_dump(exclude={"manifest"})


class TuningRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    kind: Literal["speed", "pitch"]
    tenths: int = Field(ge=-40, le=40)


def create_app(clip, port=8765, *, context=None, alternatives=(), offset=0, calibration_dir=None,
               live_catalog=None, catalog_index=None, confidence=None, pair=None, robustness=None,
               demo_speech=None, adaptive=None, scale_reader=None, tuning=None, tuning_report=None,
               hybrid_report=None, hybrid_validation=None, coherence=None, collisions=None):
    if clip.shape != (SOURCE_RATE,) or not np.isfinite(clip).all():
        raise ValueError("Expected one second of finite mono audio at 44100 Hz")
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
    host = f"127.0.0.1:{port}"
    lock = Lock()
    calibration_lock = Lock()
    live_lock = Lock()
    if live_catalog is None:
        live_catalog = LiveCatalog([("WAV", clip, 0)])
    demos = {"clean": live_catalog.demo}
    if tuning is not None and len(live_catalog.demo) != MAX_SAMPLES:
        raise ValueError("Tuning demo needs five seconds after --start")
    if demo_speech is not None:
        if len(live_catalog.demo) != MAX_SAMPLES:
            raise ValueError("Robustness demo needs five seconds after --start")
        demos = variants(live_catalog.demo, demo_speech, seed=11)
    elif adaptive and len(live_catalog.demo) == MAX_SAMPLES:
        demos["speed"] = accelerate(live_catalog.demo)
    tracks_for_trials = calibration_tracks(calibration_dir)
    demo_peaks = {}
    if adaptive:
        for key in ("clean", "speed"):
            if key in demos:
                peaks = fp._compute_constellation_map(demos[key], SOURCE_RATE)
                limit = 400 if key == "clean" else 3000
                demo_peaks[key] = peaks[::max(1, (len(peaks)+limit-1)//limit)].tolist()

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        headers = request.headers
        if (headers.get("host") != host or
                headers.get("origin", "http://" + host) != "http://" + host or
                headers.get("sec-fetch-site") == "cross-site"):
            return JSONResponse({"error": "Origen no permitido"}, status_code=403)
        if request.method == "POST":
            pcm = request.url.path == "/api/live"
            if pcm and headers.get("origin") != "http://" + host:
                return JSONResponse({"error": "Origen requerido"}, status_code=403)
            maximum = MAX_SAMPLES * 2 if pcm else 4096
            length = headers.get("content-length", "")
            if (not length.isascii() or not length.isdigit() or len(length) > len(str(maximum))
                    or int(length) > maximum or "transfer-encoding" in headers):
                return JSONResponse({"error": "Tamaño no permitido"}, status_code=413)
            mime = "application/octet-stream" if pcm else "application/json"
            if headers.get("content-type") != mime or headers.get("x-lab") != "1":
                return JSONResponse({"error": "Petición no permitida"}, status_code=403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
        )
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "microphone=(self), camera=()"
        return response

    @app.get("/")
    def page():
        return FileResponse(ASSETS / "lab.html")

    @app.get("/lab.css")
    def css():
        return FileResponse(ASSETS / "lab.css")

    @app.get("/lab.js")
    def javascript():
        return FileResponse(ASSETS / "lab.js", media_type="text/javascript")

    @app.get("/lab-mic.js")
    def worklet():
        return FileResponse(ASSETS / "lab-mic.js", media_type="text/javascript")

    @app.get("/api/live")
    def live_info():
        return dict(tracks=live_catalog.tracks, demoSteps=len(live_catalog.demo)//STEP,
                    tuning=tuning is not None, tuningReport=tuning_report, collisions=collisions,
                    hybridReport=hybrid_report, hybridValidation=hybrid_validation, coherence=coherence,
                    confidence=confidence, pair=pair, robustness=robustness, demos=list(demos),
                    adaptive=adaptive, demoPeaks=demo_peaks, scale=scale_reader is not None,
                    catalogSize=len(catalog_index.names) if catalog_index else 0,
                    rate=SOURCE_RATE, hop=fp.FINGERPRINT_HOP_LENGTH, size=fp.FINGERPRINT_WINDOW_SIZE)

    @app.get("/api/scale")
    def scale():
        if scale_reader is None:
            return None
        try:
            return scale_reader()
        except FileNotFoundError:
            return None
        except (ValueError, OSError):
            return JSONResponse({"error": "Informe incompatible o no disponible"}, status_code=422)

    @app.post("/api/tuning")
    def tuning_demo(params: TuningRequest):
        if tuning is None or params.kind == "pitch" and abs(params.tenths) > 10:
            return JSONResponse({"error": "Ajuste no disponible"}, status_code=400)
        if not live_lock.acquire(blocking=False):
            return JSONResponse({"error": "Análisis ocupado"}, status_code=429)
        try:
            query = demos["clean"]
            if params.tenths and params.kind == "speed":
                query = fit_length(signal.resample_poly(query, 1000, 1000+params.tenths))
            elif params.tenths:
                query = pitch(query, params.tenths/10)
            return tuning.search(query)
        except (OSError, ValueError, subprocess.SubprocessError):
            return JSONResponse({"error": "Comprueba ffmpeg y el índice local."}, status_code=422)
        finally:
            live_lock.release()

    def recognize(query, final, source):
        frame = live_catalog.analyze(query, catalog_index if final else None, source)
        if tuning is not None and len(query) == MAX_SAMPLES:
            frame["tuning"] = tuning.search(query)
        result = frame.get("catalog")
        if "tuning" in frame and result:
            frame["hybrid"] = lab_hybrid.decide(frame["tuning"], lambda: result)
            if coherence:
                frame["coherence"] = lab_coherence.verify(tuning, query, frame["tuning"], frame["hybrid"])
        if adaptive and len(query) == MAX_SAMPLES and result and "error" not in result:
            rule = adaptive["margin"], adaptive["concentration"]
            try:
                frame["adaptive"] = live_decision(catalog_index, query, result, rule)
            except ValueError:
                frame["adaptive"] = {"error": "No se completó la búsqueda adaptativa."}
        return frame

    async def analyze(query, final, source=None):
        if not live_lock.acquire(blocking=False):
            return JSONResponse({"error": "Análisis ocupado"}, status_code=429)
        try:
            return await run_in_threadpool(recognize, query, final, source)
        except ValueError:
            return JSONResponse({"error": "Límite de análisis excedido"}, status_code=422)
        finally:
            live_lock.release()

    @app.post("/api/live")
    async def microphone(request: Request):
        try:
            query = pcm_samples(await request.body())
        except ValueError:
            return JSONResponse({"error": "PCM no válido"}, status_code=400)
        return await analyze(query, len(query) == MAX_SAMPLES)

    @app.post("/api/live/demo")
    async def demo(steps: int, condition: str = "clean"):
        if condition not in demos:
            return JSONResponse({"error": "Condición no disponible"}, status_code=400)
        if not 1 <= steps <= len(live_catalog.demo)//STEP:
            return JSONResponse({"error": "Duración no válida"}, status_code=400)
        return await analyze(demos[condition][:steps*STEP], steps*STEP == len(live_catalog.demo),
                             live_catalog.tracks[0]["name"])

    @app.get("/api/defaults")
    def defaults():
        return asdict(Settings())

    @lru_cache(maxsize=1)
    def report():
        return {"localWav": calibration_dir is not None, **calibrate(tracks_for_trials)}

    @app.post("/api/calibration")
    def calibration(params: CalibrationRequest):
        if not calibration_lock.acquire(blocking=False):
            return JSONResponse({"error": "Calibración ocupada"}, status_code=429)
        try:
            return report()
        except ValueError:
            return JSONResponse({"error": "Se excedió el límite de picos o votos"}, status_code=422)
        finally:
            calibration_lock.release()

    @lru_cache(maxsize=12)
    def baseline(source, frequency, spacing, phase, amplitude):
        cfg = Settings(source=source, frequency=frequency, spacing=spacing,
                       phase=phase, amplitude=amplitude)
        return reference(samples(cfg, clip, SOURCE_RATE))

    @lru_cache(maxsize=1)
    def catalog(cfg):
        if cfg.source == "clip" and context is not None:
            name, audio = context
            source = name, at_rate(audio, cfg.rate)
        else:
            source = "Señal limpia", samples(cfg, clip, cfg.rate)
        tracks = [source]
        tracks.extend((name, at_rate(audio, cfg.rate)) for name, audio in alternatives)
        return index_tracks(cfg, tracks)

    @app.post("/api/experiment")
    def run(params: Parameters):
        if not lock.acquire(blocking=False):
            return JSONResponse({"error": "Laboratorio ocupado"}, status_code=429)
        try:
            cfg = Settings(**params.model_dump())
            fixed = baseline(cfg.source, cfg.frequency, cfg.spacing, cfg.phase, cfg.amplitude)
            data = experiment(cfg, clip, fixed)
            index = catalog(replace(cfg, noise=0, reverb=0, cutoff=0, clipping=0))
            data["index"] = query_index(data, index)
            data["index"]["originSeconds"] = offset if cfg.source == "clip" else 0
            return JSONResponse(data)
        finally:
            lock.release()

    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wav", type=Path, default=ROOT / "music_db/song_a.wav")
    parser.add_argument("--start", type=float, default=0, help="Start of the one-second clip in seconds")
    parser.add_argument("--compare", type=Path, action="append",
                        help="Additional trusted WAV (repeat up to three times)")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--catalog", type=Path, help="Trusted packed lab index folder (read only)")
    parser.add_argument("--confidence-report", type=Path, help="Local lab_confidence.py report")
    parser.add_argument("--robustness-report", type=Path, help="Paired lab_robustness.py report")
    parser.add_argument("--adaptive-report", type=Path, help="Enable phase 12 with a lab_adaptive.py report")
    parser.add_argument("--scale-report", type=Path, help="Local, refreshable lab_scale.py report")
    parser.add_argument("--tuning-index", type=Path, help="Local lab_tuning.py index")
    parser.add_argument("--tuning-report", type=Path, help="Completed evaluate_tuning.py report")
    parser.add_argument("--hybrid-report", type=Path, help="Paired evaluate_tuning.py --hybrid report")
    parser.add_argument("--hybrid-validation", type=Path, help="Independent --hybrid --fresh-reports result")
    parser.add_argument("--coherence-report", type=Path, help="Local coherence_study.py report")
    parser.add_argument("--collision-report", type=Path, help="Local collision_study.py report")
    parser.add_argument("--demo-speech", type=Path, help="Trusted local voice clip; enable six demo conditions")
    parser.add_argument("--inspect-pair", nargs=2, type=Path, help="Compare a five-second excerpt to a second WAV")
    parser.add_argument("--start-sample", type=int, default=0, help="First sample of the excerpt at 44100 Hz")
    parser.add_argument("--calibration-dir", type=Path,
                        help="Trusted folder with at least 24 WAVs for independent calibration")
    args = parser.parse_args()
    if args.tuning_index and not args.catalog:
        parser.error("--tuning-index requires --catalog")
    if args.coherence_report and not args.tuning_index:
        parser.error("--coherence-report requires --tuning-index")
    if args.hybrid_report and not args.tuning_report:
        parser.error("--hybrid-report requires --tuning-report")
    if args.hybrid_validation and not args.hybrid_report:
        parser.error("--hybrid-validation requires --hybrid-report")
    if args.tuning_report and not (args.tuning_index and args.scale_report):
        parser.error("--tuning-report requires --tuning-index and --scale-report")
    if args.confidence_report and not args.catalog:
        parser.error("--confidence-report requires --catalog")
    if args.scale_report and not args.adaptive_report:
        parser.error("--scale-report requires --adaptive-report")
    if (args.robustness_report or args.adaptive_report) and not args.confidence_report:
        parser.error("Evaluation reports require --confidence-report")
    if not 1024 <= args.port <= 65535 or not np.isfinite(args.start) or args.start < 0:
        parser.error("Use a port in 1024..65535 and a nonnegative start time")
    _, audio = fp.FingerprintDB._load_audio_mono_float32(str(args.wav))
    if args.start > len(audio)/SOURCE_RATE - 1:
        parser.error("Choose a start with at least one second of remaining audio")
    start = round(args.start * SOURCE_RATE)
    paths = args.compare or [ROOT / "music_db/song_b.wav", ROOT / "music_db/song_c.wav"]
    if len(paths) > 3:
        parser.error("Use at most three comparison tracks")
    alternatives = []
    live_tracks = [(args.wav.stem, *reference_slice(audio, start))]
    seen = {args.wav.resolve()}
    for path in paths:
        if path.resolve() in seen:
            continue
        seen.add(path.resolve())
        _, other = fp.FingerprintDB._load_audio_mono_float32(str(path))
        if len(other) < SOURCE_RATE or not np.isfinite(other[:3*SOURCE_RATE]).all():
            parser.error("Comparison tracks need at least one second and finite samples")
        alternatives.append((path.stem, other[:3*SOURCE_RATE].copy()))
        live_tracks.append((path.stem, *reference_slice(other)))
        del other
    left = max(0, min(start-SOURCE_RATE, len(audio)-3*SOURCE_RATE))
    excerpt = audio[left:left+3*SOURCE_RATE].copy()
    if not np.isfinite(excerpt).all():
        parser.error("The reference contains non-finite audio")
    try:
        comparison = compare_excerpt(*args.inspect_pair, args.start_sample) if args.inspect_pair else None
        confidence = None
        if args.confidence_report:
            report = ConfidenceReport.model_validate_json(args.confidence_report.read_bytes())
            confidence = report.checked(args.catalog)
        robustness = None
        if args.robustness_report:
            stress = RobustnessReport.model_validate_json(args.robustness_report.read_bytes())
            robustness = stress.checked(args.catalog, confidence)
        adaptive = None
        if args.adaptive_report:
            study = AdaptiveReport.model_validate_json(args.adaptive_report.read_bytes())
            adaptive = study.checked(args.catalog, confidence)
        def read_scale():
            with args.scale_report.open("rb") as stream:
                raw = stream.read(65537)
            if len(raw) > 65536:
                raise ValueError("Oversized report")
            return ScaleReport.model_validate_json(raw).checked(args.catalog, confidence)

        tuning_report = None
        if args.tuning_report:
            report = TuningReport.model_validate_json(args.tuning_report.read_bytes())
            tuning_report = report.checked(args.catalog, read_scale())
        hybrid_report = None
        if args.hybrid_report:
            report = HybridReport.model_validate_json(args.hybrid_report.read_bytes())
            hybrid_report = report.comparison(args.catalog, dict(tuning_report, target=tuning_report["size"]))
        hybrid_validation = None
        if args.hybrid_validation:
            validation = HybridReport.model_validate_json(args.hybrid_validation.read_bytes())
            hybrid_validation = validation.comparison(args.catalog)
        coherence = None
        if args.coherence_report:
            with args.coherence_report.open("rb") as stream:
                raw = stream.read(262145)
            if len(raw) > 262144:
                raise ValueError("Oversized coherence report")
            coherence = CoherenceReport.model_validate_json(raw).checked(args.catalog)
        collisions = None
        if args.collision_report:
            with args.collision_report.open("rb") as stream:
                raw = stream.read(65537)
            if len(raw) > 65536:
                raise ValueError("Oversized collision report")
            collisions = CollisionReport.model_validate_json(raw).checked()
        app = create_app(audio[start:start + SOURCE_RATE].copy(), args.port, coherence=coherence,
                         collisions=collisions,
                         tuning=TuningIndex(args.catalog, args.tuning_index) if args.tuning_index else None,
                         tuning_report=tuning_report,
                         hybrid_report=hybrid_report, hybrid_validation=hybrid_validation,
                         scale_reader=read_scale if args.scale_report else None,
                         context=(args.wav.stem, excerpt), alternatives=alternatives,
                         offset=(start-left)/SOURCE_RATE, calibration_dir=args.calibration_dir,
                         live_catalog=LiveCatalog(live_tracks, start),
                         confidence=confidence, pair=comparison, robustness=robustness, adaptive=adaptive,
                         demo_speech=read_audio(args.demo_speech) if args.demo_speech else None,
                         catalog_index=Catalog(args.catalog) if args.catalog else None)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))
    del audio, live_tracks
    uvicorn.run(app, host="127.0.0.1", port=args.port, proxy_headers=False,
                access_log=False, limit_concurrency=12, ws="none")


if __name__ == "__main__":
    main()
