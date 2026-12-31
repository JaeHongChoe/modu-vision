"""Bind approved project removal to the inspection and delivery records outside project state."""

import hashlib
import json
import logging
import os
import re
import sqlite3
import stat
import threading
from collections import OrderedDict
from contextlib import ExitStack, closing, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path

from . import approval_revision, at_rest, decision_records, drift_gate, ledger_mark, photo_pages, shown, store
from .errors import ApiV2Error, storage_full

_log = logging.getLogger(__name__)
CHANGED = "확인한 뒤 프로젝트나 검사·결정 기록 또는 전송 대기가 바뀌어 삭제하지 않았습니다. 최신 내용을 확인한 뒤 다시 요청하십시오."
UNAVAILABLE = "삭제할 자료의 범위를 확인할 수 없습니다. 프로젝트와 결정 기록을 확인하고 관리자에게 문의하십시오."


# A digest alone cannot tell how many names were added. Keep recent sets
# only for the refusal sentence, never as authority to delete. After a restart
# the page can still compare its own complete list with the new dialog.
_recent_names = OrderedDict()
_names_lock = threading.Lock()


def remember_names(project, shown):
    if identity := shown.get("correctionSet"):
        keys = frozenset(shown.get("allCorrectionIds") or shown["correctionIds"]).union(shown.get("unverifiedDecisionIds", ()))
        with _names_lock:
            _recent_names[project["id"], identity] = keys
            while len(_recent_names) > 64 or sum(map(len, _recent_names.values())) > 100_000:
                _recent_names.popitem(last=False)


def additions(before, current):
    keys = {key for key, _ in current.revisions}
    if before is not None and (added := len(keys - before)):
        return f" 확인 창을 연 뒤 확인할 판정이 {added:,}건 추가되었습니다. 이 프로젝트의 검사를 잠시 중지하고 삭제 확인 창을 다시 여십시오."
    return ""


def page_change(project, expected_holds, current):
    try:
        holds = json.loads(expected_holds) if expected_holds else {}
        identity = holds.get("correctionSet") if isinstance(holds, dict) else None
        with _names_lock:
            before = _recent_names.get((project["id"], identity)) if identity else set()
    except (ValueError, TypeError, RecursionError):
        before = None
    message = additions(before, current)
    if not message and before is None:
        message = " 이 프로젝트의 검사를 잠시 중지하고 삭제 확인 창을 다시 여십시오."
    return "삭제할 자료가 바뀌었습니다." + (message or " 수량을 다시 확인하십시오.")


def accepts_count(shown, current):
    """Only the same or less loss was approved. Unknown can resolve to zero."""
    return (shown is None or type(shown) is int and shown >= 0) and (
        current == shown or current is not None and current <= (shown or 0))


def accepts_counts(shown, current):
    return all(accepts_count(shown[key], current[key]) for key in ("undeliveredCorrections", "secondChecks", "undecided"))


def accepts_statements(shown, current):
    if not accepts_counts(shown, current):
        return False
    return (shown["correctionIds"] == current["correctionIds"]
            and shown.get("correctionSet") == current.get("correctionSet"))


def statement_text(values):
    parts = []
    for key, label, unit in (("undeliveredCorrections", "미전송 정정 통보", "건"),
                             ("secondChecks", "두 번째 확인 대기", "장"), ("undecided", "판정하지 않은 재검", "장")):
        value = values[key]
        parts.append(f"{label} 건수는 확인하지 못했습니다." if value is None else f"{label} {value:,}{unit}입니다.")
    return " ".join(parts)


def statements(corrections, work):
    waiting, undecided = work or (None, None)
    result = dict(secondChecks=waiting, undecided=undecided, **corrections.fields(preview=True))
    if corrections.revisions:
        result["correctionSet"] = corrections.identity
    return result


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
        if approval_revision.delivered(self.webhook, current.webhook):
            current = replace(current, webhook=self.webhook)
        if approval_revision.delivered(self.mail, current.mail):
            current = replace(current, mail=self.mail)
        if not accepts_statements(self.counts(), current.counts()):
            return False
        # A recovery must have the same original bytes and agree with the inspection.
        # Every row already restored when the card was shown must still be present unchanged.
        if not self.recovered <= current.recovered:
            return False
        return replace(self, recovered=current.recovered, corrections=current.corrections,
                       second_checks=current.second_checks, undecided=current.undecided) == current

    def counts(self):
        loss = statements(self.corrections, (self.second_checks, self.undecided))
        if not self.webhook and not loss["correctionMessage"]:
            loss["correctionMessage"] = "통보·메일 전송 대기 건수와 실패 건수를 확인할 수 없습니다."
        return dict(photos=self.photos, excluded=self.excluded, models=self.models, snapshots=self.snapshots,
                    inspections=len(self.runs), decisions=self.decisions,
                    trainingOriginals=self.trainingOriginals,
                    pending=self.webhook[0] + self.mail[0] if self.webhook else None,
                    failed=self.webhook[1] + self.mail[1] if self.webhook else None,
                    **loss)


