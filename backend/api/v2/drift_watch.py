"""Drift watch: are the photos the operating model sees now still like the photos it was evaluated on?

Over the latest ``WINDOW`` operating photos of the operating model (folder, live and line inspection, from the
decision ledger) each measure is compared with the reference stored at designation (drift_reference):

- score: PSI over the reference deciles (size of the change) and the two-sample KS test (is it more than chance);
- brightness, contrast, sharpness, photo size: the share of recent photos outside the reference's central 98%
  range, with its exact tail under no change (beta-binomial);
- review and reject rates of the model's own calls: an upper control limit against the good evaluation photos.

No statement is made before ``MIN_WINDOW`` photos (and ``MIN_REFERENCE`` reference photos per measure). Levels:
0 normal, 1 caution, 2 severe. Only the score and the three image measures reach level 2; photo size and the two
rates can only raise a caution (a different resolution or more real defects is not by itself a reason to stop
automatic pass).

Safe direction only. A level reached at or above the configured ``holdAt`` places ``driftHold`` for the operating
model. The automatic-pass gate reads it (field_evidence.current_controls and field_evidence.permission) as one more
hold reason that can only fill an empty reason; it never clears or loosens anything. A hold is lifted only by a
manager's acknowledgement with a note (audited) or by a new operating-model designation, never by the measure
recovering. After an acknowledgement the watch restarts from photos received after it.
"""
import copy
import json
import logging
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Literal

from . import drift_measures as dm
from .drift_reference import FEATURES, ledger_call, ledger_score

logger = logging.getLogger(__name__)

WINDOW = 200
MIN_WINDOW = 100
MIN_REFERENCE = 30
ALPHA = 1e-4           # significance for a caution
ALPHA_SEVERE = 1e-5    # and for a severe level (the reference is one fixed draw compared again at every look)
PSI_CAUTION, PSI_SEVERE = .10, .25
SHARE_CAUTION, SHARE_SEVERE = .10, .30
# A rate must also exceed the reference by a practical margin. The reject rate includes real defects, whose share in
# production is unknown (the reference counts good evaluation photos only), so it needs the wider one.
RATE_MARGIN = dict(reviewRate=.05, rejectRate=.10)
CAUTION_ONLY = ("pixels", "reviewRate", "rejectRate")
HOLD_AT = ("severe", "caution", "off")
HoldAt = Literal["severe", "caution", "off"]
HISTORY_LIMIT = 200

REFERENCE, WATCH, HOLD, SETTINGS, HISTORY = (
    "driftReference", "driftWatch", "driftHold", "driftWatchSettings", "driftHoldHistory")
# The reason a held model's pass criterion shows (designation.pass_criterion), on screens and on each held photo.
CRITERION_REASON = "변화 감지로 자동 합격을 보류했습니다. 관리 담당자가 원인을 확인하고 해제할 때까지 합격 후보는 사람이 확인합니다."


def now_iso():
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------- measures (pure)

def _level(p, value, caution, severe, key):
    if p is None or value is None or p >= ALPHA or value < caution:
        return 0
    return 1 if key in CAUTION_ONLY or value < severe or p >= ALPHA_SEVERE else 2


def _shares(values):
    total = sum(values)
    return [v / total for v in values] if total else [0. for _ in values]


def score_measure(reference, rows, task):
    ref = (reference or {}).get("score")
    out = dict(key="score", level=None, m=(ref or {}).get("m", 0))
    if not ref or ref["m"] < MIN_REFERENCE or not ref.get("sample"):
        return dict(out, reason="reference_small")
    values = dm.clean(ledger_score(task, r) for r in rows)
    out["n"] = len(values)
    if len(values) < MIN_WINDOW:
        return dict(out, reason="window_small")
    current = dm.counts(values, ref["edges"])
    psi = dm.psi(ref["counts"], current)
    d, p = dm.ks_2samp(ref["sample"], values, ref["m"])
    median = dm.quantile(values, .5)
    return dict(out, level=_level(p, psi, PSI_CAUTION, PSI_SEVERE, "score"), value=psi, statistic=d, p=p,
                recent=median, reference=ref["median"], direction="up" if median > ref["median"] else "down",
                chart=dict(edges=ref["edges"], reference=_shares(ref["counts"]), recent=_shares(current)))


