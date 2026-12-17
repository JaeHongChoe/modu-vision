"""Daily decision-ledger monitoring. All daily buckets use UTC."""
from collections import Counter
from datetime import date, datetime, timedelta, timezone
import io
import json
from statistics import fmean, median
from typing import Literal

from PIL import Image, ImageStat, ImageFilter
from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from backend.assistant.catalogue import policy
from . import alert_mail, decision_records, routes, store
from .errors import ApiV2Error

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
            return dict(brightness=ImageStat.Stat(gray).mean[0],
                        sharpness=ImageStat.Stat(edges).var[0], pixels=pixels)
    except (OSError, ValueError, Image.DecompressionBombError, SyntaxError):
        return None


def training_baseline(project, photos):
    from .model_manifests import object_path
    rows = [image_stats(object_path(project, p["sha256"])) for p in photos if p.get("split") == "train"]
    if not rows or not all(rows):
        return None
    return {key: fmean(r[key] for r in rows) for key in FEATURES}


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
                and r.get("modelVerdict") in ("OK", "NG", "REVIEW")]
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
        job = db.execute("select body from jobs where id=?", (state.get("activeModelId"),)).fetchone()
        state["jobs"] = {state["activeModelId"]: json.loads(job[0])} if job else {}
        return state


def day_rows(db, day, model, directory, modes):
    rows = [json.loads(r[0]) for r in db.execute(
        "select body from mes.decisions where at>=? and at<? and json_extract(body,'$.modelId')=? "
        "and coalesce(json_extract(body,'$.trial'),0)=0 order by at,id",
        (day.isoformat(), (day+timedelta(days=1)).isoformat(), model))]
    for row in rows:
        decision_records.restore_sorting(row, directory, modes)
    return rows


@router.get("", openapi_extra=policy("read"))
def drift_report(project_id: str, request: Request, days: int = Query(7, ge=1, le=90)) -> DriftReport:
    project = routes._project(request)
    state = model_state(project)
    model = routes.active_model(project,state)
    limits = Thresholds(**state.get("driftThresholds", {}))
    baseline = state["jobs"].get(model, {}).get("driftBaseline")
    today = datetime.now(timezone.utc).date()
    directory = store.v2_dir(project)
    with decision_records.connection(directory) as db:
        buckets = []
        modes = {}
        for offset in reversed(range(days)):
            day = today-timedelta(days=offset)
            rows = day_rows(db, day, model, directory, modes)
            buckets.append(dict(day=day.isoformat(), **summarize(rows, baseline, limits)))
    return dict(activeModelId=model, thresholds=limits.model_dump(), days=buckets)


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
    with decision_records.connection(directory) as db:
        dirty = db.execute("select day,model from mes.drift_dirty limit 1").fetchone()
        if not dirty:
            return
        manifest = json.loads((directory.parent / "project.json").read_text(encoding="utf-8"))
        project = dict(id=manifest["id"], task=manifest["task"], project_dir=str(directory.parent))
        state = model_state(project)
        db.execute("begin immediate")
        day, model = dirty
        db.execute("delete from mes.drift_dirty where day=? and model=?", dirty)
        if model != routes.active_model(project,state):
            return
        limits = Thresholds(**state.get("driftThresholds", {}))
        baseline = state["jobs"][model].get("driftBaseline")
        summary = summarize(day_rows(db, date.fromisoformat(day), model, directory, {}), baseline, limits)
        for alert in summary["alerts"]:
            if db.execute("insert or ignore into mes.drift_sent values(?,?,?)", (*dirty,alert["metric"])).rowcount:
                body = dict(type="drift_alert", project=project["id"], day=day, modelId=model, **alert)
                db.execute("insert into mes.outbox(body) select ? where exists(select 1 from mes.hook)", (json.dumps(body),))
                alert_mail.enqueue(db, body)
