"""The result of every part, and what the PLC says it took of it (handshake.Command.receipt).

Table ``results`` is the durable record the rule at the top of gateway.py speaks of: one row per part (session,
occurrence, part number) from its registration on, and one per reject in a photo without a part. `decide` is the only
way a result gets in: it goes to disk in the order it was decided, and a reject is never replaced. A row without a result is a recheck.

Table ``parts`` holds what was shown to the PLC. One row per part, on disk before the PLC may go on: the gateway answers "waiting" with the occurrence of the part only
when the row with its received result is stored (`Receipts.holds`), and with occurrence 0 in every other case. A row without an end is the part that was open when the gateway stopped; the next run reads
the PLC's words and ends it. A row ends with the received result, or with the reason why it stays unknown.

A received result the PLC cannot have chosen rightly (`kind`) is an error in its program or wiring. The
answers go on. The difference is kept, shown by the check command and reported to the server: the first of each kind,
then no more until somebody has acknowledged it (doctor.py --received-checked).
"""
from collections import deque
from concurrent.futures import Future, TimeoutError as NotStored
from contextlib import closing
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
from queue import SimpleQueue
import sqlite3
import threading
import time
import weakref

from handshake import RESULT_TAKEN
from modu_line import Decision

LOG = logging.getLogger("modu.gateway")
FILE = "receipts.sqlite3"
PASS, RECHECK = 1, 3
AS_PASS, OTHER = "as_pass", "other"   # kinds of difference; the first may have let a bad part go
SCHEMA = """
create table if not exists parts(id integer primary key, token text unique, part integer, session integer, occurrence integer,
  program integer, decision text, written text, received integer, unknown text, kind text, run text, at text,
  reported integer not null default 0, acknowledged integer not null default 0);
create index if not exists differences on parts(kind) where kind is not null;
create table if not exists results(id integer primary key, token text unique, name text, part integer, session integer,
  occurrence integer, identity text, seen text, verdict text, decision text, run text, photo integer not null default 0,
  told integer, at text);
create index if not exists untold on results(told) where told=0;
"""
REJECT = "불합격"


class Stored(Future):
    """Done when the disk has a row. It keeps both times itself: whoever waits for it may look much later."""

    def __init__(self):
        super().__init__()
        self.asked, self.at = time.monotonic(), None


@dataclass(eq=False)
class Result:
    """The record of one part, or of a photo without one (``key`` None)."""

    token: str                        # the request key the server knows it by
    name: str                         # what notifications call the cycle: the token, or the name of the photo
    seq: int                          # the trigger number, 0 when a photo names none
    key: tuple | None = None          # handshake.Command.key
    run: str | None = None            # the commissioning run, None in production
    identity: str | None = None       # the part number sent to the server and named in notifications
    seen: str | None = None           # without an identity: the one code a camera read (Part.seen_code)
    decision: Decision | None = None
    photo: bool = False               # its photo still waits for the server: the row has to stay
    told: int | None = None           # its reject: 0 not in the outbox yet, 1 stored there; None: nothing to tell
    part: object = None               # the gateway's Part, in the process that registered it
    ready: float = 0.0                # monotonic time of the decision, 0 when an earlier process had it
    final: bool = False               # a reject that may go out: stored, or given out without that (`give_out`)
    seen_by_line: bool = False        # `fresh` has returned it
    again: float | None = 0.0         # when its reject may be handed to the outbox; None while it is there
    stored: Stored = field(default_factory=Stored)   # the last writing of this row

    @property
    def rejected(self):
        return self.decision is not None and self.decision.verdict == REJECT

    def wait(self, seconds):
        """Whether the row is on disk, after ``seconds`` at the most. Never on the PLC cycle."""
        try:
            self.stored.result(max(0, seconds))
            return True
        except NotStored:
            return False


def kind(written, received):
    """None when the PLC may have chosen ``received`` in this occurrence, not only when it is the last one written.

    It may choose any result that was written for the occurrence, and recheck at any time: its own timer may end
    before it sees the result. The sets of this release, which writes no pass:
      written nothing or 3   {3}
      written 2              {2, 3}
      written 3 then 2       {2, 3}   a reject after the time-out
      not known              {2, 3}   this run never saw the part (gateway.file_held)
    so 1 is always a contradiction. A later release that writes 1 and then 3 at the deadline has {1, 3}."""
    if received == RECHECK or (received != PASS if written is None else received in written):
        return None
    return AS_PASS if received == PASS else OTHER


