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
from contextlib import nullcontext
from dataclasses import dataclass, replace
from glob import escape
import json
import logging
import math
import os
from pathlib import Path
import re
import secrets
import signal
import struct
import sys
import threading
import time
import tomllib
import unicodedata
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import urlopen

from line_platform import WINDOWS, PowerSession, read_frame, replace_file, require_endpoints, sharing_error, spool_lock
from modu_line import Client, Decision
from protocols import INITIAL, transport

LOG = logging.getLogger("modu.gateway")
MODES = ("modbus-client", "modbus-server", "opcua-server", "melsec-3e", "melsec-3e-ascii", "xgt-fenet", "ethernet-ip",
         "ethernet-ip-io")
FAMILY_MODES = ("melsec-3e", "melsec-3e-ascii", "xgt-fenet", "ethernet-ip")
RESULT = {"합격": 1, "불합격": 2, "재검": 3}
# Error codes written to status word 4 and printed in every log line about a part.
OK, E_SYNC, E_UNARMED, E_DEADLINE, E_FAILED = 0, 1, 2, 3, 4
# A commissioning run starts the gateway with its run id (systemd: this variable; Windows: a service start
# argument). It is never read from a configuration file, so any later restart is back in production.
COMMISSIONING_ENV = "MODU_LINE_COMMISSIONING"


def commissioning_run(value):
    """The run id when it is well formed, else ValueError. None and empty mean production."""
    if not value:
        return None
    if not isinstance(value, str) or len(value) != 16 or any(c not in "0123456789abcdef" for c in value):
        raise ValueError("시운전 실행 번호 형식이 올바르지 않습니다.")
    return value
RECHECK, NOT_READY = "재검", "준비 안 됨"  # verdicts of notifications without a model decision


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
    send_margin: float | None = None
    poll: float = .05
    status_file: str | None = None
    keep_frames: int = 200
    io_port: int = 2222
    part_code: str | None = None
    code_wait: float = .1
    mqtt: dict | None = None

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
        if self.send_margin is not None and not (type(self.send_margin) in (float, int)
                                                 and 0 <= self.send_margin <= self.deadline / 2):
            raise ValueError("send_margin은 0초 이상, deadline의 절반 이하여야 합니다.")
        if (self.image is None) == (self.spool is None):
            raise ValueError("set exactly one of image and spool")
        if self.part_code not in (None, "photo", "camera", "both") or (self.part_code and not self.spool):
            raise ValueError("부품 코드 방식과 스풀 경로를 확인하십시오.")
        if type(self.code_wait) not in (float, int) or not 0 < self.code_wait <= 2:
            raise ValueError("코드 카메라 대기 시간은 0초보다 크고 2초 이하여야 합니다.")
        if self.mqtt is not None:
            from mqtt_output import validate
            validate(self.mqtt)
        if self.image is not None:
            if self.image.count("{trigger}") != 1:
                raise ValueError("image path must include {trigger}")
            source = urlsplit(self.image)
            if not (Path(self.image).is_absolute() or (source.scheme in ("http", "https") and source.hostname)):
                raise ValueError("expected absolute path or HTTP image URL")
            if not Path(self.image).is_absolute() and (
                    source.fragment or "{trigger}" not in source.path + "?" + source.query):
                # A fragment never reaches the camera server: every trigger would fetch the same photo.
                raise ValueError("image URL must carry {trigger} in its path or query, without a fragment")
        if self.spool is not None and not Path(self.spool).is_absolute():
            raise ValueError("spool must be an absolute folder")
        if type(self.keep_frames) is not int or not 0 <= self.keep_frames <= 100000:
            raise ValueError("keep_frames must be 0 to 100000")
        if type(self.io_port) is not int or not 0 < self.io_port < 65536:
            raise ValueError("io_port must be a UDP port")
        if self.opcua_certificate or self.opcua_key or self.opcua_trust:
            if self.mode != "opcua-server" or not (self.opcua_certificate and self.opcua_key and self.opcua_trust):
                raise ValueError("signed OPC UA needs mode opcua-server with opcua_certificate, opcua_key and opcua_trust")
        if overlapping(self.status_file, (self.mqtt or {}).get("outbox"), self.spool):
            raise ValueError("상태 파일, MQTT 대기열과 스풀 폴더는 서로 겹치지 않는 위치에 두십시오.")


