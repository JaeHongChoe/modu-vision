"""Which human decisions on a photo currently stand, and which inspections repeat them.

A person's decision is repeated on identical evidence in later inspections and line requests
(inspection_evidence.inherit). A repeat is valid only while every current human decision on those pixels
agrees; any doubt returns the photo to a person. This index lives in the project decision ledger and is
written in the same transaction as each decision:

- ``photo_decisions``: one row per photo a person has decided themselves, with the order in which the
  decisions were made (``seq``). The order never comes from an inspection's creation time or the clock.
- ``photo_disputes``: the decided photos a second person disagreed about. What the first person said stays
  in ``photo_decisions``; until someone decides the photo again nothing is repeated or passed for it.
- ``photo_copies``: one row per photo that repeats such a decision, naming its original.
- ``carry_pending``: repeats whose basis changed and that still have to be returned to review.
- ``line_copies``: line answers that repeated such a decision, and what became of them.

The first four are derived from the inspections, and so is the stored decision record of every inspected
photo (and through it the trends and counts). None of it is trusted as stored. Every inspection file
carries a change mark that any write to its decisions replaces (``mark_schema``), and the ledger notes the
mark it last followed (``carry_runs``, in the same transaction as the write). The first time a project is
used after a start the two are compared, and every inspection whose marks differ, or that has none (an
earlier version, a restore, an interrupted write), is read again: its part of the index and its decision
records are written from it (``rebuild``). A restore removes the ledger's notes, so everything is read
again. The same happens whenever an inspection turns out to disagree with the index. Decisions recorded
before this index existed have no order (``seq`` 0), so a reject among them wins.

A change that takes the basis away from repeats marks every one of them in the changing decision's own
transaction (the queue, the stored record of each repeat, the line records). The inspections that hold
the repeats are separate files and are corrected right after the commit, each on its own; one that
cannot be written at that moment stays queued, is tried again by the follow-up loop, and is not read
before it has been corrected.
"""
import asyncio
from collections import deque
from contextlib import closing, contextmanager, nullcontext
from datetime import datetime, timezone
import functools
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
import threading
import time

from PIL import Image

from backend.kept_line_photos import is_kept_soon, kept_picture, which_kept
from . import record_wait
from . import approval_revision, decision_reasons, decision_records, doubted_values, history_entries, inspection_evidence, line_stops, live_copies, opinions, pass_invariant, pass_releases, photo_history, read_form, record_recovery, review_claims, store, stored_values, verdicts
from .errors import ApiV2Error, record_in_use
from .verdicts import DELETED_REJECT

# 5: every photo and line record derived from its whole history again (verdicts); 6: no pass is carried;
# 7: whoever undoes has no earlier statement on the item either; 8: the inspections, the ledger and the index are
# compared in every direction (record_recovery); 9: a line record that waits says whether a word against passing stands in it
# (``line_word``).
VERSION = 9
SOURCE_CHANGED = "source_decision_changed"
CONFLICT = "conflicting_decisions"
SOURCE_WAITING = decision_reasons.SOURCE_WAITING
UNVERIFIED = "unverified_source"   # a line pass of an earlier version whose original cannot be identified
# A line request that named a part and repeated a person's decision on the same picture (an earlier version kept
# such answers; ``line_inference.SAME_PHOTO_OTHER_PART``): on the line a verdict is never given to another part.
OTHER_PART = "same_photo_other_part"
# No pass is carried (this release): a pass an earlier version repeated from another record waits for a person.
PASS_NOT_CARRIED = "carried_pass_ended"
# The index word of a photo an undo left at re-check: no decision, but a person's word that is not a confirmed pass.
HELD_WORD = "REVIEW"
LINE_ALERT = "line_pass_withdrawn"
# A line answer that repeated a decision: still doing so; decided by a person since (it is followed all the
# same, an undo brings the repeat back); no longer a pass and waiting for a person; decided after that.
CARRIED, DECIDED, WITHDRAWN, SETTLED = "carried", "decided", "withdrawn", "settled"
# Every line record that is a pass only because it repeats a person's decision. Each has a row in
# ``line_copies``; one without is a record of an earlier version (``adopt_lines``).
LINE_REPEAT = ("json_extract(body,'$.source')='api' and json_extract(body,'$.verdict')='합격' "
               "and json_extract(body,'$.carriedDecision.sourceRun') is not null "
               "and json_extract(body,'$.humanVerdict') is null")
# Line passes of an earlier version that repeated a person's decision and that one person then confirmed:
# that version dropped what the answer repeated (``carriedDecision``) and its ``line_copies`` row, so
# nothing follows them (``adopt_lines``). This version keeps ``initialCarriedDecision`` on every such record.
LINE_UNLINKED = ("json_extract(body,'$.source')='api' and json_extract(body,'$.verdict')='합격' "
                 "and json_extract(body,'$.humanVerdict') is not null "
                 "and json_extract(body,'$.carriedDecision') is null "
                 "and json_extract(body,'$.initialCarriedDecision') is null "
                 "and json_extract(body,'$.sourceDecisionChanged') is null "
                 "and coalesce(json_extract(body,'$.initialReasons[0]'),json_extract(body,'$.initialReasons'))='operator_decision'")
# Line records whose stored verdict cannot be read as it is: a first answer of reject that is stored as something
# else, or a history without a first answer. The derivation never leaves one; a ledger put back by hand can hold one.
LINE_RESTATE = ("json_extract(body,'$.source')='api' and (json_extract(body,'$.initialVerdict')='불합격' "
                "and json_extract(body,'$.verdict')<>'불합격' or json_type(body,'$.initialVerdict') is null "
                "and json_array_length(body,'$.overrideHistory')>0)")
# The word of such a reject on its picture is no part of the record: a ledger put back can hold one that fell behind.
LINE_REJECTED = ("json_extract(body,'$.source')='api' and json_extract(body,'$.initialVerdict')='불합격' "
                 "and json_array_length(body,'$.overrideHistory')>0")
# A reject that a start wrote into a damaged line record in the form of 2026-12-23 (``history_entries.of_line``): until
# 2026-12-24 it was read as an entry nobody can read, so the pass of one other person ended it.
LINE_RECOVERED = ("json_extract(body,'$.source')='api' and json_extract(body,'$.overrideHistory[0].event')='decision'")
# A pass of a person on a line record: at each start those are derived again whose own history does not support it.
LINE_GOOD = ("json_extract(body,'$.source')='api' and json_extract(body,'$.humanVerdict')='OK' "
             "and json_extract(body,'$.verdict')='합격'")
# Only an inspected photo with a person's word can be missing from the inspection index.
INSPECTED = """case when json_valid(body) then json_extract(body,'$.source') in ('run','watch')
               and json_extract(body,'$.humanVerdict') is not null end"""
# Every photo record that still says it took a pass over from another record (``end_carried_passes``).
PHOTO_REPEAT = ("json_extract(body,'$.source') in ('run','watch') and json_extract(body,'$.decisionSourceRun') is not null "
                "and json_extract(body,'$.verdict') not in ('불합격','재검')")
SHOWN = 20
REQUEST_SECONDS = 1   # how long a request waits for an inspection that is busy before leaving it queued
RETRY_SECONDS = 5
_built = set()   # project stores whose index was read from the inspections by this process
_empty = set()   # those that had no judgement and no ledger: there is nothing to write down (``born``)
_stale = set()   # stores where an inspection disagreed with the index: it is read again before its next use
_dirty = set()   # stores with repeats still waiting to be returned
_open = {}       # stores with a decision that queued repeats and has not yet returned them itself
_unindexed = set()  # ledgers whose records could not be indexed for line repeats
_guard = threading.Lock()
_checking = {}   # project stores whose inspections are being read again right now: dict(done=, total=)
_comparing = {}  # the one thread a store is compared on because a request needed it: (thread, when its wait ends)
_without_settings = set()  # stores that were compared while their settings were damaged (``_catalogue``)
_behind = {}     # stores to compare again, because the ledger does not follow an inspection: {the differences that asked}
_read_again = {}   # {store: the inspections that comparison reads whatever their mark says} (``doubted_values``)
_found = set()   # (inspection folder, photo) that were named for it and not read since (``unreadable_action``)
_failed = {}     # stores whose last such comparison failed: (when it may be tried again, the exception)
_failures = {}   # ... and how many in a row
FAILURES = 2     # so many, and the project counts as one that did not start (``_compare``)
# How long the service start waits for one project's check. An ordinary start needs a few hundredths of a
# second per project. The first start after an upgrade or a restore reads every inspection again, which
# takes seconds per 100,000 inspected photos: the service then starts and the project answers "not ready".
START_WAIT_SECONDS = 1.5
LINE_WAIT_SECONDS = .5
_inspection_only = set()
CHECK_RUNNING = "upgrade_check_running"
CHECK_MESSAGE = ("업그레이드 확인을 진행하는 중입니다. 이전 검사 기록을 다시 읽어 판정을 대조하고 있습니다 "
                 "(검사 기록 {done}/{total}건). 확인이 끝날 때까지 이 프로젝트의 검사와 판정은 응답하지 않습니다. "
                 "잠시 뒤 다시 시도하십시오.")
START_MESSAGE = ("서버를 시작하면서 이 프로젝트의 판정 기록을 확인하고 있습니다. "
                 "확인이 끝날 때까지 검사와 판정은 응답하지 않습니다. 잠시 뒤 다시 시도하십시오.")
CHECK_FAILED = "upgrade_check_failed"
CHECK_FAILED_MESSAGE = ("이 프로젝트의 검사 기록과 판정을 대조하지 못했습니다. 대조를 마칠 때까지 검사와 판정을 표시하지 않습니다. "
                        "잠시 뒤 다시 시도하고, 계속되면 서버 관리자에게 알리십시오.")
_mine = threading.local()


def schema(db):
    db.execute("""create table if not exists mes.photo_decisions(
        run text not null, pid integer not null, pixels text, name text, decision text not null,
        seq integer not null, trial integer not null, sorting integer not null, fingerprint text,
        primary key(run, pid))""")
    db.execute("create index if not exists mes.photo_decisions_pixels on photo_decisions(pixels) where pixels is not null")
    # The most recent decision on a file name is read from the end of this index, never by reading them all.
    db.execute("drop index if exists mes.photo_decisions_name")
    db.execute("create index if not exists mes.photo_decisions_name_seq on photo_decisions(name, seq)")
    db.execute("create table if not exists mes.photo_disputes(run text not null, pid integer not null, primary key(run, pid))")
    db.execute("""create table if not exists mes.photo_copies(
        run text not null, pid integer not null, source_run text not null, source_pid integer,
        pixels text, decision text not null, trial integer not null, sorting integer not null,
        primary key(run, pid))""")
    db.execute("create index if not exists mes.photo_copies_source on photo_copies(source_run, source_pid)")
    db.execute("create index if not exists mes.photo_copies_pixels on photo_copies(pixels) where pixels is not null")
    db.execute("""create table if not exists mes.carry_pending(
        run text not null, pid integer not null, reason text not null, actor text,
        found integer not null default 0, primary key(run, pid))""")
    if "found" not in {column[1] for column in db.execute("pragma mes.table_info(carry_pending)")}:
        try:
            db.execute("alter table mes.carry_pending add column found integer not null default 0")
        except sqlite3.OperationalError as exc:
            if "duplicate column" not in str(exc):  # another connection added it first
                raise
    db.execute("create table if not exists mes.carry_runs(run text primary key, mark text)")
    if "mark" not in {column[1] for column in db.execute("pragma mes.table_info(carry_runs)")}:
        try:
            db.execute("alter table mes.carry_runs add column mark text")
        except sqlite3.OperationalError as exc:
            if "duplicate column" not in str(exc):
                raise
    db.execute("""create table if not exists mes.carry_index(
        id integer primary key check(id=1), version integer not null, next integer not null,
        returned integer not null default 0, at text)""")
    # Which photos ``returned`` counts (S60). A version before this table only counted them.
    db.execute("""create table if not exists mes.carry_returned(
        run text not null, pid integer not null, at text not null, primary key(run, pid)) without rowid""")
    db.execute("""create table if not exists mes.line_copies(
        id text primary key, source_run text not null, source_pid integer, pixels text,
        decision text not null, state text not null, reason text, at text)""")
    db.execute("create index if not exists mes.line_copies_source on line_copies(source_run, source_pid)")
    db.execute("create index if not exists mes.line_copies_pixels on line_copies(pixels) where pixels is not null")
    db.execute("create index if not exists mes.line_copies_state on line_copies(state, at)")
    # What a person's action on a line record says against passing the same picture elsewhere (``line_word``).
    db.execute("""create table if not exists mes.line_words(
        id text primary key, pixels text not null, word text, seq integer)""")
    db.execute("create index if not exists mes.line_words_pixels on line_words(pixels) where word is not null")
    # What each person says about a picture in the inspections that were deleted (``keep_words``): a copy of what the ledger
    # says. ``deleted_read``: the inspections it was read of, and what was written then (``_digests``).
    db.execute("""create table if not exists mes.deleted_words(
        run text not null, pid integer not null, pixels text not null, person text, opinion text not null, at text not null)""")
    db.execute("create index if not exists mes.deleted_words_pixels on deleted_words(pixels)")
    # And what they say about a picture whose photo number has another one now (``displace``): ``run`` is a ``_moved`` key.
    db.execute("create index if not exists mes.deleted_words_moved on deleted_words(run) where instr(run,'#')>0")
    db.execute("create table if not exists mes.deleted_read(run text primary key, words text)")
    if "words" not in {column[1] for column in db.execute("pragma mes.table_info(deleted_read)")}:
        try:
            db.execute("alter table mes.deleted_read add column words text")
        except sqlite3.OperationalError as exc:
            if "duplicate column" not in str(exc):
                raise
    # What the upgrade did with the line passes of earlier versions (``adopt_lines``), for the administrator.
    db.execute("""create table if not exists mes.carry_lines(
        id integer primary key check(id=1), tracked integer not null default 0,
        withdrawn integer not null default 0, unverified integer not null default 0, at text)""")
    # Line passes that one person made, while the two-person confirmation selected them, before a different
    # person had to confirm such a pass. Listed once (``list_single_line_passes``), never rewritten.
    db.execute("""create table if not exists mes.line_single_passes(
        id text primary key, name text, part text, reviewer text, at text)""")
    db.execute("""create table if not exists mes.line_single_checked(
        id integer primary key check(id=1), at text, count integer not null)""")
    legacy_schema(db)
    record_recovery.schema(db)
    path = next((row[2] for row in db.execute("pragma database_list") if row[1] == "mes"), None)
    if path not in _unindexed:
        try:
            # Finds the line passes that repeat a decision without reading every record.
            db.execute(f"create index if not exists mes.decisions_line_repeat on decisions(id) where {LINE_REPEAT}")
            made = db.execute("select sql from mes.sqlite_master where name='decisions_line_unlinked'").fetchone()
            if made and LINE_UNLINKED not in made[0]:   # an earlier version's, which passes over a reason kept as one text
                db.execute("drop index mes.decisions_line_unlinked")
            db.execute(f"create index if not exists mes.decisions_line_unlinked on decisions(id) where {LINE_UNLINKED}")
            db.execute(f"create index if not exists mes.decisions_line_restate on decisions(id) where {LINE_RESTATE}")
            db.execute(f"create index if not exists mes.decisions_line_rejected on decisions(id) where {LINE_REJECTED}")
            db.execute(f"create index if not exists mes.decisions_line_recovered on decisions(id) where {LINE_RECOVERED}")
            db.execute(f"create index if not exists mes.decisions_line_good on decisions(id) where {LINE_GOOD}")
            db.execute(f"create index if not exists mes.decisions_inspected_words on decisions(id) where {INSPECTED}")
            db.execute(f"create index if not exists mes.decisions_photo_repeat on decisions(id) where {PHOTO_REPEAT}")
        except sqlite3.OperationalError:
            # A record that cannot be read as JSON. The same records are then found by reading them all.
            _unindexed.add(path)
            logging.getLogger(__name__).warning("The line repeat index could not be made", exc_info=True)


def born(db, directory):
    """In the transaction that makes a ledger, or completes one with numbers only (``ledger_mark.numbers_only``). The
    comparison of a project without judgements and without a ledger writes nothing down, so the ledger that is made later
    says it here: all its records are this version's, and the next start does not take them for an earlier one's."""
    with _guard:
        if str(directory) not in _empty:
            return   # not compared yet, or a ledger that was lost: the comparison reads everything
        _empty.discard(str(directory))
    db.execute("insert or ignore into mes.carry_index values(1,?,1,0,null)", (VERSION,))
    db.execute("insert or ignore into mes.line_single_checked values(1,?,0)", (datetime.now(timezone.utc).isoformat(),))
    from . import field_reviews
    field_reviews.born(db)


_KEYS = ("run", "pid", "pixels", "name", "decision", "seq", "trial", "sorting", "fingerprint", "disputed")
_COLUMNS = ("run,pid,pixels,name,decision,seq,trial,sorting,fingerprint,"
            "exists(select 1 from mes.photo_disputes x where x.run=photo_decisions.run and x.pid=photo_decisions.pid)")


def _row(row):
    item = dict(zip(_KEYS, row))
    item["reject"] = item["decision"] == "NG" and not item["sorting"]
    # A photo two people disagree about weighs like a reject wherever the same picture is inspected.
    item["weighs"] = item["reject"] or bool(item.get("disputed") and not item["sorting"])
    return item


def is_category(mode, decision, failed_photo, closed_with_reason=False):
    """A sorting class is a name, never a verdict. Closing an unprocessed photo is always a reject."""
    return mode == "sorting" and not (decision == "NG" and (failed_photo or closed_with_reason))


def _next(db):
    if not db.execute("update mes.carry_index set next=next+1 where id=1").rowcount:
        # No index yet: the first start of this version ends what an earlier one carried (``end_carried_passes``)
        # before it reads the inspections. Count on from the highest order number stored, as version 0, so that
        # the reading that follows is still the full one (``rebuild``).
        top = max(db.execute("select coalesce(max(seq),0) from mes.photo_decisions").fetchone()[0],
                  db.execute("select coalesce(max(seq),0) from mes.line_words").fetchone()[0])
        db.execute("insert into mes.carry_index values(1,0,?,0,null)", (top + 1,))
    return db.execute("select next from mes.carry_index where id=1").fetchone()[0]


def next_seq(db):
    """The order number of a person's action (``verdicts``: ``seq``), from the project's one counter."""
    return _next(db)


def require_not_queued(db, run, pid):
    """A repeat whose original changed is taken back first; a decision on what it showed is stale."""
    if db.execute("select 1 from mes.carry_pending where run=? and pid=?", (run, pid)).fetchone():
        raise ApiV2Error(409, "revision_conflict", "최신 검사 결과를 다시 확인하십시오.")


def _key(project):
    return store.v2_key(project)


# ------------------------------------------------------------------ change marks

def mark_schema(db, *, touch=False):
    """In an inspection file: a mark that every write to its decisions replaces, whoever makes it.

    ``mark`` is the current one, ``first`` the one the file was given, and ``began`` the one that stood when
    the write transaction in progress started (``began_write``). ``touch`` replaces the mark for a write
    that was made before its table had a trigger."""
    tables = {row[0] for row in db.execute("select name from main.sqlite_master where type='table'")}
    if "photos" not in tables:
        return False
    if "change_mark" not in tables:
        db.execute("""create table main.change_mark(
            id integer primary key check(id=1), mark text not null, began text, first text)""")
        db.execute("insert into main.change_mark select 1, m, m, m from (select lower(hex(randomblob(12))) as m)")
    bump = BUMP
    columns = {row[1] for row in db.execute("pragma main.table_info(photos)")}
    watched = ",".join(name for name in ("decision", "reviewer", "reviewedAt", "result") if name in columns)
    db.execute(f"create trigger if not exists main.mark_photos_update after update{' of ' + watched if watched else ''} "
               f"on photos {bump}")
    db.execute(f"create trigger if not exists main.mark_photos_delete after delete on photos {bump}")
    if "evidence" in tables:
        for event in ("insert", "update", "delete"):
            db.execute(f"create trigger if not exists main.mark_evidence_{event} after {event} on evidence {bump}")
    mark_actions(db)
    if touch:
        db.execute("update main.change_mark set mark=lower(hex(randomblob(12)))")
    return True


BUMP = "begin update change_mark set mark=lower(hex(randomblob(12))); end"


def _events(table):
    return {f"mark_{table}_{event}" for event in ("insert", "update", "delete")}


def mark_actions(db):
    """The mark moves with what each row of a history means (``photo_history.ACTIONS``) as well. An inspection of an earlier
    version gets this with its next decision, or when it is read again: a start does not read it for that (``_mark``)."""
    if marked(db) and db.execute("select 1 from main.sqlite_master where name='decision_actions' and type='table'").fetchone():
        for event in ("insert", "update", "delete"):
            db.execute(f"create trigger if not exists main.mark_actions_{event} after {event} on decision_actions {BUMP}")


def marked(db):
    return db.execute("select 1 from main.sqlite_master where name='change_mark'").fetchone() is not None


def began_write(db):
    """At the start of a write to an inspection: remember the mark that stood before it."""
    if marked(db):
        db.execute("update main.change_mark set began=mark")


def sync(db, root, *, force=False):
    """At the end of a write that kept the ledger in step with the inspection: the ledger follows its mark.

    Only when the ledger followed the mark that stood before this write. A write that came from somewhere
    else in between (or an index that is known to be stale) leaves the marks different, and the inspection
    is read again at the next start. ``force``: the inspection has just been read in full."""
    key = str(root.parent.parent)
    if not force and (key not in _built or key in _stale):
        return
    if not marked(db):
        return
    done = db.execute("""insert into mes.carry_runs(run,mark) select ?,m.mark from main.change_mark m
                         where ? or coalesce((select r.mark from mes.carry_runs r where r.run=?), m.first)=m.began
                         on conflict(run) do update set mark=excluded.mark""",
                      (root.name, int(bool(force)), root.name)).rowcount
    if done:
        db.execute("update main.change_mark set began=mark where began is not mark")


def _mark(root, lacks=None, *, timeout=30):
    """The mark of a stored inspection, or None when it has none, not all of its triggers, or cannot be read. ``lacks``:
    a further question about the open file; None as well when it is answered with yes."""
    try:
        with closing(sqlite3.connect((root / "run.sqlite").resolve().as_uri() + "?mode=ro", uri=True, timeout=timeout)) as db:
            names = {row[0] for row in db.execute(
                "select name from sqlite_master where name in ('change_mark','evidence') or name like 'mark!_%' escape '!'")}
            # All of its triggers, by name: a later version may have added some of its own. Those of ``mark_actions`` came
            # later: none of them is as good as all.
            needed = {"change_mark", "mark_photos_update", "mark_photos_delete"} | (_events("evidence") if "evidence" in names else set())
            if not needed <= names or names & (later := _events("actions")) not in (set(), later):
                return None
            row = db.execute("select mark from change_mark").fetchone()
            return row[0] if row and not (lacks and lacks(db)) else None
    except sqlite3.Error:
        return None


def _people(said):
    """``(person, opinion, at)`` of everybody whose good, or whose defect opinion that counts, stands on a ledger record
    (``said``: its ``opinions.Reading``). A repeated reject is its original's."""
    return [(o.person, o.opinion, o.at) for o in said.opinions
            if o.opinion == opinions.GOOD and o.stated or o in said.counting and o.act != verdicts.CARRIED]


def keep_words(db, run, state, deleted_at):
    """A deleted inspection has no say in what is repeated, but deleting it takes no reject back: what people said there
    about a picture that is known is kept apart, for ``deleted_reject`` alone (``words_of``)."""
    _write_words(db, run, words_of(db, run, state, deleted_at))


