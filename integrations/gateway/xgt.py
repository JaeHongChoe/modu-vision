"""LS ELECTRIC XGT FEnet dedicated protocol (TCP 2004), individual and continuous access.

Application header, twenty bytes: company id ``LSIS-XGT``, reserved word, PLC info word,
CPU info byte, source of frame (0x33 client to server, 0x11 server to client), invoke id,
instruction length, FEnet position and a checksum byte that is the sum of the nineteen
bytes before it. The instruction follows: command (0x54 read, 0x58 write; the reply adds
one), data type (0x00 bit, 0x01 byte, 0x02 word, 0x03 double word, 0x04 long word,
0x14 continuous bytes), a reserved word, then an error status word in a reply or a block
count in a request. All numbers are little endian. A reply with a non-zero error status
carries the error code in the word that otherwise holds the block count.

The invoke id is echoed by the PLC. The gateway checks it, and a timeout closes the
connection, so a late reply cannot be taken as the answer to a later request.
"""
from __future__ import annotations

import asyncio
import re
import struct

from line_platform import COMMAND_WORDS

COMPANY = b"LSIS-XGT"
SOURCE_CLIENT = 0x33
SOURCE_SERVER = 0x11
READ, READ_ACK, WRITE, WRITE_ACK = 0x54, 0x55, 0x58, 0x59
BIT, BYTE, WORD, DWORD, LWORD, CONTINUOUS = 0x00, 0x01, 0x02, 0x03, 0x04, 0x14
TYPE_LETTER = {"X": BIT, "B": BYTE, "W": WORD, "D": DWORD, "L": LWORD}
TYPE_SIZE = {BYTE: 1, WORD: 2, DWORD: 4, LWORD: 8}
MAX_BLOCKS = 16
MAX_CONTINUOUS = 1400
MAX_NAME = 16

# NAK codes of the FEnet server table (XGL-EFMTB manual V3.62, section 9.3). The PLC puts
# a non-zero error status (0xFFFF) where an answer would hold 0, then this code.
ERR_BLOCKS = 0x0001       # more than 16 blocks in an individual read or write
ERR_TYPE = 0x0002         # data type other than X, B, W, D, L
ERR_DEVICE = 0x0003       # device not in service on this CPU
ERR_RANGE = 0x0004        # address beyond the device area
ERR_SIZE = 0x0005         # more than 1400 bytes in one block
ERR_TOTAL = 0x0006        # more than 1400 bytes in total
ERR_HEADER = 0x0075       # company id at the head of the frame is invalid
ERR_LENGTH = 0x0076       # length in the frame header is invalid
ERR_CHECKSUM = 0x0077     # header checksum is invalid
ERR_COMMAND = 0x0078      # command not provided by the dedicated service
ERR_FORMAT = ERR_LENGTH   # the manual has no code for a malformed body; the length check catches it


class XgtError(ConnectionError):
    def __init__(self, code):
        super().__init__(f"XGT error code 0x{code:04X}")
        self.code = code


class XgtFrameError(ConnectionError):
    pass


def parse_address(text):
    """%MB100 -> ("M", BYTE, 100). Bit numbers address single bits, others whole units."""
    match = re.fullmatch(r"%([A-Z])([XBWDL])(\d+)", text.strip().upper())
    if not match:
        raise ValueError(f"unsupported XGT address {text!r}")
    device, letter, number = match.groups()
    return device, TYPE_LETTER[letter], int(number)


def header(invoke, length, *, source=SOURCE_CLIENT, plc_info=0, cpu_info=0xA0):
    head = COMPANY + struct.pack("<HHBBHHB", 0, plc_info, cpu_info, source, invoke & 0xFFFF, length, 0)
    return head + bytes([sum(head) & 0xFF])


def frame(invoke, instruction, **kw):
    return header(invoke, len(instruction), **kw) + instruction


def _block(name):
    raw = name.encode("ascii")
    if len(raw) > MAX_NAME:
        raise ValueError("XGT variable name too long")
    return struct.pack("<H", len(raw)) + raw


def continuous_read(invoke, name, count):
    if not 1 <= count <= MAX_CONTINUOUS:
        raise ValueError("XGT continuous size")
    return frame(invoke, struct.pack("<HHHH", READ, CONTINUOUS, 0, 1) + _block(name) + struct.pack("<H", count))


def continuous_write(invoke, name, data):
    if not 1 <= len(data) <= MAX_CONTINUOUS:
        raise ValueError("XGT continuous size")
    return frame(invoke, struct.pack("<HHHH", WRITE, CONTINUOUS, 0, 1) + _block(name)
                 + struct.pack("<H", len(data)) + bytes(data))