def cutoff(config):
    """Seconds after the trigger at which the gateway stops: a pass must be written and confirmed by then.

    The margin before the part's deadline is for the PLC network and the PLC's scan."""
    margin = getattr(config, "send_margin", None)
    return config.deadline - (min(.3, config.deadline / 10) if margin is None else margin)


def _place(path):
    """One spelling per location: links, short names, case and Unicode form resolved."""
    return unicodedata.normalize("NFC", os.path.normcase(os.path.realpath(path))).casefold()


def overlapping(status_file, outbox, spool):
    """The status file (and its temporary file), the outbox (and SQLite's side files) and the spool
    folder must never share a location: the status flush replaces its file, the gateway clears the spool."""
    owners = {}
    files = [(status_file, "status", ("", )), (outbox, "outbox", ("", "-journal", "-wal", "-shm", ".production.lost",
                                                                       ".commissioning.lost"))]
    for path, owner, suffixes in files:
        if not path:
            continue
        names = [str(path) + suffix for suffix in suffixes]
        if owner == "status":
            names.append(str(Path(path).with_suffix(".tmp")))
        for name in names:
            if owners.setdefault(_place(name), owner) != owner:
                return True
    if status_file and outbox and _place(status_file).startswith(_place(str(outbox) + ".to-")):
        return True  # the queue of a later recipient (mqtt_output.OTHER_RECIPIENT)
    if spool:
        folder = _place(spool).rstrip(os.sep) + os.sep
        if any(place == folder[:-1] or place.startswith(folder) for place in owners):
            return True
    return False


class Part:
    """One trigger occurrence. The token never repeats, so neither does the request key."""

    def __init__(self, seq, token, deadline_at):
        self.seq, self.token, self.deadline_at = seq, token, deadline_at
        self.armed_at = time.monotonic()
        self.closed = threading.Event()
        self.code_conflict = False   # the code camera's second or unverified frame is in the decision
        self.code_unreadable = False
        self.second_frame = False  # a second frame or late marker was quarantined when the part closed
        self.released = False      # the frame source let go of this part (withdrawn, cleaned up)
        self.identity = None    # the gateway's own part number: the code it read, or the trigger without codes
        self.seen_code = None   # without an identity: the one code a camera read, to name a non-pass only
        self.notified = False   # an MQTT notification was handed over for this part

    def remaining(self):
        return self.deadline_at - time.monotonic()


class Refused(ValueError):
    """An inspection the line must not act on, with the reason the notification carries."""

    def __init__(self, reason, message):
        super().__init__(message)
        self.reason = reason


