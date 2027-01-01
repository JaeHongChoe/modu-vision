"""The last notice a receiver holds says the current verdict (rulings of 2026-12-23).

A notice is queued with every change of a decision record (``decision_records.save``). A record can also stop being a
pass, or begin to be one, without being written: the two-person check is switched on or off, the same picture is
rejected elsewhere, the model is replaced or stopped, any other stop of ``pass_stops.CONDITIONS``. This module knows
what the receiver was last told of each record it was told a pass of (``mes.notice_told``), compares it with the
verdict of now, and queues ONE notice when the two differ in whether the part passes. The notice is an ordinary one:
a new revision, written from what stands when it leaves, asked again at the start of its transport.

**Stored first.** What has to be compared is stored with the change itself: a person's word notes its picture in the
same transaction (triggers, ``mes.notice_look``), and a setting is its own note, since the ledger keeps the settings up to
which everything was compared (``mes.notice_place``). The notices are then queued in short steps, each of which stores
the notices together with how far it came, and are sent outside of all that. A stop of the server anywhere in between
loses nothing and repeats nothing. What only time or a file changes is found by a slow round over all records.

**Many at once.** A change of a setting can concern thousands of records. It holds its own lock no longer for that:
``STEP`` records are compared under the project's lock at a time. The receiver gets one notice for each record. People
get one message for the whole change, with the number and the list (``_tell_people``).

**The settings are lost** (``pass_stops.settings_lost``). No pass can be confirmed then, and what was told of one is
corrected like after a change of a setting that holds every pass; they are told again when the settings are read again and
the pass stands. While they cannot be read for a moment nothing is compared.

**While the check of photo orientations runs** (``_beside``) only what ended a pass for another reason is told. A pass of
which that check is the only open question is compared when it has ended, and so is whatever began to stand meanwhile.

**An upgrade** is counted, not told record by record: see ``CHANGES`` and ``first_start``."""
from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from . import store, stored_values
from .decision_reasons import reason_details
from .errors import ApiV2Error

PASS = stored_values.PASS
KNOWN = (*PASS, "재검", "불합격", "REVIEW", "NG", "")   # what a notice can have said of a part
STEP = 200           # records compared before one delivery while something changed
ROLL = 50            # ... and otherwise, once in ``ROLL_SECONDS``
ROLL_SECONDS = 2
LOCK_SECONDS = .5
PAGE = 500           # records of one reading for a question
# What the conditions that read the field evidence ask of a pass (``pass_stops.evidence_lets``): the same here, the same answer.
EVIDENCE_OF = """'$.source','$.modelId','$.lineKey','$.intake.input','$.intake.modelId','$.policy','$.fieldAssignment.config'"""
KEPT = 20            # changes whose lists are kept
# What a new version itself changes in the records it finds. A version that ships a condition (a lock that is shut, or
# opens) adds the name of that change here, and nothing else: ``first_start`` then compares every record once at the
# first start of that version and tells each receiver and the managers one number with one list.
CHANGES = ("carried-passes-end-2026-12", "model-files-2026-12", "models-own-pass-closed-2026-12")
UPGRADE, SETTING = "upgrade", "setting"
ALERT = "passes_changed"
# What people do in the project all the time and no pass depends on: a change of it alone compares nothing again. A
# second person's answer queues its own notice (``decision_records.announce``).
WORK = ("stateRevision", "reviewClaims", "reviewResults", "labelClaimsReconciled", "labelAgreements", "labelRejections",
        "expertFlags", "accessHistory", "photos")
WAITS = object()   # the drift watch has no answer for a moment: what the receiver holds stays, and is asked again
UNREAD = "unread"   # in the place of the settings' mark: they are lost (``pass_stops.settings_lost``)
_seen = {}   # ledger -> the settings read last, and when the slow round went on


def schema(db):
    # The last notice in the queue before a change was compared. ``sure``: it is known to be from before the change itself, too.
    db.execute("""create table if not exists mes.notice_start(
        change text primary key, after integer not null, sure integer not null) without rowid""")
    if (db.execute("select 1 from mes.sqlite_master where name='notice_changes'").fetchone()
            and not db.execute("select 1 from pragma_table_info('notice_changes','mes') where name='opening'").fetchone()):
        db.execute("alter table mes.notice_changes add column opening text")
    if db.execute("select 1 from mes.sqlite_master where name='notice_told'").fetchone():
        if not db.execute("select 1 from pragma_table_info('notice_changes','mes') where name='notices'").fetchone():
            db.execute("alter table mes.notice_changes add column notices integer")
        _line_records(db)
        return
    db.execute("savepoint notice_tables")   # the tables and what an earlier version had sent, or nothing
    try:
        _create(db)
    except BaseException:
        db.execute("rollback to notice_tables")
        raise
    finally:
        db.execute("release notice_tables")


def _line_records(db):
    """What a person says on a line record can end a kept reject of the same picture (``carried.deleted_reject``) without a
    change of ``line_words``. ``decision_records.save`` replaces the row, other writers update it."""
    for event in ("insert", "update of body"):
        db.execute(f"""create trigger if not exists mes.notice_line_record_{event.split()[0]} after {event} on decisions
            when exists(select 1 from line_words where id=new.id) begin
            insert or ignore into notice_look select pixels from notice_told
                where pixels=(select pixels from line_words where id=new.id) limit 1; end""")


