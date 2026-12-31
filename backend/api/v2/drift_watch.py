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

Automatic pass is earned per input. From a designation, a released hold, a restore or the loss of the ledger on, an
input passes nothing by itself until the watch has seen a full window of it in range. That is a stored fact (drift_gate),
closed by default, and ``unwatched`` asks for it with the same answer on every path. The same gate holds when nobody
watches: no comparison baseline, a computation that failed (until it succeeds again), a change that was found and is not
stored as a hold yet, no finished look for ``drift_gate.STALL`` seconds, or none since the service started. ``holdAt``
"off" is a manager's choice to be told only: then the watch holds nothing at all.

Every input is known by the id of its registration (``folder:<id>``, ``line:<key id>`` with whatever the line adds to
it), never by a name: a new registration under an old name is a new input.
"""
import asyncio
import copy
import heapq
import json
import logging
import random
import re
import secrets
import sqlite3
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from . import at_rest, drift_gate, drift_measures as dm, record_wait
from .stored_values import MAX_TEXT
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

REFERENCE, WATCH, HOLD, SETTINGS, HISTORY, HOLDS, START = (
    "driftReference", "driftWatch", "driftHold", "driftWatchSettings", "driftHoldHistory", "driftHoldNumber",
    "driftWatchStart")
NO_REFERENCE, FAILED, COLLECTING = "drift_no_reference", "drift_calculation_failed", "drift_collecting"
WRITING = "stop_unconfirmed"   # a change was found and its hold is being stored; the line answers the same for its own stops
ANY_INPUT = "any input"      # not an input: the question about the project as a whole (``unwatched``)
UNWATCHED = (NO_REFERENCE, FAILED, COLLECTING, WRITING)
_ENDED = threading.Event()   # the loop that places holds ended although the service still runs: known at once
WORKERS = 64                 # projects that can be slow at the same time before another one waits for them
AT_ONCE = 4                  # looks that compute at the same time, beside the pages of the same service (``_turn``)
TURN_WAIT = 1.               # a look waits no longer than this for its turn: slow projects never keep another one waiting
LOCK_WAIT = .5               # a busy project is left after this long and looked at again on the next round
# The reason a held model's pass criterion shows (designation.pass_criterion), on screens and on each held photo.
CRITERION_REASON = "변화 감지로 자동 합격을 보류했습니다. 관리 담당자가 원인을 확인해야 합니다. 합격 후보는 사람이 확인합니다."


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
    """How many holds were ever placed in this project: raised by every hold, lowered by nothing. None: unreadable, which
    includes a number that is missing although the watch has already written something here."""
    if HOLDS not in state and not any(key in state for key in (HOLD, HISTORY, START)):
        return 0
    number = state.get(HOLDS)
    return number if type(number) is int and number >= 0 else None


def _next_number(state):
    """A number no photo has read before. After an unreadable one nobody knows how far the count had come: the next one
    is drawn at random far above any count, so it is not one that was given out earlier."""
    number = holds(state)
    return secrets.randbits(51) + (1 << 51) if number is None else number + 1


def place(state, model_id, **facts):
    """Hold the automatic pass of ``model_id``. The one place a hold begins."""
    state[HOLDS] = _next_number(state)
    state[HOLD] = dict(dict(modelId=model_id, holdId=uuid.uuid4().hex, placedAt=now_iso()), **facts)
    return state[HOLD]


def _standing(state, model_id):
    """What a change that was found belongs to until it is stored as a hold: a hold placed since, or another
    designation, is the only end of it."""
    from .designation import history as designations
    return json.dumps([holds(state), sum(entry.get("modelId") == model_id for entry in designations(state))])


def _basis(state, model_id):
    """What an earned automatic pass belongs to. Any of it changing makes the record void."""
    from .designation import history as designations
    return json.dumps(dict(modelId=model_id, since=since(state, model_id), holds=holds(state), start=state.get(START),
                           reference=(state.get(REFERENCE) or {}).get("builtAt"), designations=len(designations(state)),
                           holdAt=settings(state)["holdAt"]),
                      sort_keys=True)


def _kept(facts, model_id, basis):
    """The inputs that were confirmed under another setting of when to hold, everything else being the same. A look that
    judged them by the new setting and holds nothing confirms them again: no other 200 photos are needed."""
    def other(text):
        try:
            return {key: value for key, value in json.loads(text).items() if key != "holdAt"}
        except (AttributeError, TypeError, ValueError):
            return None   # not written by this version: it is no earlier basis of anything
    return {key for (model, key), (belongs, _) in ((facts or {}).get("confirmed") or {}).items()
            if model == model_id and other(belongs) == other(basis)}


def _facts(state, gate=None):
    """What the project's watch stored about its inputs (drift_gate). ``state`` knows the project it was read from; a
    copy that does not says nothing, and nothing is closed."""
    directory = getattr(state, "directory", None)
    return None if directory is None else drift_gate.read(directory, gate)


def earned(state, model_id, facts=None):
    """The inputs that saw a full window in range since the model's designation or last released hold: {key: time}.
    A new designation, a hold or a new reference makes an earlier record void by itself."""
    if holds(state) is None:
        return {}
    basis = _basis(state, model_id)
    try:
        stored = (facts or _facts(state) or {}).get("confirmed") or {}
    except sqlite3.Error:
        return {}   # nobody can say that anything was confirmed
    return {key: at for (model, key), (belongs, at) in stored.items() if model == model_id and belongs == basis}


def comparable(reference):
    """Whether anything at all can be compared with this baseline."""
    reference = reference or {}
    parts = (reference.get("score"), reference.get("calls"), *(reference.get("inputs") or {}).values())
    return any(isinstance(part, dict) and part.get("m", 0) >= MIN_REFERENCE for part in parts)


def unwatched(state, model_id, stream, *, ledger=None, gate=None):
    """Why the operating model may not pass by itself on this input although no hold stands, or None.
    ``ANY_INPUT`` asks for the project's status: one input that has earned it is enough. No photo may pass by that
    answer. An input nobody can name (None) has earned nothing.

    ``ledger``: a connection that has the project's ledger open (``mes``). ``gate``: the connection of a commit."""
    if not model_id or state.get("activeModelId") != model_id or hold_level(state) is None:
        return None
    reference = state.get(REFERENCE) or {}
    if reference.get("modelId") != model_id or not comparable(reference):
        return NO_REFERENCE
    try:
        facts = _facts(state, gate)
        if _writing(state, model_id, facts):
            return WRITING
        if _ENDED.is_set() or holds(state) is None or _failed(facts):
            return FAILED
        inputs = earned(state, model_id, facts) if facts else {}
        if (facts or {}).get("lost") or not (inputs if stream == ANY_INPUT else stream in inputs):
            return COLLECTING   # lost: what is confirmed is from before, until the window has begun again
        look = facts["look"]
        if not drift_gate.looking(facts) or look["model"] != model_id:
            return FAILED
        return None if (ledger.same(look) if isinstance(ledger, LedgerSeen) else
                        _same_ledger(look, ledger_state(state.directory, ledger))) else COLLECTING
    except sqlite3.Error:
        logger.warning("Drift watch store unavailable", exc_info=True)
        return FAILED


def _writing(state, model_id, facts):
    """A look found a change that is not stored as a hold yet."""
    found = ((facts or {}).get("found") or {}).get(model_id)
    return bool(found and found["basis"] == _standing(state, model_id))


def _failed(facts):
    return bool(((facts or {}).get("look") or {}).get("failed"))


_silent = {}   # project folder -> how many rounds of the follow-up loop in a row found the watch without an answer


def _folder_key(directory):
    """One name of a project's folder, also where the data folder is reached through a link: SQLite names the store of
    a project by its real path, and the service by the path it was given."""
    return str(Path(directory).resolve())


