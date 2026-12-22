"""Open a gateway link to a MELSEC, XGT or Logix PLC, and run loopback simulators of them.

In all three families the PLC is the TCP server and the gateway connects to it. The PLC
owns seven command words (line_platform.COMMAND_WORDS); the gateway owns eighteen status words
at a separate address and never writes the command words. Implicit EtherNet/IP I/O is
in enip_io.py; this module covers explicit messaging only.
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

import enip
import melsec
import xgt
from line_platform import COMMAND_WORDS, STATUS_WORDS

MODES = ("melsec-3e", "melsec-3e-ascii", "xgt-fenet", "ethernet-ip")
DEFAULTS = {
    "melsec-3e": {"port": 5000, "command": "D100", "status": "D107"},
    "melsec-3e-ascii": {"port": 5000, "command": "D100", "status": "D107"},
    "xgt-fenet": {"port": 2004, "command": "%DB200", "status": "%DB214"},
    "ethernet-ip": {"port": 44818, "command": "ModuCommand", "status": "ModuStatus", "route": "1,0"},
}


def shared_words(mode, command=None, status=None):
    """The command and the status area share a word: the gateway would write over the PLC's command."""
    first, second = command or DEFAULTS[mode]["command"], status or DEFAULTS[mode]["status"]
    if mode == "ethernet-ip":
        return first.lower() == second.lower()

    def area(address, words):
        if mode == "xgt-fenet":
            device, _, start = xgt.parse_address(address)
            return device, start, start + 2 * words
        device, start = melsec.parse_device(address)
        # R shows a window of the same file registers as ZR. A bit device holds 16 points per word.
        return "R" if device == "ZR" else device, start, start + words * (16 if melsec.DEVICES[device][3] else 1)

    (device, start, end), (other, begin, stop) = area(first, COMMAND_WORDS), area(second, STATUS_WORDS)
    return device == other and start < stop and begin < end


@asynccontextmanager
async def open_family(mode, host, port, *, command=None, status=None, route=None, timeout=2.0):
    defaults = DEFAULTS[mode]
    command = command or defaults["command"]
    status = status or defaults["status"]
    async with asyncio.timeout(timeout):
        reader, writer = await asyncio.open_connection(host, port)
    link = None
    try:
        if mode.startswith("melsec"):
            link = melsec.McLink(reader, writer, binary=mode == "melsec-3e", command=command, status=status,
                                 timeout=timeout)
        elif mode == "xgt-fenet":
            link = xgt.XgtLink(reader, writer, command=command, status=status, timeout=timeout)
        elif mode == "ethernet-ip":
            link = enip.EipLink(reader, writer, command=command, status=status,
                                route=defaults["route"] if route is None else route, timeout=timeout)
            await link.register()
        else:
            raise ValueError("unknown PLC family")
        yield link
    finally:
        if isinstance(link, enip.EipLink):
            try:
                await asyncio.wait_for(link.unregister(), .5)
            except Exception:
                pass
        writer.close()
        try:
            await asyncio.wait_for(writer.wait_closed(), 1)
        except Exception:
            pass


class FamilyServer:
    """A loopback PLC that speaks one family. Tests play the ladder through command() and status()."""

    def __init__(self, mode, host="127.0.0.1", port=0, *, command=None, status=None, slot=0):
        self.mode, self.host, self._port = mode, host, port
        defaults = DEFAULTS[mode]
        self.command_address = command or defaults["command"]
        self.status_address = status or defaults["status"]
        if mode.startswith("melsec"):
            self.plc = melsec.McPlc()
        elif mode == "xgt-fenet":
            self.plc = xgt.XgtPlc()
        else:
            self.plc = enip.LogixPlc(slot=slot)
        self._server = None
        self.clients = 0
        self.writers = set()

    @property
    def port(self):
        return self._server.sockets[0].getsockname()[1]

    async def start(self):
        self._server = await asyncio.start_server(self._client, self.host, self._port)
        self._port = self.port
        return self

    async def stop(self):
        """Power off: close the listener and every open connection."""
        self._server.close()
        for writer in list(self.writers):
            writer.transport.abort()
        await self._server.wait_closed()

    def _area(self, address, count):
        if self.mode.startswith("melsec"):
            name, number = melsec.parse_device(address)
            return ("mc", name, number, count)
        if self.mode == "xgt-fenet":
            device, _, offset = xgt.parse_address(address)
            return ("xgt", device, offset, count)
        return ("eip", address, 0, count)

    def _get(self, area):
        kind, name, number, count = area
        if kind == "mc":
            return self.plc.words(name, number, count)
        if kind == "xgt":
            return self.plc.words(name, number, count)
        return self.plc.words(name)[:count]

    def _set(self, area, values):
        kind, name, number, _ = area
        if kind == "eip":
            self.plc.set_words(name, values)
        else:
            self.plc.set_words(name, number, values)

    def command(self, *words):
        self._set(self._area(self.command_address, len(words)), list(words))

    def commands(self):
        return list(self._get(self._area(self.command_address, COMMAND_WORDS)))

    def status(self):
        return list(self._get(self._area(self.status_address, STATUS_WORDS)))

    def _size(self, pending):
        if self.mode.startswith("melsec"):
            return melsec.frame_size(pending, response_side=False)
        if self.mode == "xgt-fenet":
            return xgt.frame_size(pending)
        return enip.frame_size(pending)

    async def _client(self, reader, writer):
        self.clients += 1
        self.writers.add(writer)
        state = self.plc.session_state() if isinstance(self.plc, enip.LogixPlc) else None
        pending = b""
        try:
            while True:
                chunk = await reader.read(4096)
                if not chunk:
                    break
                pending += chunk
                while True:
                    size = self._size(pending)
                    if size is None or len(pending) < size:
                        break
                    frame, pending = pending[:size], pending[size:]
                    reply = self.plc.handle(frame, state) if state is not None else self.plc.handle(frame)
                    if reply:
                        writer.write(reply)
                        await writer.drain()
        except (ConnectionError, ValueError):
            pass
        finally:
            self.writers.discard(writer)
            writer.close()
