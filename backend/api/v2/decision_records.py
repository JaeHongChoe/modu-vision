"""Project decision ledger and transactional webhook outbox."""
from contextlib import ExitStack, closing, contextmanager, nullcontext
from functools import lru_cache
from contextvars import ContextVar
import csv
from dataclasses import dataclass
from datetime import date, datetime, time as midnight, timedelta, timezone
from functools import lru_cache
import hashlib
import hmac
import io
import json
import logging
import os
import re
from pathlib import Path
import secrets
import sqlite3
import sys
import threading
import time
from typing import Callable, Literal

from fastapi import APIRouter, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field, HttpUrl, field_validator
from urllib3.exceptions import HTTPError, TimeoutError as TransportTimeout

from backend.assistant.catalogue import policy
from backend import line_records, release_gate, webhook_transport
from . import at_rest, record_wait, seen_values
from . import (
    alert_retries, field_evidence, field_reviews, history_entries, leaving, ledger_mark, notice_body, opinions, read_form,
    record_recovery, release_answers, review_claims, review_pace as pace, routes, store, stored_values, verdicts,
)
from .errors import ApiV2Error, storage_full
from .history_entries import RESTORING, checked_entry
from .operation_time import midnight_utc, server_zone, zone_name
from .decision_reasons import SOURCE_WAITING, DecisionReason, neutral_record, reason_details
from .display_names import TRIAL_NOTICE, display_zone, model_number, model_reference, saved_model_name

router = APIRouter(prefix="/projects/{project_id}")
FILE = "line-decisions.sqlite"
OPERATIONAL_ALERTS = {"input_stopped", "frozen_camera", "backup_failed", "backup_overdue", "low_disk_space",
                      "designation_removed", "model_files_changed", "backups_unreadable"}
FROZEN_CAMERA = "같은 사진이 3장 연속 들어왔습니다. 카메라가 멈췄을 수 있습니다. 장비와 해당 부품을 확인하십시오."
# Quality notices have their own payload format. Keep their measurements and signatures on retry.
RETRYABLE_ALERTS = alert_retries.ALERT_KINDS
ALERT_ATTEMPT_LIMIT = 10
ALERT_ROUND_INTERVAL = 3600
# The latest an outbox row is ever scheduled ahead (the longest back-off plus a send in flight). A row due
# later than this, or a round started in the future, comes from a clock that went back: it is due now.
DUE_HORIZON = 3600 + 120
ALERT_RETRY_WINDOW = 7 * 86400


# The decision a queued notice is about (NULL: a test or an operational alert, which carry a ``type``).
NOTICE_DECISION = ("case when json_valid(body) and json_extract(body,'$.type') is null "
                   "then json_extract(body,'$.decisionId') end")
# The field of a decision notice that orders the notices of one decision (``queue_notice``).
NOTICE_REVISION = "noticeRevision"
# How long a decision notice waits for its next look when the record cannot be read as settled right now.
NOTICE_HOLD_SECONDS = 5
# One ordinary re-read interval for a named photo. The original deadline survives a stop and a retry.
ACTION_WAIT_SECONDS = 5
# How long one project's notices are sent before the next project has its turn.
ROUND_SECONDS = 1


# The ledgers whose tables this process has made sure of: which file it was, and SQLite's own count of the changes of its
# tables. Another file in its place, or a table that another process added or took away, is seen by them.
_sure = {}
_pending_mark = {}  # keep detecting exchanges while the receipt cannot be saved


def _remember(db, directory, seen):
    with ledger_mark.lock(directory):
        path = str(directory / FILE)
        if ledger_mark.address(directory, bool(db.execute("select 1 from mes.hook").fetchone())):
            _sure[path] = seen
            _pending_mark.pop(path, None)
        else:
            _pending_mark[path] = seen
            _sure.pop(path, None)


def attach(db, directory):
    if any(row[1] == "mes" for row in db.execute("pragma database_list")):
        return
    if read_form.active():
        attach_preview(db, directory)
        return
    path = directory / FILE
    record_recovery.as_text(db, directory)
    created = False
    if not os.path.lexists(path):
        with ledger_mark.lock(directory):
            if not os.path.lexists(path):
                created = ledger_mark.create(path, _schema)
    record_wait.first(db, "attach database ? as mes", (str(path),))
    seen = _shape(db, path)
    known = _sure.get(str(path)) or _pending_mark.get(str(path))
    if (created and seen[3]) or known == seen:
        if created or (not db.in_transaction and not ledger_mark.current(directory)):
            _remember(db, directory, seen)
        return
    if known and not (known[:2] == seen[:2] and seen[2] > known[2] and known[3] < seen[3]):
        # Another file is there now, or the content of another one was written into it (a restore does that): it does not
        # know what the inspections hold. Only a table or an index that was added to all the known ones is no exchange.
        from . import carried
        carried.ledger_exchanged(directory)
    # New ledgers are published complete by ledger_mark.create. Here we can only upgrade an existing one.
    ledger_mark.require_tables(directory, db.execute("select 1 from mes.sqlite_master where type='table' limit 1").fetchone())
    numbers = ledger_mark.numbers_only(db)
    if numbers:
        with ledger_mark.lock(directory):
            if ledger_mark.numbers_only(db):
                ledger_mark.first(directory)
    whole = numbers and not db.in_transaction   # completed as a new one is made (``ledger_mark.create``): one write to the disk
    if whole:
        db.execute("begin immediate")
    _schema(db)
    if numbers:
        from . import carried
        carried.born(db, directory)
    if whole:
        db.commit()
    if not db.in_transaction:   # what is not committed yet can still be taken back
        _remember(db, directory, _shape(db, path))


def _pass_receipts(db):
    """Remember a queued pass until a correction is accepted. Its outbox row can be superseded,
    or removed when the receiver is disabled. No address or notice body is kept here."""
    if db.execute("select 1 from mes.sqlite_master where name='notice_pass_due'").fetchone():
        return
    db.execute("savepoint pass_receipts")
    try:
        db.execute("create table if not exists mes.notice_pass_due(id text primary key) without rowid")
        db.execute("""insert or ignore into mes.notice_pass_due select id from mes.notice_told
                      where verdict in ('합격','OK') or sure=0""")
        db.execute(f"""insert or ignore into mes.notice_pass_due select {NOTICE_DECISION} from mes.outbox
                       where case when json_valid(body) then json_extract(body,'$.verdict') end in ('합격','OK')""")
        db.execute("""create trigger if not exists mes.queued_pass after insert on outbox
                      when case when json_valid(new.body) then json_extract(new.body,'$.verdict') end in ('합격','OK')
                      begin insert or ignore into notice_pass_due values(json_extract(new.body,'$.decisionId')); end""")
    except BaseException:
        db.execute("rollback to pass_receipts")
        raise
    finally:
        db.execute("release pass_receipts")


# The receiver saw a pass or might still hold it after an unconfirmed correction.
_MAY_HOLD_PASS = "(t.verdict in ('합격','OK') or t.sure is not 1)"


def _correction_receipts(db):
    """Build the small status-page subset once, after _pass_receipts. Creation and fill
    must commit together. A queued notice alone never reached a receiver. Missing or
    unreadable current evidence cannot establish that a previously offered pass still stands.
    """
    exists = "select 1 from mes.sqlite_master where name='notice_corrections'"
    if db.execute(exists).fetchone():
        return
    path = next((path for _, name, path in db.execute("pragma database_list") if name == "mes"), "")
    state = None
    if path and (Path(path).parent / "catalog.sqlite").is_file() and db.execute(
            "select 1 from mes.notice_told limit 1").fetchone():
        state = _settings(Path(path).parent)
    db.execute("savepoint correction_receipts")
    try:
        # Reserve the writer BEFORE taking the snapshot. A shared-to-reserved
        # upgrade can deadlock and SQLite refuses it without a busy wait.
        db.execute("update mes.notice_told set sure=sure where 0")
        if db.execute(exists).fetchone():
            return
        db.execute("create table mes.notice_corrections(id text primary key) without rowid")
        correction_warnings(db, rebuild=True, state=state)
    except BaseException:
        db.execute("rollback to correction_receipts")
        raise
    finally:
        db.execute("release correction_receipts")


def _shape(db, path):
    count = record_wait.first(db, "pragma mes.schema_version").fetchone()[0]   # the first reading makes a missing file
    file = path.stat()
    known = _sure.get(str(path)) or _pending_mark.get(str(path))
    if known and known[:3] == (file.st_dev, file.st_ino, count):
        return known
    return file.st_dev, file.st_ino, count, frozenset(row[0] for row in db.execute("select name from mes.sqlite_master"))


def exchanged(directory):
    """Is the file this process made sure of gone, or another file in its place? Asked without opening it."""
    path = directory / FILE
    known = _sure.get(str(path)) or _pending_mark.get(str(path))
    if known is None:
        return False
    try:
        file = path.stat()
    except OSError:
        return True
    return not file.st_size or (file.st_dev, file.st_ino) != known[:2]


def known_file(directory):
    """The ledger file this process made sure of last (``_shape``), or None."""
    path = str(directory / FILE)
    return _sure.get(path) or _pending_mark.get(path)


def same_file(before, now):
    """Is what ``known_file`` said ``before`` still the same ledger? Tables that were added to it are no exchange (``attach``)."""
    return not before or not now or before[:2] == now[:2] and before[2] <= now[2] and before[3] <= now[3]


def forget(directory):
    _sure.pop(str(directory / FILE), None)
    _pending_mark.pop(str(directory / FILE), None)


# Index only the page candidates. The full record and its history are still
# checked on read. A damaged body must not prevent an unrelated write.
LINE_PAGE_ORDER = "case when json_valid(body) then coalesce(json_extract(body,'$.overrideHistory[#-1].at'),at) end"
LINE_PAGE_CANDIDATE = """case when json_valid(body) then json_extract(body,'$.source')='api'
    and json_extract(body,'$.humanVerdict') in ('OK','NG') and json_extract(body,'$.verdict') in ('합격','불합격')
    and json_extract(body,'$.decisionSourceRun') is null and json_extract(body,'$.carriedDecision') is null end"""

REVIEWED_PHOTO = """case when json_valid(body) then json_extract(body,'$.source') in ('run','watch')
    and json_extract(body,'$.verdict') not in ('재검','REVIEW')
    and json_extract(body,'$.decisionSourceRun') is null and json_extract(body,'$.carriedDecision') is null
    and json_extract(body,'$.overrideHistory[#-1].event') is not 'undo'
    and nullif(json_extract(body,'$.overrideHistory[#-1].decision'),'') is not null end"""


def _schema(db):
    new = db.execute("pragma mes.schema_version").fetchone()[0] == 0
    db.execute("create table if not exists mes.decisions(id text primary key, at text, body text)")
    if new:
        line_records.mark(db, "mes")   # there is no body to read: no start of this version has to
    db.execute("create index if not exists mes.decision_time on decisions(at,id)")
    db.execute(f"create index if not exists mes.decided_line_page on decisions({LINE_PAGE_ORDER},id) "
               f"where {LINE_PAGE_CANDIDATE}")
    db.execute(f"create index if not exists mes.reviewed_photo_page on decisions({LINE_PAGE_ORDER},id) "
               f"where {REVIEWED_PHOTO}")
    pace.schema(db)
    field_evidence.schema(db)
    from . import line_commissioning
    line_commissioning.schema(db)
    from . import line_answers
    line_answers.schema(db)
    from . import drift_watch, operation_trends
    drift_watch.ledger_schema(db)
    operation_trends.schema(db)
    db.execute("create table if not exists mes.drift_dirty(day text,model text,primary key(day,model))")
    db.execute("create table if not exists mes.drift_sent(day text,model text,metric text,primary key(day,model,metric))")
    db.execute("create table if not exists mes.hook_actor(id integer primary key, actor text)")
    db.execute("create table if not exists mes.hook_revision(id integer primary key, revision text not null)")
    db.execute("create table if not exists mes.hook(id integer primary key, url text, secret text)")
    db.execute("""create table if not exists mes.outbox(id integer primary key autoincrement,
               body text, attempts integer default 0, due real default 0, revision integer, sent text,
               held integer not null default 0, follow integer not null default 0, action_until real)""")
    columns = {row[1] for row in db.execute("pragma mes.table_info(outbox)")}
    for column in ("revision integer", "sent text", "held integer not null default 0", "follow integer not null default 0",
                   "action_until real"):   # an outbox of an earlier version
        if column.split()[0] not in columns:
            try:
                within = db.in_transaction
                db.execute(f"alter table mes.outbox add column {column}")
                if column == "sent text":   # what that version sent under these numbers is not known (``_claim``)
                    db.execute("update mes.outbox set sent=''")
                    if not within:   # whoever opened the ledger begins their own transaction
                        db.commit()
            except sqlite3.OperationalError as exc:
                if "duplicate column" not in str(exc):  # another connection added it first
                    raise
    for index, by in (("outbox_turn", "follow, id"), ("outbox_corrections", "follow, due, id")):   # ``_next_notice``
        db.execute(f"create index if not exists mes.{index} on outbox({by})")
    db.execute("create table if not exists mes.decision_revisions(id text primary key, revision integer not null)")
    db.execute("""create table if not exists mes.failed_alerts(
               id integer primary key, type text not null, body text not null,
               failed_at text not null, attempts integer not null)""")
    db.execute("create table if not exists mes.alert_round_start(id integer primary key, at real not null)")
    db.execute("create table if not exists mes.manual_alert_round(id integer primary key)")
    db.execute("create table if not exists mes.alert_first_failure(id integer primary key, at real not null)")
    db.execute("""create table if not exists mes.delivery_attempts(
               id integer primary key, outbox_id integer, at text, attempt integer,
               http_status integer, error text, kind text)""")
    db.execute("""create table if not exists mes.input_stopped(
                  kind text, id text, last_photo text, primary key(kind,id))""")   # ``operations_status.queue_alerts``
    from .alert_mail import schema as mail_schema; mail_schema(db)
    from . import carried, live_copies, notice_follow, restored_passes, unread_notices
    carried.schema(db)
    live_copies.schema(db)
    restored_passes.schema(db)
    restored_passes.count_on(db)   # after both queues were made
    restored_passes.follow_copies(db)   # after ``copy_files`` was
    notice_follow.schema(db)
    _pass_receipts(db)
    _correction_receipts(db)
    unread_notices.schema(db)
    # Install the journal writers only at the first sheet. An upgrade can
    # rebuild millions of derived picture rows before any preview exists.
    db.execute("create table if not exists mes.sheet_changes(seq integer primary key, id text, pixels text, name text, run text)")


@contextmanager
def preview_connection(directory, *, private=False, as_is=False, removal=False):
    """Read existing records without running migrations or creating an empty ledger on disk. ``private``: a copy whose
    tables the caller may complete (``read_form.unsealed``). ``as_is``: an older ledger is read as it is; the caller asks
    itself whether a table is there. So a page copies no ledger."""
    with closing(sqlite3.connect(":memory:", uri=True, timeout=record_wait.seconds(directory, 15), factory=read_form.Reading)) as db:
        attach_preview(db, directory, private=private, as_is=as_is, removal=removal)
        yield db.seal()


def attach_preview(db, directory, *, private=False, as_is=False, removal=False):
    """The ledger for a card: the file as it is, read-only. A missing or older one is made up in private, in the
    shape that ``attach`` gives the stored one. ``db`` accepts URIs. A row that nobody can read stays one in the copy
    too, in a form that the indexes made for it can take."""
    path = directory / FILE
    record_recovery.as_text(db, directory)
    if not path.exists():
        with read_form.unsealed(db):
            db.execute("attach database ':memory:' as mes")
            _schema(db)
            db.commit()
        return
    record_wait.first(db, "attach database ? as mes", (read_form.uri(path),))
    # Removal reads the original pass receipts. Do not replace damaged text by
    # JSON null in a migration copy just because a status index or recount receipt is absent.
    if as_is or not private and complete(db, removal=removal):
        return
    db.execute("detach database mes")
    with read_form.unsealed(db):
        db.execute("attach database ? as kept", (read_form.uri(path),))
        db.execute("attach database '' as mes")
        for name, sql in db.execute("""select name,sql from kept.sqlite_master where type='table'
                                       and name not like 'sqlite!_%' escape '!'""").fetchall():
            db.execute(re.sub(r"(?i)^create table\s+", "create table mes.", sql, count=1))
            db.execute(f"insert into mes.{name} select * from kept.{name}")
            if name == "decisions":
                db.execute(f"update mes.decisions set body='null' where {record_recovery.UNREADABLE}")
        _schema(db)
        db.commit()
        db.execute("detach database kept")


@lru_cache(maxsize=1)
def _kept_names():
    """The tables and indexes of a ledger that this version keeps."""
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("attach database ':memory:' as mes")
        _schema(db)
        return frozenset(row[0] for row in db.execute(
            "select name from mes.sqlite_master where name not like 'sqlite!_%' escape '!'"))


def complete(db, *, removal=False):
    """Does the attached ledger have everything that this version keeps in one?"""
    required = _kept_names() - {"notice_corrections", "field_credit_recounts"} if removal else _kept_names()
    return required <= {row[0] for row in record_wait.first(db, "select name from mes.sqlite_master")}


_COLUMNS = """select t.name,c.name from mes.sqlite_master t, pragma_table_info(t.name,'mes') c
              where t.type='table' and t.name not like 'sqlite!_%' escape '!'"""


@lru_cache(maxsize=1)
def _kept_columns():
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("attach database ':memory:' as mes")
        _schema(db)
        return frozenset(db.execute(_COLUMNS))


def writable(db):
    """Can the writes of this version be tried on the attached ledger as it is? Every table and column is there. An index
    only makes a reading fast, and a damaged record can keep one from being made."""
    return _kept_columns() <= {tuple(row) for row in db.execute(_COLUMNS)}


def consistent_read(directory, read):
    """Use one unchanged version on one connection. A transaction across the queries
    would hold up a writer's commit on this rollback-journal ledger."""
    with connection(directory) as db:
        for _ in range(3):
            version = db.execute("pragma mes.data_version").fetchone()
            answer = read(db)
            if db.execute("pragma mes.data_version").fetchone() == version:
                return answer
    from .errors import record_in_use
    raise record_in_use()


@contextmanager
def reading(directory):
    """For a call that only looks. A project without a ledger reads as one with an empty ledger, and none is made: it is
    made when there is something to write into it."""
    with (connection if (directory / FILE).is_file() else preview_connection)(directory) as db:
        yield db


_beside = threading.local()


@contextmanager
def beside_inspection(directory, ledger=None):
    """Open before BEGIN on the inspection. A nested read (including review_claims._ledger)
    can then use the same handle, without attempting an upgrade under the inspection lock.
    No transaction on the ledger spans the page. Never lend a connection to another thread."""
    with nullcontext(ledger) if ledger is not None else reading(directory) as book:
        previous = getattr(_beside, "current", None)
        _beside.current = directory, book
        try:
            yield book
        finally:
            _beside.current = previous


@contextmanager
def connection(directory):
    current = getattr(_beside, "current", None)
    if current and current[0] == directory:
        yield current[1]
        return
    if read_form.active():
        with preview_connection(directory) as db:
            yield db
        return
    wait = record_wait.seconds(directory, 15)
    with closing(sqlite3.connect(":memory:", timeout=wait, factory=record_wait.Ledger)) as db, db:
        attach(db, directory)
        yield db


# Check a local caller's precondition in the same transaction as the decision and webhook.
check_before_save: ContextVar[Callable[[sqlite3.Connection, dict], None] | None] = ContextVar(
    "check_before_save", default=None
)


CORRECTION_WARNING = ("수신처에서 합격 취소 통보를 받았는지 아직 확인되지 않았습니다. "
                      "해당 부품을 출하하지 마십시오. 운영 현황에서 통보 상태를 확인하십시오.")


def correction_warnings(db, *, rebuild=False, state=None, changed=None, run=None, photos=None):
    """The warning is the intersection of possible delivery and a pass that no longer stands.

    Materialize that answer when a verdict or its effective standing changes. A queued pass
    alone creates no notice_told row. The three page scopes read the same indexed answer
    without opening a second file or walking all the passes on every request.
    """
    if rebuild or changed is not None:
        if changed is None:
            # The delivery history can predate notice_pass_due, or have become uncertain
            # again at restore. Do not restrict this reading to queued passes.
            # Only stored passes need the catalogue. No inspection is opened
            # with the writer reserved. Unreadable bodies cannot prove a pass.
            stored_pass = """coalesce(case when json_valid(d.body) then
                json_extract(d.body,'$.verdict') in ('합격','OK') end,0)"""
            source = f"""from mes.notice_told t left join mes.decisions d on d.id=t.id
                         where {_MAY_HOLD_PASS}"""
            db.execute(f"insert into mes.notice_corrections select t.id {source} and not {stored_pass}")
            if state is not None:
                rows = db.execute(f"select t.id,cast(d.body as blob) {source} and {stored_pass}")
                db.executemany("insert into mes.notice_corrections values(?)",
                               ((key,) for key, body in rows if not correction_pass(record_recovery.readable(body) or {}, state)))
        else:
            # A later pass or an accepted correction ends the warning. An older
            # acknowledgement is not a change of the present receipt.
            standing = [(key,) for key, stands in changed.items() if stands]
            ended = [(key,) for key, stands in changed.items() if not stands]
            if standing:
                db.executemany("delete from mes.notice_corrections where id=?", standing)
            if ended:
                db.executemany(f"""insert or ignore into mes.notice_corrections
                    select id from mes.notice_told t where id=? and {_MAY_HOLD_PASS}""", ended)
        return
    if photos is not None:
        return [pid for pid, in db.execute("""select p.value from json_each(?) p cross join mes.notice_corrections n
                                             where n.id=?||'-'||p.value""", (json.dumps(list(photos)), run))]
    if run is not None:
        return db.execute("select 1 from mes.notice_corrections where id>? and id<? limit 1",
                          (run + "-", run + ".")).fetchone()
    return db.execute("select 1 from mes.notice_corrections limit 1").fetchone()


def correction_pass(item, state):
    if item.get("verdict") not in stored_values.PASS:
        return False
    try:
        return state is None or pass_held(item, state) is None
    except ODD:
        return False


def correction_due(db, identifier):
    correction_warnings(db, changed={identifier: False})
    if db.execute("select 1 from mes.notice_corrections where id=?", (identifier,)).fetchone():
        if isinstance(db, record_wait.Ledger):
            db.correction_warning = CORRECTION_WARNING
        return CORRECTION_WARNING


