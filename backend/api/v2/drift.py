"""Daily decision-ledger monitoring. Use the same server calendar for screens and notifications."""
from collections import Counter
from datetime import date, datetime, timedelta
import io
import json
import logging
from statistics import fmean, median
from typing import Literal

from PIL import Image, ImageStat, ImageFilter
from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from backend.assistant.catalogue import policy
from . import alert_mail, decision_records, routes, store, stored_values, verdicts
from .errors import ApiV2Error
from .operation_time import midnight_utc, server_zone, zone_name

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/projects/{project_id}/drift")
FEATURES = ("brightness", "sharpness", "pixels")


class Thresholds(BaseModel):
    reviewRate: float = Field(.20, ge=0, le=1, strict=True)
    passToFailRate: float = Field(.02, ge=0, le=1, strict=True)
    inputRelativeChange: float = Field(.25, ge=0, allow_inf_nan=False, strict=True)
    revision: int = Field(0, ge=0, strict=True)

    def applying(self, change: "Thresholds") -> "Thresholds":
        """Preview and save the same partial update, including the no-op revision."""
        updates = change.model_dump(exclude_unset=True, exclude={"revision"})
        updated = self.model_copy(update=updates)
        if updated != self:
            updated.revision += 1
        return updated


class DriftEvidence(BaseModel):
    decisionId: str
    photoHash: str | None
    imageUrl: str | None


class DriftAlert(BaseModel):
    metric: str
    value: float
    threshold: float
    evidence: list[DriftEvidence]


class InputComparison(BaseModel):
    mean: float | None
    trainingMean: float | None
    relativeChange: float | None


class ScoreSummary(BaseModel):
    count: int
    min: float
    median: float
    max: float


class DriftDay(BaseModel):
    day: date
    status: Literal["alert", "unknown", "within_thresholds"]
    volume: int
    verdictMix: dict[str, int]
    sortingCount: int = 0
    sortedByPerson: int = 0
    reviewRate: float | None
    reviewed: int
    overrideRate: float | None
    passToFailRate: float | None
    passReviewed: int = 0
    passToFail: int
    failToPass: int
    scores: ScoreSummary | None
    inputs: dict[str, InputComparison]
    alerts: list[DriftAlert]


class DriftReport(BaseModel):
    timeZone: str
    activeModelId: str | None
    thresholds: Thresholds
    days: list[DriftDay]


def image_stats(source):
    try:
        with Image.open(source) as image:
            pixels = image.width * image.height
            image.thumbnail((128, 128))
            gray = image.convert("L")
            edges = gray.filter(ImageFilter.FIND_EDGES)
            if min(gray.size) < 3:
                return None
            edges = edges.crop((1, 1, gray.width-1, gray.height-1))
            stat = ImageStat.Stat(gray)
            return dict(brightness=stat.mean[0], contrast=stat.stddev[0],
                        sharpness=ImageStat.Stat(edges).var[0], pixels=pixels)
    except (OSError, ValueError, Image.DecompressionBombError, SyntaxError):
        return None


def training_baseline(project, photos):
    from .model_manifests import object_path
    rows = [image_stats(object_path(project, p["sha256"])) for p in photos if p.get("split") == "train"]
    if not rows or not all(rows):
        return None
    from .drift_reference import FEATURES as WATCHED, summary
    # The drift watch's reference: the distribution of the same measurements, no photo identifiers.
    distribution = {key: summary([r[key] for r in rows]) for key in WATCHED}
    return {**{key: fmean(r[key] for r in rows) for key in FEATURES}, "distribution": distribution}


def measurement(data):
    return image_stats(io.BytesIO(data)) if data else None


def evidence(row):
    did = row["decisionId"]
    url = None
    if row["source"] in ("run", "watch"):
        run, pid = did.rsplit("-", 1)
        url = f"/api/v2/projects/{row['project']}/inspections/{run}/photos/{pid}/image"
    return dict(decisionId=did, photoHash=row.get("photoHash"), imageUrl=url)


