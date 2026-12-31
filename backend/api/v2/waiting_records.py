"""Which records of the decision ledger the review list and the list of disagreements have to look at.

The ledger is never trimmed, so neither list may read all of it. One small row (``trend_waiting``) stands for each record
that a list could need. It is written with the record (``operation_trends._lookup``) or by the background filling, from the
body alone and by the same conditions the lists ask, and decides nothing by itself:

- ``LINE``: a line record that waits for a person. The row holds all that the order and the number of the list need.
- ``PHOTO``: an inspected photo that can wait whatever the settings say: a re-check, or a pass nobody can read. Of a re-check about
  which its record says nothing more (``_open_photo``) the row holds what the list shows: ``basis`` (``OPEN`` or ``TRIAL``), ``photo``
  and ``rank``, its place by the defect score.
- ``CHECKED``: one that can wait only while the two-person check is on: a person's decision, a settled pass.
- ``PASSED``: a pass the model gave. It waits only while something outside its inspection holds it (``held_now``), which the
  row answers without its body: what the change watch is asked with (``basis``, ``arrival``) and its picture (``digest``).
- ``UNREAD``: a body that is no JSON, or JSON that is no record (it does not even say where it came from). It is read each time, and
  says there what it says without this table.
- ``differs``: people can disagree on it.

The state names the rest: a pass somebody answered about with the check off, and the asking person's own held passes
(``photo_candidates``). ``restored_records`` names the passes held after a restore. A record that was written past
``operation_trends.record`` is ``dirty`` there and read each time. Until the filling is complete (``ready``) the lists read
the whole ledger, as they do for a ledger no version with this table has opened for writing.

A change of a condition here, of ``stored_values.record``, ``history_entries``, ``verdicts.line`` or the opinions on a line
record needs another ``operation_trends.LOOKUP_REVISION``."""
from collections import Counter
from functools import lru_cache
import hashlib
import json
import math
import logging

from . import decision_reasons, history_entries, review_claims, stored_values

LINE, PHOTO, CHECKED, PASSED, UNREAD = 1, 2, 3, 4, 9
PICTURE = 16   # so much of the identity of a picture finds the photos that have it; whoever finds one compares the rest
COLUMNS = "id,kind,at,basis,person,digest,revision,said,said_at,photo,differs,rank"

LINE_SECOND = "json_extract(body,'$.lineSecondCheck.state')='pending'"
FIRST_PERSON = f"CASE WHEN {LINE_SECOND} THEN json_extract(body,'$.lineSecondCheck.first') END"
# A person's good that was given knowing that the sample assignment of the line record says nothing, on a part whose photo was
# not kept (``carried.store_line`` leaves the assignment there only then): the twin of ``decision_records.good_without_sample``.
# The record is a re-check for good and waits for nobody. An undo is a new last entry, so the record waits again.
GOOD_WITHOUT_SAMPLE = """coalesce(json_extract(body,'$.humanVerdict')='OK'
    AND json_type(body,'$.overrideHistory[#-1].act.sampleUnreadable')='true',0)"""
# ``field_evidence.ODD_ASSIGNMENT`` where it is asked of every pass of a ledger: its one reader in Python takes a quarter of
# the time of some thirty conditions in SQL.
ODD_SAMPLE = """CASE coalesce(json_type(body,'$.fieldAssignment'),'null') WHEN 'null' THEN 0
    WHEN 'object' THEN sample_odd(cast(json_extract(body,'$.fieldAssignment') as blob)) ELSE 1 END"""


# The ordinary re-checks (``_open_photo``) and the inspection of such a row, whose ``photo`` is the number at the end of its name.
ORDINARY = f"kind={PHOTO} and basis is not null"
RUN = "substr(id,1,length(id)-length(photo)-1)"


@lru_cache(None)
def line_asked():
    """THE ONE ANSWER to "does this line record wait for a person", for the review list and every number of what waits. It is
    another question than "is it a re-check". It waits: a stored re-check, and a stored pass that every page shows as one
    (``pass_stops``) because its history does not support the good it rests on or its sample assignment says nothing. Not a
    re-check that a person has passed: it stays one because nothing proves its photo (``verdicts.line``), or because the rest
    of the record cannot be read (``GOOD_WITHOUT_SAMPLE``), and there is nothing left to decide."""
    return f"""({stored_values.verdict_sql()}='재검' AND json_extract(body,'$.humanVerdict') IS NOT 'OK'
    OR {stored_values.verdict_sql()}='합격' AND ({history_entries.UNSUPPORTED_GOOD}
        OR {ODD_SAMPLE} AND NOT {GOOD_WITHOUT_SAMPLE}))"""


