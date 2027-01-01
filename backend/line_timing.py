"""How long the line waited for each answer, measured beside the answer and never part of it.

The team server passes every line request through ``observe`` and calls ``ended`` when the request is over. After the
answer went out, one note of it is appended to a queue in memory; one background thread writes the queue to
``line-timing.sqlite`` in the installation's data folder. On the way to an answer nothing here waits for a lock,
touches a file or a log, starts a thread or raises.

What is lost is marked, not counted. A request that cannot be noted marks the minute it arrived in; ``gaps`` in the
file holds these intervals, the time before recording began, what retention removed, the time a server that did not
stop cleanly may have lost, and a clock that went back. A period that touches one of them is incomplete: it has no
total and no rate, because the missing requests may be the slowest ones.

What an answer was is decided from what happened, not from how the answer reads: ``settles`` sees the reason before a
later change of the model or the rule rewrites it, ``finds_stored`` sees that a request key already had a decision.
``summarize`` turns notes into numbers for the operation screen and for the replay tool
(scripts/rebuild/measure_inspection_throughput.py). An answer given without judging the photo is never part of a
response time. Standard library only.
"""
from __future__ import annotations

import atexit
import contextvars
import functools
import json
import logging
import math
import shutil
import sqlite3
import statistics
import tempfile
import threading
import time
import uuid
from collections import deque
from contextlib import closing, contextmanager
from pathlib import Path

LOG = logging.getLogger(__name__)

FILE = "line-timing.sqlite"
FORMAT = 3  # of the file (pragma user_version); a file of another format is set aside, never read
RETENTION_DAYS = 30
RETENTION_ROWS = 100_000  # per project, besides the days
# Below these numbers of judged requests the median or the 95th percentile says nothing: from 20 samples on, the
# 95th percentile (nearest rank) is a value other than the maximum.
MIN_MEDIAN = 5
MIN_P95 = 20
DEFAULT_TIMEOUT = 5.0  # infer()'s timeoutSeconds
CYCLE_SPAN = 30.0  # seconds: a shorter stretch is a burst, not the pace of the line

JUDGED = "judged"
OUTCOMES = ("judged", "busy", "timeout", "resent", "limited", "failed")
# First reasons of an evaluation that did judge the photo. Any other reason, also an unknown one, is a failure.
JUDGED_REASONS = frozenset({
    "OK", "NG", "REVIEW", "anomaly_no_reject", "anomaly_review_band", "answer_unconfirmed", "audit_sample",
    "automatic_pass_not_offered", "automatic_pass_override_revoked", "automatic_pass_suspended", "box_limit", "calibration_defect_missed",
    "calibration_processing_failed", "capture_unproven", "carried_pass_ended", "changed_evidence",
    "confirmed_pass_miss", "conflicting_decisions", "decision_undone", "deleted_inspection_reject",
    "drift_calculation_failed", "drift_collecting", "drift_hold", "drift_no_reference", "drift_recheck",
    "evidence_check_running", "field_confirmation", "first_answer_unknown", "independent_defect_missed", "inherited_review",
    "inspection_region_changed", "inspection_region_hidden", "inspection_unavailable", "learning_check_failed",
    "insufficient_good_score_variation", "learned_enhancement_requires_review", "legacy_history",
    "legacy_model_reviewed", "line_pass_not_released", "low_confidence", "miss_bound_exceeded",
    "model_files_unconfirmed", "no_completion_signal", "no_independent_defect_check", "normal_label_changed", "normal_label_required", "label_added_after_training", "line_not_offered",
    "not_delivered", "operator_decision", "opinions_differ", "outside_inspection_region", "overdue_audit", "pass_basis_unknown",
    "pass_candidate_held", "pass_rule_changed", "pass_unconfirmed", "record_behind", "record_unmatched",
    "redesignation_confirmation_required", "region_defect", "reject_sample", "reject_suspended", "restored_pass_held",
    "same_photo_other_part", "second_check_pending", "settlement_open", "sorted_by_model", "source_decision_changed",
    "source_decision_waiting", "stop_unconfirmed", "suspected_capture_fault", "trial_run", "unlinked_reject",
    "unmeasured_pass_miss", "unverifiable_inputs", "unverified_empty_detection", "unverified_source"})
