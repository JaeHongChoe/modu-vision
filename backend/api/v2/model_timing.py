"""Per-photo processing time of a model, measured on this server with its device and photo size (gap a5, wave 1-D).

A record is a measurement, never an estimate: the server runs the model's own verdict path (``routes._predict``:
image decoding, preprocessing, inference, verdict and evidence image) on the project's photos one at a time and
keeps the per-photo wall time. The photo bytes are read into memory first, so disk and network transfer are not
included. The first calls warm the runtime and are not counted. The record names the inspection device
(``MODU_PATCH_ORT_DEVICE``: the CPU, or the administrator's inspection GPU), the photo size, the model input size,
the ONNX Runtime version and the server load when it was measured.

Records are kept with the model (``<models>/<model>/timing.json``) and are made
- after a training finishes (a background measurement, one at a time; candidates of a search are skipped),
- when a person asks for one (``POST .../timing``), and
- by a model comparison, which times every photo it judges (kept only when the model has no record yet).
"""
from __future__ import annotations

import io
import json
import logging
import os
import platform
import re
import sqlite3
import statistics
from contextlib import closing
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from itertools import islice
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Request
from .one_press import Receipt
from pydantic import BaseModel

from backend.assistant.catalogue import policy
from . import evaluation_jobs, store
from .errors import ApiV2Error

LOG = logging.getLogger(__name__)
router = APIRouter()

FILE = "timing.json"
VERSION = 1
WARMUP = 2
MAX_PHOTOS = 30
MIN_PHOTOS = 3
BUDGET_SECONDS = 20.0
# ``measured_times`` reads at most this many projects and, in each, this many of the newest records
MEASURED_PROJECTS = 100
MEASURED_MODELS = 30
TASKS = ("classification", "detection", "segmentation", "anomaly")
_measuring = threading.Lock()
_writing = threading.Lock()
_running: set[tuple[str, str]] = set()
_background = ThreadPoolExecutor(max_workers=1, thread_name_prefix="model-timing")


class TimingDevice(BaseModel):
    kind: Literal["cpu", "gpu"]
    name: str | None = None
    provider: str
    # logical processors the server can use (CPU) or None
    threads: int | None = None


class PhotoSize(BaseModel):
    width: int
    height: int


class ModelTiming(BaseModel):
    modelId: str
    measuredAt: str
    source: Literal["measurement", "comparison"]
    photos: int
    warmup: int
    medianMs: float
    p95Ms: float
    minMs: float
    maxMs: float
    meanMs: float
    device: TimingDevice
    photoSize: PhotoSize
    photoSizesVary: bool
    smallestPhoto: PhotoSize
    largestPhoto: PhotoSize
    inputSize: list[int] | None = None
    scope: Literal["server_verdict"] = "server_verdict"
    runtime: str | None = None
    serverLoad: float | None = None
    measuredBy: str | None = None


# A batch can stay "running" across a restart without a second start event. Only this
# server lifetime proves continuity. A live watch can idle or pause, so never time it.
_SERVER_START = time.time()


class InspectionTime(BaseModel):
    photos: int
    seconds: float
    secondsPerPhoto: float
    trial: bool


def _batch_seconds(spec, events):
    if spec.get("watch") or [e for e, _ in events] != ["submit", "start", "complete"]:
        return None
    received = spec.get("receivedAt")
    if type(received) not in (float, int):
        return None
    submitted, started, finished = [at / 1e9 for _, at in events]
    if not _SERVER_START <= received <= submitted <= started < finished <= time.time():
        return None
    return finished - received


