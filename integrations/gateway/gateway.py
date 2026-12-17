"""PLC inspection gateway: one part number in, one judged result out, recheck when unsure.

The PLC owns two command words (part number, heartbeat). The gateway owns thirteen status
words (response number, busy, result code, gateway heartbeat, error code, decision id).
A part is inspected only when the PLC raised its number after an idle confirmation while
both heartbeats were alive. Each inspection gets a token that is unique to this trigger
occurrence; it is the request key sent to the server and the name of the frame the camera
collector must deliver, so a photo from another occurrence of the same number can never
be sent for this part. A result is written as pass only when the designated model judged
this frame pass within the deadline. Everything else is recheck.
"""
import argparse
import asyncio
from dataclasses import dataclass, field
import json
import logging
import math
import os
from pathlib import Path
import secrets
import signal
import struct
import threading
import time
import tomllib
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import urlopen

from modu_line import Client
from protocols import INITIAL, transport

LOG = logging.getLogger("modu.gateway")
MODES = ("modbus-client", "modbus-server", "opcua-server", "melsec-3e", "melsec-3e-ascii", "xgt-fenet", "ethernet-ip",
         "ethernet-ip-io")
FAMILY_MODES = ("melsec-3e", "melsec-3e-ascii", "xgt-fenet", "ethernet-ip")
RESULT = {"합격": 1, "불합격": 2, "재검": 3}
# Error codes written to status word 4 and printed in every log line about a part.
OK, E_SYNC, E_UNARMED, E_DEADLINE, E_FAILED = 0, 1, 2, 3, 4


@dataclass(frozen=True)
class Config:
    mode: str
    host: str
    port: int
    inference_url: str
    image: str | None = None
    spool: str | None = None
    certificate: str | None = None
    opcua_certificate: str | None = None
    opcua_key: str | None = None
    opcua_trust: object | None = None
    command: str | None = None
    status: str | None = None
    route: str | None = None
    watchdog: float = 2
    deadline: float = 7
    poll: float = .05
    status_file: str | None = None
    keep_frames: int = 200
    io_port: int = 2222

    def __post_init__(self):
        if (self.mode not in MODES or not isinstance(self.host, str) or not self.host.strip()
                or type(self.port) is not int or not 0 < self.port < 65536):
            raise ValueError("invalid PLC endpoint")
        target = urlsplit(self.inference_url)
        if target.scheme not in ("https", "http") or not target.hostname or target.username or target.fragment:
            raise ValueError("invalid inference URL")
        if not all(type(x) in (float, int) and math.isfinite(x) for x in (self.poll, self.deadline, self.watchdog)) or not (
                .01 <= self.poll < self.watchdog / 3 and .1 <= self.watchdog <= 30 and self.poll < self.deadline <= 120):
            raise ValueError("invalid timing")
        if (self.image is None) == (self.spool is None):
            raise ValueError("set exactly one of image and spool")
        if self.image is not None:
            if self.image.count("{trigger}") != 1:
                raise ValueError("image path must include {trigger}")
            source = urlsplit(self.image)
            if not (Path(self.image).is_absolute() or (source.scheme in ("http", "https") and source.hostname)):
                raise ValueError("expected absolute path or HTTP image URL")
        if self.spool is not None and not Path(self.spool).is_absolute():
            raise ValueError("spool must be an absolute folder")
        if type(self.keep_frames) is not int or not 0 <= self.keep_frames <= 100000:
            raise ValueError("keep_frames must be 0 to 100000")
        if type(self.io_port) is not int or not 0 < self.io_port < 65536:
            raise ValueError("io_port must be a UDP port")
        if self.opcua_certificate or self.opcua_key or self.opcua_trust:
            if self.mode != "opcua-server" or not (self.opcua_certificate and self.opcua_key and self.opcua_trust):
                raise ValueError("signed OPC UA needs mode opcua-server with opcua_certificate, opcua_key and opcua_trust")


class Part:
    """One trigger occurrence. The token never repeats, so neither does the request key."""

    def __init__(self, seq, token, deadline_at):
        self.seq, self.token, self.deadline_at = seq, token, deadline_at
        self.armed_at = time.monotonic()
        self.closed = threading.Event()

    def remaining(self):
        return self.deadline_at - time.monotonic()