def save(db, item, *, field_state=None, evidence=True, notice_after=0):
    """``evidence`` False: nothing the evidence counts changed since the record was last saved. ``notice_after``: seconds
    the notice of this change waits before it is sent. Returns the number of that notice in the queue (``queue_notice``)."""
    from . import drift_watch, operation_trends
    check = check_before_save.get()
    if check is not None:
        check(db, item)
    # The ledger range, the body and the search facts must use the same UTC instant.
    try:
        item["time"] = operation_trends.decision_time_utc(item.get("time")).isoformat()
    except (ValueError, OverflowError):
        pass  # Preserve unreadable times for recovery, as before.
    if item.get("modelId"):
        db.execute("insert or ignore into mes.drift_dirty select ?,? where exists(select 1 from mes.hook) or exists(select 1 from mes.mail_route)",
                   (item["time"][:10],item["modelId"]))
    previous, rules = {}, set()
    sampled = field_evidence.countable(field_evidence.assigned(item))
    if sampled:
        old = db.execute("select body from mes.decisions where id=?", (item["decisionId"],)).fetchone()
        previous = (record_recovery.readable(old[0]) if old else None) or {}
        for key in ("fieldOpenedAt", "fieldReviewPolicy", "driftReviewHeld", opinions.KEPT):
            if key in previous:
                item[key] = previous[key]
        if field_state is not None:
            field_reviews.sync(db, field_state)
            field_reviews.update(db, item, field_state)
            item["fieldReviewPolicy"] = field_evidence.current_controls(
                item["fieldAssignment"]["config"], field_state, stream=drift_watch.ANY_INPUT)
            if item["fieldReviewPolicy"].get("driftHeld") and item.get("overrideHistory"):
                item["driftReviewHeld"] = True
    elif evidence:
        # No evidence, or of no rule. What the count had of the record until now goes with it, and a miss that a person
        # confirmed stays in it as long as the record says so (``field_evidence.feared``).
        old = db.execute("select body from mes.decisions where id=?", (item["decisionId"],)).fetchone()
        old = (record_recovery.readable(old[0]) if old else None) or {}
        rules = {rule for record in (old, item) for rule in field_evidence.rules_of(
            db, record.get("fieldAssignment"), record.get("modelId"))}
        rules |= {rule for rule, in db.execute("select rule from mes.field_checks where check_id=?", (item["decisionId"],))}
        db.execute("delete from mes.field_checks where check_id=?", (item["decisionId"],))
    item["reasonDetails"] = reason_details(item.get("reasons", []), item.get("fieldAssignment"), item)
    body = json.dumps(item, ensure_ascii=False, allow_nan=False)
    damaged = db.execute(f"select at,{record_recovery.AS_FOUND} from mes.decisions where id=? and {record_recovery.UNREADABLE}",
                         (item["decisionId"],)).fetchone()
    if damaged:   # its text is kept before the record is written in its place
        record_recovery.schema(db)
        record_recovery.keep_text(db, item["decisionId"], *damaged, None)
        db.execute("update mes.damaged_decisions set restored=? where id=?", (record_recovery.now(), item["decisionId"]))
        db.execute("delete from mes.unlinked_words where id=? and run is null", (item["decisionId"],))
    db.execute("insert or replace into mes.decisions values(?,?,?)", (item["decisionId"],item["time"],body))
    pace.record(db, item)
    queued = queue_notice(db, item["decisionId"], body, after=notice_after)
    if correction_pass(item, field_state):
        correction_warnings(db, changed={item["decisionId"]: True})
    else:
        correction_due(db, item["decisionId"])
    if not evidence:
        pass   # nothing is counted, and nothing taken out of the count
    elif sampled:
        field_evidence.refresh(db, item, previous)
    elif rules:
        field_evidence.recount_withdrawals(db, field_evidence.only_record(db, item, rules))
    if evidence and item.get("rejectSample") and item.get("overrideHistory"):
        from . import calibration
        calibration.refresh_safety(db, item)
    operation_trends.record(db, item)
    return queued


def skipped_frame(db, root, spec, number, name, digest, at, frozen, seen):
    """A receipt without a prediction, review, pass, or field assignment. Never send it as a verdict.

    ``at``: when it was skipped. ``seen``: when the folder scan first saw this publication."""
    from . import alert_mail, operation_trends
    reasons = ["duplicate_content"]
    entry = dict(decisionId=record_recovery.skip_key(root.name, number), runId=root.name, time=at, project=spec["projectId"],
                 source="watch", modelId=spec["modelId"], modelDisplayName=spec.get("modelDisplayName"),
                 modelVersion=(spec.get("policy") or {}).get("modelCreatedAt"), policy=None, policyVersion=None,
                 photoHash=digest, name=name, verdict="건너뜀", reasons=reasons, reasonDetails=reason_details(reasons),
                 overrideHistory=[], regions=[], publication=spec["watch"]["publication"], discovery="scan", receivedAt=seen)
    db.execute("insert into mes.decisions values(?,?,?)",
               (entry["decisionId"], at, json.dumps(entry, ensure_ascii=False)))
    pace.record(db, entry)
    operation_trends.record(db, entry)
    if frozen:
        notice = dict(type="frozen_camera", time=at, project=spec["projectId"], inputType="watch",
                      inputId=root.name, modelId=spec["modelId"], consecutive=3, message=FROZEN_CAMERA)
        db.execute("insert into mes.outbox(body) select ? where exists(select 1 from mes.hook)",
                   (json.dumps(notice, ensure_ascii=False),))
        alert_mail.enqueue(db, dict(notice, inputName=spec.get("folder")))


def _withdrawn_assignment(previous, details):
    # Keep the original unit links and stops for a still-usable model. A reject
    # of an unreadable photo can never improve its automatic-pass evidence.
    assignment = field_evidence.assigned(previous)
    if details.get("inputIssue") and assignment and assignment.get("config"):
        return dict(assignment, excluded=True, withdrawn=True, photoScore=None)


def withdraw_prediction(db, jid, pid, decision, details):
    """Correct the current projection once, without replaying an operator action or notifying a line."""
    from . import operation_trends

    did = f"{jid}-{pid}"
    row = db.execute("select body from mes.decisions where id=?", (did,)).fetchone()
    if not row:
        return
    item = json.loads(row[0])
    if item.get("source") not in ("run", "watch"):
        return
    db.execute("insert into main.withdrawn_records values(?,?)", (pid, row[0]))
    held = details["needsReview"]
    reason = details.get("inputIssue") or "legacy_model_inputs"
    # An old human reject remains a reject. The accepted original and all later
    # corrections stay in the run DB and the chronological override history.
    reasons = [reason] if held else (["legacy_model_reviewed"] if details.get("modelInputIssue")
                                    else ["operator_decision", reason])
    config = field_evidence.assigned(item).get("config")
    item.update(runId=jid, rowId=pid)
    for key in ("prediction", "alignment", "upright", "initialReasons"):
        item.pop(key, None)
    item.update(verdict="재검" if held else "불합격", initialVerdict="재검",
                reasons=reasons, reasonDetails=reason_details(reasons), modelVerdict="REVIEW",
                humanVerdict=None if held else decision, modelWouldPass=None, score=None,
                defectScore=None, regions=[], regionDecisions=[], decisionSourceRun=None,
                carriedDecision=None, fieldAssignment=_withdrawn_assignment(item, details))
    item.pop("rejectSample", None)
    # A withdrawn prediction either loses its assignment entirely or returns
    # to review. A former reviewer cannot endorse either replacement.
    if not item["fieldAssignment"] or not item["humanVerdict"]:
        db.execute("delete from mes.field_checks where check_id=?", (did,))
    db.execute("update mes.decisions set body=? where id=?", (json.dumps(item, ensure_ascii=False), did))
    operation_trends.record(db, item)
    return config


def inspection_reason(item, details):
    if details.get("needsReview"):
        if details.get("inputIssue"):
            return details["inputIssue"]
        if details.get("modelInputIssue"):
            return "legacy_model_inputs"
        if details.get("returnedFor") in ("drift_hold", "drift_recheck"):
            return details["returnedFor"]   # the drift watch sent it back; nothing about its evidence changed
        return "changed_evidence"
    if item.get("decision") is not None:
        if details.get("modelInputIssue"):
            return "legacy_model_reviewed"
        return "operator_decision"
    return item.get("reason") or item.get("processingError")


# A committing writer can already hold main exclusively while waiting for our ledger cursor.
# Its frozen mode is the only fact we can borrow. Never use this for a verdict or a change mark.
_run_modes = {}
_mode_lock = threading.Lock()


@contextmanager
def run_connection(db):
    """Keep the writer's note only until its inspection connection closes (including a failed commit)."""
    with _mode_lock:
        _run_modes[db] = None
    try:
        with db:
            yield
    finally:
        with _mode_lock:
            del _run_modes[db]


def _file_id(path):
    info = path.stat()
    return info.st_dev, info.st_ino


def reserve_run(db, root):
    """Start a write, including an upgrade or a comparison which cannot yet update the change mark."""
    record_wait.first(db, "begin immediate")
    # Before the first write, even a cache spill cannot yet block readers.
    try:
        key = _file_id(root / "run.sqlite")
    except OSError:
        return
    try:
        sorting = stored_values.run_spec(db).get("mode") == "sorting"
    except (sqlite3.Error, *ODD):
        sorting = None   # the ordinary checks decide whether the inspection can be written
    with _mode_lock:
        # A live connection can outlast many transactions. Only the latest reservation counts.
        for writer, note in _run_modes.items():
            if note and note[0] == key:
                _run_modes[writer] = None
        if db in _run_modes:
            _run_modes[db] = key, sorting


def _sorting(path, check_inspection=None):
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0)) as db:
            if check_inspection is not None:
                # Compare the carried mark on the mode read. Removal can then use
                # the second connection for the original score and action history.
                db.execute("begin")
                check_inspection(path.parent.name, db)
            return stored_values.run_spec(db).get("mode") == "sorting"
    except sqlite3.OperationalError as exc:
        if not record_wait.busy(exc):
            raise
        key = _file_id(path)
        with _mode_lock:
            for note in _run_modes.values():
                if note and note[0] == key and note[1] is not None:
                    return note[1]
        record_wait.later(path)
        return False


def begin_run_write(db, root):
    """Reserve both databases before reading either side of a decision update."""
    attach(db, root.parent.parent)
    reserve_run(db, root)
    from . import carried
    carried.began_write(db)


def has_decision_notes(db):
    return db.execute("select 1 from main.sqlite_master where name='decision_notes'").fetchone() is not None


def sorting_result(record):
    """Project category-only results without translating a customer's label as a verdict.

    The prefix keeps labels such as '재검' and 'NG' distinct from the system states.
    An evidence hold or a failed photo closed as rejected still takes precedence.
    """
    record["sorting"] = True
    reasons = stored_values.reason_codes(record.get("reasons"))
    if "changed_evidence" in reasons or stored_values.UNREADABLE in reasons:
        return
    history = record.get("overrideHistory") or []
    if history and isinstance(history[-1], dict) and history[-1].get("closureReason"):
        return
    name = record.get("humanVerdict")
    if not name and record.get("modelVerdict") is None and reasons == ["no_verdict"]:
        name = record.get("prediction")
        if name:
            record["reasons"] = ["sorted_by_model"]
    if name:
        record["verdict"] = f"분류 · {name}"


def restore_sorting(record, directory, modes, *, check_inspection=None):
    """Read the frozen run mode for older rows. Never infer the mode from label spelling."""
    if (record.get("sorting") or record.get("source") not in ("run", "watch")
            or "humanVerdict" not in record or "modelVerdict" not in record):
        return
    run = record.get("runId") or record["decisionId"].rsplit("-", 1)[0]
    if run not in modes:
        modes[run] = False
        if not re.fullmatch(r"[A-Za-z0-9_-]+", run):
            return
        root = directory / "inspections" / run
        path = root / "run.sqlite"
        if root.parent.is_symlink() or root.is_symlink() or os.path.islink(path) or not store.run_file(root):
            return
        try:
            modes[run] = _sorting(path, check_inspection)
        except (sqlite3.Error, TypeError, ValueError, OSError, AttributeError):
            return  # Preserve the original record if a run can no longer be read.
    if modes[run]:
        sorting_result(record)


def run_record(db, root, project_id, spec, pid, data=None, *, field_state=None):
    """Write the stored record of one inspected photo from the inspection, and note that the ledger is in step."""
    from . import carried, doubted_values, drift_watch
    doubted_values.note(db, pid, doubted_values.against_record(db, root.name, pid))   # before the record is written anew
    drift_watch.note_again(db, root.parent.parent, f"{root.name}-{pid}", spec)
    save(db, derive(db, root, project_id, spec, pid, data), field_state=field_state)
    carried.sync(db, root)


# What a photo's record keeps of each action (``photo_history``): its kind, what it was aimed at, what it says.
# ``sampleUnreadable``: the sample assignment of the photo said nothing any more when the person decided (``derive``).
ACT_FIELDS = ("kind", "target", "verdict", "via", "opinion", "sorting", "unverified", "repeatEnded", "sampleUnreadable")


def derive(db, root, project_id, spec, pid, data=None):
    """The decision record that the inspection gives for one photo. Nothing is written."""
    from . import doubted_values, inspection as runs
    attach(db, root.parent.parent)
    raw = item = runs.photo(db, pid)
    details = runs.carry.read(db, pid) or {}
    item = runs.checked_result(item, details)
    decision = item.get("decision") or item.get("verdict")
    reasons = [inspection_reason(item, details) or decision or "no_verdict"]
    if reasons == ["changed_evidence"] and (waits := verdicts.waits_for(details)):
        reasons.append(waits)   # what sent it back, as its inspection says it
    if details.get("needsReview"):
        decision = "REVIEW"
    did = f"{root.name}-{pid}"
    old = db.execute("select body from mes.decisions where id=?", (did,)).fetchone()
    previous = (record_recovery.readable(old[0]) if old else None) or {}
    withdrawn = details.get("inputIssue") or details.get("modelInputIssue")
    answers = runs.carry.region_answers(db, pid)
    if withdrawn:
        details = dict(details, regions=[], sourceRun=None)
    digest = stored_values.text(previous.get("photoHash")) or item.get("photoDigest")   # ``photo_tiles.DIGEST``: the bytes that were judged
    if data is not None:
        digest = hashlib.sha256(data).hexdigest()
    elif not digest and not runs.without_photo(item) and store.file_there(root / str(pid)):
        with (root / str(pid)).open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
    history, acts = [], {}
    if db.execute("select 1 from sqlite_master where name='decisions'").fetchone():
        history = [dict(row) for row in db.execute("select * from main.decisions where pid=? order by revision",(pid,))]
        if has_decision_notes(db):
            notes = dict(db.execute("select revision,reason from main.decision_notes where pid=?", (pid,)))
            for event in history:
                if event["revision"] in notes:
                    event["closureReason"] = notes[event["revision"]]
        if history and db.execute("select 1 from sqlite_master where name='decision_actions'").fetchone():
            from .photo_history import read_actions
            acts = {revision: said for _, revision, said in read_actions(db, [pid])}
        for event in history:
            meta = acts.get(event["revision"])
            if meta is None:
                if event["revision"] in acts:   # nobody can read it: ``history_entries.accepted`` takes no such entry
                    event["act"] = None
                    if (pid, str(event["revision"])) in doubted_values.marked(db, doubted_values.ACTION, [pid]):
                        event[doubted_values.DOUBTED] = True   # an older copy of the inspection has no mark of it
                continue
            # What the person did and meant, as a line record says it (``act``): the opinions are read from it
            # (``opinions``), and the row alone does not tell a dispute from an undo, nor what was disputed.
            event["act"] = {key: meta[key] for key in ACT_FIELDS if meta.get(key) not in (None, False)}
            if meta["kind"] == "return" and meta.get("reason"):
                event["act"]["reason"] = meta["reason"]   # whether the repeated decision ended on the original
            if event["event"] == "settlement":
                event["reason"] = meta.get("reason")   # a manager's settlement of a disagreement says why
            if isinstance(meta.get("visibleMs"), int):
                # How long the photo was on the reviewer's screen, as recorded with the action (absent: unmeasured).
                event["visibleMs"] = meta["visibleMs"]
            if meta.get("viaAssistant") is True:
                event["viaAssistant"] = True   # given on a card of the assistant (``shown.by_assistant``)
            if isinstance(meta.get("seen"), dict):
                event["seen"] = meta["seen"]   # what was on the reviewer's screen (``seen_values``)
            if meta.get("partChecked") is True and isinstance(meta.get("note"), str):
                event.update(partChecked=True, note=meta["note"])   # a pass given on the part itself
        if history and history[-1]["event"] in RESTORING and item.get("decision") is not None:
            # An undo brought an earlier decision back, or a pass that disputes a settled reject was what the
            # settlement waited for (verdicts rule 2). That decision is what stands and what a second person
            # checks (``checked_entry``), not the last row.
            from . import photo_history
            standing = photo_history.History(db, pid, raw, details, spec).standing()
            top = standing.get("top")
            if standing["kind"] == "decided" and top and top.get("kind") in (verdicts.DECIDE, verdicts.SETTLE):
                for event in history:
                    if event["revision"] == top["rev"] and event["event"] in ("decision", "settlement"):
                        event["stands"] = True
    if unusable(item) and item.get("decision") is not None:
        # Nobody can say any more what an earlier word was asked for, an ordinary photo or one of a sample: the record
        # keeps the damaged assignment and waits (``sample_unreadable``), whoever writes it. Only the decision a person
        # gave knowing of it ends that, for as long as it is the one that stands; the record is no evidence then. What is
        # left of the assignment stays while a reject stands or is disputed (R469, as R468 on a line record): the model may
        # have missed that defect, and only that makes its rule say so (``field_evidence.feared``, ``rejected_unread``).
        from . import photo_history
        standing = photo_history.History(db, pid, raw, details, spec).standing()
        knowing = any((acts.get(act["rev"]) or {}).get("sampleUnreadable") for act in (standing.get("decision"), standing.get("top")) if act)
        if knowing and item["decision"] != "NG" and not standing["objections"]:
            item = dict(item, fieldAssignment=None)
    facts = spec.get("policy") or {}
    assignment = field_evidence.assigned(item)
    if assignment.get("reentryEvidence"):
        facts = dict(facts, automaticPassSuspended=assignment.get("suspended", True), fieldReason=assignment.get("reason"),
                     reentryEvidence=assignment["reentryEvidence"], passAuthority=assignment.get("passAuthority"))
    if criterion := item.get("passCriterion"):
        facts = dict(facts, passCriterion=criterion)
        if criterion["rule"] == "held":
            facts["automaticPassSuspended"] = True
    options = spec.get("watch")
    from .drift import measurement
    suspicion = runs.defect_score(item, spec)
    model_verdict = item.get("verdict")
    initial = "재검" if details.get("needsReview") or model_verdict not in ("OK", "NG") else runs.LABEL[model_verdict]
    would_pass = item.get(field_evidence.ANSWER)
    if type(would_pass) is not bool:   # an earlier version did not keep the answer: what its verdict and sample still say
        would_pass = bool(model_verdict == "OK" or runs.held_model_good(item, spec)
                          or field_evidence.assigned(item).get("wouldPass") is True)
    record = dict(fieldAssignment=item.get("fieldAssignment"), runId=root.name, rowId=pid, defectScore=suspicion, modelVerdict=item.get("verdict"), humanVerdict=item.get("decision"),
                  initialVerdict=initial, modelWouldPass=would_pass and not runs.failed(item),
                  **({"prediction": item["prediction"]} if isinstance(item.get("prediction"), str) else {}),
                  score=item.get("confidence",item.get("score")), inputStats=measurement(data) if data else previous.get("inputStats"), **{k:item[k] for k in ("alignment","upright") if k in item},decisionId=did,time=previous.get("time") or datetime.now(timezone.utc).isoformat(),
                  project=project_id,source="watch" if options else "run", modelId=spec["modelId"],
                  modelVersion=facts.get("modelCreatedAt"),modelDisplayName=spec.get("modelDisplayName"),policy=facts,policyVersion=runs.carry.digest(facts),
                  photoHash=digest,name=item["name"],verdict=runs.LABEL.get(decision,"재검"),reasons=reasons,
                  regions=item.get("boxes") or item.get("regions") or item.get("candidates") or [],
                  overrideHistory=history, regionDecisions=details.get("regions",[]),
                  decisionSourceRun=details.get("sourceRun"),
                  carriedDecision=dict(sourceRun=details["sourceRun"], decision=item.get("decision"),
                                       reviewer=item.get("reviewer"), reviewedAt=item.get("reviewedAt"))
                  if details.get("sourceRun") and item.get("decision") else None,publication=options["publication"] if options else None,
                  discovery="scan" if options else None, **({"trial": True} if spec.get("trial") else {}))
    if not withdrawn and item.get("rejectSample"):
        record["rejectSample"] = item["rejectSample"]
        record["modelVerdict"] = "NG"  # initialVerdict still names the review requested by the draw.
    for field in ("rebuiltAt", "verdictTimeUnknown"):
        if field in previous:
            record[field] = previous[field]
    if checked := part_check(history, item):
        record["partCheck"] = checked
    if answers:
        # Everything people answered about its regions, in order: a confirmed defect is their opinion on the photo and
        # stays it when somebody else answers the region (``opinions``). ``regionDecisions`` says only the last answers.
        record["regionHistory"] = answers
    if item.get("receivedAt") is not None:
        record["receivedAt"] = item["receivedAt"]
    if item.get("replacedAt") is not None:
        record["replacedAt"] = item["replacedAt"]
    if item.get("handled"):
        record["handled"] = item["handled"]  # what happened to a part nobody could inspect: never a verdict
    from . import pass_stops
    record["intake"] = pass_stops.arrival(spec, item)
    if judged := pass_stops.basis(spec, item):
        # What was read when the photo arrived and was judged. Every later question about its pass is asked with this.
        record["passBasis"] = judged
    if details.get("pixels"):
        record["pixels"] = details["pixels"]
    if details.get("saidPass"):
        record["saidPass"] = True
    if item.get("decision") is not None and (code := inspection_reason(dict(item, decision=None), {})):
        record["modelReason"] = code   # why the photo was a re-check before a person decided (``hidden_review``)
    if details.get("needsReview") and details.get("returnedFor") == SOURCE_WAITING and (code := inspection_reason(item, {})):
        record["reasonBefore"] = code   # what is told to whoever is not told that a first opinion waits (``neutral_record``)
    if withdrawn:
        record.update(fieldAssignment=_withdrawn_assignment(previous, details), modelWouldPass=None)
    if spec.get("mode") == "sorting":
        sorting_result(record)
    return record


def rebuilt(record, db, pid, placeholder, started):
    """A missing record. Keep the verdict time where known. Receipt of the photo says nothing about it.
    The index requires a time even on older inspections that kept none. Identify that fallback explicitly."""
    at = datetime.now(timezone.utc).isoformat()
    reviewed = db.execute("select reviewedAt from main.photos where id=?", (pid,)).fetchone()[0]
    previous = (placeholder or {}).get("time") if not record.pop("verdictTimeUnknown", False) else None
    times = [reviewed, *(entry.get("at") for entry in reversed(record["overrideHistory"])), previous]
    known = next((value for value in times if history_entries.timed(value)), None)
    # Keep unconfirmed photos on their original day where possible. Do not claim an exact verdict time.
    fallback = started if history_entries.timed(started) else at
    received = record.get("receivedAt")
    if not known and type(received) in (float, int) and received > 0:
        try:
            fallback = datetime.fromtimestamp(received, timezone.utc).isoformat()
        except (ValueError, OverflowError, OSError):
            pass
    record.update(time=known or fallback, rebuiltAt=at, verdictTimeUnknown=known is None)


class CarriedDecision(BaseModel):
    """A person's earlier decision repeated on identical evidence; never new field evidence."""
    sourceRun: str
    decision: str
    reviewer: str | None
    reviewedAt: str | None


class SourceDecisionChanged(BaseModel):
    """On a line record that passed a part by repeating a person's decision, once that decision changed.

    The answer the line received stays as sent. The record stops being a pass and waits for a person."""
    reason: Literal["source_decision_changed", "conflicting_decisions", "unverified_source", "same_photo_other_part",
                    "carried_pass_ended", "not_delivered", "record_damaged", "drift_recheck"]
    at: str
    # None on a record that passed on the model's own judgement and was contradicted by a person's reject.
    carriedDecision: CarriedDecision | None = None


class PartCheck(BaseModel):
    """A pass without the photo: who stated that the part itself was checked, and how."""
    by: str | None = None
    at: str | None = None
    note: str