def summarize(rows, baseline, limits):
    mix = Counter(r["verdict"] for r in rows)
    # A class called OK or NG is not a pass or reject. Evidence holds and
    # rejected unreadable photos are not confirmed categories either.
    sorting = [r for r in rows if r.get("sorting")]
    sorted_by_person = sum(bool(r.get("humanVerdict")) and r["verdict"].startswith("분류 · ") for r in sorting)
    reviewed = [r for r in rows if not r.get("sorting") and r.get("humanVerdict") in ("OK", "NG")
                and not verdicts.passed_unproven(r) and r.get("modelVerdict") in ("OK", "NG", "REVIEW")]
    passes = [r for r in reviewed if r["modelVerdict"] == "OK"]
    pass_fail = [r for r in passes if r["humanVerdict"] == "NG"]
    fail_pass = [r for r in reviewed if r["modelVerdict"] == "NG" and r["humanVerdict"] == "OK"]
    reviews = [r for r in rows if r.get("modelVerdict") == "REVIEW"]
    # A confident category prediction has a name and an explicit null verdict.
    # Missing predictions and missing fields must still make the rate unknown.
    model_known = all(r.get("modelVerdict") in ("OK", "NG", "REVIEW")
                      or (r.get("sorting") and "modelVerdict" in r and r["modelVerdict"] is None
                          and r.get("prediction") and r["verdict"].startswith("분류 · ")) for r in rows)
    review_rate = len(reviews)/len(rows) if rows and model_known else None
    pass_fail_rate = len(pass_fail)/len(passes) if passes else None
    scores = [r["score"] for r in rows if isinstance(r.get("score"), (int,float))]
    alerts = []
    def check(metric, value, threshold, witnesses):
        if value is not None and value > threshold:
            alerts.append(dict(metric=metric, value=value, threshold=threshold, evidence=[evidence(r) for r in witnesses]))
    check("reviewRate", review_rate, limits.reviewRate, reviews)
    check("passToFailRate", pass_fail_rate, limits.passToFailRate, pass_fail)
    inputs = {}
    for key in FEATURES:
        values = [(r.get("inputStats") or {}).get(key) for r in rows]
        avg = fmean(values) if values and None not in values else None
        ref = (baseline or {}).get(key)
        relative = abs(avg-ref)/max(abs(ref), 1) if ref is not None and avg is not None else None
        inputs[key] = dict(mean=avg, trainingMean=ref, relativeChange=relative)
        check(key, relative, limits.inputRelativeChange, rows)
    status = ("alert" if alerts else "unknown" if review_rate is None or pass_fail_rate is None
              or len(scores) != len(rows) or any(v["relativeChange"] is None for v in inputs.values()) else "within_thresholds")
    return dict(status=status, volume=len(rows), verdictMix=dict(mix), reviewRate=review_rate, reviewed=len(reviewed),
                sortingCount=len(sorting), sortedByPerson=sorted_by_person,
                overrideRate=sum(r["humanVerdict"] != r["modelVerdict"] for r in reviewed)/len(reviewed) if reviewed else None,
                passToFailRate=pass_fail_rate, passReviewed=len(passes), passToFail=len(pass_fail), failToPass=len(fail_pass),
                scores=dict(count=len(scores), min=min(scores), median=median(scores), max=max(scores)) if scores else None,
                inputs=inputs, alerts=alerts)


def model_state(project):
    from . import photo_pages
    with photo_pages.connection(project) as db:
        db.execute("begin")
        state, _ = photo_pages.metadata(db)
        return _with_active_job(db, state)


def _with_active_job(db, state):
    job = db.execute("select body from jobs where id=?", (state.get("activeModelId"),)).fetchone()
    return dict(state, jobs={state["activeModelId"]: json.loads(job[0])} if job else {})