RECORD = "deleted-projects.jsonl"   # beside the projects, so it stays when one of them is deleted


def _batches(db, columns, joins=""):
    """Release each SQLite cursor before decoding rows. Do not pin a writer
    behind a preview or chase a growing line beyond the original last id."""
    last = db.execute("select max(id) from mes.decisions").fetchone()[0]
    after = None
    while last is not None:
        lower = "" if after is None else "d.id > ? and "
        rows = db.execute(f"select d.id,{columns} from mes.decisions d {joins} "
                          f"where {lower}d.id <= ? order by d.id limit 256",
                          (last,) if after is None else (after, last)).fetchall()
        if not rows:
            break
        yield rows
        after = rows[-1][0]
        if after == last:
            break


def _open_work(project, db):
    """``(decisions waiting for a second person, rechecks nobody has decided)`` that go with the project. A stored pass
    that is none now (``pass_stops``) is a re-check here as in every list. ``db`` has the decision ledger attached."""
    from . import carried, inspection, pass_stops, read_form, stored_values
    if carried.comparison_failed(project):
        return None, None
    directory, state = store.v2_dir(project), store.metadata(project)[0]
    waiting = undecided = 0
    gone, stops, modes = inspection.deleted_run_ids(state), pass_stops.Stops(project, state, db), {}
    # Read the body once for both counters. A migration preview uses JSON
    # null for unreadable text. Do not count it as no work.
    with read_form.reading():
        for batch in _batches(db, "cast(d.body as blob)"):
            with stops.originals():
                for did, body in batch:
                    row = json.loads(body)
                    if not isinstance(row, dict):
                        return None, None
                    row["verdict"] = stored_values.verdict(row.get("verdict"))
                    line = row.get("source") == "api"
                    if line:
                        check = row.get("lineSecondCheck")
                        if isinstance(check, dict) and check.get("state") == "pending":
                            waiting += 1
                        elif row["verdict"] == "재검":
                            undecided += 1
                        if row["verdict"] != "합격":
                            continue
                    elif row["verdict"] == "불합격" and row.get("humanVerdict") is None:
                        continue
                    if not line and did.rpartition("-")[0] in gone:
                        continue
                    decision_records.restore_sorting(row, directory, modes, check_inspection=stops.ask_inspection)
                    if row.get("verdict") == "재검":
                        undecided += 1
                    elif (not line and row.get("humanVerdict") and not decision_records.unmatched(row, state)
                          and decision_records.awaits_second(row, state)):
                        waiting += 1   # what its own record does not support waits for a new decision, not for a second person
                    elif row.get("verdict") == "합격" and not row.get("sorting") and (
                            decision_records.pass_held(row, state) is not None or stops.reason(row)):
                        undecided += 1
    return waiting, undecided


_work = ContextVar("removal_work", default=None)


@contextmanager
def counting_work(project):
    """Share only the work counts, only within this locked approval. Observe
    commits by settlement without holding a SQLite read transaction open."""
    path = store.v2_dir(project) / decision_records.FILE
    with ExitStack() as stack:
        watch = None
        if path.is_file():
            try:
                watch = stack.enter_context(closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)))
            except sqlite3.Error:
                pass
        token = _work.set((path, watch, {}))
        try:
            yield
        finally:
            _work.reset(token)


def _generation(project, path, watch):
    try:
        info = path.stat()
        return (info.st_dev, info.st_ino, info.st_mtime_ns, info.st_size,
                watch.execute("pragma data_version").fetchone()[0], _runs(path.parent))
    except (OSError, ValueError, sqlite3.Error):
        return None


