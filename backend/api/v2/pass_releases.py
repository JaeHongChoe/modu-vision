"""Which photos and line records would count as passed after an act, and do not now?

A person's word against a picture, and what was found in the field about a model, hold passes that were given elsewhere
(``pass_stops.CONDITIONS``). An act that takes such a word away, an undo, another answer to a region or the deletion of
an inspection, lets them count again. This module says which, before anybody decides on it.

**The act itself is tried.** Its own writes are made inside a transaction and taken back; ``pass_stops.Stops`` is asked
of the same records with them and without them, as the notices ask it (``notice_follow._says_pass``). There is no second
rule here of what holds a pass: only which records have to be asked is chosen (``_asked``), and never too few.

**No promise rests on a stop that ends by itself** (R307, ``pass_stops.ENDING``): a ledger that is behind for a round, a
file or settings that cannot be read for a moment. Where only such a stop would hold a pass after the act, nobody can say
now whether it counts then, and both callers are refused (``UNSURE``).

**No question of a large ledger.** The question reads every record that says pass, up to three times, under the locks that
every inspection and decision of the project waits for, and judges each one the act can concern. Above ``BOUND`` records, or
``JUDGED`` of them to judge, it is not answered and both callers are refused (``MANY``). A route asks for the first before it
takes its lock (``require_countable``).

A route hands its writes to ``checked``. Without a question that only runs them: the act on its own page is not changed.
Two callers ask:

- ``asking``: nothing is stored, only the answer is wanted. The approval card is made this way, and a page can say it in
  its own confirmation. The writes are made through ``trial``, a connection that cannot commit.
- ``refusing``: the act is stored, unless something would count as passed by it. Asked in the transaction that stores it,
  since somebody can have passed the other photo after the card was shown."""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing, contextmanager
from contextvars import ContextVar

from . import read_form, record_wait, store
from .errors import ApiV2Error

CODE = "passes_released"
UNSURE = "passes_unconfirmed"
MANY = "passes_not_calculated"
# So that the whole question holds the locks for less than a second: three readings of all records, and 1.5 ms for a record
# that is judged with the act and without it (measured on the development server, 2026-12-29).
BOUND = 20_000   # records of the decision ledger, whatever they say
JUDGED = 200     # records of one reading that the act can concern


class Answered(Exception):
    """Ends a route that was only asked."""


class Question:
    """``found``: ``released`` of the act, None before it was asked."""

    def __init__(self, only):
        self.only, self.found = only, None


# The trial writes are rolled back. No file may move while they run.
simulating = ContextVar("simulating_pass_releases", default=False)
_question: ContextVar[Question | None] = ContextVar("pass_releases_question", default=None)


@contextmanager
def _asked_as(question):
    token = _question.set(question)
    try:
        yield question
    except Answered:
        pass
    finally:
        _question.reset(token)


def asking():
    """The route called inside answers into ``found`` and stores nothing."""
    return _asked_as(Question(only=True))


def refusing():
    """The route called inside refuses an act that would let anything count as passed (``CODE``, the counts in
    ``details``)."""
    return _asked_as(Question(only=False))


def asked():
    return _question.get() is not None


def only_asked():
    return asked() and _question.get().only


def told(found):
    """What would count as passed, in the words of every screen: ‘다른 검사 2건의 사진 3장, 라인 기록 1건’."""
    return ", ".join(text for text, number in (
        (f"다른 검사 {found['inspections']:,}건의 사진 {found['photos']:,}장", found["photos"]),
        (f"같은 검사의 사진 {found['here']:,}장", found["here"]),
        (f"라인 기록 {found['lines']:,}건", found["lines"])) if number)


def answer(found):
    """End the question with what was found: the question itself, the refusal, or nothing (nothing is released)."""
    question = _question.get()
    question.found = found
    if question.only:
        raise Answered()
    if found["total"]:
        raise ApiV2Error(409, CODE, f"이 작업을 하면 지금 합격이 아닌 {told(found)}이 합격이 됩니다.", details=found)