def input_measure(reference, rows, key):
    ref = ((reference or {}).get("inputs") or {}).get(key)
    out = dict(key=key, level=None, m=(ref or {}).get("m", 0))
    if not ref or ref["m"] < MIN_REFERENCE or not ref.get("range"):
        return dict(out, reason="reference_small")
    values = dm.clean((r.get("inputStats") or {}).get(key) for r in rows)
    out["n"] = len(values)
    if len(values) < MIN_WINDOW:
        return dict(out, reason="window_small")
    test = dm.range_test(ref["range"], values)
    median = dm.quantile(values, .5)
    current = dm.counts(values, ref["edges"])
    return dict(out, level=_level(test["p"], test["share"], SHARE_CAUTION, SHARE_SEVERE, key), value=test["share"],
                p=test["p"], outside=test["outside"], below=test["below"], above=test["above"],
                expected=test["expected"], recent=median, reference=ref["median"],
                direction="up" if test["above"] > test["below"] else "down",
                chart=dict(edges=ref["edges"], reference=_shares(ref["counts"]), recent=_shares(current)))


def rate_measures(reference, rows):
    calls = (reference or {}).get("calls")
    recent = [c for c in (ledger_call(r) for r in rows) if c is not None]
    out = []
    for key, kind in (("reviewRate", "review"), ("rejectRate", "reject")):
        base = dict(key=key, level=None, m=(calls or {}).get("m", 0), n=len(recent))
        if not calls or calls["m"] < MIN_REFERENCE:
            out.append(dict(base, reason="reference_small"))
            continue
        if len(recent) < MIN_WINDOW:
            out.append(dict(base, reason="window_small"))
            continue
        test = dm.rate_test(calls[kind], calls["m"], recent.count(kind), len(recent))
        excess = test["rate"] - test["reference"]
        level = 1 if test["p"] < ALPHA and excess >= RATE_MARGIN[key] else 0
        out.append(dict(base, level=level, value=test["rate"], reference=test["reference"], p=test["p"],
                        count=test["count"], direction="up" if excess > 0 else "down"))
    return out


def assess(reference, rows, task):
    """Level and per-measure evidence for one window of ledger rows (newest first or any order)."""
    measures = [score_measure(reference, rows, task), *(input_measure(reference, rows, k) for k in FEATURES),
                *rate_measures(reference, rows)]
    levels = [m["level"] for m in measures if m["level"] is not None]
    return dict(photos=len(rows), level=max(levels) if levels else None, measures=measures)


# ---------------------------------------------------------------- stored state

def settings(state):
    saved = state.get(SETTINGS) or {}
    hold_at = saved.get("holdAt") if saved.get("holdAt") in HOLD_AT else "severe"
    return dict(holdAt=hold_at, revision=saved.get("revision", 0) if type(saved.get("revision")) is int else 0)


def hold_level(state):
    return {"severe": 2, "caution": 1, "off": None}[settings(state)["holdAt"]]


def held(state, model_id):
    """Whether automatic pass of ``model_id`` is held by the drift watch (read by the automatic-pass gate)."""
    hold = state.get(HOLD)
    return bool(model_id and isinstance(hold, dict) and hold.get("modelId") == model_id)


def overlaps(state, model_id, received_at):
    """Latch a hold through publication, including an intervening release."""
    if held(state, model_id):
        return True
    if received_at is None:
        return False
    return any(e.get("modelId") == model_id and e.get("event") in ("released", "designation_cleared")
               and datetime.fromisoformat(e["at"]).timestamp() >= received_at for e in history(state))


def hold_id(hold):
    # Existing installations may have an outstanding hold from before identifiers were assigned.
    return hold.get("holdId") or f"{hold['modelId']}/{hold['placedAt']}"


def history(state):
    return [e for e in state.get(HISTORY) or [] if isinstance(e, dict)]


def _record(state, **event):
    state[HISTORY] = [*history(state), dict(at=now_iso(), **event)][-HISTORY_LIMIT:]


