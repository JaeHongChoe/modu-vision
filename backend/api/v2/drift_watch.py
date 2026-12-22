"""Drift watch: are the photos the operating model sees now still like the photos it was evaluated on?

Each input is watched by itself: uploaded photos, every registered folder (watched or inspected once) and every line
key. Over the last ``WINDOW`` operating photos of the operating model on that input, in the order the decision ledger
recorded them, each measure is compared with the reference stored at designation (drift_reference):

- score: PSI over the reference deciles (size of the change) and the two-sample KS test (is it more than chance);
- brightness, contrast, sharpness, photo size: the share of recent photos outside the reference's central 98%
  range, with its exact tail under no change (beta-binomial);
- review and reject rates of the model's own calls: an upper control limit against the good evaluation photos.

No statement is made before ``MIN_WINDOW`` photos (and ``MIN_REFERENCE`` reference photos per measure). Levels:
0 normal, 1 caution, 2 severe. The score and the image measures reach level 2 (a changed resolution too: the model
was never evaluated on such photos); the two rates can only raise a caution (more real defects are not by themselves
a reason to stop automatic pass).

Safe direction only. A level reached at or above the configured ``holdAt`` places ``driftHold`` for the operating
model on all its inputs and names the input that caused it. The automatic-pass gate reads it (field_evidence.current_controls and field_evidence.permission) as one more
hold reason that can only fill an empty reason; it never clears or loosens anything. A hold is lifted only by a
manager's acknowledgement with a note (audited) or by a new operating-model designation, never by the measure
recovering. After an acknowledgement the watch restarts from photos received after it.

Automatic pass is earned per input. From a designation or a released hold on, an input passes nothing by itself until
the watch has seen a full window of it in range (``driftEarned``); ``unwatched`` is that gate, and it gives the same
answer to every path. The same gate holds when the watch cannot watch at all: no comparison baseline, a computation
that failed (until it succeeds again), or a watch loop that ended. ``holdAt`` "off" is a manager's choice to be told only: then the watch holds nothing at all.
"""
import json
import logging
import sqlite3
import threading
import time
import uuid
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from . import drift_measures as dm
from .drift_reference import FEATURES, ledger_call, ledger_score

logger = logging.getLogger(__name__)

WINDOW = 200
MIN_WINDOW = 100
GAP_SHARE = .05        # photos of a window without a judgement or measurement: from this share on it is a problem
MIN_REFERENCE = 30
ALPHA = 1e-4           # significance for a caution
ALPHA_SEVERE = 1e-5    # and for a severe level (the reference is one fixed draw compared again at every look)
PSI_CAUTION, PSI_SEVERE = .10, .25
SHARE_CAUTION, SHARE_SEVERE = .10, .30
# A rate must also exceed the reference by a practical margin. The reject rate includes real defects, whose share in
# production is unknown (the reference counts good evaluation photos only), so it needs the wider one.
RATE_MARGIN = dict(reviewRate=.05, rejectRate=.10)
CAUTION_ONLY = ("reviewRate", "rejectRate")
HOLD_AT = ("severe", "caution", "off")
HoldAt = Literal["severe", "caution", "off"]
EDGE = 5               # a change that seems to begin within the first photos of a window may have begun before it
HISTORY_LIMIT = 200
IDLE_DAYS = 7

REFERENCE, WATCH, HOLD, SETTINGS, HISTORY, EARNED, HOLDS, START = (
    "driftReference", "driftWatch", "driftHold", "driftWatchSettings", "driftHoldHistory", "driftEarned",
    "driftHoldNumber", "driftWatchStart")
NO_REFERENCE, FAILED, COLLECTING = "drift_no_reference", "drift_calculation_failed", "drift_collecting"
UNWATCHED = (NO_REFERENCE, FAILED, COLLECTING)
_ENDED = threading.Event()   # the loop that places holds ended although the service still runs
_beat = None                 # when that loop last went on to another project (monotonic), while it runs
HUNG = 60.                   # it went on to none for this long: it hangs
LOCK_WAIT = .5               # a busy project is left after this long and looked at again on the next round
STALL = 10.                  # a project that stays busy for this long is not being watched
_unwatched = {}              # model id: from when on (monotonic) its project counts as not watched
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


