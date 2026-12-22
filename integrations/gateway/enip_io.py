"""EtherNet/IP implicit (class 1) I/O: the gateway as an adapter that the PLC scans.

The PLC (scanner, originator) opens one class 1 connection to the gateway with a Forward
Open over TCP 44818 (ODVA Vol. 2 encapsulation, CIP Vol. 1 Connection Manager). The
connection path names the gateway's Assembly object (class 0x04) and three instances:

- 151 configuration, no data;
- 150 output, O->T: the seven command words (handshake.py) as INT, 14 bytes,
  preceded on the wire by the 32-bit run/idle header;
- 100 input, T->O: the eighteen status words, 36 bytes, no header.

Both directions are cyclic at the RPI the scanner asks for (1 ms to 10 s) and travel as UDP
datagrams to port 2222: a sequenced address item (connection id, 32-bit sequence number)
and a connected data item (16-bit sequence count, then the data). The T->O connection is
point-to-point to the originator's address; multicast T->O is refused (set the input
connection type to unicast in the scanner).

The gateway takes command words only from an O->T datagram that comes from the originator,
names the current connection, and carries a sequence number newer than the last one taken
(32-bit sequence arithmetic), so a duplicated or reordered datagram never moves the command
backwards. The words count only while the header says Run and datagrams keep arriving
within the connection timeout (O->T RPI x 4 x 2^multiplier); otherwise reading them fails
and the gateway treats the PLC link as lost, as for every other family. A connection that
times out is closed and T->O production stops, so the PLC sees its input connection fault.

The adapter has no ODVA vendor ID: it reports vendor 0 and accepts only an electronic key
of zeros (keying disabled), as a generic Ethernet module in the scanner sends.
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import itertools
import logging
import random
import struct
import time

from enip import (CONNECTION_FAILURE, CONNECTION_MANAGER, ENCAP, FORWARD_CLOSE, FORWARD_OPEN, GET_ATTRIBUTES_ALL,
                  IDENTITY, ITEM_CONNECTED_DATA, ITEM_IDENTITY, ITEM_NULL, ITEM_UNCONNECTED_DATA, LARGE_FORWARD_OPEN,
                  LIST_IDENTITY, NOP, NOT_ENOUGH_DATA, NOT_SUPPORTED, OK, PATH_DESTINATION, REGISTER, SEND_RR,
                  UNREGISTER, EipFrameError, cpf, encapsulate, frame_size, parse_cpf)
from line_platform import COMMAND_WORDS, IDLE_FRAME, STATUS_WORDS

LOG = logging.getLogger("modu.line.enip_io")

ITEM_SOCKADDR_OT, ITEM_SOCKADDR_TO, ITEM_SEQUENCED_ADDRESS = 0x8000, 0x8001, 0x8002
ASSEMBLY = 0x04
INPUT, OUTPUT, CONFIG = 100, 150, 151
COMMAND_BYTES, STATUS_BYTES = 2 * COMMAND_WORDS, 2 * STATUS_WORDS
OT_SIZE = 2 + 4 + COMMAND_BYTES   # sequence count, run/idle header, command words
TO_SIZE = 2 + STATUS_BYTES        # sequence count, status words
MIN_RPI_US, MAX_RPI_US = 1_000, 10_000_000
# Connection Manager extended status (CIP Vol. 1, Table 3-5.29)
DUPLICATE_OPEN, OWNERSHIP_CONFLICT, NOT_FOUND = 0x0100, 0x0106, 0x0107
BAD_TRANSPORT, RPI_NOT_SUPPORTED, KEY_MISMATCH = 0x0103, 0x0111, 0x0114
BAD_APPLICATION_PATH, BAD_CONFIG_PATH = 0x0117, 0x0118
BAD_OT_TYPE, BAD_TO_TYPE, BAD_OT_SIZE, BAD_TO_SIZE = 0x0123, 0x0124, 0x0127, 0x0128
BAD_SEGMENT = 0x0315
POINT_TO_POINT, MULTICAST = 2, 1
IDLE_STATUS = struct.pack(f"<{STATUS_WORDS}H", *IDLE_FRAME)


class OpenRefused(Exception):
    def __init__(self, extended, general=CONNECTION_FAILURE):
        super().__init__(f"Forward Open refused: status 0x{general:02X} ext 0x{extended:04X}")
        self.general, self.extended = general, extended


def newer(sequence, last):
    """32-bit sequence arithmetic: `sequence` comes after `last`."""
    return last is None or 0 < (sequence - last) % (1 << 32) < (1 << 31)


def parse_connection_path(path):
    """Electronic key, class, configuration instance and connection points, optional data segment."""
    key, cls, instances, points, data = None, None, [], [], b""
    i = 0
    try:
        while i < len(path):
            segment = path[i]
            if segment == 0x34:
                if path[i + 1] != 4:
                    raise OpenRefused(BAD_SEGMENT)
                key = struct.unpack_from("<HHHBB", path, i + 2)
                i += 10
            elif segment in (0x20, 0x24, 0x2C):
                value, i = path[i + 1], i + 2
                if segment == 0x20:
                    cls = value
                elif segment == 0x24:
                    instances.append(value)
                else:
                    points.append(value)
            elif segment in (0x21, 0x25, 0x2D):
                value = struct.unpack_from("<H", path, i + 2)[0]
                i += 4
                if segment == 0x21:
                    cls = value
                else:
                    (instances if segment == 0x25 else points).append(value)
            elif segment == 0x80:
                words = path[i + 1]
                data = bytes(path[i + 2:i + 2 + 2 * words])
                i += 2 + 2 * words
            else:
                raise OpenRefused(BAD_SEGMENT)
    except (IndexError, struct.error):
        raise OpenRefused(BAD_SEGMENT) from None
    if not points and len(instances) == 3:
        # Some originators write the connection points as instance segments.
        instances, points = instances[:1], instances[1:]
    return key, cls, instances, points, data


class Connection:
    def __init__(self, *, triad, originator, ot_id, to_id, ot_rpi, to_rpi, multiplier, to_port, session):
        self.triad, self.originator = triad, originator
        self.ot_id, self.to_id = ot_id, to_id
        self.ot_rpi, self.to_rpi = ot_rpi / 1e6, to_rpi / 1e6
        self.timeout = self.ot_rpi * 4 * (1 << min(multiplier, 7))
        self.to_port, self.session = to_port, session
        self.last_sequence = None
        self.command = None
        self.run = False
        self.last_ot = time.monotonic()  # the first datagram gets one full timeout
        self.to_sequence = 0
        self.producer = None
        self.accepted = self.stale = 0

    def alive(self, now=None):
        return (now or time.monotonic()) - self.last_ot <= self.timeout


class Adapter:
    """TCP encapsulation server for the Forward Open and UDP producer/consumer for the cyclic data."""

    def __init__(self, host="0.0.0.0", port=44818, io_port=2222, *, identity_name="modu line gateway"):
        self.host, self._port, self._io_port = host, port, io_port
        self.identity_name = identity_name.encode()[:32]
        self.connection = None
        self.status = IDLE_STATUS
        self.sessions = itertools.count(0x4D4C0001)
        self.server = self.udp = None
        self.counts = {"opens": 0, "refused": 0, "timeouts": 0, "closes": 0, "accepted": 0, "stale": 0,
                       "foreign": 0, "malformed": 0, "produced": 0}
        self.writers = set()

    @property
    def port(self):
        return self.server.sockets[0].getsockname()[1]

    @property
    def io_port(self):
        return self.udp.get_extra_info("sockname")[1]

    async def start(self):
        loop = asyncio.get_running_loop()
        self.udp, _ = await loop.create_datagram_endpoint(lambda: _Datagrams(self),
                                                          local_addr=(self.host, self._io_port))
        self.server = await asyncio.start_server(self._client, self.host, self._port)
        return self

    async def stop(self):
        self._drop("adapter stopped")
        if self.server is not None:
            self.server.close()
            for writer in list(self.writers):
                writer.transport.abort()
            await self.server.wait_closed()
        if self.udp is not None:
            self.udp.close()

    # -- the gateway's link -----------------------------------------------------------------------

    async def read(self):
        connection = self.connection
        now = time.monotonic()
        if connection is None:
            raise ConnectionError("no I/O connection from the PLC")
        if not connection.alive(now):
            self._drop("I/O connection timed out")
            raise ConnectionError("I/O connection timed out")
        if connection.command is None:
            raise ConnectionError("no output data from the PLC yet")
        if not connection.run:
            raise ConnectionError("PLC output connection is in idle")
        return list(connection.command)

    async def write(self, frame):
        self.status = struct.pack(f"<{STATUS_WORDS}H", *frame)

    # -- cyclic data ------------------------------------------------------------------------------

    def consume(self, data, address):
        try:
            items = parse_cpf(data)
            (kind_a, address_item), (kind_b, payload) = items
            if kind_a != ITEM_SEQUENCED_ADDRESS or kind_b != ITEM_CONNECTED_DATA or len(address_item) != 8:
                raise EipFrameError("not a class 1 datagram")
        except (EipFrameError, struct.error, ValueError):
            self.counts["malformed"] += 1
            return
        connection_id, sequence = struct.unpack("<II", address_item)
        connection = self.connection
        if connection is None or connection_id != connection.ot_id or address[0] != connection.originator:
            self.counts["foreign"] += 1
            return
        if len(payload) != OT_SIZE:
            self.counts["malformed"] += 1
            return
        if not newer(sequence, connection.last_sequence):
            connection.stale += 1
            self.counts["stale"] += 1
            return
        header = struct.unpack_from("<I", payload, 2)[0]
        connection.last_sequence = sequence
        connection.command = struct.unpack_from(f"<{COMMAND_WORDS}H", payload, 6)
        connection.run = bool(header & 1)
        connection.last_ot = time.monotonic()
        connection.accepted += 1
        self.counts["accepted"] += 1

    async def _produce(self, connection):
        next_at = time.monotonic()
        try:
            while self.connection is connection:
                now = time.monotonic()
                if not connection.alive(now):
                    self._drop("I/O connection timed out")
                    return
                connection.to_sequence = (connection.to_sequence + 1) % (1 << 32)
                datagram = cpf([(ITEM_SEQUENCED_ADDRESS, struct.pack("<II", connection.to_id, connection.to_sequence)),
                                (ITEM_CONNECTED_DATA, struct.pack("<H", connection.to_sequence & 0xFFFF) + self.status)])
                self.udp.sendto(datagram, (connection.originator, connection.to_port))
                self.counts["produced"] += 1
                next_at += connection.to_rpi
                await asyncio.sleep(max(0.0, next_at - time.monotonic()))
                if next_at < time.monotonic() - 1:
                    next_at = time.monotonic()
        except asyncio.CancelledError:
            pass

    def _drop(self, reason):
        connection, self.connection = self.connection, None
        if connection is None:
            return
        if reason.endswith("timed out"):
            self.counts["timeouts"] += 1
        LOG.warning("EtherNet/IP I/O connection closed: %s", reason)
        if connection.producer is not None and connection.producer is not asyncio.current_task():
            connection.producer.cancel()

    # -- encapsulation over TCP -------------------------------------------------------------------

    async def _client(self, reader, writer):
        self.writers.add(writer)
        state = {"session": 0, "peer": writer.get_extra_info("peername")[0]}
        pending = b""
        try:
            while True:
                chunk = await reader.read(4096)
                if not chunk:
                    break
                pending += chunk
                while True:
                    size = frame_size(pending)
                    if size is None or len(pending) < size:
                        break
                    frame, pending = pending[:size], pending[size:]
                    reply = self.handle(frame, state)
                    if reply:
                        writer.write(reply)
                        await writer.drain()
        except (ConnectionError, ValueError):
            pass
        finally:
            self.writers.discard(writer)
            writer.close()

    def identity_item(self):
        return (struct.pack("<H", 1) + struct.pack(">HHI8x", 2, 44818, 0)
                + struct.pack("<HHHBBHI", 0, 0x0C, 1, 1, 1, 0x0030, 0x4D4F4455)
                + bytes([len(self.identity_name)]) + self.identity_name + b"\x03")

    def handle(self, frame, state):
        command, length, session, _, context, _ = ENCAP.unpack_from(frame)
        payload = frame[24:24 + length]
        if command == REGISTER:
            if state["session"] or payload != struct.pack("<HH", 1, 0):
                return encapsulate(REGISTER, 0, payload, status=0x69 if payload[:2] != b"\1\0" else 0x01,
                                   context=context)
            state["session"] = next(self.sessions)
            return encapsulate(REGISTER, state["session"], payload, context=context)
        if command == UNREGISTER:
            state["session"] = 0
            return None
        if command == LIST_IDENTITY:
            return encapsulate(LIST_IDENTITY, 0, cpf([(ITEM_IDENTITY, self.identity_item())]), context=context)
        if command == NOP:
            return None
        if session != state["session"] or not session:
            return encapsulate(command, session, status=0x64, context=context)
        if command != SEND_RR:
            return encapsulate(command, session, status=0x01, context=context)
        try:
            items = parse_cpf(payload[6:])
        except (EipFrameError, struct.error):
            return encapsulate(command, session, status=0x03, context=context)
        if len(items) < 2 or items[0][0] != ITEM_NULL or items[1][0] != ITEM_UNCONNECTED_DATA:
            return encapsulate(command, session, status=0x03, context=context)
        extra = {kind: data for kind, data in items[2:]}
        reply = self.request(items[1][1], state, extra)
        return encapsulate(SEND_RR, session, payload[:6] + cpf([(ITEM_NULL, b""), (ITEM_UNCONNECTED_DATA, reply)]),
                           context=context)

    def request(self, cip, state, extra):
        if len(cip) < 2:
            return bytes([0x80, 0, NOT_ENOUGH_DATA, 0])
        service, words = cip[0], cip[1]
        path, body = cip[2:2 + words * 2], cip[2 + words * 2:]
        if path == CONNECTION_MANAGER and service in (FORWARD_OPEN, LARGE_FORWARD_OPEN):
            return self.forward_open(service, body, state, extra)
        if path == CONNECTION_MANAGER and service == FORWARD_CLOSE:
            return self.forward_close(body)
        if path == IDENTITY and service == GET_ATTRIBUTES_ALL:
            return bytes([service | 0x80, 0, OK, 0]) + self.identity_item()[18:-1]
        if path in (CONNECTION_MANAGER, IDENTITY):
            return bytes([service | 0x80, 0, NOT_SUPPORTED, 0])
        return bytes([service | 0x80, 0, PATH_DESTINATION, 0])

    def forward_open(self, service, body, state, extra):
        large = service == LARGE_FORWARD_OPEN
        fmt = "<BBIIHHIB3xIIIIBB" if large else "<BBIIHHIB3xIHIHBB"
        try:
            (_, _, _, to_id, serial, vendor, originator_serial, multiplier, ot_rpi, ot_params, to_rpi, to_params,
             transport, path_words) = struct.unpack_from(fmt, body)
        except struct.error:
            return bytes([service | 0x80, 0, NOT_ENOUGH_DATA, 0])
        triad = struct.pack("<HHI", serial, vendor, originator_serial)
        path = body[struct.calcsize(fmt):struct.calcsize(fmt) + path_words * 2]
        try:
            connection = self._open(large, state, extra, triad, to_id, multiplier, ot_rpi, ot_params, to_rpi,
                                    to_params, transport, path)
        except OpenRefused as refusal:
            self.counts["refused"] += 1
            LOG.warning("EtherNet/IP Forward Open refused: ext 0x%04X", refusal.extended)
            return struct.pack("<BBBBH", service | 0x80, 0, refusal.general, 1, refusal.extended) + triad + b"\0\0"
        return (bytes([service | 0x80, 0, OK, 0])
                + struct.pack("<II", connection.ot_id, connection.to_id) + triad
                + struct.pack("<IIBB", ot_rpi, to_rpi, 0, 0))

    def _open(self, large, state, extra, triad, to_id, multiplier, ot_rpi, ot_params, to_rpi, to_params, transport,
              path):
        if transport != 0x01:
            # Class 1, cyclic trigger, client direction only.
            raise OpenRefused(BAD_TRANSPORT)
        size_mask, type_shift = (0xFFFF, 29) if large else (0x01FF, 13)
        if (ot_params >> type_shift) & 3 != POINT_TO_POINT:
            raise OpenRefused(BAD_OT_TYPE)
        if (to_params >> type_shift) & 3 != POINT_TO_POINT:
            raise OpenRefused(BAD_TO_TYPE)
        if not (MIN_RPI_US <= ot_rpi <= MAX_RPI_US and MIN_RPI_US <= to_rpi <= MAX_RPI_US):
            raise OpenRefused(RPI_NOT_SUPPORTED)
        key, cls, instances, points, data = parse_connection_path(path)
        if key is not None and any(key[:3]) and key[:3] != (0, 0x0C, 1):
            raise OpenRefused(KEY_MISMATCH)
        if cls != ASSEMBLY or len(points) != 2 or points != [OUTPUT, INPUT]:
            raise OpenRefused(BAD_APPLICATION_PATH)
        if instances != [CONFIG] or data:
            raise OpenRefused(BAD_CONFIG_PATH)
        if ot_params & size_mask != OT_SIZE:
            raise OpenRefused(BAD_OT_SIZE)
        if to_params & size_mask != TO_SIZE:
            raise OpenRefused(BAD_TO_SIZE)
        to_port = 2222
        if ITEM_SOCKADDR_TO in extra and len(extra[ITEM_SOCKADDR_TO]) >= 4:
            to_port = struct.unpack_from(">H", extra[ITEM_SOCKADDR_TO], 2)[0] or 2222
        current = self.connection
        if current is not None:
            if current.triad == triad:
                raise OpenRefused(DUPLICATE_OPEN)
            same_originator = current.triad[2:] == triad[2:] and current.originator == state["peer"]
            if current.alive() and not same_originator:
                raise OpenRefused(OWNERSHIP_CONFLICT)
            self._drop("replaced by a new Forward Open" if same_originator else "I/O connection timed out")
        connection = Connection(triad=triad, originator=state["peer"], ot_id=random.getrandbits(32) | 1,
                                to_id=to_id, ot_rpi=ot_rpi, to_rpi=to_rpi, multiplier=multiplier, to_port=to_port,
                                session=state["session"])
        self.connection = connection
        connection.producer = asyncio.get_running_loop().create_task(self._produce(connection))
        self.counts["opens"] += 1
        LOG.info("EtherNet/IP I/O connection open from %s rpi=%.0f/%.0f ms timeout=%.0f ms", connection.originator,
                 connection.ot_rpi * 1e3, connection.to_rpi * 1e3, connection.timeout * 1e3)
        return connection

    def forward_close(self, body):
        try:
            triad = bytes(body[2:10])
            struct.unpack("<HHI", triad)
        except struct.error:
            return bytes([FORWARD_CLOSE | 0x80, 0, NOT_ENOUGH_DATA, 0])
        connection = self.connection
        if connection is None or connection.triad != triad:
            return struct.pack("<BBBBH", FORWARD_CLOSE | 0x80, 0, CONNECTION_FAILURE, 1, NOT_FOUND) + triad + b"\0\0"
        self.counts["closes"] += 1
        self._drop("closed by the PLC")
        return bytes([FORWARD_CLOSE | 0x80, 0, OK, 0]) + triad + b"\0\0"


class _Datagrams(asyncio.DatagramProtocol):
    def __init__(self, adapter):
        self.adapter = adapter

    def datagram_received(self, data, address):
        self.adapter.consume(data, address)

    def error_received(self, error):
        # An ICMP port unreachable from the PLC side: the T->O datagram was lost, nothing else.
        pass


_RUNNING = {}


@asynccontextmanager
async def open_adapter(host, port, io_port):
    """The gateway's link for mode ethernet-ip-io.

    The adapter starts once per event loop and stays up across the gateway's link retries,
    so the PLC can open its connection whenever it is ready; leaving this context only stops
    the gateway from reading it.
    """
    loop = asyncio.get_running_loop()
    key = (id(loop), host, port, io_port)
    adapter = _RUNNING.get(key)
    if adapter is None:
        adapter = await Adapter(host, port, io_port).start()
        _RUNNING[key] = adapter
    yield adapter
