"""Follow writes during a sheet, using the ledger's own commit order.

A pass reads up to a fixed end. Its private projection can have missing, moved or
obsolete rows. The journal identifies all of them, including the picture and
inspection neighbours whose stored row did not change. Fold them in outside
any transaction, then check the two cursors in one short read. From that point
only the private projection participates in grouping, counting and sorting.
"""
from datetime import datetime, timezone
import hashlib
from itertools import batched
import json
import marshal
import sqlite3
import time

from . import (decision_records, evaluation_newness, evaluation_records as records, field_evidence, field_links, inspection,
               inspection_region, model_binding, operation_time, pass_stops, record_wait, sheet_workspace, store)
from .errors import ApiV2Error
from backend.engine.sqlite_wal import use_no_journal


CATCH_UP_SECONDS = 60
STOP = "자동 합격 보류 상태가 바뀌었습니다."


class _MoreChanges(Exception):
    """Drain a larger tail outside the short read."""


def changed(message):
    raise ApiV2Error(409, "evaluation_sheet_changed", message + " 미리 보기를 다시 요청하십시오.")


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).digest()


def _shared(project, state, model):
    from . import evaluation_sheets as sheets
    zone = operation_time.server_zone()
    hashes, groups, known = field_evidence.excluded_inputs(project, model)
    return {
        "날짜 또는 시간대가 바뀌었습니다.": (datetime.now(zone).date(), str(zone)),
        "학습에 쓴 사진이나 비교용 사진이 바뀌었습니다.": (
            _digest([sorted(hashes), sorted(groups), known, state.get("fieldHoldout")])),
        "양품 이름표 또는 검사 영역이 바뀌었습니다.": (
            state.get("normalRevision", 0), state.get("normal_label"), bool(state.get("normalLabelRequired")),
            inspection_region.digest_of(state.get(inspection_region.KEY))),
        "운영 모델이나 판정 기준이 바뀌었습니다.": _digest([
            sheets.criterion_events(state, model), model_binding.recorded(state, model), model_binding.fingerprint(project, model),
            state.get("passRuleRevision"), state.get("secondCheckPercent"), state.get("driftHoldHistory")]),
        STOP: field_evidence.model_stop(project, model, state),
    }


def _answers(state):
    return {key.removeprefix("second/inspection/"): _digest(value)
            for key, value in (state.get("reviewResults") or {}).items() if key.startswith("second/inspection/")}


def _keys(record, item, stops):
    run = record.get("runId") or item.get("runId")
    if not run and record.get("source") in ("run", "watch"):
        run = item["decisionId"].rpartition("-")[0]
    pixels = next(iter(stops.pictures), None) or record.get("pixels") or record.get("photoPixels")
    return tuple(k if isinstance(k, str) else None for k in (
        run, item.get("photoHash"), pixels, record.get("name")))


def _signature(record, item, kind):
    return _digest([kind, record.get("humanVerdict"), record.get("verdict"),
                    *(item.get(field) for field in ("person", "now", "state", "held", "found", "fell",
                                                    "rejected", "barred", "pass", "history"))])


class Rows:
    def __init__(self, db, kind):
        self.db, self.kind = db, kind

    def __iter__(self):
        for body, in self.db.execute("select body from projection where kind=? order by at,id", (self.kind,)):
            yield marshal.loads(body)

    def __len__(self):
        return self.db.execute("select count(*) from projection where kind=?", (self.kind,)).fetchone()[0]


