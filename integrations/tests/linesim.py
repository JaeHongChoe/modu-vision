"""A whole line on loopback: PLC ladder, camera, inference stub, fault proxy and the real gateway.

Used by the fault matrix, the random fault hour, the latency runs and the soak. Nothing here
leaves 127.0.0.1. The inference stub takes its verdict from the frame it receives, and each
frame names the token it was captured for, so a frame sent for the wrong part, a stale
frame or a result consumed for the wrong part is visible in the records.
"""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import os
from pathlib import Path
import random
import re
import signal
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import line_platform
from line_platform import COMMAND_WORDS, STATUS_WORDS
from bound_listeners import listener

INTEGRATIONS = Path(__file__).resolve().parents[1]
GATEWAY = INTEGRATIONS / "gateway" / "gateway.py"
PROVEN = INTEGRATIONS / "tests" / "proven_gateway.py"   # with a stand-in for capture evidence, see there
SERVER_ROLE = ("modbus-server", "opcua-server", "ethernet-ip-io")
MODES = ("modbus-server", "modbus-client", "opcua-server", "melsec-3e", "melsec-3e-ascii", "xgt-fenet", "ethernet-ip",
         "ethernet-ip-io")


def _ephemeral_floor():
    """Lowest port the system hands out for port 0 and outgoing connections."""
    try:
        return int(Path("/proc/sys/net/ipv4/ip_local_port_range").read_text().split()[0])
    except (OSError, ValueError, IndexError):
        return 49152  # Windows and macOS default dynamic range


_PORTS = random.Random()


def free_port(kind=socket.SOCK_STREAM):
    """A port for a listener that a test starts later (often in another process).

    A port from bind(port 0) is released before its listener binds it, and the system can hand the
    same number to the next bind(port 0) or outgoing connection on a busy shared machine (a fault
    proxy once bound the gateway's own port and relayed to itself). Ports are therefore taken
    below the ephemeral range, where neither can land, and checked to be unused now.
    """
    floor = _ephemeral_floor()
    if floor > 21000:
        for _ in range(200):
            port = _PORTS.randrange(20000, min(floor, 32768))
            with socket.socket(socket.AF_INET, kind) as sock:
                try:
                    sock.bind(("127.0.0.1", port))
                except OSError:
                    continue
                return port
    with socket.socket(socket.AF_INET, kind) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@contextlib.contextmanager
def shared_for_reading(path):
    """Another program on Windows has the file open and shares only reading, as some scanners and viewers do."""
    import ctypes as ct
    kernel = ct.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = [ct.c_wchar_p, ct.c_uint32, ct.c_uint32, ct.c_void_p, ct.c_uint32, ct.c_uint32, ct.c_void_p]
    kernel.CreateFileW.restype = ct.c_void_p
    kernel.CloseHandle.argtypes = [ct.c_void_p]
    handle = kernel.CreateFileW(str(path), 0x80000000, 1, None, 3, 0x80, None)
    if handle == ct.c_void_p(-1).value:
        raise ct.WinError(ct.get_last_error())
    try:
        yield
    finally:
        kernel.CloseHandle(handle)


@contextlib.contextmanager
def lock_file_in_use(folder, native, monkeypatch):
    """The spool's lock file while another program has it open and shares only reading: for real, or as told by
    line_platform._open_lock."""
    if native:
        (Path(folder) / line_platform.SPOOL_LOCK).touch()
        with shared_for_reading(Path(folder) / line_platform.SPOOL_LOCK):
            yield
    else:
        with monkeypatch.context() as patch:
            patch.setattr(line_platform, "_open_lock", lambda path: None)
            yield


# --------------------------------------------------------------------------- inference

class PlcLink:
    """A PLC that holds each trigger until the gateway answers, recording every status frame.

    Every PLC start is a new session and every raised trigger a new occurrence, whatever its number. It takes
    "ready" at once and the result only with `take()`; then it holds what it took until the next trigger. Lowering
    `seq` without `take()` is a PLC that goes to phase 0 without a word. `command` replaces all of that with words of a test."""

    session = 0
    program = 1

    def __init__(self):
        PlcLink.session += 1
        self.session, self.occurrence, self.ready, self.taken = PlcLink.session, 0, 0, 0
        self._seq, self.beat, self.words, self.writes = 0, 0, [], []
        self.command = self.shown = None
        self.mark = self.number = self.received = 0

    @property
    def seq(self):
        return self._seq

    @seq.setter
    def seq(self, seq):
        self.occurrence += seq != 0
        self._seq = seq
        self.number = seq or self.number

    @property
    def phase(self):
        if self.occurrence and self.taken == self.occurrence:
            return 3
        return 0 if not self.seq else 2 if self.ready == self.occurrence else 1

    def take(self, received=None):
        """The PLC took the result it is shown, if there is one for this trigger, or says it took ``received``. Only once."""
        if self.taken != self.occurrence and self.seq and self.words[13:16] == [self.session, self.occurrence, 2]:
            self.taken = self.occurrence
            self.received = self.words[2] if received is None else received

    def give_up(self):
        """The PLC's own part timer ended: it settles for a recheck and says so."""
        self.taken, self.received = self.occurrence, 3

    async def read(self):
        if self.command is not None:
            return self.command
        self.beat = (self.beat + 1) % 65536
        taken = self.phase == 3
        words = (self.number if taken else self.seq, self.session, self.occurrence, self.phase,
                 self.received if taken else 0, self.program)
        if words != self.shown:
            self.shown, self.mark = words, self.mark + 1
        return words[0], self.beat, *words[1:4], self.mark, self.mark, *words[4:]

    async def write(self, words):
        self.words = words
        self.writes.append((time.monotonic(), list(words)))
        if self.seq and words[13:16] == [self.session, self.occurrence, 1] and words[16] == words[17]:
            self.ready = self.occurrence


class HeldTrigger(PlcLink):
    """A PLC that raises one trigger as soon as the gateway waits for one, takes "ready" and holds it."""

    async def read(self):
        if not self.occurrence and self.words[13:16] == [self.session, 0, 0] and not self.words[4]:
            self.seq = 1
        return await super().read()

    @property
    def frames(self):
        return [words for _, words in self.writes]


