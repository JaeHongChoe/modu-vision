"""PLC inspection gateway: one part number in, one judged result out, recheck when unsure.

The PLC owns the command words and the gateway the status words (handshake.py). A part is
inspected only for a new occurrence the PLC requested after the gateway was waiting, while
both heartbeats were alive. Each inspection gets a token that is unique to this trigger
occurrence; it is the request key sent to the server and the name of the frame the camera
collector must deliver.

A pass needs three recorded facts (`missing_fact`): the camera's own evidence that the photo was
exposed for this occurrence, the server's answer for this photo, part and model in time, and the
PLC still holding this occurrence before the deadline. It is written only by `serve`'s `frame`
and only until the deadline. Everything else is recheck.

One rule for the result of a part. A part is its trigger number, session and occurrence.
  1. There is one durable record per part (receipts.Result). It is on disk before the camera is asked for a photo of the
     part, and its result before any output is tried. The PLC word, the notification and the state file are made from that
     record. No record of a result means recheck.
  2. A reject is final. Whatever brings it (the first answer, a late one, a photo sent again) and whatever happens
     afterwards (a restart, another part's answer, a file that cannot be read, a full queue), no recheck replaces it and
     nothing loses it. While the PLC holds the occurrence it is shown the reject, by a new process too. The notification
     is offered to the outbox until that has it, and goes out in place of the rechecks of the part that still wait.
  3. An answer belongs to its own part, told by the identity of the part and never by which part is in work.
  4. A photo keeps the part it was taken for (its request key names the record) and the run it was written in (its file name
     carries it) for as long as it waits. It is sent for that part and in that run, or put aside for a person
     (`HELD`). Only a photo whose part is really unknown is inspected without one.
Where the rule has a limit: a disk that takes no writes until the part's deadline. A part it did not register gets no photo
and is a recheck. A reject that came after the registration goes to the PLC from memory, to nobody else, and the
photo stays, so that a later process asks for the same answer again (`Inspector._keep`). With the record file lost
or damaged, a part the PLC still holds is a recheck; its reject stands in the server's record only.
A PLC that has taken a result, or has gone on, is not called back: the reject is then notified and on record.

What the PLC took is what it says in its received result (receipts.py), never what this side concludes from
the clock or from silence. A result the PLC does not confirm stays unknown.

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
import hashlib
import json
import logging
from logging.handlers import QueueHandler
import math
import os
from pathlib import Path
import queue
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

from handshake import COMPLETE, NONE, READY, READY_TAKEN, RESULT_TAKEN, WAITING, Reader, Writer
from line_platform import (LOCK_SECONDS, PRODUCTION, WINDOWS, PowerSession, read_frame, replace_file, require_endpoints,
                           require_photo_file, run_of, sharing_error, spool_lock, with_run, without_run)
from modu_line import Client, Decision
from protocols import INITIAL, transport
from receipts import Receipts
from refusals import CONTENT, KEY, LATER, LONGEST, PHOTO, REPORT, Refusals, identify, judge, photo_id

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
                raise ValueError("PLC 명령 영역(9워드)과 상태 영역(18워드)이 겹칩니다. command와 status 주소를 다시 정하십시오.")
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
        self.raised_at = self.armed_at = time.monotonic()   # `armed_at` moves to when its photo is asked for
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
        self.program = 0        # the PLC's program number when it raised this part
        self.written = []       # the results shown to the PLC for this occurrence, in order
        self.decision = self.ready = None   # the decision behind the last of them, and since when it was known
        self.passed = False     # the pass stood in a frame for the PLC
        self.withdrawn = None   # why the pass no longer stands there
        self.restored = False   # begun by an earlier run of the gateway
        self.received = None    # as `lastReceived` of the state file
        self.record = None      # its durable record (receipts.Result)
        self.judged = None      # the inspector's decision, before it is on disk
        self.outcome = None     # the result it was counted with
        self.photographed = False   # its photo was taken in: any further one under its name is another photo
        # What it waited for on disk: its record before its photo is asked for, its result before that goes out.
        self.stores = dict(record=[], result=[])

    def waits_for(self, which, stored):
        """``stored`` (receipts.Stored) is on its way to the disk."""
        if not any(stored in stores for stores in self.stores.values()):
            self.stores[which].append(stored)

    def waited(self):
        """Seconds until the disk had them, or up to now. A cycle that stands before it looks does not make a store longer."""
        waited = {}
        for which, stores in self.stores.items():
            seconds, end = 0.0, 0.0
            for stored in list(stores):   # they are stored in this order, several in one go
                begin, end = max(stored.asked, end), max(stored.at or time.monotonic(), end)
                seconds += max(0.0, end - begin)
            waited[which] = round(seconds, 3)
        return waited

    def remaining(self):
        return self.deadline_at - time.monotonic()


class Refused(ValueError):
    """An inspection the line must not act on, with the reason the notification carries."""

    def __init__(self, reason, message):
        super().__init__(message)
        self.reason = reason


class NoPhoto(Refused, TimeoutError):
    """The camera sent nothing for the part in time."""

    def __init__(self):
        super().__init__(NO_PHOTO, "no photo of this part before the deadline")


def _put_aside(source, folder, name, prefix="", into=None, run=None, until=None):
    """Into unattributed/ under a name of its own: a photo that waits there is never overwritten, and a name no
    folder can hold any more (255 bytes) is shortened to its hash first. ``run`` is the run it was written in; one
    without a known run goes to held/ instead, where nothing sends it."""
    into = folder / (into or (UNATTRIBUTED if run else HELD))
    name = without_run(name)
    if len(os.fsencode(prefix + name)) > 200:
        short = hashlib.sha256(os.fsencode(name)).hexdigest()[:32] + Path(name).suffix[:16]
        LOG.warning("photo put aside as %s: %s", prefix + short, name)
        name = short
    if (into / with_run(prefix + name, run)).exists():
        prefix += f"{time.time_ns()}-"
    if into.name == HELD:
        LOG.warning("photo set aside for a person, it does not say in which run it was written: %s", prefix + name)
    return _move(source, into, with_run(prefix + name, run), until)


def _move(source, folder, name, until=None):
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / name
    replace_file(source, target, until)
    return target


# Where the photos go, below the spool or the photo folder. A photo is in `taken` while its part is inspected
# and moves to `inspected` once the server has it. One that belongs to no part for certain, or that the server
# never got, goes to `unattributed` and is inspected apart (Unattributed). `held` has the photos nobody can tell the
# run of: they are for a person. `discarded` holds markers.
INSPECTED, TAKEN, UNATTRIBUTED, DISCARDED, HELD = "inspected", "taken", "unattributed", "discarded", "held"
TRIAL = "commissioning.json"   # the run of the gateway that started last, see Unattributed.separate


def last_run(folder):
    """The run of the gateway that worked in this folder last, or None when that is not known."""
    try:
        run = json.loads((Path(folder) / TRIAL).read_text(encoding="utf-8"))["run"]
        return run if run == PRODUCTION or run and commissioning_run(run) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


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


def file_error(error):
    """The file and the error of a refused file operation, without the folder: "armed.json WinError 5"."""
    name = Path(str(error.filename2 or error.filename or "")).name or "?"
    code = getattr(error, "winerror", None)
    return f"{name} WinError {code}" if code else f"{name} errno {error.errno}"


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
    LOCK_SECONDS = LOCK_SECONDS

    def __init__(self, folder, keep=200, part_code=None, code_wait=.1):
        self.part_code, self.code_wait = part_code, code_wait
        self.run = PRODUCTION   # the Inspector sets it; the collector writes it with every photo
        self.folder = Path(folder)
        self.lock = threading.Lock()
        self.current = None
        self.closing = None     # a part whose closing the disk did not let end
        self.retention = Retention(keep)

    def _publish(self, payload):
        self.folder.mkdir(parents=True, exist_ok=True)
        temporary = self.folder / ".armed.json.tmp"
        temporary.write_text(json.dumps(dict(payload, run=self.run)), encoding="utf-8")
        replace_file(temporary, self.folder / "armed.json")

    def _aside(self, path, part=None, until=None):
        if path.suffix == ".jpg":
            own = part is not None and path.stem == part.token
            # Under the name of the part only when it is the photo of the part: the first and only one.
            _put_aside(path, self.folder, path.name, "extra-" if own and part.photographed else "",
                       run=self.run if own else self._written_in(path), until=until)
        else:
            _move(path, self.folder / DISCARDED, path.name, until)

    def _written_in(self, photo):
        """The run the collector wrote beside the photo before it put the photo in place."""
        try:
            source = json.loads(photo.with_suffix(".source").read_text(encoding="utf-8"))
            return run_of(with_run(photo.name, source["run"]))
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def startup(self):
        self._publish({"part": 0, "token": None})
        for path in sorted(self.folder.glob("*"), key=lambda path: path.suffix != ".jpg"):   # photos before their markers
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
            # Another photo under this name after the first was taken: written by a program that looks for the
            # first one only where it left it.
            return not part.second_frame and not self.ambiguous(part) and not any(
                (self.folder / f"{part.token}{suffix}").exists() for suffix in (".untimed", ".jpg")) and (
                part.code_conflict or not (self.conflicting_code(part) or self.untimed(part)))

    def close(self, part):
        self.closing = part
        self.withdraw(part)
        self._clear(part)
        self.closing = None

    def close_again(self):
        """What the disk refused when the last part closed. Until then its photo would lie where nobody looks."""
        with self.lock:
            if self.closing is not None and self.current is None:   # else that part's own closing clears the folder
                self._publish({"part": 0, "token": None})
                self._clear(self.closing)
                self.closing = None

    def _clear(self, part):
        # Nothing is armed now, so any frame or marker left in the spool is late or stray. One wait for all of them.
        until = time.monotonic() + self.LOCK_SECONDS
        for path in sorted((p for p in self.folder.iterdir() if p.suffix in self.SUFFIXES), key=lambda p: p.suffix != ".jpg"):
            # A marker that appeared after the confirmation. A code camera's marker seen before
            # it already weakened the decision (code_conflict).
            if path.stem == part.token and path.suffix in (*self.SECOND, ".jpg") and not (
                    path.suffix in (".codeambiguous", ".codeuntimed") and part.code_conflict):
                part.second_frame = True
            try:
                self._aside(path, part, until)
            except FileNotFoundError:
                pass
            except PermissionError as error:
                if not sharing_error(error):
                    raise
                LOG.warning("stray frame locked during cleanup: %s", file_error(error))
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
                    raise NoPhoto()
                time.sleep(.005)
                continue
            part.sourced, part.photo, part.photographed = sourced, moved, True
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


def unacknowledged(folder, part, run):
    """The server does not have the photo of this part: it is sent again for it, whenever that is possible."""
    if part.photo is not None:
        try:
            _put_aside(part.photo, folder, part.photo.name, run=run)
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
        self.run = PRODUCTION   # the Inspector sets it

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
        # Nothing says when the camera software wrote one, except that it was after the start of the gateway before.
        run = last_run(self.folder)
        for path in self.folder.glob(glob):
            if path.is_file() and exact.fullmatch(path.relative_to(self.folder).as_posix()):
                _put_aside(path, self.folder, self._stored(path), f"startup-{time.time_ns()}-", run=run)
        prune(self.folder / INSPECTED, self.retention.keep)

    def arm(self, part):
        part.leftover = self.path(part.seq).exists()

    def ambiguous(self, part):
        return False

    def discard(self, seq):
        path = self.path(seq)
        try:
            _put_aside(path, self.folder, self._stored(path), f"{time.time_ns()}-", run=self.run)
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
                part.photographed = True
                break
            except FileNotFoundError:
                if part.closed.is_set() or part.remaining() <= 0:
                    raise NoPhoto()
                time.sleep(.005)
        data = read_frame(part.photo)
        if not 0 < len(data) <= self.LIMIT:
            raise ValueError("invalid image size")
        return data, f"{part.seq}.jpg"

    def acknowledged(self, part):
        acknowledged(self.folder, part)


class Undelivered:
    """Passes the server stored that are not a pass on the line (yet).

    A file per pass is written before the pass can go to the PLC. It is removed when the PLC took the pass,
    and when nobody can tell whether it did (receipts.py): that is never reported as not delivered. A pass
    the PLC was never shown, or took as something else, is reported to the server (Client.not_delivered) until
    the server confirms it or refuses it (refusals.py), so that its record does not stay a pass. One thread talks
    to the server; the PLC cycle only queues. After a report that was not confirmed it waits RETRY before the next
    one, whichever it is, then twice as long, up to LONGEST: a server without this call must not use up the line
    key's requests per minute.
    """

    RETRY = 5.0
    LOOK = 1.0

    def __init__(self, folder, report, refusals=None):
        self.folder, self.report = Path(folder) / "undelivered", report
        self.refusals = refusals or Refusals(folder)
        self.aside = {}     # token -> (decision id, reason): refused, waits for somebody to ask again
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

    def startup(self, fate=lambda token: "never"):
        """``fate`` says what became of a pass an earlier run left open (Receipts.fate)."""
        for path in sorted(self.folder.glob("*.json")) if self.folder.is_dir() else ():
            try:
                item = json.loads(path.read_text(encoding="utf-8"))
                token, decision_id, reason = item["requestKey"], item["decisionId"], item["reason"]
                known = "never" if reason else fate(token)
                if known == "open":
                    self.open[token] = decision_id   # the PLC's words still have to tell
                elif known in ("taken", "unknown"):
                    self._queue(gone=token)
                elif identify(REPORT, token) in self.refusals:
                    with self.lock:
                        self.aside[token] = decision_id, reason or "restart"
                    self._queue()
                else:
                    self._queue(due=(token, (decision_id, reason or "restart")))
            except (OSError, ValueError, KeyError, TypeError) as error:
                LOG.warning("undelivered record not read (%s)", type(error).__name__)

    def hold(self, token, decision_id):
        """The server stored a pass. Called on the inspection thread, before the answer is used."""
        with self.lock:
            self.open[token] = decision_id
        self._write(token, decision_id)

    def settled(self, token):
        """The PLC took the pass, or it stays unknown whether it did: nothing to report."""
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
        again, delay = 0.0, self.RETRY
        while True:
            held = self.aside or (self.due and self.refusals.stopped)
            pause = max(0.0, again - time.monotonic()) if self.due and not self.refusals.stopped else None
            self.wake.wait(self.LOOK if held and (pause is None or pause > self.LOOK) else pause)
            self.wake.clear()
            if self.aside:
                self.refusals.look()
            with self.lock:
                for token in [token for token in self.aside if identify(REPORT, token) not in self.refusals]:
                    self.due[token] = self.aside.pop(token)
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
                if time.monotonic() < again or self.refusals.stopped:
                    break
                try:
                    status = self.report(token, decision_id, reason)
                    fault = f"http_{status}"
                except OSError:
                    status, fault = 0, "server_unavailable"
                except ValueError:      # no server would take it
                    status, fault = 422, "invalid_report"
                if not 200 <= status < 300:
                    kind = judge(status)
                    if kind == KEY:
                        self.refusals.stop(fault)
                        break
                    if kind == CONTENT:
                        self.refusals.add(REPORT, token, identify(REPORT, token), fault)
                        with self.lock:
                            self.aside[token] = self.due.pop(token)
                        continue
                    LOG.warning("token=%s not-delivered report not confirmed (%s); %d waiting", token, fault, len(due))
                    self.refusals.delayed = fault
                    again, delay = time.monotonic() + delay, min(2 * delay, LONGEST)
                    with self.lock:
                        self.due[token] = self.due.pop(token)   # one that fails must not hold up the others
                    continue
                delay, self.refusals.delayed = self.RETRY, None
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
    folder, and from parts whose request never reached the server. The photo of a part, told by its name, is
    sent once more as the request of that part: a reject is the part's. Every other one is sent without a part number
    and never answers the PLC: a reject is recorded by the server and notified under the name of the photo.
    One thread sends them, one at a time and only while no part is being inspected. The server takes 120 requests a
    minute from a line key, those of the parts included: these never use more than one in PACE seconds, and
    after a failure they wait RETRY, then twice as long, up to LONGEST, before the next photo is tried. What the
    server refuses is put aside (refusals.py)."""

    RETRY = 5.0
    LOOK = .25
    PACE = 3.0
    STORE = 2.0   # how long a reject may take to get on disk

    def __init__(self, folder, client, refusals=None, receipts=None, undelivered=None):
        self.folder, self.client = Path(folder), client
        self.run = getattr(client, "commissioning", None) or PRODUCTION
        self.refusals = refusals or Refusals(folder)
        self.receipts, self.undelivered = receipts or Receipts(None), undelivered
        self.delay = self.RETRY
        self.tried = ""                 # the photo that failed last: the others come first
        self.free = threading.Event()   # no part is being inspected
        self.free.set()
        self.working = set()            # tokens whose inspection has not ended (Inspector)
        self.found = deque()            # rejects for serve(): (trigger or 0, photo, decision)
        self.count = None               # photos waiting; None until the folder was read
        self.stop = threading.Event()
        self.close_again = lambda: None   # SpoolFrames.close_again (Inspector)

    def start(self):
        self.left_over()
        self.separate()
        threading.Thread(target=self._run, daemon=True, name="unattributed").start()

    def left_over(self):
        """Photos in taken/ no inspection works on: an earlier process ended while the server had one, or before, or
        it could not be moved when its inspection ended."""
        for path in (self.folder / TAKEN).glob("*"):
            if path.stem in self.working:
                continue
            record = self.receipts.find(path.stem)
            if record is not None:
                self.receipts.identify(record, photo=True)
            _put_aside(path, self.folder, path.name, run=record and (record.run or PRODUCTION))

    def separate(self):
        """Photos of production and of a commissioning run never mix. The server records a request of a run apart
        from production, so a production photo sent in a run would lose its reject, and a photo of a run sent
        afterwards would stand among the parts. The name of a photo says in which run it was written, and only the
        photos of the present run are sent. Those of production wait until the run is over; those an ended run
        left are of its trial parts and are not inspected. TRIAL names the present run, for photos that cannot say it
        themselves (TemplateFrames.startup)."""
        folder = self.folder / UNATTRIBUTED
        for path in list(folder.iterdir()) if folder.is_dir() else ():
            if path.is_file() and path.name[0] != "." and run_of(path.name) not in (None, PRODUCTION, self.run):
                LOG.warning("photo of an ended commissioning run not inspected: %s", path.name)
                _put_aside(path, self.folder, path.name, into=INSPECTED)
        self.folder.mkdir(parents=True, exist_ok=True)
        temporary = self.folder / f".{TRIAL}.tmp"
        temporary.write_text(json.dumps({"run": self.run}), encoding="utf-8")
        replace_file(temporary, self.folder / TRIAL)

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
        self.close_again()
        self.left_over()
        try:
            waiting = sorted(entry.name for entry in os.scandir(self.folder / UNATTRIBUTED)
                             if entry.is_file() and not entry.name.startswith("."))
        except FileNotFoundError:
            waiting = []
        except OSError:
            self.count = None
            raise
        for name in [name for name in waiting if run_of(name) is None]:
            _put_aside(self.folder / UNATTRIBUTED / name, self.folder, name)
        waiting = [name for name in waiting if run_of(name) == self.run]
        if self.refusals.known:
            self.refusals.look()
            idents = {name: photo_id(self.folder / UNATTRIBUTED / name) for name in waiting}
            self.refusals.keep(PHOTO, set(idents.values()))   # those of another run are told again when it is their turn
            waiting = [name for name in waiting if idents[name] not in self.refusals]
        self.count = len(waiting)
        for name in sorted(waiting, key=lambda name: (name <= self.tried, name)):
            if self.refusals.stopped:
                return
            self.free.wait()
            if self.stop.is_set():
                return
            fault = self._inspect(self.folder / UNATTRIBUTED / name)
            if self.refusals.stopped:
                return
            self.refusals.delayed = fault
            if fault:
                self.tried, pause = name, self.delay
                self.delay = min(2 * self.delay, LONGEST)
                self.stop.wait(pause)
                return
            self.delay = self.RETRY
            self.stop.wait(self.PACE)

    def _inspect(self, path):
        """Sends one photo. Returns None when it is dealt with, else why it has to be sent again."""
        try:
            ident, data = photo_id(path), read_frame(path)
        except FileNotFoundError:
            return None
        except OSError as error:
            return type(error).__name__   # locked for a while, or not readable for this account
        name = without_run(path.name)
        photo = Path(name).stem
        record = self.receipts.find(photo)
        if record is not None and record.key is None:
            record = None   # an earlier photo without a part, of the same name
        # A hash, because a file name may hold characters or a length that no request key can. With the content,
        # because a camera may use a name again: an answer to the earlier photo never stands for this one.
        key = record.token if record else "apart-" + hashlib.sha256(os.fsencode(name) + b"\0" + data).hexdigest()
        decision = self.client.inspect_bytes(data, "photo" + path.suffix, request_id=key, capture=UNPROVEN,
                                             **({"part_id": record.identity} if record else {}))
        if record and decision.refusal == "idempotency_conflict":
            # The server has another photo for this part: this one cannot be told to be of it.
            _put_aside(path, self.folder, name, "extra-", run=self.run)
            return None
        if not decision.decision_id:
            fault = decision.reasons[0]
            status = re.fullmatch("http_([0-9]{3})", fault)
            kind = judge(int(status.group(1)), decision.refusal) if status else (
                CONTENT if fault == "invalid_filename" else LATER)
            if kind == KEY:
                self.refusals.stop(fault)
            elif kind == CONTENT:
                self.refusals.add(PHOTO, path.name, ident, " ".join(filter(None, (fault, decision.refusal))))
                self.count -= 1
                return None
            LOG.warning("photo not inspected yet photo=%s: %s %s", photo, fault, decision.refusal or "")
            return fault
        LOG.info("photo inspected apart photo=%s part=%s verdict=%s", photo, record and record.key, decision.verdict)
        if record and self.undelivered and (decision.stored or decision.verdict) == PASS:
            self.undelivered.hold(key, decision.decision_id)   # a server that does not know `capture`
            self.undelivered.refused(key, CAPTURE)
        if decision.verdict == REJECT:
            if record:
                # The same answer again adds nothing. On record it may stand with what only the last check found.
                if not (record.rejected and record.decision.decision_id == decision.decision_id):
                    self.receipts.decide(record, decision)
            else:
                trigger = re.fullmatch(r"(?:extra-)?[0-9a-f]{8}-[0-9]+-([0-9]+)(-[0-9]+)?", photo)   # a token of `serve`
                record = self.receipts.photo(key, photo, int(trigger.group(1)) if trigger else 0, decision)
            if not record.wait(self.STORE):
                return "not_stored"   # the photo stays: the server gives the same answer again
            self.found.append((record.seq, photo, decision))
        if record and record.photo:
            self.receipts.identify(record, photo=False)
        _put_aside(path, self.folder, name, into=INSPECTED)
        self.count -= 1
        return None