def _create(db):
    db.execute("create table if not exists mes.notice_look(pixels text primary key)")
    # Up to which settings every record was compared, how far the comparison came, and the change it belongs to.
    db.execute("""create table if not exists mes.notice_place(
        id integer primary key check(id=1), mark text, after text not null, change text)""")
    db.execute("""create table if not exists mes.notice_changes(
        change text primary key, kind text not null, at text not null, done integer not null,
        ended integer not null default 0, standing integer not null default 0, lines integer not null default 0,
        notices integer, opening text)""")
    db.execute("""create table if not exists mes.notice_change_items(
        change text not null, id text not null, before text not null, verdict text, primary key(change, id))""")
    db.execute("create index if not exists mes.notice_change_item on notice_change_items(id)")
    # ``sure``: the receiver confirmed it. ``queued``: the record's newest notice in the queue. ``counted``: the change
    # with whose one notice the receiver was told.
    db.execute("""create table if not exists mes.notice_told(
        id text primary key, verdict text not null, sure integer not null, pixels text, queued integer, counted text)""")
    db.execute("create index if not exists mes.notice_told_pixels on notice_told(pixels) where pixels is not null")
    # An earlier version did not note what it sent. Every record that says pass was announced as one. This runs before
    # the first start compares anything, so it also is what that version showed as a pass.
    db.execute("""insert or ignore into mes.notice_told(id,verdict,sure,pixels)
        select id,'합격',1,coalesce(json_extract(body,'$.pixels'),
            (select pixels from mes.photo_decisions p where p.run=json_extract(body,'$.runId')
             and p.pid=json_extract(body,'$.rowId')))
        from (select id,case when json_valid(body) then body end as body from mes.decisions)
        where json_extract(body,'$.verdict')='합격' and exists(select 1 from mes.hook)""")
    # The other names are for a ledger that an earlier version with these tables left: opened here too, they would count
    # what is judged from now on as changed by the upgrade.
    _open(db, CHANGES[0])
    # Earlier withdrawals do not belong to the total of this upgrade.
    from . import legacy_notices
    legacy_notices.seed(db)
    for table, row, pixels in (
            ("photo_decisions", "new", "new.pixels"), ("photo_decisions", "old", "old.pixels"),
            ("line_words", "new", "new.pixels"), ("line_words", "old", "old.pixels"),
            *(("photo_disputes", row, f"(select pixels from photo_decisions where run={row}.run and pid={row}.pid)")
              for row in ("new", "old"))):
        for event in ("insert", "update") if row == "new" else ("delete", "update"):
            db.execute(f"""create trigger if not exists mes.notice_{table}_{event}_{row} after {event} on {table} begin
                insert or ignore into notice_look select pixels from notice_told where pixels={pixels} limit 1; end""")
    _line_records(db)


def decided(db, identifiers):
    """A person acted after the upgrade opened its list. Only the individual
    notice can now speak for this record. Remove it from the pending comparison
    in the same transaction as that notice, before first_start can count it
    and mark it known. Keep completed items and settings comparisons intact.
    """
    db.executemany("""delete from mes.notice_change_items where id=? and verdict is null
                      and change in (select change from mes.notice_changes where kind=? and done=0)""",
                   ((identifier, UPGRADE) for identifier in identifiers))


def decided_elsewhere(db, identifiers):
    """A person's decision also speaks for other notices of this picture.
    Look up only their indexed pixels, and only during a first comparison.
    The ordinary picture scan checks which receivers need a new notice.
    """
    if not db.execute("select 1 from mes.notice_changes where kind=? and done=0", (UPGRADE,)).fetchone():
        return
    for key in identifiers:
        run, _, pid = key.rpartition("-")
        rows = db.execute("""select id from mes.notice_told where pixels in (
            select pixels from mes.photo_decisions where run=? and pid=?
            union select pixels from mes.line_words where id=?
            union select json_extract(case when json_valid(body) then body end,'$.pixels')
                  from mes.decisions where id=?)""", (run, pid, key, key))
        decided(db, (row[0] for row in rows))


def queued(db, identifier, oid):
    """A notice of this record was queued. A record that was counted with an upgrade is told again only when its verdict
    differs from what was said with that number (``known``)."""
    db.execute("update mes.notice_told set queued=? where id=?", (oid, identifier))
    db.execute("""update mes.outbox set follow=1 where id=? and exists(
                  select 1 from mes.notice_told where id=? and counted is not null)""", (oid, identifier))


def known(db, identifier, verdict):
    """Did the receiver confirm that it holds this verdict of the record?"""
    return db.execute("select 1 from mes.notice_told where id=? and sure=1 and verdict=?",
                      (identifier, verdict)).fetchone() is not None


def sending(db, oid, notice, record):
    """At the start of a transport, inside the check that lets it start: from now on the receiver can hold it.
    Kept for a record that says pass, or of which a pass was told."""
    identifier, verdict = notice["decisionId"], notice.get("verdict") or ""
    if db.execute("update mes.notice_told set verdict=?,sure=0,queued=?,counted=null where id=?", (verdict, oid, identifier)).rowcount:
        return
    if verdict in PASS or record.get("verdict") in PASS:
        pixels = record.get("pixels")
        if not pixels and record.get("source") != "api":
            run, _, pid = identifier.rpartition("-")
            row = db.execute("select pixels from mes.photo_decisions where run=? and pid=?", (run, pid)).fetchone()
            pixels = row[0] if row else None
        db.execute("insert into mes.notice_told(id,verdict,sure,pixels,queued) values(?,?,0,?,?)",
                   (identifier, verdict, pixels, oid))


def delivered(db, notice):
    db.execute("update mes.notice_told set sure=1 where id=? and verdict=?",
               (notice["decisionId"], notice.get("verdict") or ""))


def expected(project, state, identifiers):
    """What would change if the project's settings were ``state``: the warning before the two-person check is switched on or
    off. ``ended`` and ``standing``: the records that stop being a pass and those that are one again; ``notices``: how many
    of them ``follow`` would tell the receiver of. ``identifiers``: the records whose own waiting for a second person would
    change. With them change the model's passes that rested on what those people said: of the same picture, and, when the
    field evidence becomes another one, every pass of the model (one person's catches are none while they wait, and too few
    of them close the automatic pass)."""
    from . import decision_records, field_evidence, field_reviews, pass_stops, record_recovery, restored_passes

    directory = store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        return dict(ended=set(), standing=set(), notices=0)
    with decision_records.connection(directory) as db:
        listens = db.execute("select 1 from mes.hook").fetchone() is not None
        evidence = field_reviews.supposed(directory, state)
        models = sorted({json.loads(key)[0] for key in evidence})
        stops = {name: (pass_stops.Stops(project, settings, db), settings, {}) for name, settings in (
            ("now", store.metadata(project)[0]), ("then", state))}

        def passes(name, rows):
            asked, settings, modes = stops[name]
            with asked.originals():
                return [one(record_recovery.readable(body), settings, asked, modes) for *_, body in rows]

        def one(item, *given):
            try:
                return item is not None and _passes(directory, item, *given)
            except decision_records.ODD:
                return False   # no pass with either setting, as ``_differing`` says it

        def opens(name, item):
            asked, *_ = stops[name]
            try:
                return pass_stops.evidence_lets(asked, item)
            except decision_records.ODD:
                return None

        def differs(body):
            """Does the other evidence change what it says of this pass of a model?"""
            item, answers = record_recovery.readable(body), []
            for name, said in (("now", None), ("then", evidence)):
                token = said is not None and field_evidence.supposed.set(said)
                try:
                    answers.append(opens(name, item))
                finally:
                    if token:
                        field_evidence.supposed.reset(token)
            return None in answers or answers[0] != answers[1]

        found = dict(ended=set(), standing=set(), notices=0)
        for rows in _concerned(db, identifiers, models, differs):
            before, token = passes("now", rows), field_evidence.supposed.set(evidence)
            try:
                after = passes("then", rows)
            finally:
                field_evidence.supposed.reset(token)
            for (identifier, told, body), was, then in zip(rows, before, after):
                if was in (None, WAITS) or then in (None, WAITS) or then == was:
                    continue
                found["standing" if then else "ended"].add(identifier)
                found["notices"] += listens and told is not None and then != (told in PASS) and not (
                    then and restored_passes.waits(db, identifier, body))   # no pass of them is told
    return found