def recent_inspections(project, model_id):
    """Read the original receipt and the ledger's completion, independent of later human decisions."""
    from backend.engine.job_store import ledger
    from . import inspection

    candidates = []
    try:
        with ledger()._connect() as jobs:
            records = jobs.execute("""SELECT id, spec_json FROM jobs
                WHERE project_key=? AND kind='inspection' AND state='completed' AND created_ns>=?
                ORDER BY updated_ns DESC LIMIT 50""", (str(project["project_dir"]), int(_SERVER_START * 1e9)))
            for jid, raw in records:
                try:
                    spec = json.loads(raw)
                    if (not isinstance(spec, dict) or spec.get("modelId") != model_id or spec.get("watch")
                            or not re.fullmatch(r"[a-zA-Z0-9_-]+", jid)):
                        continue
                    events = list(jobs.execute("SELECT event, at_ns FROM events WHERE job_id=? ORDER BY seq LIMIT 4",
                                               (jid,)))
                    if (seconds := _batch_seconds(spec, events)) is not None:
                        candidates.append((jid, seconds, bool(spec.get("trial"))))
                except (TypeError, ValueError, OverflowError):
                    continue
    except (OSError, sqlite3.Error):
        return []

    recent = []
    for jid, seconds, trial in candidates:
        try:
            root = inspection.home(project) / jid
            path = root / "run.sqlite"
            if root.is_symlink() or path.is_symlink() or not path.is_file():
                continue
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0)) as db:
                total, done = db.execute("SELECT sum(n),sum(processed*n) FROM status_counts").fetchone()
            if total and total == done:
                recent.append(dict(photos=total, seconds=seconds, secondsPerPhoto=seconds / total, trial=trial))
                if len(recent) == 3:
                    break
        except (OSError, sqlite3.Error, TypeError, ValueError):
            continue
    return recent


class ModelTimingStatus(Receipt):
    recentInspections: list[InspectionTime] = []
    modelId: str
    timing: ModelTiming | None
    measuring: bool
    measurable: bool
    reason: Literal["not_supported", "no_photos"] | None = None


def _root(project: dict, model_id: str) -> Path | None:
    from backend.engine.checkpoint_paths import trusted_job_dir
    folder = trusted_job_dir(model_id, project_models_dir=project["models_dir"])
    if not folder or folder.parent != Path(project["models_dir"]).resolve():
        return None
    return folder


def read(project: dict, model_id: str, *, for_number=None) -> dict | None:
    root = _root(project, model_id)
    path = root / FILE if root else None
    if path is None or not path.is_file() or path.is_symlink():
        return None
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        if for_number and record.get("requestDigest") != for_number:
            return None
        return ModelTiming.model_validate(record).model_dump()
    except (OSError, ValueError):
        LOG.warning("Unreadable timing record of %s", model_id)
        return None


def _write(root: Path, record: dict) -> None:
    # Comparisons and manual measurements can finish together. Never remove a concurrent writer's file.
    with _writing:
        for path in root.glob(f".{FILE}-*.tmp"):
            if not re.fullmatch(rf"\.{re.escape(FILE)}-[a-z0-9_]{{8}}\.tmp", path.name):
                continue
            try:
                if path.is_file() and not path.is_symlink():
                    path.unlink(missing_ok=True)
            except OSError:
                LOG.warning("An interrupted timing write could not be removed", exc_info=True)
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=root, prefix=f".{FILE}-", suffix=".tmp",
                                         delete=False) as out:
            json.dump(dict(record, version=VERSION), out, ensure_ascii=False, allow_nan=False)
            out.flush()
            os.fsync(out.fileno())
            temporary = out.name
        os.replace(temporary, root / FILE)


def _cpu_name() -> str | None:
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="replace").splitlines():
            if line.lower().startswith("model name"):
                return line.split(":", 1)[1].strip() or None
    except OSError:
        pass
    return platform.processor() or platform.machine() or None


def usable_cores() -> int | None:
    """Cores this process may run on (a container or CPU affinity can allow fewer than the machine has)."""
    try:
        return len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        return os.cpu_count()


def device() -> dict:
    """The device the inspection runtimes use (backend/engine/inspection_session.py)."""
    setting = os.getenv("MODU_PATCH_ORT_DEVICE", "cpu")
    if setting == "cpu":
        return dict(kind="cpu", name=_cpu_name(), provider="CPUExecutionProvider", threads=usable_cores())
    name = None
    try:
        from backend.engine.gpu_pool import query
        index = setting.partition(":")[2]
        visible = os.environ.get("CUDA_VISIBLE_DEVICES")
        selectors = visible.split(",") if visible is not None else None
        for row_index, uuid, gpu_name in query("gpu", "index,uuid,name"):
            logical = row_index if selectors is None else next(
                (str(i) for i, value in enumerate(selectors) if value in (row_index, uuid)), None)
            if logical == index:
                name = gpu_name
    except Exception:  # the record still names the provider when the GPU cannot be named
        LOG.info("Could not name the inspection GPU", exc_info=True)
    return dict(kind="gpu", name=name, provider="CUDAExecutionProvider", threads=None)


