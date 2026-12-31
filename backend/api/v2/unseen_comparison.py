"""An advisory comparison on today's labelled originals. No model evaluation or pass evidence is written."""
from contextlib import closing
from dataclasses import dataclass
import json
import re
import sqlite3
import stat
from threading import Event, Lock
from typing import Literal

from fastapi import APIRouter, Request
from .one_press import Receipt
from pydantic import BaseModel, ConfigDict, Field

from backend.assistant.catalogue import policy
from backend.assistant.route_policy import EXCLUSIONS
from backend.engine import model_files
from . import (access, duplicate_labels, evaluation_jobs, inspection, inspection_region, label_names, label_requests,
               missed_evidence, model_binding, model_description, model_manifests, model_use, photo_pages, routes, splits, store,
               training_options, unseen_spatial as spatial, verdict)
from .errors import ApiV2Error
from .model_manifests import digest_bytes, encoded

router = APIRouter(prefix="/projects/{project_id}/models/unseen")
for action in ("preview_unseen", "compare_unseen", "stop_unseen"):
    access.ROUTES[action] = "operate"
    EXCLUSIONS[action] = "두 모델이 학습하지 않은 사진의 수와 판정 차이는 담당자가 비교 화면에서 직접 확인합니다."


class UnseenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    models: list[str] = Field(min_length=2, max_length=2)
    runId: str | None = Field(default=None, min_length=1, max_length=64)
    revision: str = Field(pattern="^[a-f0-9]{64}$")


class UnseenCounts(BaseModel):
    missed: int
    rejected: int
    review: int
    passed: int | None = None
    failed: int | None = None
    toPerson: float | None = None
    held: bool | None = None
    bound: str | None
    missedPlaces: int | None = None
    wrongPlacePhotos: int | None = None


class UnseenDifference(BaseModel):
    photoId: str
    name: str
    defect: bool
    missedPlaces: dict[str, int] | None = None
    answers: dict[str, Literal["OK", "NG", "REVIEW"]]


class UnseenResult(BaseModel):
    counts: dict[str, UnseenCounts]
    differences: list[UnseenDifference]
    places: int | None = None


class UnseenPreview(BaseModel):
    revision: str
    good: int
    defects: int
    minimum: int
    excluded: dict[str, int]
    processingFailed: list[str]
    stale: bool
    result: UnseenResult | None
    drawings: dict[str, spatial.UnseenDrawing] | None = None


class UnseenReceipt(Receipt):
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


def missing_record():
    return ApiV2Error(409, "unseen_no_record", "학습 입력 기록이 없는 모델은 학습하지 않은 사진을 확인할 수 없어 비교할 수 없습니다.")


def related_inputs(manifest):
    """The parent's whole lineage, plus aliases of confirmed bundles used by this training."""
    inherited = manifest.get("inheritedInputs")
    options = manifest.get("options") or {}
    parent = ((options.get("config_overrides") or {}).get("advanced") or {}).get("warmStart")
    if (inherited is not None and inherited.get("known") is not True) or (parent and not inherited):
        raise missing_record()
    bundles = list(manifest.get("priorFieldEvidence", []))
    if inherited:
        bundles.append(inherited)
    for bundle in bundles:
        for digest in bundle["hashes"]:
            if not re.fullmatch("[a-f0-9]{64}", digest):
                raise unknown()
            yield dict(sha256=digest)
        for group in bundle["groups"]:
            if not group:
                raise unknown()
            yield dict(groupKey=group)