def shown_history(history):
    """A record's history as screens, exports and the line read it. An entry an earlier version left that
    cannot be read at all (X10) is shown as such, never as nothing: the record itself keeps it as it was,
    and it waits for a person (``verdicts.line_events``). A history that is no list is one such entry."""
    if history is not None and not isinstance(history, list):
        return [dict(event="unreadable")]
    return [entry if isinstance(entry, dict) else dict(event="unreadable") for entry in history or []]


_AS_OPINION = {"decision": "opinion", "verdict": "opinion", "previous": "previousOpinion"}


def _opinions(value):
    """An entry of the history, or a part of one, with every pass a person gave named as their opinion."""
    if not isinstance(value, dict):
        return value
    out = {key: _opinions(inner) for key, inner in value.items() if not (key in _AS_OPINION and inner == "OK")}
    for key, name in _AS_OPINION.items():
        if value.get(key) == "OK":
            out[name] = "OK"
    return out


# What a device or the receiver of the notices is told of a line record: what was judged, the verdict, its reasons and the
# decision id. A list of what goes out, so that a field added to the records later stays here until it is put in.
_LINE_TOLD = frozenset((
    "decisionId", "time", "project", "source", "commissioningRun", "lineKey", "name", "partId", "approximatePart", "photoHash",
    "capture", "modelId", "modelVersion", "modelDisplayName", "policyVersion", "policy", "fieldAssignment", "rejectSample", "verdict", "reasons",
    "reasonDetails", "regions", "alignment", "upright", "decisionSourceRun", "changedAfterFirstReply"))
# Inside those, wherever it stands: who, when, how long, and what they wrote.
_ABOUT_PEOPLE = frozenset(("actor", "reviewer", "firstReviewer", "reviewedAt", "by", "note", "visibleMs", "seen", "changedAt",
                           "exceptionReason"))


def for_line(record):
    """THE SHAPE of a line record outside the server: the answer to a line, first or repeated, and the notice of it. Nothing
    about the people who decided: not who, when, how many or what they said before (ruling of 2026-12-23). The names of the
    fields that said so stay in the answer, empty (``LineAnswer``)."""
    def bare(value):
        if isinstance(value, list):
            return [bare(inner) for inner in value]
        if isinstance(value, dict):
            return {key: None if key in _ABOUT_PEOPLE else bare(inner) for key, inner in value.items()}
        return value

    told = {key: bare(value) for key, value in record.items() if key in _LINE_TOLD}
    if not isinstance(told.get("fieldAssignment"), dict | None):
        told["fieldAssignment"] = None   # damaged in the ledger: the record keeps it, and its pass is held (``pass_stops``)
    return release_answers.record(told)


def as_sent(record):
    """The answer to a person's decision on a line record. Their pass on a photo that is not proven to show its part
    (``verdicts.capture_unproven``) is told as every list tells it (``show_verdict``). A copy; a reject leaves as it is."""
    record = release_answers.record(record)
    if not verdicts.capture_unproven(record):
        return record
    out = dict(record)
    _good_is_an_opinion(out)
    return out


class FirstAnswer(BaseModel):
    """What the product said before any person decided, and why. Absent where nobody decided (``verdict`` says it) and for
    a reader who may not know that somebody did."""
    verdict: str
    reasonDetails: list[DecisionReason] = []


class DecisionRecord(BaseModel):
    rebuiltAt: str | None = None
    verdictTimeUnknown: bool | None = None
    decisionId: str
    fieldAssignment: dict | None = None
    rejectSample: dict | None = None
    time: str
    project: str
    source: Literal["api", "watch", "run"]
    # An old or incomplete record may lack any of these.
    modelId: str | None = None
    modelVersion: str | None = None
    modelDisplayName: str | None = None
    policy: dict | None = None
    policyVersion: str | None = None
    photoHash: str | None = None
    reservedHoldout: bool | None = None
    reservedTraining: bool | None = None
    name: str
    verdict: str
    reasons: list[str]
    reasonDetails: list[DecisionReason] = []
    regions: list[dict]
    overrideHistory: list[dict]
    secondCheck: Literal["pending", "agreed", "disagreed", "unmatched"] | None = None
    # 두 번째 의견을 저장할 때까지 첫 확인자의 이름과 의견을 그 계정에 표시했는지: hidden 표시하지 않음, readable 표시했거나 확인할 수 없음, unknown 기록 없음.
    secondOpinionBasis: Literal["hidden", "readable", "unknown"] | None = None
    # 답한 뒤의 변화로 합격이 재검이 된 까닭 (pass_stops). reasons와 같은 사유다.
    handoutStop: DecisionReason | None = None
    # 지금은 재검인 합격이 판정 당시에 받은 판정. verdict는 언제나 지금의 판정이다.
    recordedVerdict: str | None = None

    @field_validator("overrideHistory", mode="before")
    @classmethod
    def _shown(cls, value):
        return shown_history(value)
    # 사람이 판정하기 전의 자동 판정과 그 이유. 사람이 판정한 기록에만 있다.
    firstAnswer: FirstAnswer | None = None
    # 사진을 보지 않고 합격으로 판정한 사람이 남긴 부품 직접 확인(지금 적용된 판정의 것).
    partCheck: PartCheck | None = None
    # 같은 NG라도 종류 이름과 처리 불가 마감은 다르다. 검사 당시의 모드를 따른다.
    sorting: bool | None = None
    regionDecisions: list[dict] | None = None
    decisionSourceRun: str | None = None
    carriedDecision: CarriedDecision | None = None
    sourceDecisionChanged: SourceDecisionChanged | None = None
    publication: str | None = None
    discovery: str | None = None
    # 비운영 검사(운영 모델이 아닌 모델의 일회 검사)의 판정. 현장 근거가 되지 않는다.
    trial: bool | None = None
    # 이 판정의 검사를 삭제했다. 기록은 남고, 사진과 검사 화면은 없다. 그 밖의 기록에는 없는 키다.
    inspectionDeleted: bool | None = None
    # 라인 요청이 보낸 부품 번호(partId). 폴더·실시간 검사에는 없다.
    partId: str | None = None
    # 사진 없이 남은 기록을 사람이 처리 완료로 닫은 내용(note, by, at). 판정이 아니다.
    handled: dict | None = None
    alignment: dict | None = None
    upright: dict | None = None


class DecisionPage(BaseModel):
    items: list[DecisionRecord]
    nextCursor: str | None


def parse_bound(value):
    if value is None:
        return None
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            return datetime.combine(date.fromisoformat(value), midnight.min, timezone.utc)
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})", value):
            return datetime.fromisoformat(value).astimezone(timezone.utc)
    except (ValueError, OverflowError):
        pass
    raise ApiV2Error(422, "invalid_range", "YYYY-MM-DD 또는 시간대를 포함한 ISO 8601 시각을 입력하십시오.")


BOUND_FORMAT = "YYYY-MM-DD (UTC midnight) or ISO 8601 timestamp with time zone."


class OperationDay(BaseModel):
    timeZone: str
    day: date
    now: datetime
    start: datetime
    end: datetime


@router.get("/operation-day", openapi_extra=policy("read"))
def operation_day(project_id: str, request: Request) -> OperationDay:
    """The server's current inspection day. Both UTC bounds are independent of the reader's clock."""
    routes._project(request)
    zone = server_zone()
    now = datetime.now(timezone.utc)
    day = now.astimezone(zone).date()
    return OperationDay(timeZone=zone_name(zone), day=day, now=now,
                        start=midnight_utc(day, zone), end=midnight_utc(day + timedelta(days=1), zone))


class DecisionSummary(BaseModel):
    humanPasses: seen_values.PassViews = Field(default_factory=seen_values.PassViews)
    inspected: int
    passed: int
    failed: int
    waiting: int
    sorted: int
    confirmed: int
    # The part of ``confirmed`` that was decided within one second of the photo being on screen (``review_pace.quick``).
    quick: int = 0
    trial: int
    lineLast: str | None
    lastByWatch: dict[str, str]
    # The inspected photos of the day whose record holds an entry nobody can read (``legible``), at most ``NAMED``. Their
    # passes are counted as waiting, and the review list asks a person to decide them again.
    unreadable: list[str] = []
    # Records of the day that say nothing certain about themselves: which they are, when they were or what they decided. They
    # are in none of the counts above. ``uncounted`` is how many, ``uncountedRecords`` names at most ``NAMED`` of them.
    uncounted: int = 0
    uncountedRecords: list[str] = []
    # Subsets of the named records. A line decision has no inspection to open.
    unreadableLines: list[str] = []
    unreadableFailed: list[str] = []


# The fields a daily count needs from the record. Keep identity and history
# separate: even identical judgements can have different times and authors.
_DAILY_FIELDS = ("source", "runId", "verdict", "trial", "sorting", "humanVerdict", "modelVerdict",
                 "initialVerdict", "prediction", "decisionSourceRun", "carriedDecision", "modelId",
                 "policyVersion", "policy", "passBasis", "intake", "modelWouldPass", "wouldPass", "fieldScoreValid",
                 "reasons", "initialReasons")


def _daily_rows(db, lower, upper, answered):
    # Read one indexed range. Do not send images, regions, policies or
    # entire histories to the browser. The caller releases the ledger before it opens any legacy run.
    from . import verdicts

    return db.execute("""
        select at, id, case when not """ + record_recovery.UNREADABLE + """ then json_array(
            json_extract(body, '$.overrideHistory[#-1]', ?, '$.decisionId', '$.time'),
            json_type(body, '$.humanVerdict') is not null and json_type(body, '$.modelVerdict') is not null,
            json_type(body, '$.overrideHistory') = 'array' and
                (json_array_length(body, '$.overrideHistory') = 0 or
                 json_type(body, '$.overrideHistory[#-1]') = 'object'),
            -- After an undo or a disagreement, the decision it let stand (``checked_entry``).
            case when json_extract(body, '$.overrideHistory[#-1].event') in ('undo','disagreement') then json((
                select value from json_each(body, '$.overrideHistory')
                where case when type='object' then json_extract(value, '$.stands') end order by key desc limit 1)) end,
            -- A pass whose history holds a manager's settlement is checked by who stands behind it (J5): the
            -- whole record, for these few only.
            case when json_extract(body, '$.humanVerdict') = 'OK' and exists (
                select 1 from json_each(body, '$.overrideHistory')
                where case when type='object' then json_extract(value, '$.event') end = 'settlement') then json(body) end,
            -- The history of an inspected photo that cannot be read: the whole record as well (``unmatched``).
            case when json_extract(body, '$.source') in ('run', 'watch') and """ + ILLEGIBLE + """ then json(body) end,
            -- What the sample assignment of a line pass says (``line_sample_held``): read once, not asked in parts.
            case when json_extract(body, '$.source') = 'api' and json_extract(body, '$.verdict') = '합격'
                then json_extract(body, '$.fieldAssignment') end,
            -- A person's pass on a photo that a second person answered about (``held_by_answer``).
            case when """ + ANSWERED + """ then json(body) end,
            json_type(body,'$.reasons') is not null, json_type(body,'$.initialReasons') is not null
        ) end, case when json_valid(body) then json_extract(body, """ +
        ", ".join(f"'$.{key}'" for key in _DAILY_FIELDS) + """) end
        from mes.decisions where at >= ? and at < ? order by at, id
    """, (f"$.{verdicts.CAPTURE_FIELD}", json.dumps(answered), lower, upper)).fetchall()


def _direct_change(event):
    if not event or event.get("event") == "undo":
        return False
    # Older histories may identify the person without duplicating the verdict.
    # A line undo, in contrast, explicitly stores decision=null and the actor.
    if "decision" not in event:
        return bool(event.get("actor") or event.get("reviewer"))
    return isinstance(event["decision"], str) and bool(event["decision"])


@router.get("/decision-summary", openapi_extra=policy("read"))
def decision_summary(project_id: str, request: Request,
                     start: str = Query(description=BOUND_FORMAT + " Inclusive."),
                     end: str = Query(description=BOUND_FORMAT + " Exclusive.")) -> DecisionSummary:
    project = routes._project(request)
    directory = store.v2_dir(project)
    lower, upper = parse_bound(start), parse_bound(end)
    # A local day that includes the end of daylight saving time can be 25 hours long.
    if not timedelta(0) < upper - lower <= timedelta(hours=25):
        raise ApiV2Error(422, "invalid_range", "종료 시각은 시작 시각보다 늦고 25시간 이내여야 합니다.")
    from . import held_now

    settings = store.metadata(project)[0]
    with reading(directory) as db:
        from .operation_trends import begin_complete
        begin_complete(db, project)   # what holds a pass and the records of the day are of one moment
        held = held_now.read(project, settings, ledger=db)
        settings = held.settings(settings)
        rows = _daily_rows(db, _ledger_bound(lower), _ledger_bound(upper), review_claims.answered_photos(settings))
    checks = settings if review_claims.checking(settings) else None
    from . import verdicts
    counts = DecisionSummary(inspected=0, passed=0, failed=0, waiting=0, sorted=0,
                             confirmed=0, trial=0, lineLast=None, lastByWatch={})
    modes = {}
    last = {}
    confirmed = []

    @lru_cache(maxsize=32)
    def judgement(raw, reasons, initial):
        # JSON text, not a model or policy id, is the key. An absent reasons
        # field predates the writer that supplied it. An explicit null does not.
        saved = dict(zip(_DAILY_FIELDS, json.loads(raw)))
        if not reasons:
            del saved["reasons"]
        if not initial:
            del saved["initialReasons"]
        return stored_values.record(saved)

    def left_out(identifier):
        """S101. One record that cannot be counted keeps the others of its day from nobody: it is named instead."""
        counts.uncounted += 1
        for named in (counts.unreadable, counts.unreadableLines):
            if identifier in named:
                named.remove(identifier)
        if len(counts.uncountedRecords) < NAMED:
            counts.uncountedRecords.append(str(identifier))

    for at, identifier, payload, raw in rows:
        if not payload:
            left_out(identifier)
            continue
        fields, has_verdicts, history_valid, standing, settled, odd, assignment, answered, reasons_kept, initial = json.loads(payload)
        latest, capture, stored_id, stamp = fields
        read = judgement(raw, reasons_kept, initial)
        verdict, reasons, run = read["verdict"], read["reasons"], read.get("runId")
        source = read.get("source")
        trial, sorting, human, model = (read.get(key) for key in ("trial", "sorting", "humanVerdict", "modelVerdict"))
        prediction, prior, carried = (read.get(key) for key in ("prediction", "decisionSourceRun", "carriedDecision"))
        if stored_values.marks(read) and not isinstance(odd, dict) and len(counts.unreadable) < NAMED:
            counts.unreadable.append(identifier)
            if source == "api":
                counts.unreadableLines.append(identifier)
        if isinstance(odd, dict) and stored_id == identifier:   # an older record does not say that it only sorts
            restore_sorting(odd, directory, modes)
            odd = None if odd.get("sorting") and legible(odd) else odd
        if not history_valid and not odd:
            left_out(identifier)
            continue
        if not history_valid:
            latest = None   # nobody can say who said what last: counted by its verdict, not as confirmed by a person
        if (source not in ("api", "run", "watch") or stored_id != identifier or not identifier
                or stamp != at or not isinstance(at, str) or len(at) <= 10):
            left_out(identifier)
            continue
        try:
            instant = parse_bound(at)
        except ApiV2Error:
            instant = None
        if instant is None or not lower <= instant < upper:
            left_out(identifier)
            continue
        if source == "watch" and verdict == "건너뜀" and reasons == ["duplicate_content"]:
            continue
        if trial:
            counts.trial += 1
            continue
        if source == "api" and instant >= last.get(None, lower):
            last[None] = instant
            counts.lineLast = at
        elif source == "watch":
            run = run or identifier.rpartition("-")[0]
            if run and instant >= last.get(run, lower):
                last[run] = instant
                counts.lastByWatch[run] = at
        if not sorting and has_verdicts and (human or (prediction and model is None)):
            # A category named NG or 재검 must not be mistaken for a reject or a review.
            record = dict(source=source, decisionId=identifier, runId=run, verdict=verdict,
                          humanVerdict=human, modelVerdict=model, prediction=prediction,
                          reasons=reasons or [], overrideHistory=[latest] if latest else [])
            restore_sorting(record, directory, modes)
            verdict = record["verdict"]
        counts.inspected += 1
        if isinstance(odd, dict):   # what it says is a pass is none now; a reject stays one
            uninterpreted(odd)
            if len(counts.unreadable) < NAMED:
                counts.unreadable.append(identifier)
                if source == "api":
                    counts.unreadableLines.append(identifier)
            if verdict in ("합격", "OK") and not sorting:
                counts.waiting += 1
                continue
        if (checks is not None and verdict in ("합격", "OK") and human == "OK"
                and (current_check(settled, checks) in review_claims.UNCONFIRMED if isinstance(settled, dict)
                     else unconfirmed_pass(source, run, identifier, prior, carried,
                                           standing if isinstance(standing, dict) else latest, human, checks))):
            counts.waiting += 1   # a pass that waits for its second person is no pass yet
            continue
        if verdict in ("합격", "OK") and (
                isinstance(answered, dict) and held_by_answer(answered, settings)
                or human is None and prior is None and carried is None and not sorting and source in ("run", "watch")
                and held.photo(identifier, read.get("modelId"), isinstance(read.get("passBasis"), dict), read.get("intake"),
                               came=not held.rest, judged=read.get("passBasis"))):
            counts.waiting += 1
            continue
        if line_sample_held(dict(source=source, verdict=verdict, fieldAssignment=assignment)):
            counts.waiting += 1
            continue
        if verdict == "합격" and verdicts.capture_unproven({"source": source, verdicts.CAPTURE_FIELD: capture}):
            counts.waiting += 1
            continue
        if verdict in ("재검", "REVIEW") or _line_is_closed(dict(source=source, verdict=verdict), settings):
            counts.waiting += 1
            continue
        if verdict in ("합격", "OK"):
            counts.passed += 1
            if human == "OK" and not sorting and not prior and not carried:
                counts.humanPasses.count(standing if isinstance(standing, dict) else latest)
        elif verdict in ("불합격", "NG"):
            counts.failed += 1
            if counts.unreadable and counts.unreadable[-1] == identifier:
                counts.unreadableFailed.append(identifier)
        elif isinstance(verdict, str) and verdict.startswith("분류 · "):
            counts.sorted += 1
        else:
            counts.inspected -= 1
            left_out(identifier)
            continue
        if not stored_values.marks(read) and prior is None and carried is None and _direct_change(latest):
            counts.confirmed += 1
            confirmed.append(identifier)
    if confirmed:
        with reading(directory) as db:
            counts.quick = len(pace.quick(db, settings, ids=confirmed))
    return counts


def _ledger_bound(bound):
    # Existing records may omit fractional seconds when exactly at midnight.
    return bound.isoformat().replace("+00:00", "")


@router.get("/decisions", openapi_extra=policy("read"), responses={200: {
    "model": DecisionPage, "content": {"text/csv": {"schema": {"type": "string"}},
                                      "application/x-ndjson": {"schema": {"type": "string"}}}}})
@leaving.complete
def decisions(project_id: str, request: Request,
              start: str | None = Query(None, description=BOUND_FORMAT + " Inclusive."),
              end: str | None = Query(None, description=BOUND_FORMAT + " Exclusive."),
              after: str = "", limit: int = Query(default=100,ge=1,le=1000),
              format: Literal["json","csv","jsonl"] = "json",
              reviewedOnly: bool = False, newestFirst: bool = False):
    project = routes._project(request)
    lower, upper = parse_bound(start), parse_bound(end)
    if lower and upper and lower >= upper:
        raise ApiV2Error(422, "invalid_range", "종료 시각은 시작 시각보다 늦어야 합니다.")
    # A row that is no record keeps the others from nobody: the trends count it, the operation status names it.
    filters, args = [], []
    for operator, bound in ((">=", lower), ("<", upper)):
        if bound is not None:
            filters.append("at " + operator + " ?")
            args.append(_ledger_bound(bound))
    # Only the proposal picker asks for a person's latest decision. Keep an undo,
    # carried-only decision or line request out of the page *before* applying the limit.
    order = "at"
    descending = reviewedOnly or newestFirst
    direction = " desc" if descending else ""
    if reviewedOnly:
        filters.append(REVIEWED_PHOTO)
        order = LINE_PAGE_ORDER

    def read(db):
        if after:
            cursor = db.execute(f"select {order},id from mes.decisions where id=?",(after,)).fetchone()
            if not cursor:
                raise ApiV2Error(422,"invalid_cursor","결정 ID를 확인하십시오.")
            comparison = "<" if descending else ">"
            filters.append(f"({order},id) {comparison} (?,?)")
            args.extend(cursor)
        # Test the indexed cursor before decoding a body, including a tie on review time.
        filters.append(f"not {record_recovery.UNREADABLE}")
        if reviewedOnly and (blind := getattr(request.state, "blind_reader", None)):
            # A list of what people decided would tell when somebody did.
            state = store.metadata(project)[0]
            db.create_function("hidden_review", 1, lambda body: int(
                (record := record_recovery.readable(body)) is None or hidden_review(record, state, blind)))
            filters.append("not hidden_review(cast(body as blob))")
        where = " where " + " and ".join(filters)
        return [(stored_values.record(json.loads(body)), body) for (body,) in db.execute(
            "select body from mes.decisions" + where + f" order by {order}{direction},id{direction} limit ?",
            (*args,limit+1))]

    def reserved(rows):
        from . import photo_pages
        # Look up only the visible page by digest. The freeze transaction checks
        # these sets again in case another operator imported a photo meanwhile.
        with photo_pages.connection(project) as db:
            db.execute("BEGIN")
            state, _ = photo_pages.metadata(db)
            holdout = state.get("fieldHoldout", {})
            training = state.get("frozenTrainingSplits", {})
            for row in rows[:limit]:
                digest = row.get("photoHash")
                if digest:
                    row["reservedHoldout"] = digest in holdout
                    row["reservedTraining"] = digest in training or db.execute(
                        "SELECT 1 FROM photos WHERE digest=? LIMIT 1", (digest,)
                    ).fetchone() is not None

    return decision_answer(request, project, read, limit, format, shown=reserved if reviewedOnly else None)


_uninterpreted = set()   # the records named in the log by this process
NAMED = 100               # as many of them: an old project can hold thousands from before the check


def uninterpreted(row):
    """A record whose history cannot be interpreted: it is named once, its pass is held (``unmatched``, which every
    screen shows as a check that could not be matched), and nothing else is stopped."""
    name = str(row.get("decisionId") or f"{row.get('runId')}-{row.get('rowId')}")
    if name not in _uninterpreted and len(_uninterpreted) < NAMED:
        _uninterpreted.add(name)
        logging.getLogger(__name__).warning("The %s of the decision record %s cannot be interpreted; its pass is held",
                                            "sample assignment" if sample_unreadable(row) else "two-person check", name,
                                            exc_info=sys.exc_info()[0] is not None)
    return "unmatched"


def unreadable_record(identifier):
    """A ledger row that nobody can read as a record: named once, no pass and no reject, and left out of what is asked of all
    the others (R28). The next start sets it aside (``record_recovery.set_aside``)."""
    name = str(identifier)
    if name not in _uninterpreted and len(_uninterpreted) < NAMED:
        _uninterpreted.add(name)
        logging.getLogger(__name__).warning("The decision record %s cannot be read; it counts as no pass and no reject", name)


ODD = (AttributeError, IndexError, KeyError, TypeError, ValueError)   # what a record of another form raises


