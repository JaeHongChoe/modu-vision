"""Score distribution, threshold preview and photo-backed confusion cells for one finished model.

Read-only. Every count comes from ``verdict.py``, the same rule serving and the result screen use, evaluated on
the model's validation photos at each candidate threshold. Saving a threshold is not done here: the screen sends
the existing project settings request (``PATCH /projects/{id}`` with ``reviewThreshold`` and ``If-Match``).

Two count sets are made per threshold. ``opened`` is the model's own judgement (the cost of the threshold if
automatic pass were open), which a release that opens none keeps to itself: of it the answer has only the defects that
would become candidates for a pass (``passCandidateDefects``). ``held`` sends every would-be pass to review, which is what serving does while
automatic pass is held. The direction that makes passing harder is ``stricter``: a higher cutoff for
classification (a normal photo passes only at or above it), a lower one for detection (a box at or above it fails).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel

from backend import release_gate
from backend.assistant.catalogue import policy

from . import designation, inspection, evaluation_orientation, inspection_region, missed_evidence, model_manifests, release_answers, response_models as output, routes, store, stored_results, verdict
from .errors import ApiV2Error

router = APIRouter(prefix="/projects/{project_id}/models/{model_id}")
GRID = [round(step / 100, 2) for step in range(101)]
GATE_DEFECT_THRESHOLD = .60


class PhotoRef(BaseModel):
    name: str
    thumbnailUrl: str
    previewUrl: str


class PreviewPhoto(BaseModel):
    photoId: str | None
    name: str | None
    defective: bool
    truth: str | None
    predicted: str | None
    score: float | None
    overflow: float | None = None


class OutcomeCounts(BaseModel):
    total: int
    good: int
    defects: int
    missed: int
    rejected: int
    review: int
    reviewGood: int
    reviewDefect: int


class SweepPoint(BaseModel):
    threshold: float
    opened: OutcomeCounts | None = None
    held: OutcomeCounts
    test: OutcomeCounts | None = None
    """Recorded held-out photos at this criterion, before automatic-pass holds. Never used to choose a cutoff.
    ``opened`` and ``test`` are None while this release opens no automatic pass (``ThresholdPreview.notShown``)."""
    passCandidateDefects: int
    """The defects that would become candidates for a pass at this criterion. Always given."""
    testDefects: int | None = None
    testPassCandidateDefects: int | None = None
    """The same of the held-out photos, and how many defects they hold. None without such photos."""


class ThresholdPreview(BaseModel):
    task: Literal["classification", "detection"]
    split: Literal["val"]
    stricter: Literal["higher", "lower"]
    currentThreshold: float
    selectedThreshold: float
    defectThreshold: float | None
    currentDefectThreshold: float | None
    source: Literal["server", "project", "training", "calibration"]
    adjustable: bool
    fixedReason: Literal["training_cutoff", "review_all_normal", "normal_label_changed"] | None
    automaticPassHeld: bool
    automaticRejectHeld: bool = False
    previousRegion: bool = False
    normalLabels: list[str]
    noPassLine: bool = False
    """The model has no pass line. At every threshold a defect that it called good counts as missed and a
    person confirms each photo that it called good: another threshold changes neither number, and none can be saved."""
    testUnavailable: designation.HeldOutReplay | None = None
    """There is a recorded test, and its figures cannot be made from its rows: why, as the designation says it. ``testDefects``
    and ``testPassCandidateDefects`` are then None at every threshold."""
    zeroMissThreshold: float | None
    photos: list[PreviewPhoto]
    sweep: list[SweepPoint]
    notShown: release_answers.NotShown | None = None


class ConfusionCell(BaseModel):
    count: int
    photoIds: list[str]


class ConfusionPhotos(BaseModel):
    split: Literal["val", "test"]
    labels: list[str]
    cells: list[list[ConfusionCell]]


class EvaluationCharts(BaseModel):
    modelId: str
    preview: ThresholdPreview | None
    previewUnavailable: Literal["unsupported_task", "unsupported_model", "no_normal_label", "normal_label_changed",
                                "no_validation_scores", "results_unreadable", "evaluation_not_upright"] | None
    evaluationOrientation: evaluation_orientation.EvaluationRequired | None = None
    """Set with ``evaluation_not_upright``: no count at any threshold is given from the stored scores."""
    confusion: ConfusionPhotos | None
    photos: dict[str, PhotoRef]


def _read(path: Path):
    if path.is_symlink() or not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


class _Photos:
    """Display names and image addresses, pinned to the model's own copy when it has one."""

    def __init__(self, project, model_id, entry):
        self.base = f"/api/v2/projects/{project['id']}"
        self.model_id = model_id
        self.pinned = bool(entry.get("manifestDigest"))
        self.frozen = model_manifests.model_state(project, model_id)["photos"] if self.pinned else {}
        self.refs: dict[str, dict] = {}

    def add(self, photo_id, fallback):
        if not isinstance(photo_id, str) or not store.PHOTO_ID.match(photo_id):
            return None
        if self.pinned and photo_id not in self.frozen:
            return None
        if photo_id not in self.refs:
            name = (self.frozen.get(photo_id) or {}).get("file") or fallback or photo_id
            prefix = (f"{self.base}/models/{self.model_id}/evidence/photos/{photo_id}" if self.pinned
                      else f"{self.base}/photos/{photo_id}")
            self.refs[photo_id] = dict(name=name, thumbnailUrl=f"{prefix}/thumbnail",
                                       previewUrl=f"{prefix}/preview")
        return photo_id