class Snapshot:
    """The projection is discarded after the count. Keep only indexed keys and
    fingerprints for checking a save. Access after publication is serialized."""
    def __init__(self, project, state, model, criterion):
        self.project, self.model, self.criterion = project, model, criterion
        self.shared = _shared(project, state, model)
        self.stops = None
        self.deleted, self.answers = inspection.deleted_run_ids(state), _answers(state)
        self.index = sqlite3.connect("", check_same_thread=False)
        use_no_journal(self.index)
        self.index.executescript("""
            pragma temp_store=file;
            pragma cache_size=-4096;
            create table refs(id text primary key, run text, file text, pixels text, name text, parts blob, answer blob,
                              human integer);
            create table chosen(tag blob primary key) without rowid;
            create table caught(tag text primary key) without rowid;
            create table suppressed(id text primary key) without rowid;
            create table uncertain(file text, pixels text, problem text);
            create table dirty(id text primary key, direct integer) without rowid;
            create table touched(id text primary key) without rowid;
            create table expanded(kind text, value text, primary key(kind,value)) without rowid;
        """)
        self.saving = False
        self.tail = None
        self.joined = 0   # up to where ``chosen`` follows the joining of bundles (``_follow``)

    def disk_bytes(self):
        pages, = self.index.execute("pragma page_count").fetchone()
        size, = self.index.execute("pragma page_size").fetchone()
        return pages * size

    def page(self, state, db):
        if self.stops is None or self.saving:
            return pass_stops.Stops(self.project, state, db)
        # Keep the answers that apply across pages. Decisions for one photo or
        # inspection are local to a page, and refreshed on every replay.
        stops = self.stops
        stops.state, stops.ledger = state, db
        stops.others.clear()
        stops.standing.clear()
        for key in list(stops._known):
            if key in ("deleted", "behind") or isinstance(key, tuple) and key[0] == "inspection":
                stops._known.pop(key)
                stops._reads.pop(key, None)
        return stops

    def put(self, at, did, kind, item, record, stops, regions):
        if kind == "row":
            sheet_workspace.prepare(item, self.project["task"], self.criterion, regions)
        keys = _keys(record, item, stops)
        assignment = item.get("fieldAssignment") or {}
        if kind == "link" and assignment:
            # Links contribute identity and exclusion only, never policy.
            item["fieldAssignment"] = {k: assignment[k] for k in ("bundle", "linkedBundles", "bundleGroup", "group", "excluded")
                                       if k in assignment}
        parts = (*(("part", k) for k in records.group_of(item)),
                 # The names that the record says, and the group they belong to now (``field_links``).
                 *(("bundle", k) for k in dict.fromkeys((*field_links.named(assignment),
                                                         *field_links.groups(stops.ledger, assignment)))))
        answer = _signature(record, item, kind)
        if self.saving:
            self._follow(stops.ledger)
            self._check_row(did, kind, item, keys, parts, answer)
            return
        packed = sheet_workspace.packed(item) if kind == "row" else item
        ref = (did, *keys, marshal.dumps(parts), answer, bool(record.get("humanVerdict") or item.get("history")))
        row = (did, at, kind, marshal.dumps(packed))
        if self.tail is not None:
            self.tail.append((ref, row))
            if time.monotonic() > self.deadline:
                raise _MoreChanges
        else:
            self._put(ref, row)

    def _put(self, ref, row):
        self.index.execute("insert or replace into refs values(?,?,?,?,?,?,?,?)", ref)
        self.work.execute("insert or replace into projection values(?,?,?,?)", row)

    def _remove(self, ids):
        self.work.executemany("delete from projection where id=?", ((did,) for did in ids))
        self.index.executemany("delete from refs where id=?", ((did,) for did in ids))

    def compare(self, state, db):
        for message, answer in _shared(self.project, state, self.model).items():
            if self.shared[message] != answer:
                changed(message)
        if self.stops is not None and not self.stops.asked_again(state, db):
            changed("프로젝트 또는 모델의 합격 보류 사유가 바뀌었습니다.")

    def scan(self, work, db, state, progress):
        from . import evaluation_sheets as sheets
        self.work = work.db
        self.work.execute("create table projection(id text primary key, at text, kind text, body blob)")
        self.joined = field_links.last(db)
        records.track_sheet_inputs(db)
        self.seq = records.sheet_revision(db)
        self.stops = pass_stops.Stops(self.project, state, db)
        sheets.read_records(db, self.project, state, self.model, None, None, self.criterion, self.put, progress, self)
        self.work.execute("create index in_order on projection(kind,at,id)")
        for col in ("run", "file", "pixels", "name"):
            self.index.execute(f"create index by_{col} on refs({col}) where {col} is not null")
        db.execute("attach database ? as sheet_catalog", (str(store.v2_dir(self.project) / "catalog.sqlite"),))
        timeout, = db.execute("pragma busy_timeout").fetchone()
        self.until = time.monotonic() + CATCH_UP_SECONDS
        while True:
            self._budget()
            current = store.snapshot_state(self.project)
            self._replay(db, current, self.seq, self.deleted, self.answers)
            self._budget()
            # Do not wait for a gap between arrivals. Stage the last few
            # records at one snapshot and publish them only after rollback.
            self.index.execute("delete from dirty")
            self.index.execute("delete from touched")
            self.index.execute("delete from expanded")
            db.execute("pragma busy_timeout=30")
            self.tail = tail = []
            self.deadline = time.monotonic() + .16
            db.execute("begin")
            try:
                latest = records.sheet_revision(db)
                moment = datetime.now(timezone.utc)
                revision, = db.execute("select json_extract(body,'$.stateRevision') from sheet_catalog.meta").fetchone()
                if revision != current.get("stateRevision") or latest - self.seq > 64:
                    continue
                if latest != self.seq:
                    self._replay(db, current, self.seq, self.deleted, self.answers)
            except _MoreChanges:
                continue
            except sqlite3.OperationalError as exc:
                if not record_wait.busy(exc):
                    raise
                continue
            finally:
                db.rollback()
                db.execute(f"pragma busy_timeout={timeout}")
                self.tail = None
            if latest != self.seq:
                self._remove([row[0] for row in self.index.execute("select id from dirty")])
                for ref, row in tail:
                    self._put(ref, row)
                self.seq = latest
            break
        self.page(current, db)
        self.compare(current, db)
        state.clear()
        state.update(current)
        self.stops.state = self.stops.ledger = None
        self.stops.others.clear()
        self.work = None
        return moment, tuple(Rows(work.db, kind) for kind in ("row", "link", "unread"))

    def _budget(self):
        if not self.saving and time.monotonic() >= self.until:
            changed("검사 기록의 변경이 계속되어 집계를 마치지 못했습니다. 변경이 줄어들면")

    def _touch(self, column, value):
        if value:
            self._budget()
            if self.tail is not None and time.monotonic() > self.deadline:
                raise _MoreChanges
            if not self.index.execute("insert or ignore into expanded values(?,?)", (column, value)).rowcount:
                return
            limit = " limit 17" if self.tail is not None else ""
            self.index.execute(f"insert or ignore into dirty select id,0 from refs where {column}=?{limit}", (value,))

    def _direct(self, did):
        if did:
            self.index.execute("insert or replace into dirty values(?,1)", (did,))

    def _replay(self, db, state, after, deleted, answers):
        idx = self.index
        idx.execute("delete from dirty")
        idx.execute("delete from expanded")
        idx.execute("delete from touched")
        idx.execute("delete from caught")
        idx.execute("delete from uncertain")
        end = records.sheet_revision(db)
        if end < after:
            changed("검사 기록을 복원했습니다.")
        while after < end:
            self._budget()
            batch = db.execute("""select seq,id,pixels,name,run from mes.sheet_changes
                                where seq>? and seq<=? order by seq limit 500""", (after, end)).fetchall()
            if not batch or batch[0][0] != after + 1:
                changed("미리 보기 이후의 변경 기록 보관 범위를 넘었습니다.")
            for after, did, pixels, name, run in batch:
                self._direct(did)
                self._touch("pixels", pixels)
                self._touch("name", name)
                self._touch("run", run)
        # The short tail has the catalogue revision just processed outside.
        removed, latest = ((deleted, answers) if self.tail is not None else
                           (inspection.deleted_run_ids(state), _answers(state)))
        for run in removed ^ deleted:
            idx.execute("insert or replace into dirty select id,1 from refs where run=?", (run,))
            pid = None
            while True:
                condition = " and pid>?" if pid is not None else ""
                batch = db.execute(f"select pid,pixels,name from mes.photo_decisions where run=?{condition} order by pid limit 250",
                                   (run, pid) if pid is not None else (run,)).fetchall()
                for pid, pixels, name in batch:
                    self._touch("pixels", pixels)
                    self._touch("name", name)
                if len(batch) < 250:
                    break
        for did in (() if latest is answers else answers.keys() | latest.keys()):
            if answers.get(did) != latest.get(did):
                record = did.rsplit("/", 1)[0]
                self._direct(record)
                run, _, pid = record.rpartition("-")
                for pixels, name in db.execute("select pixels,name from mes.photo_decisions where run=? and pid=?",
                                               (run, pid)).fetchall():
                    self._touch("pixels", pixels)
                    self._touch("name", name)
        # Only an inspection decision can speak against a file name.
        # The journal names it and both the old and new picture of each
        # standing objection. A camera can reuse both on every upload.
        idx.execute("insert into touched select id from dirty where direct")
        if self.saving:
            self._check_neighbours(db)
        if self.tail is not None and (time.monotonic() > self.deadline or
                                      idx.execute("select 1 from dirty limit 1 offset 16").fetchone()):
            raise _MoreChanges
        for ids in batched((row[0] for row in idx.execute("select id from dirty")), 250):
            self._budget()
            if self.saving:
                files = (records.record_recovery.readable(body) or {} for body, in db.execute(
                    "select body from mes.decisions where id in (select value from json_each(?))", (json.dumps(ids),)))
                self.shown = evaluation_newness.sheet_pixels(self.project, [
                    row["photoHash"] for row in files if isinstance(row.get("photoHash"), str)])[0]
            elif self.tail is None:
                self._remove(ids)
            records.read_records(db, self.project, state, self.model, criterion=self.criterion,
                                 sink=self.put, capture=self, identifiers=ids)
        if self.saving:
            for file, pixels, problem in idx.execute("select * from uncertain"):
                if not idx.execute("select 1 from caught where tag in (?,?)", (file, pixels)).fetchone():
                    changed(problem)
        elif self.tail is None:
            self.seq, self.deleted, self.answers = end, removed, latest
        return end

    def _check_neighbours(self, db):
        # A person's answer can also remove or supply a catch under the
        # present criterion. Include both picture identities, never the
        # camera's filename, when checking the frozen evidence.
        idx = self.index
        for ids in batched((row[0] for row in idx.execute("select id from touched")), 250):
            files = set()
            for file, pixels in idx.execute("select file,pixels from refs where human and id in (select value from json_each(?))",
                                            (json.dumps(ids),)):
                self._touch("pixels", pixels)
                if file:
                    files.add(file)
            for body, in db.execute("select body from mes.decisions where id in (select value from json_each(?))",
                                    (json.dumps(ids),)).fetchall():
                row = records.record_recovery.readable(body) or {}
                if not (row.get("humanVerdict") or row.get("overrideHistory")):
                    continue
                if isinstance(row.get("photoHash"), str):
                    files.add(row["photoHash"])
                for key in ("pixels", "photoPixels"):
                    if isinstance(row.get(key), str):
                        self._touch("pixels", row[key])
            for file in files:
                self._touch("file", file)
            if files:
                for _, pixels in evaluation_newness.sheet_pixels(self.project, files)[0].values():
                    self._touch("pixels", pixels)

    def tags(self, did, keys, parts):
        return (("id", did), ("file", keys[1]), ("pixels", keys[2]), *parts)

    def suppressed(self, did):
        self.index.execute("insert into suppressed values(?)", (did,))

    def remember(self, batch):
        shown, _ = evaluation_newness.sheet_pixels(self.project, (row.get("photoHash") for row in batch))
        for row in batch:
            did = row["decisionId"]
            keys = self.index.execute("select run,file,pixels,name,parts from refs where id=?", (did,)).fetchone()
            tags = (*self.tags(did, keys, marshal.loads(keys[4])), ("pixels", shown.get(keys[1], (None, None))[1]))
            self.index.executemany("insert or ignore into chosen values(?)", (
                (marshal.dumps(tag, 2),) for tag in tags if tag[1]))

    def _follow(self, db):
        """A new photo can put the group of a chosen one under another group. The records of the first stay as they are, so
        what is chosen follows: a new record says the group of today."""
        for seq, bundle, parent in field_links.since(db, self.joined):
            if self.index.execute("select 1 from chosen where tag=?", (marshal.dumps(("bundle", bundle), 2),)).fetchone():
                self.index.execute("insert or ignore into chosen values(?)", (marshal.dumps(("bundle", parent), 2),))
            self.joined = seq

    def relevant(self, did, keys, parts):
        return any(tag[1] and self.index.execute("select 1 from chosen where tag=?", (marshal.dumps(tag, 2),)).fetchone()
                   for tag in self.tags(did, keys, parts))

    def _check_row(self, did, kind, item, keys, parts, answer):
        idx = self.index
        previous = idx.execute("select run,file,pixels,name,parts,answer from refs where id=?", (did,)).fetchone()
        shown = self.shown.get(keys[1], (None, None))[1]
        if shown:
            keys = (keys[0], keys[1], shown, keys[3])
        idx.execute("delete from touched where id=?", (did,))
        if kind == "unread":
            changed("읽을 수 없는 검사 기록이 생겼습니다.")
        if (kind == "row" and keys[1] and item["criterion"] == self.criterion and item["pass"] is False
                and records.judged(item)):
            idx.executemany("insert or ignore into caught values(?)", ((tag,) for tag in keys[1:3] if tag))
        same = previous and previous[-1] == answer and previous[1] == keys[1] and marshal.loads(previous[4]) == parts
        if same and not idx.execute("select 1 from suppressed where id=?", (did,)).fetchone():
            return
        if kind == "row":
            records.mark_one(item, lambda entry: entry["photoHash"], {})
            problem = ("놓친 불량이 확인되었습니다." if item["miss"] else
                       "확정되지 않은 합격 후보에 불량 의견이 있습니다." if item["risk"] else
                       "현재 기준으로 다시 판정할 수 없는 불량이 있습니다." if item["unanswered"] else None)
            if problem:
                if item["pass"] is not None or not keys[1]:
                    changed(problem)
                # An older criterion cannot answer this reject. A later row
                # of the same picture can still prove it was caught.
                idx.execute("insert into uncertain values(?,?,?)", (*keys[1:3], problem))
        if not same and (self.relevant(did, keys, parts) or previous and self.relevant(did, previous, marshal.loads(previous[4]))):
            changed("평가표에 포함된 사진이나 같은 부품의 판정 또는 상태가 바뀌었습니다.")

    def check_save(self, state, checkpoint=None):
        with decision_records.connection(store.v2_dir(self.project)) as db:
            self.compare(state, db)
            start = checkpoint or (self.seq, self.deleted, self.answers)
            end = self._replay(db, state, *start)
            for did, in self.index.execute("select id from touched"):
                old = self.index.execute("select run,file,pixels,name,parts from refs where id=?", (did,)).fetchone()
                if old and self.relevant(did, old, marshal.loads(old[4])):
                    changed("평가표에 포함된 검사 기록이 삭제되었습니다.")
            return end, inspection.deleted_run_ids(state), _answers(state)
