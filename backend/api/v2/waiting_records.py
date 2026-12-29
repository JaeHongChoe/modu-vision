"""Which records of the decision ledger the review list and the list of disagreements have to look at.

The ledger is never trimmed, so neither list may read all of it. One small row (``trend_waiting``) stands for each record
that a list could need. It is written with the record (``operation_trends._lookup``) or by the background filling, from the
body alone and by the same conditions the lists ask, and decides nothing by itself:

- ``LINE``: a line record that waits for a person. The row holds all that the order and the number of the list need.
- ``PHOTO``: an inspected photo that can wait whatever the settings say: a re-check, or a pass nobody can read.
- ``CHECKED``: one that can wait only while the two-person check is on: a person's decision, a settled pass.
- ``PASSED``: a pass the model gave. It waits only while something outside its inspection holds it (``held_now``), which the
  row answers without its body: the model (``basis``), when the photo arrived (``at``, seconds) and its picture (``digest``).
- ``UNREAD``: a body that is no JSON. It is read each time, and says there what it says without this table.
- ``differs``: people can disagree on it.

The state names the rest: a pass somebody answered about with the check off, and the asking person's own held passes
(``photo_candidates``). ``restored_records`` names the passes held after a restore. A record that was written past
``operation_trends.record`` is ``dirty`` there and read each time. Until the filling is complete (``ready``) the lists read
the whole ledger, as they do for a ledger no version with this table has opened for writing.

A change of a condition here, of ``stored_values.record``, ``history_entries``, ``verdicts.line`` or the opinions on a line
record needs another ``operation_trends.LOOKUP_REVISION``."""
from functools import lru_cache
import json

from . import history_entries, review_claims, stored_values

LINE, PHOTO, CHECKED, PASSED, UNREAD = 1, 2, 3, 4, 9
PICTURE = 16   # so much of the identity of a picture finds the photos that have it; whoever finds one compares the rest
COLUMNS = "id,kind,at,basis,person,digest,revision,said,said_at,photo,differs"

LINE_SECOND = "json_extract(body,'$.lineSecondCheck.state')='pending'"
FIRST_PERSON = f"CASE WHEN {LINE_SECOND} THEN json_extract(body,'$.lineSecondCheck.first') END"
# The line records that wait for a person: a stored re-check, and a stored pass whose own history does not support the good
# it rests on. Every page shows that one as a re-check (``decision_records.pass_held``). Not a re-check that a person has
# passed: it stays one because nothing proves its photo (``verdicts.line``), and there is nothing left to decide.
LINE_ASKED = f"""(json_extract(body,'$.verdict')='재검' AND json_extract(body,'$.humanVerdict') IS NOT 'OK'
    OR json_extract(body,'$.verdict')='합격' AND {history_entries.UNSUPPORTED_GOOD})"""
# Only the candidates that a write or the filling has indexed already are read again by Python.
LINE_DAMAGED = """CASE WHEN EXISTS (SELECT 1 FROM mes.trend_line_reviews WHERE trend_line_reviews.id=decisions.id)
    THEN stored_bad(cast(body as blob)) ELSE 0 END"""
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
# Two entries, or one and an answer to a region or a repeated reject: fewer than two people cannot differ.
CAN_DIFFER = """(json_array_length(body,'$.overrideHistory')>1
    OR json_array_length(body,'$.overrideHistory')=1
       AND (json_array_length(body,'$.regionHistory')>0 OR json_array_length(body,'$.regionDecisions')>0
            OR json_type(body,'$.initialCarriedDecision')='object' OR json_type(body,'$.carriedDecision')='object'))"""


@lru_cache(None)
def line_columns():
    """``(basis, waits)`` of a line record in SQL. ``waits`` leaves out what only ``restored_records`` knows."""
    from .line_inference import BASIS_SQL   # it imports the ledger, which imports this module

    return BASIS_SQL, f"({BASIS_SQL}) IS NOT NULL AND ({LINE_ASKED} OR {LINE_DAMAGED})"


def register(db):
    """What the queries ask Python (``record_recovery.as_text``: every connection that reads the ledger). They hand over the
    bytes: a text that is no UTF-8 can be JSON to SQLite, and Python would refuse it together with the whole answer."""
    db.create_function("stored_bad", 1, lambda body: stored_values.bad_record(body), deterministic=True)
    db.create_function("line_differs", 2, _line_differs, deterministic=True)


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
    db.execute("""create table if not exists mes.trend_waiting(
        id text primary key, kind integer, at text, basis text, person text, digest text,
        revision integer, said text, said_at text, photo integer, differs integer not null) without rowid""")
    db.execute(f"create index if not exists mes.trend_waiting_line on trend_waiting(at,id) where kind={LINE}")
    db.execute("create index if not exists mes.trend_waiting_kind on trend_waiting(kind)")
    db.execute(f"create index if not exists mes.trend_waiting_picture on trend_waiting(digest) where kind={PASSED}")
    db.execute(f"create index if not exists mes.trend_waiting_model on trend_waiting(basis,at) where kind={PASSED}")
    db.execute("create index if not exists mes.trend_waiting_differs on trend_waiting(id) where differs=1")
    # Another number for a record, or none: what stood under the old one is about nothing any more.
    db.execute("""create trigger if not exists mes.trend_waiting_delete after delete on decisions
        begin delete from trend_waiting where id=old.id; end""")
    db.execute("""create trigger if not exists mes.trend_waiting_rename after update of id on decisions
        when old.id is not new.id begin delete from trend_waiting where id=old.id; end""")