def open_work(project, db=None):
    scope = _work.get()
    if not scope or scope[1] is None or scope[0].parent != store.v2_dir(project):
        return _count_work(project, db)
    path, watch, cache = scope
    before = _generation(project, path, watch)
    if before is not None and before in cache:
        return cache[before]
    result = _count_work(project, db)
    if before is not None and result and None not in result and before == _generation(project, path, watch):
        cache[before] = result
    return result


def _count_work(project, db=None):
    """Use the same test of the records on both routes, including a missing ledger."""
    directory = store.v2_dir(project)
    try:
        if not (directory / decision_records.FILE).is_file():
            return None if ledger_mark.expected(project, directory, (directory / "inspections").glob("[!.]*")) else (0, 0)
        if db is not None:
            return _open_work(project, db)
        with decision_records.preview_connection(directory, removal=True) as ledger:
            return _open_work(project, ledger)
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
                           unreadableParts=removed.get("unreadableParts", []),
                           undeliveredCorrections=removed.get("undeliveredCorrections"),
                           correctionIds=removed.get("correctionIds", []), correctionMessage=removed.get("correctionMessage", ""),
                           **({"unverifiedDecisionIds": removed["unverifiedDecisionIds"]} if removed.get("unverifiedDecisionIds") else {}),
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
            rows.append((entry.name, at_rest.store_mark(Path(entry.path) / "run.sqlite")))
    return tuple(sorted(rows))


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
        if name not in approval_revision.PROGRESS | {"photos", "jobs", "meta", "parts"}:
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


def _from_inspection(project, run, pid, at, body):
    """Never excuse a subsequent edit as a reconstruction. Derive the complete row as carried._records does."""
    from . import inspection
    directory = store.v2_dir(project)
    root = directory / "inspections" / run
    try:
        if not re.fullmatch("[a-f0-9]{32}", run):
            return False
        with closing(sqlite3.connect((root / "run.sqlite").as_uri() + "?mode=ro", uri=True, timeout=0)) as db:
            db.row_factory = sqlite3.Row
            db.execute("attach database ? as mes", ((directory / decision_records.FILE).as_uri() + "?mode=ro",))
            spec = json.loads(db.execute("select spec from main.run").fetchone()[0])
            record = decision_records.derive(db, root, project["id"], inspection.photo_recipe(db, spec, pid), pid)
            record["reasonDetails"] = decision_records.reason_details(
                record.get("reasons", []), record.get("fieldAssignment"), record)
            return record["time"] == at and json.loads(body) == record
    except decision_records.REMOVAL_ERRORS:
        return False


def _decision_rows(db, corrections, recovered, project):
    """Bind an unknown receipt to the bytes kept by record_recovery.set_aside.
    Fingerprint a rebuilt row separately, so the next edit remains visible."""
    if corrections.count is not None:
        for batch in _batches(db, "d.at, cast(d.body as blob)"):
            yield from batch
        return
    for batch in _batches(db, "d.at,cast(d.body as blob),x.at,cast(x.body as blob),x.run,x.pid",
                          """left join mes.notice_pass_due p on p.id=d.id
                             left join mes.damaged_decisions x on x.id=p.id and x.run is not null and x.restored is not null"""):
        for did, at, body, prior, original, run, pid in batch:
            if original is not None and _from_inspection(project, run, pid, at, body):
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
    with ExitStack() as stack:
        try:
            db = stack.enter_context(decision_records.preview_connection(directory, removal=True))
            if not preview:
                db.execute("begin")
            corrections = decision_records.corrections_on_removal(project, state, db=db)
            if corrections.receiver is None:
                raise ValueError("ledger unavailable")
            # Detect in-place corrections too. Stream the existing ledger without installing triggers.
            digest = hashlib.sha256()
            decisions = 0
            recovered = set()
            for row in _decision_rows(db, corrections, recovered, project):
                digest.update(json.dumps(row, default=repr).encode())
                decisions += 1
            for table in ("hook", "mail_route"):
                if db.execute("select 1 from mes.sqlite_master where name=?", (table,)).fetchone():
                    try:
                        digest.update(_digest(db.execute(f"select * from mes.{table} order by rowid")).encode())
                    except decision_records.REMOVAL_ERRORS:
                        digest.update(table.encode())
            version = digest.hexdigest()
            try:
                webhook = approval_revision.deliveries(db)
                mail = approval_revision.deliveries(db, mail=True)
            except decision_records.REMOVAL_ERRORS:
                webhook, mail = (), ()
            work = open_work(project, db) or (None, None)
        except decision_records.REMOVAL_ERRORS:
            # A broken ledger must not masquerade as an empty one. Bind the card to
            # the files themselves until the ledger is readable again.
            corrections = decision_records.corrections_on_removal(project, state)
            decisions, webhook, mail, recovered = None, (), (), set()
            work = open_work(project) or (None, None)
            version = _digest((f.name, f.stat().st_ino, f.stat().st_size, f.stat().st_mtime_ns)
                              for f in sorted(directory.glob(path.name + "*")) if not f.is_symlink() and not f.name.endswith("-shm"))
        yield Review(project["id"], name, runs, decisions, version, frozenset(recovered), webhook, mail,
                     corrections, *work, **_stored(project))