def _concerned(db, identifiers, models, differs):
    """``[(identifier, what was told of it, the record)]``, a page at a time: these records, those of the same pictures, and the
    passes of these models that no person decided, which only other evidence concerns: that goes through the whole ledger. What
    the evidence says is one answer for all that came the same way and were judged by the same rule: ``differs`` is asked of
    one record of each such group. Each reading is a short one: while it goes on, nothing can be stored in the ledger."""
    def pages(values):
        values = sorted(values)
        return (values[start:start + PAGE] for start in range(0, len(values), PAGE))

    pictures, asked = set(), set(identifiers)
    for page in pages(identifiers):
        photos = [(run, int(pid)) for run, _, pid in (identifier.rpartition("-") for identifier in page)
                  if pid.isascii() and pid.isdecimal() and len(pid) < 18]
        pictures.update(pixels for pixels, in db.execute("""
            select t.pixels from json_each(:ids) j cross join mes.notice_told t on t.id=j.value
            union select p.pixels from json_each(:photos) j cross join mes.photo_decisions p
                on p.run=json_extract(j.value,'$[0]') and p.pid=json_extract(j.value,'$[1]')
            union select p.pixels from json_each(:photos) j cross join mes.copy_files p
                on p.run=json_extract(j.value,'$[0]') and p.pid=json_extract(j.value,'$[1]')""",
                                                         dict(ids=json.dumps(page), photos=json.dumps(photos))) if pixels is not None)
    for page in pages(pictures):
        asked.update(identifier for identifier, in db.execute("""
            select id from mes.notice_told where pixels in (select value from json_each(:pictures))
            union select run||'-'||pid from mes.photo_decisions where pixels in (select value from json_each(:pictures))
            union select run||'-'||pid from mes.copy_files where pixels in (select value from json_each(:pictures))""",
                                                              dict(pictures=json.dumps(page))))
    place, groups = 0, {}
    while models:
        end, = db.execute("select max(rowid) from (select rowid from mes.decisions where rowid>? order by rowid limit ?)",
                          (place, PAGE)).fetchone()
        if end is None:
            break
        for identifier, group, whole in db.execute(f"""
                select id,json_extract(body,{EVIDENCE_OF}),
                    json_extract(body,'$.source') is not 'api' and json_extract(body,'$.passBasis') is null from (
                    select id,case when json_valid(body) then body end as body from mes.decisions where rowid>? and rowid<=?)
                where json_extract(body,'$.humanVerdict') is null and json_extract(body,'$.verdict') in ('합격','OK')
                  and json_extract(body,'$.modelId') in (select value from json_each(?))""",
                                            (place, end, json.dumps(models))).fetchall():
            if whole:   # an old record: what it was judged by stands in its inspection
                asked.add(identifier)
                continue
            if group not in groups:
                body, = db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()
                groups[group] = differs(body)
            if groups[group]:
                asked.add(identifier)
        place = end
    for page in pages(asked):
        yield db.execute("""select d.id,t.verdict,d.body from json_each(?) j join mes.decisions d on d.id=j.value
                            left join mes.notice_told t on t.id=d.id where json_valid(d.body)""", (json.dumps(page),)).fetchall()


def follow(directory):
    """Compare the next records and queue what the receiver has to be told. One call is short; ``deliver`` makes it
    again and again."""
    from . import carried, decision_records, pass_stops, unstarted

    project = dict(project_dir=str(directory.parent))
    lost = _lost(directory)
    if not lost and pass_stops.starting(project):
        return   # a pass that is one again is told when the start of the project is made
    from . import evaluation_orientation
    if carried.checking(project):
        return
    # Where the passes are lost nothing has to be compared to say so: the project may never have come to its comparison.
    if not lost and (not (directory / "catalog.sqlite").is_file() or not carried.ready(project)):
        return
    # What this process remembers is of one ledger file (``_seen``). Another one in its place was compared with nothing yet.
    ledger = decision_records.known_file(directory)
    if not decision_records.same_file(_seen.setdefault(str(directory), {}).get("ledger"), ledger):
        _seen[str(directory)] = {}
    _seen[str(directory)]["ledger"] = ledger
    if evaluation_orientation.checking(project):
        return _beside(directory, lost)
    for change in CHANGES:
        if not first_start(directory, change):
            return   # what the new version changed is told with its number; nothing else is compared before
    with decision_records.connection(directory) as db:
        place = _place(directory, db)
        if place["change"] and not lost and not _evidence_follows(directory, db):
            return   # the evidence is counted with the settings of before: the passes that rest on it would be found late
        if not db.execute("select 1 from mes.hook").fetchone():
            if place["changed"]:
                _keep(db, dict(place, change=None, after=""))   # nobody to tell
            _held_without_address(directory, db, place["changed"])
            return
        looked = [pixels for pixels, in db.execute("select pixels from mes.notice_look limit 50")]
        # Beside the pictures somebody spoke of: the photos whose inspection was being written when they were asked.
        met = unstarted.busy_photos(project)
        rows = db.execute("""select t.id,t.verdict,t.sure,t.queued,d.body from mes.notice_told t left join mes.decisions d using(id)
                             where t.pixels in (select value from json_each(?)) or t.id in (select value from json_each(?))""",
                          (json.dumps(looked), json.dumps(met))).fetchall() if looked or met else []
        seen = _seen.setdefault(str(directory), {})
        # A change is compared as fast as it goes, and how far it came is stored. The slow round starts anywhere.
        size = STEP if place["change"] else ROLL if time.monotonic() - seen.get("at", -ROLL_SECONDS) >= ROLL_SECONDS else 0
        page = db.execute("""select t.id,t.verdict,t.sure,t.queued,d.body from mes.notice_told t
                             left join mes.decisions d using(id) where t.id>? order by t.id limit ?""",
                          (place["after"] if place["change"] else seen.get("roll", ""), size)).fetchall() if size else []
        if size and not place["change"]:
            seen.update(at=time.monotonic(), roll=page[-1][0] if len(page) == size else "")
        differs, waits = _differing(directory, db, rows + page)
    if differs is None or not (differs or looked or place["change"]):
        return   # None: nothing can be said about any pass now; their notices are held too
    answered = {identifier for identifier in differs if _line_agrees(directory, identifier, differs[identifier])}
    if place["change"]:
        # A record that waits for the drift watch is compared again: the comparison does not go on behind it.
        sure = next((n for n, row in enumerate(page) if row[0] in waits), len(page))
        done = sure == len(page) < size
        # The whole number of the change is counted before the lock is taken: it reads every record it can concern.
        place = dict(place, after="" if done else page[sure - 1][0] if sure else place["after"], done=done,
                     every=_changed(directory, place["change"]) if done else None)
    _queue(directory, looked, answered, {row[0] for row in page}, place)


