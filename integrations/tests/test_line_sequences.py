"""Generated sequences: the rule at the top of gateway.py against whatever order things happen in.

Each seed gives a plan: a few parts, a camera, and for every part what the server answers and what breaks meanwhile.
The gateway is the real one, `gateway.main` in a process of its own, killed with SIGKILL where the plan says so. The
collector is the real one too. The PLC, the camera, the server and the message broker are stand-ins in this process; they
keep what really happened, and `Line.check` compares it with what was sent and shown.

What must hold after every sequence, whatever its timing (the letters are used in the messages):
  a  no pass at the PLC or in a notification: no camera of this release proves its photo
  b  a part the server rejected is a reject on record, in a notification with its part and decision, and at a PLC that still holds it
  c  a decision stands only for the part, or the photo, that it was asked for
  d  no recheck of a part is published after its reject, nor while its reject is stored behind it
  e  a photo is sent only in the run it was written in
  f  a photo sent as that of a part was taken after the part was registered. With a triggered camera the collector cannot
     tell the constant time a photo takes to arrive, so there one taken less than that before may count as the part's

A failing seed prints its plan and what happened. `MODU_LINE_SEQUENCES=3000` is the long form, for the development server;
`MODU_LINE_SEED=17` one.
"""
import asyncio
import contextlib
from contextlib import contextmanager
import hashlib
import json
import mmap
import os
from pathlib import Path
import pickle
import random
import shutil
import signal
import socket
import sqlite3
import struct
import subprocess
import sys
import tempfile
import time
import traceback
from types import SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parent
PRODUCTION = "production"
PASS, REJECT, RECHECK = "합격", "불합격", "재검"
SEQUENCES, BATCHES, TOGETHER = int(os.environ.get("MODU_LINE_SEQUENCES", 320)), 8, 10
DISK, SLOW, MARKER, WRITES, COMMIT = range(5)  # bytes of the control file: what is broken in the gateway's process now
DEADLINE = .6                          # seconds for a part
ON_THE_WAY = .002                      # seconds a photo of the triggered camera takes to arrive
MARKERS = (None, ".ambiguous", ".untimed", ".source", ".jpg")


# ------------------------------------------------------------------ the gateway's process

def _exchange(door, message):
    """One message to the test and its answer. Each has a connection of its own, and none takes a port."""
    with socket.socket(socket.AF_UNIX) as link:
        link.connect(door)
        data = pickle.dumps(message)
        link.sendall(struct.pack(">I", len(data)) + data)
        with link.makefile("rb") as answer:
            head = answer.read(4)
            if len(head) < 4:
                raise ConnectionError("the other side is gone")
            return pickle.loads(answer.read(struct.unpack(">I", head)[0]))


