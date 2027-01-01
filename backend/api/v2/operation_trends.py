"""Operation trends: daily yield and review rate, defect Pareto, the hold-period comparison of the
model's own pass judgment with people's decisions, and search by part number or photo name.

Every ledger write keeps one compact fact row and quarter-hour totals (UTC). A year of decisions is
then read from at most 35,136 small rows per model instead of the JSON bodies, and days follow the
server's time zone. The comparison is a record of what people decided; it never changes, and is
never a reason to change, the automatic pass rule.
"""
from contextlib import closing, contextmanager
from datetime import date, datetime, timedelta, timezone
import json
import logging
from pathlib import Path
import re
import sqlite3
import threading
import time
from typing import Literal
from unicodedata import normalize

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel

from backend.assistant.catalogue import policy
from backend.kept_line_photos import which_kept
from . import at_rest, decision_records, field_evidence, leaving, line_flights, read_form, record_wait, review_claims, review_counts, routes, store, stored_values, verdicts, waiting_records
from .decision_records import DecisionRecord
from .operation_time import midnight_utc, server_zone, zone_name
from .errors import ApiV2Error

router = APIRouter(prefix="/projects/{project_id}")

FINAL = {"합격": "P", "불합격": "F"}
MODEL_LABEL = stored_values.VERDICTS
TOTALS = ("total", "pass", "fail", "pending", "routed", "held", "held_ok", "held_ng", "held_open", "basis_unknown")
MISS_EVIDENCE = 20
MAX_DAYS = 366


def schema(db):
    db.execute("""create table if not exists mes.trend_facts(
        id text primary key, at text not null, q text not null, model text not null, trial integer not null,
        final text not null, routed integer not null, would_pass integer, held integer not null,
        human text, part text collate nocase, name text collate nocase, types text not null,
        disputed integer not null default 0, miss integer)""")
    present = {row[1] for row in db.execute("pragma mes.table_info(trend_facts)")}
    for column in ("disputed integer not null default 0", "miss integer"):
        if column.split()[0] not in present:
            db.execute(f"alter table mes.trend_facts add column {column}")
    db.execute("create index if not exists mes.trend_facts_at on trend_facts(at, id)")
    db.execute("create index if not exists mes.trend_facts_part on trend_facts(part, at) where part is not null")
    db.execute("create index if not exists mes.trend_facts_name on trend_facts(name, at)")
    # Under its own name: the one dropped here is of an earlier version. Making it again under that name would write to
    # the ledger at every start.
    db.execute("drop index if exists mes.trend_facts_miss")
    db.execute("create index if not exists mes.trend_facts_model_miss on trend_facts(model) where miss=1")
    db.execute("create index if not exists mes.trend_facts_held_miss on trend_facts(model, at) where held=1 and miss=1")
    db.execute(f"""create table if not exists mes.trend_totals(q text not null, model text not null,
        {", ".join(f"{column} integer not null default 0" for column in TOTALS)},
        primary key(q, model))""")
    db.execute("""create table if not exists mes.trend_types(q text not null, model text not null, type text not null,
        n integer not null, primary key(q, model, type))""")
    db.execute("""create table if not exists mes.trend_line_reviews(
        id text primary key, unreadable integer not null)""")
    # Only unresolved production photos. Look up deleted runs without opening inspection
    # directories or rereading years of decision bodies on every overview refresh.
    db.execute("""create table if not exists mes.trend_run_reviews(
        run text not null, photo text not null, q text not null, model text not null,
        pending integer not null, held_open integer not null, primary key(run, photo)) without rowid""")
    # Progress of the one-time fill for records written before the facts were kept.
    db.execute("""create table if not exists mes.trend_ready(id integer primary key,
        last integer not null default 0, done integer not null default 0)""")

    # Independent of trend_ready. An upgrade can serve the existing figures during this fill.
    from . import drift_days
    db.execute("savepoint lookup_schema")
    try:
        drift_days.schema(db)
        db.execute("create table if not exists mes.trend_lookup_fill(id integer primary key, last integer, done integer)")
        if db.execute("""select count(*) from mes.sqlite_master
                         where name in ('trend_lookup','sheet_choices','trend_waiting')""").fetchone()[0] != 3:
            db.execute("delete from mes.trend_lookup_fill")
        db.execute("""create table if not exists mes.trend_lookup(
            id text primary key, digest text, check_q text, dirty integer not null) without rowid""")
        waiting_records.schema(db)
        db.execute("create index if not exists mes.trend_digest on trend_lookup(digest) where digest is not null")
        db.execute("create index if not exists mes.trend_checks on trend_lookup(check_q) where check_q is not null")
        db.execute("create index if not exists mes.trend_dirty on trend_lookup(id) where dirty=1")
        # The same background fill and dirty bit cover the narrow evaluation selection, too.
        db.execute("""create table if not exists mes.sheet_choices(
            id text primary key, model text, moment text, arrived text, criterion text, revision integer)""")
        db.execute("create index if not exists mes.sheet_newest on sheet_choices(model,moment,id)")
        db.execute("""create trigger if not exists mes.sheet_delete after delete on decisions
            begin delete from sheet_choices where id=old.id; end""")
        db.execute("""create trigger if not exists mes.sheet_move after update of id on decisions
            begin delete from sheet_choices where id=old.id; end""")
        # A repair or a write outside record() must still be seen immediately by both readers.
        for event in ("insert", "update"):
            db.execute(f"""create trigger if not exists mes.trend_lookup_{event} after {event} on decisions
                when new.id is not null begin
                    insert into trend_lookup(id,dirty) values(new.id,1)
                    on conflict(id) do update set digest=null,check_q=null,dirty=1;
                end""")
        db.execute("""create trigger if not exists mes.trend_lookup_delete after delete on decisions
            begin delete from trend_lookup where id=old.id; end""")
        if not db.execute("select 1 from mes.trend_lookup_fill where id=?", (LOOKUP_REVISION,)).fetchone():
            # Revisions share one table. A rollback must rebuild too, even after a partial fill.
            db.execute("delete from mes.trend_lookup_fill")
            db.execute("insert into mes.trend_lookup_fill values(?,0,not exists(select 1 from mes.decisions))",
                       (LOOKUP_REVISION,))
    except BaseException:
        db.execute("rollback to lookup_schema")
        raise
    finally:
        db.execute("release lookup_schema")


def lookup_ready(db):
    return bool(db.execute("select 1 from mes.sqlite_master where name='trend_lookup_fill'").fetchone()
                and db.execute("select 1 from mes.trend_lookup_fill where id=? and done=1", (LOOKUP_REVISION,)).fetchone())


def _lookup(db, identifier, item, row, *, mark=True):
    """Returns the quarter of a pass that may count as none now, or None."""
    # A person's pass on a line depends only on the record (PASS_CONDITIONS), and so does what its sample assignment says
    # of any line pass (``decision_records.line_sample_held``). On an inspection
    # it can depend on the current catalogue. Keep those candidates for the original live check.
    line = isinstance(item, dict) and item.get("source") == "api"
    digest = item.get("photoHash") if line else None
    check = None
    if row and not row["trial"] and row["final"] == "P" and (
            row["human"] == "OK" or line and decision_records.line_sample_held(item)):
        check = row["q"]
        try:
            if line and not decision_records.counts_no_pass(item, {}):
                check = None
        except decision_records.ODD:
            pass  # Keep a damaged pass for the live reader too.
    if identifier is None:
        return check
    if mark:
        waiting_records.mark(db, "id=?", (identifier,))
    if not isinstance(digest, str) or not digest.isascii() and any(0xd800 <= ord(ch) <= 0xdfff for ch in digest):
        digest = None
    from .evaluation_records import index_choice
    index_choice(db, identifier, item)
    if digest or check:
        db.execute("insert or replace into mes.trend_lookup values(?,?,?,0)", (identifier, digest, check))
    else:
        db.execute("delete from mes.trend_lookup where id=?", (identifier,))
    return check