def next_round(directory, db):
    """In how many seconds ``follow`` has something to do for this project although nothing is written in it: 0 at once, None
    never. What only time changes is a pass that a receiver was told of (the slow round over ``notice_told``), or one that
    waits for a person since a restore."""
    from . import carried, evaluation_orientation, pass_stops, restored_passes

    project = dict(project_dir=str(directory.parent))
    if (_lost(directory) or pass_stops.starting(project) or not carried.ready(project) or evaluation_orientation.checking(project)
            or not (directory / "catalog.sqlite").is_file()):
        return 0
    seen = _seen.get(str(directory), {})
    row = db.execute("select mark,change from mes.notice_place where id=1").fetchone()
    if (not seen.get("changes", set()).issuperset(CHANGES) or not row or row[1] or row[0] != settings_mark(directory, db)
            or db.execute("select 1 from mes.notice_look limit 1").fetchone()):
        return 0
    if not db.execute("select 1 from mes.hook").fetchone():
        if not restored_passes.floor(db) or not db.execute("select 1 from mes.restored_records limit 1").fetchone():
            return None
        return 0 if seen.get("heldFast", True) else ROLL_SECONDS
    return ROLL_SECONDS if db.execute("select 1 from mes.notice_told limit 1").fetchone() else None


def _beside(directory, lost):
    """``follow`` while the check of photo orientations runs. The passes that ended for another reason are told now. How far a
    change was compared is not moved on, so that every record is compared once more after the check, and what a new version
    changed is counted then, as before."""
    from . import decision_records, unstarted

    with decision_records.connection(directory) as db:
        opened = {change for change, in db.execute("select change from mes.notice_changes where done=1")}
        if not opened.issuperset(CHANGES) or not db.execute("select 1 from mes.hook").fetchone():
            return
        place = _place(directory, db)
        if place["change"] and not lost and not _evidence_follows(directory, db):
            return
        looked = [pixels for pixels, in db.execute("select pixels from mes.notice_look limit 50")]
        met = unstarted.busy_photos(dict(project_dir=str(directory.parent)))   # as in ``follow``: in every round
        rows = db.execute("""select t.id,t.verdict,t.sure,t.queued,d.body from mes.notice_told t left join mes.decisions d using(id)
                             where t.pixels in (select value from json_each(?)) or t.id in (select value from json_each(?))""",
                          (json.dumps(looked), json.dumps(met))).fetchall() if looked or met else []
        seen = _seen.setdefault(str(directory), {})
        # After a change every record once as fast as it goes, then the slow round.
        if seen.get("beside", (None,))[0] != place["mark"]:
            seen["beside"] = place["mark"], "", False
        mark, after, whole = seen["beside"]
        size = STEP if not whole else ROLL if time.monotonic() - seen.get("at", -ROLL_SECONDS) >= ROLL_SECONDS else 0
        page = db.execute("""select t.id,t.verdict,t.sure,t.queued,d.body from mes.notice_told t
                             left join mes.decisions d using(id) where t.id>? order by t.id limit ?""",
                          (after, size)).fetchall() if size else []
        ended, _ = _ended(directory, db, rows + page)   # (what waits for the drift watch is compared after the check too)
    if ended is None or ended and not _queue(directory, [], set(ended), {row[0] for row in page}, place, only=_ended):
        return   # the same records again
    if size:
        seen["at"] = time.monotonic()
        seen["beside"] = mark, page[-1][0] if len(page) == size else "", whole or len(page) < size


def _ended(directory, db, rows):
    """``_differing`` while the check runs: only what is no pass now even if the check finds nothing."""
    from . import evaluation_orientation

    with evaluation_orientation.but_for_the_check():
        differs, waits = _differing(directory, db, rows)
    return differs and {identifier: passes for identifier, passes in differs.items() if not passes}, waits


def _held_without_address(directory, db, changed):
    """A project that was restored and has no address: which passes wait for a person since, for the overview
    (``restored_passes.listed``). What is judged now is noted when it is saved (``decision_records.queue_notice``). Here a
    page of the restored records that say pass is compared: one that was none and is one again is held, and one that ended
    leaves the list. ``notice_told`` says 재검 of a record that was none: that is what a receiver would have been told."""
    from . import record_recovery, restored_passes

    if not restored_passes.floor(db):
        return
    seen = _seen.setdefault(str(directory), {})
    if changed:   # from the first on, and at once
        seen.update(heldRoll="", heldFast=True)
    fast = seen.get("heldFast", True)
    if not fast and time.monotonic() - seen.get("heldAt", -ROLL_SECONDS) < ROLL_SECONDS:
        return
    size = STEP if fast else ROLL
    page = db.execute("""select r.id,r.held,t.verdict,d.body from
                         (select id,held from mes.restored_records where id>? order by id limit ?) r
                         left join mes.notice_told t using(id) left join mes.decisions d using(id)""",
                      (seen.get("heldRoll", ""), size)).fetchall()
    differs, _ = _differing(directory, db, [
        (identifier, before or PASS[0], 1, None, body) for identifier, held, before, body in page
        if held or (record_recovery.readable(body) or {}).get("verdict") in PASS])
    if differs is None:
        return   # nothing can be said about any pass now
    whole = len(page) < size
    seen.update(heldAt=time.monotonic(), heldRoll="" if whole else max(row[0] for row in page), heldFast=fast and not whole)
    for identifier, passes in differs.items():
        if passes:
            restored_passes.hold(db, identifier)
        else:
            restored_passes.let_go(db, identifier)
            # Not sure: the receiver of an address that is entered later can have been told the pass, and gets the re-check.
            db.execute("""insert into mes.notice_told(id,verdict,sure) values(?,'재검',0)
                          on conflict(id) do update set verdict='재검',sure=0""", (identifier,))


def _lost(directory):
    from . import pass_stops

    return pass_stops.settings_lost(dict(project_dir=str(directory.parent)))


def _evidence_follows(directory, db):
    """Is the field evidence counted with the settings of now? A change of them stores the two one after the other."""
    from . import decision_records, field_reviews

    try:
        project = decision_records._manifest(directory)
        state = store.metadata(project)[0]
        if field_reviews.is_current(db, state):
            return True
        lock = store.project_lock(project)
        if not lock.acquire(timeout=LOCK_SECONDS):
            return False
        try:
            field_reviews.ensure_current(db, project, state)
        finally:
            lock.release()
    except (decision_records.CannotTell, ApiV2Error, sqlite3.Error, OSError, ValueError):
        pass
    return False   # the next call looks again