def current_check(row, state):
    """The outcome of the two-person check of a person's decision that stands on an inspected photo (None: none is
    asked). ``agreed`` has two origins: the exact agreement of a second person, which the catalogue keeps, and since J5
    the goods of two people behind a settled pass, of which it knows nothing (``agreed_at``)."""
    try:
        outcome = _current_check(row, state)
    except ODD:
        outcome = uninterpreted(row)
    return uninterpreted(row) if outcome == "unmatched" else outcome


def legible(row):
    """Can what the present verdict of this record rests on be believed: its whole history and who gave the good that stands
    (``history_entries``, the one reader of an entry), and the sample it was assigned to? A person's reject rests on their
    word alone, whatever became of the sample (J3-12)."""
    return history_entries.legible(row) and (row.get("humanVerdict") == "NG" or not sample_unreadable(row))


def unusable(item):
    """Is a sample assignment there of which nothing can be counted? What a person decides on such a photo says so
    (``sampleUnreadable`` of its act)."""
    return item.get("fieldAssignment") is not None and not field_evidence.countable(field_evidence.assigned(item))


def rejected_unread(row):
    """Did a person reject this photo knowing that its sample assignment says nothing (``sampleUnreadable``)? Its record
    keeps what is left of it then (R468 ``carried.store_line``, R469 ``derive``), for the count of its rule and for nothing else: it holds up
    no training, no example and no proposal of a pass line, since no further decision could end that."""
    history = row.get("overrideHistory")
    return row.get("humanVerdict") == "NG" and isinstance(history, list) and any(
        isinstance(entry, dict) and isinstance(entry.get("act"), dict) and entry["act"].get("sampleUnreadable") is True
        for entry in history)


def sample_unreadable(row):
    """J3-12. Is the sample assignment of this record there, and does it not say what every version writes into one? Its
    pass is a re-check then (``unmatched``), and nobody's second word ends that, since it is no question of who agreed.
    The next decision a person gives on the photo ends it: the record gets its assignment again from the inspection, or
    none where the inspection has no whole one either (``derive``), and the two-person check of that decision runs as
    always. No other writer of the record ends it (J3-14). A reject ends it as well (``rejected_unread``)."""
    return (row.get("fieldAssignment") is not None and not field_evidence.complete(row["fieldAssignment"])
            and not rejected_unread(row))


def good_without_sample(row):
    """Did a person say good on this line record knowing that its sample assignment says nothing, with no photo kept that the
    good could rest on? It is their stored opinion and never a pass, and the record waits for nobody
    (``waiting_records.GOOD_WITHOUT_SAMPLE``, the same for a query). A reject and their own undo stay possible."""
    history = row.get("overrideHistory")
    last = history[-1] if isinstance(history, list) and history else None
    act = last.get("act") if isinstance(last, dict) else None
    return (row.get("source") == "api" and row.get("humanVerdict") == "OK" and sample_unreadable(row)
            and isinstance(act, dict) and act.get("sampleUnreadable") is True)


def line_sample_held(row):
    """Is this a line pass that every page shows as a re-check because its sample assignment says nothing? ``pass_stops`` says
    it where the record is shown; the numbers and the search ask it here (``counts_no_pass``)."""
    return row.get("source") == "api" and row.get("verdict") == "합격" and sample_unreadable(row)


# The same for a query over ``mes.decisions``: the same function for the history, and the twin of ``complete`` for the sample.
ILLEGIBLE = f"""({history_entries.UNREAD}
    or json_extract(body,'$.humanVerdict') is not 'NG' and {field_evidence.ODD_ASSIGNMENT})"""


def unmatched(row, state):
    """Is this the pass of an inspected photo that its own record cannot support: an entry of its history cannot be read
    (it could have been anything, a reject too), nobody signed the good that stands, its sample assignment says nothing
    (``sample_unreadable``), or the second person's word cannot be matched with the decision? It is no pass, with the
    two-person check on or off, until a person decides again: their decision writes the history and the assignment anew
    from the inspection (``photo_history``, ``derive``), and what could not be read is gone.
    ``state``: the project's catalogue state, or a function that reads it."""
    if row.get("source") not in ("run", "watch") or row.get("sorting") or row.get("verdict") not in ("합격", "OK"):
        return False
    return unsupported(row, state)


def unsupported(row, state):
    """The question of ``unmatched``, whatever the verdict of the record is now: does the ledger itself not let stand what
    people decided on this inspected photo? No good of such a record ends anybody's reject either (J4-1:
    ``carried.deleted_reject`` and ``carried.words_of``)."""
    if not legible(row):
        uninterpreted(row)
        return True
    if row.get("humanVerdict") != "OK":
        return False
    state = state() if callable(state) else state
    return current_check(row, state) == "unmatched" or unclear_answer(row, state) == record_recovery.UNMATCHED


# A person's pass on a photo about which a second person's answer is kept: the ones that ``held_by_answer`` is asked about, for
# a query over ``mes.decisions``. Its one parameter: ``review_claims.answered_photos`` as JSON.
ANSWERED = """(json_extract(body,'$.source') in ('run','watch') and json_extract(body,'$.humanVerdict')='OK'
    and mes.decisions.id in (select value from json_each(?)))"""


def _persons_pass(row):
    return (row.get("source") in ("run", "watch") and not row.get("sorting") and row.get("humanVerdict") == "OK"
            and row.get("verdict") not in ("재검", "REVIEW"))


def tells_a_pass(row):
    """Is this a person's pass whose whole history can be read? What it says about the photo is then all there is."""
    return _persons_pass(row) and legible(row)


_unmatched_seen = {}   # {project folder: (what the two files were, the answer)}


def _files_now(directory):
    return [at_rest.store_mark(directory / name) for name in (FILE, "catalog.sqlite")]


def unmatched_passes(project, state):
    """S100. The people's passes of this project that are held because their own record cannot be matched (``unmatched``), the
    newest first, for the operation status: ``{count, items}``, or None where there is none. Only what the review list has to
    look at (``waiting_records.photo_candidates``) and the trends call a person's pass is read, never the whole ledger nor a
    pass that only waits for its second person (``waiting_records.ONLY_WAITS``), and
    once for each state of the two files: the page asks every half minute. Nothing is said while the index is being made.
    Those of a deleted inspection are left out: nobody can decide them again."""
    from . import inspection, waiting_records

    directory = store.v2_dir(project)
    stamp = _files_now(directory)
    if (seen := _unmatched_seen.get(str(directory))) and seen[0] == stamp:
        return seen[1]
    deleted, items = inspection.deleted_run_ids(state), []
    with reading(directory) as db:
        if not waiting_records.photo_candidates(db, state, ()):   # the passes that wait for one person are no such ones
            return None
        answered = json.dumps(review_claims.answered_photos(state))
        for identifier, at, body in db.execute(
                f"""select d.id,d.at,d.body from temp.candidates c cross join mes.trend_facts f on f.id=c.id
                    cross join mes.decisions d on d.id=c.id where f.final='P' and f.human='OK'
                    and not {waiting_records.ONLY_WAITS}
                    and (? or {ILLEGIBLE.replace("body", "d.body")} or {ANSWERED.replace("body", "d.body").replace("mes.decisions.", "d.")})
                    order by d.at desc,d.id""",
                (answered, review_claims.checking(state), answered)):
            row = record_recovery.readable(body)
            if row is None or not unmatched(row, state):
                continue
            line = row.get("source") == "api"
            run = None if line else row.get("runId") or identifier.rpartition("-")[0]
            if run in deleted:
                continue
            photo, name = None if line else identifier.rpartition("-")[2], row.get("name")
            items.append(dict(decisionId=identifier, run=run, photoId=int(photo) if photo and photo.isdecimal() else None,
                              name=name if isinstance(name, str) else None, at=at))
    found = dict(count=len(items), items=items[:20]) if items else None
    _unmatched_seen[str(directory)] = stamp, found
    return found


def reject_agreed(row, state):
    """R220. Is this a person's pass on an inspected photo that somebody rejected before, where a second person had agreed
    with that reject and their defect opinion still counts (``verdicts`` rule 12)? The one who rejected first changed their
    own mind only. While the two-person check is on the pass waits for its second person anyway; switched off, nothing else
    asks. It ends as every defect opinion does: the second person says good, or two others have since.
    ``state``: the project's catalogue state, or a function that reads it."""
    return _persons_pass(row) and agreed_reject_left(row, state)


def agreed_reject_left(row, state):
    """The question of ``reject_agreed`` whatever stands on the inspected photo now, asked of its record alone. While the
    inspection can be read it says so itself (``carried.agreed_left``)."""
    history = row.get("overrideHistory")
    if not isinstance(history, list) or not any(isinstance(entry, dict) and entry.get("decision") == "NG" for entry in history):
        return False
    from . import opinions

    try:
        return opinions.agreed_reject_counts(_whole(row), (state() if callable(state) else state) or {})
    except ODD:
        uninterpreted(row)
        return True


def unclear_answer(row, state):
    """R239. Is there a kept answer to a decision of this photo that nobody can read or match with it, with the two-person
    check off? The reading is then the one with the check on, and so is the reason: the setting that is switched off makes no
    pass of a word that may have been against it. It ends as with the check on, once two people said good after it
    (``opinions.good_since_unclear``). None: no such answer, or the check is on and asks itself.
    ``state``: the project's catalogue state, or a function that reads it."""
    from . import opinions, pass_stops

    if not _persons_pass(row) or review_claims.checking(state := (state() if callable(state) else state) or {}):
        return None
    try:
        since = opinions.good_since_unclear(_whole(row), state)
        if since is None or len(since) >= 2:
            return None
        outcome = current_check(row, dict(state, secondCheckPercent=review_claims.ON))
    except ODD:
        uninterpreted(row)
        return record_recovery.UNMATCHED
    return {"pending": pass_stops.SECOND_PERSON, "unmatched": record_recovery.UNMATCHED}.get(outcome)


def held_by_answer(row, state):
    """What a second person answered, and the catalogue alone keeps, holds this person's pass: the reason, or None. Asked with
    the two-person check on or off (``reject_agreed``, ``unclear_answer``). For a sum or a search also what the author of a
    reject elsewhere has still to answer, or that holds it from outside (``held_now``): an exit that shows the record asks ``pass_stops`` for it."""
    from . import verdicts

    if not callable(state) and _persons_pass(row) and (
            elsewhere := ((state or {}).get(review_claims.HELD_PASSES) or {}).get(_whole(row)["decisionId"])):
        return elsewhere
    return verdicts.CONFLICT if reject_agreed(row, state) else unclear_answer(row, state)


def agreed_at(row, state):
    """When the second person agreed (``current_check``: agreed), as far as anybody noted it. Of a settled pass the moment
    the second of the two people stated their own good; otherwise the time of the stored agreement."""
    try:
        if settled_check(row, state) is not None:
            from . import opinions

            people, said = settled_goods(row, state), set()
            for good in opinions.reading(_whole(row), state).opinions:
                if good.person in people:
                    said.add(good.person)
                    if len(said) == 2:
                        return good.at
            return None
        event = checked_entry(row["overrideHistory"])
        return state["reviewResults"][f"second/inspection/{row['runId']}-{event['pid']}/{event['revision']}"]["at"]
    except ODD:
        uninterpreted(row)
        return None


def _current_check(row, state):
    # Do not look up a newer run decision. An agreement on a different revision must
    # neither endorse this row nor reveal its prediction during independent review.
    if row.get("source") == "api" or not (row.get("source") in ("run", "watch") or row.get("runId")):
        return None
    if not review_claims.checking(state) or row.get("decisionSourceRun") or row.get("carriedDecision"):
        return None
    if not legible(row):
        return "unmatched"
    run, pid = row.get("runId"), row.get("rowId")
    history = row.get("overrideHistory") or []
    last = history[-1] if history else None
    if isinstance(last, dict) and last.get("closureReason"):
        return None   # a closure is not sampled again
    if (outcome := settled_check(row, state)) is not None:
        return outcome
    if isinstance(last, dict) and last.get("event") == "settlement":
        return None   # a manager's settlement as reject stands at once
    last = checked_entry(history)
    if isinstance(last, dict) and last.get("event") == "settlement":
        return None   # the same settlement, which stands again or only now
    if (not run or not pid or not isinstance(last, dict) or last.get("pid") != pid
            or last.get("event") != "decision" or last.get("decision") != row["humanVerdict"]
            or not last.get("revision") or not last.get("actor") or not last.get("at")):
        return "unmatched"
    return review_claims.inspection_check_outcome(state, run, last)


def second_check_counts(project, state, percent=None):
    """How many recorded decisions wait for their second person, by ``current_check``. ``unreadable``: those whose
    original is gone, so the queue cannot offer them. ``added``: decisions that a change to ``percent`` would newly
    draw. ``lines``: line records that wait. A record that cannot be read is no pass with any setting: it is named in the
    log and the others are counted."""
    from . import inspection
    counts = dict(waiting=0, unreadable=0, added=0, lines=0)
    if not (store.v2_dir(project) / FILE).is_file():
        return counts
    changed = None if percent is None else dict(state, secondCheckPercent=percent)
    with connection(store.v2_dir(project)) as db:
        for identifier, raw in db.execute("""select id,body from (select id,body,case when json_valid(body) then body end as sound
                                             from mes.decisions) where sound is null
                                             or json_extract(sound,'$.humanVerdict') is not null
                                             or json_extract(sound,'$.lineSecondCheck.state')='pending'"""):
            try:
                row = json.loads(raw)
                if row.get("source") == "api":
                    counts["lines"] += (row.get("lineSecondCheck") or {}).get("state") == "pending"
                elif current_check(row, state) == "pending":
                    counts["waiting"] += 1
                    counts["unreadable"] += not store.file_there(inspection.home(project) / str(row["runId"]) / str(row["rowId"]))
                elif changed is not None and current_check(row, changed) == "pending":
                    counts["added"] += 1
            except ODD:
                uninterpreted(dict(decisionId=identifier))
    return counts


def opinion_basis(row, state):
    """Whether the first person's name and opinion were displayed to the account that gave the latest second opinion
    on the record, as stored with it (``access.unaware``); ``unknown`` for one stored before this was recorded; None
    without a second opinion. ``row``: the record as it is kept. An entry that ``history_entries`` does not take says
    nothing certain (``unknown``); the opinion on a photo is found by the place of the entry, which is its number."""
    history = row.get("overrideHistory") or []
    if row.get("source") == "api":
        for place, event in reversed([*enumerate(history, 1)]):
            if isinstance(event, dict) and event.get("secondCheck") in ("agreed", "disagreed"):
                return review_claims.basis_of(event) if history_entries.of_line(event, place) else "unknown"
        return None
    run, _, photo = row["decisionId"].rpartition("-")
    return review_claims.photo_basis(state, run, photo, len(history))


def settled_check(row, state):
    """J5: a person's pass on a photo whose history holds a manager's settlement that nobody took back is checked by
    who stands behind it, not by one exact revision: ``agreed`` once two different identified people's own stated goods
    stand (the settlement is the manager's one good; a dispute, an undo and an agreement without its own verdict are
    none, and a person whose last action is an undo has no standing good), ``pending`` before. None: not such a pass
    (no settlement stands, or the record is no pass). The whole history is needed: a record given with its last entry
    only (``decision_summary``) is read again in full there."""
    return _settled(row, state)[0]


def settled_goods(row, state):
    """The people whose own good stands on such a settled pass (``settled_check``), or an empty set."""
    return _settled(row, state)[1]


def _settled(row, state):
    """``opinions.settled`` of a person's pass on a record whose history holds a settlement, else ``(None, set())``."""
    history = row.get("overrideHistory") or []
    if (row.get("humanVerdict") != "OK" or row.get("sorting")
            or not any(isinstance(entry, dict) and entry.get("event") == "settlement" for entry in history)):
        return None, set()
    from . import opinions

    try:
        return opinions.settled_reading(_whole(row), state)
    except ODD:
        return uninterpreted(row), set()


def _whole(row):
    return dict(row, decisionId=row.get("decisionId") or f"{row.get('runId')}-{row.get('rowId')}")


SECOND_CHECK_PENDING = "second_check_pending"


def unconfirmed_pass(source, run, identifier, prior, carried, latest, human, state):
    """A run's pass (from the fields of a ledger record) that waits for its second person."""
    photo = identifier.rpartition("-")[2] if isinstance(identifier, str) else ""
    if source not in ("run", "watch") or not photo.isdecimal():
        return False
    row = dict(source=source, runId=run or identifier.rpartition("-")[0], rowId=int(photo), decisionSourceRun=prior,
               carriedDecision=carried, overrideHistory=[latest] if latest else [], humanVerdict=human,
               **{history_entries.LAST_ONLY: True})
    return current_check(row, state) in review_claims.UNCONFIRMED


def _cannot_be_matched(row, state):
    return [record_recovery.UNMATCHED] if unmatched(row, state) else None


def _somebody_differs(row, state):
    """R116: the start could not enter yet what an earlier version kept beside the history (``opinions.different``)."""
    from . import opinions, verdicts

    if row.get("humanVerdict") and not (row["humanVerdict"] == "NG" and not row.get("sorting")) and row.get("verdict") not in (
            "재검", "REVIEW") and opinions.not_entered(row, state() if callable(state) else state):
        return [verdicts.CONFLICT]


def _waits_for_second_person(row, state):
    if (row.get("source") in ("run", "watch") and row.get("humanVerdict") == "OK"
            and row.get("verdict") not in ("재검", "REVIEW")
            and current_check(row, state() if callable(state) else state) in review_claims.UNCONFIRMED):
        return [SECOND_CHECK_PENDING]


def _answer_holds(row, state):
    return [reason] if (reason := held_by_answer(row, state)) else None


def _line_says_otherwise(row, state):
    """A stored line pass is derived again by ``verdicts.line``, the derivation a resend is answered by
    (``line_inference.current_answer`` stores what it gives). The counts read the stored result of it."""
    from . import verdicts

    if row.get("source") == "api" and row.get("verdict") == "합격":
        standing = verdicts.line(row)
        return None if standing["verdict"] == "합격" else list(standing["reasons"])


def _line_is_closed(row, state):
    """The entry ``line_offered`` of ``pass_stops.CONDITIONS`` for the lists and the counts: a pass that a person gave a line
    record is held by nothing else there."""
    if row.get("source") == "api" and row.get("verdict") in stored_values.PASS and not release_gate.line():
        return [release_gate.LINE_CODE]


# Each: (row, state) -> the reasons why a stored pass is none now, or None. ``state``: the project's catalogue state,
# or a function that reads it. A condition on the model's own passes also has to be asked by the outputs that pick
# their candidates in SQL (``operation_trends``: ``human='OK'`` or a history that is ``ILLEGIBLE``) and by
# ``decision_summary``. If a line answer changes here, in verdicts.line or in stored_values.record,
# raise operation_trends.LOOKUP_REVISION to rebuild the kept pass candidates.
PASS_CONDITIONS = (_cannot_be_matched, _somebody_differs, _waits_for_second_person, _answer_holds, _line_says_otherwise,
                   _line_is_closed)


def pass_held(row, state):
    """Why a stored ledger record that says pass is none now (a list of reasons, which can be empty), or None."""
    if row.get("verdict") in ("합격", "OK") and (read := stored_values.record(row))["verdict"] not in ("합격", "OK"):
        return read["reasons"]
    return next((reasons for condition in PASS_CONDITIONS if (reasons := condition(row, state)) is not None), None)


def counts_no_pass(row, state):
    """``pass_held`` for the numbers and the search, which do not ask ``pass_stops``."""
    return pass_held(row, state) is not None or line_sample_held(row)


def show_verdict(row, state):
    """Turn a stored ledger record into the one that is shown, in place. The one conversion of every listing,
    search, export and notice (``pass_held`` is the same rule as a question).

    ``state`` is the project's catalogue state, or a function that reads it when a record needs it."""
    from . import verdicts

    stored = row.get("verdict")
    row.update(stored_values.record(row))
    _stands_now(row, state, stored)
    if row.get("reasons") == ["changed_evidence"] and _people_differ(row):
        row["reasons"] = ["changed_evidence", verdicts.DISPUTED]   # an earlier version kept no reason with it
    if verdicts.capture_unproven(row):
        _good_is_an_opinion(row)
    return row


def _people_differ(row):
    from . import opinions

    try:
        return row.get("source") in ("run", "watch") and opinions.disputed(row)
    except ODD:
        return False   # a history nobody can read names no reason


def _good_is_an_opinion(row):
    """A person's good on a photo that is not proven to show its part leaves the server as their opinion, not as a
    verdict of the part (``opinion`` in place of ``decision``). Only this copy says so: the ledger keeps the act."""
    if row.get("humanVerdict") == "OK":
        row["humanVerdict"] = None
    if isinstance(row.get("overrideHistory"), list):
        row["overrideHistory"] = [_opinions(entry) for entry in row["overrideHistory"]]
    if row.get("lineSecondCheck"):
        row["lineSecondCheck"] = _opinions(row["lineSecondCheck"])


def _stands_now(row, state, stored):
    """``stored``: the verdict in the record. ``stored_values.record`` already says reject for a first answer of reject."""
    from . import pass_stops, verdicts

    row.pop("secondCheck", None)
    if verdicts.rejected_first(row) and stored != "불합격" and stored_values.UNREADABLE not in row["reasons"]:
        # A first answer of reject stays one (``verdicts`` rule 9), also on a record an earlier version changed
        # and that was not derived again yet.
        out = verdicts.line(row)
        row.update(verdict=out["verdict"], reasons=out["reasons"], humanVerdict=out["humanVerdict"])
        row.pop("lineSecondCheck", None)
        return row
    if (row.get("source") in ("run", "watch") and row.get("humanVerdict")
            and row.get("verdict") not in ("재검", "REVIEW")):
        state = state() if callable(state) else state
        if outcome := current_check(row, state):
            row["secondCheck"] = outcome
    elif row.get("source") == "api" and (row.get("lineSecondCheck") or {}).get("state") in (
            "pending", "agreed", "disagreed"):
        # A line photo carries its own second confirmation (line_inference.confirm_line).
        row["secondCheck"] = row["lineSecondCheck"]["state"]
    row.pop(pass_stops.RECORDED, None)
    if (reasons := pass_held(row, state)) is not None:
        pass_stops.put(row, True)
        row["reasons"] = reasons
    return row


def needs_second_check(row, state):
    """A run's direct verdict is still provisional until the required second reviewer agrees (``awaits_second``), or until
    a person decides again (``unmatched``), or while a second person's answer holds the pass (``held_by_answer``). A caller that
    says which of them it is, or names the photo, asks ``awaits_second`` and ``sample_unreadable``."""
    return unmatched(row, state) or awaits_second(row, state) or bool(held_by_answer(row, state))


def awaits_second(row, state):
    """Is the word of a second person missing? Asked of what people said alone, not of the sample assignment."""
    return current_check(dict(row, fieldAssignment=None), state) not in (None, "agreed")


def audit_pending(row):
    return (row.get("humanVerdict") not in ("OK", "NG") or row.get("verdict") in ("재검", "REVIEW")
            or row.get("secondCheck") not in (None, "agreed")
            or bool(row.get("decisionSourceRun") or row.get("carriedDecision")))


def undecided_sample(row):
    """Was this photo drawn to be judged without the answer of the model, and is that judgement still to come? THE ONE ANSWER
    for every reader and every place that shows a photo or a map of its picture: until then nobody is given what the model
    said. ``row``: a record of the ledger as it is shown. ``inspection.undecided_samples`` asks it of an inspection's photos."""
    return (field_evidence.audited(row) and not field_evidence.assigned(row).get("withdrawn") and audit_pending(row))


