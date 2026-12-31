"""The photos of line requests, kept as the exact bytes that arrived, in two classes of storage.

``review``: what people need to see again, by the record's first answer: every 재검 (scored or not, the audit
sample included) and every 불합격. The project's sampling percentage is applied when the photo is judged
(``field_evidence.assign``): a drawn pass candidate is answered 재검, so it is kept as one, and no second draw is
made here. A pass that repeats a person's decision belongs to it too: should that decision change, a person has to
look at the photo. ``passes``: every other photo that was answered 합격, for a short period, to look back at when
parts are recalled. A project can switch this class off.

Keeping a photo is outside the decision. ``keep`` is called after the decision is committed, hands the bytes to
one background writer and never raises: a failure cannot change, delay or drop the answer. The photos are files
beside the ledger, not rows in it, because the nightly backup copies and compacts the whole ledger. What
happened to each photo (kept, not kept and why, removed and why) is in this folder's own index.

Space: one capacity for the project, of which passes may take a share, and a retention period for each class.
When space runs short, photos go in this order, oldest first: passes, decided by a person, rejects nobody has to
decide, requests that were never scored. A photo that a person can still decide in the review queue is never
removed, neither for space nor for age."""
from collections import Counter, OrderedDict, deque
from contextlib import closing, contextmanager, nullcontext
import atexit
import hashlib
from datetime import datetime
import json
import logging
import os
from pathlib import Path
import sqlite3
import threading
import time
from typing import Literal, NamedTuple

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from backend import kept_line_photos
from backend.assistant.catalogue import policy
from backend.kept_line_photos import (FOLDER, FOLDERS, INDEX, PASSES, REMOVED, REVIEW, file_bytes, file_of, folder,
                                      going as _going, kept_photo, names as _names, unverified_photo, which_kept)
from . import line_keys, record_recovery, routes, store
from .errors import ApiV2Error, not_found

router = APIRouter(prefix="/projects/{project_id}/line-originals")
SETTINGS = "lineOriginals"
GIGABYTE = 1024**3
PICTURES = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"BM", b"II*\0", b"MM\0*")   # and WebP

# Defaults, with the arithmetic in docs/rebuild/ft-lineorig-1-2026-12-22.md. The scheduled backup keeps seven
# copies of the data folder, so one gigabyte of review photos is about eight on the disk.
DEFAULT_DAYS = 30
DEFAULT_GIGABYTES = 200
DEFAULT_DISK_SHARE = 20          # and never more than 1/20 of the disk
DEFAULT_PASS_DAYS = 7
DEFAULT_PASS_SHARE = 3 / 4       # of the capacity
PASS_FREE_SHARE = 5              # passes are kept only while more than 1/5 of the disk is free
PAGE = 2000                      # decisions read from the ledger in one statement
NEAR = 0.8                       # the share of the limit from which the product warns
PENDING_BYTES = 128 * 1024**2    # photos waiting in memory for the writer
JOB_BYTES = 4096                 # and one waiting record for each of these: 32,768, however small the photos are
REFUSALS = 10_000                # records in memory of photos that could not be handed over
REFUSED_ROWS = 20_000            # rows in the index for photos that were not kept, about 3 MB in each project
BLOCKED_SECONDS = 30             # after a refusal, the ledger is not read again for each photo
MEASURE_SECONDS = 60
SOON_DAYS = 7                    # how far ahead the photos nobody decided about are announced
SWEEP_SECONDS = 3600
NAMED = 5                        # damaged records the status names
DAY = 86400

REASONS = {
    "hash_only": "합격 사진은 정한 기간 동안만 보관합니다. 기간이 지났거나, 보관을 꺼 두었거나, 보관 기능 이전의 기록이거나, 저장을 마치기 전에 서버가 중지되어 해시만 남아 있습니다.",
    "no_hash": "판정에 쓸 수 없는 파일(크기 한도 초과, 지원하지 않는 형식)이어서 보관하지 않았습니다.",
    "unreadable": "받은 파일을 사진으로 열 수 없어 보관하지 않았습니다.",
    "hash_mismatch": "받은 사진이 기록한 해시와 달라 보관하지 않았습니다.",
    "limit_reached": "라인 사진 보관 한도에 도달해 원본을 보관하지 못했습니다.",
    "disk_low": "서버의 디스크 여유 공간이 부족해 원본을 보관하지 못했습니다.",
    "writer_busy": "저장이 밀려 원본을 보관하지 못했습니다.",
    "write_failed": "저장 중 오류가 발생해 원본을 보관하지 못했습니다.",
    "no_record": "원본을 보관한 내역이 없습니다. 이전 버전의 기록이거나, 보관하지 못한 이유를 남겨 두는 기간이 지났거나, 저장을 마치기 전에 서버가 중지되었습니다.",
    "unknown": "원본 보관 여부를 확인하지 못했습니다. 잠시 후 다시 확인하십시오.",
    "missing": "보관한 원본 파일을 찾을 수 없습니다.",
    "damaged": "받은 파일을 그대로 보관했지만 사진으로 열 수 없습니다. 부품을 직접 확인하십시오.",
    "read_error": "보관한 원본 파일을 읽지 못했습니다. 서버의 디스크와 파일 권한을 확인하고, 부품을 직접 확인하십시오.",
    "changed": "보관한 파일이 검사 당시의 사진과 다릅니다. 부품을 직접 확인하십시오.",
    "missing_pass": "보관한 합격 사진을 찾을 수 없습니다. 합격 사진은 백업에 넣지 않으므로 복원한 서버에는 없습니다.",
    "viewable": "원본은 보관하고 있습니다. 운영의 기록에서 상세 보기로 확인하십시오.",
    "expired": "보관 기간이 지나 원본을 삭제했습니다.",
    "space": "보관 공간을 확보하려고 원본을 삭제했습니다.",
}
WAITING, PASSED, DECIDED, REJECTED, UNSCORED = "waiting", "passed", "decided", "rejected", "unscored"
UNKNOWN = "unknown"              # the ledger does not have the decision, or names another photo for it
ORDER = (PASSED, DECIDED, REJECTED, UNSCORED)
STRENGTH = (*ORDER, WAITING, UNKNOWN)

_log = logging.getLogger(__name__)


@contextmanager
def _index(directory, *, create=False):
    """This folder's index, or None when nothing was ever kept here."""
    home = folder(directory)
    if home.is_symlink() or folder(directory, PASSES).is_symlink():
        raise OSError("a folder of kept line photos is a link")
    path = home / INDEX
    if create:
        for group in FOLDERS:
            folder(directory, group).mkdir(exist_ok=True)  # never the project itself: it may have been removed meanwhile
    elif not path.is_file():
        yield None
        return
    with closing(sqlite3.connect(path, timeout=15)) as db, db:
        db.execute("""create table if not exists photos(digest text primary key, bytes integer not null,
                      at real not null, state text not null, changed real not null, class text not null)""")
        db.execute("create index if not exists photos_kept on photos(class,at,bytes) where state='kept'")
        # One row per record: which photo it is about, and why that photo was not kept when it arrived.
        db.execute("""create table if not exists uses(id text primary key, digest text not null, at real not null,
                      problem text, class text not null)""")
        db.execute("create index if not exists uses_digest on uses(digest)")
        db.execute("create index if not exists uses_at on uses(at)")
        db.execute("create index if not exists uses_refused on uses(at) where problem is not null")
        # Refusals that no longer have a row of their own (``_note``), so that the last 24 hours are still counted.
        db.execute("""create table if not exists refused(hour integer, class text, problem text, count integer not null,
                      primary key(hour,class,problem)) without rowid""")
        # Every line decision that names a photo, copied from the ledger (``_catch_up``): which records to ask the
        # ledger about before a photo is deleted. What they say is always read from the ledger itself.
        db.execute("create table if not exists named(digest text, id text, primary key(digest,id)) without rowid")
        db.execute("create table if not exists facts(name text primary key, value text not null)")
        # Photos deleted although nobody had decided about the part (``_record_undecided``), by the day.
        db.execute("""create table if not exists undecided(day integer, kind text, cause text, count integer not null,
                      primary key(day,kind,cause)) without rowid""")
        yield db