class Inspector:
    """Runs in a worker thread per part: wait for this part's frame, then ask the server."""

    def __init__(self, client, frames):
        self.client, self.frames = client, frames
        report = getattr(client, "not_delivered", None)
        self.refusals = Refusals(frames.folder)
        self.undelivered = Undelivered(frames.folder, report, self.refusals) if report else None
        self.receipts = Receipts(frames.folder, getattr(client, "received_different", None),
                                 getattr(client, "commissioning", None))
        self.apart = Unattributed(frames.folder, client, self.refusals, self.receipts, self.undelivered)
        frames.run = self.apart.run
        self.apart.close_again = getattr(frames, "close_again", self.apart.close_again)

    def startup(self):
        self.frames.startup()
        self.receipts.startup()
        self.apart.start()
        if self.undelivered:
            self.undelivered.startup(self.receipts.fate)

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

    def settled(self, part):
        """The PLC took the pass of this part, or it stays unknown whether it did."""
        if self.undelivered:
            self.undelivered.settled(part.token)

    def refused(self, part, reason):
        """The PLC was never shown a pass for this part, or took something else. Does nothing unless the server
        stored a pass."""
        if self.undelivered:
            self.undelivered.refused(part.token, reason)

    def waiting(self):
        """Counts for the state file. None: not known."""
        return dict(undelivered=self.undelivered.waiting() if self.undelivered else None, unattributed=self.apart.count,
                    **self.refusals.summary())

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
        """Returns the decision for this part when it is on record."""
        self.receipts.register(part)
        if not getattr(self.frames, "part_code", None):   # else the code names the part, once it was read
            self.receipts.identify(part.record, str(part.seq))
        self.apart.working.add(part.token)
        try:
            decision = self._inspect(part)
            if self._keep(part, decision) and decision.decision_id:
                self.frames.acknowledged(part)
            return decision
        finally:
            if part.photo is not None:
                self.receipts.identify(part.record, photo=True)
                unacknowledged(self.frames.folder, part, self.apart.run)
            self.apart.working.discard(part.token)

    def _keep(self, part, decision):
        """Whether the photo has done its duty. That of a reject which is not on disk by the deadline stays."""
        self.receipts.decide(part.record, decision)
        if decision.verdict != REJECT:
            return True
        part.waits_for("result", part.record.stored)
        return part.record.wait(max(RECORD, part.remaining()))

    def _inspect(self, part):
        spool = isinstance(self.frames, SpoolFrames)
        part.waiting = True
        data, name = self.frames.take(part)
        part.waiting = False
        identity, reason = self.frames.identity(part) if spool else (str(part.seq), None)
        part.identity = identity
        self.receipts.identify(part.record, identity)
        part.code_conflict = reason in ("second_frame", "camera_clock_unverified")
        capture = self.evidence(part)
        hold = None if capture else CAPTURE
        # A part the PLC gave up on meanwhile is not sent any more (stop): its photo is inspected apart.
        decision = self.client.inspect_bytes(data, name, request_id=part.token, part_id=identity,
                                             deadline=part.deadline_at, stop=part.closed,
                                             **({"capture": UNPROVEN} if hold else {}))
        if decision.reasons[:1] in (["http_401"], ["http_403"]):
            self.refusals.stop(decision.reasons[0])
        if decision.decision_id:
            self.refusals.resume()
            if (decision.stored or decision.verdict) == PASS and self.undelivered:
                self.undelivered.hold(part.token, decision.decision_id)
                if hold:   # a server of an earlier version does not know `capture` and stored a pass
                    self.undelivered.refused(part.token, CAPTURE)
        rejected = decision.verdict == REJECT
        if rejected:
            self.receipts.decide(part.record, decision)   # nothing below can take it away any more
            try:
                return self._marked(part, decision, reason, hold)
            except Exception as error:
                LOG.warning("part=%d reject stands, its markers were not read (%s)", part.seq, type(error).__name__)
                return decision
        decision = self._marked(part, decision, reason, hold)
        if decision.verdict != PASS:
            return decision
        if not identity or decision.part_id != identity:
            raise Refused("part_unverified", "the pass does not name this part")
        known = {field.name: getattr(decision, field.name) for field in fields(Decision)}
        return Judged(**known, capture=capture, answer=f"model {decision.model_id}")

    def _marked(self, part, decision, reason, hold):
        """The decision with what the collectors marked. Only a would-be pass is weakened by it."""
        spool, rejected = isinstance(self.frames, SpoolFrames), decision.verdict == REJECT
        second = self.frames.ambiguous(part)
        if second and not rejected:
            raise Refused("second_frame", "more than one frame for one part")
        if spool and (self.frames.conflicting_code(part) or self.frames.untimed(part)):
            # The code camera sent another frame while the server judged: the decision cannot pass.
            part.code_conflict = True
            reason = "second_frame" if self.frames.conflicting_code(part) else "camera_clock_unverified"
        added = list(dict.fromkeys(why for why in (
            "second_frame" if second else None, reason, hold if decision.verdict == PASS else None) if why))
        if added:
            part.code_unreadable = reason == "code_unreadable"
            LOG.warning("part=%d review=%s", part.seq, ",".join(added))
            # `hold` only names a pass that was lowered: a recheck of the model keeps the model's reason first.
            # Only a would-be pass is weakened. A reject stays a reject, with the reasons added.
            return replace(decision, verdict=REJECT if rejected else RECHECK,
                           reasons=added + [why for why in decision.reasons if why not in added])
        return decision