def _counts(raw):
    return {key: int(raw[key]) for key in OutcomeCounts.model_fields}


def _point(threshold, opened, held, test=None):
    """The counts at one threshold. ``test``: those of the held-out photos, where there are any."""
    out = dict(threshold=threshold, opened=_counts(opened), held=_counts(held), test=test and _counts(test))
    out["passCandidateDefects"] = out["opened"]["missed"]
    if test:
        out.update(testDefects=out["test"]["defects"], testPassCandidateDefects=out["test"]["missed"])
    return out


def _thresholds(*extra):
    # The values in force are kept exactly (a training cutoff can have more than two decimals).
    return sorted({*GRID, *(float(value) for value in extra if value is not None)})


def _zero_miss(sweep, stricter):
    safe = [point["threshold"] for point in sweep
            if point["opened"]["defects"] and point["passCandidateDefects"] == 0]
    if not safe:
        return None
    return min(safe) if stricter == "higher" else max(safe)


def _validation_rows(model_root):
    recipe = _read(model_root / "getitune-input.json") or {}
    return [row for row in recipe.get("rows", []) if len(row) > 2 and row[2] == "val"]


def _classification(project, model_id, entry, state, photos):
    from backend.engine import training_files
    from backend.engine.getitune_runtime import classifier
    model = classifier(model_id, Path(project["models_dir"]))
    if model is None:
        return None, "unsupported_model"
    normal = verdict.project_normal_classes(model.metadata["classes"], state)
    if not normal:
        return None, "normal_label_changed" if store.normal_label(state) else "no_normal_label"
    stored_results.require(project, model_id, "validation_scores.json")
    rows = model.validation_scores()
    facts = routes._validation_policy(model, state, scores=rows)
    if not rows or not facts:
        return None, "no_validation_scores"
    rows = [tuple(row) for row in rows]
    gate = "passGate" in model.metadata
    # A model without a pass line is shown at its ordinary decision. The 1 that stands in for its line passes nothing and
    # would say that no defect was missed.
    no_line = bool(facts.get("noPassLine"))
    current = float(facts["ordinaryThreshold"] if no_line else facts["effectiveThreshold"])
    fine = []
    if gate:
        # A project may save a cutoff stricter than the training cutoff (classification_gate.stricter_cutoff);
        # the defect side stays fixed. Finer steps above the training cutoff make those choices reachable.
        source = facts.get("thresholdSource") or "training"
        fixed_defect = current_defect = float(facts.get("effectiveDefectThreshold", GATE_DEFECT_THRESHOLD))
        training = float(facts.get("selectedThreshold", current))
        fine = [value for value in [round(.99 + step / 1000, 3) for step in range(1, 10)]
                + [round(.999 + step / 10000, 4) for step in range(1, 10)] if value > training]
    else:
        source = facts.get("source", "server")
        fixed_defect = None  # a saved project threshold applies to both sides (verdict.validation_policy)
        current_defect = float(facts.get("effectiveDefectThreshold", current))
    no_cutoff = gate and facts.get("reason") in verdict.NO_VALID_CUTOFF
    fixed = ("normal_label_changed" if facts.get("reason") == "normal_label_changed" else
             "training_cutoff" if no_cutoff else "review_all_normal" if not gate and facts.get("reviewAllNormal")
             else None)

    from .classification_assessment import replay
    # Asked as the designation asks it: rows of other photos than the test photos of the training prove nothing here either.
    held_out, problem = replay(entry, model.metadata["classes"], project=project)

    def at(threshold, held, scores=rows):
        if no_line and not held:
            # No threshold stands between such a model and a miss: whatever it called good counts, at every position.
            return verdict.called_good_counts(scores, normal, threshold, fixed_defect)
        if gate:
            return verdict.validation_counts(scores, normal, threshold, fixed_defect, held)
        defect = current_defect if threshold == current else threshold
        return verdict.validation_counts(scores, normal, threshold, defect, held)

    sweep = [_point(t, at(t, False), at(t, True), at(t, False, held_out) if held_out else None)
             for t in _thresholds(current, facts.get("selectedThreshold"), *fine)]
    # Validation scores follow the training recipe's validation rows in order (getitune_runtime). A move of the server
    # leaves the paths in both lists as they were written; nothing is opened here, only the photo number is looked up.
    def here(stored):
        return training_files.present(project["project_dir"], stored) or Path(stored)

    listed = _validation_rows(model.root)
    root = here(entry.get("frozenSource") or store.photos_dir(project))
    mapping = entry.get("photos") or {}
    aligned = len(listed) == len(rows) and all(r[1] == s[0] for r, s in zip(listed, rows))
    preview_photos = []
    for index, (truth, predicted, score) in enumerate(rows):
        pid = name = None
        if aligned:
            path = here(listed[index][0])
            name = path.name
            if path.is_relative_to(root):
                pid = photos.add(mapping.get(path.relative_to(root).as_posix()), name)
        preview_photos.append(dict(photoId=pid, name=photos.refs[pid]["name"] if pid else name,
                                   defective=truth not in normal, truth=truth, predicted=predicted,
                                   score=None if score is None else float(score)))
    return dict(task="classification", split="val", stricter="higher", currentThreshold=current,
                selectedThreshold=float(facts.get("selectedThreshold", current)), defectThreshold=fixed_defect,
                currentDefectThreshold=current_defect, source=source, adjustable=fixed is None, fixedReason=fixed,
                normalLabels=sorted(normal), noPassLine=no_line, testUnavailable=problem, photos=preview_photos, sweep=sweep,
                zeroMissThreshold=_zero_miss(sweep, "higher")), None