# ------------------------------------------------------------------ what is kept

def group_of(item):
    """The class of storage of a line record's photo, by its first answer. None: not kept here."""
    if not isinstance(item, dict) or item.get("source") != "api" or item.get("commissioningRun"):
        return None
    first = item.get("initialVerdict") or item.get("verdict")
    if first in ("재검", "불합격") or first == "합격" and item.get("carriedDecision"):
        return REVIEW
    return PASSES if first == "합격" else None


def keep(project, item, data):
    """Hand the photo of a decided line request to the writer. Never raises and never waits for the disk."""
    try:
        group = group_of(item)
        if group and data and item.get("photoHash"):
            _writer.put(project, item, data, group)
    except Exception:
        _log.exception("A line photo could not be handed over for keeping")


def keep_for_review(db, item, data):
    """The photo of a record that waits for a person from this moment, whatever its first answer was: a pass that is taken
    back or was not handed over, a reject that came after the answer. ``db`` has the project's ledger open. From this call
    on the photo can be read. Like ``keep``; the one caller is ``carried.keep_line_photo``."""
    try:
        directory = kept_line_photos.home_of(db)
        if directory and data and item.get("photoHash"):
            project = dict(project_dir=str(directory.parent))   # ``store.v2_dir``
            at(project, directory)
            _writer.put(project, item, data, REVIEW)
    except Exception:
        _log.exception("A line photo could not be handed over for keeping")


_homes = {}   # project folder as configured -> its store, resolved once: the request path does not ask the disk again


def at(project, directory):
    """The caller has this project's store open: a photo that is handed over next needs no look at the disk for it."""
    _homes[str(project["project_dir"])] = directory


def _home(project):
    key = str(project["project_dir"])
    home = _homes.get(key)
    if home is None:
        if len(_homes) > 10_000:
            _homes.clear()
        home = _homes[key] = store.v2_dir(project)
    return home


