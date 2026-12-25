"""EtherNet/IP explicit messaging to Logix-style tags (TCP 44818).

Encapsulation (ODVA Vol. 2): command, length, session handle, status, eight-byte sender
context and options, then the command data. The gateway registers a session, then sends
each request as SendRRData with a null address item and an unconnected data item. The CIP
request is Read Tag (0x4C) or Write Tag (0x4D) on a symbolic path, wrapped in an
Unconnected Send (0x52) to the Connection Manager when a route such as backplane slot 0
is configured. The sender context is a counter the target echoes; a reply whose context,
session or service does not match is a link error, so a stale reply is never used.

The simulator also accepts Forward Open, Large Forward Open, SendUnitData and Read Tag
Fragmented, because independent clients such as pylogix use connected messaging.
Implicit (class 1) I/O is in enip_io.py.
"""
from __future__ import annotations

import asyncio
import itertools
import re
import struct

from line_platform import COMMAND_WORDS, STATUS_WORDS

ENCAP = struct.Struct("<HHII8sI")
NOP, LIST_IDENTITY, REGISTER, UNREGISTER, SEND_RR, SEND_UNIT = 0x00, 0x63, 0x65, 0x66, 0x6F, 0x70
ITEM_NULL, ITEM_CONNECTED_ADDRESS, ITEM_CONNECTED_DATA, ITEM_UNCONNECTED_DATA, ITEM_IDENTITY = 0x00, 0xA1, 0xB1, 0xB2, 0x0C
READ_TAG, WRITE_TAG, READ_FRAGMENTED, WRITE_FRAGMENTED = 0x4C, 0x4D, 0x52, 0x53
UNCONNECTED_SEND, FORWARD_OPEN, LARGE_FORWARD_OPEN, FORWARD_CLOSE = 0x52, 0x54, 0x5B, 0x4E
GET_ATTRIBUTES_ALL = 0x01
CONNECTION_MANAGER = b"\x20\x06\x24\x01"
MESSAGE_ROUTER = b"\x20\x02\x24\x01"
IDENTITY = b"\x20\x01\x24\x01"
TYPES = {"BOOL": (0xC1, 1), "SINT": (0xC2, 1), "INT": (0xC3, 2), "DINT": (0xC4, 4),
         "USINT": (0xC6, 1), "UINT": (0xC7, 2), "UDINT": (0xC8, 4), "REAL": (0xCA, 4)}
BY_CODE = {code: (name, size) for name, (code, size) in TYPES.items()}
UNCONNECTED_LIMIT = 504   # bytes of CIP reply an unconnected message may carry
# General status codes (CIP Vol. 1, Appendix B)
OK, CONNECTION_FAILURE, PATH_SEGMENT, PATH_DESTINATION, PARTIAL = 0x00, 0x01, 0x04, 0x05, 0x06
NOT_SUPPORTED, NOT_ENOUGH_DATA, TOO_MUCH_DATA, GENERAL = 0x08, 0x13, 0x15, 0xFF
EXT_BEYOND_END, EXT_TYPE_MISMATCH = 0x2105, 0x2107


class CipError(ConnectionError):
    def __init__(self, status, extended=()):
        text = f"CIP status 0x{status:02X}" + (" ext " + ",".join(f"0x{e:04X}" for e in extended) if extended else "")
        super().__init__(text)
        self.status, self.extended = status, list(extended)


class EncapError(ConnectionError):
    def __init__(self, status):
        super().__init__(f"EtherNet/IP encapsulation status 0x{status:X}")
        self.status = status


class EipFrameError(ConnectionError):
    pass


def encapsulate(command, session, payload=b"", *, status=0, context=b"\0" * 8):
    return ENCAP.pack(command, len(payload), session, status, context, 0) + payload


def cpf(items):
    return struct.pack("<H", len(items)) + b"".join(struct.pack("<HH", kind, len(data)) + data for kind, data in items)