def _place(directory, db):
    """Up to which settings the records were compared (``mark``) and how far (``after``). ``changed``: the settings are
    others now, and all records have to be compared, from the first on, under the name of a new change."""
    row = db.execute("select mark,after,change from mes.notice_place where id=1").fetchone()
    place = dict(mark=row[0], after=row[1], change=row[2], changed=False) if row else dict(
        mark=None, after="", change=None, changed=True)
    mark = settings_mark(directory, db)
    seen = _seen.setdefault(str(directory), {})
    if mark == place["mark"]:
        if not place["change"]:
            seen["quiet"] = _last_notice(db), 1
    else:
        at = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
        # Which two-person check the records were compared with before: with it the records that change can be counted
        # that nobody was told of (``_changed``). An earlier version kept none.
        before = "-" + place["mark"].partition("/")[0] if "/" in (place["mark"] or "") else ""
        # A change on top of one that is not done yet is told with it.
        place.update(mark=mark, after="", changed=True, change=(row[2] if row else None) or f"{SETTING}-{at}{before}")
        # A server that has just started did not see when the settings became others: what was queued until now can belong
        # to the change or not (``_told_of``).
        place["start"] = seen.setdefault("quiet", (_last_notice(db), 0))
    return place


def _last_notice(db):
    row = db.execute("select seq from mes.sqlite_sequence where name='outbox'").fetchone()
    return row[0] if row else 0


def _told_of(db, change):
    """R66. Of how many records of this change was a notice queued since it began, by whichever round: the comparison of the
    change, the one of a picture somebody spoke about, the slow one, or the record's own change? None: that cannot be said,
    because the notice of one of them can be from before or after."""
    start = db.execute("select after,sure from mes.notice_start where change=?", (change,)).fetchone()
    if start is None:   # an earlier version began the comparison
        return None
    told = 0
    for verdict, now, queued, waits in db.execute("""
            select t.verdict,i.verdict,t.queued,exists(select 1 from mes.outbox o where o.id=t.queued)
            from mes.notice_change_items i join mes.notice_told t using(id) where i.change=?""", (change,)):
        if not waits and (verdict in PASS) != (now in PASS):
            continue   # the receiver was not told of this
        if queued is not None and queued > start[0]:
            told += 1
        elif not start[1]:
            return None
    return told


def _changed(directory, change):
    """``{id: does it pass now}`` of every record that the change made begin or end being a pass, whether or not a receiver
    was ever told of it, or None when that cannot be said: only for the two-person check the verdicts of before can be
    derived. The dialog of that setting counts the same records (``second_check_raise.preview``)."""
    from . import decision_records, review_claims, second_check_raise

    percent = change.removeprefix(SETTING + "-").partition("-")[2]
    try:
        project = decision_records._manifest(directory)
        state = store.metadata(project)[0]
    except (decision_records.CannotTell, ApiV2Error, sqlite3.Error, OSError, ValueError):
        return None
    if not percent.isdigit() or int(percent) == review_claims.percent(state):
        return None
    before = state.extended(secondCheckPercent=int(percent))
    back = expected(project, before, second_check_raise.single_passes(project, state, before)[0])
    return {**dict.fromkeys(back["standing"], False), **dict.fromkeys(back["ended"], True)}


def settings_mark(directory, db, *, timeout=5):
    """What can concern every record: the settings, and the models that were stopped."""
    if _lost(directory):
        return UNREAD + "/"
    seen = _seen.setdefault(str(directory), {})
    with closing(sqlite3.connect((directory / "catalog.sqlite").resolve().as_uri() + "?mode=ro", uri=True, timeout=timeout)) as catalogue:
        body, counts = catalogue.execute("select body,counts from meta").fetchone()
    revision = hashlib.sha256((body + counts).encode()).hexdigest()
    if revision != seen.get("revision"):
        from . import review_claims

        state = {key: value for key, value in json.loads(body).items() if key not in WORK}
        state["photoLabels"] = store.photo_labels(json.loads(counts))
        seen.update(revision=revision, percent=review_claims.percent(state),
                    settings=hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest())
    stops = db.execute("select group_concat(key,'|') from (select key from mes.field_stops order by key)").fetchone()[0]
    return f"{seen['percent']}/" + hashlib.sha256(f"{seen['settings']}/{stops}".encode()).hexdigest()


def _began(db, place):
    if place["change"] and place.get("start"):
        db.execute("insert or ignore into mes.notice_start values(?,?,?)", (place["change"], *place["start"]))


def _keep(db, place):
    _began(db, place)
    db.execute("insert or replace into mes.notice_place values(1,?,?,?)", (place["mark"], place["after"], place["change"]))


def _differing(directory, db, rows):
    """``{id: does it pass now}`` of the rows whose told verdict is not the one of now (None: nothing can be said about
    any pass now), and the identifiers of those that wait for an answer of the drift watch (``WAITS``). A record that is
    gone from the ledger, or that nobody can read there, passes no more, and the others are compared as ever. A pass that
    is held after a restore (``restored_passes``) is no difference, and a record that was held and is none any more is one."""
    from . import decision_records, pass_stops, record_recovery, restored_passes

    if not rows:
        return {}, set()
    project = state = None
    if not _lost(directory):
        try:
            project = decision_records._manifest(directory)
            state = store.metadata(project)[0]
        except (decision_records.CannotTell, ApiV2Error, sqlite3.Error, OSError, ValueError):
            return None, set()
    stops, modes, found, waits = pass_stops.Stops(project, state, db), {}, {}, set()
    with stops.originals():
        for identifier, verdict, sure, oid, body in rows:
            if oid is not None and db.execute("select 1 from mes.outbox where id=?", (oid,)).fetchone():
                continue   # the newest notice is on its way and will say what stands then
            item = record_recovery.readable(body)
            try:
                passes = item is not None and _passes(directory, item, state, stops, modes)
            except (ApiV2Error, sqlite3.Error, OSError):
                continue
            except decision_records.ODD:
                passes, item = False, None
            _named(directory, identifier, body is not None and item is None)
            if passes is None and item and item.get("sorting") and (not sure or verdict in PASS):
                # The first release stored no sorting mark. Offer the class
                # from the inspection just as the listing shows it. A refused
                # correction remains due, an acknowledged class stays quiet.
                found[identifier] = False
            elif passes is WAITS:
                waits.add(identifier)
            # (What was told can be damaged itself: then nobody knows it, and it is told again.)
            elif passes is not None and restored_passes.held(db, identifier):
                if not passes:
                    found[identifier] = False
            elif passes is not None and (passes != (verdict in PASS) or not sure or verdict not in KNOWN):
                found[identifier] = passes
    return found, waits


