"""Restore verdict holds and receiver numbering at the moment data is exchanged.

This module also travels with the sealed return tools and must work with the standard library alone.
"""

from contextlib import closing
import json
import logging
import sqlite3
import time

RESTORED = "restored"
AHEAD = 48 * 3600 * 1000   # milliseconds between the restore and the first numbers it gives
START = 1_767_225_600_000   # 2026-01-01 in milliseconds (``ahead``)
DELIVERIES = ("outbox", "mail_outbox")   # the queues whose row numbers are delivery numbers
PASS = "합격"
TOP = ""   # among the damaged ledgers: the one directly in the data folder (``_named``)


def ahead(highest, share=1):
    """The first number after a restore, for whatever this server counts and somebody outside keeps: the revisions and the
    delivery numbers of notices, the photos of an inspection. ``highest``: the last one that the backup knows.

    It lies above the later of the clock and that number, so above what the original server can have used since. A SECOND
    RESTORE OF THE SAME BACKUP starts higher again: the clock alone would not do it while the numbers of the backup lie ahead
    of the clock, as those of a restored server do. So the time since ``START`` is added, which only grows, or a ``share``
    of it. The numbers have 13 digits and stay exact in JavaScript."""
    now = int(time.time() * 1000)
    return max(now, highest or 0) + AHEAD + max(0, now - START) // share


def _text(raw):
    try:
        return raw.decode()
    except UnicodeDecodeError:
        return "\ufffd" + raw.decode(errors="backslashreplace")


def _history(body):
    try:
        value = json.loads(body)
    except (TypeError, ValueError, RecursionError):
        return None
    return value.get("overrideHistory") if isinstance(value, dict) else None


def schema(db, place="mes"):
    # ``said``: what people had said of the record in the backup (``_words``). ``held``: a pass of it is held back.
    # ``agreed``: a second person agreed to it since the restore, which the record itself does not say (``agreement``).
    db.execute(f"""create table if not exists {place}.restored_records(id text primary key, said text not null,
                   held integer not null default 0, agreed integer not null default 0)""")
    db.execute(f"create table if not exists {place}.restored_revision(id integer primary key check(id=1), floor integer not null)")
    db.execute(f"create table if not exists {place}.restored_runs(id text primary key, first integer not null)")
    # ``inode``: the file number of the folder and the number of its file system (``lying``).
    db.execute(f"""create table if not exists {place}.restored_folders(
        folder text not null, inode text not null, latest integer not null, primary key(folder, inode))""")
    # The files of copies that lay in a pass folder as the backup says (``_in_pass_folders``). ``snapshot``: '' for a watch.
    db.execute(f"""create table if not exists {place}.restored_copies(
        id text not null, snapshot text not null, primary key(id, snapshot))""")
    # The last number that a queue of notices counts as used, whether it was there at the restore or not (``count_on``).
    db.execute(f"create table if not exists {place}.restored_numbers(name text primary key, last integer not null)")


def count_on(db, place="mes"):
    """Let the queues of notices that are there count on above their numbers of the restore. The ledger is made ready before
    anything is written into it (``decision_records.attach``), and this is a part of that: whoever queues the first notice,
    for an address that was entered long after the restore too, gets a number above it."""
    there = {row[0] for row in db.execute(f"select name from {place}.sqlite_master where type='table'")}
    for name, last in db.execute(f"select name,last from {place}.restored_numbers").fetchall():
        if name not in there:
            continue
        row = db.execute(f"select max(seq) from {place}.sqlite_sequence where name=?", (name,)).fetchone()
        if row[0] is None or row[0] < last:
            db.execute(f"delete from {place}.sqlite_sequence where name=?", (name,))
            db.execute(f"insert into {place}.sqlite_sequence(name,seq) values(?,?)", (name, last))


# ---------------------------------------------------------------- the restore (``team_restore``)

