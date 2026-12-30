"""The small part of a verdict read by the reviewer pace report.

A stored history is a projection, never authority for a verdict. A write outside
decision_records.save invalidates it in the same transaction. Such a record is
read directly, including after a stop between two writes. Triggers need no
application functions, so maintenance connections can still write the ledger.
"""
import json

from . import record_recovery

FAST_MS = 1000
"""An answer sooner than this after the photo came on screen is counted apart. It holds nothing back."""
# The records whose last answer was that fast, and those to be read again (``events`` is null): an index holds only these,
# so the page of an open inspection does not read all its decided photos at every look.
FAST = f"""(events is null or (json_type(events,'$[1][#-1][2]')='integer'
        and json_extract(events,'$[1][#-1][2]')<{FAST_MS}))"""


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
    _tables(db)
    if not db.execute("select 1 from mes.sqlite_master where name='pace_fast'").fetchone():
        db.execute(f"create index mes.pace_fast on review_pace(id) where {FAST}")


def _tables(db):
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
    # A bulk import can have left every row dirty. Take one snapshot, skip ordinary
    # empty histories as in _populate and release the cursor before Python decodes
    # the rest. Copy only the history, never a whole project's policies and scores.
    # A suspect body still goes to exactly the same reader as before.
    rows = db.execute(f"""select events, case when events is null then
        (select case when body is null then x'' when {record_recovery.UNREADABLE} then cast(body as blob)
            when json_type(body,'$.overrideHistory') not in ('array','null')
              or json_extract(body,'$.initialReasons[0]')=? then cast(body as blob)
            when json_array_length(body,'$.overrideHistory')>0
              then '{{"overrideHistory":'||json_extract(body,'$.overrideHistory')||'}}'
            else 0 end from mes.decisions d where d.id is p.id)
        end from mes.review_pace p""", (record_recovery.DAMAGED,)).fetchall()
    for raw, body in rows:
        # A null scalar subquery means no decision. An existing null body above is damaged.
        if raw is None and body is not None and body != 0:
            raw = _read(body)
        if raw:
            yield json.loads(raw)


def quick(db, state, *, run=None, ids=()):
    """The decision numbers of one inspection, or of ``ids``, whose last answer, or a second person's on it, came within one
    second of the photo being on screen. Without a measurement (an API client, an earlier version) nothing is said."""
    def fast(visible):
        return type(visible) is int and visible < FAST_MS

    db.create_function("pace_entry", 1, _read)
    found, ids = set(), set(ids)
    for identifier, raw in db.execute("""select id,coalesce(events, (select pace_entry(cast(body as blob))
            from mes.decisions d where d.id is p.id)) from mes.review_pace p where """
            + ("id in (select value from json_each(?))" if run is None else "id>? and id<?") + " and " + FAST,
            (json.dumps(list(ids)),) if run is None else (run + "-", run + ".")):   # "." follows "-"
        events = json.loads(raw)[1] if raw else []
        if events and fast(events[-1][2]):
            found.add(identifier)
    prefix = "second/inspection/" + (f"{run}-" if run else "")
    for key, answer in (state.get("reviewResults") or {}).items():
        identifier = key.split("/")[2] if key.startswith(prefix) else None
        # ``second/inspection/<decision number>/<revision>``: an agreement leaves no row in the history of the photo.
        if (identifier and isinstance(answer, dict)
                and answer.get("action") in ("agree", "disagree") and fast(answer.get("visibleMs"))
                and (identifier in ids if run is None else identifier.rpartition("-")[0] == run)):
            found.add(identifier)
    return found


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