def change_start(reference, rows, keys, task):
    """(first row since which the photos appear to have changed, whether that could be estimated).

    ``rows`` is the window that reached the hold level, newest first; ``keys`` the measures that reached it. The
    earliest beginning over those measures counts. A change that reaches back to the first photos of the window may
    be older than it, and a rate alone says nothing about single photos: then it is the whole window."""
    ordered, first = rows[::-1], None
    for key in keys:
        part = (reference.get("score") if key == "score" else (reference.get("inputs") or {}).get(key)) or {}
        if not part.get("counts") or part.get("edges") is None:
            continue
        values = [ledger_score(task, r) if key == "score" else (r.get("inputStats") or {}).get(key) for r in ordered]
        bins = [dm.bisect_left(part["edges"], float(v)) if dm.clean([v]) else None for v in values]
        index = dm.change_index(part["counts"], bins)
        if index is not None:
            first = index if first is None else min(first, index)
    if first is None or first < EDGE:
        return ordered[0], False
    return ordered[first], True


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


def holds(state):
    """How many holds were ever placed in this project: raised by every hold, lowered by nothing. None: unreadable."""
    number = state.get(HOLDS, 0)
    return number if type(number) is int and number >= 0 else None


def place(state, model_id, **facts):
    """Hold the automatic pass of ``model_id``. The one place a hold begins."""
    state[HOLDS] = (holds(state) or 0) + 1
    state[HOLD] = dict(dict(modelId=model_id, holdId=uuid.uuid4().hex, placedAt=now_iso()), **facts)
    return state[HOLD]


def _earning(state, model_id):
    """What an earned automatic pass belongs to. Any of it changing makes the record void."""
    from .designation import history as designations
    return dict(modelId=model_id, since=since(state, model_id), reference=(state.get(REFERENCE) or {}).get("builtAt"),
                start=(state.get(START) or {}).get("seq"), holds=holds(state), designations=len(designations(state)))


def earned(state, model_id):
    """The inputs that saw a full window in range since the model's designation or last released hold: {key: time}.
    A new designation, a hold or a new reference makes an earlier record void by itself."""
    record = state.get(EARNED) or {}
    current = _earning(state, model_id)
    if current["holds"] is None or any(record.get(key) != value for key, value in current.items()):
        return {}
    return record["inputs"]


def comparable(reference):
    """Whether anything at all can be compared with this baseline."""
    reference = reference or {}
    parts = (reference.get("score"), reference.get("calls"), *(reference.get("inputs") or {}).values())
    return any(isinstance(part, dict) and part.get("m", 0) >= MIN_REFERENCE for part in parts)


def unwatched(state, model_id, stream=None):
    """Why the operating model may not pass by itself on this input although no hold stands, or None.
    Without ``stream`` (a photo of no input, the project's status) one input that has earned it is enough."""
    if not model_id or state.get("activeModelId") != model_id or hold_level(state) is None:
        return None
    reference = state.get(REFERENCE) or {}
    if reference.get("modelId") != model_id or not comparable(reference):
        return NO_REFERENCE
    if state.get(ERROR) or stalled(model_id):
        return FAILED
    inputs = earned(state, model_id)
    return None if (inputs if stream is None else stream in inputs) else COLLECTING


def stalled(model_id):
    """Whether nobody watches this model's project just now: its hold is found but not written yet, the project does
    not answer, or the loop has ended or hangs. Only elapsed time (monotonic) counts here, never the clock."""
    now, beat = time.monotonic(), _beat
    return _ENDED.is_set() or beat is not None and now - beat > HUNG or _unwatched.get(model_id, now + 1) <= now


def unwatched_text(state, model_id):
    from .decision_reasons import MESSAGES
    code = unwatched(state, model_id)
    return MESSAGES[code] if code else None


def held_by_watch(criterion):
    """Whether this pass criterion is held by the watch alone (``designation.pass_criterion``)."""
    from .decision_reasons import MESSAGES
    return (criterion or {}).get("reason") in (CRITERION_REASON, *(MESSAGES[code] for code in UNWATCHED))


def arrival(state):
    """What a photo's arrival reads of the holds: the model held now and how many holds there ever were.

    A photo arrives at the moment this is first read for it: a line request when its key and model are accepted, an
    upload and a one-photo judgement before the photos are received, a folder inspection when it is started, and a file
    of the live folder at the last complete look at the folder before the one that found it. A hold placed earlier
    is seen by this reading itself."""
    hold = state.get(HOLD)
    return dict(held=hold.get("modelId") if isinstance(hold, dict) else None, holds=holds(state))