def _detection(request, project, model_id, state, photos):
    evaluation = routes._evaluate(request, project, model_id, state.get("review_threshold"))
    rows = [tuple(row) for row in evaluation.get("validationScores") or []]
    if not rows:
        return None, "no_validation_scores"
    default = float(evaluation["defaultThreshold"])
    current = float(verdict.detection_threshold({"confidence": default}, state.get("review_threshold")))

    def at(threshold, held):
        # default=threshold: only the counts at this threshold are needed.
        return verdict.detection_validation_policy(rows, threshold, suspend=held, default=threshold)["counts"]

    sweep = [_point(t, at(t, False), at(t, True))
             for t in _thresholds(current, default)]
    listed = _validation_rows(Path(project["models_dir"]) / model_id)
    aligned = len(listed) == len(rows) and all(bool(r[1]) == s[0] for r, s in zip(listed, rows))
    preview_photos = []
    for index, (defective, score, overflow) in enumerate(rows):
        pid = name = None
        if aligned and len(listed[index]) > 4:
            name = listed[index][4]
            pid = photos.add(listed[index][3], name)
        preview_photos.append(dict(photoId=pid, name=photos.refs[pid]["name"] if pid else name,
                                   defective=bool(defective), truth=None, predicted=None,
                                   score=None if score is None else float(score),
                                   overflow=None if overflow is None else float(overflow)))
    return dict(task="detection", split="val", stricter="lower", currentThreshold=current, selectedThreshold=default,
                defectThreshold=None, currentDefectThreshold=None,
                source="server" if state.get("review_threshold") is None else "project",
                adjustable=True, fixedReason=None, normalLabels=[], photos=preview_photos, sweep=sweep,
                zeroMissThreshold=_zero_miss(sweep, "lower")), None


