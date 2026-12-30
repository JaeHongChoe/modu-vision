"""Bind approved project removal to the inspection and delivery records outside project state."""

import hashlib
import json
import logging
import os
import re
import sqlite3
import stat
from contextlib import ExitStack, closing, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path

from . import approval_revision, decision_records, drift_gate, ledger_mark, photo_pages, shown, store
from .errors import ApiV2Error, storage_full

_log = logging.getLogger(__name__)
CHANGED = "확인한 뒤 프로젝트나 검사·결정 기록 또는 전송 대기가 바뀌어 삭제하지 않았습니다. 최신 내용을 확인한 뒤 다시 요청하십시오."
UNAVAILABLE = "삭제할 자료의 범위를 확인할 수 없습니다. 프로젝트와 결정 기록을 확인하고 관리자에게 문의하십시오."


@dataclass(frozen=True)
class Review:
    project_id: str
    name: str
    runs: tuple
    decisions: int | None
    version: str
    recovered: frozenset[bytes]
    webhook: tuple
    mail: tuple
    corrections: decision_records.CorrectionLoss
    second_checks: int | None   # decisions that wait for a second person
    undecided: int | None       # rechecks nobody has decided
    photos: int
    excluded: int
    models: int
    snapshots: int
    trainingOriginals: int
    stored: str
    files: str

    def accepts(self, current):
        if self == current:
            return True
        # The index filler may discover a damaged decision after the card. A
        # reconstruction from an unchanged inspection can resolve unknown work.
        # The original bytes, every previously recovered row and the correction
        # loss itself must still match. Never excuse an amendment to a known row.
        if self.corrections.count is not None or not self.recovered < current.recovered:
            return False
        expected = replace(self, recovered=current.recovered)
        if self.second_checks is None and self.undecided is None:
            expected = replace(expected, second_checks=current.second_checks, undecided=current.undecided)
        return expected == current

    def counts(self):
        return dict(photos=self.photos, excluded=self.excluded, models=self.models, snapshots=self.snapshots,
                    inspections=len(self.runs), decisions=self.decisions,
                    trainingOriginals=self.trainingOriginals,
                    pending=self.webhook[0] + self.mail[0] if self.webhook else None,
                    failed=self.webhook[1] + self.mail[1] if self.webhook else None,
                    secondChecks=self.second_checks, undecided=self.undecided, **self.corrections.fields())


RECORD = "deleted-projects.jsonl"   # beside the projects, so it stays when one of them is deleted


def _open_work(project, db):
    """``(decisions waiting for a second person, rechecks nobody has decided)`` that go with the project. A stored pass
    that is none now (``pass_stops``) is a re-check here as in every list. ``db`` has the decision ledger attached."""
    from . import inspection, pass_stops, stored_values
    directory, state = store.v2_dir(project), store.metadata(project)[0]
    waiting, undecided = db.execute(f"""
        select count(case when json_extract(body,'$.lineSecondCheck.state')='pending' then 1 end),
               count(case when {stored_values.verdict_sql()}='재검'
                     and coalesce(json_extract(body,'$.lineSecondCheck.state'),'')!='pending' then 1 end)
        from mes.decisions where json_extract(body,'$.source')='api'""").fetchone()
    gone, stops, modes = inspection.deleted_run_ids(state), pass_stops.Stops(project, state, db), {}
    # What nobody has to answer any more, a reject that is not a person's, is not read.
    for did, body in db.execute(f"""
            select id, cast(body as blob) from mes.decisions where json_extract(body,'$.source')!='api'
            and ({stored_values.verdict_sql()}!='불합격' or json_extract(body,'$.humanVerdict') is not null)
            union all select id, cast(body as blob) from mes.decisions where json_extract(body,'$.source')='api'
            and {stored_values.verdict_sql()}='합격'"""):
        row = json.loads(body)
        row["verdict"] = stored_values.verdict(row.get("verdict"))
        line = row["source"] == "api"
        if not line and did.rpartition("-")[0] in gone:
            continue
        decision_records.restore_sorting(row, directory, modes)
        if row.get("verdict") == "재검":
            undecided += 1
        elif (not line and row.get("humanVerdict") and not decision_records.unmatched(row, state)
              and decision_records.awaits_second(row, state)):
            waiting += 1   # what its own record does not support waits for a new decision, not for a second person
        elif row.get("verdict") == "합격" and not row.get("sorting") and (
                decision_records.pass_held(row, state) is not None or stops.reason(row, counting=True)):
            undecided += 1
    return waiting, undecided


def open_work(project):
    """``_open_work`` for a deletion that was not reviewed first. None: the records cannot be read."""
    directory = store.v2_dir(project)
    try:
        if not (directory / decision_records.FILE).is_file():
            return None if ledger_mark.expected(project, directory, (directory / "inspections").glob("[!.]*")) else (0, 0)
        with decision_records.preview_connection(directory, removal=True) as db:
            return _open_work(project, db)
    except decision_records.REMOVAL_ERRORS:
        return None