SAMPLE_ANSWER = frozenset(("wouldPass", "photoScore", "rejected"))   # what a sample assignment says of the model's answer


def hide_pending_prediction(row):
    """Redact only the loaded response. The authoritative ledger is needed for audit and recalculation."""
    row["fieldAssignment"] = {k: v for k, v in row["fieldAssignment"].items()
                              if k not in SAMPLE_ANSWER}
    for key in ("modelVerdict", "modelWouldPass", "wouldPass", "prediction", "defectScore", "score",
                "fieldPhotoScore", "alignment", "upright", "initialReasons"):
        row.pop(key, None)
    row.update(regions=[], regionDecisions=[])


def unanswered_regions(regions, reader):
    """The marked areas without the answers of anybody but ``reader``. The areas themselves are the model's."""
    return [region if region.get("reviewer") == reader else
            {**{key: value for key, value in region.items() if key not in ("sourcePhotoId", "viaAssistant")},
             "decision": None, "sourceRun": None, "reviewer": None, "reviewedAt": None,
             **{key: False for key in ("defectStands", "ownDefect") if key in region}} for region in regions or []]


def part_check(history, photo=None):
    """Who checked the part itself instead of the photo, for the decision that stands after ``history``: the one
    the photo names (``reviewer``, ``reviewedAt``), or for a line record its last entry. An undo can leave an
    earlier decision standing; its basis is then the one to show. The history of a line record is given as it is kept: of
    a last entry that ``history_entries`` does not take, nobody can say what stands after it."""
    last = history[-1] if history else None
    if photo is not None:
        stands = dict(actor=photo.get("reviewer"), at=photo.get("reviewedAt")) if photo.get("decision") else None
    elif history_entries.of_line(last, len(history or [])):
        stands = last.get("restored")
    else:
        return None
    if photo is not None or stands:
        last = next((e for e in reversed(history or []) if stands and isinstance(e, dict) and e.get("partChecked")
                     and (e.get("actor"), e.get("at")) == (stands.get("actor"), stands.get("at"))), None)
    if isinstance(last, dict) and last.get("partChecked") and isinstance(last.get("note"), str):
        return dict(by=last.get("actor"), at=last.get("at"), note=last["note"])
    return None


def kept_part_check(value):
    """The part check that a photo's record keeps (``derive``), as every screen and file can show it. A value without its
    text is none, and a name or a time that is no text is not known: one damaged record takes no list from the others."""
    if not isinstance(value, dict) or not isinstance(value.get("note"), str):
        return None
    return dict({key: value[key] if isinstance(value.get(key), str) else None for key in ("by", "at")}, note=value["note"])


def photo_part_checks(db, photos):
    """The same for inspected photos read from their own run: ``{photo: {by, at, note}}``."""
    if not photos or not db.execute(
            "select 1 from main.sqlite_master where name='decision_actions' and type='table'").fetchone():
        return {}
    marks = ",".join("?" for _ in photos)
    histories = {}
    for pid, actor, at, event, note in db.execute(f"""select d.pid, d.actor, d.at, d.event, json_extract(a.body,'$.note')
            from main.decision_actions a join main.decisions d on d.pid=a.pid and d.revision=a.revision
            where a.pid in ({marks}) and case when json_valid(a.body) then json_extract(a.body,'$.partChecked') end
            order by d.revision""", list(photos)):
        histories.setdefault(pid, []).append(dict(actor=actor, at=at, event=event, partChecked=True, note=note))
    found = {pid: part_check(history, photos[pid]) for pid, history in histories.items()}
    return {pid: checked for pid, checked in found.items() if checked}


def through_assistant(db, photos=None):
    """The actions of a run (on ``photos`` only) that a person gave on a card of the assistant: ``{(photo, revision)}``."""
    if not db.execute("select 1 from main.sqlite_master where name='decision_actions' and type='table'").fetchone():
        return set()
    only = "" if photos is None else "pid in (select value from json_each(?)) and "
    return {tuple(row) for row in db.execute(f"""select pid, revision from main.decision_actions
        where {only} case when json_valid(body) then json_extract(body,'$.viaAssistant') end""",
        () if photos is None else (json.dumps(list(photos)),))}


def decided_through_assistant(db, photos=None):
    """The photos whose decision that stands was given so. The photo names its author and time, as its entry does."""
    given = through_assistant(db, photos)
    if not given:
        return set()
    return {pid for pid, revision in db.execute("""select d.pid, d.revision from main.decisions d join main.photos p
        on p.id=d.pid and p.decision is not null and p.reviewer=d.actor and p.reviewedAt=d.at
        where d.pid in (select value from json_each(?))""", (json.dumps([pid for pid, _ in given]),)) if (pid, revision) in given}


def with_assistant(name, through):
    return f"{name} (도우미 승인)" if name and through else name


def hidden_review(row, state, reader):
    """Does this record wait for a second person who may be ``reader`` (``access.blind_reader``)? What the first
    person said is kept from them; its current verdict is not."""
    if not reader or not state.get("secondCheckBlind", True) or row.get("sorting"):
        return False
    if row.get("source") == "api":
        check = row.get("lineSecondCheck") or {}
        return check.get("state") == "pending" and check.get("first") != reader
    # The person whose decision waits is the one who made the decision that stands (``checked_entry``): after an
    # undo that is not the undo's author.
    if row.get("humanVerdict"):
        said = checked_entry(row.get("overrideHistory") or [])
        return (review_claims.withheld(current_check(row, state), row["humanVerdict"])
                and (said.get("actor") if isinstance(said, dict) else None) != reader)
    return _ended_unmatched(row, state, reader)


# Why a comparison ends a pass: it cannot be matched, or the stored result it was given on cannot be read.
NOT_MATCHED = (record_recovery.UNMATCHED, record_recovery.BEHIND, stored_values.UNREADABLE)


def _names(row, reasons):
    return any(code in reasons for code in stored_values.reason_codes(row.get("reasons")))


def _ended_unmatched(row, state, reader):
    """The same pass after a comparison found that it cannot be matched and ended it: the photo waits for a decision, and
    the history beside it still says who passed it."""
    return (row.get("source") in ("run", "watch") and review_claims.checking(state) and _names(row, NOT_MATCHED)
            and _passed_by_another(row.get("overrideHistory"), reader))


def _passed_by_another(history, reader):
    said = next((entry for entry in reversed(history or []) if isinstance(entry, dict) and entry.get("decision") == "OK"), None)
    return said is not None and said.get("actor") != reader


def ended_unmatched(db, state, reader, reasons):
    """The same question of photos of an inspection (``db``), whose rows have lost the pass: ``reasons`` is what each of them
    waits for (``returnedFor``). That it had been a pass is then what the first person said, and is not told to ``reader``."""
    odd = [pid for pid, reason in reasons.items() if reason in NOT_MATCHED]
    if not odd or not reader or not state.get("secondCheckBlind", True) or not review_claims.checking(state) or not db.execute(
            "select 1 from main.sqlite_master where name='decisions' and type='table'").fetchone():
        return set()
    histories = {}
    for pid, decision, actor in db.execute("""select pid,decision,actor from main.decisions
            where pid in (select value from json_each(?)) order by pid,revision""", (json.dumps(odd),)):
        histories.setdefault(pid, []).append(dict(decision=decision, actor=actor))
    return {pid for pid, history in histories.items() if _passed_by_another(history, reader)}


def _ends_with_the_second(directory, row, state):
    """Does the answer of a second person end what this record waits for? The inspection is asked as well: until a comparison
    the record is whole and knows nothing of an action there that nobody can read. A file that somebody else holds is
    never waited for under the ledger cursor: the reader gets the general sentence then."""
    if row.get("source") == "api" or current_check(row, state) != "pending":
        return row.get("source") == "api"
    run, pid = row.get("runId"), row.get("rowId")
    root = directory / "inspections" / run if isinstance(run, str) and re.fullmatch("[a-f0-9]{32}", run) else None
    if root is None or type(pid) is not int or root.is_symlink() or os.path.islink(root / "run.sqlite") or not store.run_file(root):
        return True
    try:
        with closing(read_form.open_file(root / "run.sqlite", timeout=0)) as db:
            db.row_factory = sqlite3.Row
            return (pid, "unmatched") not in list(review_claims.inspection_check_outcomes(db, state, run, [pid]))
    except (*ODD, sqlite3.Error):
        return True


def require_unmasked_document(project, state, reader):
    """A report names who decided what and when, and cannot be redacted after it was issued. Figures are open to
    every reader. A record that cannot be read may be one that waits: it is no reason to hand the report out."""
    directory = store.v2_dir(project)
    if not (directory / FILE).is_file():
        return
    with connection(directory) as db:
        for (raw,) in db.execute(f"""select body from (select case when json_valid(body) then body end as body from mes.decisions)
                where body is null or json_extract(body,'$.lineSecondCheck.state')='pending'
                or (? and (json_extract(body,'$.humanVerdict') is not null or
                    {stored_values.reason_sql(contains=",".join("?" for _ in NOT_MATCHED))}))""",
                (review_claims.checking(state), *NOT_MATCHED)):
            if raw is None:
                raise ApiV2Error(403, "decision_unreadable", "읽을 수 없는 판정 기록이 있어 두 사람 확인을 기다리는 판정이 들어 "
                                 "있는지 확인할 수 없습니다. 보고서는 프로젝트 담당자에게 요청하십시오.")
            if hidden_review(row := json.loads(raw), state, reader):
                # One that cannot be matched ends with a new decision, not with a second person's.
                raise ApiV2Error(403, "blind_second_check", "두 사람 확인이 끝나면 조회할 수 있습니다." if _ends_with_the_second(directory, row, state) else
                                 "두 사람 확인을 대조할 수 없는 판정이 있습니다. 그 사진을 다시 판정한 뒤 조회하거나 프로젝트 담당자에게 요청하십시오.")


# What a record keeps once somebody acted on it: it tells a possible second person what was said, or that something was.
SAID_FIRST = ("partCheck", "lineSecondCheck", "secondCheck", "secondOpinionBasis", "carriedDecision", "recordedVerdict",
              "regionHistory", "saidPass", "fieldReviewPolicy", "fieldOpenedAt", "driftReviewHeld", "initialVerdict",
              "initialReasons", "initialCarriedDecision", "legacyState", "changedAfterFirstReply")
# What the record keeps for the server's own later questions.
OWN_FACTS = ("passBasis", "pixels", "saidPass", "modelReason", "reasonBefore", "intake", opinions.KEPT)


def _stops(project, rows, modes, moment=None):
    """``{decision: stop}`` of the stored passes that are none now (``pass_stops``). Asked of the records as they are
    kept, before anything in them is changed for the reader. ``moment``: the rows leave as a file (``leaving``)."""
    from . import pass_stops

    directory, found = store.v2_dir(project), {}
    passes = []
    for row in rows:
        row.pop(pass_stops.FIELD, None)
        restore_sorting(row, directory, modes)
        if row.get("verdict") in stored_values.PASS and not row.get("sorting"):
            passes.append(row)
    if not passes:
        return found
    state = moment.state if moment else store.metadata(project)[0]
    with nullcontext(moment.ledger) if moment else connection(directory) as db:
        stops = moment.stops if moment else pass_stops.Stops(project, state, db)
        with stops.originals():
            for row in passes:
                if pass_held(row, state) is None and (code := stops.reason(row)):
                    found[row["decisionId"]] = pass_stops.shown(code, row.get("fieldAssignment"))
    return found


def _sample_shown(row, assignment):
    """A sample assignment that says nothing, or that was taken back, is shown as none. ``assignment``: as the record holds
    it (``assigned``), read before anything of it is hidden from the reader (``hide_pending_prediction``)."""
    if row.get("fieldAssignment") is not None and (not assignment or assignment.get("withdrawn")):
        row["fieldAssignment"] = None


def _before_the_pass(row, entries, state, reader):
    """The history that a photo had before the pass that waits, as an undecided one shows its own: as many entries as the
    number of the photo's last action for this reader says (``review_claims.shown_number``)."""
    if row.get("source") == "api" or not all(
            isinstance(entry, dict) and type(entry.get("revision")) is int for entry in entries):
        return []
    run, _, pid = str(row.get("decisionId")).rpartition("-")
    said = [(entry["revision"], entry.get("decision"), entry.get("actor") == reader) for entry in entries
            if not review_claims.untold(entry.get("decision"), entry.get("previous", ""), entry.get("actor") == reader)]
    number = review_claims.shown_number(said, said[-1][0], review_claims.numbers_shown(state, run, pid, reader)) if said else 0
    kept = [entry for entry in entries if entry["revision"] <= number]
    if kept and kept[-1].get("decision") is not None:
        # A decision that they knew and that is none any more. While it stood they read that there was one and not whose
        # (a reject that waits for its second person), so it is not said now either.
        return [{"revision": entry["revision"]} for entry in kept[:-1]] + [{"revision": number}]
    return kept


def _held_now(row, stop, good=False):
    """A shown record with its current verdict: re-check and the reason of ``stop``, when there is one. ``good``: nobody is
    asked any more (``good_without_sample``), and the page says so."""
    from . import pass_stops
    from .decision_reasons import GOOD_WITHOUT_SAMPLE

    if stop and good and stop["code"] == pass_stops.UNMATCHED:
        stop = dict(stop, message=GOOD_WITHOUT_SAMPLE)
    if stop:
        pass_stops.put(row, stop)
        row.update({"reasons": [stop["code"]], pass_stops.FIELD: stop})
    row["reasonDetails"] = [stop] if stop else reason_details(row.get("reasons", []), row.get("fieldAssignment"), row)
    return row


def passes_for_everybody(project, state, db, record):
    """Is this line record a pass for every reader at this moment? The stored word alone does not say it."""
    from . import pass_stops

    return (record.get("verdict") == "합격" and pass_held(record, state) is None
            and pass_stops.Stops(project, state, db).reason(record) is None)


def stands_now(project, state, db, record):
    """A line record as it now stands, for the person who has just decided it: the verdict every list shows. A copy."""
    from . import pass_stops

    stop = pass_stops.shown(pass_stops.Stops(project, state, db).reason(record), record.get("fieldAssignment"))
    row = stored_values.record(record)
    good = good_without_sample(row)
    _sample_shown(row, field_evidence.assigned(row))
    return _held_now(row, stop, good)


def decision_answer(request, project, read, limit, format, *, shown=None, opened=None):
    """The page, or the file, of the records that ``read(ledger)`` gives, each with its text as the ledger keeps it.
    ``shown``: what a page adds to them. A file is complete, and compared once more with those texts, before its first
    byte is sent. Only this function reads, so nothing of a file is read before the moment it is compared with.
    ``opened``: how a page gets the ledger, where ``reading`` is not enough."""
    if format == "json":
        with (opened or reading)(store.v2_dir(project)) as db:
            rows = [row for row, _ in read(db)]
        if shown:
            shown(rows)
        return decision_response(request, project, rows, limit, format)
    with leaving.moment(project) as moment:
        rows = moment.of_records(read, limit)
        response = decision_response(request, project, rows, limit, format, moment)
        if not moment.holds():
            raise leaving.Changed
        return response


def decision_response(request, project, rows, limit, format, moment=None):
    """Use the same page and display policy for browsing, searching and downloading."""
    from . import pass_stops

    more = len(rows) > limit
    rows = rows[:limit]
    from .operation_trends import initial_verdict

    zone = display_zone(request)
    model_names = {}
    modes = {}
    rows = [stored_values.record(row) for row in rows]
    reader = getattr(request.state, "review_reader", None)
    blind = getattr(request.state, "blind_reader", None)
    review_state = store.metadata(project)[0] if rows else None    # once for the whole answer
    stops = _stops(project, rows, modes, moment)
    from .inspection import deleted_run_ids

    deleted = deleted_run_ids(review_state) if rows else ()
    for row in rows:
        row.pop("inspectionDeleted", None)   # what the project says now, never what a record holds
        if row.get("source") != "api" and (row.get("runId") or str(row.get("decisionId")).rpartition("-")[0]) in deleted:
            row["inspectionDeleted"] = True
        if blind:
            neutral_record(row)
        ended = pass_stops.ended(row)   # asked of the record as it is kept: ``show_verdict`` changes its history
        row["overrideHistory"] = shown_history(row.get("overrideHistory"))   # one damaged record takes no list from the others
        # Both of the entries as they are kept, like ``ended``.
        basis = opinion_basis(row, review_state)
        checked = part_check(row["overrideHistory"]) if row.get("source") == "api" else kept_part_check(row.get("partCheck"))
        show_verdict(row, review_state)
        if ended and row.get("verdict") == "재검":   # the same for every reader; left out below where a second person is asked
            row[pass_stops.RECORDED] = "합격"
        before = [row["modelReason"]] if row.get("modelReason") else row.get("initialReasons") or []
        row_reasons = row.get("initialReasons") or []
        row.pop("firstAnswer", None)   # what this answer says, never what a record holds
        # Asked of the record as it is kept, and of a page only: a file has the fields it always had.
        first = (dict(verdict=initial_verdict(row), reasonDetails=reason_details(before, row.get("fieldAssignment"), row))
                 if format == "json" and row.get("overrideHistory") and not row.get("sorting") else None)
        for key in OWN_FACTS:
            row.pop(key, None)
        row.pop("partCheck", None)
        if checked:
            row["partCheck"] = checked
        if basis:
            row["secondOpinionBasis"] = basis
        if reader:
            for event in row.get("overrideHistory") or []:
                if isinstance(event, dict):
                    event.pop("visibleMs", None)
                    event.pop("seen", None)
        if blind and hidden_review(row, review_state, blind):
            # The verdict is the one every reader gets. What the first person said is left out, and so is the sign that
            # they said something (only a pass waits): the reason is the one from before, and the history is empty as on
            # a record nobody decided (R6-29). A reject is everybody's verdict: its history says how many entries it has.
            entries = row.get("overrideHistory") or []
            row.update(humanVerdict=None, overrideHistory=[{"revision": index + 1} for index in range(len(entries))])
            if row.get("verdict") == "재검":
                # That the record cannot be matched names nobody: the photo says it to everybody too. Which of its entries
                # this reader knew nobody can say then, so there are none.
                if _names(row, NOT_MATCHED):
                    row["overrideHistory"] = []
                else:
                    row.update(reasons=list(before), overrideHistory=_before_the_pass(row, entries, review_state, blind))
            if row.get("regionDecisions"):
                row["regionDecisions"] = unanswered_regions(row["regionDecisions"], blind)
            # The keys too are those of a record nobody decided. That of an inspected photo has its first answer and an
            # empty ``carriedDecision``; for a line see below.
            kept = () if row.get("source") == "api" or row.get("verdict") != "재검" else ("carriedDecision", "initialVerdict")
            for key in SAID_FIRST:
                if key not in kept:
                    row.pop(key, None)
            if kept:
                row["carriedDecision"] = None
            if row.get("source") == "api" or row.get("verdict") != "재검" or not row["overrideHistory"]:
                first = None   # (a photo with a history that they know has one, as where nobody passed it since)
            elif first:   # with the reason that a photo has which nobody has passed since
                first["reasonDetails"] = reason_details(row_reasons, row.get("fieldAssignment"), row)
        if first and not undecided_sample(row):
            row["firstAnswer"] = first
        if blind and row.get("source") == "api":
            # A line writes the first of the two only once somebody acted, and the second is empty until then. Every record
            # has the one and none has the other empty, at the same places: they tell nothing.
            row["humanVerdict"] = row.pop("humanVerdict", None)
            if not row.get("carriedDecision"):
                row.pop("carriedDecision", None)
        assignment = field_evidence.assigned(row)
        if undecided_sample(row):
            hide_pending_prediction(row)
        good = good_without_sample(row)
        _sample_shown(row, assignment)
        _held_now(row, stops.get(row["decisionId"]) if row.get("verdict") in stored_values.PASS else None, good)
        model_id = row.get("modelId")  # a record of an earlier version may have none, and empty fields are dropped above
        if row.get("modelDisplayName"):
            row["modelDisplayName"] = saved_model_name(row["modelDisplayName"], row.get("modelVersion"), zone)
        else:
            if model_id not in model_names:
                try:
                    model_names[model_id] = model_reference(project, model_id, zone=zone)
                except ApiV2Error:
                    model_names[model_id] = "학습 모델"
            row["modelDisplayName"] = model_names[model_id]
    cursor = rows[-1]["decisionId"] if more else None
    rows = [release_answers.record(row) for row in rows]
    if format == "json":
        return dict(items=rows,nextCursor=cursor)
    headers = {"X-Next-Cursor": cursor or "", "X-Record-Count": str(len(rows))}
    if format == "jsonl":
        return Response("".join(json.dumps(row,ensure_ascii=False)+"\n" for row in rows),
                        media_type="application/x-ndjson", headers=headers)
    out = io.StringIO(newline="")
    # 공개판의 26열은 순서와 제목을 유지한다. 시간대를 명시한 시각 등 새 열은 그 뒤에 붙인다.
    columns = ("decisionId","time","project","source","modelDisplayName","modelNumber","modelVersion","policyVersion",
               "policy","photoHash","name","verdict","reasons","regions","overrideHistory","regionDecisions",
               "decisionSourceRun","publication","discovery","reasonDetails","passRule","exceptionReason","trial","secondCheck","partId","modelId",
               "recordedVerdict","secondOpinionBasis","handoutStop","partCheck","inspectionDeleted","time","modelVersion")
    from .report_tables import PASS_RULE_LABELS, label, local_timestamp
    from .display_names import zone_label

    writer = csv.writer(out)
    shown = zone_label(zone)
    writer.writerow(("판정 번호", "시각", "프로젝트", "출처", "모델", "모델 번호", "모델 생성 시각",
                     "판정 기준 버전", "판정 기준", "사진 해시", "사진", "판정", "사유",
                     "영역", "판정 변경 이력", "영역 판정", "이전 검사 번호",
                     "게시", "검사 설정", "사유 상세", "자동 합격 기준", "자동 합격 예외 사유", "검사 구분", "두 사람 확인", "부품 번호", "모델 식별자(지원용)",
                     pass_stops.RECORDED_HEADING, "첫 확인자의 이름과 의견 표시 여부", pass_stops.Stops(project, None, None).heading,
                     "부품 직접 확인", "삭제한 검사", f"시각({shown})", f"모델 생성 시각({shown})"))
    for row in rows:
        values = []
        for col in columns:
            val = row.get(col)
            if col == "modelNumber":
                val = model_number(row.get("modelId"))
            elif col in ("passRule", "exceptionReason"):
                criterion = stored_values.pass_criterion(row.get("policy")) or {}
                val = PASS_RULE_LABELS.get(criterion.get("rule")) if col == "passRule" else criterion.get("reason")
            elif col in ("time", "modelVersion"):
                val = local_timestamp(val, zone)
            elif col == "source":
                val = {"api": "라인 판정", "watch": "실시간 검사", "run": "폴더 검사"}.get(val, val)
            elif col == "trial":
                val = TRIAL_NOTICE if val else ""
            elif col == "inspectionDeleted":
                val = "삭제한 검사의 기록" if val else ""
            elif col == "secondCheck":
                val = review_claims.CHECK_LABELS.get(val, "")
            elif col == "secondOpinionBasis":
                val = review_claims.BASIS_LABELS.get(val, "")
            elif col == "handoutStop":
                val = (val or {}).get("message", "")
            elif col == "partCheck":
                val = (f"{val['note']} ({val.get('by') or ''} · {local_timestamp(val.get('at'), zone)})"
                       if val else "")
            elif col in ("verdict", "recordedVerdict"):
                val = label(val) if val else val
            elif col in ("reasons", "reasonDetails"):
                val = " / ".join(detail["message"] for detail in row["reasonDetails"])
            if isinstance(val,(dict,list)):
                val = json.dumps(val,ensure_ascii=False)
            from .report_files import spreadsheet_text
            val = spreadsheet_text(val)
            values.append(val)
        writer.writerow(values)
    return Response(out.getvalue().encode("utf-8-sig"), media_type="text/csv", headers=headers)