def training_inputs(project, state, models):
    learned, meaning, bindings = {}, [], {}
    for mid in models:
        job = state["jobs"].get(mid) or {}
        digest = job.get("manifestDigest")
        if not digest or job.get("deletedAt"):
            raise missing_record()
        try:
            manifest = model_manifests.read(project, digest)
        except ApiV2Error as exc:
            raise unknown() from exc
        frozen = manifest["state"]
        if not frozen["photos"] or manifest["task"] != project["task"]:
            raise unknown()
        for index, related in enumerate(related_inputs(manifest)):
            learned[f"related:{mid}:{index}"] = related
        for pid, photo in frozen["photos"].items():
            if photo.get("split") == "test":
                continue
            if not photo.get("split") and not missed_evidence.confirmed(project, photo):
                continue
            if photo.get("split") not in ("train", "val") or not re.fullmatch("[a-f0-9]{64}", photo["sha256"]):
                raise unknown()
            learned[f"frozen:{mid}:{pid}"] = photo
        files = model_binding.fingerprint(project, mid)
        if not files:
            raise unknown()
        meta = model_description.require(project, mid)
        if project["task"] in spatial.TASKS:
            if meta.get("family") == "patch" or meta.get("engine") == "patch":
                raise ApiV2Error(409, "unseen_unsupported", "패치 모델은 불량 위치를 평가하지 않아 비교할 수 없습니다.")
            mapping = spatial.vocabulary(project["task"], state, meta)
            if len(set(mapping.values())) != len(mapping):
                raise unknown()
            meaning.append(set(mapping.values()))
        else:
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


def learned_photos(state, learned):
    """Ask about exposure by part, then count unique pictures within the remaining parts."""
    combined = {**state["photos"], **learned}
    aliases = {}
    for pid, photo in combined.items():
        digest = photo.get("sha256")
        # The field ledger can identify the part under either name.
        if photo.get("partId") and digest:
            aliases[f"part:{pid}"] = dict(sha256=digest, groupKey=photo["partId"])
    combined.update(aliases)
    return {pid for group in splits.part_groups(combined, state) if any(key in learned for key in group)
            for pid in group if pid in state["photos"]}


def stamp(path):
    try:
        info = path.lstat()
    except OSError:
        return None
    if stat.S_ISREG(info.st_mode):
        return [info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_ino]
    return None


def select(project, state, learned, meaning, stop):
    exposed = learned_photos(state, learned)
    photos = {pid: p for pid, p in state["photos"].items() if pid not in exposed}
    groups = duplicate_labels.same_pictures(dict(state, photos=photos))
    grouped = {pid for group in groups for pid in group}
    groups.extend([pid] for pid in photos if pid not in grouped)
    skipped = dict(learned=len(exposed), unlabelled=0, ambiguous=0, duplicate=0, unavailable=0)
    pending = {record["photoId"] for record in label_requests.open_requests(state).values()}
    evidence = missed_evidence.load(project, state)
    if evidence.unread:
        raise unknown()
    selected, stamps, candidates = {}, {}, {}
    root = store.photos_dir(project)
    task = project["task"]
    localized = task in spatial.TASKS
    annotations = {}
    for group in groups:
        check_stop(stop)
        labelled = []
        for pid in group:
            photo = photos[pid]
            reason = "unlabelled" if pid in pending or not missed_evidence.confirmed(project, photo) else None
            if localized and pid not in pending:
                reason = spatial.exclusion(task, photo)
            if reason:
                skipped[reason] = skipped.get(reason, 0) + 1
            else:
                labelled.append(pid)
        if not labelled:
            continue
        if localized:
            for pid in labelled:
                annotations[pid] = spatial.annotation(task, photos[pid])
            marks = spatial.names(task, photos[labelled[0]])
            truths = {bool(marks)}
            if (len({annotations[pid] for pid in labelled}) > 1 or not all(marks <= known for known in meaning)
                    or any((record := evidence.of(pid, photos[pid])) and
                           not missed_evidence.shows_defect(project, state, record, photos[pid]) for pid in labelled)):
                skipped["ambiguous"] += len(labelled)
                continue
        else:
            truths = {known.get(photos[pid]["label"]) for pid in labelled for known in meaning}
            if (None in truths or len(truths) != 1 or
                    (False in truths and any(evidence.of(pid, photos[pid]) for pid in labelled))):
                skipped["ambiguous"] += len(labelled)
                continue
        # The request identifies the catalogue candidates, even if the first copy disappears
        # between the preview and the job and a different copy has to stand for this picture.
        defect = truths.pop()
        for pid in labelled:
            photo = photos[pid]
            candidates[pid] = dict(sha256=photo["sha256"], label=photo.get("label"), defect=defect,
                                   name=photo.get("name") or photo["file"], group=labelled[0])
            if localized:
                candidates[pid]["annotation"] = annotations[pid]
        for i, pid in enumerate(labelled):
            photo = photos[pid]
            path = root / photo["file"] if localized else root / store.photo_folder(photo) / photo["file"]
            mark = stamp(path) if path.is_relative_to(root) and ".." not in path.parts else None
            if mark is None and i + 1 < len(labelled):
                skipped["unavailable"] += 1
                continue
            selected[pid] = candidates[pid]
            stamps[pid] = mark
            skipped["duplicate"] += len(labelled) - i - 1
            break
    return selected, skipped, stamps, candidates