def asks(item):
    """``line_asked`` of one record at hand, without a query: the filling asks this of every record."""
    from .decision_records import good_without_sample
    from .field_evidence import complete

    if stored_values.verdict(item.get("verdict")) == "재검":
        return item.get("humanVerdict") != "OK"
    if stored_values.verdict(item.get("verdict")) != "합격":
        return False
    if item.get("humanVerdict") == "OK" and not history_entries.supports_good(item):
        return True
    assignment = item.get("fieldAssignment")
    return assignment is not None and not complete(assignment) and not good_without_sample(item)


# The ledger for a query over what waits. A row that is no JSON says nothing there (``unread`` names it), and the list of all the
# others goes on: SQLite ends the whole query at the first such body it is asked about (R28).
READABLE = "(SELECT id, at, CASE WHEN json_valid(body) THEN body END AS body FROM mes.decisions) AS decisions"
# Only the candidates that a write or the filling has indexed already are read again by Python.
LINE_DAMAGED = """CASE WHEN EXISTS (SELECT 1 FROM mes.trend_line_reviews WHERE trend_line_reviews.id=decisions.id)
    THEN stored_bad(cast(body as blob)) ELSE 0 END"""
# The same for an inspected photo, which the review list then shows as one that cannot be read.
# An inspected photo is "<inspection>-<number>". The index of open photos has the two apart, and is asked for this one photo alone:
# its rows can be as many as the photos that wait.
OPEN_PHOTO = """EXISTS (SELECT 1 FROM mes.trend_run_reviews r WHERE r.pending
        AND r.run=substr(rtrim(id,'0123456789'),1,length(rtrim(id,'0123456789'))-1)
        AND r.photo=substr(id,length(rtrim(id,'0123456789'))+1))"""
PHOTO_DAMAGED = f"""CASE WHEN EXISTS (SELECT 1 FROM mes.trend_line_reviews WHERE trend_line_reviews.id=decisions.id) OR {OPEN_PHOTO}
    THEN stored_bad(cast(body as blob)) ELSE 0 END"""
# Not a record. Asked of a body that may be no JSON at all.
NO_RECORD = "coalesce(case when json_valid(body) then json_extract(body,'$.source') is null end,1)"
# The entry a second person checks: the last one, or after an undo or a disagreement the decision it let stand
# (``decision_records.checked_entry``).
CHECKED_ENTRY = """CASE WHEN json_type(body,'$.overrideHistory[#-1]')='object'
    THEN coalesce(CASE WHEN json_extract(body,'$.overrideHistory[#-1].event') IN ('undo','disagreement') THEN (
        SELECT value FROM json_each(body,'$.overrideHistory')
        WHERE CASE WHEN type='object' THEN json_extract(value,'$.stands') END ORDER BY key DESC LIMIT 1) END,
        json_extract(body,'$.overrideHistory[#-1]')) END"""
# With the check on: a person's pass whose history holds a manager's settlement or ends in no entry of a decision.
SETTLED = """json_extract(body,'$.humanVerdict')='OK' AND (
    json_type(body,'$.overrideHistory[#-1]') IS NOT 'object'
    OR EXISTS (SELECT 1 FROM json_each(body,'$.overrideHistory')
               WHERE CASE WHEN type='object' THEN json_extract(value,'$.event') END='settlement'))"""
# Of a stored pass of an inspected photo: the model gave it, in production.
MODELS_OWN = """json_extract(body,'$.humanVerdict') IS NULL AND json_extract(body,'$.decisionSourceRun') IS NULL
    AND json_extract(body,'$.carriedDecision') IS NULL AND NOT coalesce(json_extract(body,'$.trial'),0)
    AND NOT coalesce(json_extract(body,'$.sorting'),0)"""
# What ``arrival`` reads of a body, as bytes (``register``).
ARRIVAL = """cast(json_array(json_extract(body,'$.modelId'),coalesce(json_type(body,'$.passBasis'),'null')='object',
    json_extract(body,'$.intake')) as blob)"""