def _runtime_version() -> str | None:
    try:
        from backend.engine.inspection_session import ort_version
        return "onnxruntime " + ort_version()
    except Exception:
        return None


def _load() -> float | None:
    try:
        return round(os.getloadavg()[0] / max(1, os.cpu_count() or 1), 3)
    except (OSError, AttributeError):
        return None


def _input_size(project: dict, model_id: str) -> list[int] | None:
    try:
        from .packages import metadata
        _, meta = metadata(project, model_id)
        size = meta.get("input_size") or meta.get("inputSize")
        if isinstance(size, int):
            return [size, size]
        if isinstance(size, (list, tuple)) and len(size) == 2 and all(isinstance(v, int) for v in size):
            return [int(size[0]), int(size[1])]
    except Exception:
        LOG.info("Input size of %s unavailable", model_id, exc_info=True)
    return None


def photo_size(data: bytes) -> tuple[int, int] | None:
    from PIL import Image
    try:
        with Image.open(io.BytesIO(data)) as image:
            width, height = image.size
            orientation = image.getexif().get(0x0112)
    except Exception:
        return None
    return (height, width) if orientation in (5, 6, 7, 8) else (width, height)


def _percentile(values: list[float], share: float) -> float:
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round(share * (len(ordered) - 1)))))
    return ordered[index]


def summarize(model_id: str, durations: list[float], sizes: list[tuple[int, int]], *, source: str, warmup: int,
              input_size=None, actor=None, load=None) -> dict | None:
    """A timing record from per-photo wall times in seconds and the photos' sizes (width, height)."""
    if not durations or not sizes:
        return None
    ms = [round(1000 * value, 3) for value in durations]
    by_area = sorted(sizes, key=lambda s: (s[0] * s[1], s))
    middle = by_area[(len(by_area) - 1) // 2]
    return dict(modelId=model_id, measuredAt=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), source=source,
                photos=len(ms), warmup=warmup, medianMs=round(statistics.median(ms), 2),
                p95Ms=round(_percentile(ms, .95), 2), minMs=round(min(ms), 2), maxMs=round(max(ms), 2),
                meanMs=round(statistics.fmean(ms), 2), device=device(),
                photoSize=dict(width=middle[0], height=middle[1]), photoSizesVary=len(set(sizes)) > 1,
                smallestPhoto=dict(width=by_area[0][0], height=by_area[0][1]),
                largestPhoto=dict(width=by_area[-1][0], height=by_area[-1][1]),
                inputSize=input_size, scope="server_verdict", runtime=_runtime_version(),
                serverLoad=load if load is not None else _load(), measuredBy=actor)


def _photos(project: dict) -> list[dict]:
    """The photos to time: test photos first, then validation, then the rest; at most MAX_PHOTOS."""
    from . import model_manifests
    state = store.read_state(project)
    order = {"test": 0, "val": 1}
    chosen = sorted((p for p in state["photos"].values() if p.get("sha256")),
                    key=lambda p: (order.get(p.get("split"), 2), str(p.get("file") or p.get("name"))))
    usable = []
    for photo in chosen:
        if len(usable) == MAX_PHOTOS:
            break
        if model_manifests.object_path(project, photo["sha256"]).is_file():
            usable.append(photo)
    return usable


def _runtime(project: dict, model_id: str):
    from backend.engine.patch_runtime import load
    runtime = load(Path(project["models_dir"]) / model_id)
    if runtime is None and project["task"] == "classification":
        from backend.engine.getitune_runtime import classifier
        runtime = classifier(model_id, Path(project["models_dir"]))
    if runtime is None and project["task"] == "detection":
        from backend.engine.getitune_detection import Detector
        runtime = Detector(project, model_id)
    if runtime is None and project["task"] == "segmentation":
        # Inspection runs open the segmenter once per run (inspection.load_watch_model, line_inference); without it
        # every photo opened a new ONNX Runtime session and the record timed the session start, not the photo.
        from backend.engine.segmentation_runtime import Segmenter
        from .segmentation import model_root
        runtime = Segmenter(model_root(project, model_id))
    return runtime