def silence_round(project):
    """One look in each round of the follow-up loop (``live_copies.retry_waiting``), beside that of the settings
    (``pass_stops.settings_round``) and by the same rule: what one round finds can be a moment, and holds what is asked
    just then; from the second round in a row the watch is lost. True: that begins or ends now."""
    from . import store

    directory = store.v2_dir(project)
    key = _folder_key(directory)
    try:
        speaks = drift_gate.looking(drift_gate.read(directory))
    except sqlite3.Error:
        speaks = False
    before = _silent.pop(key, 0)
    if not speaks:
        _silent[key] = before + 1
    return (before < 2) == (_silent.get(key, 0) > 1)


def momentary(state, code):
    """Is ``code``, why a pass is a re-check now, only that the watch cannot say anything at this moment: its first look
    of this run is not done, the last one is a little too old, or it raised? Every question asked now is answered on the
    strict side then, but what was given stays as it is (no file leaves its folder, no receiver gets a correction), like
    for settings that cannot be read for one round. From the second round on the watch is lost, and every exit follows
    (``silence_round``). Ask ``pass_stops.Stops.momentary``, which also knows what else ends the pass."""
    if code != FAILED or _ENDED.is_set() or holds(state) is None or getattr(state, "directory", None) is None:
        return False
    return _silent.get(_folder_key(state.directory), 0) < 2


def blind(state, model_id):
    """Whether the watch cannot say anything about this model just now, for the project's status."""
    try:
        facts = _facts(state)
    except sqlite3.Error:
        return True
    return bool(_ENDED.is_set() or holds(state) is None or _failed(facts)
                or facts and facts["look"] and not drift_gate.looking(facts))


def intake(model_id, stream, seen):
    """What a record keeps of its photo's arrival: the model, the input, and what ``arrival`` read then. Whoever hands
    the pass on later asks with this (``closed_since_intake``) and never reads the arrival again."""
    return dict(modelId=model_id, input=stream, driftSeen=seen)


def closed_since_intake(state, record, *, ledger=None, gate=None):
    """The reason why the pass of a stored record may not be handed on now, or None. A record that does not say how its
    photo came in cannot tell what happened since: its pass is not handed on."""
    from .field_evidence import DRIFT_HOLD
    kept = record.get("intake")
    if not isinstance(kept, dict) or not kept.get("input") or kept.get("modelId") != record.get("modelId"):
        return DRIFT_HOLD
    if held(state, kept["modelId"]):
        return DRIFT_HOLD
    # What keeps the input closed now says more than a hold that has ended.
    return unwatched(state, kept["modelId"], kept["input"], ledger=ledger, gate=gate) or (
        DRIFT_HOLD if hold_since_arrival(state, kept["modelId"], kept.get("driftSeen")) else None)


def closed(state, model_id, stream, seen, *, ledger=None, gate=None):
    """The reason a photo that arrived when the holds were ``seen`` may not pass by itself on this input, or None."""
    from .field_evidence import DRIFT_HOLD
    if hold_since_arrival(state, model_id, seen):
        return DRIFT_HOLD
    return unwatched(state, model_id, stream, ledger=ledger, gate=gate)


def repeated(rows, again):
    """``rows``, and right after each one whatever it left in ``again``."""
    for row in rows:
        yield row
        while again:
            yield again.pop()


def restarted(state, model_id):
    """Whether the window began again because what was confirmed is lost, and no person has decided since."""
    events = [event for event in history(state) if event.get("modelId") == model_id
              and event.get("event") in ("released", "restarted")]
    from .designation import history as designations
    latest = max((entry.get("at") or "" for entry in designations(state) if entry.get("modelId") == model_id), default="")
    return bool(events and events[-1]["event"] == "restarted" and events[-1]["at"] > latest)


def unwatched_text(state, model_id):
    from .decision_reasons import MESSAGES
    code = unwatched(state, model_id, ANY_INPUT)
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


def hold_since_arrival(state, model_id, seen):
    """Whether a hold stood at any moment from a photo's arrival (``seen``, what ``arrival`` read then) until now.

    No clock takes part: a hold placed in between raised the number even when it was released since, whatever the
    time says and however long the history is. Where either reading is missing or unreadable the answer is yes."""
    if held(state, model_id):
        return True
    number = holds(state)
    return (not isinstance(seen, dict) or number is None or "held" not in seen
            or type(seen.get("holds")) is not int or seen["holds"] != number or model_id is not None and seen.get("held") == model_id)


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
    from . import approval_revision
    rows = history(state)
    if len(rows) == HISTORY_LIMIT:
        approval_revision.keep_displaced(rows, event)
    state[HISTORY] = [*rows, dict(at=now_iso(), **event)][-HISTORY_LIMIT:]


def since(state, model_id):
    """The window starts at the model's designation, after the last acknowledged hold for it, or where it had to start
    again (a restore, a lost ledger)."""
    from .designation import history as designations
    start = None
    for entry in designations(state):
        if entry.get("modelId") == model_id:
            start = entry.get("at")
    for event in history(state):
        if event.get("modelId") == model_id and event.get("event") in ("released", "restarted"):
            if start is None or (event.get("at") or "") > start:
                start = event["at"]
    return start


def beginning(state, model_id):
    """Where the window starts: after the last record written before the model's designation or last released hold
    (``seq``, the order of the records, which no clock changes). A project of an earlier version has only the time."""
    begun = state.get(START) or {}
    return dict(seq=begun.get("seq") if begun.get("modelId") == model_id else None, at=since(state, model_id))


def _begin(state, model_id, position):
    if holds(state) is None:
        state[HOLDS] = _next_number(state)
    state.setdefault(HOLDS, 0)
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
UNKNOWN = "unknown"    # an input nobody can name for certain: it confirms nothing and is never confirmed
_STREAM = ("(case json_extract({0},'$.source') when 'api' then 'line:'||coalesce(json_extract({0},'$.lineKey.id'),'') "
           "when 'watch' then 'watch' else 'run' end)")
# One that names no model (``stored_values.NO_MODEL``) could be any model's: it is kept without one.
_MODEL = (f"(case when json_type({{0}},'$.modelId') is 'text' and length(json_extract({{0}},'$.modelId')) "
          f"between 1 and {MAX_TEXT} then json_extract({{0}},'$.modelId') end)")


def stream_of(item):
    """The input a ledger record came from by itself (the same rule as ``_STREAM``). The record of an inspection does
    not say which registered folder it read: ``input_of`` does, and ``note`` keeps it."""
    if item.get("source") == "api":
        key = (item.get("lineKey") or {}).get("id")
        return LINE + ("" if key is None else str(key))
    return LIVE if item.get("source") == LIVE else RUN


def input_of(recipe):
    """The input of an inspection. A registered folder is one input whether it is watched or inspected once, and it is
    known by its registration, not by its name."""
    if recipe.get("folder"):
        return FOLDER + str(recipe["folderId"]) if recipe.get("folderId") else UNKNOWN
    return LIVE if recipe.get("watch") else RUN


def ledger_schema(db):
    """Every ledger has an identity of its own from its first use on, so one put in its place is recognized."""
    db.execute("create table if not exists mes.ledger_identity(one integer primary key check(one=1), id text not null)")
    if not db.execute("select 1 from mes.ledger_identity").fetchone():
        callers = db.in_transaction
        db.execute("insert or ignore into mes.ledger_identity(one,id) values(1,?)", (uuid.uuid4().hex,))
        if db.in_transaction and not callers:
            db.commit()   # the insert opened it: the caller begins its own
    # One row per execution of the bulk recall, written with the records it sent back (recheck).
    db.execute("""create table if not exists mes.drift_recalls(id text primary key, process text not null,
        hold text, model text, actor text, at text not null, sent integer not null default 0,
        unsent integer not null default 0, state text, noted integer not null default 0)""")