class Destination(BaseModel):
    url: HttpUrl | None


class WebhookConfigured(BaseModel):
    enabled: bool
    secret: str | None = None


class DeliveryAttempt(BaseModel):
    deliveryId: int
    type: str | None = None
    attemptedAt: str
    attempt: int
    status: int | None
    error: str | None


class WebhookState(BaseModel):
    configuredBy: str | None = None
    enabled: bool
    url: str | None
    # A restore could not bring the receiver back: notices are kept, not sent, until it is registered again.
    reentryRequired: bool = False
    pendingCount: int
    failedCount: int | None = 0
    attempts: list[DeliveryAttempt]


class DeliveryQueued(BaseModel):
    deliveryId: int


HOOK_REVISION = "X-Modu-Webhook-Revision"
QUEUE_REVISION = "X-Modu-Queue-Revision"


def held_after_restore(db):
    """A restored project had a receiver whose address and secret stay out of every backup (team_restore)."""
    return db.execute("select 1 from mes.hook where url is null").fetchone() is not None


def queue_state(db, *, mail=False, pending_only=False, allow_unknown=False):
    """Bind confirmation to the pending deliveries, independent of retry timing or signing keys."""
    digest = hashlib.sha256()

    def add(statement):
        count = 0
        for (delivery,) in db.execute(statement):
            count += 1
            digest.update(delivery.to_bytes(8, "big", signed=True))
        digest.update(count.to_bytes(8, "big"))
        return count

    pending = add("select id from mes.mail_outbox order by id" if mail else "select id from mes.outbox order by id")
    if pending_only:
        # Switching off does not change the failed alerts. Still bind every
        # pending delivery, even when the archive of failed alerts is damaged.
        return pending, None, "pending-" + digest.hexdigest()
    partial = digest.hexdigest() if allow_unknown else None
    try:
        failed = add("select id from mes.mail_failed order by id" if mail else "select id from mes.failed_alerts order by id")
    except sqlite3.DatabaseError as exc:
        if not allow_unknown or getattr(exc, "sqlite_errorcode", 0) & 255 != sqlite3.SQLITE_CORRUPT:
            raise
        db.rollback()
        return pending, None, "pending-" + partial
    if mail:
        # A partial receipt reduces who will be retried without moving the notice out of the queue.
        for oid, accepted in db.execute("""select outbox_id,count(*) from mes.mail_accepted
                                           group by outbox_id order by outbox_id"""):
            digest.update(oid.to_bytes(8, "big", signed=True))
            digest.update(accepted.to_bytes(8, "big"))
    return pending, failed, digest.hexdigest()


def check_queue(db, request, *, mail=False, disconnect=False):
    expected = request.headers.get(QUEUE_REVISION)
    partial = disconnect and expected and expected.startswith("pending-")
    if expected is not None and expected != queue_state(db, mail=mail, pending_only=partial)[2]:
        raise ApiV2Error(412, "delivery_queue_changed",
                         "전송 대기 내역이 바뀌어 설정을 변경하지 않았습니다. 전송 대기와 운영 알림 전송 실패 건수를 다시 확인하십시오.")


def _hook_revision(db):
    row = db.execute("select revision from mes.hook_revision where id=1").fetchone()
    return row[0] if row else "initial"


def _check_hook_revision(db, request):
    # Older API clients can omit this header.
    revision = request.headers.get(HOOK_REVISION)
    if revision is not None and revision != _hook_revision(db):
        raise ApiV2Error(412, "stale_webhook", "통보 설정이 바뀌었습니다. 현재 설정을 불러와 다시 확인하십시오.")


def _attempt_has_kind(db: sqlite3.Connection) -> bool:
    return any(row[1] == "kind" for row in db.execute("pragma mes.table_info(delivery_attempts)"))


def _attempt_kind(notice: dict) -> str | None:
    kind = notice.get("type")
    if kind == "test" or kind in RETRYABLE_ALERTS:
        return kind
    # Original decisions and their subsequent corrections use the same payload format.
    if "type" not in notice and isinstance(notice.get("decisionId"), str) and notice["decisionId"]:
        return "decision"
    return None


class ReviewPace(BaseModel):
    reviewer: str
    decisions: int
    underOneSecond: int
    unmeasured: int


class ReviewPacePage(BaseModel):
    start: str
    end: str
    items: list[ReviewPace]
    unreadableRecords: int = Field(0, description="Unreadable ledger rows across all dates. Their decision times are unknown.")


FAST_MS = pace.FAST_MS


def review_pace_counts(directory, state, lower, upper):
    """Per person: decisions made in [lower, upper), how many came under one second of the photo being on
    screen, and how many carry no measurement (API clients, assistant cards, earlier versions). Nothing is
    refused here; the counts are for the managers to look at."""
    counts, unreadable = {}, 0

    def add(actor, at, visible):
        if not isinstance(actor, str) or not actor or not isinstance(at, str):
            return
        try:
            when = datetime.fromisoformat(at).astimezone(timezone.utc)
        except ValueError:
            return
        if not lower <= when < upper:
            return
        entry = counts.setdefault(actor, dict(reviewer=actor, decisions=0, underOneSecond=0, unmeasured=0))
        entry["decisions"] += 1
        if not isinstance(visible, int):
            entry["unmeasured"] += 1
        elif visible < FAST_MS:
            entry["underOneSecond"] += 1

    if (directory / FILE).is_file():
        with connection(directory) as db:
            for damaged, events in pace.entries(db):
                unreadable += damaged
                for actor, at, visible in events:
                    add(actor, at, visible)
    for key, result in (state.get("reviewResults") or {}).items():
        # A second person's opinion on an inspected photo: an agreement leaves no history row of its own, and
        # a disagreement's row leaves no decision standing (so the loop above does not count it).
        if (key.startswith("second/inspection/") and isinstance(result, dict)
                and result.get("action") in ("agree", "disagree")):
            add(result.get("who"), result.get("at"), result.get("visibleMs"))
    return sorted(counts.values(), key=lambda entry: (-entry["underOneSecond"], entry["reviewer"])), unreadable


@router.get("/review-pace", openapi_extra=policy("manage"))
def review_pace(project_id: str, request: Request,
                start: str = Query(description=BOUND_FORMAT + " Inclusive."),
                end: str = Query(description=BOUND_FORMAT + " Exclusive.")) -> ReviewPacePage:
    """Decisions under one second of the photo being on screen, per reviewer, for the project's managers."""
    from . import access

    project = routes._project(request)
    state = store.read_state(project)
    if access.role(state, getattr(request.state, "team_actor", None)) not in ("admin", "manager"):
        raise ApiV2Error(403, "forbidden", "담당자만 검토 속도 기록을 볼 수 있습니다.")
    lower, upper = parse_bound(start), parse_bound(end)
    if not timedelta(0) < upper - lower <= timedelta(days=400):
        raise ApiV2Error(422, "invalid_range", "종료 시각은 시작 시각보다 늦고 400일 이내여야 합니다.")
    items, unreadable = review_pace_counts(store.v2_dir(project), state, lower, upper)
    return ReviewPacePage(start=lower.isoformat(), end=upper.isoformat(), items=[ReviewPace(**i) for i in items],
                          unreadableRecords=unreadable)


@router.get("/decision-webhook", openapi_extra=policy("read"))
def webhook_state(project_id: str, request: Request, response: Response) -> WebhookState:
    with reading(store.v2_dir(routes._project(request))) as db:
        db.execute("begin")
        response.headers[HOOK_REVISION] = _hook_revision(db)
        hook = db.execute("select url from mes.hook where url is not null").fetchone()
        reentry = held_after_restore(db)
        # Old attempts have no payload. Leave their kind unknown, even after an upgrade.
        kind_column = "kind" if _attempt_has_kind(db) else "null"
        rows = db.execute(f"""select outbox_id,at,attempt,http_status,error,{kind_column}
                              from mes.delivery_attempts order by id desc limit 20""").fetchall()
        # A fallback disconnect leaves the old receiver's queue intact.
        # Only operating alerts can ever be forwarded to the next address.
        held = None
        if not hook and not reentry:
            held, = db.execute(f"""select count(*) from mes.outbox where
                case when json_valid(body) then json_extract(body,'$.type') end
                in ({','.join('?' for _ in RETRYABLE_ALERTS)})""", tuple(RETRYABLE_ALERTS)).fetchone()
        pending, failed, revision = queue_state(db, allow_unknown=True)
        response.headers[QUEUE_REVISION] = revision
        if held is not None:
            pending = held
        # Load optional attribution last. A damaged page may abort the read
        # transaction, but must not hide the switch or its preconditions.
        try:
            actor = db.execute("select actor from mes.hook_actor").fetchone() if hook else None
        except sqlite3.DatabaseError as exc:
            if getattr(exc, "sqlite_errorcode", 0) & 255 != sqlite3.SQLITE_CORRUPT:
                raise
            db.rollback()  # committing the failed read repeats SQLITE_CORRUPT
            actor = None
    return dict(enabled=bool(hook), reentryRequired=reentry, configuredBy=actor[0] if hook and actor else None, url=hook[0] if hook else None,
                pendingCount=pending, failedCount=failed,
                attempts=[dict(deliveryId=oid, attemptedAt=at, attempt=n, status=status, error=error,
                               type=kind if kind in RETRYABLE_ALERTS or kind in ("test", "decision") else None)
                          for oid, at, n, status, error, kind in rows])


@router.post("/decision-webhook/test", status_code=202, openapi_extra=policy("direct"))
def test_webhook(project_id: str, request: Request) -> DeliveryQueued:
    payload = json.dumps(dict(type="test", project=project_id, time=datetime.now(timezone.utc).isoformat()))
    with connection(store.v2_dir(routes._project(request))) as db:
        db.execute("begin immediate")
        _check_hook_revision(db, request)
        cursor = db.execute("insert into mes.outbox(body) select ? where exists(select 1 from mes.hook where url is not null)",
                            (payload,))
        if not cursor.rowcount:
            raise ApiV2Error(409, "webhook_disabled", "통보 주소를 먼저 설정하십시오.")
        return {"deliveryId": cursor.lastrowid}


@router.put("/decision-webhook", response_model_exclude_unset=True, openapi_extra=policy("direct"))
def configure(project_id: str, request: Request, body: Destination) -> WebhookConfigured:
    project = routes._project(request)
    directory = store.v2_dir(project)
    if body.url:
        try:
            webhook_transport.destination(str(body.url))
        except webhook_transport.DestinationError as exc:
            raise ApiV2Error(422, exc.code, str(exc)) from None
    try:
        return _configure(project, directory, request, body)
    except sqlite3.DatabaseError as exc:
        if body.url or getattr(exc, "sqlite_errorcode", 0) & 255 != sqlite3.SQLITE_CORRUPT:
            raise
        # A broken auxiliary page may have rolled back the entire transaction.
        # Disconnect only. The normal connection path clears old decisions
        # before any new address can receive them. Never bypass the queue or
        # address the person approved, or end a restore without its audit.
        try:
            with ledger_mark.lock(directory), closing(sqlite3.connect(":memory:", uri=True, factory=record_wait.Ledger)) as db, db:
                db.execute("attach database ? as mes", ((directory / FILE).resolve().as_uri() + "?mode=rw",))
                db.execute("begin immediate")
                _check_hook_revision(db, request)
                check_queue(db, request, disconnect=True)
                _previous_hook(db, request, body)
                if held_after_restore(db):
                    raise ApiV2Error(409, "webhook_unreadable",
                                     "복원 후 보류한 통보를 종료한 기록을 남길 수 없어 통보를 끝내지 않았습니다. "
                                     "프로젝트 삭제 화면에서 미전송 정정 통보를 확인하거나 백업을 복원한 뒤 다시 시도하십시오.")
                db.execute("delete from mes.hook")
                db.execute("insert or replace into mes.hook_revision values(1,?)", (secrets.token_hex(16),))
                db.commit()
                ledger_mark.address(directory, False)
            return dict(enabled=False)
        except sqlite3.DatabaseError as error:
            raise ApiV2Error(409, "webhook_unreadable",
                             "통보 설정을 읽을 수 없어 해제하지 못했습니다. 프로젝트 삭제 화면에서 "
                             "미전송 정정 통보를 확인하거나 백업을 복원한 뒤 다시 시도하십시오.") from error


def _previous_hook(db, request, body):
    expected_url = request.headers.get("x-mv-webhook-previous")
    if expected_url is None:
        return None
    previous = db.execute("select url,secret from mes.hook where url is not null").fetchone()
    if hashlib.sha256((previous[0] if previous else "").encode()).hexdigest() != expected_url:
        raise ApiV2Error(412, "stale_approval", "통보 주소가 바뀌었습니다. 변경할 주소를 다시 확인하십시오.")
    if body.url and previous is None:
        raise ApiV2Error(409, "webhook_disabled", "먼저 관리자 화면에서 통보 주소와 서명 키를 설정하십시오.")
    return previous[1] if previous else None


def _configure(project, directory, request, body):
    with ledger_mark.lock(directory), ExitStack() as stack:
        state = None
        if not body.url and (directory / FILE).is_file():
            with connection(directory) as db:
                ending = held_after_restore(db)
            if ending:  # the project's record of the change, written under the same lock
                state = stack.enter_context(store.transaction(project))
        db = stack.enter_context(connection(directory))
        # An assistant replacement preserves the existing signing key, and
        # binds the change to the destination shown in the approval.
        db.execute("begin immediate")
        _check_hook_revision(db, request)
        check_queue(db, request, disconnect=not body.url)
        prior_key = _previous_hook(db, request, body)
        db.execute("insert or replace into mes.hook_actor values(1,?)",(getattr(request.state,"team_actor",{}).get("username","process-token"),))
        # A separate public revision also changes when only the signing key rotates.
        db.execute("insert or replace into mes.hook_revision values(1,?)", (secrets.token_hex(16),))
        # After a restore, the address entered first stands for the one the backup left out: it gets what was held.
        reentry = held_after_restore(db)
        kept = bool(reentry and body.url)
        from . import unread_notices
        unread_notices.sweep(db, "webhook", again=kept)
        db.execute("delete from mes.hook")
        # A stop notice may not have reached its first attempt yet. Keep it and any other
        # operational alert, but never forward an old decision or test to another receiver.
        if not kept:
            discarded = db.execute(f"""delete from mes.outbox where id not in (select id from mes.alert_first_failure)
                       and coalesce(json_extract(body,'$.type'),'') not in
                       ({','.join('?' for _ in RETRYABLE_ALERTS)})""", tuple(RETRYABLE_ALERTS)).rowcount
            if state is not None and reentry:
                from . import access

                access.audit(state, request, "notifications_ended_after_restore", discarded=discarded)
        db.execute("delete from mes.delivery_attempts")
        if db.execute("select 1 from mes.sqlite_master where name='input_stopped'").fetchone():
            # Re-announce a still active condition to a new receiver, unless its exact alert
            # is still queued. In that case the original delivery ID already covers this event.
            db.execute("""delete from mes.input_stopped where (kind,id,coalesce(last_photo,'')) not in (
                select case when json_extract(body,'$.type')='input_stopped'
                            then coalesce(json_extract(body,'$.inputType'),'') else 'storage' end,
                       coalesce(json_extract(body,'$.inputId'),json_extract(body,'$.type'),''),
                       coalesce(json_extract(body,'$.lastPhotoAt'),'')
                from mes.outbox)""")
        # What was told stays noted (``notice_told``): the same system usually moved to another place. A correction that
        # waited in the queue is found again there and written anew.
        if body.url:
            token = prior_key or secrets.token_urlsafe(32)
            db.execute("insert into mes.hook values(1,?,?)",(str(body.url),token))
        db.commit()
        if not ledger_mark.address(directory, bool(body.url)):
            path = str(directory / FILE)
            if seen := _sure.pop(path, None):
                _pending_mark[path] = seen
        if body.url:
            return dict(enabled=True) if "x-mv-webhook-previous" in request.headers else dict(enabled=True,secret=token)
    return dict(enabled=False)


# The alerts whose retry window ended while they waited in the queue, and those whose next hourly round is due.
_EXPIRED = """from mes.outbox o join mes.alert_first_failure a using(id)
              where a.at<=:window and o.id not in (select id from mes.manual_alert_round)"""
_ROUNDS = """from mes.failed_alerts f join mes.alert_first_failure a using(id) left join mes.alert_round_start r using(id)
             where (coalesce(r.at,a.at)<=:round or coalesce(r.at,a.at)>:ahead) and a.at>:window"""


def _times(now):
    return dict(now=now, late=now + DUE_HORIZON, ahead=now + 60, window=now - ALERT_RETRY_WINDOW,
                round=now - ALERT_ROUND_INTERVAL)


def _anything_due(db, now):
    """Can ``readmit_alerts`` or ``_next_notice`` have something to do? Asked four times a second of every project, so
    without the write lock; what is found is looked at again with it."""
    return bool(db.execute(f"""select exists(select 1 from mes.hook where url is not null) and (
        exists(select 1 from mes.outbox where follow in (0,1) and (due<=:now or due>:late) and {alert_retries.sent_now("body")})
        or exists(select 1 from mes.failed_alerts where unixepoch(failed_at) is not null
                  and id not in (select id from mes.alert_first_failure))
        or exists(select 1 {_EXPIRED} and {alert_retries.sent_now("o.body")})
        or exists(select 1 {_ROUNDS} and {alert_retries.sent_now("f.body")}))""", _times(now)).fetchone()[0])


def readmit_alerts(db, now):
    if not db.execute("select 1 from mes.hook where url is not null").fetchone():
        return
    # Old give-ups have no first-attempt timestamp. Their saved failure is the
    # earliest durable time available for the retry window.
    db.execute("""insert or ignore into mes.alert_first_failure
                  select id, unixepoch(failed_at) from mes.failed_alerts where unixepoch(failed_at) is not null""")
    # A round already in the outbox can outlive the window during downtime.
    # Preserve its failure for the operator, who can still start a manual round.
    from . import unread_notices
    expired = db.execute(f"select o.id, o.body, a.at, o.attempts {_EXPIRED} and {alert_retries.sent_now('o.body')}", _times(now)).fetchall()
    for oid, body, first, attempts in expired:
        kind = (unread_notices.read(body) or {}).get("type")
        if kind is None:
            _put_aside(db, oid, attempts)
            continue
        last = db.execute("select at from mes.delivery_attempts where outbox_id=? order by id desc limit 1", (oid,)).fetchone()
        at = last[0] if last else datetime.fromtimestamp(first, timezone.utc).isoformat()
        db.execute("insert or replace into mes.failed_alerts values(?,?,?,?,?)", (oid, kind, body, at, attempts))
        db.execute("delete from mes.outbox where id=?", (oid,))
    rows = db.execute(f"select f.id,f.body {_ROUNDS} and {alert_retries.sent_now('f.body')}", _times(now)).fetchall()
    db.executemany("insert or replace into mes.alert_round_start values(?,?)", ((oid, now) for oid, _ in rows))
    db.executemany("insert into mes.outbox(id,body) values(?,?)", rows)
    db.executemany("delete from mes.failed_alerts where id=?", ((identifier,) for identifier, _ in rows))


def deliver(directory):
    """Send the next notice that is due, and queue what the receiver has to be told of records that nobody wrote
    (``notice_follow``). Returns False when there was nothing to send."""
    from backend.engine.runtime_process_control import runtime_state_lock
    from . import notice_follow, unstarted

    if os.environ.get("MODU_UPGRADE_COMPARISON"):
        return False   # includes the direct correction path on project removal

    if not (directory / FILE).is_file():
        return False   # nothing was ever queued
    # Wall-clock leases can expire while a bounded network send is in progress
    # if the host clock jumps. The kernel releases this lock on process exit.
    with ExitStack() as stack:
        try:
            stack.enter_context(runtime_state_lock(directory, filename="alert-delivery.lock"))
        except ValueError:
            return False
        with unstarted.logged(directory, "What the receiver holds could not be compared with the records"):
            notice_follow.follow(directory)
        return _deliver_one(directory)


def announce(directory, identifier):
    """Queue a decision whose shown verdict changed without a new record. A second person's agreement with it counts for a
    restored record only after it was stored (``agreement_stored``)."""
    from . import restored_passes
    if (directory / FILE).is_file():
        with connection(directory) as db:
            db.execute("begin immediate")
            restored_passes.agreement(db, identifier, False)
            row = db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()
            if row:
                queue_notice(db, identifier, row[0])


def agreement_stored(directory, identifier):
    """A second person's agreement with this decision is committed: a restored record waits for nobody any more, and its
    notice is queued as a new one. Any other record was announced already and gets no second notice. The caller holds the
    project lock since before the agreement. When this fails, or the server stops before it, one pass too many is held, and a
    decision on the photo ends that."""
    from . import restored_passes
    try:
        if (directory / FILE).is_file():
            with connection(directory) as db:
                if db.execute("select 1 from mes.notice_corrections where id=?", (identifier,)).fetchone():
                    state = _settings(directory)
                    if state is not None:
                        db.execute("begin immediate")
                        body = db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()
                        if body and correction_pass(record_recovery.readable(body[0]) or {}, state):
                            correction_warnings(db, changed={identifier: True})
                if not restored_passes.marked(db, identifier):
                    return
                if not db.in_transaction:
                    db.execute("begin immediate")
                restored_passes.agreement(db, identifier, True)
                row = db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()
                if row:
                    queue_notice(db, identifier, row[0])
    except sqlite3.Error:
        logging.getLogger(__name__).exception("The pass of the restored record %s stays held although it was agreed to", identifier)


def _notice_revision(db, identifier):
    """The revision of the newest notice of a decision (None: no notice was queued for it by this version)."""
    row = db.execute("select revision from mes.decision_revisions where id=?", (identifier,)).fetchone()
    return row[0] if row else None


def _new_revision(db, identifier):
    """The next revision of a decision's notices, inside the ledger's write lock: always higher than the one
    before. It starts from the clock (milliseconds), so that a ledger restored from a backup does not go on
    below what the receiver already has and have its corrections ignored. That clock can be behind the one of the original
    server: after a restore no revision is below ``restored_passes.floor``."""
    from . import restored_passes
    revision = max((_notice_revision(db, identifier) or 0) + 1, int(time.time() * 1000), restored_passes.floor(db))
    db.execute("insert or replace into mes.decision_revisions values(?,?)", (identifier, revision))
    return revision