# Two entries, or one and an answer to a region or a repeated reject: fewer than two people cannot differ.
CAN_DIFFER = """(json_array_length(body,'$.overrideHistory')>1
    OR json_array_length(body,'$.overrideHistory')=1
       AND (json_array_length(body,'$.regionHistory')>0 OR json_array_length(body,'$.regionDecisions')>0
            OR json_type(body,'$.initialCarriedDecision')='object' OR json_type(body,'$.carriedDecision')='object'))"""


@lru_cache(None)
def line_columns():
    """``(basis, waits)`` of a line record in SQL. ``waits`` leaves out what only ``restored_records`` knows."""
    from .line_inference import BASIS_SQL   # it imports the ledger, which imports this module

    return BASIS_SQL, f"({BASIS_SQL}) IS NOT NULL AND ({line_asked()} OR {LINE_DAMAGED})"


def register(db):
    """What the queries ask Python (``record_recovery.as_text``: every connection that reads the ledger). They hand over the
    bytes: a text that is no UTF-8 can be JSON to SQLite, and Python would refuse it together with the whole answer."""
    db.create_function("stored_bad", 1, lambda body: stored_values.bad_record(body), deterministic=True)
    db.create_function("sample_odd", 1, _sample_odd, deterministic=True)
    db.create_function("arrival_basis", 2, _arrival_basis, deterministic=True)
    db.create_function("line_differs", 2, _line_differs, deterministic=True)
    db.create_function("open_photo", 2, _open_photo, deterministic=True)


def arrival(model, known, intake):
    """What of a record of a model's pass decides whether the change watch holds it, as text: ``[model, intake]``. The reader of
    one record and the index of all of them ask with this. The intake is null where the record does not say how its photo came
    in, or not what it was judged by (``known``): both are no pass (``pass_stops``, "basis" and "change_watch")."""
    seen = intake.get("driftSeen") if isinstance(intake, dict) else None
    kept = dict(modelId=intake.get("modelId"), input=intake["input"],
                driftSeen={key: seen[key] for key in ("held", "holds") if key in seen}
                ) if known and isinstance(seen, dict) and intake.get("input") else None
    return json.dumps([model, kept], sort_keys=True)


def arrived(raw):
    """``ARRIVAL`` of a row as the arguments of ``arrival``."""
    try:
        return json.loads(raw)
    except (RecursionError, ValueError):
        return None, 0, None


@lru_cache(4096)
def _arrival_basis(raw, settings):
    # One representative can speak for the whole group only when it was judged
    # by the same model, criterion, labels, region and files as well.
    return hashlib.blake2b(arrival(*arrived(raw)).encode() + (settings or b""), digest_size=12).hexdigest()


def _sample_odd(raw):
    from .field_evidence import complete   # it imports the project's rules, which import this module

    try:
        return int(not complete(json.loads(raw)))
    except (RecursionError, ValueError):
        return 1


OPEN, TRIAL = "open", "trial"
SENT_BACK = {"changed_evidence", "drift_recheck", decision_reasons.SOURCE_WAITING}   # the list says why these are here


def _open_photo(identifier, body):
    """``OPEN`` or ``TRIAL`` for the re-check of an inspected photo that nobody decided and that no list says more about than that it
    waits: its record can be read whole, and neither the settings nor the kind of its inspection change its row in the review list.
    None: the list has to look at the record."""
    from .decision_records import record_recovery

    row = record_recovery.readable(body)
    if row is None or stored_values.verdict(row.get("verdict")) != "재검" or row.get("sorting") or row.get("overrideHistory") or row.get("humanVerdict"):
        return None
    run, photo, score, reasons = row.get("runId"), row.get("rowId"), row.get("defectScore"), stored_values.reason_codes(row.get("reasons"))
    if (not isinstance(run, str) or not run.isalnum() or type(photo) is not int or not 0 <= photo < 2**63 or identifier != f"{run}-{photo}"
            or not (score is None or type(score) in (int, float) and math.isfinite(score))
            or not SENT_BACK.isdisjoint(reasons) or row.get("modelVerdict") is None and reasons == ["no_verdict"]
            or stored_values.record(row).bad):
        return None
    return TRIAL if row.get("trial") else OPEN


