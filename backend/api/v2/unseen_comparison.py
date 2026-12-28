"""An advisory comparison on today's labelled originals. No model evaluation or pass evidence is written."""
from contextlib import closing
from dataclasses import dataclass
import json
import re
import sqlite3
from threading import Event, Lock
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from backend.assistant.catalogue import policy
from backend.assistant.route_policy import EXCLUSIONS
from backend.engine import model_files
from . import (access, duplicate_labels, evaluation_jobs, inspection, inspection_region, label_names, label_requests,
               missed_evidence, model_binding, model_description, model_manifests, model_use, routes, store,
               training_options, verdict)
from .errors import ApiV2Error
from .model_manifests import digest_bytes, encoded

router = APIRouter(prefix="/projects/{project_id}/models/unseen")
for action in ("preview_unseen", "compare_unseen", "stop_unseen"):
    access.ROUTES[action] = "operate"
    EXCLUSIONS[action] = "두 모델이 학습하지 않은 사진의 수와 판정 차이는 담당자가 비교 화면에서 직접 확인합니다."


class UnseenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    models: list[str] = Field(min_length=2, max_length=2)
    revision: str = Field(pattern="^[a-f0-9]{64}$")


class UnseenCounts(BaseModel):
    missed: int
    rejected: int
    review: int
    bound: str | None


class UnseenDifference(BaseModel):
    photoId: str
    name: str
    defect: bool
    answers: dict[str, Literal["OK", "NG", "REVIEW"]]


class UnseenResult(BaseModel):
    counts: dict[str, UnseenCounts]
    differences: list[UnseenDifference]


class UnseenPreview(BaseModel):
    revision: str
    good: int
    defects: int
    minimum: int
    excluded: dict[str, int]
    stale: bool
    result: UnseenResult | None


class UnseenReceipt(BaseModel):
    revision: str


def unknown():
    return ApiV2Error(503, "unseen_unknown", "학습 입력 기록이나 비교 자료를 확인할 수 없습니다. 잠시 후 다시 시도하십시오.")


def changed():
    return ApiV2Error(409, "unseen_changed", "비교할 사진이나 모델의 기준 또는 파일이 바뀌었습니다. 다시 비교하십시오.")


def roles(state, frozen, meta):
    """A label must have the same meaning now and in this model. Honour unambiguous renames."""
    if state.get("normalLabelRequired"):
        return {}
    classes = meta.get("classes") or store.all_labels(frozen)
    before = verdict.project_normal_classes(classes, frozen)
    now = verdict.project_normal_classes(classes, state)
    if len(now) != 1 or before != now:
        return {}
    labels = store.all_labels(state)
    good = verdict.project_normal_classes(labels, state)
    if len(good) != 1:
        return {}
    return {label: label not in good for name in classes
            if (label := label_names.present(state, name, labels)) in labels and (label in good) == (name in now)}


def training_inputs(project, state, models):
    learned, meaning, bindings = {}, [], {}
    for mid in models:
        job = state["jobs"].get(mid) or {}
        digest = job.get("manifestDigest")
        if not digest or job.get("deletedAt"):
            raise ApiV2Error(409, "unseen_no_record", "학습 입력 기록이 없는 모델은 학습하지 않은 사진을 확인할 수 없어 비교할 수 없습니다.")
        try:
            manifest = model_manifests.read(project, digest)
        except ApiV2Error as exc:
            raise unknown() from exc
        frozen = manifest["state"]
        if not frozen["photos"] or manifest["task"] != project["task"]:
            raise unknown()
        for pid, photo in frozen["photos"].items():
            if photo.get("split") == "test":
                continue
            if not photo.get("split") and not photo.get("label"):
                continue
            if photo.get("split") not in ("train", "val") or not re.fullmatch("[a-f0-9]{64}", photo["sha256"]):
                raise unknown()
            learned[f"frozen:{mid}:{pid}"] = photo
        files = model_binding.fingerprint(project, mid)
        if not files:
            raise unknown()
        meta = model_description.require(project, mid)
        meaning.append(roles(state, frozen, meta) if project["task"] == "classification"
                       else {"good": False, "defect": True})
        bindings[mid] = dict(files=files, manifest=digest, calibration=(state.get("calibrations") or {}).get(mid),
                             enhancement=job.get("enhancement"), search=job.get("searchId"))
    return learned, meaning, bindings


def read_photo(project, photo):
    path = store.photo_path(project, photo)
    if not path.is_relative_to(store.v2_dir(project)) or path.resolve() != path or not path.is_file():
        raise changed()
    data = path.read_bytes()
    if digest_bytes(data) != photo.get("sha256"):
        raise changed()
    return data