def measure(request: Request, project: dict, model_id: str, *, actor: str | None = None) -> dict:
    """Time the model's verdict on the project's photos and keep the record with the model."""
    from . import model_manifests, routes
    if project["task"] not in TASKS:
        raise ApiV2Error(409, "timing_not_supported", "이 검사 유형의 모델은 처리 시간을 측정하지 않습니다.")
    routes._model(request, project, model_id)
    root = _root(project, model_id)
    if root is None:
        raise ApiV2Error(409, "model_not_ready", "이 모델의 학습 결과 파일을 찾을 수 없습니다.")
    photos = _photos(project)
    if not photos:
        raise ApiV2Error(409, "timing_no_photos", "처리 시간을 잴 사진이 없습니다. 사진을 가져온 뒤 다시 측정하십시오.")
    loaded = []
    for photo in photos:
        data = model_manifests.object_path(project, photo["sha256"]).read_bytes()
        size = photo_size(data)
        if size:
            loaded.append((photo, data, size))
    if not loaded:
        raise ApiV2Error(409, "timing_no_photos", "처리 시간을 잴 수 있는 사진이 없습니다.")
    key = (str(project.get("project_dir")), model_id)
    if not _measuring.acquire(timeout=90):
        raise ApiV2Error(409, "timing_busy", "다른 처리 시간 측정이 진행 중입니다. 잠시 뒤 다시 측정하십시오.")
    _running.add(key)
    try:
        load = _load()
        state = store.read_state(project)
        runtime = _runtime(project, model_id)
        first = loaded[0]
        for _ in range(WARMUP):
            routes._predict(request, project, model_id, first[1], first[0].get("name") or first[0].get("file") or "",
                            policy_state=state, runtime=runtime)
        durations, sizes = [], []
        started = time.perf_counter()
        for photo, data, size in loaded:
            if len(durations) >= MIN_PHOTOS and time.perf_counter() - started > BUDGET_SECONDS:
                break
            begin = time.perf_counter()
            routes._predict(request, project, model_id, data, photo.get("name") or photo.get("file") or "",
                            policy_state=state, runtime=runtime)
            durations.append(time.perf_counter() - begin)
            sizes.append(size)
        record = summarize(model_id, durations, sizes, source="measurement", warmup=WARMUP,
                           input_size=_input_size(project, model_id), actor=actor, load=load)
        number = getattr(getattr(request, "state", None), "measurement_key", None)
        _write(root, dict(record, requestDigest=number) if number else record)
        return record
    finally:
        _running.discard(key)
        _measuring.release()


def record_comparison(project: dict, model_id: str, durations: list[float], sizes: list, warmup: int) -> dict | None:
    """A comparison's per-photo times; kept when the model has no record yet. Returns the summary either way."""
    try:
        record = summarize(model_id, durations, [s for s in sizes if s], source="comparison", warmup=warmup,
                           input_size=_input_size(project, model_id))
        root = _root(project, model_id)
        if record and root and read(project, model_id) is None:
            _write(root, record)
        return record
    except Exception:
        LOG.warning("Could not summarize the comparison times of %s", model_id, exc_info=True)
        return None


def after_training(request: Request, project: dict, job_id: str, entry: dict, state: str) -> None:
    """Measure a model that has just finished, in the background (one measurement at a time). Search candidates are
    skipped: they are timed by a comparison or on request."""
    if (state != "done" or project.get("task") not in TASKS or entry.get("kind") != "training" or entry.get("validationOnly")
            or entry.get("searchId") or entry.get("enhancementFit") or entry.get("ocr")):
        return
    context = evaluation_jobs.behind_the_page()

    def work():
        try:
            if read(project, job_id) is None:
                evaluation_jobs.after_its_job(lambda: measure(request, project, job_id, actor=None))
        except ApiV2Error as exc:
            LOG.info("Automatic timing of %s skipped: %s", job_id, exc.message)
        except Exception:
            LOG.warning("Automatic timing of %s failed", job_id, exc_info=True)

    _background.submit(context.run, work)


