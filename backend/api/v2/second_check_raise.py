"""What the setting of the two-person check does to passes already given, and how many it reaches.

With the check on, a person's pass is no pass until a different person agrees (``review_claims.checking``),
whenever it was given: from the moment it is turned on, such a pass is no longer shown, counted or handed
out as a pass; from the moment it is turned off, it stands. Nothing repeats a pass (no pass is carried), so what
follows at once (``follow``) is only:

- the copies of such a pass, a watch's and those of per-verdict copies, go to the folder of the verdict that is
  current now (``live_copies.take_back``): out of the pass folder when the check is turned on, into it when it is
  turned off. A file that something downstream already took from the pass folder is reported in the operation status
  and notified, like every withdrawn pass.

The intent is stored with the change that causes it (``FOLLOW``, written in the settings save): an inspection that
cannot be read at that moment keeps the intent on record, and it is carried out again by the retry of the
withdrawn-pass queue (``live_copies.retry_waiting``, ``live_copies.settle`` with ``retry``) and at the next start,
until every inspection was reached. It does not say which way: the setting that is read when it is carried out does.

An answer already sent to the line is not taken back and no correction is sent for it. ``preview`` counts what
turning it on would reach, for the dialog that applies it.
"""
from __future__ import annotations

import json
import logging
import sqlite3
from contextlib import closing

from . import decision_records, live_copies, notice_follow, review_claims, store

REASON, OFF = "second_check_pending", "second_check_off"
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


def single_passes(project, state, other):
    """The people's passes whose waiting for a second person differs between the two states of the project's settings, and
    those of them that wait with ``other``: two sets of record identifiers."""
    changed, waiting = set(), set()
    for root in _runs(project, state):
        try:
            with _read(root) as db:
                spec = _spec(db)
                if not spec or spec.get("mode") == "sorting":
                    continue
                now = review_claims.unconfirmed_passes(db, state, root.name)
                then = review_claims.unconfirmed_passes(db, other, root.name)
                changed |= {f"{root.name}-{pid}" for pid in now ^ then}
                waiting |= {f"{root.name}-{pid}" for pid in then - now}
        except sqlite3.Error:
            logging.getLogger(__name__).exception("An inspection could not be read for a change of the two-person check")
    return changed, waiting


def preview(project, percent):
    """What switching the check (``percent`` 100: on, 0: off) would reach now. On: ``ended`` passes become a re-check,
    those of people that start waiting for a second person (``waiting``) and those of the model that lose their ground
    (``fallen``). Off: ``standing`` records are a pass again. ``passFolder``: their files (a watch's copy, each per-verdict
    copy's file) that leave the pass folder, or go into it when the check is switched off. ``notices``: how many of them
    the receiver is told of. ``copies`` and ``lineAnswers`` are always 0: no pass is carried."""
    state = store.metadata(project)[0]
    raised = dict(state, secondCheckPercent=percent)
    found = dict(waiting=0, fallen=0, ended=0, standing=0, passFolder=0, copies=0, lineAnswers=0, notices=0)
    if review_claims.percent(raised) == review_claims.percent(state):
        return found
    ledger = store.v2_dir(project) / decision_records.FILE
    changed, drawn = single_passes(project, state, raised)
    moved = notice_follow.expected(project, raised, changed)
    found.update(waiting=len(drawn), fallen=len(moved["ended"] - changed), ended=len(moved["ended"]),
                 standing=len(moved["standing"]), notices=moved["notices"])
    photos = {}
    for identifier in moved["ended"] | drawn if review_claims.checking(raised) else moved["standing"]:
        run, _, pid = identifier.rpartition("-")
        photos.setdefault(run, set()).add(int(pid) if pid.isdigit() else 0)
    counted = live_copies.in_pass_folder if review_claims.checking(raised) else live_copies.outside_pass_folder
    for root in _runs(project, state):
        if root.name not in photos:
            continue
        try:
            with _read(root) as db:
                db.execute("attach database ? as mes", (ledger.resolve().as_uri() + "?mode=ro",))
                found["passFolder"] += counted(db, root, sorted(photos[root.name] & live_copies.copied_photos(db, root.name)))
        except sqlite3.Error:
            logging.getLogger(__name__).exception("The copies of an inspection could not be read for the raise preview")
    return found


def follow(project, actor=None):
    """After the setting changed: the copies of every pass that one person gave go to the folder of what it is now.
    Returns for how many photos something was queued. The stored intent (``FOLLOW``) is cleared only when every
    inspection was reached."""
    from . import inspection

    state = store.metadata(project)[0]
    intent = state.get(FOLLOW)
    every = dict(state, secondCheckPercent=review_claims.ON)   # whose verdict the setting decides
    reason = REASON if review_claims.checking(state) else OFF
    actor = actor or (intent or {}).get("actor") or "server"
    moved = unread = 0
    if (store.v2_dir(project) / decision_records.FILE).is_file():
        for root in _runs(project, state):
            try:
                with _read(root) as db:
                    spec = _spec(db)
                    if not spec:
                        raise sqlite3.DatabaseError("the inspection's recipe could not be read")
                    if spec.get("mode") == "sorting":
                        continue
                    single = review_claims.unconfirmed_passes(db, every, root.name)
                if not single:
                    continue
                with inspection.connection(root) as db:
                    decision_records.attach(db, store.v2_dir(project))
                    candidates = sorted(single & live_copies.copied_photos(db, root.name))
                if not candidates:
                    continue
                with store.project_lock(project), inspection.connection(root) as db:
                    decision_records.begin_run_write(db, root)
                    for pid in candidates:
                        moved += bool(live_copies.take_back(project, db, root, pid, reason, actor, state=state))
            except sqlite3.Error:
                # The intent stays on record for this inspection: the retry and the next start carry it out.
                unread += 1
                logging.getLogger(__name__).exception("Copies could not be queued after the second check was changed")
        moved += live_copies.compare(project)   # the copies of deleted inspections follow their records too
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
        logging.getLogger(__name__).exception("The stored follow-up of the second check is left for the retry")
