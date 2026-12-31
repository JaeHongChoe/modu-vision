"""Training curves: loss and validation scores per epoch, kept with the project (competitor gap b6, wave 1-C).

The engine reports each finished epoch (backend/engine/training_status.py ``loss_history``). Every time the server
reads a training's status it copies that history into a small file of the project
(``v2/training-curves/<job>.json``), so the curve outlives the engine's own record: it stays after a server restart,
after the engine forgets the job, and for failed or stopped trainings. Values are only what the engine measured;
an epoch without a validation score has none, and nothing is interpolated.

Validation scores come from validation photos only (the photos that choose the model), never from test photos.
"""
from __future__ import annotations

import json
import logging
import os
import re
import tempfile
import threading
import time
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel

from backend.assistant.catalogue import policy
from . import model_description, store
from .errors import not_found

LOG = logging.getLogger(__name__)
router = APIRouter()

VERSION = 1
TERMINAL = ("completed", "failed", "aborted", "cancelled", "stopped", "interrupted")
_SAFE_ID = re.compile(r"[A-Za-z0-9_.\-]{1,128}")
_write_lock = threading.Lock()
_seen: dict[tuple[str, str], tuple] = {}

# Engine score names -> the names the screens know. Anything else stays in the file but is not served.
SCORES = {
    "val/accuracy": "accuracy", "val/f1-score": "f1", "val/precision": "precision", "val/recall": "recall",
    "val/map_50": "map50", "val/map": "map", "val/Dice": "dice", "val/mIoU": "miou",
}
COUNTS = ("missed", "rejected", "defects", "goods")

Method = Literal["epochs", "single_fit", "not_recorded"]
RunState = Literal["queued", "running", "stopping", "done", "failed", "stopped"]


class CurvePoint(BaseModel):
    epoch: int
    trainLoss: float | None = None
    valLoss: float | None = None
    accuracy: float | None = None
    f1: float | None = None
    precision: float | None = None
    recall: float | None = None
    map50: float | None = None
    map: float | None = None
    dice: float | None = None
    miou: float | None = None
    # Classification with a normal class: validation photos at the end of the epoch, by the top class before the
    # pass threshold is applied. missed = defect photos whose top class was normal.
    missed: int | None = None
    rejected: int | None = None
    defects: int | None = None
    goods: int | None = None


class CurveSeries(BaseModel):
    jobId: str
    # 1-based candidate number inside a search; null for a single training
    candidate: int | None = None
    selected: bool = False
    state: RunState | None = None
    method: Method
    totalEpochs: int | None = None
    # The epoch whose weights became the model, when the engine recorded it
    keptEpoch: int | None = None
    points: list[CurvePoint]
    updatedAt: str | None = None


class TrainingCurves(BaseModel):
    runId: str
    kind: Literal["training", "search"]
    series: list[CurveSeries]


def _folder(project: dict) -> Path:
    return store.v2_dir(project) / "training-curves"


def _path(project: dict, job_id: str) -> Path | None:
    if not isinstance(job_id, str) or not _SAFE_ID.fullmatch(job_id) or job_id.startswith("."):
        return None
    return _folder(project) / f"{job_id}.json"


def read(project: dict, job_id: str) -> dict | None:
    path = _path(project, job_id)
    if path is None or not path.is_file() or path.is_symlink():
        return None
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        LOG.warning("Unreadable training curve %s", path.name)
        return None
    return saved if isinstance(saved, dict) and isinstance(saved.get("epochs"), list) else None


