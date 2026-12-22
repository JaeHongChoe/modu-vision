"""PLC inspection gateway: one part number in, one judged result out, recheck when unsure.

The PLC owns the command words and the gateway the status words (handshake.py). A part is
inspected only for a new occurrence the PLC requested after the gateway was waiting, while
both heartbeats were alive. Each inspection gets a token that is unique to this trigger
occurrence; it is the request key sent to the server and the name of the frame the camera
collector must deliver.

A pass needs three recorded facts (`missing_fact`): the camera's own evidence that the photo was
exposed for this occurrence, the server's answer for this photo, part and model in time, and the
PLC still holding this occurrence before the deadline. It is written only by `serve`'s `frame`
and only until the deadline. Everything else is recheck. A reject the server answered is never
weakened and never lost.

No camera in this release gives the first fact (`Inspector.evidence`), so no part passes yet: a pass of
the model becomes a recheck with the reason `capture_unproven`, before the PLC words, the state file
and the notification are made from it. The server is told the same with every request.
"""
import argparse
import asyncio
from contextlib import nullcontext
from collections import deque
from dataclasses import dataclass, fields, replace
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
from urllib.parse import urlsplit

from handshake import COMPLETE, READY, READY_TAKEN, RESULT_TAKEN, WAITING, Reader, Writer
from line_platform import WINDOWS, PowerSession, read_frame, replace_file, require_endpoints, require_photo_file, sharing_error, spool_lock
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
PASS, REJECT = "합격", "불합격"
RECHECK, NOT_READY = "재검", "준비 안 됨"  # verdicts of notifications without a model decision
# The fixed reason for each fact a pass needs (missing_fact). The server records the first one too.
CAPTURE, ANSWER, ACCEPTANCE = "capture_unproven", "answer_unconfirmed", "plc_unconfirmed"
UNPROVEN = "unproven"   # the request field `capture`: the server answers and stores no pass for it
NO_PHOTO = "no_photo"   # the camera sent nothing in time. `deadline` is an answer that did not come in time


@dataclass(frozen=True)
class Judged(Decision):
    """A decision with the facts the inspector vouches for. Without them the gate passes nothing."""

    capture: str | None = None   # the camera's own evidence that this photo is of this occurrence
    answer: str | None = None    # the server's answer is for this photo, this part and the named model


def missing_fact(part, decision, command, now):
    """The gate in front of every PLC pass: None when all facts hold, else the fixed reason."""
    if not getattr(decision, "capture", None):
        return CAPTURE
    if not (getattr(decision, "answer", None) and decision.part_id and decision.model_id and decision.policy_version):
        return ANSWER   # without part, model and criterion nobody could say later what passed this part
    if command.key != part.key or command.phase != READY_TAKEN:
        return ACCEPTANCE
    return "deadline" if now >= part.deadline_at else None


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
            require_photo_file(self.image)
            if self.image.count("{trigger}") != 1:
                raise ValueError("image path must include {trigger}")
            if not Path(self.image).is_absolute():
                raise ValueError("image must be an absolute file path")
        if self.mode in FAMILY_MODES:
            from families import shared_words
            if shared_words(self.mode, self.command, self.status):
                raise ValueError("PLC 명령 영역(7워드)과 상태 영역(18워드)이 겹칩니다. command와 status 주소를 다시 정하십시오.")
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

    def __init__(self, seq, token, deadline_at, key=None):
        self.seq, self.token, self.deadline_at = seq, token, deadline_at
        self.key = key or (seq, 0, 0)   # handshake.Command.key
        self.armed_at = time.monotonic()
        self.closed = threading.Event()
        self.code_conflict = False   # the code camera's second or unverified frame is in the decision
        self.code_unreadable = False
        self.second_frame = False  # a second frame or late marker was quarantined when the part closed
        self.released = False      # the frame source let go of this part (withdrawn, cleaned up)
        self.identity = None    # the gateway's own part number: the code it read, or the trigger without codes
        self.seen_code = None   # without an identity: the one code a camera read, to name a non-pass only
        self.notified = False   # an MQTT notification was handed over for this part
        self.waiting = False    # the inspection waits for the photo; the server has not been asked
        self.sourced = False    # the collector's word on this photo was there when the photo was taken
        self.leftover = False   # files: one with this number was there when the part was registered
        self.photo = None       # where the photo waits until the server has acknowledged it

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


# Where the photos go, below the spool or the photo folder. A photo is in `taken` while its part is inspected
# and moves to `inspected` once the server has it. One that belongs to no part for certain, or that the server
# never got, goes to `unattributed` and is inspected apart (Unattributed). `discarded` holds markers.
INSPECTED, TAKEN, UNATTRIBUTED, DISCARDED = "inspected", "taken", "unattributed", "discarded"