def _dirty_lookup(db):
    return db.execute("select 1 from mes.trend_lookup where dirty=1 limit 1").fetchone() is not None


def _steps():
    """The rows of each step of one hold of the ledger. What a row costs depends on the record and on the machine, so the
    time ends the hold, and the number of rows only where they are quick."""
    began = time.monotonic()
    until, left = began + FILL_HOLD, FILL_CHUNK
    while left > 0:
        yield min(FILL_STEP, left)
        left -= FILL_STEP
        now = time.monotonic()
        if now + (now - began) > until:   # another one would end too late
            return
        began = now


def _fill_lookup(db):
    """One background chunk. After the revision fill, catch writes that skipped record()."""
    ready = lookup_ready(db)
    if ready and not _dirty_lookup(db):
        return True
    db.execute("begin immediate")
    chunk = not ready
    for size in _steps():
        if chunk:
            last, = db.execute("select last from mes.trend_lookup_fill where id=?", (LOOKUP_REVISION,)).fetchone()
            rows = db.execute("""select d.id,d.body,f.trial,f.final,f.human,f.q,d.rowid from mes.decisions d
                left join mes.trend_facts f on f.id=d.id where d.rowid>? order by d.rowid limit ?""",
                              (last, size)).fetchall()
            ready = len(rows) < size
            if rows:
                waiting_records.mark(db, "rowid>? and rowid<=?", (last, rows[-1][-1]))
            db.execute("update mes.trend_lookup_fill set last=?,done=? where id=?",
                       (rows[-1][-1] if rows else last, ready, LOOKUP_REVISION))
        else:
            rows = db.execute("""select l.id,d.body,f.trial,f.final,f.human,f.q from mes.trend_lookup l
                left join mes.decisions d on d.id=l.id left join mes.trend_facts f on f.id=l.id
                where l.dirty=1 order by l.id limit ?""", (size,)).fetchall()
        for identifier, body, trial, final, human, q, *_ in rows:
            item, facts = decision_records.record_recovery.readable(body), dict(trial=trial, final=final, human=human, q=q)
            check = _lookup(db, identifier, item, facts, mark=not chunk)
            if not chunk:
                from . import drift_days
                drift_days.record(db, identifier)
            # Of the passes only those that count as none (``check``) can wait, and no earlier version had a row for a pass:
            # the filling leaves the many others alone.
            if (trial is not None and isinstance(item, dict) and item.get("source") == "api"
                    and (not chunk or final == "R" or check)):
                _index_line_review(db, identifier, facts, "api", item)
        if len(rows) < size:
            break
    done = ready and not _dirty_lookup(db)
    if chunk and ready:
        waiting_records.check_numbers(db)
    db.commit()
    return done


# A calendar date or a local wall time alone cannot identify the server's inspection day.
_INSTANT = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?"
                      r"(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])")


def decision_time_utc(at):
    if not isinstance(at, str) or not _INSTANT.fullmatch(at):
        raise ValueError("missing or invalid inspection instant")
    return datetime.fromisoformat(at).astimezone(timezone.utc)


def quarter(at):
    """UTC quarter-hour bucket of an ISO 8601 instant, as YYYY-MM-DDTHH:MM."""
    return _quarter(decision_time_utc(at))


def _quarter(moment):
    return moment.isoformat(timespec="minutes")[:14] + f"{moment.minute // 15 * 15:02d}"


def repeated_decision(item):
    """Whether the photo took over a person's decision when it was inspected: that decision is older than the record."""
    try:
        return decision_time_utc(item["overrideHistory"][0]["at"]) < decision_time_utc(item["time"])
    except (KeyError, TypeError, ValueError, AttributeError):
        return bool(item.get("decisionSourceRun"))


def initial_verdict(item):
    """The verdict before any person decided: 합격, 불합격 or 재검. No later decision or undo changes it."""
    if item.get("rejectSample"):
        return "재검"
    if (item.get("source") in ("run", "watch") and item.get("overrideHistory")
            and item.get("modelVerdict") in ("OK", "NG")):
        # ``initialVerdict`` of such a record follows the re-check that stands now, so after an undo it says 재검 of a
        # photo that was passed automatically. The assignment made at the inspection does not change: a good photo that
        # was not passed then was held for a person, unless it repeated an earlier decision.
        # A record without that assignment cannot say so: the 재검 it names stands, never a pass nobody recorded.
        automatic = field_evidence.assigned(item).get("automaticPass")
        held = (item["modelVerdict"] == "OK" and not repeated_decision(item)
                and (automatic is False or (automatic is None and item.get("initialVerdict") == "재검")))
        return "재검" if held else MODEL_LABEL[item["modelVerdict"]]
    if item.get("initialVerdict"):
        return item["initialVerdict"]
    if item.get("source") == "api":
        return item.get("verdict") if item.get("humanVerdict") is None else "재검"
    # Folder and live records keep the policy-applied verdict as the model verdict.
    return MODEL_LABEL.get(item.get("modelVerdict"), "재검")


def defect_types(item, passed):
    names = {}
    for region in item.get("regions") or []:
        if isinstance(region, dict):
            name = region.get("cls") or region.get("label")
            if isinstance(name, str) and (label := name.strip()):
                names[label] = None
    prediction = item.get("prediction")
    # The good label is never a defect kind: a classifier that saw "good" below the pass cut-off did not pass the
    # photo, but when a person then rejects it the record has no defect kind (counted as untyped).
    normal = (item.get("policy") or {}).get("normalLabel")
    if (not names and passed is False and isinstance(prediction, str) and prediction.strip()
            and prediction.strip() != (normal.strip() if isinstance(normal, str) else normal)):
        names[prediction.strip()] = None
    # A prefix can also be a valid, different label. Mark a damaged record as
    # uncertain instead of assigning its rejection to that other defect.
    if any(len(label) > store.MAX_LABEL for label in names):
        raise ValueError("invalid defect label length")
    return list(names)