def _finite(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if number == number and abs(number) != float("inf") else None


def _row(raw: dict) -> dict | None:
    try:
        epoch = int(raw.get("epoch"))
    except (TypeError, ValueError):
        return None
    if epoch < 1:
        return None
    metrics = raw.get("metrics") if isinstance(raw.get("metrics"), dict) else {}
    return {"epoch": epoch, "train_loss": _finite(raw.get("train_loss")), "val_loss": _finite(raw.get("val_loss")),
            "lr": _finite(raw.get("lr")),
            "metrics": {k: _finite(v) for k, v in metrics.items() if isinstance(k, str) and _finite(v) is not None}}


def observe(project: dict, job_id: str, status: dict) -> None:
    """Keep the engine's epoch history of this training in the project. Called whenever the server reads the
    training's status; cheap when nothing changed. Only a fresh start replaces earlier rounds."""
    try:
        if status.get("job_id") not in (None, job_id):
            return
        history = [row for row in (_row(r) for r in status.get("loss_history") or [] if isinstance(r, dict)) if row]
        second = bool((status.get("metrics") or {}).get("firstRounds"))
        if not history and not second:
            return
        final = status.get("status") in TERMINAL
        total = status.get("total_epochs") or None
        key = (str(project.get("project_dir")), job_id)
        last = history[-1] if history else {}
        signature = (second, len(history), last.get("epoch"), last.get("train_loss"), final, total)
        if _seen.get(key) == signature:
            return
        path = _path(project, job_id)
        if path is None:
            return
        with _write_lock:
            saved = read(project, job_id) or {}
            # A late observation of the first start must never refill the second curve.
            if saved.get("secondStart") and not second:
                return
            if second and not saved.get("secondStart"):
                saved = {}
            merged = {int(r["epoch"]): r for r in saved.get("epochs", []) if isinstance(r, dict) and "epoch" in r}
            merged.update({r["epoch"]: r for r in history})
            record = {"version": VERSION, "jobId": job_id, "totalEpochs": total or saved.get("totalEpochs"),
                      "final": final or bool(saved.get("final")),
                      "epochs": [merged[e] for e in sorted(merged)],
                      "updatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            if second:
                record["secondStart"] = True
            if {k: v for k, v in saved.items() if k != "updatedAt"} != {k: v for k, v in record.items() if k != "updatedAt"}:
                _write(path, record)
        _seen[key] = signature
    except Exception:  # a curve must never break a training status read
        LOG.warning("Could not keep the training curve of %s", job_id, exc_info=True)


def _write(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}-",
                                     suffix=".tmp", delete=False) as out:
        json.dump(record, out, ensure_ascii=False, allow_nan=False)
        out.flush()
        os.fsync(out.fileno())
        temporary = out.name
    os.replace(temporary, path)


def _point(row: dict) -> dict:
    # Recheck records written by earlier versions. Unavailable scores (including -1)
    # and fractional or impossible photo counts are missing values, not measurements.
    metrics = row.get("metrics") if isinstance(row.get("metrics"), dict) else {}
    point = {"epoch": row["epoch"], "trainLoss": _finite(row.get("train_loss")),
             "valLoss": _finite(row.get("val_loss"))}
    for engine_name, name in SCORES.items():
        score = _finite(metrics.get(engine_name))
        if score is not None and 0 <= score <= 1:
            point[name] = score
    for name in COUNTS:
        count = _finite(metrics.get(name))
        if count is not None and count.is_integer() and 0 <= count < 2 ** 53:
            point[name] = int(count)
    for name, total in (("missed", "defects"), ("rejected", "goods")):
        if name in point and total in point and point[name] > point[total]:
            del point[name]
    return point


def _json(path: Path) -> dict:
    try:
        if path.is_file() and not path.is_symlink():
            if path.name == "model_meta.json":
                return model_description.optional(path)
            value = json.loads(path.read_text(encoding="utf-8"))
            return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        pass
    return {}


def single_fit(project: dict, job_id: str) -> bool:
    """Methods that fit once instead of repeating epochs: PatchCore memory banks and the fast frozen classifier."""
    if project.get("task") == "anomaly":
        return True
    root = Path(project["models_dir"]) / job_id
    if (root / "patchcore-input.json").is_file():
        return True
    recipe = _json(root / "getitune-input.json")
    meta = _json(root / "model_meta.json")
    return bool(recipe.get("frozenBackbone") or meta.get("engine") == "frozen_classifier"
                or meta.get("frozen_backbone"))


def kept_epoch(project: dict, job_id: str) -> int | None:
    meta = _json(Path(project["models_dir"]) / job_id / "model_meta.json")
    for selection in (meta.get("checkpoint_selection"), (meta.get("trainingOptions") or {}).get("checkpointSelection")):
        if isinstance(selection, dict) and isinstance(selection.get("epoch"), int) and selection["epoch"] > 0:
            return selection["epoch"]
    return None


def _series(request: Request, project: dict, job_id: str, entry: dict, *, candidate=None, selected=False) -> dict:
    from . import routes
    state = entry.get("last_state")
    saved = read(project, job_id)
    if entry.get("preparing") and state not in ("failed", "stopped"):
        # Accepted but not yet handed to the engine (a search starts each candidate this way): the engine does not
        # know the job yet, so asking it would wrongly report a missing, failed training.
        state = "stopping" if state == "stopping" else "queued"
    elif (not entry.get("deletedAt") and (saved is None or not saved.get("final")) and entry.get("kind") == "training"
          and not entry.get("learnedNothing")):
        try:  # keep the newest epochs without changing the job
            from backend.api.routes_training import get_training_status
            observe(project, job_id, routes._engine(get_training_status, job_id=job_id, request=request))
            saved = read(project, job_id)
        except Exception:  # an engine that cannot be asked leaves what was kept
            LOG.info("Training status of %s unavailable for its curve", job_id, exc_info=True)
    points = [_point(row) for row in (saved or {}).get("epochs", [])]
    method = "epochs" if points else ("single_fit" if single_fit(project, job_id) else
                                      "epochs" if state in ("queued", "running", "stopping") else "not_recorded")
    return dict(jobId=job_id, candidate=candidate, selected=selected, state=state, method=method,
                totalEpochs=(saved or {}).get("totalEpochs"), keptEpoch=kept_epoch(project, job_id) if points else None,
                points=points, updatedAt=(saved or {}).get("updatedAt"))


@router.get("/projects/{project_id}/trainings/{run_id}/curves", response_model=TrainingCurves,
            openapi_extra=policy("read"))
def training_curves(project_id: str, run_id: str, request: Request):
    """Loss and validation scores per epoch of one training run (a search: one curve per candidate)."""
    from . import routes
    project = routes._project(request)
    with store.project_lock(project):
        entry = store.job_entry(project, run_id)
        jobs = {}
        if entry.get("kind") == "search":
            for position, row in enumerate(entry.get("candidates", [])):
                child = row.get("jobId")
                if child:
                    try:
                        jobs[child] = (position + 1, store.job_entry(project, child))
                    except Exception:
                        jobs[child] = (position + 1, {"kind": "training", "last_state": row.get("state")})
    if entry.get("kind") == "training":
        return dict(runId=run_id, kind="training", series=[_series(request, project, run_id, entry)])
    if entry.get("kind") != "search":
        raise not_found("학습")
    selected = entry.get("selectedModelId")
    series = [_series(request, project, child, child_entry, candidate=number, selected=child == selected)
              for child, (number, child_entry) in jobs.items()]
    return dict(runId=run_id, kind="search", series=series)