@dataclass
class Plan:
    state: dict
    basis: dict
    skipped: dict
    stamps: dict
    revision: str


def plan(request, project, models, stop=None):
    if project["task"] == "text_reading":
        raise ApiV2Error(409, "unseen_unsupported", "문자 읽기는 정답 문자열로 양품과 불량을 구분할 수 없어 비교하지 않습니다.")
    if project["task"] not in ("classification", "anomaly", *spatial.TASKS):
        raise ApiV2Error(409, "unseen_unsupported", "이 검사 유형에서는 학습하지 않은 사진으로 비교할 수 없습니다.")
    if len(set(models)) != 2:
        raise ApiV2Error(422, "invalid_request", "서로 다른 두 모델을 선택하십시오.")
    try:
        state = store.snapshot_state(project)
        for mid in models:
            routes._model(request, project, mid)
        learned, meaning, bindings = training_inputs(project, state, models)
        selected, skipped, stamps, candidates = select(project, state, learned, meaning, stop)
        # Only the predictor uses the comparison policy. Never add it to project settings.
        policy_state = {inspection_region.KEY: None, **state, verdict.OF_TRAINING: True}
        settings = {key: state.get(key) for key in (inspection_region.KEY, "review_threshold", "missRateTarget",
                    "autoOkOverride", "normal_label", "normal_aliases", "labelRenames", "explicit_roles", "labels")}
        basis = dict(models=bindings, settings=settings, photos=selected,
                     pixels=model_manifests.UPRIGHT, task=project["task"])
        revision = digest_bytes(encoded(dict(basis, photos=candidates)))
        return Plan(policy_state, basis, skipped, stamps, revision)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, sqlite3.Error) as exc:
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


def open_difference(project, models, photo_id, revision, previous):
    """Check the report and one original's record, without selecting the cohort again."""
    if (project["task"] not in spatial.TASKS or not previous or not revision or previous.get("revision") != revision
            or not any(row["photoId"] == photo_id for row in previous["result"]["differences"])):
        raise changed()
    basis = previous["basis"]
    with photo_pages.connection(project) as db:
        db.execute("BEGIN")
        state, _ = photo_pages.metadata(db)
        row = db.execute("SELECT body FROM photos WHERE id=?", (photo_id,)).fetchone()
    if (not row or any(state.get(k) != v for k, v in basis["settings"].items())
            or any(record["photoId"] == photo_id for record in label_requests.open_requests(state).values())):
        raise changed()
    photo = json.loads(row[0])
    recorded = basis["photos"][photo_id]
    if (spatial.exclusion(project["task"], photo) or photo["sha256"] != recorded["sha256"]
            or spatial.annotation(project["task"], photo) != recorded["annotation"]
            or stamp(store.photo_path(project, photo)) != previous["stamps"][photo_id]):
        raise changed()
    drawings = {}
    with closing(sqlite3.connect(path_of(project))) as db:
        for mid in models:
            if model_binding.fingerprint(project, mid) != basis["models"][mid]["files"]:
                raise changed()
            row = db.execute("SELECT drawing FROM localized WHERE basis=? AND photo=?",
                             (basis_key(basis, mid), spatial_key(recorded))).fetchone()
            if not row or not row[0]:
                raise changed()
            drawings[mid] = dict(json.loads(row[0]), mask=photo.get("maskPng"))
    return UnseenPreview(drawings=drawings, revision=revision, good=previous["good"], defects=previous["defects"],
                         processingFailed=[], minimum=model_use.MIN_COMPARED, excluded={}, stale=False, result=None)