def _process(door, generation, folder, run):
    import gateway
    import mqtt_output
    from modu_line import Decision
    import receipts

    control = mmap.mmap(os.open(folder / "control", os.O_RDWR), 16)

    def ask(kind, **values):
        return _exchange(door, dict(values, kind=kind, generation=generation))

    class Server:
        commissioning = None if run == PRODUCTION else run      # as gateway.main gives it to the real client

        def inspect_bytes(self, data, name, *, request_id, part_id=None, deadline=None, stop=None, capture=None):
            if stop is not None and stop.is_set():
                return Decision.review("withdrawn")
            answer = ask("photo", data=data, key=request_id, part=part_id, run=run, capture=capture, deadline=deadline)
            return Decision(**answer) if answer else Decision.review("server_unavailable")

        def not_delivered(self, *report):
            return 200

        def received_different(self, report):
            return 200

    class Link:
        async def read(self):
            return await asyncio.to_thread(ask, "read")

        async def write(self, words):
            if not await asyncio.to_thread(ask, "write", words=list(words)):
                raise ConnectionError("PLC link lost")

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return None

    class Broker:
        """Says with each message whether a reject of the same part was already stored when this one was chosen."""

        def publish(self, topic, payload, **_):
            message = json.loads(payload)
            ask("message", topic=topic, message=message, behind=message["verdict"] != REJECT and message["cycle"] in chosen["stored"])
            return self

        def is_published(self):
            return True

        def loop(self, timeout):
            time.sleep(.005)
            return 0

    @contextmanager
    def connection(*_):
        yield Broker()

    chosen, stored = {"stored": set()}, set()
    choose = mqtt_output.Outbox._reject_first

    class Outbox(mqtt_output.Outbox):
        def __init__(self, *args):
            super().__init__(*args)
            with self._db() as db:
                stored.update(m["cycle"] for (text,) in db.execute("select payload from pending")
                              if (m := json.loads(text))["verdict"] == REJECT)

        def record(self, trigger, decision, epoch, cycle=None, *more):
            if control[SLOW]:
                time.sleep(.05)
            refuse()
            super().record(trigger, decision, epoch, cycle, *more)
            if decision.verdict == REJECT:
                stored.add(cycle)

        @staticmethod
        def _reject_first(*args):
            chosen["stored"] = set(stored)
            return choose(*args)

    def refuse():
        if control[DISK]:
            raise sqlite3.OperationalError("database or disk is full")

    def refusing(real, error):
        def call(*args, **more):
            if error is sqlite3.OperationalError:
                time.sleep(control[WRITES] / 100)      # a disk that is busy with something else
            if control[DISK]:
                raise error("no space left on device")
            return real(*args, **more)
        return call

    def unreadable(real):
        def call(path, *args, **more):
            if control[MARKER] and Path(path).suffix == MARKERS[control[MARKER]]:
                raise PermissionError(f"not readable: {Path(path).name}")
            return real(path, *args, **more)
        return call

    class Standing(sqlite3.Connection):
        """Stands in the middle of the commit of a reject, where a process can be killed as well: the journal is on disk
        and pages of the database are written, which more changes than its cache holds make it do."""
        rejects = False

        def __exit__(self, *error):
            if self.rejects:
                self.execute("pragma cache_size=1")
                self.execute("create table much(x)")
                self.executemany("insert into much values(?)", [("x" * 4000,)] * 50)
                time.sleep(30)
            return super().__exit__(*error)

    real_connect, record = sqlite3.connect, receipts.Receipts._record

    def standing_record(self, results):
        self._open().rejects = bool(control[COMMIT]) and any(REJECT in row for row in results)
        return record(self, results)

    receipts.sqlite3 = SimpleNamespace(**{**vars(sqlite3), "connect": lambda *args, **more: real_connect(
        *args, **{"factory": Standing, **more})})
    receipts.Receipts._record = standing_record
    for name in ("_store", "_record"):
        setattr(receipts.Receipts, name, refusing(getattr(receipts.Receipts, name), sqlite3.OperationalError))
    for name in ("write_text", "write_bytes"):
        setattr(Path, name, refusing(getattr(Path, name), OSError))
    for name in ("stat", "exists", "read_text"):
        setattr(Path, name, unreadable(getattr(Path, name)))
    gateway.read_frame = unreadable(gateway.read_frame)
    gateway.Client = lambda *_, **__: Server()
    gateway.open_link = lambda config: Link()
    gateway.RECONNECT, gateway.RECORD, gateway.LONGEST = .05, .1, .1
    mqtt_output.Outbox, mqtt_output.connection, mqtt_output.QUEUE_LIMIT = Outbox, connection, 2
    gateway.Unattributed.LOOK, gateway.Unattributed.RETRY, gateway.Unattributed.PACE = .01, .02, .01
    receipts.Receipts.RETRY = .05
    config = gateway.Config("modbus-server", "localhost", 1502, "https://localhost", spool=str(folder / "spool"),
                            mqtt=dict(host="localhost", username="x", topic="line", outbox=str(folder / "outbox.sqlite")),
                            status_file=str(folder / "state.json"), poll=.01, watchdog=1, deadline=DEADLINE)
    gateway.configure_logging()
    asyncio.run(gateway.main(config, commissioning=None if run == PRODUCTION else run))


def _nursery():
    """Forks one gateway process per line read, so that starting one costs no imports. It has no threads of its own."""
    import gateway, mqtt_output  # noqa: E401, F401
    os.environ.update(MODU_LINE_KEY="fixture", MODU_LINE_MQTT_PASSWORD="fixture")
    signal.signal(signal.SIGCHLD, signal.SIG_IGN)
    for line in sys.stdin:
        door, generation, folder, run = json.loads(line)
        pid = os.fork()
        if pid == 0:
            log = os.open(Path(folder) / f"gateway-{generation}.log", os.O_WRONLY | os.O_CREAT)
            for stream in (1, 2):
                os.dup2(log, stream)
            os.close(0)
            try:
                _process(door, generation, Path(folder), run)
            except BaseException:
                traceback.print_exc()
            os._exit(1)
        print(pid, flush=True)


# ------------------------------------------------------------------ the plan