class InferenceStub:
    """The line inference endpoint, with the verdict the frame asks for.

    modes: ok, slow (sleep `delay` then answer), unavailable (HTTP 503), refuse (close the
    listener so connections are refused).
    """

    FRAME = re.compile(rb"modu-test part=(\d+) token=(\S+) want=(\w+)")

    def __init__(self, *, tls_dir=None):
        self.tls = None
        self.ca = None
        if tls_dir is not None:
            import ssl
            from test_doctor import _authority, _leaf
            tls_dir.mkdir(parents=True, exist_ok=True)
            authority = _authority(tls_dir, "line-ca")
            self.ca = str(tls_dir / "line-ca.pem")
            self.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            self.tls.load_cert_chain(*_leaf(tls_dir, "server", authority))
        self.records = []
        # The server's commissioning window: the open run, and every open, renewal and close in order.
        self.window = None
        self.windows = []
        self.reports = []   # not-delivered reports, as received
        self.differences = None   # received-different reports; None: a server that does not know the call
        self.old = False    # an earlier server version: it does not know the field `capture`
        self.mode = "ok"
        self.drop = 0       # so many answers are lost after the server recorded the photo
        self.leave_out = set()   # fields missing from its answers
        self.delay = 0.0
        # Verdict for a frame that is not a test frame (a real camera image): recheck unless set.
        self.default_want = "garbage"
        # What the server answers instead of a verdict: a reason (its recheck), or an HTTP status.
        self.recheck = None
        self.status = None
        self.lock = threading.Lock()
        self.port = 0
        self.server = None
        self.thread = None

    @property
    def url(self):
        scheme = "https" if self.tls else "http"
        host = self.server.server_address[0] if self.server else "localhost"
        return f"{scheme}://{host}:{self.port}/api/v2/projects/p/models/operating/infer"

    def start(self):
        stub = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                return None

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length)
                received = time.monotonic()
                if body == b"--modu-doctor--\r\n":
                    self.send_response(422)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if urlsplit(self.path).path.endswith("/line-commissioning"):
                    request = json.loads(body)
                    with stub.lock:
                        stub.windows.append((request["run"], request["seconds"]))
                        if request["seconds"] > 0:
                            stub.window = request["run"]
                        elif stub.window == request["run"]:
                            stub.window = None
                    payload = json.dumps({"run": request["run"], "open": request["seconds"] > 0}).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
                    return
                if urlsplit(self.path).path.endswith("/line-answers/not-delivered"):
                    status = stub.not_delivered(json.loads(body))
                    self.send_response(status)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if urlsplit(self.path).path.endswith("/line-answers/received-different"):
                    if stub.differences is not None:
                        stub.differences.append(json.loads(body))
                    self.send_response(404 if stub.differences is None else 200)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if stub.mode == "unavailable" or stub.status:
                    self.send_response(stub.status or 503)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if stub.mode == "slow":
                    time.sleep(stub.delay)
                start = body.index(b"\r\n\r\n") + 4
                end = body.rindex(b"\r\n--")
                data = body[start:end]
                key = self.headers.get("Idempotency-Key")
                query = parse_qs(urlsplit(self.path).query)
                part = query.get("partId", [None])[0]
                match = stub.FRAME.search(data)
                want = match.group(3).decode() if match else stub.default_want
                verdict = {"pass": "합격", "reject": "불합격"}.get(want, "재검")
                model, reasons = verdict, []
                capture = query.get("capture", [None])[0]
                if capture == "unproven" and verdict == "합격" and not stub.old:
                    # As the server does: no pass for a photo the camera does not prove to be of this part.
                    verdict, reasons = "재검", ["capture_unproven"]
                run = query.get("commissioningRun", [None])[0]
                if run and stub.window != run:
                    # As the server does: a commissioning request outside its window is never a pass.
                    verdict, reasons = "재검", ["commissioning_closed"]
                elif stub.recheck:
                    verdict, reasons = "재검", [stub.recheck]
                decision = hashlib.sha256(key.encode()).hexdigest()[:32]
                record = {"key": key, "part": part, "decision": decision, "verdict": verdict, "model": model,
                          "commissioning": run,
                          "final": verdict,   # what the record says after any not-delivered report
                          "capture": capture, "reasons": reasons,
                          "photo": hashlib.sha256(data).hexdigest() if data else None, "is_jpeg": data[:2] == b"\xff\xd8",
                          "frame_part": match.group(1).decode() if match else None,
                          "frame_token": match.group(2).decode() if match else None,
                          "received": received, "answered": time.monotonic()}
                with stub.lock:
                    stub.records.append(record)
                    lost, stub.drop = stub.drop > 0, max(0, stub.drop - 1)
                if lost:
                    self.close_connection = True
                    return
                # As the server does: the answer names the part stored for the request key.
                answer = {"verdict": verdict, "reasons": reasons, "regions": [], "decisionId": decision,
                          "modelId": "test", "modelVersion": "v1", "policyVersion": "v2",
                          "photoHash": hashlib.sha256(data).hexdigest() if data else None, "partId": part}
                if run:
                    answer["commissioningRun"] = run
                for field in stub.leave_out:
                    del answer[field]
                payload = json.dumps(answer).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        self.server = ThreadingHTTPServer(("127.0.0.1", self.port), Handler)
        self.port = self.server.server_port
        if self.tls:
            self.server.socket = self.tls.wrap_socket(self.server.socket, server_side=True)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        return self

    def stop(self):
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.server = None

    def not_delivered(self, report):
        """As the server does: a stored pass becomes a review, anything else stays; never a pass."""
        with self.lock:
            self.reports.append(report)
            if self.mode == "unavailable":
                return 503
            if report["reason"] not in ("plc_not_accepted", "deadline_passed", "restart", "capture_unproven"):
                return 422
            record = next((r for r in self.records if r["key"] == report["requestKey"]
                           and r["decision"] == report["decisionId"]), None)
            if record is None:
                return 404
            if record["final"] == "합격":
                record["final"], record["reasons"] = "재검", ["not_delivered"]
            return 200

    def by_decision(self):
        with self.lock:
            return {r["decision"]: r for r in self.records}