def ledger_state(directory, db=None):
    """``(identity, number of the last record)`` of the project's ledger, or None where there is none."""
    from . import decision_records
    if isinstance(db, LedgerSeen):
        return db.now
    if db is None:
        path = directory / decision_records.FILE
        if not path.is_file():
            return None
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)) as own:
            own.execute("begin")   # the first read takes the snapshot for the identity and sequence together
            return _ledger_state(own, "main")
    return _ledger_state(db, "mes")


class LedgerSeen:
    """In the place of the connection (``ledger``), for an answer that goes on after its reading of the ledger was closed: the
    ledger as that reading had it. A look that ends meanwhile has read more records than the answer, and the ledger lost none
    by that: when it was whole at the time of the reading, only its identity is asked later."""

    def __init__(self, state, db):
        self.now, self.whole = ledger_state(None, db), False
        try:
            look = (_facts(state) or {}).get("look")
        except sqlite3.Error:
            return   # ``unwatched`` meets the same and says so
        self.whole = bool(look and self.now and _same_ledger(look, self.now))

    def same(self, look):
        return look["ledger"] == self.now[0] if self.whole else _same_ledger(look, self.now)


def _ledger_state(db, schema):
    tables = {row[0] for row in record_wait.first(db,
        f"select name from {schema}.sqlite_master where name in ('ledger_identity','drift_order')")}
    if "ledger_identity" not in tables:
        return None
    identity = db.execute(f"select id from {schema}.ledger_identity").fetchone()
    last = db.execute(f"select max(seq) from {schema}.drift_order").fetchone()[0] if "drift_order" in tables else 0
    return (identity[0], last or 0) if identity else None


def _same_ledger(look, now):
    """Whether the ledger is the one the last look read and has every record it had then."""
    return look["ledger"] is None and now is None or now is not None and look["ledger"] == now[0] and now[1] >= look["seq"]


def _numbered(db):
    return db.execute("""select count(*)=4 from mes.sqlite_master where name in
        ('drift_order','drift_order_input','drift_note','drift_order_record')""").fetchone()[0]


_numbering = {}   # project folder -> the lock of the one thread that numbers its earlier records


def number(directory):
    """``ordered`` as a work of its own: the comparison of a start, a look of the watch and an inspection do it before
    they begin. The older records are prepared before one atomic publication per ledger."""
    from . import decision_records
    if not (directory / decision_records.FILE).is_file():
        return
    with _SEEN_LOCK:
        lock = _numbering.setdefault(str(directory), threading.Lock())
    with decision_records.connection(directory) as db:
        if _numbered(db):
            return
        if not db.execute("select 1 from mes.decisions limit 1").fetchone():
            return ordered(db, directory)   # nothing to number: no request is refused for the moment this takes
    with lock, decision_records.connection(directory) as db:
        ordered(db, directory)


def numbering(directory, *, line=False, wait=True):
    """Are the earlier records being numbered right now? A request waits for the end as it waits for the comparison of a
    start (``carried``), and is then told that the ledger is in use. Nothing waits on the event loop."""
    from . import carried
    lock = _numbering.get(str(directory))
    if lock is None or not lock.locked():
        return False
    try:
        asyncio.get_running_loop()
        wait = False
    except RuntimeError:
        pass
    if not wait or not lock.acquire(timeout=min(carried.START_WAIT_SECONDS, carried.LINE_WAIT_SECONDS)
                                    if line else carried.START_WAIT_SECONDS):
        return True
    lock.release()
    return False


def _number_later(directory):
    def work():
        try:
            number(directory)
        except Exception:
            logger.exception("The records of project %s could not be numbered; the next look tries again",
                             directory.parent.name)
    lock = _numbering.get(str(directory))
    if lock is None or not lock.locked():
        threading.Thread(target=work, name="DriftNumbering", daemon=True).start()


class Unnumbered(sqlite3.OperationalError):
    """The ledger is in use (``record_wait.busy``): its earlier records are being numbered."""


def _need_order(db, directory):
    """For everybody who only uses the numbers: a request of the line, a page, a person's decision. An empty ledger is
    prepared on the spot. Records of an earlier version are never numbered in here: a thread of its own does that, and
    who came too early gets the answer for a ledger in use. In a transaction nothing waits: that thread needs the ledger."""
    if _numbered(db):
        return
    if not db.execute("select 1 from mes.decisions limit 1").fetchone():
        return ordered(db, directory)
    _number_later(directory)
    if not db.in_transaction:
        from . import carried
        until = time.monotonic() + carried.START_WAIT_SECONDS
        while time.monotonic() < until:
            time.sleep(.02)
            if _numbered(db):
                return
    raise Unnumbered("database is locked: its earlier records are being numbered")


def _prepare_order(db, directory, *, pages):
    """Keep only the fields to publish. Each page releases its read of the ledger before the next one."""
    db.execute("drop table if exists temp.earlier_order")
    db.execute("create temp table earlier_order(n integer primary key, id, at, model, stream, run)")
    after = None
    while True:
        # Read by physical row in bounded groups. Sort the small projection, not the JSON records.
        where, values = ("", ()) if after is None else ("where rowid>?", (after,))
        db.execute(f"""insert into temp.earlier_order
            select n,id,at,{_MODEL.format('body')},{_STREAM.format('body')},
                case when id like '%-%' and json_extract(body,'$.source') in ('run','watch') then substr(id,1,32) end
            from (select rowid as n,id,at,case when json_valid(body) then body end as body
                  from mes.decisions {where} order by rowid limit 2048 offset 0)""", values)
        if pages:
            db.commit()   # only private rows, never a caller's transaction
        last = db.execute("select max(n) from temp.earlier_order").fetchone()[0]
        if last == after:
            break
        after = last
    runs = db.execute("select distinct run from temp.earlier_order where run is not null").fetchall()
    if runs:
        db.execute("create index temp.earlier_id on earlier_order(id)")
    changes = None
    for run, in runs:
        if not re.fullmatch(r"[0-9a-f]{32}", run):
            continue
        folder = _folder(directory, run)
        if folder == "":
            continue
        # An inspection that cannot be read may have been one of a folder: its photos count for no input.
        stream = None
        if folder:
            from . import inspection_folders
            changes = inspection_folders.registrations(directory) if changes is None else changes
            found = _registered(changes, folder, (_receipt(directory, run) or {}).get("createdAt"))
            stream = found and FOLDER + found
        db.execute("update temp.earlier_order set stream=? where id>=? and id<?", (stream, run + "-", run + "."))
    db.execute("create index temp.earlier_time on earlier_order(at,id)")
    if pages:
        db.commit()


