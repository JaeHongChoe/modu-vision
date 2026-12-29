"""When a map of where the model looked may be shown at all (``explanations`` draws it).

Two rules. A photo that waits for its second person is judged independently: while any inspection or line record of
the project with the same picture waits, nobody but the person who made its first decision gets a map of that picture,
at whichever stored address it is asked for. And a map of a past inspection explains what was inspected: the model
files and the picture must still be the ones the inspection recorded.

Nothing here writes to a run or a decision. Whether somebody has already seen a map is not tracked, and a person who
holds the photo file can still submit it afresh: that map is given and noted in the project's access history.
"""

from collections import OrderedDict
from contextlib import closing
import hashlib
import json
import sqlite3
import threading

from PIL import Image

from backend.engine.class_activation import Unavailable, check_deadline
from . import access, decision_records, inspection_evidence, model_binding, photo_pages, review_claims, store

# A record that cannot be read as JSON is no waiting record, and it must not stop the index from being made.
PENDING_LINE = ("json_extract(case when json_valid(body) then body end,'$.lineSecondCheck.state')='pending'")
LISTED = 20
INTAKE = "photoPixels"  # in a line record: ``picture`` of the photo it was sent
NOTES = "mapNotes"  # in the project record, beside the access history and with a limit of its own
NOTE_LIMIT = 1000
_pictures = OrderedDict()
_guard = threading.Lock()


def schema(db):
    """Finds the few line records that wait for a second person without reading the whole ledger."""
    db.execute(f"create index if not exists mes.decisions_line_waiting on decisions(id) where {PENDING_LINE}")


def picture(data):
    """The photo as people see it (``inspection_evidence.pixel_identity``), decoded once per file content."""
    key = hashlib.sha256(data).hexdigest()
    with _guard:
        if key in _pictures:
            _pictures.move_to_end(key)
            return _pictures[key]
    check_deadline()
    try:
        found = inspection_evidence.pixel_identity(data)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise Unavailable("unreadable") from None
    with _guard:
        _pictures[key] = found
        while len(_pictures) > 4096:
            _pictures.popitem(last=False)
    return found


def awaiting_second(db, state, jid, reader, photo_ids):
    """Of these photos, those someone else confirmed and a second person must still judge independently.

    Whoever did not make the first decision may be that second person, whatever their role and whether or not the
    first decision itself is shown. The person who confirmed has already seen the map."""
    return {pid for pid, outcome in review_claims.inspection_check_outcomes(
        db, state, jid, photo_ids, exclude_actor=reader) if outcome == "pending"}


def withhold(db, request, jid, items):
    """Do not offer a map of a photo that is waiting for its second person."""
    from .inspection import actor
    state = getattr(request.state, "inspection_check_state", {})
    offered = [item["id"] for item in items if item.get("explanationUrl")]
    if offered and review_claims.checking(state):
        waiting = awaiting_second(db, state, jid, actor(request), offered)
        for item in items:
            if item["id"] in waiting:
                item.pop("explanationUrl", None)


def _ledger(project):
    """The project's decision ledger, read only: a map never creates or upgrades it. None before any decision."""
    path = store.v2_dir(project) / decision_records.FILE
    if not path.is_file():
        return None
    db = sqlite3.connect(":memory:", uri=True, timeout=5)
    try:
        decision_records.record_recovery.as_text(db, path.parent)   # one damaged text stops no other record
        db.execute("ATTACH DATABASE ? AS mes", (path.resolve().as_uri() + "?mode=ro",))
    except BaseException:
        db.close()
        raise
    return db


def _tables(db):
    return {row[0] for row in db.execute("SELECT name FROM mes.sqlite_master WHERE type='table'").fetchall()}


def _waiting_lines(db):
    # An answer given before the model had judged (a timeout) has no picture in its record: the ledger's index of what
    # people said about a picture (``carried.keep_line_word``) knows it since the first person's word.
    known = "(SELECT pixels FROM mes.line_words w WHERE w.id=decisions.id)" if "line_words" in _tables(db) else "NULL"
    return db.execute(f"""SELECT id, json_extract(body,'$.photoHash'), coalesce(json_extract(body,'$.{INTAKE}'),{known}),
                                 json_extract(body,'$.lineSecondCheck.first')
                          FROM mes.decisions WHERE {PENDING_LINE}""").fetchall()