# --------------------------------------------------------------------------- network faults

# Windows repeats a refused loopback connection for about two seconds before it reports the refusal. A relay
# that waits so long keeps connections the PLC has given up, and delivers their old writes to the next gateway
# process. A network refuses at once; a gateway that listens answers within milliseconds.
CONNECT_LIMIT = .25 if os.name == "nt" else None


class FaultProxy:
    """TCP relay with faults per direction. "up" is toward the listening side, "down" back.

    hold: bytes queue until healed, as TCP does during a one-way partition.
    split: deliver one byte per segment (True for both directions, or "up" / "down"). duplicate: send the next N chunks twice.
    swap: hold the next chunk until the one after it has gone (reordering).
    """

    def __init__(self, target_port):
        self.target_port = target_port
        self.trace = None
        self.hold = {"up": False, "down": False}
        self.split = False
        self.duplicate = {"up": 0, "down": 0}
        self.swap = {"up": 0, "down": 0}
        self.delay = 0.0
        self.server = None
        self.links = set()
        self.port = None
        self.counts = {"up": 0, "down": 0, "duplicated": 0, "swapped": 0, "split": 0}

    async def start(self, port=0):
        self.server = await asyncio.start_server(self._accept, "127.0.0.1", port or self.port or 0)
        self.port = self.server.sockets[0].getsockname()[1]
        if self.port == self.target_port:  # a relay to itself would multiply connections until EMFILE
            await self.stop()
            raise OSError(f"fault proxy got its own target port {self.port}")
        return self

    async def stop(self):
        if self.server is not None:
            self.server.close()
            self.kill()
            await self.server.wait_closed()
            self.server = None

    def kill(self):
        """Cable pull: reset every relayed connection."""
        for writer in list(self.links):
            writer.transport.abort()
        self.links.clear()

    def heal(self):
        self.hold = {"up": False, "down": False}
        self.split = False
        self.duplicate = {"up": 0, "down": 0}
        self.swap = {"up": 0, "down": 0}
        self.delay = 0.0

    async def _accept(self, reader, writer):
        try:
            async with asyncio.timeout(CONNECT_LIMIT):
                target_reader, target_writer = await asyncio.open_connection("127.0.0.1", self.target_port)
        except OSError:  # TimeoutError included
            writer.transport.abort()
            return
        self.links.update((writer, target_writer))
        if self.trace:
            self.trace.connected(writer, target_writer)
        up = asyncio.create_task(self._pump("up", reader, target_writer))
        down = asyncio.create_task(self._pump("down", target_reader, writer))
        await asyncio.wait({up, down}, return_when=asyncio.FIRST_COMPLETED)
        for task in (up, down):
            task.cancel()
        for w in (writer, target_writer):
            self.links.discard(w)
            w.transport.abort()

    async def _pump(self, direction, reader, writer):
        queue = []
        arrived = asyncio.Event()
        closed = False

        async def receive():
            nonlocal closed
            while True:
                chunk = await reader.read(65536)
                if not chunk:
                    closed = True
                    arrived.set()
                    return
                queue.append(chunk)
                arrived.set()

        receiver = asyncio.create_task(receive())
        held = None
        try:
            while True:
                if not queue:
                    if closed:
                        return
                    arrived.clear()
                    await arrived.wait()
                    continue
                if self.hold[direction]:
                    await asyncio.sleep(.002)
                    continue
                chunk = queue.pop(0)
                self.counts[direction] += 1
                if self.delay:
                    await asyncio.sleep(self.delay)
                if self.swap[direction] and held is None:
                    self.swap[direction] -= 1
                    held = chunk
                    # release after the next chunk, or alone after 0.3 s if none follows
                    for _ in range(150):
                        if queue:
                            break
                        await asyncio.sleep(.002)
                    if not queue:
                        await self._send(direction, writer, held)
                        held = None
                    continue
                copies = 1
                if self.duplicate[direction]:
                    self.duplicate[direction] -= 1
                    copies = 2
                    self.counts["duplicated"] += 1
                for _ in range(copies):
                    await self._send(direction, writer, chunk)
                if held is not None:
                    self.counts["swapped"] += 1
                    await self._send(direction, writer, held)
                    held = None
        finally:
            receiver.cancel()

    async def _send(self, direction, writer, chunk):
        if self.split is True or self.split == direction:
            self.counts["split"] += 1
            for i in range(len(chunk)):
                writer.write(chunk[i:i + 1])
                if self.trace:
                    self.trace.forward(direction, writer, chunk[i:i + 1])
                await writer.drain()
                await asyncio.sleep(0)
        else:
            writer.write(chunk)
            if self.trace:
                self.trace.forward(direction, writer, chunk)
            await writer.drain()


# --------------------------------------------------------------------------- PLC ends