RECORD = 1.0   # seconds an answer waits for the disk at the least, also after the deadline


def decision_words(decision_id):
    raw = bytes.fromhex(decision_id or "")
    if len(raw) != 16:
        raise ValueError("missing decision")
    return list(struct.unpack(">8H", raw))


def reject_words(decision):
    """A reject counts without a decision number too."""
    try:
        return decision_words(decision.decision_id)
    except ValueError:
        return [0] * 8


def _write_status(path, text):
    temporary = path.with_suffix(".tmp")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


class StatusFile:
    """Writes the newest status on a thread of its own: neither the PLC cycle nor the record of a part waits for this file.

    A status that was not written yet is replaced by the next one. A failed one is not tried again, the next comes
    within a second. The thread starts here, not on the cycle: a start can stand on a busy processor."""

    def __init__(self, path):
        self.path = path
        self.changed = threading.Condition()
        self.text, self.writing = None, False
        threading.Thread(target=self._run, daemon=True, name="status-file").start()

    def put(self, text):
        with self.changed:
            self.text = text
            self.changed.notify_all()

    def wait(self, seconds):
        """Whether nothing is left to write, after ``seconds`` at the most. Never on the PLC cycle."""
        with self.changed:
            return self.changed.wait_for(lambda: self.text is None and not self.writing, seconds)

    def _run(self):
        failing = False
        while True:
            with self.changed:
                self.changed.wait_for(lambda: self.text is not None)
                text, self.text, self.writing = self.text, None, True
            try:
                _write_status(self.path, text)
                failing = False
            except Exception as error:   # this thread has to go on, whatever it is
                if not failing:   # once for a failure that lasts, not once a second
                    LOG.warning("status file not written (%s); the check command sees the last one until it can be",
                                file_error(error) if isinstance(error, OSError) else type(error).__name__)
                failing = True
            with self.changed:
                self.writing = False
                self.changed.notify_all()


