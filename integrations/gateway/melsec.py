"""MELSEC MC protocol, 3E frame, binary and ASCII codes (Q/L-compatible device numbering).

Layout follows the MELSEC Communication Protocol Reference Manual (SH-080008):
request subheader 5000, network, PC, request destination module I/O 03FF and
station, a request data length, the monitoring timer, command, subcommand, device
and points. Binary fields are little endian. ASCII fields are upper-case hexadecimal
text, most significant digit first. A decimal device (D, M, R, ZR, L) carries a decimal
number in ASCII; a hexadecimal device (X, Y, B, W) carries a hexadecimal number.

The 3E frame has no serial number, so a reply is matched to its request only by
strict alternation: one request is outstanding at a time and any timeout closes the
connection, so a late reply can never be read as the answer to a later request.
"""
from __future__ import annotations

import asyncio
import re
import struct

from line_platform import COMMAND_WORDS

SUBHEADER_REQUEST = 0x5000
SUBHEADER_RESPONSE = 0xD000
READ = 0x0401
WRITE = 0x1401
WORD_UNITS = 0x0000
BIT_UNITS = 0x0001
MAX_WORD_POINTS = 960
MAX_BIT_POINTS = {True: 7168, False: 3584}  # binary, ASCII

# name: (binary code, ASCII code, number base, bit device)
DEVICES = {
    "X": (0x9C, "X*", 16, True),
    "Y": (0x9D, "Y*", 16, True),
    "M": (0x90, "M*", 10, True),
    "L": (0x92, "L*", 10, True),
    "B": (0xA0, "B*", 16, True),
    "D": (0xA8, "D*", 10, False),
    "W": (0xB4, "W*", 16, False),
    "R": (0xAF, "R*", 10, False),
    "ZR": (0xB0, "ZR", 10, False),
}
BY_BINARY = {code: name for name, (code, _, _, _) in DEVICES.items()}
BY_ASCII = {text: name for name, (_, text, _, _) in DEVICES.items()}

# End codes used by the simulator and named in the manual page. 0 is normal completion.
END_POINTS = 0xC051      # number of read or write points outside the allowable range
END_ADDRESS = 0xC056     # read or write request exceeds the maximum address
END_LENGTH = 0xC058      # request data length does not match the number of data
END_COMMAND = 0xC059     # command or subcommand not supported
END_DEVICE = 0xC05B      # the CPU cannot read or write the specified device
END_CONTENT = 0xC05C     # request content error (for example a bit head not on a word boundary)
END_ASCII = 0xC050       # ASCII text that cannot be converted to binary


class McError(ConnectionError):
    """The PLC answered with an end code other than 0."""

    def __init__(self, end_code):
        super().__init__(f"MC end code 0x{end_code:04X}")
        self.end_code = end_code


class McFrameError(ConnectionError):
    """The reply did not match the request (subheader, route, length or data size)."""


def parse_device(text):
    match = re.fullmatch(r"(ZR|[XYMLBDWR])([0-9A-Fa-f]+)", text.strip().upper())
    if not match:
        raise ValueError(f"unsupported MC device {text!r}")
    name, digits = match.groups()
    base = DEVICES[name][2]
    number = int(digits, base)
    if not 0 <= number <= 0xFFFFFF:
        raise ValueError("MC device number out of range")
    return name, number


def _route(binary):
    if binary:
        return struct.pack("<BBHB", 0x00, 0xFF, 0x03FF, 0x00)
    return b"00FF03FF00"


def _device_field(name, number, binary):
    code, text, base, _ = DEVICES[name]
    if binary:
        return struct.pack("<I", number)[:3] + bytes([code])
    digits = f"{number:06X}" if base == 16 else f"{number:06d}"
    return (text + digits).encode("ascii")


def request(command, subcommand, name, number, points, data=b"", *, binary=True, timer=0x0004):
    """One 3E request frame. data is already encoded for the chosen code."""
    if binary:
        body = (struct.pack("<HHH", timer, command, subcommand) + _device_field(name, number, True)
                + struct.pack("<H", points) + data)
        return struct.pack(">H", SUBHEADER_REQUEST) + _route(True) + struct.pack("<H", len(body)) + body
    body = (f"{timer:04X}{command:04X}{subcommand:04X}".encode("ascii") + _device_field(name, number, False)
            + f"{points:04X}".encode("ascii") + data)
    return b"5000" + _route(False) + f"{len(body):04X}".encode("ascii") + body