def select(project, state, learned, meaning, stop):
    # Include removed training originals in the same equivalence classes as today's photos.
    photos = state["photos"]
    groups = duplicate_labels.same_pictures(dict(state, photos={**photos, **learned}))
    grouped = {pid for group in groups for pid in group}
    groups.extend([pid] for pid in photos if pid not in grouped)
    skipped = dict(learned=0, unlabelled=0, ambiguous=0, duplicate=0, unavailable=0)
    pending = {record["photoId"] for record in label_requests.open_requests(state).values()}
    evidence = missed_evidence.load(project, state)
    if evidence.unread:
        raise unknown()
    selected = {}
    for group in groups:
        check_stop(stop)
        ids = [pid for pid in group if pid in photos]
        if len(ids) != len(group):
            skipped["learned"] += len(ids)
            continue
        labelled = [pid for pid in ids if pid not in pending and missed_evidence.confirmed(project, photos[pid])]
        skipped["unlabelled"] += len(ids) - len(labelled)
        if not labelled:
            continue
        truths = {known.get(photos[pid]["label"]) for pid in labelled for known in meaning}
        if (None in truths or len(truths) != 1 or
                (False in truths and any(evidence.of(pid, photos[pid]) for pid in labelled))):
            skipped["ambiguous"] += len(labelled)
            continue
        for i, pid in enumerate(labelled):
            photo = photos[pid]
            try:
                read_photo(project, photo)
            except (OSError, ApiV2Error):
                skipped["unavailable"] += 1
                continue
            selected[pid] = dict(sha256=photo["sha256"], label=photo["label"], defect=truths.pop(),
                                 name=photo.get("name") or photo["file"])
            skipped["duplicate"] += len(labelled) - i - 1
            break
    return selected, skipped


@dataclass
class Plan:
    state: dict
    basis: dict
    skipped: dict

    @property
    def revision(self):
        return digest_bytes(encoded(self.basis))


def plan(request, project, models, stop=None):
    if project["task"] not in ("classification", "anomaly"):
        raise ApiV2Error(409, "unseen_unsupported", "이 검사 유형에서는 학습하지 않은 사진으로 비교할 수 없습니다.")
    if len(set(models)) != 2:
        raise ApiV2Error(422, "invalid_request", "서로 다른 두 모델을 선택하십시오.")
    try:
        state = store.snapshot_state(project)
        for mid in models:
            routes._model(request, project, mid)
        learned, meaning, bindings = training_inputs(project, state, models)
        selected, skipped = select(project, state, learned, meaning, stop)
        state.setdefault(inspection_region.KEY, None)
        state[verdict.OF_TRAINING] = True
        settings = {key: state.get(key) for key in (inspection_region.KEY, "review_threshold", "missRateTarget",
                    "autoOkOverride", "normal_label", "normal_aliases", "labelRenames", "explicit_roles", "labels")}
        return Plan(state, dict(models=bindings, settings=settings, photos=selected,
                                pixels=model_manifests.UPRIGHT, task=project["task"]), skipped)
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as exc:
        raise unknown() from exc


def path_of(project):
    return store.v2_dir(project) / "unseen-comparisons.sqlite"


def pair(models):
    return digest_bytes(encoded(sorted(models)))