class Health:
    """Small JSON status for doctor. Never holds the key. Its own time says how old it is."""

    def __init__(self, path, mode, commissioning=None):
        self.path = Path(path) if path else None
        self.file = StatusFile(self.path) if path else None
        self.mode = mode
        # lastPart, lastResult and lastError are the response number, result word and error word of the
        # last frame that closed a trigger, for a one-to-one comparison with what the PLC received. lastReceived is
        # the received result the PLC reported for it, "unknown" when nobody can tell, None while it is open.
        self.data = {"mode": mode, "instance": secrets.token_hex(8), "parts": 0, "passes": 0, "rechecks": 0, "rejects": 0, "late": 0,
                     "receivedUnknown": 0, "rejectsAsRecheck": 0, "unattributedRejects": 0, "lastReceived": None,
                     "lastError": None, "lastPart": None, "lastOccurrence": None, "lastResult": None, "commissioning": commissioning,
                     "spool": None, "stores": None, "cycle": None}
        self.written = 0

    def update(self, **values):
        self.data.update(values)

    def flush(self, force=False):
        """Hands the status over to be written, at most once a second unless ``force``. Never waits for the file."""
        if self.file is None:
            return
        now = time.monotonic()
        if not force and now - self.written < 1:
            return
        self.written = now
        self.data["updatedAt"] = time.time()
        self.data["logDropped"] = sum(log.dropped for log in logging.getLogger().handlers if isinstance(log, LogQueue))
        self.file.put(json.dumps(self.data, ensure_ascii=False))