def day_rows(db, day, model, directory, modes, zone, checks=None, held=None):
    """The day's records as they are shown (``decision_records.show_verdict``). ``checks``: catalogue state. A
    pass that waits for its second person counts as a review, and as reviewed by nobody yet. ``held``: the passes that are a
    re-check now because of something outside their inspection (``held_now.read``); what the model said of them stays."""
    checks = held.settings(checks or {}) if held else checks
    lower = decision_records._ledger_bound(midnight_utc(day, zone))
    upper = decision_records._ledger_bound(midnight_utc(day + timedelta(days=1), zone))
    rows = [stored_values.record(json.loads(r[0])) for r in db.execute(
        f"select body from mes.decisions where at>=? and at<? and (json_extract(body,'$.modelId')=? or {stored_values.NO_MODEL}) "
        "and coalesce(json_extract(body,'$.trial'),0)=0 and json_extract(body,'$.verdict') is not '건너뜀' order by at,id",
        (lower, upper, model))]
    for row in rows:
        if not stored_values.named(row) or stored_values.marks(row):
            # A photo of uncertain origin cannot prove a normal day for any model.
            row.update(modelVerdict=None, score=None, humanVerdict=None)
            if row.get("verdict") in ("OK", "합격"):
                row.update(verdict="재검", reasons=[stored_values.UNREADABLE])
        decision_records.restore_sorting(row, directory, modes)
        if decision_records.pass_held(row, checks or {}) is not None or verdicts.capture_unproven(row):
            decision_records.show_verdict(row, checks or {})
            row["humanVerdict"] = row.get("humanVerdict") if row["verdict"] == "불합격" else None
        elif held and row.get("verdict") in ("합격", "OK") and (reason := held.record(row)):
            row.update(verdict="재검", reasons=[reason])
    return rows


def _dated(rows):
    """An incomplete historical record cannot be assigned to an inspection day."""
    timed = [row for row in rows if isinstance(row.get("time"), str) and row["time"].strip()]
    if len(timed) != len(rows):
        logger.warning("Drift excluded %d decision records without a time", len(rows) - len(timed))
    return timed


@router.get("", openapi_extra=policy("read"))
def drift_report(project_id: str, request: Request, days: int = Query(7, ge=1, le=90)) -> DriftReport:
    project = routes._project(request)
    state = model_state(project)
    model = routes.active_model(project,state)
    limits = Thresholds(**state.get("driftThresholds", {}))
    baseline = state["jobs"].get(model, {}).get("driftBaseline")
    zone = server_zone()
    today = datetime.now(zone).date()
    directory = store.v2_dir(project)
    from . import held_now
    held = held_now.read(project, state)
    with decision_records.reading(directory) as db:
        buckets = []
        modes = {}
        for offset in reversed(range(days)):
            day = today-timedelta(days=offset)
            rows = _dated(day_rows(db, day, model, directory, modes, zone, state, held))
            buckets.append(dict(day=day.isoformat(), **summarize(rows, baseline, limits)))
    return dict(timeZone=zone_name(zone), activeModelId=model, thresholds=limits.model_dump(), days=buckets)


@router.put("/thresholds", openapi_extra=policy("write", Thresholds))
def drift_thresholds(project_id: str, request: Request, body: Thresholds) -> Thresholds:
    from . import access, photo_pages

    project = routes._project(request)
    with store.project_lock(project), photo_pages.connection(project) as db:
        db.execute("begin immediate")
        state, _ = photo_pages.metadata(db)
        current = Thresholds(**state.get("driftThresholds", {}))
        if "revision" not in body.model_fields_set and (
            "driftThresholds" in state or getattr(request.state, "team_actor", None)
        ):
            raise ApiV2Error(409, "revision_required", "최신 허용 범위를 확인한 뒤 다시 저장하십시오.")
        if body.revision != current.revision:
            raise ApiV2Error(409, "revision_conflict", "다른 곳에서 허용 범위를 바꿨습니다. 최신 값을 확인하십시오.")
        # The assistant also approved the project snapshot. Recheck it on the
        # same connection as the write without rewriting any photos or jobs.
        check = store.check_before_update.get()
        if check is not None:
            check(project, dict(state, photos=photo_pages.records(db, "photos"), jobs=photo_pages.records(db, "jobs")))
        updated = current.applying(body)
        if updated == current:
            return current
        state["driftThresholds"] = updated.model_dump()
        access.audit(state, request, "drift_thresholds", previous=current.model_dump(), current=updated.model_dump())
        db.execute("update meta set body=? where id=1", (json.dumps(state),))
        return updated