def plan(seed):
    rng = random.Random(seed)

    def one_in(n, *choices):
        return rng.choice(choices) if rng.randrange(n) == 0 else None

    parts = []
    for _ in range(rng.randint(2, 4)):
        parts.append(dict(
            number=rng.randint(1, 2),                                    # numbers come again: only the occurrence tells
            shows=rng.choice([REJECT, REJECT, PASS, RECHECK]),
            answer=rng.choice(["at once", "at once", "at once", "503", "nothing", "lost", "late"]),
            cut=one_in(4, "before", "during", "after"),                  # the PLC link, around the writing of the result
            kill=one_in(3, "armed", "asked", "judged", "result", "shown", "told", "between"),
            run=one_in(3, "a" * 16, "b" * 16, PRODUCTION),               # after the kill
            disk=one_in(4, "armed", "asked", "judged"), refused=rng.uniform(.05, .5),
            marker=one_in(5, *MARKERS[1:]), slow=rng.randrange(3) == 0,  # the outbox: two waiting messages fill it
            camera=one_in(4, "again", "before", "before", "lost", "twice", "slow"), delay=rng.choice([0, .02, .1, .2]),
            stray=rng.randrange(4) == 0, plc=rng.choice(["takes", "takes", "waits", "gives up"]), wait=rng.uniform(0, .5)))
        if parts[-1]["disk"] and rng.randrange(2):      # what went out before it was on disk is what a killed process forgets
            parts[-1].update(disk=rng.choice(["armed", "asked"]), refused=.5, kill=rng.choice(["result", "shown"]))
    busy = random.Random(-1 - seed)
    for part in parts:
        part["writes"] = busy.choice([0, 0, 0, 2, 8])                    # hundredths of a second until a row is on disk
    return dict(seed=seed, trigger=rng.choice(["hardware", "free"]), run=rng.choice([PRODUCTION, PRODUCTION, "a" * 16]),
                parts=parts, last=rng.choice(["held", "taken"]))


# ------------------------------------------------------------------ the stand-ins

class Camera:
    """Every frame says when it was taken and which part was in front of the camera then."""

    kind = "simulated"

    def __init__(self, line):
        self.line, self.rng = line, random.Random(line.plan["seed"])
        self.queue, self.fault, self.delay, self.opened, self.next_at = [], False, .02, 0, 0

    def open(self):
        self.fault, self.queue = False, []
        self.opened, self.epoch = time.monotonic(), self.rng.uniform(0, 1e5)
        self.next_at = self.opened + .01
        if self.line.plan["trigger"] == "hardware":
            for i in range(6):          # they verify its clock, and show no part
                self.shoot(self.opened + .003 * (i + 1))

    def close(self):
        self.queue = []

    def check(self):
        return None

    def shoot(self, at=None, later=0):
        from sources import Frame
        at = at or time.monotonic()
        self.line.shots += 1
        data = b"\xff\xd8" + json.dumps(dict(shot=self.line.shots, taken=at, shows=self.line.shows)).encode() + b"\xff\xd9"
        delay = self.delay if self.line.plan["trigger"] == "free" else ON_THE_WAY
        self.queue.append(Frame(arrived=at + delay + later, jpeg=data, pixel_format="JPEG", device_seconds=at - self.epoch))

    def next(self, timeout):
        from sources import CameraLost
        if self.fault:
            raise CameraLost("stream ended")
        now = time.monotonic()
        while self.line.plan["trigger"] == "free" and self.next_at <= now:
            self.shoot(self.next_at)
            self.next_at += .015
        ready = [frame for frame in self.queue if frame.arrived <= now]
        if not ready:
            return None
        self.queue.remove(ready[0])
        return ready[0]


