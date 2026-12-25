"""A PLC scanning the gateway's EtherNet/IP adapter: Forward Open, then cyclic O->T and T->O.

It behaves like a generic Ethernet module in a Logix controller: exclusive owner, unicast
input connection, run/idle header on outputs, cyclic at the RPI, and a connection timeout
of RPI x 4 x 2^multiplier after which the input connection faults. Datagrams that are not
newer than the last one taken (32-bit sequence number) are ignored, as the specification
asks of a class 1 consumer. Test code only.
"""
from __future__ import annotations

import asyncio
import itertools
import random
import struct
import time

from enip import (CONNECTION_MANAGER, ENCAP, FORWARD_CLOSE, FORWARD_OPEN, ITEM_CONNECTED_DATA, ITEM_NULL,
                  ITEM_UNCONNECTED_DATA, REGISTER, SEND_RR, UNREGISTER, cpf, encapsulate, parse_cpf)
from enip_io import CONFIG, INPUT, ITEM_SEQUENCED_ADDRESS, ITEM_SOCKADDR_TO, OT_SIZE, OUTPUT, TO_SIZE, newer
from line_platform import COMMAND_WORDS, STATUS_WORDS

VENDOR = 0x4D4F
_serials = itertools.count(random.randrange(1, 30000))


class ForwardOpenError(ConnectionError):
    def __init__(self, general, extended):
        super().__init__(f"Forward Open refused: status 0x{general:02X} ext 0x{extended:04X}")
        self.general, self.extended = general, extended


def connection_path(config=CONFIG, output=OUTPUT, input_=INPUT, key=None):
    path = b""
    if key is not None:
        path += struct.pack("<BBHHHBB", 0x34, 4, *key)
    return path + bytes([0x20, 0x04, 0x24, config, 0x2C, output, 0x2C, input_])