def _named(directory, identifier, unreadable):
    """Say once in the log which told pass cannot be read any more."""
    names = _seen.setdefault(str(directory), {}).setdefault("unreadable", set())
    if not unreadable:
        names.discard(identifier)
    elif identifier not in names:
        names.add(identifier)
        logging.getLogger(__name__).warning(
            "The record %s, told as a pass, cannot be read; its receiver is told a re-check", identifier)


def _says_pass(directory, item, state, stops, modes):
    """Does this record say pass, whatever stops it (``Stops.reason``)? None: it says no verdict of the part."""
    from . import decision_records

    decision_records.restore_sorting(item, directory, modes)
    if item.get("sorting"):
        return None
    if state is None or decision_records.show_verdict(item, state).get("verdict") not in PASS:
        return False
    if stops.odd(item):
        raise ValueError("a field of the record is missing or of another kind")   # one of ``ODD``
    return True


def _passes(directory, item, state, stops, modes):
    """Would a notice of this record say pass now (``decision_records._published``)? None: it cannot be told, or the
    record says no verdict of the part. ``WAITS``: the drift watch has no answer for a moment, or the file of the
    inspection does not open for one. ``state`` None: the settings are lost, and none does."""
    from . import pass_stops, record_recovery, unstarted

    if not (said := _says_pass(directory, item, state, stops, modes)):
        stops.no_pass(item)
        return said
    code = stops.reason(item)
    if code == record_recovery.UNAVAILABLE and unstarted.waited_for(stops.project, item.get("runId")):
        return WAITS   # its file does not open for a moment: the next round says whether that is one
    return None if code == pass_stops.UNREADABLE else WAITS if stops.momentary(item, code) else not code


def gone(directory, identifier):
    """What a receiver that holds a pass is told when the ledger has no record of it any more, or none that can be read:
    a re-check."""
    from . import record_recovery

    return json.dumps(dict(decisionId=identifier, time=datetime.now(timezone.utc).isoformat(), project=_project_id(directory),
                           verdict="재검", reasons=[record_recovery.DAMAGED],
                           reasonDetails=reason_details([record_recovery.DAMAGED])), ensure_ascii=False)


def _project_id(directory):
    try:
        return json.loads((directory.parent / "project.json").read_text(encoding="utf-8"))["id"]
    except (OSError, ValueError, KeyError, TypeError):
        return directory.parent.name.rsplit("-", 1)[-1]   # its folder is named with it


def corrected(directory):
    """Was every receiver told, or at least tried once, that the passes it holds are none now? (``unstarted._told``: while
    the project is not started none is, ``follow``.) Nobody can be told while a restored project has no address yet
    (``decision_records.held_after_restore``): its notices wait, and the start does not wait for them."""
    from . import decision_records

    with decision_records.connection(directory) as db:
        return not db.execute("select 1 from mes.hook where url is not null").fetchone() or not (
            db.execute("select 1 from mes.notice_told where verdict in (?,?) limit 1", PASS).fetchone()
            or db.execute("select 1 from mes.outbox where follow=1 and attempts=0 limit 1").fetchone())


def _line_agrees(directory, identifier, passes):
    """A line record is told as a pass only when a resend would be answered so (asked outside every lock)."""
    from . import decision_records

    if not passes:
        return True
    try:
        answer = decision_records._answered(directory, dict(decisionId=identifier))
    except (ApiV2Error, decision_records.CannotTell, sqlite3.Error, OSError, ValueError):
        return False
    return answer is None or answer.get("verdict") in PASS


def _queue(directory, looked, identifiers, page, place, *, only=None):
    """Ask again where nothing can change, and queue, in one step with how far the comparison came. A project that is
    busy does not keep the notices of the others waiting: the same records are compared again. ``only``: what asks instead
    of ``_differing``. Returns whether it was stored."""
    from . import decision_records, restored_passes, unread_notices

    lock = store.project_lock(dict(project_dir=str(directory.parent)))
    if not lock.acquire(timeout=LOCK_SECONDS):
        return
    try:
        with decision_records.connection(directory) as db:
            db.execute("begin immediate")
            if place["change"] and place["mark"] != settings_mark(directory, db):
                return   # changed once more: from the first on again
            rows = db.execute("""select t.id,t.verdict,t.sure,t.queued,d.body,t.pixels
                                 from mes.notice_told t left join mes.decisions d using(id)
                                 where t.id in (select value from json_each(?)) or t.pixels in (select value from json_each(?))""",
                              (json.dumps(sorted(identifiers)), json.dumps(looked))).fetchall()
            bodies, before = {row[0]: row[4] for row in rows}, {row[0]: row[1] for row in rows}
            sure = {row[0] for row in rows if row[2]}
            differs, waits = (only or _differing)(directory, db, [row[:5] for row in rows])
            if differs is None or waits & identifiers:
                return   # (the drift watch fell silent since: the same records are compared again)
            for identifier, passes in differs.items():
                if passes and identifier not in identifiers:
                    continue   # a pass only as it was asked above (``_line_agrees``)
                if passes and restored_passes.hold(db, identifier):
                    continue
                restored_passes.let_go(db, identifier)
                decision_records.correction_warnings(db, changed={identifier: passes})
                if not passes and identifier in sure and before[identifier] in KNOWN and before[identifier] not in PASS:
                    continue   # it was held, and the receiver holds the re-check
                known = (unread_notices.read(bodies[identifier]) or {}).get("decisionId") == identifier
                decision_records.queue_notice(db, identifier, bodies[identifier] if known else gone(directory, identifier),
                                              follow=True)
                if place["change"] and passes != (before[identifier] in PASS) and (
                        identifier in page or _ahead(place, identifier)):
                    _changes(db, place["change"], identifier, before[identifier], passes)
            for identifier, passes in (_on_their_way(directory, db, place, [row for row in rows if row[0] in page - set(differs)])
                                       if place["change"] else {}).items():
                _changes(db, place["change"], identifier, before[identifier], passes)
            noted = {row[5] for row in rows if row[0] in waits}   # looked at again when the drift watch answers
            db.executemany("delete from mes.notice_look where pixels=?", ((pixels,) for pixels in looked if pixels not in noted))
            if place["change"] and place.get("done"):
                _began(db, place)   # one round can be the first and the last of a change
                _tell_people(directory, db, place["change"], place["every"], lost=place["mark"].startswith(UNREAD))
                _seen.setdefault(str(directory), {})["quiet"] = _last_notice(db), 1
                place = dict(place, change=None)
            _keep(db, place)
        return True
    except sqlite3.OperationalError:
        logging.getLogger(__name__).warning("The notices of a project are compared again later", exc_info=True)
    finally:
        lock.release()