def words_of(db, run, state, deleted_at, only=None, unnamed=None):
    """The rows of ``deleted_words`` for one deleted inspection, read from the ledger, which is what stays. ``only``: of
    this photo alone (``displace``), whose picture is called ``unnamed`` where nothing has its identity.

    What cannot be read takes no reject away. A record speaks for its photo only when every entry of its history can be
    read (``opinions.whole``) and, where the index or the record knows a reject, that reject is among what it says. Of any
    other photo the reject that is known stands as nobody's, no good counts, and what was kept before stays: a start reads
    this again (``_words_that_differ``) when the index has forgotten the inspection. No good counts either of a record that
    the ledger itself does not let stand (``decision_records.unsupported``), as in ``deleted_reject``."""
    known = {pid: (pixels, bool(rejected)) for pid, pixels, rejected in db.execute(
        """select pid,coalesce(pixels,?4),decision='NG' from mes.photo_decisions p where run=?1 and sorting=0 and coalesce(pixels,?4) is not null
           and (?3 is null or pid=?3)
           and (decision='NG' or decision<>?2 and exists(select 1 from mes.photo_disputes x where x.run=p.run and x.pid=p.pid))""",
        (run, HELD_WORD, only, unnamed))}
    kept = {}
    for row in db.execute("select run,pid,pixels,person,opinion,at from mes.deleted_words where run=?", (run,)):
        kept.setdefault(row[1], []).append(tuple(row))
    rows, nobodys = [], {pid: pixels for pid, (pixels, rejected) in known.items() if rejected}
    for identifier, body in db.execute("select id,body from mes.decisions where id>=? and id<?", record_recovery.keys(run, only)):
        record = record_recovery.readable(body)
        key = record_recovery.photo_key(identifier)
        if record is None or key is None or key[0] != run:
            continue
        pid, there = key[1], known.get(key[1], (None, False))
        pixels = record.get("pixels") if isinstance(record.get("pixels"), str) and record["pixels"] else there[0] or unnamed
        if pixels is None:
            continue
        whole = opinions.whole(record)
        if whole and not (record.get("overrideHistory") or record.get("regionHistory") or record.get("regionDecisions")):
            if _rejected_there(record):
                nobodys[pid] = pixels   # an earlier version kept the reject without its history
            continue
        try:
            reading = opinions.reading(record, state)
            said, defect = _people(reading), any(one.opinion == opinions.DEFECT for one in reading.opinions)
        except (KeyError, TypeError, ValueError, AttributeError):
            whole, said, defect = False, [], False
        taken = whole and not decision_records.unsupported(record, state)
        if whole and (defect or not there[1] and not _rejected_there(record)):
            nobodys.pop(pid, None)
            kept.pop(pid, None)
        elif pid in known or _rejected_there(record) or _disputed_there(record):
            nobodys[pid] = there[0] or pixels
        if not taken:   # a good that does not count took no reject back that was said before it
            said = [word for word in said if word[1] == "NG"]
            said += [word for word in _rejects_in(record) if word[0] not in {person for person, _, _ in said}]
        rows += [(run, pid, pixels, person, opinion, at if _when(at) else deleted_at) for person, opinion, at in said
                 # (A trial's reject holds production, its pass gives nothing.)
                 if opinion == "NG" or not record.get("trial")]
    before = {row[:5] for one in (rows, *kept.values()) for row in one}
    rows += [row for row in ((run, pid, pixels, None, "NG", deleted_at) for pid, pixels in nobodys.items()) if row[:5] not in before]
    told = {row[:5] for row in rows}
    return rows + [row for one in kept.values() for row in one if row[:5] not in told]


def _moved(run, pid, pixels):
    """The key in ``deleted_words`` of what was said about a picture under a photo number that has another one now. It is the
    name of no inspection, so whatever becomes of that one, its deletion too, takes nothing of it away."""
    return f"{run}#{pid}#{pixels.removeprefix(BYTES)[:16]}"


BYTES = "sha256:"   # before the digest of a file: the only name of a picture whose identity nothing kept


def _by_bytes(db, root, pid, record, now):
    """Where nothing has the identity of the picture this record is about: its name by the digest of its file, and why it has
    no better one, when the inspection holds another picture under this number (``now``). Else None.

    The file of the photo says so: it is the very one that was judged, or it is what the inspection holds now. A file that
    cannot be read says neither, and one that is neither was exchanged afterwards. Then the inspection says whose number it is
    (``_same_photo``), and where that is silent too the word is kept apart: it could be about any picture."""
    from . import pass_stops

    judged, path = record.get("photoHash"), root / str(pid)
    if now is None or not isinstance(judged, str) or not judged or (found := _digest(path)) == judged:
        return None
    try:
        if found and pass_stops.picture(path) == now:
            return BYTES + judged, "moved"
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        found = None   # it cannot be opened: it says nothing either
    return None if _same_photo(db, pid, record, judged) else (BYTES + judged, "moved" if found else "picture")


def _same_photo(db, pid, record, judged):
    """Is this record about the photo that the inspection (``main``) has under this number, by what the inspection itself
    says? One action of the record in the history of the photo shows it: a number that was given twice has nothing in common.
    A photo whose file is gone for good keeps its reject so, and the project no hold. False: it is another one, or nothing
    says that it is the same."""
    content = (inspection_evidence.read(db, pid) or {}).get("photoContent")
    if content:
        return content == judged
    photo = db.execute("select name,decision from main.photos where id=?", (pid,)).fetchone()
    if photo is None or photo[0] != record.get("name"):
        return False
    entries, answers = (record.get(key) if isinstance(record.get(key), list) else [] for key in ("overrideHistory", "regionHistory"))
    if not entries and not answers:
        # An early version kept the verdict of a person without its history, in both places.
        return record.get("humanVerdict") in (None, photo[1])
    rows = db.execute("select event,decision,actor,at from main.decisions where pid=?", (pid,)).fetchall() if db.execute(
        "select 1 from main.sqlite_master where name='decisions'").fetchone() else ()
    here = {tuple(row) for row in rows} | {("region", *(answer.get(key) for key in ("decision", "actor", "at")))
                                           for answer in inspection_evidence.region_answers(db, pid)}
    said = [tuple(entry.get(key) for key in record_recovery.SAID) for entry in entries if isinstance(entry, dict)]
    said += [("region", *(answer.get(key) for key in ("decision", "actor", "at"))) for answer in answers if isinstance(answer, dict)]
    return any(_when(word[3]) and word in here for word in said if all(isinstance(part, str) for part in word[2:]))


def _readable_again(db, root, only=None):
    """Words that were kept apart because the file of their photo could not be read (``_by_bytes``): it can be read again and
    is the one that was judged. Where the photo under this number is that picture and its record has the rejects, nothing
    was ever apart. Otherwise the words are on a picture whose identity is known from here on (``linked``). Returns whether
    anything changed. Asked at every comparison of the inspection and with every answer to the photo."""
    changed = False
    for key, pid in db.execute("select id,pid from mes.unlinked_words where run=?1 and instr(id,'#')>0 and (?2 is null or pid=?2)",
                               (root.name, only)).fetchall():
        kept = db.execute("select pixels,person,opinion from mes.deleted_words where run=?", (key,)).fetchall()
        if not kept or kept[0][0] != BYTES + (_digest(root / str(pid)) or ""):
            continue
        try:
            data = (root / str(pid)).read_bytes()
            pixels = inspection_evidence.pixel_identity(data)
        except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
            continue
        record = record_recovery.record_of(db, root.name, pid)
        rejecting = {person for person, _, _ in _rejects_in(record)} | {
            answer.get("actor") for answer in record.get("regionHistory") or () if answer.get("decision") == "confirm"}
        if (pixels == (inspection_evidence.read(db, pid) or {}).get("pixels")
                and {row[1] for row in kept if row[2] == "NG"} <= rejecting):
            db.execute("delete from mes.unlinked_words where id=?", (key,))
            db.execute("delete from mes.deleted_words where run=?", (key,))
        else:
            linked(db, data, pixels)
        changed = True
    return changed


def linked(db, data, pixels):
    """The picture of this file has its identity now: what people said about it while only its bytes were known
    (``displace``) is a word on this picture from here on, and nothing is unlinked about it any more."""
    if not data or not pixels or not db.execute(
            "select 1 from mes.deleted_words where pixels>=? and pixels<? limit 1", (BYTES, BYTES[:-1] + ";")).fetchone():
        return
    known = BYTES + hashlib.sha256(data).hexdigest()
    keys = [row[0] for row in db.execute("select distinct run from mes.deleted_words where pixels=?", (known,))]
    db.executemany("delete from mes.unlinked_words where id=?", [(key,) for key in keys])
    if keys:
        db.execute("update mes.deleted_words set pixels=? where pixels=?", (pixels, known))


def displace(db, root, pid, state, *, strange=False):
    """Before the ledger's record and index row of a photo are written over: when they are about another picture than the
    inspection holds under this number now, what people said about that one goes on counting, exactly as in an inspection
    that was deleted (``deleted_reject``), and the operation page names it (``displaced_rejects``). An inspection file that
    came back older gives a number twice, and a newer one put back over it does so again. ``strange``: the caller knows by
    the bytes that it is another picture. ``state``: the settings, or a function that gives them. Returns whether it was."""
    run, identifier = root.name, f"{root.name}-{pid}"
    index = db.execute("select pixels,name from mes.photo_decisions where run=? and pid=?", (run, pid)).fetchone() or (None, None)
    at, body = db.execute(f"select at,{record_recovery.AS_FOUND} from mes.decisions where id=?", (identifier,)).fetchone() or (None, None)
    record = record_recovery.readable(body) or {}
    now = (inspection_evidence.read(db, pid) or {}).get("pixels")
    before = {pixels for pixels in (index[0], record.get("pixels")) if isinstance(pixels, str) and pixels}
    unnamed = why = None
    if not before:
        unnamed, why = (BYTES + record["photoHash"], "moved") if strange else _by_bytes(db, root, pid, record, now) or (None, None)
    if not strange and not unnamed and (now is None or not before - {now} or record.get("photoHash") and record["photoHash"] == _digest(root / str(pid))):
        return False   # (Where the bytes are the ones that were judged, the identity that differs is damage.)
    rows = words_of(db, run, state() if callable(state) else state, record_recovery.now(), only=pid, unnamed=unnamed)
    name = next((name for name in (record.get("name"), index[1]) if isinstance(name, str)), None)
    for pixels in {row[2] for row in rows if strange or row[2] != now}:
        key = _moved(run, pid, pixels)
        record_recovery.keep_displaced(db, key, at, body, name)
        if pixels == unnamed:
            if db.execute("select 1 from mes.deleted_words where run=?", (key,)).fetchone():
                continue   # it was kept before, and its picture can have its identity by now (``linked``)
            if any(row[2] == pixels and row[4] == "NG" for row in rows):
                record_recovery.unlink(db, key, run, pid, name, why)
        known = {tuple(row) for row in db.execute("select person,opinion,at from mes.deleted_words where run=?", (key,))}
        db.executemany("insert into mes.deleted_words values(?,?,?,?,?,?)",
                       [(key, *row[1:]) for row in rows if row[2] == pixels and row[3:] not in known])
    return True


def _digest(path):
    try:
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()
    except OSError:
        return None


def _displaced(db, root):
    """The photos of an inspection that is read again whose record or index row can be of another picture (``displace``)."""
    if not db.execute("select 1 from main.sqlite_master where name='evidence'").fetchone():
        return []
    known, unnamed = [(pid, pixels) for pid, pixels in db.execute(
        "select pid,pixels from mes.photo_decisions where run=? and pid>0 and pixels is not null", (root.name,))], []
    for identifier, pixels, judged, verdict, body in db.execute("""select id,json_extract(body,'$.pixels'),json_extract(body,'$.photoHash'),
            json_extract(body,'$.verdict'),body from mes.decisions where id>=? and id<?
            and case when json_valid(body) then json_array_length(body,'$.overrideHistory')>0
                or json_array_length(body,'$.regionHistory')>0 or json_extract(body,'$.humanVerdict')='NG' end""",
                                         record_recovery.keys(root.name)):
        if (key := record_recovery.photo_key(identifier, root.parent)) is None:
            continue
        if pixels is not None:
            known.append((key[1], pixels))
        elif verdict != verdicts.LABEL["OK"]:   # (of a pass there is no word to lose, and its file need not be read)
            unnamed.append((key[1], record_recovery.readable(body) or dict(photoHash=judged)))
    now = {}
    for pid, pixels in known:
        if pid not in now:
            now[pid] = (inspection_evidence.read(db, pid) or {}).get("pixels")
    return sorted({pid for pid, pixels in known if now[pid] is not None and now[pid] != pixels}
                  | {pid for pid, record in unnamed if pid not in now and _by_bytes(
                      db, root, pid, record, (inspection_evidence.read(db, pid) or {}).get("pixels"))})


def displaced_rejects(project, run=None):
    """The rejects that still stand of pictures whose photo number has another one now (``displace``), the newest first:
    for the operation status, or those of one inspection (``run``) for its page. None: there are none."""
    from . import inspection

    directory = store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        return None
    first, last = (run + "#", run + "$") if run else ("", "\uffff")
    with decision_records.preview_connection(directory, as_is=True) as db:   # a page waits for nobody who writes, and makes no table
        if not db.execute("select 1 from mes.sqlite_master where name='deleted_words'").fetchone():
            return None
        rows = db.execute("""select run,pid,pixels,max(at) from mes.deleted_words where instr(run,'#')>0 and run>=? and run<?
                             and opinion='NG' and pixels not like ? group by run,pid,pixels order by 4 desc,1""",
                          (first, last, BYTES + "%")).fetchall()   # (Those are ``unlinked_rejects``.)
        if not rows:
            return None
        state = store.metadata(project)[0]
        deleted, items = inspection.deleted_run_ids(state), []
        for key, pid, pixels, at in rows:
            home = key.partition("#")[0]
            if home not in deleted and deleted_reject(db, pixels, deleted, state):
                fact = db.execute("select fact from mes.damaged_decisions where id=?", (key,)).fetchone()
                items.append(dict(run=home, photoId=pid, name=json.loads(fact[0])["name"] if fact and fact[0] else None, at=at))
    return dict(count=len(items), items=items[:SHOWN]) if items else None


def _rejects_in(record):
    """``(person, "NG", at)`` of the last reject of the photo that each person gave in this history, whatever was said
    after it, as far as its entries can be read. (A repeated one is its original's.)"""
    history, found = record.get("overrideHistory"), {}
    for entry in history if isinstance(history, list) and not record.get("sorting") else ():
        if (isinstance(entry, dict) and entry.get("event") == "decision" and entry.get("decision") == "NG"
                and not (isinstance(entry.get("act"), dict) and entry["act"].get("kind") == verdicts.CARRIED)):
            actor = entry.get("actor")
            person = actor.strip() if isinstance(actor, str) and actor.strip() else None
            found[person] = (person, "NG", entry.get("at"))
    return list(found.values())


def _rejected_there(record):
    """Does the record itself say that a person's reject stands on its photo?"""
    return record.get("humanVerdict") == "NG" and not record.get("decisionSourceRun") and not record.get("sorting")


def _disputed_there(record):
    """... or that its photo waits because people differ (``record_recovery.word_in``), as far as its reasons say it?"""
    reasons = stored_values.reason_codes(record.get("reasons"))
    return (record.get("verdict") == "재검" and not record.get("decisionSourceRun") and not record.get("sorting")
            and reasons[:1] == ["changed_evidence"]
            and (len(reasons) == 1 or reasons[1] in (verdicts.DISPUTED, verdicts.REGION_DEFECT, verdicts.SETTLEMENT_OPEN)))


def _write_words(db, run, rows):
    db.execute("delete from mes.deleted_words where run=?", (run,))
    db.executemany("insert into mes.deleted_words values(?,?,?,?,?,?)", rows)
    db.execute("insert or replace into mes.deleted_read(run,words) values(?,?)", (run, _digests(rows).get(run, "")))


def _digests(rows):
    """``{inspection: what its rows of ``deleted_words`` are}``, in whatever order they are read."""
    found = {}
    for row in rows:
        found.setdefault(row[0], []).append(repr(tuple(row)))
    return {run: hashlib.sha256("\n".join(sorted(said)).encode()).hexdigest() for run, said in found.items()}


def _words_that_differ(db, deleted, state):
    """``deleted_words`` is a copy of what the ledger says, and no second truth: ``{inspection: its rows}`` of every deleted
    inspection whose copy is not what was written (a row is gone or another one, or an earlier version wrote it), read
    from the ledger again. Asked in every comparison (``rebuild``). What was written is compared and not the ledger with
    it: that would read every record of every deleted inspection at each start."""
    kept = _digests(db.execute("select run,pid,pixels,person,opinion,at from mes.deleted_words"))
    written = dict(db.execute("select run,words from mes.deleted_read"))
    archives = state.get("archivedInspections") or {}
    return {run: words_of(db, run, state, archives[run]["deletedAt"]) for run in sorted(deleted)
            if written.get(run) is None or written[run] != kept.get(run, "")}


def _when(at):
    try:
        found = datetime.fromisoformat(at)
    except (TypeError, ValueError):
        return None
    return found if found.tzinfo else None


def _said_on_the_line(db, pixels, state):
    """What people say on the line records of a picture, as ``deleted_reject`` compares it. A good on a photo that nothing
    proves to be this part's is no word on the picture (``line_word``). A record speaks only when the one reader takes every
    entry of its history (``history_entries.of_line``): any other could have been a newer reject, and ends nothing. Whether
    the record itself is a pass is not asked: its author has spoken also while a second person is asked."""
    words = []
    for body, in db.execute("select d.body from mes.line_words w join mes.decisions d on d.id=w.id where w.pixels=?", (pixels,)):
        if (record := record_recovery.readable(body)) is None or record.get("trial"):
            continue
        history = record.get("overrideHistory")
        if not isinstance(history, list) or not all(history_entries.of_line(entry, place) for place, entry in enumerate(history, 1)):
            continue
        try:
            words += [(person, opinion, _when(at), False) for person, opinion, at in _people(opinions.reading(record, state))
                      if opinion == "NG" or not verdicts.capture_unproven(record)]
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    return words


def deleted_reject(db, pixels, deleted, state):
    """Does a person's reject of this very picture, given in an inspection that was deleted or under a photo number that has
    another picture now (``displace``), still stand? It does until that person says something else of the picture later, in
    an inspection or on a line record; nobody else's word ends it. Where they reject it again, that reject is asked instead."""
    return bool(rejecters(db, pixels, deleted, state))


def rejecters(db, pixels, deleted, state):
    """The people whose rejects these are (``deleted_reject``); None among them: one that has no name any more."""
    kept = [row for row in db.execute("select run,person,opinion,at from mes.deleted_words where pixels=?", (pixels,))
            if row[0] in deleted or "#" in row[0]] if pixels else []
    if not any(row[2] == "NG" for row in kept):
        return set()
    words = [(person, opinion, _when(at), True) for _, person, opinion, at in kept]
    for run, body in db.execute("""select p.run,d.body from mes.photo_decisions p join mes.decisions d on d.id=p.run||'-'||p.pid
                                   where p.pixels=? and p.trial=0 and p.sorting=0""", (pixels,)):
        if run in deleted or (record := record_recovery.readable(body)) is None or not opinions.whole(record):
            continue   # what cannot be read could have been a newer reject: it ends nothing
        if decision_records.unsupported(record, state or {}):
            continue   # what the ledger itself does not take as a decision takes no reject away (J4-1)
        try:
            words += [(person, opinion, _when(at), False) for person, opinion, at in _people(opinions.reading(record, state or {}))]
        except (KeyError, TypeError, ValueError, AttributeError):
            continue   # neither does a record nobody can interpret, or a word without its time
    words += _said_on_the_line(db, pixels, state or {})
    return {person for person, opinion, at, gone in words if opinion == "NG" and gone and not any(
        person is not None and person == other and at and later and later > at for other, _, later, _ in words)}


def held_passes(project, state, run=None, *, ledger=None):
    """``{inspection: {photo: people}}``: the photos that a person passed and that are a re-check all the same, because a
    reject stands whose inspection was deleted or whose photo number has another picture now (``deleted_reject``). Only its
    author ends it, so such a photo waits for them (``rejecters``) in every count and list. ``run``: of this one alone.
    ``ledger``: a connection that has the ledger attached, inside a change."""
    from . import inspection

    directory = store.v2_dir(project)
    if ledger is None and not (directory / decision_records.FILE).is_file():
        return {}
    with nullcontext(ledger) if ledger else decision_records.preview_connection(directory, as_is=True) as db:   # a page waits for nobody who writes, and makes no table
        if not db.execute("select 1 from mes.sqlite_master where name='deleted_words'").fetchone():
            return {}
        rows = db.execute("""select distinct p.run,p.pid,p.pixels from mes.deleted_words w join mes.photo_decisions p on p.pixels=w.pixels
                             where w.opinion='NG' and p.decision='OK' and p.trial=0 and p.sorting=0 and (?1 is null or p.run=?1)""",
                          (run,)).fetchall()
        deleted, people, found = inspection.deleted_run_ids(state or {}), {}, {}
        for run, pid, pixels in rows:
            if run in deleted:
                continue
            if pixels not in people:
                people[pixels] = rejecters(db, pixels, deleted, state)
            if people[pixels]:
                found.setdefault(run, {})[pid] = people[pixels]
        return found


def objection_candidates(db, state):
    """Cheap shortlist for a ledger scan. Only Stops.rejected decides: a word may be the photo's
    own, a later one may have ended it, or it may belong to an inspection that is gone.
    Include possible disagreements as well as outright rejects. A file name does not identify a picture.
    Line pixels are those of the index, even where a record keeps no pixels of its own."""
    pixels = {p for p, in db.execute("select pixels from mes.line_words where word is not null")}
    pixels.update(p for p, in db.execute("select pixels from mes.deleted_words where opinion='NG'"))
    checking = review_claims.checking(state) or bool(state.get("reviewResults"))
    pixels.update(p for p, in db.execute("""select pixels from mes.photo_decisions p where sorting=0 and pixels is not null
        and (decision='NG' or ? or exists(select 1 from mes.photo_disputes d where d.run=p.run and d.pid=p.pid))""",
                                         (checking,)))
    lines = {did for did, in db.execute("select id from mes.line_words where pixels in (select value from json_each(?))",
                                        (json.dumps(list(pixels)),))} if pixels else set()

    def possible(record):
        if record["source"] == "api":
            return record["decisionId"] in lines
        # Stops._given can read a legacy photo from the inspection instead of the ledger.
        return bool(pixels) and (not record.get("pixels") or record["pixels"] in pixels
                                 or record.get("passBasis") is None and not record.get("humanVerdict"))

    return possible


def standing(db, pixels, name, *, trial, sorting, fingerprint=None, own=None, deleted=(), exclude=None, state=None,
             line=None, catalogue=None, known=None):
    """What the people who decided this photo currently say (``_standing``). Where nothing of it stands against a pass, a
    reject of the same picture in a deleted inspection does (``deleted_reject``): its ``row`` names no inspection, and
    nothing is repeated from it. ``catalogue``: the settings for that question, and for whether a second person's reject still
    counts on a photo of this picture (``second_rejects``), where ``state`` is not given. ``known``: what this question has
    read about the other photos already, for whoever asks it many times at one moment (``pass_stops.Stops``)."""
    word = _standing(db, pixels, name, trial=trial, sorting=sorting, fingerprint=fingerprint, own=own, deleted=deleted,
                     exclude=exclude, state=state, line=line, catalogue=state or catalogue, known={} if known is None else known)
    if not sorting and not verdicts.against_pass(word) and deleted_reject(db, pixels, deleted, state or catalogue):
        return dict(kind="reject", row=dict(run=None, pid=None, decision="NG", sorting=0, seq=0, reject=True, disputed=False),
                    decision="NG", reason=DELETED_REJECT)
    return word


