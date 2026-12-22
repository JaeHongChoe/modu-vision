"""What raising the two-person percentage does to decisions already made, and how many it reaches.

A higher percentage also draws earlier decisions, for good (``review_claims.draw_percent``): a person's pass it
draws is no pass until a different person confirms it, and lowering the percentage later does not bring it back.
Raising it therefore reaches back, in the moment it is saved (``follow``):

- a repeat of such a pass in another inspection, and a line answer that repeated it, stop standing and wait for
  a person (``carried.supported``), as when the original changes;
- a watch's copy of such a pass, or of its repeat, leaves the pass folder for the review folder through the
  withdrawn-pass route (``live_copies.take_back``). A copy that something downstream already took from the pass
  folder is reported in the operation status and notified, like every withdrawn pass.

``preview`` counts what a raise would reach, for the dialog that applies it. A line record is drawn when a
person decides it (``line_inference.line_action``); a raise does not reach line records decided before it.
"""
from __future__ import annotations

import json
import logging
import sqlite3
from contextlib import closing

from . import carried, decision_records, live_copies, review_claims, store

REASON = "second_check_pending"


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
    query = (f"select pid from snapshots where copied=1 and pid in ({marks})"
             + (" and (copiedLabel is null or copiedLabel=?)" if labelled else ""))
    return {row[0] for row in db.execute(query, (*pids, *([inspection.LABEL["OK"]] if labelled else [])))}


def preview(project, percent):
    """What raising the percentage to ``percent`` would reach now: ``waiting`` (people's passes that would start
    waiting for a second person), ``passFolder`` (watch copies of those in a pass folder, which leave it),
    ``copies`` (repeats of those in other inspections, which wait for a person too) and ``lineAnswers`` (line
    answers that repeated those, which are withdrawn)."""
    state = store.metadata(project)[0]
    raised = dict(state, secondCheckPercent=percent)
    found = dict(waiting=0, passFolder=0, copies=0, lineAnswers=0)
    if percent <= state.get("secondCheckPercent", 0):
        return found
    newly = []
    for root in _runs(project, state):
        try:
            with _read(root) as db:
                spec = _spec(db)
                if not spec or spec.get("mode") == "sorting":
                    continue
                now = review_claims.unconfirmed_passes(db, state, root.name)
                drawn = review_claims.unconfirmed_passes(db, raised, root.name) - now
                if drawn:
                    found["waiting"] += len(drawn)
                    if (spec.get("watch") or {}).get("copyTo"):
                        found["passFolder"] += len(_copied_passes(db, sorted(drawn)))
                    newly += [(root.name, pid) for pid in drawn]
        except sqlite3.Error:
            logging.getLogger(__name__).exception("An inspection could not be read for the raise preview")
    directory = store.v2_dir(project)
    if newly and (directory / decision_records.FILE).is_file():
        with decision_records.connection(directory) as db:
            for run, pid in newly:
                found["copies"] += db.execute("select count(*) from mes.photo_copies where source_run=? and source_pid=?",
                                              (run, pid)).fetchone()[0]
                found["lineAnswers"] += db.execute(
                    "select count(*) from mes.line_copies where state in (?,?) and source_run=? and source_pid=?",
                    (carried.CARRIED, carried.DECIDED, run, pid)).fetchone()[0]
    return found


def follow(project, actor=None):
    """Right after the percentage was raised: what repeated a pass the higher percentage draws stops standing,
    and a watch's copy of such a pass leaves the pass folder. Returns ``(copies, lineAnswers, passFolder)``,
    what was queued here (the repeats' own copies leave with the repeats, ``carried.return_to_review``)."""
    from . import inspection

    state = store.metadata(project)[0]
    if not review_claims.checking(state):
        return 0, 0, 0
    deleted = inspection.deleted_run_ids(state)
    directory = store.v2_dir(project)
    copies = answers = moved = 0
    if (directory / decision_records.FILE).is_file():
        with store.project_lock(project), decision_records.connection(directory) as db:
            db.execute("begin immediate")
            for copy in db.execute("select * from mes.photo_copies").fetchall():
                record = db.execute("select json_extract(body,'$.verdict') from mes.decisions where id=?",
                                    (f"{copy[0]}-{copy[1]}",)).fetchone()
                reason = carried.supported(db, copy, deleted, state=state)
                if reason:
                    carried._queue(db, project, copy, reason, actor or "server", 0, deleted)
                    copies += bool(record and record[0] != "재검")
            for answer in db.execute("select id,source_run,source_pid,pixels,decision from mes.line_copies "
                                     "where state in (?,?)", (carried.CARRIED, carried.DECIDED)).fetchall():
                reason = carried.supported(db, (None, None, *answer[1:], 0, 0), deleted, line=answer[0], state=state)
                if reason:
                    answers += bool(carried.withdraw_line(db, project, answer[0], reason))
            if copies:
                carried._queued(project)   # before the commit: no reader skips the queued repeats from here
    for root in _runs(project, state):
        try:
            with _read(root) as db:
                spec = _spec(db)
                if spec.get("mode") == "sorting" or not (spec.get("watch") or {}).get("copyTo"):
                    continue
                waiting = review_claims.unconfirmed_passes(db, state, root.name)
                candidates = sorted(_copied_passes(db, sorted(waiting)))
            if not candidates:
                continue
            with store.project_lock(project), inspection.connection(root) as db:
                decision_records.begin_run_write(db, root)
                live_copies.schema(db)
                for pid in candidates:
                    moved += bool(live_copies.take_back(project, db, root, pid, REASON, actor or "server",
                                                        state=state))
        except sqlite3.Error:
            # The intent is not on record for this inspection (it stayed locked): logged, and the copy leaves the
            # pass folder with the next decision on the photo (``live_copies.take_back`` asks whether it waits).
            logging.getLogger(__name__).exception("A pass copy could not be queued after the percentage was raised")
    if copies:
        carried.flush(project, wait=False)
    if moved:
        live_copies.settle(project)
    return copies, answers, moved