def mark(db, runs):
    """Mark every record of a restored ledger, which is ``main`` here, and set the lowest revision. ``runs``: the receipts of
    the project's inspections. Every photo of them is marked: one that has no readable record is written again from there, and
    one that waited for the model can have been judged by the original server since, and rejected by a person. Of an
    inspection whose file raises an error halfway, what was read before it is marked."""
    schema(db, "main")
    db.execute("delete from restored_records")
    db.execute("delete from restored_folders")
    db.execute("delete from restored_copies")
    _in_pass_folders(db)
    for identifier, body in db.execute("select id,body from decisions").fetchall():
        _add(db, identifier, _words(_history(body)))
    for path in runs:
        photos, said = [], {}
        try:
            with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as run:
                run.text_factory = _text
                for row in run.execute("select id from photos order by id"):
                    photos.append(row)
                # A decision of an earlier version has no row of its own. It gets one, with this person and time, with the
                # next act on the photo (``photo_history.carried_row``).
                for pid, actor, at in run.execute("select id,reviewer,reviewedAt from photos where decision is not null"):
                    said.setdefault(pid, set()).add((actor, at))
                if run.execute("select 1 from sqlite_master where type='table' and name='decisions'").fetchone():
                    for pid, actor, at in run.execute("select pid,actor,at from decisions"):
                        said.setdefault(pid, set()).add((actor, at))
        except sqlite3.DatabaseError as exc:
            logging.getLogger(__name__).warning("The inspection %s was read up to photo %s only (%s)", path.parent.name,
                                                photos[-1][0] if photos else 0, type(exc).__name__)
        _by_receipt(db, path)
        for pid, in photos:
            _add(db, f"{path.parent.name}-{pid}", said.get(pid, set()))
        # (A backup of a restored server on which no photo arrived yet: this one goes on above the numbers of that one.)
        earlier = db.execute("select first from restored_runs where id=?", (path.parent.name,)).fetchone()
        db.execute("insert or replace into restored_runs values(?,?)", (path.parent.name, ahead(max(
            [0, *(pid for pid, in photos), *(earlier or ())]))))
    numbered = db.execute("select 1 from sqlite_master where name='decision_revisions'").fetchone()
    highest = db.execute("select max(revision) from decision_revisions").fetchone()[0] if numbered else None
    before = db.execute("select floor from restored_revision").fetchone()
    # Revisions follow the clock again soon (``decision_records._new_revision``), and one decision has few of them: seconds.
    lowest = ahead(max(highest or 0, before[0] if before else 0), share=1000)
    db.execute("insert or replace into restored_revision values(1,?)", (lowest,))
    return lowest


def _columns(db, table):
    return {row[1] for row in db.execute(f"pragma table_info({table})")}


# A file of the list that has to leave the pass folder still: the backup itself takes it out.
_LEAVES = """exists(select 1 from live_copy_returns q where q.run=c.run and q.pid=c.pid and q.publication=c.snapshot
                    and q.state in ('pending','failed') and coalesce(q.target,'')!='합격')"""


def _in_pass_folders(db):
    """Which copies stay where they are: a pass whose file lay in a pass folder when the backup was made was copied there by
    that verdict, and the restore says nothing new about it. Every other copy of a restored pass waits for a person
    (``restored_passes.holds_copy``). Here the stored list of the ledger (``live_copies``)."""
    if not {"run", "pid", "snapshot", "label", "published"} <= _columns(db, "copy_files"):
        return
    leaves = _LEAVES if {"run", "pid", "publication", "state", "target"} <= _columns(db, "live_copy_returns") else "0"
    db.execute(f"""insert or ignore into restored_copies select c.run||'-'||c.pid,c.snapshot from copy_files c
                   where c.label=? and c.published=1 and not {leaves}""", (PASS,))