def _standing(db, pixels, name, *, trial, sorting, fingerprint, own, deleted, exclude, state, line, catalogue, known):
    """What the people who decided this photo currently say, in the inspections that are there.

    ``kind`` is ``carry`` (everyone agrees and ``row`` decided the same evidence), ``reject`` (a reject
    stands for these pixels or, more recently than any decision on them, for this file name), ``conflict``
    (their decisions differ, or two people disagree about one of them; ``row`` names the reject when there
    is one) or ``None``.

    ``own`` leaves out a whole inspection, ``exclude`` one photo (``(run, pid)``) and ``line`` one line record.
    With ``state`` (the project's), an inspected decision that waits for its second person, a pass or a
    reject, is no decision to repeat or to pass on yet: it weighs like a disagreement, and when it is the one
    ``row`` names, the result says ``waiting`` so that nothing repeats or names the verdict the second person
    must not see. A waiting reject still holds every pass of the same picture. A line record of the same
    pixels where a person's reject stands, or that a person's action left waiting for a person
    (``line_words``), weighs the same wherever the picture is inspected or sent again; its ``row`` names no
    inspection (``run`` None).
    A pass whose second person's reject still counts (``second_rejects``) is one that two people disagree about.
    """
    checking = state is not None and (review_claims.checking(state) or bool(state.get("reviewResults")))

    def once(question, item, answer):
        """One record for each photo of the picture, however many of its photos are asked about."""
        photo = question, item["run"], item["pid"]
        if photo not in known:
            known[photo] = answer()
        return known[photo]

    def waits(item):
        return checking and once("waits", item, lambda: unconfirmed(db, state, item["run"], item["pid"]))

    def rejected(item):
        return once("rejected", item, lambda: second_rejects(db, item, catalogue))

    def usable(rows):
        return (item for item in map(_row, rows) if item["run"] != own and item["run"] not in deleted
                and (item["run"], item["pid"]) != exclude)

    def peer(item):
        return bool(item["trial"]) == bool(trial) and bool(item["sorting"]) == bool(sorting)

    if pixels:
        words = list(db.execute("select id,word,seq from mes.line_words where pixels=? and word is not null and id is not ?",
                                (pixels, line)))
        if words:
            found = max(words, key=lambda word: (word[1] == "reject", word[2] or 0))
            row = dict(run=None, pid=None, line=found[0], decision="NG" if found[1] == "reject" else None,
                       sorting=0, seq=found[2] or 0, reject=found[1] == "reject", disputed=found[1] != "reject")
            return dict(kind="reject" if row["reject"] else "conflict", row=row, decision=row["decision"])
    same = list(usable(db.execute(f"select {_COLUMNS} from mes.photo_decisions where pixels=?", (pixels,)))) if pixels else []
    for item in same:
        # A decision a second person already disputed is a dispute, shown as one (both opinions are said):
        # it no longer waits for its second person.
        if not item["disputed"] and waits(item):
            item.update(waiting=True, disputed=True, weighs=item["weighs"] or not item["sorting"])
        elif not item["disputed"] and rejected(item):
            item.update(disputed=True, weighs=True)
    relevant = [r for r in same if r["weighs"] or peer(r)]
    said = {(r["decision"], r["reject"]) for r in relevant}
    rejects = [r for r in relevant if r["reject"]]
    disputed = [r for r in relevant if r["disputed"]]
    latest = max(relevant, key=lambda r: (r["seq"], r["reject"]), default=None)
    if disputed or len(said) > 1:
        # A settled reject is named before one that waits for its second person.
        final = [r for r in rejects if not r.get("waiting")]
        chosen = max(final or rejects or disputed, key=lambda r: r["seq"]) if rejects or disputed else latest
        return dict(kind="conflict", row=chosen, decision=chosen["decision"], waiting=bool(chosen.get("waiting")),
                    onlyWaits=not rejects and all(row.get("waiting") for row in disputed))   # nobody said anything against it
    result = dict(kind=None, row=None, decision=None)
    if said:
        exact = [r for r in relevant if peer(r) and fingerprint and r["fingerprint"] == fingerprint]
        if exact:
            chosen = max(exact, key=lambda r: r["seq"])
            result = dict(kind="carry", row=chosen, decision=chosen["decision"])
        elif rejects:
            chosen = max(rejects, key=lambda r: r["seq"])
            result = dict(kind="reject", row=chosen, decision="NG")
    if name is not None:
        # The same file name with other content: the most recent decision on that name. A reject there
        # holds this photo unless someone has since decided exactly these pixels, in a record that the ledger lets stand
        # (``_counts``). A tie is a reject.
        # Read from the newest backwards and stop after the newest order number: a camera that always
        # writes the same file name has as many decisions on it as it has photos.
        rows = db.execute(f"select {_COLUMNS} from mes.photo_decisions where name=? and run is not ? order by seq desc",
                          (name, own))
        try:
            top = None
            for item in usable(rows):
                if top is None:
                    top = item["seq"]
                    if any(top < r["seq"] and _counts(db, r, state) for r in relevant):
                        break
                if item["seq"] != top:
                    break
                if pixels and item["pixels"] == pixels:
                    continue
                if not item["weighs"] and rejected(item):   # R281: the question of the picture, above
                    item.update(disputed=True, weighs=True)
                if item["weighs"]:
                    if item["reject"] and not item["disputed"] and waits(item):
                        item.update(waiting=True, disputed=True)
                        return dict(kind="conflict", row=item, decision=item["decision"], waiting=True)
                    if item["disputed"] and not item["reject"]:
                        return dict(kind="conflict", row=item, decision=item["decision"])
                    return dict(kind="reject", row=item, decision="NG")
        finally:
            rows.close()
    return result


def _counts(db, item, state):
    """Does the ledger let stand what people decided on this photo (``decision_records.unsupported``)? A good of one where
    it does not ends nobody's reject (J4-1). A reject counts whatever became of its record."""
    if item["reject"]:
        return True
    row = db.execute("select body from mes.decisions where id=?", (f"{item['run']}-{item['pid']}",)).fetchone()
    if row is None:
        return False   # an index entry alone cannot end an earlier reject of the same name
    record = record_recovery.readable(row[0])
    return record is not None and not decision_records.unsupported(record, state or {})


def second_rejects(db, item, state):
    """Does the reject of a second person still count on this photo, which the first person passes since
    (``decision_records.reject_agreed``, the question that its own verdict asks)? The ledger's row of the photo (``_row``) says
    the pass alone: the catalogue keeps the answer. No other photo of the picture is a pass then either, whoever gave it.
    Where the record cannot say it (it is lost, or nobody can read it or its history), the catalogue answers alone (R294):
    an answer about the photo that is no agreement with a pass may be that reject. So may one that nobody can match with the
    history of this pass (``decision_records.unclear_answer``, half of R304). The other photos ask that with the two-person
    check on as well: what holds this photo then is that its second person is missing, which says nothing about them."""
    if item["decision"] != "OK" or item["sorting"] or not (state or {}).get("reviewResults"):
        return False   # (a trial inspection is asked like any other: a reject given there holds the picture everywhere)
    row = db.execute("select body from mes.decisions where id=?", (f"{item['run']}-{item['pid']}",)).fetchone()
    record = record_recovery.readable(row[0]) if row else None
    if record is None or not decision_records.tells_a_pass(record):
        return review_claims.answered_against(state, item["run"], item["pid"])
    return (decision_records.reject_agreed(record, state)
            or decision_records.unclear_answer(record, dict(state, secondCheckPercent=0)) is not None)


def unconfirmed(db, state, run, pid):
    """Does the person's pass on this inspected photo still wait for its second person, or, with the check off as well, does
    an answer that nobody can read hold it (``decision_records.unclear_answer``)?"""
    row = db.execute("select body from mes.decisions where id=?", (f"{run}-{pid}",)).fetchone()
    try:
        record = json.loads(row[0]) if row else None
    except ValueError:
        return True
    if not isinstance(record, dict):
        return False
    if review_claims.checking(state):
        return decision_records.current_check(record, state) in ("pending", "unmatched")
    return decision_records.unclear_answer(record, state) is not None


def _catalogue(project):
    """The project's settings for the comparison (``ensure``), or None: there are none, or their file is damaged. It is
    made without them then, as for lost settings: what it cannot know holds passes, and no file and no notice of a pass
    may wait for a repair of the file. It is made again when they are read (``settings_back``). A file that is only being
    written by somebody else is an error: the comparison is tried again."""
    directory = store.v2_dir(project)
    if os.path.lexists(directory / "catalog.sqlite"):
        try:
            return store.metadata(project)[0]
        except (sqlite3.DatabaseError, ValueError, TypeError) as exc:
            if any(word in str(exc) for word in ("locked", "busy")):
                raise
            logging.getLogger(__name__).exception("The records are compared without the settings of the project")
            with _guard:
                _without_settings.add(_key(project))
    return None


def settings_back(project):
    """In each round of the follow-up loop: the comparison that was made without the settings is made with them."""
    from . import pass_stops

    key = _key(project)
    if key in _without_settings and pass_stops.settings_read(project):
        with _guard:
            _without_settings.discard(key)
            _built.discard(key)
        compare(project)


def begin_again(project):
    """The start of a project that raised is made again (``unstarted``): with a comparison of its own."""
    key = _key(project)
    with _guard:
        _without_settings.discard(key)
        _built.discard(key)
        _failed.pop(key, None)
        _failures.pop(key, None)


def _deleted(project):
    from . import inspection

    return inspection.deleted_run_ids(store.metadata(project)[0])


def line_word(item, out):
    """What a line record says against passing the same picture elsewhere: ``reject`` while a person's
    reject stands on it, ``disputed`` while it waits for a person and somebody's word against passing stands that they did
    not take back and nobody settled, ``review`` while a person's action left it waiting without one (an undo, a pass that waits for its
    second person), else None. Elsewhere the last two weigh alike; a start that has to write the record again knows by
    them whether a person's good can end the wait (``record_recovery.line_record``, J6-1). The verdict of a record whose
    first answer was a reject says nothing about people: there their words themselves are read."""
    word = _line_word(item, out)
    return "disputed" if word == "review" and out["standing"]["objections"] else word


def _line_word(item, out):
    if verdicts.line_base(item)["verdict"] == verdicts.LABEL["NG"]:
        return verdicts.word_after_reject(item, out["standing"])
    if out.get("humanVerdict") == "NG":
        return "reject"
    if out["verdict"] != "합격" and out["standing"]["human"]:
        if verdicts.capture_unproven(item) and out.get("humanVerdict") == "OK":
            return None   # a person's good on a photo nothing proves to be this part's says nothing against the picture
        return "review"   # also the first answer's reject an undo left (``verdicts`` rule 6)
    return None


def line_pixels(db, item, pixels):
    """Inside the transaction that first stores a line record: the picture it showed, for ``line_word``."""
    _require_for_pass(db, item)
    if pixels and item.get("decisionId"):
        db.execute("insert or ignore into mes.line_words(id,pixels) values(?,?)", (item["decisionId"], pixels))


def _order_kept(before, word, standing, acted):
    """Does a line record's word ``disputed`` keep the order number of the word ``before`` it (``(word, seq)``)? The number says
    when the word against passing came, for the passes of the same picture (``_queue_passes``). A reject that somebody calls
    good is the same word against passing. And where nobody acted just now, a version that called every wait ``review``
    is read again: its number is that of the objection, unless the record had waited before that for another reason (a
    pass that waited for its second person); then nobody knows when it came, and it counts as new."""
    if word != "disputed" or type(before[1]) is not int:
        return False
    if before[0] != "review" or acted:
        return before[0] == "reject"
    events, said = standing["events"], {event["rev"] for event in standing["objections"].values()}
    place = max((index for index, event in enumerate(events) if event["rev"] in said), default=None)
    return place is not None and (verdicts.rejects(events[place]) or verdicts.fold(events[:place])["kind"] == "decided")


def keep_line_word(db, item, out, acted):
    """Inside the line record's transaction: its word on its pixels (``line_word``) for ``standing``. A
    record stored before this version knew its picture only when its photo was kept. ``acted``: a person did just now."""
    word = line_word(item, out)
    known = db.execute("select 1 from mes.line_words where id=?", (item["decisionId"],)).fetchone()
    if not known and word is not None:
        try:
            picture = kept_picture(db, item.get("photoHash"))
        except TimeoutError as exc:
            raise ApiV2Error(503, "storage_unavailable",
                             "보관한 라인 사진을 제때 읽지 못했습니다. 잠시 뒤 다시 시도하십시오.") from exc
        line_pixels(db, item, picture)
    record_recovery.answered(db, item, out)
    before = db.execute("select pixels,word,seq from mes.line_words where id=?", (item["decisionId"],)).fetchone()
    if (word is None and record_recovery.DAMAGED in (item.get("initialReasons") or []) and not out["standing"]["human"]):
        return None   # the record was damaged: what the index knows of it stays until a person answers
    if before is None or before[1] == word:
        return None
    seq = None if word is None else before[2] if _order_kept(before[1:], word, out["standing"], acted) else _next(db)
    db.execute("update mes.line_words set word=?,seq=? where id=?", (word, seq, item["decisionId"]))
    return before[0] if word is not None else None


def index_rows(run, pid, name, details, out, trial, agreed=None):
    """The index entries of one photo, from what stands on it (``verdicts.photo``): ``(own, disputes,
    copies)`` rows of ``photo_decisions``, ``photo_disputes`` and ``photo_copies``. A region confirmed as a defect
    that counts is listed as a reject in dispute also when no decision says it (``verdicts`` rule 13).

    The one rule for the decision route, the return of a repeat and the reading after a start, a restore
    or an upgrade. A decision in dispute keeps its weight (marked); a decision that is held for a person
    is no decision that stands, except a re-check an undo left (a person's decision taken back, none confirmed
    since), one whose latest word cannot be shown (``record_recovery.BEHIND``) or one beside an action nobody can read
    (``UNMATCHED``: it may have been a reject): it weighs on the same picture as a dispute (``HELD_WORD``) until a person
    decides the photo again. So does a photo that stands as an earlier version left it
    with a defect opinion that counts (R300: a dispute of the first versions, which named no decision), and one that waits
    although a second person's agreement with a reject still counts (``agreed``: R301, ``agreed_left``, asked only then);
    a repeat is indexed as a copy of its original."""
    details = details or {}
    pixels, fingerprint = details.get("pixels"), details.get("fingerprint")
    seq = out.get("decisionSeq")
    seq = seq if type(seq) is int and seq > 0 else 0
    if out.get("disputedDecision") is not None:
        return ([(run, pid, pixels, name, out["disputedDecision"], seq, int(bool(trial)),
                  int(bool(out.get("disputedSorting"))), fingerprint)], [(run, pid)], [])
    region = (([(run, pid, pixels, name, "NG", seq, int(bool(trial)), 0, fingerprint)], [(run, pid)])
              if out.get("regionDefect") else ([], []))
    waits = out.get("decision") is None or out.get("needsReview")
    if not out.get("regionDefect") and (
            out.get("returnedFor") in (verdicts.UNDONE, record_recovery.BEHIND, record_recovery.UNMATCHED)
            or waits and (out.get("earlierDefect") or agreed and agreed())):
        return ([(run, pid, pixels, name, HELD_WORD, seq, int(bool(trial)), int(bool(out.get("sorting"))),
                  fingerprint)], [(run, pid)], [])
    if waits:
        return *region, []
    if out.get("sourceRun"):
        return *region, [(run, pid, out["sourceRun"], out.get("sourcePhotoId"), pixels, out["decision"],
                         int(bool(trial)), int(bool(out.get("sorting"))))]
    # A person who confirmed the pass this photo repeated: their decision, and still a copy of the original.
    confirms = out.get("confirms") or {}
    copies = ([(run, pid, confirms["sourceRun"], confirms.get("sourcePhotoId"), pixels, out["decision"],
                int(bool(trial)), int(bool(out.get("sorting"))))] if confirms.get("sourceRun") else [])
    return ([(run, pid, pixels, name, out["decision"], seq, int(bool(trial)), int(bool(out.get("sorting"))),
              fingerprint)], [], copies)


def agreed_left(history, run, pid, state, trial):
    """R301. Does the defect opinion of a second person who agreed with a reject of this photo still count
    (``opinions.agreed_reject_counts_in``)? The one who rejected first can have taken their own word back: the photo is at
    its model's re-check then, and the catalogue alone keeps the other person's. ``state``: the settings, or a function."""
    if not any(event.get("verdict") == "NG" for event in history.events):
        return False
    state = state() if callable(state) else state
    if not review_claims.answers_about(state, run, pid):
        return False
    try:
        return opinions.agreed_reject_counts_in(history.actions(), run, pid, state, trial)
    except decision_records.ODD:
        return True   # as in ``decision_records.reject_agreed``


def copy_reason(db, run, pid, out, details, trial, deleted, state=None):
    """None while the repeat that stands on this photo (``out``) is still supported, else why not. ``deleted``
    and ``state`` may be given as functions: they are then read only when the photo is a repeat."""
    copies = index_rows(run, pid, None, details, out, trial)[2]
    if not copies:
        return None
    return supported(db, copies[0], deleted() if callable(deleted) else deleted,
                     state=state() if callable(state) else state)


def reindex(project, db, run, pid, name, out, details, *, trial, actor=None, deleted=(), agreed=None):
    """Inside the transaction of a person's action on one photo: its index entries are written again from
    what now stands (``index_rows``, with ``agreed``), and every repeat of it that no longer may stand is queued."""
    require_not_queued(db, run, pid)
    if record_recovery.is_behind(db, run, pid) or doubted_values.against_record(db, run, pid):
        # Somebody put an older inspection file in place since the last comparison: nothing is decided on it.
        forget(project)
        raise ApiV2Error(503, "records_differ", "검사 파일이 결정 기록보다 오래되어 다시 대조합니다. 잠시 뒤 최신 판정을 "
                         "확인하고 다시 판정하십시오.")
    root, agreed = store.v2_dir(project) / "inspections" / run, agreed and functools.cache(agreed)   # it reads the settings
    displace(db, root, pid, lambda: store.metadata(project)[0])
    _readable_again(db, root, pid)
    details, unlinked = _identified(db, root, pid, details, index_rows(run, pid, name, details, out, trial, agreed))
    record_recovery.note_unlinked(db, run, {pid: (name, "picture")} if unlinked else {}, only=pid)
    pixels = (details or {}).get("pixels")
    db.execute("insert or ignore into mes.carry_runs(run) values(?)", (run,))
    _index(db, run, pid, *index_rows(run, pid, name, details, out, trial, agreed))
    if _queue_unsupported(db, project, run, pid, pixels, actor, deleted):
        _queued(project)


def _index(db, run, pid, own, disputes, copies):
    """The index entries of one photo are these (``index_rows``)."""
    for table, rows in (("photo_decisions", own), ("photo_disputes", disputes), ("photo_copies", copies)):
        db.execute(f"delete from mes.{table} where run=? and pid=?", (run, pid))
        if rows:
            db.executemany(f"insert into mes.{table} values({','.join('?' * len(rows[0]))})", rows)


def first_record(project, db, root, spec, pid, data=None):
    """Inside the transaction in which the worker stores the first result of a photo: its decision record. Where the ledger
    knows the photo already, the inspection file came back older (R277). The inspection then gets what the ledger knows of
    the photo and it does not, by the rules of a start (``record_recovery.catch_up``), and only then says what the record is."""
    run, identifier = root.name, f"{root.name}-{pid}"
    if not record_recovery.knows(db, run, pid):
        decision_records.run_record(db, root, project["id"], spec, pid, data)
        return
    at, body, damaged = db.execute(f"select at,{record_recovery.AS_FOUND},{record_recovery.UNREADABLE} from mes.decisions where id=?",
                                   (identifier,)).fetchone() or (None, None, False)
    judged = (record_recovery.readable(body) or {}).get("photoHash")
    strange = bool(judged and data is not None and judged != hashlib.sha256(data).hexdigest())
    if damaged or strange:
        record_recovery.keep_text(db, identifier, at, body, (run, pid))
    displace(db, root, pid, lambda: store.metadata(project)[0], strange=strange)
    if strange:
        db.execute("delete from mes.decisions where id=?", (identifier,))
    record_recovery.catch_up(db, root, in_step=False, next_seq=_next, only=pid, strange=strange)
    unlinked = {}
    own, disputes, copies, _, held = _scan(db, run, store.metadata(project)[0], write=True, root=root, unlinked=unlinked, only=pid)
    record_recovery.note_unlinked(db, run, unlinked, only=pid)
    _hold_legacy(db, run, held)
    _index(db, run, pid, own, disputes, copies)
    decision_records.run_record(db, root, project["id"], spec, pid, data)
    record_recovery.rewritten(db, run, [pid])
    live_copies.take_back(project, db, root, pid, "decision_changed", "server", upgrade=True, leaving=True)


def _hold_legacy(db, run, held):
    db.executemany("insert or ignore into mes.legacy_held(id,kind,at) values(?,?,?)",
                   [(f"{run}-{pid}", "photo", datetime.now(timezone.utc).isoformat()) for pid in held])


def _identified(db, root, pid, details, rows):
    """The evidence of a photo with the identity of its picture, read again when it was lost although people's word on
    the photo (``rows``, its index entries) depends on it. Returns ``(details, unlinked)``: ``unlinked`` when a word
    that weighs cannot be linked to its picture. A photo that could not be processed and has none never had one."""
    from . import inspection

    if (details or {}).get("pixels") or not any(rows):
        return details, False
    pixels = record_recovery.picture_of(root, pid, record_recovery.record_of(db, root.name, pid))
    if pixels:
        if details is None:   # a receipt that keeps no evidence: only the index knows the picture
            return dict(pixels=pixels), False
        details = dict(details, pixels=pixels)
        inspection_evidence.write(db, pid, details)
        return details, False
    return details, bool(record_recovery.weighing(*rows[:2])) and not inspection.failed(photo_history.row_of(db, pid))


def _queued(project):
    """Called before the commit. From here until this thread has returned them itself (``flush``), no
    reader of the project's inspections skips the check for queued repeats."""
    if pass_releases.only_asked():
        return   # taken back at once: nothing is queued
    key = _key(project)
    keys = _mine.__dict__.setdefault("keys", set())
    with _guard:
        _dirty.add(key)
        if key not in keys:
            _open[key] = _open.get(key, 0) + 1
    keys.add(key)


def record_copy(db, run, pid, details, decision, *, trial, sorting):
    if details.get("sourceRun") and decision is not None:
        db.execute("insert or ignore into mes.carry_runs(run) values(?)", (run,))
        db.execute("insert or replace into mes.photo_copies values(?,?,?,?,?,?,?,?)",
                   (run, pid, details["sourceRun"], details.get("sourcePhotoId"), details.get("pixels"),
                    decision, int(bool(trial)), int(bool(sorting))))
        _next(db)  # every change moves the counter, so a rebuild notices what it did not read


def supported(db, copy, deleted=(), line=None, state=None):
    """None while a repeat still stands, else why it does not. ``line``: the line record that is the repeat.

    No repeat of a pass stands (``carries_pass``: ``PASS_NOT_CARRIED``). The ``state`` branch below is reached only
    where a test lets a pass be carried to stand for an earlier release: a repeat of a pass whose person still
    waits for a second person (``review_claims.checking``) does not stand either (``conflicting_decisions``)."""
    run, pid, source_run, source_pid, pixels, decision, trial, sorting = copy
    if carries_pass(decision, sorting):
        return PASS_NOT_CARRIED   # no pass is carried: what repeated one waits for a person
    if pixels and db.execute("select 1 from mes.line_words where pixels=? and word is not null and id is not ?",
                             (pixels, line)).fetchone():
        return CONFLICT   # a line record of the same picture is rejected or waits for a person
    disputed = "exists(select 1 from mes.photo_disputes x where x.run=photo_decisions.run and x.pid=photo_decisions.pid)"
    if source_run not in deleted:
        if source_pid is not None:
            original = db.execute(f"select decision,{disputed},pid from mes.photo_decisions where run=? and pid=?",
                                  (source_run, source_pid)).fetchone()
        else:
            # Earlier versions did not record the photo number. The same pixels identify it.
            original = db.execute(f"select decision,{disputed},pid from mes.photo_decisions where run=? and pixels=? and decision=?",
                                  (source_run, pixels, decision)).fetchone() if pixels else None
        # An inspection this installation no longer holds cannot be compared (as after its deletion).
        known = db.execute("select 1 from mes.carry_runs where run=?", (source_run,)).fetchone()
        if known and (original is None or original[0] != decision):
            return SOURCE_CHANGED
        if original is not None and original[1]:
            return CONFLICT
        if (original is not None and state is not None and decision == "OK" and not sorting
                and review_claims.checking(state) and unconfirmed(db, state, source_run, original[2])):
            return CONFLICT
    reject = decision == "NG" and not sorting
    for row in db.execute(f"select {_COLUMNS} from mes.photo_decisions where pixels=?", (pixels,)) if pixels else ():
        other = _row(row)
        if other["run"] in deleted or (other["run"], other["pid"]) == (run, pid):
            continue   # the copy's own entry is what it says itself (being written again), not another word
        peer = bool(other["trial"]) == bool(trial) and bool(other["sorting"]) == bool(sorting)
        if (other["weighs"] or peer) and (other["disputed"] or (other["decision"], other["reject"]) != (decision, reject)):
            return CONFLICT
    return None