class Retention:
    """inspected/ keeps the latest `keep` photos, for troubleshooting: the server has acknowledged them.

    Markers in discarded/ are kept to the same number. A photo the server does not have is never deleted.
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


MARKERS = (".source", ".ambiguous", ".untimed", ".photocode", ".cameracode", ".codeambiguous", ".codeuntimed")


def prune(folder, keep):
    markers_only = Path(folder).name == DISCARDED
    try:
        entries = [entry for entry in os.scandir(folder) if entry.is_file(follow_symlinks=False)
                   and (not markers_only or entry.name.endswith(MARKERS))]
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
    `<token>.source`, written before the frame, says how the camera is triggered. The collector takes it
    away again before it marks a second frame, so a missing one means a second frame too.
    Before a result is written the token is withdrawn and the part confirmed under the spool
    lock the collectors also take (see `confirm`); anything for the token found afterwards is
    put aside: a photo in `unattributed/`, a marker in `discarded/`.
    """

    SUFFIXES = (".jpg", *MARKERS)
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

    def _aside(self, path):
        _move(path, self.folder / (UNATTRIBUTED if path.suffix == ".jpg" else DISCARDED), path.name)

    def startup(self):
        self._publish({"part": 0, "token": None})
        for path in self.folder.glob("*"):
            if path.is_file() and path.suffix in self.SUFFIXES:
                self._aside(path)
        for name in (INSPECTED, DISCARDED):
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
            if part.sourced and not (self.folder / f"{part.token}.source").exists():
                return False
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
                self._aside(path)
            except FileNotFoundError:
                pass
            except PermissionError as error:
                if not sharing_error(error):
                    raise
                LOG.warning("stray frame locked during cleanup")
        self.retention.after_close(self.folder / INSPECTED, self.folder / DISCARDED)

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
            # A second frame does not keep the first from being judged: a reject in it stands.
            if self.ambiguous(part) and not path.exists():
                raise Refused("second_frame", "more than one frame for one part")
            if (self.folder / f"{part.token}.untimed").exists():
                raise Refused("camera_clock_unverified", "the camera clock check could not date this frame")
            sourced = (self.folder / f"{part.token}.source").exists()
            try:
                moved = _move(path, self.folder / TAKEN, path.name)
            except FileNotFoundError:
                if part.closed.is_set() or part.remaining() <= 0:
                    raise Refused(NO_PHOTO, "no photo of this part before the deadline")
                time.sleep(.005)
                continue
            part.sourced, part.photo = sourced, moved
            return read_frame(moved), f"{part.seq}.jpg"

    def acknowledged(self, part):
        acknowledged(self.folder, part)


def acknowledged(folder, part):
    """The server has the photo: from now on it counts as one of the kept copies."""
    if part.photo is not None:
        try:
            _move(part.photo, folder / INSPECTED, part.photo.name)
        except OSError as error:   # it stays where nothing deletes it
            LOG.warning("photo not moved to inspected (%s)", type(error).__name__)
        part.photo = None


def unacknowledged(folder, part):
    """The server does not have the photo of this part: it is inspected apart, whenever that is possible."""
    if part.photo is not None:
        try:
            _move(part.photo, folder / UNATTRIBUTED, part.photo.name)
        except OSError as error:
            LOG.warning("photo not put aside (%s)", type(error).__name__)
        part.photo = None


class TemplateFrames:
    """A photo the camera software saves as `{trigger}` after the gateway registered that part.

    The number does not say which occurrence a photo belongs to, and no time of a file proves when the
    photo was exposed. A part photographed this way therefore never passes; a reject stands.

    A file that is there when the part is registered belongs to an earlier use of the number: it is put
    aside (in `take`) and the next one is judged. A file is moved out of the camera folder as soon as it is
    found, so the next use of the same number needs a new photo. A file still there when its part closed is
    put aside, and so is every photo matching the template that was left from before a restart. Photos put
    aside are inspected apart (Unattributed). `{trigger}` may also name a folder (Linux only); the folders
    of the gateway are then kept in the folder above it. File names are always literal: brackets and other
    pattern characters in them mean nothing.
    """

    LIMIT = 32 * 1024 * 1024

    def __init__(self, template, deadline, keep=200):
        self.template, self.deadline = template, deadline
        parts = Path(template).parts
        fixed = next(i for i, part in enumerate(parts) if "{trigger}" in part)
        self.folder = Path(*parts[:fixed])
        self.pattern = parts[fixed:]
        self.retention = Retention(keep)

    def path(self, seq):
        return Path(self.template.replace("{trigger}", str(seq)))

    def _stored(self, path):
        # Unique within unattributed/ even when the number names a folder.
        return "-".join(path.relative_to(self.folder).parts)

    def startup(self):
        if not self.folder.is_dir():
            return
        # The glob only narrows the search; each match must equal the template with digits.
        glob = "/".join(escape(part).replace(escape("{trigger}"), "*") for part in self.pattern)
        exact = re.compile("/".join(re.escape(part).replace(re.escape("{trigger}"), "[0-9]+")
                                    for part in self.pattern))
        for path in self.folder.glob(glob):
            if path.is_file() and exact.fullmatch(path.relative_to(self.folder).as_posix()):
                _move(path, self.folder / UNATTRIBUTED, f"startup-{time.time_ns()}-{self._stored(path)}")
        prune(self.folder / INSPECTED, self.retention.keep)

    def arm(self, part):
        part.leftover = self.path(part.seq).exists()

    def ambiguous(self, part):
        return False

    def discard(self, seq):
        path = self.path(seq)
        try:
            _move(path, self.folder / UNATTRIBUTED, f"{time.time_ns()}-{self._stored(path)}")
        except FileNotFoundError:
            return False
        return True

    def close(self, part):
        self.discard(part.seq)
        self.retention.after_close(self.folder / INSPECTED)

    def take(self, part):
        path = self.path(part.seq)
        if part.leftover:
            self.discard(part.seq)
        while True:
            try:
                part.photo = _move(path, self.folder / TAKEN, f"{part.token}{path.suffix}")
                break
            except FileNotFoundError:
                if part.closed.is_set() or part.remaining() <= 0:
                    raise Refused(NO_PHOTO, "no photo of this part before the deadline")
                time.sleep(.005)
        data = read_frame(part.photo)
        if not 0 < len(data) <= self.LIMIT:
            raise ValueError("invalid image size")
        return data, f"{part.seq}.jpg"

    def acknowledged(self, part):
        acknowledged(self.folder, part)