def fact(item, *, sent=None):
    """``sent``: whether the photo went to a person when it was inspected, as recorded before anyone decided on it."""
    item = stored_values.record(item)
    if item.get("source") not in ("api", "watch", "run") or not item["decisionId"]:
        raise ValueError("unrecognized decision")
    # The trends have a separate count of records that cannot be placed in
    # their original cohort. Do not count a replacement word as an observation.
    if item.bad.intersection(("modelId", "trial", "sorting", "name", "partId", "verdict")):
        raise ValueError("unrecognized decision fields")
    verdict = stored_values.verdict(item.get("verdict"))
    # Keep skipped arrivals searchable by name and date. They were never inspected.
    if item["source"] == "watch" and verdict == "건너뜀" and item.get("reasons") == ["duplicate_content"]:
        moment = decision_time_utc(item["time"])
        return dict(id=item["decisionId"], at=moment.isoformat(), q=_quarter(moment), model=item["modelId"],
                    trial=0, final="X", routed=0, would_pass=None, held=0, human=None, miss=0, part=None,
                    name=normalize("NFC", item["name"]), types="[]", disputed=0)
    initial = initial_verdict(item)
    initial = stored_values.verdict(initial)
    sorting = item.get("sorting")
    category = (sorting and isinstance(verdict, str) and verdict.startswith("분류 · ")
                and verdict.removeprefix("분류 · ").strip())
    if (not category and verdict not in (*FINAL, "재검")) or initial not in (*FINAL, "재검"):
        raise ValueError("unrecognized verdict")
    passed = field_evidence.model_passed(item)
    routed = initial == "재검" if sent is None else sent
    assignment = field_evidence.assigned(item)
    audit = assignment.get("stream") == "audit" and not assignment.get("withdrawn")
    human = item.get("humanVerdict") if item.get("humanVerdict") in ("OK", "NG") else None
    unproven = verdicts.capture_unproven(item)
    if human == "OK" and unproven:
        human = None   # their opinion: it confirms no pass (``decision_records.show_verdict``)
    # Beside the last decision, never in its place: one manager's later pass does not settle a defect somebody else
    # found. None: a person found a defect and the record cannot tell what the model saw.
    miss = field_evidence.missed_defect(item)
    final = FINAL.get(verdict, "R")
    if final == "P" and unproven:
        final = "R"   # no pass, whatever an earlier version stored
    # A replaced watch photo closed with a note retains its review verdict and routing history.
    handled = item.get("handled")
    if (item["source"] == "watch" and verdict == "재검" and isinstance(handled, dict)
            and all(isinstance(handled.get(k), str) and handled[k].strip() for k in ("note", "at", "by"))):
        final = "H"
    if final == "P" and human is None and _unsupported_pass(item):
        final = "R"   # its row reads re-check at every exit, and nothing but the record itself says so
    if sorting:
        # Category assignments have no yield. Keep outstanding reviews searchable.
        final = "Q" if verdict == "재검" else "S"
        human, miss = None, False
    # Only search keys use NFC. Keep decision bodies, grouping identifiers and filenames unchanged.
    part = normalize("NFC", item["partId"]) if item.get("partId") else None
    name = normalize("NFC", item.get("name", ""))
    # The search range and cursor compare text. Keep its UTC ordering independent of the original offset.
    moment = decision_time_utc(item["time"])
    return dict(id=item["decisionId"], at=moment.isoformat(), q=_quarter(moment), model=item.get("modelId") or "",
                trial=int(bool(item.get("trial"))), final=final, routed=int(routed),
                would_pass=None if passed is None else int(passed),
                held=int(routed and passed is True and not audit), human=human,
                miss=None if miss is None else int(miss), part=part,
                name=name, types=json.dumps(defect_types(item, passed), ensure_ascii=False), disputed=_disputed(item, verdict))


def _unsupported_pass(item):
    """Is this a pass of the model (or one it repeats) whose own record cannot be read as a pass? Every row, search and
    export shows it as re-check (``decision_records.pass_held``). Without a person's good that answer depends on nothing
    but the record, so it is kept with it; the passes of people are asked anew each time (``_waiting_passes``)."""
    try:
        return decision_records.pass_held(item, {}) is not None
    except decision_records.ODD:
        return True


def _disputed(item, verdict):
    """Does somebody's word against passing stand on a line record that waits for a person? Nothing is counted by it: it is there for a
    start that finds the record unreadable and its word on the picture gone (``record_recovery.line_record``)."""
    if item["source"] != "api" or verdict != "재검" or not item.get("overrideHistory"):
        return 0
    try:
        return int(bool(verdicts.line(item)["standing"]["objections"]))
    except decision_records.ODD:
        return 1


def held_as(row):
    """Which of the three counts a held photo is in: ``held_ok`` (people passed it), ``held_ng`` (a miss) or
    ``held_open``. None: it was not held. The one place that says so: ``_apply`` counts by it, and only what it counted
    as passed can be taken out of the passed again (a pass that waits for its second person).

    A miss is one whatever the last decision says (``field_evidence.missed_defect``). A row of before the miss had a
    column is taken out the way it was put in."""
    if not row["held"]:
        return None
    if row["miss"]:
        return "held_ng"
    return {"OK": "held_ok", "NG": "held_ng"}.get(row["human"], "held_open")


def _apply(db, row, sign):
    if row["trial"] or row["final"] in ("Q", "S", "X"):
        return
    held, counted = row["held"], held_as(row)
    values = dict(total=1, pass_=row["final"] == "P", fail=row["final"] == "F", pending=row["final"] == "R",
                  routed=row["routed"], held=held, held_ok=counted == "held_ok",
                  held_ng=counted == "held_ng", held_open=counted == "held_open",
                  basis_unknown=bool(row["routed"] and row["would_pass"] is None))
    numbers = [sign * int(bool(values["pass_" if column == "pass" else column])) for column in TOTALS]
    db.execute(f"""insert into mes.trend_totals(q, model, {", ".join(TOTALS)}) values(?, ?, {", ".join("?" * len(TOTALS))})
                   on conflict(q, model) do update set {", ".join(f"{c}={c}+excluded.{c}" for c in TOTALS)}""",
               (row["q"], row["model"], *numbers))
    if row["final"] != "F":
        return
    for name in json.loads(row["types"]) or [""]:
        db.execute("""insert into mes.trend_types values(?, ?, ?, ?)
                      on conflict(q, model, type) do update set n=n+excluded.n""", (row["q"], row["model"], name, sign))


COLUMNS = ("id", "at", "q", "model", "trial", "final", "routed", "would_pass", "held", "human", "part", "name", "types",
           "disputed", "miss")


def _row(values):
    return dict(zip(COLUMNS, values))


def _index_line_review(db, identifier, row, source, item=None):
    """The line records that wait for a person, for the number of the overview: ``waiting_records.line_asked``, and the re-checks
    nobody has decided that no page can offer. An unreadable record might be a line request. Never count it as resolved."""
    if row is None:
        db.execute("insert or replace into mes.trend_line_reviews values(?, 1)", (identifier,))
    elif source == "api" and not row["trial"] and row["final"] in ("R", "P") and (
            row["final"] == "R" and (item.get("humanVerdict") != "OK" or stored_values.marks(stored_values.record(item)))
            or waiting_records.asks(item)):
        db.execute("insert or replace into mes.trend_line_reviews values(?, 0)", (identifier,))
    else:
        db.execute("delete from mes.trend_line_reviews where id=?", (identifier,))


def _index_run_review(db, identifier, row, source):
    # run_record uses "<inspection>-<photo>" even when the body predates runId.
    if not isinstance(identifier, str) or "-" not in identifier:
        return
    run, photo = identifier.rsplit("-", 1)
    if row and source in ("run", "watch") and not row["trial"]:
        pending = row["final"] == "R"
        held_open = row["held"] and row["human"] is None and row["miss"] != 1
        if pending or held_open:
            db.execute("insert or replace into mes.trend_run_reviews values(?, ?, ?, ?, ?, ?)",
                       (run, photo, row["q"], row["model"], int(pending), int(held_open)))
            return
    db.execute("delete from mes.trend_run_reviews where run=? and photo=?", (run, photo))


def _reconcile(db, identifier, item, *, keep_first=False):
    """Update the derived rows atomically. A bad replacement must undo the old count too.

    ``keep_first``: the stored row was written with the inspection, so what it says of the first verdict stands."""
    old = db.execute(f"select {', '.join(COLUMNS)} from mes.trend_facts where id=?", (identifier,)).fetchone()
    try:
        sent = (bool(_row(old)["routed"]) if keep_first and old and isinstance(item, dict)
                and item.get("source") in ("run", "watch") and item.get("overrideHistory")
                and item.get("modelVerdict") in ("OK", "NG") else None)
        row = fact(item, sent=sent) if isinstance(item, dict) and item.get("decisionId") == identifier else None
        # JSON escapes can contain lone UTF-16 surrogates. Never let a single bad string abort the fill.
        if row:
            for field in ("name", "part", "model", "types"):
                if row[field]:
                    row[field].encode("utf-8")
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
        row = None
    source = item["source"] if row else None
    _index_line_review(db, identifier, row, source, item)
    _index_run_review(db, identifier, row, source)
    if keep_first or lookup_ready(db):
        _lookup(db, identifier, item, row)
    if old:
        previous = _row(old)
        if row == previous:
            return
        _apply(db, previous, -1)
    if row is None:
        if old:
            db.execute("delete from mes.trend_facts where id=?", (identifier,))
        return
    db.execute(f"insert or replace into mes.trend_facts({', '.join(COLUMNS)}) values({', '.join('?' * len(COLUMNS))})",
               tuple(row[c] for c in COLUMNS))
    _apply(db, row, 1)