def repeat_withdrawn(db, history, deleted):
    """Does the photo repeat a reject that its author no longer holds on the original (``verdicts`` rule 11)? Read
    from the index. An original that cannot be compared (deleted, never read, not readable now) still stands.
    None: no repeated reject stands on the photo."""
    word = next((event for event in history.standing()["objections"].values() if event["kind"] == verdicts.CARRIED), None)
    source = history.base.get("source") or {}
    return None if word is None else original_changed(db, source, "NG", deleted)


def original_changed(db, source, decision, deleted):
    """Does the original of a repeat (``source``) no longer hold ``decision``, as far as the index can say?"""
    if source.get("sourcePhotoId") is None or source.get("sourceRun") in deleted():
        return False
    where = (source["sourceRun"], source["sourcePhotoId"])
    return (db.execute("select 1 from mes.carry_runs where run=?", where[:1]).fetchone() is not None
            and db.execute("select 1 from mes.photo_decisions where run=? and pid=? and decision=?",
                           (*where, decision)).fetchone() is None)


def _queue_unsupported(db, project, run, pid, pixels, actor, deleted):
    """Everything that repeated a decision on this photo and no longer may, marked in this one transaction."""
    copies = list(db.execute("select * from mes.photo_copies where source_run=? and source_pid=?", (run, pid)))
    # A line answer is followed while it repeats the decision and after a person decided the record too: a
    # repeat whose original changed is taken back whatever was confirmed on the copy (``verdicts`` rule 5).
    line = "select id,source_run,source_pid,pixels,decision from mes.line_copies where state in (?,?) and "
    lines = list(db.execute(line + "source_run=? and source_pid=?", (CARRIED, DECIDED, run, pid)))
    if pixels:
        copies += list(db.execute("select * from mes.photo_copies where pixels=?", (pixels,)))
        lines += list(db.execute(line + "pixels=?", (CARRIED, DECIDED, pixels)))
    queued = False
    passes = list(db.execute(f"{DIRECT_PASS} and pixels=?", (pixels,))) if pixels else []
    if (copies or lines or passes) and callable(deleted):
        deleted = deleted()  # the catalogue is read only when a repeat has to be checked
    queued = _queue_passes(db, project, passes, actor, deleted) or queued
    state = store.metadata(project)[0] if copies or lines else None
    for copy in {tuple(c) for c in copies}:
        reason = supported(db, copy, deleted, state=state)
        if reason:
            _queue(db, project, copy, reason, actor, 0, deleted)
            queued = True
    for answer in {tuple(row) for row in lines}:
        reason = supported(db, (None, None, *answer[1:], 0, 0), deleted, line=answer[0], state=state)
        if reason:
            withdraw_line(db, project, answer[0], reason)
    return queued


# A pass a person gave a production photo themselves: ``(run, pid, pixels, seq)``.
DIRECT_PASS = ("select run,pid,pixels,seq from mes.photo_decisions where decision='OK' and trial=0 and sorting=0 "
               "and not exists(select 1 from mes.photo_disputes x where x.run=photo_decisions.run and x.pid=photo_decisions.pid)")

AGAINST_PASSES = "word in ('reject','disputed')"   # the words of a line record that say a defect opinion (``line_word``)


def _queue_passes(db, project, passes, actor, deleted):
    """A defect opinion that came after a person's own pass of the same picture sends that photo back to a person
    (``conflicting_decisions``), who then decides knowing of it. A pass given after the defect opinion stays that
    person's answer and is not asked for again; it is not handed out while the opinion counts (``pass_stops``). A line
    record says such an opinion with ``reject`` and with ``disputed`` (``line_word``). With ``review`` it says none: it holds
    the pass at every exit while it waits, and sends nothing back."""
    queued = False
    for run, pid, pixels, seq in passes:
        if run in deleted:
            continue
        later = db.execute(f"select 1 from mes.line_words where pixels=? and {AGAINST_PASSES} and coalesce(seq,0)>=?",
                           (pixels, seq)).fetchone() is not None
        later = later or any(row["weighs"] and row["seq"] >= seq and row["run"] not in deleted
                             and (row["run"], row["pid"]) != (run, pid) for row in map(_row, db.execute(
                                 f"select {_COLUMNS} from mes.photo_decisions where pixels=?", (pixels,))))
        if later:
            _queue(db, project, (run, pid), CONFLICT, actor, 0, deleted)
            queued = True
    return queued


def _queue(db, project, copy, reason, actor, found, deleted):
    db.execute("""insert into mes.carry_pending(run,pid,reason,actor,found) values(?,?,?,?,?)
                  on conflict(run,pid) do update set reason=excluded.reason""", (copy[0], copy[1], reason, actor, found))
    if copy[0] in deleted:
        return
    # The stored record of the repeat stops saying pass in this same transaction. The inspection that holds
    # it is another file: it is corrected right after the commit and writes this record again in full.
    row = db.execute("select body from mes.decisions where id=?", (f"{copy[0]}-{copy[1]}",)).fetchone()
    item = (record_recovery.readable(row[0]) if row else None) or {}   # (a damaged one is written again from its inspection)
    if (item.get("carriedDecision") or reason == CONFLICT and item.get("humanVerdict") == "OK") and item.get("verdict") != "재검":
        if item.get("verdict") == "합격":
            item["saidPass"] = True   # as the inspection writes it (``verdicts.photo``): the lists show what had been said
        item.update(verdict="재검", reasons=["changed_evidence", reason], humanVerdict=None, decisionSourceRun=None,
                    carriedDecision=None)
        _save(db, project, item)


def _save(db, project, item):
    """A record changed as a consequence of someone else's decision is not that caller's own record."""
    token = decision_records.check_before_save.set(None)
    try:
        decision_records.save(db, item, field_state=store.metadata(project)[0] if item.get("fieldAssignment") else None)
    finally:
        decision_records.check_before_save.reset(token)


# ------------------------------------------------------------------ line answers that repeated a decision

def record_line_copy(db, item, row, check, data=None):
    """Inside the line record's transaction: this answer passed a part on a person's decision."""
    pid = row["pid"] if type(row["pid"]) is int and row["pid"] > 0 else None
    db.execute("insert or replace into mes.line_copies values(?,?,?,?,?,?,null,?)",
               (item["decisionId"], row["run"], pid, check.get("pixels"), item["carriedDecision"]["decision"],
                CARRIED, item.get("time")))
    keep_line_photo(db, item, data)


def keep_line_photo(db, item, data):
    """Kept so that a person can look at the photo if the record has to be decided again: a file beside this ledger, like
    every other photo of a line (``line_originals``). The caller holds the project's lock, and nothing here waits for the
    disk."""
    if not data or not item.get("photoHash"):
        return False
    from . import line_originals
    line_originals.keep_for_review(db, item, data)
    return True


def carries_pass(decision, sorting):
    """Would repeating ``decision`` let the part go on? Everything but a reject does (a sorting class too)."""
    return not (decision == "NG" and not sorting)


def _line_message(item, reason):
    name = item.get("name")
    if reason == PASS_NOT_CARRIED:
        return (f"라인에 합격으로 답한 사진 {name}은 다른 기록의 합격을 이어받은 답이었습니다. 이 버전부터 합격은 "
                "이어받지 않으므로 사람이 다시 판정해야 합니다. 이미 다음 공정으로 넘어간 부품은 그대로입니다.")
    if reason == OTHER_PART:
        return (f"라인에 합격으로 답한 사진 {name}은 부품 번호와 함께 들어왔는데, 사람이 다른 곳에서 판정한 사진과 "
                "같은 사진이어서 그 판정을 이 부품에 쓸 수 없습니다. 이미 다음 공정으로 넘어갔을 수 있으니 해당 부품을 "
                "확인하고 카메라가 멈추었는지 확인하십시오.")
    if reason == UNVERIFIED:
        return (f"라인에 합격으로 답한 사진 {name}은 이전 버전에서 사람의 판정을 이어받았으나 그 원래 판정을 "
                "확인할 수 없습니다. 이미 다음 공정으로 넘어갔을 수 있으니 해당 부품을 확인하십시오.")
    if not (item.get("sourceDecisionChanged") or {}).get("carriedDecision"):
        return (f"라인에 합격으로 답한 사진 {name}과 같은 사진을 사람이 불합격으로 판정했습니다. "
                "이미 다음 공정으로 넘어갔을 수 있으니 해당 부품을 확인하십시오.")
    return (f"라인에 합격으로 답한 사진 {name}의 근거가 된 판정이 바뀌었습니다. "
            "이미 다음 공정으로 넘어갔을 수 있으니 해당 부품을 확인하십시오.")


def keep_line_base(item):
    """Before anything is derived over a line record: its own first answer, kept once and never changed."""
    if "initialVerdict" not in item:
        item["initialVerdict"] = item.get("verdict")
        item["initialReasons"] = list(item.get("reasons") or [])
        if item.get("carriedDecision"):
            # What the answer repeated: an undo of a later confirmation brings the repeat back while it stands.
            item["initialCarriedDecision"] = item["carriedDecision"]


def freeze_line(item):
    """An earlier version's history entry that cannot be read as an action (an undo, which recorded what
    stood after it, not what it took back): what that version stored stands from the last entry of the
    earlier version on (``verdicts.LEGACY``), and never as a pass."""
    history = verdicts.line_history(item)
    if item.get("legacyState") or not history:
        return False
    older = [index for index, entry in enumerate(history) if not (isinstance(entry, dict) and entry.get("act"))]
    unread = [index for index in older
              if not isinstance(history[index], dict) or (
                  history[index].get("event") != "disagreement" and history[index].get("secondCheck") not in ("disagreed", "agreed")
                  and (history[index].get("event") == "undo" or history[index].get("decision") is None))]
    if not unread:
        return False
    item["legacyState"] = dict(revision=max(older) + 1, state={key: item.get(key) for key in (
        "verdict", "reasons", "humanVerdict", "lineSecondCheck")})
    return True


def _mark_return(db, item, reason, at=None):
    """The server takes back what the record's first answer repeated (``verdicts.RETURN``), once."""
    if item.get("sourceDecisionChanged"):
        return False
    at = at or datetime.now(timezone.utc).isoformat()
    item["sourceDecisionChanged"] = dict(reason=reason, at=at, revision=len(verdicts.line_history(item)),
                                         carriedDecision=item.get("initialCarriedDecision") or item.get("carriedDecision"))
    if is_kept_soon(db, item.get("photoHash")):  # under the project's lock
        item["fieldImageAvailable"] = True
    return True


def _apply_line(item, out, task):
    item.update(verdict=out["verdict"], reasons=list(out["reasons"]), humanVerdict=out["humanVerdict"],
                carriedDecision=out["carriedDecision"], decisionSourceRun=out["decisionSourceRun"])
    if out["lineSecondCheck"] is None:
        item.pop("lineSecondCheck", None)
    else:
        item["lineSecondCheck"] = out["lineSecondCheck"]
    assignment = item.get("fieldAssignment")
    automatic = assignment.get("automaticPass") if isinstance(assignment, dict) else None
    if item["verdict"] == "합격" and item["humanVerdict"] is None:
        # The record's own first answer stands: the pass invariant applies to it now, as when it was given
        # (whatever the caller knows of the task type: the invariant is the same for every type).
        pass_invariant.enforce_line(item, task)
        if item["verdict"] != "합격":
            item.update(carriedDecision=None, decisionSourceRun=None)
    if isinstance(assignment, dict) and "automaticPass" in assignment:
        # Whether the first answer was an automatic pass is a fact of that answer, kept as it was given: field
        # evidence counts a later reject of it as a miss. What stands now is ``verdict``.
        assignment["automaticPass"] = automatic


def derive_line(db, item, *, deleted=(), contradicted=False, task=None):
    """What stands on a line record now: ``verdicts.line`` over its history and the current facts (whether
    what its first answer repeated still stands; a person's decision against its own pass). A return the
    facts call for is recorded on ``item`` first. ``item`` gets the derived fields; nothing is saved.
    Returns ``(out, returned)``: ``returned`` names the reason when the return was recorded just now."""
    keep_line_base(item)
    freeze_line(item)
    base = verdicts.line_base(item)
    stands, why = True, None
    carried_word = (base["carried"] or {}).get("decision") if isinstance(base["carried"], dict) else None
    if (base["verdict"] == "합격" and base["carried"] and not item.get("sourceDecisionChanged")
            and carries_pass(carried_word, bool(item.get("sorting")))):
        # No pass is carried: a first answer that repeated another record's pass does not stand.
        stands, why = False, PASS_NOT_CARRIED
    elif (base["verdict"] == "합격" and base["carried"] and not item.get("sourceDecisionChanged")
            and item.get("partId")):
        # An earlier version gave a request that named a part the pass a person made on the same picture
        # elsewhere. On the line a person's verdict is never given to another part (C9): it does not stand.
        stands, why = False, OTHER_PART
    elif base["verdict"] == "합격" and base["carried"] and not item.get("sourceDecisionChanged"):
        row = db.execute("select source_run,source_pid,pixels,decision from mes.line_copies where id=?",
                         (item["decisionId"],)).fetchone()
        if row is None:
            stands, why = False, UNVERIFIED
        else:
            deleted = deleted() if callable(deleted) else deleted
            why = supported(db, (None, None, *row, 0, 0), deleted, line=item["decisionId"])
            if why is None and row[0] in deleted:
                why = SOURCE_CHANGED
            stands = why is None
    out = verdicts.line(item, source_stands=stands, contradicted=contradicted)
    returned = None
    if out["withdraw"]:
        returned = why or out["withdraw"]
        _mark_return(db, item, returned)
        out = verdicts.line(item, source_stands=stands, contradicted=contradicted)
    _apply_line(item, out, task)
    return out, returned


def store_line(db, project, item, out, *, source=None, alert=True, was_pass=None, decided=True):
    """Keep ``line_copies`` in step with what ``derive_line`` gave, save the record, and tell the project
    when a line answer of pass stopped being one by a return. ``decided``: a person acted on the record just now. Their
    word ends the wait for a sample assignment that says nothing (``decision_records.sample_unreadable``); the record is
    the only one there is, so the assignment goes, and the act says why. It stays, and a pass on it waits, where nobody
    could decide the record without it (``line_inference.confirmation_basis``): a word that nobody can take back or
    contradict is worse than one more re-check. It stays also while a reject stands or is disputed (R468): the model may
    have missed that defect, and only what is left of the assignment makes its rule say so (``field_evidence.feared``)."""
    from .line_inference import confirmation_basis

    _require_for_pass(db, item)
    last = item["overrideHistory"][-1] if decided and item.get("overrideHistory") else {}
    if decision_records.unusable(item) and (last.get("act") or {}).get("kind") not in (None, verdicts.UNDO):
        last["act"]["sampleUnreadable"] = True
        rejected = item.get("humanVerdict") == "NG" or out["standing"]["objections"]
        if not rejected and confirmation_basis(dict(item, fieldAssignment=None)) is not None:
            item["fieldAssignment"] = None
    identifier = item["decisionId"]
    state = out["copyState"]
    row = db.execute("select source_run,source_pid,pixels,decision,state from mes.line_copies where id=?",
                     (identifier,)).fetchone()
    marker = item.get("sourceDecisionChanged") or {}
    # A damaged later entry can hide the return from the folded history. Keep the return in the index:
    # waiting() still asks LINE_WAITS whether somebody has to act.
    if state == DECIDED and marker:
        state = SETTLED
    if state is None or (row is None and state in (CARRIED, DECIDED)):
        db.execute("delete from mes.line_copies where id=?", (identifier,))
    elif row is None:
        first = marker.get("carriedDecision") or {}
        source = source or ((first.get("sourceRun") or "", None, None, first.get("decision") or "OK") if first
                            else ("", None, None, "OK"))
        db.execute("insert or replace into mes.line_copies values(?,?,?,?,?,?,?,?)",
                   (identifier, *source, state, marker.get("reason"), marker.get("at") or item.get("time")))
    elif row[4] != state:
        if state == WITHDRAWN:
            db.execute("update mes.line_copies set state=?,reason=?,at=? where id=?",
                       (state, marker.get("reason"), marker.get("at"), identifier))
        else:
            db.execute("update mes.line_copies set state=? where id=?", (state, identifier))
    _follow_word(db, project, item, out, decided)
    _save(db, project, item)
    if alert and was_pass and item.get("verdict") != "합격" and marker:
        at = marker.get("at") or datetime.now(timezone.utc).isoformat()
        reason = marker.get("reason")
        body = dict(type=LINE_ALERT, time=at, project=project["id"], decisionId=identifier, name=item.get("name"),
                    reason=reason, **({"partId": item["partId"]} if item.get("partId") else {}),
                    message=_line_message(item, reason))
        _announce(db, body)


def _follow_word(db, project, item, out, acted):
    """The record's word on its picture, and what that takes back elsewhere: repeats of a pass on the same picture
    and the passes people or a model gave to it."""
    pixels = keep_line_word(db, item, out, acted)
    if pixels:
        from . import live_copies

        if _queue_unsupported(db, project, None, None, pixels, None, lambda: _deleted(project)):
            _queued(project)
        live_copies.line_word_changed(project, db, pixels)


def settle_line(db, project, item, *, deleted=(), contradicted=False, alert=True, source=None, task=None):
    """Derive what stands on a line record and store it (``derive_line``, ``store_line``), in the caller's
    transaction. The one way any writer changes a line record's verdict. Returns the derived output."""
    was_pass = item.get("verdict") == "합격"
    before = json.dumps(item, sort_keys=True)
    out, returned = derive_line(db, item, deleted=deleted, contradicted=contradicted,
                                task=project.get("task") if task is None else task)
    _require_for_pass(db, item)
    if returned is not None or json.dumps(item, sort_keys=True) != before:
        store_line(db, project, item, out, source=source, alert=alert and returned is not None, was_pass=was_pass,
                   decided=False)
    else:
        # The record says the same; what the index and the trends say of it may not.
        _follow_word(db, project, item, out, acted=False)
        if out["standing"]["objections"]:
            from .operation_trends import record as tell_trends

            tell_trends(db, item)
    return out


def withdraw(db, project, item, reason, *, source=None, alert=True):
    """A line record whose first answer can no longer stand (what it repeated changed, a person's decision on
    the same photo stands against it, or an earlier version's repeat that cannot be identified): the server
    takes it back, as an action of the record's history, inside the transaction that found the reason.

    The answer the line received cannot be taken back and the part may have moved on. From this moment
    nothing decided before counts as a pass (counts, yield, trends, CSV), the record waits for a person
    unless a person's reject stands, and the project is told when it was a pass."""
    keep_line_base(item)
    freeze_line(item)
    was_pass = item.get("verdict") == "합격"
    marked = _mark_return(db, item, reason)
    out, _ = derive_line(db, item, task=project.get("task"))
    store_line(db, project, item, out, source=source, alert=alert and marked, was_pass=was_pass, decided=False)
    return True


def _announce(db, body):
    db.execute("insert into mes.outbox(body) select ? where exists(select 1 from mes.hook)",
               (json.dumps(body, ensure_ascii=False),))
    from . import alert_mail
    alert_mail.schema(db)
    alert_mail.enqueue(db, body)


def withdraw_line(db, project, identifier, reason):
    """Inside the transaction that took the basis away from a line answer that repeated a decision. Whatever
    people decided on the record since does not keep it a pass (``verdicts`` rule 5)."""
    row = db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()
    if not row:
        db.execute("delete from mes.line_copies where id=?", (identifier,))
        return False
    item = record_recovery.readable(row[0])
    if item is None:
        return False   # no pass anywhere while it cannot be read; the next start puts a re-check in its place
    return withdraw(db, project, item, reason)


def _original(project, carried_decision, deleted):
    """The photo a line answer of an earlier version repeated: ``(pid, pixels)``, or None when the record
    does not identify exactly one photo of an inspection that is still here."""
    from . import inspection

    run, decision = carried_decision.get("sourceRun"), carried_decision.get("decision")
    reviewer, at = carried_decision.get("reviewer"), carried_decision.get("reviewedAt")
    if not isinstance(run, str) or not re.fullmatch("[a-f0-9]{32}", run) or run in deleted or not reviewer or not at:
        return None
    root = inspection.home(project) / run
    if root.is_symlink() or os.path.islink(root / "run.sqlite") or not store.run_file(root):
        return None
    try:
        with closing(sqlite3.connect((root / "run.sqlite").resolve().as_uri() + "?mode=ro", uri=True, timeout=0)) as db:
            tables = {row[0] for row in db.execute("select name from sqlite_master where type='table'")}
            if "id" not in {row[1] for row in db.execute("pragma table_info(photos)")}:
                return None
            found = {row[0] for row in db.execute(
                "select id from photos where decision=? and reviewer=? and reviewedAt=?", (decision, reviewer, at))}
            if "decisions" in tables:
                found |= {row[0] for row in db.execute(
                    "select pid from decisions where event='decision' and decision=? and actor=? and at=?",
                    (decision, reviewer, at))}
            if len(found) != 1:
                return None
            pid, = found
            row = db.execute("select details from evidence where pid=?", (pid,)).fetchone() if "evidence" in tables else None
            return pid, (inspection_evidence.interpreted(row[0])[0]["pixels"] if row else None)
    except (sqlite3.Error, ValueError, TypeError):
        return None


def unadopted(db):
    """Line passes that repeat a person's decision and that nothing follows: records of an earlier version."""
    query = (f"select id,body from mes.decisions {{}} where {LINE_REPEAT} "
             "and not exists(select 1 from mes.line_copies c where c.id=decisions.id)")
    try:
        return db.execute(query.format("indexed by decisions_line_repeat")).fetchall()
    except sqlite3.OperationalError:
        pass
    found = []
    for identifier, body in db.execute("select id,body from mes.decisions where id not like '%-%' and "
                                       "not exists(select 1 from mes.line_copies c where c.id=decisions.id)"):
        try:
            item = json.loads(body)
        except ValueError:
            continue
        if (isinstance(item, dict) and item.get("source") == "api" and item.get("verdict") == "합격"
                and (item.get("carriedDecision") or {}).get("sourceRun") and item.get("humanVerdict") is None):
            found.append((identifier, body))
    return found


def unlinked(db):
    """Line passes of an earlier version that one person confirmed over a repeat and that nothing links to
    what they repeated (``LINE_UNLINKED``)."""
    query = (f"select id,body from mes.decisions {{}} where {LINE_UNLINKED} "
             "and not exists(select 1 from mes.line_copies c where c.id=decisions.id)")
    try:
        return [(identifier, body) for identifier, body in db.execute(query.format("indexed by decisions_line_unlinked"))
                if unlinked_line(json.loads(body))]
    except sqlite3.OperationalError:
        pass
    found = []
    for identifier, body in db.execute("select id,body from mes.decisions where "
                                       "not exists(select 1 from mes.line_copies c where c.id=decisions.id)"):
        try:
            item = json.loads(body)
        except ValueError:
            continue
        if unlinked_line(item):
            found.append((identifier, body))
    return found


def unlinked_line(item):
    """``LINE_UNLINKED`` for one record, whose history is only the earlier version's. Once a person of this
    version has acted on a record, the upgrade check has already handled it (it runs before any request);
    the pass people decide since is theirs, also on an earlier version's record whose first answer this
    version could only take from what that version stored."""
    return (isinstance(item, dict) and item.get("source") == "api" and item.get("verdict") == "합격"
            and item.get("humanVerdict") is not None and item.get("carriedDecision") is None
            and item.get("initialCarriedDecision") is None and item.get("sourceDecisionChanged") is None
            and stored_values.reason_codes(item.get("initialReasons"))[:1] == ["operator_decision"]
            and not any(isinstance(entry, dict) and entry.get("act") for entry in item.get("overrideHistory") or []))


def _first_answer(db, identifier):
    """What the line was first told for a record, as kept for its request key: the decision it repeated."""
    if not db.execute("select 1 from mes.sqlite_master where name='line_requests'").fetchone():
        return None
    for (raw,) in db.execute("select decision from mes.line_requests where decision is not null "
                             "and json_valid(decision) and json_extract(decision,'$.decisionId')=?", (identifier,)):
        answer = json.loads(raw)
        first = answer.get("carriedDecision") if isinstance(answer, dict) else None
        if isinstance(first, dict) and first.get("sourceRun"):
            return first
    return None