# ---------------------------------------------------------------- one number and one list for many records

def _changes(db, change, identifier, before, passes):
    db.execute("insert or replace into mes.notice_change_items values(?,?,?,?)",
               (change, identifier, before, "합격" if passes else "재검"))


def _derived(place):
    """Can every record of this change be derived when it was compared (``_changed``)? Only when the two-person check itself
    is another one than before (``mark`` names the one of now). Else the change has the records that the rounds find."""
    before = place["change"].removeprefix(SETTING + "-").partition("-")[2]
    return before.isdigit() and before != place["mark"].partition("/")[0]


def _ahead(place, identifier):
    """The comparison of the change has not come to this record, whose picture somebody spoke about: it is compared with the
    settings of now for the first time here, and the comparison itself finds its notice in the queue and goes on."""
    return not _derived(place) and not place.get("done") and identifier > place["after"]


def _on_their_way(directory, db, place, rows):
    """Those of these records about which another round queued a notice since the change began that has not left yet: the
    comparison of the change goes past them (``_differing``)."""
    start = place.get("start") or db.execute("select after from mes.notice_start where change=?", (place["change"],)).fetchone()
    if start is None or _derived(place):
        return {}
    waiting = {oid for oid, in db.execute("select id from mes.outbox where follow=1 and id>?", (start[0],))}
    return _differing(directory, db, [(identifier, verdict, 1, None, body)
                                      for identifier, verdict, _, oid, body, _ in rows if oid in waiting])[0] or {}


def _opening(db):
    """Remember where the ordinary settings scan starts, even across a restart.
    Never wait for the catalogue while creating the ledger. If it is busy,
    prefer an individual correction over declaring the receiver informed.
    """
    path = next(path for _, name, path in db.execute("pragma database_list") if name == "mes")
    if path:
        try:
            return settings_mark(Path(path).parent, db, timeout=0)
        except (ApiV2Error, sqlite3.Error, OSError, TypeError, ValueError, KeyError):
            return None


def _open(db, change):
    """Which records have to be compared with what the new version makes of them: those the receiver was told of, and for
    the people of the project all the others that say pass. A receiver may have been registered after such a pass, or never.
    A record that ended being a pass with an earlier version is not counted again, unless somebody decided it since."""
    if not db.execute("insert or ignore into mes.notice_changes(change,kind,at,done) values(?,?,?,0)",
                      (change, UPGRADE, datetime.now(timezone.utc).isoformat())).rowcount:
        return   # A finished comparison never runs again. A partial one already owns its list.
    db.execute("update mes.notice_changes set opening=? where change=?", (_opening(db), change))
    db.execute("""insert or ignore into mes.notice_change_items(change,id,before)
                  select ?,id,verdict from mes.notice_told""", (change,))
    db.execute("""insert or ignore into mes.notice_change_items(change,id,before)
        select ?,id,'합격' from (select id,case when json_valid(body) then body end as body from mes.decisions) d
        where json_extract(body,'$.verdict') in (?,?) and not exists(
            select 1 from mes.notice_change_items i join mes.notice_changes c using(change)
            where i.id=d.id and c.kind=? and c.done=1 and i.verdict='재검'
              and coalesce(json_extract(d.body,'$.overrideHistory[#-1].at'),'')<=c.at)""", (change, *PASS, UPGRADE))
    # One comparison covers everything this version ships, so the names that come after this one have nothing to add.
    db.executemany("insert or ignore into mes.notice_changes(change,kind,at,done) values(?,?,?,1)",
                   ((later, UPGRADE, datetime.now(timezone.utc).isoformat())
                    for later in CHANGES[CHANGES.index(change) + 1:]))


def _changed_since_opening(db, change, rows, differs):
    """Settings are committed in the catalogue, never under a ledger lock.
    Compare their mark again in the transaction that would count these rows.
    Leave the new setting to the ordinary settings scan, except for passes
    this release itself stops even with the settings unchanged.
    """
    from backend import release_gate
    from . import carried, record_recovery

    if not differs:
        return set()
    opening, = db.execute("select opening from mes.notice_changes where change=?", (change,)).fetchone()
    if opening is not None and opening == _opening(db):
        return set()
    individual = set()
    for identifier, *_, body in rows:
        if identifier not in differs:
            continue
        item = record_recovery.readable(body)
        if (not item or item.get("decisionSourceRun") or item.get("carriedDecision")
                or carried.PASS_NOT_CARRIED in stored_values.reason_codes(item.get("reasons"))):
            continue
        if not item.get("humanVerdict") and not release_gate.automatic_pass():
            continue
        individual.add(identifier)
    decided(db, individual)
    return individual


def first_start(directory, change):
    """Compare every record once with what this version makes of it (``CHANGES``), instead of a notice for each: the
    records that ended being a pass, or begin to be one, are counted and listed, and every receiver, machine or person,
    gets ONE notice with the number and the place of the list. In steps, each stored; a server that stops goes on where
    it was. Returns whether the change is done. Until then only rejects are sent of the records still to be compared
    (``decision_records._next_notice``)."""
    from . import decision_records, restored_passes

    seen = _seen.setdefault(str(directory), {})
    if change in seen.setdefault("changes", set()):
        return True

    def read(db):
        return db.execute("""select i.id,i.before,1,null,d.body from mes.notice_change_items i left join mes.decisions d using(id)
                             where i.change=? and i.verdict is null order by i.id limit ?""", (change, STEP)).fetchall()

    with decision_records.connection(directory) as db:
        row = db.execute("select done from mes.notice_changes where change=?", (change,)).fetchone()
        if row and row[0]:
            seen["changes"].add(change)
            return True
        if not row:
            db.execute("begin immediate")
            _open(db, change)
            db.commit()
        differs, _ = _differing(directory, db, read(db))
    if differs is None:
        return False
    agreed = {identifier for identifier in differs if _line_agrees(directory, identifier, differs[identifier])}
    lock = store.project_lock(dict(project_dir=str(directory.parent)))
    if not lock.acquire(timeout=LOCK_SECONDS):
        return False
    try:
        with decision_records.connection(directory) as db:
            db.execute("begin immediate")
            if db.execute("select done from mes.notice_changes where change=?", (change,)).fetchone() == (1,):
                return True   # it was ended, and announced, since it was asked above
            rows = read(db)
            differs, waits = _differing(directory, db, rows)
            if differs is None:
                return False
            individual = _changed_since_opening(db, change, rows, differs)
            for identifier, *_, body in rows:
                if identifier in individual:
                    continue
                if identifier in waits:
                    continue   # counted when the drift watch answers
                # (A restored record that no person has decided since is told as no pass: ``follow`` holds it.)
                if identifier not in differs or differs[identifier] and (
                        identifier not in agreed or restored_passes.waits(db, identifier, body)):
                    db.execute("delete from mes.notice_change_items where change=? and id=?", (change, identifier))
                    continue
                verdict = "합격" if differs[identifier] else "재검"
                db.execute("update mes.notice_change_items set verdict=? where change=? and id=?", (verdict, change, identifier))
                db.execute("update mes.notice_told set verdict=?,sure=1,counted=? where id=?", (verdict, change, identifier))
                # What the first start itself queued for the record says nothing beyond the number.
                db.execute("""update mes.outbox set follow=1 where id in (
                              select queued from mes.notice_told where id=? and queued is not null)""", (identifier,))
            if len(rows) < STEP and not waits:
                _finish(directory, db, change, to_receiver=True)
                return True
            return False
    except sqlite3.OperationalError:
        logging.getLogger(__name__).warning("What an upgrade changed is counted again later", exc_info=True)
        return False
    finally:
        lock.release()