def queue_alerts(directory):
    from . import unstarted

    with unstarted.logged(directory, "Drift watch unavailable"):   # the daily alerts below must still go out
        from .drift_watch import tick
        tick(directory)
    if not (directory / decision_records.FILE).is_file():
        return   # nothing was decided yet, so no day waits here
    with decision_records.connection(directory) as db:
        dirty = db.execute("select day,model from mes.drift_dirty limit 1").fetchone()
        if not dirty:
            return
        manifest = json.loads((directory.parent / "project.json").read_text(encoding="utf-8"))
        project = dict(id=manifest["id"], task=manifest["task"], project_dir=str(directory.parent))
        state = model_state(project)
        from . import held_now
        held = held_now.read(project, state)
        db.execute("begin immediate")
        day, model = dirty
        db.execute("delete from mes.drift_dirty where day=? and model=?", dirty)
        if model != routes.active_model(project,state):
            return
        limits = Thresholds(**state.get("driftThresholds", {}))
        baseline = state["jobs"][model].get("driftBaseline")
        # Dirty keys identify UTC ledger partitions, including work queued before an upgrade.
        # A partition can touch two server dates. Deduplicate and report by the actual server day.
        zone = server_zone()
        first = datetime.fromisoformat(day + "T00:00:00+00:00")
        last = first + timedelta(days=1) - timedelta(microseconds=1)
        modes = {}
        for local in sorted({first.astimezone(zone).date(), last.astimezone(zone).date()}):
            rows = _dated(day_rows(db, local, model, directory, modes, zone, state, held))
            if not any(row["time"].startswith(day) for row in rows):
                continue
            summary = summarize(rows, baseline, limits)
            for alert in summary["alerts"]:
                key = local.isoformat(), model, alert["metric"]
                if db.execute("insert or ignore into mes.drift_sent values(?,?,?)", key).rowcount:
                    body = dict(type="drift_alert", project=project["id"], day=key[0], timeZone=zone_name(zone),
                                modelId=model, **alert)
                    db.execute("insert into mes.outbox(body) select ? where exists(select 1 from mes.hook)",
                               (json.dumps(body),))
                    alert_mail.enqueue(db, body)


# ---------------------------------------------------------------- drift watch (drift_watch.py)

WatchKey = Literal["score", "brightness", "contrast", "sharpness", "pixels", "reviewRate", "rejectRate"]


class WatchMeasure(BaseModel):
    key: WatchKey
    level: int | None
    reason: Literal["reference_small", "window_small"] | None = None
    m: int
    n: int | None = None
    value: float | None = None
    p: float | None = None
    statistic: float | None = None
    recent: float | None = None
    reference: float | None = None
    direction: Literal["up", "down"] | None = None
    outside: int | None = None
    below: int | None = None
    above: int | None = None
    expected: float | None = None
    count: int | None = None


class WatchChart(BaseModel):
    key: WatchKey
    edges: list[float]
    reference: list[float]
    recent: list[float]


class WatchHold(BaseModel):
    holdId: str
    placedAt: str
    level: int
    measures: list[WatchKey]
    photos: int | None = None


class WatchEvent(BaseModel):
    event: Literal["placed", "released", "designation_cleared"]
    at: str
    actor: str | None = None
    note: str | None = None
    level: int | None = None


class WatchReference(BaseModel):
    builtAt: str
    evaluationPhotos: int
    scorePhotos: int
    orientationNote: str | None = None
    inputPhotos: int
    inputSource: Literal["training", "evaluation"] | None