def ordered(db, directory):
    """Make sure the ledger numbers its records in the order they are first written (``drift_order.seq``).

    A trigger does it in the transaction of the record itself, so no writer can leave one out, and correcting a
    record later does not move it. Records of an earlier version are numbered once, in the order of their times; what
    is numbered already keeps its number, its input and its mark. Each part is looked at by itself: a ledger that
    lost one of them (a partial restore) gets that one back and the records written meanwhile their number."""
    if _numbered(db):
        return
    if db.in_transaction:
        _prepare_order(db, directory, pages=False)
    else:
        # Only publish a projection of one unchanged ledger. data_version is compared on the same
        # connection, once before any page and again after excluding all other writers.
        for attempt in range(2):
            version = record_wait.first(db, "pragma mes.data_version").fetchone()
            _prepare_order(db, directory, pages=True)
            record_wait.first(db, "begin immediate")
            if _numbered(db):   # another connection did it while this one waited
                db.rollback()
                db.execute("drop table temp.earlier_order")
                return
            if db.execute("pragma mes.data_version").fetchone() == version:
                break
            if not attempt:
                db.rollback()
        else:
            # Continuous external edits: take one stable reading under the reservation, never
            # discard a concurrent insertion or starve the start of the inspection.
            _prepare_order(db, directory, pages=False)
    db.execute("create table if not exists mes.drift_order(seq integer primary key autoincrement, id text not null unique, "
               "model text, stream text, aside integer not null default 0)")
    db.execute("create index if not exists mes.drift_order_input on drift_order(model,stream,seq)")
    db.execute("create table if not exists mes.drift_note(id text primary key, stream text, aside integer not null default 0)")
    db.execute("""insert or ignore into mes.drift_order(id,model,stream)
        select id,model,stream from temp.earlier_order
        where id not in (select id from mes.drift_order) order by at,id""")
    db.execute("drop table temp.earlier_order")
    readable = "(case when json_valid(new.body) then new.body end)"   # a damaged record is numbered too, not refused
    db.execute(f"""create trigger if not exists mes.drift_order_record after insert on decisions
        when not exists(select 1 from drift_order where id=new.id) begin
        insert into drift_order(id,model,stream,aside) values(new.id,{_MODEL.format(readable)},
            case when exists(select 1 from drift_note where id=new.id) then (select stream from drift_note where id=new.id)
                 else {_STREAM.format(readable)} end,
            coalesce((select aside from drift_note where id=new.id),0));
        delete from drift_note where id=new.id; end""")


def _receipt(directory, run):
    """What an inspection was started with, or None when that cannot be read any more."""
    from . import inspection
    path = inspection.home(dict(project_dir=str(directory.parent))) / run / "run.sqlite"
    if path.is_symlink() or not path.is_file():
        return None
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0)) as db:
            spec = json.loads(db.execute("select spec from run").fetchone()[0])
    except (sqlite3.Error, TypeError, ValueError):
        return None
    return spec if isinstance(spec, dict) else None


def _folder(directory, run):
    """The name of the folder an inspection read, "" when it read none, None when nobody can tell any more."""
    spec = _receipt(directory, run)
    return None if spec is None else str(spec.get("folder") or "")


def _registered(changes, name, at):
    """The registration that had this name at that time, from the registry's own record of its changes."""
    try:
        moment = datetime.fromisoformat(at).timestamp()
    except (TypeError, ValueError):
        return None
    names = {}
    for changed, identifier, now in changes:
        if changed > moment:
            break
        names[identifier] = now
    return next((identifier for identifier, now in names.items() if now == name), None)


def note(db, directory, identifier, *, stream=None, aside=False):
    """Before a record is written, in its transaction: the input its photo came from when the record itself does not
    say, and whether the photo is set aside because it arrived under a hold that has ended since (it says nothing
    about the photos after the release)."""
    _need_order(db, directory)
    db.execute("insert or replace into mes.drift_note(id,stream,aside) values(?,?,?)",
               (identifier, None if stream == UNKNOWN else stream, int(aside)))


def note_again(db, directory, identifier, recipe):
    """The record of an inspected photo is written from the inspection. Without one of its own in this ledger, and
    without the note of a judgement made just now, it is an old photo written again (a ledger built anew): it keeps
    its input and says nothing about the photos of today."""
    _need_order(db, directory)
    if not db.execute("select 1 from mes.drift_order where id=:id union all select 1 from mes.drift_note where id=:id",
                      dict(id=identifier)).fetchone():
        note(db, directory, identifier, stream=input_of(recipe), aside=True)


def position(directory):
    """The number of the last record written so far."""
    from . import decision_records
    if not (directory / decision_records.FILE).is_file():
        return 0
    with decision_records.connection(directory) as db:
        _need_order(db, directory)
        return db.execute("select coalesce(max(seq),0) from mes.drift_order").fetchone()[0]


def streams(directory, model_id):
    """Every input the model has judged photos on, by one index step per input."""
    from . import decision_records
    if not (directory / decision_records.FILE).is_file():
        return []
    with decision_records.connection(directory) as db:
        _need_order(db, directory)
        return [row[0] for row in db.execute(
            "with recursive s(k) as (select min(stream) from mes.drift_order where model=:m union all "
            "select (select min(stream) from mes.drift_order where model=:m and stream>s.k) from s "
            "where s.k is not null) select k from s where k is not null", dict(m=model_id))]


_named = set()   # the records named in the log by this process


def _as_record(identifier, body):
    """The ledger record in ``body``, or None when the watch cannot read what it needs of it. Such a record is named once
    in the log and counts as a photo without a judgement: a few change nothing, many close the input (``in_range``), and
    every other record is read. Its own pass is held at the exits (``pass_stops``)."""
    from . import decision_records, field_evidence, record_recovery, stored_values
    row = record_recovery.readable(body)
    try:
        row = row and stored_values.record(row)
        if (row and stored_values.named(row) and not stored_values.marks(row) and row["decisionId"] == identifier and all(
                row.get(key) is None or isinstance(row[key], dict)
                for key in ("inputStats", "policy", "lineKey"))
                and (row.get("fieldAssignment") is None or field_evidence.assigned(row))
                and isinstance(row.get("receivedAt", 0.), (int, float, type(None)))
                and isinstance(field_evidence.assigned(row).get("receivedAt", 0.), (int, float, type(None)))
                and datetime.fromisoformat(row["time"])):
            return row
    except decision_records.ODD:
        pass
    if identifier not in _named and len(_named) < decision_records.NAMED:
        _named.add(identifier)
        logger.warning("The drift watch cannot read the decision record %s; it counts as a photo without a judgement",
                       identifier)
    return None


def window(directory, model_id, start, size=WINDOW, stream=None):
    return _window(directory, model_id, start, size, stream)[0]


def _window(directory, model_id, start, size=WINDOW, stream=None):
    """The last ``size`` scored photos in the order they were recorded (newest first), how many photos without a
    judgement lie among them, and the time of the newest record.

    ``start``: ``beginning``, or a time (a project of an earlier version). ``stream``: only this input."""
    from . import decision_records, field_evidence
    if not (directory / decision_records.FILE).is_file():
        return [], 0, None
    start = start if isinstance(start, dict) else dict(seq=None, at=start)
    boundary = datetime.fromisoformat(start["at"]).timestamp() if start["seq"] is None and start["at"] else None
    rows, modes, skipped, latest = [], {}, 0, None
    with decision_records.connection(directory) as db:
        _need_order(db, directory)
        # The records of the model, and those that name none, each newest first and read only as far as the window goes.
        # Closed before the connection: a reading broken off at a full window would keep the ledger locked behind it.
        with closing(heapq.merge(*(db.execute(
            "select o.seq,o.id,d.body from mes.drift_order o cross join mes.decisions d on d.id=o.id "
            f"where o.model {named} {'' if stream is None else 'and o.stream=:stream '}and o.seq>:first and o.aside=0 "
            "and case when json_valid(d.body) then coalesce(json_extract(d.body,'$.trial'),0)=0 "
            "and json_extract(d.body,'$.verdict') is not '건너뜀' "
            "and coalesce(json_extract(d.body,'$.sorting'),0)=0 else 1 end order by o.seq desc",
            dict(model=model_id, stream=stream, first=start["seq"] or 0)) for named in ("=:model", "is null")),
                                 key=lambda row: -row[0])) as cursor:
            for seq, identifier, body in cursor:
                row = _as_record(identifier, body)
                if row is None:
                    skipped += 1
                    continue
                if boundary is not None:
                    received = row.get("receivedAt", field_evidence.assigned(row).get("receivedAt"))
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
    start, directory, results, names = beginning(state, model), store.v2_dir(project), {}, None
    for stream in streams(directory, model):
        rows, skipped, latest = _window(directory, model, start, stream=stream)
        if rows or skipped:
            if stream.startswith(FOLDER) and names is None:
                from . import inspection_folders
                names = {identifier: name for _, identifier, name in inspection_folders.registrations(directory) if name}
            results[stream] = dict(assess(reference, rows, project["task"]), unscored=skipped, input=stream, latest=latest,
                                   name=_name(stream, rows, names), rows=rows)
    return model, reference, results