class Undelivered:
    """Passes the server stored that are not a pass on the line (yet).

    A file per pass is written before the pass can go to the PLC and removed when the PLC took it. Any
    other end, a stop or a crash included, is reported to the server (Client.not_delivered) until the
    server confirms it, so that its record does not stay a pass. One thread talks to the server; the
    PLC cycle only queues. After a report that was not confirmed it waits RETRY before the next one,
    whichever it is: a server without this call must not use up the line key's requests per minute.
    """

    RETRY = 5.0

    def __init__(self, folder, report):
        self.folder, self.report = Path(folder) / "undelivered", report
        self.lock = threading.Lock()
        self.open = {}      # token -> decision id, not settled yet
        self.due = {}       # token -> (decision id, reason), to be reported
        self.gone = []      # tokens whose file can go
        self.kept = set()   # tokens whose file already says why
        self.wake = threading.Event()
        self.worker = None

    def _file(self, token):
        return self.folder / f"{token}.json"

    def _write(self, token, decision_id, reason=None):
        self.folder.mkdir(parents=True, exist_ok=True)
        temporary = self.folder / f".{token}.tmp"
        temporary.write_text(json.dumps(dict(requestKey=token, decisionId=decision_id, reason=reason)), encoding="utf-8")
        replace_file(temporary, self._file(token))

    def startup(self):
        """What an earlier run left open was never confirmed by the PLC."""
        for path in sorted(self.folder.glob("*.json")) if self.folder.is_dir() else ():
            try:
                item = json.loads(path.read_text(encoding="utf-8"))
                self._queue(due=(item["requestKey"], (item["decisionId"], item["reason"] or "restart")))
            except (OSError, ValueError, KeyError, TypeError) as error:
                LOG.warning("undelivered record not read (%s)", type(error).__name__)

    def hold(self, token, decision_id):
        """The server stored a pass. Called on the inspection thread, before the answer is used."""
        with self.lock:
            self.open[token] = decision_id
        self._write(token, decision_id)

    def accepted(self, token):
        with self.lock:
            known = self.open.pop(token, None)
        if known:
            self._queue(gone=token)

    def refused(self, token, reason):
        with self.lock:
            decision_id = self.open.pop(token, None)
        if decision_id:
            LOG.warning("token=%s the server's pass was not delivered: %s", token, reason)
            self._queue(due=(token, (decision_id, reason)))

    def waiting(self):
        return len(self.due)

    def _queue(self, due=None, gone=None):
        with self.lock:
            if due:
                self.due[due[0]] = due[1]
            if gone:
                self.gone.append(gone)
            if self.worker is None or not self.worker.is_alive():
                self.worker = threading.Thread(target=self._run, daemon=True, name="undelivered")
                self.worker.start()
        self.wake.set()

    def _run(self):
        again = 0.0
        while True:
            self.wake.wait(max(0.0, again - time.monotonic()) if self.due else None)
            self.wake.clear()
            with self.lock:
                gone, self.gone = self.gone, []
                due = list(self.due.items())
            for token in gone:
                self._remove(token)
            for token, (decision_id, reason) in due:
                if token not in self.kept:
                    try:
                        self._write(token, decision_id, reason)
                        self.kept.add(token)
                    except OSError:
                        pass
            for token, (decision_id, reason) in due:
                if time.monotonic() < again:
                    break
                try:
                    status = self.report(token, decision_id, reason)
                    if not 200 <= status < 300:
                        raise OSError(f"HTTP {status}")
                except (OSError, ValueError) as error:
                    LOG.warning("token=%s not-delivered report not confirmed (%s); %d waiting", token, error, len(due))
                    again = time.monotonic() + self.RETRY
                    with self.lock:
                        self.due[token] = self.due.pop(token)   # one the server refuses must not hold up the others
                    continue
                with self.lock:
                    self.due.pop(token, None)
                self.kept.discard(token)
                self._remove(token)

    def _remove(self, token):
        try:
            self._file(token).unlink(missing_ok=True)
        except OSError as error:
            LOG.warning("undelivered record not removed (%s)", type(error).__name__)