def current_workload(request, project, report):
    """Replay only the common photos. A cached comparison cannot cache today's holds or audit."""
    from . import designation, routing_forecast

    for mid, calls in report["calls"].items():
        counts = report["result"]["counts"][mid]
        counts.update(passed=sum(v == "OK" for v in calls.values()),
                      failed=sum(v == "NG" for v in calls.values()))
        seen = {}
        try:
            forecast = routing_forecast.forecast(request, project, mid, seen)
            criterion = designation.model_criterion(project, seen["state"], mid, seen["facts"])
        except (ApiV2Error, OSError, sqlite3.Error):
            continue  # An unavailable forecast is not zero.
        held = forecast["held"] or bool(designation.held_reason(criterion))
        rows = [dict(photoId=pid, verdict="REVIEW" if (held and v == "OK") or
                     (seen["rejectHeld"] and v == "NG") else v) for pid, v in calls.items()]
        draw = routing_forecast.reject_draw(seen["applied"], report["basis"], seen["percent"], mid)
        routed = routing_forecast.routed_counts(rows, held, seen["percent"], sampled=draw)
        counts.update(held=held, toPerson=routed["toPerson"])


@router.get("", openapi_extra=policy("read"))
def preview_unseen(project_id: str, request: Request, first: str, second: str,
                   photoId: str | None = None, revision: str | None = None) -> UnseenPreview:
    project = routes._project(request)
    models = [first, second]
    previous = saved(project, models)
    if photoId is not None:
        return open_difference(project, models, photoId, revision, previous)
    current = plan(request, project, models)
    old_marks = (previous or {}).get("stamps", {})
    stale = previous is not None and ("calls" not in previous or previous["basis"] != current.basis
                                      or old_marks != current.stamps)
    excluded = dict(previous["excluded"]) if previous and not stale else {}
    for pid, mark in current.stamps.items():
        if mark is None or (old_marks.get(pid) and mark != old_marks[pid]
                            and previous["basis"]["photos"][pid]["sha256"] == current.basis["photos"][pid]["sha256"]):
            excluded[pid] = "unavailable"
    failed = []
    photos = current.basis["photos"]
    for pid, reason in excluded.items():
        current.skipped[reason] = current.skipped.get(reason, 0) + 1
        if reason == "processing_failed" and len(failed) < 3:
            failed.append(photos[pid]["name"])
    defects = sum(photo["defect"] for pid, photo in photos.items() if pid not in excluded)
    if previous and not stale:
        current_workload(request, project, previous)
    return UnseenPreview(revision=current.revision, good=len(photos)-len(excluded)-defects, defects=defects,
                         processingFailed=failed,
                         minimum=model_use.MIN_COMPARED, excluded=current.skipped, stale=stale,
                         result=previous["result"] if previous and not stale else None)


def predict(request, project, current, mid, pid, runtime, data):
    try:
        result = routes._predict(request, project, mid, data, current.basis["photos"][pid]["name"],
                                 policy_state=current.state, runtime=runtime)
    except ApiV2Error as exc:
        if exc.code == "processing_failed":
            return None
        raise
    if isinstance(result, dict) and "processing_failed" in (result.get("reason"), result.get("processingError")):
        if result.get("reason") not in ("model_not_ready", "model_evidence_unavailable"):
            return None
    if not training_options._scorable(project["task"], result, patch="patch.onnx" in runtime.files):
        raise ApiV2Error(409, "unseen_unscored", "판정하지 못한 사진이 있어 비교를 마치지 못했습니다. 원본과 모델 파일을 확인하십시오.")
    answer = training_options.model_verdict(result)
    if answer not in ("OK", "NG", "REVIEW"):
        raise unknown()
    return answer


