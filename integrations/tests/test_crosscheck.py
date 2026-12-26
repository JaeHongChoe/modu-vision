"""Byte-level agreement with independent open-source implementations, each run as the other side.

- MC 3E: pymcprotocol 0.3.0 (MIT) is the client against our MC simulator, in binary and ASCII.
- XGT FEnet: pyXGTClient 0.0.1 (MIT) is the client against our XGT simulator.
- EtherNet/IP: pylogix 1.1.4 (Apache-2.0) reads and writes Logix tags through a Forward Open
  connection; pycomm3 1.2.16 (MIT) registers a session, reads the identity object and opens a
  connection; libplctag's ab_server (MPL-2.0, built from source) is the controller for our client.

For every operation the independent client performs, the request bytes it sent are compared with
the bytes our gateway client builds for the same operation, so both directions are covered: their
client is answered by our simulator, and our client's frames equal theirs.

The libraries live only in a throwaway environment on the development server (never in the
gateway constraints). These tests skip when that environment is not on PYTHONPATH; the ledger
records the run that had it.
"""
import asyncio
import contextlib
import importlib.util
import os
from pathlib import Path
import struct
import subprocess
import threading
import time

import pytest

import enip
import melsec
import xgt
from families import FamilyServer
from linesim import FaultProxy, free_port


def _have(name):
    return importlib.util.find_spec(name) is not None


class Background:
    """An event loop in a thread, so a blocking independent client can talk to our asyncio simulator."""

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


def record(server):
    """Keep every request frame the simulator received, in order."""
    frames = []
    original = server.plc.handle

    def handle(frame, *state):
        frames.append(bytes(frame))
        return original(frame, *state)

    server.plc.handle = handle
    return frames


@contextlib.contextmanager
def simulator(mode, *, split=None):
    with Background() as background:
        server = background.run(FamilyServer(mode).start())
        frames = record(server)
        proxy = None
        port = server.port
        if split:
            proxy = background.run(FaultProxy(server.port).start())
            proxy.split = split
            port = proxy.port
        try:
            yield server, frames, port, proxy
        finally:
            if proxy is not None:
                background.run(proxy.stop())
            background.run(server.stop())


# --------------------------------------------------------------------------- MC 3E

needs_mc = pytest.mark.skipif(not _have("pymcprotocol"), reason="pymcprotocol is in the cross-check environment only")
MC_CODES = [pytest.param(True, id="binary"), pytest.param(False, id="ascii")]


def mc_client(port, binary):
    from pymcprotocol import Type3E
    client = Type3E()
    if not binary:
        client.setaccessopt(commtype="ascii")
    client.connect("127.0.0.1", port)
    return client


def unsigned(values):
    return [v & 0xFFFF for v in values]


@needs_mc
@pytest.mark.parametrize("binary", MC_CODES)
def test_mc_words_and_bits_agree_with_pymcprotocol(binary):
    mode = "melsec-3e" if binary else "melsec-3e-ascii"
    words = [1, -2, 32767, -32768, 0x1234]
    bits = [1, 0, 1, 1, 0, 0, 0, 1, 1]
    # pymcprotocol writes X, Y, B and W numbers in decimal in ASCII frames (see the test below),
    # so hex devices are exercised with numbers whose decimal and hexadecimal spelling agree.
    hex_word, hex_bit = (("W1A", 0x1A), ("Y1F", 0x1F)) if binary else (("W9", 9), ("Y7", 7))
    with simulator(mode) as (server, frames, port, _):
        client = mc_client(port, binary)
        try:
            client.batchwrite_wordunits("D100", words)
            assert client.batchread_wordunits("D100", 5) == words
            client.batchwrite_wordunits(hex_word[0], [7, 8])
            assert client.batchread_wordunits(hex_word[0], 2) == [7, 8]
            client.batchwrite_bitunits("M10", bits)
            assert client.batchread_bitunits("M10", 9) == bits
            client.batchwrite_bitunits(hex_bit[0], [1, 1, 0])
            assert client.batchread_bitunits(hex_bit[0], 3) == [1, 1, 0]
            client.batchwrite_wordunits("R500", [11, 12, 13])
            assert client.batchread_wordunits("R500", 3) == [11, 12, 13]
        finally:
            client.close()
        memory = server.plc.memory
        assert memory["D"][100:105] == unsigned(words)
        assert memory["W"][hex_word[1]:hex_word[1] + 2] == [7, 8]
        assert memory["M"][10:19] == bits
        assert memory["Y"][hex_bit[1]:hex_bit[1] + 3] == [1, 1, 0]
    ours = [
        melsec.write_words("D", 100, unsigned(words), binary=binary), melsec.read_words("D", 100, 5, binary=binary),
        melsec.write_words("W", hex_word[1], [7, 8], binary=binary), melsec.read_words("W", hex_word[1], 2, binary=binary),
        melsec.write_bits("M", 10, bits, binary=binary), melsec.read_bits("M", 10, 9, binary=binary),
        melsec.write_bits("Y", hex_bit[1], [1, 1, 0], binary=binary), melsec.read_bits("Y", hex_bit[1], 3, binary=binary),
        melsec.write_words("R", 500, [11, 12, 13], binary=binary), melsec.read_words("R", 500, 3, binary=binary),
    ]
    assert frames == ours