async def serve(link, config, inspect_one, *, health=None, publisher=None, memory=None):
    """The PLC cycle. Returns only by exception; the caller reconnects.

    ``memory`` (a dict the caller keeps) carries the records and the part whose received result is still open across a
    reconnection. Without a file a new process has neither."""
    run = secrets.token_hex(4)
    counter = 0

    def hook(name):
        return getattr(inspect_one, name, None) or (lambda *_: None)

    arm_hook, close_hook, discard_hook = hook("arm"), hook("close"), hook("discard")
    code_hook, settled_hook, refused_hook = hook("seen_code"), hook("settled"), hook("refused")
    confirm_hook = getattr(inspect_one, "confirm", None) or (lambda _: True)
    health = health or Health(None, config.mode)
    memory = {} if memory is None else memory
    receipts = memory.setdefault("receipts", getattr(inspect_one, "receipts", None) or Receipts(None))
    codes = getattr(config, "part_code", None)
    if publisher is not None and hasattr(publisher, "told"):
        publisher.told = receipts.told
    clock = time.monotonic
    read = Reader(link.read)
    write = Writer(link.write, secrets.randbelow(65535))
    armed = False
    pending = None       # the inspection of `part`
    part = None          # the part being inspected
    passing = None       # the part whose pass is asserted, until its deadline
    shown = memory.pop("shown", None) or reopened(receipts)   # the part whose received result is still open
    strays = []          # (part, inspection, reason, blocks): inspections of parts that ended without them
    latest = None        # the part whose outcome stands in the state file
    active = None        # the command key this side answers now
    used = receipts.last   # session and occurrence of the last trigger: only a later one starts a part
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
        """The status words for the current command. A pass never stands here, see `frame`. A result for a part with a
        reject on record is that reject, whoever answers."""
        nonlocal answered
        answered = command
        final = rejected() if phase == COMPLETE else None
        if final:
            result, error, ids = RESULT[REJECT], OK, final
        if phase == COMPLETE and result != RESULT[PASS] and shown is not None and shown.key == command.key:
            if shown.written[-1:] != [result]:
                shown.written.append(result)
                receipts.show(shown)
        # "Waiting" with the PLC's own occurrence tells it that what it took is stored. Any other one carries 0.
        occurrence = command.occurrence if phase != WAITING or receipts.holds(command) else 0
        status[:] = [0 if phase == WAITING else command.seq, int(phase == READY), RESULT[RECHECK] if result == 1 else result,
                     tick, error, *ids, command.session, occurrence, phase, 0, 0]

    def frame():
        """The words for the PLC. The only place that writes a pass, and only until the deadline."""
        words = status.copy()
        if passing is not None and live and command.key == passing.key == answered.key:
            if clock() < passing.deadline_at:
                words[2] = RESULT[PASS]
                passing.passed = True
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
            receipts.identify(target.record, seen=target.seen_code)

    # The longest time this cycle stood in one step of the frame source (arm, confirm, close) for the current part,
    # and the file one of them could not change. These steps are file operations of the spool: while one waits, no
    # word is read or written.
    hold, refused = 0.0, None
    # The longest time from one turn of this cycle to the next for the current part, whatever it stood for.
    stood, turn = 0.0, clock()
    closed = health.data["parts"]   # how many the status file has been told of

    def timed(step, target):
        nonlocal hold, refused
        begun = clock()
        try:
            return step(target)
        except OSError as error:
            refused = refused or file_error(error)
            LOG.warning("part=%d spool file not changed after %.3f s: %s", target.seq, clock() - begun, file_error(error))
            raise
        finally:
            hold = max(hold, clock() - begun)

    def release(outcome=3):
        # Let the frame source go of the part once; a failure leaves the gateway not ready.
        if not part.released:
            note_code(part)
            part.released = True
            try:
                timed(close_hook, part)
            except Exception:
                record_close(outcome, E_SYNC)
                raise

    def record_close(outcome, error, reason=None):
        nonlocal part, latest
        elapsed, stores, cycle = clock() - part.raised_at, part.waited(), max(stood, clock() - turn)
        LOG.info("part=%d token=%s result=%d error=%d seconds=%.3f cycle=%.3f hold=%.3f stores=%.3f+%.3f", part.seq, part.token,
                 outcome, error, elapsed, cycle, hold, stores["record"], stores["result"])
        health.update(lastPart=part.seq, lastOccurrence=part.key[2], lastResult=outcome, lastError=error, parts=health.data["parts"] + 1,
                      spool=dict(part=part.seq, hold=round(hold, 3), error=refused),
                      stores=dict(stores, part=part.seq, seconds=round(elapsed, 3)),
                      cycle=dict(part=part.seq, seconds=round(cycle, 3)))
        health.data[COUNTERS[outcome]] += 1
        health.data["late"] += error == E_DEADLINE
        # The decision and the model of an earlier part never stand beside this one. The reasons are those on its record.
        decision = part.record and part.record.decision
        reasons = list(decision.reasons) if decision else []
        if decision and decision.verdict == REJECT and outcome == RESULT[RECHECK] and reason:
            reasons.insert(0, reason)   # the reject on record came too late for this answer: say why it is a recheck
        health.update(lastDecisionId=None, lastReasons=reasons, lastModel=None, lastFacts=None, lastReceived=part.received)
        part.outcome = outcome
        latest, part = part, None

    def recount(target, before, after, error):
        """The outcome of a part that was counted already turned out to be another one."""
        health.data[COUNTERS[before]] -= 1
        health.data[COUNTERS[after]] += 1
        health.data["late"] += error == E_DEADLINE
        target.outcome = after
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
        """The result of a part that is no reject (those: `rejects`): on its record, then notified. Neither once a
        reject stands."""
        if target is not None:
            if target.notified or target.record.rejected:
                return
            target.notified = True
            cycle = target.record.name
            receipts.decide(target.record, decision or Decision(verdict, [reason], [], None))
        if publisher is None:
            return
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

    def rejects():
        """The outputs of the rejects on record that have not been made: whatever brought them, and whenever."""
        nonlocal last_id, latest
        for record in receipts.fresh(part and part.record):
            target, decision = record.part, record.decision
            if record.key is None:
                LOG.warning("reject in a photo without a part photo=%s decision=%s", record.name, decision.decision_id)
                health.data["unattributedRejects"] += 1
            elif target is not None and target.outcome == 3:
                LOG.warning("part=%d token=%s late reject", target.seq, target.token)
                recount(target, 3, 2, OK)
            if latest is not None and latest.record is record:
                health.update(lastResult=2)
                record_decision(decision, latest.code_unreadable)
        if part is None and command is not None and active == command.key and command.raised and status[15] == COMPLETE:
            words = rejected()
            if words and status[2] != RESULT[REJECT]:
                last_id = words
                answer(COMPLETE, RESULT[REJECT], OK, words)
        for record in receipts.untold():
            if publisher is None:
                receipts.told(record.name, None)
                continue
            target, decision = record.part, record.decision
            if target is not None:
                note_code(target)
            # A reject in a photo that belongs to no part for certain names no part, only the photo.
            name = (record.identity or record.seen or (None if codes else str(record.seq))) if record.key else None
            decision = replace(decision, part_id=name, echoed_part_id=name, reasons=[
                *(["unattributed_photo"] if record.key is None else []), *decision.reasons])
            notes.append((None, record.seq, decision, publisher.epoch, record.name, record.ready))

    def hand_over():
        for target, seq, decision, epoch, cycle, ready_at in notes:
            if decision.part_id is None and target is not None and target.seen_code and decision.verdict != PASS:
                # A code read up to the moment the part closed (release) still names the recheck.
                decision = replace(decision, part_id=target.seen_code, echoed_part_id=target.seen_code)
            try:
                publisher.submit(seq, decision, epoch, cycle, ready_at)
                if decision.verdict == REJECT and not hasattr(publisher, "told"):
                    receipts.told(cycle, True)   # it cannot say what became of it
            except Exception:  # an outbox never stops the PLC cycle, and is never logged on it
                health.data["mqttHandOverErrors"] = health.data.get("mqttHandOverErrors", 0) + 1
        notes.clear()

    def withdraw(late):
        """The pass no longer stands in the status words. The line is told recheck; whether the PLC had taken the
        pass by then, only its received result says (`conclude`)."""
        nonlocal passing
        target, passing = passing, None
        target.withdrawn = "deadline_passed" if late else "plc_not_accepted"
        recount(target, 1, 3, E_DEADLINE if late else E_SYNC)
        if late:
            answer(COMPLETE, RESULT[RECHECK], E_DEADLINE, [0] * 8)
            note(target.seq, RECHECK, "deadline", target)
        else:
            note(target.seq, NOT_READY, "plc_sync", target)

    def conclude(received=None, unknown=None):
        """The open part ends: the PLC says what it took, or it stays unknown."""
        nonlocal shown, passing
        if received is not None and received not in RESULT.values():
            received, unknown = None, f"value_{received}"   # 0 or no result at all: the program says nothing
        target, shown = shown, None
        offered = target.passed or (target.restored and RESULT[PASS] in target.written)
        if not offered and RESULT[PASS] in target.written:
            target.written.remove(RESULT[PASS])   # stored in advance, but no frame carried it
        receipts.end(target, received, unknown)
        known = unknown is None
        if latest is target or part is target:
            target.received = received if known else "unknown"
            if latest is target:
                health.update(lastReceived=target.received)
        if not known:
            health.data["receivedUnknown"] += 1
            LOG.warning("part=%d token=%s not known what the PLC took: %s", target.seq, target.token, unknown)
        elif received == RESULT[RECHECK] and RESULT[REJECT] in target.written:
            health.data["rejectsAsRecheck"] += 1   # its own timer ended first, or the program is wrong: see doctor
        if not offered:
            return
        if known and received == RESULT[PASS]:
            LOG.info("part=%d token=%s the PLC took the pass", target.seq, target.token)
            if target is passing:
                passing = None
            elif target.withdrawn:
                recount(target, 3, 1, OK)
                health.data["late"] -= target.withdrawn == "deadline_passed"
                target.notified = False
            settled_hook(target)
            if target.decision is not None:
                note(target.seq, target=target, decision=target.decision, ready_at=target.ready)
            return
        if target is passing:
            withdraw(False)
        if known:
            refused_hook(target, target.withdrawn or "plc_not_accepted")
        else:
            settled_hook(target)

    def file_held():
        """The PLC holds a result that belongs to no open part: this side was replaced, lost its file or had given the
        part up as unknown. It waits until the result is stored, so it is stored as it is. It says nothing about
        what the server was told: that part ended as unknown, or this side never knew it."""
        nonlocal used
        same = latest is not None and latest.key[1:] == command.key[1:]
        if same and latest.seq != command.seq:
            return   # the number changed under the same occurrence: the PLC's memory is wrong, it is not released
        target = Part(command.seq, f"{run}-held-{secrets.token_hex(4)}", clock(), command.key)
        target.program, target.written = command.program, list(latest.written) if same else None
        used = receipts.last = command[2:4]
        LOG.warning("part=%d session=%d occurrence=%d the PLC holds result %d without an open part: stored",
                    *command.key, command.received)
        receipts.end(target, command.received)

    def begin(target):
        """The status words stand for this part from now on. A part the PLC still holds keeps its record."""
        nonlocal shown, used
        receipts.register(target, receipts.known(target.key))
        if shown is not None:
            conclude(unknown="next_part")
        used = receipts.last = command[2:4]
        shown = target
        target.program = command.program
        receipts.show(target)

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
        record_close(3, error, reason)

    def stray(target, inspection, why):
        """The server's answer for a part that has ended: a reject still counts, a pass is reported back."""
        if not inspection.cancelled():
            inspection.exception()
        refused_hook(target, why)
        receipts.give_out(target.record)   # a reject: `judge` has waited for the disk, `rejects` makes the outputs

    def judge(target):
        """On the inspection thread: the decision, and on disk before anything is made from it."""
        decision = inspect_one(target)
        receipts.identify(target.record, target.identity)
        record = target.record
        if not (target.released and record.rejected):   # else answered at the deadline: what the cycle put on record stands
            receipts.decide(record, decision)
        target.judged = decision
        target.waits_for("result", record.stored)
        record.wait(max(RECORD, target.remaining()))
        return decision

    def rejected():
        """The words of the reject on record for the part the PLC holds, if any."""
        if command is None:
            return None
        record = receipts.known(command.key)
        if record is None or not record.final:
            return None
        return reject_words(record.decision)

    def ask():
        """Asks for the photo of the part: its record is on disk, so whatever comes of the photo finds its part, in a
        later process too."""
        nonlocal pending
        part.armed_at = time.monotonic()   # a photo from before this moment is not its photo
        timed(arm_hook, part)
        pending = asyncio.create_task(asyncio.to_thread(judge, part))
        answer(READY, RESULT[RECHECK], OK, [0] * 8)

    async def finish():
        """The inspection of the current part is done: answer it."""
        nonlocal pending, passing, last_id, command
        target, inspection, pending = part, pending, None
        try:
            # At the deadline an answer the disk has not taken yet counts all the same.
            decision = target.record.decision if target.record.rejected else target.judged or inspection.result()
            ready, error = clock(), OK
            if decision.verdict != PASS:   # does nothing unless the server stored a pass for this part
                refused_hook(target, "deadline_passed" if "deadline" in decision.reasons else "plc_not_accepted")
            if decision.verdict == REJECT:
                second = False
                try:
                    second = not timed(confirm_hook, target)
                except Exception as fault:   # nothing that can turn up now changes a reject
                    LOG.warning("part=%d reject stands, the last check failed (%s)", target.seq, type(fault).__name__)
                try:
                    release(RESULT[REJECT])
                finally:
                    if second or target.second_frame:
                        decision = replace(decision, reasons=list(dict.fromkeys(["second_frame", *decision.reasons])))
                        receipts.decide(target.record, decision)
                    receipts.give_out(target.record)
                    if part is None:   # cleanup failed and closed it
                        record_decision(decision, target.code_unreadable)
                last_id = reject_words(decision)
                answer(COMPLETE, RESULT[REJECT], OK, last_id)
            else:
                # Withdraws the part from the collectors, then checks it; nothing more can be written
                # for it. Cleanup quarantines anything that still turns up.
                if not timed(confirm_hook, target):
                    raise Refused("second_frame", "more than one frame for one part")
                release()
                if target.second_frame:
                    raise Refused("second_frame", "a second frame turned up while the part closed")
                if decision.verdict == PASS:
                    # The pass is on disk before the PLC can see it: a later run then knows that it may have.
                    if shown is target:
                        target.decision, target.ready = decision, ready
                        target.written.append(RESULT[PASS])
                        stored = receipts.show(target)
                        target.waits_for("result", stored)
                        await asyncio.wait_for(asyncio.wrap_future(stored), max(0, target.remaining()))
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
            target.decision, target.ready = decision, ready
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
            if target.judged is not None and not target.judged.decision_id:
                # The client says why there is no answer to act on (no connection, HTTP status).
                health.update(lastReasons=[reason, *target.judged.reasons])
            refused_hook(target, "deadline_passed" if failed == E_DEADLINE else "plc_not_accepted")

    def not_armed(cycle):
        """A trigger this process may not answer with an inspection: raised before it was ready, or used before."""
        nonlocal latest
        if shown is None or (shown.key, shown.program) != (command.key, command.program):
            begin(Part(command.seq, cycle, clock(), command.key))
        words = rejected()
        if words:
            LOG.warning("part=%d the reject is written again", command.seq)
            answer(COMPLETE, RESULT[REJECT], OK, words)
            health.update(lastPart=command.seq, lastOccurrence=command.occurrence, lastResult=2, lastError=OK)
            record_decision(shown.record.decision, shown.code_unreadable)
            latest = shown
            return
        LOG.warning("part=%d error=%d trigger without a waiting gateway", command.seq, E_UNARMED)
        discard_hook(command.seq)
        answer(COMPLETE, RESULT[RECHECK], E_UNARMED, [0] * 8)
        health.update(lastPart=command.seq, lastOccurrence=command.occurrence, lastResult=3, lastError=E_UNARMED,
                      lastDecisionId=None, lastReasons=["not_armed"], lastModel=None, lastFacts=None, lastReceived=None)
        latest = shown
        receipts.decide(shown.record, Decision(RECHECK, ["not_armed"], [], None))
        note(command.seq, RECHECK, "not_armed", cycle=shown.record.name)

    try:
        while True:
            command = await read_command()
            now = clock()
            stood, turn = max(stood, now - turn), now
            if seen != command.heartbeat:
                live = seen is not None
                seen, changed = command.heartbeat, now
            elif now - changed >= config.watchdog:
                if live:
                    LOG.warning("error=%d PLC heartbeat stopped at %d", E_SYNC, command.heartbeat)
                live = False
            if shown is not None and not read.unmarked:
                received = command.receipt(shown)
                if received is not None:
                    conclude(received)
                elif live:   # without a heartbeat these may be words of a memory that was cleared
                    if command.key[1:] != shown.key[1:]:
                        conclude(unknown="plc_restart" if command.session != shown.key[1] else "next_part")
                    elif command.program != shown.program:
                        conclude(unknown="program_changed")
                    elif command.phase == NONE:
                        conclude(unknown="step_0")
                    elif command.key != shown.key:
                        conclude(unknown="other_number")
            if (shown is None and live and not read.unmarked and command.phase == RESULT_TAKEN
                    and command.received in RESULT.values() and receipts.stored() and not receipts.holds(command)):
                file_held()
            if passing is not None:
                late = now >= passing.deadline_at
                if late or not live or command.key != passing.key or not command.raised:
                    withdraw(late and live and command.key == passing.key and command.raised)
            for item in [item for item in strays if item[1].done()]:
                strays.remove(item)
                stray(*item[:3])
            if not synced:
                synced, active = True, command.key
                if command.raised:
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
                elif live and not receipts.stored():
                    # The PLC holds what it took until this side has it on disk: no "waiting" before that, and one
                    # that stands from before no longer carries the occurrence.
                    active, armed = None, False
                    if status[15] == WAITING:
                        answer(WAITING, RESULT[RECHECK], E_SYNC, last_id)
                else:
                    active = None
                    # A PLC that holds a result this side cannot store is told so and gets no next part.
                    lost = command.phase == RESULT_TAKEN and not receipts.holds(command)
                    armed = live and not command.raised and not lost and not any(item[3] for item in strays)
                    answer(WAITING, RESULT[RECHECK], OK if armed else E_SYNC, last_id)
            elif active != command.key:
                active = command.key
                # No decision ID until this part has its own; idle frames keep the latest one.
                fresh = command.occurrence and (command.session != used[0] or command.occurrence > used[1])
                if armed and fresh:
                    counter += 1
                    hold, refused, stood = 0.0, None, 0.0
                    part = armed_part = Part(command.seq, f"{run}-{counter}-{command.seq}", now + cutoff(config), command.key)
                    # Without part codes the trigger is the part number, known before any photo arrives.
                    part.identity = None if codes else str(part.seq)
                    begin(part)
                    part.waits_for("record", part.record.stored)
                    if await asyncio.to_thread(part.record.wait, config.poll):
                        ask()
                    else:
                        answer(WAITING, RESULT[RECHECK], OK, last_id)
                else:
                    unarmed += 1
                    not_armed(f"{run}-u{unarmed}-{command.seq}")
                armed = False
            elif part is not None:
                late = clock() >= part.deadline_at
                if pending is None and not late:
                    if part.record.stored.done():
                        ask()
                # The PLC takes "ready" before "complete", so that a slow one misses neither.
                # At the deadline a reject on record is answered, also while the inspection waits for the disk to take it.
                elif pending is not None and (pending.done() or late and (part.judged is not None or part.record.rejected)) and (
                        late or command.phase == READY_TAKEN):
                    await finish()
                elif late:
                    answer(COMPLETE, RESULT[RECHECK], E_DEADLINE, [0] * 8)
                    abandon("deadline_passed", RECHECK, NO_PHOTO if part.waiting else "deadline", E_DEADLINE, False)
            rejects()
            await publish()
            hand_over()
            if publisher is not None:
                health.update(mqtt=publisher.status())
            # Connected, heartbeat found or lost, a part closed: the file says so at once. The commissioning tool waits for it.
            turned = health.data.get("live") != live or health.data["parts"] != closed
            closed = health.data["parts"]
            health.update(live=live, trigger=command.seq if command.raised else 0, heartbeatAge=round(clock() - changed, 3),
                          error=status[4], marksMissing=read.unmarked, plcProgram=command.program,
                          receivedDifferent=receipts.different, receivedAsPass=receipts.as_pass,
                          receiptsFailed=receipts.failed, **(hook("waiting")() or {}))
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
        # What the PLC took of the open part is read when the link is back, or by the next run.
        if passing is not None:
            withdraw(clock() >= passing.deadline_at)
        memory["shown"] = shown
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
            rejects()
            if publisher is not None:
                hand_over()
                # Nobody is told of a reject before it is on disk, and this run has no later cycle for that.
                until = clock() + RECORD
                for record in receipts.waiting():
                    await asyncio.to_thread(record.wait, until - clock())
                rejects()
                hand_over()