def check_stop(stop):
    if stop is not None and stop.is_set():
        raise ApiV2Error(409, "unseen_stopped", "사진 비교를 중지했습니다.")


def basis_key(basis, mid):
    return digest_bytes(encoded([basis["models"][mid], basis["settings"], basis["pixels"]]))


def spatial_key(photo):
    return photo["sha256"] + ":" + photo["annotation"]


def score(request, project, current, mid, db, stop, excluded, *, prove, redraw=None):
    binding = current.basis["models"][mid]
    key = basis_key(current.basis, mid)
    localized = project["task"] in spatial.TASKS
    query = ("SELECT photo,answer FROM localized WHERE basis=?" if localized else
             "SELECT photo,answer FROM answers WHERE basis=?")
    kept = dict(db.execute(query, (key,))) if redraw is None else {}
    runtime, calls = None, {}
    for pid, photo in current.basis["photos"].items():
        check_stop(stop)
        if pid in excluded or (redraw is not None and pid not in redraw):
            continue
        data = None
        sha = spatial_key(photo) if localized else photo["sha256"]
        answer = kept.get(sha)
        cached = answer is not None if localized else answer in ("OK", "NG", "REVIEW")
        # Even two cached answers need proof that the current original is still the same.
        if prove or not cached:
            try:
                data = read_photo(project, current.state["photos"][pid])
            except (OSError, ApiV2Error):
                excluded[pid] = "unavailable"
                continue
        if not cached:
            if runtime is None:
                files = model_files.read(model_binding.folder(project, mid))
                if files.digest != binding["files"]:
                    raise changed()
                with model_files.using(files):
                    runtime = model_files.bind(inspection.open_runtime(project, mid), files)
                if runtime is None or getattr(runtime, "files", None) is None:
                    raise unknown()
                # A deferred session-open error belongs to the model, never to an individual photo.
                model_files.require_open(runtime)
                if localized:
                    mapping = spatial.vocabulary(project["task"], current.state, runtime.meta)
            if localized:
                try:
                    summary, drawing = spatial.measure(project, current.state, runtime,
                                                       current.state["photos"][pid], data, mapping)
                    answer = encoded(summary)
                    db.execute("INSERT OR REPLACE INTO localized VALUES(?,?,?,?)", (key, sha, answer, encoded(drawing)))
                    del drawing
                except spatial.NotCounted as exc:
                    excluded[pid] = str(exc)
                    continue
                except (OSError, ValueError, KeyError, RuntimeError):
                    excluded[pid] = "processing_failed"
                    continue
            else:
                answer = predict(request, project, current, mid, pid, runtime, data)
                if answer is None:
                    excluded[pid] = "processing_failed"
                    continue
                db.execute("INSERT OR REPLACE INTO answers VALUES(?,?,?)", (key, sha, answer))
            # Do not keep a rollback journal or an exclusive lock while the next photo is measured.
            db.commit()
        calls[pid] = json.loads(answer) if localized else dict(answer=answer)
    return calls