def message(part, written, received, kind):
    """What the manager is told."""
    if kind == AS_PASS:
        return (f"PLC가 불합격 또는 재검으로 보낸 부품 {part}을(를) 합격으로 처리했습니다. 해당 부품을 찾아 확인하고 PLC 프로그램과 "
                "배선을 점검하십시오.")
    return (f"PLC가 받은 결과({received})가 보낸 결과({(written or [RECHECK])[-1]})와 다릅니다. PLC 프로그램과 배선을 점검하십시오.")


def _stores(work):
    """The writer thread. It ends with the ``Receipts`` it writes for, which only work that is still to be done keeps alive."""
    while (receipts := work.get()) is not None:
        while True:
            try:
                receipts._write()
                break
            except Exception as error:   # outside a store, for instance no thread left for the report
                receipts.failed = type(error).__name__   # the check command names it until the next store
                LOG.error("the thread of the part records goes on after an error (%s: %s)", receipts.failed, error)
                time.sleep(receipts.RETRY)
        del receipts


class Receipts:
    KEEP = 10000     # ended rows without a difference; differences are never deleted
    RETRY = 1.0      # after a failed write
    REPORT = 60.0    # after a report the server did not take: it uses the line key's requests per minute

    def __init__(self, folder, report=None, run=None):
        self.path = Path(folder) / FILE if folder else None   # None: memory only
        self.report, self.run = report, run
        self.lock = threading.Lock()       # the queue
        self.files = threading.RLock()     # the database
        self.db = None
        self.queue = []                    # (row, Future), in order
        self.ending = 0                    # ended parts that are not stored yet
        self.last = 0, 0                   # session and occurrence of the newest part on file
        self.held = None                   # part, session, occurrence and received result of the newest stored end
        self.writer = self.reporter = None   # the threads, while they have something to do
        self.different = self.as_pass = 0  # in this run of the gateway
        self.failed = None
        self.opened = None                 # the part an earlier run left open (startup)
        self.newest = None                 # the record of the last registered part: only the PLC can still hold it
        self.rejects = []                  # rejects not in the outbox yet, or not returned by `fresh`
        self.recent = deque(maxlen=64)     # the records of the last parts of this process
        # One thread for as long as this object lives: the start of a thread can stand on a busy processor (0.16 s were
        # seen), and what is stored is handed over on the PLC cycle.
        self.work = SimpleQueue()
        self.thread = threading.Thread(target=_stores, args=(self.work,), daemon=True, name="receipts")
        self.thread.start()
        weakref.finalize(self, self.work.put, None)

    # ------------------------------------------------------------------ the file

    def _open(self):
        """Called with ``files`` held."""
        if self.db is None:
            if self.path:
                self.path.parent.mkdir(parents=True, exist_ok=True)
            db = sqlite3.connect(self.path or ":memory:", timeout=1, check_same_thread=False)
            try:
                db.execute("pragma synchronous=full")
                db.executescript(SCHEMA)
            except BaseException:
                db.close()
                raise
            self.db = db
        return self.db

    def _reset(self):
        """A file that cannot be read must not keep every later part from its result: it is set aside."""
        with self.files:
            if self.db is not None:
                self.db.close()
                self.db = None
            for suffix in ("", "-journal"):
                path = Path(str(self.path) + suffix)
                if path.exists():
                    os.replace(path, f"{self.path}.damaged-{time.time_ns()}{suffix}")
        LOG.error("receipts file damaged: set aside, a new one is started")

    def startup(self):
        """Reads the file. ``opened`` is then the part an earlier run left open, as a dict, or None. What the PLC took
        of any older open one can no longer be told. A part is registered in ``results`` before it stands in ``parts``: a
        disk that failed in between leaves the last part in ``results`` only, and it is still the one the PLC holds."""
        for attempt in (1, 2):
            try:
                with self.files, self._open() as db:
                    db.row_factory = sqlite3.Row
                    rows = db.execute("select * from parts where received is null and unknown is null order by id").fetchall()
                    row = db.execute(
                        "select * from results r where id=(select max(id) from results where session is not null) and not exists("
                        "select 1 from parts p where (p.part,p.session,p.occurrence)=(r.part,r.session,r.occurrence))").fetchone()
                    rows = [] if row else rows   # every part in ``parts`` is an older one
                    db.execute("update parts set unknown='restart' where received is null and unknown is null and (? or id<?)",
                               (row is not None, rows[-1]["id"] if rows else 0))
                    last = db.execute("select part,session,occurrence,received from parts order by id desc limit 1").fetchone()
                    self.last = (row["session"], row["occurrence"]) if row else tuple(last)[1:3] if last else (0, 0)
                    self.held = tuple(last) if last and last["received"] else None
                    row = row or last and db.execute("select * from results where part=? and session=? and occurrence=? order by id desc "
                                              "limit 1", (last["part"], *self.last)).fetchone()
                    untold = db.execute("select * from results where told=0 and run is ? order by id", (self.run,)).fetchall()
                self.newest = self._result(row) if row else None
                self.rejects = [self.newest if row and entry["id"] == row["id"] else self._result(entry) for entry in untold]
                break
            except sqlite3.DatabaseError as error:
                if isinstance(error, sqlite3.OperationalError) or attempt == 2 or self.path is None:
                    raise   # locked or no space: not a damaged file
                self._reset()
        self._report_due()
        self.opened = dict(rows[-1], written=json.loads(rows[-1]["written"])) if rows else None

    def fate(self, token):
        """What became of a pass for this part: "never" shown to the PLC, "open", "taken", "refused" or "unknown"."""
        with self.files:
            row = self._open().execute("select written,received,unknown from parts where token=?", (token,)).fetchone()
        if row is None or PASS not in json.loads(row[0]):
            return "never"
        if row[1] is None:
            return "open" if row[2] is None else "unknown"
        return "taken" if row[1] == PASS else "refused"

    # ------------------------------------------------------------------ the results

    @staticmethod
    def _result(row):
        found = Result(row["token"], row["name"], row["part"], None if row["session"] is None else (
            row["part"], row["session"], row["occurrence"]), row["run"], row["identity"], row["seen"],
            Decision(**json.loads(row["decision"])) if row["decision"] else None, bool(row["photo"]), row["told"])
        found.stored.at = found.stored.asked
        found.stored.set_result(None)
        found.final = found.rejected
        return found

    def register(self, part, known=None):
        """The record of this part, from now on ``part.record``: ``known`` when the PLC still holds that part."""
        part.record = part.record or known
        if part.record is None:
            part.record = Result(part.token, part.token, part.seq, part.key, self.run, part.identity, part=part)
            self._save(part.record)
            self.recent.append(part.record)
        self.newest = part.record
        return part.record

    def known(self, key):
        """The record of the part the PLC holds, if it was the last one registered, by this process or an earlier one."""
        newest = self.newest
        return newest if newest is not None and key[2] and newest.key == key else None

    def find(self, token):
        """The record of any part, or None. Reads the file: never on the PLC cycle."""
        for records in (lambda: (self.newest, *list(self.recent), *self.rejects), lambda: [item[2] for item in self.queue[:]]):
            for record in records():       # the queue last: what is on its way to the file is newer than its row there
                if record is not None and record.token == token:
                    return record
        with self.files:
            db = self._open()
            db.row_factory = sqlite3.Row
            row = db.execute("select * from results where token=?", (token,)).fetchone()
        return row and self._result(row)

    def identify(self, record, identity=None, seen=None, photo=None):
        """What became known of the part, or whether its photo waits."""
        before = record.identity, record.seen, record.photo
        record.identity, record.seen = identity or record.identity, seen or record.seen
        record.photo = record.photo if photo is None else photo
        if before != (record.identity, record.seen, record.photo):
            self._save(record)

    def decide(self, record, decision, line=False):
        """The result of this part from now on. The PLC words, the notification and the state file are made from
        ``record.decision``.

        A reject stands, and the same one again changes nothing unless it brings more reasons: what only the last check
        found stays on record. After its part was closed only a reject changes a record, whatever an inspection says that
        ends later. ``line``: this is what the line itself is told or took, which the record follows at any time."""
        with self.lock:
            stands, closed = record.decision, record.part is not None and record.part.released
            if decision == stands or decision.verdict != REJECT and (record.rejected or closed and not line):
                return record
            if (record.rejected and decision.decision_id == stands.decision_id
                    and not set(decision.reasons) > set(stands.reasons)):
                return record
            first = not record.rejected and decision.verdict == REJECT
            known = {name: value for name, value in asdict(decision).items() if name in Decision.__dataclass_fields__}
            record.decision = Decision(**known)
            if first:
                record.ready, record.told = time.monotonic(), 0
                self.rejects.append(record)
        self._save(record)
        return record

    def photo(self, token, name, seq, decision):
        """A reject in a photo that belongs to no part for certain."""
        found = self.find(token) or Result(token, name, seq, run=self.run)
        return self.decide(found, decision)

    def give_out(self, record):
        """The disk did not take the reject in time: it goes out all the same, and is written when the disk is back."""
        if record.rejected and not record.final:
            LOG.error("token=%s the reject goes out before it is on disk", record.token)
            record.final = True

    def fresh(self, working=None):
        """Every reject once in this process, as soon as it may go out. That of the part in work waits for its answer."""
        found = [record for record in self.rejects if record.final and not record.seen_by_line and record is not working]
        for record in found:
            record.seen_by_line = True
        self._forget()
        return found

    def untold(self):
        """Rejects the outbox has to store. They stay on this list until it has (`told`), however often it is full. Only the
        PLC cannot wait for the disk (`give_out`): a reject somebody was told of is on record."""
        now = time.monotonic()
        found = [record for record in self.rejects if record.final and record.seen_by_line and record.told == 0
                 and record.stored.done() and record.again is not None and now >= record.again]
        for record in found:
            record.again = None
        return found

    def waiting(self):
        """The rejects still to be told whose record is not on disk yet."""
        return [record for record in self.rejects if record.told == 0 and not record.stored.done()]

    def told(self, name, stored):
        """The outbox stored the reject of this cycle, or could not; None: there is no outbox. From any thread."""
        for record in [record for record in self.rejects if record.name == name and record.told == 0]:
            if stored is False:
                record.again = time.monotonic() + self.RETRY
            else:
                record.told = 1 if stored else None
                self._save(record)
        self._forget()

    def _forget(self):
        with self.lock:
            self.rejects = [record for record in self.rejects if record.told == 0 or not record.seen_by_line]

    def _save(self, record):
        decision = record.decision
        row = (record.token, record.name, record.seq, *(record.key[1:] if record.key else (None, None)), record.identity,
               record.seen, decision and decision.verdict, decision and json.dumps(dict(asdict(decision), regions=[])), record.run,
               int(record.photo), record.told, datetime.now(timezone.utc).isoformat())
        with self.lock:
            record.stored = done = Stored()
            self._add(None, row, record, done)

    # ------------------------------------------------------------------ the parts

    def show(self, part):
        """The part and every result shown for it so far. The future is done when that is on disk."""
        return self._put(part)

    def end(self, part, received=None, unknown=None):
        """The PLC took ``received`` (1 to 3), or it stays ``unknown`` what it took. Returns the kind of difference."""
        found = None if unknown else kind(part.written, received)
        if found:
            self.different += 1
            self.as_pass += found == AS_PASS
            LOG.error("part=%d session=%d occurrence=%d written=%s received=%s: %s", *part.key, part.written, received,
                      message(part.seq, part.written, received, found))
        with self.lock:
            self.ending += 1
        self._put(part, received, unknown, found)
        return found

    def holds(self, command):
        """What the PLC took in the occurrence of ``command`` is on disk. While the PLC still holds it in phase 3 it
        must be that very part number and result."""
        held = self.held
        if held is None or held[1:3] != (command.session, command.occurrence):
            return False
        return command.phase != RESULT_TAKEN or (held[0], held[3]) == (command.seq, command.received)

    def stored(self):
        """Every ended part is on disk."""
        return not self.ending

    def _put(self, part, received=None, unknown=None, found=None):
        row = (part.token, *part.key, part.program, getattr(part.decision, "decision_id", None), json.dumps(part.written or []),
               received, unknown, found, self.run, datetime.now(timezone.utc).isoformat())
        done = Stored()
        with self.lock:
            self._add(row, None, None, done)
        return done

    def _add(self, *item):
        """Called with ``lock`` held."""
        self.queue.append(item)
        if self.writer is None:
            self.writer = self.thread
            self.work.put(self)

    def _write(self):
        while True:
            with self.lock:
                batch = self.queue[:]
                if not batch:
                    self.writer = None
                    return
            try:
                self._record([item[1] for item in batch if item[1]])
                self._store([item[0] for item in batch if item[0]])
            except Exception as error:   # full disk, locked file: the PLC keeps the words until this succeeds
                self.failed = type(error).__name__
                LOG.error("receipt not stored, the next part has to wait (%s)", self.failed)
                time.sleep(self.RETRY)
                continue
            self.failed, now = None, time.monotonic()
            for *_, done in batch:
                done.at = now
            ended = [row for row, *_ in batch if row and (row[7] is not None or row[8] is not None)]
            for row in ended:
                if row[7] is not None:
                    self.held = *row[1:4], row[7]
            with self.lock:
                del self.queue[:len(batch)]
                self.ending -= len(ended)
            for _, _, record, done in batch:
                if record is not None and record.rejected:
                    record.final = record.final or not any(item[2] is record for item in self.queue)
                if done.set_running_or_notify_cancel():   # the one who waited may have given up
                    done.set_result(None)
            if any(row[9] for row in ended):
                self._report_due()

    def _record(self, results):
        if not results:
            return
        with self.files, self._open() as db:
            db.executemany(
                "insert into results(token,name,part,session,occurrence,identity,seen,verdict,decision,run,photo,told,at) "
                "values(?,?,?,?,?,?,?,?,?,?,?,?,?) on conflict(token) do update set identity=excluded.identity, seen=excluded.seen, "
                "verdict=excluded.verdict, decision=excluded.decision, photo=excluded.photo, told=excluded.told, at=excluded.at "
                f"where results.verdict is not '{REJECT}' or excluded.verdict='{REJECT}'", results)
            # What still has to be sent stays, whatever its age: a waiting photo, and a reject nobody was told of.
            db.execute("delete from results where not photo and not (told is 0 and run is null) "
                       "and id<=(select max(id) from results)-?", (self.KEEP,))

    def _store(self, rows):
        if not rows:
            return
        with self.files, self._open() as db:
            db.executemany(
                "insert into parts(token,part,session,occurrence,program,decision,written,received,unknown,kind,run,at) "
                "values(?,?,?,?,?,?,?,?,?,?,?,?) on conflict(token) do update set decision=excluded.decision, "
                "written=excluded.written, received=excluded.received, unknown=excluded.unknown, kind=excluded.kind, "
                "at=excluded.at where parts.received is null and parts.unknown is null", rows)   # an end stays as it is
            db.execute("delete from parts where kind is null and id<=(select max(id) from parts)-?", (self.KEEP,))

    # ------------------------------------------------------------------ the report

    def _due(self):
        """Per kind the first difference in production, while no other of its kind is told and unacknowledged."""
        with self.files:
            return self._open().execute(
                "select id,token,part,session,occurrence,program,decision,written,received,kind,at from parts p where id in "
                "(select min(id) from parts where kind is not null and run is null and not acknowledged group by kind) "
                "and not exists(select 1 from parts q where q.kind=p.kind and q.reported and not q.acknowledged "
                "and q.run is null) order by kind").fetchall()

    def _report_due(self):
        if self.report is None or self.run is not None:
            return
        with self.lock:
            if self.reporter is None or not self.reporter.is_alive():
                self.reporter = threading.Thread(target=self._tell, daemon=True, name="receipts-report")
                self.reporter.start()

    def _tell(self):
        while True:
            try:
                due = self._due()
                if not due:
                    with self.lock:
                        if not self._due():
                            self.reporter = None
                            return
                    continue
                for number, token, part, session, occurrence, program, decision, written, received, found, at in due:
                    written = json.loads(written)
                    status = self.report(dict(
                        requestKey=token, decisionId=decision, part=part, session=session, occurrence=occurrence,
                        program=program, written=written, received=received, kind=found, at=at,
                        message=message(part, written, received, found)))
                    if not 200 <= status < 300:
                        raise OSError(f"HTTP {status}")
                    with self.files, self._open() as db:
                        db.execute("update parts set reported=1 where id=?", (number,))
            except Exception as error:
                LOG.warning("difference between written and received result not reported to the server (%s: %s)",
                            type(error).__name__, error)
                time.sleep(self.REPORT)


# ---------------------------------------------------------------------- for the check command

def differences(folder):
    """(unacknowledged differences in production, those taken as a pass, their latest part numbers, not told to the
    server yet, unknown ends), or None without a file. Reads only."""
    path = Path(folder) / FILE
    if not path.is_file():
        return None
    open_ones = "from parts where kind is not null and run is null and not acknowledged"
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
        count, told = db.execute(f"select count(*), coalesce(max(reported),0) {open_ones}").fetchone()
        parts = [row[0] for row in db.execute(f"select part {open_ones} and kind=? order by id desc", (AS_PASS,))]
        last = db.execute(f"select part,written,received,kind {open_ones} order by kind, id desc limit 1").fetchone()
    return dict(count=count, told=bool(told), passed=parts,
                last=last and message(last[0], json.loads(last[1]), last[2], last[3]))


def acknowledge(folder):
    """Somebody has looked at every difference so far: the next one is reported again. Returns how many."""
    path = Path(folder) / FILE
    if not path.is_file():
        return 0
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        return db.execute("update parts set acknowledged=1 where kind is not null and not acknowledged").rowcount