class WatchSettings(BaseModel):
    holdAt: Literal["severe", "caution", "off"]
    revision: int = Field(0, ge=0, strict=True)


class DriftWatch(BaseModel):
    state: Literal["normal", "caution", "held", "collecting", "no_reference", "no_model", "incomplete"]
    issues: list[Literal["calculation", "notice", "missing", "unscored"]] = []
    unscored: int = 0
    modelId: str | None
    level: int | None
    photos: int
    required: int
    window: int
    windowFrom: str | None
    windowTo: str | None
    since: str | None
    changedAt: str | None
    hold: WatchHold | None
    recovered: bool
    measures: list[WatchMeasure]
    chart: WatchChart | None
    settings: WatchSettings
    canManage: bool
    reference: WatchReference | None
    history: list[WatchEvent]


class HoldRelease(BaseModel):
    holdId: str = Field(min_length=1)
    note: str = Field(min_length=1, max_length=500)


def _can_manage(state, request):
    from . import access
    return access.role(state, getattr(request.state, "team_actor", None)) in ("admin", "manager")


def _require_manager(state, request):
    if not _can_manage(state, request):
        raise ApiV2Error(403, "forbidden", "변화 감지의 자동 합격 보류는 관리 담당자만 바꾸거나 해제할 수 있습니다.")


def _watch(project, request, state):
    from . import drift_watch as watch
    try:
        model, reference, result, rows = watch.evaluate(project, state)
        issues = watch.issues(result)
        if state.get(watch.ERROR):
            issues.append("calculation")
    except Exception:
        logger.exception("Drift assessment unavailable")
        model, reference, result, rows = routes.active_model(project, state), None, None, []
        issues = ["calculation"]
    notes = (reference or {}).get("notes", [])
    orientation_note = ("사진 방향을 확인하는 동안 점수와 판정 비율의 비교를 보류합니다." if "orientation_check" in notes else
                        "평가 사진 방향을 확인할 수 없어 점수와 판정 비율을 비교하지 않았습니다." if "orientation_unproven" in notes else None)
    if state.get(watch.PENDING):
        issues.append("notice")
    stored = state.get(watch.WATCH) or {}
    hold = state.get(watch.HOLD) if watch.held(state, model) else None
    photos = result["photos"] if result else 0
    level = result["level"] if result else None
    if not model:
        status = "no_model"
    elif hold:
        status = "held"
    elif "calculation" in issues or orientation_note:
        status = "incomplete"
    elif reference is None:
        status = "no_reference"
    elif photos >= watch.MIN_WINDOW and level is None:
        status = ("no_reference" if all(m.get("reason") == "reference_small" for m in result["measures"])
                  else "incomplete")
    elif photos < watch.MIN_WINDOW:
        status = "collecting"
    else:
        status = "caution" if level else "incomplete" if issues else "normal"
    measures = (result or {}).get("measures", [])
    charted = sorted((m for m in measures if m.get("chart")), key=lambda m: (-(m["level"] or 0), m["key"] != "score"))
    chart = dict(key=charted[0]["key"], **charted[0]["chart"]) if charted else None
    times = [r.get("time") for r in rows if isinstance(r.get("time"), str)]
    inputs = (reference or {}).get("inputs") or {}
    events = [e for e in watch.history(state) if e.get("modelId") == model][-5:]
    return dict(
        state=status, modelId=model, level=level if photos >= watch.MIN_WINDOW else None, photos=photos,
        issues=issues, unscored=(result or {}).get("unscored", 0),
        required=watch.MIN_WINDOW, window=watch.WINDOW, windowFrom=min(times) if times else None,
        windowTo=max(times) if times else None, since=watch.since(state, model) if model else None,
        changedAt=stored.get("changedAt") if stored.get("modelId") == model else None,
        hold=dict(hold, holdId=watch.hold_id(hold)) if hold else None, recovered=bool(
            hold and not issues and level == 0 and photos >= watch.MIN_WINDOW and hold.get("measures")
            and set(hold["measures"]) <= {m["key"] for m in measures if m["level"] == 0}),
        measures=[{k: v for k, v in m.items() if k != "chart"} for m in measures], chart=chart,
        settings=watch.settings(state), canManage=_can_manage(state, request),
        reference=dict(builtAt=reference["builtAt"], orientationNote=orientation_note, evaluationPhotos=reference.get("evaluationPhotos", 0),
                       scorePhotos=(reference.get("score") or {}).get("m", 0),
                       inputPhotos=max((v.get("m", 0) for v in inputs.values() if isinstance(v, dict)), default=0),
                       inputSource=reference.get("inputSource")) if reference else None,
        history=[{k: e.get(k) for k in ("event", "at", "actor", "note", "level")} for e in events])