def summarize(photos, answers, localized=False):
    counts = {}
    defects = sum(p["defect"] for p in photos.values())
    for mid, calls in answers.items():
        missed = sum(photo["defect"] and calls[pid]["answer"] == "OK" for pid, photo in photos.items())
        counts[mid] = dict(missed=missed, review=sum(calls[pid]["answer"] == "REVIEW" for pid in photos),
                           rejected=sum(not p["defect"] and calls[pid]["answer"] == "NG" for pid, p in photos.items()),
                           bound=model_use.answer(dict(missed=missed, defects=defects))["bound"])
        if localized:
            counts[mid].update(missedPlaces=sum(len(calls[pid]["missed"]) for pid in photos),
                               wrongPlacePhotos=sum(calls[pid]["answer"] == "NG" and
                                   len(calls[pid]["missed"]) == calls[pid]["places"]
                                   for pid, p in photos.items() if p["defect"]))
    differences, places = [], 0
    for pid, photo in photos.items():
        row = {mid: calls[pid]["answer"] for mid, calls in answers.items()}
        extra, differs = {}, False
        if localized:
            totals = {calls[pid]["places"] for calls in answers.values()}
            if len(totals) != 1:
                raise unknown()
            places += totals.pop()
            missed = {mid: tuple(calls[pid]["missed"]) for mid, calls in answers.items()}
            differs = len(set(missed.values())) > 1
            extra["missedPlaces"] = {mid: len(ids) for mid, ids in missed.items()}
        if differs or len(set(row.values())) > 1:
            priority = (not differs, not (photo["defect"] and "OK" in row.values()))
            differences.append((priority, dict(photoId=pid, name=photo["name"], defect=photo["defect"], answers=row, **extra)))
    differences.sort(key=lambda item: item[0])
    return dict(counts=counts, differences=[row for _, row in differences], places=places if localized else None)


def restore_drawings(request, project, current, db, stop, answers, result):
    """A third model can make a previously equal answer into a difference."""
    photos = current.basis["photos"]
    for mid, calls in answers.items():
        key = basis_key(current.basis, mid)
        available = {r[0] for r in db.execute(
            "SELECT photo FROM localized WHERE basis=? AND drawing IS NOT NULL", (key,))}
        missing = {r["photoId"] for r in result["differences"] if spatial_key(photos[r["photoId"]]) not in available}
        if missing:
            fresh = score(request, project, current, mid, db, stop, {}, prove=True, redraw=missing)
            if any(fresh.get(pid) != calls[pid] for pid in missing):
                raise changed()


def trim_answers(db):
    """Keep the union of photo keys referenced by the current reports, sharing models across pairs."""
    db.execute("CREATE TEMP TABLE keep(basis,photo,draw,PRIMARY KEY(basis,photo)) WITHOUT ROWID")
    for body, in db.execute("SELECT body FROM reports"):
        report = json.loads(body)
        basis = report["basis"]
        localized = basis["task"] in spatial.TASKS
        differences = {d["photoId"] for d in report["result"]["differences"]}
        for mid in basis["models"]:
            key = basis_key(basis, mid)
            db.executemany("INSERT INTO keep VALUES(?,?,?) ON CONFLICT(basis,photo) DO UPDATE SET draw=max(draw,excluded.draw)",
                           ((key, spatial_key(photo) if localized else photo["sha256"], pid in differences)
                            for pid, photo in basis["photos"].items() if pid not in report["excluded"]))
    for table in ("answers", "localized"):
        db.execute(f"""DELETE FROM {table} WHERE NOT EXISTS
                       (SELECT 1 FROM keep WHERE keep.basis={table}.basis AND keep.photo={table}.photo)""")
    db.execute("""UPDATE localized SET drawing=NULL WHERE drawing IS NOT NULL AND EXISTS
                  (SELECT 1 FROM keep WHERE keep.basis=localized.basis AND keep.photo=localized.photo AND NOT keep.draw)""")
    db.execute("DROP TABLE keep")


_guard = Lock()
_running = {}