def adopt_lines(project, deleted=()):
    """Line passes recorded before repeats were followed (``line_copies``), each handled once.

    The record names the inspection, the person and the time of the decision it repeated. When that
    identifies exactly one photo and its decision still stands, the pass is followed from now on. When the
    decision has changed or is contradicted the pass is withdrawn. When the photo cannot be identified with
    certainty the pass is unverified: it is withdrawn too. None is announced by itself: the first start of this
    version tells one number and one list (``notice_follow.first_start``). One transaction: it either happens or
    it does not, and a second run finds nothing left to do."""
    directory = store.v2_dir(project)
    with decision_records.connection(directory) as db:
        if not unadopted(db) and not unlinked(db):
            return None
        db.execute("begin immediate")
        tracked = withdrawn = unverified = 0
        at = datetime.now(timezone.utc).isoformat()
        for identifier, body in unlinked(db):
            item = json.loads(body)
            # The link is recovered from the first answer kept for the request key, when it names exactly one
            # photo; otherwise the pass cannot be shown to stand on anything and waits for a person.
            first = _first_answer(db, identifier)
            found = _original(project, first, deleted) if first else None
            if found is None:
                withdraw(db, project, item, UNVERIFIED, source=((first or {}).get("sourceRun") or "", None, None,
                                                               (first or {}).get("decision") or "OK"), alert=False)
                unverified += 1
                continue
            keep_line_base(item)
            item["initialCarriedDecision"] = {key: first.get(key) for key in ("sourceRun", "decision", "reviewer",
                                                                              "reviewedAt")}
            db.execute("insert or replace into mes.line_copies values(?,?,?,?,?,?,null,?)",
                       (identifier, first["sourceRun"], found[0], found[1], first["decision"], DECIDED,
                        item.get("time")))
            out, _ = derive_line(db, item, deleted=deleted, task=project.get("task"))
            store_line(db, project, item, out, alert=False, was_pass=True, decided=False)
            if item.get("verdict") == "합격":
                tracked += 1
            else:
                withdrawn += 1
        for identifier, body in unadopted(db):
            item = json.loads(body)
            first = item["carriedDecision"]
            found = _original(project, first, deleted)
            if found is None:
                withdraw(db, project, item, UNVERIFIED, source=(first.get("sourceRun") or "", None, None,
                                                               first.get("decision") or "OK"), alert=False)
                unverified += 1
                continue
            source = (first["sourceRun"], found[0], found[1], first["decision"])
            reason = (OTHER_PART if item.get("partId")
                      else supported(db, (None, None, *source, 0, 0), deleted, state=store.metadata(project)[0]))
            if reason:
                withdraw(db, project, item, reason, source=source, alert=False)
                withdrawn += 1
            else:
                db.execute("insert or replace into mes.line_copies values(?,?,?,?,?,?,null,?)",
                           (identifier, *source, CARRIED, item.get("time")))
                tracked += 1
        db.execute("""insert into mes.carry_lines values(1,?,?,?,?) on conflict(id) do update set
                      tracked=tracked+excluded.tracked, withdrawn=withdrawn+excluded.withdrawn,
                      unverified=unverified+excluded.unverified, at=excluded.at""",
                   (tracked, withdrawn, unverified, at))
    return dict(tracked=tracked, withdrawn=withdrawn, unverified=unverified)


def adopted(project):
    """What the upgrade did with the line passes of earlier versions, for the operation status."""
    directory = store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        return None
    with decision_records.connection(directory) as db:
        row = db.execute("select tracked,withdrawn,unverified,at from mes.carry_lines where id=1").fetchone()
    return dict(tracked=row[0], withdrawn=row[1], unverified=row[2], at=row[3]) if row and (row[1] or row[2]) else None


def single_line_passes(db, percent):
    """Line records that stand as a pass by one person's decision alone and that the two-person confirmation
    selects (the sampling of ``review_claims.second_key``): ``(id, name, part, reviewer, at)``."""
    from . import review_claims

    found = []
    if not percent:
        return found
    for identifier, body in db.execute("""select id,body from mes.decisions where json_extract(body,'$.source')='api'
            and json_extract(body,'$.humanVerdict')='OK' and json_extract(body,'$.verdict')='합격'
            and json_extract(body,'$.lineSecondCheck') is null"""):
        item = json.loads(body)
        history = item.get("overrideHistory") or []
        last = history[-1] if history and isinstance(history[-1], dict) else None
        if last is None or last.get("decision") != "OK":
            continue
        if review_claims.second_key("line", identifier, last.get("revision") or len(history), percent):
            found.append((identifier, item.get("name"), item.get("partId"), last.get("actor"), last.get("at")))
    return found


def list_single_line_passes(project, state):
    """Once per project, at the first start of the version in which a selected line pass waits for a
    different person: the passes one person made before that are listed for the administrator with a
    count. They are not rewritten. One transaction; a second run finds the mark and does nothing."""
    with decision_records.connection(store.v2_dir(project)) as db:
        if db.execute("select 1 from mes.line_single_checked where id=1").fetchone():
            return
        db.execute("begin immediate")
        rows = single_line_passes(db, review_claims.percent(state))
        db.executemany("insert or replace into mes.line_single_passes values(?,?,?,?,?)", rows)
        db.execute("insert into mes.line_single_checked values(1,?,?)",
                   (datetime.now(timezone.utc).isoformat(), len(rows)))


def single_passes(project):
    """The list of ``list_single_line_passes`` for the operation status, newest first."""
    directory = store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        return None

    def read(db):
        mark = db.execute("select at,count from mes.line_single_checked where id=1").fetchone()
        if not mark or not mark[1]:
            return None
        items = [dict(decisionId=row[0], name=row[1], partId=row[2], reviewer=row[3], at=row[4])
                 for row in db.execute("select id,name,part,reviewer,at from mes.line_single_passes "
                                       "order by at desc, id limit 20")]
        return dict(count=mark[1], at=mark[0], items=items)

    return decision_records.consistent_read(directory, read)


def source_facts(project, row, fingerprint, ledger=None):
    """``_source_facts``, and None as well when the file of that inspection is damaged."""
    from . import unstarted

    try:
        return _source_facts(project, row, fingerprint, ledger)
    except unstarted.UNREADABLE as exc:
        if unstarted.passing(exc):
            raise
        unstarted.inspection_unreadable(project, row["run"], exc)
        return None


def _source_facts(project, row, fingerprint, ledger):
    """Read the original again at the moment its decision is repeated. None means it can no longer be trusted."""
    from . import inspection

    root = inspection.home(project) / row["run"]
    if root.is_symlink() or not store.run_file(root):
        return None
    # A line request has finished reading the ledger. An inspection is still in its own transaction.
    with (inspection.connection(root) if ledger is None else
          closing(read_form.open_file(root / "run.sqlite", timeout=0))) as db:
        db.row_factory = sqlite3.Row
        photo = db.execute("select decision,reviewer,reviewedAt from photos where id=?",
                           (row["pid"],)).fetchone()
        details = inspection.carry.read(db, row["pid"])
        if (not photo or not details or photo["decision"] != row["decision"] or details.get("sourceRun")
                or details.get("needsReview") or details.get("inputIssue") or details.get("modelInputIssue")
                or (fingerprint is not None and details.get("fingerprint") != fingerprint)):
            return None
        return photo["reviewer"], photo["reviewedAt"]


def origin(row):
    found = dict(sourceRun=row["run"])
    if type(row["pid"]) is int and row["pid"] > 0:
        found["sourcePhotoId"] = row["pid"]
    found["sourceSorting"] = bool(row["sorting"])
    return found


def apply(project, details, found, ledger=None):
    """Second half of carrying (after holds and regions): the decision itself, from the people's current word.

    ``found`` is ``standing()`` for this photo. Returns ``(decision, reviewer, reviewedAt)`` to repeat, or
    None. ``details`` gains the hold and its reason whenever a person has to look again.
    """
    kind, row = found["kind"], found["row"]
    if kind is None:
        return None
    if kind == "carry" and carries_pass(row["decision"], row["sorting"]):
        # No pass is carried: this record states its own verdict (the model's, or a person's later). The person's
        # record is read now all the same (ruling 2 on R6-24): when it no longer says that pass, the index is
        # behind (it may hide a reject), so the model's pass of the same picture stops here, the photo waits for a
        # person and the index is read again before its next use. Nothing is written here (as below).
        if source_facts(project, row, details.get("fingerprint"), ledger) is None:
            forget(project)
            details.update(needsReview=True, blockOnUndo=True, returnedFor=SOURCE_CHANGED)
        return None
    if kind == "carry":
        if details.get("needsReview"):
            # An earlier hold on this photo is still open. Name what the person says now, not what an
            # earlier copy had repeated before it was taken back.
            details["previousDecision"] = dict(origin(row), decision=row["decision"])
            return None
        facts = source_facts(project, row, details.get("fingerprint"), ledger)
        if facts is None:
            # The index and the inspection disagree: nothing is repeated, the photo waits for a person, and
            # the index is read again before its next use. Nothing is written here: the caller is in the
            # middle of its own transaction on the same ledger.
            forget(project)
            details.update(needsReview=True, blockOnUndo=True, returnedFor=SOURCE_CHANGED,
                           previousDecision=dict(origin(row), decision=row["decision"]))
            return None
        details.update(origin(row))
        return row["decision"], facts[0], facts[1]
    details.update(needsReview=True, blockOnUndo=True)
    if found.get("waiting"):
        # The decision this photo would repeat waits for its second person: nothing is repeated, and the
        # photo says only that it waits, never which verdict (the second person may be the one who reads it).
        details["returnedFor"] = SOURCE_WAITING
        return None
    if row.get("run") is not None and row["decision"] != HELD_WORD:
        details["previousDecision"] = dict(origin(row), decision=row["decision"])
    if kind == "conflict" or row.get("run") is None:
        details["returnedFor"] = found.get("reason") or CONFLICT
    return None


def end_carried_passes(project, deleted=()):
    """No pass is carried (this release): every pass that a record took over from another record becomes a
    re-check. The one conversion, run inside ``ensure`` before anything is counted again, and safe to run again
    (a second run finds nothing). Returns the decision identifiers it made stricter, in order.

    Only the records themselves change: a line record is taken back as an action of its history (no notice:
    an answer already sent stays as sent); an inspected photo is queued for its return with the reason
    ``PASS_NOT_CARRIED`` (``return_to_review`` keeps ``photos.result``, the assignment and the history, and
    appends the return). Nothing is announced from here; the caller's flush returns the photos."""
    directory = store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        return []
    stricter, photos = [], 0
    with decision_records.connection(directory) as db:
        db.execute("begin immediate")
        for copy in db.execute("select * from mes.photo_copies").fetchall():
            if copy[0] in deleted or not carries_pass(copy[5], copy[7]):
                continue
            db.execute("""insert into mes.carry_pending(run,pid,reason,actor,found) values(?,?,?,?,1)
                          on conflict(run,pid) do update set reason=excluded.reason""",
                       (copy[0], copy[1], PASS_NOT_CARRIED, "server"))
            stricter.append(f"{copy[0]}-{copy[1]}")
            photos += 1
        # The ledger's own mark of what a record took over finds them too when the inspection or its index entry is
        # not there. The record and the counts are a re-check first; the inspection follows when it can be read.
        for identifier, body in db.execute(f"select id,body from mes.decisions where {PHOTO_REPEAT}").fetchall():
            item, key = json.loads(body), record_recovery.photo_key(identifier, directory / "inspections")
            run = item.get("runId") or (key[0] if key else None)
            word = (item.get("carriedDecision") or {}).get("decision") or item.get("humanVerdict")
            if run in deleted or not carries_pass(word, bool(item.get("sorting"))):
                continue
            item.update(verdict="재검", reasons=["changed_evidence", PASS_NOT_CARRIED], humanVerdict=None,
                        decisionSourceRun=None, carriedDecision=None, saidPass=word == "OK")
            _save(db, project, item)
            db.execute("update mes.carry_runs set mark=null where run=?", (run,))   # its inspection is read again
            stricter.append(identifier)
        lines = [row[0] for row in db.execute("select id,decision from mes.line_copies where state in (?,?)",
                                              (CARRIED, DECIDED)).fetchall() if carries_pass(row[1], 0)]
        lines += [row[0] for row in db.execute(f"select id from mes.decisions where {LINE_REPEAT}").fetchall()]
        lines += [identifier for identifier, body in db.execute(
            f"select id,body from mes.decisions where {LINE_UNLINKED}").fetchall() if unlinked_line(json.loads(body))]
        for identifier in dict.fromkeys(lines):
            row = db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()
            if row is None:
                db.execute("delete from mes.line_copies where id=?", (identifier,))
                continue
            item = json.loads(row[0])
            if item.get("sourceDecisionChanged") or item.get("verdict") != "합격":
                continue
            withdraw(db, project, item, PASS_NOT_CARRIED, alert=False)
            stricter.append(identifier)
    if photos:
        with _guard:
            _dirty.add(str(directory))
    return list(dict.fromkeys(stricter))


def follows(project, run, ledger, *, waits=(), opened=None, busy=None):
    """Does the ledger follow this inspection (``sync``)? None: its change mark is the one the ledger noted. Otherwise
    ``record_recovery.UNAVAILABLE``: the file cannot be read, or ``BEHIND``: one of the two is an older copy. The start's
    comparison is asked for then (``ready``), which reads the inspections again whose marks differ.

    Both files are written in one transaction, yet are read here one after the other: a decision between the two readings
    looks like a difference. So a difference is looked at again after each of ``waits``. Never wait on a locked file:
    the caller may hold the ledger its writer needs to commit. ``ledger``: a connection with the ledger
    attached; when it is the one that writes the inspection, the mark from before its transaction counts as well.
    ``busy``: called when the file cannot be read only because somebody writes it at this moment."""
    from . import unstarted

    path = store.v2_dir(project) / "inspections" / run / "run.sqlite"
    main = next((row[2] for row in ledger.execute("pragma database_list") if row[1] == "main"), "")
    own = bool(main) and Path(main).resolve() == path.resolve()
    if own and getattr(_mine, "reading", None) == run:
        return None   # it is being compared right now
    for wait in (0, *waits):
        if wait:
            time.sleep(wait)
        try:
            if opened is not None and opened.in_transaction and not own:
                # A report reads this inspection in one snapshot. A pending commit cannot
                # change it, but can prevent a second connection from taking the same lock.
                marks = _own_marks(opened)
                accepted = marks[:1] if marks else ()
            elif own:
                marks = _own_marks(ledger)
                accepted = marks[:2] if marks and ledger.in_transaction else marks[:1] if marks else ()
            else:
                with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0)) as db:
                    if not db.execute("select 1 from sqlite_master where name='photos'").fetchone():
                        return record_recovery.UNAVAILABLE
                    marks = _own_marks(db)
                accepted = marks[:1] if marks else ()
        except sqlite3.OperationalError as exc:
            if record_wait.busy(exc):
                record_wait.later(path)
                if busy is not None:
                    busy()
                return record_recovery.UNAVAILABLE
            unstarted.inspection_unreadable(project, run, exc)
            return record_recovery.UNAVAILABLE
        except sqlite3.Error as exc:
            unstarted.inspection_unreadable(project, run, exc)
            return record_recovery.UNAVAILABLE
        except OSError:
            return record_recovery.UNAVAILABLE
        noted = ledger.execute("select mark from mes.carry_runs where run=?", (run,)).fetchone()
        noted = noted[0] if noted else None
        if (noted or marks[2]) in accepted if marks else noted is None:
            return None
    with _guard:
        asked = _behind.setdefault(_key(project), set())
        if (found := (run, marks and marks[0], noted)) not in asked:   # once for each difference: it can stay
            asked.add(found)
            if _key(project) in _built:
                _inspection_only.add(_key(project))
            _built.discard(_key(project))
    return record_recovery.BEHIND


def unreadable_row(project, body):
    """A record that nobody can read was met. The comparison sets it aside and writes it again from its inspection, so it is
    owed now and not only at the next start. Once for each text: one can stay (``record_recovery.set_aside``)."""
    met = ("row", hashlib.sha256(str(body).encode(errors="backslashreplace")).hexdigest())
    with _guard:
        asked = _key(project) in _built and met not in _behind.setdefault(_key(project), set())
        if asked:
            _behind[_key(project)].add(met)
    if asked:
        ask_again(store.v2_dir(project), "text")


def _own_marks(db):
    """``(mark, began, first)`` of an inspection file (``mark_schema``), or None when it has none."""
    return tuple(db.execute("select mark,began,first from main.change_mark").fetchone()) if marked(db) else None


def forget(project):
    """Have the index read again from the inspections before it is next used. Writes nothing."""
    with _guard:
        _stale.add(_key(project))


def return_to_review(project, run, pid, reason, actor, found=0, *, timeout=None):
    """Take a repeated decision back: the photo waits for a person, who is told why.

    ``found``: the repeat was stored before the index was read (an earlier version, a restore). It is
    counted for the operation status in the same transaction that returns it."""
    from . import inspection, inspection_counts, unstarted

    root = inspection.home(project) / run
    state = store.metadata(project)[0]
    gone = run in inspection.deleted_run_ids(state) or root.is_symlink()
    if not gone and not store.run_file(root):
        if closed := unstarted.does_not_open(root):
            raise closed   # it is there: the return stays queued until it opens
        gone = True
    if not gone:
        inspection_counts.ensure(root)
    token = decision_records.check_before_save.set(None)  # these records are not the caller's own
    previous_upgrade = getattr(_mine, "upgrading", None)
    if reason == PASS_NOT_CARRIED:
        _mine.upgrading = f"{run}-{pid}"
    try:
        with store.project_lock(project), (inspection.connection(root, timeout=timeout) if not gone
                                           else decision_records.connection(store.v2_dir(project))) as db:
            if gone:
                db.execute("delete from mes.carry_pending where run=? and pid=?", (run, pid))
                db.execute("delete from mes.photo_copies where run=? and pid=?", (run, pid))
                return False
            decision_records.begin_run_write(db, root)
            # An older reader of this inspection can hold up COMMIT. Once both
            # writers are reserved, do not keep the project and ledger for the
            # full background retry interval. On rollback the queue entry and
            # the ledger's re-check stay durable for the next attempt.
            if timeout is not None and db.execute("pragma busy_timeout").fetchone()[0] > 100:
                db.execute("pragma busy_timeout=100")
            photo = db.execute("select decision,result from photos where id=?", (pid,)).fetchone()
            details = inspection.carry.read(db, pid)
            done = False
            if photo and photo["decision"] is not None and details:
                spec = json.loads(db.execute("select spec from run").fetchone()[0])
                recipe = inspection.photo_recipe(db, spec, pid)
                history = photo_history.History(db, pid, photo_history.row_of(db, pid), details, recipe)
                now = history.derive()
                # The repeat stands on the photo, or a person's confirmation of it: the server takes it back,
                # as an action of its history.
                source = details if now["sourceRun"] else (now.get("confirms") or {})
                # Or it is a person's own pass, and somebody has rejected the same picture since. It was sent back when they did
                # (the ledger has said re-check since then, and nobody could decide it meanwhile): it goes back also when
                # that word has ended before this file could be written.
                direct = (reason == CONFLICT and not source.get("sourceRun") and now["decision"] == "OK"
                          and not now["needsReview"] and not now["sorting"])
                if direct:
                    word = standing(db, details.get("pixels"), None, trial=bool(spec.get("trial")), sorting=False,
                                    deleted=inspection.deleted_run_ids(state), exclude=(run, pid))
                    previous = (dict(origin(word["row"]), decision=word["row"]["decision"])
                                if verdicts.against_pass(word) and word["row"].get("run") is not None else None)
                if direct or source.get("sourceRun"):
                    if not direct:
                        previous = dict(sourceRun=source["sourceRun"], decision=photo["decision"])
                    for key in ("sourcePhotoId", "sourceSorting"):
                        if key in source and not direct:
                            previous[key] = source[key]
                    copy = db.execute("select pixels,trial,sorting from mes.photo_copies where run=? and pid=?",
                                      (run, pid)).fetchone()
                    if reason == CONFLICT and copy:
                        # Name the decision that stands against it (a reject when there is one), as a new
                        # inspection would.
                        word = standing(db, copy[0], None, trial=copy[1], sorting=copy[2],
                                        deleted=inspection.deleted_run_ids(state))
                        # The pass it stood against may have been sent back already: the reject then stands alone.
                        if word["kind"] in ("conflict", "reject") and word["row"].get("run") is not None:
                            previous = dict(origin(word["row"]), decision=word["row"]["decision"])
                    current = inspection.decision_revision(db, dict(id=pid))
                    history.keep_frozen()
                    history.carried_row()
                    history.keep_base()
                    current = max(current, 1)
                    meta = dict(kind=verdicts.RETURN, reason=reason, previous=previous, seq=_next(db))
                    if repeat_withdrawn(db, history, lambda: inspection.deleted_run_ids(state)) is False:
                        meta["unverified"] = True   # a repeated reject still stands on the original, as far as is known
                    history.append(current + 1, "undo", photo["decision"], None, actor or "server",
                                   datetime.now(timezone.utc).isoformat(), meta)
                    out = history.derive()
                    details = photo_history.write(db, pid, out, details)
                    if now.get("confirms") or direct:
                        # The person's own decision no longer stands as one either (it waits for a person).
                        db.execute("delete from mes.photo_decisions where run=? and pid=?", (run, pid))
                    result = json.loads(photo["result"] or "{}")
                    decision_records.run_record(db, root, project["id"], recipe, pid,
                                                field_state=state if result.get("fieldAssignment") else None)
                    # A watch may have copied this photo as a pass. That copy leaves the pass folder with the decision.
                    live_copies.take_back(project, db, root, pid, reason, actor, upgrade=bool(found))
                    if found:
                        at = datetime.now(timezone.utc).isoformat()
                        db.execute("update mes.carry_index set returned=returned+1, at=? where id=1", (at,))
                        db.execute("insert or replace into mes.carry_returned values(?,?,?)", (run, pid, at))
                    done = True
            db.execute("delete from mes.carry_pending where run=? and pid=?", (run, pid))
            db.execute("delete from mes.photo_copies where run=? and pid=?", (run, pid))
            sync(db, root)
    finally:
        _mine.upgrading = previous_upgrade
        decision_records.check_before_save.reset(token)
    return done


def _flush(project, *, only=None, timeout=None):
    """Returns (returned, left). Each repeat on its own: one that fails stays queued and stops no other."""
    directory = store.v2_dir(project)
    key = str(directory)
    done, left, busy, empty = 0, 0, set(), False
    if not (directory / decision_records.FILE).is_file():
        with _guard:
            if not _open.get(key):
                _dirty.discard(key)
        return 0, 0   # nothing was ever queued
    try:
        with decision_records.connection(directory) as db:
            pending = list(db.execute("select run,pid,reason,actor,found from mes.carry_pending"
                                      + (" where run=?" if only else "") + " order by run,pid", (only,) if only else ()))
        for row in pending:
            if row[0] in busy:
                left += 1  # the same inspection could not be written a moment ago
                continue
            try:
                done += bool(return_to_review(project, *row, timeout=timeout))
            except Exception:
                left += 1
                busy.add(row[0])
                logging.getLogger(__name__).warning(
                    "A repeated decision could not be returned to review yet; it stays queued", exc_info=True)
        with decision_records.connection(directory) as db:
            empty = db.execute("select 1 from mes.carry_pending limit 1").fetchone() is None
    except Exception:
        left += 1
        logging.getLogger(__name__).warning("Queued repeats could not be read; they stay queued", exc_info=True)
    with _guard:
        # The store is marked for as long as anything is queued: a reader never skips the check while a
        # repeat is still being returned by someone else. A decision that has queued repeats and not yet
        # handed them over (``_open``) keeps the mark as well.
        if left or not empty:
            _dirty.add(key)
        elif not _open.get(key):
            _dirty.discard(key)
    if done:
        # Their copies in a watch's pass folder leave it now, outside every lock.
        live_copies.settle(project)
    return done, left


