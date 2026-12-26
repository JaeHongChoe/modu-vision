"""A stored value that can be read and must not be believed, marked in the inspection that holds it.

The mark is a row of its own (``TABLE``) in the inspection's file: what kind of value it is and where it stands, the value as
it was found there, what it was compared with, and when. The value itself stays as it is. A version that does not know the
table opens the file as before and reads what it always read there. Nothing takes a mark out again, so it stands after every
later comparison and start, in a copy of the file, and whatever happens to the index.

``ACTION`` is the one kind so far: what an action of a photo's history says (``photo_history``) against the entry of the same
action in the decision record. ``photo_history.read_actions`` asks for the marks, so a marked action is one that nobody can
read, with everything that follows from it, and no other reader has to know of it. Whoever marks values of another kind adds
the kind here, and asks ``marked`` in the one reader of that value."""
from __future__ import annotations

import json
from datetime import datetime, timezone

NAME = "doubted_values"
TABLE = """create table if not exists main.doubted_values(
    kind text not null, pid integer not null, place text not null, here, record, at text not null,
    primary key(kind, pid, place))"""
ACTION = "action"   # ``place``: the row of the history
SAYS = ("kind", "via", "verdict", "target", "opinion")   # what was done; who did it says the row (``record_recovery.SAID``)
DOUBTED = "doubted"   # in an entry of the record: its action is marked here


def mark(db, kind, pid, place, here, record):
    """The first mark of a value stays: ``here`` and ``record`` are what stood there when the two were found to differ."""
    db.execute(TABLE)
    db.execute("insert or ignore into main.doubted_values values(?,?,?,?,?,?)",
               (kind, pid, str(place), here, record, datetime.now(timezone.utc).isoformat()))


def marked(db, kind, pids=None):
    """``{(photo, place)}`` of this kind, of these photos or of the whole inspection."""
    if not db.execute("select 1 from main.sqlite_master where name=? and type='table'", (NAME,)).fetchone():
        return frozenset()
    sql, given = "select pid,place from main.doubted_values where kind=?", [kind]
    if pids is not None:
        sql += " and pid in (select value from json_each(?))"
        given.append(json.dumps(list(pids)))
    return frozenset((pid, place) for pid, place in db.execute(sql, given))


# ------------------------------------------------------------------ an action and its entry in the decision record

def differing(pid, rows, actions, record):
    """``[(row, entry)]``: the actions of this photo that the entry of the same action contradicts. ``rows``: its history as
    ``photo_history.History`` holds it; ``actions``: ``{row: action}``, None for one that nobody can read. An entry that names
    no action says nothing (earlier versions wrote none), and neither does one that no version wrote."""
    from . import history_entries, record_recovery

    entries = record.get("overrideHistory")
    if not actions or not isinstance(entries, list):
        return []
    found = []
    for row, entry in zip(rows, entries):
        said = actions.get(row[0])
        act = entry.get("act") if said and isinstance(entry, dict) else None
        if isinstance(act, dict):
            if all(act.get(key) == (said.get(key) or None) for key in SAYS):
                continue
            if not history_entries.accepted(entry, row[0], photo=pid, graded=False):
                continue
        elif act is not None or not said or not (isinstance(entry, dict) and entry.get(DOUBTED) is True):
            continue
        mine = dict(zip(("revision", "event", "previous", "decision", "actor", "at"), row))
        if not record_recovery._same(mine, entry):
            continue   # another action: the two histories part here (``record_recovery.newer``)
        if act and act.get("kind") == "legacy":
            # What an earlier version left is brought back from the ledger as what its row says.
            read = record_recovery._meaning(entry, {}, None)
            if all((read.get(key) or None) == (said.get(key) or None) for key in SAYS):
                continue
        found.append((row[0], entry))
    return found


def compared(history, record):
    """A comparison, before anything is taken from one of the two: the photo's history, read again when an action of it was
    marked now."""
    from .photo_history import History

    found = differing(history.pid, history.rows, history.metas, record)
    if not found:
        return history
    note(history.db, history.pid, found)
    return History(history.db, history.pid, history.row, history.details, history.spec)


def against_record(db, run, pid):
    """The same question about one photo, before something is stored on it: ``differing``, and nothing is written."""
    from . import photo_history, record_recovery, review_claims

    tables = photo_history._tables(db)
    rows = [tuple(row) for row in db.execute(
        "select revision,event,previous,decision,actor,at from main.decisions where pid=? order by revision", (pid,))
            ] if {"decisions", "decision_actions"} <= tables else []
    if not rows or (ledger := review_claims._ledger(db)) is None:
        return []
    with ledger as book:
        record = record_recovery.record_of(book, run, pid)
    return differing(pid, rows, {revision: said for _, revision, said in photo_history.read_actions(db, [pid])}, record)


def unwritten(db, run):
    """The photos with a mark that their decision record does not say yet: a comparison writes it anew, once."""
    from . import record_recovery

    found = set()
    for pid, place in marked(db, ACTION):
        entries = record_recovery.record_of(db, run, pid).get("overrideHistory")
        if isinstance(entries, list) and int(place) <= len(entries) and not (
                isinstance(entries[int(place) - 1], dict) and entries[int(place) - 1].get(DOUBTED) is True):
            found.add(pid)
    return found


def note(db, pid, found):
    """Mark them, in the transaction of what is stored next."""
    for row, entry in found:
        here = db.execute("select body from main.decision_actions where pid=? and revision=?", (pid, row)).fetchone()[0]
        mark(db, ACTION, pid, row, here, json.dumps(entry, ensure_ascii=False))