def _line_differs(identifier, body):
    """Does a manager have to settle this line record, or does a reject still stand after they did? Its body alone says so (``opinions._events``)."""
    from . import decision_records, opinions

    record = decision_records.record_recovery.readable(body)
    if record is None:
        return 1   # JSON to SQLite and no UTF-8: the list has to come across it, so that it is put aside
    if record.get("sorting"):
        return 0
    try:
        said = opinions.reading(dict(record, decisionId=identifier), {})
        return int(bool(said.to_settle or said.settled_against))
    except decision_records.ODD:
        return 1   # the list names it


def schema(db):
    created = not db.execute("select 1 from mes.sqlite_master where name='trend_waiting'").fetchone()
    db.execute("""create table if not exists mes.trend_waiting(
        id text primary key, kind integer, at text, basis text, person text, digest text,
        revision integer, said text, said_at text, photo integer, differs integer not null, rank real) without rowid""")
    if "rank" not in {row[1] for row in db.execute("pragma mes.table_info(trend_waiting)")}:
        db.execute("alter table mes.trend_waiting add column rank real")
    db.execute(f"create index if not exists mes.trend_waiting_line on trend_waiting(at,id) where kind={LINE}")
    db.execute("create index if not exists mes.trend_waiting_kind on trend_waiting(kind)")
    db.execute(f"create index if not exists mes.trend_waiting_picture on trend_waiting(digest) where kind={PASSED}")
    db.execute(f"create index if not exists mes.trend_waiting_model on trend_waiting(basis) where kind={PASSED}")
    db.execute(f"create index if not exists mes.trend_waiting_oldest on trend_waiting(at,id) where kind={PASSED}")
    db.execute(f"create index if not exists mes.trend_waiting_open on trend_waiting(rank,{RUN},photo,basis) where {ORDINARY}")
    db.execute(f"create index if not exists mes.trend_waiting_open_run on trend_waiting({RUN},basis,rank,photo) where {ORDINARY}")
    db.execute(f"create index if not exists mes.trend_waiting_told on trend_waiting(id) where kind={PHOTO} and basis is null")
    db.execute("create index if not exists mes.trend_waiting_differs on trend_waiting(id) where differs=1")
    # Another number for a record, or none: what stood under the old one is about nothing any more.
    db.execute("""create trigger if not exists mes.trend_waiting_delete after delete on decisions
        begin delete from trend_waiting where id=old.id; end""")
    db.execute("""create trigger if not exists mes.trend_waiting_rename after update of id on decisions
        when old.id is not new.id begin delete from trend_waiting where id=old.id; end""")
    _passes_of_runs(db, created)
    _changes(db)


CHANGES = 20_000   # so many of the latest changes are named


def _changes(db):
    """``trend_waiting_changes``: which rows were written or taken away, in this order. Whoever keeps the rows in memory
    (``waiting_order``) reads the few that changed since. ``mark``: a number says nothing after another ledger was put in the place
    of this one, so each entry has something that no other ledger has. There is always one."""
    if not db.execute("select 1 from mes.sqlite_master where name='trend_waiting_changes'").fetchone():
        db.execute("create table if not exists mes.trend_waiting_changes(seq integer primary key, id text, mark blob not null)")
        db.execute("insert into mes.trend_waiting_changes(id,mark) values(null,randomblob(8))")
    for event, row in (("insert", "new"), ("update", "new"), ("delete", "old")):
        db.execute(f"""create trigger if not exists mes.trend_waiting_changes_{event} after {event} on trend_waiting begin
            insert into trend_waiting_changes(id,mark) values({row}.id,randomblob(8));
            delete from trend_waiting_changes where seq=last_insert_rowid()-{CHANGES}; end""")


# The inspection in the identifier of a row, whose name stands before the braces.
RUN_IN_NAME = "substr(rtrim({0}id,'0123456789'),1,length(rtrim({0}id,'0123456789'))-1)"