def parse_cpf(data):
    count = struct.unpack_from("<H", data)[0]
    items, offset = [], 2
    for _ in range(count):
        kind, size = struct.unpack_from("<HH", data, offset)
        items.append((kind, bytes(data[offset + 4:offset + 4 + size])))
        if len(items[-1][1]) != size:
            raise EipFrameError("truncated CPF item")
        offset += 4 + size
    return items


def symbolic_path(tag):
    """Logix tag path: ANSI extended symbolic segments with element segments for [i]."""
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_:]*(\[\d+(,\d+)*\])?(\.[A-Za-z_][A-Za-z0-9_]*(\[\d+(,\d+)*\])?)*", tag):
        raise ValueError(f"unsupported tag name {tag!r}")
    path = b""
    for part in tag.split("."):
        name, _, index = part.partition("[")
        raw = name.encode("ascii")
        path += bytes([0x91, len(raw)]) + raw + (b"\0" if len(raw) % 2 else b"")
        for number in (int(n) for n in index.rstrip("]").split(",") if index):
            if number < 0x100:
                path += bytes([0x28, number])
            elif number < 0x10000:
                path += b"\x29\x00" + struct.pack("<H", number)
            else:
                path += b"\x2A\x00" + struct.pack("<I", number)
    return path


def route_path(text):
    """"1,0" is backplane port 1, slot 0. An empty route sends to the message router directly."""
    numbers = [int(n) for n in text.split(",") if n.strip()] if text else []
    if len(numbers) % 2 or any(not 0 <= n <= 255 for n in numbers):
        raise ValueError("route is pairs of port,link numbers")
    return bytes(numbers)