class UdpFaultProxy:
    """Datagram relay with faults per direction: "up" toward the gateway, "down" toward the PLC.

    UDP keeps nothing for later, so hold drops datagrams (a partition), and kill blacks out both
    directions for half a second (a cable pulled and plugged back). duplicate sends the next N
    datagrams twice; swap keeps one back until the next has gone (reordering); delay holds
    each datagram, in order. split has no meaning for datagrams and is ignored.
    """

    def __init__(self, target):
        self.target = target
        self.client = None
        self.hold = {"up": False, "down": False}
        self.split = False
        self.duplicate = {"up": 0, "down": 0}
        self.swap = {"up": 0, "down": 0}
        self.delay = 0.0
        self.blackout_until = 0.0
        self.held = {"up": None, "down": None}
        self.counts = {"up": 0, "down": 0, "duplicated": 0, "swapped": 0, "split": 0, "dropped": 0}
        self.near = self.far = None

    async def start(self):
        loop = asyncio.get_running_loop()
        self.near, _ = await loop.create_datagram_endpoint(lambda: _Relay(self, "up"), local_addr=("127.0.0.1", 0))
        self.far, _ = await loop.create_datagram_endpoint(lambda: _Relay(self, "down"), local_addr=("127.0.0.1", 0))
        return self

    @property
    def port(self):
        """Where the PLC sends its O->T datagrams."""
        return self.near.get_extra_info("sockname")[1]

    @property
    def return_port(self):
        """Where the gateway sends its T->O datagrams (advertised in the Forward Open)."""
        return self.far.get_extra_info("sockname")[1]

    async def stop(self):
        for transport in (self.near, self.far):
            if transport is not None:
                transport.close()

    def kill(self):
        self.blackout_until = time.monotonic() + .5

    def heal(self):
        self.hold = {"up": False, "down": False}
        self.duplicate = {"up": 0, "down": 0}
        self.swap = {"up": 0, "down": 0}
        self.delay = 0.0
        self.blackout_until = 0.0

    def relay(self, direction, data):
        out, destination = (self.far, self.target) if direction == "up" else (self.near, self.client)
        if destination is None or out is None:
            return
        if self.hold[direction] or time.monotonic() < self.blackout_until:
            self.counts["dropped"] += 1
            return
        self.counts[direction] += 1
        loop = asyncio.get_running_loop()

        def send(datagram):
            if not out.is_closing():
                out.sendto(datagram, destination)

        if self.delay:
            loop.call_later(self.delay, send, data)
            return
        if self.swap[direction] and self.held[direction] is None:
            self.swap[direction] -= 1
            self.held[direction] = data

            def release_alone():
                if self.held[direction] is data:
                    self.held[direction] = None
                    send(data)
            loop.call_later(.3, release_alone)
            return
        copies = 1
        if self.duplicate[direction]:
            self.duplicate[direction] -= 1
            copies = 2
            self.counts["duplicated"] += 1
        for _ in range(copies):
            send(data)
        if self.held[direction] is not None:
            held, self.held[direction] = self.held[direction], None
            self.counts["swapped"] += 1
            send(held)


class _Relay(asyncio.DatagramProtocol):
    def __init__(self, proxy, direction):
        self.proxy, self.direction = proxy, direction

    def datagram_received(self, data, address):
        if self.direction == "up":
            self.proxy.client = address
        self.proxy.relay(self.direction, data)

    def error_received(self, error):
        pass


class IoFaults:
    """The fault controls the tests use, over the Forward Open's TCP link and the cyclic UDP data.

    Partitions, duplication and reordering act on the cyclic data. split acts on the TCP link
    and makes the PLC open its connection again, so the Forward Open crosses in pieces. A cable
    pull resets the TCP link and blacks out the datagrams.
    """

    def __init__(self, tcp, udp, end):
        self.tcp, self.udp, self.end = tcp, udp, end

    hold = property(lambda self: self.udp.hold)
    duplicate = property(lambda self: self.udp.duplicate, lambda self, v: setattr(self.udp, "duplicate", v))
    swap = property(lambda self: self.udp.swap, lambda self, v: setattr(self.udp, "swap", v))
    delay = property(lambda self: self.udp.delay, lambda self, v: setattr(self.udp, "delay", v))

    @property
    def split(self):
        return self.tcp.split

    @split.setter
    def split(self, value):
        self.tcp.split = value
        if value:
            self.end.reopen = True

    @property
    def counts(self):
        return {key: self.tcp.counts.get(key, 0) + self.udp.counts.get(key, 0)
                for key in set(self.tcp.counts) | set(self.udp.counts)}

    def kill(self):
        self.tcp.kill()
        self.udp.kill()

    def heal(self):
        self.tcp.heal()
        self.udp.heal()

    async def stop(self):
        await self.tcp.stop()
        await self.udp.stop()


class PlcEnd:
    """The PLC side of one protocol. write() sets the command words, read() the status words."""

    mode = None
    proxy = None
    listeners = None

    def server_port(self, kind=socket.SOCK_STREAM):
        if self.listeners is None:  # the gateway runs in a separate process
            return free_port(kind)
        return self.listeners.enter_context(listener(kind))

    async def start(self):
        raise NotImplementedError

    async def stop(self):
        try:
            if self.proxy is not None:
                await self.proxy.stop()
        finally:
            if self.listeners is not None:
                self.listeners.close()

    def gateway_endpoint(self):
        """Host and port in the gateway config."""
        raise NotImplementedError

    async def reconnect(self):
        return None


class MemoryPlc(PlcEnd):
    """PLC as server (modbus-client, MC, XGT, EtherNet/IP): the ladder touches memory directly."""

    def __init__(self, mode):
        self.mode = mode
        self.server = None
        self.port = 0

    async def start(self):
        if self.mode == "modbus-client":
            from pymodbus.datastore import ModbusDeviceContext, ModbusSequentialDataBlock, ModbusServerContext
            from pymodbus.server import ModbusTcpServer
            self.device = ModbusDeviceContext(hr=ModbusSequentialDataBlock(1, [0] * (COMMAND_WORDS + STATUS_WORDS)))
            self.server = ModbusTcpServer(ModbusServerContext(devices={1: self.device}, single=False),
                                          address=("127.0.0.1", self.port))
            await self.server.serve_forever(background=True)
            self.port = self.server.transport.sockets[0].getsockname()[1]
        else:
            from families import FamilyServer
            self.server = await FamilyServer(self.mode, port=self.port).start()
            self.port = self.server.port
        self.proxy = await FaultProxy(self.port).start()
        return self

    async def power_cycle(self, off_seconds):
        """PLC reboot: listener gone, connections reset, memory kept (retentive devices)."""
        if self.mode == "modbus-client":
            await self.server.shutdown()
            await asyncio.sleep(off_seconds)
            from pymodbus.datastore import ModbusServerContext
            from pymodbus.server import ModbusTcpServer
            self.server = ModbusTcpServer(ModbusServerContext(devices={1: self.device}, single=False),
                                          address=("127.0.0.1", self.port))
            await self.server.serve_forever(background=True)
        else:
            await self.server.stop()
            await asyncio.sleep(off_seconds)
            await self.server.start()

    async def stop(self):
        await super().stop()
        if self.mode == "modbus-client":
            await self.server.shutdown()
        else:
            await self.server.stop()

    def gateway_endpoint(self):
        return "127.0.0.1", self.proxy.port

    async def write(self, *words):
        if self.mode == "modbus-client":
            self.device.setValues(3, 0, list(words))
        else:
            self.server.command(*words)

    async def read(self):
        if self.mode == "modbus-client":
            return list(self.device.getValues(3, COMMAND_WORDS, STATUS_WORDS))
        return self.server.status()