def _passes_of_runs(db, created):
    """``trend_run_passes``: how many rows of the passes the model gave each inspection has, by what their photos came in with. The
    file keeps the number with every row that is written or taken away, so no sum over inspections reads the rows themselves."""
    there = db.execute("select 1 from mes.sqlite_master where name='trend_run_passes'").fetchone()
    db.execute("""create table if not exists mes.trend_run_passes(
        run text not null, basis text not null, n integer not null, primary key(run,basis)) without rowid""")
    # ``mark`` deletes a row before it writes it anew: a row that is replaced in place would be counted twice.
    of = lambda row: f"{RUN_IN_NAME.format(row)},coalesce({row}basis,'')"  # noqa: E731
    db.execute(f"""create trigger if not exists mes.trend_run_passes_more after insert on trend_waiting when new.kind={PASSED} begin
        insert into trend_run_passes(run,basis,n) values({of("new.")},1) on conflict(run,basis) do update set n=n+1; end""")
    db.execute(f"""create trigger if not exists mes.trend_run_passes_less after delete on trend_waiting when old.kind={PASSED} begin
        update trend_run_passes set n=n-1 where (run,basis)=({of("old.")});
        delete from trend_run_passes where (run,basis)=({of("old.")}) and n<=0; end""")
    if created or not there:
        rebuild_numbers(db)


def rebuild_numbers(db):
    db.execute("delete from mes.trend_run_passes")
    db.execute(f"""insert into mes.trend_run_passes
                   select substr(rtrim(id,'0123456789'),1,length(rtrim(id,'0123456789'))-1),coalesce(basis,''),count(*)
                   from mes.trend_waiting where kind={PASSED} group by 1,2""")


def check_numbers(db):
    """The insert and delete triggers rebuild each group as its rows are refilled.
    Check the total via the kind index once, before publishing the last chunk."""
    actual, = db.execute("select count(*) from mes.trend_waiting where kind=?", (PASSED,)).fetchone()
    kept, = db.execute("select coalesce(sum(n),0) from mes.trend_run_passes").fetchone()
    if actual != kept:
        rebuild_numbers(db)
        logging.getLogger(__name__).warning("Rebuilt trend_run_passes after refill: kept %s, expected %s", kept, actual)


@lru_cache(None)
def _marks():
    from .decision_records import ILLEGIBLE

    basis, waits = line_columns()
    pending = OPEN_PHOTO
    source, verdict = "json_extract(body,'$.source')", stored_values.verdict_sql()
    # ``limit -1``: SQLite reads each body once and does not ask the conditions again for every column.
    return f"""insert or replace into mes.trend_waiting({COLUMNS})
        select id,kind,at,basis,
               case kind when {LINE} then person when {CHECKED} then json_extract(entry,'$.actor') end,
               case kind when {LINE} then json_extract(body,'$.photoHash')
                         when {PASSED} then substr(json_extract(body,'$.pixels'),1,{PICTURE}) end,
               case when kind={CHECKED} and not settled and json_type(entry,'$.revision')='integer'
                         and json_extract(entry,'$.decision') is json_extract(body,'$.humanVerdict')
                    then json_extract(entry,'$.revision') end,
               json_extract(entry,'$.decision'),json_extract(entry,'$.at'),
               case when kind={PHOTO} and basis is not null then json_extract(body,'$.rowId') else json_extract(entry,'$.pid') end,differs,
               -- The highest score first. A photo without a score, or of the audit, stands before them all.
               case when kind={PHOTO} and basis is not null then case when json_extract(body,'$.fieldAssignment.stream') is 'audit'
                         then -9e999 else coalesce(-json_extract(body,'$.defectScore'),-9e999) end end
        from (select id,at,body,kind,differs,
                     case kind when {LINE} then {basis} when {PASSED} then arrival_basis({ARRIVAL},
                         cast(json_extract(json_remove(body,'$.passBasis.receivedAt'),'$.passBasis') as blob))
                               when {PHOTO} then open_photo(id,cast(body as blob)) end as basis,
                     case when kind={LINE} then {FIRST_PERSON} end as person,
                     case when kind={CHECKED} then {CHECKED_ENTRY} end as entry,
                     case when kind={CHECKED} then {verdict}='합격' and {SETTLED} end as settled
              from (select id,at,body,
                           case when {NO_RECORD} then {UNREAD}
                                when {source}='api' then case when {waits} then {LINE} end
                                when {source}!='api' then case
                                    when {verdict}='재검' or {pending} or {verdict}='합격' and {ILLEGIBLE} then {PHOTO}
                                    when json_extract({CHECKED_ENTRY},'$.event')='decision' or {verdict}='합격' and {SETTLED}
                                    then {CHECKED} when {verdict}='합격' and {MODELS_OWN} then {PASSED} end end as kind,
                           coalesce(case when json_valid(body) then case when {CAN_DIFFER} then
                                case when {source}='api' then line_differs(id,cast(body as blob)) else 1 end end end,0) as differs
                    from mes.decisions where :where: limit -1)
              where kind is not null or differs limit -1)"""