def saved(project, models):
    path = path_of(project)
    if not path.is_file():
        return None
    with closing(sqlite3.connect(path)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='reports'").fetchone():
            return None
        row = db.execute("SELECT body FROM reports WHERE pair=?", (pair(models),)).fetchone()
        return json.loads(row[0]) if row else None


@router.get("", openapi_extra=policy("read"))
def preview_unseen(project_id: str, request: Request, first: str, second: str) -> UnseenPreview:
    project = routes._project(request)
    models = [first, second]
    current = plan(request, project, models)
    previous = saved(project, models)
    photos = current.basis["photos"]
    defects = sum(photo["defect"] for photo in photos.values())
    stale = previous is not None and previous["basis"] != current.basis
    return UnseenPreview(revision=current.revision, good=len(photos)-defects, defects=defects,
                         minimum=model_use.MIN_COMPARED, excluded=current.skipped, stale=stale,
                         result=previous["result"] if previous and not stale else None)


def predict(request, project, current, mid, pid, runtime):
    photo = current.state["photos"][pid]
    result = routes._predict(request, project, mid, read_photo(project, photo), current.basis["photos"][pid]["name"],
                             policy_state=current.state, runtime=runtime)
    if not training_options._scorable(project["task"], result, patch="patch.onnx" in runtime.files):
        raise ApiV2Error(409, "unseen_unscored", "판정하지 못한 사진이 있어 비교를 마치지 못했습니다. 원본과 모델 파일을 확인하십시오.")
    answer = training_options.model_verdict(result)
    if answer not in ("OK", "NG", "REVIEW"):
        raise unknown()
    return answer


def check_stop(stop):
    if stop is not None and stop.is_set():
        raise ApiV2Error(409, "unseen_stopped", "사진 비교를 중지했습니다.")


def score(request, project, current, mid, db, stop):
    binding = current.basis["models"][mid]
    key = digest_bytes(encoded([binding, current.basis["settings"], current.basis["pixels"]]))
    kept = dict(db.execute("SELECT photo,answer FROM answers WHERE basis=?", (key,)))
    runtime, calls, fresh = None, {}, []
    for pid, photo in current.basis["photos"].items():
        check_stop(stop)
        sha = photo["sha256"]
        answer = kept.get(sha)
        if answer not in ("OK", "NG", "REVIEW"):
            if runtime is None:
                files = model_files.read(model_binding.folder(project, mid))
                if files.digest != binding["files"]:
                    raise changed()
                with model_files.using(files):
                    runtime = model_files.bind(inspection.open_runtime(project, mid), files)
                if runtime is None or getattr(runtime, "files", None) is None:
                    raise unknown()
            answer = predict(request, project, current, mid, pid, runtime)
            fresh.append((key, sha, answer))
        calls[pid] = answer
    with db:
        db.executemany("INSERT OR REPLACE INTO answers VALUES(?,?,?)", fresh)
    return calls


def summarize(photos, answers):
    counts = {}
    defects = sum(p["defect"] for p in photos.values())
    for mid, calls in answers.items():
        missed = sum(photo["defect"] and calls[pid] == "OK" for pid, photo in photos.items())
        counts[mid] = dict(missed=missed, review=sum(v == "REVIEW" for v in calls.values()),
                           rejected=sum(not photo["defect"] and calls[pid] == "NG" for pid, photo in photos.items()),
                           bound=model_use.answer(dict(missed=missed, defects=defects))["bound"])
    differences = []
    for pid, photo in photos.items():
        row = {mid: calls[pid] for mid, calls in answers.items()}
        if len(set(row.values())) > 1:
            differences.append(dict(photoId=pid, name=photo["name"], defect=photo["defect"], answers=row))
    differences.sort(key=lambda r: not (r["defect"] and "OK" in r["answers"].values()))
    return dict(counts=counts, differences=differences)


_guard = Lock()
_running = {}


def evaluate(request, project, body, stop):
    try:
        current = plan(request, project, body.models, stop)
        photos = current.basis["photos"]
        if current.revision != body.revision or not photos:
            raise changed()
        with closing(sqlite3.connect(path_of(project))) as db:
            db.execute("CREATE TABLE IF NOT EXISTS answers(basis,photo,answer,PRIMARY KEY(basis,photo))")
            db.execute("CREATE TABLE IF NOT EXISTS reports(pair PRIMARY KEY,body)")
            answers = {mid: score(request, project, current, mid, db, stop) for mid in body.models}
            result = summarize(photos, answers)
            if plan(request, project, body.models, stop).revision != current.revision:
                raise changed()
            with _guard, db:
                check_stop(stop)
                db.execute("INSERT OR REPLACE INTO reports VALUES(?,?)",
                           (pair(body.models), encoded(dict(basis=current.basis, result=result))))
        # A receipt can outlive the comparison. Only the preview may return numbers, after checking the basis.
        return dict(revision=current.revision)
    finally:
        with _guard:
            _running.pop(project["project_dir"], None)


@router.post("", response_model=UnseenReceipt, responses=routes.output.json_response(evaluation_jobs.EvaluationPending, 202),
             openapi_extra=policy("compute", UnseenRequest))
def compare_unseen(project_id: str, request: Request, body: UnseenRequest):
    project = routes._project(request)
    key = project["project_dir"]
    with _guard:
        if key in _running:
            raise ApiV2Error(409, "unseen_busy", "이 프로젝트에서 사진을 비교하고 있습니다. 끝난 뒤 다시 시도하십시오.")
        stop = Event()
        _running[key] = (body, stop)
    return evaluation_jobs.run(project, "comparison", evaluate, request, project, body, stop, wait=0)


@router.post("/stop", openapi_extra=policy("compute", UnseenRequest))
def stop_unseen(project_id: str, request: Request, body: UnseenRequest) -> UnseenReceipt:
    project = routes._project(request)
    with _guard:
        running = _running.get(project["project_dir"])
        if running and running[0] == body:
            running[1].set()
    return UnseenReceipt(revision=body.revision)