class Line:
    def __init__(self, folder, nursery, seed, door):
        self.folder, self.nursery, self.plan, self.door = folder, nursery, plan(seed), door
        self.log, self.began = [], time.monotonic()
        (folder / "spool").mkdir(parents=True)
        (folder / "control").write_bytes(bytes(16))
        with open(folder / "control", "r+b") as file:
            self.control = mmap.mmap(file.fileno(), 16)
        self.disk_back = None
        self.generation, self.pid, self.run = 0, None, self.plan["run"]
        # the PLC
        self.session, self.occurrence, self.phase, self.number, self.received = 1 + seed % 60000, 0, 0, 0, 0
        self.beat, self.mark, self.words, self.block = 0, 0, [0] * 18, None
        self.cut_until, self.part = 0, {}
        self.shown = {}      # occurrence -> the results it was shown, in order: (result, decision number)
        self.due = 0         # the deadline of the part: until then no reject goes out that is not on disk
        self.unstored = {}   # occurrence -> the process that showed its reject after that
        self.forgotten = {}  # occurrence -> how many results it had been shown when that process was killed, nothing stored
        # the server, the broker, the camera
        self.records, self.messages, self.requests = {}, [], []
        self.shots, self.shows = 0, RECHECK
        self.armed, self.written = {}, {}    # token -> its registration as the collector read it; photo -> its run
        self.runs = {self.run}               # the present run; both while a new gateway has not said its own yet

    def note(self, *what):
        self.log.append(f"{time.monotonic() - self.began:7.3f} " + " ".join(map(str, what)))

    # -------------------------------- the process

    def start(self):
        self.generation += 1
        self.runs = self.runs | {self.run}
        self.nursery.stdin.write(json.dumps([self.door, self.generation, str(self.folder), self.run]) + "\n")
        self.nursery.stdin.flush()
        self.pid = int(self.nursery.stdout.readline())
        self.note("gateway", self.generation, "starts in", self.run)

    def kill(self):
        if self.pid is not None:
            self.note("gateway", self.generation, "is killed")
            try:
                os.kill(self.pid, signal.SIGKILL)
            except ProcessLookupError:
                self.note("it had ended by itself")
            end = time.monotonic() + 5
            while self.exists():        # the write it was in when it was killed still comes to its end
                assert time.monotonic() < end, f"gateway {self.generation} did not end"
                time.sleep(.001)
            self.pid, self.control[COMMIT] = None, 0
            if self.unstored.get(self.occurrence) == self.generation and self.left_on_file("spool/receipts.sqlite3", (
                    f"select * from results where occurrence={self.occurrence} and verdict='{REJECT}'")) == []:
                self.forgotten[self.occurrence] = len(self.shown[self.occurrence])
                self.note("nobody has a record of the reject it showed")

    def exists(self):
        try:
            os.kill(self.pid, 0)
            return True
        except ProcessLookupError:
            return False

    async def keep(self):
        """The service manager: a gateway that ended by itself, as with a full disk at its start, starts again."""
        while True:
            await asyncio.sleep(.1)
            try:
                if self.pid is not None:
                    os.kill(self.pid, 0)
            except ProcessLookupError:
                self.note("gateway", self.generation, "ended by itself")
                self.start()

    def happens(self, what):
        """Whether the plan kills the gateway here. A new one starts, in another run if the plan says so."""
        if self.part.get("disk") == what:
            self.part["disk"] = None
            self.note("the disk takes no writes for", round(self.part["refused"], 2))
            self.control[DISK] = 1
            self.disk_back = asyncio.get_running_loop().call_later(self.part["refused"], self.control.__setitem__, DISK, 0)
        if self.part.get("kill") != what:
            return False
        self.part["kill"] = None
        self.note("at:", what)
        self.kill()
        self.run = self.part["run"] or self.run
        self.start()
        return True

    # -------------------------------- what the process asks

    async def serve(self, reader, writer):
        try:
            message = pickle.loads(await reader.readexactly(struct.unpack(">I", await reader.readexactly(4))[0]))
            if message["generation"] != self.generation:
                return
            self.runs = {self.run}
            answer = await getattr(self, "on_" + message["kind"])(message)
            if message["generation"] != self.generation:
                return    # it was killed before it had the answer
            data = pickle.dumps(answer)
            writer.write(struct.pack(">I", len(data)) + data)
            await writer.drain()
            if message["kind"] == "photo" and answer and message["key"] in self.armed:
                self.happens("judged")
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        except Exception:
            self.note("stand-in failed", traceback.format_exc())
        finally:
            writer.close()

    async def on_read(self, _):
        self.beat = (self.beat + 1) % 65536
        block = (self.number, self.session, self.occurrence, self.phase, self.received if self.phase == 3 else 0, 1)
        if block != self.block:
            self.block, self.mark = block, self.mark + 1
        return block[0], self.beat, *block[1:4], self.mark, self.mark, *block[4:]

    async def on_write(self, message):
        words, cut = message["words"], self.part.get("cut")
        if time.monotonic() < self.cut_until:
            return False
        ours = words[15] == 2 and words[13:15] == [self.session, self.occurrence] and self.phase in (1, 2)
        if ours and self.words[15] != 2:
            if self.happens("result"):
                return False
            telegram = "before" if self.words[13:16] != words[13:16] and words[16] != words[17] else None
            if cut in ("before", "during") and telegram:
                self.part["cut"], self.cut_until = None, time.monotonic() + self.part["wait"] / 2
                if cut == "during":
                    self.words = words[:8] + self.words[8:]
                self.note("the link is cut", cut, "the result")
                return False
        self.words = words
        if ours and words[16] == words[17]:
            seen = self.shown.setdefault(self.occurrence, [])
            if not seen or seen[-1] != (words[2], bytes(struct.pack(">8H", *words[5:13])).hex()):
                seen.append((words[2], bytes(struct.pack(">8H", *words[5:13])).hex()))
                self.note("PLC part", self.number, "occurrence", self.occurrence, "is shown", words[2], "error", words[4])
                if words[2] == 2 and time.monotonic() >= self.due:
                    self.unstored[self.occurrence] = self.generation
            if self.happens("shown"):
                return False
            if cut == "after":
                self.part["cut"], self.cut_until = None, time.monotonic() + self.part["wait"] / 2
                self.note("the link is cut after the result")
                return False
        return True

    async def on_photo(self, message):
        """Answers as the server of this commit: the request key names one photo and one answer, except in a run."""
        data, key, run = message["data"], message["key"], message["run"]
        photo, own = json.loads(data[2:-2]), key in self.armed
        self.requests.append(dict(photo=photo, digest=hashlib.sha256(data).hexdigest(), key=key, run=run, part=message["part"]))
        self.note("server is asked for", key[:40], "in", run, "shot", photo["shot"], "shows", photo["shows"])
        plan = self.part if own and self.armed[key].part == self.number and self.phase in (1, 2) else {}
        how, self.part["answer"] = plan.get("answer") or "at once", None if plan else self.part.get("answer")
        if own and self.happens("asked"):
            return None
        if how == "503":
            return None
        record = self.records.get(key)
        if record and run == PRODUCTION and (record["data"], record["part"]) != (data, message["part"]):
            return dict(verdict=RECHECK, reasons=["http_409"], regions=[], decision_id=None, refusal="idempotency_conflict")
        if not record or run != PRODUCTION:
            number = hashlib.md5(f"{self.plan['seed']}-{len(self.requests)}".encode()).hexdigest()
            stored = RECHECK if photo["shows"] == PASS and self.plan["seed"] % 2 else photo["shows"]   # an older server stores a pass
            record = self.records[key] = dict(data=data, part=message["part"], run=run, id=number, stored=stored,
                                              earlier=(self.records[key]["earlier"] + [self.records[key]["id"]]) if record else [])
        left = max(0, (message["deadline"] or 0) - time.monotonic())
        if how in ("nothing", "lost"):
            await asyncio.sleep(left)
            return None
        if how == "late":
            await asyncio.sleep(left + self.part["wait"] / 2)
        verdict = RECHECK if record["stored"] == PASS else record["stored"]     # as the SDK does with `capture`
        return dict(verdict=verdict, reasons=["capture_unproven"] if verdict != record["stored"] else [], regions=[],
                    decision_id=record["id"], part_id=message["part"], stored=record["stored"])

    async def on_message(self, message):
        self.messages.append((message["topic"], message["message"], message["behind"]))
        found = message["message"]
        self.note("message", message["topic"], found["cycle"], found["verdict"], found["reasons"], (found["decisionId"] or "")[:6])
        self.happens("told")
        return True

    # -------------------------------- the line

    async def until(self, ready, seconds):
        end = time.monotonic() + seconds
        while not ready():
            if time.monotonic() > end:
                return False
            await asyncio.sleep(.004)
        return True

    def words_for(self, phase):
        return self.words[13:16] == [self.session, self.occurrence, phase] and self.words[16] == self.words[17]

    async def one_part(self, part, last):
        self.part = part
        if part["stray"] and self.plan["trigger"] == "hardware":
            self.camera.shoot()
        self.happens("between")
        if part["stray"] and self.plan["trigger"] == "hardware":
            self.camera.shoot()
        await self.until(lambda: self.words[15] == 0 and self.words[:2] == [0, 0] and self.words[4] == 0
                         and self.words[13] == self.session, 3)
        self.camera.delay = part["delay"]
        if part["camera"] == "before":      # a stream that came back late, and looks as steady as before when the part comes
            self.camera.fault = True
            await asyncio.sleep(part["delay"] + .2)
        self.shows = part["shows"]
        self.control[SLOW], self.control[MARKER], self.control[WRITES] = part["slow"], MARKERS.index(part["marker"]), part["writes"]
        self.control[COMMIT] = part.get("commit", False)
        if part["camera"] == "again":
            self.camera.fault = True
        self.number, self.occurrence, self.phase = part["number"], self.occurrence + 1, 1
        self.due = time.monotonic() + .9 * DEADLINE      # gateway.cutoff keeps a tenth for the way to the PLC
        self.note("PLC raises part", self.number, "occurrence", self.occurrence)
        if await self.until(lambda: self.words_for(1), 1):
            self.phase = 2
            self.happens("armed")
            if self.plan["trigger"] == "hardware" and part["camera"] != "lost":
                self.camera.shoot(later=.3 if part["camera"] == "slow" else 0)
                if part["camera"] == "twice":
                    self.camera.shoot()
        await self.until(lambda: self.words_for(2), 1.5)
        if part["plc"] == "waits":
            await asyncio.sleep(part["wait"])
        self.control[MARKER] = 0
        if last and self.plan["last"] == "held":
            return
        if part["plc"] == "gives up" or not self.words_for(2):
            self.received = 3
        else:
            self.received = self.words[2]
        self.phase = 3
        self.note("PLC took", self.received)

    async def collect(self):
        import collector

        line = self

        class Spool(collector.Spool):
            def armed(self):
                found = super().armed()
                if found is not None:
                    line.armed.setdefault(found.token, found)
                return found

            def _place(self, armed, name, data):
                if name.endswith(".jpg"):
                    line.written[hashlib.sha256(data).hexdigest()] = {armed.run}
                return super()._place(armed, name, data)

            def unattributed(self, armed, jpeg, *run):
                line.written[hashlib.sha256(jpeg).hexdigest()] = {armed.run} if armed else line.runs
                super().unattributed(armed, jpeg, *run)

        self.camera = Camera(self)
        worker = collector.Collector(self.camera, Spool(self.folder / "spool"), trigger=self.plan["trigger"], settle=.02,
                                     reconnect_seconds=.02, lost_after=0)
        while True:
            worker.step(wait=0)
            await asyncio.sleep(.004)

    def left_on_file(self, file, query):
        """The rows a process that has ended left, as the next one finds them. One that was killed in a commit leaves a
        journal, and a database with one cannot be opened for reading only: a copy of both is opened as the gateway
        opens it. What cannot be read then is an error, never "not stored"."""
        try:
            with tempfile.TemporaryDirectory(dir=self.folder) as copy:
                for path in (self.folder / file, self.folder / f"{file}-journal"):
                    if path.exists() or not path.name.endswith("-journal"):
                        shutil.copy(path, copy)
                with contextlib.closing(sqlite3.connect(Path(copy) / Path(file).name)) as db:
                    db.row_factory = sqlite3.Row
                    return [dict(row) for row in db.execute(query)]
        except (OSError, sqlite3.Error) as error:
            raise AssertionError(f"{file} cannot be read after gateway {self.generation} ended: {error!r}") from error

    def rows(self, file, query):
        """While a gateway may write: None when it cannot be read just now."""
        try:
            db = sqlite3.connect(f"file:{self.folder / file}?mode=ro", uri=True, timeout=5)
            db.row_factory = sqlite3.Row
            try:
                return [dict(row) for row in db.execute(query)]
            finally:
                db.close()
        except sqlite3.OperationalError:
            return None

    def left(self):
        """What is still on its way in the present run."""
        spool = self.folder / "spool"
        run = "is null" if self.run == PRODUCTION else f"='{self.run}'"
        waiting = [path for name in ("", "taken", "unattributed") if (spool / name).is_dir() for path in (spool / name).iterdir()
                   if path.suffix == ".jpg" and path.name[0] != "." and (name != "unattributed" or f".run-{self.run}." in path.name)]
        return dict(photos=[str(path.relative_to(spool)) for path in waiting],
                    untold=self.rows("spool/receipts.sqlite3", f"select token, name from results where told=0 and run {run}"),
                    messages=self.rows("outbox.sqlite", "select payload from pending"))

    async def settle(self):
        self.part = {}
        self.control[:5] = bytes(5)
        calm = 0
        end = time.monotonic() + 25
        while calm < 8:
            left = self.left()
            calm = calm + 1 if list(left.values()) == [[], [], []] else 0
            assert time.monotonic() < end, f"b: the line did not come to rest: {left}"
            await asyncio.sleep(.03)

    async def play(self):
        server = await asyncio.start_unix_server(self.serve, self.door)
        self.start()
        collect, keep = asyncio.create_task(self.collect()), asyncio.create_task(self.keep())
        try:
            await self.until(lambda: self.words[13] == self.session or collect.done(), 15)
            for part in self.plan["parts"]:
                await self.one_part(part, part is self.plan["parts"][-1])
            await self.settle()
            if self.run != PRODUCTION:
                self.kill()
                self.run = PRODUCTION
                self.start()
                await self.settle()
            if collect.done():
                collect.result()
        finally:
            collect.cancel()
            keep.cancel()
            self.kill()
            server.close()
            if self.disk_back:
                self.disk_back.cancel()
            self.control.close()       # hundreds of lines in one process: none keeps a file open
        self.check()

    def gateway_log(self):
        return "".join(f"\n--- {path.name}\n" + "\n".join(path.read_text(encoding="utf-8").splitlines()[-25:])
                       for path in sorted(self.folder.glob("gateway-*.log")))

    # -------------------------------- what must hold

    def check(self):
        parts = self.left_on_file("spool/receipts.sqlite3", "select * from parts")
        results = {row["token"]: row for row in self.left_on_file("spool/receipts.sqlite3", "select * from results")}
        ids = {}                                   # decision number -> the request it answered
        for key, record in self.records.items():
            ids.update(dict.fromkeys([record["id"], *record["earlier"]], key))
        rejected = {key for key, record in self.records.items() if record["stored"] == REJECT}
        occurrence = {row["token"]: row["occurrence"] for row in results.values() if row["session"]}

        for number, seen in self.shown.items():
            assert all(result != 1 for result, _ in seen), f"a: pass at the PLC in occurrence {number}: {seen}"
            # A process that showed the reject at the deadline without the disk, and died before the disk took it, left no word of
            # it (the limit in gateway.py). The next one asks for the photo again; what it shows is looked at on its own.
            for shown in (seen[:self.forgotten[number]], seen[self.forgotten[number]:]) if number in self.forgotten else (seen,):
                first = next((i for i, (result, _) in enumerate(shown) if result == 2), len(shown))
                assert all(result == 2 for result, _ in shown[first:]), f"b: reject weakened in occurrence {number}: {seen}"
            for result, decision in seen:
                if int(decision, 16):
                    assert occurrence.get(ids.get(decision)) == number, f"c: occurrence {number} was shown {decision} of {ids.get(decision)}"
                assert result != 2 or int(decision, 16), f"c: reject without a decision in occurrence {number}"
        told, chosen = {}, {}
        for topic, message, behind in self.messages:
            cycle, decision = message["cycle"], message["decisionId"]
            assert message["verdict"] != PASS, f"a: pass in a message: {message}"
            assert not behind, f"d: recheck published although its reject was stored: {message}"
            assert message["verdict"] == REJECT or cycle not in told, f"d: recheck published after the reject: {message}"
            if message["verdict"] == REJECT:
                told.setdefault(cycle, []).append(message)
            if decision:
                chosen[cycle] = decision
                own = ids[decision] if not ids[decision].startswith("apart-") else None
                assert own in (cycle, None), f"c: message of {cycle} with the decision of {own}"
                assert (message["partId"] is None) == (own is None), f"b: part missing or guessed: {message}"
                assert own is None or message["partId"] == str(self.armed[own].part), f"c: {message}"
                run = self.records[ids[decision]]["run"]
                assert (topic == "line") == (run == PRODUCTION), f"e: message of {run} on {topic}"
        for key in rejected:
            if self.records[key]["run"] != PRODUCTION:
                continue                           # a run that ended is not followed up
            name = key if key in self.armed else None
            row = results.get(key)
            assert row and row["verdict"] == REJECT, f"b: the server rejected {key}, on record is {row and row['verdict']}"
            assert row["told"] == 1, f"b: nobody was told of the reject of {key}"
            assert any(self.records[key]["id"] == message["decisionId"] for message in told.get(name or row["name"], ())), (
                f"b: no notification of the reject of {key}")
        for row in results.values():
            decision = json.loads(row["decision"])["decision_id"] if row["decision"] else None
            assert not decision or ids[decision] == row["token"], f"c: {row['token']} has the decision of {ids[decision]}"
            if row["verdict"] == REJECT and row["occurrence"] == self.occurrence and self.phase in (1, 2):
                assert self.words[2] == 2 and self.words_for(2), f"b: the PLC still holds {row['token']} and is shown {self.words}"
        for request in self.requests:
            assert request["run"] in self.written[request["digest"]], (
                f"e: shot {request['photo']['shot']} written in {self.written[request['digest']]}, sent in {request['run']}")
            if request["key"] in self.armed:
                assert request["part"] == str(self.armed[request["key"]].part), f"c: {request['key']} was sent as part {request['part']}"
                registered = self.armed[request["key"]].armed_at - (0 if self.plan["trigger"] == "free" else ON_THE_WAY)
                assert request["photo"]["taken"] >= registered, (
                    f"f: shot {request['photo']['shot']} is {registered - request['photo']['taken']:.3f} s older than {request['key']}")
        assert parts and not any("stand-in failed" in entry for entry in self.log)
        self.saw = dict(rejects=len(rejected), shown=sum(s[-1][0] == 2 for s in self.shown.values()),
                        late=sum(len(s) > 1 and s[-1][0] == 2 for s in self.shown.values()),
                        again=len(self.requests) - len(self.records), apart=sum(k.startswith("apart-") for k in self.records),
                        starts=self.generation, runs=len({r["run"] for r in self.requests}),
                        own=sum(k in self.armed for k in self.records))


