"""What turning the two-person check on does to passes already given, and how many it reaches.

With the check on, a person's pass is no pass until a different person agrees (``review_claims.checking``),
whenever it was given: from the moment it is turned on, such a pass is no longer shown, counted or handed
out as a pass. Nothing repeats a pass (no pass is carried), so what follows at once (``follow``) is only:

- a watch's copy of such a pass, and a per-verdict copy's file of it, leave their pass folder for the review
  folder through the withdrawn-pass route (``live_copies.take_back``). A file that something downstream already
  took from the pass folder is reported in the operation status and notified, like every withdrawn pass.

The intent is stored with the change that causes it (``FOLLOW``, written in the settings save): an inspection that
cannot be read at that moment keeps the intent on record, and it is carried out again by the retry of the
withdrawn-pass queue (``live_copies.retry_waiting``, ``live_copies.settle`` with ``retry``) and at the next start,
until every inspection was reached.

An answer already sent to the line is not taken back and no correction is sent for it. ``preview`` counts what
turning it on would reach, for the dialog that applies it.
"""
from __future__ import annotations

import json
import logging
import sqlite3
from contextlib import closing

from . import decision_records, live_copies, notice_follow, review_claims, store

REASON = "second_check_pending"
FOLLOW = "secondCheckFollow"


def _runs(project, state):
    from . import inspection

    folder = inspection.home(project)
    deleted = inspection.deleted_run_ids(state)
    if not folder.is_dir() or folder.is_symlink():
        return []
    return [root for root in sorted(folder.iterdir())
            if not (root.name.startswith(".") or root.name in deleted or root.is_symlink()
                    or (root / "run.sqlite").is_symlink() or not (root / "run.sqlite").is_file())]


def _read(root):
    db = sqlite3.connect((root / "run.sqlite").resolve().as_uri() + "?mode=ro", uri=True, timeout=30)
    db.row_factory = sqlite3.Row
    return closing(db)


def _spec(db):
    try:
        row = db.execute("select spec from run").fetchone()
        return json.loads(row[0]) if row else {}
    except (sqlite3.Error, ValueError, TypeError):
        return {}


def _copied_passes(db, pids):
    """Of ``pids``, the photos a watch copied to the pass folder (an earlier version kept no folder name)."""
    if not pids or not db.execute("select 1 from sqlite_master where name='snapshots'").fetchone():
        return set()
    from . import inspection

    labelled = "copiedLabel" in {column[1] for column in db.execute("pragma table_info(snapshots)")}
    marks = ",".join("?" * len(pids))
    ok = inspection.LABEL["OK"]
    # A copy can be on record before it was confirmed (``live_copies.planned``).
    query = (f"select pid from snapshots where pid in ({marks}) and "
             + ("(copiedLabel=? or copied=1 and copiedLabel is null)" if labelled else "copied=1"))
    return {row[0] for row in db.execute(query, (*pids, *([ok] if labelled else [])))}


def _exported(db):
    """Photo -> how many per-verdict copies put it in their pass folder (``live_copies.exported``)."""
    if not db.execute("select 1 from sqlite_master where name='export_copies'").fetchone():
        return {}
    return dict(db.execute("select pid,count(*) from export_copies group by pid").fetchall())


def preview(project, percent):
    """What switching the check (``percent`` 100: on, 0: off) would reach now: ``waiting`` (people's passes that would start
    waiting for a second person) and ``passFolder`` (files of those in a pass folder, which leave it: a watch's
    copy, and each per-verdict copy's file). ``copies`` and ``lineAnswers`` are always 0: no pass is carried.
    ``notices``: how many notices the receiver gets, because a pass it was told of waits now, or, when the check is
    switched off, because a pass that waited stands."""
    state = store.metadata(project)[0]
    raised = dict(state, secondCheckPercent=percent)
    found = dict(waiting=0, passFolder=0, copies=0, lineAnswers=0, notices=0)
    if review_claims.percent(raised) == review_claims.percent(state):
        return found
    changed = set()
    for root in _runs(project, state):
        try:
            with _read(root) as db:
                spec = _spec(db)
                if not spec or spec.get("mode") == "sorting":
                    continue
                now = review_claims.unconfirmed_passes(db, state, root.name)
                then = review_claims.unconfirmed_passes(db, raised, root.name)
                changed |= {f"{root.name}-{pid}" for pid in now ^ then}
                if drawn := then - now:
                    found["waiting"] += len(drawn)
                    if (spec.get("watch") or {}).get("copyTo"):
                        found["passFolder"] += len(_copied_passes(db, sorted(drawn)))
                    exported = _exported(db)
                    found["passFolder"] += sum(exported.get(pid, 0) for pid in drawn)
        except sqlite3.Error:
            logging.getLogger(__name__).exception("An inspection could not be read for the raise preview")
    found["notices"] = notice_follow.expected(project, raised, changed)
    return found


def follow(project, actor=None):
    """After the check was turned on: a watch's copy and a per-verdict copy's file of a pass that now waits for its
    second person leave the pass folder. Returns how many photos were queued. The stored intent (``FOLLOW``) is
    cleared only when every inspection was reached."""
    from . import inspection

    state = store.metadata(project)[0]
    intent = state.get(FOLLOW)
    if not review_claims.checking(state):
        _done(project, intent)
        return 0
    actor = actor or (intent or {}).get("actor") or "server"
    moved = unread = 0
    for root in _runs(project, state):
        try:
            with _read(root) as db:
                spec = _spec(db)
                if not spec:
                    raise sqlite3.DatabaseError("the inspection's recipe could not be read")
                watch = (spec.get("watch") or {}).get("copyTo")
                exported = _exported(db)
                if spec.get("mode") == "sorting" or not (watch or exported):
                    continue
                waiting = review_claims.unconfirmed_passes(db, state, root.name)
                candidates = sorted((_copied_passes(db, sorted(waiting)) if watch else set())
                                    | (waiting & exported.keys()))
            if not candidates:
                continue
            with store.project_lock(project), inspection.connection(root) as db:
                decision_records.begin_run_write(db, root)
                live_copies.schema(db)
                for pid in candidates:
                    moved += bool(live_copies.take_back(project, db, root, pid, REASON, actor, state=state))
        except sqlite3.Error:
            # The intent stays on record for this inspection: the retry and the next start carry it out.
            unread += 1
            logging.getLogger(__name__).exception("A pass copy could not be queued after the check was turned on")
    if not unread:
        _done(project, intent)
    if moved:
        live_copies.settle(project)
    return moved


def _done(project, intent):
    if not intent:
        return
    with store.transaction(project) as state:
        if state.get(FOLLOW) == intent:
            del state[FOLLOW]


def resume(project):
    """Carry out a stored intent that could not be finished (an inspection was unreadable, or the server stopped).

    A project without a catalogue has stored no intent; reading its state here would create the catalogue (and take
    the project lock) from a background retry, so it is not read."""
    if not (store.v2_dir(project) / "catalog.sqlite").is_file():
        return
    try:
        if store.metadata(project)[0].get(FOLLOW):
            follow(project)
    except Exception:
        logging.getLogger(__name__).exception("The stored follow-up of turning the check on is left for the retry")
