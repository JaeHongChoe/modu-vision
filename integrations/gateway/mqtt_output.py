"""Optional MES notifications. Only the sender talks to the broker. SQLite owns retries."""
from contextlib import contextmanager, closing
from datetime import datetime, timezone
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
import queue
import re
import secrets
import sqlite3
import ssl
import threading
import time

import line_platform

LOG = logging.getLogger("modu.gateway.mqtt")
ACK_SECONDS = 5
BUSY_SECONDS = 2.0     # SQLite busy timeout for one write attempt
WRITE_ATTEMPTS = 3     # then the notification is counted as lost
LATE_SECONDS = 1.0     # published later than this after the verdict was ready: marked late
QUEUE_LIMIT = 10000    # notifications waiting for the writer
REJECT = "불합격"
COMMISSIONING = "commissioning"   # topic suffix and channel of a commissioning run's notifications


_deferred = queue.SimpleQueue()
_reporter = []


def _report_later(*args, then=None):
    """Log an outbox failure from another thread: a slow log file or console never holds the PLC cycle.

    `then` is called on that thread first."""
    _deferred.put((args, then))
    if not _reporter:
        thread = threading.Thread(target=_report, daemon=True, name="mqtt-log")
        _reporter.append(thread)
        thread.start()


def _report():
    while True:
        args, then = _deferred.get()
        for action, values in ((then, ()), (LOG.error, args)):
            try:
                if action is not None:
                    action(*values)
            except Exception:
                pass


OTHER_RECIPIENT = ".to-"           # queue file suffix for a recipient other than the file's first one
OTHER_QUEUE = re.compile(re.escape(OTHER_RECIPIENT) + "[0-9a-f]{16}")


def _channel(commissioning):
    return COMMISSIONING if commissioning else "production"


def _lost_file(outbox, channel):
    """Where a run that could not open the outbox leaves the number of its lost notifications."""
    return Path(f"{outbox}.{channel}.lost")


def _lost_count(path):
    """0 without the file; an unreadable file still means that something was lost."""
    try:
        return max(1, int(path.read_text(encoding="ascii")))
    except FileNotFoundError:
        return 0
    except (OSError, ValueError):
        return 1


def commissioning_topic(topic):
    """Commissioning notifications never go to the production topic."""
    return f"{topic}/{COMMISSIONING}"


def validate(settings):
    if not isinstance(settings, dict) or settings.keys() - {
        "host", "port", "username", "topic", "outbox", "ca", "insecure"
    }:
        raise ValueError("MQTT 설정 항목을 확인하십시오. 암호는 키 파일에만 저장하십시오.")
    for key in ("host", "username", "topic", "outbox"):
        value = settings.get(key)
        if not isinstance(value, str) or not value.strip() or "\0" in value:
            raise ValueError(f"MQTT {key} 값을 확인하십시오.")
    port = settings.get("port", 8883)
    if type(port) is not int or not 0 < port <= 65535:
        raise ValueError("MQTT 포트를 확인하십시오.")
    if any(c in settings["topic"] for c in "+#") or any(c in settings["host"] for c in "/@"):
        raise ValueError("MQTT 주소와 발행 주제를 확인하십시오.")
    if type(settings.get("insecure", False)) is not bool:
        raise ValueError("MQTT insecure 값은 true 또는 false로 지정하십시오.")
    if settings.get("insecure") and (line_platform.WINDOWS or "ca" in settings):
        raise ValueError("Windows 또는 CA를 지정한 환경에서는 MQTT에 TLS를 사용하십시오.")
    for key in ("ca", "outbox"):
        if key in settings and (not isinstance(settings[key], str) or not Path(settings[key]).is_absolute()):
            raise ValueError(f"MQTT {key}에 절대 경로를 지정하십시오.")


def _pump(client, deadline=None):
    if client.loop(timeout=.1) != 0:
        raise ConnectionError
    if deadline is not None and time.monotonic() >= deadline:
        raise TimeoutError