def checked(project, db, act, **about):
    """Run ``act`` (the writes of a route) on ``db``, the connection it writes through, and return what it gives.
    ``about``: what it is about (``released``)."""
    if asked():
        answer(released(project, db, act, **about))
    result = act()
    if own := about.get("own"):
        # A decision on a photo, a region or a line record has its own notice.
        # Trial writes above never reach this point.
        from . import notice_follow
        notice_follow.decided(db, own)
        notice_follow.decided_elsewhere(db, own)
    return result


def unsure():
    return ApiV2Error(409, UNSURE, "이 작업을 하면 지금 합격이 아닌 다른 사진이나 라인 기록이 합격이 되는지 확인할 수 없습니다. "
                      "잠시 뒤 다시 시도하십시오.")


def _many(db):
    """Reads the numbers of at most ``BOUND`` + 1 records, never all."""
    return db.execute("select id from mes.decisions limit 1 offset ?", (BOUND,)).fetchone() is not None


def many(project):
    """Whether the ledger has more records than the question may read. For a caller that holds no lock yet."""
    from . import decision_records, inspection

    directory = store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        return False
    with inspection.store_busy(), decision_records.preview_connection(directory, as_is=True) as db:
        return _many(db)


def _too_many():
    return ApiV2Error(409, MANY, "확인할 판정 기록이 많아 이 작업으로 합격이 되는 사진이나 라인 기록을 미리 계산하지 않습니다. "
                      "화면에서 직접 처리하십시오.")


def require_countable(project):
    """For a route, before it takes its lock. Without a question nothing is counted: the act on its own page stays."""
    if asked() and many(project):
        raise _too_many()


def _no_commit(action, first, *_):
    return sqlite3.SQLITE_DENY if action == sqlite3.SQLITE_TRANSACTION and first == "COMMIT" else sqlite3.SQLITE_OK


def _leave_logs(db, files):
    """A process that ended suddenly leaves the log of its last writes beside a store. The last writer to close moves it
    into the store; a question leaves both files as they are. (Python before 3.12 cannot ask for it: the log is moved, and
    the content stays the same.)"""
    if hasattr(db, "setconfig") and all(file.with_name(file.name + "-wal").exists() for file in files):
        db.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)


@contextmanager
def trial(project, root=None):
    """For a question alone: a connection that writes as the route's own does, to the decision ledger and to one
    inspection (``root``), and can commit nothing. Everything is taken back when it closes. So is the shape of this version
    that an older inspection gets here, by the step that reads it and that an approved write makes first
    (``inspection.connection``). A ledger of an earlier version is not brought to it for a question: the page of the
    project does that first."""
    from . import carried, decision_records, inspection, inspection_counts, record_recovery

    directory = store.v2_dir(project)
    ledger = directory / decision_records.FILE
    if not ledger.is_file() or root is not None and not store.run_file(root):
        raise read_form.refused()
    with (inspection.store_busy(), store.project_lock(project),
          closing(sqlite3.connect(root / "run.sqlite" if root else ":memory:", timeout=15,
                                  factory=record_wait.Ledger)) as db):
        if root:
            db.row_factory = sqlite3.Row
        record_recovery.as_text(db, directory)
        db.execute("attach database ? as mes", (str(ledger),))
        _leave_logs(db, [ledger, *([root / "run.sqlite"] if root else [])])
        if not decision_records.writable(db):
            raise read_form.refused()
        db.set_authorizer(_no_commit)
        db.execute("begin immediate")
        try:
            if root:
                carried.began_write(db)
                if not inspection_counts.shaped(db):
                    inspection_counts.shape(db, root)
            yield db
        finally:
            db.rollback()


@contextmanager
def _taken_back(db):
    db.execute("savepoint pass_releases")
    token = simulating.set(True)
    try:
        yield
    finally:
        simulating.reset(token)
        db.execute("rollback to pass_releases")
        db.execute("release pass_releases")