def record(db, item):
    """Keep the original decision even when the trend report cannot interpret it."""
    identifier = item.get("decisionId")
    if identifier is not None:
        ready = db.execute("select done from mes.trend_ready where id=?", (FILL_REVISION,)).fetchone()
        _reconcile(db, identifier, item, keep_first=bool(ready and ready[0]))
        from . import drift_days
        drift_days.record(db, identifier)


# Reconcile the older indexes. Revision 5 truncated long labels, revision 6 did not distinguish historical sorting runs
# from yield decisions, revision 7 let an undo change the first verdict and took values of another form as they stood, and
# revisions 8 to 11 were made by versions of which each lacked what another one counts: the first verdict of a photo, the
# defect that one person found and another one passed (``miss``), a watch photo that was closed with a note (H), and a pass
# of the model whose record cannot be read as one, which counts with the photos that wait, as its row says.
FILL_REVISION = 12
# One number for everything the lookup fill writes. Raise it when one of these would write another row for the same record:
# - ``trend_lookup``: pass_held on a line (PASS_CONDITIONS, verdicts.line or stored_values.record; 4: a word of nobody behind
#   an undo of the earlier form; 5: ``line_sample_held``) and the photo's digest;
# - ``sheet_choices`` (since 2): the fields used by evaluation_records.index_choice;
# - ``trend_waiting`` (since 3): a condition of ``waiting_records`` (5: a line pass whose sample assignment says nothing waits,
#   and a re-check that a person passed is no longer among the waiting ones of ``trend_line_reviews``;
#   6: ``PASSED``, the model's own passes by what the change watch is asked with, and a settlement that leaves a reject standing;
#   7: a line pass is none while ``release_gate.line()`` is closed; 8: ``_open_photo``, what the review list shows of a re-check).
# Revision 2 came with the partial index ``reviewed_photo_page`` too. SQLite keeps that one itself: it needs no fill.
# 9: both spellings of stored verdicts, and distinct model settings within one intake.
# 10: ``UNREAD`` names JSON that is no record as well.
LOOKUP_REVISION = 10
# A line decision waits while a chunk holds the ledger, and the line gets its answer within a second.
FILL_CHUNK = 2000
FILL_STEP = 100
FILL_HOLD = 0.25
FILL_SECONDS = 4.0
READING_SECONDS = 20.0  # in a private copy, which starts from the beginning each time
# Pause after each chunk, longer than SQLite's longest busy-retry sleep (100 ms), so a line
# decision waiting for the write lock always gets it before the next chunk starts.
FILL_PAUSE = 0.12
# A line request takes the project and the ledger several times. The next chunk waits until it is answered, so that it meets
# one chunk and not several, and at most this long: lines that never rest, or a photo that takes long, do not end the filling.
FILL_GIVES_WAY = 1.0
RESCAN_SECONDS = 5


FILLING = "Decision index not filled"   # the step under which the page of the operation names it (``unstarted``)
UNPREPARED = ("이전 결정 기록을 정리하지 못해 확인할 목록과 건수를 표시할 수 없습니다. 서버 관리자가 저장 공간과 기록 파일의 권한을 "
              "확인해야 합니다. 원인을 없애면 서버가 스스로 다시 정리합니다.")


def preparing(directory, message):
    """What is said while the index of a ledger is not complete. That it is being prepared only while waiting can end it: from an
    attempt that failed until one succeeds nobody can say when, and the project cannot be answered for."""
    from . import unstarted

    if unstarted.step_failed(directory, FILLING):
        return ApiV2Error(503, "storage_unavailable", UNPREPARED)
    return ApiV2Error(503, "records_preparing", message)


BUSY = "busy"   # a request has the project. A line sends one a second, so the next try is soon and not at the next listing.


def _help_lookup(project):
    """Give a short, already migrated ledger one turn. Never migrate, create a file or wait for a writer here. Returns what
    kept the ledger from opening this time: the page has it open itself, so that alone is no answer about its records."""
    from . import unstarted

    directory = store.v2_dir(project)
    path = directory / decision_records.FILE
    lock = store.project_lock(project)
    if read_form.active() or path.is_symlink() or line_flights.any_request() or not lock.acquire(blocking=False):
        return
    try:
        with closing(sqlite3.connect(":memory:", uri=True, timeout=0, factory=record_wait.Ledger)) as db:
            decision_records.record_recovery.as_text(db, directory)
            db.execute("attach database ? as mes", (path.as_uri() + "?mode=rw",))
            if db.execute("""select count(*) from mes.sqlite_master where
                    name in ('trend_lookup_fill','trend_waiting','trend_lookup','trend_facts','sheet_choices')""").fetchone()[0] != 5:
                return
            row = db.execute("select last,done from mes.trend_lookup_fill where id=?", (LOOKUP_REVISION,)).fetchone()
            if not row or (not row[1] and db.execute(
                    "select 1 from mes.decisions where rowid>? limit 1 offset ?", (row[0], FILL_CHUNK)).fetchone()):
                return
            # Unlinked rejects use trend_facts to find the human passes they hold.
            # Never publish a new lookup ahead of its facts, even on a first start.
            if prepare(db, budget=0, directory=directory) is None:
                _fill_lookup(db)
            unstarted.works(directory, FILLING)
    except sqlite3.OperationalError as exc:
        if getattr(exc, "sqlite_errorcode", 0) & 255 == sqlite3.SQLITE_CANTOPEN:
            return exc
        if not record_wait.busy(exc):
            raise
    finally:
        lock.release()


def begin_complete(db, project, deadline=None):
    """Begin a snapshot fit to list or count. Drop it before waiting so the writer can finish."""
    from . import held_now, shared_cards, unstarted

    helped = False
    if deadline is None:
        deadline = time.monotonic() + FILL_SECONDS
    deadline, shut = record_wait.fill_until(deadline), None
    while True:
        db.execute("begin")
        if (not db.execute("select 1 from mes.decisions limit 1").fetchone()
                or waiting_records.ready(db) and not db.execute(
                    "select 1 from mes.trend_lookup where dirty=1 limit 1 offset ?", (held_now.UNINDEXED,)).fetchone()):
            return
        db.rollback()
        if record_wait.gone():
            raise shared_cards.Gone
        left = deadline - time.monotonic()
        if left <= 0 and shut is not None:
            raise shut   # it did not open to the end: that is why nothing was prepared
        # After an attempt that failed the request makes its own, which can find the cause gone. It waits for no other.
        # A ledger that only did not open for that attempt is tried again until the time is up.
        if left <= 0 or helped and shut is None and unstarted.step_failed(store.v2_dir(project), FILLING):
            raise preparing(store.v2_dir(project), held_now.PREPARING)
        if left > FILL_HOLD:
            shut = _help_lookup(project)
        helped = True
        time.sleep(max(0, min(FILL_PAUSE, deadline - time.monotonic())))


def _ledger_stamp(file):
    """A repair can commit on the very same inode after we last finished."""
    found = at_rest.store_mark(file)
    if not (found and isinstance(found[0], tuple)):
        raise FileNotFoundError(file)
    return found


