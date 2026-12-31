"""Compare the stored sample count with its inputs, without holding up new decisions.

The sources and the kept rows are merged in id order. Each slice sees a single
read transaction, closed before the reader rests. A normal write preserves the
invariant for everything it touches.
Only a difference still present on the writing connection is repaired.
"""
from contextlib import closing
import heapq
from itertools import groupby
import json
import logging
from pathlib import Path
import sqlite3
import threading
import time
from weakref import WeakValueDictionary

from . import field_evidence as evidence, field_links, field_tally as tally, record_wait, stored_values

INLINE = 5_000
SLICE = .040   # leave room for closing the cursors and transaction
_jobs = {}
_apps = WeakValueDictionary()
_lock = threading.Lock()


def service(app):
    _apps[Path(app.state.project_dir).resolve()] = app


def running(db):
    if not _jobs:
        return False
    return any(path in _jobs for _, name, path in db.execute("pragma database_list") if name == "mes")


def current(raw):
    try:
        return json.loads(raw).get("receipts")
    except (ValueError, AttributeError):
        return False


def keys(db):
    """Seek past a rule's last entry in field_records, even for a million photos of one rule."""
    result = {key for key, in db.execute("select key from mes.field_summary union select key from mes.field_tallies")
              if evidence._names_a_model(key)}
    col = "json_extract(body,'$.fieldAssignment.key')"
    after = ()
    # DISTINCT with ORDER BY consumes the entire first group before LIMIT. The strict
    # lower bound already skips all duplicates on the next seek.
    while found := db.execute(f"""select {col} from mes.decisions indexed by field_records
            where {col} is not null {'and ' + col + '>?' if after else ''} order by {col} limit 1""", after).fetchone():
        after = found
        if evidence._names_a_model(found[0]):
            result.add(found[0])
    return result


def large(db):
    named = db.execute("""select count(*) from (select 1 from mes.decisions indexed by field_records
                        where json_extract(body,'$.fieldAssignment.key') is not null limit ?)""", (INLINE + 1,)).fetchone()[0]
    return named > INLINE or bool(db.execute(f"""select 1 from mes.decisions indexed by field_no_rule
        where {evidence._UNNAMED} and json_extract(body,'$.fieldAssignment.key') is null limit 1 offset ?""",
                                            (INLINE - named,)).fetchone())


def belongs(db, key, identifier):
    return bool(db.execute(f"""select 1 from mes.decisions where id=? and (
        json_extract(body,'$.fieldAssignment.key')=? or
        ({evidence._UNNAMED} and (json_extract(body,'$.modelId')=? or {stored_values.UNASSIGNED})))""",
                           (identifier, key, json.loads(key)[0])).fetchone())


def _rows(db, rules, after, exact=False, *, inline=False):
    """Interleave rules to share the existing id index. No sort or separate pass over the decisions per rule."""
    op = "=" if exact else ">"

    def decisions():
        # A large inspection ledger may have only a handful of sampling records.
        # Only materialize this set of ids when large() has bounded its size.
        candidates = f"""and id in (
            select id from mes.decisions indexed by field_records
            where json_extract(body,'$.fieldAssignment.key') is not null
            union all select id from mes.decisions indexed by field_no_rule where {evidence._UNNAMED}
        )""" if inline else ""
        query = f"select {evidence._READ} where id{op}? {candidates} and json_valid(body) order by id"
        for raw, _, identifier in db.execute(query, (after,)):
            yield identifier, None, raw

    def members(key, rule):
        for row in db.execute(f"select * from mes.field_tally_rows where rule=? and id{op}? order by id", (rule, after)):
            yield row[1], key, row

    streams = [decisions(), *(members(k, r) for k, r in rules.items())]
    for identifier, group in groupby(heapq.merge(*streams, key=lambda x: x[0]), key=lambda x: x[0]):
        kept = {k: row for _, k, row in group}
        raw = kept.pop(None, None)
        different = set(kept)
        if raw:
            source = json.loads(raw)
            assignment = source["fieldAssignment"]
            if assignment is not None:
                key = assignment.get("key") if isinstance(assignment, dict) else None
                targets = ([key] if key in rules else []) if isinstance(key, str) and evidence._names_a_model(key) else [
                    k for k in rules if belongs(db, k, identifier)]
                row = evidence._assignment(source)
                facts = tally._facts(row, evidence.word(row))
                expected = (b"".join(tally._names(row)), *facts.values())
                for key in targets:
                    have = kept.get(key)
                    if have and have[2] == tally._place(row) and have[4:] == expected:
                        different.discard(key)
                    else:
                        different.add(key)
        yield identifier, different