def _move(source, folder, name):
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / name
    os.replace(source, target)
    return target


class Retention:
    """inspected/ and discarded/ keep the latest `keep` frames each, for troubleshooting.

    The server stores the photo of every inspection with its decision, so the gateway does not
    need every frame; without a bound the folders would grow by one file per part forever.
    """

    EVERY = 20

    def __init__(self, keep):
        self.keep = keep
        self.closed = 0

    def after_close(self, *folders):
        self.closed += 1
        if self.keep and self.closed % self.EVERY:
            return
        for folder in folders:
            prune(folder, self.keep)


def prune(folder, keep):
    try:
        entries = [entry for entry in os.scandir(folder) if entry.is_file(follow_symlinks=False)]
    except FileNotFoundError:
        return 0
    if len(entries) <= keep:
        return 0
    entries.sort(key=lambda entry: (entry.stat(follow_symlinks=False).st_mtime_ns, entry.name))
    removed = 0
    for entry in entries[:len(entries) - keep]:
        try:
            os.unlink(entry.path)
            removed += 1
        except FileNotFoundError:
            pass
    return removed


class SpoolFrames:
    """Handshake with the camera collector through one local folder.

    armed.json names the part and token the gateway is waiting for, written atomically
    before the PLC is told the gateway is busy. The collector writes `<token>.jpg` only for
    a token it saw armed, and `<token>.ambiguous` if a second frame arrived for it.
    """

    def __init__(self, folder, keep=200):
        self.folder = Path(folder)
        self.lock = threading.Lock()
        self.current = None
        self.retention = Retention(keep)

    def _publish(self, payload):
        self.folder.mkdir(parents=True, exist_ok=True)
        temporary = self.folder / ".armed.json.tmp"
        temporary.write_text(json.dumps(payload))
        os.replace(temporary, self.folder / "armed.json")

    def startup(self):
        self._publish({"part": 0, "token": None})
        for path in self.folder.glob("*"):
            if path.is_file() and path.suffix in (".jpg", ".ambiguous"):
                _move(path, self.folder / "discarded", path.name)
        for name in ("inspected", "discarded"):
            prune(self.folder / name, self.retention.keep)

    def arm(self, part):
        with self.lock:
            self.current = part.token
            self._publish({"part": part.seq, "token": part.token, "armedAt": part.armed_at,
                           "deadlineAt": part.deadline_at})

    def close(self, part):
        with self.lock:
            if self.current == part.token:
                self.current = None
                self._publish({"part": 0, "token": None})
        # Nothing is armed now, so any frame or marker left in the spool is late or stray.
        for path in list(self.folder.glob("*.jpg")) + list(self.folder.glob("*.ambiguous")):
            try:
                _move(path, self.folder / "discarded", path.name)
            except FileNotFoundError:
                pass
        self.retention.after_close(self.folder / "inspected", self.folder / "discarded")

    def discard(self, seq):
        return None

    def ambiguous(self, part):
        return (self.folder / f"{part.token}.ambiguous").exists()

    def take(self, part):
        path = self.folder / f"{part.token}.jpg"
        while True:
            if self.ambiguous(part):
                raise ValueError("more than one frame for one part")
            try:
                moved = _move(path, self.folder / "inspected", path.name)
            except FileNotFoundError:
                if part.closed.is_set() or part.remaining() <= 0:
                    raise TimeoutError("camera frame late")
                time.sleep(.005)
                continue
            return moved.read_bytes(), f"{part.seq}.jpg"