def overlaps(state, model_id, seen):
    """Whether a hold stood at any moment from a photo's arrival (``seen``, what ``arrival`` read then) until now.

    No clock takes part: a hold placed in between raised the number even when it was released since, whatever the
    time says and however long the history is. Where either reading is missing or unreadable the answer is yes."""
    if held(state, model_id):
        return True
    number = holds(state)
    return (not isinstance(seen, dict) or number is None or seen.get("holds") != number
            or model_id is not None and seen.get("held") == model_id)


def taken_in_hold(state, model_id, modified):
    """Whether a file's own time lies inside a hold that has ended: a photo taken during it and delivered later.
    A camera's clock can be wrong, so this only ever adds a photo to those a person checks."""
    placed = None
    for event in history(state):
        if event.get("modelId") != model_id:
            continue
        at = datetime.fromisoformat(event["at"]).timestamp()
        if event.get("event") == "placed":
            placed = at
        elif event.get("event") in ("released", "designation_cleared"):
            if placed is not None and placed <= modified <= at:
                return True
            placed = None
    return False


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


def beginning(state, model_id):
    """Where the window starts: after the last record written before the model's designation or last released hold
    (``seq``, the order of the records, which no clock changes). A project of an earlier version has only the time."""
    begun = state.get(START) or {}
    return dict(seq=begun["seq"] if begun.get("modelId") == model_id else None, at=since(state, model_id))


def _begin(state, model_id, position):
    state[START] = dict(modelId=model_id, at=now_iso(), seq=position)


def designated(state, model_id, reference, position=0):
    """A new operating-model designation: a fresh reference and watch; an earlier drift hold ends with it.
    ``position``: the last record written so far (``position``)."""
    _begin(state, model_id, position)
    hold = state.pop(HOLD, None)
    if hold:
        _record(state, event="designation_cleared", modelId=hold.get("modelId"), nextModelId=model_id)
    state.pop(WATCH, None)
    if reference is not None and reference.get("modelId") == model_id:
        state[REFERENCE] = reference
    elif (state.get(REFERENCE) or {}).get("modelId") != model_id:
        state.pop(REFERENCE, None)


# ---------------------------------------------------------------- ledger window

RUN, LIVE, LINE, FOLDER = "run", "watch", "line:", "folder:"
_STREAM = ("(case json_extract({0},'$.source') when 'api' then 'line:'||coalesce(json_extract({0},'$.lineKey.id'),'') "
           "when 'watch' then 'watch' else 'run' end)")
_MODEL = "json_extract({0},'$.modelId')"


def stream_of(item):
    """The input a ledger record came from by itself (the same rule as ``_STREAM``). The record of an inspection does
    not say which registered folder it read: ``input_of`` does, and ``note`` keeps it."""
    if item.get("source") == "api":
        key = (item.get("lineKey") or {}).get("id")
        return LINE + ("" if key is None else str(key))
    return LIVE if item.get("source") == LIVE else RUN


def input_of(recipe):
    """The input of an inspection. A registered folder is one input whether it is watched or inspected once."""
    if recipe.get("folder"):
        return FOLDER + str(recipe["folder"])
    return LIVE if recipe.get("watch") else RUN


def ordered(db, directory):
    """Make sure the ledger numbers its records in the order they are first written (``drift_order.seq``).

    A trigger does it in the transaction of the record itself, so no writer can leave one out, and correcting a
    record later does not move it. Records of an earlier version are numbered once, in the order of their times."""
    if db.execute("select 1 from mes.sqlite_master where name='drift_order_record'").fetchone():
        return
    if not db.in_transaction:
        db.execute("begin immediate")
    db.execute("create table if not exists mes.drift_order(seq integer primary key autoincrement, id text not null unique, "
               "model text, stream text, aside integer not null default 0)")
    db.execute("create index if not exists mes.drift_order_input on drift_order(model,stream,seq)")
    db.execute("create table if not exists mes.drift_note(id text primary key, stream text, aside integer not null default 0)")
    db.execute(f"""insert into mes.drift_order(id,model,stream) select id,{_MODEL.format('body')},{_STREAM.format('body')}
        from mes.decisions order by at,id""")
    for run, in db.execute("select distinct substr(id,1,32) from mes.decisions where id like '%-%' "
                           "and json_extract(body,'$.source') in ('run','watch')").fetchall():
        if folder := _folder(directory, run):
            db.execute("update mes.drift_order set stream=? where id>=? and id<?", (FOLDER + folder, run + "-", run + "."))
    db.execute(f"""create trigger mes.drift_order_record after insert on decisions
        when not exists(select 1 from drift_order where id=new.id) begin
        insert into drift_order(id,model,stream,aside) values(new.id,{_MODEL.format('new.body')},
            coalesce((select stream from drift_note where id=new.id),{_STREAM.format('new.body')}),
            coalesce((select aside from drift_note where id=new.id),0));
        delete from drift_note where id=new.id; end""")