def _fill_step(folder, stop, finished):
    """One turn. Hold the deletion lock only for this step, never for the pause or another project."""
    from . import carried, drift_days, pass_stops, unstarted, waiting_order

    directory = folder / "v2"
    file = directory / decision_records.FILE
    manifest = folder / "project.json"
    if (folder.name.startswith(".") or folder.is_symlink() or directory.is_symlink() or file.is_symlink()
            or not file.is_file()):
        return
    identity = _ledger_stamp(file)
    if finished.get(folder) == identity:
        return
    finished.pop(folder, None)
    lock = store.project_lock(dict(project_dir=folder))
    if not lock.acquire(timeout=.02):
        return BUSY
    try:
        # A delete or an archive publication may have taken place since the directory listing.
        if (stop.is_set() or folder.is_symlink() or directory.is_symlink() or file.is_symlink()
                or manifest.is_symlink() or not manifest.is_file() or (directory / "state.json").is_symlink()
                or not store.is_v2_project(folder) or not file.is_file() or unstarted.held(folder)):
            return
        project = json.loads(manifest.read_text(encoding="utf-8"))
        if not isinstance(project, dict) or not project.get("id") or not project.get("task"):
            return
        project["project_dir"] = str(folder)
        if pass_stops.starting(project) or carried.checking(project) is not None:
            return
        # Even attaching the ledger can wait for a lock. Yield to the next project promptly.
        with closing(sqlite3.connect(":memory:", timeout=.2, factory=record_wait.Ledger)) as db:
            decision_records.attach(db, directory)
            if stop.is_set():
                return
            changes = db.total_changes
            if prepare(db, budget=0, directory=directory) is None and _fill_lookup(db) and drift_days.fill(db):
                # Keep the stamp from after our own writes, before the final
                # check. A concurrent repair either shows here or changes it.
                after = _ledger_stamp(file)
                if after[0][:2] != identity[0][:2] or not lookup_ready(db) or _dirty_lookup(db):
                    return False
                # The first page after a start does not wait for the order of a large ledger to be read.
                if not waiting_order.prepared(db, file, time.monotonic() + FILL_HOLD):
                    return False
                finished[folder] = after
                # An index already complete at startup took no write lock and needs no pause.
                return True if db.total_changes != changes else None
            return False
    finally:
        lock.release()


def _give_way(stop):
    until = time.monotonic() + FILL_GIVES_WAY
    while line_flights.any_request() and time.monotonic() < until and not stop.wait(.02):
        pass


def start_filling(app):
    """Visit each unfinished ledger once per round. Keep discovering projects even after the last round."""
    from . import unstarted

    stop = app.state.inspection_shutdown
    root = Path(app.state.project_dir).resolve()

    def run():
        finished, retry = {}, {}
        waited = set()   # named in the log once: a line writes its ledger all day
        pending = []
        rescan = 0
        while not stop.is_set():
            if time.monotonic() >= rescan:
                try:
                    pending = sorted(root.iterdir())
                except OSError:
                    logging.getLogger(__name__).exception("Could not list projects for decision indexing")
                    stop.wait(RESCAN_SECONDS)
                    continue
                for previous in (finished, retry):
                    for gone in previous.keys() - pending:
                        del previous[gone]
                        unstarted.works(gone / "v2", FILLING)
                rescan = time.monotonic() + RESCAN_SECONDS
            folders, pending = pending, []
            for folder in folders:
                if stop.is_set():
                    return
                after, delay = retry.get(folder, (0, 0))
                if time.monotonic() < after:
                    continue
                if folder not in finished:
                    _give_way(stop)
                try:
                    done = _fill_step(folder, stop, finished)
                except Exception as exc:
                    if not record_wait.busy(exc):   # before the log says it: from here on nobody is told to wait
                        unstarted.say(folder / "v2", FILLING, exc)
                    if not delay and folder not in waited:
                        logging.getLogger(__name__).exception("Could not index decisions for %s", folder.name)
                    if record_wait.busy(exc):   # somebody writes the ledger: no fault of it
                        waited.add(folder)
                        pending.append(folder)
                        stop.wait(FILL_PAUSE)
                        continue
                    delay = min(300, delay * 2 or RESCAN_SECONDS)
                    retry[folder] = time.monotonic() + delay, delay
                else:
                    if done != BUSY and (done is not None or folder in finished):
                        unstarted.works(folder / "v2", FILLING)
                    if done == BUSY:
                        pending.append(folder)
                        stop.wait(FILL_PAUSE)
                    elif done is not None:
                        retry.pop(folder, None)
                        if not done:
                            pending.append(folder)
                        # A zero budget returns before prepare's inter-chunk pause.
                        stop.wait(FILL_PAUSE)
            if not pending:
                stop.wait(max(0, rescan - time.monotonic()))

    thread = threading.Thread(target=run, name="DecisionIndexFill", daemon=True)
    thread.start()
    decision_records.background(app, thread)
    return thread


def prepare(db, budget=None, *, directory=None):
    """Add facts for records written before this module kept them, in short write transactions
    so line decisions are never held up. Returns None when every record is counted, otherwise
    (counted, total) after spending at most about `budget` seconds."""
    modes = {}
    state = db.execute("select last, done from mes.trend_ready where id=?", (FILL_REVISION,)).fetchone()
    if state and state[1]:
        return None
    deadline = time.monotonic() + (budget if budget is not None else READING_SECONDS if read_form.active() else FILL_SECONDS)
    while True:
        db.execute("begin immediate")
        state = db.execute("select last, done from mes.trend_ready where id=?", (FILL_REVISION,)).fetchone() or (0, 0)
        if state[1]:
            db.execute("commit")
            return None
        last = state[0]
        for size in _steps():
            rows = db.execute("select rowid, id, body from mes.decisions where rowid>? order by rowid limit ?",
                              (last, size)).fetchall()
            for rowid, identifier, body in rows:
                try:
                    item = json.loads(body)
                    if directory is not None and isinstance(item, dict):
                        decision_records.restore_sorting(item, directory, modes)
                except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
                    item = None
                _reconcile(db, identifier, item)
            if rows:
                from . import drift_days
                drift_days.during_trend_fill(db, last, rows[-1][0])
                last = rows[-1][0]
            finished = len(rows) < size
            if finished:
                break
        db.execute("insert or replace into mes.trend_ready values(?, ?, ?)", (FILL_REVISION, last, int(finished)))
        db.execute("commit")
        if finished:
            return None
        if time.monotonic() >= deadline:
            # Row positions, not counts: counting a large ledger would hold up line writes.
            total = db.execute("select max(rowid) from mes.decisions").fetchone()[0] or last
            return last, max(total, last)
        time.sleep(FILL_PAUSE)


@contextmanager
def prepared(directory):
    """The ledger with its trend facts, and the progress of a fill that has not reached every record.

    A read that may not write completes the facts in a private copy, and so does one of a project without a ledger, for
    which none is made. When that takes too long, only the screen can finish the stored ones."""
    if (directory / decision_records.FILE).is_file():
        with decision_records.connection(directory) as db:
            if not read_form.active():
                yield db, prepare(db, directory=directory)
                return
            if db.execute("select 1 from mes.trend_ready where id=? and done", (FILL_REVISION,)).fetchone():
                yield db, None
                return
    with decision_records.preview_connection(directory, private=True) as db:
        with read_form.unsealed(db):
            progress = prepare(db, directory=directory)
        yield db, progress


class Preparing(BaseModel):
    """Earlier records are still being counted; the figures are not shown until they are.
    `counted` and `total` are ledger positions, so their ratio is the progress."""
    counted: int
    total: int


class TrendCounts(BaseModel):
    total: int
    passed: int
    failed: int
    pending: int
    routed: int
    # The part of ``pending`` that the model or a first person saw as good. While some wait the yield is the range from
    # ``yieldRate`` to ``yieldHigh``; both are None when it says too little (``review_counts.rates``).
    candidates: int = 0
    yieldRate: float | None
    yieldHigh: float | None = None
    reviewRate: float | None