def _release(key):
    with _guard:
        _open[key] = _open.get(key, 1) - 1
        if _open[key] <= 0:
            del _open[key]


def flush(project, *, force=False, timeout=REQUEST_SECONDS, wait=True):
    """Return every queued repeat to review. Called after the decision that changed their basis is committed.

    Never raises: the decision is durable, and so is the queue. What cannot be returned at once is tried
    again by the follow-up loop and before the inspection that holds it is next read (``require_returned``).
    ``wait=False`` (a person's request): the repeats are already marked in the decision's own transaction
    and none is read before it is returned, so the inspection files are corrected by the background
    worker and the request does not wait for them.
    """
    key = _key(project)
    keys = _mine.__dict__.setdefault("keys", set())
    mine = key in keys
    keys.discard(key)
    if not wait:
        if mine or key in _dirty:
            _later(project, mine)
        return 0
    if mine:
        _release(key)
    if not (force or mine or key in _dirty):
        return 0
    return _flush(project, timeout=timeout)[0]


_work = threading.Condition()
_tasks = deque()   # (project, whether a decision of that request still holds the store open)
_worker = None


def _later(project, mine):
    global _worker
    with _work:
        key = _key(project)
        if mine or not any(_key(queued) == key for queued, _ in _tasks):
            _tasks.append((project, mine))
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_background, name="DecisionRepeats", daemon=True)
            try:
                _worker.start()
            except RuntimeError:
                _worker = None
                while _tasks:
                    pending, held = _tasks.popleft()
                    if held:
                        _release(_key(pending))
                # Pending returns stay in the ledger for the next flush.
                logging.getLogger(__name__).exception("Returning repeated decisions could not start")
        _work.notify_all()


def _background():
    while True:
        with _work:
            while not _tasks:
                _work.wait()
            project, mine = _tasks[0]
        try:
            if mine:
                _release(_key(project))
            _flush(project, timeout=RETRY_SECONDS)
            _read_named(project)
        except Exception:
            logging.getLogger(__name__).exception("Returning repeated decisions in the background failed")
        finally:
            with _work:
                _tasks.popleft()
                if _key(project) in _named:   # named while this was on its way
                    _tasks.append((project, False))
                _work.notify_all()


def idle(timeout=None, *, drop=False):
    """Wait until the background worker has nothing left to do. ``drop`` (the service is stopping): what it
    has not started stays queued in the ledger and is returned at the next start."""
    with _work:
        while drop and len(_tasks) > 1:
            project, mine = _tasks.pop()
            if mine:
                _release(_key(project))
        return _work.wait_for(lambda: not _tasks, timeout)


def _pending(directory, run):
    """The photos of one inspection whose repeated decision is queued to be returned, read from the ledger
    itself: a queue left by a stop is on record there and nowhere else (nothing in memory survives a start)."""
    path = Path(directory) / decision_records.FILE
    if not path.is_file():
        return []
    try:
        # Read-only and without the ledger's schema: this is asked before every read of an inspection.
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=record_wait.seconds(directory, 15))) as db:
            if not record_wait.first(db, "select 1 from sqlite_master where name='carry_pending'").fetchone():
                return []
            return [row[0] for row in db.execute("select pid from carry_pending where run=?", (run,))]
    except sqlite3.Error:
        # Not readable at this moment: the full check decides (it reads the same queue and answers 503
        # while it cannot return what is queued).
        return [None]


def pending_in(root):
    """The photos of one inspection whose repeated decision is queued to be returned and still stored."""
    return _pending(root.parent.parent, root.name)


def require_returned(project, run):
    """Before an inspection is read or written: a repeat in it whose basis changed is returned first.

    While that cannot be done the inspection is not shown, because it would show the repeat as decided.
    The queue is read from the ledger on every request, so a repeat still queued after a restart is never
    shown as decided before the start's own return has reached it."""
    if getattr(_mine, "returning", False) or not _pending(store.v2_dir(project), run):
        return
    _mine.returning = True
    try:
        left = _flush(project, only=run, timeout=REQUEST_SECONDS)[1]
    finally:
        _mine.returning = False
    if left:
        raise ApiV2Error(503, "decision_change_pending",
                         "바뀐 판정을 이 검사에 반영하는 중입니다. 잠시 뒤 다시 시도하십시오.")


class Stopped(Exception):
    """The service is stopping: the inspections are read again at the next start."""


def checking(project):
    """None, or how far the reading of this project's inspections is while it runs (``ensure``):
    ``dict(done=, total=)``, counted in inspections unless the recount message names another unit. A comparison a request started (``compare``) is said only when it
    takes longer than the requests wait for it."""
    key = _key(project)
    with _guard:
        state = _checking.get(key)
        if not state or key in _comparing and time.monotonic() < _comparing[key][1]:
            return None
        return dict(state)


def ledger_exchanged(directory):
    """The ledger was lost, or another one was put in its place, while the server runs: it may not know a reject that an
    inspection holds, and a new pass of the same picture would stand. No pass of the project is answered, told or copied
    before the comparison of a start was made again (``ensure``)."""
    ask_again(directory, "ledger")


OWED = ".read-again"   # in the folder of an inspection that was named, until it was read (``unreadable_action``)
_named = {}   # {project store: {inspection: the photos}} the background worker has still to read
_comparing_named = {}   # the same, from taking the work until each inspection has been attempted
_put_off = {}   # the same of files that were in use: the follow-up loop names them again


def upgrading_notice(identifier):
    """A return of an inherited pass belongs to the upgrade even when flush
    finishes it later on another thread. Only that pending record is covered.
    """
    return getattr(_mine, "comparing", False) or getattr(_mine, "upgrading", None) == identifier


def comparing_action(project, run, pid):
    """Only defer a notice while the worker can still replace it. A failed comparison leaves the notice due."""
    key = _key(project)
    with _work:
        # _background keeps the running project at the head until it has attempted every name.
        # A failed start or idle(drop=True) can leave names but no task for this project.
        return bool(_worker and _worker.is_alive()
                    and (pid in _named.get(key, {}).get(run, ()) or pid in _comparing_named.get((key, run), ()))
                    and any(_key(task) == key for task, _ in _tasks))


def _owed(root):
    """Since when the inspection is named to be read again, or None."""
    try:
        return os.lstat(root / OWED).st_mtime_ns
    except OSError:
        return None


def _paid(root, since, pids=None):
    """The inspection was read (``pids``: these photos of it), and the ledger holds what it says. One that was named again
    meanwhile stays named."""
    with _guard:
        _found.difference_update([key for key in _found if key[0] == os.path.realpath(root) and (pids is None or key[1] in pids)])
        if since is not None and _owed(root) == since:
            (root / OWED).unlink(missing_ok=True)


def _unreadable_passes(db, pids):
    """The same candidates for a background comparison and the final reading before deletion."""
    if not pids:
        return set()
    tables = {row[0] for row in db.execute("select name from main.sqlite_master where type='table'")}
    if not {"photos", "run"} <= tables or db.execute(
            "select 1 from main.run where case when json_valid(spec) then json_extract(spec,'$.mode') end='sorting'").fetchone():
        return set()
    held = ("select 1 from main.evidence e where e.pid=p.id and case when json_valid(e.details) then "
            "json_extract(e.details,'$.needsReview') end") if "evidence" in tables else "select 1 where 0"
    return {pid for pid, in db.execute(f"""select p.id from main.photos p where p.decision is not 'NG'
        and p.id in (select value from json_each(?)) and not exists ({held})""", (json.dumps(sorted(pids)),))}


def unreadable_action(db, pids):
    """Whoever finds a photo with an action that nobody can read (``photo_history.unreadable``) and whose inspection still
    stores a pass names it here. What was damaged moves no change mark, so no comparison would look at it. The background
    worker compares the photo at once (``_read_named``) and writes it and its record as a re-check, which every list, count
    and search follows from then on; the project goes on answering meanwhile. The folder of the inspection keeps the name
    (``OWED``), so that a stop before that forgets nothing: the comparison of the next start reads the inspection.
    Nothing is written into the inspection or the ledger here: the caller can hold either. Once for each photo until it was
    read: a file that cannot be written is asked for again at the next start. A reading of the assistant leaves nothing in the
    project and names nothing: the next reader of a page does. A photo whose stored result cannot be read goes the same way
    (``unreadable_results``)."""
    if read_form.active() or pass_releases.only_asked():
        return
    file = next((row[2] for row in db.execute("pragma database_list") if row[1] == "main"), "")
    root = Path(file).parent
    if not file or Path(file).name != "run.sqlite" or root.parent.name != "inspections" or getattr(_mine, "reading", None) == root.name:
        return
    passing = _unreadable_passes(db, pids)
    here = os.path.realpath(root)
    with _guard:
        passing -= {pid for folder, pid in _found if folder == here}
        _found.update((here, pid) for pid in passing)
        folder = root.parent.parent   # as this process knows it: SQLite says where a link leads
        known = next((key for key in _built if os.path.realpath(key) == os.path.realpath(folder)), None)
    if not passing:
        return
    try:
        with _guard:
            (root / OWED).touch()
    except OSError:   # a full disk, a folder that cannot be written: this process knows it all the same
        logging.getLogger(__name__).warning("That an inspection has to be read again could not be noted", exc_info=True)
    if known:   # otherwise a comparison is owed anyway, and it reads what is named
        _name(known, root.name, passing)


def unreadable_results(db, items):
    """The same for whoever meets photos (``items``, as their inspection reads them) whose stored result cannot be read."""
    if found := {item["id"] for item in items if stored_values.UNREADABLE in (item.get("reason"), item.get("reasonCode"))}:
        unreadable_action(db, found)


def _name(key, run, pids):
    from . import unstarted

    try:
        project = unstarted.project_of(Path(key).parent)
    except (OSError, ValueError, KeyError, TypeError):
        logging.getLogger(__name__).warning("A named photo is compared at the next start", exc_info=True)
        return
    with _work:
        _named.setdefault(key, {}).setdefault(run, set()).update(pids)
    _later(project, False)


def _read_named(project):
    """Compare the photos that were named (``unreadable_action``) with their records, each in a transaction of its own that
    does not grow with its inspection."""
    from . import inspection, inspection_counts, unstarted

    key = _key(project)
    with _work:
        named = _named.pop(key, {})
        _comparing_named.update({(key, run): pids for run, pids in named.items()})
    for run, pids in named.items():
        root = inspection.home(project) / run
        since = _owed(root)
        try:
            if not _compared(project) or root.is_symlink() or not store.run_file(root):
                continue   # the comparison that is owed reads it
            inspection_counts.ensure(root)
            for pid in sorted(pids):
                _as_it_reads(project, root, pid)
            _paid(root, since, pids)
        except Exception as exc:
            logging.getLogger(__name__).warning("A photo whose history cannot be read could not be compared yet", exc_info=True)
            if unstarted.passing(exc):
                with _work:
                    _put_off.setdefault(key, {}).setdefault(run, set()).update(pids)
        finally:
            with _work:
                _comparing_named.pop((key, run), None)
    if key in _dirty:
        _flush(project, timeout=RETRY_SECONDS)


def _as_it_reads(project, root, pid):
    """One photo is written from its own history, and with it its index, its record and what rested on it."""
    from . import inspection

    with line_stops.writing(project), store.project_lock(project):
        if root.is_symlink() or not store.run_file(root):
            return   # deletion won the lock; never open or recreate the project
        state = store.metadata(project)[0]
        if root.name not in inspection.deleted_run_ids(state) and action_owed(project, root.name, pid):
            _compare_photos(project, root, state, [pid], RETRY_SECONDS)


def action_owed(project, run, pid):
    folder = os.path.realpath(store.v2_dir(project) / "inspections" / run)
    with _guard:
        return (folder, pid) in _found


# One larger batch took more than five seconds under the project lock. For a deletion the
# ledger and archived count suffice. The worker still owns a file left by a refused removal.
REMOVAL_COMPARE_LIMIT = 100


def settle_before_removal(project, root, state, *, settled=None):
    """Called with the project lock. A name survives a failed worker in _found, a restart in OWED.
    Settle the whole batch in one transaction. A busy inspection cannot delay its deletion: its
    ledger records and the archived count then say re-check without writing the inspection."""
    from . import inspection

    here = os.path.realpath(root)
    with _guard:
        pids = {pid for folder, pid in _found if folder == here}
    since = _owed(root)
    # A direct deletion can be the first reader since an action was damaged. No change
    # mark, page visit or pending task is needed for this last check of the inspection.
    with _reading(root.name), inspection.preview_connection(root) as db:
        pids.update(_unreadable_passes(db, photo_history.unreadable(db)))
    if not pids:
        return set()
    if len(pids) <= REMOVAL_COMPARE_LIMIT:
        try:
            _compare_photos(project, root, state, sorted(pids), .05, removing=True, settled=settled)
        except (sqlite3.Error, OSError, ValueError, KeyError, TypeError, ApiV2Error):
            logging.getLogger(__name__).warning("Keeping unreadable actions as re-checks in the ledger", exc_info=True)
        else:
            _paid(root, since, pids)
            return set()
    return settle_from_ledger(project, root, pids, settled=settled)


def settle_from_ledger(project, root, pids=None, *, settled=None):
    """With no readable inspection, withdraw every pass the ledger still knows for this run."""
    held = set()
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("begin immediate")
        if pids is None:
            keys = [key for key, in db.execute("select id from mes.decisions where id glob ?", (root.name + "-*",))]
        else:
            keys = [f"{root.name}-{pid}" for pid in pids]
        for key in keys:
            row = db.execute("select body from mes.decisions where id=?", (key,)).fetchone()
            item = record_recovery.readable(row[0]) if row else None
            if item and item.get("verdict") == "재검" and record_recovery.UNMATCHED in item.get("reasons", []):
                held.add(key)  # a previous removal was refused after settling the ledger
            if item and item.get("verdict") in stored_values.PASS:
                item.update(verdict="재검", humanVerdict=None, reasons=["changed_evidence", record_recovery.UNMATCHED])
                _save(db, project, item)
                _already_told(db, key)
                if settled:
                    settled(db, key)
                held.add(key)
    return held


def _already_told(db, key):
    """Deletion may finish a comparison whose full fallback has already reached the receiver.
    A follow-up checks the acknowledged verdict again at transport, including any later reject."""
    db.execute("""update mes.outbox set follow=1 where id=(select queued from mes.notice_told where id=?)
                  and json_extract(body,'$.decisionId')=? and json_extract(body,'$.verdict')='재검'
                  and not exists(select 1 from mes.notice_pass_due where id=?)""", (key, key, key))


def _compare_photos(project, root, state, pids, timeout, *, removing=False, settled=None):
    from . import inspection

    deleted = inspection.deleted_run_ids(state)
    token = decision_records.check_before_save.set(None)
    try:
        with _reading(root.name), inspection.connection(root, timeout=timeout) as db:
            decision_records.begin_run_write(db, root)
            for pid in pids:
                if db.execute("select 1 from main.photos where id=? and result is not null", (pid,)).fetchone() is None:
                    continue
                unlinked = {}
                *rows, _, held = _scan(db, root.name, state, write=True, root=root, unlinked=unlinked, only=pid)
                record_recovery.note_unlinked(db, root.name, unlinked, only=pid)
                _hold_legacy(db, root.name, held)
                db.execute("insert or ignore into mes.carry_runs(run) values(?)", (root.name,))
                _index(db, root.name, pid, *rows)
                spec = json.loads(db.execute("select spec from main.run").fetchone()[0])
                result = json.loads(db.execute("select result from main.photos where id=?", (pid,)).fetchone()[0])
                decision_records.run_record(db, root, project["id"], inspection.photo_recipe(db, spec, pid), pid,
                                            field_state=state if result.get("fieldAssignment") else None)
                if removing:
                    _already_told(db, f"{root.name}-{pid}")
                    if settled:
                        settled(db, f"{root.name}-{pid}")
                _returns(project, db, root, only=pid)
                if _queue_unsupported(db, project, root.name, pid, (inspection.carry.read(db, pid) or {}).get("pixels"), None, deleted):
                    with _guard:
                        _dirty.add(_key(project))
    finally:
        decision_records.check_before_save.reset(token)


def ask_again(directory, what, *, read=False):
    """The comparison of a start is owed again: the next request makes it, or the follow-up loop when none comes.
    ``read``: ``what`` is an inspection, which it reads again although its mark did not move."""
    from . import evidence_check
    key = str(directory)
    with _guard:
        if what in ("ledger", "text"):
            _inspection_only.discard(key)
            evidence_check.cancel(directory)
        elif key in _built:
            _inspection_only.add(key)
        _built.discard(key)
        _behind.setdefault(key, set()).add((what, None))
        if read:
            _read_again.setdefault(key, set()).add(what)


def compare_again(root):
    """An upgrade step has held photos of this inspection. The caller waits for the comparison as a request does
    (``compare``). A comparison that reads the inspection itself, or a caller that holds the project lock, does not: the
    next request, or the loop, makes it."""
    directory = root.parent.parent
    ask_again(directory, root.name)
    try:
        project = decision_records._manifest(directory)
    except decision_records.CannotTell:
        return
    if not store.project_lock(project)._is_owned():
        compare(project)


def _compared(project):
    key = _key(project)
    if key in _built and record_recovery.no_text(store.v2_dir(project)):
        ask_again(key, "text")
    if key in _built and decision_records.exchanged(store.v2_dir(project)):
        decision_records.forget(store.v2_dir(project))
        ledger_exchanged(key)
    return key in _built and key not in _stale


def known(directory):
    """What only the memory of the service says of the comparison of this project (``at_rest.by_heart``)."""
    key = str(directory)
    return key in _built, key in _stale, key in _checking and checking(dict(project_dir=str(directory.parent))) is not None


def comparison_failed(project):
    with _guard:
        return _key(project) in _failed


def ready(project):
    """Has this process compared the project's records with its inspections, and does that still hold?"""
    return _compared(project) and checking(project) is None


def require_compared(project):
    """A request that stores a verdict asks once more when its writing connection is open. The ledger can have been
    exchanged since the request began: what it reads there may lack a reject that an inspection holds, and an answer of
    pass would read as a re-check after the next comparison. Nothing is stored then."""
    if not _compared(project):
        _refuse()


def _refuse():
    state = dict(done=0, total=0)
    raise ApiV2Error(503, CHECK_RUNNING, START_MESSAGE, details=state)


def _require_for_pass(db, item):
    """The same for a line record that says pass, asked where every writer of one comes by (``line_pixels``,
    ``store_line``, ``settle_line``). The comparison itself writes them as well: its own thread is not asked."""
    if item.get("verdict") != "합격" or getattr(_mine, "comparing", False) or approval_revision.previewing.get():
        return
    folder = Path(next(row[2] for row in db.execute("pragma database_list") if row[1] == "mes")).parent
    if decision_records.exchanged(folder) or not any(
            Path(key) == folder or Path(key).resolve() == folder.resolve() for key in _built - _stale):
        _refuse()


def compare(project, *, line=False):
    """A request needs a project this process has not compared yet, or has to compare again (the check of the service
    start was interrupted or failed, or an inspection disagreed with the index). One background thread does it, however
    many requests ask. The request waits for it here, for at most ``START_WAIT_SECONDS`` from its start: an
    ordinary comparison takes hundredths of a second. On the event loop nothing waits, since every other project and
    every line would wait with it (``access.enforce`` has waited on a worker thread before the route runs). After a
    failure the next try is ``RETRY_SECONDS`` later. Never raises; returns whether it waited."""
    key = _key(project)
    with _guard:
        running = _comparing.get(key)
        if running is None:
            if (key in _built and key not in _stale) or key in _checking or not store.v2_dir(project).is_dir():
                return False
            if key in _failed and time.monotonic() < _failed[key][0]:
                return False
            thread = threading.Thread(target=_compare, args=(dict(project), key), name="CarriedCompare", daemon=True)
            running = _comparing[key] = (thread, time.monotonic() + START_WAIT_SECONDS)
            _checking[key] = dict(done=0, total=0)
            try:
                thread.start()
            except RuntimeError as exc:
                _checking.pop(key, None)
                _comparing.pop(key, None)
                _failed[key] = (time.monotonic() + RETRY_SECONDS, exc)
                return False
    if store.project_lock(project)._is_owned():
        return False   # the comparison waits for this very lock
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        until = running[1] - (max(0., START_WAIT_SECONDS - LINE_WAIT_SECONDS) if line else 0)
        running[0].join(max(0, until - time.monotonic()))
        return True
    return False


def _compare(project, key):
    """A comparison that fails twice in a row, for another reason than a file somebody uses just now, is not made by asking
    again: the project counts as one that did not start (``unstarted.failed``), and the loop starts it as such."""
    from . import unstarted

    failed = None
    try:
        ensure(project, announce=True)
    except Exception as exc:
        logging.getLogger(__name__).exception("Carried decisions could not be checked")
        failed = (time.monotonic() + RETRY_SECONDS, exc)
    finally:
        with _guard:
            _checking.pop(key, None)
            _comparing.pop(key, None)
            _failed.pop(key, None)
            if failed:
                _failed[key] = failed
            again = _failures.pop(key, 0) + 1 if failed and not unstarted.passing(failed[1]) else 0
            if again:
                _failures[key] = again
        if again >= FAILURES:
            unstarted.failed(project["project_dir"], project, failed[1])


def require_ready(project, *, named=False, line=False):
    """No request of a project is answered from records that are still being compared with its inspections
    (the first start after an upgrade or a restore can take a while): it is told to come back, with how far
    the check is. While the comparison cannot be done, nothing is answered either. ``named``: a request outside the
    project's own paths (the home summary) also names it."""
    from . import drift_watch
    directory = store.v2_dir(project)
    if ready(project) or not directory.is_dir():
        if drift_watch.numbering(directory, line=line):
            raise record_in_use()
        return
    compare(project, line=line)
    with _guard:
        key = _key(project)
        progress = dict(_checking.get(key) or ())   # also when a route on the event loop could not wait
        _, exc = _failed.get(key, (None, None))
        if progress and key in _comparing:
            # A line can receive 503 before the page's longer wait expires.
            # From this response on, expose progress and make no caller wait again.
            _comparing[key] = (_comparing[key][0], 0.)
    if ready(project):
        return
    if record_wait.busy(exc) or drift_watch.numbering(directory, wait=False):
        raise record_in_use() from exc
    if isinstance(exc, sqlite3.OperationalError) and "disk is full" in str(exc).lower():
        from .lifecycle import DISK_MESSAGE
        raise ApiV2Error(507, "disk_nearly_full", DISK_MESSAGE) from exc
    if progress:
        if progress.get("recount"):
            message = (f"업그레이드 확인을 진행하는 중입니다. {progress['recount']} "
                       "확인이 끝날 때까지 이 프로젝트의 검사와 판정은 응답하지 않습니다. 잠시 뒤 다시 시도하십시오.")
        else:
            message = CHECK_MESSAGE.format(**progress) if progress["total"] else START_MESSAGE
        raise ApiV2Error(503, CHECK_RUNNING, message,
                         details=dict(progress, project=project["id"]) if named else progress)
    if isinstance(exc, ApiV2Error):
        raise exc
    raise ApiV2Error(503, CHECK_FAILED, CHECK_FAILED_MESSAGE) from exc


class _WaitingForRuns(sqlite3.OperationalError):
    """The other marks were committed. Retry only the inspections still owed."""

    def __init__(self, runs, cause):
        super().__init__(str(cause))
        self.runs = runs
        self.sqlite_errorcode = getattr(cause, "sqlite_errorcode", None)


