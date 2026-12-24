"""Bind approved project removal to the inspection and delivery records outside project state."""

import hashlib
import json
import os
import re
import sqlite3
import stat
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

from . import approval_revision, decision_records, photo_pages, shown, store
from .errors import ApiV2Error, storage_full

CHANGED = "카드를 만든 뒤 프로젝트가 바뀌었습니다. 삭제할 내용을 다시 확인하십시오."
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
    photos: int
    excluded: int
    models: int
    snapshots: int
    trainingOriginals: int
    stored: str
    files: str

    def counts(self):
        return dict(photos=self.photos, excluded=self.excluded, models=self.models, snapshots=self.snapshots,
                    inspections=len(self.runs), decisions=self.decisions,
                    trainingOriginals=self.trainingOriginals,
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


# Progress of work that the server does by itself. Nothing in them is a person's.
PROGRESS = {"original_transfer", "transfer_rate", "suffixes", "training_keys"}
# Files whose content is compared as records, or that hold only measurements and progress of the server.
RECORDS = {"catalog.sqlite", decision_records.FILE, "run.sqlite", "acceleration.sqlite", "evaluation-jobs.sqlite",
           shown.FILE}


def _keeps(row):
    """Whether the file is compared as a file. A lock that the server makes when it first needs one keeps nothing (one
    byte where the system locks bytes): it refused the approval of a card that was made just before."""
    name, size, _ = row
    name = name.rsplit("/", 1)[-1]
    return re.sub("-(wal|shm|journal)$", "", name) not in RECORDS and not (name.endswith(".lock") and size <= 1)


def inventory(project):
    """Every file that the removal deletes, as ``(path in the project folder, size, time of the last change)``. The
    deletion counts its bytes from this list, and the card its kept originals. Links are not followed."""
    root = Path(project["project_dir"])
    rows = []
    for folder, _, names in os.walk(root, onerror=_unreadable):
        for name in names:
            path = Path(folder, name)
            info = path.lstat()
            if stat.S_ISREG(info.st_mode):
                rows.append((path.relative_to(root).as_posix(), info.st_size, info.st_mtime_ns))
    return sorted(rows)


def _unreadable(exc):
    raise exc


def _digest(rows):
    digest = hashlib.sha256()
    for row in rows:
        digest.update(json.dumps(row, default=repr).encode())
    return digest.hexdigest()


def _catalogue(db):
    """The state by the parts of an approval, then every other table of the catalogue, one made later included."""
    state = dict(photo_pages.metadata(db)[0], photos=photo_pages.records(db, "photos"),
                 jobs=photo_pages.records(db, "jobs"))
    yield approval_revision.parts(state)
    for name, in db.execute("""select name from sqlite_master where type='table' and name not like 'sqlite!_%' escape '!'
                               order by name""").fetchall():
        if name not in PROGRESS | {"photos", "jobs", "meta", "parts"}:
            for row in db.execute(f'select * from "{name}" order by rowid'):
                yield name, *row


def _stored(project):
    """What the project folder keeps besides inspections and decisions. The digests notice a change to any part of it,
    whichever table or file it is kept in."""
    with photo_pages.arranged_connection(project) as db:
        excluded = db.execute("select count(*) from excluded_photos").fetchone()[0]
        snapshots = db.execute("select count(*) from snapshots").fetchone()[0]
        photos = db.execute("select count(*) from photos").fetchone()[0]
        models = sum(job.get("kind") == "training" and job.get("last_state") == "done" and not job.get("deletedAt")
                     for job in photo_pages.records(db, "jobs").values())
        listed = {row[0] for row in db.execute(
            "select digest from photos union select json_extract(body,'$.sha256') from excluded_photos")}
        stored = _digest(_catalogue(db))
    files = inventory(project)
    originals = (store.v2_dir(project) / "originals").relative_to(project["project_dir"]).as_posix() + "/"
    # Originals that a model's training record still holds after their photo left the list.
    kept = {name.rsplit("/", 1)[1] for name, _, _ in files if name.startswith(originals)} - listed
    return dict(photos=photos, excluded=excluded, models=models, snapshots=snapshots, trainingOriginals=len(kept),
                stored=stored, files=_digest(filter(_keeps, files)))


@contextmanager
def _read(project, *, preview):
    directory = store.v2_dir(project)
    connect = decision_records.preview_connection if preview else decision_records.connection
    with connect(directory) as db:
        db.execute("begin" if preview else "begin immediate")
        manifest = json.loads((directory.parent / "project.json").read_text(encoding="utf-8"))
        if not isinstance(manifest, dict):
            raise ValueError
        name = manifest.get("name")
        if manifest.get("id") != project["id"] or not isinstance(name, str) or not name.strip():
            raise ValueError
        # Detect in-place corrections too. Stream the existing ledger without installing triggers.
        digest = hashlib.sha256()
        decisions = 0
        for row in db.execute("select id, at, body from mes.decisions order by id"):
            digest.update(json.dumps(row).encode())
            decisions += 1
        for table in ("hook", "mail_route"):
            if db.execute("select 1 from mes.sqlite_master where name=?", (table,)).fetchone():
                digest.update(_digest(db.execute(f"select * from mes.{table} order by rowid")).encode())
        yield Review(project["id"], name, _runs(directory), decisions, digest.hexdigest(),
                     decision_records.queue_state(db), decision_records.queue_state(db, mail=True), **_stored(project))


def preview(project):
    """Caller has checked manage permission and holds the same project lock as deletion."""
    try:
        with _read(project, preview=True) as review:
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
        with _read(project, preview=False) as current:
            if current != expected:
                raise ApiV2Error(412, "revision_changed", CHANGED)
            checked = True
            yield
    except (OSError, ValueError, sqlite3.Error) as exc:
        if checked or storage_full(exc, project["project_dir"]):
            raise
        raise ApiV2Error(412, "revision_changed", CHANGED) from None