class TrendDay(TrendCounts):
    day: date


class ParetoItem(BaseModel):
    type: str | None
    count: int


class MissEvidence(BaseModel):
    decisionId: str
    name: str
    time: str
    imageUrl: str | None
    inspectionDeleted: bool = False


class EarlierModels(BaseModel):
    models: int
    held: int
    confirmedFail: int


class HoldComparison(BaseModel):
    """People's decisions on photos the operating model judged good while the pass was held."""
    modelId: str
    held: int
    confirmedPass: int
    confirmedFail: int
    open: int
    deletedOpen: int = 0
    basisUnknown: int
    firstHeldDay: date | None
    lastMissDay: date | None
    misses: list[MissEvidence]
    # The same counts of the selected dates for the models that were in operation before. None: they judged nothing good.
    earlier: EarlierModels | None = None


class OperationTrends(BaseModel):
    preparing: Preparing | None = None
    timeZone: str
    start: date
    end: date
    activeModelId: str | None
    days: list[TrendDay]
    totals: TrendCounts
    pareto: list[ParetoItem]
    failedPhotos: int
    hold: HoldComparison | None
    # All dates, all models. None while preparing or if a record could not be read.
    openLineReviews: int | None = None
    # Subsets of readable production decisions. These photos can no longer be opened.
    openDeletedReviews: int | None = None  # all dates, all models
    deletedPending: int | None = None  # selected dates, all models
    deletedPhotos: int | None = None  # the part of ``totals.total`` that lies in deleted inspections
    # A missing timestamp cannot be assigned to a date. This count covers the entire project.
    uncertainRecords: int | None = None


def counts(values):
    total, passed, failed, pending, routed = (values.get(k, 0) for k in ("total", "pass", "fail", "pending", "routed"))
    candidates = min(pending, values.get("held_open", 0) + values.get("passes_waiting", 0))
    return dict(total=total, passed=passed, failed=failed, pending=pending, routed=routed, candidates=candidates,
                **review_counts.rates(total, passed, failed, pending, routed, candidates))


def local_day(key, zone, cache):
    if key not in cache:
        cache[key] = datetime.fromisoformat(key + ":00+00:00").astimezone(zone).date()
    return cache[key]


def utc_bound(day, zone):
    start = midnight_utc(day, zone)
    return start.strftime("%Y-%m-%dT%H:%M")


def evidence_url(project_id, body, ledger):
    source = body.get("source")
    did = body["decisionId"]
    if source in ("run", "watch") and "-" in did:
        run, pid = did.rsplit("-", 1)
        return f"/api/v2/projects/{project_id}/inspections/{run}/photos/{pid}/image"
    if source == "api" and which_kept(ledger, [body.get("photoHash")]):
        return f"/api/v2/projects/{project_id}/line-decisions/{did}/photo"
    return None


# ``decision_records.line_sample_held`` over ``mes.decisions``.
SAMPLE_HELD = f"""(json_extract(body,'$.source')='api' and {stored_values.verdict_sql()}='합격'
    and {field_evidence.ODD_ASSIGNMENT})"""


# A fact of a line record: the one of an inspected photo is "<inspection>-<number>".
LINE_FACT = "(length(f.id)<34 or substr(f.id,33,1)<>'-')"


def _waiting_passes(db, checks, where, args, runs=""):
    """The people's passes that are none now (``decision_records.PASS_CONDITIONS``: a second person is missing, the photo
    is not proven to show the part), as facts. They wait, like the photos nobody decided. So does every line pass whose sample
    assignment says nothing: the lookup names the few automatic ones, and until it is made each line pass is asked."""
    human = "f.human='OK'"
    if not runs and not lookup_ready(db):
        human = f"(f.human='OK' or f.human is null and {LINE_FACT} and {SAMPLE_HELD.replace('body', 'd.body')})"
    elif not runs and where == "f.q>=? and f.q<?" and lookup_ready(db):
        # Start at the quarter index, not at every fact in the selected period.
        runs = """(select id from mes.trend_lookup where check_q>=? and check_q<?
                   union all select id from mes.trend_lookup where dirty=1) c cross join"""
        where = "c.id=f.id and " + where
        args = (*args, *args)
        human = f"(f.human='OK' or {SAMPLE_HELD.replace('body', 'd.body')})"
    for body, *fact in db.execute(
            f"""select d.body, {", ".join("f." + column for column in COLUMNS)}
                from {runs} mes.trend_facts f join mes.decisions d on d.id=f.id
               where {where} and f.final='P' and f.trial=0 and {human}
               and (? or json_extract(d.body,'$.source')='api' or {decision_records.ILLEGIBLE.replace("body", "d.body")}
                    or {decision_records.ANSWERED.replace("body", "d.body").replace("mes.decisions.", "d.")})""",
            (*args, review_claims.checking(checks), json.dumps(review_claims.answered_photos(checks)))):
        item = decision_records.record_recovery.readable(body)
        if item is None or decision_records.counts_no_pass(item, checks):
            yield _row(fact)


def _held_models(db, holds, where, args):
    """``(quarter, number)`` of the model's passes that are a re-check now (``held_now``)."""
    holds.table(db)
    return db.execute(f"""select f.q,count(*) from temp.held_models h cross join mes.trend_facts f on f.id=h.id
                          where f.final='P' and f.trial=0 and f.human is null and {where} group by f.q""", args).fetchall()


def _deleted_reviews(db, deleted, lower, upper, model, checks, holds=None):
    """What waits in deleted inspections and cannot be decided there: ``(all dates, selected dates, held photos of the
    model in the selected dates)``. The passes that wait are counted by the rule of the totals."""
    if not deleted:
        return 0, 0, 0
    runs = json.dumps(sorted(deleted))
    found = list(db.execute(
        """select coalesce(sum(pending), 0),
                  coalesce(sum(case when q>=? and q<? then pending end), 0),
                  coalesce(sum(case when q>=? and q<? and model=? then held_open end), 0)
           from json_each(?) as d cross join mes.trend_run_reviews as r where r.run=d.value""",
        (lower, upper, lower, upper, model, runs)).fetchone())
    # The identifier of a photo's record is its inspection, "-" and its number ("." follows "-").
    for fact in _waiting_passes(db, checks, "f.id>d0.value||'-' and f.id<d0.value||'.'", (runs,),
                                "json_each(?) as d0 cross join"):
        shown = lower <= fact["q"] < upper
        found[0] += 1
        found[1] += shown
        found[2] += shown and held_as(fact) == "held_ok" and fact["model"] == model
    for quarter_of, number in () if holds is None else _held_models(db, holds, "exists(select 1 from json_each(?) d where f.id>d.value||'-' and f.id<d.value||'.')",
                                           (runs,)):
        found[0] += number
        found[1] += number * (lower <= quarter_of < upper)
    return tuple(found)


def _deleted_photos(db, deleted, lower, upper):
    """How many photos of the total lie in deleted inspections (the photos ``_apply`` counts)."""
    if not deleted:
        return 0
    return db.execute(
        """select count(*) from json_each(?) as d0 cross join mes.trend_facts f
           where f.id>d0.value||'-' and f.id<d0.value||'.' and f.trial=0 and f.final not in ('Q','S','X')
           and f.q>=? and f.q<?""", (json.dumps(sorted(deleted)), lower, upper)).fetchone()[0]