def since(state, model_id):
    """The window starts at the model's designation, or after the last acknowledged hold for it."""
    from .designation import history as designations
    start = None
    for entry in designations(state):
        if entry.get("modelId") == model_id:
            start = entry.get("at")
    for event in history(state):
        if event.get("modelId") == model_id and event.get("event") == "released":
            if start is None or (event.get("at") or "") > start:
                start = event["at"]
    return start


def designated(state, model_id, reference):
    """A new operating-model designation: a fresh reference and watch; an earlier drift hold ends with it."""
    hold = state.pop(HOLD, None)
    if hold:
        _record(state, event="designation_cleared", modelId=hold.get("modelId"), nextModelId=model_id)
    state.pop(WATCH, None)
    if reference is not None and reference.get("modelId") == model_id:
        state[REFERENCE] = reference
    elif (state.get(REFERENCE) or {}).get("modelId") != model_id:
        state.pop(REFERENCE, None)


# ---------------------------------------------------------------- ledger window

def window(directory, model_id, start, size=WINDOW):
    return _window(directory, model_id, start, size)[0]


def _window(directory, model_id, start, size=WINDOW):
    """Select scored inspections before limiting the sample. Count unscored arrivals separately."""
    from . import decision_records, field_evidence, stored_values
    if not (directory / decision_records.FILE).is_file():
        return [], 0
    boundary = datetime.fromisoformat(start) if start else None
    bound = decision_records._ledger_bound(boundary) if boundary else ""
    rows, modes, skipped = [], {}, 0
    with decision_records.connection(directory) as db:
        cursor = db.execute(
            f"select body from mes.decisions where at>=? and (json_extract(body,'$.modelId')=? or {stored_values.NO_MODEL}) "
            "and coalesce(json_extract(body,'$.trial'),0)=0 and json_extract(body,'$.verdict') is not '건너뜀' "
            "and coalesce(json_extract(body,'$.sorting'),0)=0 order by at desc,id desc",
            (bound, model_id))
        skipped = db.execute(f"""select count(*) from mes.decisions where at is null and
            (json_extract(body,'$.modelId')=? or {stored_values.NO_MODEL})""", (model_id,)).fetchone()[0]
        for body, in cursor:
            row = stored_values.record(json.loads(body))
            if not stored_values.named(row) or stored_values.marks(row):
                skipped += 1
                continue
            received = row.get("receivedAt", field_evidence.assigned(row).get("receivedAt"))
            if boundary and (received if received is not None else datetime.fromisoformat(row["time"]).timestamp()) <= boundary.timestamp():
                continue
            decision_records.restore_sorting(row, directory, modes)
            if row.get("sorting"):
                continue
            if ledger_call(row) is None:
                skipped += 1
                continue
            rows.append(row)
            if len(rows) >= size:
                break
    return rows, skipped


def issues(result):
    if not result:
        return []
    gaps = ["unscored"] if result.get("unscored") else []
    if result["photos"] >= MIN_WINDOW and any(
            m["level"] is None or m.get("n", 0) < result["photos"] for m in result["measures"]):
        gaps.append("missing")
    return gaps


def evaluate(project, state):
    """Current assessment of the operating model, without writing anything."""
    from . import routes, store
    model = routes.active_model(project, state)
    reference = state.get(REFERENCE) if (state.get(REFERENCE) or {}).get("modelId") == model else None
    if not model or not reference:
        return model, reference, None, []
    start = since(state, model)
    rows, skipped = _window(store.v2_dir(project), model, start)
    return model, reference, dict(assess(reference, rows, project["task"]), unscored=skipped), rows


# ---------------------------------------------------------------- background actuator

_SEEN = {}
_SEEN_LOCK = threading.Lock()
THROTTLE = 2.  # seconds between two looks at one project from the background loop


def _signature(directory, state):
    from . import decision_records
    newest = None
    if (directory / decision_records.FILE).is_file():
        with decision_records.connection(directory) as db:
            newest = db.execute("select max(rowid) from mes.decisions").fetchone()[0]
    keys = (state.get("activeModelId"), (state.get(REFERENCE) or {}).get("builtAt"), json.dumps(state.get(HOLD)),
            json.dumps(settings(state)), len(history(state)), len(state.get("designationHistory") or []))
    return newest, keys