def _unit_ids(db, after):
    streams = [
        db.execute("select unit from mes.field_tally_units where unit>? order by unit", (after,)),
        db.execute("select unit from mes.field_tally_rows where unit>? order by unit", (after,)),
        db.execute("select unit from mes.field_tally_names where space=1 and unit>? order by unit", (after,)),
    ]
    for (unit,), _ in groupby(heapq.merge(*streams)):
        yield unit


def _groups(db, members):
    """``{rule: [(all the names that tie a record, its id)]}``: its own, and those its bundles were put under (``field_links``)."""
    groups, known = {}, {}
    for rule, identifier, raw in members:
        groups.setdefault(rule, []).append((field_links.names_above(db, [raw[i:i+12] for i in range(0, len(raw), 12)], known), identifier))
    return groups


def _unit(db, unit, *, repair=False):
    """Both directions matter: no stray name, no link to another unit, no unrelated rows grouped together."""
    members = db.execute("select rule,id,names from mes.field_tally_rows where unit=?", (unit,)).fetchall()
    names = {(rule, name) for rule, name in db.execute(
        "select rule,name from mes.field_tally_names where space=1 and unit=?", (unit,))}
    groups = _groups(db, members)
    links = {(rule, name) for rule, rows in groups.items() for keys, _ in rows for name in keys}
    split = len(groups) > 1 or any(index for rows in groups.values() if len(rows) > 1
                                   for _, index, _ in tally._joined(rows))
    if split or links != names:
        if not repair:
            return True
        db.execute("delete from mes.field_tally_names where space=1 and unit=?", (unit,))
        # A stray mapping must not merge an unrelated component. Actual shared names do join their owners.
        owned = {}
        for rule, name in links - names:
            owner = db.execute("select unit from mes.field_tally_names where rule=? and space=1 and name=?", (rule, name)).fetchone()
            if owner and owner[0] not in owned:
                owned[owner[0]] = {(of, own) for of, rows in _groups(db, db.execute(
                    "select rule,id,names from mes.field_tally_rows where unit=?", owner)).items() for keys, _ in rows for own in keys}
            if owner and (rule, name) not in owned[owner[0]]:
                db.execute("delete from mes.field_tally_names where rule=? and space=1 and name=?", (rule, name))
        for rule, rows in groups.items():
            for keys, identifier in rows:
                target, gone = tally._unit_of(db, rule, 1, keys)
                for other in gone:
                    db.execute("update mes.field_tally_rows set unit=? where unit=?", (target, other))
                db.execute("update mes.field_tally_rows set unit=? where rule=? and id=?", (target, rule, identifier))
        return True
    kept = db.execute("select * from mes.field_tally_units where unit=?", (unit,)).fetchone()
    measured = next(tally._measured(db, "unit=?", (unit,)), None) if members else None
    expected = tally._values(db, members[0][0], measured)[0] if measured else None
    if expected != kept:
        if repair:
            db.execute("delete from mes.field_tally_units where unit=?", (unit,))
            if expected:
                db.execute("insert into mes.field_tally_units values(?,?,?,?,?,?,?,?,?,?,?,?,?)", expected)
        return not repair   # no link moved, so continue at the next unit
    return False


def _repair(db, rules, identifier, units):
    if units:
        return _unit(db, identifier, repair=True)
    different = next(_rows(db, rules, identifier, exact=True), (None, ()))[1]
    if different:
        before = {key: evidence.read(db, key) for key in rules}
        changed = set()
        for key in different:
            totals = evidence._count_one(db, key, evidence._since(db, key), identifier, belongs(db, key, identifier))
            evidence._save_count(db, key, totals, changed)
        evidence._tell(db, before, changed, {})
    return False


def _slice(db, rules, units, after, *, inline=False):
    end = time.monotonic() + SLICE
    rows = ((unit, _unit(db, unit)) for unit in _unit_ids(db, after)) if units else _rows(db, rules, after, inline=inline)
    for pos, different in rows:
        if different or time.monotonic() >= end:
            return pos, bool(different)
    return None, False