def _name(stream, rows, names):
    """What a person calls this input: the folder's name (the last one, if it is not registered any more), or the name
    the line key had."""
    if stream.startswith(FOLDER):
        return names.get(stream[len(FOLDER):])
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
# project folder -> (state of its files, number of the look, when it was renewed, until when it rests at most): nothing was found
# to do for this state (``_still``)
_REST = {}
LOOK_AGAIN = 60., 120.   # seconds, drawn for each rest, as ``shared_cards.CHECK_AGAIN``: so that they do not all end at once
_SEEN_LOCK = threading.Lock()
THROTTLE = 2.  # seconds between two looks at one project from the background loop


def _signature(directory, state):
    """What a look depends on. The same as last time: nothing was recorded or changed since."""
    from . import decision_records
    newest = None
    if (directory / decision_records.FILE).is_file():
        with decision_records.connection(directory) as db:
            newest = db.execute("select max(rowid) from mes.decisions").fetchone()[0]
    keys = (state.get("activeModelId"), (state.get(REFERENCE) or {}).get("builtAt"), json.dumps(state.get(HOLD)),
            json.dumps(settings(state)), len(history(state)), len(state.get("designationHistory") or []), holds(state),
            json.dumps(state.get(START)))
    return newest, keys


def input_name(key, name=None):
    if key == RUN:
        return "올린 사진"
    if key == LIVE:
        return "실시간 검사"
    if key.startswith(FOLDER):
        return f"폴더 {name}" if name else "등록한 폴더"
    return f"라인 {name}" if name else "라인"


def _summary(measure, n, source=None):
    """One plain Korean sentence for the alert mail and webhook (the screen composes its own)."""
    names = dict(score="모델 점수 분포", brightness="밝기", contrast="대비", sharpness="선명도", pixels="사진 크기",
                 reviewRate="재검 후보 비율", rejectRate="불합격 후보 비율")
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


def _alert(directory, notice):
    from . import alert_mail, decision_records
    body = dict(notice)
    measure, source = body.pop("measure"), body.pop("inputSource")
    where = body.get("inputName")
    if measure:
        body["message"] = (f"{where}: " if where else "") + _summary(measure, body["photos"], source)
    with decision_records.connection(directory) as db:
        db.execute(f"pragma busy_timeout={int(LOCK_WAIT * 1000)}")
        db.execute("begin immediate")
        # Retrying a crash between the queue commit and removing the intent must not send twice.
        db.execute("create table if not exists mes.drift_queued(id text primary key)")
        if db.execute("insert or ignore into mes.drift_queued values(?)", (body["eventId"],)).rowcount:
            db.execute("insert into mes.outbox(body) select ? where exists(select 1 from mes.hook)", (json.dumps(body),))
            alert_mail.enqueue(db, body)


def _flush(directory, project, notices):
    """Queue what a look has to tell. A notice stays stored until it is queued and taken off the list, so a busy ledger or
    project only makes it wait for the next look: no other project waits for it."""
    if not notices:
        return
    try:
        for body in notices:
            _alert(directory, body)
        with _meta(project) as (db, fresh):
            fresh[PENDING] = [b for b in fresh.get(PENDING, []) if b not in notices]
            db.execute("update meta set body=? where id=1", (json.dumps(fresh),))
    except Busy:
        pass
    except sqlite3.OperationalError:
        logger.warning("Drift watch notice waits for the next look", exc_info=True)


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


def _measured(results):
    return {key: r for key, r in results.items() if r["photos"] >= MIN_WINDOW and r["level"] is not None}


def _reached(state, results):
    """The inputs whose change calls for a hold, the most changed one first."""
    threshold = hold_level(state)
    return [] if threshold is None else sorted((r for r in _measured(results).values() if r["level"] >= threshold),
                                               key=lambda r: (-r["level"], -r["photos"]))


def _change(project, model, state, reference, reached):
    """Everything the hold needs, in a form that can be stored: a later look may see other photos."""
    threshold, first = hold_level(state), reached[0]
    causes = [_cause(result, threshold, reference, project["task"]) for result in reached]
    return dict(hold=dict(level=first["level"], measures=causes[0]["measures"], holdAt=settings(state)["holdAt"],
                          photos=first["photos"], inputs=causes),
                notice=_notice(project, model, "held", first, reference))


def _notice(project, model, state, result, reference):
    top = _top(result)
    return dict(eventId=uuid.uuid4().hex, type="drift_watch", project=project["id"], modelId=model, state=state,
                level=result["level"], time=now_iso(), photos=result["photos"], input=result["input"],
                inputName=input_name(result["input"], result["name"]),
                measure={k: v for k, v in top.items() if k != "chart"} if top else None,
                inputSource=reference.get("inputSource"))


def _hold(fresh, model, change):
    """The change the watch found becomes the hold."""
    hold = change["hold"]
    place(fresh, model, **hold)
    cause = (hold["inputs"] or [{}])[0]
    _record(fresh, event="placed", modelId=model, level=hold["level"], measures=hold["measures"], input=cause.get("key"),
            inputName=cause.get("name"), **({"cause": hold["cause"]} if hold.get("cause") else {}))
    fresh.setdefault(PENDING, []).append(change["notice"])


def _unreadable(project, model):
    """The number of holds cannot be read: nobody can tell which photos arrived under a hold. That is a hold."""
    return dict(hold=dict(level=2, measures=[], photos=None, inputs=[], cause="number"),
                notice=dict(eventId=uuid.uuid4().hex, type="drift_watch", project=project["id"], modelId=model, state="held",
                            level=2, time=now_iso(), photos=0, input=None, inputName=None, measure=None, inputSource=None,
                            message="변화 감지의 보류 번호를 읽을 수 없어 자동 합격을 보류했습니다. 관리 담당자가 원인을 "
                                    "확인해야 합니다. 합격 후보는 사람이 확인합니다."))


def _start_again(directory, project, model, lost):
    """Everything confirmed so far is void (a restore, another ledger): the windows begin after the last record there
    is now, like after a release."""
    last = position(directory)
    with _meta(project) as (db, fresh):
        if model and fresh.get("activeModelId") == model:
            _begin(fresh, model, last)
            fresh.pop(WATCH, None)
            _record(fresh, event="restarted", modelId=model, cause=lost["cause"], backupAt=lost["at"])
            db.execute("update meta set body=? where id=1", (json.dumps(fresh),))
    drift_gate.recovered(directory)


def _known(directory, model):
    """What is stored about the inputs. A store or a ledger that is not the one the last look read is reported there
    first, so nothing passes on what it said."""
    try:
        facts = drift_gate.read(directory)
    except sqlite3.OperationalError:
        raise
    except sqlite3.DatabaseError:
        drift_gate.lose(directory, "store")
        facts = drift_gate.read(directory)
    here = ledger_state(directory)
    if facts and facts["look"] and facts["look"]["ledger"] and not _same_ledger(facts["look"], here):
        drift_gate.lose(directory, "ledger")
        facts = drift_gate.read(directory)
    return facts, here