class Scanner:
    def __init__(self, host, port, io_address, *, rpi=.01, multiplier=3, advertise_port=None, path=None,
                 ot_size=OT_SIZE, to_size=TO_SIZE, transport=0x01, to_type=2, originator_serial=0x5C4E0001):
        self.host, self.port, self.io_address = host, port, io_address
        self.rpi, self.multiplier = rpi, multiplier
        self.timeout = rpi * 4 * (1 << multiplier)
        self.advertise_port = advertise_port
        self.path = path if path is not None else connection_path()
        self.ot_size, self.to_size, self.transport, self.to_type = ot_size, to_size, transport, to_type
        self.originator_serial = originator_serial
        self.command = (0, 0)
        self.run = True
        self.status = None
        self.status_at = 0.0
        self.last_to = None
        self.ot_sequence = 0
        self.session = 0
        self.context = itertools.count(1)
        self.reader = self.writer = self.udp = self.producer = None
        self.ot_id = self.to_id = None
        self.triad = None
        self.counts = {"produced": 0, "consumed": 0, "stale": 0, "foreign": 0}

    @property
    def local_address(self):
        return self.udp.get_extra_info("sockname")

    async def _request(self, command, payload=b""):
        context = struct.pack("<Q", next(self.context))
        self.writer.write(encapsulate(command, self.session, payload, context=context))
        await self.writer.drain()
        header = await asyncio.wait_for(self.reader.readexactly(24), 2)
        reply_command, length, session, status, reply_context, _ = ENCAP.unpack(header)
        body = await asyncio.wait_for(self.reader.readexactly(length), 2)
        if reply_command != command or reply_context != context:
            raise ConnectionError("unexpected encapsulation reply")
        if status:
            raise ConnectionError(f"encapsulation status 0x{status:X}")
        return session, body

    async def _cip(self, cip, extra_items=()):
        payload = struct.pack("<IH", 0, 0) + cpf([(ITEM_NULL, b""), (ITEM_UNCONNECTED_DATA, cip), *extra_items])
        _, body = await self._request(SEND_RR, payload)
        items = parse_cpf(body[6:])
        return items[1][1]

    async def open(self):
        loop = asyncio.get_running_loop()
        if self.udp is None:
            self.udp, _ = await loop.create_datagram_endpoint(lambda: _Inputs(self), local_addr=("127.0.0.1", 0))
        self.reader, self.writer = await asyncio.wait_for(asyncio.open_connection(self.host, self.port), 2)
        self.session, _ = await self._request(REGISTER, struct.pack("<HH", 1, 0))
        serial = next(_serials) & 0xFFFF
        to_id = random.getrandbits(32)
        ot_params = self.ot_size | (1 << 10) | (2 << 13)
        to_params = self.to_size | (1 << 10) | (self.to_type << 13)
        rpi_us = int(self.rpi * 1e6)
        body = struct.pack("<BBIIHHIB3xIHIHBB", 0x0A, 0x0E, 0, to_id, serial, VENDOR, self.originator_serial,
                           self.multiplier, rpi_us, ot_params, rpi_us, to_params, self.transport,
                           len(self.path) // 2) + self.path
        port = self.advertise_port or self.local_address[1]
        sockaddr = struct.pack(">HHI8x", 2, port, 0)
        reply = await self._cip(bytes([FORWARD_OPEN, 2]) + CONNECTION_MANAGER + body,
                                [(ITEM_SOCKADDR_TO, sockaddr)])
        if reply[2] != 0:
            extended = struct.unpack_from("<H", reply, 4)[0] if reply[3] else 0
            raise ForwardOpenError(reply[2], extended)
        self.ot_id, self.to_id = struct.unpack_from("<II", reply, 4)
        if self.to_id != to_id:
            raise ConnectionError("adapter changed the point-to-point T->O connection id")
        self.triad = struct.pack("<HHI", serial, VENDOR, self.originator_serial)
        self.status_at = time.monotonic()
        self.last_to = None
        self.producer = loop.create_task(self._produce())
        return self

    async def _produce(self):
        next_at = time.monotonic()
        try:
            while True:
                self.ot_sequence = (self.ot_sequence + 1) % (1 << 32)
                data = (struct.pack("<H", self.ot_sequence & 0xFFFF) + struct.pack("<I", 1 if self.run else 0)
                        + struct.pack(f"<{COMMAND_WORDS}H", *self.command, *[0] * (COMMAND_WORDS - len(self.command))))
                self.udp.sendto(cpf([(ITEM_SEQUENCED_ADDRESS, struct.pack("<II", self.ot_id, self.ot_sequence)),
                                     (ITEM_CONNECTED_DATA, data)]), self.io_address)
                self.counts["produced"] += 1
                next_at += self.rpi
                await asyncio.sleep(max(0.0, next_at - time.monotonic()))
                if next_at < time.monotonic() - 1:
                    next_at = time.monotonic()
        except asyncio.CancelledError:
            pass

    def consume(self, data):
        try:
            (kind_a, address), (kind_b, payload) = parse_cpf(data)
            connection_id, sequence = struct.unpack("<II", address)
        except (ValueError, struct.error, ConnectionError):
            self.counts["foreign"] += 1
            return
        if kind_a != ITEM_SEQUENCED_ADDRESS or kind_b != ITEM_CONNECTED_DATA or connection_id != self.to_id:
            self.counts["foreign"] += 1
            return
        if not newer(sequence, self.last_to) or len(payload) != TO_SIZE:
            self.counts["stale"] += 1
            return
        self.last_to = sequence
        self.status = list(struct.unpack_from(f"<{STATUS_WORDS}H", payload, 2))
        self.status_at = time.monotonic()
        self.counts["consumed"] += 1

    def timed_out(self):
        return time.monotonic() - self.status_at > self.timeout

    async def close(self, forward_close=True):
        if self.producer is not None:
            self.producer.cancel()
            self.producer = None
        try:
            if forward_close and self.triad is not None and self.writer is not None:
                body = struct.pack("<BB", 0x0A, 0x0E) + self.triad + bytes([len(self.path) // 2, 0]) + self.path
                await asyncio.wait_for(self._cip(bytes([FORWARD_CLOSE, 2]) + CONNECTION_MANAGER + body), 1)
            if self.writer is not None:
                self.writer.write(encapsulate(UNREGISTER, self.session))
        except Exception:
            pass
        finally:
            if self.writer is not None:
                self.writer.transport.abort()
            self.writer = self.reader = None
            self.triad = None
        if self.udp is not None:
            self.udp.close()
            self.udp = None


class _Inputs(asyncio.DatagramProtocol):
    def __init__(self, scanner):
        self.scanner = scanner

    def datagram_received(self, data, address):
        self.scanner.consume(data)

    def error_received(self, error):
        pass
