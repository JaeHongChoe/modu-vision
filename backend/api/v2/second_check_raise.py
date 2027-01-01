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

import os
import json
import sqlite3
from contextlib import closing

from . import carried, decision_records, live_copies, notice_follow, review_claims, store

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
                    or os.path.islink(root / "run.sqlite") or not store.run_file(root))]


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


def _inspected_passes(db):
    """The records of inspected photos a person passed, from the index of the inspected ones and a page at a time: while a
    reading of the ledger goes on, nothing can be stored there. The index still names a record that was damaged in the file
    since, which is no pass whatever the setting."""
    after = ""
    while page := db.execute(f"""select id,case when json_valid(body) then
                                               case when json_extract(body,'$.humanVerdict')='OK' then body end end
                                 from mes.decisions where {carried.INSPECTED} and id>? order by id limit 500""", (after,)).fetchall():
        after = page[-1][0]
        yield from (row for row in page if row[1])


def single_passes(project, state, other):
    """The people's passes whose waiting for a second person differs between the two states of the project's settings, and
    those of them that wait with ``other``: two sets of record identifiers. Read from the ledger, which keeps the records
    of deleted inspections too: their files and what was told of them follow the setting like all others."""
    changed, waiting, modes, directory = set(), set(), {}, store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        return changed, waiting
    with decision_records.connection(directory) as db:
        for identifier, body in _inspected_passes(db):
            row = json.loads(body)
            decision_records.restore_sorting(row, directory, modes)
            if row.get("sorting"):
                continue
            now, then = (decision_records.current_check(row, one) in review_claims.UNCONFIRMED for one in (state, other))
            if now != then:
                changed.add(identifier)
                if then:
                    waiting.add(identifier)
    return changed, waiting


def preview(project, percent):
    """What switching the check (``percent`` 100: on, 0: off) would reach now. On: ``ended`` passes become a re-check,
    those of people that start waiting for a second person (``waiting``) and those of the model that lose their ground
    (``fallen``). Off: ``standing`` records are a pass again. ``passFolder``: their files (a watch's copy, each per-verdict
    copy's file) that leave the pass folder, or go into it when the check is switched off; None while a folder cannot be
    asked. ``deleted``: how many of the ``ended`` lie in a deleted inspection, where nobody can confirm them. ``notices``: how many of them the receiver is told of. ``copies`` and ``lineAnswers`` are always 0: no pass is carried."""
    from . import inspection

    state = store.metadata(project)[0]
    raised = store.copied(state, secondCheckPercent=percent)
    found = dict(waiting=0, fallen=0, ended=0, standing=0, deleted=0, passFolder=0, copies=0, lineAnswers=0, notices=0)
    if review_claims.percent(raised) == review_claims.percent(state):
        return found
    changed, drawn = single_passes(project, state, raised)
    moved = notice_follow.expected(project, raised, changed)
    found.update(waiting=len(drawn), fallen=len(moved["ended"] - changed), ended=len(moved["ended"]),
                 standing=len(moved["standing"]), notices=moved["notices"])
    gone = inspection.deleted_run_ids(state)
    found["deleted"] = sum(identifier.rpartition("-")[0] in gone for identifier in moved["ended"])
    found["passFolder"] = live_copies.to_move(
        project, moved["ended"] | drawn if review_claims.checking(raised) else moved["standing"],
        into_pass_folder=not review_claims.checking(raised))
    return found


def follow(project, actor=None):
    """After the setting changed: the copies of every pass that one person gave go to the folder of what it is now.
    Returns for how many photos something was queued. The stored intent (``FOLLOW``) is cleared only when every
    inspection was reached."""
    # The change itself was compared with what its author approved and is stored: this is what follows from it, and would
    # find the settings changed.
    token = store.check_before_update.set(None)
    try:
        return _follow(project, actor)
    finally:
        store.check_before_update.reset(token)


def _follow(project, actor):
    from . import inspection, unstarted

    state = store.metadata(project)[0]
    intent = state.get(FOLLOW)
    every = state.extended(secondCheckPercent=review_claims.ON)   # whose verdict the setting decides
    reason = REASON if review_claims.checking(state) else OFF
    actor = actor or (intent or {}).get("actor") or "server"
    moved = unread = 0
    if (store.v2_dir(project) / decision_records.FILE).is_file():
        if review_claims.checking(state) and live_copies.compare(project, actor=actor):
            # Every pass of one person ended at once. Their files leave the pass folder first, by what the list and the
            # ledger say; then each inspection is asked, which takes its time.
            live_copies.settle(project)
            moved = 1
        for root in _runs(project, state):
            what = f"The copies of the inspection {root.name} could not be queued after the second check was changed"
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
                unstarted.works(store.v2_dir(project), what)
            except (sqlite3.Error, OSError, *decision_records.ODD) as exc:
                # The intent stays on record for this inspection: the retry and the next start carry it out.
                unread += 1
                unstarted.say(store.v2_dir(project), what, exc)
        moved += live_copies.compare(project)   # the copies of deleted inspections follow their records too
        _corrections(project, state)
    if not unread:
        _done(project, intent)
    if moved:
        live_copies.settle(project)
    return moved


def _corrections(project, state):
    """The setting changes the shown verdict without rewriting its body.
    Include deleted inspections and photos without a copy. Read the same
    index as the preview and release the writer after each page.
    """
    from . import record_recovery

    with decision_records.connection(store.v2_dir(project)) as db:
        if not db.execute("select 1 from mes.notice_told limit 1").fetchone():
            return
        after = ""
        while True:
            db.execute("begin immediate")
            rows = db.execute(f"""select id,cast(body as blob) from mes.decisions
                where {carried.INSPECTED} and id>? order by id limit ?""", (after, notice_follow.STEP)).fetchall()
            changed = {}
            for identifier, body in rows:
                row = record_recovery.readable(body) or {}
                if row.get("humanVerdict") == "OK" and not row.get("sorting"):
                    changed[identifier] = decision_records.correction_pass(row, state)
            notice_follow.decided(db, changed)
            decision_records.correction_warnings(db, changed=changed)
            db.commit()
            if len(rows) < notice_follow.STEP:
                break
            after = rows[-1][0]


def _done(project, intent):
    if not intent:
        return
    with store.transaction(project) as state:
        if state.get(FOLLOW) == intent:
            del state[FOLLOW]


def resume(project):
    """Carry out a stored intent that could not be finished (an inspection was unreadable, or the server stopped).

    It runs in the thread that moves the files of the project (``live_copies._carry_out``): no other project waits for it."""
    from . import unstarted

    with unstarted.logged(store.v2_dir(project), "The stored follow-up of the second check is left for the retry"):
        if waits(project):
            follow(project)


def waits(project):
    """Is an intent on record? A project without a catalogue has stored none; reading its state here would create the
    catalogue (and take the project lock) from a background retry, so it is not read. Nor is there one while the settings
    cannot be read."""
    from . import unstarted

    if not (store.v2_dir(project) / "catalog.sqlite").is_file():
        return False
    with unstarted.logged(store.v2_dir(project), "The stored follow-up of the second check could not be asked for"):
        return bool(store.metadata(project)[0].get(FOLLOW))
    return False