class TemplateFrames:
    """A photo the camera software publishes as `{trigger}` before the PLC raises the number.

    A file is moved out of the camera folder as soon as it is read, so the next use of the
    same number needs a new photo. A file still there when its part closed without
    inspection is moved to `discarded/`. A URL is polled until the deadline.
    """

    LIMIT = 32 * 1024 * 1024

    def __init__(self, template, deadline, keep=200):
        self.template, self.deadline = template, deadline
        self.is_file = Path(template).is_absolute()
        self.folder = Path(template).parent if self.is_file else None
        self.retention = Retention(keep)

    def path(self, seq):
        return Path(self.template.replace("{trigger}", str(seq)))

    def startup(self):
        if self.is_file and self.folder.is_dir():
            pattern = Path(self.template).name.replace("{trigger}", "*")
            for path in self.folder.glob(pattern):
                if path.is_file():
                    _move(path, self.folder / "discarded", f"startup-{path.name}")
            for name in ("inspected", "discarded"):
                prune(self.folder / name, self.retention.keep)

    def arm(self, part):
        return None

    def ambiguous(self, part):
        return False

    def discard(self, seq):
        if self.is_file:
            path = self.path(seq)
            try:
                _move(path, self.folder / "discarded", f"{int(time.time())}-{path.name}")
            except FileNotFoundError:
                pass

    def close(self, part):
        self.discard(part.seq)
        if self.is_file:
            self.retention.after_close(self.folder / "inspected", self.folder / "discarded")

    def take(self, part):
        if self.is_file:
            path = self.path(part.seq)
            while True:
                try:
                    moved = _move(path, self.folder / "inspected", f"{part.token}{path.suffix}")
                    break
                except FileNotFoundError:
                    if part.closed.is_set() or part.remaining() <= 0:
                        raise TimeoutError("camera frame late")
                    time.sleep(.005)
            data = moved.read_bytes()
        else:
            url = self.template.replace("{trigger}", str(part.seq))
            while True:
                try:
                    with urlopen(url, timeout=max(.05, min(2, part.remaining()))) as stream:
                        data = stream.read(self.LIMIT + 1)
                    break
                except HTTPError as error:
                    if error.code != 404 or part.closed.is_set() or part.remaining() <= 0:
                        raise
                    time.sleep(.02)
        if not 0 < len(data) <= self.LIMIT:
            raise ValueError("invalid image size")
        return data, f"{part.seq}.jpg"


class Inspector:
    """Runs in a worker thread per part: wait for this part's frame, then ask the server."""

    def __init__(self, client, frames):
        self.client, self.frames = client, frames

    def arm(self, part):
        self.frames.arm(part)

    def close(self, part):
        part.closed.set()
        self.frames.close(part)

    def discard(self, seq):
        self.frames.discard(seq)

    def confirm(self, part):
        """Last check before a result is written: no second frame arrived for this part."""
        return not self.frames.ambiguous(part)

    def __call__(self, part):
        data, name = self.frames.take(part)
        decision = self.client.inspect_bytes(data, name, request_id=part.token, part_id=str(part.seq))
        if self.frames.ambiguous(part):
            raise ValueError("more than one frame for one part")
        return decision


def inspect(config, client, seq):
    """One photo for one trigger number, outside the PLC cycle (kept for scripts and tests)."""
    part = Part(seq, f"manual-{secrets.token_hex(4)}-{seq}", time.monotonic() + config.deadline)
    return Inspector(client, TemplateFrames(config.image, config.deadline))(part)


def decision_words(decision_id):
    raw = bytes.fromhex(decision_id or "")
    if len(raw) != 16:
        raise ValueError("missing decision")
    return list(struct.unpack(">8H", raw))