def individual_read(invoke, names):
    kinds = {parse_address(n)[1] for n in names}
    if not 1 <= len(names) <= MAX_BLOCKS or len(kinds) != 1:
        raise ValueError("XGT individual read needs 1 to 16 names of one type")
    return frame(invoke, struct.pack("<HHHH", READ, kinds.pop(), 0, len(names)) + b"".join(_block(n) for n in names))


def individual_write(invoke, names, values):
    kinds = {parse_address(n)[1] for n in names}
    if not 1 <= len(names) <= MAX_BLOCKS or len(kinds) != 1 or len(values) != len(names):
        raise ValueError("XGT individual write needs 1 to 16 names of one type")
    kind = kinds.pop()
    size = TYPE_SIZE.get(kind, 1)
    data = b"".join(struct.pack("<H", size) + int(v).to_bytes(size, "little") for v in values)
    return frame(invoke, struct.pack("<HHHH", WRITE, kind, 0, len(names)) + b"".join(_block(n) for n in names) + data)


def reply(invoke, command, kind, blocks=(), *, error=None, plc_info=0x0100):
    """Server reply. blocks is a list of byte strings; error is an error code."""
    if error is not None:
        body = struct.pack("<HHHHH", command, kind, 0, 0xFFFF, error)
    elif command == READ_ACK:
        body = struct.pack("<HHHHH", command, kind, 0, 0, len(blocks)) + b"".join(
            struct.pack("<H", len(b)) + b for b in blocks)
    else:
        body = struct.pack("<HHHHH", command, kind, 0, 0, len(blocks))
    return frame(invoke, body, source=SOURCE_SERVER, plc_info=plc_info)


def frame_size(pending):
    if len(pending) < 20:
        return None
    return 20 + struct.unpack_from("<H", pending, 16)[0]


async def receive(reader, timeout):
    async with asyncio.timeout(timeout):
        head = await reader.readexactly(20)
        if head[:8] != COMPANY or head[13] != SOURCE_SERVER or sum(head[:19]) & 0xFF != head[19]:
            raise XgtFrameError("XGT reply header")
        length = struct.unpack_from("<H", head, 16)[0]
        if not 10 <= length <= 2048:
            raise XgtFrameError("XGT reply length")
        body = await reader.readexactly(length)
    return struct.unpack_from("<H", head, 14)[0], body


def parse_reply(body, *, command, kind, invoke, expected_invoke, blocks):
    got_command, got_kind, _, status, count = struct.unpack_from("<HHHHH", body)
    if invoke != expected_invoke or got_command != command or got_kind != kind:
        raise XgtFrameError("XGT reply does not answer this request")
    if status != 0:
        raise XgtError(count)
    if count != blocks:
        raise XgtFrameError("XGT block count")
    data, offset = [], 10
    if command == READ_ACK:
        for _ in range(count):
            size = struct.unpack_from("<H", body, offset)[0]
            data.append(bytes(body[offset + 2:offset + 2 + size]))
            if len(data[-1]) != size:
                raise XgtFrameError("XGT truncated block")
            offset += 2 + size
    if offset != len(body):
        raise XgtFrameError("XGT reply has trailing bytes")
    return data


class XgtLink:
    """Gateway side: continuous byte reads of the command area and writes of the status area."""

    def __init__(self, reader, writer, *, command, status, timeout=2.0):
        self.reader, self.writer, self.timeout = reader, writer, timeout
        for name in (command, status):
            if parse_address(name)[1] != BYTE:
                raise ValueError("XGT continuous access needs a byte address such as %DB200 or %MB0")
        self.command, self.status = command.upper(), status.upper()
        self.invoke = 0

    async def _exchange(self, request, command, kind, blocks):
        self.invoke = (self.invoke + 1) & 0xFFFF
        token = self.invoke
        self.writer.write(request(token))
        await self.writer.drain()
        invoke, body = await receive(self.reader, self.timeout)
        return parse_reply(body, command=command, kind=kind, invoke=invoke, expected_invoke=token, blocks=blocks)

    async def read(self):
        (data,) = await self._exchange(lambda t: continuous_read(t, self.command, 2 * COMMAND_WORDS),
                                       READ_ACK, CONTINUOUS, 1)
        if len(data) != 2 * COMMAND_WORDS:
            raise XgtFrameError("XGT command size")
        return list(struct.unpack(f"<{COMMAND_WORDS}H", data))

    async def write(self, words):
        data = struct.pack(f"<{len(words)}H", *words)
        await self._exchange(lambda t: continuous_write(t, self.status, data), WRITE_ACK, CONTINUOUS, 1)