def queue_notice(db, identifier, body, *, after=0, follow=False):
    """Queue the notice of a decision in the transaction that changed it, under a new revision. From then on no
    earlier notice of this decision is sent (``_next_notice``, ``_claim``). ``after``: seconds it waits before it
    is due. ``follow``: the record itself was not changed (``notice_follow``); the notice is dropped when the receiver
    turns out to hold its verdict already. Returns its number in the queue (``mes.outbox.id``), or None without a
    receiver.

    A pass (``restored_passes.releases``) of a restored record that no person has decided since gets no new revision. What
    the record says is known when its notice leaves: ``_claim`` then holds the pass, or numbers the re-check anew. While
    another notice of the record waits, that one asks the same."""
    from . import carried, notice_follow, restored_passes
    if not carried.upgrading_notice(identifier):
        notice_follow.decided(db, (identifier,))
    waits = (restored_passes.releases((record_recovery.readable(body) or {}).get("verdict"))
             and restored_passes.waits(db, identifier, body))
    if not waits:
        restored_passes.let_go(db, identifier)
    if not db.execute("select 1 from mes.hook").fetchone():
        if waits:   # nobody is told, and its copies are held: the overview says so (``restored_passes.listed``)
            restored_passes.hold(db, identifier)
        return None
    oid = revision = sent = None
    if waits:
        db.execute("insert or ignore into mes.decision_revisions values(?,1)", (identifier,))
        revision, sent = _notice_revision(db, identifier), ""
        found = db.execute(f"select id from mes.outbox where revision=? and {NOTICE_DECISION}=? order by id limit 1",
                           (revision, identifier)).fetchone()
        oid = found and found[0]
    if oid is None:
        oid = db.execute("insert into mes.outbox(body,due,revision,follow,sent) values(?,?,?,?,?)",
                         (body, time.time() + after if after else 0, revision or _new_revision(db, identifier), int(follow),
                          sent)).lastrowid
    notice_follow.queued(db, identifier, oid)
    return oid


def _put_aside(db, oid, attempts):
    """Take a notice nobody can read out of the queue (``unread_notices``), and say so in the delivery record."""
    from . import unread_notices
    reason, kind = unread_notices.set_aside(db, "webhook", oid)
    logging.warning("The queued notice %s cannot be read and was taken out of the queue (%s)", oid, reason)
    _discard(db, oid, attempts, reason, kind)


def _discard(db, oid, attempts, reason, kind="decision"):
    """Take a notice out of the queue without sending it, and say so in the delivery record."""
    if not _attempt_has_kind(db):
        db.execute("alter table mes.delivery_attempts add column kind text")
    db.execute("""insert into mes.delivery_attempts(outbox_id,at,attempt,http_status,error,kind)
                  values(?,?,?,null,?,?)""",
               (oid, datetime.fromtimestamp(time.time(), timezone.utc).isoformat(), attempts + 1, reason, kind))
    db.execute("delete from mes.outbox where id=?", (oid,))


def _next_notice(db, now, decisions):
    """The next queued notice that is due, inside the ledger's write lock. A decision notice older than the
    decision's current revision is dropped, first attempt or retry: the newer one was sent or is queued. One that cannot
    be read is put aside, and the next one has its turn."""
    from . import unread_notices
    # What an upgrade changed is told with one number (``notice_follow.first_start``). Until a record was compared for
    # it, only a reject of it is sent.
    only = """and not (coalesce(case when json_valid(o.body) then json_extract(o.body,'$.verdict') end,'') not in ('불합격','NG')
                   and exists(select 1 from mes.notice_change_items i where i.verdict is null
                              and i.id=case when json_valid(o.body) then json_extract(o.body,'$.decisionId') end))
               """ if decisions else f" and {NOTICE_DECISION} is null"
    # A change can queue thousands of corrections (``notice_follow``). What people and the line decide meanwhile takes
    # turns with them, so that neither holds the other back for longer than one notice. A correction that the receiver
    # refused is tried again after those that were not tried yet.
    turn = db.execute("select coalesce(max(id),0) & 1 from mes.delivery_attempts").fetchone()[0]

    def first(follow):
        return db.execute(f"""select o.id,o.body,o.attempts,h.url,h.secret,o.revision from mes.outbox o, mes.hook h
                              where h.url is not null and o.follow=? and (o.due<=? or o.due>?){only}
                              and {alert_retries.sent_now("o.body")}
                              order by {"o.due,o.id" if follow else "o.id"} limit 1""",
                          (follow, now, now + DUE_HORIZON)).fetchone()

    while row := first(turn) or first(1 - turn):
        notice = unread_notices.read(row[1])
        if notice is None and row[5] is None and (said := record_recovery.readable(row[1])) is not None and said.get("type") is None:
            notice = said   # an object that names nothing and was numbered for no decision is sent as ever
        if notice is None:
            _put_aside(db, row[0], row[2])
            continue
        if _attempt_kind(notice) != "decision":
            return row
        current = _notice_revision(db, notice["decisionId"])
        if row[5] is None and current is None:
            # Queued by an earlier version, which numbered nothing.
            revision = _new_revision(db, notice["decisionId"])
            db.execute("update mes.outbox set revision=? where id=?", (revision, row[0]))
            return (*row[:5], revision)
        if current is None:   # numbered, and for no decision anybody knows: the name in it is damaged
            _put_aside(db, row[0], row[2])
            continue
        if row[5] == current:
            return row
        _discard(db, row[0], row[2], "superseded")
    return None


# In the place of ``outbox.sent``: the notice waited in a backup that was restored (``team_restore._tell_again``). The
# original server can have delivered it since, and a person's reject after it.
from backend.restore_notices import RESTORED as RESTORED
# What makes a notice the same pass as the one that waited, beside the verdict.
SAME_PASS = ("decisionId", "photoHash", "modelId")


def _waited_pass(sent, body, notice):
    """The one case in which a delivery number is sent again with another text: a pass that waited in a restored backup
    and still stands, for the same record, the same photo and the same model. It leaves under the number and the revision
    it had, so that a receiver that has it, or a reject told since, drops it. Under a higher revision it would stand above
    that reject. Everything else that says something else is another content (``_claim``).

    What may differ is every other field of ``notice_body.DECISION``, because the text is written when it leaves:
    - which fields there are, and the wording of ``reasonDetails``, ``policy`` and ``modelDisplayName``: the backup can
      come from another version of the program;
    - ``overrideHistory``, ``humanVerdict``, ``reasons``, ``regionDecisions``, ``carriedDecision``, ``decisionSourceRun``
      and the measured fields (``score``, ``regions``, ``prediction`` and the like): the first start after a restore can
      write the record again from its inspection;
    - ``fieldAssignment``: what it says of the automatic pass follows the project's settings.
    The model that is named is the one that judged (``derive``: from the inspection's own record), not the one in use.
    A sorting result is the same one only with the same class."""
    from .restored_passes import releases
    if sent != RESTORED or not releases(verdict := notice.get("verdict")):
        return False
    before = record_recovery.readable(body) or {}
    same = before.get("verdict") == verdict or {before.get("verdict"), verdict} <= {"합격", "OK"}
    return same and all(before.get(key) in (None, notice.get(key)) for key in SAME_PASS)