@needs_mc
def test_pymcprotocol_spells_ascii_hex_device_numbers_in_decimal():
    """Recorded disagreement, not a bug of ours.

    The MC protocol reference manual gives the head device number of X, Y, B and W in hexadecimal
    in ASCII frames (X1A is "X*00001A"). pymcprotocol 0.3.0 converts the number to decimal
    ("X*000026"). Our client follows the manual. Binary frames agree.
    """
    from pymcprotocol import Type3E
    client = Type3E()
    client.setaccessopt(commtype="ascii")
    assert client._make_devicedata("W1A") == b"W*000026"
    assert melsec._device_field("W", 0x1A, False) == b"W*00001A"
    assert client._make_devicedata("D26") == melsec._device_field("D", 26, False) == b"D*000026"
    binary = Type3E()
    assert binary._make_devicedata("W1A") == melsec._device_field("W", 0x1A, True)


@needs_mc
@pytest.mark.parametrize("binary", MC_CODES)
def test_mc_frame_limits_and_end_codes_reach_pymcprotocol(binary):
    from pymcprotocol.mcprotocolerror import MCProtocolError
    mode = "melsec-3e" if binary else "melsec-3e-ascii"
    bit_limit = melsec.MAX_BIT_POINTS[binary]
    with simulator(mode) as (server, frames, port, _):
        server.plc.memory["D"][0:960] = list(range(960))
        client = mc_client(port, binary)
        try:
            assert client.batchread_wordunits("D0", 960) == list(range(960))
            assert len(client.batchread_bitunits("M0", bit_limit)) == bit_limit
            refused = {}
            for name, call in (
                    ("words over limit", lambda: client.batchread_wordunits("D0", 961)),
                    ("bits over limit", lambda: client.batchread_bitunits("M0", bit_limit + 1)),
                    ("past the last address", lambda: client.batchread_wordunits("D12287", 2)),
                    ("bit units on a word device", lambda: client.batchread_bitunits("D0", 1))):
                with pytest.raises(MCProtocolError) as error:
                    call()
                refused[name] = error.value.errorcode
            # The connection is still usable after every refusal.
            assert client.batchread_wordunits("D5", 1) == [5]
        finally:
            client.close()
    assert refused == {"words over limit": "0xC051", "bits over limit": "0xC051",
                       "past the last address": "0xC056", "bit units on a word device": "0xC05B"}
    assert frames[0] == melsec.read_words("D", 0, 960, binary=binary)
    assert frames[1] == melsec.read_bits("M", 0, bit_limit, binary=binary)


@needs_mc
@pytest.mark.parametrize("binary", MC_CODES)
def test_mc_simulator_assembles_pymcprotocol_requests_split_into_single_bytes(binary):
    """pymcprotocol reads a reply with one recv(), so only its requests are split here.

    Our gateway client's handling of replies split into single bytes is in test_families.py.
    """
    mode = "melsec-3e" if binary else "melsec-3e-ascii"
    with simulator(mode, split="up") as (server, frames, port, proxy):
        client = mc_client(port, binary)
        try:
            client.batchwrite_wordunits("D200", [3, 4, 5])
            assert client.batchread_wordunits("D200", 3) == [3, 4, 5]
        finally:
            client.close()
        assert proxy.counts["split"] >= 2
    assert frames == [melsec.write_words("D", 200, [3, 4, 5], binary=binary), melsec.read_words("D", 200, 3, binary=binary)]