VERDICTS = ("OK", "NG", "REVIEW")  # of the model
# Refusals of ``take_request`` that mean: the request key was used before and its decision cannot be given yet.
STORED_CODES = frozenset({"decision_pending"})


def _first_reason(body):
    reasons = body.get("reasons")
    return reasons[0] if isinstance(reasons, list) and reasons and isinstance(reasons[0], str) else None


def evaluated(item):
    """What the server made of a photo before anything rewrote the reason: ``JUDGED``, or the reason it is no judgment."""
    if not isinstance(item, dict):
        return "no_verdict"
    reason = _first_reason(item)
    if reason in JUDGED_REASONS and item.get("modelVerdict") in VERDICTS:
        return JUDGED
    # A reason outside the list is a failure, also one that reads like the mark of success.
    return "no_verdict" if reason is None or reason in JUDGED_REASONS or reason == JUDGED else reason


def classify(status, body, *, limited=False, stored=False, engine=None):
    """``(outcome, reason)`` of one request, or None when nobody saw which it was. ``limited``: refused over its key's
    limit; ``stored``: its request key already had a decision, given again or refused; ``engine``: what ``evaluated``
    said, None when the request ended before.

    A resend has no reason: some refusals are only possible for a stored pass, and who reads the notes may be about
    to confirm that photo. The reasons are in the decision records, under their own access rules."""
    body = body if isinstance(body, dict) else {}
    if limited:
        return "limited", None
    if stored:
        return "resent", None
    if status != 200:
        code = body.get("code")
        return "failed", code if isinstance(code, str) else f"http_{status}"
    if engine == JUDGED:
        return "judged", None
    reason = engine or _first_reason(body) or "no_verdict"
    if reason in JUDGED_REASONS:  # answered as judged, but the decision was not observed
        return None
    if reason in ("inference_busy", "timeout"):
        return "busy" if reason == "inference_busy" else "timeout", None
    return "failed", reason


# An answer with one of these had its reason rewritten by a change during the request: from outside nobody knows
# whether the photo was judged, was refused as busy or failed.
REWRITTEN = frozenset({"pass_rule_changed", "normal_label_changed", "model_not_designated",
                       "inspection_region_changed"})


def seen_from_outside(status, body):
    """``classify`` for a client that sees the answer only. A 429 may be the key's limit or a refusal before the key
    was checked; the answer does not say which."""
    body = body if isinstance(body, dict) else {}
    reason = _first_reason(body)
    judged = (body.get("policyVersion") and body.get("verdict") in ("합격", "불합격", "재검")
              and reason in JUDGED_REASONS - REWRITTEN)
    return classify(status, body, engine=JUDGED if judged else None) or ("failed", reason)


def nearest_rank(values, share):
    return sorted(values)[max(0, math.ceil(share * len(values)) - 1)]


def is_late(row, assumed=DEFAULT_TIMEOUT):
    """The one rule for every figure: the answer went out after the deadline the request carried. ``assumed``
    (seconds) stands in only for a request that carried none; on the deadline is in time."""
    return row["ms"] > 1000 * (assumed if row["deadline"] is None else row["deadline"])


def summarize(rows, assumed=DEFAULT_TIMEOUT, *, complete=True):
    """Counts over one denominator (``requests``) and response times of the requests that got a verdict.

    ``rows``: dicts with ``outcome``, ``ms`` (arrival to answer) and ``deadline`` (the request's own, seconds, or
    None). A verdict that went out after it is ``late`` and never ``judged``: the line has given the part up and must
    not act on it. Its time stays among the response times (``timed`` = judged + late), or the slowest answers would
    disappear. A median or percentile from too few samples is None, never a number. ``complete=False``: the rows are
    not all requests, so there is no total (``requests`` None) and nothing to make a rate of."""
    rows = list(rows)
    count = {name: 0 for name in OUTCOMES}
    times, late = [], 0
    for row in rows:
        count[row["outcome"]] += 1
        if row["outcome"] == "judged":
            times.append(row["ms"])
            late += is_late(row, assumed)
    arrivals = sorted(row["at"] for row in rows if row["outcome"] != "resent" and row.get("at") is not None)
    gaps = [later - earlier for earlier, later in zip(arrivals, arrivals[1:])]
    count["judged"] -= late
    return dict(requests=len(rows) if complete else None, **count, late=late, timed=len(times),
                medianMs=round(statistics.median(times), 1) if len(times) >= MIN_MEDIAN else None,
                p95Ms=round(nearest_rank(times, .95), 1) if len(times) >= MIN_P95 else None,
                maxMs=round(max(times), 1) if times else None,
                spacingMs=round(1000 * statistics.median(gaps), 1) if len(gaps) >= MIN_MEDIAN else None)