def _summary(measure, n, source=None):
    """One plain Korean sentence for the alert mail and webhook (the screen composes its own)."""
    names = dict(score="모델 점수 분포", brightness="밝기", contrast="대비", sharpness="선명도", pixels="사진 크기",
                 reviewRate="재검 비율", rejectRate="불합격 후보 비율")
    name = names.get(measure["key"], measure["key"])
    n = measure.get("n", n)
    origin = {"training": "학습", "evaluation": "평가"}.get(source, "기준")
    if measure["key"] == "score":
        side = "불량 쪽" if measure["direction"] == "up" else "양품 쪽"
        return f"최근 사진 {n:,}장의 {name}가 평가 때와 달라졌습니다(PSI {measure['value']:.2f}, {side}으로 이동)."
    if measure["key"] in FEATURES:
        return (f"최근 사진 {n:,}장 중 {measure['outside']:,}장({measure['value']:.0%})의 {name}가 "
                f"{origin} 사진의 범위를 벗어났습니다.")
    return f"최근 사진 {n:,}장의 {name}이 {measure['value']:.0%}로 평가 때 {measure['reference']:.0%}보다 높습니다."


PENDING = "driftNotices"
ERROR = "driftCalculationFailed"


def _alert(directory, notice):
    from . import alert_mail, decision_records
    body = dict(notice)
    measure, source = body.pop("measure"), body.pop("inputSource")
    body["message"] = _summary(measure, body["photos"], source) if measure else None
    with decision_records.connection(directory) as db:
        db.execute("begin immediate")
        # Retrying a crash between the queue commit and removing the intent must not send twice.
        db.execute("create table if not exists mes.drift_queued(id text primary key)")
        if db.execute("insert or ignore into mes.drift_queued values(?)", (body["eventId"],)).rowcount:
            db.execute("insert into mes.outbox(body) select ? where exists(select 1 from mes.hook)", (json.dumps(body),))
            alert_mail.enqueue(db, body)


def _flush(directory, project, notices):
    from . import photo_pages, store
    if not notices:
        return
    for body in notices:
        _alert(directory, body)
    with store.project_lock(project), photo_pages.connection(project) as db:
        db.execute("begin immediate")
        fresh, _ = photo_pages.metadata(db)
        fresh[PENDING] = [b for b in fresh.get(PENDING, []) if b not in notices]
        db.execute("update meta set body=? where id=1", (json.dumps(fresh),))


def _top(result):
    measured = [m for m in result["measures"] if m["level"]]
    return max(measured, key=lambda m: (m["level"], m["key"] == "score"), default=None)


def tick(directory, *, force=False):
    """Evaluate the operating model's window when new photos arrived; record changes, place holds, alert."""
    from . import line_stops, photo_pages, store
    from .drift import model_state
    manifest = json.loads((directory.parent / "project.json").read_text(encoding="utf-8"))
    project = dict(id=manifest["id"], task=manifest["task"], project_dir=str(directory.parent))
    key = str(directory)
    with _SEEN_LOCK:
        last = _SEEN.get(key)
        if not force and last and time.monotonic() - last[1] < THROTTLE:
            return None
    try:
        state = model_state(project)
        signature = _signature(directory, state)
        if not force and last and last[0] == signature and not state.get(ERROR) and not state.get(PENDING):
            with _SEEN_LOCK:
                _SEEN[key] = (signature, time.monotonic())
            return None
        model, reference, result, _ = evaluate(project, state)
    except Exception:
        with _SEEN_LOCK:
            _SEEN.pop(key, None)
        with store.project_lock(project), photo_pages.connection(project) as db:
            db.execute("begin immediate")
            fresh, _ = photo_pages.metadata(db)
            fresh[ERROR] = True
            fresh.pop(WATCH, None)
            db.execute("update meta set body=? where id=1", (json.dumps(fresh),))
        raise
    seen = None if issues(result) else signature
    if not state.get(PENDING) and not _take_up(copy.deepcopy({key: value for key, value in state.items() if key != "jobs"}),
                                               project, model, result, reference):
        with _SEEN_LOCK:
            _SEEN[key] = (seen, time.monotonic())
        return result   # nothing to store and nothing to tell
    # A hold that has to wait for a line record stops that record already (line_stops).
    with line_stops.writing(project, _reaches_hold(state, model, result)), store.project_lock(project), \
            photo_pages.connection(project) as db:
        db.execute("begin immediate")
        fresh, _ = photo_pages.metadata(db)
        if (fresh.get("activeModelId") != state.get("activeModelId") or fresh.get(REFERENCE) != state.get(REFERENCE)
                or since(fresh, model) != since(state, model) or fresh.get(HOLD) != state.get(HOLD)):
            return None
        if _take_up(fresh, project, model, result, reference):
            db.execute("update meta set body=? where id=1", (json.dumps(fresh),))
        notices = fresh.get(PENDING, [])
    _flush(directory, project, notices)
    with _SEEN_LOCK:
        _SEEN[key] = (seen, time.monotonic())
    return result