class Unattributed:
    """Inspects the photos that belong to no part for certain, so that a defect in one is still found.

    They come from the collector (a second frame, one it could not date, one outside any part), from the photo
    folder, and from parts whose request never reached the server. They are sent without a part number
    and never answer the PLC: a reject is recorded by the server and notified under the name of the photo.
    One thread sends them, one at a time and only while no part is being inspected."""

    RETRY = 5.0
    LOOK = .25

    def __init__(self, folder, client):
        self.folder, self.client = Path(folder), client
        self.free = threading.Event()   # no part is being inspected
        self.free.set()
        self.found = deque()            # rejects for serve(): (trigger or 0, photo, decision)
        self.count = None               # photos waiting; None until the folder was read
        self.stop = threading.Event()

    def start(self):
        for path in (self.folder / TAKEN).glob("*"):   # an earlier run ended while the server had it, or before
            _move(path, self.folder / UNATTRIBUTED, path.name)
        threading.Thread(target=self._run, daemon=True, name="unattributed").start()

    def rejects(self):
        found = []
        while self.found:
            found.append(self.found.popleft())
        return found

    def _run(self):
        while not self.stop.wait(self.LOOK):
            try:
                self.once()
            except Exception as error:   # the folder may be locked or gone for a while
                LOG.warning("photos without a part not inspected (%s)", type(error).__name__)
                self.stop.wait(self.RETRY)

    def once(self):
        try:
            waiting = sorted(entry.name for entry in os.scandir(self.folder / UNATTRIBUTED)
                             if entry.is_file() and not entry.name.startswith("."))
        except FileNotFoundError:
            waiting = []
        except OSError:
            self.count = None
            raise
        self.count = len(waiting)
        failed = False
        for name in waiting:
            self.free.wait()
            failed = not self._inspect(self.folder / UNATTRIBUTED / name) or failed
        if failed:
            self.stop.wait(self.RETRY)

    def _inspect(self, path):
        decision = self.client.inspect_bytes(read_frame(path), "photo" + path.suffix, request_id=f"apart-{path.stem}",
                                             capture=UNPROVEN)
        if not decision.decision_id:
            LOG.warning("photo without a part not inspected yet photo=%s: %s", path.stem, decision.reasons)
            return False
        LOG.info("photo without a part inspected photo=%s verdict=%s", path.stem, decision.verdict)
        if decision.verdict == REJECT:
            trigger = re.fullmatch(r"[0-9a-f]{8}-[0-9]+-([0-9]+)(-[0-9]+)?", path.stem)   # a token of `serve`
            self.found.append((int(trigger.group(1)) if trigger else 0, path.stem, decision))
        _move(path, self.folder / INSPECTED, path.name)
        self.count -= 1
        return True


class Inspector:
    """Runs in a worker thread per part: wait for this part's frame, then ask the server."""

    def __init__(self, client, frames):
        self.client, self.frames = client, frames
        report = getattr(client, "not_delivered", None)
        self.undelivered = Undelivered(frames.folder, report) if report else None
        self.apart = Unattributed(frames.folder, client)

    def startup(self):
        self.frames.startup()
        self.apart.start()
        if self.undelivered:
            self.undelivered.startup()

    def arm(self, part):
        self.apart.free.clear()
        self.frames.arm(part)

    def close(self, part):
        part.closed.set()
        self.apart.free.set()
        self.frames.close(part)

    def discard(self, seq):
        self.frames.discard(seq)

    def seen_code(self, part):
        return self.frames.seen_code(part) if isinstance(self.frames, SpoolFrames) else None

    def accepted(self, part):
        """The PLC took the pass of this part."""
        if self.undelivered:
            self.undelivered.accepted(part.token)

    def refused(self, part, reason):
        """The part ended without the PLC taking a pass. Does nothing unless the server stored one."""
        if self.undelivered:
            self.undelivered.refused(part.token, reason)

    def waiting(self):
        """Counts for the state file. None: not known."""
        return dict(undelivered=self.undelivered.waiting() if self.undelivered else None, unattributed=self.apart.count)

    def unattributed_rejects(self):
        return self.apart.rejects()

    def confirm(self, part):
        """Last check before a result is written: no second frame arrived for this part.

        With the spool this first withdraws the part from the collectors (see SpoolFrames)."""
        if isinstance(self.frames, SpoolFrames):
            return self.frames.confirm(part)
        return not part.second_frame and not self.frames.ambiguous(part)

    def evidence(self, part):
        """The capturing devices' own evidence that this photo was exposed for this occurrence, or None.

        No source has any yet: arrival times, file times, frame numbers and settling times prove nothing."""
        return None

    def __call__(self, part):
        try:
            return self._inspect(part)
        finally:
            unacknowledged(self.frames.folder, part)

    def _inspect(self, part):
        spool = isinstance(self.frames, SpoolFrames)
        part.waiting = True
        data, name = self.frames.take(part)
        part.waiting = False
        identity, reason = self.frames.identity(part) if spool else (str(part.seq), None)
        part.identity = identity
        part.code_conflict = reason in ("second_frame", "camera_clock_unverified")
        capture = self.evidence(part)
        hold = None if capture else CAPTURE
        # A part the PLC gave up on meanwhile is not sent any more (stop): its photo is inspected apart.
        decision = self.client.inspect_bytes(data, name, request_id=part.token, part_id=identity,
                                             deadline=part.deadline_at, stop=part.closed,
                                             **({"capture": UNPROVEN} if hold else {}))
        if decision.decision_id:
            self.frames.acknowledged(part)
            if (decision.stored or decision.verdict) == PASS and self.undelivered:
                self.undelivered.hold(part.token, decision.decision_id)
                if hold:   # a server of an earlier version does not know `capture` and stored a pass
                    self.undelivered.refused(part.token, CAPTURE)
        rejected = decision.verdict == REJECT
        second = self.frames.ambiguous(part)
        if second and not rejected:
            raise Refused("second_frame", "more than one frame for one part")
        if spool and (self.frames.conflicting_code(part) or self.frames.untimed(part)):
            # The code camera sent another frame while the server judged: the decision cannot pass.
            part.code_conflict = True
            reason = "second_frame" if self.frames.conflicting_code(part) else "camera_clock_unverified"
        added = list(dict.fromkeys(why for why in ("second_frame" if second else None, reason, hold) if why))
        if added:
            part.code_unreadable = reason == "code_unreadable"
            LOG.warning("part=%d review=%s", part.seq, ",".join(added))
            # Only a would-be pass is weakened. A reject stays a reject, with the reasons added.
            return replace(decision, verdict=REJECT if rejected else RECHECK,
                           reasons=added + [why for why in decision.reasons if why not in added])
        if decision.verdict != PASS:
            return decision
        if not identity or decision.part_id != identity:
            raise Refused("part_unverified", "the pass does not name this part")
        known = {field.name: getattr(decision, field.name) for field in fields(Decision)}
        return Judged(**known, capture=capture, answer=f"model {decision.model_id}")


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
                     "notTaken": 0, "unattributedRejects": 0, "lastTaken": None,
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