class ClientPlc(PlcEnd):
    """PLC as client of the gateway's server (modbus-server, opcua-server), through the proxy."""

    def __init__(self, mode, security=None):
        self.mode = mode
        self.security = security  # {"certificate", "key", "server_certificate", "password"} for signed OPC UA
        self.client = None
        self.node_command = self.node_status = None

    async def start(self):
        self.gateway_port = self.server_port()
        self.proxy = await FaultProxy(self.gateway_port).start()
        return self

    def gateway_endpoint(self):
        return "127.0.0.1", self.gateway_port

    async def _connect(self):
        if self.mode == "modbus-server":
            from pymodbus.client import AsyncModbusTcpClient
            client = AsyncModbusTcpClient("127.0.0.1", port=self.proxy.port, timeout=.3, retries=0,
                                          reconnect_delay=0)
            if not await client.connect():
                client.close()
                raise ConnectionError("gateway Modbus server unavailable")
            self.client = client
        else:
            from asyncua import Client, ua
            from protocols import NAMESPACE
            client = Client(f"opc.tcp://127.0.0.1:{self.proxy.port}/modu/", timeout=.5)
            client.session_timeout = 2000
            if self.security:
                from asyncua.crypto.security_policies import SecurityPolicyBasic256Sha256
                client.set_user("plc")
                client.set_password(self.security["password"])
                await client.set_security(SecurityPolicyBasic256Sha256, self.security["certificate"],
                                          self.security["key"], server_certificate=self.security["server_certificate"],
                                          mode=ua.MessageSecurityMode.SignAndEncrypt)
            await asyncio.wait_for(client.connect(), 3 if self.security else 1.5)
            try:
                ns = await client.get_namespace_index(NAMESPACE)
                self.node_command = client.get_node(ua.NodeId("Command", ns))
                self.node_status = client.get_node(ua.NodeId("Status", ns))
            except Exception:
                with contextlib.suppress(Exception):
                    await asyncio.wait_for(client.disconnect(), .5)
                raise
            self.client = client

    async def reconnect(self):
        await self._drop()
        await self._connect()

    async def _drop(self):
        client, self.client = self.client, None
        if client is None:
            return
        with contextlib.suppress(Exception):
            if self.mode == "modbus-server":
                client.close()
            else:
                await asyncio.wait_for(client.disconnect(), .5)

    async def stop(self):
        await self._drop()
        await super().stop()

    async def write(self, *words):
        if self.client is None:
            await self._connect()
        try:
            if self.mode == "modbus-server":
                reply = await asyncio.wait_for(self.client.write_registers(0, list(words), device_id=1), .5)
                if reply.isError():
                    raise ConnectionError(str(reply))
            else:
                from asyncua import ua
                await asyncio.wait_for(self.node_command.write_value(
                    ua.Variant(list(words), ua.VariantType.UInt16)), .5)
        except BaseException:
            await self._drop()
            raise

    async def read(self):
        if self.client is None:
            await self._connect()
        try:
            if self.mode == "modbus-server":
                reply = await asyncio.wait_for(self.client.read_input_registers(0, count=STATUS_WORDS, device_id=1), .5)
                if reply.isError():
                    raise ConnectionError(str(reply))
                return list(reply.registers)
            return list(await asyncio.wait_for(self.node_status.read_value(), .5))
        except BaseException:
            await self._drop()
            raise


class ScannerPlc(PlcEnd):
    """PLC as EtherNet/IP scanner of the gateway's adapter (ethernet-ip-io), through both proxies."""

    def __init__(self, mode):
        self.mode = mode
        self.scanner = None
        self.reopen = False
        self.command = (0,) * COMMAND_WORDS

    async def start(self):
        self.gateway_port = self.server_port()
        self.gateway_io_port = self.server_port(socket.SOCK_DGRAM)
        tcp = await FaultProxy(self.gateway_port).start()
        udp = await UdpFaultProxy(("127.0.0.1", self.gateway_io_port)).start()
        self.proxy = IoFaults(tcp, udp, self)
        return self

    def gateway_endpoint(self):
        return "127.0.0.1", self.gateway_port

    def gateway_settings(self):
        return {"io_port": self.gateway_io_port}

    async def _connect(self):
        from eipscan import Scanner
        scanner = Scanner("127.0.0.1", self.proxy.tcp.port, ("127.0.0.1", self.proxy.udp.port),
                          advertise_port=self.proxy.udp.return_port)
        scanner.command = self.command
        try:
            await asyncio.wait_for(scanner.open(), 3)
        except BaseException:
            await scanner.close(forward_close=False)
            raise
        self.scanner = scanner

    async def _drop(self):
        scanner, self.scanner = self.scanner, None
        if scanner is not None:
            await scanner.close(forward_close=False)

    async def reconnect(self):
        await self._drop()
        await self._connect()

    async def _ready(self):
        if self.reopen:
            self.reopen = False
            await self._drop()
        if self.scanner is not None and self.scanner.timed_out():
            # The input connection faulted: the scanner opens it again, as a controller does.
            await self._drop()
        if self.scanner is None:
            await self._connect()

    async def stop(self):
        await self._drop()
        await super().stop()

    async def write(self, *words):
        self.command = (*words, *[0] * (COMMAND_WORDS - len(words)))
        await self._ready()
        self.scanner.command = self.command

    async def read(self):
        await self._ready()
        if self.scanner.status is None:
            raise ConnectionError("no input data yet")
        return list(self.scanner.status)