def _folder(directory, run):
    from . import inspection
    path = inspection.home(dict(project_dir=str(directory.parent))) / run / "run.sqlite"
    if path.is_symlink() or not path.is_file():
        return None
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            return json.loads(db.execute("select spec from run").fetchone()[0]).get("folder")
    except (sqlite3.Error, TypeError, ValueError):
        return None   # a damaged inspection keeps the plain input


def note(db, directory, identifier, *, stream=None, aside=False):
    """Before a record is written, in its transaction: the input its photo came from when the record itself does not
    say, and whether the photo is set aside because it arrived under a hold that has ended since (it says nothing
    about the photos after the release)."""
    ordered(db, directory)
    db.execute("insert or replace into mes.drift_note values(?,?,?)", (identifier, stream, int(aside)))


def position(directory):
    """The number of the last record written so far."""
    from . import decision_records
    if not (directory / decision_records.FILE).is_file():
        return 0
    with decision_records.connection(directory) as db:
        ordered(db, directory)
        return db.execute("select coalesce(max(seq),0) from mes.drift_order").fetchone()[0]


def streams(directory, model_id):
    """Every input the model has judged photos on, by one index step per input."""
    from . import decision_records
    if not (directory / decision_records.FILE).is_file():
        return []
    with decision_records.connection(directory) as db:
        ordered(db, directory)
        return [row[0] for row in db.execute(
            "with recursive s(k) as (select min(stream) from mes.drift_order where model=:m union all "
            "select (select min(stream) from mes.drift_order where model=:m and stream>s.k) from s "
            "where s.k is not null) select k from s where k is not null", dict(m=model_id))]


def window(directory, model_id, start, size=WINDOW, stream=None):
    return _window(directory, model_id, start, size, stream)[0]


def _window(directory, model_id, start, size=WINDOW, stream=None):
    """The last ``size`` scored photos in the order they were recorded (newest first), how many photos without a
    judgement lie among them, and the time of the newest record.

    ``start``: ``beginning``, or a time (a project of an earlier version). ``stream``: only this input."""
    from . import decision_records
    if not (directory / decision_records.FILE).is_file():
        return [], 0, None
    start = start if isinstance(start, dict) else dict(seq=None, at=start)
    boundary = datetime.fromisoformat(start["at"]).timestamp() if start["seq"] is None and start["at"] else None
    rows, modes, skipped, latest = [], {}, 0, None
    with decision_records.connection(directory) as db:
        ordered(db, directory)
        cursor = db.execute(
            "select o.seq,d.body from mes.drift_order o cross join mes.decisions d on d.id=o.id "
            f"where o.model=? {'' if stream is None else 'and o.stream=? '}and o.seq>? and o.aside=0 "
            "and coalesce(json_extract(d.body,'$.trial'),0)=0 and json_extract(d.body,'$.verdict') is not '건너뜀' "
            "and coalesce(json_extract(d.body,'$.sorting'),0)=0 order by o.seq desc",
            (model_id, *(() if stream is None else (stream,)), start["seq"] or 0))
        for seq, body in cursor:
            row = json.loads(body)
            if boundary is not None:
                received = row.get("receivedAt", (row.get("fieldAssignment") or {}).get("receivedAt"))
                if (received if received is not None else datetime.fromisoformat(row["time"]).timestamp()) <= boundary:
                    continue
            decision_records.restore_sorting(row, directory, modes)
            if row.get("sorting"):
                continue
            latest = latest or row.get("time")
            if ledger_call(row) is None:
                skipped += 1
                continue
            rows.append(dict(row, seq=seq))
            if len(rows) >= size:
                break
    return rows, skipped, latest


def tolerated(photos):
    """How many photos of a window may lack a judgement or a measurement before it is a problem to look into."""
    return max(5, GAP_SHARE * photos)


def issues(result):
    if not result:
        return []
    photos = result["photos"]
    gaps = ["unscored"] if result.get("unscored", 0) >= tolerated(photos) else []
    if photos >= MIN_WINDOW and any(
            m["level"] is None or photos - m.get("n", 0) >= tolerated(photos) for m in result["measures"]):
        gaps.append("missing")
    return gaps


