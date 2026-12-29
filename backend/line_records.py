"""This release opens no data folder that holds line records, or data of a newer release.

The rule and the count are in ``team_upgrade_precheck`` (``refusals``), which also runs without the rest of the program.
Before an update it also refuses what cannot be answered. Here that is not refused: the project of a damaged ledger shows no
record and gives no pass, by the rules it always had, and the others go on. The next start asks again.
This is the same question at every other place that picks a data folder: before the first folder is made, the first store
is opened and the first record is changed (docs/rebuild/design-release-locks-2026-12-23.md, 2.2)."""
from __future__ import annotations

from contextlib import closing
import logging
import os
from pathlib import Path
import sqlite3
import stat
import tempfile
import time
from zipfile import ZipFile

from backend import release_gate
from backend.team_upgrade_precheck import (
    DAMAGED, QUESTION, QUESTION_TABLE, QUESTION_TRIGGERS, UNKNOWN, _line_records, asked_before, project_refusal, refusal_lines,
    refusals)

START = "서버를 시작하지 않았습니다. 이 데이터 폴더를 만든 버전으로 여십시오."
MOVE = "데이터를 옮기지 않았습니다. 이 데이터 폴더를 만든 버전으로 여십시오."
RESTORE = "이 버전으로 열 수 없는 백업이라 복원하지 않았습니다. 백업 파일은 그대로입니다. 백업을 만든 버전으로 복원하십시오."
LEDGER, PHOTOS = "v2/line-decisions.sqlite", "v2/line-originals/"


class CannotOpen(ValueError):
    """The data is whole. This version is the wrong one for it."""


def refuse(data, said=START, *, projects=None):
    if release_gate.line():
        return
    if found := [(name, why) for name, why in refusals(data, projects=projects, ask=_ask) if why != UNKNOWN]:
        raise CannotOpen("\n".join([*refusal_lines(found), said]))


# ------------------------------------------------------------------ one start asks three times, and reads once

FOLDERS = ("", "v2", "v2/line-originals")
FILES = tuple(store + end for store in (LEDGER, PHOTOS + "index.sqlite") for end in ("", "-wal", "-journal"))
TICK_NS = 100_000_000   # a file system can give two changes within its clock's step the same time
_none_found = {}        # the folder of a project without a line record -> its files as they were before they were read


def _files(folder):
    """What the question reads, as the file system describes it. A log without content is none. Behind a link another file
    changes, so nothing is said there (``OSError``) and everything is read."""
    def seen(name, *facts):
        try:
            found = os.lstat(folder / name)
        except FileNotFoundError:
            return None
        if stat.S_ISLNK(found.st_mode):
            raise OSError("a link")
        if name.endswith(("-wal", "-journal")) and stat.S_ISREG(found.st_mode) and not found.st_size:
            return None
        return tuple(getattr(found, "st_" + fact) for fact in ("dev", "ino", "mode", *facts))

    return (*(seen(name) for name in FOLDERS), *(seen(name, "size", "mtime_ns", "ctime_ns") for name in FILES))


def _seen(folder):
    try:
        return _files(folder)
    except OSError:
        return None


def _ask(folder):
    """``project_refusal``, read again only when a file is another one or was written since this process read it."""
    key, before = os.path.abspath(folder), _seen(folder)
    if before is not None and _none_found.get(key) == before:
        return None
    asked = time.time_ns()
    _none_found.pop(key, None)
    why = project_refusal(folder)
    if why is None and before is not None:
        files = before[len(FOLDERS):]
        settled = all(max(file[-2:]) < asked - TICK_NS for file in files if file)
        # Photos of a line without their index are looked for in the folder itself: nothing here would show a new one.
        if settled and (before[2] is None or files[FILES.index(PHOTOS + "index.sqlite")]):
            _none_found[key] = before
    return why


def mark(db, schema="main"):
    """Note in the ledger that all its bodies were read and none is a line's. The caller read them in this transaction."""
    db.execute(f"create table if not exists {schema}.{QUESTION_TABLE}(id integer primary key check(id=1), version integer not null)")
    for name, text in QUESTION_TRIGGERS.items():
        db.execute(f"drop trigger if exists {schema}.{name}")   # one of another question, or one that somebody changed
        db.execute(f"create trigger {schema}.{text}")
    db.execute(f"insert or replace into {schema}.{QUESTION_TABLE} values(1,?)", (QUESTION,))


def remember(projects):
    """After ``refuse``, when the application starts: the next start does not read the bodies again. Without the mark it
    does, so a ledger that cannot be written now is only named in the log."""
    if release_gate.line():
        return
    try:
        folders = sorted(Path(projects).iterdir())
    except OSError:
        return
    for folder in folders:
        try:
            if (ledger := folder / LEDGER).is_file():
                _remember(folder, ledger)
        except DAMAGED:
            logging.getLogger(__name__).warning("The next start reads every record of %s again", folder.name, exc_info=True)


def _remember(folder, ledger):
    with closing(sqlite3.connect(ledger.resolve().as_uri() + "?mode=rw", uri=True, timeout=1, isolation_level=None)) as db:
        if asked_before(db) or not db.execute("select 1 from sqlite_master where type='table' and name='decisions'").fetchone():
            return
        db.execute("begin immediate")
        try:
            # Nobody writes from here on. Files as they were before they were read hold what was read.
            seen = _seen(folder)
            if seen is not None and _none_found.get(os.path.abspath(folder)) == seen or _line_records(db) == (None, set()):
                mark(db)
            db.execute("commit")
        except BaseException:
            if db.in_transaction:
                db.execute("rollback")
            raise


def refuse_archive(source: ZipFile, name):
    """The same for the backup of one project, before anything of it is unpacked where the server looks: only the stores that
    the question reads are taken out, into a temporary folder."""
    if release_gate.line():
        return
    with tempfile.TemporaryDirectory() as folder:
        project = Path(folder) / "project"
        for info in source.infolist():
            relative = info.filename.removeprefix("project/")
            if relative == info.filename or relative not in FILES:
                continue
            place = project / relative
            place.parent.mkdir(parents=True, exist_ok=True)
            with source.open(info) as inside, place.open("wb") as out:
                while chunk := inside.read(1024**2):
                    out.write(chunk)
        if (why := project_refusal(project)) not in (None, UNKNOWN):
            raise CannotOpen("\n".join([*refusal_lines([(name, why)]), RESTORE]))