# --------------------------------------------------------------------------- XGT FEnet

needs_xgt = pytest.mark.skipif(not _have("pyXGTClient"), reason="pyXGTClient is in the cross-check environment only")


def xgt_client(port):
    from pyXGTClient.client import XGTClient
    client = XGTClient("127.0.0.1", port, timeout=2, auto_open=False)
    assert client.open()
    return client


@needs_xgt
def test_xgt_continuous_and_individual_access_agree_with_pyxgtclient():
    with simulator("xgt-fenet") as (server, frames, port, _):
        client = xgt_client(port)
        try:
            assert client.writeContinuousData("%DB400", list(range(1, 27))) is True
            assert client.readContinuousData("%DB400", 26) == list(range(1, 27))
            assert client.writeData(["%MW10", "%MW12"], [0x1234, 0xFFFF]) is True
            assert client.readData(["%MW10", "%MW12"]) == [0x1234, 0xFFFF]
            assert client.writeData(["%MX5", "%MX7"], [1, 1]) is True
            assert client.readData(["%MX5", "%MX6", "%MX7"]) == [1, 0, 1]
            assert client.writeData(["%MD20"], [0x89ABCDEF]) is True
            assert client.readData(["%MD20"]) == [0x89ABCDEF]
            assert client.writeData(["%ML4"], [0x0102030405060708]) is True
            assert client.readData(["%ML4"]) == [0x0102030405060708]
            assert client.writeData(["%MB3"], [0xA5]) is True
            assert client.readData(["%MB3"]) == [0xA5]
        finally:
            client.close()
        memory = server.plc.memory
        assert bytes(memory["D"][400:426]) == bytes(range(1, 27))
        assert server.plc.words("D", 400, 2) == [0x0201, 0x0403]   # %DB400 is the low byte of the word
        assert memory["M"][20:22] == b"\x34\x12" and memory["M"][24:26] == b"\xff\xff"
        assert memory["M"][0] & 0b10100000 == 0b10100000
        assert memory["M"][80:84] == bytes.fromhex("efcdab89")
        assert memory["M"][32:40] == bytes.fromhex("0807060504030201")
    # pyXGTClient never advances its invoke id after a success, so every frame carries 0.
    ours = [
        xgt.continuous_write(0, "%DB400", bytes(range(1, 27))), xgt.continuous_read(0, "%DB400", 26),
        xgt.individual_write(0, ["%MW10", "%MW12"], [0x1234, 0xFFFF]), xgt.individual_read(0, ["%MW10", "%MW12"]),
        xgt.individual_write(0, ["%MX5", "%MX7"], [1, 1]), xgt.individual_read(0, ["%MX5", "%MX6", "%MX7"]),
        xgt.individual_write(0, ["%MD20"], [0x89ABCDEF]), xgt.individual_read(0, ["%MD20"]),
        xgt.individual_write(0, ["%ML4"], [0x0102030405060708]), xgt.individual_read(0, ["%ML4"]),
        xgt.individual_write(0, ["%MB3"], [0xA5]), xgt.individual_read(0, ["%MB3"]),
    ]
    assert frames == ours


@needs_xgt
def test_xgt_limits_and_nak_replies_agree_with_pyxgtclient():
    with simulator("xgt-fenet") as (server, frames, port, _):
        server.plc.memory["D"][0:1400] = bytes(i % 251 for i in range(1400))
        client = xgt_client(port)
        try:
            assert client.readContinuousData("%DB0", xgt.MAX_CONTINUOUS) == [i % 251 for i in range(1400)]
            names = [f"%MW{i}" for i in range(xgt.MAX_BLOCKS)]
            assert client.readData(names) == [0] * xgt.MAX_BLOCKS
            # The client refuses what the protocol forbids, at the same limits we enforce.
            with pytest.raises(ValueError):
                client.readContinuousData("%DB0", xgt.MAX_CONTINUOUS + 1)
            with pytest.raises(ValueError):
                client.readData(names + ["%MW16"])
            # Our simulator answers NAK; the client raises and the connection stays usable.
            for bad in (lambda: client.readContinuousData("%ZB0", 2),
                        lambda: client.readContinuousData("%MB4095", 2),
                        lambda: client.readData(["%MW5000"])):
                with pytest.raises(ValueError, match="Nak"):
                    bad()
            assert client.readContinuousData("%DB0", 2) == [0, 1]
        finally:
            client.close()
    # The NAK codes the client saw, replayed on the same request bytes.
    plc = xgt.XgtPlc()
    codes = []
    for request in frames[2:5]:
        body = plc.handle(request)[20:]
        codes.append(struct.unpack_from("<HH", body, 6))
    assert codes == [(0xFFFF, xgt.ERR_DEVICE), (0xFFFF, xgt.ERR_RANGE), (0xFFFF, xgt.ERR_RANGE)]