def message(service, path, data=b""):
    if len(path) % 2:
        raise ValueError("CIP path must be word aligned")
    return bytes([service, len(path) // 2]) + path + data


def read_tag(tag, count):
    return message(READ_TAG, symbolic_path(tag), struct.pack("<H", count))


def write_tag(tag, type_name, values):
    code, size = TYPES[type_name]
    if type_name in ("INT", "SINT", "DINT"):
        data = b"".join(int(v).to_bytes(size, "little", signed=v < 0) for v in values)
    else:
        data = b"".join(int(v).to_bytes(size, "little") for v in values)
    return message(WRITE_TAG, symbolic_path(tag), struct.pack("<HH", code, len(values)) + data)


def unconnected_send(embedded, route, *, tick=0x0A, timeout_ticks=0x0E):
    body = struct.pack("<BBH", tick, timeout_ticks, len(embedded)) + embedded + (b"\0" if len(embedded) % 2 else b"")
    body += struct.pack("<BB", len(route) // 2, 0) + route
    return message(UNCONNECTED_SEND, CONNECTION_MANAGER, body)


def parse_reply(cip, service):
    if len(cip) < 4:
        raise EipFrameError("short CIP reply")
    got, _, status, extra = cip[0], cip[1], cip[2], cip[3]
    if got != service | 0x80 and not (got == UNCONNECTED_SEND | 0x80 and status != OK):
        raise EipFrameError(f"CIP reply service 0x{got:02X} does not answer 0x{service:02X}")
    extended = list(struct.unpack_from(f"<{extra}H", cip, 4)) if extra else []
    data = cip[4 + 2 * extra:]
    return status, extended, data


async def receive(reader, timeout):
    async with asyncio.timeout(timeout):
        head = await reader.readexactly(24)
        command, length, session, status, context, _ = ENCAP.unpack(head)
        if length > 65511:
            raise EipFrameError("encapsulation length")
        payload = await reader.readexactly(length)
    return command, session, status, context, payload


class EipLink:
    """Gateway side: read the PLC's command tag, write the gateway's status tag."""

    def __init__(self, reader, writer, *, command="ModuCommand", status="ModuStatus", route="1,0", timeout=2.0):
        self.reader, self.writer, self.timeout = reader, writer, timeout
        self.command, self.status = command, status
        symbolic_path(command)
        symbolic_path(status)
        self.route = route_path(route)
        self.session = 0
        self.counter = itertools.count(1)

    async def _encap(self, command, payload):
        context = struct.pack("<Q", next(self.counter))
        self.writer.write(encapsulate(command, self.session, payload, context=context))
        await self.writer.drain()
        got, session, status, echoed, data = await receive(self.reader, self.timeout)
        if got != command or echoed != context or (self.session and session != self.session):
            raise EipFrameError("EtherNet/IP reply does not answer this request")
        if status:
            raise EncapError(status)
        return session, data

    async def register(self):
        session, data = await self._encap(REGISTER, struct.pack("<HH", 1, 0))
        if session == 0 or data[:2] != struct.pack("<H", 1):
            raise EipFrameError("session not registered")
        self.session = session

    async def unregister(self):
        if self.session:
            self.writer.write(encapsulate(UNREGISTER, self.session))
            await self.writer.drain()
            self.session = 0

    async def request(self, embedded, service):
        cip = unconnected_send(embedded, self.route) if self.route else embedded
        _, data = await self._encap(SEND_RR, struct.pack("<IH", 0, 0) + cpf([(ITEM_NULL, b""), (ITEM_UNCONNECTED_DATA, cip)]))
        items = parse_cpf(data[6:])
        if len(items) != 2 or items[0][0] != ITEM_NULL or items[1][0] != ITEM_UNCONNECTED_DATA:
            raise EipFrameError("unexpected CPF items")
        status, extended, reply = parse_reply(items[1][1], service)
        if status != OK:
            raise CipError(status, extended)
        return reply

    async def read(self):
        reply = await self.request(read_tag(self.command, COMMAND_WORDS), READ_TAG)
        code = struct.unpack_from("<H", reply)[0]
        if code not in (TYPES["INT"][0], TYPES["UINT"][0]) or len(reply) != 2 + 2 * COMMAND_WORDS:
            raise EipFrameError(f"command tag must be INT[{COMMAND_WORDS}] or UINT[{COMMAND_WORDS}]")
        return list(struct.unpack_from(f"<{COMMAND_WORDS}H", reply, 2))

    async def write(self, words):
        signed = [w - 0x10000 if w > 0x7FFF else w for w in words]
        reply = await self.request(write_tag(self.status, "INT", signed), WRITE_TAG)
        if reply:
            raise EipFrameError("write reply carries data")


class Tag:
    def __init__(self, type_name, count):
        self.type_name = type_name
        self.code, self.size = TYPES[type_name]
        self.data = bytearray(self.size * count)

    @property
    def count(self):
        return len(self.data) // self.size


def parse_path(path):
    """Return ("symbol", [names], [indices]) or ("object", class, instance)."""
    names, indices, offset, klass, instance = [], [], 0, None, None
    while offset < len(path):
        kind = path[offset]
        if kind == 0x91:
            size = path[offset + 1]
            names.append(path[offset + 2:offset + 2 + size].decode("ascii"))
            offset += 2 + size + size % 2
        elif kind == 0x28:
            indices.append(path[offset + 1])
            offset += 2
        elif kind == 0x29:
            indices.append(struct.unpack_from("<H", path, offset + 2)[0])
            offset += 4
        elif kind == 0x2A:
            indices.append(struct.unpack_from("<I", path, offset + 2)[0])
            offset += 6
        elif kind == 0x20:
            klass = path[offset + 1]
            offset += 2
        elif kind == 0x24:
            instance = path[offset + 1]
            offset += 2
        else:
            raise ValueError("unsupported path segment")
    if names:
        return "symbol", names, indices
    return "object", klass, instance


class LogixPlc:
    """A controller with symbolic tags, reached directly or through backplane slot `slot`."""

    def __init__(self, tags=None, *, slot=0):
        self.tags = tags or {"ModuCommand": Tag("INT", COMMAND_WORDS), "ModuStatus": Tag("INT", STATUS_WORDS)}
        self.slot = slot
        self.sessions = itertools.count(0x4D4F0001)
        self.connections = itertools.count(0x10000001)
        self.requests = 0

    def words(self, name):
        tag = self.tags[name]
        return list(struct.unpack(f"<{tag.count}H", tag.data)) if tag.size == 2 else None

    def set_words(self, name, values):
        tag = self.tags[name]
        struct.pack_into(f"<{len(values)}H", tag.data, 0, *values)

    def session_state(self):
        return {"session": 0, "connections": {}}

    def handle(self, frame, state):
        self.requests += 1
        command, length, session, _, context, _ = ENCAP.unpack_from(frame)
        payload = frame[24:24 + length]
        if command == REGISTER:
            if state["session"] or payload != struct.pack("<HH", 1, 0):
                return encapsulate(REGISTER, 0, payload, status=0x69 if payload[:2] != b"\1\0" else 0x01, context=context)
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
        if command not in (SEND_RR, SEND_UNIT):
            return encapsulate(command, session, status=0x01, context=context)
        try:
            items = parse_cpf(payload[6:])
        except (EipFrameError, struct.error):
            return encapsulate(command, session, status=0x03, context=context)
        if command == SEND_RR:
            if len(items) != 2 or items[0][0] != ITEM_NULL or items[1][0] != ITEM_UNCONNECTED_DATA:
                return encapsulate(command, session, status=0x03, context=context)
            reply = self.unconnected(items[1][1], state)
            return encapsulate(SEND_RR, session, payload[:6] + cpf([(ITEM_NULL, b""), (ITEM_UNCONNECTED_DATA, reply)]),
                               context=context)
        if len(items) != 2 or items[0][0] != ITEM_CONNECTED_ADDRESS or items[1][0] != ITEM_CONNECTED_DATA:
            return encapsulate(command, session, status=0x03, context=context)
        ot = struct.unpack("<I", items[0][1])[0]
        connection = state["connections"].get(ot)
        if connection is None:
            return encapsulate(command, session, status=0x03, context=context)
        sequence, cip = items[1][1][:2], items[1][1][2:]
        reply = self.service(cip, connection["size"])
        return encapsulate(SEND_UNIT, session, payload[:6] + cpf([
            (ITEM_CONNECTED_ADDRESS, struct.pack("<I", connection["to"])), (ITEM_CONNECTED_DATA, sequence + reply)]),
            context=context)

    def identity_item(self):
        name = b"modu Logix simulator"
        return (struct.pack("<H", 1) + struct.pack(">HHI8x", 2, 44818, 0x7F000001)
                + struct.pack("<HHHBBHI", 1, 0x0E, 0x0037, 32, 11, 0x0030, 0x00C0FFEE)
                + bytes([len(name)]) + name + b"\x03")

    def unconnected(self, cip, state):
        if len(cip) < 2:
            return bytes([0x80, 0, NOT_ENOUGH_DATA, 0])
        service, words = cip[0], cip[1]
        path = cip[2:2 + words * 2]
        body = cip[2 + words * 2:]
        if path == CONNECTION_MANAGER and service == UNCONNECTED_SEND:
            size = struct.unpack_from("<H", body, 2)[0]
            embedded = body[4:4 + size]
            rest = body[4 + size + size % 2:]
            route = rest[2:2 + rest[0] * 2] if rest else b""
            if route != bytes([1, self.slot]):
                return struct.pack("<BBBBH", UNCONNECTED_SEND | 0x80, 0, CONNECTION_FAILURE, 1, 0x0315)
            return self.service(embedded, UNCONNECTED_LIMIT)
        if path == CONNECTION_MANAGER and service in (FORWARD_OPEN, LARGE_FORWARD_OPEN):
            return self.forward_open(service, body, state)
        if path == CONNECTION_MANAGER and service == FORWARD_CLOSE:
            serial = body[2:10]
            for key, value in list(state["connections"].items()):
                if value["serial"] == serial:
                    del state["connections"][key]
            return bytes([FORWARD_CLOSE | 0x80, 0, OK, 0]) + serial + b"\0\0"
        return self.service(cip, UNCONNECTED_LIMIT)

    def forward_open(self, service, body, state):
        large = service == LARGE_FORWARD_OPEN
        fmt = "<BBIIHHIB3xIIIIB" if large else "<BBIIHHIB3xIHIHB"
        try:
            (_, _, _ot, to, serial, vendor, originator, _mult, _ot_rpi, ot_params, _to_rpi, _to_params,
             trigger) = struct.unpack_from(fmt, body)
        except struct.error:
            return bytes([service | 0x80, 0, NOT_ENOUGH_DATA, 0])
        size = (ot_params & 0xFFFF) if large else (ot_params & 0x01FF)
        if trigger & 0x0F != 3:
            return struct.pack("<BBBBH", service | 0x80, 0, CONNECTION_FAILURE, 1, 0x0103)
        connection_id = next(self.connections)
        key = struct.pack("<HHI", serial, vendor, originator)
        state["connections"][connection_id] = {"to": to, "size": size, "serial": key}
        return (bytes([service | 0x80, 0, OK, 0]) + struct.pack("<IIHHIIIBB", connection_id, to, serial, vendor,
                                                                    originator, _ot_rpi, _to_rpi, 0, 0))

    def service(self, cip, limit):
        service, words = cip[0], cip[1]
        path = cip[2:2 + words * 2]
        body = cip[2 + words * 2:]
        try:
            target = parse_path(path)
        except (ValueError, IndexError, struct.error, UnicodeDecodeError):
            return bytes([service | 0x80, 0, PATH_SEGMENT, 0])
        if target[0] == "object":
            if path == IDENTITY and service == GET_ATTRIBUTES_ALL:
                return bytes([service | 0x80, 0, OK, 0]) + self.identity_item()[18:-1]
            return bytes([service | 0x80, 0, PATH_DESTINATION, 0])
        _, names, indices = target
        tag = self.tags.get(".".join(names))
        if tag is None:
            return bytes([service | 0x80, 0, PATH_SEGMENT, 0])
        start = indices[0] if indices else 0
        if service in (READ_TAG, READ_FRAGMENTED):
            if len(body) < 2:
                return bytes([service | 0x80, 0, NOT_ENOUGH_DATA, 0])
            count = struct.unpack_from("<H", body)[0]
            offset = struct.unpack_from("<I", body, 2)[0] if service == READ_FRAGMENTED else 0
            if count == 0 or start + count > tag.count:
                return struct.pack("<BBBBH", service | 0x80, 0, GENERAL, 1, EXT_BEYOND_END)
            data = bytes(tag.data[start * tag.size:(start + count) * tag.size])[offset:]
            room = (limit - 8) // tag.size * tag.size
            status = PARTIAL if len(data) > room else OK
            return bytes([service | 0x80, 0, status, 0]) + struct.pack("<H", tag.code) + data[:room]
        if service == WRITE_TAG:
            if len(body) < 4:
                return bytes([service | 0x80, 0, NOT_ENOUGH_DATA, 0])
            code, count = struct.unpack_from("<HH", body)
            if code != tag.code:
                return struct.pack("<BBBBH", service | 0x80, 0, GENERAL, 1, EXT_TYPE_MISMATCH)
            if count == 0 or start + count > tag.count:
                return struct.pack("<BBBBH", service | 0x80, 0, GENERAL, 1, EXT_BEYOND_END)
            data = body[4:]
            if len(data) < count * tag.size:
                return bytes([service | 0x80, 0, NOT_ENOUGH_DATA, 0])
            if len(data) > count * tag.size:
                return bytes([service | 0x80, 0, TOO_MUCH_DATA, 0])
            tag.data[start * tag.size:(start + count) * tag.size] = data
            return bytes([service | 0x80, 0, OK, 0])
        return bytes([service | 0x80, 0, NOT_SUPPORTED, 0])


def frame_size(pending):
    if len(pending) < 24:
        return None
    return 24 + struct.unpack_from("<H", pending, 2)[0]