@router.get("/watch", openapi_extra=policy("read"))
def drift_watch_status(project_id: str, request: Request) -> DriftWatch:
    project = routes._project(request)
    return _watch(project, request, model_state(project))


def _write(project, request, change):
    """Apply ``change(state, db)`` to the project's meta record under its lock; photos and jobs are not rewritten."""
    from . import photo_pages
    with store.project_lock(project), photo_pages.connection(project) as db:
        db.execute("begin immediate")
        state, _ = photo_pages.metadata(db)
        _require_manager(state, request)
        out = change(state, db)
        db.execute("update meta set body=? where id=1", (json.dumps(state),))
        return out


@router.put("/watch/settings", openapi_extra=policy("direct", WatchSettings))
def drift_watch_settings(project_id: str, request: Request, body: WatchSettings) -> WatchSettings:
    from . import drift_watch as watch
    project = routes._project(request)

    def change(state, db):
        if body.revision != watch.settings(state)["revision"]:
            raise ApiV2Error(409, "revision_conflict", "다른 곳에서 보류 시점을 바꿨습니다. 최신 값을 확인하십시오.")
        return watch.change_settings(state, request, body.holdAt)
    return _write(project, request, change)


@router.post("/watch/release", openapi_extra=policy("direct", HoldRelease))
def release_drift_hold(project_id: str, request: Request, body: HoldRelease) -> DriftWatch:
    from . import drift_watch as watch
    from backend.team_upgrade_precheck import readable_review
    project = routes._project(request)
    note = body.note.strip()
    if not readable_review(note):
        raise ApiV2Error(422, "reason_required", "확인한 내용을 읽을 수 있는 문자로 적으십시오.")

    def change(state, db):
        if not watch.held(state, routes.active_model(project, _with_active_job(db, state))) or not watch.release(
                state, request, note, body.holdId):
            raise ApiV2Error(409, "not_held", "보류 상태가 바뀌었습니다. 화면을 새로 고치고 현재 보류 사유를 확인하십시오.")
    _write(project, request, change)
    return _watch(project, request, model_state(project))


@router.post("/watch/reference", openapi_extra=policy("direct"))
def build_drift_reference(project_id: str, request: Request) -> DriftWatch:
    from . import drift_reference, drift_watch as watch
    project = routes._project(request)
    state = model_state(project)
    _require_manager(state, request)
    model = routes.active_model(project, state)
    if not model:
        raise ApiV2Error(409, "no_operating_model", "운영 모델을 먼저 지정하십시오.")
    reference = drift_reference.build(request, project, model)
    if reference is None:
        raise ApiV2Error(409, "reference_unavailable",
                         "운영 모델의 평가 결과를 읽지 못해 비교 기준을 만들 수 없습니다. 결과 확인 화면에서 평가를 확인하십시오.")

    def change(fresh, db):
        if fresh.get("activeModelId") != model:
            raise ApiV2Error(409, "designation_changed", "확인하는 동안 운영 모델이 바뀌었습니다. 화면을 새로 고치십시오.")
        fresh[watch.REFERENCE] = reference
        fresh.pop(watch.WATCH, None)
    _write(project, request, change)
    drift_reference.resume_if_waiting(request, project, reference)
    return _watch(project, request, model_state(project))