def _still(directory, marks, begun):
    """Is the project as the last look left it, so that this look stands for now as well? Asked of the state of its files
    alone (``at_rest``): no file is opened and nothing is written for a project in which nothing happens. Whatever changes
    the settings, the ledger or the store of the watch makes the next look a whole one again, and so does the time
    (``LOOK_AGAIN``): a change that left the state of a file as it was is not overlooked for ever."""
    key = str(directory)
    with _SEEN_LOCK:
        last, rest = _SEEN.get(key), _REST.get(key)
        if not last or not rest or rest[0] != marks or begun >= rest[3] or not 0 <= begun - last[1] <= drift_gate.STALL:
            return False
        _SEEN[key] = last[0], begun
        renew = begun - rest[2] > drift_gate.STALL / 3
        if renew:
            _REST[key] = *rest[:2], begun, rest[3]
    if renew:
        drift_gate.refresh(directory, begun, rest[1])
    return True


def speaks(directory):
    """Does the last look at a project in which nothing happens speak for now? Asked without a file: ``_still`` renews it."""
    with _SEEN_LOCK:
        last, rest = _SEEN.get(str(directory)), _REST.get(str(directory))
    return bool(last and rest and time.monotonic() - last[1] <= drift_gate.STALL and not _ENDED.is_set())


def _due(directory):
    """For the loop: does this project need a worker now?"""
    begun = time.monotonic()
    with _SEEN_LOCK:
        last = _SEEN.get(str(directory))
    if last and begun - last[1] < THROTTLE:
        return False
    return not _still(directory, at_rest.records(directory), begun)


def tick(directory, *, force=False, stop=None):
    """Evaluate the operating model's window when new photos arrived; record changes, place holds, alert.
    ``stop``: the service's stop signal; nothing is written once it is set."""
    from . import decision_records, line_stops
    from .drift import model_state
    key, begun = str(directory), time.monotonic()
    with _SEEN_LOCK:
        last = _SEEN.get(key)
        if not force and last and begun - last[1] < THROTTLE:
            return None
    asked, marks = at_rest.now(), at_rest.records(directory)   # before anything is read: a write meanwhile makes the next look a whole one
    if not force and _still(directory, marks, begun):
        return None
    manifest = json.loads((directory.parent / "project.json").read_text(encoding="utf-8"))
    project = dict(id=manifest["id"], task=manifest["task"], project_dir=str(directory.parent))
    state, look = {}, None
    try:
        state = model_state(project)
        model = state.get("activeModelId")
        note_recalls_left(project)
        if (directory / decision_records.FILE).is_file():
            with decision_records.connection(directory):
                pass   # a ledger of an earlier version gets its identity: without one a loss would not start the window again
        facts, here = _known(directory, model)
        if facts is None and here is None and not (directory / decision_records.FILE).is_file():
            return None   # nobody decided anything here yet: nothing is written down (every input stays closed)
        if facts and facts["lost"] and here is not None:
            number(directory)
            _start_again(directory, project, model, facts["lost"])
            state = model_state(project)
            facts, here = _known(directory, model)
        number(directory)
        signature = _signature(directory, state)
        if (not force and last and last[0] == signature and not state.get(PENDING) and facts and not facts["lost"]
                and model not in facts["found"] and drift_gate.looking(facts)):
            number_of_look, renewed = facts["look"]["number"], facts["look"]["at"]
            if begun - renewed > drift_gate.STALL / 3:
                drift_gate.refresh(directory, begun, number_of_look)
                renewed = begun
            with _SEEN_LOCK:
                _SEEN[key] = (signature, begun)
                if at_rest.settled(marks, asked):
                    _REST[key] = marks, number_of_look, renewed, begun + random.uniform(*LOOK_AGAIN)
                else:
                    _REST.pop(key, None)
            return None
        look = drift_gate.number(directory)
        model, reference, results = evaluate_inputs(project, state)
        before, here = here, ledger_state(directory)
        if before and (here is None or here[0] != before[0] or here[1] < before[1]):
            return None   # the ledger was exchanged while it was read: the next round reports it (_known)
        reached = _reached(state, results)
        if reached and not held(state, model):
            # First of all, in a store nobody else keeps busy: from here on nothing passes until the hold is stored.
            drift_gate.find(directory, look, model, _standing(state, model),
                            _change(project, model, state, reference, reached))
    except Busy:
        _told(directory, project, state.get("activeModelId"))
        raise
    except Exception:
        with _SEEN_LOCK:
            _SEEN.pop(key, None)
            _REST.pop(key, None)
        try:
            drift_gate.fail(directory, look or drift_gate.number(directory), state.get("activeModelId"))
        except sqlite3.Error:
            logger.exception("Drift watch failure not stored; its inputs close when the last look is too old")
        raise
    ended = None
    try:
        found = drift_gate.read(directory)["found"].get(model) if model else None
        if stop is not None and stop.is_set():
            return None
        if not state.get(PENDING) and not found and not _take_up(
                copy.deepcopy({key: value for key, value in state.items() if key != "jobs"}), project, model, results, reference):
            # Nothing to store and nothing to tell: no lock is taken. Settings that change meanwhile make what is confirmed
            # below void by themselves (``_basis``).
            fresh, notices = state, []
        else:
            # A hold that has to wait for a line record stops that record already (line_stops).
            with line_stops.writing(project, bool(found) or holds(state) is None), _meta(project) as (db, fresh):
                if stop is not None and stop.is_set():
                    return None
                if (fresh.get("activeModelId") != state.get("activeModelId") or fresh.get(REFERENCE) != state.get(REFERENCE)
                        or beginning(fresh, model) != beginning(state, model) or fresh.get(HOLD) != state.get(HOLD)
                        or fresh.get(HOLDS) != state.get(HOLDS)):
                    return None
                # Whichever look found it, and whatever the photos since then look like. Without the same standing it has
                # been stored as a hold already, or its designation is over.
                found = drift_gate.read(directory)["found"].get(model) if model else None
                ended = found and found["basis"]
                if _take_up(fresh, project, model, results, reference, found):
                    db.execute("update meta set body=? where id=1", (json.dumps(fresh),))
                notices = fresh.get(PENDING, [])
        basis = _basis(fresh, model)
        # A record that says no judgement is still there: it fills the window without speaking for the input.
        full = {stream for stream, result in results.items() if result["photos"] + result["unscored"] >= WINDOW}
        clear = [] if not model or not reference or held(fresh, model) else [
            stream for stream, result in results.items()
            if in_range(result) or stream in full and stream in _kept(facts, model, basis)]
    except Busy:
        _told(directory, project, model)
        raise
    if ended:
        drift_gate.settle(directory, model, ended)
    drift_gate.finish(directory, look, model, begun, ledger=here, basis=basis, confirmed=clear, at=now_iso(),
                      full=full)
    with _SEEN_LOCK:
        _TOLD.pop(key, None)
        _SEEN[key] = (None if any(map(issues, results.values())) else signature, begun)
    _flush(directory, project, notices)
    return headline(results, state)


_TOLD = {}   # project folder -> since when it does not answer (monotonic), or None once that was told


def _told(directory, project, model):
    """Say once per standstill which project is not being watched. The ledger may be just as busy, so another thread
    waits for it, not the loop."""
    key, now = str(directory), time.monotonic()
    with _SEEN_LOCK:
        since = _TOLD.setdefault(key, now)
        if since is None or now - since < drift_gate.STALL:
            return
        _TOLD[key] = None
    logger.warning("Drift watch cannot reach project %s; its automatic passes are held", project["id"])
    notice = dict(eventId=uuid.uuid4().hex, type="drift_watch", project=project["id"], modelId=model, state="unwatched",
                  level=None, time=now_iso(), photos=0, input=None, inputName=None, measure=None, inputSource=None,
                  message="변화 감지가 이 프로젝트를 감시하지 못하고 있습니다. 합격 후보는 사람이 확인합니다.")

    def send():
        for _ in range(120):   # the ledger answers within a minute, or the notice is given up
            try:
                return _alert(directory, notice)
            except sqlite3.OperationalError:
                time.sleep(LOCK_WAIT)
            except Exception:
                return logger.exception("Drift watch notice not queued")
        logger.warning("Drift watch notice not queued: the ledger did not answer")
    threading.Thread(target=send, name="DriftNotice", daemon=True).start()