def _confusion(project, entry, photos):
    """Photos behind each confusion cell, from the kept evaluation the result screen's matrix came from."""
    evaluation = entry.get("evaluation") or {}
    matrix = evaluation.get("confusion") or {}
    labels, cells, rows = matrix.get("labels"), matrix.get("cells"), evaluation.get("predictionRows")
    if not labels or not isinstance(cells, list) or not isinstance(rows, list) or evaluation.get("split") not in ("val", "test"):
        return None
    if evaluation["split"] == "test":
        from .classification_assessment import other_photos
        if other_photos(project, entry, {row.get("photoId") for row in rows}) is not None:
            return None   # not the test photos of this model: they are no evidence of its test
    index = {label: i for i, label in enumerate(labels)}
    found = [[[] for _ in labels] for _ in labels]
    counted = [[0 for _ in labels] for _ in labels]
    for row in rows:
        i, j = index.get(row.get("truth")), index.get(row.get("prediction"))
        if i is None or j is None:
            return None
        counted[i][j] += 1
        if pid := photos.add(row.get("photoId"), row.get("name")):
            found[i][j].append(pid)
    if counted != cells:
        return None  # the rows and the matrix disagree: show no photos rather than the wrong ones
    return dict(split=evaluation["split"], labels=list(labels),
                cells=[[dict(count=cells[i][j], photoIds=found[i][j]) for j in range(len(labels))]
                       for i in range(len(labels))])


def charts(request, project, model_id):
    from .legacy_inputs import require_usable
    if project["task"] not in ("classification", "detection"):
        raise ApiV2Error(422, "unsupported_task", "점수 분포는 분류와 불량 위치 검출 모델에서 볼 수 있습니다.")
    entry = stored_results.row(project, model_id, routes._model(request, project, model_id, kind="managed"))
    require_usable(entry)
    state, counts = store.metadata(project)
    # The photo pages are not read: the labels that name the normal class are the recorded ones and those in use.
    state = store.without_photos(state, counts)
    photos = _Photos(project, model_id, entry)
    again = evaluation_orientation.direction_required(project, model_id, entry)
    if again:
        preview, missing = None, "evaluation_not_upright"
    elif project["task"] == "classification":
        preview, missing = missed_evidence.or_unknown(
            project, model_id, lambda: _classification(project, model_id, entry, state, photos), (None, "results_unreadable"))
    elif project["task"] == "detection":
        if (Path(project["models_dir"]) / model_id / "patch.onnx").is_file():
            preview, missing = None, "unsupported_model"
        else:
            preview, missing = missed_evidence.or_unknown(
                project, model_id, lambda: _detection(request, project, model_id, state, photos), (None, "results_unreadable"))
    if preview:
        facts = inspection.run_policy(project, model_id, state) or {}
        # Unknown hold state is shown as held: the screen must never promise a pass the server would not give.
        preview["automaticPassHeld"] = facts.get("automaticPassSuspended") is not False
        if not inspection_region.same_as_training(project, model_id, state):
            preview["previousRegion"] = True
        if facts.get("automaticRejectHeld"):
            # Both scenarios vary only automatic pass. A reject stop still diverts every reject.
            preview["automaticRejectHeld"] = True
            for step in preview["sweep"]:
                for counts in (step["opened"], step["held"], step.get("test")):
                    if not counts:
                        continue
                    counts["reviewGood"] += counts["rejected"]
                    counts["reviewDefect"] = counts["defects"] - counts["missed"]
                    counts["review"] = counts["reviewGood"] + counts["reviewDefect"]
                    counts["rejected"] = 0
        if release_answers.closed():
            for step in preview["sweep"]:
                step.update(opened=None, test=None)   # the defects that would be candidates stay (``_point``)
            preview["notShown"] = release_gate.AUTOMATIC_PASS_CODE
    confusion = _confusion(project, entry, photos) if project["task"] == "classification" else None
    return dict(modelId=model_id, preview=preview, previewUnavailable=None if preview else missing,
                confusion=confusion, photos=photos.refs, **({"evaluationOrientation": again} if again else {}))


@router.get("/evaluation-charts", openapi_extra=policy("read"), responses=output.json_response(EvaluationCharts)
            | output.json_response(output.EvaluationPending, 202))
def evaluation_charts(project_id: str, model_id: str, request: Request):
    """Validation score distribution with counts at each threshold, and the photos behind each confusion cell."""
    return charts(request, routes._project(request), model_id)