def released(project, db, act, *, own=(), run=None, after=None):
    """What counts as passed after ``act`` and does not before it. ``db``: the connection the act writes through, inside
    its transaction, with the ledger attached.

    ``own``: the ledger numbers of the photo or the line record it is about; ``run``: the whole inspection it is about.
    ``after``: the project's settings with the act, where it changes them as well.

    ``photos`` of ``inspections`` other than the acted-on one, ``here``: photos of the same inspection, the acted-on one
    included, ``lines``: line records, and their sum, ``total``. Raises ``unsure`` where nobody can say it now, and
    refuses what is above the two bounds here as well: records can have come since the route asked."""
    from .pass_stops import ENDING, Stops

    if _many(db):
        raise _too_many()
    state = store.metadata(project)[0]
    after = state if after is None else after
    directory = store.v2_dir(project)
    if not db.in_transaction:
        db.execute("begin immediate")
    own, pictures = tuple(own), _pictures(db, own, run)
    rules, unlinked, names = _rules(db), _unlinked(db, state), _names(db, own, run)

    def passing(rows, settings, *, then=False):
        """``then``: with the act. A stop that ends by itself holds nothing for longer than this moment."""
        if len(rows) > JUDGED:
            raise _too_many()
        stops, modes, found = Stops(project, settings, db, lasting=True), {}, set()
        for identifier, body in rows:
            says, stop = _said(directory, body, settings, stops, modes)
            if says and then and stop in ENDING:
                raise unsure()
            if says and not stop:
                found.add(identifier)
        return found

    with _taken_back(db):
        act()
        # A deleted inspection is not opened any more: what its own file held is held no longer.
        opened = run is not None and _held(Stops(project, state, db, lasting=True), run) and not _held(
            Stops(project, after, db, lasting=True), run)
        found = passing(_asked(db, own, pictures | _pictures(db, own, run), names=names | _names(db, own, run),
                               run=run if opened else None,
                               every=bool(unlinked - _unlinked(db, after))), after, then=True)
        models = {json.loads(key)[0] for key, _ in rules ^ _rules(db)}
    if models:
        # Other evidence about a model concerns its passes of any picture: those of a rule that keeps them back now.
        before = Stops(project, state, db, lasting=True)
        closed = [rule for model, rule in _judged_by(db, models) if before.evidence_closed(model, json.loads(rule))]
        if closed:
            with _taken_back(db):
                act()
                found |= passing(_asked(db, (), set(), rules=closed), after, then=True)
    rows = db.execute("select id,body from mes.decisions where id in (select value from json_each(?))",
                      (json.dumps(sorted(found)),)).fetchall() if found else []
    return _counted(found - passing(rows, state), own, run)


def _said(directory, body, state, stops, modes):
    """Does the record say pass, and what stops it? One that nobody can interpret says it neither with the act nor
    without."""
    from . import decision_records, notice_follow, record_recovery

    item = record_recovery.readable(body)
    try:
        says = item is not None and notice_follow._says_pass(directory, item, state, stops, modes) is True
        return says, stops.reason(item) if says else None
    except decision_records.ODD:
        return False, None


def _held(stops, run):
    return stops.inspection(run) is not None


def _counted(found, own, run):
    from .record_recovery import photo_key

    here = {run} if run else {key[0] for one in own if (key := photo_key(one))}
    photos = [key for one in found if (key := photo_key(one))]
    others = [key for key in photos if key[0] not in here]
    counts = dict(photos=len(others), inspections=len({key[0] for key in others}), here=len(photos) - len(others),
                  lines=len(found) - len(photos))
    return dict(counts, total=len(found))


def _rules(db):
    """What was found in the field, by the rule it was found under (``field_evidence.read``)."""
    return {tuple(row) for row in db.execute("select key,body from mes.field_summary")}