def encode_words(values, binary):
    if any(type(v) is not int or not 0 <= v <= 0xFFFF for v in values):
        raise ValueError("MC word out of range")
    if binary:
        return struct.pack("<" + "H" * len(values), *values)
    return "".join(f"{v:04X}" for v in values).encode("ascii")


def decode_words(data, count, binary):
    if binary:
        if len(data) != count * 2:
            raise McFrameError("MC word data size")
        return list(struct.unpack("<" + "H" * count, data))
    if len(data) != count * 4:
        raise McFrameError("MC word data size")
    try:
        return [int(data[i:i + 4], 16) for i in range(0, count * 4, 4)]
    except ValueError as exc:
        raise McFrameError("MC ASCII word") from exc


def encode_bits(values, binary):
    if any(v not in (0, 1) for v in values):
        raise ValueError("MC bit must be 0 or 1")
    if binary:
        # Two points per byte: the first point in the upper nibble, the second in the lower.
        out = bytearray((len(values) + 1) // 2)
        for index, value in enumerate(values):
            out[index // 2] |= value << (4 if index % 2 == 0 else 0)
        return bytes(out)
    return "".join(str(v) for v in values).encode("ascii")


def decode_bits(data, count, binary):
    if binary:
        if len(data) != (count + 1) // 2:
            raise McFrameError("MC bit data size")
        return [(data[i // 2] >> (4 if i % 2 == 0 else 0)) & 1 for i in range(count)]
    if len(data) != count or any(c not in b"01" for c in data):
        raise McFrameError("MC ASCII bit data")
    return [c - 48 for c in data]


def read_words(name, number, count, *, binary=True):
    return request(READ, WORD_UNITS, name, number, count, binary=binary)


def write_words(name, number, values, *, binary=True):
    return request(WRITE, WORD_UNITS, name, number, len(values), encode_words(values, binary), binary=binary)


def read_bits(name, number, count, *, binary=True):
    return request(READ, BIT_UNITS, name, number, count, binary=binary)


def write_bits(name, number, values, *, binary=True):
    return request(WRITE, BIT_UNITS, name, number, len(values), encode_bits(values, binary), binary=binary)


def response(payload=b"", end=0, *, binary=True, error_info=b""):
    if binary:
        body = struct.pack("<H", end) + (error_info if end else payload)
        return struct.pack(">H", SUBHEADER_RESPONSE) + _route(True) + struct.pack("<H", len(body)) + body
    body = f"{end:04X}".encode("ascii") + (error_info if end else payload)
    return b"D000" + _route(False) + f"{len(body):04X}".encode("ascii") + body


def frame_size(pending, *, response_side):
    """Bytes in the first complete frame, or None while it is still arriving."""
    binary = pending[:2] in (b"\x50\x00", b"\xd0\x00")
    if binary:
        if len(pending) < 9:
            return None
        return 9 + struct.unpack_from("<H", pending, 7)[0]
    if len(pending) < 18:
        return None
    try:
        return 18 + int(pending[14:18], 16)
    except ValueError as exc:
        raise McFrameError("MC ASCII length") from exc


async def receive(reader, binary, timeout):
    """Read exactly one reply, assembling it from as many TCP segments as it takes."""
    async with asyncio.timeout(timeout):
        head = await reader.readexactly(9 if binary else 18)
        if binary:
            if head[:2] != b"\xd0\x00" or head[2:7] != _route(True):
                raise McFrameError("MC reply subheader or route")
            length = struct.unpack_from("<H", head, 7)[0]
        else:
            if head[:4] != b"D000" or head[4:14] != _route(False):
                raise McFrameError("MC ASCII reply subheader or route")
            try:
                length = int(head[14:18], 16)
            except ValueError as exc:
                raise McFrameError("MC ASCII length") from exc
        if length < (2 if binary else 4) or length > 4096:
            raise McFrameError("MC reply length")
        body = await reader.readexactly(length)
    if binary:
        end = struct.unpack_from("<H", body)[0]
        data = body[2:]
    else:
        try:
            end = int(body[:4], 16)
        except ValueError as exc:
            raise McFrameError("MC ASCII end code") from exc
        data = body[4:]
    if end:
        raise McError(end)
    return data


class McLink:
    """The gateway side. Reads the command words, writes the status words elsewhere.

    The gateway never writes the command area: a write to the PLC's own words between a
    read and a write could undo a trigger the PLC set in between.
    """

    def __init__(self, reader, writer, *, binary, command, status, timeout=2.0):
        self.reader, self.writer, self.binary, self.timeout = reader, writer, binary, timeout
        self.command = parse_device(command)
        self.status = parse_device(status)
        for name, number in (self.command, self.status):
            if DEVICES[name][3] and number % 16:
                raise ValueError("a bit device used as words must start on a multiple of 16")

    async def _exchange(self, frame):
        self.writer.write(frame)
        await self.writer.drain()
        return await receive(self.reader, self.binary, self.timeout)

    async def read(self):
        name, number = self.command
        data = await self._exchange(read_words(name, number, COMMAND_WORDS, binary=self.binary))
        return decode_words(data, COMMAND_WORDS, self.binary)

    async def write(self, frame):
        name, number = self.status
        data = await self._exchange(write_words(name, number, list(frame), binary=self.binary))
        if data:
            raise McFrameError("MC write reply carries data")


class McPlc:
    """Simulated device memory of a Q/L CPU with a built-in Ethernet port (MC protocol server).

    Word devices hold 16-bit words. Bit devices hold one bit per point and can also be read
    in word units, sixteen points per word, lowest point in bit 0.
    """

    SIZES = {"D": 12288, "W": 8192, "R": 32768, "ZR": 65536, "M": 8192, "L": 8192, "B": 8192, "X": 8192, "Y": 8192}

    def __init__(self):
        self.memory = {name: [0] * size for name, size in self.SIZES.items()}
        self.requests = 0

    # word view of any device, used by the gateway-facing tests
    def words(self, name, number, count):
        if DEVICES[name][3]:
            bits = self.memory[name]
            return [sum(bits[number + i * 16 + b] << b for b in range(16)) for i in range(count)]
        return self.memory[name][number:number + count]

    def set_words(self, name, number, values):
        if DEVICES[name][3]:
            for i, value in enumerate(values):
                for b in range(16):
                    self.memory[name][number + i * 16 + b] = (value >> b) & 1
        else:
            self.memory[name][number:number + len(values)] = list(values)

    def handle(self, frame):
        self.requests += 1
        binary = frame[:2] == b"\x50\x00"
        try:
            if binary:
                body = frame[9:]
                timer, command, sub = struct.unpack_from("<HHH", body)
                number = int.from_bytes(body[6:9], "little")
                code = body[9]
                points = struct.unpack_from("<H", body, 10)[0]
                data = body[12:]
                name = BY_BINARY.get(code)
            else:
                text = frame[18:]
                command, sub = int(text[4:8], 16), int(text[8:12], 16)
                name = BY_ASCII.get(text[12:14].decode("ascii"))
                digits = text[14:20].decode("ascii")
                number = int(digits, DEVICES[name][2]) if name else 0
                points = int(text[20:24], 16)
                data = text[24:]
        except (ValueError, struct.error, IndexError, UnicodeDecodeError):
            return self._error(END_ASCII if not binary else END_LENGTH, frame, binary)
        if command not in (READ, WRITE) or sub not in (WORD_UNITS, BIT_UNITS):
            return self._error(END_COMMAND, frame, binary)
        if name is None:
            return self._error(END_DEVICE, frame, binary)
        is_bit = DEVICES[name][3]
        size = len(self.memory[name])
        if sub == BIT_UNITS:
            if not is_bit:
                return self._error(END_DEVICE, frame, binary)
            if not 1 <= points <= MAX_BIT_POINTS[binary]:
                return self._error(END_POINTS, frame, binary)
            if number + points > size:
                return self._error(END_ADDRESS, frame, binary)
            if command == READ:
                if data:
                    return self._error(END_LENGTH, frame, binary)
                return response(encode_bits(self.memory[name][number:number + points], binary), binary=binary)
            try:
                values = decode_bits(data, points, binary)
            except McFrameError:
                return self._error(END_LENGTH, frame, binary)
            self.memory[name][number:number + points] = values
            return response(b"", binary=binary)
        if not 1 <= points <= MAX_WORD_POINTS:
            return self._error(END_POINTS, frame, binary)
        span = points * 16 if is_bit else points
        if is_bit and number % 16:
            return self._error(END_CONTENT, frame, binary)
        if number + span > size:
            return self._error(END_ADDRESS, frame, binary)
        if command == READ:
            if data:
                return self._error(END_LENGTH, frame, binary)
            return response(encode_words(self.words(name, number, points), binary), binary=binary)
        try:
            values = decode_words(data, points, binary)
        except McFrameError:
            return self._error(END_LENGTH, frame, binary)
        self.set_words(name, number, values)
        return response(b"", binary=binary)

    def _error(self, end, frame, binary):
        # Error information: the request's route, command and subcommand, nine bytes.
        if binary:
            info = frame[2:7] + frame[11:15]
        else:
            info = frame[4:14] + frame[22:30]
        return response(end=end, binary=binary, error_info=info)