def plc_end(mode, security=None, *, in_process=False):
    if mode not in SERVER_ROLE:
        return MemoryPlc(mode)
    end = ScannerPlc(mode) if mode == "ethernet-ip-io" else ClientPlc(mode, security)
    if in_process:
        end.listeners = contextlib.ExitStack()
    return end


# --------------------------------------------------------------------------- camera

class SpoolCamera:
    """Plays the camera collector: one frame per armed token, written after the token appeared.

    plan(seq) returns (want, policy): want is the verdict the frame asks the stub for,
    policy is "now", ("late", seconds), "none" or "double". trigger is how the camera says it is triggered.
    """

    def __init__(self, spool, plan=None, trigger="hardware"):
        self.spool = Path(spool)
        self.trigger = trigger
        self.plan = plan or (lambda seq: ("pass", "now"))
        self.frames = {}
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.timers = []

    def start(self):
        self.spool.mkdir(parents=True, exist_ok=True)
        self.thread.start()
        return self

    def stop(self):
        self.stop_event.set()
        self.thread.join(2)
        for timer in self.timers:
            timer.cancel()

    def _write(self, token, seq, want):
        data = f"modu-test part={seq} token={token} want={want}".encode()
        temporary = self.spool / f".{token}.tmp"
        temporary.write_bytes(data)
        final = self.spool / f"{token}.jpg"
        if any((self.spool / name / f"{token}.jpg").exists() for name in ("", "taken", "inspected")):
            # A second frame for the same token: the collector marks the part ambiguous.
            (self.spool / f"{token}.source").unlink(missing_ok=True)
            (self.spool / f"{token}.ambiguous").write_text("2", encoding="utf-8")
            temporary.unlink()
            return
        (self.spool / f"{token}.source").write_text(json.dumps(dict(token=token, trigger=self.trigger)), encoding="utf-8")
        os.replace(temporary, final)

    def _run(self):
        seen = None
        while not self.stop_event.is_set():
            try:
                armed = json.loads((self.spool / "armed.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                armed = {}
            token = armed.get("token")
            if token and token != seen:
                seen = token
                seq = armed["part"]
                want, policy = self.plan(seq)
                self.frames[token] = (seq, want, policy)
                if policy == "now":
                    self._write(token, seq, want)
                elif policy == "double":
                    self._write(token, seq, want)
                    timer = threading.Timer(.02, self._write, (token, seq, want))
                    timer.start()
                    self.timers.append(timer)
                elif isinstance(policy, tuple) and policy[0] == "late":
                    timer = threading.Timer(policy[1], self._write, (token, seq, want))
                    timer.start()
                    self.timers.append(timer)
            time.sleep(.002)


# --------------------------------------------------------------------------- gateway process

def toml_value(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    return json.dumps(str(value))


# SIGTERM ends a Windows process at once. The service host asks for a stop with an event instead, and the
# gateway finishes its work: do the same when standard input closes.
WINDOWS_HOST = """
import asyncio, os, pathlib, sys, threading
import gateway, holdwatch
if sys.argv[2:]:   # what proven_gateway.py does (PROVEN)
    sys.path.append(sys.argv[2])
    import proven_gateway
    proven_gateway.stand_in()
stop = threading.Event()
threading.Thread(target=lambda: (sys.stdin.buffer.read(), stop.set()), daemon=True).start()
sys.stderr.reconfigure(encoding="utf-8")
gateway.configure_logging()
holdwatch.watch()
asyncio.run(gateway.run(gateway.load(pathlib.Path(sys.argv[1])), stop, os.environ.get(gateway.COMMISSIONING_ENV)))
"""


def read_status(path, wait=5, now=time.time):
    """The status file of a service as the product reads it (doctor). That reader has nothing in the moment in which Windows
    replaces the file, nor for one that is no longer fresh: look again for ``wait`` seconds. With 0 then {}."""
    from doctor import _status_file
    end = time.monotonic() + wait
    while (found := _status_file(path, now)) is None:
        if not wait:
            return {}
        assert time.monotonic() < end, f"no fresh status in {Path(path).name}"
        time.sleep(.02)
    return found


class GatewayProcess:
    """The real gateway entry point in its own process, so it can be killed with SIGKILL."""

    def __init__(self, workdir, settings, *, clock_file=None, program=GATEWAY):
        self.program = program
        self.workdir = Path(workdir)
        self.workdir.mkdir(parents=True, exist_ok=True)
        self.config = self.workdir / "site.toml"
        self.config.write_text("".join(f"{k} = {toml_value(v)}\n" for k, v in settings.items() if v is not None), encoding="utf-8")
        self.log = self.workdir / "gateway.log"
        self.clock_file = clock_file
        self.process = None
        self.starts = 0
        self.trace = None

    def start(self, commissioning=None):
        """``commissioning`` starts the gateway in commissioning mode, as the service start does."""
        env = dict(os.environ)
        env.pop("MODU_LINE_COMMISSIONING", None)
        if self.trace:
            env["MODU_TEST_MODBUS_TRACE"] = str(self.trace.path.resolve())
        if commissioning:
            env["MODU_LINE_COMMISSIONING"] = commissioning
        paths = [str(INTEGRATIONS / "python"), str(INTEGRATIONS / "gateway")]
        if os.name == "nt":
            paths.append(str(Path(__file__).resolve().parent / "holdwatch"))
        if self.clock_file:
            paths.insert(0, str(Path(__file__).resolve().parent / "clockjump"))
            env["MODU_TEST_CLOCK_FILE"] = str(self.clock_file)
        env["PYTHONPATH"] = os.pathsep.join(paths + [p for p in sys.path if p and "site-packages" in p])
        env["MODU_LINE_KEY"] = "loopback-test-key"
        env["PYTHONUNBUFFERED"] = "1"
        handle = self.log.open("a", encoding="utf-8")
        handle.write(f"--- start {self.starts}\n")
        handle.flush()
        entry = [sys.executable, str(self.program), str(self.config)]
        if os.name == "nt":
            entry = [sys.executable, "-c", WINDOWS_HOST, str(self.config), *([str(PROVEN.parent)] if self.program == PROVEN else [])]
        self.process = subprocess.Popen(entry, env=env, stdin=subprocess.PIPE if os.name == "nt" else None,
                                        stdout=handle, stderr=subprocess.STDOUT, cwd=str(self.workdir))
        handle.close()
        self.starts += 1
        return self

    def kill(self, sig=None):
        if self.process and self.process.poll() is None:
            if sig is None:
                self.process.kill()
            else:
                self.process.send_signal(sig)
            try:
                self.process.wait(5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(5)

    def stop(self):
        if os.name == "nt" and self.process and self.process.poll() is None:
            self.process.stdin.close()
            try:
                self.process.wait(5)
            except subprocess.TimeoutExpired:
                pass  # kill() below ends it, as after an unanswered SIGTERM
        self.kill(signal.SIGTERM)

    def lines(self):
        return self.log.read_text(errors="replace", encoding="utf-8").splitlines() if self.log.exists() else []


# --------------------------------------------------------------------------- ladder

class Ladder:
    """The PLC program the manual asks for, played against one protocol end.

    It consumes a result once, only from a whole status block (equal marks) whose number, session and
    occurrence are the pending part's, in phase "complete", without an error, while the gateway heartbeat
    moved within `gateway_watchdog` and the part is within its own deadline. Anything else is recheck. It
    takes "ready" as soon as it sees it, and says which result it took. It holds that, the part number included,
    until the next part. `wrong` maps a result to the one a miswired program hands on instead.
    """

    def __init__(self, end, *, beat_period=.05, part_deadline=2.0, gateway_watchdog=.8):
        self.end = end
        self.seq = 0
        self.beat = 0
        self.session, self.occurrence, self.phase = 1, 0, 0
        self.shown, self.mark = None, 0
        self.held = self.received = 0
        self.program, self.wrong = 1, {}
        self.beat_period = beat_period
        self.part_deadline = part_deadline
        self.gateway_watchdog = gateway_watchdog
        self.freeze = False
        self.outputs = []
        self.gateway_beat = None
        self.gateway_beat_at = -1e9
        self.comm_errors = 0
        self.lock = asyncio.Lock()
        self.task = None
        self.latencies = []
        self.trace = None

    async def __aenter__(self):
        self.stopping = False
        self.task = asyncio.create_task(self._heartbeat())
        return self

    async def __aexit__(self, *exc):
        # A pending pymodbus write can translate cancellation to a normal
        # communication error, which send() deliberately tolerates during a test.
        self.stopping = True
        self.task.cancel()
        await asyncio.gather(self.task, return_exceptions=True)

    async def _heartbeat(self):
        while not self.stopping:
            if not self.freeze:
                self.beat = (self.beat + 1) % 65536
            await self.send()
            await asyncio.sleep(self.beat_period)

    async def send(self):
        async with self.lock:
            try:
                words = (self.held if self.phase == 3 else self.seq, self.session, self.occurrence, self.phase,
                         self.received, self.program)
                if words != self.shown:
                    self.shown, self.mark = words, self.mark % 65535 + 1
                if self.trace:
                    self.trace.record("write", (words[0], self.beat, words[3]))
                await self.end.write(words[0], self.beat, *words[1:4], self.mark, self.mark, *words[4:])
                if self.trace:
                    self.trace.record("confirmed")
                return True
            except Exception as error:
                if self.trace:
                    self.trace.record(f"write-failed/{type(error).__name__}")
                self.comm_errors += 1
                return False

    async def status(self):
        try:
            words = await self.end.read()
        except Exception as error:
            if self.trace:
                self.trace.record(f"read-failed/{type(error).__name__}")
            self.comm_errors += 1
            await asyncio.sleep(.02)
            return None
        now = time.monotonic()
        # Zeroed memory looks idle. Only a gateway heartbeat seen to change proves the gateway.
        if words[3] != self.gateway_beat:
            if self.gateway_beat is not None:
                self.gateway_beat_at = now
            self.gateway_beat = words[3]
        if self.phase == 1 and self.answers(words, 1):
            self.phase = 2
            await self.send()
        return words

    def answers(self, words, phase):
        """A whole status block for the trigger this ladder holds, in this phase."""
        return list(words[13:]) == [self.session, self.occurrence, phase, words[16], words[16]]

    def gateway_alive(self):
        return time.monotonic() - self.gateway_beat_at < self.gateway_watchdog

    async def idle(self, timeout=5.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            words = await self.status()
            if words and words[:2] == [0, 0] and words[4] == 0 and self.answers(words, 0) and self.gateway_alive():
                return True
            await asyncio.sleep(.005)
        return False

    async def trigger(self, seq):
        self.occurrence += 1
        self.phase, self.received = 1, 0
        self.seq = self.held = seq
        await self.send()

    async def lower(self):
        self.seq = 0
        if self.phase in (1, 2):   # given up: a recheck
            self.phase, self.received = 3, 3
        await self.send()

    async def result(self, seq, raised_at):
        """Wait for this part's completion and consume it once."""
        deadline = raised_at + self.part_deadline
        last = None
        while time.monotonic() < deadline:
            words = await self.status()
            if words is not None:
                last = words
                if words[0] == seq and words[1] == 0 and self.answers(words, 2) and self.gateway_alive():
                    taken = words[2] if words[4] == 0 and words[2] in (1, 2) else 3
                    self.phase, self.received = 3, self.wrong.get(taken, taken)
                    if words[4] == 0 and words[2] in (1, 2):
                        return ("pass" if words[2] == 1 else "reject"), decision_of(words), words
                    return "recheck", None, words
            await asyncio.sleep(.003)
        return "recheck", None, last

    async def cycle(self, seq, *, idle_timeout=5.0, hold=True, note=None):
        """One standard part: idle confirmation, raise, wait, consume once, lower."""
        if self.trace:
            trace_start = time.monotonic_ns()
            self.trace.record("idle")
        ready = await self.idle(idle_timeout)
        raised_at = time.monotonic()
        await self.trigger(seq)
        if not hold:
            await asyncio.sleep(.003)
            await self.lower()
        output, decision, words = await self.result(seq, raised_at)
        finished = time.monotonic()
        await self.lower()
        entry = {"seq": seq, "output": output, "decision": decision, "raised": raised_at,
                 "finished": finished, "ready": ready, "note": note, "words": words}
        if self.trace:
            self.trace.record("lowered")
            entry["trace"] = (trace_start, time.monotonic_ns())
        self.outputs.append(entry)
        if output != "recheck":
            self.latencies.append(finished - raised_at)
        return entry


def decision_of(words):
    """The inspection number in a status block, as the server names it."""
    return "".join(f"{word:04x}" for word in (words or [])[5:13])


def audit(outputs, stub, camera=None):
    """Every pass or reject the PLC consumed must be the model's verdict on this part's own frame."""
    records = stub.by_decision()
    wrong = []
    for entry in outputs:
        if entry["output"] not in ("pass", "reject"):
            continue
        record = records.get(entry["decision"])
        want = {"pass": "합격", "reject": "불합격"}[entry["output"]]
        reasons = []
        if record is None:
            reasons.append("no inspection behind this result")
        else:
            if record["verdict"] != want:
                reasons.append(f"model said {record['verdict']}")
            if record["part"] != str(entry["seq"]) or record["frame_part"] != str(entry["seq"]):
                reasons.append(f"frame or request for part {record['frame_part']}/{record['part']}")
            if record["frame_token"] != record["key"]:
                reasons.append("frame captured for another token")
            if not record["key"].endswith(f"-{entry['seq']}"):
                reasons.append("token of another part")
            if record["received"] < entry["raised"]:
                reasons.append("inspection older than this trigger")
            if camera is not None and record["key"] not in camera.frames:
                reasons.append("frame the camera never captured")
        if reasons:
            wrong.append((entry["seq"], entry["output"], reasons))
    return wrong


class Line:
    """Gateway process + PLC end + camera + stub for one protocol, as an async context."""

    def __init__(self, mode, workdir, *, plan=None, poll=.01, watchdog=.5, deadline=3.0, clock_file=None,
                 status_file=True, settings=None, plc_security=None, proven=False):
        self.program = PROVEN if proven else GATEWAY
        self.mode = mode
        self.extra_settings = settings or {}
        self.plc_security = plc_security
        self.workdir = Path(workdir)
        self.plan = plan
        self.poll, self.watchdog, self.deadline = poll, watchdog, deadline
        self.clock_file = clock_file
        self.status_file = status_file
        self.blamed = ()

    async def __aenter__(self):
        self.stub = InferenceStub(tls_dir=self.workdir / "tls" if os.name == "nt" else None).start()
        self.end = await plc_end(self.mode, self.plc_security).start()
        host, port = self.end.gateway_endpoint()
        self.spool = self.workdir / "spool"
        self.camera = SpoolCamera(self.spool, self.plan).start()
        settings = {"mode": self.mode, "host": host, "port": port, "inference_url": self.stub.url,
                    "certificate": self.stub.ca, "spool": str(self.spool), "poll": self.poll, "watchdog": self.watchdog,
                    "deadline": self.deadline,
                    "status_file": str(self.workdir / "status.json") if self.status_file else None,
                    **getattr(self.end, "gateway_settings", dict)(), **self.extra_settings}
        self.gateway = GatewayProcess(self.workdir / "gateway", settings, clock_file=self.clock_file,
                                      program=self.program)
        self.ladder = Ladder(self.end, part_deadline=self.deadline + 1.0, gateway_watchdog=max(.6, self.watchdog * 1.5))
        if self.mode == "modbus-server" and self.program == PROVEN:
            from modbus_trace import Exchanges
            self.end.proxy.trace = self.gateway.trace = self.ladder.trace = Exchanges(self.workdir)
        self.gateway.start()
        await self.ladder.__aenter__()
        return self

    async def __aexit__(self, *exc):
        await self.ladder.__aexit__(*exc)
        self.gateway.stop()
        self.camera.stop()
        await self.end.stop()
        self.stub.stop()

    def stood(self, *entries):
        """Evidence that the disk, not the gateway, was slow with one of these parts: what the witness in the gateway
        process wrote while the part was on (Windows only, see holdwatch), and the gateway's own word that the part's record
        took a third of its time or longer to get to the disk. Less than that cannot make a part late."""
        found = []
        for line in self.gateway.lines():
            stood = re.search(r"STOOD IN A FILE OPERATION .* from ([\d.]+) to ([\d.]+):", line)
            if stood and any(float(stood[1]) < entry["finished"] and float(stood[2]) > entry["raised"] for entry in entries):
                found.append(line)
            stores = re.search(r"part=(\d+) .* stores=([\d.]+)\+([\d.]+)", line)
            if (stores and int(stores[1]) in [entry["seq"] for entry in entries]
                    and float(stores[2]) + float(stores[3]) >= self.deadline / 3):
                found.append(f"WAITED FOR THE DISK {float(stores[2]) + float(stores[3]):.2f} s with the record of part {stores[1]}")
        return found

    def story(self, *entries):
        """What an assertion about an entry prints. One text: pytest shortens the parts of any other value. It is asked for
        only when the assertion failed: ``blamed`` then has the parts it was about."""
        self.blamed = entries
        trace = getattr(self.ladder, "trace", None)
        return "\n".join(["", *(f"entry {entry!r}" for entry in entries),
                          f"PLC side: {self.ladder.comm_errors} failed exchanges, now {time.monotonic():.3f}",
                          "gateway:", *self.gateway.lines()[-60:],
                          *(trace.story(entries) if trace else [])])

    async def warm(self, timeout=20):
        """Wait until the line has settled into idle once (gateway imports, connections)."""
        if not await self.ladder.idle(timeout):
            raise AssertionError(f"line never reached idle{self.story()}")