class Health:
    """Small JSON status for doctor and the line status card. Never holds the key."""

    def __init__(self, path, mode):
        self.path = Path(path) if path else None
        self.mode = mode
        self.data = {"mode": mode, "parts": 0, "passes": 0, "rechecks": 0, "rejects": 0,
                     "lastError": None, "lastPart": None}
        self.written = 0

    def update(self, **values):
        self.data.update(values)

    def flush(self, force=False):
        if self.path is None:
            return
        now = time.monotonic()
        if not force and now - self.written < 1:
            return
        self.written = now
        self.data["updatedAt"] = time.time()
        temporary = self.path.with_suffix(".tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_text(json.dumps(self.data, ensure_ascii=False))
            os.replace(temporary, self.path)
        except OSError:
            LOG.warning("status file not written")


async def serve(link, config, inspect_one, *, health=None):
    """The PLC cycle. Returns only by exception; the caller reconnects."""
    run = secrets.token_hex(4)
    counter = 0
    arm_hook = getattr(inspect_one, "arm", None)
    close_hook = getattr(inspect_one, "close", None)
    discard_hook = getattr(inspect_one, "discard", None)
    confirm_hook = getattr(inspect_one, "confirm", None)
    health = health or Health(None, config.mode)
    clock = time.monotonic
    armed = False
    pending = None
    part = None
    active = None
    seen = None
    live = False
    tick = 0
    last_id = [0] * 8
    # A trigger already present at start belongs to a cycle this process did not arm.
    # It is a recheck, never a pass, until the PLC returns to 0 and the heartbeat moves.
    synced = False
    status = INITIAL.copy()
    changed = clock()

    def close_part(outcome, error):
        nonlocal part
        if part is None:
            return
        elapsed = clock() - part.armed_at
        LOG.info("part=%d token=%s result=%d error=%d seconds=%.3f", part.seq, part.token, outcome, error, elapsed)
        health.update(lastPart=part.seq, lastError=error, parts=health.data["parts"] + 1)
        key = {1: "passes", 2: "rejects"}.get(outcome, "rechecks")
        health.data[key] += 1
        if close_hook:
            close_hook(part)
        part = None

    async def publish():
        nonlocal tick
        tick = (tick + 1) % 65536
        status[3] = tick
        await asyncio.wait_for(link.write(status.copy()), config.watchdog)

    try:
        while True:
            seq, heartbeat = await asyncio.wait_for(link.read(), config.watchdog)
            if not all(type(x) is int and 0 <= x <= 65535 for x in (seq, heartbeat)):
                raise ValueError("invalid PLC command")
            now = clock()
            if seen != heartbeat:
                live = seen is not None
                seen, changed = heartbeat, now
            elif now - changed >= config.watchdog:
                if live:
                    LOG.warning("error=%d PLC heartbeat stopped at %d", E_SYNC, heartbeat)
                live = False
            if pending is not None and pending.done() and active is None:
                if not pending.cancelled():
                    pending.exception()
                pending = None
            if not synced:
                synced = True
                if seq != 0:
                    LOG.warning("part=%d error=%d trigger already raised at start", seq, E_UNARMED)
                    active = seq
                    armed = False
                    if discard_hook:
                        discard_hook(seq)
                    status = [seq, 0, 3, tick, E_UNARMED] + last_id
                    await publish()
                    await asyncio.sleep(config.poll)
                    continue
            if not live or seq == 0:
                if status[4] == E_DEADLINE and active not in (None, 0) and seq == active:
                    # The deadline already closed this part. A late pass must not replace it,
                    # and a stopped heartbeat must not clear the recheck either.
                    status[1], status[2] = 0, 3
                else:
                    if part is not None:
                        LOG.warning("part=%d error=%d abandoned (trigger=%d live=%s)", part.seq, E_SYNC, seq, live)
                        close_part(3, E_SYNC)
                    active = None
                    armed = live and seq == 0 and pending is None
                    status = [0, 0, 3, tick, OK if armed else E_SYNC] + last_id
            elif active != seq:
                active = seq
                status = [seq, 0, 3, tick, E_UNARMED] + last_id
                if armed and pending is None:
                    counter += 1
                    part = Part(seq, f"{run}-{counter}-{seq}", clock() + config.deadline)
                    if arm_hook:
                        arm_hook(part)
                    pending = asyncio.create_task(asyncio.to_thread(inspect_one, part))
                    status[1:3] = [1, 3]
                    status[4] = OK
                else:
                    LOG.warning("part=%d error=%d trigger without idle confirmation", seq, E_UNARMED)
                    if discard_hook:
                        discard_hook(seq)
                armed = False
            elif status[1]:
                if clock() >= part.deadline_at:
                    status[1], status[2], status[4] = 0, 3, E_DEADLINE
                    pending.cancel()
                    pending = None
                    close_part(3, E_DEADLINE)
                elif pending.done():
                    status[1] = 0
                    try:
                        decision = pending.result()
                        words = decision_words(decision.decision_id)
                        code = RESULT[decision.verdict]
                        if confirm_hook and not confirm_hook(part):
                            raise ValueError("more than one frame for one part")
                        last_id = words
                        status[5:] = last_id
                        status[2] = code
                        close_part(code, OK)
                    except Exception as error:
                        status[2], status[4] = 3, E_FAILED
                        LOG.warning("part=%d error=%d %s: %s", part.seq, E_FAILED, type(error).__name__, error)
                        close_part(3, E_FAILED)
                    pending = None
            await publish()
            health.update(live=live, trigger=seq, heartbeatAge=round(clock() - changed, 3), error=status[4])
            health.flush()
            await asyncio.sleep(config.poll)
    finally:
        if part is not None:
            close_part(3, E_SYNC)
        try:
            await asyncio.wait_for(link.write(INITIAL.copy()), config.watchdog)
        except Exception:
            pass
        finally:
            if pending:
                await asyncio.gather(pending, return_exceptions=True)


def open_link(config):
    if config.mode == "ethernet-ip-io":
        from enip_io import open_adapter
        return open_adapter(config.host, config.port, config.io_port)
    if config.mode in FAMILY_MODES:
        from families import open_family
        return open_family(config.mode, config.host, config.port, command=config.command, status=config.status,
                           route=config.route, timeout=min(2.0, config.watchdog))
    trust = config.opcua_trust
    if isinstance(trust, str):
        trust = sorted(str(path) for path in Path(trust).glob("*.pem") if "-key" not in path.name)
    return transport(config.mode, config.host, config.port,
                     certificate=config.opcua_certificate, private_key=config.opcua_key,
                     trusted_clients=trust)


def frames_for(config):
    if config.spool:
        return SpoolFrames(config.spool, config.keep_frames)
    return TemplateFrames(config.image, config.deadline, config.keep_frames)


async def main(config):
    client = Client(config.inference_url, os.environ["MODU_LINE_KEY"], config.certificate,
                    timeout=config.deadline)
    frames = frames_for(config)
    frames.startup()
    inspector = Inspector(client, frames)
    health = Health(config.status_file, config.mode)
    while True:
        try:
            async with open_link(config) as link:
                health.update(connected=True, linkError=None)
                LOG.info("PLC link open mode=%s", config.mode)
                await serve(link, config, inspector, health=health)
        except Exception as error:
            LOG.warning("error=%d PLC link lost: %s: %s", E_SYNC, type(error).__name__, error)
            health.update(connected=False, lastError=E_SYNC, linkError=type(error).__name__)
            health.flush(force=True)
            await asyncio.sleep(1)


def load(path):
    with Path(path).open("rb") as handle:
        raw = tomllib.load(handle)
    return Config(**raw)


async def run(config):
    # systemd stops the unit with SIGTERM. Cancelling lets serve() write the not-ready frame
    # (busy 0, recheck, error 1) before the process exits.
    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, asyncio.current_task().cancel)
    try:
        await main(config)
    except asyncio.CancelledError:
        LOG.info("gateway stopped")


class _ProtocolErrorsOnOneLine(logging.Filter):
    """asyncua logs a full traceback when a client sends a malformed or out-of-order chunk.

    The library then closes the connection as OPC UA Part 6 requires, the gateway sees the link drop
    and answers recheck. That is a network event, not a gateway fault, so it is logged as one warning
    line. Any other exception keeps its traceback.
    """

    def filter(self, record):
        error = record.exc_info[1] if record.exc_info else None
        if error is not None and any(kind.__name__ == "UaError" for kind in type(error).__mro__):
            record.msg = "%s: %s: %s" % (record.getMessage(), type(error).__name__, error)
            record.args = ()
            record.exc_info = record.exc_text = None
            record.levelno, record.levelname = logging.WARNING, "WARNING"
        return True


def configure_logging():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    for handler in logging.getLogger().handlers:
        handler.addFilter(_ProtocolErrorsOnOneLine())
    # asyncua logs every read and write request at INFO; one line per PLC poll buries the part log.
    logging.getLogger("asyncua").setLevel(logging.WARNING)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("config", type=Path)
    configure_logging()
    asyncio.run(run(load(parser.parse_args().config)))