class XgtPlc:
    """Simulated XGK-style device memory. Each device area is a byte array; %MX counts bits."""

    SIZES = {"M": 4096, "D": 65536, "P": 4096, "K": 4096, "L": 4096, "N": 16384, "R": 65536, "U": 4096}

    def __init__(self):
        self.memory = {name: bytearray(size) for name, size in self.SIZES.items()}
        self.requests = 0

    def words(self, device, byte_offset, count):
        return list(struct.unpack_from(f"<{count}H", self.memory[device], byte_offset))

    def set_words(self, device, byte_offset, values):
        struct.pack_into(f"<{len(values)}H", self.memory[device], byte_offset, *values)

    def handle(self, request):
        self.requests += 1
        invoke = struct.unpack_from("<H", request, 14)[0]
        if request[:8] != COMPANY or request[13] != SOURCE_CLIENT:
            return reply(invoke, READ_ACK, 0, error=ERR_HEADER)
        if sum(request[:19]) & 0xFF != request[19]:
            return reply(invoke, READ_ACK, 0, error=ERR_CHECKSUM)
        body = request[20:]
        try:
            command, kind, _, blocks = struct.unpack_from("<HHHH", body)
        except struct.error:
            return reply(invoke, READ_ACK, 0, error=ERR_FORMAT)
        ack = {READ: READ_ACK, WRITE: WRITE_ACK}.get(command)
        if ack is None:
            return reply(invoke, command + 1 & 0xFFFF, kind, error=ERR_COMMAND)
        try:
            names, offset = [], 8
            for _ in range(blocks):
                size = struct.unpack_from("<H", body, offset)[0]
                names.append(body[offset + 2:offset + 2 + size].decode("ascii"))
                offset += 2 + size
            parsed = [parse_address(n) for n in names]
        except (ValueError, struct.error, UnicodeDecodeError):
            return reply(invoke, ack, kind, error=ERR_FORMAT)
        if kind == CONTINUOUS:
            if blocks != 1:
                return reply(invoke, ack, kind, error=ERR_BLOCKS)
            device, letter_kind, start = parsed[0]
            if letter_kind != BYTE:
                return reply(invoke, ack, kind, error=ERR_TYPE)
            if device not in self.memory:
                return reply(invoke, ack, kind, error=ERR_DEVICE)
            count = struct.unpack_from("<H", body, offset)[0]
            if not 1 <= count <= MAX_CONTINUOUS:
                return reply(invoke, ack, kind, error=ERR_SIZE)
            area = self.memory[device]
            if start + count > len(area):
                return reply(invoke, ack, kind, error=ERR_RANGE)
            if command == READ:
                return reply(invoke, ack, kind, [bytes(area[start:start + count])])
            data = body[offset + 2:offset + 2 + count]
            if len(data) != count or offset + 2 + count != len(body):
                return reply(invoke, ack, kind, error=ERR_FORMAT)
            area[start:start + count] = data
            return reply(invoke, ack, kind, [b""])
        if not 1 <= blocks <= MAX_BLOCKS:
            return reply(invoke, ack, kind, error=ERR_BLOCKS)
        if kind not in (BIT, BYTE, WORD, DWORD, LWORD) or any(p[1] != kind for p in parsed):
            return reply(invoke, ack, kind, error=ERR_TYPE)
        out = []
        for index, (device, _, number) in enumerate(parsed):
            if device not in self.memory:
                return reply(invoke, ack, kind, error=ERR_DEVICE)
            area = self.memory[device]
            if kind == BIT:
                byte, bit = divmod(number, 8)
                if byte >= len(area):
                    return reply(invoke, ack, kind, error=ERR_RANGE)
            else:
                size = TYPE_SIZE[kind]
                start = number * size
                if start + size > len(area):
                    return reply(invoke, ack, kind, error=ERR_RANGE)
            if command == READ:
                out.append(bytes([(area[byte] >> bit) & 1]) if kind == BIT else bytes(area[start:start + size]))
                continue
            size_field = struct.unpack_from("<H", body, offset)[0]
            value = body[offset + 2:offset + 2 + size_field]
            offset += 2 + size_field
            if len(value) != size_field or size_field != (1 if kind == BIT else TYPE_SIZE[kind]):
                return reply(invoke, ack, kind, error=ERR_FORMAT)
            if kind == BIT:
                if value[0] not in (0, 1):
                    return reply(invoke, ack, kind, error=ERR_FORMAT)
                area[byte] = (area[byte] & ~(1 << bit)) | (value[0] << bit)
            else:
                area[start:start + size] = value
            out.append(b"")
        if command == READ:
            return reply(invoke, ack, kind, out)
        return reply(invoke, ack, kind, out)