_turns = threading.BoundedSemaphore(AT_ONCE)


@contextmanager
def _turn():
    """Many projects can become due at the same moment: a start, a restore, a change of the clock. Their looks then take
    turns, so that the pages of the service are answered meanwhile. Who waited for ``TURN_WAIT`` goes on without one."""
    had = _turns.acquire(timeout=TURN_WAIT)
    try:
        yield
    finally:
        if had:
            _turns.release()


START_WAIT = 30.   # a start waits this long for the first looks; a project without one stays closed and goes on


def dispatch(app):
    """Place holds from a loop of its own: neither an alert receiver that does not answer nor another project's
    damaged record may delay or end the watch (the alert loop in decision_records does both).

    Every project is looked at by itself: one that is slow or does not answer keeps its own worker, never another
    project. Returns an event that is set when every project had its first look, successful or not."""
    from . import decision_records
    _silent.clear()
    with _SEEN_LOCK:
        _REST.clear()
    stop, failing, busy, guard = app.state.inspection_shutdown, set(), set(), threading.Lock()
    looked, waiting, first = threading.Event(), set(), None   # the projects of the first round without a look yet
    _ENDED.clear()

    def look(directory):
        try:
            with _turn():
                tick(directory, stop=stop)
            failing.discard(directory)
        except Busy:
            pass   # looked at again on the next round
        except Exception:
            if directory not in failing:
                logger.exception("The drift watch cannot look at the project in %s: its automatic passes are held, and "
                                 "every other project is looked at", directory.parent.name)
            failing.add(directory)
        finally:
            with guard:
                busy.discard(directory)
                waiting.discard(directory)
                if first and not waiting:
                    looked.set()

    def rounds(pool):
        nonlocal first
        while True:
            try:
                ledgers = at_rest.ledgers(app.state.project_dir)
            except OSError:
                logger.exception("Drift watch cannot list the projects")
                ledgers = []
            for directory in ledgers:
                if stop.is_set():
                    return
                if not _due(directory) or at_rest.linked(directory):
                    continue
                with guard:
                    if directory in busy:
                        continue
                    busy.add(directory)
                    if first is None:
                        waiting.add(directory)
                pool.submit(look, directory)
            with guard:
                first = True
                if not waiting:
                    looked.set()
            if stop.wait(.5):
                return

    def loop():
        # Threads are made only when none is idle, so a service whose projects all answer runs a few of them.
        pool = ThreadPoolExecutor(WORKERS, initializer=lambda: setattr(threading.current_thread(), "name", "DriftWatch"))
        try:
            rounds(pool)
        except BaseException:
            _ENDED.set()   # nothing places a hold any more: nothing passes by itself (unwatched)
            raise
        finally:
            looked.set()
            pool.shutdown()

    thread = threading.Thread(target=loop, name="DriftWatch", daemon=True)
    thread.start()
    decision_records.background(app, thread)
    return looked


def _take_up(fresh, project, model, results, reference, found=None):
    """Put into the project's state what this look says. ``found``: a change that is not stored as a hold yet. Returns
    whether that changed the state."""
    changed = False
    if found and found["basis"] == _standing(fresh, model) and not held(fresh, model) and hold_level(fresh) is not None:
        _hold(fresh, model, found)
        changed = True
    if model and holds(fresh) is None:
        if held(fresh, model):
            fresh[HOLDS] = _next_number(fresh)
        else:
            _hold(fresh, model, _unreadable(project, model))
        changed = True
    measured = _measured(results)
    if model and measured:
        return _apply(fresh, project, model, measured, reference, placed=changed) or changed
    return fresh.pop(WATCH, None) is not None or changed


def _apply(fresh, project, model, results, reference, placed=False):
    """Record what each input shows now and alert on a change. ``placed``: a hold was stored in this same write and
    tells it already."""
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
            alerts.append(result)
    changed = inputs != (known or {})
    if not inputs:
        changed = fresh.pop(WATCH, None) is not None
    elif changed or known is None:
        lead = max(inputs.values(), key=lambda i: i["level"])
        fresh[WATCH] = dict(modelId=model, level=lead["level"], changedAt=lead["changedAt"], photos=lead["photos"],
                            inputs=inputs)
    if held(fresh, model) and fresh[HOLD].get("inputs"):
        # Another input changed while the hold stands: the screen names it too.
        named = {cause["key"] for cause in fresh[HOLD]["inputs"]}
        more = [_cause(result, hold_level(fresh), reference, project["task"]) for result in _reached(fresh, results)
                if result["input"] not in named]
        if more:
            fresh[HOLD] = dict(fresh[HOLD], inputs=[*fresh[HOLD]["inputs"], *more])
            changed = True
    if alerts and not placed:
        fresh.setdefault(PENDING, []).extend(_notice(project, model, "caution", result, reference) for result in alerts)
    return changed


def in_range(result):
    """A full window in which everything that can be compared was compared and lies within the evaluation photos."""
    measures = [m for m in result["measures"] if m.get("reason") != "reference_small"]
    photos = result["photos"]
    return (photos >= WINDOW and bool(measures) and result.get("unscored", 0) < tolerated(photos)
            and all(m["level"] == 0 and photos - m["n"] < tolerated(photos) for m in measures))


def _cause(result, threshold, reference, task):
    measures = [m["key"] for m in result["measures"] if m["level"] and m["level"] >= threshold]
    first, estimated = change_start(reference, result["rows"], measures, task) if result.get("rows") else (None, False)
    return dict(key=result["input"], name=result["name"], measures=measures,
                startedAt=first and first.get("time"), startedSeq=first and first["seq"], estimated=estimated)


# ---------------------------------------------------------------- passes that left before the hold

def earlier_passes(project, state):
    """The operating model's own passes since the change appears to have begun, on the inputs that caused the standing
    hold (newest first): ``(ledger record, whether it can still be sent to a person)``. The photo of a deleted
    inspection cannot, nor one whose inspection does not open: that one is named, and every other pass is listed. A pass a
    person gave or that repeats a person's decision is not the model's own."""
    from . import decision_records, inspection, store, unstarted
    hold, directory = state.get(HOLD) or {}, store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        return []
    gone, found, modes, open_runs = inspection.deleted_run_ids(state), [], {}, {}

    def opens(run):
        if run not in open_runs:
            root = inspection.home(project) / run
            if exc := unstarted.does_not_open(root):
                unstarted.inspection_unreadable(project, run, exc)
            open_runs[run] = exc is None and store.run_file(root)
        return open_runs[run]

    with decision_records.connection(directory) as db:
        _need_order(db, directory)
        for cause in hold.get("inputs") or ():
            if not cause.get("startedSeq"):
                continue
            for identifier, body in db.execute(
                    "select o.id,d.body from mes.drift_order o cross join mes.decisions d on d.id=o.id "
                    "where o.model=? and o.stream=? and o.seq>=? and case when json_valid(d.body) then "
                    "json_extract(body,'$.verdict')='합격' and json_extract(body,'$.humanVerdict') is null "
                    "and json_extract(body,'$.carriedDecision') is null "
                    "and json_extract(body,'$.decisionSourceRun') is null "
                    "and coalesce(json_extract(body,'$.trial'),0)=0 and coalesce(json_extract(body,'$.sorting'),0)=0 end "
                    "order by o.seq desc", (hold["modelId"], cause["key"], cause["startedSeq"])):
                row = _as_record(identifier, body)
                if row is None:   # a pass that nobody can send anywhere is counted like that of a deleted inspection
                    found.append((dict(decisionId=identifier, input=cause["key"], inputName=cause.get("name")), False))
                    continue
                decision_records.restore_sorting(row, directory, modes)
                if row.get("sorting"):
                    continue
                run, _, pid = row["decisionId"].rpartition("-")
                row.update(input=cause["key"], inputName=cause.get("name"))
                found.append((row, row.get("source") == "api" or bool(pid.isdigit() and run not in gone and opens(run))))
    return found