def hold_comparison(db, project_id, model, lower, upper, zone, deleted, deleted_open, waiting=0):
    """``waiting``: how many of the confirmed passes still wait for their second person (they are open)."""
    columns = ", ".join(f"coalesce(sum({c}),0)" for c in ("held", "held_ok", "held_ng", "held_open", "basis_unknown"))
    held, ok, ng, open_, unknown = db.execute(
        f"select {columns} from mes.trend_totals where model=? and q>=? and q<?", (model, lower, upper)).fetchone()
    first = db.execute("select min(q) from mes.trend_totals where model=? and held>0", (model,)).fetchone()[0]
    last = db.execute("select max(at) from mes.trend_facts where model=? and held=1 and miss=1 and trial=0",
                      (model,)).fetchone()[0]
    cache = {}
    misses = []
    for (body,) in db.execute(
            """select d.body from mes.trend_facts f join mes.decisions d on d.id=f.id
               where f.model=? and f.held=1 and f.miss=1 and f.trial=0 and f.q>=? and f.q<?
               order by f.at desc limit ?""", (model, lower, upper, MISS_EVIDENCE)):
        if (item := decision_records.record_recovery.readable(body)) is None:
            continue
        removed = item["source"] in ("run", "watch") and item["decisionId"].rpartition("-")[0] in deleted
        misses.append(dict(decisionId=item["decisionId"], name=str(item.get("name") or ""), time=item["time"],
                           inspectionDeleted=removed, imageUrl=None if removed else evidence_url(project_id, item, db)))
    return dict(modelId=model, held=held, confirmedPass=ok - waiting, confirmedFail=ng, open=open_ + waiting,
                basisUnknown=unknown,
                earlier=_earlier_models(db, model, lower, upper),
                deletedOpen=deleted_open, firstHeldDay=local_day(first, zone, cache) if first else None,
                lastMissDay=local_day(quarter(last), zone, cache) if last else None, misses=misses)


def _earlier_models(db, model, lower, upper):
    """The columns of ``hold_comparison`` for every other model. Trial inspections are in no total, so each of them was
    the operating model when it judged the photos."""
    models, held, missed = db.execute(
        """select count(*),coalesce(sum(held),0),coalesce(sum(held_ng),0) from (
               select sum(held) as held,sum(held_ng) as held_ng from mes.trend_totals
               where model<>? and model<>'' and q>=? and q<? group by model having sum(held)>0)""",
        (model, lower, upper)).fetchone()
    return dict(models=models, held=held, confirmedFail=missed) if models else None


@router.get("/operation-trends", openapi_extra=policy("read"))
def operation_trends(project_id: str, request: Request,
                     days: int = Query(30, ge=1, le=MAX_DAYS)) -> OperationTrends:
    """Daily totals in the server's time zone. Trial inspections are not counted."""
    project = routes._project(request)
    zone = server_zone()
    end = datetime.now(timezone.utc).astimezone(zone).date()
    start = end - timedelta(days=days - 1)
    lower, upper = utc_bound(start, zone), utc_bound(end + timedelta(days=1), zone)
    from . import held_now
    from .drift import model_state
    state = model_state(project)
    model = routes.active_model(project, state)
    deleted = {jid for jid, row in state.get("archivedInspections", {}).items() if row.get("deletedAt")}
    buckets = {start + timedelta(days=i): dict.fromkeys(TOTALS, 0) for i in range(days)}
    totals = dict.fromkeys(TOTALS, 0)
    types = {}
    cache = {}
    deadline = time.monotonic() + FILL_SECONDS
    with prepared(store.v2_dir(project)) as (db, progress):
        # A progress report about facts must not mask an incomplete waiting index.
        begin_complete(db, project, deadline)
        if progress:
            return dict(preparing=dict(counted=progress[0], total=progress[1]), timeZone=zone_name(zone),
                        start=start, end=end, activeModelId=model, days=[], totals=counts({}), pareto=[],
                        failedPhotos=0, hold=None)
        for key, *values in db.execute(
                f"select q, {', '.join(f'sum({c})' for c in TOTALS)} from mes.trend_totals where q>=? and q<? group by q",
                (lower, upper)):
            bucket = buckets.get(local_day(key, zone, cache))
            if bucket is None:
                continue
            for column, value in zip(TOTALS, values):
                bucket[column] += value
                totals[column] += value
        checks = store.metadata(project)[0]
        holds = held_now.read(project, checks, ledger=db)
        checks = holds.settings(checks)
        held_waiting = 0
        for fact in _waiting_passes(db, checks, "f.q>=? and f.q<?", (lower, upper)):
            held_waiting += int(held_as(fact) == "held_ok" and fact["model"] == model)
            bucket = buckets.get(local_day(fact["q"], zone, cache))
            for values in (bucket, totals) if bucket is not None else ():
                values["pass"] -= 1
                values["pending"] += 1
                values["passes_waiting"] = values.get("passes_waiting", 0) + 1
        for quarter_of, number in _held_models(db, holds, "f.q>=? and f.q<?", (lower, upper)):
            bucket = buckets.get(local_day(quarter_of, zone, cache))
            for values in (bucket, totals) if bucket is not None else ():
                values["pass"] -= number
                values["pending"] += number
                values["passes_waiting"] = values.get("passes_waiting", 0) + number
        for name, count in db.execute(
                "select type, sum(n) from mes.trend_types where q>=? and q<? group by type", (lower, upper)):
            if count > 0:
                types[name or None] = count
        all_deleted, deleted_pending, deleted_open = _deleted_reviews(db, deleted, lower, upper, model, checks, holds)
        deleted_photos = _deleted_photos(db, deleted, lower, upper)
        hold = hold_comparison(db, project_id, model, lower, upper, zone, deleted, deleted_open,
                               held_waiting) if model else None
        pending, unreadable = db.execute("select count(*),coalesce(sum(unreadable),0) from mes.trend_line_reviews").fetchone()
    ranked = sorted(types.items(), key=lambda pair: (-pair[1], pair[0] is None, pair[0] or ""))
    return dict(timeZone=zone_name(zone), start=start, end=end, activeModelId=model,
                days=[dict(day=day, **counts(values)) for day, values in buckets.items()],
                totals=counts(totals), pareto=[dict(type=name, count=count) for name, count in ranked],
                failedPhotos=totals["fail"], hold=hold, uncertainRecords=unreadable,
                openDeletedReviews=all_deleted, deletedPending=deleted_pending, deletedPhotos=deleted_photos,
                openLineReviews=None if unreadable else pending)


class DecisionSearchPage(BaseModel):
    items: list[DecisionRecord]
    nextCursor: str | None


def _prefix_range(text):
    return text, text + "\U0010ffff"


# Bound the speculative walk even for a prefix with only old hits. Checking a held
# verdict can open the decision body, so use a shorter walk for those searches.
PART_WINDOW = 2048
HELD_WINDOW = 512


SOME = 5_000


def _few_that_wait(db):
    """For a search of the re-checks where few records can be one: ``temp.can_wait`` names them, instead of looking for them
    among all the others from the newest back. Where there are many a page is full after a few steps that way: False.
    ``temp.held_models`` has the passes of the model that are held now (``held_now``)."""
    db.execute("drop table if exists temp.can_wait")
    db.execute("create temp table can_wait(id text primary key) without rowid")
    db.execute("""insert or ignore into temp.can_wait select id from (
        select id from mes.trend_facts where final in ('R','Q','H','S') or human='OK'
        union select id from mes.trend_lookup where check_q is not null union select id from mes.trend_lookup where dirty=1
        union select id from temp.held_models) limit ?""", (SOME + 1,))   # each once: a list that was cut is longer than SOME
    return db.execute("select count(*) from temp.can_wait").fetchone()[0] <= SOME


