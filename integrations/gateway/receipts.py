"""What the gateway answered for each part and what the PLC says it took (handshake.Command.receipt).

One row per part, on disk before the PLC may go on: the gateway answers "waiting" with the occurrence of the part only
when the row with its received result is stored (`Receipts.holds`), and with occurrence 0 in every other case. A row without an end is the part that was open when the gateway stopped; the next run reads
the PLC's words and ends it. A row ends with the received result, or with the reason why it stays unknown.

A received result the PLC cannot have chosen rightly (`kind`) is an error in its program or wiring. The
answers go on. The difference is kept, shown by the check command and reported to the server: the first of each kind,
then no more until somebody has acknowledged it (doctor.py --received-checked).
"""
from concurrent.futures import Future
from contextlib import closing
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import sqlite3
import threading
import time

from handshake import RESULT_TAKEN

LOG = logging.getLogger("modu.gateway")
FILE = "receipts.sqlite3"
PASS, RECHECK = 1, 3
AS_PASS, OTHER = "as_pass", "other"   # kinds of difference; the first may have let a bad part go
SCHEMA = """
create table if not exists parts(id integer primary key, token text unique, part integer, session integer, occurrence integer,
  program integer, decision text, written text, received integer, unknown text, kind text, run text, at text,
  reported integer not null default 0, acknowledged integer not null default 0);
create index if not exists differences on parts(kind) where kind is not null;
"""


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
        self.writer = self.reporter = None
        self.different = self.as_pass = 0  # in this run of the gateway
        self.failed = None
        self.opened = None                 # the part an earlier run left open (startup)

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
        of any older open one can no longer be told."""
        for attempt in (1, 2):
            try:
                with self.files, self._open() as db:
                    db.row_factory = sqlite3.Row
                    rows = db.execute("select * from parts where received is null and unknown is null order by id").fetchall()
                    db.execute("update parts set unknown='restart' where received is null and unknown is null and id<?",
                               (rows[-1]["id"] if rows else 0,))
                    last = db.execute("select part,session,occurrence,received from parts order by id desc limit 1").fetchone()
                    self.last = tuple(last)[1:3] if last else (0, 0)
                    self.held = tuple(last) if last and last["received"] else None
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
        done = Future()
        with self.lock:
            self.queue.append((row, done))
            if self.writer is None:
                self.writer = threading.Thread(target=self._write, daemon=True, name="receipts")
                self.writer.start()
        return done

    def _write(self):
        while True:
            with self.lock:
                batch = self.queue[:]
                if not batch:
                    self.writer = None
                    return
            try:
                self._store([row for row, _ in batch])
            except Exception as error:   # full disk, locked file: the PLC keeps the words until this succeeds
                self.failed = type(error).__name__
                LOG.error("receipt not stored, the next part has to wait (%s)", self.failed)
                time.sleep(self.RETRY)
                continue
            self.failed = None
            ended = [row for row, _ in batch if row[7] is not None or row[8] is not None]
            for row in ended:
                if row[7] is not None:
                    self.held = *row[1:4], row[7]
            with self.lock:
                del self.queue[:len(batch)]
                self.ending -= len(ended)
            for _, done in batch:
                if done.set_running_or_notify_cancel():   # the one who waited may have given up
                    done.set_result(None)
            if any(row[9] for row in ended):
                self._report_due()

    def _store(self, rows):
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