def waiting_rows(project, state, reader, content, *, file=None):
    """The records of this project with this picture that wait for a second person other than ``reader``.

    ``content`` is ``picture(data)`` and ``file`` the SHA-256 of the file. ``state`` is read before this call: an
    opinion or a decision saved in between leaves the photo waiting, never open. Decided inspection photos are found
    through the ledger's index by picture. A line record keeps the digest of the file it was sent and, taken at
    intake, of its picture, because the same picture can be stored in another file: nothing is decoded here."""
    ledger = _ledger(project)
    if ledger is None:
        return []
    from .inspection import deleted_run_ids
    with closing(ledger) as db:
        tables = _tables(db)
        found = []
        if review_claims.checking(state) and "photo_decisions" in tables:
            gone = deleted_run_ids(state)
            decided = {}
            for run, pid in db.execute("SELECT run, pid FROM mes.photo_decisions WHERE pixels=?", (content,)).fetchall():
                if run not in gone:
                    decided.setdefault(run, []).append(pid)
            for run, ids in decided.items():
                found.extend(dict(run=run, photoId=pid) for pid in sorted(_waiting_in(project, state, run, reader, ids)))
        lines = _waiting_lines(db) if "decisions" in tables else []
        for identifier, digest, pixels, first in lines:
            if first != reader and (digest and digest == file or pixels and pixels == content):
                found.append(dict(lineDecision=identifier))
    return found


def _waiting_in(project, state, run, reader, ids):
    """The inspection's own file decides, by the same rule as its screens. One that is gone waits for nobody. In one that
    is damaged or does not open nobody can say what waits: all of it does, and the operation page names the inspection."""
    from . import unstarted
    from .inspection import home
    root = home(project) / run
    path = root / "run.sqlite"
    if closed := unstarted.does_not_open(root):   # not one that is gone: no right to it, or a folder in its place
        unstarted.inspection_unreadable(project, run, closed)
        return set(ids)
    if not store.run_file(root):
        return set()
    try:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
            db.row_factory = sqlite3.Row
            return awaiting_second(db, state, run, reader, ids)
    except unstarted.UNREADABLE as exc:
        if unstarted.passing(exc):
            raise
        unstarted.inspection_unreadable(project, run, exc)
        return set(ids)


def require_free(project, reader, data, *, row=None):
    """No record with this picture, nor the inspection photo ``row``, waits for a second person who could be
    ``reader``."""
    state = store.metadata(project)[0]
    if row and _waiting_in(project, state, row[0], reader, [row[1]]):
        raise Unavailable("second_check")
    if waiting_rows(project, state, reader, picture(data), file=hashlib.sha256(data).hexdigest()):
        raise Unavailable("second_check")


def two_person_check_in_use(project):
    """Whether anything here can be waiting: asked only when the picture behind an address is unknown."""
    if review_claims.checking(store.metadata(project)[0]):
        return True
    ledger = _ledger(project)
    if ledger is None:
        return False
    with closing(ledger) as db:
        return "decisions" in _tables(db) and bool(_waiting_lines(db))


def note_fresh_map(project, request, reader, model_id, data):
    """A person submitted a photo afresh and gets its map, although a record with that picture waits for its
    second person. It cannot be prevented (they hold the file), so it is written where the project's access and
    review settings are audited: one line for an account and a picture, however often it is asked for, in a list of
    its own that can never push out a change of roles."""
    state = store.metadata(project)[0]
    content = picture(data)
    rows = waiting_rows(project, state, reader, content, file=hashlib.sha256(data).hexdigest())
    if not rows:
        return
    with store.project_lock(project), photo_pages.connection(project) as db:
        current, _ = photo_pages.metadata(db)
        _note(current, request, content, dict(modelId=model_id, rows=rows[:LISTED], count=len(rows)))
        db.execute("UPDATE meta SET body=?", (json.dumps(current),))


def _note(state, request, content, facts):
    entry = {}
    access.audit(entry, request, "map_during_second_check", picture=content, **facts)
    entry, = entry["accessHistory"]
    kept = state.setdefault(NOTES, [])
    earlier = next((n for n in kept if (n["actor"], n["picture"]) == (entry["actor"], content)), None)
    if earlier:
        kept.remove(earlier)
        entry.update(at=earlier["at"], times=earlier["times"] + 1, lastAt=entry["at"])
    else:
        entry["times"] = 1
    kept.append(entry)
    del kept[:-NOTE_LIMIT]


def noted(state):
    """The notes as entries of the access history."""
    return [{k: v for k, v in note.items() if k != "picture"} for note in state.get(NOTES, [])]


def require_recorded(project, model_id, details, data):
    """The inspection's own record against the model files and the photo as they are now."""
    if not details.get("mapModel") or not details.get("pixels"):
        raise Unavailable("unrecorded")
    if not model_binding.matches(project, model_id, details["mapModel"]):
        raise Unavailable(model_binding.REASON)
    if details.get("photoContent", hashlib.sha256(data).hexdigest()) != hashlib.sha256(data).hexdigest():
        raise Unavailable("photo_changed")
    if picture(data) != details["pixels"]:
        raise Unavailable("photo_changed")