def ending_holds(project, state, run=None, ledger=None):
    """Only name-only rejects lose their last protection with a run. Known pictures survive in deleted_words."""
    from . import carried, inspection, pass_stops, verdicts

    def read(db):
        deleted = inspection.deleted_run_ids(state)
        unknown = pass_stops.unlinked_holds(db, deleted)
        linked = set()
        names = set()
        for jid, pid, pixels, name in db.execute(
                "select run,pid,pixels,name from mes.photo_decisions where decision='NG' and sorting=0 "
                "and (? is null or run=?)", (run, run)):
            if jid in deleted or (jid, pid) in unknown:
                continue
            if pixels:
                if run is None:
                    linked.add((jid, pid))
            elif name:
                names.add(name)

        def holds(name, gone):
            return verdicts.against_pass(carried.standing(
                db, None, name, trial=False, sorting=False, deleted=gone, state=state))

        ended = sum(holds(name, deleted) and (run is None or not holds(name, deleted | {run})) for name in names)
        if run is None:
            for jid, pid, pixels, person in db.execute(
                    "select run,pid,pixels,person from mes.deleted_words where opinion='NG'"):
                if (jid in deleted or '#' in jid) and person in carried.rejecters(db, pixels, deleted, state):
                    linked.add((jid, pid))
            linked.update((None, key) for key, in db.execute("select id from mes.line_words where word='reject'"))
        return dict(unidentified=sum(run is None or jid == run for jid, _ in unknown),
                    fileNames=ended, pictures=len(linked))

    try:
        if ledger is not None:
            return read(ledger)
        with decision_records.preview_connection(store.v2_dir(project), removal=True) as db:
            db.execute("begin")
            return read(db)
    except decision_records.REMOVAL_ERRORS:
        return None   # unavailable counts must not prevent removal


def write_record(root, project, actor, removed, work, holds=None, request=None):
    """What a deletion took with it, where the installation keeps it: one line of JSON for each deleted project. ``request``:
    the number of the request that made it (``made_and_deleted``)."""
    line = json.dumps(dict(at=datetime.now(timezone.utc).isoformat(), project=project["id"], name=project["name"],
                           by=actor, endedRejectHolds=holds, photos=removed["photos"], models=removed["models"],
                           secondChecks=work[0] if work else None, undecided=work[1] if work else None,
                           undeliveredCorrections=removed.get("undeliveredCorrections"),
                           correctionIds=removed.get("correctionIds", []), correctionMessage=removed.get("correctionMessage", ""),
                           **({"request": request} if request else {})),
                      ensure_ascii=False)
    try:
        with open(Path(root) / RECORD, "a", encoding="utf-8") as stream:
            stream.write(line + "\n")
    except OSError:
        _log.exception("The deletion of a project could not be recorded: %s", line)


def made_and_deleted(root, number, registry=None):
    """Whether this request made a project that was deleted since: by the receipt in the registry of the projects, by the
    record of the deletions, or by a folder whose deletion was cut off before it was recorded.

    The project of a request has the first letters of its number as its id. So a line that names this id and no request,
    of an earlier version or cut off, is taken for its deletion: nothing is made then, and another press has another number."""
    if registry is not None and registry.was_deleted(number):
        return True
    try:
        with open(Path(root) / RECORD, encoding="utf-8", errors="replace") as stream:
            for line in stream:
                if number[:8] not in line:
                    continue
                try:
                    row = json.loads(line)
                    if row.get("request", number) == number and (row.get("project") == number[:8] or "request" in row):
                        return True
                except (ValueError, AttributeError):
                    if f'"project": "{number[:8]}"' in line or number in line:
                        return True   # a line that was cut off
    except FileNotFoundError:
        pass
    for folder in Path(root).glob(".deleted-*"):
        path = folder / "v2" / "catalog.sqlite"
        if not path.is_file():
            continue   # half removed: its line was written before that
        try:
            with closing(sqlite3.connect(path)) as db:
                if db.execute("SELECT 1 FROM meta WHERE json_extract(body,'$.creationReceipt.requestDigest')=?",
                              (number,)).fetchone():
                    return True
        except sqlite3.Error:
            continue
    return False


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
            try:
                info = (Path(entry.path) / "run.sqlite").lstat()
            except FileNotFoundError:
                rows.append((entry.name, None))
                continue
            if not stat.S_ISREG(info.st_mode):
                raise ValueError
            rows.append((entry.name, info.st_dev, info.st_ino, info.st_mtime_ns))
    return tuple(sorted(rows))


# Progress of work that the server does by itself. Nothing in them is a person's.
PROGRESS = {"original_transfer", "transfer_rate", "suffixes", "training_keys"}
# Files whose content is compared as records, or that hold only measurements and progress of the server. The receipt of
# the decision ledger (``ledger_mark``) is written when the ledger is next opened for writing, here by the deletion itself.
# The change watch writes its last look every few seconds, and the pixels of inspected photos are read behind their answers.
RECORDS = {"catalog.sqlite", decision_records.FILE, "run.sqlite", "intake.sqlite", "acceleration.sqlite", "evaluation-jobs.sqlite",
           shown.FILE, ledger_mark.FILE, drift_gate.FILE, "photo-pixels.sqlite"}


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