# ---------------------------------------------------------------- manager actions (called from drift.py routes)

RECALL_LINES = 100     # records sent back in one transaction: line records, or photos of one inspection


def recheck(project, request, expected):
    """Send the listed passes to a person, a group of records at a time, while ``expected`` still stands.

    Each photo goes through its own decision history (pass_recall, carried.withdraw), so stopping half way leaves
    every photo in one state or the other, and asking again goes on with the rest. Each execution has a row of its own
    (``drift_recalls``: who, when, which hold, how many), counted up in the transaction that sends the photos: one that
    was cut off has its row and its count too. Returns how many were sent."""
    from . import carried, decision_records, inspection, inspection_counts, live_copies, pass_recall, record_recovery, store
    actor = (getattr(request.state, "team_actor", None) or {}).get("username", "process-token")
    directory, now = store.v2_dir(project), store.metadata(project)[0]
    runs, lines, unsent = {}, [], 0
    for row, sendable in earlier_passes(project, now):
        if not sendable:
            unsent += 1
        elif row.get("source") == "api":
            lines.append(row["decisionId"])
        else:
            run, _, pid = row["decisionId"].rpartition("-")
            runs.setdefault(run, []).append(int(pid))
    entry = (uuid.uuid4().hex, drift_gate.RUN, expected, now.get("activeModelId"), actor, now_iso())

    def stands(state):
        return held(state, state.get("activeModelId")) and hold_id(state[HOLD]) == expected

    def count(db, sent=0, unsent=0, state=None):
        if warning := getattr(db, "correction_warning", None):
            request.state.correction_warning = warning
        if sent or unsent:
            db.execute("insert or ignore into mes.drift_recalls(id,process,hold,model,actor,at) values(?,?,?,?,?,?)", entry)
        db.execute("update mes.drift_recalls set sent=sent+?,unsent=unsent+?,state=? where id=?",
                   (sent, unsent, state, entry[0]))

    sent, outcome = 0, "interrupted"
    try:
        for run, photos in runs.items():
            root = inspection.home(project) / run
            inspection_counts.ensure(root)
            start = 0
            while start < len(photos):   # an inspection can hold tens of thousands
                with store.project_lock(project), inspection.connection(root) as db:
                    state = store.metadata(project)[0]
                    if not stands(state):
                        return sent
                    decision_records.begin_run_write(db, root)
                    done = 0
                    for pid in photos[start:start + RECALL_LINES]:
                        done += pass_recall.send_back(project, db, root, pid, pass_recall.RECHECK, actor, state=state)
                        start += 1
                        if hasattr(db, "withdraw_until"):
                            # Release the ledger after a folder visit. The next photo gets its own time to leave.
                            break
                    count(db, done)
                    db.commit()
                    if warning := getattr(db, "withdraw_warning", None):
                        request.state.withdraw_warning = warning
                sent += done
        for start in range(0, len(lines), RECALL_LINES):
            with store.project_lock(project), decision_records.connection(directory) as db:
                db.execute("begin immediate")
                if not stands(store.metadata(project)[0]):
                    return sent
                done = 0
                for identifier in lines[start:start + RECALL_LINES]:
                    row = db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()
                    item = record_recovery.readable(row[0]) if row else {}
                    if item is None:   # no pass any more, and the others are sent back
                        decision_records.unreadable_record(identifier)
                        unsent += 1
                        continue
                    if item.get("verdict") != "합격" or item.get("humanVerdict") or item.get("carriedDecision"):
                        continue  # a person or the line changed it since the list was read
                    # The record itself reaches the webhook and the CSV; one more notice per part would only repeat it.
                    carried.withdraw(db, project, item, pass_recall.RECHECK, alert=False)
                    done += 1
                count(db, done)
            sent += done
        outcome = "done"
    finally:
        with store.project_lock(project), decision_records.connection(directory) as db:
            count(db, unsent=unsent, state=outcome)
        try:
            note_recalls(project)
        except Busy:
            logger.warning("Recall row of project %s enters its history at the next round", project["id"])
        live_copies.settle(project)
    return sent


def note_recalls(project):
    """Bring the executions of the bulk recall into the project's history and access record, each exactly once.

    Called at the end of an execution and at every round of the watch: an execution whose process ended before it
    could say how it went is entered as interrupted, with what it had sent."""
    from types import SimpleNamespace
    from . import decision_records, store
    directory = store.v2_dir(project)
    with store.project_lock(project):
        with decision_records.connection(directory) as db:
            rows = db.execute("""select id,hold,actor,at,sent,unsent,state from mes.drift_recalls
                where noted=0 and (state is not null or process!=?) order by at,id""", (drift_gate.RUN,)).fetchall()
        if not rows:
            return
        with _meta(project) as (db, state):
            known = {entry.get("recallId") for entry in state.get("accessHistory") or ()}
            for ident, hold, actor, at, sent, unsent, outcome in rows:
                if ident not in known:
                    rechecked(state, SimpleNamespace(state=SimpleNamespace(team_actor=dict(username=actor))), sent, hold,
                              unsent=unsent, at=at, interrupted=outcome != "done", recall=ident)
            db.execute("update meta set body=? where id=1", (json.dumps(state),))
        with decision_records.connection(directory) as db:
            db.executemany("update mes.drift_recalls set noted=1,state=coalesce(state,'interrupted') where id=?",
                           ((row[0],) for row in rows))


def note_recalls_left(project):
    """The same at every round, without a write or a lock when there is nothing to enter (the usual case)."""
    from . import decision_records, store
    path = store.v2_dir(project) / decision_records.FILE
    if not path.is_file():
        return
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
        db.execute("begin")
        if (not record_wait.first(db, "select 1 from sqlite_master where name='drift_recalls'").fetchone()
                or not db.execute("select 1 from drift_recalls where noted=0 and (state is not null or process!=?) "
                                  "limit 1", (drift_gate.RUN,)).fetchone()):
            return
    note_recalls(project)


def rechecked(state, request, sent, expected, *, unsent=0, at=None, interrupted=False, recall=None):
    """Record one execution of the bulk recall: who sent how many earlier passes to a person, for which hold, and how
    many could not be sent. It never touches the record of an earlier one, and one that did nothing leaves none."""
    from . import access
    if not sent and not unsent:
        return
    actor = (getattr(request.state, "team_actor", None) or {}).get("username", "process-token")
    hold, at = state.get(HOLD) or {}, at or now_iso()
    if sent and hold and hold_id(hold) == expected:
        # The total of the hold and its last execution; the history has every one of them by itself.
        before = (hold.get("recheck") or {}).get("photos", 0)
        state[HOLD] = dict(hold, recheck=dict(at=at, actor=actor, photos=before + sent))
    details = dict(holdId=expected, photos=sent, unsent=unsent, interrupted=interrupted)
    _record(state, event="rechecked", modelId=hold.get("modelId") or state.get("activeModelId"), actor=actor, **details)
    state[HISTORY][-1]["at"] = at
    access.audit(state, request, "drift_recheck", **details, **(dict(recallId=recall) if recall else {}))
    state["accessHistory"][-1]["at"] = at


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