def status(project: dict, model_id: str) -> dict:
    measurable = project["task"] in TASKS
    return dict(modelId=model_id, timing=read(project, model_id) if measurable else None,
                recentInspections=recent_inspections(project, model_id) if measurable else [],
                measuring=(str(project.get("project_dir")), model_id) in _running, measurable=measurable,
                reason=None if measurable else "not_supported")


def _kind_at(path: Path) -> str | None:
    from . import model_description
    saved = model_description.optional(path)
    for options in (saved.get("advanced"), saved.get("trainingOptions")):
        if isinstance(options, dict) and isinstance(options.get("model"), str):
            return options["model"]
    return next((saved[key] for key in ("recipe", "backbone") if isinstance(saved.get(key), str)), None)


def _kind(folder: Path, task: str) -> str | None:
    """The catalogue name of the model in this folder, from the record its training kept."""
    names = ("patchcore-input.json", "model_meta.json") if task == "anomaly" else ("model_meta.json",)
    for path in (folder / name for name in names):
        try:
            if path.is_file() and not path.is_symlink() and (kind := _kind_at(path)):
                return kind
        except (OSError, ValueError, AttributeError):
            LOG.info("The kind of a measured model cannot be read")
    return None


def _measured_folders(project: dict) -> list[Path]:
    """Model folders with a time record, the newest record first."""
    found = []
    try:
        for folder in Path(project["models_dir"]).iterdir():
            try:
                found.append(((folder / FILE).stat().st_mtime_ns, folder.name, folder))
            except OSError:
                continue  # never measured
    except OSError:
        return []
    return [folder for _, _, folder in sorted(found, reverse=True)[:MEASURED_MODELS]]


def measured_times(request: Request, project: dict) -> dict[str, dict]:
    """The newest time this server recorded for each kind of model of this project's task: from this project when it
    has one, else from another project the person can open. Every time keeps its own device and photo size; a kind
    that was never measured is absent. Who measured it stays out."""
    from .paging import visible_projects
    if project["task"] not in TASKS:
        return {}

    def collect(source: dict, times: dict[str, dict], known: dict[str, dict]) -> dict[str, dict]:
        for folder in _measured_folders(source):
            kind = _kind(folder, source["task"])
            record = read(source, folder.name) if kind and kind not in known else None
            if record and (kind not in times or record["measuredAt"] > times[kind]["measuredAt"]):
                times[kind] = dict(record, measuredBy=None)
        return times

    own = collect(project, {}, {})
    others: dict[str, dict] = {}
    eligible = (other for other in visible_projects(request)
                if other["id"] != project["id"] and other.get("task") == project["task"])
    for other in islice(eligible, MEASURED_PROJECTS):
        collect(other, others, own)
    return {**others, **own}


@router.get("/projects/{project_id}/models/{model_id}/timing", response_model=ModelTimingStatus,
            openapi_extra=policy("read"))
def model_timing(project_id: str, model_id: str, request: Request):
    """The model's measured per-photo processing time with the device and photo size, or null if not measured."""
    from . import routes
    project = routes._project(request)
    routes._model(request, project, model_id)
    return status(project, model_id)


@router.post("/projects/{project_id}/models/{model_id}/timing", response_model=ModelTimingStatus,
             openapi_extra=policy("compute"))
def measure_model_timing(project_id: str, model_id: str, request: Request):
    """Measure the model's per-photo processing time on this server now and keep it with the model."""
    from . import routes
    project = routes._project(request)
    actor = (getattr(request.state, "team_actor", None) or {}).get("username")
    from . import one_press
    key = one_press.number(request, "measurement")
    with one_press.admission(key):
        if key:
            if read(project, model_id, for_number=key):
                return dict(status(project, model_id), idempotentReplay=True)
            request.state.measurement_key = key
        measure(request, project, model_id, actor=actor)
        return status(project, model_id)