def evaluate_inputs(project, state):
    """Current assessment of the operating model on each of its inputs, without writing anything."""
    from . import routes, store
    model = routes.active_model(project, state)
    reference = state.get(REFERENCE) if (state.get(REFERENCE) or {}).get("modelId") == model else None
    if not model or not reference:
        return model, reference, {}
    start, directory, results = beginning(state, model), store.v2_dir(project), {}
    for stream in streams(directory, model):
        rows, skipped, latest = _window(directory, model, start, stream=stream)
        if rows or skipped:
            results[stream] = dict(assess(reference, rows, project["task"]), unscored=skipped, input=stream, latest=latest,
                                   name=_name(stream, rows), rows=rows)
    return model, reference, results


def _name(stream, rows):
    if stream.startswith(FOLDER):
        return stream[len(FOLDER):]
    return (rows[0].get("lineKey") or {}).get("name") if rows else None


def active(results):
    """The inputs in use. One without a photo for a week does not speak for the model unless none does."""
    limit = (datetime.now(timezone.utc) - timedelta(days=IDLE_DAYS)).isoformat()
    return [r for r in results.values() if (r["latest"] or "") >= limit] or list(results.values())


def headline(results, state=None):
    """The one input the screen speaks about: the one that caused the hold, else the most changed one, else one that
    can be judged but has a problem, else the one with the most photos."""
    cause = results.get(((((state or {}).get(HOLD) or {}).get("inputs") or [{}])[0]).get("key"))
    return cause or max(active(results), default=None, key=lambda r: (
        r["photos"] >= MIN_WINDOW and r["level"] or 0, r["photos"] >= MIN_WINDOW, bool(issues(r)), r["photos"]))


# ---------------------------------------------------------------- background actuator

_SEEN = {}
_SEEN_LOCK = threading.Lock()
THROTTLE = 2.  # seconds between two looks at one project from the background loop


def _signature(directory, state):
    from . import decision_records
    with decision_records.connection(directory) as db:
        newest = db.execute("select max(rowid) from mes.decisions").fetchone()[0]
    keys = (state.get("activeModelId"), (state.get(REFERENCE) or {}).get("builtAt"), json.dumps(state.get(HOLD)),
            json.dumps(settings(state)), len(history(state)), len(state.get("designationHistory") or []))
    return newest, keys


def input_name(key, name=None):
    if key == RUN:
        return "올린 사진"
    if key == LIVE:
        return "실시간 검사"
    if key.startswith(FOLDER):
        return f"폴더 {key[len(FOLDER):]}"
    return f"라인 {name}" if name else "라인"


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
    where = body.get("inputName")
    if measure:
        body["message"] = (f"{where}: " if where else "") + _summary(measure, body["photos"], source)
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


class Busy(Exception):
    """The project did not answer within ``LOCK_WAIT``."""


@contextmanager
def _meta(project):
    """The project's settings, writable, without waiting long: another project's hold must not wait for this one."""
    from . import photo_pages, store
    lock = store.project_lock(project)
    if not lock.acquire(timeout=LOCK_WAIT):
        raise Busy(project["id"])
    try:
        with photo_pages.connection(project) as db:
            db.execute(f"pragma busy_timeout={int(LOCK_WAIT * 1000)}")
            try:
                db.execute("begin immediate")
            except sqlite3.OperationalError as exc:
                raise Busy(project["id"]) from exc
            yield db, photo_pages.metadata(db)[0]
    finally:
        lock.release()