def _empty(rules):
    return {rule: dict.fromkeys(tally.ADDED, 0) | {"receipts": True} for rule in rules.values()}


def _sum(db, totals, last, mark, *, final=False):
    """Bring the prefix through this snapshot first. A change in the suffix will be read directly."""
    end = time.monotonic() + SLICE
    for mark, rule, unit, raw, sign in db.execute(
            "select rowid,* from mes.field_tally_delta where rowid>? order by rowid", (mark,)):
        if not sign:
            raise Rebuilt
        if rule in totals and unit <= last:
            tally._add(totals[rule], json.loads(raw), sign)
    for last, rule, raw in db.execute("select unit,rule,sums from mes.field_tally_units where unit>? order by unit", (last,)):
        if rule in totals:
            tally._add(totals[rule], json.loads(raw), 1)
        if not final and time.monotonic() >= end:
            return last, mark, False
    return last, mark, True


class Rebuilt(Exception):
    """A valid replacement needs a fresh comparison, not a project restart."""


class MissingParts(Exception):
    """Only the startup conversion can rebuild absent or obsolete parts."""


class Cancelled(Exception):
    pass


def _rules(db):
    tables = {row[0] for row in db.execute("select name from mes.sqlite_master where type='table'")}
    if not set(tally.TABLES) <= tables or "field_repairs" not in tables or not db.execute(
            "select 1 from mes.field_repairs where name='unit_receipts'").fetchone():
        raise MissingParts
    result = {}
    for key in keys(db):
        row = db.execute("select rule,sums from mes.field_tallies where key=?", (key,)).fetchone()
        if not row or not current(row[1]):
            raise MissingParts
        result[key] = row[0]
    return result


def _summary(db, rules, totals, *, repair):
    before = {key: evidence.read(db, key) for key in rules}
    changed = set()
    for key, rule in rules.items():
        since = evidence._since(db, key)
        value = tally._totals(db, rule, totals[rule], since)
        raw = db.execute("select since,sums from mes.field_tallies where rule=? and key=?", (rule, key)).fetchone()
        if not raw:
            raise Rebuilt
        if not current(raw[1]):
            raise MissingParts
        if raw[0] != since or json.loads(raw[1]) != totals[rule]:
            if not repair:
                return True
            db.execute("update mes.field_tallies set since=?,sums=? where rule=?", (since, json.dumps(totals[rule]), rule))
        if not repair:
            row = db.execute("select body from mes.field_summary where key=?", (key,)).fetchone()
            if not row or json.loads(row[0]) != value:
                return True
        else:
            evidence._save_count(db, key, value, changed)
    if repair:
        evidence._tell(db, before, changed, {})
    return False


def verify_here(db, rules):
    """Small project: the caller already owns one snapshot and no other writer can intervene."""
    for units in (False, True):
        pos = 0 if units else ""
        while True:
            pos, different = _slice(db, rules, units, pos, inline=True)
            if pos is None:
                break
            if different and _repair(db, rules, pos, units):
                pos = 0
    totals = _empty(rules)
    _sum(db, totals, 0, 0, final=True)
    _summary(db, rules, totals, repair=True)


def proof_thread(directory):
    from .decision_records import FILE
    return _jobs.get(str(directory / FILE))


def cancel(directory):
    from .decision_records import FILE
    with _lock:
        if job := _jobs.get(str(Path(directory) / FILE)):
            job.cancel.set()  # retain the hold until the replacement is checked


def completed(directory):
    from .decision_records import FILE
    with _lock:
        if old := _jobs.pop(str(directory / FILE), None):
            old.cancel.set()


def start(directory, rules, stop):
    from . import decision_records
    path = str(directory / decision_records.FILE)
    app = _apps.get(directory.parent.parent)
    job = Proof(directory, path, rules, app.state.inspection_shutdown.is_set if app else stop)
    with _lock:
        if old := _jobs.get(path):
            old.cancel.set()
        _jobs[path] = job
        job.start()
        if app:
            decision_records.background(app, job)
    return job


def launch(directory, make):
    """Start another thread that works like ``Proof`` on this ledger (``field_reviews.Recount``). ``make``: of what ends it."""
    from . import decision_records
    app = _apps.get(directory.parent.parent)
    job = make(app.state.inspection_shutdown.is_set if app else None)
    job.start()
    if app:
        decision_records.background(app, job)