def _part_page(db, filters, args, bounds, times, size, window):
    """None means use the original prefix search. Never join two partial pages."""
    if not db.execute("""select 1 from mes.trend_facts indexed by trend_facts_part
                         where part>=? and part<? limit 1 offset ?""", (*args[:2], size)).fetchone():
        return None
    # Find the edge using only the covering time index, including any incoming cursor.
    where = " where " + " and ".join(bounds) if bounds else ""
    edge = db.execute("select f.at,f.id from mes.trend_facts f indexed by trend_facts_at" + where
                      + " order by f.at desc,f.id desc limit 1 offset ?", (*times, window - 1)).fetchone()
    floor = " and (f.at,f.id)>=(?,?)" if edge else ""
    rows = db.execute(
        "select d.body from mes.trend_facts f indexed by trend_facts_at cross join mes.decisions d on d.id=f.id where "
        + " and ".join(filters) + floor + " order by f.at desc,f.id desc limit ?",
        (*args, *(edge or ()), size)).fetchall()
    return rows if not edge or len(rows) == size else None


@router.get("/decision-search", openapi_extra=policy("read"), response_model=DecisionSearchPage,
            responses={200: {"content": {"text/csv": {"schema": {"type": "string"}},
                                         "application/x-ndjson": {"schema": {"type": "string"}}}}})
@leaving.complete
def search_decisions(project_id: str, request: Request,
                     q: str = Query("", max_length=128, description="Part prefix, photo name substring or exact decision number."),
                     field: Literal["any", "part", "name", "decision"] = "any",
                     defectType: str | None = Query(None, max_length=store.MAX_LABEL, description="Model's defect type; empty string for photos without one."),
                     verdict: Literal["합격", "불합격", "재검", "건너뜀"] | None = None,
                     held: bool = Query(False, description="Only photos the model judged good while the pass was held."),
                     modelId: str | None = Query(None, max_length=128),
                     change: str | None = Query(None, max_length=128, description="Only the records of one entry of `passesChanged` (operations status)."),
                     start: str | None = None, end: str | None = None,
                     after: str = "", limit: int = Query(50, ge=1, le=200),
                     format: Literal["json", "csv", "jsonl"] = "json"):
    """Newest first. Trial inspections are included and marked by `trial`."""
    project = routes._project(request)
    text = store.search_text(q.strip())
    lower, upper = decision_records.parse_bound(start), decision_records.parse_bound(end)
    if lower and upper and lower >= upper:
        raise ApiV2Error(422, "invalid_range", "종료 시각은 시작 시각보다 늦어야 합니다.")
    if not text and defectType is None and verdict is None and not held and change is None:
        raise ApiV2Error(422, "search_required", "부품 번호나 사진 이름, 또는 불량 종류를 입력하십시오.")
    filters, args = [], []
    if text:
        low, high = _prefix_range(text)
        escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        options = []
        if field == "decision":
            options.append("f.id=?")
            args.append(text)
        if field in ("any", "part"):
            if text.isascii():
                # Keep the indexed prefix lookup for ordinary scanner codes.
                options.append("(f.part>=? and f.part<?)")
                args.extend((low, high))
            else:
                options.append("(f.part is not null and search_nfc(f.part) like ? escape '\\')")
                args.append(f"{escaped}%")
        if field in ("any", "name"):
            column = "f.name" if text.isascii() else "search_nfc(f.name)"
            options.append(f"{column} like ? escape '\\'")
            args.append(f"%{escaped}%")
        filters.append("(" + " or ".join(options) + ")")
    if defectType is not None:
        filters.append("f.final='F' and (exists(select 1 from json_each(f.types) where value=?) or (?='' and f.types='[]'))")
        args.extend((defectType, defectType))
    # The verdict searched for is the one the page shows to every reader (``decision_records.show_verdict``): a pass
    # that waits for its second person is found under 재검, never under 합격, and a reject under 불합격 at once.
    waiting = ("((f.final='P' and f.human='OK' or f.final='S' and json_extract(d.body,'$.humanVerdict')='OK'"
               # Found by the lookup: nobody reads the record of every automatic pass for a search. Until it is made, every
               # one of a line is asked.
               " or f.final='P' and f.human is null and (exists(select 1 from mes.trend_lookup l where l.id=f.id"
               " and (l.check_q is not null or l.dirty=1))"
               f" or {LINE_FACT} and not exists(select 1 from mes.trend_lookup_fill where id={LOOKUP_REVISION} and done=1)))"
               " and pass_held(cast(d.body as blob)))")
    # So is a pass the model gave that something outside its inspection holds now (``held_now``).
    models = "(f.final='P' and f.human is null and exists(select 1 from temp.held_models h where h.id=f.id))"
    if verdict == "재검":
        filters.append(f"(f.final in ('R','Q','H') or {waiting} or {models})")
    elif verdict == "건너뜀":
        filters.append("f.final='X'")
    elif verdict is not None:
        filters.append("f.final=?")
        args.append(FINAL[verdict])
        if verdict == "합격":
            filters.append(f"not {waiting} and not {models}")
    if held:
        filters.append("f.held=1 and f.trial=0")
    if modelId:
        filters.append("f.model=?")
        args.append(modelId)
    if change is not None:
        filters.append("f.id in (select id from mes.notice_change_items where change=?)")
        args.append(change)
    time_filter, time_arg = len(filters), len(args)
    for operator, bound in ((">=", lower), ("<", upper)):
        if bound is not None:
            filters.append("f.at " + operator + " ?")
            args.append(bound.isoformat().replace("+00:00", ""))

    deadline = time.monotonic() + FILL_SECONDS

    def ready(progress):
        if progress:
            # A search over part of the records could report a part as absent.
            raise preparing(store.v2_dir(project), "이전 결정 기록을 정리하는 중입니다. 잠시 후 다시 검색하십시오.")

    @contextmanager
    def looked_through(directory):
        with prepared(directory) as (db, progress):
            ready(progress)
            yield db

    def read(db):
        from . import held_now
        if not read_form.active():   # a reading has them from ``looked_through``
            with read_form.unsealed(db):   # an empty ledger of a project without one
                ready(prepare(db, directory=store.v2_dir(project)))
        begin_complete(db, project, deadline)
        state, records = None, "mes.trend_facts f"
        if verdict or defectType is not None:
            state = store.metadata(project)[0]
            holds = held_now.read(project, state, ledger=db)
            state = holds.settings(state)
            holds.table(db)
            if verdict == "재검" and not text and lookup_ready(db) and _few_that_wait(db):   # until then nobody can name them
                records = "temp.can_wait c cross join mes.trend_facts f on f.id=c.id"
        readable = decision_records.record_recovery.readable   # what is no record is no pass, and is on no page
        db.create_function("pass_held", 1, lambda body: int(
            (item := readable(body)) is None or decision_records.counts_no_pass(item, state)))
        if not text.isascii():
            store.register_search(db)
        if after:
            cursor = db.execute("select at,id from mes.trend_facts where id=?", (after,)).fetchone()
            if not cursor:
                raise ApiV2Error(422, "invalid_cursor", "결정 ID를 확인하십시오.")
            filters.append("(f.at,f.id) < (?,?)")
            args.extend(cursor)
        # The day page names damaged decisions too. They may have no usable trend fact.
        if field == "decision" and text and len(filters) == 1:
            rows = db.execute("select body from mes.decisions where id=?", (text,))
            return [(item, body) for (body,) in rows if (item := readable(body))]
        rows = None
        if field == "part" and text and text.isascii():
            rows = _part_page(db, filters, args, filters[time_filter:], args[time_arg:], limit + 1,
                              HELD_WINDOW if verdict in ("재검", "합격") else PART_WINDOW)
        if rows is None:
            rows = db.execute(
                f"select d.body from {records} join mes.decisions d on d.id=f.id where "
                + " and ".join(filters) + " order by f.at desc, f.id desc limit ?", (*args, limit + 1))
        return [(item, body) for (body,) in rows if (item := readable(body))]

    return decision_records.decision_answer(request, project, read, limit, format,
                                            **(dict(opened=looked_through) if read_form.active() else {}))