def tick(directory, *, force=False, stop=None):
    """Evaluate the operating model's window when new photos arrived; record changes, place holds, alert.
    ``stop``: the service's stop signal; nothing is written once it is set."""
    from .drift import model_state
    manifest = json.loads((directory.parent / "project.json").read_text(encoding="utf-8"))
    project = dict(id=manifest["id"], task=manifest["task"], project_dir=str(directory.parent))
    key = str(directory)
    with _SEEN_LOCK:
        last = _SEEN.get(key)
        if not force and last and time.monotonic() - last[1] < THROTTLE:
            return None
    state = {}
    try:
        state = model_state(project)
        signature = _signature(directory, state)
        if not force and last and last[0] == signature and not state.get(ERROR) and not state.get(PENDING):
            with _SEEN_LOCK:
                _SEEN[key] = (signature, time.monotonic())
            return None
        model, reference, results = evaluate_inputs(project, state)
    except Exception:
        with _SEEN_LOCK:
            _SEEN.pop(key, None)
        if state.get("activeModelId"):
            _unwatched[state["activeModelId"]] = time.monotonic()   # until the next look succeeds, written below or not
        with _meta(project) as (db, fresh):
            fresh[ERROR] = True
            fresh.pop(WATCH, None)
            db.execute("update meta set body=? where id=1", (json.dumps(fresh),))
        raise
    threshold = hold_level(state)
    if threshold is not None and not held(state, model) and any(
            r["photos"] >= MIN_WINDOW and (r["level"] or 0) >= threshold for r in results.values()):
        _unwatched[model] = time.monotonic()   # nothing passes while the hold below waits to be written
    try:
        with _meta(project) as (db, fresh):
            if stop is not None and stop.is_set():
                return None
            if (fresh.get("activeModelId") != state.get("activeModelId") or fresh.get(REFERENCE) != state.get(REFERENCE)
                    or beginning(fresh, model) != beginning(state, model) or fresh.get(HOLD) != state.get(HOLD)):
                return None
            changed = fresh.pop(ERROR, None)
            measured = {key: r for key, r in results.items() if r["photos"] >= MIN_WINDOW and r["level"] is not None}
            if model and measured:
                changed = _apply(fresh, project, model, measured, reference) or changed
            elif fresh.pop(WATCH, None) is not None:
                changed = True
            if model and reference:
                changed = _earn(fresh, model, results) or changed
            if changed:
                db.execute("update meta set body=? where id=1", (json.dumps(fresh),))
            notices = fresh.get(PENDING, [])
    except Busy:
        if _unwatched.setdefault(model, time.monotonic() + STALL) <= time.monotonic():
            _tell(directory, project, model)
        raise
    _unwatched.pop(model, None)
    _TOLD.discard(model)
    _flush(directory, project, notices)
    with _SEEN_LOCK:
        _SEEN[key] = (None if any(map(issues, results.values())) else signature, time.monotonic())
    return headline(results, state)


_TOLD = set()


def _tell(directory, project, model):
    """Say once per standstill which project is not being watched. The ledger may be just as busy, so another thread
    waits for it, not the loop."""
    if model in _TOLD:
        return
    _TOLD.add(model)
    logger.warning("Drift watch cannot reach project %s; its automatic passes are held", project["id"])
    notice = dict(eventId=uuid.uuid4().hex, type="drift_watch", project=project["id"], modelId=model, state="unwatched",
                  level=None, time=now_iso(), photos=0, input=None, inputName=None, measure=None, inputSource=None,
                  message="변화 감지가 이 프로젝트를 감시하지 못하고 있습니다. 다시 감시할 때까지 합격 후보는 사람이 확인합니다.")

    def send():
        try:
            _alert(directory, notice)
        except Exception:
            logger.exception("Drift watch notice not queued")
    threading.Thread(target=send, name="DriftNotice", daemon=True).start()


def dispatch(app):
    """Place holds from a loop of its own: neither an alert receiver that does not answer nor another project's
    damaged record may delay or end the watch (the alert loop in decision_records does both)."""
    from . import decision_records
    stop, failing = app.state.inspection_shutdown, set()
    _ENDED.clear()

    def loop():
        global _beat
        try:
            look()
        except BaseException:
            _ENDED.set()   # nothing places a hold any more: nothing passes by itself (unwatched)
            raise
        finally:
            _beat = None

    def look():
        global _beat
        while not stop.wait(.5):
            _beat = time.monotonic()
            try:
                ledgers = list(Path(app.state.project_dir).glob("*/v2/" + decision_records.FILE))
            except OSError:
                logger.exception("Drift watch cannot list the projects")
                continue
            for file in ledgers:
                if stop.is_set():
                    return
                _beat = time.monotonic()
                directory = file.parent
                try:
                    if not file.is_symlink() and not directory.is_symlink() and not directory.parent.is_symlink():
                        tick(directory, stop=stop)
                    failing.discard(directory)
                except Busy:
                    continue   # looked at again on the next round
                except Exception:  # one project's failure must never end the watch of the others
                    if directory not in failing:
                        logger.exception("Drift watch unavailable")
                    failing.add(directory)

    thread = threading.Thread(target=loop, name="DriftWatch", daemon=True)
    thread.start()
    decision_records.background(app, thread)