def _by_receipt(db, path):
    """... and the receipts of an inspection, for the files that are not on that list: an earlier version kept none. A receipt
    that names no folder can be one of the pass folder (``live_copies._copies``)."""
    run, known = path.parent.name, set()
    if {"run", "pid", "snapshot"} <= _columns(db, "copy_files"):
        known |= set(db.execute("select pid,snapshot from copy_files where run=?", (run,)))
    if {"run", "pid", "publication"} <= _columns(db, "live_copy_returns"):
        known |= set(db.execute("select pid,publication from live_copy_returns where run=?", (run,)))
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as inspection:
            inspection.text_factory = _text
            for table, snapshot, label, where in (("snapshots", "''", "copiedLabel", "copied=1"),
                                                  ("export_copies", "snapshot", "label", "1")):
                there = _columns(inspection, table)
                if not {"pid", "copied" if table == "snapshots" else "snapshot"} <= there:
                    continue
                label = label if label in there else "null"
                out = "outByReceipt is null" if "outByReceipt" in there else "1"
                rows = inspection.execute(f"select pid,{snapshot} from {table} where {where} and {out} and coalesce({label},?)=?",
                                          (PASS, PASS)).fetchall()
                db.executemany("insert or ignore into restored_copies values(?,?)", (
                    (f"{run}-{pid}", name) for pid, name in rows if (pid, name) not in known))
    except sqlite3.DatabaseError as exc:   # what cannot be read keeps no copy in a pass folder
        logging.getLogger(__name__).warning("The copies of the inspection %s could not be read (%s)", run, type(exc).__name__)


def _add(db, identifier, said):
    row = db.execute("select said from restored_records where id=?", (identifier,)).fetchone()
    said = said | {tuple(word) for word in json.loads(row[0])} if row else said
    db.execute("insert or replace into restored_records(id,said) values(?,?)", (identifier, json.dumps(sorted(said, key=str))))


def _words(history):
    """Who said something of the record, and when: enough to know an entry of its history again. (Nobody asks here whether the
    entry counts: whatever stood in the backup is no word of this server.)"""
    return {(entry["actor"], entry["at"]) for entry in history if isinstance(entry, dict) and isinstance(entry.get("actor"), str)
            and isinstance(entry.get("at"), str)} if isinstance(history, list) else set()


def _decision_stores(root):
    projects = root / "projects"
    if projects.is_symlink():
        raise ValueError("프로젝트 폴더는 바로 가기를 사용할 수 없습니다.")
    yield root / "line-decisions.sqlite"
    if projects.is_dir():
        for project in projects.iterdir():
            if project.is_dir():
                if project.is_symlink() or (project / "v2").is_symlink():
                    raise ValueError("결정 기록 저장소의 폴더는 바로 가기를 사용할 수 없습니다.")
                yield project / "v2" / "line-decisions.sqlite"


def _named(root, path):
    """The folder of the project of a ledger, as the list of the damaged ones names it. ``TOP``: the one that only earlier
    versions left directly in the data folder."""
    return TOP if path.parent == root else path.parent.parent.name


def _mark_restored(root, damaged=()):
    """No record of the backup is raised to a pass here before a person has decided it, and every new notice stands above
    what the original server can have sent (``restored_passes``)."""

    for path in sorted(_decision_stores(root)):
        if path.is_symlink() or not path.is_file() or _named(root, path) in damaged:
            continue
        try:
            with closing(sqlite3.connect(path)) as db, db:
                db.text_factory = _text
                if {"id", "body"} <= {row[1] for row in db.execute("pragma table_info(decisions)")}:
                    mark(db, sorted((path.parent / "inspections").glob("*/run.sqlite")))
        except sqlite3.Error as exc:
            raise ValueError("재확인 필요 · 백업에 있던 판정을 표시하지 못했습니다.") from exc


def _renumber_notices(root, damaged=()):
    """New notices get numbers that the original server cannot have used after this backup was made.

    A receiver ignores a project and delivery number it has seen before. A restored server that counted on from the
    backup would repeat the numbers of the days since then, and those verdicts would be dropped without a word. EVERY ledger
    keeps the number, also one without an address or without a queue: the original server can have got its address after the
    backup, and the restored one gets it again. What is there counts on from it at once, because after the return of an
    update the previous version goes on with this ledger and does not know the kept number."""
    for path in sorted(_decision_stores(root)):
        if path.is_symlink() or not path.is_file() or _named(root, path) in damaged:
            continue
        try:
            with closing(sqlite3.connect(path)) as db, db:
                schema(db, "main")
                tables = {row[0] for row in db.execute("select name from sqlite_master where type='table'")}
                for name in DELIVERIES:
                    used = [row[0] for row in db.execute("select last from restored_numbers where name=?", (name,))]
                    if name in tables:
                        used += [row[0] for row in db.execute(f"select coalesce(max(id),0) from {name}")]
                    if "sqlite_sequence" in tables:
                        used += [row[0] for row in db.execute("select seq from sqlite_sequence where name=?", (name,))]
                    db.execute("insert or replace into restored_numbers values(?,?)", (name, ahead(max(used, default=0))))
                if "sqlite_sequence" in tables:
                    count_on(db, "main")
        except sqlite3.Error as exc:
            raise ValueError("재확인 필요 · 판정 통보 번호를 갱신하지 못했습니다.") from exc


