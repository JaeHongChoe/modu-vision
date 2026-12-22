"""Bind approved project removal to the inspection and delivery records outside project state."""

import hashlib
import json
import logging
import os
import re
import sqlite3
import stat
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import decision_records, photo_pages, store
from .errors import ApiV2Error, storage_full

_log = logging.getLogger(__name__)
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
    second_checks: int   # decisions that wait for a second person
    undecided: int       # rechecks nobody has decided
    photos: int
    excluded: int
    models: int
    snapshots: int
    stored: str

    def counts(self):
        return dict(photos=self.photos, excluded=self.excluded, models=self.models, snapshots=self.snapshots,
                    inspections=len(self.runs), decisions=self.decisions,
                    pending=self.webhook[0] + self.mail[0], failed=self.webhook[1] + self.mail[1],
                    secondChecks=self.second_checks, undecided=self.undecided)


RECORD = "deleted-projects.jsonl"   # beside the projects, so it stays when one of them is deleted


def _open_work(db, state):
    """``(decisions waiting for a second person, rechecks nobody has decided)`` that go with the project."""
    from . import inspection, review_claims
    waiting, undecided = db.execute("""
        select count(case when json_extract(body,'$.lineSecondCheck.state')='pending' then 1 end),
               count(case when json_extract(body,'$.verdict')='재검'
                     and coalesce(json_extract(body,'$.lineSecondCheck.state'),'')!='pending' then 1 end)
        from mes.decisions where json_extract(body,'$.source')='api'""").fetchone()
    percent, results = state.get("secondCheckPercent", 0), state.get("reviewResults", {})
    gone = inspection.deleted_run_ids(state)
    for did, verdict, human, latest in db.execute("""
            select id, json_extract(body,'$.verdict'), json_extract(body,'$.humanVerdict'),
                   case when json_type(body,'$.overrideHistory[#-1]')='object'
                        then json_extract(body,'$.overrideHistory[#-1]') end
            from mes.decisions where json_extract(body,'$.source')!='api'"""):
        if did.rpartition("-")[0] in gone:
            continue
        event = json.loads(latest) if latest else {}
        if verdict == "재검":
            undecided += 1
        elif (percent and event.get("event") == "decision" and not event.get("closureReason") and event.get("actor")
                and event.get("decision") == human and type(event.get("revision")) is int and event["revision"] > 0):
            key = review_claims.second_key("inspection", did, event["revision"], percent)
            waiting += int(key is not None and f"second/{key}" not in results)
    return waiting, undecided


def open_work(project):
    """``_open_work`` for a deletion that was not reviewed first. None: the records cannot be read."""
    directory = store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        return 0, 0
    try:
        with decision_records.preview_connection(directory) as db:
            return _open_work(db, store.metadata(project)[0])
    except (OSError, ValueError, sqlite3.Error):
        return None


def write_record(root, project, actor, removed, work):
    """What a deletion took with it, where the installation keeps it: one line of JSON for each deleted project."""
    line = json.dumps(dict(at=datetime.now(timezone.utc).isoformat(), project=project["id"], name=project["name"],
                           by=actor, photos=removed["photos"], models=removed["models"],
                           secondChecks=work[0] if work else None, undecided=work[1] if work else None),
                      ensure_ascii=False)
    try:
        with open(Path(root) / RECORD, "a", encoding="utf-8") as stream:
            stream.write(line + "\n")
    except OSError:
        _log.exception("The deletion of a project could not be recorded: %s", line)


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


def _stored(project):
    """What the catalogue keeps: the photos, the excluded ones that could still be restored, models of every kind
    and snapshots. The digest notices an excluded photo exchanged for another."""
    with photo_pages.preview_connection(project) as db:
        excluded = [row[0] for row in db.execute("select id from excluded_photos order by id")]
        snapshots = [row[0] for row in db.execute("select id from snapshots order by id")]
        photos = db.execute("select count(*) from photos").fetchone()[0]
        models = sum(job.get("kind") == "training" and job.get("last_state") == "done" and not job.get("deletedAt")
                     for job in photo_pages.records(db, "jobs").values())
    return dict(photos=photos, excluded=len(excluded), models=models, snapshots=len(snapshots),
                stored=hashlib.sha256(json.dumps([excluded, snapshots]).encode()).hexdigest())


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
        yield Review(project["id"], name, _runs(directory), decisions, digest.hexdigest(),
                     decision_records.queue_state(db), decision_records.queue_state(db, mail=True),
                     *_open_work(db, store.metadata(project)[0]), **_stored(project))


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