def _apply(fresh, project, model, results, reference):
    """Record what each input shows now, alert on a change, and hold the model when any input reaches the threshold."""
    watch = fresh.get(WATCH) or {}
    watch = watch if watch.get("modelId") == model else {}
    # An earlier version kept one level for all inputs together: it is what each input was known as.
    known, before = watch.get("inputs"), dict(level=watch.get("level"))
    inputs, alerts = {}, []
    for key, result in results.items():
        level = result["level"]
        if issues(result) and level == 0:
            continue
        previous = known.get(key) or {} if known is not None else before
        if previous.get("level") == level:
            inputs[key] = previous if known is not None else dict(
                level=level, changedAt=watch.get("changedAt") or now_iso(), photos=result["photos"])
            continue
        inputs[key] = dict(level=level, changedAt=now_iso(), photos=result["photos"])
        if level and (previous.get("level") is None or level > previous["level"]):
            alerts.append(("caution", result))
    changed = inputs != (known or {})
    if not inputs:
        changed = fresh.pop(WATCH, None) is not None
    elif changed or known is None:
        lead = max(inputs.values(), key=lambda i: i["level"])
        fresh[WATCH] = dict(modelId=model, level=lead["level"], changedAt=lead["changedAt"], photos=lead["photos"],
                            inputs=inputs)
    threshold = hold_level(fresh)
    reached = [] if threshold is None else sorted((r for r in results.values() if r["level"] >= threshold),
                                                  key=lambda r: (-r["level"], -r["photos"]))
    if reached and not held(fresh, model):
        causes = [_cause(result, threshold, reference, project["task"]) for result in reached]
        place(fresh, model, level=reached[0]["level"], measures=causes[0]["measures"],
              holdAt=settings(fresh)["holdAt"], photos=reached[0]["photos"], inputs=causes)
        _record(fresh, event="placed", modelId=model, level=reached[0]["level"], measures=causes[0]["measures"],
                input=causes[0]["key"], inputName=causes[0]["name"])
        alerts, changed = [("held", reached[0])], True
    elif reached and fresh[HOLD].get("inputs"):
        # Another input changed while the hold stands: the screen names it too.
        named = {cause["key"] for cause in fresh[HOLD]["inputs"]}
        more = [_cause(result, threshold, reference, project["task"]) for result in reached if result["input"] not in named]
        if more:
            fresh[HOLD] = dict(fresh[HOLD], inputs=[*fresh[HOLD]["inputs"], *more])
            changed = True
    for kind, result in alerts:
        top = _top(result)
        fresh.setdefault(PENDING, []).append(dict(
            eventId=uuid.uuid4().hex, type="drift_watch", project=project["id"], modelId=model, state=kind,
            level=result["level"], time=now_iso(), photos=result["photos"], input=result["input"],
            inputName=input_name(result["input"], result["name"]),
            measure={k: v for k, v in top.items() if k != "chart"} if top else None,
            inputSource=reference.get("inputSource")))
    return changed


def in_range(result):
    """A full window in which everything that can be compared was compared and lies within the evaluation photos."""
    measures = [m for m in result["measures"] if m.get("reason") != "reference_small"]
    photos = result["photos"]
    return (photos >= WINDOW and bool(measures) and result.get("unscored", 0) < tolerated(photos)
            and all(m["level"] == 0 and photos - m["n"] < tolerated(photos) for m in measures))


def _earn(fresh, model, results):
    if held(fresh, model):
        return False
    known = earned(fresh, model)
    more = {key: now_iso() for key, result in results.items() if key not in known and in_range(result)}
    if more:
        fresh[EARNED] = dict(_earning(fresh, model), inputs={**known, **more})
    return bool(more)


def _cause(result, threshold, reference, task):
    measures = [m["key"] for m in result["measures"] if m["level"] and m["level"] >= threshold]
    first, estimated = change_start(reference, result["rows"], measures, task) if result.get("rows") else (None, False)
    return dict(key=result["input"], name=result["name"], measures=measures,
                startedAt=first and first.get("time"), startedSeq=first and first["seq"], estimated=estimated)


# ---------------------------------------------------------------- passes that left before the hold

