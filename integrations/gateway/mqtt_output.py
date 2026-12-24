"""Optional MES notifications. Only the sender talks to the broker. SQLite owns retries."""
from contextlib import contextmanager, closing
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import queue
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
COMMISSIONING = "commissioning"   # topic suffix and channel of a commissioning run's notifications


_deferred = queue.SimpleQueue()
_reporter = []


def _report_later(*args):
    """Log an outbox failure from another thread: a slow log file or console never holds the PLC cycle."""
    _deferred.put(args)
    if not _reporter:
        thread = threading.Thread(target=_report, daemon=True, name="mqtt-log")
        _reporter.append(thread)
        thread.start()


def _report():
    while True:
        args = _deferred.get()
        try:
            LOG.error(*args)
        except Exception:
            pass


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
    never silently dropped. A message published more than LATE_SECONDS after its verdict was ready
    (PLC write, storing and broker delays all count) is marked late.
    """

    def __init__(self, settings, commissioning=None):
        validate(settings)
        self.settings = settings
        # The run id of a commissioning run, given at start-up only; None in production.
        self.commissioning = commissioning
        self.path = Path(settings["outbox"])
        self.epoch = None
        self.stop = threading.Event()
        self.worker = threading.Thread(target=self._run, daemon=True, name="mqtt-output")
        self.writes = queue.Queue(maxsize=QUEUE_LIMIT)
        self.writer = None
        self.lock = threading.Lock()
        self.lost = 0      # notifications that could not be stored since this process started
        self.missed = 0    # lost before the queue (submit), carried by the next submitted notification
        self.dropped = 0   # lost by the writer, carried by the next notification it stores
        self.unsent = 0    # stored rows waiting for a PUBACK, as last seen by the sender
        # Never accidentally send an old queue to a different recipient.
        destination = json.dumps([settings["host"], settings.get("port", 8883), settings["topic"],
                                  settings["username"], settings.get("insecure", False)])
        with self._db() as db:
            db.execute("CREATE TABLE IF NOT EXISTS target (id INTEGER PRIMARY KEY, destination TEXT NOT NULL)")
            db.execute("INSERT OR IGNORE INTO target VALUES (1, ?)", (destination,))
            if db.execute("SELECT destination FROM target WHERE id=1").fetchone()[0] != destination:
                raise ValueError("MQTT 수신처가 바뀌었습니다. 기존 대기열을 확인하십시오.")
            db.execute("""CREATE TABLE IF NOT EXISTS pending (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT, epoch TEXT, payload TEXT NOT NULL)""")
            # Each row keeps its channel (production or commissioning) and run for any later replay, and
            # each channel numbers its own messages, so the production topic has no gaps for test rows.
            columns = {row[1] for row in db.execute("PRAGMA table_info(pending)")}
            # ready: the monotonic time this process had the verdict; lateness is judged when publishing.
            for column in ("channel TEXT", "run TEXT", "number INTEGER", "ready REAL"):
                if column.split()[0] not in columns:
                    db.execute(f"ALTER TABLE pending ADD COLUMN {column}")
            db.execute("CREATE TABLE IF NOT EXISTS counter (channel TEXT PRIMARY KEY, last INTEGER NOT NULL)")
            # Rows stored before channels existed are numbered by their sequence: production continues above it.
            used = db.execute("SELECT seq FROM sqlite_sequence WHERE name='pending'").fetchone()
            db.execute("INSERT OR IGNORE INTO counter VALUES ('production', ?)", (used[0] if used else 0,))
            db.execute("INSERT OR IGNORE INTO counter VALUES (?, 0)", (COMMISSIONING,))
            # A new queue file is a new stream: its sequence starts again, so the MES tells the
            # two apart by this identifier, never by the sequence alone.
            db.execute("CREATE TABLE IF NOT EXISTS stream (id INTEGER PRIMARY KEY CHECK (id = 1), value TEXT NOT NULL)")
            db.execute("INSERT OR IGNORE INTO stream VALUES (1, ?)", (secrets.token_hex(16),))
            self.stream = db.execute("SELECT value FROM stream WHERE id=1").fetchone()[0]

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
                    # Behind a backlog, or already late: never presented as current.
                    if db.execute("SELECT 1 FROM pending LIMIT 1").fetchone() or (
                            time.monotonic() - ready_at > LATE_SECONDS):
                        stamp = None
                    channel = COMMISSIONING if self.commissioning else "production"
                    db.execute("UPDATE counter SET last=last+1 WHERE channel=?", (channel,))
                    number = db.execute("SELECT last FROM counter WHERE channel=?", (channel,)).fetchone()[0]
                    db.execute("INSERT INTO pending(epoch,payload,channel,run,number,ready) VALUES (?,?,?,?,?,?)",
                               (stamp, json.dumps(dict(payload, missed=missed)), channel, self.commissioning,
                                number, ready_at))
                return
            except sqlite3.Error as failure:
                error = failure
                time.sleep(.05 * 2 ** attempt)
        raise error

    def submit(self, trigger, decision, epoch, cycle=None, ready_at=None):
        """Hand one notification to the writer. Never blocks, never raises, never logs here."""
        ready_at = time.monotonic() if ready_at is None else ready_at
        try:
            with self.lock:
                if self.writer is None or not self.writer.is_alive():
                    self.writer = threading.Thread(target=self._write, daemon=True, name="mqtt-outbox")
                    self.writer.start()
                # Losses before this one are announced by this one, the first message after them.
                self.writes.put_nowait((trigger, decision, epoch, cycle, ready_at, self.missed))
                self.missed = 0
        except Exception as error:  # queue.Full included
            self._lose(trigger, error)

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
            except Exception as error:
                # This one and those it carried go to the next notification this thread stores.
                self.dropped = missed
                self._lose(trigger, error, writer=True)

    def _lose(self, trigger, error, writer=False):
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
        """Counters for the gateway health file. Cheap enough for every PLC cycle."""
        with self.lock:
            lost = self.lost
        return {"lost": lost, "waiting": self.writes.qsize(), "unsent": self.unsent,
                "connected": self.epoch is not None}

    # -- sending -------------------------------------------------------------------------------

    def _ack(self, sequence):
        with self._db() as db:
            db.execute("DELETE FROM pending WHERE sequence=?", (sequence,))

    def _drain(self, client):
        self.epoch = secrets.token_hex(16)
        while not self.stop.is_set():
            with self._db() as db:
                row = db.execute("""SELECT sequence,epoch,payload,channel,run,number,ready FROM pending
                                    ORDER BY sequence LIMIT 1""").fetchone()
                self.unsent = db.execute("SELECT COUNT(*) FROM pending").fetchone()[0] if row else 0
            if not row:
                _pump(client)
                continue
            sequence, epoch, payload, channel, run, number, ready = row
            # Late unless stored on this connection and published within LATE_SECONDS of the verdict
            # (ready is this process's clock; rows of another process never share this connection's epoch).
            late = epoch != self.epoch or ready is None or time.monotonic() - ready > LATE_SECONDS
            message = dict(json.loads(payload), stream=self.stream, sequence=sequence if number is None else number,
                           late=late)
            topic = self.settings["topic"]
            if channel == COMMISSIONING:
                # Whatever mode the gateway is in now: a commissioning row is never a production message.
                topic = commissioning_topic(topic)
                message.update(commissioning=True, run=run)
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

    def __enter__(self):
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
        self.stop.set()
        self.worker.join(timeout=ACK_SECONDS + 4)


class Unavailable:
    """Stands in when the outbox cannot be opened: every notification is counted and logged as lost."""

    epoch = None

    def __init__(self, error):
        self.error = type(error).__name__
        self.lost = 0
        self.lock = threading.Lock()

    def submit(self, trigger, decision, epoch, cycle=None, ready_at=None):
        with self.lock:
            self.lost += 1
            total = self.lost
        _report_later("MQTT notification lost trigger=%s (outbox unavailable: %s); lost since start: %d",
                      trigger, self.error, total)

    def status(self):
        with self.lock:
            return {"lost": self.lost, "waiting": 0, "unsent": None, "connected": False, "unavailable": True}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass
