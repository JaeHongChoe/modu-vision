"""Bind approved project removal to the inspection and delivery records outside project state."""

import json
import os
import re
import sqlite3
import stat
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

from . import decision_records, store
from .errors import ApiV2Error, storage_full

CHANGED = "확인한 뒤 프로젝트나 검사·결정 기록 또는 전송 대기가 바뀌어 삭제하지 않았습니다. 최신 내용을 확인한 뒤 다시 요청하십시오."
UNAVAILABLE = "삭제할 자료의 범위를 확인할 수 없습니다. 프로젝트와 결정 기록을 확인하고 관리자에게 문의하십시오."


@dataclass(frozen=True)
class Review:
    project_id: str
    name: str
    runs: tuple
    decisions: int
    version: str
    webhook: tuple
    mail: tuple

    def counts(self):
        return dict(inspections=len(self.runs), decisions=self.decisions,
                    pending=self.webhook[0] + self.mail[0], failed=self.webhook[1] + self.mail[1])


reviewed_removal: ContextVar[Review | None] = ContextVar("reviewed_removal", default=None)


def _runs(directory):
    # Include trial and archived runs. Deleted runs still contribute to the decision count.
    try:
        entries = os.scandir(directory / "inspections")
    except FileNotFoundError:
        return ()
    rows = []
    with entries:
        for entry in entries:
            if not re.fullmatch("[a-f0-9]{32}", entry.name):
                continue
            if not entry.is_dir(follow_symlinks=False):
                raise ValueError
            info = (Path(entry.path) / "run.sqlite").lstat()
            if not stat.S_ISREG(info.st_mode):
                raise ValueError
            rows.append((entry.name, info.st_dev, info.st_ino, info.st_mtime_ns))
    return tuple(sorted(rows))


def _track_decisions(db):
    # Install once on first review. A correction can replace a record without changing its ID
    # or the number of records. Avoid scanning every historical decision body at approval time.
    db.execute("create table if not exists mes.removal_revision(id integer primary key, version text not null)")
    db.execute("insert or ignore into mes.removal_revision values(1, lower(hex(randomblob(16))))")
    for action in ("insert", "update", "delete"):
        db.execute(f"""create trigger if not exists mes.removal_{action} after {action} on decisions
                       begin update removal_revision set version=lower(hex(randomblob(16))) where id=1; end""")


@contextmanager
def _read(project, *, initialize):
    directory = store.v2_dir(project)
    with decision_records.connection(directory) as db:
        db.execute("begin immediate")
        if initialize:
            _track_decisions(db)
        manifest = json.loads((directory.parent / "project.json").read_text(encoding="utf-8"))
        if not isinstance(manifest, dict):
            raise ValueError
        name = manifest.get("name")
        version = db.execute("select version from mes.removal_revision where id=1").fetchone()
        if (manifest.get("id") != project["id"] or not isinstance(name, str) or not name.strip() or not version):
            raise ValueError
        decisions = db.execute("select count(*) from mes.decisions").fetchone()[0]
        yield Review(project["id"], name, _runs(directory), decisions, version[0],
                     decision_records.queue_state(db), decision_records.queue_state(db, mail=True))


def preview(project):
    """Caller has checked manage permission and holds the same project lock as deletion."""
    try:
        with _read(project, initialize=True) as review:
            return review
    except (OSError, ValueError, sqlite3.Error) as exc:
        if storage_full(exc, project["project_dir"]):
            raise
        raise ApiV2Error(422, "removal_unavailable", UNAVAILABLE) from None


@contextmanager
def guard_removal(project):
    expected = reviewed_removal.get()
    if expected is None:
        yield
        return
    # Photo and region decisions reserve the attached ledger in the same write transaction.
    # Keep the reservation through the atomic rename but never modify this file after the move.
    checked = False
    try:
        with _read(project, initialize=False) as current:
            if current != expected:
                raise ApiV2Error(412, "revision_changed", CHANGED)
            checked = True
            yield
    except (OSError, ValueError, sqlite3.Error) as exc:
        if checked or storage_full(exc, project["project_dir"]):
            raise
        raise ApiV2Error(412, "revision_changed", CHANGED) from None