def _tell_people(directory, db, change, every, *, lost=False):
    """The end of a change of a setting: the receiver got its notices, the people of the project get one message. ``every``:
    all records that the change made begin or end being a pass (``_changed``); the notices are a part of them (``_told_of``)."""
    db.execute("insert or replace into mes.notice_changes(change,kind,at,done) values(?,?,?,0)",
               (change, SETTING, datetime.now(timezone.utc).isoformat()))
    if every is not None:
        db.executemany("insert or ignore into mes.notice_change_items values(?,?,?,?)", (
            (change, identifier, "재검" if passes else "합격", "합격" if passes else "재검")
            for identifier, passes in sorted(every.items())))
        db.execute("update mes.notice_changes set notices=? where change=?", (_told_of(db, change), change))
    db.execute("delete from mes.notice_start where change=?", (change,))
    _finish(directory, db, change, to_receiver=False, whole=every is not None, cause=(
        "프로젝트 설정을 읽을 수 없습니다." if lost else
        "프로젝트 설정을 다시 읽었습니다." if change.endswith("-" + UNREAD) else "프로젝트 설정이 바뀌었습니다."))


def _finish(directory, db, change, *, to_receiver, whole=True, cause="새 버전의 기준으로 이전 판정을 다시 대조했습니다."):
    """Count, close and announce a change, in the transaction that ends it. ``whole``: every record of it is known, not only
    those the receiver had been told of."""
    from . import alert_mail

    counts = dict(db.execute("select verdict,count(*) from mes.notice_change_items where change=? group by verdict", (change,)))
    ended, standing = counts.get("재검", 0), counts.get("합격", 0)
    lines = db.execute("""select count(*) from mes.notice_change_items i join mes.decisions d using(id)
                          where i.change=? and case when json_valid(d.body) then json_extract(d.body,'$.source') end='api'""",
                       (change,)).fetchone()[0]
    db.execute("update mes.notice_changes set done=1,ended=?,standing=?,lines=? where change=?", (ended, standing, lines, change))
    kind, at, notices = db.execute("select kind,at,notices from mes.notice_changes where change=?", (change,)).fetchone()
    for old, in db.execute("""select change from mes.notice_changes where done=1 and change not in (
                              select change from mes.notice_changes order by at desc limit ?)""", (KEPT,)).fetchall():
        db.execute("delete from mes.notice_change_items where change=?", (old,))
        if old not in CHANGES:
            db.execute("delete from mes.notice_changes where change=?", (old,))
    if not ended and not standing:
        if kind == SETTING:
            db.execute("delete from mes.notice_changes where change=?", (change,))
        return
    project = _project_id(directory)
    # A change of another setting is known only where a notice said something else before: that is what is counted then.
    was = "이던" if whole else "으로 통보한"

    def message(ended, standing):
        return " ".join(filter(None, (
            cause, f"합격{was} 기록 {ended:,}건이 재검으로 바뀌었습니다." if ended else "",
            f"재검{was} 기록 {standing:,}건이 합격으로 확정되었습니다." if standing else "",
            f"이 가운데 {notices:,}건은 통보 주소에 보냅니다." if notices is not None else "")))

    body = dict(type=ALERT, time=at, project=project, change=change, cause=kind, ended=ended, standing=standing, lines=lines,
                **(dict(notices=notices) if notices is not None else {}),
                list=f"/api/v2/projects/{project}/decision-search?change={change}", message=message(ended, standing))
    if to_receiver:   # its number: the records it was told of (``first_start`` notes the change with each)
        told = dict(db.execute("""select i.verdict,count(*) from mes.notice_change_items i join mes.notice_told t using(id)
                                  where i.change=? and t.counted=? group by i.verdict""", (change, change)))
        api = db.execute("""select count(*) from mes.notice_change_items i join mes.notice_told t using(id)
                            join mes.decisions d using(id) where i.change=? and t.counted=?
                            and case when json_valid(d.body) then json_extract(d.body,'$.source') end='api'""",
                         (change, change)).fetchone()[0]
        mine = (told.get("재검", 0), told.get("합격", 0))
        if any(mine):
            db.execute("insert into mes.outbox(body) select ? where exists(select 1 from mes.hook)",
                       (json.dumps(dict(body, ended=mine[0], standing=mine[1], lines=api, message=message(*mine)),
                                   ensure_ascii=False),))
    alert_mail.enqueue(db, dict(body, items=_items(db, change)))


def _items(db, change, limit=20):
    return [dict(decisionId=identifier, name=name, verdict=verdict, **({"partId": part} if part else {}))
            for identifier, verdict, name, part in db.execute(
                """select i.id,i.verdict,json_extract(d.body,'$.name'),json_extract(d.body,'$.partId')
                   from mes.notice_change_items i left join (select id,at,case when json_valid(body) then body end as body
                                                             from mes.decisions) d using(id)
                   where i.change=? order by d.at desc,i.id limit ?""", (change, limit))]


def changes(db, limit=3):
    """The newest changes with their numbers and the beginning of their lists (``operations_status``)."""
    return [dict(change=change, kind=kind, at=at, ended=ended, standing=standing, lines=lines, notices=notices,
                 items=_items(db, change))
            for change, kind, at, ended, standing, lines, notices in db.execute(
                """select change,kind,at,ended,standing,lines,notices from mes.notice_changes
                   where done=1 and ended+standing>0 order by at desc limit ?""", (limit,)).fetchall()]