def _unlinked(db, state):
    """The rejects whose photo nobody can name: each holds every pass while its inspection is there."""
    from .inspection import deleted_run_ids

    deleted = deleted_run_ids(state)
    return {(identifier, run) for identifier, run in db.execute("select id,run from mes.unlinked_words") if run not in deleted}


# A record that says pass, whatever holds it, with what the questions below read of it.
_SAID_PASS = """select id,body from (select id,case when json_valid(body) then body end as body from mes.decisions)
           where json_extract(body,'$.verdict')='합격'"""


def _judged_by(db, models):
    """``(model, rule)`` of the passes that these models gave: the frozen rule of their field evidence."""
    return db.execute(f"""select distinct json_extract(body,'$.modelId'),json_extract(body,'$.fieldAssignment.config')
                          from ({_SAID_PASS}) where json_extract(body,'$.humanVerdict') is null
                          and json_type(body,'$.fieldAssignment.config')='object'
                          and json_extract(body,'$.modelId') in (select value from json_each(?))""",
                      (json.dumps(sorted(models)),)).fetchall()


def _pictures(db, own, run):
    """The pictures that somebody's word in the acted-on place is about."""
    ids = json.dumps(own)
    found = {row[0] for row in db.execute("""with own as (select value as id from json_each(:ids))
        select pixels from mes.photo_decisions where run=:run or run||'-'||pid in (select id from own)
        union select pixels from mes.deleted_words where run=:run
        union select pixels from mes.line_words where id in (select id from own)
        union select json_extract(case when json_valid(body) then body end,'$.pixels') from mes.decisions
              where id in (select id from own)""", dict(ids=ids, run=run))}
    return found - {None}


def _names(db, own, run):
    """The file names of the photos in the acted-on place. A reject on a name holds the model's own passes on the line of
    every photo with it, whatever the picture (``carried.standing``)."""
    return {name for name, in db.execute("""select name from mes.photo_decisions
                where run=:run or run||'-'||pid in (select value from json_each(:own))""",
                                         dict(run=run, own=json.dumps(own))) if name}


def _asked(db, own, pictures, *, names=(), run=None, every=False, rules=()):
    """The records that say pass and that the act can concern: the acted-on ones, every one of the same pictures, every
    one whose picture its record does not name, and the model's own on the line of a photo with one of these ``names``. ``run``: also all of this inspection; ``every``: all there are;
    ``rules``: only the model's passes judged by one of these. One more than ``JUDGED`` at most."""
    most = f"limit {JUDGED + 1}"
    if rules:
        return db.execute(f"""{_SAID_PASS} and json_extract(body,'$.humanVerdict') is null
                              and json_extract(body,'$.fieldAssignment.config') in (select value from json_each(?)) {most}""",
                          (json.dumps(rules),)).fetchall()
    if not (pictures or names or run or every):
        return db.execute(f"{_SAID_PASS} and id in (select value from json_each(?)) {most}", (json.dumps(own),)).fetchall()
    return db.execute(f"""with pictures as (select value as pixels from json_each(:pictures)),
        another as (select run||'-'||pid as id from mes.photo_decisions
                    where pixels is not null and pixels not in (select pixels from pictures))
        {_SAID_PASS} and (:every or id in (select value from json_each(:own))
            or :run is not null and id>=:run||'-' and id<:run||'.'
            or json_extract(body,'$.pixels') in (select pixels from pictures)
            or json_extract(body,'$.pixels') is null and json_extract(body,'$.source') is not 'api'
               and id not in (select id from another)
            or json_extract(body,'$.source')='api' and json_extract(body,'$.humanVerdict') is null
               and json_extract(body,'$.name') in (select value from json_each(:names)))
        {most}""", dict(pictures=json.dumps(sorted(pictures)), own=json.dumps(own), run=run, every=int(every),
             names=json.dumps(sorted(names)))).fetchall()