def ensure(project, *, stop=None, announce=False):
    """The first time this process uses the project, and again whenever an inspection disagreed with the
    index: bring everything derived from the inspections in step with them (``rebuild``). Stale repeats
    found on the way are returned to review. ``stop`` is asked between two inspections; a reading that is
    stopped is done again. ``announce``: the check of the service start. While it reads inspections again
    the project says so (``checking``) and answers no other request (``require_ready``). A request never runs
    it on its own thread (``compare``); an inspection, which has a thread of its own, does."""
    key = _key(project)
    if _compared(project):
        return
    if not store.v2_dir(project).is_dir():
        return

    def check_stop():
        if stop is not None and stop():
            raise Stopped()

    def progress(done, total, recount=None):
        if done < total:
            check_stop()
        if announce:
            with _guard:
                _checking[key] = dict(done=done, total=total)
                if recount:
                    _checking[key]["recount"] = recount

    def recount_progress(done, total):
        progress(done, total, decision_records.field_evidence.recount_message())

    # One at a time, and no decision is written in the project while its inspections are being read. What is found can be a
    # person's reject that the ledger lacks: a line answer recorded while this waits for the lock is no pass (``line_stops``).
    with line_stops.writing(project), store.project_lock(project):
        if key in _built and key not in _stale:
            return
        with _guard:
            full = key in _stale
            verify = full or key not in _inspection_only
            _inspection_only.discard(key)
            _stale.discard(key)
            named = _read_again.pop(key, set())   # what a refused act names from here on is asked of the next comparison
        # A preview writes nothing of its own. The comparison is no part of what it previews: every request owes it.
        reading = approval_revision.previewing.set(False)
        _mine.comparing = True
        try:
            from . import drift_watch, inspection
            # A rule is counted once, after the last record: nothing between here and ``finish`` reads what it counted.
            with decision_records.field_evidence.together(progress=recount_progress) as recount:
                recount.check_stop = check_stop
                # Before anything reads the ledger: a row that cannot be read is kept apart, and a re-check stands there.
                if record_recovery.set_aside(store.v2_dir(project), decision_records.FILE, inspection.home(project), project.get("id")):
                    _unindexed.clear()   # the indexes over the ledger can be made now
                    record_recovery.forget_text(store.v2_dir(project))   # the same damage can come back, from a copy
                    with _guard:
                        _behind[key] = {met for met in _behind.get(key, ()) if met[0] != "row"}
                record_recovery.no_text(store.v2_dir(project))   # what was met until here was looked at
                drift_watch.number(store.v2_dir(project))   # before a request can need the numbers of the records
                # No pass is carried: what an earlier version carried becomes a re-check before anything is
                # counted again (``end_carried_passes``).
                state = _catalogue(project)
                deleted = inspection.deleted_run_ids(state) if state is not None else ()
                end_carried_passes(project, deleted)
                gaps = ()
                if (store.v2_dir(project) / decision_records.FILE).is_file():
                    with decision_records.connection(store.v2_dir(project)) as db:
                        decision_records.field_evidence.recovered(db)
                        gaps = index_gaps(db, deleted) | (_not_entered(db, state) - set(deleted))
                pending = None
                try:
                    rebuild(project, full=full, progress=progress, gaps=set(gaps) | named)
                except _WaitingForRuns as exc:
                    # The other inspections also left their field counts to this transaction.
                    pending = exc
                # A ledger that was lost has its records only now. Without their numbers the first decision would be refused.
                drift_watch.number(store.v2_dir(project))
            if (store.v2_dir(project) / decision_records.FILE).is_file():
                with decision_records.connection(store.v2_dir(project)) as db:
                    db.execute("begin immediate")
                    from . import evidence_check
                    check = decision_records.field_evidence.finish(db, verify=verify)
                if check:
                    evidence_check.start(store.v2_dir(project), check, stop)
                elif verify:
                    evidence_check.completed(store.v2_dir(project))
            if pending:
                full, named = False, pending.runs
                with _guard:
                    _failed[key] = (time.monotonic() + RETRY_SECONDS, pending)
                raise pending
        except BaseException:
            with _guard:   # what asked for the reading still stands
                if full:
                    _stale.add(key)
                if named:
                    _read_again.setdefault(key, set()).update(named)
            raise
        finally:
            _mine.comparing = False
            approval_revision.previewing.reset(reading)
            with _guard:
                _checking.pop(key, None)
        with _guard:
            if key not in _read_again:   # named meanwhile: the comparison is owed again
                _built.add(key)
                _failed.pop(key, None)
    flush(project, force=True, timeout=None)  # also a stop between a decision and its repeats' return
    # The same for a copy still waiting for its folder, or one whose folder could not be reached. In the mover's thread,
    # which nobody waits for longer than this: a copy whose publication was interrupted is compared with what is there
    # (``live_copies.unfinished``), and the whole list of copied files once with the records.
    live_copies.settle(project, retry=True, wait=live_copies.START_SECONDS, start=True)


def _lacks(ledger, name, db):
    """Is there no ledger record of a photo that people decided in this inspection (JR1: its row can be gone from the
    ledger, the index and the trends alike)? ``db``: the inspection file."""
    return ledger.execute("""select 1 from json_each(?) p where not exists(
        select 1 from mes.decisions d where d.id=?||'-'||p.value) limit 1""",
                          (json.dumps(sorted(record_recovery.decided(db))), name)).fetchone() is not None


def index_gaps(db, deleted=()):
    """R6-18, J9, J14. The inspections that have to be read again although nobody wrote to them, compared at each start:
    a person's decision that stands in the ledger is missing from the index of decisions (or stands there with another
    word), or its record holds no history of it (R7-5: the inspection may still say who gave it); the index or the trends
    name a photo whose ledger record is gone; the index and the ledger name different
    pictures of a photo (JR2); a ledger row that could not be read is
    not written again yet, or a reject cannot be linked to its picture yet (``record_recovery``). One pass over the
    ledger. A record that cannot be read says nothing here: ``record_recovery.set_aside`` named its inspection."""
    found = {run for (run,) in db.execute(f"""
        select distinct json_extract(d.body,'$.runId')
        from mes.decisions d where {INSPECTED}
          and json_extract(d.body,'$.decisionSourceRun') is null
          and json_extract(d.body,'$.verdict') != '재검'
          and (coalesce(json_type(d.body,'$.overrideHistory'),'null')='null' or json_extract(d.body,'$.overrideHistory')='[]'
               or not exists (select 1 from mes.photo_decisions p
                          where p.run=json_extract(d.body,'$.runId') and p.pid=json_extract(d.body,'$.rowId')
                            and p.decision=json_extract(d.body,'$.humanVerdict')))""") if run}
    found |= {run for run, in db.execute("""
        select distinct p.run from mes.photo_decisions p join mes.decisions d on d.id=p.run||'-'||p.pid
        where p.pid>0 and json_extract(case when json_valid(d.body) then d.body end,'$.pixels') is not p.pixels
          and json_extract(case when json_valid(d.body) then d.body end,'$.pixels') is not null""")}
    for table in ("photo_decisions", "photo_copies"):
        found |= {run for run, in db.execute(f"""select distinct run from mes.{table} p where p.pid>0
            and not exists (select 1 from mes.decisions d where d.id=p.run||'-'||p.pid)""")}
    for identifier, in db.execute("""select id from mes.trend_facts f
            where not exists (select 1 from mes.decisions d where d.id=f.id)"""):
        if key := record_recovery.photo_key(identifier):
            found.add(key[0])
    found |= {run for run, in db.execute("""select run from mes.damaged_decisions where run is not null and restored is null
                                            union select run from mes.unlinked_words where run is not null""")}
    return found - set(deleted)


def _scan(db, name, state=None, *, write=False, root=None, unlinked=None, only=None, also=()):
    """Read one stored inspection (``db`` is its file): what stands on each photo, derived from its whole
    history by the one derivation (``verdicts.photo`` through ``photo_history``), and the index entries
    that follow from it (``index_rows``): the decisions people made themselves, the ones in dispute and the
    repeats. ``write`` (the caller holds the write transaction): a photo whose stored state is not what its
    history gives is written from it. ``root`` (with ``write``): the inspection's folder, to read the identity of a
    picture again that the evidence lost; ``unlinked`` gets the photos whose reject cannot be linked. ``state``: the
    project's settings, which keep the second person's agreements (``agreed_left``). Returns
    ``(own, disputes, copies, written, held)``; ``held`` are the photos an earlier version's history leaves waiting for
    a person that did not before. ``only``: this photo alone. ``also``: photos to read although nobody decided them."""
    from . import inspection

    own, disputes, copies, written, held = [], [], [], 0, []
    columns = {row[1] for row in db.execute("pragma main.table_info(photos)")}
    if "id" not in columns:
        # Receipts older than numbered photos keep only names. A reject there still holds the name.
        for (photo,) in db.execute("select name from main.photos where decision='NG'"):
            own.append((name, -len(own) - 1, None, photo, "NG", 0, 0, 0, None))
        return own, disputes, copies, written, held
    spec = json.loads(db.execute("select spec from main.run").fetchone()[0])
    tables = {row[0] for row in db.execute("select name from main.sqlite_master where type='table'")}
    trial = bool(spec.get("trial"))
    histories = {row[0] for name in ("decisions", "region_decisions") if name in tables and only is None
                 for row in db.execute(f"select distinct pid from main.{name}")}
    evidence = "evidence" in tables
    found = [] if only is not None else [row[0] for row in db.execute(
        "select photos.id from main.photos "
        + ("left join main.evidence on evidence.pid=photos.id where photos.decision is not null "
           "or json_extract(details,'$.disagreedRevision') is not null or details is not null and "
           + inspection_evidence.NOT_WHOLE if evidence else "where decision is not null"))]
    for pid in sorted(set(found) | histories | set(also)) if only is None else (only,):
        row = photo_history.row_of(db, pid)
        details, whole = inspection_evidence.stored(db, pid) if evidence else (None, True)
        recipe = inspection.photo_recipe(db, spec, pid)
        history = photo_history.History(db, pid, row, details, recipe, tables=tables)
        out = history.derive()
        if write and (not whole or photo_history.differs(db, pid, out, details)):
            history.keep_frozen()
            if history.regions:   # the photo as it was before: from here on it says what its regions make of it
                history.carried_row()
                history.keep_base()
            if out.get("legacyHeld") and not (details or {}).get("legacyHeld"):
                held.append(pid)
            details = photo_history.write(db, pid, out, details)
            written += 1
        agreed = functools.partial(agreed_left, history, name, pid, state, trial)
        rows = index_rows(name, pid, row["name"], details, out, trial, agreed)
        if write and root is not None and any(rows) and not (details or {}).get("pixels"):
            details, lost = _identified(db, root, pid, details, rows)
            if lost:
                unlinked[pid] = (row["name"], "picture")
            elif (details or {}).get("pixels"):
                written += 1
                rows = index_rows(name, pid, row["name"], details, out, trial, agreed)
        own += rows[0]
        disputes += rows[1]
        copies += rows[2]
    return own, disputes, copies, written, held


def _unread_model_passes(db, name):
    """Photos that the ledger holds as the model's own pass and whose stored result cannot be read (R796). What people decided
    is read anyway (``_scan``). Asked only of an inspection that something else than this server has changed."""
    if not {"id", "result", "decision"} <= {row[1] for row in db.execute("pragma main.table_info(photos)")}:
        return set()
    words = ",".join("?" for _ in stored_values.PASS)
    return {pid for pid, result in db.execute(f"""select p.id,p.result from main.photos p join mes.decisions d on d.id=?||'-'||p.id
            where p.decision is null and json_valid(p.result)
            and case when json_valid(d.body) then json_extract(d.body,'$.verdict') end in ({words})""", (name, *stored_values.PASS))
            if stored_values.marks(stored_values.photo(json.loads(result)))}


RECORD_KEYS = ("verdict", "humanVerdict", "decisionSourceRun", "regionHistory")


def _records(project, db, root, state, again=()):
    """Write the stored decision record of every photo whose record does not say what the inspection says
    (a restore of a backup made while people worked, a write that was interrupted). Trends and totals
    follow each record. ``again``: photos whose record could not be read or is gone, written in any case. Returns how
    many were written."""
    from . import inspection

    if "id" not in {row[1] for row in db.execute("pragma main.table_info(photos)")}:
        return 0
    spec = json.loads(db.execute("select spec from main.run").fetchone()[0])
    evidence = db.execute("select 1 from main.sqlite_master where name='evidence'").fetchone()
    history = db.execute("select 1 from main.sqlite_master where name='decisions'").fetchone()
    answered = db.execute("select 1 from main.sqlite_master where name='region_decisions'").fetchone()
    # A repeat that is queued to be returned is written again when it is returned.
    waiting = {row[0] for row in db.execute("select pid from mes.carry_pending where run=?", (root.name,))}
    again = set(again) | doubted_values.unwritten(db, root.name)
    prefix = root.name + "-"
    stored = {row[0]: tuple(row)[1:] for row in db.execute(
        """select id,json_extract(body,'$.humanVerdict'),json_array_length(body,'$.overrideHistory'),
                  json_extract(body,'$.verdict'),json_extract(body,'$.decisionSourceRun'),
                  coalesce(json_array_length(body,'$.regionHistory'),0),json_extract(body,'$.pixels')
           from mes.decisions where id>=? and id<?""", (prefix, root.name + "."))}
    rows = db.execute(
        f"""select p.id,p.decision,
                   {"coalesce(json_extract(e.details,'$.needsReview'),0),json_extract(e.details,'$.sourceRun'),json_extract(e.details,'$.pixels')" if evidence else "0,null,null"},
                   {"(select count(*) from main.decisions d where d.pid=p.id)" if history else "0"},
                   {"(select count(*) from main.region_decisions r where r.pid=p.id)" if answered else "0"}
            from main.photos p {"left join main.evidence e on e.pid=p.id" if evidence else ""}
            where p.result is not null""").fetchall()
    written = 0
    token = decision_records.check_before_save.set(None)  # these records are nobody's own request
    try:
        for pid, decision, held, source, pixels, events, answers in rows:
            if pid in waiting:
                continue
            found = stored.get(f"{prefix}{pid}")
            if pid in again:
                if found is None:
                    _place(db, project, f"{prefix}{pid}", (root.name, pid))
            elif (found is not None and found[0] == decision and (found[1] or 0) == events and found[3] == source
                    and found[4] == answers and (None in (found[5], pixels) or found[5] == pixels)
                    and (not held or found[2] == "재검")):
                continue
            # Looks different. Say exactly what the inspection gives, and write it only when it differs.
            record = decision_records.derive(db, root, project["id"], inspection.photo_recipe(db, spec, pid), pid)
            old = db.execute("select body from mes.decisions where id=?", (record["decisionId"],)).fetchone()
            body = json.loads(old[0]) if old else None
            if (pid not in again and body is not None and all(body.get(key) == record.get(key) for key in RECORD_KEYS)
                    and (None in (body.get("pixels"), record.get("pixels")) or body["pixels"] == record["pixels"])
                    and len(body.get("overrideHistory") or []) == len(record["overrideHistory"])):
                continue
            if found is None:
                decision_records.rebuilt(record, db, pid, body, spec.get("createdAt"))
            decision_records.save(db, record, field_state=state if record.get("fieldAssignment") else None)
            written += 1
    finally:
        decision_records.check_before_save.reset(token)
    return written


def _place(db, project, identifier, key):
    """A record that is gone is written again from its inspection as a change of a re-check, at the time the trends
    still know: a new record would be counted as a photo that arrived now."""
    known = db.execute(f"select {','.join(record_recovery.FACT)} from mes.trend_facts where id=?", (identifier,)).fetchone()
    fact = dict(zip(record_recovery.FACT, known)) if known else None
    item = record_recovery.placeholder(db, identifier, None, fact, key, project["id"])
    if not (fact or {}).get("at"):
        item["verdictTimeUnknown"] = True
    db.execute("insert into mes.decisions values(?,?,?)", (identifier, item["time"], json.dumps(item, ensure_ascii=False)))


@contextmanager
def _reading(run):
    _mine.reading = run
    try:
        yield
    finally:
        _mine.reading = None


def _not_entered(db, state):
    """The inspections with a different opinion of a second person that an earlier version kept beside the photo's history
    and that no start has entered there yet (``enter_differences``), asked at every start: the settings that hold it may
    have been unreadable at the first one."""
    found = set()
    for run, pids in review_claims.earlier_differences(state).items():
        for pid in pids:
            row = db.execute("select body from mes.decisions where id=?", (f"{run}-{pid}",)).fetchone()
            record = record_recovery.readable(row[0]) if row else None
            try:
                # (A record of before 2026-12-14 does not say that its inspection only sorts: its file does, once it is open.)
                if record is not None and opinions.not_entered(dict(record, sorting=True), state):
                    found.add(run)
                    break
            except decision_records.ODD:
                decision_records.uninterpreted(record)   # its pass is held whatever it says
    return found


def enter_differences(db, run, state, pids):
    """R116. The published version kept a second person's different opinion on an inspected photo beside its history, and the
    decision went on as if nobody had answered. Here it gets the entry that every version since 8c7e74bda (2026-12-18)
    writes for it, with its author and its time: the photo is a re-check, with the two-person check on or off, a manager is
    asked to settle, and nobody else's good ends it. It is entered after everything that was said since: that is the
    latest it can have been said, and what its author said since counts in its place (``opinions.different``).
    R295. The versions that did enter it, as an undo that says nothing more, get the same entry (``opinions.to_enter``): what
    is disputed has a row in the index from then on, which holds the same picture."""
    if not pids or "id" not in {row[1] for row in db.execute("pragma main.table_info(photos)")}:
        return False
    spec = json.loads(db.execute("select spec from main.run").fetchone()[0])
    entered = False
    for pid in sorted(pids):
        if not photo_history.has_history(db, pid):
            continue
        from .inspection import checked_result, photo_recipe

        row, details = photo_history.row_of(db, pid), inspection_evidence.read(db, pid)
        history = photo_history.History(db, pid, row, details, photo_recipe(db, spec, pid))
        out = history.derive()
        rejected = not out["needsReview"] and (out["decision"] or checked_result(row, details or {}).get("verdict")) == "NG"
        for _, said in opinions.to_enter(history.events, run, pid, state, spec.get("trial"), rejected=rejected,
                                         sorting=spec.get("mode") == "sorting"):
            history.keep_frozen()
            previous = db.execute("select decision from main.photos where id=?", (pid,)).fetchone()[0]
            history.append(history.rows[-1][0] + 1, "decision", previous or said["verdict"], None, said["actor"], said["at"],
                           dict(kind=verdicts.DISAGREE, target=said["target"], verdict=said["verdict"], via=said["via"],
                                sorting=bool(said["sorting"]), seq=_next(db)))
            entered = True
    return entered


def _reread(project, root, state, differ=()):
    """One inspection, in one transaction over its file and the ledger: its part of the index and its
    decision records are written from it where they differ, and the ledger follows its mark from here.

    Returns None when something was written (the mark is then followed in that same transaction), and
    otherwise the mark that stood while the inspection was read: nothing differed, and the caller notes
    all such marks in one write. ``differ``: the photos with an earlier version's different opinion. Most inspections read again after a restore or an upgrade are already in
    step, and a commit for each of them is what such a start would cost."""
    def marking():
        return {row[0] for row in db.execute(
            "select name from main.sqlite_master where name='change_mark' or name like 'mark!_%' escape '!'")}

    with _reading(root.name), closing(sqlite3.connect(root / "run.sqlite", timeout=30,
                                                             factory=record_wait.Ledger)) as db, decision_records.run_connection(db):
        # Both files are reserved for the whole reading; either is written only when it has to change.
        db.row_factory = sqlite3.Row
        decision_records.attach(db, root.parent.parent)
        decision_records.reserve_run(db, root)
        before = marking()
        # Is this the very file the ledger last followed? Only then does it hold everything the ledger knew of it.
        followed = db.execute("select mark from mes.carry_runs where run=?", (root.name,)).fetchone()
        in_step = (bool(followed and followed[0]) and "change_mark" in before
                   and db.execute("select mark from main.change_mark").fetchone()[0] == followed[0])
        mark_schema(db)
        changed = marking() != before
        changed = bool(inspection_evidence.place_answers(db)) or changed
        for pid in () if in_step else _displaced(db, root):
            changed = displace(db, root, pid, state) or changed
        caught, again = record_recovery.catch_up(db, root, in_step=in_step, next_seq=_next)
        changed = enter_differences(db, root.name, state, differ) or changed
        unlinked = {}
        moved = _unread_model_passes(db, root.name) if followed and followed[0] and not in_step else ()
        own, disputes, copies, written, held = _scan(db, root.name, state, write=True, root=root, unlinked=unlinked, also=moved)
        changed = changed or caught or bool(written or again)
        if "id" in {row[1] for row in db.execute("pragma main.table_info(photos)")}:
            here = {row[0] for row in db.execute("select id from main.photos where result is not null or decision is not null")}
            kept = record_recovery.without_photo(db, root, here, lambda item: _save(db, project, item), state)
            own, disputes = own + kept[0], disputes + kept[1]
            unlinked.update(kept[2])
        record_recovery.note_unlinked(db, root.name, unlinked)
        _hold_legacy(db, root.name, held)
        for table, rows in (("photo_decisions", own), ("photo_disputes", disputes), ("photo_copies", copies)):
            stored = [tuple(row) for row in db.execute(f"select * from mes.{table} where run=?", (root.name,))]
            if len(stored) == len(rows) and set(stored) == set(rows):
                continue
            changed = True
            db.execute(f"delete from mes.{table} where run=?", (root.name,))
            if rows:
                db.executemany(f"insert or replace into mes.{table} values({','.join('?' * len(rows[0]))})", rows)
        changed = bool(_records(project, db, root, state, again)) or changed
        changed = _readable_again(db, root) or changed   # after the record is written: it says what the photo holds itself
        record_recovery.rewritten(db, root.name, again)
        # A watch may have copied a photo as a pass that is no pass now (a restore of a backup made while a
        # person rejected it, a stop before the copy left the pass folder): the copy leaves it.
        changed = bool(_returns(project, db, root)) or changed
        if changed:
            sync(db, root, force=True)
            return None
        row = db.execute("select mark from main.change_mark").fetchone() if marked(db) else None
        return row[0] if row else None  # a file that cannot carry a mark is read again at every start


def _returns(project, db, root, only=None):
    """Queue the move out of the pass folder of every copy a watch made of a photo that is no pass now and
    whose move is not on record yet (``live_copies.take_back``). Returns how many were queued. ``only``: this photo alone."""
    if not db.execute("select 1 from main.sqlite_master where name='snapshots'").fetchone():
        return 0
    live_copies.schema(db)
    queued, read = 0, live_copies._settings(project) is not None
    # A copy can be in the stored list before it was confirmed (``live_copies.plan``): the server stopped in between.
    for (pid, word) in db.execute("""select s.pid,(select case when json_valid(d.body) then json_extract(d.body,'$.verdict') end
                                      from mes.decisions d where d.id=?1||'-'||s.pid) from main.snapshots s
            where (s.copied=1 or exists(select 1 from mes.copy_files c where c.run=?1 and c.pid=s.pid and c.snapshot=''))
            and not exists(select 1 from mes.live_copy_returns r where r.run=?1 and r.pid=s.pid and r.publication='')
            and (?2 is null or s.pid=?2)""", (root.name, only)).fetchall():
        if word == live_copies.PASS and not read:
            continue   # the settings are being converted, or cannot be read: ``live_copies.list_receipts`` comes to it after
        queued += bool(live_copies.take_back(project, db, root, pid, "decision_changed", "server", upgrade=True, leaving=True))
    return queued


def legacy_schema(db):
    """Items an earlier version's history leaves waiting for a person (``verdicts.LEGACY_HELD``), counted
    once each for the operation status."""
    db.execute("""create table if not exists mes.legacy_held(
        id text primary key, kind text not null, at text not null)""")


def legacy_held(project):
    """How many photos and line records the upgrade sent to review because an earlier version's history
    does not say what was taken back, for the operation status."""
    directory = store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        return None
    with decision_records.connection(directory) as db:
        counts = dict(db.execute("select kind,count(*) from mes.legacy_held group by kind"))
        at = db.execute("select max(at) from mes.legacy_held").fetchone()[0]
    if not counts:
        return None
    return dict(photos=counts.get("photo", 0), lines=counts.get("line", 0), at=at)