def _reaches_hold(state, model, result):
    """Whether ``_apply`` is about to place a hold for this result."""
    threshold = hold_level(state)
    return bool(model and result and result["photos"] >= MIN_WINDOW and threshold is not None
                and result["level"] is not None and result["level"] >= threshold and not held(state, model))


def _take_up(fresh, project, model, result, reference):
    """Put into the project's state what this look found. Returns whether that changed it."""
    changed = fresh.pop(ERROR, None)
    if model and result and result["photos"] >= MIN_WINDOW and result["level"] is not None:
        return _apply(fresh, project, model, result, reference) or changed
    return fresh.pop(WATCH, None) is not None or changed


def _apply(fresh, project, model, result, reference):
    level = result["level"]
    alerts = []
    watch = fresh.get(WATCH) or {}
    previous = watch.get("level") if watch.get("modelId") == model else None
    if issues(result) and level == 0:
        return fresh.pop(WATCH, None) is not None
    changed = previous != level
    if changed:
        fresh[WATCH] = dict(modelId=model, level=level, changedAt=now_iso(), photos=result["photos"])
        if level and (previous is None or level > previous):
            alerts.append(("caution", level))
    threshold = hold_level(fresh)
    if threshold is not None and level >= threshold and not held(fresh, model):
        measures = [m["key"] for m in result["measures"] if m["level"] and m["level"] >= threshold]
        fresh[HOLD] = dict(modelId=model, holdId=uuid.uuid4().hex, placedAt=now_iso(), level=level, measures=measures,
                           holdAt=settings(fresh)["holdAt"], photos=result["photos"])
        _record(fresh, event="placed", modelId=model, level=level, measures=measures)
        alerts = [("held", level)]
        changed = True
    for kind, value in alerts:
        top = _top(result)
        fresh.setdefault(PENDING, []).append(dict(
            eventId=uuid.uuid4().hex, type="drift_watch", project=project["id"], modelId=model, state=kind,
            level=value, time=now_iso(), photos=result["photos"],
            measure={k: v for k, v in top.items() if k != "chart"} if top else None,
            inputSource=reference.get("inputSource")))
    return changed


# ---------------------------------------------------------------- manager actions (called from drift.py routes)

def release(state, request, note, expected):
    """A manager acknowledges the hold of the operating model. Only ``driftHold`` changes; no other hold."""
    from . import access
    hold = state.get(HOLD)
    if not held(state, state.get("activeModelId")) or hold_id(hold) != expected:
        return None
    actor = getattr(request.state, "team_actor", {}) or {}
    state.pop(HOLD)
    _record(state, event="released", holdId=expected, modelId=hold.get("modelId"), actor=actor.get("username", "process-token"),
            note=note, level=hold.get("level"))
    state.pop(WATCH, None)
    access.audit(state, request, "drift_hold_release", previous=hold, note=note)
    return hold


def change_settings(state, request, hold_at):
    from . import access
    current = settings(state)
    if hold_at == current["holdAt"]:
        return current
    updated = dict(holdAt=hold_at, revision=current["revision"] + 1)
    state[SETTINGS] = updated
    access.audit(state, request, "drift_watch_settings", previous=current, current=updated)
    return updated