@lru_cache(None)
def _marks():
    from .decision_records import ILLEGIBLE

    basis, waits = line_columns()
    # An inspected photo is "<inspection>-<number>". The index of open photos has the two apart.
    pending = """EXISTS (SELECT 1 FROM mes.trend_run_reviews r WHERE r.pending
        AND r.run=substr(rtrim(id,'0123456789'),1,length(rtrim(id,'0123456789'))-1)
        AND r.photo=substr(id,length(rtrim(id,'0123456789'))+1))"""
    source, verdict = "json_extract(body,'$.source')", "json_extract(body,'$.verdict')"
    # ``limit -1``: SQLite reads each body once and does not ask the conditions again for every column.
    return f"""insert or replace into mes.trend_waiting({COLUMNS})
        select id,kind,at,basis,
               case kind when {LINE} then person when {CHECKED} then json_extract(entry,'$.actor') end,
               case kind when {LINE} then json_extract(body,'$.photoHash')
                         when {PASSED} then substr(json_extract(body,'$.pixels'),1,{PICTURE}) end,
               case when kind={CHECKED} and not settled and json_type(entry,'$.revision')='integer'
                         and json_extract(entry,'$.decision') is json_extract(body,'$.humanVerdict')
                    then json_extract(entry,'$.revision') end,
               json_extract(entry,'$.decision'),json_extract(entry,'$.at'),json_extract(entry,'$.pid'),differs
        from (select id,case when kind={PASSED} then json_extract(body,'$.passBasis.receivedAt') else at end as at,body,kind,differs,
                     case kind when {LINE} then {basis} when {PASSED} then json_extract(body,'$.modelId') end as basis,
                     case when kind={LINE} then {FIRST_PERSON} end as person,
                     case when kind={CHECKED} then {CHECKED_ENTRY} end as entry,
                     case when kind={CHECKED} then {verdict}='합격' and {SETTLED} end as settled
              from (select id,at,body,
                           case when not coalesce(json_valid(body),0) then {UNREAD}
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


_LIVE = f"select id from mes.trend_lookup where dirty=1 union select id from mes.trend_waiting where kind={UNREAD}"


def restored(db):
    """The passes held after a restore, for a query. An older ledger may never have been opened for writing."""
    there = db.execute("select 1 from mes.sqlite_master where name='restored_records'").fetchone()
    return "id in (select id from mes.restored_records where held=1)" if there else "0"


def lines(db):
    """``(id, basis, first person, digest)`` of every line record that waits, in the order in which they arrived."""
    basis, waits = line_columns()
    held = restored(db)
    asked = f"""select id,at,{basis} as basis,{FIRST_PERSON} as person,json_extract(body,'$.photoHash') as digest
                from mes.decisions where :live: json_extract(body,'$.source')='api' and ({held} or {waits})"""
    if ready(db):
        live = _LIVE + (" union select id from mes.restored_records where held=1" if held != "0" else "")
        asked = f"""select id,at,basis,person,digest from mes.trend_waiting where kind={LINE} and id not in ({live})
                    union all {asked.replace(":live:", f"id in ({live}) and")}"""
    return db.execute(f"select id,basis,person,digest from ({asked.replace(':live:', '')}) order by at,id").fetchall()


def photo_candidates(db, state, own):
    """Put the inspected photos that can wait into ``temp.candidates``. False: only the whole ledger says which.
    ``own``: the passes people gave that are held now (``held_now``)."""
    if not ready(db):
        return False
    db.execute("create temp table candidates(id text primary key) without rowid")
    db.execute(f"insert or ignore into candidates {_LIVE} union select id from mes.trend_waiting where kind={PHOTO}")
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
    db.commit()
    return True


def _agreed(state, identifier, actor, revision, decision, at, photo):
    run, _, pid = identifier.rpartition("-")
    entry = dict(event="decision", actor=actor, revision=revision, decision=decision, at=at, pid=photo)
    return bool(photo) and str(photo) == pid and review_claims.inspection_check_outcome(state, run, entry) == "agreed"


def differing(db):
    """The records on which people can differ, as a condition for a query over ``mes.decisions``."""
    return f"id in ({_LIVE} union select id from mes.trend_waiting where differs=1)" if ready(db) else "1"