def evaluate(request, project, body, stop):
    current = plan(request, project, body.models, stop)
    photos = current.basis["photos"]
    if current.revision != body.revision or not photos:
        raise changed()
    with closing(sqlite3.connect(path_of(project))) as db:
        if not db.execute("PRAGMA auto_vacuum").fetchone()[0]:
            db.execute("PRAGMA auto_vacuum=FULL")
            if not db.execute("PRAGMA auto_vacuum").fetchone()[0]:
                db.execute("VACUUM")  # one-time upgrade of the older, verdict-only database
        db.execute("CREATE TABLE IF NOT EXISTS answers(basis,photo,answer,PRIMARY KEY(basis,photo))")
        db.execute("CREATE TABLE IF NOT EXISTS localized(basis,photo,answer,drawing,PRIMARY KEY(basis,photo))")
        db.execute("CREATE TABLE IF NOT EXISTS reports(pair PRIMARY KEY,body)")
        excluded = {pid: "unavailable" for pid, mark in current.stamps.items() if mark is None}
        answers = {mid: score(request, project, current, mid, db, stop, excluded, prove=i == 0)
                   for i, mid in enumerate(body.models)}
        if project["task"] in spatial.TASKS:
            measured = {pid: p for pid, p in photos.items() if pid not in excluded}
            restore_drawings(request, project, current, db, stop, answers, summarize(measured, answers, True))
        final = plan(request, project, body.models, stop)
        if final.revision != current.revision:
            raise changed()
        # An unproven replacement, even another copy, contributes to neither column.
        for pid, mark in final.stamps.items():
            if mark is None or mark != current.stamps.get(pid):
                excluded[pid] = "unavailable"
        excluded = {pid: reason for pid, reason in excluded.items() if pid in final.stamps}
        remaining = {pid: p for pid, p in final.basis["photos"].items() if pid not in excluded}
        defects = sum(p["defect"] for p in remaining.values())
        report = dict(basis=final.basis, stamps=final.stamps, excluded=excluded, revision=final.revision,
                      defects=defects, good=len(remaining)-defects,
                      calls={mid: {pid: calls[pid]["answer"] for pid in remaining} for mid, calls in answers.items()},
                      result=summarize(remaining, answers, project["task"] in spatial.TASKS))
        with _guard, db:
            check_stop(stop)
            db.execute("INSERT OR REPLACE INTO reports VALUES(?,?)",
                       (pair(body.models), encoded(report)))
            trim_answers(db)
    # A receipt can outlive the comparison. Only the preview may return numbers, after checking the basis.
    return dict(revision=current.revision)


@router.post("", response_model=UnseenReceipt, responses=routes.output.json_response(evaluation_jobs.EvaluationPending, 202),
             openapi_extra=policy("compute", UnseenRequest))
def compare_unseen(project_id: str, request: Request, body: UnseenRequest):
    project = routes._project(request)
    return evaluation_jobs.comparison(request, project, "unseen", body.model_dump(mode="json"),
        lambda receipt: _begin_comparison(request, project, body, receipt),
        now=lambda: body.revision, models=body.models)   # after new inspections the same press is another question


def _begin_comparison(request, project, body, receipt):
    key = project["project_dir"]
    with _guard:
        if key in _running:
            raise ApiV2Error(409, "unseen_busy", "이 프로젝트에서 사진을 비교하고 있습니다. 끝난 뒤 다시 시도하십시오.")
        stop = Event()
        _running[key] = (body, stop)

    def ended():
        with _guard:
            _running.pop(key, None)

    return evaluation_jobs.run(project, "comparison", evaluate, request, project, body, stop, wait=0, ended=ended, receipt=receipt)


@router.post("/stop", openapi_extra=policy("compute", UnseenRequest))
def stop_unseen(project_id: str, request: Request, body: UnseenRequest) -> UnseenReceipt:
    project = routes._project(request)
    with _guard:
        running = _running.get(project["project_dir"])
        if body.runId and (not running or running[0] != body):
            raise ApiV2Error(409, "unseen_run_changed", "비교 작업이 바뀌었습니다. 진행 중인 작업을 다시 확인하십시오.",
                             details=dict(runId=running[0].runId if running else None))
        if running and running[0] == body:
            running[1].set()
    return UnseenReceipt(revision=body.revision)