class _Writer:
    """One thread for the whole service. Photos on their way to the disk can already be read.

    ``changed`` is the only lock the request path takes here. Nothing is read from, written to or looked up on the
    disk while it is held, so a disk that does not answer stops this thread and no request."""

    def __init__(self):
        self.changed = threading.Condition()
        self.jobs = deque()
        self.waiting = {}       # (project store, digest) -> [bytes, number of jobs]
        self.bytes = 0
        self.busy = False
        self.thread = None
        # What is not in the index yet: (project store, record) -> (when, class, reason, digest), and how many were
        # dropped from here because there were too many: (project store, class, reason, hour) -> count.
        self.failures = OrderedDict()
        self.dropped = {}

    def put(self, project, item, data, group):
        home, digest, identifier = _home(project), item["photoHash"], item["decisionId"]
        key = str(home), digest
        with self.changed:
            self.wake()
            held = self.waiting.get(key)
            if (len(self.jobs) >= max(2, PENDING_BYTES // JOB_BYTES)
                    or not held and self.bytes + len(data) > PENDING_BYTES):
                # Counted here and not queued: what is refused must not take the memory it is refused for.
                self.refuse(key[0], identifier, _epoch(item), group, "writer_busy", digest)
                return
            if held:
                held[1] += 1
            else:
                self.waiting[key] = [data, 1]
                self.bytes += len(data)
            self.jobs.append((dict(project_dir=project["project_dir"]), identifier, digest, _epoch(item), group, key[0]))
            self.wake()
            self.changed.notify_all()

    def wake(self):
        """The caller holds ``changed``. What waits must not stay in memory only because the thread has ended."""
        if self.jobs and (self.thread is None or not self.thread.is_alive()):
            self.thread = threading.Thread(target=self.run, name="LineOriginals", daemon=True)
            try:
                self.thread.start()
            except RuntimeError:
                self.thread = None
                while self.jobs:
                    _, identifier, digest, at, group, home = self.jobs.popleft()
                    self.refuse(home, identifier, at, group, "write_failed", digest)
                self.waiting.clear()
                self.bytes = 0
                self.changed.notify_all()

    def refuse(self, home, identifier, at, group, reason, digest):
        """The caller holds ``changed``."""
        self.failures[home, identifier] = at, group, reason, digest
        while len(self.failures) > REFUSALS:
            (old, _), (when, kind, why, _) = self.failures.popitem(last=False)
            key = old, kind, why, int(when // 3600)
            if key not in self.dropped:
                now = int(time.time() // 3600)
                self.dropped = {k: n for k, n in self.dropped.items() if k[3] >= now - 25}
            self.dropped[key] = self.dropped.get(key, 0) + 1

    def run(self):
        while True:
            with self.changed:
                while not self.jobs:
                    self.changed.wait()
                project, identifier, digest, at, group, home = self.jobs.popleft()
                self.busy = True
                key = home, digest
                data = self.waiting[key][0]
            try:
                _store(project, identifier, digest, at, data, None, group)
                self.settle(home)
            except Exception:
                _log.exception("A line photo could not be kept")
                with self.changed:
                    self.refuse(home, identifier, at, group, "write_failed", digest)
            finally:
                with self.changed:
                    held = self.waiting[key]
                    held[1] -= 1
                    if not held[1]:
                        del self.waiting[key]
                        self.bytes -= len(held[0])
                    self.busy = False
                    self.changed.notify_all()

    def settle(self, home):
        """The index just answered: write there what could not be written or was refused before."""
        with self.changed:
            found = {key: value for key, value in self.failures.items() if key[0] == home}
        if not found:
            return
        try:
            with _disk, _index(home, create=True) as db:
                for (_, identifier), (at, group, reason, digest) in found.items():
                    _note(db, identifier, digest, at, None if file_of(home, digest) else reason, group)
        except (OSError, sqlite3.Error):
            return  # they stay in memory
        with self.changed:
            for key, value in found.items():
                if self.failures.get(key) == value:
                    del self.failures[key]

    def pending(self, directory, digest):
        with self.changed:
            held = self.waiting.get((str(directory), digest))
            return held[0] if held else None

    def all_pending(self, directory):
        with self.changed:
            return [digest for home, digest in self.waiting if home == str(directory)]

    def failed(self, directory, since, group):
        """``{reason: count}`` of the photos that are not in the index."""
        found = {}
        with self.changed:
            for (home, _), (at, kind, reason, _) in self.failures.items():
                if home == str(directory) and at >= since and kind == group:
                    found[reason] = found.get(reason, 0) + 1
            for (home, kind, reason, hour), count in self.dropped.items():
                if home == str(directory) and (hour + 1) * 3600 > since and kind == group:
                    found[reason] = found.get(reason, 0) + count
        return found

    def drain(self, timeout):
        until = time.monotonic() + timeout
        with self.changed:
            self.wake()
            while self.jobs or self.busy:
                left = until - time.monotonic()
                if left <= 0:
                    return False
                self.changed.wait(left)
        return True


_writer = _Writer()
kept_line_photos.arriving = lambda directory, digest: _writer.pending(directory, digest)
kept_line_photos.all_arriving = lambda directory: _writer.all_pending(directory)
atexit.register(lambda: _writer.drain(5))


def drain(timeout=10):
    """Wait until every photo handed over so far is on the disk or refused."""
    return _writer.drain(timeout)


def _epoch(item):
    try:
        return datetime.fromisoformat(item["time"]).timestamp()
    except (KeyError, TypeError, ValueError):
        return time.time()


_disk = threading.Lock()   # taken by the writer and the hourly cleanup, by no request


def _store(project, identifier, digest, at, data, problem, group):
    directory = _home(project)
    if group == PASSES and not settings(store.metadata(project)[0])["passes"]:
        return
    with _disk, _index(directory, create=True) as db:
        row = db.execute("select state,class from photos where digest=?", (digest,)).fetchone()
        present = bool(row and row[0] == "kept" and _intact(directory, digest))
        if present:
            problem = None  # the same bytes sent again: one file for all of these records
            db.execute("update photos set at=max(at,?) where digest=?", (at, digest))
            if row[1] == PASSES and group == REVIEW:
                _promote(directory, db, digest)
        elif problem is None:
            problem = _problem(data, digest) or _make_room(project, db, len(data), group)
        if not present and problem is None:
            try:
                _write(directory, digest, data, group)
            except OSError:
                _log.exception("A line photo could not be written")
                problem = "write_failed"
            else:
                (folder(directory, PASSES if group == REVIEW else REVIEW) / digest).unlink(missing_ok=True)
                db.execute("insert or replace into photos values(?,?,?,'kept',?,?)",
                           (digest, len(data), at, time.time(), group))
        _note(db, identifier, digest, at, problem, group)


def _note(db, identifier, digest, at, problem, group):
    """One row per record. Of those without a photo the latest are kept; older ones are only counted, by the hour."""
    db.execute("insert or replace into uses values(?,?,?,?,?)", (identifier, digest, at, problem, group))
    if problem:
        over = db.execute("select count(*) from uses where problem is not null").fetchone()[0] - REFUSED_ROWS
        if over > 0:
            for row, when, kind, why in db.execute("""select rowid,at,class,problem from uses
                    where problem is not null order by at limit ?""", (over,)).fetchall():
                db.execute("delete from uses where rowid=?", (row,))
                db.execute("""insert into refused values(?,?,?,1)
                              on conflict do update set count=count+1""", (int(when // 3600), kind, why))


def _promote(directory, db, digest):
    """The photo of a pass that people now need to see again belongs with the others of that kind."""
    source, target = (folder(directory, group) / digest for group in (PASSES, REVIEW))
    if source.is_file():
        _move(source, target, digest)
    db.execute("update photos set class=? where digest=?", (REVIEW, digest))


def _move(source, target, digest):
    """Two files of one photo become one. Bytes that are not the photo never take the place of a file, and only a
    second copy of a sound one is deleted."""
    if not target.exists() or not _sound(target, digest) and _sound(source, digest):
        source.replace(target)
    elif _sound(target, digest):
        source.unlink()


def _sound(path, digest):
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest() == digest
    except OSError:
        return False


def _intact(directory, digest):
    """Whether the stored file is still that photo. A damaged one is replaced when the photo arrives again."""
    data = file_bytes(directory, digest)
    return data is not None and hashlib.sha256(data).hexdigest() == digest


def _problem(data, digest):
    """Only the bytes that were recorded are kept. A picture that cannot be decoded is kept as it arrived: it is
    what the camera sent. A file that is no picture at all is not."""
    from .line_inference import _photo_fault
    if hashlib.sha256(data).hexdigest() != digest:
        return "hash_mismatch"
    if data.startswith(PICTURES) or data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return None
    try:
        return "unreadable" if _photo_fault(data, digest) else None
    except ApiV2Error:
        return "unreadable"


def _write(directory, digest, data, group=REVIEW):
    home = folder(directory, group)
    part = home / f".{digest}.part"
    try:
        with part.open("wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        part.replace(home / digest)
    except OSError:
        part.unlink(missing_ok=True)
        raise


# ------------------------------------------------------------------ reading

class LineOriginal(BaseModel):
    """Whether the photo of one line record can be seen, and when it cannot, why. ``kept`` with a reason: the file is
    there and cannot be shown."""
    state: Literal["kept", "not_kept", "removed", "hash_only"]
    reason: str | None = None
    message: str | None = None


def _answer(state, reason=None):
    return LineOriginal(state=state, reason=reason, message=REASONS.get(reason))


def state_of(directory, item, *, ledger=None):
    """``ledger``: a connection that has the decision ledger open already."""
    if ledger is None:
        with _ledger(directory) as opened:
            return state_of(directory, item, ledger=opened)
    digest, identifier = item.get("photoHash"), item.get("decisionId")
    if not digest:
        return _answer("not_kept", "no_hash")
    if digest in which_kept(ledger, [digest]):
        return _answer("kept")
    try:
        with _index(directory) as db:
            photo = db.execute("select state,class from photos where digest=?", (digest,)).fetchone() if db else None
            use = db.execute("select problem from uses where id=?", (identifier,)).fetchone() if db else None
    except (OSError, sqlite3.Error):  # the photo is not there either way; the screens that ask must still open
        _log.exception("The index of kept line photos could not be read")
        return _answer("not_kept", "unknown")
    with _writer.changed:
        failed = _writer.failures.get((str(directory), identifier))
    # What happened to this record's own photo when it arrived comes before what became of an earlier copy.
    if failed or use and use[0]:
        return _answer("not_kept", failed[2] if failed else use[0])
    if photo and photo[0] in REMOVED:
        return _answer("removed", photo[0])
    if photo:
        return _answer("not_kept", "missing_pass" if photo[1] == PASSES else "missing")
    return _answer("not_kept", "no_record") if group_of(item) == REVIEW else _answer("hash_only", "hash_only")


def explain(project, items):
    """Say, on the review queue's items without a photo to show, why there is none: what the record itself says."""
    from . import decision_records
    missing = [item for item in items if item["kind"] == "line" and item.get("photoAvailable") is False]
    if not missing:
        return
    directory = store.v2_dir(project)
    with decision_records.preview_connection(directory, as_is=True) as db:
        for item in missing:
            row = db.execute("select body from mes.decisions where id=?", (item["id"].removeprefix("line/"),)).fetchone()
            record = record_recovery.readable(row[0]) if row else None
            original = state_of(directory, record, ledger=db) if record else None
            if original is None:
                continue
            if original.message:
                item["originalNote"] = original.message
            elif not item.get("photoUnreadable"):
                # A pass that was taken back is decided on the part (``confirmation_basis``). Its photo can be seen.
                item["originalNote"] = REASONS["viewable"]


# ------------------------------------------------------------------ space and age

def settings(state):
    saved = state.get(SETTINGS) or {}
    return dict(days=saved.get("days", DEFAULT_DAYS), gigabytes=saved.get("gigabytes"),
                passes=saved.get("passes", True), passDays=saved.get("passDays", DEFAULT_PASS_DAYS),
                passGigabytes=saved.get("passGigabytes"))


def limit_bytes(project, chosen, *, total=None):
    """The capacity of both classes together."""
    if chosen["gigabytes"] is not None:
        return chosen["gigabytes"] * GIGABYTE
    from .lifecycle import capacity
    total = capacity(project["project_dir"])[0] if total is None else total
    return min(DEFAULT_GIGABYTES * GIGABYTE, total // DEFAULT_DISK_SHARE)


def pass_limit(chosen, limit):
    """What passes may take of it."""
    if not chosen["passes"]:
        return 0
    if chosen["passGigabytes"] is not None:
        return min(limit, chosen["passGigabytes"] * GIGABYTE)
    return int(limit * DEFAULT_PASS_SHARE)


def reserve_bytes(group, total, minimum):
    """The free space that stays. Below the product's own minimum other work stops (imports, a person's
    decisions), so every photo stays clear of it, and a pass of much more."""
    return max(2 * minimum, total // PASS_FREE_SHARE) if group == PASSES else 2 * minimum


def _used(db, group=None):
    return db.execute(f"""select coalesce(sum(bytes),0),count(*),min(at) from photos
                          where state='kept' {'and class=?' if group else ''}""", (group,) if group else ()).fetchone()


_blocked = {}   # (project store, class) -> (until, reason): no room was found, and the ledger is not read each time


def _make_room(project, db, need, group):
    """None when ``need`` more bytes fit, after removing photos nobody waits for; else why they do not. Only
    passes make room for a pass."""
    from .lifecycle import capacity
    key = str(_home(project)), group
    until, reason = _blocked.get(key, (0, None))
    if time.monotonic() < until:
        return reason
    directory = _home(project)
    total, free, minimum = capacity(project["project_dir"])
    try:
        chosen_settings = settings(store.metadata(project)[0])
    except Exception:
        if group == PASSES:
            raise
        # A line answer is a re-check while the project's settings cannot be read, and its photo is kept for the person
        # who decides it. Nobody knows the limit now, so nothing goes for it: only the disk decides.
        _log.warning("The limit of the line photos could not be read", exc_info=True)
        return "disk_low" if need + reserve_bytes(group, total, minimum) > free else None
    limit = limit_bytes(project, chosen_settings)
    share = pass_limit(chosen_settings, limit) if group == PASSES else limit

    def over_limit():
        over = _used(db)[0] + _unknown_bytes(db) + need - limit
        return max(over, _used(db, PASSES)[0] + need - share) if group == PASSES else over

    over_disk = need + reserve_bytes(group, total, minimum) - free
    short = max(over_limit(), over_disk)
    if short <= 0:
        return None
    chosen, found = [], 0
    try:
        if need <= share:
            with _ledger(directory) as ledger:
                _require_readable(ledger)
            for digest, size_, _ in _passed(project, db) if group == PASSES else _removable(project, db):
                if found >= short + share // 50:
                    break  # a little more than needed, so that the next photos fit without a new search
                if file_of(directory, digest) is None:
                    _missing(db, digest)  # its bytes are not there to be freed
                    short = max(over_limit(), over_disk)
                    continue
                chosen.append(digest)
                found += size_
        if found >= short:
            _remove(project, db, chosen, _Why("space", kinds=(PASSED,) if group == PASSES else ORDER))
    except Unread as error:
        _log.warning("No room was made for a line photo: the decision ledger could not be read (%s)", error)
        if isinstance(error, Damaged):  # said now, and not after the next cleanup
            last = _fact(db, "check") or dict(heldPhotos=0, unknownPhotos=0, unknownBytes=0)
            _fact(db, "check", dict(last, at=time.time(), **_cleanup_off(error)))
    freed = _gone(db, chosen, "space")[1]
    if over_limit() > 0 or freed < over_disk:  # also when the ledger did not confirm what the search found
        reason = "limit_reached" if over_limit() > 0 else "disk_low"
        _blocked[key] = time.monotonic() + BLOCKED_SECONDS, reason
        return reason
    return None


def _cleanup_off(error):
    """What the status keeps of an ``Unread``."""
    damaged = dict(records=error.count, decisions=error.decisions) if isinstance(error, Damaged) else None
    return dict(ledgerRead=False, damaged=damaged)


def _missing(db, digest):
    db.execute("update photos set state='missing',changed=? where digest=?", (time.time(), digest))


def _unknown_bytes(db):
    """Files that no decision names take up space too: their size at the last cleanup."""
    return (_fact(db, "check") or {}).get("unknownBytes", 0)


# ------------------------------------------------------------------ what the ledger says

class Unread(sqlite3.OperationalError):
    """The ledger did not answer. Then nothing is known about its decisions, and nothing is deleted."""


class Damaged(Unread):
    """Rows of the ledger that are no record: how many, and the first of their numbers. Any of them may be about any
    photo, so nothing is deleted in this project while there is one."""

    def __init__(self, count, decisions):
        super().__init__(f"{count} rows of the decision ledger cannot be read: {', '.join(decisions)}")
        self.count, self.decisions = count, decisions


@contextmanager
def _ledger(directory):
    """The decision ledger, only for reading. One that is not there is not an empty one, and none is made."""
    from . import decision_records
    path = Path(directory) / decision_records.FILE
    try:
        if path.is_symlink() or not path.is_file():
            raise Unread("the decision ledger is not there")
        # Without transactions of its own: between two statements it holds nothing that the next decision waits for.
        db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=15, isolation_level=None)
        record_recovery.as_text(db, directory)
    except (OSError, sqlite3.Error) as error:
        raise error if isinstance(error, Unread) else Unread(str(error)) from error
    with closing(db):
        yield db


def _ask(ledger, sql, args=()):
    """One short statement, read to its end: a reader that holds the ledger longer would hold up the next decision."""
    try:
        return ledger.execute(sql, args).fetchall()
    except sqlite3.Error as error:
        raise Unread(str(error)) from error


def _require_readable(ledger):
    """Whoever deletes asks this once, before anything goes. In short steps, like every reading of the whole ledger."""
    first, last = _ask(ledger, "select coalesce(min(rowid),0), coalesce(max(rowid),-1) from main.decisions")[0]
    count, found = 0, []
    for mark in range(first, last + 1, PAGE):
        rows = _ask(ledger, f"""select id from main.decisions where rowid>=? and rowid<?
                                and {record_recovery.UNREADABLE} order by rowid""", (mark, mark + PAGE))
        count += len(rows)
        found += [str(identifier) for identifier, in rows[:NAMED - len(found)]]
    if count:
        raise Damaged(count, found)


def _fact(db, name, value=None):
    if value is not None:
        db.execute("insert or replace into facts values(?,?)", (name, json.dumps(value)))
        return value
    row = db.execute("select value from facts where name=?", (name,)).fetchone()
    return json.loads(row[0]) if row else None


# The other records are about inspected photos. One that does not say where it is from may be a line record.
INSPECTED = ("run", "watch")


def _catch_up(db, directory, ledger, pages):
    """Copy to ``named`` which decisions name which photo, from where the last call stopped. True when it is
    complete. A decision that changes keeps its photo, and a row that is replaced gets a higher number, so only the
    end of the ledger has to be read. Another ledger file, a compacted or a restored one is read from the start."""
    who = _file(directory, ledger)
    seen, last = _fact(db, "ledger") or {}, _ask(ledger, "select coalesce(max(rowid),0) from decisions")[0][0]
    mark = seen.get("mark", 0)
    if seen.get("file") != who or mark > last:
        mark = 0
        db.execute("delete from named")
        _fact(db, "ledger", dict(file=who, mark=0))
    for _ in range(pages):
        rows = _ask(ledger, """select rowid,id,json_extract(body,'$.source'),json_extract(body,'$.photoHash')
                               from decisions where rowid>? order by rowid limit ?""", (mark, PAGE)) if mark < last else []
        if not rows:
            return True
        db.executemany("insert or ignore into named values(?,?)",
                       [(digest, identifier) for _, identifier, source, digest in rows
                        if source not in INSPECTED and isinstance(digest, str)])
        mark = rows[-1][0]
        _fact(db, "ledger", dict(file=who, mark=mark))
    return mark >= last


def _word(source, verdict, human, basis, repeats=None, held=None):
    """``UNKNOWN``, so that the photo stays, for a record that does not say in one of the three words what it was.
    ``held``: the record says pass and does not support it (``_held_sql``), so somebody has to look at the photo."""
    if source != "api" or verdict not in ("재검", "합격", "불합격"):
        return UNKNOWN
    if verdict == "재검":
        return WAITING if basis else UNSCORED
    if verdict == "합격" and held:
        return WAITING
    if human or repeats:  # its own, or the one that the answer repeated
        return DECIDED
    return PASSED if verdict == "합격" else REJECTED


def _held_sql():
    """Is this a stored pass that every page shows as a re-check, because its own record does not support it: the history
    of a person's good (``history_entries``, the one reader), the sample it was assigned to, or the model files that gave
    it? It stays one until a person decides the photo again."""
    from .field_evidence import ODD_ASSIGNMENT
    from .history_entries import UNSUPPORTED_GOOD
    return ("case when json_extract(body,'$.verdict')='합격' "
            f"then ({UNSUPPORTED_GOOD} or {ODD_ASSIGNMENT} or {_UNNAMED_FILES}) else 0 end")


# The model's own pass of an earlier version, which does not say which files gave it or under which designation: the entry
# ``model_files`` of ``pass_stops`` stops it at every exit, and nothing fills that in later (``model_binding.UNCONFIRMED``).
# What the project changed since is no fact of the record: such a pass keeps the period of a pass.
_UNNAMED_FILES = """(json_extract(body,'$.humanVerdict') is null and json_extract(body,'$.carriedDecision') is null
    and json_extract(body,'$.decisionSourceRun') is null
    and (coalesce(json_extract(body,'$.modelFingerprint'),'')='' or json_extract(body,'$.designationRevision') is null))"""


def _word_sql():
    from .line_inference import BASIS_SQL
    return (f"json_extract(body,'$.source'), json_extract(body,'$.verdict'), json_extract(body,'$.humanVerdict'), {BASIS_SQL}, "
            f"json_type(body,'$.carriedDecision')='object', {_held_sql()}")


def _records(directory, db, digests, ledger=None):
    """What the ledger says now about every decision that names one of these photos: ``{digest: [(word, when)]}``.
    A record it does not have, or that names another photo there, is ``UNKNOWN``. No decision: an empty list."""
    found = {digest: [] for digest in digests}
    marks = ",".join("?" * len(digests))
    names = db.execute(f"""select id,digest from named where digest in ({marks})
                           union select id,digest from uses where digest in ({marks})""", (*digests, *digests)).fetchall()
    if not names:
        return found
    if ledger is None:
        with _ledger(directory) as opened:
            return _records(directory, db, digests, opened)
    for start in range(0, len(names), 400):
        part = names[start:start + 400]
        rows = {row[0]: row[1:] for row in _ask(ledger, f"""
            select id, json_extract(body,'$.photoHash'), at, {_word_sql()} from decisions
            where id in ({",".join("?" * len(part))})""", [identifier for identifier, _ in part])}
        for identifier, digest in part:
            named, at, *word = rows.get(identifier, (None,) * 8)
            found[digest].append((_word(*word) if named == digest else UNKNOWN, _when(at)))
    return found


def _when(at):
    try:
        return datetime.fromisoformat(at).timestamp()
    except (TypeError, ValueError, OverflowError):
        return float("inf")  # never past its period


def _strongest(decisions):
    """A photo that several decisions share is as protected as the most protected of them."""
    return max((word for word, _ in decisions), key=STRENGTH.index, default=UNKNOWN)


class _Why(NamedTuple):
    """Why photos go, and what every decision that names them must say for it."""
    state: str
    before: tuple | None = None      # (passes, others): decided before these moments
    kinds: tuple = ORDER
    stray: bool = False              # a file that no decision names

    def allows(self, decisions):
        if self.stray:
            return not decisions
        return bool(decisions) and all(
            word in self.kinds and (self.before is None or at < self.before[0 if word == PASSED else 1])
            for word, at in decisions)


def _standing(project, db, group):
    """The kept photos of a class, oldest first, with what their decisions say now: ``(digest, bytes, decisions)``."""
    photos = db.execute("select digest,bytes from photos where state='kept' and class=? order by at,digest",
                        (group,)).fetchall()
    for start in range(0, len(photos), 100):
        part = photos[start:start + 100]
        found = _records(_home(project), db, [digest for digest, _ in part])
        for digest, size_ in part:
            yield digest, size_, found[digest]


def _passed(project, db):
    return (photo for photo in _standing(project, db, PASSES) if _strongest(photo[2]) == PASSED)


def _removable(project, db):
    """Photos that may go when space is short, in the order in which they go."""
    yield from _passed(project, db)
    later = {kind: [] for kind in ORDER}
    for photo in _standing(project, db, REVIEW):
        if (kind := _strongest(photo[2])) in later:
            later[kind].append(photo)
    for kind in ORDER:
        yield from later[kind]


def decisions_of(directory, digests, *, index=False):
    """``{digest: [id]}``: the line records that name these photos, from the whole ledger. ``index``: a list may read
    the index as far as it knows this ledger. That is quicker, but the index can have lost rows, and it lies in the
    folder of the photos, which code that holds the project's lock must not wait for. Nothing is written."""
    digests, found = set(digests), {}
    with _ledger(directory) as ledger:
        mark = 0
        try:
            with _index(directory) if index else nullcontext() as db:
                seen = _fact(db, "ledger") if db else None
                if seen and seen["file"] == _file(directory, ledger):
                    mark, names = seen["mark"], list(digests)
                    for start in range(0, len(names), 400):
                        part = names[start:start + 400]
                        for digest, identifier in db.execute(f"""select digest,id from named
                                where digest in ({",".join("?" * len(part))})""", part).fetchall():
                            found.setdefault(digest, set()).add(identifier)
        except (OSError, sqlite3.Error):
            mark, found = 0, {}
        # ``index``, so for a list: a row that is no record keeps the others from nobody.
        whole = f" and not {record_recovery.UNREADABLE}" if index else ""
        while rows := _ask(ledger, f"""select rowid,id,json_extract(body,'$.source'),json_extract(body,'$.photoHash')
                                       from decisions where rowid>?{whole} order by rowid limit ?""", (mark, PAGE)):
            for _, identifier, source, digest in rows:
                if source == "api" and digest in digests:
                    found.setdefault(digest, set()).add(identifier)
            mark = rows[-1][0]
    return {digest: sorted(ids) for digest, ids in found.items()}


def _file(directory, ledger):
    """Which file the ledger is: another one, a compacted or a restored one has other row numbers."""
    from . import decision_records
    try:
        info = (Path(directory) / decision_records.FILE).stat()
    except OSError as error:
        raise Unread(str(error)) from error
    return [info.st_dev, info.st_ino, _ask(ledger, "pragma schema_version")[0][0]]


def _find_all(db, ledger, digests):
    """Every decision of the ledger that names one of these photos, whatever this index had of them. The index only
    proposes: it may have lost rows, and a photo is not deleted because a decision that needs it was not found."""
    _ask(ledger, "create temp table if not exists asked(digest text primary key) without rowid")
    _ask(ledger, "delete from temp.asked")
    for start in range(0, len(digests), 400):
        part = digests[start:start + 400]
        _ask(ledger, f"insert into temp.asked values {','.join(['(?)'] * len(part))}", part)
    last = _ask(ledger, "select coalesce(max(rowid),0) from main.decisions")[0][0]
    mark = _ask(ledger, "select coalesce(min(rowid),0) from main.decisions")[0][0] - 1
    while mark < last:
        db.executemany("insert or ignore into named values(?,?)", _ask(ledger, """
            select json_extract(body,'$.photoHash'), id from main.decisions where rowid>? and rowid<=?
            and coalesce(json_extract(body,'$.source'),'') not in ('run','watch')
            and json_extract(body,'$.photoHash') in (select digest from temp.asked)""", (mark, mark + PAGE)))
        mark += PAGE


def _remove(project, db, digests, why):
    """Delete those of these photos for which the ledger proves that they may go (``_Why``), and no others.

    What counts is the moment in which a file leaves its place. For up to 50 photos at a time: what their decisions
    say is read from the ledger, the files that may go are renamed, and the ledger is asked again. Whatever a person
    or the line wrote before the rename is seen by that second reading, and then the file goes back to its place.
    Only then the index is written and the renamed files are deleted. A decision written later finds no photo.

    No lock of the project is held, so neither an answer to the line nor a person waits for the disk here, and a file
    that is being read stays until the next cleanup."""
    if not digests:
        return
    directory = _home(project)
    with _ledger(directory) as ledger:
        def words(part):
            if not _catch_up(db, directory, ledger, 5):
                raise Unread("the decision ledger has not been read to its end yet")
            return _records(directory, db, part, ledger)

        _require_readable(ledger)
        _find_all(db, ledger, list(digests))
        for start in range(0, len(digests), 50):
            part = digests[start:start + 50]
            version = _ask(ledger, "pragma data_version")
            decisions, aside = words(part), {}
            try:
                for digest in part:
                    if why.allows(decisions[digest]) and (files := _set_aside(directory, digest)) is not None:
                        aside[digest] = files
                        if not files:
                            _missing(db, digest)
                if _ask(ledger, "pragma data_version") != version:
                    decisions = words(part)
                leaving = [digest for digest, files in aside.items() if files and why.allows(decisions[digest])]
                _record_undecided(db, {digest: decisions[digest] for digest in leaving}, why)
                db.executemany("update photos set state=?,changed=? where digest=?",
                               [(why.state, time.time(), digest) for digest in leaving])
                db.commit()  # a stop after this point leaves renamed files, which the next cleanup puts back
                for path in [path for digest in leaving for path in aside.pop(digest)]:
                    try:
                        path.unlink(missing_ok=True)
                    except OSError:
                        _log.warning("A line photo could not be deleted", exc_info=True)
            finally:
                for digest, files in aside.items():
                    for path in files:
                        _put_back(path)
                with kept_line_photos.readers:
                    _going.difference_update((str(directory), digest) for digest in part)


def _record_undecided(db, decisions, why):
    """That photos go before anyone decided about the part follows the documented order, and is written down: how
    many automatic rejects and requests that were never scored, and whether for their age or for space."""
    kinds = Counter(_strongest(words) for words in decisions.values())
    for kind in (REJECTED, UNSCORED):
        if kinds[kind]:
            db.execute("""insert into undecided values(?,?,?,?) on conflict do update set count=count+excluded.count""",
                       (int(time.time() // DAY), kind, why.state, kinds[kind]))
            _log.info("%d line photos nobody decided about were deleted: %s, %s", kinds[kind], kind, why.state)


ASIDE = ".leaving"


def _set_aside(directory, digest):
    """The files of this photo, renamed. None: it is being read, or it cannot be renamed, and stays."""
    key = str(directory), digest
    with kept_line_photos.readers:
        if key in kept_line_photos.reading:
            return None
        _going.add(key)
    files = []
    try:
        for group in FOLDERS:
            path = folder(directory, group) / digest
            try:
                files.append(path.replace(path.with_name(f".{digest}{ASIDE}")))
            except FileNotFoundError:
                continue
    except OSError:
        _log.warning("A line photo could not be deleted", exc_info=True)
        for path in files:
            _put_back(path)
        with kept_line_photos.readers:
            _going.discard(key)
        return None
    return files


def _put_back(path):
    digest = path.name[1:-len(ASIDE)]
    _move(path, path.with_name(digest), digest)


def _gone(db, digests, state):
    """How many of these photos went for this reason, and their bytes."""
    rows = [row for start in range(0, len(digests), 400) for row in db.execute(
        f"select bytes from photos where state=? and digest in ({','.join('?' * len(digests[start:start + 400]))})",
        (state, *digests[start:start + 400]))]
    return len(rows), sum(size for size, in rows)


def _take(project, db, digests, why):
    """``_remove``, and how many photos it removed."""
    _remove(project, db, digests, why)
    return _gone(db, digests, why.state)[0]


# ------------------------------------------------------------------ the hourly cleanup

def _reconcile(directory, db, names):
    """The folder is what is there. A photo in the index without its file is marked missing. Returned: the files the
    index does not have as kept, ``[(digest, bytes, modified, class)]``. ``names`` was read before the locks."""
    kept = {digest for digest, in db.execute("select digest from photos where state='kept'")}
    for digest in kept - names:
        if file_of(directory, digest) is None:
            _missing(db, digest)
    strays = []
    for digest in sorted(names - kept):
        if found := file_of(directory, digest):
            path, info = found
            strays.append((digest, info.st_size, info.st_mtime, REVIEW if path.parent.name == FOLDER else PASSES))
    return strays


def _adopt(directory, db, strays):
    """A file without a row, left by a stop between the two, follows the rule of its decisions when the ledger names
    it, and not the one of the folder it lies in. Returned: the files that no decision names."""
    unknown = []
    for start in range(0, len(strays), 100):
        part = strays[start:start + 100]
        found = _records(directory, db, [stray[0] for stray in part])
        for stray in part:
            digest, size_, modified, group = stray
            if not found[digest]:
                unknown.append(stray)
                continue
            at = max(when for _, when in found[digest])
            if (word := _strongest(found[digest])) != UNKNOWN:
                group = PASSES if word == PASSED else REVIEW
            db.execute("insert or replace into photos values(?,?,?,'kept',?,?)",
                       (digest, size_, at if at != float("inf") else modified, time.time(), group))
    return unknown


def _read_ahead(directory):
    """Read the ledger in short steps, so that the writer never waits long for this."""
    while True:
        with _disk, _index(directory, create=True) as db, _ledger(directory) as ledger:
            if _catch_up(db, directory, ledger, 1):
                return


def _finish_interrupted(directory):
    """A cleanup that was stopped between renaming and deleting: its photos are back, and the rules apply again."""
    with _disk:
        for group in FOLDERS:
            for path in folder(directory, group).glob(f".*{ASIDE}"):
                if kept_line_photos.DIGEST.fullmatch(path.name[1:-len(ASIDE)]):
                    _put_back(path)


def sweep(project, now=None):
    """Compare the folder with its index, and remove what is past its retention period, and what is over a limit
    that was lowered or on a disk that fills up. A photo that waits for a person stays, however old it is, and so
    does every photo about whose decisions the ledger does not give a clear answer."""
    now = time.time() if now is None else now
    directory = store.v2_dir(project)
    if not any(folder(directory, group).is_dir() for group in FOLDERS):
        return 0
    _finish_interrupted(directory)
    try:
        _read_ahead(directory)
    except Unread:
        pass  # said below
    names = _names(directory, REVIEW) | _names(directory, PASSES)
    with _disk, _index(directory, create=True) as db:
        chosen = settings(store.metadata(project)[0])
        cutoff = now - chosen["days"] * DAY
        pass_cutoff = now - chosen["passDays"] * DAY if chosen["passes"] else float("inf")
        strays = _reconcile(directory, db, names)
        found = dict(at=time.time(), ledgerRead=True, heldPhotos=0)
        removed, unknown = 0, strays
        try:
            with _ledger(directory) as ledger:
                _require_readable(ledger)
                if not _catch_up(db, directory, ledger, 5):
                    raise Unread("the decision ledger has not been read to its end yet")
            unknown = _adopt(directory, db, strays)
            long = now - max(chosen["days"], chosen["passDays"]) * DAY
            _remove(project, db, [digest for digest, _, modified, _ in unknown if modified < long],
                    _Why("expired", stray=True))
            unknown = [stray for stray in unknown if file_of(directory, stray[0])]
            removed, found["heldPhotos"] = _clean(project, db, chosen, (pass_cutoff, cutoff),
                                                  sum(stray[1] for stray in unknown))
        except Unread as error:
            _log.warning("No line photo was removed in the project %s: the decision ledger could not be read",
                         directory.parent.name, exc_info=True)
            found.update(_cleanup_off(error))
        unknown = [size_ for digest, size_, *_ in unknown if file_of(directory, digest)]
        _fact(db, "check", dict(found, unknownPhotos=len(unknown), unknownBytes=sum(unknown)))
        # Every pass has a row. Once its period is over, the answer is the same without it (``hash_only``).
        db.execute("delete from photos where class=? and state!='kept' and at<?", (PASSES, pass_cutoff))
        db.execute("""delete from uses where class=? and at<? and problem is null
                      and digest not in (select digest from photos)""", (PASSES, pass_cutoff))
        # Why a photo was not kept is told as long as it would have been kept, also after passes were switched off.
        for group, moment in ((REVIEW, cutoff), (PASSES, now - chosen["passDays"] * DAY)):
            db.execute("delete from uses where class=? and at<? and problem is not null", (group, moment))
        db.execute("delete from undecided where day<?", (int(now // DAY) - 400,))
        db.execute("delete from refused where hour<?", (int(now // 3600) - 48,))
        for group in FOLDERS:
            for part in folder(directory, group).glob(".*.part"):
                if part.lstat().st_mtime < now - SWEEP_SECONDS:
                    part.unlink(missing_ok=True)   # left by a stop in the middle of a write
        return removed


def _clean(project, db, chosen, before, unknown):
    """Apply the periods, then the limits. Returned: how many photos went, and how many stay, now and later, because
    the ledger does not have their decision or names another photo for it. ``unknown``: the bytes of files that no
    decision names. They take up space like the others."""
    from .lifecycle import capacity
    directory = _home(project)
    expired, old, held = _Why("expired", before), [], 0
    for group in (PASSES, REVIEW):
        for digest, _, decisions in list(_standing(project, db, group)):
            word = _strongest(decisions)
            if group == PASSES and word not in (PASSED, UNKNOWN):
                # A pass that a person decided, or that was taken back, is one of the photos people need.
                _promote(directory, db, digest)
            if word == UNKNOWN:
                held += 1
            elif expired.allows(decisions):
                old.append(digest)
    removed = _take(project, db, old, expired)
    total, free, minimum = capacity(project["project_dir"])
    limit = limit_bytes(project, chosen, total=total)
    extra = _until(_passed(project, db), max(_used(db, PASSES)[0] - pass_limit(chosen, limit),
                                             reserve_bytes(PASSES, total, minimum) - free))
    removed += _take(project, db, extra, _Why("space", kinds=(PASSED,)))
    more = _until(_removable(project, db), _used(db)[0] + unknown - limit)
    return removed + _take(project, db, more, _Why("space")), held


def _until(photos, short):
    chosen = []
    if short > 0:
        for digest, size_, _ in photos:
            chosen.append(digest)
            short -= size_
            if short <= 0:
                break
    return chosen


def start(app):
    """Apply the retention period every hour, away from the line's requests."""
    stop = app.state.inspection_shutdown

    def loop():
        while not stop.is_set():
            with _writer.changed:
                _writer.wake()
            root = Path(app.state.project_dir)
            for home in sorted({path.parent for name in FOLDERS.values() for path in root.glob(f"*/v2/{name}")}):
                if stop.is_set():
                    break
                if home.is_symlink() or home.parent.is_symlink():
                    continue
                try:
                    sweep(dict(project_dir=str(home.parent)))
                except Exception:   # nothing of it was deleted; every other project goes on
                    _log.exception("The retention period of line photos could not be applied in the project %s", home.parent.name)
            stop.wait(SWEEP_SECONDS)
        drain(3)

    thread = threading.Thread(target=loop, name="LineOriginalRetention", daemon=True)
    thread.start()
    from . import decision_records
    decision_records.background(app, thread)
    return thread


# ------------------------------------------------------------------ status and settings

class LineOriginalExpected(BaseModel):
    days: int
    gigabytes: int | None = None
    passes: bool
    passDays: int
    passGigabytes: int | None = None


class LineOriginalSettings(BaseModel):
    days: int = Field(ge=1, le=3650)
    # Both classes together. None: the default, 200 GB and at most 1/20 of the disk.
    gigabytes: int | None = Field(default=None, ge=1, le=100_000)
    # Photos answered 합격: whether they are kept, for how long, and their share. None: 3/4 of the capacity.
    passes: bool = True
    passDays: int = Field(default=DEFAULT_PASS_DAYS, ge=1, le=3650)
    passGigabytes: int | None = Field(default=None, ge=1, le=100_000)


class LineOriginalSettingsChange(LineOriginalSettings):
    # What the person saw when they started to edit.
    expected: LineOriginalExpected | None = None


class LineOriginalNotKept(BaseModel):
    reason: str
    message: str
    count: int


class LineCleanupOff(BaseModel):
    """Records that cannot be read, and any photo may be the one they need: nothing is deleted in this project."""
    project: str
    records: int
    # The first of their numbers.
    decisions: list[str]
    # Why, and what to do.
    message: str


class LineOriginalCheck(BaseModel):
    """What the last hourly cleanup found."""
    at: float
    # False: the decision ledger could not be read, so no photo was removed.
    ledgerRead: bool
    # Why it could not, when single records of it are damaged.
    off: LineCleanupOff | None = None
    # Photos that are not deleted, however old, because the ledger does not have their decision or names another
    # photo for it.
    heldPhotos: int
    # Files that no decision names. They are kept for the longer of the two periods.
    unknownPhotos: int
    unknownBytes: int


class LinePassStatus(BaseModel):
    """Photos answered 합격, kept for a short period."""
    limitBytes: int
    usedBytes: int
    photos: int
    oldestAt: float | None
    recentWanted: int
    recentNotKept: list[LineOriginalNotKept]
    recentRemovedForSpace: int
    missingPhotos: int = 0


class LineUndecidedSoon(BaseModel):
    """Photos of parts nobody has decided about whose period ends within the next ``days`` days."""
    days: int
    rejected: int
    unscored: int


class LineUndecidedRemoved(BaseModel):
    """Such photos deleted within the last 30 days. ``unscored``: rechecks without a score. ``cause``: their period
    was over, or space was needed."""
    kind: Literal["rejected", "unscored"]
    cause: Literal["expired", "space"]
    count: int


class LineOriginalStatus(BaseModel):
    """The photos people need to see again, and in ``passes`` the others."""
    settings: LineOriginalSettings
    # The capacity of both classes together.
    limitBytes: int
    passes: LinePassStatus
    usedBytes: int
    photos: int
    oldestAt: float | None
    # Photos a person can still decide. They are never removed. None: not measured.
    waitingPhotos: int | None
    waitingBytes: int | None
    # Automatic rejects and rechecks without a score wait for nobody, so their period and the limit apply to them.
    # None: not measured.
    undecidedSoon: LineUndecidedSoon | None = None
    undecidedRemoved: list[LineUndecidedRemoved] = []
    # near: the limit is close. filling: photos that cannot be removed take up most of it. full: a new photo no
    # longer fits. disk_low: the disk itself is short of space.
    level: Literal["ok", "near", "filling", "full", "disk_low"]
    # Whole days of room at the last day's intake. Zero means under a day, None means no estimate.
    daysToLimit: int | None = Field(default=None, ge=0)
    # Of the photos of the last 24 hours that were to be kept: how many were not, and why.
    recentWanted: int
    recentNotKept: list[LineOriginalNotKept]
    # Photos removed before their retention period in the last 24 hours, to make room.
    recentRemovedForSpace: int
    # Photos the index has as kept and whose file was not found.
    missingPhotos: int = 0
    # None: no cleanup has run yet.
    check: LineOriginalCheck | None = None


_measured = {}


def _people(project, db, days):
    """``(photos, bytes)`` of those that wait for a person, and how many of each undecided kind go soon. Read at most
    once a minute."""
    key = str(store.v2_dir(project)), days  # a changed period changes which of them go soon
    at, value = _measured.get(key, (None, None))
    if at is None or time.monotonic() - at >= MEASURE_SECONDS:
        sizes, soon, moment = [], Counter(), time.time() - (days - SOON_DAYS) * DAY
        for _, size_, decisions in _standing(project, db, REVIEW):
            word = _strongest(decisions)
            if word == WAITING:
                sizes.append(size_)
            elif word in (REJECTED, UNSCORED) and max(when for _, when in decisions) < moment:
                soon[word] += 1
        value = (len(sizes), sum(sizes)), LineUndecidedSoon(days=SOON_DAYS, rejected=soon[REJECTED],
                                                            unscored=soon[UNSCORED])
        _measured[key] = time.monotonic(), value
    return value


def _group_status(directory, db, group):
    """What is kept of a class, and of the photos of the last 24 hours how many are not, and why."""
    since = time.time() - DAY
    used, photos, oldest = _used(db, group) if db else (0, 0, None)
    recent = dict(db.execute("select coalesce(problem,''),count(*) from uses where class=? and at>=? group by 1",
                             (group, since))) if db else {}
    if db:
        for reason, count in db.execute("""select problem,sum(count) from refused
                                           where class=? and (hour+1)*3600>? group by 1""", (group, since)):
            recent[reason] = recent.get(reason, 0) + count
    for reason, count in _writer.failed(directory, since, group).items():
        recent[reason] = recent.get(reason, 0) + count
    removed = db.execute("select count(*) from photos where class=? and state='space' and changed>=?",
                         (group, since)).fetchone()[0] if db else 0
    missing = db.execute("select count(*) from photos where class=? and state='missing'",
                         (group,)).fetchone()[0] if db else 0
    return dict(usedBytes=used, photos=photos, oldestAt=oldest, missingPhotos=missing, recentWanted=sum(recent.values()),
                recentNotKept=[dict(reason=reason, message=REASONS[reason], count=count)
                               for reason, count in sorted(recent.items()) if reason],
                recentRemovedForSpace=removed)


OFF = ("결정 기록 {count:,}건을 읽을 수 없어 어느 사진이 필요한지 확인할 수 없습니다. 기간이 지나거나 공간이 부족해도 이 프로젝트의 "
       "라인 사진은 삭제하지 않습니다. 결정 번호: {decisions}{more}. 서비스를 다시 시작하십시오. 그 뒤의 정리에서도 이 안내가 남으면 "
       "손상되기 전의 백업에서 이 기록을 복원하십시오.")


def _check(project, db):
    found = _fact(db, "check") if db else None
    if found and (damaged := found.pop("damaged", None)):
        rest = damaged["records"] - len(damaged["decisions"])
        found["off"] = dict(damaged, project=project.get("name") or project.get("id") or _home(project).parent.name,
                            message=OFF.format(count=damaged["records"], decisions=", ".join(damaged["decisions"]),
                                               more=f" 외 {rest:,}건" if rest else ""))
    return found


def _days_to_limit(db, remaining, now):
    """Count each stored file once across both classes, even if it has since made room for another."""
    since = now - DAY
    if db is None or not db.execute("select 1 from uses where at<=? limit 1", (since,)).fetchone():
        return None
    # uses_at bounds the lookup. The file size survives removal in photos.
    incoming, = db.execute("""select sum(bytes) from photos where digest in
                              (select digest from uses where at>? and at<=? and problem is null)""",
                           (since, now)).fetchone()
    return max(0, remaining) // incoming if incoming else None


def status(project):
    from .lifecycle import capacity
    chosen = settings(store.metadata(project)[0])
    total, free, minimum = capacity(project["project_dir"])
    limit = limit_bytes(project, chosen, total=total)
    directory = store.v2_dir(project)
    with _index(directory) as db:
        out = _group_status(directory, db, REVIEW)
        passes = dict(_group_status(directory, db, PASSES), limitBytes=pass_limit(chosen, limit))
        try:
            waiting, soon = _people(project, db, chosen["days"]) if db else ((0, 0), None)
        except sqlite3.Error:
            waiting, soon = (None, None), None
        check = _check(project, db)
        gone = [dict(kind=kind, cause=cause, count=count) for kind, cause, count in db.execute(
            "select kind,cause,sum(count) from undecided where day>=? group by 1,2 order by 1,2",
            (int(time.time() // DAY) - 30,))] if db else []
        unknown = _unknown_bytes(db) if db else 0
        typical = out["usedBytes"] // out["photos"] if out["photos"] else 0
        held = (waiting[1] or 0) + unknown  # neither makes room for a new photo
        # Passes make room for the others, so they do not count towards a warning.
        level = ("full" if held + typical > limit else "disk_low" if free < reserve_bytes(REVIEW, total, minimum)
                 else "filling" if held >= limit * NEAR else "near" if out["usedBytes"] + unknown >= limit * NEAR else "ok")
        remaining = limit - out["usedBytes"] - passes["usedBytes"] - unknown
        days = _days_to_limit(db, remaining, time.time()) if level in ("near", "filling") else None
    return LineOriginalStatus(**out, settings=chosen, limitBytes=limit, passes=passes, level=level, check=check,
                              daysToLimit=days,
                              waitingPhotos=waiting[0], waitingBytes=waiting[1], undecidedSoon=soon,
                              undecidedRemoved=gone)


@router.get("", openapi_extra=policy("read"))
def line_original_status(project_id: str, request: Request) -> LineOriginalStatus:
    line_keys.require_line()
    return status(routes._project(request))


@router.put("/settings", openapi_extra=policy("direct", LineOriginalSettingsChange, role="admin"))
def line_original_settings(project_id: str, request: Request, body: LineOriginalSettingsChange) -> LineOriginalSettings:
    line_keys.require_line()
    from . import lifecycle
    project = routes._project(request)
    value = body.model_dump(exclude={"expected"})
    with store.transaction(project) as state:
        current = settings(state)
        if body.expected is not None and body.expected.model_dump() != current:
            raise ApiV2Error(409, "retention_changed", "다른 곳에서 라인 사진 보관 설정을 바꿨습니다. 저장된 설정을 다시 확인하십시오.")
        state[SETTINGS] = value
        lifecycle.append_audit(state, lifecycle.event(request, "set_line_originals", **value))
    for group in FOLDERS:
        _blocked.pop((str(store.v2_dir(project)), group), None)
    return LineOriginalSettings(**value)


@router.get("/{decision_id}", openapi_extra=policy("read"))
def line_original(project_id: str, decision_id: str, request: Request) -> LineOriginal:
    line_keys.require_line()
    from . import decision_records
    project = routes._project(request)
    directory = store.v2_dir(project)
    with decision_records.connection(directory) as db:
        row = db.execute("select body from mes.decisions where id=?", (decision_id,)).fetchone()
        item = (record_recovery.readable(row[0]) if row else None) or {}
        if item.get("source") != "api":
            raise not_found("라인 판정")
        return checked(project, db, item, state_of(directory, item, ledger=db))


def checked(project, ledger, item, found):
    """``found`` after a look into the file: one that is kept and cannot be shown stays ``kept``, with the reason."""
    from .line_inference import _photo_fault
    if found.state != "kept":
        return found
    data = unverified_photo(ledger, item["photoHash"])
    if data is None:
        now = state_of(store.v2_dir(project), item, ledger=ledger)  # gone in this moment, or there and not readable
        return now if now.state != "kept" else _answer("kept", "read_error")
    fault = _photo_fault(data, item["photoHash"])
    if fault is None:
        return found
    return _answer("kept", "changed" if fault.code == "review_origin_changed" else "damaged")


# ------------------------------------------------------------------ backup and restore (team_restore)

def _walk(directory, where="1"):
    """Every line decision of a ledger that names a photo: ``(id, digest, word, basis)``."""
    mark = 0
    with _ledger(directory) as ledger:
        while rows := _ask(ledger, f"""select rowid, id, json_extract(body,'$.photoHash'), {_word_sql()} from decisions where rowid>? and {where}
                                       order by rowid limit ?""", (mark, PAGE)):
            for _, identifier, digest, *word in rows:
                if word[0] not in INSPECTED and digest:
                    yield identifier, digest, _word(*word), word[3]
            mark = rows[-1][0]


def left_out(directory):
    """The photos a backup leaves out, whichever folder their file lies in: those of which every decision is, at this
    moment, an automatic pass. A photo that a person decided or took back is backed up."""
    names = _names(directory, PASSES) | _names(directory, REVIEW)
    if not names:
        return set()
    from . import decision_records, pass_stops, restored_passes
    from .approval_revision import previewing

    passed, other = set(), set()
    reading = previewing.set(True)
    try:
        project = decision_records._manifest(directory)
        with decision_records.preview_connection(directory, as_is=True) as db:
            stops = pass_stops.Stops(project, store.metadata(project)[0], db)
            marked = db.execute("select 1 from mes.sqlite_master where name='restored_records'").fetchone()
            for identifier, digest, word, _ in _walk(directory):
                if digest not in names or digest in other:
                    continue
                if word != PASSED or marked and restored_passes.held(db, identifier):
                    other.add(digest)
                    continue
                row = db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()
                item = row and record_recovery.readable(row[0])
                if (not item or item.get("photoHash") != digest or item.get("verdict") != "합격"
                        or stops.reason(item, to_line=True)):
                    other.add(digest)
                else:
                    passed.add(digest)
    except (Unread, decision_records.CannotTell, ApiV2Error, sqlite3.Error, OSError, *decision_records.ODD):
        return set()
    finally:
        previewing.reset(reading)
    return passed - other


def lost(directory, changed=None):
    """The records, not automatic passes, whose photo should be here and is not: it was kept and nobody deleted it, or
    a person still has to decide on it, whatever became of it. Also when other bytes lie in its place: ``changed`` has
    the files of which the caller knows that; without it they are read. Nothing is written."""
    path = folder(directory) / INDEX
    kept = set()
    if not path.is_symlink() and path.is_file():
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=15)) as db:
            kept = {digest for digest, in db.execute("select digest from photos where state in ('kept','missing')")}
    needed = [(identifier, digest) for identifier, digest, word, basis in _walk(directory, f"""
        (json_extract(body,'$.verdict')!='합격' or json_extract(body,'$.humanVerdict') is not null
         or json_type(body,'$.carriedDecision')='object' or {_held_sql()})""")
              if digest in kept or word == WAITING and basis == "photo"]
    sound = {}
    with _ledger(directory) as ledger:
        try:
            for _, digest in needed:
                if digest not in sound:
                    sound[digest] = (digest not in changed if changed is not None and file_of(directory, digest)
                                     else kept_photo(ledger, digest) is not None)
        except sqlite3.Error as error:
            raise Unread(str(error)) from error
    return [identifier for identifier, digest in needed if not sound[digest]]