def cycle(rows):
    """The fastest pace one line key kept up: the shortest mean time (ms) between its requests over any stretch of at
    least ``CYCLE_SPAN`` seconds, repeated and refused ones included. None when no stretch is that long.

    Not rounded for reading: compared with the key's limit as it is (the fifth digit only takes away what a unix time
    in a float cannot hold). The stretch is the flattest line between two points (number, arrival): the starts worth
    keeping are the upper hull of those far enough back, and a start once beaten cannot win later."""
    at = sorted(row["at"] for row in rows)
    slope = lambda a, b: (at[b] - at[a]) / (b - a)
    hull, ready, best = deque(), 0, None
    for end in range(len(at)):
        while at[end] - at[ready] >= CYCLE_SPAN:
            while len(hull) > 1 and slope(hull[-1], ready) >= slope(hull[-2], hull[-1]):
                hull.pop()
            hull.append(ready)
            ready += 1
        while len(hull) > 1 and slope(hull[1], end) <= slope(hull[0], end):
            hull.popleft()
        if hull:
            mean = slope(hull[0], end)
            best = mean if best is None else min(best, mean)
    return None if best is None else round(1000 * best, 5)


# ------------------------------------------------------------------------------------------ keeping the notes

# Why an interval is incomplete.
GAPS = ("start",      # recording had not begun
        "expired",    # removed by retention
        "unwritten",  # answered, but the note could not be handed over or written
        "cut",        # the request was broken off before its answer had gone out
        "stopped",    # the server before this one did not stop cleanly: its last notes may be missing
        "clock",      # the server's clock went back: these moments happened twice
        "writing")    # not settled yet: a request may still be running, or the file could not be brought up to date
CLOCK_SLACK = 1.0  # seconds a note may lie ahead of the clock before the clock is said to have gone back
SETTLE = 2.0  # seconds before now that are never called settled: a request is registered a moment after its arrival

_active = {}  # observation id -> (file, arrival) of every request that is not over; single dict operations only


def _moment():
    return time.time() - SETTLE, _active.copy()


def settled(path, moment=None):
    """The moment up to which every request that arrived is over and handed over or marked."""
    now, active = moment or _moment()
    return min([now, *(at - .001 for where, at in active.values() if where == path)])