def _move(source, folder, name):
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / name
    replace_file(source, target)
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
    a token it saw armed, `<token>.ambiguous` if a second frame arrived for it, and
    `<token>.untimed` if a frame may be this part's but its exposure time is not verified.
    Before a result is written the token is withdrawn and the part confirmed under the spool
    lock the collectors also take (see `confirm`); anything for the token found afterwards is
    quarantined in `discarded/`.
    """

    SUFFIXES = (".jpg", ".ambiguous", ".untimed", ".photocode", ".cameracode", ".codeambiguous", ".codeuntimed")
    SECOND = (".ambiguous", ".untimed", ".codeambiguous", ".codeuntimed")
    LOCK_SECONDS = .1

    def __init__(self, folder, keep=200, part_code=None, code_wait=.1):
        self.part_code, self.code_wait = part_code, code_wait
        self.folder = Path(folder)
        self.lock = threading.Lock()
        self.current = None
        self.retention = Retention(keep)

    def _publish(self, payload):
        self.folder.mkdir(parents=True, exist_ok=True)
        temporary = self.folder / ".armed.json.tmp"
        temporary.write_text(json.dumps(payload), encoding="utf-8")
        replace_file(temporary, self.folder / "armed.json")

    def startup(self):
        self._publish({"part": 0, "token": None})
        for path in self.folder.glob("*"):
            if path.is_file() and path.suffix in self.SUFFIXES:
                _move(path, self.folder / "discarded", path.name)
        for name in ("inspected", "discarded"):
            prune(self.folder / name, self.retention.keep)

    def arm(self, part):
        with self.lock:
            self.current = part.token
            self._publish({"part": part.seq, "token": part.token, "armedAt": part.armed_at,
                           "deadlineAt": part.deadline_at, "partCode": self.part_code})

    def withdraw(self, part):
        with self.lock:
            if self.current == part.token:
                self.current = None
                self._publish({"part": 0, "token": None})

    def confirm(self, part):
        """Withdraw the token, then check that no camera produced a second frame for it.

        Both happen under the spool lock. A collector checks that the token is armed and puts
        its file in place under the same lock, so every file it began for this token is
        visible here and none can follow. A lock this side cannot get in time is a recheck.
        """
        with spool_lock(self.folder, min(self.LOCK_SECONDS, max(0, part.remaining()))) as held:
            self.withdraw(part)
            if not held:
                raise Refused("inspection_error", "spool lock not obtained")
            return not part.second_frame and not self.ambiguous(part) and not (
                self.folder / f"{part.token}.untimed").exists() and (
                part.code_conflict or not (self.conflicting_code(part) or self.untimed(part)))

    def close(self, part):
        self.withdraw(part)
        # Nothing is armed now, so any frame or marker left in the spool is late or stray.
        for path in [p for p in self.folder.iterdir() if p.suffix in self.SUFFIXES]:
            # A marker that appeared after the confirmation. A code camera's marker seen before
            # it already weakened the decision (code_conflict).
            if path.stem == part.token and path.suffix in self.SECOND and not (
                    path.suffix in (".codeambiguous", ".codeuntimed") and part.code_conflict):
                part.second_frame = True
            try:
                _move(path, self.folder / "discarded", path.name)
            except FileNotFoundError:
                pass
            except PermissionError as error:
                if not sharing_error(error):
                    raise
                LOG.warning("stray frame locked during cleanup")
        self.retention.after_close(self.folder / "inspected", self.folder / "discarded")

    def discard(self, seq):
        return None

    def ambiguous(self, part):
        return (self.folder / f"{part.token}.ambiguous").exists()

    def untimed(self, part):
        return (self.folder / f"{part.token}.untimed").exists() or (
            self.part_code in ("camera", "both") and (self.folder / f"{part.token}.codeuntimed").exists())

    def conflicting_code(self, part):
        return self.part_code in ("camera", "both") and (self.folder / f"{part.token}.codeambiguous").exists()

    def identity(self, part):
        photo = self.folder / f"{part.token}.photocode"
        if not self.part_code:
            # A code-enabled collector refused this gateway's configuration.
            return (None, "code_configuration") if photo.exists() else (str(part.seq), None)
        paths = [photo] if self.part_code != "camera" or photo.exists() else []
        if self.part_code != "photo":
            camera = self.folder / f"{part.token}.cameracode"
            untimed = self.folder / f"{part.token}.codeuntimed"
            # Never spend the whole inspection budget waiting for an offline camera.
            until = time.monotonic() + min(self.code_wait, part.remaining() / 4)
            while (not camera.exists() and not untimed.exists() and time.monotonic() < until
                   and not part.closed.is_set()):
                time.sleep(.002)
            paths.append(camera)
        if self.conflicting_code(part):
            return None, "second_frame"
        if self.untimed(part):
            return None, "camera_clock_unverified"
        codes = set()
        for path in paths:
            code, reason = self._read_code(path, part)
            if reason:
                return None, reason
            codes.add(code)
        return (codes.pop()[0], None) if len(codes) == 1 else (None, "code_conflict")

    @staticmethod
    def _read_code(path, part):
        """The code one camera read for this part, with its declared character encoding, or a reason."""
        try:
            data = json.loads(read_frame(path))
            code = data["code"]
            if data["token"] != part.token:
                return None, "code_unreadable"
            if data["reason"] in ("code_conflict", "code_configuration"):
                return None, data["reason"]
            if (data["reason"] is not None or not isinstance(code, str) or not 0 < len(code) <= 128
                    or not code.isprintable() or code.strip() != code):
                return None, "code_unreadable"
            # The same code means the same bytes under the same declared character encoding.
            return (code, tuple(data.get("eci") or ())), None
        except (OSError, KeyError, ValueError, TypeError):
            return None, "code_unreadable"

    def seen_code(self, part):
        """The one code any camera read for a part that ends without a confirmed identity, else None.

        Only names a result that is not a pass, so that it replaces an earlier pass for that code.
        """
        codes = set()
        for suffix in (".photocode", ".cameracode") if self.part_code else ():
            path = self.folder / f"{part.token}{suffix}"
            code = self._read_code(path, part)[0] if path.exists() else None
            if code:
                codes.add(code)
        return codes.pop()[0] if len(codes) == 1 else None

    def take(self, part):
        path = self.folder / f"{part.token}.jpg"
        while True:
            if self.ambiguous(part):
                raise Refused("second_frame", "more than one frame for one part")
            if (self.folder / f"{part.token}.untimed").exists():
                raise Refused("camera_clock_unverified", "the camera clock check could not date this frame")
            try:
                moved = _move(path, self.folder / "inspected", path.name)
            except FileNotFoundError:
                if part.closed.is_set() or part.remaining() <= 0:
                    raise TimeoutError("camera frame late")
                time.sleep(.005)
                continue
            return read_frame(moved), f"{part.seq}.jpg"


class TemplateFrames:
    """A photo the camera software publishes as `{trigger}` before the PLC raises the number.

    A file is moved out of the camera folder as soon as it is read, so the next use of the
    same number needs a new photo. A file still there when its part closed without
    inspection is moved to `discarded/`, and so is every photo matching the template that was
    left from before a restart. `{trigger}` may also name a folder (Linux only); `inspected/`
    and `discarded/` are then kept in the folder above it. File names are always literal:
    brackets and other pattern characters in them mean nothing. A URL is polled until the
    deadline; it must carry `{trigger}` in its path or query (see Config).
    """

    LIMIT = 32 * 1024 * 1024

    def __init__(self, template, deadline, keep=200):
        self.template, self.deadline = template, deadline
        self.is_file = Path(template).is_absolute()
        self.folder = self.pattern = None
        if self.is_file:
            parts = Path(template).parts
            fixed = next(i for i, part in enumerate(parts) if "{trigger}" in part)
            self.folder = Path(*parts[:fixed])
            self.pattern = parts[fixed:]
        self.retention = Retention(keep)

    def path(self, seq):
        return Path(self.template.replace("{trigger}", str(seq)))

    def _stored(self, path):
        # Unique within discarded/ even when the number names a folder.
        return "-".join(path.relative_to(self.folder).parts)

    def startup(self):
        if not (self.is_file and self.folder.is_dir()):
            return
        # The glob only narrows the search; each match must equal the template with digits.
        glob = "/".join(escape(part).replace(escape("{trigger}"), "*") for part in self.pattern)
        exact = re.compile("/".join(re.escape(part).replace(re.escape("{trigger}"), "[0-9]+")
                                    for part in self.pattern))
        for path in self.folder.glob(glob):
            if path.is_file() and exact.fullmatch(path.relative_to(self.folder).as_posix()):
                _move(path, self.folder / "discarded", f"startup-{self._stored(path)}")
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
                _move(path, self.folder / "discarded", f"{int(time.time())}-{self._stored(path)}")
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
            data = read_frame(moved)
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

    def seen_code(self, part):
        return self.frames.seen_code(part) if isinstance(self.frames, SpoolFrames) else None

    def confirm(self, part):
        """Last check before a result is written: no second frame arrived for this part.

        With the spool this first withdraws the part from the collectors (see SpoolFrames)."""
        if isinstance(self.frames, SpoolFrames):
            return self.frames.confirm(part)
        return not part.second_frame and not self.frames.ambiguous(part)

    def __call__(self, part):
        data, name = self.frames.take(part)
        identity, reason = self.frames.identity(part) if isinstance(self.frames, SpoolFrames) else (str(part.seq), None)
        part.identity = identity
        part.code_conflict = reason in ("second_frame", "camera_clock_unverified")
        decision = self.client.inspect_bytes(data, name, request_id=part.token, part_id=identity,
                                             deadline=part.deadline_at)
        if self.frames.ambiguous(part):
            raise Refused("second_frame", "more than one frame for one part")
        if isinstance(self.frames, SpoolFrames) and (self.frames.conflicting_code(part) or self.frames.untimed(part)):
            # The code camera sent another frame while the server judged: the decision cannot pass.
            part.code_conflict = True
            reason = "second_frame" if self.frames.conflicting_code(part) else "camera_clock_unverified"
        if reason:
            part.code_unreadable = reason == "code_unreadable"
            LOG.warning("part=%d review=%s", part.seq, reason)
            # Only a would-be pass is weakened. A reject stays a reject, with the code reason added.
            verdict = "불합격" if decision.verdict == "불합격" else "재검"
            return replace(decision, verdict=verdict, reasons=[reason, *decision.reasons])
        if decision.verdict == "합격" and (not identity or getattr(decision, "part_id", None) != identity):
            raise Refused("part_unverified", "the pass does not name this part")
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

    def __init__(self, path, mode, commissioning=None):
        self.path = Path(path) if path else None
        self.mode = mode
        # lastPart, lastResult and lastError are the response number, result word and error word of the
        # last frame that closed a trigger, for a one-to-one comparison with what the PLC received.
        self.data = {"mode": mode, "instance": secrets.token_hex(8), "parts": 0, "passes": 0, "rechecks": 0, "rejects": 0, "late": 0,
                     "lastError": None, "lastPart": None, "lastResult": None, "commissioning": commissioning}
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
            temporary.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")
            os.replace(temporary, self.path)
        except OSError:
            LOG.warning("status file not written")


async def serve(link, config, inspect_one, *, health=None, publisher=None):
    """The PLC cycle. Returns only by exception; the caller reconnects."""
    run = secrets.token_hex(4)
    counter = 0
    arm_hook = getattr(inspect_one, "arm", None)
    close_hook = getattr(inspect_one, "close", None)
    discard_hook = getattr(inspect_one, "discard", None)
    confirm_hook = getattr(inspect_one, "confirm", None)
    code_hook = getattr(inspect_one, "seen_code", None)
    health = health or Health(None, config.mode)
    codes = getattr(config, "part_code", None)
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

    def note_code(target):
        # The code files are quarantined when the part closes, so they are read before that.
        if codes and code_hook and target.identity is None and not target.released:
            target.seen_code = code_hook(target)

    def release():
        # Let the frame source go of the part once; a failure leaves the gateway not ready.
        if close_hook and not part.released:
            note_code(part)
            part.released = True
            try:
                close_hook(part)
            except Exception:
                record_close(3, E_SYNC)
                raise

    def close_part(outcome, error):
        if part is None:
            return
        release()
        record_close(outcome, error)

    def record_close(outcome, error):
        nonlocal part
        elapsed = clock() - part.armed_at
        LOG.info("part=%d token=%s result=%d error=%d seconds=%.3f", part.seq, part.token, outcome, error, elapsed)
        health.update(lastPart=part.seq, lastResult=outcome, lastError=error, parts=health.data["parts"] + 1)
        key = {1: "passes", 2: "rejects"}.get(outcome, "rechecks")
        health.data[key] += 1
        health.data["late"] += error == E_DEADLINE
        # The decision of an earlier part never stands beside this one.
        health.update(lastDecisionId=None, lastReasons=[])
        part = None

    async def publish():
        nonlocal tick
        tick = (tick + 1) % 65536
        status[3] = tick
        # A pass not confirmed by the part's cutoff is given up: the link starts again with "not ready".
        limit = config.watchdog if writing is None else min(config.watchdog, max(0, writing.deadline_at - clock()))
        await asyncio.wait_for(link.write(status.copy()), limit)

    # Every part outcome is notified, after the frame that carries it was written to the PLC.
    # The outbox only queues here; storing and sending never run on this cycle.
    notes = []
    held = None        # a passed part whose trigger the PLC still holds
    writing = None     # a passed part whose result the PLC link has not confirmed yet
    armed_part = None
    unarmed = 0

    def note(seq, verdict=None, reason=None, target=None, *, cycle=None, decision=None, ready_at=None):
        if publisher is None:
            return
        if target is not None:
            if target.notified:
                return
            target.notified = True
            cycle = target.token
        # Every notification names the part by the gateway's own identity, never by the server's echo:
        # the code it read, or the trigger number when no code is used. A recheck for a part therefore
        # supersedes an earlier pass for the same part, whatever the server answered.
        identity = getattr(target, "identity", None) or (None if codes else str(seq))
        if identity is None and target is not None:
            # Ended before the code was confirmed: name the code a camera did read, never for a pass.
            note_code(target)
            if (decision.verdict if decision else verdict) != "합격":
                identity = target.seen_code
        if decision is None:
            decision = Decision(verdict, [reason], [], None, identity)
        decision = replace(decision, part_id=identity, echoed_part_id=identity)
        # Lateness counts from here (the verdict is ready), so PLC write and storing delays count too.
        notes.append((target, seq, decision, publisher.epoch, cycle, clock() if ready_at is None else ready_at))

    def withdraw_pass():
        # In server modes a written result only fills the gateway's own words. A PLC that stops before
        # it lowers the trigger may never have read the pass and sends the part to recheck by its own
        # timer, so the pass must not stand in the MES. Same cycle, later sequence.
        nonlocal held
        target, held = held, None
        if target is not None:
            target.notified = False
            note(target.seq, NOT_READY, "plc_sync", target)

    def hand_over():
        nonlocal held
        for target, seq, decision, epoch, cycle, ready_at in notes:
            if target is not None and decision.verdict == "합격":
                held = target
            try:
                publisher.submit(seq, decision, epoch, cycle, ready_at)
            except Exception:  # an outbox never stops the PLC cycle, and is never logged on it
                health.data["mqttHandOverErrors"] = health.data.get("mqttHandOverErrors", 0) + 1
        notes.clear()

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
            if not live:
                withdraw_pass()
            elif held is not None and seq != held.seq:
                held = None  # the PLC is running and went on: it had the result while it held the trigger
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
                    health.update(lastPart=seq, lastResult=3, lastError=E_UNARMED, lastDecisionId=None, lastReasons=[])
                    note(seq, RECHECK, "not_armed", cycle=f"{run}-start-{seq}")
                    await publish()
                    hand_over()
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
                        note(part.seq, NOT_READY, "plc_sync", part)
                        close_part(3, E_SYNC)
                    active = None
                    armed = live and seq == 0 and pending is None
                    status = [0, 0, 3, tick, OK if armed else E_SYNC] + last_id
            elif active != seq:
                active = seq
                # No decision ID until this part has its own; idle frames keep the latest one.
                status = [seq, 0, 3, tick, E_UNARMED] + [0] * 8
                if armed and pending is None:
                    counter += 1
                    part = armed_part = Part(seq, f"{run}-{counter}-{seq}", clock() + cutoff(config))
                    # Without part codes the trigger is the part number, known before any photo arrives.
                    part.identity = None if codes else str(seq)
                    if arm_hook:
                        arm_hook(part)
                    pending = asyncio.create_task(asyncio.to_thread(inspect_one, part))
                    status[1:3] = [1, 3]
                    status[4] = OK
                else:
                    LOG.warning("part=%d error=%d trigger without idle confirmation", seq, E_UNARMED)
                    unarmed += 1
                    health.update(lastPart=seq, lastResult=3, lastError=E_UNARMED, lastDecisionId=None, lastReasons=[])
                    note(seq, RECHECK, "not_armed", cycle=f"{run}-u{unarmed}-{seq}")
                    if discard_hook:
                        discard_hook(seq)
                armed = False
            elif status[1]:
                if clock() >= part.deadline_at:
                    status[1], status[2], status[4] = 0, 3, E_DEADLINE
                    pending.cancel()
                    pending = None
                    note(part.seq, RECHECK, "deadline", part)
                    close_part(3, E_DEADLINE)
                elif pending.done():
                    status[1] = 0
                    try:
                        decision = pending.result()
                        ready = clock()
                        words = decision_words(decision.decision_id)
                        code = RESULT[decision.verdict]
                        # Withdraws the part from the collectors, then checks it; nothing more can
                        # be written for it. Cleanup quarantines anything that still turns up.
                        if confirm_hook and not confirm_hook(part):
                            raise Refused("second_frame", "more than one frame for one part")
                        release()
                        if part.second_frame:
                            raise Refused("second_frame", "a second frame turned up while the part closed")
                        # Cleanup takes time: the result must still be in time when it is written.
                        if clock() >= part.deadline_at:
                            raise Refused("deadline", "the deadline passed before the result was written")
                        last_id = words
                        status[5:] = last_id
                        status[2] = code
                        note(part.seq, target=part, decision=decision, ready_at=ready)
                        unreadable = part.code_unreadable
                        writing = part if code == 1 else None
                        close_part(code, OK)
                        # Correlate the last valid inspection with PLC readback without storing a part code.
                        health.update(lastDecisionId=decision.decision_id, codeUnreadable=unreadable,
                                      lastReasons=list(decision.reasons),
                                      lastModel=dict(id=getattr(decision, "model_id", None),
                                                     version=getattr(decision, "model_version", None),
                                                     policy=getattr(decision, "policy_version", None)))
                    except Exception as error:
                        if part is None:  # cleanup failed, go directly to the not-ready frame
                            raise
                        reason = getattr(error, "reason", "inspection_error")
                        failed = E_DEADLINE if reason == "deadline" else E_FAILED
                        status[2], status[4] = 3, failed
                        LOG.warning("part=%d error=%d %s: %s", part.seq, failed, type(error).__name__, error)
                        note(part.seq, RECHECK, reason, part)
                        close_part(3, failed)
                    pending = None
            await publish()
            writing = None
            hand_over()
            if publisher is not None:
                health.update(mqtt=publisher.status())
            health.update(live=live, trigger=seq, heartbeatAge=round(clock() - changed, 3), error=status[4])
            health.flush()
            await asyncio.sleep(config.poll)
    finally:
        late = None
        if writing is not None:
            # Counted as passed when the verdict was ready, but the PLC never confirmed it.
            late = writing if clock() >= writing.deadline_at else None
            health.data["passes"] -= 1
            health.data["rechecks"] += 1
            health.data["late"] += late is not None
            health.update(lastResult=3, lastError=E_SYNC if late is None else E_DEADLINE)
            LOG.warning("part=%d token=%s pass not confirmed by the PLC%s", writing.seq, writing.token,
                        "" if late is None else " before the deadline")
        # Outcomes whose frame may never have reached the PLC are reported as not ready.
        unsent = notes[:]
        notes.clear()
        withdraw_pass()
        for target, seq, decision, _, cycle, _ in unsent:
            if target is not None:
                target.notified = False
            if late is not None and target is late:
                note(seq, RECHECK, "deadline", target)
            else:
                note(seq, NOT_READY, "plc_sync", target, cycle=cycle)
        try:
            if part is not None:
                close_part(3, E_SYNC)
        except Exception as error:
            LOG.warning("part cleanup failed: %s", type(error).__name__)
        if armed_part is not None:
            note(armed_part.seq, NOT_READY, "plc_sync", armed_part)
        try:
            await asyncio.wait_for(link.write(INITIAL.copy()), config.watchdog)
        except Exception:
            pass
        finally:
            if publisher is not None:
                hand_over()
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
        return SpoolFrames(config.spool, config.keep_frames, config.part_code, config.code_wait)
    return TemplateFrames(config.image, config.deadline, config.keep_frames)


class PowerGuard:
    """Invalidate a whole transport session on suspend or resume, including pending writes."""
    def __init__(self, link, power):
        self.link, self.power = link, power

    async def read(self):
        if self.power.is_set():
            raise asyncio.CancelledError
        words = await self.link.read()
        if self.power.is_set():
            raise asyncio.CancelledError
        return words

    async def write(self, words):
        if words != INITIAL and self.power.is_set():
            raise asyncio.CancelledError
        await self.link.write(words)


async def main(config, power=None, commissioning=None):
    commissioning = commissioning_run(commissioning)
    if WINDOWS:
        require_endpoints(config.inference_url, config.image)
        if config.mqtt is not None:
            from line_platform import require_mqtt
            require_mqtt(config.mqtt)
    if commissioning:
        LOG.warning("commissioning mode run=%s: results go to the commissioning topic only", commissioning)
    client = Client(config.inference_url, os.environ["MODU_LINE_KEY"], config.certificate,
                    timeout=config.deadline, commissioning=commissioning)
    frames = frames_for(config)
    frames.startup()
    inspector = Inspector(client, frames)
    from mqtt_output import Outbox, Unavailable
    output = nullcontext()
    if config.mqtt is not None:
        try:
            output = Outbox(config.mqtt, commissioning)
        except Exception as error:
            LOG.error("MQTT outbox unavailable (%s), continuing PLC operation", type(error).__name__)
            output = Unavailable(error, config.mqtt["outbox"], commissioning)
    with output as publisher:
        await _run_links(config, power, inspector, publisher, commissioning)


async def _run_links(config, power, inspector, publisher, commissioning=None):
    health = Health(config.status_file, config.mode, commissioning)
    while True:
        try:
            async with open_link(config) as link:
                if WINDOWS:
                    await asyncio.wait_for(link.write(INITIAL.copy()), config.watchdog)
                if power is not None:
                    link = PowerGuard(link, power)
                health.update(connected=True, linkError=None)
                LOG.info("PLC link open mode=%s", config.mode)
                await serve(link, config, inspector, health=health, publisher=publisher)
        except Exception as error:
            # A transport can translate task cancellation into an I/O error (pymodbus
            # does this for pending requests). After serve's cleanup, stop instead of
            # reconnecting. A watchdog timeout leaves no cancellation outstanding.
            if asyncio.current_task().cancelling():
                raise asyncio.CancelledError from error
            LOG.warning("error=%d PLC link lost: %s: %s", E_SYNC, type(error).__name__, error)
            health.update(connected=False, lastError=E_SYNC, linkError=type(error).__name__)
            health.flush(force=True)
            await asyncio.sleep(1)


def load(path):
    raw = tomllib.loads(Path(path).read_text(encoding="utf-8-sig"))
    return Config(**raw)


async def _wait_for_stop(stop, task):
    while not stop.is_set():
        await asyncio.sleep(.05)
    task.cancel()


async def run(config, stop=None, commissioning=None):
    # systemd stops the unit with SIGTERM. Cancelling lets serve() write the not-ready frame
    # (busy 0, recheck, error 1) before the process exits.
    watcher = None
    if stop is not None:
        watcher = asyncio.create_task(_wait_for_stop(stop, asyncio.current_task()))
    elif not WINDOWS:
        asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, asyncio.current_task().cancel)
    # In a Windows console asyncio.run handles Ctrl+C by cancelling the main task.
    try:
        if WINDOWS:
            await main(config, PowerSession(getattr(stop, "power", threading.Event())), commissioning)
        else:
            await main(config, commissioning=commissioning)
    except asyncio.CancelledError:
        LOG.info("gateway stopped")
    finally:
        if watcher:
            watcher.cancel()
            await asyncio.gather(watcher, return_exceptions=True)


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
    sys.stderr.reconfigure(encoding="utf-8")
    configure_logging()
    asyncio.run(run(load(parser.parse_args().config), commissioning=os.environ.get(COMMISSIONING_ENV)))
