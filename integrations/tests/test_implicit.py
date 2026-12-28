"""EtherNet/IP implicit (class 1) I/O: the gateway's adapter against scanners.

The in-tree scanner (eipscan.py) plays the PLC for the behaviour tests. The cross-check runs
the independent `ethernetip` scanner (MIT, installed only in the throwaway cross-check
environment, which MODU_EXTRA_PATH adds) against the adapter; that library always uses TCP
44818 and UDP 2222, so the adapter listens on the loopback address 127.0.0.2 for it.
The whole-line fault matrix for this mode is in test_faults.py (mode ethernet-ip-io).
"""
import asyncio
import os
import socket
import struct
import threading
import time

import pytest

from eipscan import ForwardOpenError, Scanner, connection_path
from enip_io import (BAD_APPLICATION_PATH, BAD_CONFIG_PATH, BAD_OT_SIZE, BAD_TO_SIZE, BAD_TO_TYPE, BAD_TRANSPORT,
                     ITEM_SEQUENCED_ADDRESS, KEY_MISMATCH, OT_SIZE, OWNERSHIP_CONFLICT, RPI_NOT_SUPPORTED, TO_SIZE,
                     Adapter)
from enip import ITEM_CONNECTED_DATA, cpf

STATUS = [7, 0, 1, 42, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 2, 11, 11]


def words(part, beat):
    """A whole command block around two words of its own."""
    return part, beat, 1, 1, 1, 1, 1, 0, 1