def earlier_passes(project, state):
    """The operating model's own passes since the change appears to have begun, on the inputs that caused the standing
    hold (newest first): ``(ledger record, whether it can still be sent to a person)``. The photo of a deleted
    inspection cannot. A pass a person gave or that repeats a person's decision is not the model's own."""
    from . import decision_records, inspection, store
    hold, directory = state.get(HOLD) or {}, store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        return []
    gone, found, modes = inspection.deleted_run_ids(state), [], {}
    with decision_records.connection(directory) as db:
        for cause in hold.get("inputs") or ():
            if not cause.get("startedSeq"):
                continue
            for body, in db.execute(
                    "select d.body from mes.drift_order o cross join mes.decisions d on d.id=o.id "
                    "where o.model=? and o.stream=? and o.seq>=? and json_extract(body,'$.verdict')='합격' and json_extract(body,'$.humanVerdict') is null "
                    "and json_extract(body,'$.carriedDecision') is null "
                    "and json_extract(body,'$.decisionSourceRun') is null "
                    "and coalesce(json_extract(body,'$.trial'),0)=0 and coalesce(json_extract(body,'$.sorting'),0)=0 "
                    "order by o.seq desc", (hold["modelId"], cause["key"], cause["startedSeq"])):
                row = json.loads(body)
                decision_records.restore_sorting(row, directory, modes)
                if row.get("sorting"):
                    continue
                run, _, pid = row["decisionId"].rpartition("-")
                row["input"] = cause["key"]
                found.append((row, row.get("source") == "api" or bool(
                    pid.isdigit() and run not in gone and (inspection.home(project) / run / "run.sqlite").is_file())))
    return found


# ---------------------------------------------------------------- manager actions (called from drift.py routes)

def recheck(project, request, expected):
    """Send the listed passes to a person, one inspection or line record at a time, while ``expected`` still stands.

    Each photo goes through its own decision history (pass_recall, carried.withdraw), so stopping half way leaves
    every photo in one state or the other, and asking again goes on with the rest. Returns how many were sent."""
    from . import carried, decision_records, inspection, inspection_counts, live_copies, pass_recall, store
    actor = (getattr(request.state, "team_actor", None) or {}).get("username", "process-token")
    runs, lines = {}, []
    for row, sendable in earlier_passes(project, store.metadata(project)[0]):
        if not sendable:
            continue
        if row.get("source") == "api":
            lines.append(row["decisionId"])
        else:
            run, _, pid = row["decisionId"].rpartition("-")
            runs.setdefault(run, []).append(int(pid))

    def stands(state):
        return held(state, state.get("activeModelId")) and hold_id(state[HOLD]) == expected

    sent = 0
    try:
        for run, photos in runs.items():
            root = inspection.home(project) / run
            inspection_counts.ensure(root)
            with store.project_lock(project), inspection.connection(root) as db:
                state = store.metadata(project)[0]
                if not stands(state):
                    return sent
                decision_records.begin_run_write(db, root)
                done = sum(pass_recall.send_back(project, db, root, pid, pass_recall.RECHECK, actor, state=state)
                           for pid in photos)
                db.commit()
            sent += done
        for identifier in lines:
            with store.project_lock(project), decision_records.connection(store.v2_dir(project)) as db:
                db.execute("begin immediate")
                if not stands(store.metadata(project)[0]):
                    return sent
                row = db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()
                item = json.loads(row[0]) if row else {}
                if item.get("verdict") != "합격" or item.get("humanVerdict") or item.get("carriedDecision"):
                    continue  # a person or the line changed it since the list was read
                # The record itself reaches the webhook and the CSV; one more notice per part would only repeat it.
                carried.withdraw(db, project, item, pass_recall.RECHECK, alert=False)
            sent += 1
    finally:
        live_copies.settle(project)
    return sent


def rechecked(state, request, sent, expected):
    """Record on the hold and in the project's history who sent how many earlier passes to a person."""
    from . import access
    actor = (getattr(request.state, "team_actor", None) or {}).get("username", "process-token")
    hold = state.get(HOLD) or {}
    if hold and hold_id(hold) == expected:
        before = (hold.get("recheck") or {}).get("photos", 0)
        state[HOLD] = dict(hold, recheck=dict(at=now_iso(), actor=actor, photos=before + sent))
    if sent:
        _record(state, event="rechecked", holdId=expected, modelId=hold.get("modelId") or state.get("activeModelId"),
                actor=actor, photos=sent)
        access.audit(state, request, "drift_recheck", holdId=expected, photos=sent)


def release(state, request, note, expected, unsent=None, position=0):
    """A manager acknowledges the hold of the operating model. Only ``driftHold`` changes; no other hold."""
    from . import access
    hold = state.get(HOLD)
    if not held(state, state.get("activeModelId")) or hold_id(hold) != expected:
        return None
    actor = getattr(request.state, "team_actor", {}) or {}
    state.pop(HOLD)
    _begin(state, hold.get("modelId"), position)
    _record(state, event="released", holdId=expected, modelId=hold.get("modelId"), actor=actor.get("username", "process-token"),
            note=note, level=hold.get("level"), photos=unsent)
    state.pop(WATCH, None)
    access.audit(state, request, "drift_hold_release", previous=hold, note=note, unsentPasses=unsent)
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