@needs_xgt
def test_xgt_simulator_assembles_pyxgtclient_requests_split_into_single_bytes():
    with simulator("xgt-fenet", split="up") as (server, frames, port, proxy):
        client = xgt_client(port)
        try:
            assert client.writeContinuousData("%DB200", [1, 0, 7, 0]) is True
            assert client.readContinuousData("%DB200", 4) == [1, 0, 7, 0]
        finally:
            client.close()
        assert proxy.counts["split"] >= 2
        assert server.plc.words("D", 200, 2) == [1, 7]
    assert frames == [xgt.continuous_write(0, "%DB200", bytes([1, 0, 7, 0])), xgt.continuous_read(0, "%DB200", 4)]


# --------------------------------------------------------------------------- EtherNet/IP

needs_pylogix = pytest.mark.skipif(not _have("pylogix"), reason="pylogix is in the cross-check environment only")
needs_pycomm3 = pytest.mark.skipif(not _have("pycomm3"), reason="pycomm3 is in the cross-check environment only")


def cip_requests(frames):
    """The CIP message routed to the controller in every SendRRData or SendUnitData frame."""
    out = []
    for frame in frames:
        command = struct.unpack_from("<H", frame)[0]
        if command not in (enip.SEND_RR, enip.SEND_UNIT):
            continue
        items = enip.parse_cpf(frame[24 + 6:])
        data = items[1][1]
        if command == enip.SEND_UNIT:
            data = data[2:]          # connected data starts with the sequence count
        elif data[0] == 0x52 and data[2:6] == enip.CONNECTION_MANAGER:
            size = struct.unpack_from("<H", data, 8)[0]
            data = data[10:10 + size]
        out.append(data)
    return out


# One whole command and one whole status block, with a different value in every word (handshake.py).
COMMAND = [41, 7, 3, 12, 1, 25, 25]
STATUS = [41, 0, 3, 9, 0, 1, 2, 3, 4, 5, 6, 7, 8, 13, 14, 2, 26, 26]


@needs_pylogix
def test_pylogix_reads_and_writes_the_line_tags_over_a_connection():
    from pylogix import PLC
    with simulator("ethernet-ip") as (server, frames, port, _):
        server.plc.set_words("ModuCommand", COMMAND)
        with PLC("127.0.0.1", port=port, timeout=2) as comm:
            command = comm.Read("ModuCommand", len(COMMAND))
            assert command.Status == "Success" and command.Value == COMMAND
            status = STATUS[:-1] + [-8]
            written = comm.Write("ModuStatus", status)
            assert written.Status == "Success", written.Status
            back = comm.Read("ModuStatus", len(status))
            assert back.Value == status
            missing = comm.Read("NoSuchTag")
            assert missing.Status != "Success"
            single = comm.Read("ModuStatus[4]")
            assert single.Status == "Success" and single.Value == 0
        assert server.plc.words("ModuStatus")[17] == 0x10000 - 8
        services = {request[0] for request in cip_requests(frames)}
    # pylogix opened a connection and used connected Read Tag (or Read Tag Fragmented) and Write Tag.
    assert {0x54, 0x5B} & services
    assert {enip.READ_TAG, enip.READ_FRAGMENTED} & services and enip.WRITE_TAG in services
    write = [r for r in cip_requests(frames) if r[0] == enip.WRITE_TAG][0]
    assert write == enip.write_tag("ModuStatus", "INT", status)