def _tell_again(root, damaged=()):
    """What a receiver was told after this backup is not known here (``notice_follow``).

    A record that it was last told as no pass is told again: it can have been told a pass since. One that it was told
    as a pass is not: the newer revision would overwrite a reject that it got since. A notice that waits as no pass gets
    a revision above everything the original server has sent, or the receiver would drop it as an older one. Every other
    waiting notice is marked, one that cannot be read too: what it says is known when it leaves, and as the pass it was it
    keeps its number (``decision_records._waited_pass``). The class of a sorting inspection is treated as a pass
    (``restored_passes.releases``). Not marked is one whose last attempt said that the part is no
    pass: that number has said something else. One that an earlier version queued without a number gets the lowest."""

    passes = "('합격','OK')"

    def no_pass(verdict):
        return f"coalesce({verdict},'') not in {passes} and coalesce({verdict},'') not like '분류 · %'"

    for path in sorted(_decision_stores(root)):
        if path.is_symlink() or not path.is_file() or _named(root, path) in damaged:
            continue
        try:
            with closing(sqlite3.connect(path)) as db, db:
                tables = {row[0] for row in db.execute("select name from sqlite_master where type='table'")}
                columns = {row[1] for row in db.execute("pragma table_info(outbox)")}
                otherwise = []
                if "notice_told" in tables and "sent" in columns:
                    otherwise = db.execute(f"""select o.id from outbox o join notice_told t on t.queued=o.id where t.sure=0
                        and {no_pass("t.verdict")} and o.sent is not null and o.sent<>?""", (RESTORED,)).fetchall()
                if {"notice_told", "outbox"} <= tables:
                    db.execute(f"update notice_told set sure=0 where verdict not in {passes}")
                    db.execute(f"""update notice_told set sure=1 where verdict in {passes}
                                   and coalesce(queued,0) not in (select id from outbox)""")
                if not {"outbox", "restored_revision"} <= tables:
                    continue
                for column in ("revision integer", "sent text"):   # an outbox of an earlier version
                    if column.split()[0] not in columns:
                        db.execute(f"alter table outbox add column {column}")
                db.execute("create table if not exists decision_revisions(id text primary key, revision integer not null)")
                notices = """(select id as oid,json_extract(body,'$.decisionId') as decision
                              from (select id,case when json_valid(body) then body end as body from outbox)
                              where json_extract(body,'$.type') is null and json_extract(body,'$.decisionId') is not null)"""
                db.execute(f"""update outbox set revision=1 where revision is null and id in (
                    select max(oid) from {notices} where decision not in (select id from decision_revisions) group by decision)""")
                # Only for those: one that has a number and no decision is a damaged one (``unread_notices``).
                db.execute(f"""insert or ignore into decision_revisions select decision,1 from {notices}
                               where oid in (select id from outbox where revision=1)""")
                db.execute("""update outbox set sent=? where case when json_valid(body)
                              then json_extract(body,'$.type') end is null""", (RESTORED,))
                db.executemany("update outbox set sent='' where id=?", otherwise)
                # Do not put a new revision on an old delivery number, even temporarily. _claim knows the
                # actual verdict and replaces both numbers together before any changed content leaves.
        except sqlite3.Error as exc:
            raise ValueError("재확인 필요 · 다시 보낼 판정 통보를 기록하지 못했습니다.") from exc


def clock_notice(shown):
    return f"이 서버의 시각은 {shown}입니다. 실제 시각과 다르면 서비스를 시작하지 말고, 시각을 맞춘 뒤 새 폴더에 다시 복원하십시오."


def apply(root, damaged=()):
    _mark_restored(root, damaged)
    _renumber_notices(root, damaged)
    _tell_again(root, damaged)