class Proof(threading.Thread):
    failure = None

    def __init__(self, directory, path, rules, stop):
        super().__init__(name="SampleEvidence", daemon=True)
        self.directory, self.path, self.rules = directory, path, rules
        self.stop = stop
        self.cancel = threading.Event()

    def active(self):
        from . import carried, decision_records
        if self.cancel.is_set() or self.stop and self.stop():
            return False
        if decision_records.exchanged(self.directory):
            carried.ledger_exchanged(self.directory)
            return False
        return True

    def rest(self, start):
        duration = time.monotonic() - start
        if duration > .2:   # a slow disk or a busy retry must not hold up service shutdown
            self._wait(duration)
        else:
            self.cancel.wait(duration)

    def pause(self, seconds):
        self._wait(seconds)

    def _wait(self, seconds):
        until = time.monotonic() + seconds
        while self.active() and (left := until - time.monotonic()) > 0:
            self.cancel.wait(min(.2, left))

    def transaction(self, db, action, *, write=False):
        """Retry only this transaction. Neither a failed read nor a failed commit advances a cursor."""
        delay = .05
        while self.active():
            try:
                with db:
                    db.execute("begin immediate" if write else "begin")
                    if write and not self.active():
                        raise Cancelled
                    return action()
            except sqlite3.OperationalError as exc:
                if not record_wait.busy(exc):
                    raise
                self.pause(delay)
                delay = min(5, delay * 2)
        raise Cancelled

    def check(self, db):
        for units in (False, True):
            pos = 0 if units else ""
            while True:
                start = time.monotonic()
                pos, different = self.transaction(db, lambda: _slice(db, self.rules, units, pos))
                self.rest(start)
                if pos is None:
                    break
                if different:
                    start = time.monotonic()
                    if self.transaction(db, lambda: _repair(db, self.rules, pos, units), write=True):
                        pos = 0
                    self.rest(start)

        def register():
            # Wait out any writer which could have changed a unit without recording a delta.
            # The next writer cannot begin until the mark is visible.
            tally.summing[self.path] = self
            return db.execute("select coalesce(max(rowid),0) from mes.field_tally_delta").fetchone()[0]

        def advance(final=False):
            # An exception (including at commit) discards all changes to this slice's totals.
            updated = {rule: sums.copy() for rule, sums in totals.items()}
            end, cursor, done = _sum(db, updated, last, mark, final=final)
            different = done and _summary(db, self.rules, updated, repair=final)
            return updated, end, cursor, done, different

        totals = _empty(self.rules)
        last = 0
        try:
            mark = self.transaction(db, register, write=True)
            while True:
                start = time.monotonic()
                totals, last, mark, done, different = self.transaction(db, advance)
                if done and not different:
                    return True
                self.rest(start)
                if done:
                    self.transaction(db, lambda: advance(True), write=True)
                    return True
        finally:
            if tally.summing.get(self.path) is self:
                del tally.summing[self.path]

    def run(self):
        from . import carried, decision_records, record_recovery

        refresh, delay, opening = False, 60, .05
        while self.active():
            try:
                # A reader waiting for a writer can spend the entire slice in
                # SQLite before seeing even one row. Retry outside the transaction.
                with closing(sqlite3.connect(":memory:", uri=True, timeout=SLICE, factory=record_wait.Ledger)) as db:
                    record_recovery.as_text(db, self.directory)
                    db.execute("attach database ? as mes", (Path(self.path).as_uri() + "?mode=rw",))
                    if refresh:
                        self.rules = self.transaction(db, lambda: _rules(db))
                    if self.check(db) and self.active():
                        with _lock:
                            if _jobs.get(self.path) is self:
                                del _jobs[self.path]
                    return
            except Cancelled:
                return
            except MissingParts:
                if self.active():
                    decision_records.forget(self.directory)
                    carried.ask_again(self.directory, "ledger")
                return
            except Rebuilt:
                refresh = True
                self.pause(1)
            except Exception as exc:
                if not self.active():
                    return
                if record_wait.busy(exc):  # even attaching the file may have to wait
                    self.pause(opening)
                    opening = min(5, opening * 2)
                    continue
                refresh = True
                logging.getLogger(__name__).error("Sample count comparison failed (%s). Retrying in %d s.",
                                                  type(exc).__name__, delay)
                self.pause(delay)
                delay = min(1800, delay * 2)