@contextmanager
def connection(settings, password):
    """A new client for each connection. Never let a library replay a fresh packet."""
    import paho.mqtt.client as mqtt

    validate(settings)
    if not password:
        raise ValueError("키 파일에 MODU_LINE_MQTT_PASSWORD를 지정하십시오.")
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, reconnect_on_failure=False)
    client.connect_timeout = 3
    client.username_pw_set(settings["username"], password)
    if not settings.get("insecure"):
        client.tls_set_context(ssl.create_default_context(cafile=settings.get("ca")))
    try:
        client.connect(settings["host"], settings.get("port", 8883), keepalive=20)
        end = time.monotonic() + ACK_SECONDS
        while not client.is_connected():
            _pump(client, end)
        yield client
    finally:
        client.disconnect()


class Outbox:
    """One persistent sequence per destination and stream. Delete only after PUBACK.

    The PLC cycle only calls submit(), which never blocks, never raises and never logs on the calling
    thread. One writer thread stores notifications in submission order with its own durability (busy
    timeout and bounded retries); one sender thread publishes stored rows. A notification that cannot
    be stored is counted, logged and announced in the first message submitted after it (`missed`),
    never silently dropped. A loss not announced yet survives a restart, and a run that did not end
    cleanly (killed, power cut) counts as at least one: nobody knows what it still held in memory.
    A reject is not one of these: whoever set `told` is called with (cycle, True) when it is stored and with
    (cycle, False) when it could not be, and offers it again from the record of the part (receipts.py). For one
    part (`cycle`) a reject that waits goes out in place of every recheck that waits before it.
    A message published more than LATE_SECONDS after its verdict was ready
    (PLC write, storing and broker delays all count) is marked late.
    """

    def __init__(self, settings, commissioning=None):
        validate(settings)
        self.settings = settings
        # The run id of a commissioning run, given at start-up only; None in production.
        self.commissioning = commissioning
        self.base = self.path = Path(settings["outbox"])
        self.epoch = None
        self.stop = threading.Event()
        self.worker = threading.Thread(target=self._run, daemon=True, name="mqtt-output")
        self.writes = queue.Queue(maxsize=QUEUE_LIMIT)
        self.writer = None
        self.told = None   # told(cycle, stored) for every reject, see above
        self.lock = threading.Lock()
        self.lost = 0      # notifications that could not be stored since this process started
        self.missed = 0    # lost before the queue (submit), carried by the next submitted notification
        self.dropped = 0   # lost by the writer, carried by the next notification it stores
        self.unsent = 0    # stored rows waiting for a PUBACK, as last seen by the sender
        self.stored = 0    # rows the writer has stored
        self.cleared = 0   # `stored` at the sender's last look at an empty queue
        # The last notification stored and the last one sent, with the seconds since its verdict was ready.
        self.kept = self.sent = None
        self.others = 0    # rows still waiting for an earlier recipient, never sent to this one
        # Never accidentally send an old queue to a different recipient, and never stop notifying
        # because the recipient changed: each further recipient has its own queue beside the first.
        destination = json.dumps([settings["host"], settings.get("port", 8883), settings["topic"],
                                  settings["username"], settings.get("insecure", False)])
        if not self._claim(destination):
            self.path = Path(f"{self.base}{OTHER_RECIPIENT}{sha256(destination.encode()).hexdigest()[:16]}")
            if not self._claim(destination):
                raise ValueError("MQTT 수신처가 바뀌었습니다. 기존 대기열을 확인하십시오.")
        with self._db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS pending (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT, epoch TEXT, payload TEXT NOT NULL)""")
            # Each row keeps its channel (production or commissioning) and run for any later replay, and
            # each channel numbers its own messages, so the production topic has no gaps for test rows.
            columns = {row[1] for row in db.execute("PRAGMA table_info(pending)")}
            # ready: the monotonic time this process had the verdict; lateness is judged when publishing.
            for column in ("channel TEXT", "run TEXT", "number INTEGER", "ready REAL", "cycle TEXT"):
                if column.split()[0] not in columns:
                    db.execute(f"ALTER TABLE pending ADD COLUMN {column}")
            db.execute("CREATE TABLE IF NOT EXISTS counter (channel TEXT PRIMARY KEY, last INTEGER NOT NULL)")
            # Rows stored before channels existed are numbered by their sequence: production continues above it.
            used = db.execute("SELECT seq FROM sqlite_sequence WHERE name='pending'").fetchone()
            db.execute("INSERT OR IGNORE INTO counter VALUES ('production', ?)", (used[0] if used else 0,))
            db.execute("INSERT OR IGNORE INTO counter VALUES (?, 0)", (COMMISSIONING,))
            # open: a run is using the channel, or ended without closing it. owed: lost notifications
            # that no stored message has announced yet.
            db.execute("""CREATE TABLE IF NOT EXISTS loss (
                channel TEXT PRIMARY KEY, open INTEGER NOT NULL, owed INTEGER NOT NULL,
                elsewhere INTEGER NOT NULL)""")
            db.executemany("INSERT OR IGNORE INTO loss(channel, open, owed, elsewhere) VALUES (?, 0, 0, 0)", [("production",), (COMMISSIONING,)])
            # total: every loss of this channel, announced or not, so that another recipient can tell which
            # ones are new to it. (elsewhere, a count an earlier version kept, is not used any more.)
            if "total" not in {row[1] for row in db.execute("PRAGMA table_info(loss)")}:
                db.execute("ALTER TABLE loss ADD COLUMN total INTEGER NOT NULL DEFAULT 0")
                db.execute("UPDATE loss SET total=owed")
            # What this recipient was told about the queues of the others: their last row and their losses.
            db.execute("""CREATE TABLE IF NOT EXISTS told (
                queue TEXT, channel TEXT, sequence INTEGER NOT NULL, lost INTEGER NOT NULL,
                PRIMARY KEY (queue, channel))""")
            # A new queue file is a new stream: its sequence starts again, so the MES tells the
            # two apart by this identifier, never by the sequence alone.
            db.execute("CREATE TABLE IF NOT EXISTS stream (id INTEGER PRIMARY KEY CHECK (id = 1), value TEXT NOT NULL)")
            db.execute("INSERT OR IGNORE INTO stream VALUES (1, ?)", (secrets.token_hex(16),))
            self.stream = db.execute("SELECT value FROM stream WHERE id=1").fetchone()[0]
            self._set_aside_passes(db)

    @staticmethod
    def _set_aside_passes(db):
        """A pass that was still waiting when this run starts is not published any more: it may come from a
        version that passed parts without evidence of what the camera photographed, and nothing says that it
        is still valid. Its message keeps its place and number and carries a recheck; the pass itself is kept
        in the table `set_aside`. Rejects and rechecks are not touched."""
        db.execute("CREATE TABLE IF NOT EXISTS set_aside (sequence INTEGER PRIMARY KEY, payload TEXT NOT NULL)")
        for sequence, payload in db.execute("SELECT sequence, payload FROM pending").fetchall():
            message = json.loads(payload)
            if message.get("verdict") != "합격":
                continue
            db.execute("INSERT OR REPLACE INTO set_aside VALUES (?, ?)", (sequence, payload))
            message.update(verdict="재검", reasons=["capture_unproven", *(message.get("reasons") or [])])
            db.execute("UPDATE pending SET payload=? WHERE sequence=?", (json.dumps(message), sequence))
            LOG.warning("MQTT pass of an earlier run set aside, sent as a recheck sequence=%d", sequence)

    def _claim(self, destination):
        """The queue file belongs to the recipient it was made for."""
        with self._db() as db:
            db.execute("CREATE TABLE IF NOT EXISTS target (id INTEGER PRIMARY KEY, destination TEXT NOT NULL)")
            db.execute("INSERT OR IGNORE INTO target VALUES (1, ?)", (destination,))
            return db.execute("SELECT destination FROM target WHERE id=1").fetchone()[0] == destination

    def _left_for_others(self, channel):
        """(rows of this channel waiting in the queues of other recipients, how much of that and of what
        those queues lost is new to this recipient, what it now knows). An unreadable queue counts as one."""
        own, count, news, known = self.path.name, 0, 0, []
        with self._db() as db:
            told = {row[0]: row[1:] for row in db.execute(
                "SELECT queue, sequence, lost FROM told WHERE channel=?", (channel,))}
        for name in os.listdir(self.base.parent):
            if name == own or not (name == self.base.name or OTHER_QUEUE.fullmatch(name[len(self.base.name):])
                                   and name.startswith(self.base.name)):
                continue
            try:
                with closing(sqlite3.connect(self.base.parent / name, timeout=BUSY_SECONDS)) as db, db:
                    columns = {row[1] for row in db.execute("PRAGMA table_info(pending)")}
                    where = "COALESCE(channel, 'production')" if "channel" in columns else "'production'"
                    if db.execute("SELECT 1 FROM sqlite_master WHERE name='stream'").fetchone():
                        # A queue file made anew under the same name starts its sequence again.
                        name += ":" + db.execute("SELECT value FROM stream").fetchone()[0]
                    sequence, lost = told.get(name, (0, 0))
                    waiting, unknown, last = db.execute(
                        f"SELECT COUNT(*), COUNT(CASE WHEN sequence > ? THEN 1 END), MAX(sequence) FROM pending "
                        f"WHERE {where}=?", (sequence, channel)).fetchone()
                    total = 0
                    losses = {row[1] for row in db.execute("PRAGMA table_info(loss)")}
                    if losses:
                        # Only one gateway runs: a queue still marked open belongs to a run that ended uncleanly.
                        owed = "owed" if "total" not in losses else "total"
                        if owed == "total":
                            db.execute("UPDATE loss SET open=0, owed=owed+1, total=total+1 WHERE channel=? AND open=1",
                                       (channel,))
                        row = db.execute(f"SELECT {owed} FROM loss WHERE channel=?", (channel,)).fetchone()
                        total = row[0] if row else 0
                count += waiting
                news += unknown + max(0, total - lost)
                known.append((name, channel, max(sequence, last or 0), max(lost, total)))
            except sqlite3.Error:
                count, news = count + 1, news + 1
        return count, news, known

    @contextmanager
    def _db(self):
        with closing(sqlite3.connect(self.path, timeout=BUSY_SECONDS)) as db:
            db.execute("PRAGMA synchronous=FULL")
            with db:
                yield db

    # -- storing -------------------------------------------------------------------------------

    @staticmethod
    def _payload(trigger, decision, cycle):
        # The gateway puts its own part identity into both fields (the code it read, or the trigger
        # number without codes); the server's echo never names the part of a notification.
        part = decision.echoed_part_id or decision.part_id
        if decision.verdict == "합격" and (not part or part != decision.part_id
                                            or not decision.model_id or not decision.policy_version):
            raise ValueError("합격 알림에 부품 번호, 모델 또는 판정 기준이 없습니다.")
        return dict(partId=part, trigger=trigger, cycle=cycle, decisionId=decision.decision_id,
                    verdict=decision.verdict, reasons=decision.reasons, modelId=decision.model_id,
                    modelVersion=decision.model_version, policyVersion=decision.policy_version,
                    time=decision.time or datetime.now(timezone.utc).isoformat())

    def record(self, trigger, decision, epoch, cycle=None, ready_at=None, missed=0):
        """Store one notification durably. Called by the writer thread, never by the PLC cycle.

        ``ready_at`` is the monotonic time the verdict was ready (now if not given); ``missed`` is the
        number of notifications lost just before this one."""
        payload = self._payload(trigger, decision, cycle)
        ready_at = time.monotonic() if ready_at is None else ready_at
        error = None
        for attempt in range(WRITE_ATTEMPTS):
            try:
                with self._db() as db:
                    stamp = epoch
                    behind = db.execute("SELECT 1 FROM pending LIMIT 1").fetchone() is not None
                    # Behind a backlog, or already late: never presented as current.
                    if behind or time.monotonic() - ready_at > LATE_SECONDS:
                        stamp = None
                    channel = _channel(self.commissioning)
                    # The first message stored carries every earlier loss.
                    db.execute("UPDATE loss SET owed=0 WHERE channel=?", (channel,))
                    db.execute("UPDATE counter SET last=last+1 WHERE channel=?", (channel,))
                    number = db.execute("SELECT last FROM counter WHERE channel=?", (channel,)).fetchone()[0]
                    db.execute("INSERT INTO pending(epoch,payload,channel,run,number,ready,cycle) VALUES (?,?,?,?,?,?,?)",
                               (stamp, json.dumps(dict(payload, missed=missed)), channel, self.commissioning,
                                number, ready_at, cycle))
                self.kept = dict(trigger=trigger, ready=ready_at, stored=time.monotonic() - ready_at, behind=behind)
                return
            except sqlite3.Error as failure:
                error = failure
                time.sleep(.05 * 2 ** attempt)
        raise error

    def submit(self, trigger, decision, epoch, cycle=None, ready_at=None):
        """Hand one notification to the writer. Never blocks, never raises, never logs here.

        When the queue is full a reject takes the place of the oldest notification in it that is none."""
        ready_at = time.monotonic() if ready_at is None else ready_at
        pushed_out = None
        try:
            with self.lock:
                if self.writer is None or not self.writer.is_alive():
                    self.writer = threading.Thread(target=self._write, daemon=True, name="mqtt-outbox")
                    self.writer.start()
                # Losses before this one are announced by this one, the first message after them.
                try:
                    self.writes.put_nowait((trigger, decision, epoch, cycle, ready_at, self.missed))
                except queue.Full:
                    pushed_out = self._make_room() if decision.verdict == REJECT else None
                    if pushed_out is None:
                        raise
                    self.writes.put_nowait((trigger, decision, epoch, cycle, ready_at, self.missed + pushed_out[5] + 1))
                    self.lost += 1
                self.missed = 0
        except Exception as error:  # queue.Full included
            self._lose(trigger, error, decision, cycle)
        if pushed_out is not None:
            _report_later("MQTT notification lost trigger=%s: the queue is full and a reject goes first", pushed_out[0])

    def _make_room(self):
        """Takes the oldest notification that is no reject out of the full queue. Called with ``lock`` held."""
        with self.writes.mutex:
            for item in self.writes.queue:
                if item is not None and item[1].verdict != REJECT:
                    self.writes.queue.remove(item)
                    self.writes.unfinished_tasks -= 1   # it never gets to the writer, see `settled`
                    return item
        return None

    def _settled(self, decision, cycle, stored):
        """Whether somebody keeps this reject and was told what became of it."""
        if self.told is None or decision.verdict != REJECT or cycle is None:
            return False
        self.told(cycle, stored)
        return True

    def _write(self):
        while True:
            item = self.writes.get()
            if item is None:
                return
            trigger, decision, epoch, cycle, ready_at, missed = item
            missed += self.dropped
            try:
                self.record(trigger, decision, epoch, cycle, ready_at, missed)
                self.dropped = 0
                self.stored += 1
                self._settled(decision, cycle, True)
            except Exception as error:
                # This one and those it carried go to the next notification this thread stores.
                self.dropped = missed
                self._lose(trigger, error, decision, cycle, writer=True)
            finally:
                self.writes.task_done()

    def _lose(self, trigger, error, decision, cycle, writer=False):
        if self._settled(decision, cycle, False):
            return _report_later("MQTT reject trigger=%s not stored yet (%s): it is offered again", trigger, type(error).__name__)
        with self.lock:
            self.lost += 1
            if writer:
                self.dropped += 1
            else:
                self.missed += 1
            total = self.lost
        _report_later("MQTT notification lost trigger=%s (%s); lost since start: %d",
                      trigger, type(error).__name__, total)

    def status(self):
        """Counters for the gateway health file. Cheap enough for every PLC cycle.

        ``settled``: every notification handed over so far was stored, acknowledged and deleted, so the next
        one stands behind no other. ``waiting`` and ``unsent`` cannot say so: neither counts the one being
        stored at this moment."""
        with self.lock:
            lost = self.lost
        settled = not self.writes.unfinished_tasks and self.cleared == self.stored
        return {"lost": lost, "waiting": self.writes.qsize(), "unsent": self.unsent,
                "connected": self.epoch is not None, "settled": settled, "last": self._last(),
                "otherRecipients": self.others}

    def _last(self):
        """The last notification sent: late or not, and the seconds from its verdict until the outbox had stored it
        and until it was published. ``stored`` is None when another process stored it."""
        sent, kept = self.sent, self.kept
        if sent is None:
            return None
        ours = kept is not None and kept["ready"] == sent["ready"] and kept["trigger"] == sent["trigger"]
        return {"trigger": sent["trigger"], "late": sent["late"], "published": round(sent["published"], 3),
                "stored": round(kept["stored"], 3) if ours else None, "behind": kept["behind"] if ours else None}

    # -- sending -------------------------------------------------------------------------------

    def _ack(self, sequence):
        with self._db() as db:
            db.execute("DELETE FROM pending WHERE sequence=?", (sequence,))

    @staticmethod
    def _reject_first(db, sequence, message, cycle):
        """What goes out in the place of ``message``: the reject of the same part when that waits behind it. The
        reject is sent once more under its own number, so the recipient neither sees a gap nor misses it when it
        already had this number."""
        if cycle is None or message["verdict"] == REJECT:
            return message
        for (text,) in db.execute("SELECT payload FROM pending WHERE cycle=? AND sequence>? ORDER BY sequence", (cycle, sequence)):
            if json.loads(text)["verdict"] == REJECT:
                return dict(json.loads(text), missed=message["missed"])
        return message

    def _drain(self, client):
        self.epoch = secrets.token_hex(16)
        while not self.stop.is_set():
            stored = self.stored
            with self._db() as db:
                self.unsent = db.execute("SELECT COUNT(*) FROM pending").fetchone()[0]
                row = db.execute("""SELECT sequence,epoch,payload,channel,run,number,ready,cycle FROM pending
                                    ORDER BY sequence LIMIT 1""").fetchone()
                if row:
                    row = *row[:2], self._reject_first(db, row[0], json.loads(row[2]), row[7]), *row[3:7]
            if not row:
                self.cleared = stored
                _pump(client)
                continue
            sequence, epoch, payload, channel, run, number, ready = row
            # Late unless stored on this connection and published within LATE_SECONDS of the verdict
            # (ready is this process's clock; rows of another process never share this connection's epoch).
            waited = None if ready is None else time.monotonic() - ready
            late = epoch != self.epoch or waited is None or waited > LATE_SECONDS
            message = dict(payload, stream=self.stream, sequence=sequence if number is None else number,
                           late=late)
            topic = self.settings["topic"]
            if channel == COMMISSIONING:
                # Whatever mode the gateway is in now: a commissioning row is never a production message.
                topic = commissioning_topic(topic)
                message.update(commissioning=True, run=run)
            self.sent = None if waited is None else dict(trigger=message["trigger"], ready=ready, late=late,
                                                         published=waited)
            info = client.publish(topic, json.dumps(message, ensure_ascii=False), qos=1, retain=False)
            end = time.monotonic() + ACK_SECONDS
            while not info.is_published():
                if self.stop.is_set():
                    return
                _pump(client, end)
            self._ack(sequence)

    def _run(self):
        while not self.stop.is_set():
            try:
                with connection(self.settings, os.environ["MODU_LINE_MQTT_PASSWORD"]) as client:
                    self._drain(client)
            except Exception as error:
                LOG.warning("MQTT output unavailable (%s)", type(error).__name__)
            finally:
                self.epoch = None
            self.stop.wait(1)

    def _begin(self):
        """Take over what earlier runs lost without announcing it, and mark this run as open."""
        channel = _channel(self.commissioning)
        marker = _lost_file(self.base, channel)
        try:
            others, news, known = self._left_for_others(channel)
            with self._db() as db:
                was_open, before = db.execute("SELECT open, owed FROM loss WHERE channel=?", (channel,)).fetchone()
                own = max(before, 1 if was_open else 0) + _lost_count(marker)
                owed = own + news
                # The total holds this queue's own losses only: what other queues lost is in theirs.
                db.execute("UPDATE loss SET open=1, owed=?, total=total+? WHERE channel=?",
                           (owed, own - before, channel))
                db.executemany("INSERT OR REPLACE INTO told VALUES (?, ?, ?, ?)", known)
            self.others = others
            if others:
                LOG.error("MQTT recipient changed: %d notifications for an earlier recipient stay unsent", others)
            marker.unlink(missing_ok=True)
        except (sqlite3.Error, OSError) as error:
            # What an earlier run lost is unknown: announce it. This never stops the gateway.
            owed = 1
            LOG.error("MQTT loss record not read (%s)", type(error).__name__)
        with self.lock:
            self.missed += owed

    def _end(self, stored):
        """Leave the losses nobody announced to the next run. If that fails the run stays open."""
        with self.lock:
            owed, lost = self.missed + self.dropped, self.lost
        try:
            with self._db() as db:
                db.execute("UPDATE loss SET open=?, owed=?, total=total+? WHERE channel=?",
                           (0 if stored else 1, owed, lost, _channel(self.commissioning)))
        except sqlite3.Error as error:
            LOG.error("MQTT loss record not written (%s)", type(error).__name__)

    def __enter__(self):
        self._begin()
        self.worker.start()
        return self

    def __exit__(self, *exc):
        # Store what the PLC already answered before stopping, so the next start sends it late.
        with self.lock:
            writer = self.writer
        if writer is not None and writer.is_alive():
            try:
                self.writes.put(None, timeout=1)
            except queue.Full:
                pass
            writer.join(timeout=WRITE_ATTEMPTS * (BUSY_SECONDS + 1))
        self._end(stored=self.writes.empty() and (writer is None or not writer.is_alive()))
        self.stop.set()
        self.worker.join(timeout=ACK_SECONDS + 4)


class Unavailable:
    """Stands in when the outbox cannot be opened: every notification is counted and logged as lost.

    The count is left in a small file next to the outbox, so the next run that opens it announces it."""

    epoch = None

    def __init__(self, error, outbox=None, commissioning=None):
        self.error = type(error).__name__
        self.lost = 0
        self.lock = threading.Lock()
        self.file = _lost_file(outbox, _channel(commissioning)) if outbox else None
        self.before = _lost_count(self.file) if outbox else 0
        self.marked = threading.Lock()

    def _mark(self):
        """Never called on the PLC cycle. Best effort: the disk may be what failed."""
        if self.file is None:
            return
        with self.marked:
            with self.lock:
                lost = self.lost
            if not lost:
                return
            temporary = self.file.with_suffix(".tmp")
            try:
                temporary.write_text(str(self.before + lost), encoding="ascii")
                os.replace(temporary, self.file)
            except OSError as error:
                LOG.error("MQTT loss record not written (%s)", type(error).__name__)

    def submit(self, trigger, decision, epoch, cycle=None, ready_at=None):
        with self.lock:
            self.lost += 1
            total = self.lost
        _report_later("MQTT notification lost trigger=%s (outbox unavailable: %s); lost since start: %d",
                      trigger, self.error, total, then=self._mark)

    def status(self):
        with self.lock:
            return {"lost": self.lost, "waiting": 0, "unsent": None, "connected": False, "unavailable": True}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._mark()