# ------------------------------------------------------------------ the test

@pytest.fixture(scope="module")
def nursery():
    paths = [str(HERE.parent / name) for name in ("python", "gateway", "collector", "tests")]
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([*paths, os.environ.get("PYTHONPATH", "")]), "PYTHONUTF8": "1"}
    process = subprocess.Popen([sys.executable, __file__], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env)
    yield process
    process.stdin.close()
    process.wait(10)


@pytest.mark.skipif(os.name == "nt", reason="forks the gateway's processes")
@pytest.mark.parametrize("batch", range(BATCHES))
def test_whatever_the_order(tmp_path, nursery, batch):
    seeds = [int(os.environ["MODU_LINE_SEED"])] if "MODU_LINE_SEED" in os.environ else range(batch, SEQUENCES, BATCHES)

    async def run():
        places, failed, saw = asyncio.Semaphore(TOGETHER), [], []

        async def one(seed):
            async with places:
                line = Line(tmp_path / str(seed), nursery, seed, f"{doors}/{seed}")
                try:
                    await line.play()
                    saw.append(line.saw)
                except Exception as error:
                    found = str(error) if isinstance(error, AssertionError) else traceback.format_exc()
                    failed.append(f"seed {seed}: {found}\n{json.dumps(line.plan, ensure_ascii=False)}\n" + "\n".join(line.log) + line.gateway_log())

        await asyncio.gather(*map(one, seeds))
        return failed, saw

    with tempfile.TemporaryDirectory(prefix="line-", dir="/tmp") as doors:   # the path of a socket must be short
        failed, saw = asyncio.run(run())
    total = {name: sum(entry[name] for entry in saw) for name in (saw[0] if saw else ())}
    print("sequences", len(seeds), total)
    assert not failed, f"{len(failed)} of {len(seeds)} sequences\n" + "\n\n".join(failed[:3])
    # The faults must not have kept everything from happening.
    assert len(seeds) == 1 or min(total.values()) > 0 and total["starts"] > 1.2 * len(seeds) and total["shown"] >= len(seeds) / 8, total