class Recorder:
    """A bounded queue and one thread that writes it.

    ``put`` and ``lose`` belong to the way to an answer: each is one operation on a deque or a set, so they need no
    lock and cannot wait for the thread, whatever it is doing. The thread looks at the queue every ``LINGER`` seconds;
    only readers and the start and stop of the server use ``_ready``."""
    MAX_EVENTS = 10_000
    LINGER = 1.0  # seconds of requests written in one transaction
    CLEAN_EVERY = 60.0
    RETRY = 30.0  # seconds until marks alone are offered to a failing file again

    def __init__(self):
        self._events = deque()
        self._marks = set()  # (file, project, minute, reason) not yet taken by the thread
        self._pending = set()  # those the thread has taken and not yet written; the reader looks here second
        self._ready = threading.Condition()
        self._asked = self._done = 0
        self._wanted, self._stopping, self._failed = set(), set(), set()
        self._thread = None
        self._stores, self._opened, self._cleaned, self._retry = {}, set(), {}, {}

    # --- on the way to an answer

    def put(self, path, kind, event):
        if len(self._events) < self.MAX_EVENTS:
            self._events.append((path, kind, event))
        elif kind == "request":
            self.lose(path, event["project"], event["at"])

    def lose(self, path, project, at, reason="unwritten"):
        self._marks.add((path, project, int(at // 60), reason))

    # --- readers, start and stop of the server

    def flush(self, timeout=2.0, *, look=(), stop=()):
        """Have everything handed over before this call written, and the files ``look`` brought up to date where they
        exist. True when that is done (for those files, when any are named). ``stop``: files whose server ends here."""
        done = lambda: not (self._failed & {*look, *stop} if look or stop else self._failed)
        with self._ready:
            self._wanted.update(look, stop)
            self._stopping.update(stop)
            self._asked += 1
            ask = self._asked
            if self._start():
                self._ready.notify_all()
                return self._ready.wait_for(lambda: self._done >= ask, timeout) and done()
            self._turn()  # no thread to be had: the caller, who is not answering a line, writes
            return done()

    def close(self, paths=None, timeout=2.0):
        """The server stops. Only when everything is written is its stop called clean."""
        if paths is None:
            paths = {*self._stores, *(entry[0] for entry in [*self._events.copy(), *self._marks.copy(), *self._pending.copy()])}
        return not paths or self.flush(timeout, stop=paths)

    def missing(self, path, project):
        """Marked minutes that may not be in the file yet, as (start, end, reason)."""
        marks = self._marks.copy()  # before ``_pending``: a mark moves from here to there, never back
        return [(60 * minute, 60 * minute + 60, reason) for where, whose, minute, reason in marks | self._pending.copy()
                if where == path and whose == project]

    def opened(self, path):
        """Whether this server has written to the file: before that, a stop without an end is not noted in it."""
        return path in self._opened

    def holds(self, path):
        """Whether this server has the file open now."""
        return path in self._stores

    def _start(self):
        if self._thread is None or not self._thread.is_alive():
            try:
                thread = threading.Thread(target=self._run, name="line-timing", daemon=True)
                thread.start()
                self._thread = thread
            except Exception:
                return False
        return True

    # --- the thread

    def _run(self):
        while True:
            with self._ready:
                self._ready.wait_for(lambda: self._asked > self._done, max(self.LINGER, .01))
            try:
                self._turn()
            except Exception as error:  # the thread outlives any single turn
                _warn("Line response notes stopped for a moment: %s", type(error).__name__)
                time.sleep(.1)

    def _turn(self):
        with self._ready:
            asked = self._asked
            forced = asked > self._done  # someone waits for the file: try it again now, whatever it did before
            wanted, self._wanted = self._wanted, set()
            stopping, self._stopping = self._stopping, set()
        moment = _moment()  # first: what is over by now is in the queue, in the marks or in the file already
        batches = {}
        for _ in range(len(self._events)):
            path, kind, event = self._events.popleft()
            batches.setdefault(path, []).append((kind, event))
        for mark in self._marks.copy():
            self._pending.add(mark)
            self._marks.discard(mark)
        marked = {mark[0] for mark in self._pending
                  if forced or time.monotonic() >= self._retry.get(mark[0], -math.inf)}
        failed = {path for path in dict.fromkeys([*batches, *marked, *(path for path in wanted if path.exists())])
                  if not self._write(path, batches.get(path, ()), moment, path in stopping)}
        with self._ready:
            self._done, self._failed = asked, failed
            self._ready.notify_all()

    def _write(self, path, batch, moment=None, stop=False):
        """One transaction: the notes, the marks, what retention removes, and up to when the file is complete."""
        marks = {mark for mark in self._pending.copy() if mark[0] == path}
        try:
            through = settled(path, moment)
            db = self._store(path)
            with db:
                for kind, event in batch:
                    if kind == "slot":
                        db.execute("update requests set slot_ms=? where id=?", (event["slotMs"], event["id"]))
                        continue
                    row = _row(event)
                    if row is None:
                        _gap(db, event["project"], *_minute(event["at"]), "unwritten")
                    else:
                        db.execute(f"insert or replace into requests values({','.join('?' * len(row))})", row)
                for _, project, minute, reason in marks:
                    _gap(db, project, 60 * minute, 60 * minute + 60, reason)
                self._clean(db, path)
                arrivals = [event["at"] for kind, event in batch if kind == "request"]
                # Text sorts after every number: an arrival that is none must not end the notes.
                ahead = max(db.execute("select max(through,coalesce((select max(at) from requests where at<1e12),0)) from state").fetchone()[0],
                            *(60 * mark[2] for mark in marks), 0)
                if ahead > time.time() + CLOCK_SLACK:
                    # A minute early: a period that ended just before this look touches it as well.
                    _gap(db, "", min([through, *arrivals]) - 60, ahead, "clock")
                clean = stop and not any(where == path for where, *_ in [
                    *self._events.copy(), *self._marks.copy(), *_active.copy().values()])
                db.execute("update state set through=?, running=?", (through, not clean))
        except Exception as error:
            self._pending.update((path, event["project"], int(event["at"] // 60), "unwritten")
                                 for kind, event in batch if kind == "request")
            if path not in self._retry or time.monotonic() >= self._retry[path]:
                _warn("Line response notes not recorded: %s", type(error).__name__)
                self._retry[path] = time.monotonic() + self.RETRY
            broken = self._stores.pop(path, None)
            if broken is not None:
                broken.close()
            return False
        self._pending -= marks
        self._retry.pop(path, None)
        return True

    def _clean(self, db, path):
        oldest = _oldest()
        db.execute("delete from requests where at<?", (oldest,))
        db.execute("delete from gaps where end<?", (oldest,))
        if time.monotonic() - self._cleaned.get(path, -math.inf) < self.CLEAN_EVERY:
            return
        for project, in db.execute("select distinct project from requests").fetchall():
            edge = db.execute("select at,id from requests where project=? order by at desc,id desc limit 1 offset ?",
                              (project, RETENTION_ROWS)).fetchone()
            if edge:
                db.execute("delete from requests where project=? and (at,id)<=(?,?)", (project, *edge))
                _gap(db, project, 0, edge[0], "expired")
        self._cleaned[path] = time.monotonic()

    def _store(self, path):
        if path in self._stores and not path.exists():
            self._stores.pop(path).close()  # the file was removed: start a new one
        if path not in self._stores:
            from backend.engine.sqlite_wal import use_wal
            if path not in self._opened:
                _set_aside(path)
            db = sqlite3.connect(path, timeout=5, check_same_thread=False)
            try:
                use_wal(db, timeout=1)
                # A power cut may lose the last notes; the next start then finds ``running`` and marks them.
                db.execute("pragma synchronous=normal")
                with db:
                    db.execute("begin immediate")
                    if db.execute("pragma user_version").fetchone()[0] != FORMAT:
                        _create(db)
                    elif path not in self._opened:
                        through, running = db.execute("select through,running from state").fetchone()
                        if running:
                            _gap(db, "", min(through, time.time()), time.time(), "stopped")
                    db.execute("update state set running=1")
            except BaseException:
                db.close()
                raise
            self._opened.add(path)
            self._stores[path] = db
            while len(self._stores) > 4:
                self._stores.pop(next(iter(self._stores))).close()
        return self._stores[path]


def _warn(*text):
    try:
        LOG.warning(*text)
    except Exception:
        pass


def _create(db):
    db.execute("""create table requests(id text primary key, at real not null, project text not null, key text not null,
        ms real not null, deadline real, outcome text not null, reason text, commissioning integer not null,
        slot_ms real) without rowid""")
    db.execute("create index requests_by_project on requests(project,at)")
    db.execute("create index requests_by_time on requests(at)")
    # Intervals in which requests may be missing, both ends included. An empty project stands for every project.
    db.execute("create table gaps(project text not null, start real not null, end real not null, reason text not null)")
    # One row: until ``through`` nothing is missing but what ``gaps`` says; ``running`` until a clean stop.
    db.execute("create table state(through real not null, running integer not null)")
    now = time.time()
    db.execute("insert into state values(?,1)", (now,))
    _gap(db, "", 0, now, "start")
    db.execute(f"pragma user_version={FORMAT}")


def _set_aside(path):
    """A file of another format keeps its content under another name. It is never read: its rows may say what this
    version must not show."""
    if not path.is_file():
        return
    with closing(sqlite3.connect(path, timeout=5)) as db:
        if (db.execute("pragma user_version").fetchone()[0] == FORMAT
                or not db.execute("select 1 from sqlite_master limit 1").fetchone()):
            return
    number = 1
    while (aside := path.with_name(f"{path.stem}.earlier-{number}{path.suffix}")).exists():
        number += 1
    for end in ("-wal", "-shm", ""):  # the file itself last: a new one must not find an old log beside it
        old = path.with_name(path.name + end)
        if old.exists():
            old.rename(aside.with_name(aside.name + end))
    _warn("Line response notes of an earlier format were set aside: %s", aside.name)


def _minute(at):
    return at // 60 * 60, at // 60 * 60 + 60


def _gap(db, project, start, end, reason):
    """Add an interval, joined with those of the same reason it touches."""
    same = "from gaps where project=? and reason=? and start<=? and end>=?"
    known = db.execute(f"select min(start),max(end) {same}", (project, reason, end, start)).fetchone()
    if known[0] is not None:
        db.execute(f"delete {same}", (project, reason, end, start))
        start, end = min(start, known[0]), max(end, known[1])
    db.execute("insert into gaps values(?,?,?,?)", (project, start, end, reason))


def _row(event):
    """The row of one request; None when nobody saw what its outcome was."""
    try:
        body = json.loads(b"".join(event["body"]))
    except ValueError:
        body = None
    result = classify(event["status"], body, limited=event.get("limited", False), stored=event.get("stored", False),
                      engine=event.get("engine"))
    return result and (event["id"], event["at"], event["project"], event["key"], event["ms"], event["deadline"], *result,
                       int(event["commissioning"]), event["slotMs"])


def _oldest():
    """An hour more than promised: a period ends at the last settled moment, a little before now."""
    return time.time() - RETENTION_DAYS * 86400 - 3600


RECORDER = Recorder()
atexit.register(lambda: RECORDER.close())


def store_path(projects_dir):
    return Path(projects_dir).parent / FILE


def start(projects_dir):
    """The server starts: what the one before it left unfinished is marked before the first request."""
    path = store_path(projects_dir)
    try:
        path.touch()  # recording begins now, not with the first request
    except OSError:
        pass
    RECORDER.flush(look=[path])


def stop(projects_dir):
    RECORDER.close([store_path(projects_dir)])


def _state(path):
    return [(found.st_size, found.st_mtime_ns) if (found := end.stat() if end.exists() else None) else None
            for end in (path, path.with_name(path.name + "-wal"))]


@contextmanager
def _look(path, quiet):
    """A connection that reads the file. The last connection to close a file writes its log (``-wal``) into it, and opening
    one that nobody has open makes the log and its index. A ``quiet`` reader does neither: beside the server's own
    connection it opens the file read-only, and without one it reads a copy in the system's temporary folder."""
    if not quiet:
        with closing(sqlite3.connect(path, timeout=5)) as db:
            yield db
    elif RECORDER.holds(path):
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
            yield db
    else:
        with tempfile.TemporaryDirectory(prefix="line-timing-") as folder:
            copy, log = Path(folder) / path.name, path.with_name(path.name + "-wal")
            for _ in range(3):
                before = _state(path)
                shutil.copyfile(path, copy)
                copy.with_name(log.name).unlink(missing_ok=True)
                if log.exists():
                    shutil.copyfile(log, copy.with_name(log.name))
                if _state(path) == before:
                    break
            else:
                raise OSError("the file is being written")
            with closing(sqlite3.connect(copy, timeout=5)) as db:
                yield db


COLUMNS = ("project", "key", "at", "ms", "deadline", "outcome", "reason", "commissioning", "slotMs")


def read(projects_dir, project, since, until=None, *, quiet=False):
    """The kept notes of one project from ``since`` to ``until`` (unix seconds, both included; by default the last
    settled moment) in arrival order.

    ``incomplete``: the intervals of the period in which requests may be missing, as ``start``, ``end`` and a reason
    of ``GAPS``. Empty is the only case in which the rows are all requests of the period. ``known``: the project has
    a note at all, in the period or outside it. A note that cannot be used is left out and its minute named as one in
    which a request is missing; the others are given. ``quiet``: for a reader that may leave no trace (``_look``). What was
    handed over is written as always, by the server's own thread; a file with nothing to write is not opened for writing."""
    path = store_path(projects_dir)
    # In this order: what is over by ``ready`` is in the queue, the marks or the file; what leaves the marks is in the file.
    ready = settled(path)
    until = ready if until is None else until
    done = RECORDER.flush(look=() if quiet else [path])
    gaps = RECORDER.missing(path, project)
    rows, known = [], False
    if path.is_file():
        with _look(path, quiet) as db:
            db.execute("pragma query_only=on")
            db.text_factory = lambda text: text.decode("utf-8", "replace")
            if db.execute("pragma user_version").fetchone()[0] != FORMAT:
                raise sqlite3.DatabaseError("not a file of this format")
            db.execute("begin")
            for row in db.execute(
                    """select project,key,at,ms,deadline,outcome,reason,commissioning,slot_ms from requests
                       where project=? and at>=? and at<=? order by at""", (project, since, until)):
                note = dict(zip(COLUMNS, row))
                if _usable(note):
                    rows.append(note)
                else:
                    gaps.append((*_minute(note["at"]), "unwritten"))
            known = bool(rows) or db.execute("select 1 from requests where project=? limit 1", (project,)).fetchone() is not None
            # An arrival that is no moment, or an interval that is none, could lie anywhere: then it touches every period.
            if db.execute("select 1 from requests where project=? and (typeof(at)!='real' or at>=1e12) limit 1",
                          (project,)).fetchone():
                gaps.append((since, until, "unwritten"))
            if quiet and not RECORDER.opened(path):   # what the first look of this server would note
                through, running = db.execute("select through,running from state").fetchone()
                if running:
                    gaps.append((min(through, time.time()), time.time(), "stopped"))
            for gap in db.execute("select start,end,reason from gaps where project in ('',?)", (project,)):
                gaps.append(gap if _number(gap[0]) and _number(gap[1]) and gap[2] in GAPS else (since, until, "unwritten"))
    else:
        gaps.append((0, max(ready, since), "start"))
    if not done:
        gaps.append((since, until, "writing"))
    elif until > ready:
        gaps.append((ready, until, "writing"))
    gaps.append((0, _oldest(), "expired"))
    return dict(rows=rows, known=known, until=until, incomplete=_within(gaps, since, until))


def _number(value):
    return isinstance(value, (int, float)) and math.isfinite(value)


def _usable(note):
    return (_number(note["ms"]) and note["outcome"] in OUTCOMES and isinstance(note["key"], str)
            and note["commissioning"] in (0, 1)
            and all(note[name] is None or _number(note[name]) for name in ("deadline", "slotMs"))
            and (note["reason"] is None or isinstance(note["reason"], str)))


def _within(gaps, since, until):
    """The parts of ``gaps`` inside the period, those of one reason joined where they touch, by reason and time."""
    out = []
    for start, end, reason in sorted((gap for gap in gaps if gap[0] <= until and gap[1] >= since),
                                     key=lambda gap: (GAPS.index(gap[2]), gap[0])):
        start, end = max(start, since), min(end, until)
        if out and out[-1]["reason"] == reason and start <= out[-1]["end"]:
            out[-1]["end"] = max(out[-1]["end"], end)
        else:
            out.append(dict(start=start, end=end, reason=reason))
    return out


# --------------------------------------------------------------------------------------- watching one request

class Observation:
    MAX_BODY = 64 * 1024  # of an answer that is read for its error code or reason

    def __init__(self, path, project, at, query, start):
        self.start = start
        self.path, self.project, self.at = path, project, at
        self.id = uuid.uuid4().hex
        self.key = None
        # The deadline the request carried, the shorter one of how long it waits and what the part had left (as infer()
        # counts it); None when it carried none (or no usable one, which infer() refuses).
        carried = []
        for name, unit, usable in (("timeoutSeconds", 1, lambda value: 0 < value <= 30),
                                   ("remainingMs", 1000, lambda value: 0 <= value <= 86_400_000)):
            try:
                value = float(query.get(name, ""))
                if usable(value):
                    carried.append(value / unit)
            except ValueError:
                pass
        self.deadline = min(carried, default=None)
        self.commissioning = "commissioningRun" in query
        self.status, self.body, self.size = None, [], 0
        self.slot = self.slot_end = None
        self.engine, self.stored, self.limited = None, False, False
        self.answered = self.noted = False  # the answer went out; its note was handed over (or marked as lost)
        _active[self.id] = path, at

    def sent(self, message):
        """Called after ``message`` went out."""
        now = time.perf_counter()
        if message["type"] == "http.response.start":
            self.status = message["status"]
            return
        if self.status != 200 or self.engine is None:
            self.size += len(message.get("body") or b"")
            if self.size <= self.MAX_BODY:
                self.body.append(message.get("body") or b"")
        if not self.answered or self.key is None:  # not admitted: not a line's request
            return
        held = self._held()
        RECORDER.put(self.path, "request", dict(
            id=self.id, at=self.at, project=self.project, key=self.key, deadline=self.deadline,
            ms=1000 * (now - self.start), status=self.status, body=self.body, commissioning=self.commissioning,
            slotMs=held, stored=self.stored, engine=self.engine,
            limited=self.limited))
        self.noted = True
        _active.pop(self.id, None)
        if held is None and self._held() is not None:  # the inference ended in this moment and did not see ``noted``
            self._late_slot()

    def _held(self):
        return None if self.slot is None or self.slot_end is None else 1000 * (self.slot_end - self.slot)

    def occupied(self):
        self.slot = time.perf_counter()

    def released(self):
        self.slot_end = time.perf_counter()
        if self.noted:  # judged on after its deadline
            self._late_slot()

    def _late_slot(self):
        RECORDER.put(self.path, "slot", dict(id=self.id, slotMs=self._held()))


_watching = contextvars.ContextVar("line_timing", default=None)  # for functions that are not given the request


def _quietly(watch, step, *args):
    """Measuring must not raise into the request."""
    try:
        getattr(watch, step)(*args)
    except Exception:
        pass


def observe(request, send, projects_dir, project):
    """``send`` with a note taken after each message. The message, its order and its errors are untouched."""
    try:
        start = time.perf_counter()  # before anything else: what this takes is part of the wait
        watch = Observation(store_path(projects_dir), project, request.state.line_received_at, request.query_params,
                            start)
        request.state.line_timing = watch
        _watching.set(watch)
    except Exception:
        return send  # ``ended`` marks the request once it was admitted

    async def observed(message):
        await send(message)
        watch.answered = message["type"] == "http.response.body" and not message.get("more_body")
        _quietly(watch, "sent", message)

    return observed


def admit(request, status, key):
    """The line key check ended. Requests that hold a valid key are measured, also one over the key's limit."""
    watch = getattr(request.state, "line_timing", None)
    if watch is not None and status in (200, 429):
        watch.key, watch.limited = key, status == 429


def ended(state, projects_dir, project):
    """The request is over, answered or not (``state``: the request's own). One that was admitted and has no note is
    marked; never raises."""
    watch = None
    try:
        watch = state.get("line_timing")
        if not getattr(watch, "noted", False) and (state.get("line_key_id") or getattr(watch, "key", None)):
            RECORDER.lose(store_path(projects_dir), project, state["line_received_at"],
                          "unwritten" if watch is None or watch.answered else "cut")
    except Exception:
        pass
    _active.pop(getattr(watch, "id", None), None)  # after the mark: until here the moment is not settled


def holds_slot(evaluate):
    """Note when the function that runs in the one inference slot began and ended. Its result and errors pass
    through; without an observed request nothing happens."""
    @functools.wraps(evaluate)
    def noted(request, *args, **kwargs):
        watch = getattr(getattr(request, "state", None), "line_timing", None)
        if watch is None:
            return evaluate(request, *args, **kwargs)
        _quietly(watch, "occupied")
        try:
            return evaluate(request, *args, **kwargs)
        finally:
            _quietly(watch, "released")
    return noted


def settles(record):
    """Note what came of the photo as ``record`` is given it: inside, a change of the model or the rule during the
    request may give a refusal or a failure another reason."""
    @functools.wraps(record)
    def noted(project, item, *args, **kwargs):
        watch = _watching.get()
        if watch is not None:
            try:
                watch.engine = evaluated(item)
            except Exception:
                pass
        return record(project, item, *args, **kwargs)
    return noted


def finds_stored(look):
    """Note that a request key already had a decision: ``look`` returned it, or refused because of it. It returns the
    decision or None, or an object that holds one of the two as ``answer``."""
    @functools.wraps(look)
    def noted(*args, **kwargs):
        watch, stored = _watching.get(), False
        try:
            found = look(*args, **kwargs)
            stored = getattr(found, "answer", found) is not None
            return found
        except Exception as error:
            stored = getattr(error, "code", None) in STORED_CODES
            raise
        finally:
            if watch is not None:
                watch.stored = stored
    return noted
