"""The small part of a verdict read by the reviewer pace report.

A stored history is a projection, never authority for a verdict. A write outside
decision_records.save invalidates it in the same transaction. Such a record is
read directly, including after a stop between two writes. Triggers need no
application functions, so maintenance connections can still write the ledger.
"""
import json

from . import record_recovery


def _entry(item):
    history = item.get("overrideHistory")
    reasons = item.get("initialReasons")
    damaged = reasons == [record_recovery.DAMAGED]
    if history is None and isinstance(reasons, list) and reasons[:1] == [record_recovery.DAMAGED]:
        return "[true,[]]"
    if history is None:
        return None
    if not isinstance(history, list):
        return "[true,[]]"
    events = []
    for event in history:
        if not isinstance(event, dict):
            damaged = True
        elif (event.get("event") != "undo" and
              (event.get("decision") is not None or event.get("event") == "disagreement")):
            events.append((event.get("actor"), event.get("at"), event.get("visibleMs")))
    return json.dumps((damaged, events)) if damaged or events else None


def _read(body):
    item = record_recovery.readable(body)
    return _entry(item) if item is not None else "[true,[]]"


def schema(db):
    if db.execute("""select count(*) from mes.sqlite_master where name in
            ('review_pace','pace_insert','pace_update','pace_delete')""").fetchone()[0] == 4:
        return
    db.execute("savepoint make_pace")
    try:
        db.execute("create table if not exists mes.review_pace(id text primary key, events text)")
        db.execute("delete from mes.review_pace")
        # A freshly published ledger has no application functions registered yet.
        if db.execute("select 1 from mes.decisions limit 1").fetchone():
            _populate(db)
        for event in ("insert", "update", "delete"):
            remove = "delete from review_pace where id=old.id;" if event != "insert" else ""
            dirty = ("""insert into review_pace values(new.id,null)
                        on conflict(id) do update set events=null;""" if event != "delete" else "")
            db.execute(f"""create trigger if not exists mes.pace_{event} after {event} on decisions
                           begin {remove} {dirty} end""")
    except BaseException:
        db.execute("rollback to make_pace")
        raise
    finally:
        db.execute("release make_pace")


def record(db, item):
    identifier = item["decisionId"]
    if events := _entry(item):
        db.execute("update mes.review_pace set events=? where id=?", (events, identifier))
    else:
        db.execute("delete from mes.review_pace where id=?", (identifier,))


def entries(db):
    # One snapshot. Release the reader before parsing the events.
    db.create_function("pace_entry", 1, _read)
    rows = db.execute("""select coalesce(events, (select pace_entry(cast(body as blob))
                         from mes.decisions d where d.id is p.id)) from mes.review_pace p""").fetchall()
    for raw, in rows:
        if raw:
            yield json.loads(raw)


def _populate(db):
    db.create_function("pace_entry", 1, _read)
    # The old report's filter, including non-UTF8, non-objects and damaged
    # records without a history. Only candidates cross into the JSON reader.
    db.execute(f"""insert into mes.review_pace
        select id,pace_entry(case when {record_recovery.UNREADABLE} then null else body end)
        from mes.decisions where case when {record_recovery.UNREADABLE} then 1
        else json_type(body,'$.overrideHistory') not in ('array','null')
          or json_array_length(body,'$.overrideHistory')>0
          or json_extract(body,'$.initialReasons[0]')=? end""", (record_recovery.DAMAGED,))
    db.execute("delete from mes.review_pace where events is null")