def mark(db, where, args):
    """Write the rows of these records anew. After their other indexes: ``LINE_DAMAGED`` asks one of them."""
    db.execute(f"delete from mes.trend_waiting where id in (select id from mes.decisions where {where})", args)
    db.execute(_marks().replace(":where:", where), args)


def ready(db):
    from .operation_trends import lookup_ready

    return (lookup_ready(db) and bool(db.execute("select 1 from mes.sqlite_master where name='trend_waiting'").fetchone())
            and not db.execute("select 1 from mes.decisions where id is null").fetchone())   # no row can name that one


LIVE = f"select id from mes.trend_lookup where dirty=1 union select id from mes.trend_waiting where kind={UNREAD}"


def unread(db, *, nameless=True):
    """The rows that are no record (``NO_RECORD``): written while the server runs, since a start sets them aside. All are asked only
    while the index is not complete, when every query here reads the whole ledger. ``nameless``: False leaves out an object that says
    nothing of its origin. Its photo waits all the same, but it is of no model."""
    among = f"id in ({LIVE}) and" if ready(db) else ""
    return [identifier for identifier, in db.execute(
        f"select id from mes.decisions where {among} {NO_RECORD}"
        + ("" if nameless else " and coalesce(case when json_valid(body) then json_type(body) end,'')<>'object'")).fetchall()]


def restored(db):
    """The passes held after a restore, for a query. An older ledger may never have been opened for writing."""
    there = db.execute("select 1 from mes.sqlite_master where name='restored_records'").fetchone()
    return "id in (select id from mes.restored_records where held=1)" if there else "0"


def lines(db):
    """``(id, basis, first person, digest)`` of every line record that waits, in the order in which they arrived."""
    basis, waits = line_columns()
    held = restored(db)
    asked = f"""select id,at,{basis} as basis,{FIRST_PERSON} as person,json_extract(body,'$.photoHash') as digest
                from {READABLE} where :live: json_extract(body,'$.source')='api' and ({held} or {waits})"""
    if ready(db):
        live = LIVE + (" union select id from mes.restored_records where held=1" if held != "0" else "")
        asked = f"""select id,at,basis,person,digest from mes.trend_waiting where kind={LINE} and id not in ({live})
                    union all {asked.replace(":live:", f"id in ({live}) and")}"""
    return db.execute(f"select id,basis,person,digest from ({asked.replace(':live:', '')}) order by at,id").fetchall()


def photo_candidates(db, state, own, whole=None):
    """Put the inspected photos that can wait into ``temp.candidates``. False: only the whole ledger says which.
    ``own``: the passes people gave that are held now (``held_now``). ``whole``: of the ordinary re-checks only these, since the caller
    takes the others from the index (``open_runs``, ``open_rows``). None: all of them."""
    if not ready(db):
        return False
    alone = not db.in_transaction   # else the caller goes on reading in the same moment
    db.execute("create temp table candidates(id text primary key) without rowid")
    db.execute(f"insert or ignore into candidates {LIVE} "
               + (f"union select id from mes.trend_waiting where kind={PHOTO}" if whole is None else
                  f"""union select id from mes.trend_waiting indexed by trend_waiting_told where kind={PHOTO} and basis is null
                      union select id from mes.trend_waiting where {ORDINARY} and id in (select value from json_each(?))"""),
               () if whole is None else (json.dumps(list(whole)),))
    named = list(own)
    if review_claims.checking(state):
        # A decision its second person agreed with asks nothing more. All the others are looked at.
        answered = json.dumps(review_claims.answered_photos(state))
        agreed = [identifier for identifier, *entry in db.execute(
            f"""select id,person,revision,said,said_at,photo from mes.trend_waiting
                where kind={CHECKED} and revision is not null and id in (select value from json_each(?))""",
            (answered,)).fetchall() if _agreed(state, identifier, *entry)]
        db.execute(f"""insert or ignore into candidates select id from mes.trend_waiting
                       where kind={CHECKED} and id not in (select value from json_each(?))""", (json.dumps(agreed),))
    else:
        named += review_claims.answered_photos(state)
    db.executemany("insert or ignore into candidates values(?)", ((identifier,) for identifier in named))
    if alone:
        db.commit()
    return True