def _claim(db, oid, attempts, notice):
    """The last look before a decision notice is handed to the network, inside the ledger's write lock: the delivery
    number and the revision to send it under, or None when it is not sent (a newer revision exists, or the queue was
    cleared). Neither ever stands for two contents: the receiver can have the last attempt although its answer was lost,
    and drops a delivery number it knows. So a retry that says something else is a new entry of the queue.
    The one exception is ``_waited_pass``. Any other pass of a restored record that no person has decided since the
    restore is held (``restored_passes``): it leaves the queue without a new revision."""
    from . import restored_passes
    row = db.execute("select revision,sent,body from mes.outbox where id=? and attempts=?", (oid, attempts)).fetchone()
    if row is None:
        return None
    revision, sent, body = row
    if revision != _notice_revision(db, notice["decisionId"]):
        _discard(db, oid, attempts, "superseded")
        return None
    content = hashlib.sha256(json.dumps(notice, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    kept = _waited_pass(sent, body, notice)
    if restored_passes.releases(notice.get("verdict")) and not kept and restored_passes.hold(db, notice["decisionId"]):
        _discard(db, oid, attempts, restored_passes.HELD)
        return None
    if sent is not None and sent != content and not kept:
        revision, known = _new_revision(db, notice["decisionId"]), oid
        oid = db.execute("""insert into mes.outbox(body,attempts,due,follow)
                            select body,attempts,due,follow from mes.outbox where id=?""", (known,)).lastrowid
        db.execute("update mes.notice_told set queued=? where queued=? and id=?", (oid, known, notice["decisionId"]))
        _discard(db, known, attempts, "superseded")
    db.execute("update mes.outbox set revision=?,sent=?,held=0 where id=?", (revision, sent if kept else content, oid))
    return oid, revision


# Why a notice is held back (``CannotTell``): the one code and sentence of every place that counts them.
NOTICE_UNREADABLE = "project_unreadable"
NOTICES_HELD = "프로젝트 설정을 읽을 수 없어 합격 통보를 보류했습니다. 설정을 읽을 수 있게 되면 다시 확인해 보냅니다."


NO_PASS = ("재검", "불합격", "REVIEW", "NG")


class CannotTell(Exception):
    """Whether the pass of a queued notice still stands cannot be read now. The notice is held: neither sent nor
    rewritten, asked again at the rhythm of a failed delivery, and counted (``held_notices``)."""


def held_notices(db):
    """How many decision notices are held back because their project cannot be read."""
    return db.execute("select count(*) from mes.outbox where held>0").fetchone()[0]


def retry_delay(attempt):
    """Seconds until a delivery is tried again after its ``attempt``-th failure."""
    return min(3600, 2 ** min(attempt, 12))


def _manifest(directory):
    """The project around this ledger. A missing or broken file, or settings that are gone (they would be read as an
    empty catalogue, which holds nothing), is no answer: ``CannotTell``."""
    from . import pass_stops
    try:
        manifest = json.loads((directory.parent / "project.json").read_text(encoding="utf-8"))
        # The folders move with the project, whatever the file says.
        project = {**manifest, "id": manifest["id"], "task": manifest["task"], "project_dir": str(directory.parent),
                   "models_dir": str(directory.parent / "models")}
        if not pass_stops.settings_kept(project):
            raise CannotTell("project settings missing")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise CannotTell("project file unreadable") from exc
    return project


def _answered(directory, notice):
    """What a resend of the line request would be answered now, for a record that says pass: the same function
    (``line_inference.current_answer``), so that a notice is never more lenient than the line's own answer.
    None: this does not apply (no line record, or none that says pass). ``CannotTell``: it applies and cannot be read.
    An ``ApiV2Error`` when the record itself just stopped being a pass."""
    from . import line_inference

    with connection(directory) as db:
        row = db.execute("select body from mes.decisions where id=?", (notice["decisionId"],)).fetchone()
    item = record_recovery.readable(row[0] if row else None) or {}
    if item.get("source") != "api" or item.get("verdict") != "합격":
        return None
    return line_inference.current_answer(_manifest(directory), item)


class _Comparing(dict):
    """A complete re-check ready for transport if the worker cannot finish it in time."""


def _published(directory, notice):
    """A decision notice as it is sent now: the record as it stands, with the verdict every listing shows
    (``show_verdict``). The queued body is never sent as it was stored: the person's pass in it can wait for a
    second person, or have been changed since. A record that cannot be read is no pass: a re-check is told. Returns None while the record or the project is being changed (the
    notice is asked again in a moment), and False when the record is gone and the queued body is no reject or
    review. ``CannotTell`` when the project cannot be read; where its settings are lost (``pass_stops.settings_lost``) a
    pass is told as the re-check it is."""
    from . import carried, notice_follow, pass_stops

    def unreadable():
        return notice if notice.get("verdict") in NO_PASS else json.loads(notice_follow.gone(directory, notice["decisionId"]))

    def settings():
        try:
            return {} if lost else store.metadata(project)[0]
        except ValueError as exc:   # of the project, not of this record
            raise CannotTell(type(exc).__name__) from exc

    project = dict(project_dir=str(directory.parent))
    lost = pass_stops.settings_lost(project)
    # A second person's agreement queues its notice before the catalogue commit that records it, under this
    # lock: the state read here is the one from after that commit.
    lock = store.project_lock(project)
    if carried.checking(project) or not lock.acquire(timeout=NOTICE_HOLD_SECONDS):
        return None   # a long change of the project does not keep the notices of the others waiting
    lock.release()
    if not lost and not carried.ready(project):
        # The check of the service start failed or was interrupted: it is done before a pass is compared with it.
        try:
            carried.ensure(_manifest(directory))
        except Exception as exc:
            logging.warning("The records of a project are not compared with its inspections yet (%s)", type(exc).__name__)
    try:
        # Without the lock: a first use of the project waits for work of other threads that take it.
        answer = None if lost else _answered(directory, notice)
    except ApiV2Error:
        return None   # the pass was taken back just now: that queued its own notice, which replaces this one
    except (sqlite3.Error, OSError, ValueError) as exc:
        raise CannotTell(type(exc).__name__) from exc
    if not lock.acquire(timeout=NOTICE_HOLD_SECONDS):
        return None
    try:
        with connection(directory) as db:
            row = db.execute("select body from mes.decisions where id=?", (notice["decisionId"],)).fetchone()
            run, _, pid = notice["decisionId"].rpartition("-")
            if run and db.execute("select 1 from mes.carry_pending where run=? and pid=?", (run, pid)).fetchone():
                return None   # a repeat whose original changed: it is being returned to a person
        if row is None:
            return notice if notice.get("verdict") in (None, *NO_PASS) else False
        item = record_recovery.readable(row[0])
        try:
            restore_sorting(item, directory, {})
            stored = item.get("verdict")   # a very old record can have none
        except ODD:
            return unreadable()
        if stored in ("합격", "OK") and not lost:
            project = _manifest(directory)   # no pass leaves while its project cannot be read
            if pass_stops.starting(project):
                return None   # asked again in a moment: no pass is told before the start of the project is made
            if not carried.ready(project):
                raise CannotTell("unchecked")
        try:
            held = show_verdict(item, settings).get("verdict") != stored
        except ODD:
            return unreadable()
        stopped, moment, comparing = None, False, False
        if item.get("verdict") in ("합격", "OK") and lost:
            stopped = pass_stops.UNREADABLE
        elif item.get("verdict") in ("합격", "OK"):
            with connection(directory) as db:
                stops = pass_stops.Stops(project, store.metadata(project)[0], db)
                stopped = stops.reason(item)
                # Reading the actions can itself start a comparison. Its transaction queues the
                # complete re-check under a newer revision. Keep this row as fallback until then.
                comparing = stopped == pass_stops.UNMATCHED and carried.comparing_action(project, run, item.get("rowId"))
                if stopped == pass_stops.UNREADABLE and stops.odd(item):
                    return unreadable()
                moment = stops.momentary(item, stopped)
    except (ApiV2Error, sqlite3.Error, OSError, ValueError) as exc:
        raise CannotTell(type(exc).__name__) from exc
    finally:
        lock.release()
    if answer is not None and answer["verdict"] not in stored_values.PASS and item.get("verdict") in stored_values.PASS:
        item.update(verdict=answer["verdict"], reasons=stored_values.reason_codes(answer.get("reasons")), humanVerdict=None,
                    reasonDetails=answer.get("reasonDetails") or [])
        if item["reasons"] != [stopped]:
            moment = False   # the line is told no pass for a reason of its own, which waits for nobody
    if moment and stopped == record_recovery.UNAVAILABLE:
        return None   # somebody writes the inspection just now, which says nothing about the pass
    if (stopped == pass_stops.UNREADABLE or moment) and not lost:
        raise CannotTell(stopped)
    if stopped and item.get("verdict") in stored_values.PASS:
        # A stop that came after the answer does not change the record, but its pass is not handed out any more.
        item.update(verdict=pass_stops.current(item["verdict"], stopped), reasons=[stopped], humanVerdict=None)
        item["reasonDetails"] = [pass_stops.shown(stopped, item.get("fieldAssignment"))]
        if stopped == pass_stops.UNMATCHED and run and carried.action_owed(project, run, item.get("rowId")):
            item["reasons"] = ["changed_evidence", stopped]
            item["reasonDetails"] = reason_details(item["reasons"], item.get("fieldAssignment"))
    if held or item.get("reasons") == [SECOND_CHECK_PENDING] or stored_values.UNREADABLE in item.get("reasons", []):
        # One person's word is in the history. It is not the verdict of the part.
        item["humanVerdict"] = None
        item["reasonDetails"] = reason_details(item["reasons"], item.get("fieldAssignment"))
    for key in (*OWN_FACTS, pass_stops.RECORDED):   # a notice says the verdict of now; the history of the record says the rest
        item.pop(key, None)
    return _Comparing(item) if comparing else item


def _settings(directory):
    """The project's settings now (None: they cannot be read; ``_published`` says what that means)."""
    try:
        return store.metadata(_manifest(directory))[0]   # lost settings are not read: that would leave empty ones behind
    except (CannotTell, ApiV2Error, sqlite3.Error, OSError, ValueError):
        return None


def _still_newest(directory, oid, attempts, notice, settings):
    """The question at the start of the transport. Reserving a revision (``_claim``) and starting to send are two
    moments, and the record or the project's settings can have changed in between. Asked with the project's lock and
    the ledger's write lock held, so that no change enters while it is answered; both are free again before the
    transport starts, which can take long.

    - The notice is the newest of its record; otherwise it is dropped, the newer one is queued.
    - A pass is sent only while its record, shown under the settings of now, is still one and nothing stops it.
      Otherwise the notice is due again at once and is written anew from what stands then. ``settings``: those the
      notice was written under. What the line would answer was asked under them and is not asked again here (that can
      write), so a line pass needs them unchanged."""
    from . import notice_follow, pass_stops

    project = dict(project_dir=str(directory.parent))
    passing = notice.get("verdict") in ("합격", "OK")
    lock = store.project_lock(project)
    held = lock.acquire(timeout=NOTICE_HOLD_SECONDS) if passing else False
    try:
        with connection(directory) as db:
            db.execute("begin immediate")
            queued = db.execute("select follow from mes.outbox where id=? and attempts=?", (oid, attempts)).fetchone()
            if not queued:
                return False   # the queue was cleared
            if notice[NOTICE_REVISION] != _notice_revision(db, notice["decisionId"]):
                _discard(db, oid, attempts, "superseded")
                return False
            if queued[0] and notice_follow.known(db, notice["decisionId"], notice.get("verdict") or ""):
                db.execute("delete from mes.outbox where id=?", (oid,))   # the change was taken back before it was told
                return False
            row = db.execute("select body from mes.decisions where id=?", (notice["decisionId"],)).fetchone()
            if not passing:
                correction_warnings(db, changed={notice["decisionId"]: False})
                notice_follow.sending(db, oid, notice, record_recovery.readable(row[0] if row else None) or {})
                return True
            now = _settings(directory) if held and row and not pass_stops.starting(project) else None
            if now is not None:
                try:
                    project = _manifest(directory)
                    item = json.loads(row[0])
                    restore_sorting(item, directory, {})
                    if ((item.get("source") != "api" or now == settings)
                            and show_verdict(item, now).get("verdict") == notice["verdict"]
                            and not pass_stops.Stops(project, now, db).reason(item)):
                        correction_warnings(db, changed={notice["decisionId"]: True})
                        notice_follow.sending(db, oid, notice, json.loads(row[0]))
                        return True
                except (CannotTell, ApiV2Error, sqlite3.Error, OSError, *ODD):
                    pass   # asked again from the start, which holds a notice that cannot be compared
            db.execute("update mes.outbox set due=0 where id=?", (oid,))
            return False
    finally:
        if held:
            lock.release()


def _corrections(db, project, state):
    """Current re-checks and rejects for a pass which is or was on the way to this receiver."""
    rows = db.execute("""
        select p.id,cast(d.body as blob),x.id from mes.notice_pass_due p
        left join mes.decisions d on d.id=p.id
        left join mes.damaged_decisions x on x.id=p.id order by p.id""")
    yield from _check_receipts(db, project, state, rows)


def _individual_receipts(db, keys, unknown):
    """One unreadable leaf must not implicate passes on all the other leaves."""
    for key in keys:
        try:
            row = db.execute("select cast(body as blob) from mes.decisions where id=?", (key,)).fetchone()
        except REMOVAL_ERRORS:
            row = None
        try:
            damaged = db.execute("select 1 from mes.damaged_decisions where id=?", (key,)).fetchone()
        except REMOVAL_ERRORS:
            unknown.add("판정 복원 기록")
            damaged = None
        yield key, row[0] if row else None, damaged


def _check_receipts(db, project, state, rows):
    from . import pass_stops

    stops = pass_stops.Stops(project, state, db)
    with stops.originals():
        for identifier, body, damaged in rows:
            item = record_recovery.readable(body)
            if (not item or item.get("decisionId") != identifier
                    or item.get("verdict") not in (*NO_PASS, *stored_values.PASS)):
                yield identifier, None  # a receipt without a readable decision is not a settled pass
                continue
            if damaged:
                # A comparison can reconstruct this row between preview and approval.
                # Its old receipt is still uncertain. Send any known correction as well.
                yield identifier, None
            if item.get("sorting"):
                continue
            try:
                if (item.get("verdict") in NO_PASS or item.get("verdict") in stored_values.PASS
                        and (pass_held(item, state) is not None or stops.reason(item))):
                    yield identifier, body.decode()
            except REMOVAL_ERRORS:
                yield identifier, None


def _queue_corrections(db, pending):
    """Keep the newest correction and its retry number. Only a waiting pass needs replacing."""
    queued = {}
    for oid, identifier, revision, attempts in db.execute(f"select id,{NOTICE_DECISION},revision,attempts from mes.outbox").fetchall():
        if identifier not in pending:
            continue
        if revision != _notice_revision(db, identifier):
            _discard(db, oid, attempts, "superseded")
        else:
            queued[identifier] = oid
    for identifier, body in pending.items():
        if identifier not in queued:
            queued[identifier] = queue_notice(db, identifier, body)
    return list(queued.values())


CORRECTION_EXAMPLES = 5
REMOVAL_ERRORS = (ApiV2Error, OSError, sqlite3.Error, RecursionError, *ODD)


@dataclass(frozen=True)
class CorrectionLoss:
    count: int | None
    ids: tuple[str, ...] = ()
    receiver: bool | None = None
    lost_ledger: bool = False
    unreadable: tuple[str, ...] = ()
    revisions: tuple[tuple[str, str], ...] = ()
    unverified: tuple[str, ...] = ()

    @property
    def identity(self):
        if self.revisions:
            return hashlib.sha256(json.dumps((self.revisions, self.unverified)).encode()).hexdigest()

    def fields(self, *, preview=False):
        if self.count is None:
            message = "수신처에 전달되지 않는 판정 정정 통보가 몇 건인지 확인할 수 없습니다."
        elif self.count:
            message = f"수신처에 전달되지 않는 판정 정정 통보가 {self.count:,}건 있습니다."
        else:
            message = ""
        if self.ids:
            shown = self.ids[:CORRECTION_EXAMPLES]
            more = len(self.ids) - len(shown)
            message += " 판정 번호 " + ", ".join(shown) + (f" 외 {more:,}건" if more else "") + "."
            if self.count is None:
                message += " 확인된 판정 외에 정정할 판정이 더 있을 수 있습니다."
        if self.unverified:
            examples = self.unverified[:CORRECTION_EXAMPLES]
            more = len(self.unverified) - len(examples)
            message += " 판정 기록을 읽을 수 없어 수신처에 잘못된 합격이 남아 있는지 확인하지 못했습니다. 판정 번호 "
            message += ", ".join(examples) + (f" 외 {more:,}건" if more else "") + "."
        if self.ids:
            message += " 변경된 판정을 수신처에 직접 알려 주십시오."
        elif message:
            message += " 수신처와 판정을 대조하고 정정할 내용이 있으면 직접 알려 주십시오."
        result = dict(undeliveredCorrections=self.count, correctionIds=list(self.ids), correctionMessage=message)
        if self.unverified:
            result["unverifiedDecisionIds"] = list(self.unverified)
        if preview and len(self.ids) > CORRECTION_EXAMPLES:
            result["allCorrectionIds"] = result["correctionIds"]
            result["correctionIds"] = list(shown)
        return result


@contextmanager
def _removal_read(directory, db):
    """A damaged page can prevent the preview's migration copy. Read whatever
    original receipts are still accessible, without writing to the file."""
    if db is not None:
        yield db
        return
    with ExitStack() as stack:
        try:
            ledger = stack.enter_context(preview_connection(directory, removal=True))
        except sqlite3.DatabaseError:
            ledger = stack.enter_context(preview_connection(directory, as_is=True))
        yield ledger


def _removal_losses(ledger, project, state, pending, unknown):
    """Do not let one failed read hide a decision found by another. Where a write
    might fail, name known corrections before asking for authority to remove."""
    receiver = None
    try:
        receiver = bool(ledger.execute("select 1 from mes.hook where url is not null").fetchone())
    except REMOVAL_ERRORS:
        unknown.add("통보 수신처")
    for table in ("outbox", "failed_alerts", "mail_outbox", "mail_route", "mail_failed", "mail_accepted"):
        try:
            ledger.execute(f"select count(*) from mes.{table} not indexed").fetchone()
        except REMOVAL_ERRORS:
            unknown.add(table)
    uncertain = set()
    indexed = set()
    try:
        # The secondary receipt index may not exist until the first upgrade.
        if ledger.execute("select 1 from mes.sqlite_master where name='notice_corrections'").fetchone():
            indexed.update(key for key, in ledger.execute("select id from mes.notice_corrections"))
    except REMOVAL_ERRORS:
        unknown.add("정정 통보 기록")
    try:
        for identifier, body in _corrections(ledger, project, state):
            if body is None:
                uncertain.add(identifier)
                unknown.add("판정 정정 통보")
            else:
                pending[identifier] = body
    except REMOVAL_ERRORS:
        unknown.add("판정 정정 통보")
        # A receipt alone is not a verdict. Recover the names independently,
        # including receipts from before the pass index was installed.
        keys = set(indexed)
        for query in ("select id from mes.notice_pass_due",
                      f"select id from mes.notice_told t where {_MAY_HOLD_PASS}",
                      f"""select {NOTICE_DECISION} from mes.outbox
                      where case when json_valid(body) then json_extract(body,'$.verdict') end in ('합격','OK')"""):
            try:
                keys.update(row[0] for row in ledger.execute(query))
            except REMOVAL_ERRORS:
                unknown.add("합격 통보 기록")
        rows = _individual_receipts(ledger, keys, unknown)
        for identifier, body in _check_receipts(ledger, project, state, rows):
            if body is None:
                uncertain.add(identifier)
            else:
                pending[identifier] = body
    # A readable primary receipt and the current decision supersede stale
    # warnings. Only a failed primary read needs the secondary names.

    # Only a removal that depends on a send needs to check the write path.
    # SQLite checks every b-tree, including the ones used after transport.
    if receiver and pending:
        try:
            if ledger.execute("pragma mes.quick_check(1)").fetchone()[0] != "ok":
                unknown.add("통보 전송 기록")
        except REMOVAL_ERRORS:
            unknown.add("통보 전송 기록")
    # A rebuilt decision can be sent, but cannot establish what the damaged
    # original said. Keep it in the same group through exact reconstruction.
    confirmed = pending.keys() - uncertain if not receiver or "통보 전송 기록" in unknown else set()
    keys = sorted(key for key in uncertain | confirmed if isinstance(key, str) and re.fullmatch(r"[a-zA-Z0-9_.:-]{1,128}", key))
    revisions = tuple((key, _removal_revision(ledger, project, key, unknown)) for key in keys)
    if "통보 순번" in unknown:
        try:
            ledger.execute("select revision from mes.hook_revision where id=1").fetchone()
        except REMOVAL_ERRORS:
            unknown.add("통보 설정 순번")
    return receiver, tuple(key for key in keys if key in confirmed), revisions, tuple(key for key in keys if key in uncertain)


def _removal_revision(ledger, project, key, unknown):
    try:
        revision = _notice_revision(ledger, key)
    except REMOVAL_ERRORS:
        unknown.add("통보 순번")
        revision = None
    try:
        row = ledger.execute("select cast(body as blob), at from mes.decisions where id=?", (key,)).fetchone()
    except REMOVAL_ERRORS:
        unknown.add("판정 기록")
        row = None
    body = row[0] if row else None
    if row and unknown:
        try:
            # Use the pre-recovery bytes only for an exact reconstruction,
            # just as the assistant does for the rest of the ledger.
            from . import project_removal
            original = ledger.execute("""select run,pid,cast(body as blob) from mes.damaged_decisions
                                      where id=? and run is not null and restored is not null""", (key,)).fetchone()
            if original and project_removal._from_inspection(project, original[0], original[1], row[1], body):
                body = original[2]
        except REMOVAL_ERRORS:
            # A broken recovery index cannot erase a readable revision.
            unknown.add("판정 복원 기록")
    # A decision can change while forwarding is off, without a new notice.
    digest = hashlib.sha256(str(revision).encode() + b":" + (body or b""))
    return digest.hexdigest()


def corrections_on_removal(project, state, *, db=None, pending=None):
    """One reading for the preview, approval and receipt. Never repair a row to compute
    the number. Keep the known deliveries even if another decision is unreadable."""
    directory = store.v2_dir(project)
    if pending is None:
        pending = {}
    from . import carried
    receiver, lost, lost_ledger, revisions, unverified = None, (), False, (), ()
    unknown = set()
    if carried.comparison_failed(project):
        unknown.add("검사와 판정 대조")
    part = "판정 기록"
    try:
        if not (directory / FILE).is_file():
            if ledger_mark.expected(project, directory, (directory / "inspections").glob("[!.]*")):
                return CorrectionLoss(None, unreadable=(part,))
            return CorrectionLoss(0, receiver=False)
        if not (directory / FILE).stat().st_size:
            return CorrectionLoss(None, unreadable=(part,))
        lost_ledger = "loss" in ledger_mark.read(directory, report=False)
        if lost_ledger:
            unknown.add(part)
        with read_form.reading(), _removal_read(directory, db) as ledger:
            receiver, lost, revisions, unverified = _removal_losses(ledger, project, state, pending, unknown)
    except REMOVAL_ERRORS:
        unknown.add(part)
    return CorrectionLoss(None if unknown else 0 if receiver else len(pending), tuple(lost), receiver, lost_ledger,
                          tuple(sorted(unknown)), revisions, unverified)


def settle_removal(project, removed, approved=None, *, state=None):
    """Compare the card before our writes. The lock on the project spans settlement
    and rename. The final ledger reservation checks for changes after settlement."""
    from . import project_removal

    review = project_removal.reviewed_removal.get()
    if review is not None and not review.accepts(now := project_removal.preview(project)):
        raise ApiV2Error(412, "revision_changed", project_removal.CHANGED, details=now.counts())
    if state is None:
        state = store.preview_state(project)
    if approved is None:
        approved = corrections_on_removal(project, state)
    removed.update(approved.fields())
    directory = store.v2_dir(project)
    # The comparison itself may write the very re-check the person saw.
    # Accept only that exact revision of an already approved decision, read
    # in the comparison's own transaction. A later change still refuses.
    covered = set(approved.revisions)
    names = set(approved.ids) | set(approved.unverified)

    def settled(db, key):
        if key in names:
            covered.add((key, _removal_revision(db, project, key, set(approved.unreadable))))

    if not (directory / FILE).is_file() or approved.receiver is None:
        return covered
    try:
        _settle_and_send(project, directory, state, approved, settled, covered)
    except REMOVAL_ERRORS as exc:
        if isinstance(exc, ApiV2Error) and exc.code not in ("upgrade_check_failed", "record_file_unreadable"):
            raise
        if storage_full(exc, project["project_dir"]):
            raise
        # An unknown number alone never waives delivery. Only decisions explicitly
        # named for manual correction can outlive a failed write or acknowledgement.
        pending = {}
        now = corrections_on_removal(project, state, pending=pending)
        # With both revision pages unreadable neither transport nor a
        # revision-checked disconnect can work. Only an explicit approval
        # of that unknown and these exact names and bytes can finish.
        cannot_switch = "통보 설정 순번" in approved.unreadable and "통보 설정 순번" in now.unreadable
        if now.receiver and pending and (
                ("통보 순번" in now.unreadable and not cannot_switch) or not pending.keys() <= names
                or not set(now.revisions) <= covered):
            raise ApiV2Error(409, "correction_send_failed",
                             "정정 통보를 전송하지 못했습니다. 판정 번호를 다시 확인하십시오. "
                             "서버 관리자는 설정에서 통보를 해제할 수 있습니다.",
                             details=project_removal.summary(project, state, now)) from exc
    if review is not None:
        project_removal.after_settlement(project, review)
    return covered


def _settle_and_send(project, directory, state, approved, settled, covered):
    from backend.engine.runtime_process_control import runtime_state_lock
    from . import carried, inspection

    for root in inspection.home(project).glob("[!.]*"):
        if re.fullmatch("[a-f0-9]{32}", root.name) and not root.is_symlink():
            try:
                carried.settle_before_removal(project, root, state, settled=settled)
            except REMOVAL_ERRORS:
                # Only project removal can use this fallback. A single inspection still
                # has to supply its own archived summary and the words it keeps.
                carried.settle_from_ledger(project, root, settled=settled)
    if not approved.receiver:
        return
    with connection(directory) as db:
        db.execute("begin immediate")
        pending = {}
        # The write reservation keeps this reading current. A corrupt read can
        # roll back its transaction, so keep it off the writer's connection.
        current = corrections_on_removal(project, state, pending=pending)
        from . import project_removal
        if not project_removal.accepts_count(approved.count, current.count) or not set(current.revisions) <= covered:
            raise ApiV2Error(409, "project_removal_changed", "정정 통보 내역이 바뀌었습니다. 다시 확인한 뒤 삭제를 승인하십시오.",
                             details=project_removal.summary(project, state, current))
        if not pending or not current.receiver:
            return
        queued = _queue_corrections(db, pending)
    with ExitStack() as stack:
        try:
            stack.enter_context(runtime_state_lock(directory, filename="alert-delivery.lock"))
        except ValueError:
            pass   # another dispatcher has the queue
        else:
            until = time.monotonic() + ROUND_SECONDS
            for oid in queued:
                _deliver_one(directory, correction=oid)
                if time.monotonic() >= until:
                    break
    with connection(directory) as db:
        left = db.execute("select count(*) from mes.notice_pass_due where id in (select value from json_each(?))",
                          (json.dumps(list(pending)),)).fetchone()[0]
    if left:
        raise ApiV2Error(409, "corrections_pending",
                         f"전송하지 못한 판정 정정 통보가 {left}건 있어 프로젝트를 삭제하지 않았습니다. "
                         "전송이 끝난 뒤 다시 승인하십시오. 서버 관리자는 설정에서 통보를 해제할 수 있습니다.",
                         details=dict(count=left))


def _waiting_action(directory, oid, notice, until):
    """Store the safe answer itself so an expired wait never has to take the worker's lock.
    _claim and _still_newest still check its revision before the transport starts."""
    from . import carried

    now = time.time()
    if until is None:
        until = now + ACTION_WAIT_SECONDS
    elif not (now < until <= now + ACTION_WAIT_SECONDS and carried.comparing_action(
            dict(project_dir=str(directory.parent)), notice.get("runId"), notice.get("rowId"))):
        return False
    with connection(directory) as db:
        # This short comparison has its own deadline. Only unreadable settings count as held.
        db.execute("""update mes.outbox set body=?,held=0,action_until=?,due=? where id=?""",
                   (json.dumps(notice_body.decision(notice), ensure_ascii=False), until,
                    min(until, now + NOTICE_HOLD_SECONDS), oid))
    return True


def _deliver_one(directory, *, correction=None):
    """Send the next notice that is due. Returns False when there is none."""
    from . import carried, notice_follow

    if os.environ.get("MODU_UPGRADE_COMPARISON"):
        return False   # includes the direct correction path on project removal

    with connection(directory) as db:
        if correction is None and not _anything_due(db, time.time()):
            return False
        db.execute("begin immediate")
        if correction is None:
            readmit_alerts(db, time.time())
        now = time.time()
        # No decision leaves while the project's records are compared with its inspections after an upgrade.
        if correction is None:
            row = _next_notice(db, now, not carried.checking(dict(project_dir=str(directory.parent))))
        else:
            row = db.execute("""select o.id,o.body,o.attempts,h.url,h.secret,o.revision from mes.outbox o, mes.hook h
                                where h.url is not null and o.id=? and (o.due<=? or o.due>?)""",
                             (correction, now, now + DUE_HORIZON)).fetchone()
        if not row:
            return False
        oid, body, attempts, url, secret, _ = row
        until = db.execute("select action_until from mes.outbox where id=?", (oid,)).fetchone()[0]
        destination_revision = _hook_revision(db)
        # Release the write lock before contacting the receiver. Another dispatcher
        # may reclaim this attempt if the sender dies during its bounded delivery.
        db.execute("update mes.outbox set due=? where id=?",
                   (time.time() + webhook_transport.DELIVERY_SECONDS + 30, oid))
    # Pending notices from earlier versions may include user-entered names and
    # diagnostic text. Sanitize the old payload before computing its signature.
    notice = json.loads(body)
    if _attempt_kind(notice) == "decision":
        try:
            if until is not None and notice.get("verdict") == "재검" and record_recovery.UNMATCHED in notice.get("reasons", []):
                settings, published = None, _Comparing(notice)
            else:
                settings = _settings(directory)   # before the verdict is read: a change in between is seen
                published = _published(directory, notice)
            if isinstance(published, _Comparing) and _waiting_action(directory, oid, published, until):
                return True
        except (CannotTell, *ODD) as exc:   # one record: its notice waits, the others go on
            logging.warning("A queued pass cannot be compared with its project (%s); its notice is held", exc)
            with connection(directory) as db:
                db.execute("begin immediate")
                held = db.execute("select held from mes.outbox where id=?", (oid,)).fetchone()
                if held:
                    db.execute("update mes.outbox set held=held+1,due=? where id=?", (time.time() + retry_delay(held[0] + 1), oid))
            return True
        if correction is not None and published and published.get("verdict") not in NO_PASS:
            published = None
        if not published:
            with connection(directory) as db:
                db.execute("begin immediate")
                if published is None:
                    db.execute("update mes.outbox set due=?,held=0 where id=?", (time.time() + NOTICE_HOLD_SECONDS, oid))
                else:
                    _discard(db, oid, attempts, "record_missing")
            return True
        # Nothing about a person leaves the server. The notice of a line record says what the line is told (``for_line``).
        published = notice_body.decision(for_line(published) if published.get("source") == "api" else published)
        # The record can have changed since it was read.
        with connection(directory) as db:
            db.execute("begin immediate")
            claimed = _claim(db, oid, attempts, published)
        if claimed is None:
            return True
        oid, revision = claimed
        notice = {**published, NOTICE_REVISION: revision}
        body = json.dumps(notice, ensure_ascii=False)
    else:
        if notice.get("type") == "frozen_camera":
            notice.update(message=FROZEN_CAMERA, inputType="watch", consecutive=3)
        elif notice.get("type") == "input_stopped":
            from .operations_status import STUCK_MESSAGE
            if notice.get("message") not in (STUCK_MESSAGE, "검사 입력이 중지되었습니다.", "예상한 시간 안에 새 사진이 들어오지 않았습니다."):
                notice["message"] = "검사 입력 상태를 확인하십시오."
        elif notice.get("type") in OPERATIONAL_ALERTS:
            from .operations_status import STORAGE_MESSAGES
            notice["message"] = STORAGE_MESSAGES[notice["type"]]
        elif notice.get("type") in notice_body.FIELD_NOTICES:   # it can have waited while a version took the place of another
            from .field_evidence import notice_now
            notice = notice_now(notice)
        kept = notice_body.alert(notice)
        if kept != json.loads(body):
            body = json.dumps(kept, ensure_ascii=False)
    payload = body.encode()
    sig = hmac.new(secret.encode(),payload,hashlib.sha256).hexdigest()
    timestamp = str(int(time.time()))
    delivery_id = str(oid)
    signed = timestamp.encode() + b"." + delivery_id.encode() + b"." + payload
    headers = {
        "Content-Type": "application/json", "X-Modu-Signature": sig,
        "X-Modu-Timestamp": timestamp, "X-Modu-Delivery-Id": delivery_id,
        "X-Modu-Signature-V2": hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest(),
    }
    if _attempt_kind(notice) == "decision" and not _still_newest(directory, oid, attempts, notice, settings):
        return True
    # What changes from here on, while the notice is on the wire, is not held back by a lock: the correction follows
    # with a higher revision.
    status = None
    try:
        status = webhook_transport.post(url, payload, headers)
        error = None if 200 <= status < 300 else "http_error"
    except webhook_transport.DestinationError as exc:
        error = exc.code
    except TransportTimeout:
        error = "timeout"
    except (HTTPError, OSError):
        error = "request_failed"
    attempted_at = datetime.fromtimestamp(time.time(), timezone.utc).isoformat()
    with connection(directory) as db:
        db.execute("begin immediate")
        if not db.execute("select 1 from mes.outbox where id=? and attempts=?", (oid, attempts)).fetchone():
            return True
        # A retained alert may already have left for the previous receiver. Never show its
        # response as a delivery to the newly configured destination.
        if destination_revision == _hook_revision(db):
            if error is None and _attempt_kind(notice) == "decision":
                if _notice_revision(db, notice["decisionId"]) == notice[NOTICE_REVISION]:
                    notice_follow.delivered(db, notice)
                    if notice.get("verdict") in NO_PASS or notice.get("sorting") is True:
                        db.execute("delete from mes.notice_pass_due where id=?", (notice["decisionId"],))
                        db.execute("delete from mes.notice_corrections where id=?", (notice["decisionId"],))
            if not _attempt_has_kind(db):
                db.execute("alter table mes.delivery_attempts add column kind text")
            db.execute("""insert into mes.delivery_attempts(outbox_id,at,attempt,http_status,error,kind)
                          values(?,?,?,?,?,?)""", (oid, attempted_at, attempts + 1, status, error,
                                                   _attempt_kind(notice)))
        db.execute("delete from mes.delivery_attempts where id <= (select max(id)-20 from mes.delivery_attempts)")
        retryable = notice.get("type") in RETRYABLE_ALERTS
        exhausted = retryable and attempts + 1 >= ALERT_ATTEMPT_LIMIT
        if error is not None and retryable:
            db.execute("insert or ignore into mes.alert_first_failure values(?,?)", (oid, time.time()))
        if error is None:
            db.execute("delete from mes.alert_first_failure where id=?", (oid,))
            db.execute("delete from mes.alert_round_start where id=?", (oid,))
        if error is not None and exhausted:
            db.execute("insert into mes.failed_alerts values(?,?,?,?,?)",
                       (oid, notice["type"], body, attempted_at, attempts + 1))
        if error is None or exhausted:
            db.execute("delete from mes.manual_alert_round where id=?", (oid,))
            db.execute("delete from mes.outbox where id=?",(oid,))
        else:
            db.execute("update mes.outbox set attempts=attempts+1,due=? where id=?",
                       (time.time() + retry_delay(attempts + 1), oid))
    return True


def opening(directory):
    """Leave this project's ledger to its start, without delaying other projects' deliveries."""
    from . import carried
    return carried.checking(dict(project_dir=str(directory.parent))) is not None


def _next_round(directory):
    """When the delivery loop has to come back to this project although nothing is written in it (monotonic). None: at once.
    A queue that is not empty keeps its own times in the ledger, so such a project is asked in every round, as ever."""
    from . import notice_follow

    began = time.monotonic()
    with connection(directory) as db:
        if (db.execute("select 1 from mes.drift_dirty limit 1").fetchone()
                or db.execute("select 1 from mes.hook where url is not null").fetchone() and (
                    db.execute("select 1 from mes.outbox limit 1").fetchone()
                    or db.execute("select 1 from mes.failed_alerts limit 1").fetchone())):
            return None
        wait = notice_follow.next_round(directory, db)
    return float("inf") if wait is None else began + wait if wait else None


def dispatch(app):
    stop = app.state.inspection_shutdown
    answers_a_line = release_gate.line()
    if not answers_a_line:
        logging.warning("라인 연동이 잠겨 있어 답 복구, 라인 알림, 라인 사진 정리, 응답 시간 기록을 실행하지 않습니다.")
    def loop():
        from . import line_answers, operations_status, unstarted

        next_input_check = 0.
        inputs, notices = at_rest.Resting(), at_rest.Resting()
        while not stop.wait(.25):
            if time.monotonic() >= next_input_check:
                next_input_check = time.monotonic() + 5
                common, jobs = operations_status.of_the_installation(app.state.project_dir)
                for folder in Path(app.state.project_dir).glob("*/v2"):
                    if stop.is_set():
                        return
                    if folder.is_symlink() or folder.parent.is_symlink():
                        continue
                    # One damaged project (any error, a record that is not an object included) is logged and
                    # skipped: it must never end this loop, which delivers every project's alerts.
                    with unstarted.logged(folder, "Inspection input status unavailable"):
                        if opening(folder):
                            continue
                        marks, at = None, at_rest.now()
                        if not answers_a_line and common is not None:
                            marks = (at_rest.records(folder), at_rest.inspections(folder), jobs.get(str(folder.parent), ()),
                                     at_rest.by_heart(folder))
                        if marks is None:
                            inputs.drop(folder)
                        elif inputs.holds(folder, marks, common):
                            continue
                        manifest = json.loads((folder.parent / "project.json").read_text(encoding="utf-8"))
                        project = dict(id=manifest["id"], task=manifest["task"], project_dir=str(folder.parent))
                        if answers_a_line:
                            line_answers.recover(project)
                        waits = operations_status.queue_alerts(project)
                        if marks is not None:
                            inputs.keep(folder, marks, at, None if waits or unstarted.failing(folder) else float("inf"), common)
            for directory in at_rest.ledgers(app.state.project_dir):
                if stop.is_set():
                    return
                with unstarted.logged(directory, "Decision delivery ledger unavailable"):
                    at, marks = at_rest.now(), (at_rest.records(directory), at_rest.by_heart(directory))
                    if notices.holds(directory, marks) or at_rest.linked(directory) or opening(directory):
                        continue
                    from .drift import queue_alerts
                    with unstarted.logged(directory, "Drift evidence unavailable"):
                        queue_alerts(directory)
                    # A change of a setting can concern many records at once: more than one notice in a round,
                    # as long as the receiver takes them quickly.
                    until = time.monotonic() + ROUND_SECONDS
                    while deliver(directory) and time.monotonic() < until and not stop.is_set():
                        pass
                    if at_rest.settled(marks, at):
                        notices.keep(directory, marks, at, None if unstarted.failing(directory) else _next_round(directory))
    thread = threading.Thread(target=loop,name="InspectionWebhook",daemon=True)
    thread.start()
    background(app, thread)
    from .alert_mail import dispatch as mail_dispatch; mail_dispatch(app)


def background(app, thread):
    """Loops that open project stores are waited for when the service stops (backend.main), so that
    nothing of a stopped service is still reading or writing a store."""
    if not hasattr(app.state, "inspection_threads"):
        app.state.inspection_threads = []
    app.state.inspection_threads.append(thread)