def start_check(project, *, stop=None, wait=None):
    """At service start: ``ensure`` on a thread of its own. Returns None when it ended within ``wait``
    seconds (``START_WAIT_SECONDS``), which is every ordinary start, and otherwise the thread that is still
    reading. The service then starts without waiting for it, and the project answers ``require_ready``
    until the thread ends. What the comparison raised is raised here, and kept in ``failure`` of the thread: a project
    whose records cannot be compared did not start."""
    from . import evidence_check
    folder = store.v2_dir(project)
    previous = evidence_check.proof_thread(folder)
    if previous and previous.stop and previous.stop():
        # A second service in the same process must resume the interrupted proof.
        ask_again(folder, "ledger")
    left = threading.Event()
    key = _key(project)
    with _guard:
        _checking[key] = dict(done=0, total=0)

    def run():
        try:
            ensure(project, stop=stop, announce=True)
        except Stopped:
            pass
        except Exception as exc:
            thread.failure = exc
            if left.is_set():   # nobody may ask for it any more (a project without inspections)
                logging.getLogger(__name__).error("The comparison of the project %s at its start failed", project["id"], exc_info=exc)

        finally:
            with _guard:
                _checking.pop(key, None)

    thread = threading.Thread(target=run, name="CarriedStartCheck", daemon=True)
    thread.failure = None
    try:
        thread.start()
    except RuntimeError:
        with _guard:
            _checking.pop(key, None)
        raise
    thread.join(START_WAIT_SECONDS if wait is None else wait)
    if thread.is_alive():
        left.set()
        if thread.failure is None:
            return thread
    if thread.failure is not None:
        raise thread.failure
    return None


def rebuild(project, *, full=False, progress=None, gaps=()):
    """Bring everything derived from the inspections in step with them. The caller holds the project lock.

    Derived: the index of standing decisions, disputes and repeats, the queue of repeats to return, the
    stored decision record of every inspected photo and, through the records, the trends and totals. An
    inspection is read again when the ledger does not follow its mark, when a photo that people decided in it has no
    ledger record (``_lacks``), when it is one of ``gaps`` (``index_gaps``), or when somebody named it (``OWED``);
    ``full`` reads them all."""
    from . import inspection, unstarted

    directory = store.v2_dir(project)
    state = _catalogue(project) or {}
    deleted = inspection.deleted_run_ids(state)
    folder = inspection.home(project)
    roots = [root for root in (sorted(folder.iterdir()) if folder.is_dir() and not folder.is_symlink() else ())
             if not (root.name.startswith(".") or root.name in deleted or root.is_symlink()
                     or os.path.islink(root / "run.sqlite") or not store.run_file(root))]
    from . import ledger_mark
    empty = ledger_mark.nothing_judged(project, directory, roots)
    with _guard:
        _empty.discard(str(directory))
        if empty:
            _empty.add(str(directory))
            return   # nothing to compare and nothing to store: no ledger is made, and one with numbers only stays as it is
    with decision_records.connection(directory) as db:
        known = dict(db.execute("select run,mark from mes.carry_runs"))
        row = db.execute("select version from mes.carry_index where id=1").fetchone()
        current = bool(row) and row[0] == VERSION
        owed = {root.name: since for root in roots if (since := _owed(root)) is not None}
        todo = [root for root in roots if full or not current or root.name in gaps or root.name in owed or known.get(root.name) is None
                or known[root.name] != _mark(root, lambda run: _lacks(db, root.name, run))]
        words = _words_that_differ(db, deleted, state)
        differ = review_claims.earlier_differences(state)
    gone = (set(known) | set(gaps)) - {root.name for root in roots}
    if todo or gone or words or not current:
        # An inspection the index knew that is no longer here, and that nobody deleted (its deletion would be on
        # record), is not gone: it cannot be read (a partial restore, a lost disk). What the index said of it
        # stays, and what repeated its photos waits for a person, as for any receipt that cannot be read.
        unchanged, unreadable = {}, {run for run in gone if run not in deleted}
        if progress and not todo:
            # From here the project says it is being checked, also when only its line records are compared
            # again (a project without inspections answers nothing from them meanwhile either). With
            # inspections to read, the first of them says so.
            progress(0, 0)
        waiting = {}
        for done, root in enumerate(todo):
            if progress:
                progress(done, len(todo))
            try:
                mark = _reread(project, root, state, *([differ[root.name]] if root.name in differ else ()))
                if mark is not None:
                    unchanged[root.name] = mark
            except Exception as exc:
                if unstarted.passing(exc):
                    waiting[root.name] = exc
                    continue
                # One unreadable receipt must not stop the others. It is tried again at the next start; until
                # then what the index said of it stays (``_recheck``). What repeated its photos cannot be shown
                # to stand: it waits for a person.
                logging.getLogger(__name__).exception("Inspection receipt could not be indexed")
                gone.add(root.name)
                unreadable.add(root.name)
        if progress and todo:
            progress(len(todo), len(todo))  # all read; the repeats are compared next
        _recheck(project, deleted, gone, unchanged, unreadable, words, waiting)
        for root in todo:
            if root.name not in unreadable and root.name not in waiting:
                _paid(root, owed.get(root.name))
        if waiting:
            cause = next(iter(waiting.values()))
            raise _WaitingForRuns(set(waiting), cause) from cause
    _restate(project, deleted)
    adopt_lines(project, deleted)
    list_single_line_passes(project, state)


def _recheck(project, deleted, gone, unchanged=(), unreadable=(), words=(), waiting=()):
    """After inspections were read again: every repeat and every line answer is compared with what the
    people who decided the photo say now. ``unchanged`` are the inspections found in step, with the mark
    each had while it was read; the ledger follows those marks from here. A write that reached one of them
    since has given it another mark, and it is read again at the next start. ``words``: what ``_words_that_differ``
    found, which was read while the index still knew the inspection."""
    directory = store.v2_dir(project)
    stale = False
    state = _catalogue(project)
    with decision_records.connection(directory) as db:
        db.execute("begin immediate")
        for run, rows in dict(words).items():
            _write_words(db, run, rows)
        for run in gone:
            if run in unreadable:
                # An inspection that could not be read is not gone: what the index said of it stays (its
                # rejects and disputes keep weighing on the same picture), and it is read again at the next
                # start (no mark).
                db.execute("delete from mes.carry_runs where run=?", (run,))
                continue
            for table in ("photo_decisions", "photo_disputes", "photo_copies", "carry_runs"):
                db.execute(f"delete from mes.{table} where run=?", (run,))
        # Keep the index, but no mark that could excuse the next start from checking this run.
        db.executemany("delete from mes.carry_runs where run=?", ((run,) for run in waiting))
        db.execute("delete from mes.unread_runs")
        for run in sorted(set(unreadable) - set(deleted)):
            # What the ledger knows of its rejects weighs on, also where the index lost them; its passes are held.
            db.execute("insert into mes.unread_runs values(?,?)", (run, record_recovery.now()))
            own, disputes, unlinked = record_recovery.without_photo(db, store.v2_dir(project) / "inspections" / run, (), None, state)
            db.executemany("insert or replace into mes.photo_decisions values(?,?,?,?,?,?,?,?,?)", own)
            db.executemany("insert or ignore into mes.photo_disputes values(?,?)", disputes)
            record_recovery.note_unlinked(db, run, unlinked)
        for run, in db.execute("select distinct run from mes.unlinked_words where run is not null").fetchall():
            if run in deleted:
                record_recovery.note_unlinked(db, run, {})
        db.executemany("""insert into mes.carry_runs(run,mark) values(?,?)
                          on conflict(run) do update set mark=excluded.mark""", list(dict(unchanged).items()))
        before = db.execute("select next,returned,at from mes.carry_index where id=1").fetchone()
        top = db.execute("select coalesce(max(seq),0) from mes.photo_decisions").fetchone()[0]
        db.execute("insert or replace into mes.carry_index values(1,?,?,?,?)",
                   (VERSION, max(before[0] if before else 0, top) + 1,
                    before[1] if before else 0, before[2] if before else None))
        # A repeat that was already queued by a person's decision keeps that origin; one found only now
        # was stored on a basis that no longer stands (an earlier version, a restore) and is counted.
        waiting = db.execute("select run,pid,actor,found,reason from mes.carry_pending").fetchall()
        queued = {(run, pid): (actor, was) for run, pid, actor, was, _ in waiting}
        db.execute("delete from mes.carry_pending")
        for copy in db.execute("select * from mes.photo_copies").fetchall():
            reason = SOURCE_CHANGED if copy[2] in unreadable else supported(db, copy, deleted, state=state)
            if reason:
                actor, was = queued.get((copy[0], copy[1]), ("server", 1))
                _queue(db, project, copy, reason, actor, was, deleted)
                stale = True
        for run, pid, actor, was, reason in waiting:
            # A person's own pass that was sent back goes back, whatever became of the word that did it (``return_to_review``).
            if reason == CONFLICT and run not in deleted and db.execute(
                    f"{DIRECT_PASS} and run=? and pid=?", (run, pid)).fetchone():
                _queue(db, project, (run, pid), reason, actor, was, deleted)
                stale = True
        stale = _queue_passes(db, project, db.execute(f"""{DIRECT_PASS} and pixels in (
            select pixels from mes.line_words where {AGAINST_PASSES} union
            select o.pixels from mes.photo_decisions o where o.pixels is not null and (o.decision='NG' or exists(
                select 1 from mes.photo_disputes x where x.run=o.run and x.pid=o.pid)))""").fetchall(),
                              "server", deleted) or stale
        # A line answer is not derived data, but what it repeated is checked against what was just read.
        # An earlier version's answer to a request that named a part never stands on a person's decision (C9).
        for *answer, part in db.execute("""select c.id,c.source_run,c.source_pid,c.pixels,c.decision,
                                                  json_extract(d.body,'$.partId')
                                           from mes.line_copies c left join mes.decisions d on d.id=c.id
                                           where c.state in (?,?)""", (CARRIED, DECIDED)).fetchall():
            reason = (OTHER_PART if part else SOURCE_CHANGED if answer[1] in unreadable
                      else supported(db, (None, None, *answer[1:], 0, 0), deleted, line=answer[0], state=state))
            if reason:
                withdraw_line(db, project, answer[0], reason)
        _relines(project, db, deleted)
    if stale:
        with _guard:
            _dirty.add(str(directory))


def _relines(project, db, deleted):
    """Every line record a person acted on, or whose answer was taken back, derived again from its history
    (``settle_line``): what is stored is what the derivation gives. A record that an earlier version's
    history leaves waiting for a person is counted once (``legacy_held``). A damaged record has nothing to derive (it is
    counted among the uncertain ones and is no pass); it does not keep the others from being compared."""
    rows = db.execute("""select id,body from mes.decisions where case when json_valid(body) then
                         json_extract(body,'$.source')='api'
                         and (json_array_length(body,'$.overrideHistory')>0
                              or json_type(body,'$.sourceDecisionChanged')='object') end""").fetchall()
    _reline(project, db, rows, deleted)


def _restate(project, deleted):
    """At every start, derived again: the line records that no write of this version leaves (``LINE_RESTATE``,
    ``LINE_RECOVERED``) or whose history does not support their pass, and those first answered with a reject that people acted on, with their word on the picture
    (``line_words``)."""
    directory = store.v2_dir(project)
    with decision_records.connection(directory) as db:
        queries = [f"select id,body from mes.decisions where {which}" for which in (
            LINE_RESTATE, LINE_REJECTED, LINE_RECOVERED, f"{LINE_GOOD} and {history_entries.UNSUPPORTED_GOOD}")]
        if all(db.execute(query + " limit 1").fetchone() is None for query in queries):
            return
        db.execute("begin immediate")
        rows = {row[0]: row for query in queries for row in db.execute(query)}
        _reline(project, db, list(rows.values()), deleted)


def _told(db, only=None):
    """``{line record: (verdict, reasons)}`` as the line was first told, kept for each request key. Without ``only``
    (one record) the first answers of reject."""
    if not db.execute("select 1 from mes.sqlite_master where name='line_requests'").fetchone():
        return {}
    where, args = (("json_extract(decision,'$.verdict')=?", ("불합격",)) if only is None
                   else ("json_extract(decision,'$.decisionId')=?", (only,)))
    return {row[0]: (row[1], stored_values.reason_codes(json.loads(row[2])["reasons"])) for row in db.execute(
        f"""select json_extract(decision,'$.decisionId'),json_extract(decision,'$.verdict'),
                   json_object('reasons',json_extract(decision,'$.reasons')) from mes.line_requests
            where decision is not null and json_valid(decision) and {where}""", args)}


def _first_answer_kept(db, item, rejected):
    """A record people acted on: is its first answer the one the line was told? The answer kept for the request key
    is the original. A record without a first answer of its own, whose request is not kept either, is of unknown
    origin (``modelVerdict`` cannot tell a reject from one drawn for a re-check): it is no pass and no favourable
    evidence, and it is counted with the records to check (``legacy_held``)."""
    identifier = item["decisionId"]
    told = rejected.get(identifier)
    if told is None and "initialVerdict" not in item:
        told = _told(db, identifier).get(identifier)
    if told is not None and ("initialVerdict" not in item or told[0] == "불합격"):
        if "initialVerdict" not in item and item.get("carriedDecision"):
            item["initialCarriedDecision"] = item["carriedDecision"]
        item.update(initialVerdict=told[0], initialReasons=told[1])
        item.pop("firstAnswerUnknown", None)
    elif "initialVerdict" not in item:
        item.update(initialVerdict="재검", initialReasons=[verdicts.FIRST_ANSWER_UNKNOWN], firstAnswerUnknown=True)
        if isinstance(item.get("fieldAssignment"), dict):
            item["fieldAssignment"]["excluded"] = True


def _reline(project, db, rows, deleted):
    rejected = _told(db) if rows else {}
    at = datetime.now(timezone.utc).isoformat()
    for identifier, body in rows:
        item = json.loads(body)
        before = json.dumps(item, sort_keys=True)
        if not isinstance(item.get("overrideHistory") or [], list):
            item["overrideHistory"] = verdicts.line_history(item)   # one entry nobody can read, so that a person can add theirs
        if item.get("overrideHistory"):
            _first_answer_kept(db, item, rejected)
        moved = json.dumps(item, sort_keys=True) != before
        out = settle_line(db, project, item, deleted=deleted, alert=False)
        if moved:
            _save(db, project, item)
        if item.get("firstAnswerUnknown") or out["legacy"] and item.get("reasons") == [verdicts.LEGACY_HELD]:
            db.execute("insert or ignore into mes.legacy_held(id,kind,at) values(?,?,?)", (identifier, "line", at))


def unlinked_rejects(project):
    """For the operation status: the rejects that cannot be linked to their picture. While there is one no pass is
    handed out (``pass_stops``), so each is named with where it is."""
    from . import inspection

    directory = store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        return None
    deleted = _deleted(project)
    with decision_records.connection(directory) as db:
        rows = [row for row in db.execute("select id,run,pid,name,why,at from mes.unlinked_words order by at desc,id")
                if row[1] not in deleted]
        # A line record a person can answer; one that is still unreadable needs a backup.
        decidable = {row[0] for row in db.execute("""select id from mes.decisions where json_valid(body) and json_type(body)='object'
                                                     and id in (select id from mes.unlinked_words where run is null)""")}
    if not rows:
        return None
    return dict(count=len(rows), items=[
        dict(decisionId=identifier, run=run, photoId=pid, name=name, why=why, at=at,
             openable=store.run_file(inspection.home(project) / run) if run else identifier in decidable)
        for identifier, run, pid, name, why, at in rows[:SHOWN]])


def returned(project):
    """How many stored repeats the upgrade returned to review, and the latest of these photos, for the operation status.
    A photo stays in the list whatever was decided on it since: that it left would tell a second person of the first."""
    directory = store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        return None

    # carry_index.returned counts events, including repeated returns of one photo.
    # Count the same distinct, surviving (run, pid) rows as the list, before its limit.
    visible = "where c.run not in (select value from json_each(?))"

    def read(db):
        if not db.execute("select 1 from mes.carry_returned limit 1").fetchone():
            return None
        deleted = json.dumps(sorted(_deleted(project)))
        count, at = db.execute(f"select count(*),max(c.at) from mes.carry_returned as c {visible}", (deleted,)).fetchone()
        if not count:
            return None
        photos = db.execute(f"""select c.run,c.pid,c.at,case when json_valid(d.body) then json_extract(d.body,'$.name') end
                               from mes.carry_returned c left join mes.decisions d on d.id=c.run||'-'||c.pid
                               {visible} order by c.at desc,c.run,c.pid limit ?""",
                            (deleted, SHOWN)).fetchall()
        return dict(count=count, at=at, items=[
            dict(run=run, photoId=pid, name=name if isinstance(name, str) else None, at=at) for run, pid, at, name in photos])

    return decision_records.consistent_read(directory, read)


def waiting(project):
    """For the operation status: repeats not yet returned, and the line passes that were taken back and still wait for a
    person. One that nobody decided since is listed whatever its record says, also when the review queue cannot offer it,
    unless the record is a reject. One that somebody decided stays, with the same entry, while the review queue still asks
    (``review_queue.LINE_WAITS``: a second person, or two people disagree): a list that lost it would tell the second person
    that somebody passed it. It leaves with the last decision that is asked for, also where the record stays a re-check for a
    reason no decision removes (its photo is not proven)."""
    from .review_queue import LINE_WAITS

    waits = f"""from mes.line_copies c left join mes.decisions d on d.id=c.id
                where c.state=? and case when json_valid(d.body) then json_extract(d.body,'$.verdict') end is not '불합격'
                or (c.state=? or (c.state='{DECIDED}' and c.reason is not null))
                   and case when json_valid(d.body) then {LINE_WAITS} end"""
    directory = store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        return None, None

    def read(db):
        pending = db.execute("select count(*) from mes.carry_pending").fetchone()[0]
        count = db.execute(f"select count(*) {waits}", (WITHDRAWN, SETTLED)).fetchone()[0]
        rows = db.execute(f"""select c.id,c.reason,c.at,json_extract(d.body,'$.name'),json_extract(d.body,'$.partId'),
                                     json_extract(d.body,'$.fieldImageAvailable'),json_extract(d.body,'$.photoHash')
                              {waits} order by c.at desc, c.id limit ?""", (WITHDRAWN, SETTLED, SHOWN)).fetchall() if count else []
        photos = which_kept(db, [row[-1] for row in rows])  # the mark on the record does not say that it is there now
        lines = dict(count=count, items=[
            dict(decisionId=identifier, reason=reason, at=at, name=name, reviewable=bool(marked) and digest in photos,
                 **({"partId": part} if part else {}))
            for identifier, reason, at, name, part, marked, digest in rows]) if count else None
        return pending or None, lines

    return decision_records.consistent_read(directory, read)


SETTLED_NS = 10 ** 9   # a file that was changed so shortly ago can change again without looking different
_looked = {}   # {project store: {inspection: how its files lay there when its mark was the one the ledger follows}}
_unread_settings = {}   # {project store: the inspections whose settings could not be read at the last look}


def _settings_unread(db):
    """``(are the settings that an inspection judged with damaged (``stored_values.recipe``), does a person's pass stand
    there)``. The settings have no mark of their own. None for the first: they are no JSON at all, and no comparison could read
    the inspection either."""
    from . import inspection

    try:
        spec = stored_values.recipe(json.loads(db.execute("select spec from run").fetchone()[0]))
        damaged = any(True for _ in inspection._bad_intervals(db, spec))
    except (ValueError, TypeError):
        return None, False
    return damaged, damaged and db.execute("select 1 from photos where decision='OK' limit 1").fetchone() is not None


def _changed(lies):
    """When a file of an inspection changed last: ``lies`` is what ``unstarted._stamp`` says, the store with its log, and the
    journal. Each is a mark of ``at_rest`` or None. A file that could not be asked (``object()``) counts as changed now."""
    (file, log), journal = lies[0] or (None, None), lies[1]
    return max((part[3] if isinstance(part, tuple) else time.time_ns() for part in (file, log, journal) if part), default=0)


def _look_at(project, run, noted, ledger, unread):
    """One inspection of the look below. False: asked again in the next round."""
    directory, found = store.v2_dir(project), []
    mark = _mark(directory / "inspections" / run, lambda db: found.extend(_settings_unread(db)), timeout=0)
    if mark is None:
        return False   # in use, or damaged, which ``unstarted`` comes to
    if (noted is None or noted[0] != mark) and follows(project, run, ledger, waits=(.02, .1)) == record_recovery.UNAVAILABLE:
        return False
    damaged, stands = found
    if damaged is not None and damaged != (run in unread):
        unread.symmetric_difference_update({run})
        if stands or not damaged:
            ask_again(directory, run, read=True)
    return True


def look_at_inspections(project):
    """In each round of the follow-up loop: was an inspection changed by something else than this server? No reader has to
    meet it, and none waits for this. Only the state of the files is asked; one that is another than at the last look is
    opened, for its mark (``follows``) and its settings. The loop compares the project for a mark that the ledger does not
    follow, and for settings that cannot be read any more or can be read again. So an outside change is known at the latest
    ``RETRY_SECONDS`` and one round after it was made. The first look of a process reads every mark once. What moves no mark (bytes that were damaged in place) is found by its first reader
    (``unreadable_action``). A fault at one inspection is told in the log and keeps no other from its look. Returns the
    inspections that were opened."""
    from . import inspection, unstarted

    key, directory, home = _key(project), store.v2_dir(project), inspection.home(project)
    if not ready(project) or not (directory / decision_records.FILE).is_file() or not home.is_dir() or home.is_symlink():
        return []
    before, lie = _looked.get(key, {}), {}
    for root in home.glob("[!.]*"):
        if not root.is_symlink() and not os.path.islink(root / "run.sqlite") and store.run_file(root):
            lie[root.name] = unstarted._stamp(root / "run.sqlite")
    asked = [run for run, stamp in lie.items() if before.get(run) != stamp]
    known = _looked[key] = {run: stamp for run, stamp in lie.items() if before.get(run) == stamp}
    if not asked:
        return []
    try:
        deleted = inspection.deleted_run_ids(store.metadata(project)[0])
    except (ApiV2Error, sqlite3.Error, OSError, ValueError, TypeError):
        return []   # ``unstarted`` comes to the settings: the rest of the round goes on, and the next one asks again
    unread = _unread_settings.setdefault(key, set())
    with decision_records.connection(directory) as ledger:
        for run in asked:
            # A ledger that cannot be read ends the look: it is asked outside of what is held for one inspection.
            noted = run in deleted or ledger.execute("select mark from mes.carry_runs where run=?", (run,)).fetchone()
            with unstarted.logged(directory, f"The inspection {run} could not be looked at"):   # the next one is looked at all the same
                if noted is not True and not _look_at(project, run, noted, ledger, unread):
                    continue
                # Two changes within one tick of the file system leave the same state: a file so new is looked at again.
                if time.time_ns() - _changed(lie[run]) > SETTLED_NS:
                    known[run] = lie[run]
    return asked


def follow_up(app):
    """What a decision leaves to be done afterwards, away from the alert delivery loop: repeats an
    inspection was too busy to take back, and pass copies whose folder could not be reached. What the check of the photo
    orientations could not read is asked again from here as well."""
    from . import evaluation_orientation, unstarted

    stop = app.state.inspection_shutdown

    def loop():
        while not stop.wait(RETRY_SECONDS):
            for folder in Path(app.state.project_dir).glob("*/v2"):
                if stop.is_set():
                    return
                if folder.is_symlink() or folder.parent.is_symlink():
                    continue
                with unstarted.logged(folder, "Decision follow-up failed"):
                    if decision_records.opening(folder):
                        continue
                    unstarted.look_at_ledger(folder)
                    if (held := unstarted.held(folder.parent)) and not unstarted.start_again(app, folder.parent):
                        # Its pass files leave the pass folder all the same.
                        (live_copies.out_by_receipts if unstarted.ledger_lost(held) else live_copies.retry_waiting)(held)
                        continue
                    project = unstarted.project_of(folder.parent)
                    settings_back(project)
                    unstarted.inspections_again(app, project)
                    look_at_inspections(project)
                    if not ready(project) and (_behind.get(_key(project)) or _key(project) in _failed):
                        compare(project)   # no request may come that asks for it
                    if _key(project) in _dirty:
                        _flush(project, timeout=RETRY_SECONDS)
                    evaluation_orientation.ask_again(project)
                    with _work:
                        put_off = _put_off.pop(_key(project), {})
                    for run, pids in put_off.items():
                        _name(_key(project), run, pids)
                    live_copies.retry_waiting(project)

    live_copies.short_round(app, stop, RETRY_SECONDS)
    thread = threading.Thread(target=loop, name="DecisionFollowUp", daemon=True)
    thread.start()
    decision_records.background(app, thread)
    return thread