def preview(project):
    """The caller checks manage permission. Approval repeats this read under the project lock."""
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
    # Reserve the original ledger through the atomic rename, without migrating it.
    # A corrupt file that cannot even be opened is still bound by the project lock.
    checked = False
    try:
        with ExitStack() as stack:
            path = store.v2_dir(project) / decision_records.FILE
            if path.is_file():
                try:
                    raw = stack.enter_context(closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)))
                    raw.execute("begin immediate")
                except sqlite3.DatabaseError as exc:
                    if getattr(exc, "sqlite_errorcode", None) in (sqlite3.SQLITE_LOCKED, sqlite3.SQLITE_BUSY):
                        from .errors import record_in_use
                        raise record_in_use() from exc
                    if storage_full(exc, project["project_dir"]):
                        raise
            current = stack.enter_context(_read(project, preview=False)) if expected is not None else None
            if expected is not None and not expected.accepts(current):
                raise ApiV2Error(412, "revision_changed", CHANGED, details=current.counts())
            checked = True
            yield current
    except (OSError, ValueError, sqlite3.Error) as exc:
        if checked or storage_full(exc, project["project_dir"]):
            raise
        raise ApiV2Error(422, "removal_unavailable", UNAVAILABLE) from exc


def summary(project, state, corrections=None, *, review=None):
    from backend.api import routes_project
    name = routes_project._load_project(Path(project["project_dir"]))["name"]
    models = sum(1 for job in state["jobs"].values() if job["kind"] == "training"
                 and job.get("last_state") == "done" and not job.get("deletedAt"))
    with photo_pages.arranged_connection(project) as db:
        excluded = db.execute("select count(*) from excluded_photos").fetchone()[0]
    corrections = corrections or decision_records.corrections_on_removal(project, state)
    work = (review.second_checks, review.undecided) if review else open_work(project) or (None, None)
    holds = ending_holds(project, state)
    # Older pages echo the complete holds object, even when they do not yet name the work counts.
    if corrections.revisions:
        if holds is None:
            holds = dict(unidentified=None, fileNames=None, pictures=None)
        holds["correctionSet"] = corrections.identity
    if holds is not None:
        holds.update(secondChecks=work[0], undecided=work[1])
    return dict(name=name, photos=len(state["photos"]), excluded=excluded, models=models,
                holds=holds, **statements(corrections, work))


def check_summary(shown, expected_holds, expected_corrections, expected_ids):
    """Compare the numbers from the dialog, including an explicit null for an unreadable count."""
    expected = dict(shown)
    if expected_corrections is not None or expected_ids is not None or expected_holds is not None:
        expected.pop("correctionSet", None)
    try:
        if expected_corrections is not None:
            expected["undeliveredCorrections"] = json.loads(expected_corrections)
        if expected_ids is not None:
            expected["correctionIds"] = json.loads(expected_ids)
        if expected_holds is not None:
            holds = json.loads(expected_holds)
            if isinstance(holds, dict):
                if token := holds.pop("correctionSet", None):
                    expected["correctionSet"] = token
                for key in ("secondChecks", "undecided"):
                    if key in holds:
                        expected[key] = holds.pop(key)
                holds = holds or None
            actual = shown["holds"]
            if actual:
                actual = {key: value for key, value in actual.items() if key not in ("secondChecks", "undecided", "correctionSet")}
            if holds != actual:
                return False
    except (ValueError, RecursionError):
        return False
    return accepts_statements(expected, shown)