async def serve(link, config, inspect_one, *, health=None, publisher=None, memory=None):
    """The PLC cycle. Returns only by exception; the caller reconnects.

    ``memory`` (a dict the caller keeps) carries a reject across a reconnection: a PLC that still holds
    the same occurrence gets it again."""
    run = secrets.token_hex(4)
    counter = 0

    def hook(name):
        return getattr(inspect_one, name, None) or (lambda *_: None)

    arm_hook, close_hook, discard_hook = hook("arm"), hook("close"), hook("discard")
    code_hook, accepted_hook, refused_hook = hook("seen_code"), hook("accepted"), hook("refused")
    confirm_hook = getattr(inspect_one, "confirm", None) or (lambda _: True)
    health = health or Health(None, config.mode)
    memory = {} if memory is None else memory
    codes = getattr(config, "part_code", None)
    clock = time.monotonic
    read = Reader(link.read)
    write = Writer(link.write, secrets.randbelow(65535))
    armed = False
    pending = None       # the inspection of `part`
    part = None          # the part being inspected
    passing = None       # the part whose pass is asserted, until its deadline
    held = None          # (part, decision, ready_at) of a result the PLC has not taken yet
    strays = []          # (part, inspection, reason, blocks): inspections of parts that ended without them
    latest = None        # the part whose outcome stands in the state file
    active = None        # the command key this side answers now
    used = (0, 0)        # session and occurrence of the last trigger: only a later one starts a part
    command = answered = None   # the PLC's words, and those the status words answer
    seen = None
    live = False
    tick = 0
    last_id = [0] * 8
    # A trigger already present at start belongs to a cycle this process did not arm.
    # It is a recheck, never a pass, until the PLC withdraws it and the heartbeat moves.
    synced = False
    status = INITIAL.copy()
    changed = clock()

    async def read_command(certain=False):
        return await asyncio.wait_for(read(certain), config.watchdog)

    def answer(phase, result, error, ids):
        """The status words for the current command. A pass never stands here, see `frame`."""
        nonlocal answered
        answered = command
        status[:] = [0 if phase == WAITING else command.seq, int(phase == READY), RESULT[RECHECK] if result == 1 else result,
                     tick, error, *ids, command.session, command.occurrence, phase, 0, 0]

    def frame():
        """The words for the PLC. The only place that writes a pass, and only until the deadline."""
        words = status.copy()
        if passing is not None and live and command.key == passing.key == answered.key:
            if clock() < passing.deadline_at:
                words[2] = RESULT[PASS]
            else:
                words[4] = E_DEADLINE
        return words

    async def publish():
        nonlocal tick
        tick = (tick + 1) % 65536
        status[3] = tick
        words = frame()
        # A pass the link does not confirm by the deadline is given up: the link starts again.
        limit = config.watchdog
        if words[2] == RESULT[PASS]:
            limit = min(limit, max(0, passing.deadline_at - clock()))
        await asyncio.wait_for(write(words), limit)

    def note_code(target):
        # The code files are quarantined when the part closes, so they are read before that.
        if codes and target.identity is None and not target.released:
            target.seen_code = code_hook(target) or target.seen_code

    def release(outcome=3):
        # Let the frame source go of the part once; a failure leaves the gateway not ready.
        if not part.released:
            note_code(part)
            part.released = True
            try:
                close_hook(part)
            except Exception:
                record_close(outcome, E_SYNC)
                raise

    def record_close(outcome, error):
        nonlocal part, latest
        elapsed = clock() - part.armed_at
        LOG.info("part=%d token=%s result=%d error=%d seconds=%.3f", part.seq, part.token, outcome, error, elapsed)
        health.update(lastPart=part.seq, lastResult=outcome, lastError=error, parts=health.data["parts"] + 1)
        health.data[COUNTERS[outcome]] += 1
        health.data["late"] += error == E_DEADLINE
        # The decision and the model of an earlier part never stand beside this one.
        health.update(lastDecisionId=None, lastReasons=[], lastModel=None, lastFacts=None, lastTaken=None)
        latest, part = part, None

    def recount(target, before, after, error):
        """The outcome of a part that was counted already turned out to be another one."""
        health.data[COUNTERS[before]] -= 1
        health.data[COUNTERS[after]] += 1
        health.data["late"] += error == E_DEADLINE
        if latest is target:
            health.update(lastResult=after, lastError=error)

    def record_decision(decision, unreadable):
        # Correlate the last valid inspection with PLC readback without storing a part code.
        health.update(lastDecisionId=decision.decision_id, codeUnreadable=unreadable,
                      lastReasons=list(decision.reasons),
                      lastModel=dict(id=getattr(decision, "model_id", None),
                                     version=getattr(decision, "model_version", None),
                                     policy=getattr(decision, "policy_version", None)))

    # Every part outcome is notified after the frame that carries it was written to the PLC, a pass only
    # once the PLC took it. The outbox only queues here; storing and sending never run on this cycle.
    notes = []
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
        if decision is None:
            decision = Decision(verdict, [reason], [], None, identity)
        decision = replace(decision, part_id=identity, echoed_part_id=identity)
        # Lateness counts from here (the verdict is ready), so PLC write and storing delays count too.
        notes.append((target, seq, decision, publisher.epoch, cycle, clock() if ready_at is None else ready_at))

    def note_unattributed():
        """A reject in a photo that belongs to no part for certain names no part, only the photo."""
        for seq, cycle, decision in hook("unattributed_rejects")() or ():
            LOG.warning("reject in a photo without a part photo=%s decision=%s", cycle, decision.decision_id)
            health.data["unattributedRejects"] += 1
            if publisher is not None:
                decision = replace(decision, part_id=None, echoed_part_id=None,
                                   reasons=["unattributed_photo", *decision.reasons])
                notes.append((None, seq, decision, publisher.epoch, cycle, clock()))

    def hand_over():
        for target, seq, decision, epoch, cycle, ready_at in notes:
            if decision.part_id is None and target is not None and target.seen_code and decision.verdict != PASS:
                # A code read up to the moment the part closed (release) still names the recheck.
                decision = replace(decision, part_id=target.seen_code, echoed_part_id=target.seen_code)
            try:
                publisher.submit(seq, decision, epoch, cycle, ready_at)
            except Exception:  # an outbox never stops the PLC cycle, and is never logged on it
                health.data["mqttHandOverErrors"] = health.data.get("mqttHandOverErrors", 0) + 1
        notes.clear()

    def settle(why=None):
        """The result the PLC was offered: taken, or not delivered for the reason `why`. A pass that was
        not taken is withdrawn everywhere; a reject and a recheck stay what they are."""
        nonlocal held, passing
        target, decision, ready = held
        held = None
        if latest is target:
            health.update(lastTaken=why is None)
        if why is not None:
            health.data["notTaken"] += 1
            LOG.warning("part=%d token=%s %s not taken by the PLC: %s", target.seq, target.token,
                        "pass" if decision.verdict == PASS else "result", why)
        if decision.verdict != PASS:
            return
        if why is None:
            LOG.info("part=%d token=%s the PLC took the pass", target.seq, target.token)
            accepted_hook(target)
            note(target.seq, target=target, decision=decision, ready_at=ready)
            return
        passing = None
        late = why == "deadline_passed"
        recount(target, 1, 3, E_DEADLINE if late else E_SYNC)
        refused_hook(target, why)
        if late:
            answer(COMPLETE, RESULT[RECHECK], E_DEADLINE, [0] * 8)
            note(target.seq, RECHECK, "deadline", target)
        else:
            note(target.seq, NOT_READY, "plc_sync", target)

    def abandon(why, verdict, reason, error, blocks):
        """The part ends before its inspection does. A reject that still comes is reported, see `stray`."""
        nonlocal pending
        target, inspection, pending = part, pending, None
        if inspection is None:
            refused_hook(target, why)
        else:
            strays.append((target, inspection, why, blocks))
        note(target.seq, verdict, reason, target)
        release()
        record_close(3, error)

    def stray(target, inspection, why):
        """The server's answer for a part that has ended: a reject still counts, a pass is reported back."""
        try:
            decision = inspection.result()
        except (Exception, asyncio.CancelledError):
            decision = None
        refused_hook(target, why)
        if decision is None or decision.verdict != REJECT:
            return
        LOG.warning("part=%d token=%s late reject", target.seq, target.token)
        reject(target, decision)
        recount(target, 3, 2, OK)
        if latest is target:
            record_decision(decision, target.code_unreadable)

    def reject(target, decision):
        """A reject the server answered goes to every output, whatever else happened to the part. The PLC
        gets it only while it still holds this occurrence, so it never stands for the next part."""
        nonlocal last_id
        words = decision_words(decision.decision_id)
        memory["reject"] = target.key, words
        if active == target.key and command.key == target.key:
            last_id = words
            answer(COMPLETE, RESULT[REJECT], OK, words)
        target.notified = False
        note(target.seq, target=target, decision=decision, ready_at=clock())

    def rejected():
        """The words of the reject this command was already answered with, if any."""
        known, words = memory.get("reject", (None, None))
        return words if command.occurrence and command.key == known else None

    async def finish():
        """The inspection of the current part is done: answer it."""
        nonlocal pending, held, passing, last_id, command
        target, inspection, pending = part, pending, None
        try:
            decision = inspection.result()
            ready, error = clock(), OK
            if decision.verdict != PASS:   # does nothing unless the server stored a pass for this part
                refused_hook(target, "deadline_passed" if "deadline" in decision.reasons else "plc_not_accepted")
            if decision.verdict == REJECT:
                second = False
                try:
                    try:
                        second = not confirm_hook(target)
                    except Refused:
                        pass   # nothing that can turn up now changes a reject
                    release(RESULT[REJECT])
                finally:
                    if second or target.second_frame:
                        decision = replace(decision, reasons=list(dict.fromkeys(["second_frame", *decision.reasons])))
                    reject(target, decision)
                    if part is None:   # cleanup failed and closed it
                        record_decision(decision, target.code_unreadable)
            else:
                # Withdraws the part from the collectors, then checks it; nothing more can be written
                # for it. Cleanup quarantines anything that still turns up.
                if not confirm_hook(target):
                    raise Refused("second_frame", "more than one frame for one part")
                release()
                if target.second_frame:
                    raise Refused("second_frame", "a second frame turned up while the part closed")
                if decision.verdict == PASS:
                    # What the PLC holds now, not what it held when the inspection began.
                    command = await read_command(certain=True)
                    missing = missing_fact(target, decision, command, clock())
                    if missing:
                        # Lowered here, before anything is made from it: the PLC words, the state file and the
                        # notification all carry this one decision.
                        decision = replace(decision, verdict=RECHECK, reasons=list(dict.fromkeys([missing, *decision.reasons])))
                        error = {"deadline": E_DEADLINE, ACCEPTANCE: E_SYNC}.get(missing, OK)
                        refused_hook(target, {CAPTURE: CAPTURE, "deadline": "deadline_passed"}.get(missing, "plc_not_accepted"))
                    else:
                        passing = target
                last_id = decision_words(decision.decision_id)
                answer(COMPLETE, RESULT[decision.verdict], error, last_id)
                if decision.verdict != PASS:
                    note(target.seq, target=target, decision=decision, ready_at=ready)
            record_close(RESULT[decision.verdict], error)
            record_decision(decision, target.code_unreadable)
            held = target, decision, ready
            if passing is target:
                facts = dict(capture=decision.capture, answer=decision.answer, plc=f"occurrence {target.key[2]}")
                health.update(lastFacts=facts)
                LOG.info("part=%d token=%s pass: %s", target.seq, target.token, facts)
        except Exception as error:
            if part is None:  # cleanup failed, go directly to the not-ready frame
                refused_hook(target, "plc_not_accepted")
                raise
            reason = getattr(error, "reason", "deadline" if clock() >= target.deadline_at else "inspection_error")
            failed = E_DEADLINE if reason in ("deadline", NO_PHOTO) else E_FAILED
            LOG.warning("part=%d error=%d %s: %s", target.seq, failed, type(error).__name__, error)
            answer(COMPLETE, RESULT[RECHECK], failed, [0] * 8)
            note(target.seq, RECHECK, reason, target)
            release()
            record_close(3, failed)
            refused_hook(target, "deadline_passed" if failed == E_DEADLINE else "plc_not_accepted")

    def not_armed(cycle):
        """A trigger this process may not answer with an inspection: raised before it was ready, or used before."""
        words = rejected()
        if words:
            LOG.warning("part=%d the reject is written again", command.seq)
            answer(COMPLETE, RESULT[REJECT], OK, words)
            return
        LOG.warning("part=%d error=%d trigger without a waiting gateway", command.seq, E_UNARMED)
        discard_hook(command.seq)
        answer(COMPLETE, RESULT[RECHECK], E_UNARMED, [0] * 8)
        health.update(lastPart=command.seq, lastResult=3, lastError=E_UNARMED, lastDecisionId=None,
                      lastReasons=[], lastModel=None, lastFacts=None, lastTaken=None)
        note(command.seq, RECHECK, "not_armed", cycle=cycle)

    try:
        while True:
            command = await read_command()
            now = clock()
            if seen != command.heartbeat:
                live = seen is not None
                seen, changed = command.heartbeat, now
            elif now - changed >= config.watchdog:
                if live:
                    LOG.warning("error=%d PLC heartbeat stopped at %d", E_SYNC, command.heartbeat)
                live = False
            if held is not None:
                target = held[0]
                if command[2:4] == target.key[1:] and command.phase == RESULT_TAKEN:
                    settle()
                elif command.session != target.key[1]:
                    settle("restart")
                elif not live or command.key != target.key or not command.raised:
                    settle("plc_not_accepted")
                elif now >= target.deadline_at:
                    settle("deadline_passed")
            for item in [item for item in strays if item[1].done()]:
                strays.remove(item)
                stray(*item[:3])
            if not synced:
                synced, active = True, command.key
                if command.raised:
                    used = command[2:4]
                    not_armed(f"{run}-start-{command.seq}")
                    await publish()
                    hand_over()
                    await asyncio.sleep(config.poll)
                    continue
            if part is not None and (not live or command.key != part.key or not command.raised):
                LOG.warning("part=%d error=%d abandoned (trigger=%d phase=%d live=%s)", part.seq, E_SYNC, command.seq,
                            command.phase, live)
                abandon("restart" if command.session != part.key[1] else "plc_not_accepted",
                        NOT_READY, "plc_sync", E_SYNC, True)
            if not live or not command.raised:
                if command.raised and command.key == active and (status[4] == E_DEADLINE or status[2] == RESULT[REJECT]):
                    # This part is answered already. A stopped heartbeat must not clear a recheck or a reject.
                    pass
                else:
                    active = passing = None
                    armed = live and not command.raised and not any(item[3] for item in strays)
                    answer(WAITING, RESULT[RECHECK], OK if armed else E_SYNC, last_id)
            elif active != command.key:
                active, passing = command.key, None
                # No decision ID until this part has its own; idle frames keep the latest one.
                fresh = command.occurrence and (command.session != used[0] or command.occurrence > used[1])
                if armed and fresh:
                    counter += 1
                    part = armed_part = Part(command.seq, f"{run}-{counter}-{command.seq}", now + cutoff(config), command.key)
                    # Without part codes the trigger is the part number, known before any photo arrives.
                    part.identity = None if codes else str(part.seq)
                    arm_hook(part)
                    pending = asyncio.create_task(asyncio.to_thread(inspect_one, part))
                    answer(READY, RESULT[RECHECK], OK, [0] * 8)
                else:
                    unarmed += 1
                    not_armed(f"{run}-u{unarmed}-{command.seq}")
                used, armed = command[2:4], False
            elif part is not None:
                late = clock() >= part.deadline_at
                # The PLC takes "ready" before "complete", so that a slow one misses neither.
                if pending.done() and (late or command.phase == READY_TAKEN):
                    await finish()
                elif late:
                    answer(COMPLETE, RESULT[RECHECK], E_DEADLINE, [0] * 8)
                    abandon("deadline_passed", RECHECK, NO_PHOTO if part.waiting else "deadline", E_DEADLINE, False)
            note_unattributed()
            await publish()
            hand_over()
            if publisher is not None:
                health.update(mqtt=publisher.status())
            turned = health.data.get("live") != live   # connected, heartbeat found or lost: the file says so at once
            health.update(live=live, trigger=command.seq if command.raised else 0, heartbeatAge=round(clock() - changed, 3),
                          error=status[4], marksMissing=read.unmarked, **(hook("waiting")() or {}))
            health.flush(force=turned)
            await asyncio.sleep(config.poll)
    finally:
        # Outcomes whose frame may never have reached the PLC are reported as not ready. A reject the server
        # answered and a pass the PLC took stay what they are.
        unsent = notes[:]
        notes.clear()
        for item in unsent:
            target, seq, decision, _, cycle, _ = item
            if decision.verdict in (PASS, REJECT):
                notes.append(item)
                continue
            if target is not None:
                target.notified = False
            note(seq, NOT_READY, "plc_sync", target, cycle=cycle)
        if held is not None:
            settle("deadline_passed" if clock() >= held[0].deadline_at else "restart")
        try:
            if part is not None:
                abandon("restart", NOT_READY, "plc_sync", E_SYNC, True)
        except Exception as error:
            LOG.warning("part cleanup failed: %s", type(error).__name__)
        if armed_part is not None:
            note(armed_part.seq, NOT_READY, "plc_sync", armed_part)
        try:
            await asyncio.wait_for(link.write(INITIAL.copy()), config.watchdog)
        except Exception:
            pass
        finally:
            if strays:
                await asyncio.gather(*(item[1] for item in strays), return_exceptions=True)
                for item in strays:
                    stray(*item[:3])
            note_unattributed()
            if publisher is not None:
                hand_over()


COUNTERS = {1: "passes", 2: "rejects", 3: "rechecks"}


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
    inspector = Inspector(client, frames)
    inspector.startup()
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
    # The last result of an earlier run, or of an earlier version, is not one of this session.
    health.flush(force=True)
    memory = {}
    while True:
        try:
            async with open_link(config) as link:
                if WINDOWS:
                    await asyncio.wait_for(link.write(INITIAL.copy()), config.watchdog)
                if power is not None:
                    link = PowerGuard(link, power)
                health.update(connected=True, linkError=None)
                LOG.info("PLC link open mode=%s", config.mode)
                await serve(link, config, inspector, health=health, publisher=publisher, memory=memory)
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