def _decision_rows(db, corrections, recovered):
    """Bind an unknown receipt to the bytes kept by record_recovery.set_aside.
    Fingerprint a rebuilt row separately, so the next edit remains visible."""
    if corrections.count is not None:
        yield from db.execute("select id, at, cast(body as blob) from mes.decisions order by id")
        return
    for did, at, body, prior, original in db.execute("""
            select d.id,d.at,cast(d.body as blob),x.at,cast(x.body as blob)
            from mes.decisions d left join mes.notice_pass_due p on p.id=d.id
            left join mes.damaged_decisions x on x.id=p.id and x.run is not null and x.restored is not null
            order by d.id"""):
        if original is not None:
            recovered.add(hashlib.sha256(json.dumps((did, at, body), default=repr).encode()).digest())
            yield did, prior, original
        else:
            yield did, at, body


@contextmanager
def _read(project, *, preview):
    directory = store.v2_dir(project)
    manifest = json.loads((directory.parent / "project.json").read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError
    name = manifest.get("name")
    if manifest.get("id") != project["id"] or not isinstance(name, str) or not name.strip():
        raise ValueError
    state = store.metadata(project)[0]
    runs = _runs(directory)
    path = directory / decision_records.FILE
    preview = preview or not path.is_file()
    connect = decision_records.preview_connection(directory, removal=True) if preview else decision_records.connection(directory)
    with ExitStack() as stack:
        try:
            db = stack.enter_context(connect)
            db.execute("begin" if preview else "begin immediate")
            corrections = decision_records.corrections_on_removal(project, state, db=db)
            if corrections.receiver is None:
                raise ValueError("ledger unavailable")
            # Detect in-place corrections too. Stream the existing ledger without installing triggers.
            digest = hashlib.sha256()
            decisions = 0
            recovered = set()
            for row in _decision_rows(db, corrections, recovered):
                digest.update(json.dumps(row, default=repr).encode())
                decisions += 1
            for table in ("hook", "mail_route"):
                if db.execute("select 1 from mes.sqlite_master where name=?", (table,)).fetchone():
                    digest.update(_digest(db.execute(f"select * from mes.{table} order by rowid")).encode())
            version = digest.hexdigest()
            webhook = decision_records.queue_state(db)
            mail = decision_records.queue_state(db, mail=True)
            try:
                work = _open_work(project, db)
            except decision_records.REMOVAL_ERRORS:
                work = (None, None)
        except decision_records.REMOVAL_ERRORS:
            # A broken ledger must not masquerade as an empty one. Bind the card to
            # the files themselves until the ledger is readable again.
            corrections = decision_records.corrections_on_removal(project, state)
            if corrections.receiver is not None:
                raise
            decisions, webhook, mail, work, recovered = None, (), (), (None, None), set()
            version = _digest((f.name, f.stat().st_ino, f.stat().st_size, f.stat().st_mtime_ns)
                              for f in sorted(directory.glob(path.name + "*")) if not f.is_symlink())
        yield Review(project["id"], name, runs, decisions, version, frozenset(recovered), webhook, mail,
                     corrections, *work, **_stored(project))


def preview(project):
    """Caller has checked manage permission and holds the same project lock as deletion."""
    try:
        with _read(project, preview=True) as review:
            return review
    except (OSError, ValueError, sqlite3.Error) as exc:
        if storage_full(exc, project["project_dir"]):
            raise
        raise ApiV2Error(422, "removal_unavailable", UNAVAILABLE) from None


def after_settlement(project, review):
    """Allow only the inspection and ledger changes of the approved comparison and sender.
    The catalogue, files, mail and project identity remain bound to the original card."""
    now = preview(project)
    reviewed_removal.set(replace(review, runs=now.runs, version=now.version, recovered=now.recovered, webhook=now.webhook,
                                 second_checks=now.second_checks, undecided=now.undecided, corrections=now.corrections))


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
            if not expected.accepts(current):
                raise ApiV2Error(412, "revision_changed", CHANGED)
            checked = True
            yield
    except (OSError, ValueError, sqlite3.Error) as exc:
        if checked or storage_full(exc, project["project_dir"]):
            raise
        raise ApiV2Error(422, "removal_unavailable", UNAVAILABLE) from exc


def summary(project, state, corrections=None):
    from backend.api import routes_project
    name = routes_project._load_project(Path(project["project_dir"]))["name"]
    models = sum(1 for job in state["jobs"].values() if job["kind"] == "training"
                 and job.get("last_state") == "done" and not job.get("deletedAt"))
    with photo_pages.arranged_connection(project) as db:
        excluded = db.execute("select count(*) from excluded_photos").fetchone()[0]
    corrections = corrections or decision_records.corrections_on_removal(project, state)
    return dict(name=name, photos=len(state["photos"]), excluded=excluded, models=models,
                holds=ending_holds(project, state), **corrections.fields())