_ALONE = f"{ORDINARY} and id not in (select id from mes.trend_lookup where dirty=1) and id not in (select value from json_each(?))"


def open_runs(db, whole):
    """The inspections that have ordinary re-checks: ``(inspection, highest photo number, {basis: number})``, without ``whole``. The rows
    are only counted. The few that do not count are looked up by their names and taken off."""
    off = Counter()
    for run, basis in db.execute(f"""select {RUN},basis from (select id as name from mes.trend_lookup where dirty=1 union select value from json_each(?))
                                     cross join mes.trend_waiting on id=name where {ORDINARY}""", (json.dumps(list(whole)),)):
        off[run, basis] += 1
    run = ""
    while found := db.execute(f"select {RUN} from mes.trend_waiting indexed by trend_waiting_open_run where {ORDINARY} and {RUN}>? order by {RUN} limit 1",
                              (run,)).fetchone():
        run, = found
        rows = db.execute(f"""select basis,count(*),max(photo) from mes.trend_waiting indexed by trend_waiting_open_run
                              where {ORDINARY} and {RUN}=? group by basis""", (run,)).fetchall()
        if numbers := {basis: number - off[run, basis] for basis, number, _ in rows if number > off[run, basis]}:
            yield run, max(top for *_, top in rows), numbers


def open_groups(db, whole, run, numbers, last=None, gone=()):
    """Of one inspection: ``(rank, photo, basis, number)``, the first of its ordinary re-checks and how many there are (``numbers`` of
    ``open_runs``), once for the trials. ``last``, ``gone``: no photo above that number, and none of these, so that they are counted here."""
    there = "" if last is None else " and photo<=? and photo not in (select value from json_each(?))"
    args = json.dumps(list(whole)), run, *(() if last is None else (last, json.dumps(list(gone))))
    where = f"mes.trend_waiting indexed by trend_waiting_open_run where {_ALONE} and {RUN}=?{there}"
    if last is not None:
        numbers = dict(db.execute(f"select basis,count(*) from {where} group by basis", args).fetchall())
    found = [(basis, number, db.execute(f"select rank,photo from {where} and basis=? order by rank,photo limit 1", (*args, basis)).fetchone())
             for basis, number in numbers.items()]
    return [(*first, basis, number) for basis, number, first in found if first]


def open_rows(db, whole, limit=None):
    """The ordinary re-checks in the order of the list, the first ``limit`` of them: ``(rank, inspection, photo, basis)``."""
    return db.execute(f"""select rank,{RUN},photo,basis from mes.trend_waiting indexed by trend_waiting_open
                          where {_ALONE} order by rank,{RUN},photo limit ?""", (json.dumps(list(whole)), -1 if limit is None else limit)).fetchall()


# A row ``c`` of the candidates whose decision only waits for its second person: the index found its history whole and the
# entry that stands signed, and no answer about it is kept. ``inspection_check_outcome`` says "pending" of such a one. Not
# while the record has changed since it was indexed. Its one parameter: ``review_claims.answered_photos`` as JSON.
ONLY_WAITS = f"""(c.id not in (select value from json_each(?))
    and exists (select 1 from mes.trend_waiting w where w.id=c.id and w.kind={CHECKED} and w.revision>0
                and w.said='OK' and w.person<>'' and w.said_at<>'' and w.photo>0
                and substr(c.id,-length(w.photo)-1)='-'||w.photo)
    and not exists (select 1 from mes.trend_lookup l where l.id=c.id and l.dirty=1))"""


def _agreed(state, identifier, actor, revision, decision, at, photo):
    run, _, pid = identifier.rpartition("-")
    entry = dict(event="decision", actor=actor, revision=revision, decision=decision, at=at, pid=photo)
    return bool(photo) and str(photo) == pid and review_claims.inspection_check_outcome(state, run, entry) == "agreed"


def differing(db):
    """The records on which people can differ, as a condition for a query over ``mes.decisions``."""
    return f"id in ({LIVE} union select id from mes.trend_waiting where differs=1)" if ready(db) else "1"