async def until(predicate, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        await asyncio.sleep(.005)
    return False


async def adapter_and_scanner(**scanner_kw):
    adapter = await Adapter("127.0.0.1", 0, 0).start()
    scanner = Scanner("127.0.0.1", adapter.port, ("127.0.0.1", adapter.io_port), **scanner_kw)
    return adapter, scanner


async def read_or_error(adapter):
    try:
        return await adapter.read()
    except ConnectionError as error:
        return str(error)


def test_command_and_status_travel_cyclically():
    async def body():
        adapter, scanner = await adapter_and_scanner()
        try:
            assert await read_or_error(adapter) == "no I/O connection from the PLC"
            await scanner.open()
            scanner.command = words(1234, 7)
            assert await until(lambda: adapter.connection and adapter.connection.command == words(1234, 7))
            assert await adapter.read() == list(words(1234, 7))
            await adapter.write(STATUS)
            assert await until(lambda: scanner.status == STATUS)
            produced = adapter.counts["produced"]
            await asyncio.sleep(.2)
            # Cyclic at the 10 ms RPI in both directions, whether or not anything changed.
            assert adapter.counts["produced"] - produced >= 10
            assert scanner.counts["consumed"] >= 10 and adapter.counts["accepted"] >= 10
            await scanner.close()
            assert adapter.connection is None and adapter.counts["closes"] == 1
            assert await read_or_error(adapter) == "no I/O connection from the PLC"
        finally:
            await scanner.close()
            await adapter.stop()

    asyncio.run(body())


def test_idle_header_and_silence_make_the_command_unusable():
    async def body():
        adapter, scanner = await adapter_and_scanner(rpi=.01, multiplier=2)  # timeout 160 ms
        try:
            await scanner.open()
            scanner.command = words(5, 1)
            assert await until(lambda: adapter.connection.command == words(5, 1))
            scanner.run = False
            assert await until(lambda: not adapter.connection.run)
            assert await read_or_error(adapter) == "PLC output connection is in idle"
            scanner.run = True
            assert await until(lambda: adapter.connection.run)
            scanner.producer.cancel()          # the PLC stops sending
            produced = adapter.counts["produced"]
            await asyncio.sleep(.3)
            assert await read_or_error(adapter) in ("I/O connection timed out", "no I/O connection from the PLC")
            assert adapter.counts["timeouts"] == 1
            # Production stopped with the connection, so the PLC's input faults too.
            stopped_at = adapter.counts["produced"]
            await asyncio.sleep(.1)
            assert adapter.counts["produced"] == stopped_at and stopped_at - produced < 25
            assert scanner.timed_out()
        finally:
            await scanner.close(forward_close=False)
            await adapter.stop()

    asyncio.run(body())


def test_old_duplicated_and_foreign_datagrams_never_move_the_command():
    async def body():
        adapter, scanner = await adapter_and_scanner(rpi=.05)
        try:
            await scanner.open()
            scanner.command = words(9, 3)
            assert await until(lambda: adapter.connection.command == words(9, 3))
            connection = adapter.connection
            last = connection.last_sequence

            def datagram(sequence, command, connection_id=None):
                data = struct.pack("<HI9H", sequence & 0xFFFF, 1, *command)
                return cpf([(ITEM_SEQUENCED_ADDRESS, struct.pack("<II", connection_id or connection.ot_id,
                                                                  sequence % (1 << 32))),
                            (ITEM_CONNECTED_DATA, data)])

            # Same and older sequence numbers (a duplicate, a reordered straggler) are ignored.
            scanner.udp.sendto(datagram(last, words(1, 1)), ("127.0.0.1", adapter.io_port))
            scanner.udp.sendto(datagram(last - 5, words(2, 2)), ("127.0.0.1", adapter.io_port))
            # Another host, or a wrong connection id, is ignored.
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as other:
                other.bind(("127.0.0.2", 0))
                other.sendto(datagram(last + 1000, words(3, 3)), ("127.0.0.1", adapter.io_port))
            scanner.udp.sendto(datagram(last + 1000, words(4, 4), connection_id=connection.ot_id ^ 1),
                               ("127.0.0.1", adapter.io_port))
            await asyncio.sleep(.02)
            assert connection.command == words(9, 3)
            assert adapter.counts["stale"] >= 2 and adapter.counts["foreign"] >= 2
            # Across the 32-bit wrap a newer number is still newer.
            connection.last_sequence = 0xFFFFFFF0
            scanner.ot_sequence = 0xFFFFFFF8
            scanner.command = words(10, 4)
            assert await until(lambda: connection.command == words(10, 4) and connection.last_sequence < 100)
        finally:
            await scanner.close()
            await adapter.stop()

    asyncio.run(body())


@pytest.mark.parametrize("change, extended", [
    ({"path": connection_path(output=149)}, BAD_APPLICATION_PATH),
    ({"path": connection_path(input_=101)}, BAD_APPLICATION_PATH),
    ({"path": connection_path(config=152)}, BAD_CONFIG_PATH),
    ({"ot_size": OT_SIZE + 2}, BAD_OT_SIZE),
    ({"to_size": TO_SIZE - 2}, BAD_TO_SIZE),
    ({"to_type": 1}, BAD_TO_TYPE),                        # multicast input
    ({"transport": 0x03}, BAD_TRANSPORT),                 # class 3
    ({"transport": 0x11}, BAD_TRANSPORT),                 # change of state
    ({"rpi": .0005}, RPI_NOT_SUPPORTED),
    ({"path": connection_path(key=(1, 0x0C, 2, 1, 1))}, KEY_MISMATCH),
], ids=["output-point", "input-point", "config", "ot-size", "to-size", "multicast", "class3", "cos", "rpi", "key"])
def test_forward_open_refusals(change, extended):
    async def body():
        adapter, scanner = await adapter_and_scanner(**change)
        try:
            with pytest.raises(ForwardOpenError) as refused:
                await scanner.open()
            assert (refused.value.general, refused.value.extended) == (0x01, extended)
            assert adapter.connection is None
        finally:
            await scanner.close(forward_close=False)
            await adapter.stop()

    asyncio.run(body())


def test_a_second_owner_is_refused_while_the_first_is_alive_and_the_owner_may_reopen():
    async def body():
        adapter, first = await adapter_and_scanner(rpi=.01, multiplier=2)
        second = Scanner("127.0.0.1", adapter.port, ("127.0.0.1", adapter.io_port), originator_serial=0x0BAD0001)
        again = Scanner("127.0.0.1", adapter.port, ("127.0.0.1", adapter.io_port))  # same originator as first
        try:
            await first.open()
            first.command = words(1, 1)
            assert await until(lambda: adapter.connection.command == words(1, 1))
            with pytest.raises(ForwardOpenError) as refused:
                await second.open()
            assert refused.value.extended == OWNERSHIP_CONFLICT
            # The same controller reopening (after it lost its input) replaces its old connection.
            first.producer.cancel()
            await again.open()
            again.command = words(2, 2)
            assert await until(lambda: adapter.connection.command == words(2, 2))
            await second.close(forward_close=False)
            # Once the owner goes silent past its timeout, another originator may connect.
            again.producer.cancel()
            await asyncio.sleep(again.timeout + .1)
            await second.open()
            second.command = words(3, 3)
            assert await until(lambda: adapter.connection.command == words(3, 3))
        finally:
            for scanner in (first, second, again):
                await scanner.close(forward_close=False)
            await adapter.stop()

    asyncio.run(body())


# --------------------------------------------------------------------------- independent scanner

class Background:
    def __enter__(self):
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.thread.start()
        return self

    def run(self, coroutine, timeout=10):
        return asyncio.run_coroutine_threadsafe(coroutine, self.loop).result(timeout)

    def __exit__(self, *exc):
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(5)
        self.loop.close()


def bits_from(data):
    return [bool(byte >> bit & 1) for byte in data for bit in range(8)]


def bytes_from(bits):
    return bytes(sum(1 << i for i, on in enumerate(bits[n:n + 8]) if on) for n in range(0, len(bits), 8))


def test_independent_scanner_ethernetip_opens_and_exchanges_cyclic_io():
    ethernetip = pytest.importorskip("ethernetip", reason="the cross-check environment is not on the path")
    with Background() as loop:
        adapter = loop.run(Adapter("127.0.0.2", 44818, 2222).start())
        eip = ethernetip.EtherNetIP("127.0.0.2")
        conn = eip.explicit_conn("127.0.0.2")
        try:
            assert conn.registerSession() == 0
            inputs = eip.registerAssembly(ethernetip.EtherNetIP.ENIP_IO_TYPE_INPUT, TO_SIZE - 2, 100, conn)
            outputs = eip.registerAssembly(ethernetip.EtherNetIP.ENIP_IO_TYPE_OUTPUT, OT_SIZE - 6, 150, conn)
            eip.startIO(udp_port=0)
            # Wrong connection point first: the library reports the extended status it got back.
            assert conn.sendFwdOpenReq(100, 149, 151, torpi=10, otrpi=10, multiplier=4,
                                       originator_udp_port=eip.originator_udp_port) == BAD_APPLICATION_PATH
            assert conn.sendFwdOpenReq(100, 150, 151, torpi=10, otrpi=10, multiplier=4,
                                       originator_udp_port=eip.originator_udp_port) == 0
            assert (adapter.connection.ot_id, adapter.connection.to_id) == (conn.otconnid, conn.toconnid)
            outputs[:] = bits_from(struct.pack("<9H", *words(4321, 9)))
            conn.produce()
            end = time.monotonic() + 5
            while time.monotonic() < end and (adapter.connection.command != words(4321, 9)):
                time.sleep(.01)
            assert loop.run(adapter.read()) == list(words(4321, 9))
            assert adapter.connection.run
            loop.run(adapter.write(STATUS))
            end = time.monotonic() + 5
            while time.monotonic() < end and bytes_from(inputs) != struct.pack("<18H", *STATUS):
                time.sleep(.01)
            assert bytes_from(inputs) == struct.pack("<18H", *STATUS)
            conn.stopProduce()
            assert conn.sendFwdCloseReq(100, 150, 151) == 0
            assert adapter.connection is None and adapter.counts["closes"] == 1
        finally:
            conn.stopProduce()
            eip.stopIO()
            loop.run(adapter.stop())