@needs_pylogix
def test_pylogix_large_array_needs_fragmented_reads_and_gets_them():
    from pylogix import PLC
    tags = {"Big": enip.Tag("DINT", 1500)}
    with Background() as background:
        server = FamilyServer("ethernet-ip")
        server.plc = enip.LogixPlc(tags)
        background.run(server.start())
        frames = record(server)
        try:
            for i in range(1500):
                struct.pack_into("<i", tags["Big"].data, i * 4, i * 1000 - 7)
            with PLC("127.0.0.1", port=server.port, timeout=2) as comm:
                result = comm.Read("Big", 1500)
                assert result.Status == "Success", result.Status
                assert result.Value == [i * 1000 - 7 for i in range(1500)]
        finally:
            background.run(server.stop())
    # 6000 bytes do not fit one reply even on a large connection: the first read answers
    # "partial transfer" and pylogix continues with Read Tag Fragmented at the byte offset it got to.
    reads = [r for r in cip_requests(frames) if r[0] in (enip.READ_TAG, enip.READ_FRAGMENTED) and b"Big" in r]
    fragmented = [r for r in reads if r[0] == enip.READ_FRAGMENTED]
    assert len(reads) >= 2 and fragmented
    offsets = [struct.unpack_from("<I", r, len(r) - 4)[0] for r in fragmented]
    assert offsets == sorted(offsets) and offsets[0] > 0 and all(o % 4 == 0 for o in offsets)


@needs_pycomm3
def test_pycomm3_session_identity_and_connection_agree():
    from pycomm3 import CIPDriver, Services
    from pycomm3.cip import DataSegment
    with simulator("ethernet-ip") as (server, frames, port, _):
        # A Logix controller is reached through the Ethernet module's backplane port, slot 0.
        with CIPDriver(f"127.0.0.1:{port}/backplane/0") as driver:
            assert driver._session
            identity = driver.generic_message(service=Services.get_attributes_all, class_code=0x01, instance=1,
                                              connected=False, unconnected_send=True, route_path=True)
            assert identity, identity.error
            connected = driver.generic_message(service=Services.get_attributes_all, class_code=0x01, instance=1,
                                               connected=True)
            assert connected, connected.error
            assert connected.value == identity.value
        registers = [f for f in frames if struct.unpack_from("<H", f)[0] == enip.REGISTER]
    assert registers and registers[0][24:] == struct.pack("<HH", 1, 0)
    # The symbolic segment pycomm3 builds for a tag equals ours.
    for tag in ("ModuStatus", "Line_1", "Abc"):
        assert DataSegment.encode(DataSegment(tag), padded=True) == enip.symbolic_path(tag)


AB_SERVER = os.environ.get("MODU_AB_SERVER")


@pytest.mark.skipif(not AB_SERVER, reason="set MODU_AB_SERVER to libplctag's ab_server built from source")
@pytest.mark.parametrize("split", [None, True], ids=["whole", "single-byte-segments"])
def test_our_gateway_link_against_libplctag_ab_server(split):
    """Independent controller on the other side of our client: libplctag's ab_server."""
    port = free_port()
    process = subprocess.Popen(
        [AB_SERVER, "--plc=ControlLogix", "--path=1,0", f"--port={port}",
         f"--tag=ModuCommand:INT[{len(COMMAND)}]", f"--tag=ModuStatus:INT[{len(STATUS)}]"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    async def body():
        deadline = time.monotonic() + 10
        while True:
            try:
                _, probe = await asyncio.open_connection("127.0.0.1", port)
                probe.close()
                break
            except OSError:
                if time.monotonic() > deadline:
                    raise
                await asyncio.sleep(.1)
        proxy = None
        target = port
        if split:
            proxy = await FaultProxy(port).start()
            proxy.split = True
            target = proxy.port
        reader, writer = await asyncio.open_connection("127.0.0.1", target)
        link = enip.EipLink(reader, writer, route="1,0")
        try:
            await link.register()
            assert await link.read() == [0] * len(COMMAND)
            frame = STATUS[:-1] + [0xFFF8]
            await link.write(frame)
            again = await link.request(enip.read_tag("ModuStatus", len(STATUS)), enip.READ_TAG)
            assert struct.unpack_from("<H", again)[0] == enip.TYPES["INT"][0]
            assert list(struct.unpack_from(f"<{len(STATUS)}H", again, 2)) == frame
            with pytest.raises(enip.CipError):
                await link.request(enip.read_tag("NoSuchTag", 1), enip.READ_TAG)
            assert await link.read() == [0] * len(COMMAND)
            if proxy is not None:
                assert proxy.counts["split"] > 0
        finally:
            await link.unregister()
            writer.close()
            if proxy is not None:
                await proxy.stop()

    try:
        asyncio.run(body())
    finally:
        process.terminate()
        process.wait(5)