def reopened(receipts):
    """The part an earlier run left open (Receipts.startup): the PLC may still hold what it took of it."""
    row, receipts.opened = receipts.opened, None
    if row is None:
        return None
    part = Part(row["part"], row["token"], 0, (row["part"], row["session"], row["occurrence"]))
    part.program, part.written, part.restored = row["program"], row["written"], True
    receipts.register(part, receipts.known(part.key))
    return part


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


RECONNECT = 1.0   # seconds until a lost PLC link is opened again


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
            await asyncio.sleep(RECONNECT)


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
    line. The same for a session that timed out: when its connection closes, asyncua (1.1.8) finds that its own
    clean-up had waited for itself. The session is closed all the same. Any other exception keeps its traceback.
    """

    def filter(self, record):
        error = record.exc_info[1] if record.exc_info else None
        if error is not None and any(kind.__name__ == "UaError" for kind in type(error).__mro__):
            record.msg = "%s: %s: %s" % (record.getMessage(), type(error).__name__, error)
            record.args = ()
            record.exc_info = record.exc_text = None
            record.levelno, record.levelname = logging.WARNING, "WARNING"
        elif (record.name.startswith("asyncua.") and isinstance(error, RuntimeError)
                and str(error).startswith("Task cannot await on itself")):
            record.msg, record.args = "OPC UA session that had timed out: its connection is closed", ()
            record.exc_info = record.exc_text = None
            record.levelno, record.levelname = logging.WARNING, "WARNING"
        return True


class LogQueue(QueueHandler):
    """Hands every log line to one thread that writes it, in order, with the handlers it stands for: a log file on a
    slow disk, or in use elsewhere, does not hold the PLC cycle. A line that finds the queue full is dropped and counted
    (`logDropped` in the status). `flush` waits for the lines handed over so far; a normal end of the process
    does that by itself (logging.shutdown)."""

    LINES = 10_000        # a few megabytes
    LAST_SECONDS = 10     # what the end of the process waits for the disk at the most

    def __init__(self, handlers):
        super().__init__(queue.Queue(self.LINES))
        self.handlers, self.dropped = handlers, 0
        threading.Thread(target=self._write, daemon=True, name="log").start()

    def enqueue(self, record):
        try:
            self.queue.put_nowait(record)
        except queue.Full:
            self.dropped += 1   # under the lock of the handler, see logging.Handler.handle

    def _write(self):
        while True:
            record = self.queue.get()
            try:
                for handler in self.handlers:
                    handler.handle(record)
            except Exception:   # a handler reports its own errors; this thread has to go on
                pass
            finally:
                self.queue.task_done()

    def flush(self):
        lines = self.queue
        with lines.all_tasks_done:
            lines.all_tasks_done.wait_for(lambda: not lines.unfinished_tasks, self.LAST_SECONDS)


def configure_logging():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    root = logging.getLogger()
    log = LogQueue(root.handlers[:])
    log.addFilter(_ProtocolErrorsOnOneLine())   # before the queue: afterwards the exception is text
    root.handlers[:] = [log]
    # asyncua logs every read and write request at INFO; one line per PLC poll buries the part log.
    logging.getLogger("asyncua").setLevel(logging.WARNING)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("config", type=Path)
    sys.stderr.reconfigure(encoding="utf-8")
    configure_logging()
    asyncio.run(run(load(parser.parse_args().config), commissioning=os.environ.get(COMMISSIONING_ENV)))