@pytest.mark.skipif(os.name == "nt", reason="forks the gateway's processes")
def test_a_gateway_killed_in_the_commit_of_a_reject_left_no_record_of_it(tmp_path, nursery):
    """The end of seed 41: the disk has not taken the reject by the deadline, it goes out all the same, and the process
    is killed at once, while it writes the row. The next one asks again, and the PLC is shown a recheck in between."""
    async def run():
        with tempfile.TemporaryDirectory(prefix="line-", dir="/tmp") as doors:
            line = Line(tmp_path, nursery, 41, f"{doors}/41")
            part = dict(number=1, shows=REJECT, answer="at once", cut=None, kill="shown", run=PRODUCTION, disk=None, refused=0,
                        marker=None, slow=False, camera=None, delay=0, stray=False, plc="takes", wait=0, writes=0, commit=True)
            line.plan.update(trigger="hardware", run=PRODUCTION, parts=[part], last="held")
            line.run, answer = PRODUCTION, line.on_photo

            async def later(message):
                await asyncio.sleep(.1 if line.generation == 2 else 0)   # the PLC sees what the new one says before that
                return await answer(message)
            line.on_photo = later
            await line.play()
            return line
    line = asyncio.run(run())
    told = "\n".join(line.log) + line.gateway_log()
    assert any("nobody has a record of the reject it showed" in entry for entry in line.log), told
    assert line.forgotten == {line.occurrence: 1} and [result for result, _ in line.shown[line.occurrence]] == [2, 3, 2], told


if __name__ == "__main__":
    _nursery()
