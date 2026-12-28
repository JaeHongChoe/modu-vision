"""Frame-level tests of the MELSEC, XGT and EtherNet/IP code against published examples.

Byte strings marked "manual" are copied from the vendors' public manuals: the MC protocol
reference example (batch read D100-D102), the XGB FEnet manual tables 5-6 to 5-9 and the
XGL-EFMTB FEnet manual section 7.1.2. Word and bit devices, both MC codes (binary is little
endian, ASCII is hexadecimal text, most significant digit first), reads at the frame limit,
error replies and replies split over many TCP segments are covered here. Agreement with
independent open-source clients is in test_crosscheck.py; the whole cycle under faults is in
test_faults.py.
"""
import asyncio
import struct

import pytest

import enip
import melsec
import xgt
from families import FamilyServer, open_family
from gateway import Config
from line_platform import COMMAND_WORDS, STATUS_WORDS


def rx(receive, pieces, *args):
    """Run a module's receive() on a stream that delivers the reply in the given TCP segments."""
    async def body():
        reader = asyncio.StreamReader()
        for piece in pieces:
            reader.feed_data(piece)
        reader.feed_eof()
        return await receive(reader, *args)
    return asyncio.run(body())


def mc_rx(reply, binary):
    return rx(melsec.receive, [reply], binary, 1)


# --------------------------------------------------------------------------- MELSEC MC 3E

def test_mc_binary_request_matches_the_manual_example():
    # manual: batch read in word units, D100 to D102, monitoring timer 0010
    frame = melsec.request(melsec.READ, melsec.WORD_UNITS, "D", 100, 3, timer=0x0010)
    assert frame.hex(" ").upper() == "50 00 00 FF FF 03 00 0C 00 10 00 01 04 00 00 64 00 00 A8 03 00"


def test_mc_ascii_request_matches_the_manual_example():
    frame = melsec.request(melsec.READ, melsec.WORD_UNITS, "D", 100, 3, binary=False, timer=0x0010)
    assert frame == b"500000FF03FF000018001004010000D*0001000003"


def test_mc_hexadecimal_devices_keep_their_own_numbering():
    assert melsec.parse_device("W1F") == ("W", 0x1F)
    assert melsec.parse_device("X10") == ("X", 0x10)
    assert melsec.parse_device("D10") == ("D", 10)
    assert melsec.read_words("W", 0x1F, 1, binary=False).endswith(b"W*00001F0001")
    assert melsec.read_words("W", 0x1F, 1)[15:19] == bytes([0x1F, 0, 0, 0xB4])


@pytest.mark.parametrize("binary", [True, False])
def test_mc_word_and_bit_devices_round_trip(binary):
    plc = melsec.McPlc()
    plc.handle(melsec.write_words("D", 200, [1, 0x1234, 0xFFFF], binary=binary))
    reply = plc.handle(melsec.read_words("D", 200, 3, binary=binary))
    data = mc_rx(reply, binary)
    assert melsec.decode_words(data, 3, binary) == [1, 0x1234, 0xFFFF]
    bits = [1, 0, 1, 1, 0, 0, 0, 1, 1]
    plc.handle(melsec.write_bits("M", 33, bits, binary=binary))
    reply = plc.handle(melsec.read_bits("M", 33, len(bits), binary=binary))
    data = mc_rx(reply, binary)
    assert melsec.decode_bits(data, len(bits), binary) == bits
    # the same M points seen in word units: M32 is bit 0 of the word, so M33 is bit 1
    reply = plc.handle(melsec.read_words("M", 32, 1, binary=binary))
    data = mc_rx(reply, binary)
    word = melsec.decode_words(data, 1, binary)[0]
    assert [(word >> (1 + i)) & 1 for i in range(len(bits))] == bits


def test_mc_binary_bits_put_the_first_point_in_the_upper_nibble():
    assert melsec.encode_bits([1, 0, 0, 1, 1], True) == bytes([0x10, 0x01, 0x10])
    assert melsec.encode_bits([1, 0, 0, 1, 1], False) == b"10011"


@pytest.mark.parametrize("binary", [True, False])
def test_mc_frame_limits_and_end_codes(binary):
    plc = melsec.McPlc()

    def end(frame):
        reply = plc.handle(frame)
        try:
            mc_rx(reply, binary)
        except melsec.McError as error:
            return error.end_code
        return 0

    assert end(melsec.read_words("D", 0, 960, binary=binary)) == 0
    assert end(melsec.read_words("D", 0, 961, binary=binary)) == melsec.END_POINTS
    limit = melsec.MAX_BIT_POINTS[binary]
    assert end(melsec.read_bits("M", 0, limit, binary=binary)) == 0
    assert end(melsec.read_bits("M", 0, limit + 1, binary=binary)) == melsec.END_POINTS
    assert end(melsec.read_words("D", 12287, 2, binary=binary)) == melsec.END_ADDRESS
    assert end(melsec.read_bits("D", 0, 1, binary=binary)) == melsec.END_DEVICE
    assert end(melsec.read_words("M", 8, 1, binary=binary)) == melsec.END_CONTENT
    assert end(melsec.request(0x0619, 0, "D", 0, 1, binary=binary)) == melsec.END_COMMAND


def test_mc_error_reply_carries_the_route_and_command():
    reply = melsec.McPlc().handle(melsec.read_words("D", 0, 961))
    assert reply[:2] == b"\xd0\x00" and struct.unpack_from("<H", reply, 9)[0] == melsec.END_POINTS
    assert reply[11:20] == bytes.fromhex("00 FF FF 03 00 01 04 00 00".replace(" ", ""))


@pytest.mark.parametrize("binary", [True, False])
def test_mc_reply_split_into_single_bytes_is_assembled(binary):
    plc = melsec.McPlc()
    plc.set_words("D", 0, list(range(10, 25)))
    reply = plc.handle(melsec.read_words("D", 0, 15, binary=binary))
    data = rx(melsec.receive, [reply[i:i + 1] for i in range(len(reply))], binary, 1)
    assert melsec.decode_words(data, 15, binary) == list(range(10, 25))


def test_mc_reply_for_another_request_is_refused():
    write_reply = melsec.response(b"")
    with pytest.raises(melsec.McFrameError):
        melsec.decode_words(mc_rx(write_reply, True), 2, True)
    with pytest.raises(melsec.McFrameError):
        mc_rx(b"\xd0\x00\x01\xff\xff\x03\x00\x02\x00\x00\x00", True)


# --------------------------------------------------------------------------- XGT FEnet

# manual: XGB FEnet manual (XBL-EMTA) tables 5-6 to 5-9
TABLE_5_6 = bytes.fromhex("4C5349532D584754 0000 0000 A0 33 0000 0E00 00 3C 5400 0200 0000 0100 0400 254D5730".replace(" ", ""))
TABLE_5_7 = bytes.fromhex("4C5349532D584754 0000 1101 A0 11 0000 0E00 03 2F 5500 0200 0801 0000 0100 0200 0000".replace(" ", ""))
TABLE_5_8 = bytes.fromhex("4C5349532D584754 0000 0000 A0 33 0001 1000 00 3F 5400 1400 0000 0100 0400 254D4230 0200".replace(" ", ""))
TABLE_5_9 = bytes.fromhex("4C5349532D584754 0000 0208 A0 11 0001 0E00 01 26 5500 1400 0000 0000 0100 0200 0000".replace(" ", ""))


def test_xgt_requests_match_the_manual_frames():
    assert xgt.individual_read(0, ["%MW0"]) == TABLE_5_6
    assert xgt.continuous_read(0x0100, "%MB0", 2) == TABLE_5_8


@pytest.mark.parametrize("frame,command,kind,invoke", [(TABLE_5_7, xgt.READ_ACK, xgt.WORD, 0),
                                                      (TABLE_5_9, xgt.READ_ACK, xgt.CONTINUOUS, 0x0100)])
def test_xgt_parses_the_manual_replies(frame, command, kind, invoke):
    got_invoke, body = rx(xgt.receive, [frame[:7], frame[7:21], frame[21:]], 1)
    assert xgt.parse_reply(body, command=command, kind=kind, invoke=got_invoke, expected_invoke=invoke,
                           blocks=1) == [b"\0\0"]


def test_xgt_instructions_match_the_efmtb_examples():
    # manual: XGL-EFMTB section 7.1.2, instruction part only (wire order derived from its h'0054 => 5400 rule)
    assert xgt.individual_read(0, ["%MW100"])[20:].hex() == "54000200000001000600254d57313030"
    assert xgt.continuous_read(0, "%MB000", 6)[20:].hex() == "54001400000001000600254d423030300600"
    assert xgt.individual_write(0, ["%MW100"], [0x1234])[20:].hex() == "58000200000001000600254d5731303002003412"
    plc = xgt.XgtPlc()
    plc.handle(xgt.individual_write(0, ["%MW100"], [0x1234]))
    assert plc.handle(xgt.individual_read(0, ["%MW100"]))[20:].hex() == "5500020000000000010002003412"
    assert plc.handle(xgt.individual_write(0, ["%MW100"], [0x1234]))[20:].hex() == "59000200000000000100"
    nak = plc.handle(xgt.individual_read(0, ["%MW9999999"]))
    assert nak[20:].hex() == "550002000000ffff0400"  # manual 9.3 example shape, code 0x0004


def test_xgt_individual_types_round_trip():
    plc = xgt.XgtPlc()
    for name, value in (("%MX10", 1), ("%MB7", 0xAB), ("%MW40", 0xBEEF), ("%MD30", 0x12345678), ("%ML20", 2**63 + 5)):
        reply = plc.handle(xgt.individual_write(1, [name], [value]))
        assert struct.unpack_from("<H", reply, 26)[0] == 0
        _, body = rx(xgt.receive, [plc.handle(xgt.individual_read(2, [name]))], 1)
        kind = xgt.parse_address(name)[1]
        (data,) = xgt.parse_reply(body, command=xgt.READ_ACK, kind=kind, invoke=2, expected_invoke=2, blocks=1)
        assert int.from_bytes(data, "little") == value
    # %MX10 is bit 2 of byte 1
    assert plc.memory["M"][1] & 0b100


def test_xgt_continuous_limit_and_naks():
    plc = xgt.XgtPlc()
    ok = plc.handle(xgt.continuous_read(1, "%DB0", 1400))
    assert struct.unpack_from("<H", ok, 26)[0] == 0 and struct.unpack_from("<H", ok, 30)[0] == 1400
    with pytest.raises(ValueError):
        xgt.continuous_read(1, "%DB0", 1401)
    big = bytearray(xgt.continuous_read(1, "%DB0", 1400))
    struct.pack_into("<H", big, len(big) - 2, 1401)
    assert struct.unpack_from("<HH", plc.handle(bytes(big)), 26) == (0xFFFF, xgt.ERR_SIZE)

    def nak(frame):
        reply = plc.handle(frame)
        return struct.unpack_from("<HH", reply, 26)

    assert nak(xgt.continuous_read(1, "%DB65535", 2)) == (0xFFFF, xgt.ERR_RANGE)
    assert nak(xgt.continuous_read(1, "%QB0", 2)) == (0xFFFF, xgt.ERR_DEVICE)
    seventeen = [f"%MW{i}" for i in range(17)]
    frame = xgt.frame(1, struct.pack("<HHHH", xgt.READ, xgt.WORD, 0, 17) + b"".join(
        struct.pack("<H", len(n)) + n.encode() for n in seventeen))
    assert nak(frame) == (0xFFFF, xgt.ERR_BLOCKS)
    broken = bytearray(xgt.continuous_read(1, "%DB0", 2))
    broken[19] ^= 0xFF
    assert nak(bytes(broken)) == (0xFFFF, xgt.ERR_CHECKSUM)
    assert nak(xgt.frame(1, struct.pack("<HHHH", 0x0070, xgt.CONTINUOUS, 0, 1))) == (0xFFFF, xgt.ERR_COMMAND)


def test_xgt_reply_with_another_invoke_id_is_refused():
    plc = xgt.XgtPlc()
    reply = plc.handle(xgt.continuous_read(5, "%DB0", 4))
    invoke, body = rx(xgt.receive, [reply], 1)
    with pytest.raises(xgt.XgtFrameError):
        xgt.parse_reply(body, command=xgt.READ_ACK, kind=xgt.CONTINUOUS, invoke=invoke, expected_invoke=6, blocks=1)


# --------------------------------------------------------------------------- EtherNet/IP

def test_eip_symbolic_paths():
    assert enip.symbolic_path("LineBlock").hex() == "91094c696e65426c6f636b00"
    assert enip.symbolic_path("Tag[3]").hex() == "910354616700" + "2803"
    assert enip.symbolic_path("Cell.Data[300]").hex() == "9104" + b"Cell".hex() + "9104" + b"Data".hex() + "29002c01"
    assert enip.route_path("1,0") == b"\x01\x00"


def test_eip_unconnected_send_layout():
    embedded = enip.read_tag("ModuCommand", 2)
    frame = enip.unconnected_send(embedded, b"\x01\x00")
    assert frame[:6] == bytes([0x52, 0x02, 0x20, 0x06, 0x24, 0x01])
    assert frame[6:10] == bytes([0x0A, 0x0E]) + struct.pack("<H", len(embedded))
    assert frame[10:10 + len(embedded)] == embedded
    tail = frame[10 + len(embedded) + len(embedded) % 2:]
    assert tail == bytes([1, 0, 1, 0])


def _plc_reply(plc, state, cip, session):
    request = enip.encapsulate(enip.SEND_RR, session, struct.pack("<IH", 0, 0) + enip.cpf(
        [(enip.ITEM_NULL, b""), (enip.ITEM_UNCONNECTED_DATA, cip)]))
    reply = plc.handle(request, state)
    items = enip.parse_cpf(reply[24 + 6:])
    return items[1][1]


def test_eip_logix_simulator_status_codes():
    plc = enip.LogixPlc({"Words": enip.Tag("INT", 300), "Flag": enip.Tag("BOOL", 1), "Count": enip.Tag("DINT", 4)})
    state = plc.session_state()
    reply = plc.handle(enip.encapsulate(enip.REGISTER, 0, struct.pack("<HH", 1, 0)), state)
    session = struct.unpack_from("<I", reply, 4)[0]
    assert session and reply[24:28] == struct.pack("<HH", 1, 0)

    def status(cip, service):
        st, ext, data = enip.parse_reply(_plc_reply(plc, state, cip, session), service)
        return st, ext, data

    assert status(enip.write_tag("Words", "INT", [1, -2, 3]), enip.WRITE_TAG)[:2] == (0, [])
    st, _, data = status(enip.read_tag("Words", 3), enip.READ_TAG)
    assert st == 0 and struct.unpack("<Hhhh", data) == (0xC3, 1, -2, 3)
    # 240 INT fit in one unconnected reply; 300 do not, and the PLC says partial transfer
    assert status(enip.read_tag("Words", 240), enip.READ_TAG)[0] == 0
    st, _, data = status(enip.read_tag("Words", 300), enip.READ_TAG)
    assert st == enip.PARTIAL and len(data) - 2 == (enip.UNCONNECTED_LIMIT - 8) // 2 * 2
    assert status(enip.read_tag("Missing", 1), enip.READ_TAG)[0] == enip.PATH_SEGMENT
    assert status(enip.read_tag("Words", 301), enip.READ_TAG)[:2] == (enip.GENERAL, [enip.EXT_BEYOND_END])
    assert status(enip.write_tag("Words", "DINT", [1]), enip.WRITE_TAG)[:2] == (enip.GENERAL, [enip.EXT_TYPE_MISMATCH])
    assert status(enip.write_tag("Flag", "BOOL", [1]), enip.WRITE_TAG)[0] == 0
    assert status(enip.write_tag("Count", "DINT", [-5, 70000]), enip.WRITE_TAG)[0] == 0
    st, _, data = status(enip.read_tag("Count", 2), enip.READ_TAG)
    assert struct.unpack("<Hii", data) == (0xC4, -5, 70000)
    routed = enip.unconnected_send(enip.read_tag("Words", 1), b"\x01\x00")
    assert status(routed, enip.READ_TAG)[0] == 0
    wrong_slot = enip.unconnected_send(enip.read_tag("Words", 1), b"\x01\x03")
    assert status(wrong_slot, enip.READ_TAG)[:2] == (enip.CONNECTION_FAILURE, [0x0315])
    bad_session = plc.handle(enip.encapsulate(enip.SEND_RR, session + 1, b"\0" * 6), state)
    assert struct.unpack_from("<I", bad_session, 8)[0] == 0x64


def test_eip_reply_with_another_sender_context_is_refused():
    async def body():
        server = await FamilyServer("ethernet-ip").start()
        reader, writer = await asyncio.open_connection("127.0.0.1", server.port)
        link = enip.EipLink(reader, writer)
        await link.register()
        link.counter = iter([7, 8, 9])
        # a stale reply already waiting on the socket answers context 1, not 7
        stale = enip.encapsulate(enip.SEND_RR, link.session, b"\0" * 6 + enip.cpf([]), context=struct.pack("<Q", 1))
        reader.feed_data(stale)
        with pytest.raises(enip.EipFrameError):
            await link.read()
        writer.close()
        await server.stop()
    asyncio.run(body())


# --------------------------------------------------------------------------- gateway links

@pytest.mark.parametrize("mode", ["melsec-3e", "melsec-3e-ascii", "xgt-fenet", "ethernet-ip"])
def test_gateway_link_reads_commands_and_never_writes_them(mode):
    async def body():
        server = await FamilyServer(mode).start()
        server.command(41, 7, 3, 9, 1, 12, 12, 0, 1)
        async with open_family(mode, "127.0.0.1", server.port) as link:
            assert await link.read() == [41, 7, 3, 9, 1, 12, 12, 0, 1]
            server.command(42, 8, 3, 10, 1, 13, 13, 0, 1)  # the ladder moves between the gateway's read and write
            await link.write([41, 0, 1, 5, 0, 0xABCD, 1, 2, 3, 4, 5, 6, 0xFFFF, 3, 9, 2, 77, 77])
            assert server.commands() == [42, 8, 3, 10, 1, 13, 13, 0, 1]
            assert server.status() == [41, 0, 1, 5, 0, 0xABCD, 1, 2, 3, 4, 5, 6, 0xFFFF, 3, 9, 2, 77, 77]
        await server.stop()
    asyncio.run(body())


@pytest.mark.parametrize("mode,command,status", [
    ("melsec-3e", "W100", "W109"), ("melsec-3e", "M1600", "M1744"), ("melsec-3e-ascii", "R500", "ZR509"),
    ("xgt-fenet", "%MB0", "%MB100"), ("ethernet-ip", "Cell_Command", "Cell_Status")])
def test_gateway_link_uses_the_configured_addresses(mode, command, status):
    async def body():
        server = FamilyServer(mode, command=command, status=status)
        if mode == "ethernet-ip":
            server.plc.tags = {command: enip.Tag("INT", COMMAND_WORDS), status: enip.Tag("INT", STATUS_WORDS)}
        await server.start()
        server.command(*range(9, 9 + COMMAND_WORDS))
        async with open_family(mode, "127.0.0.1", server.port, command=command, status=status) as link:
            assert await link.read() == list(range(9, 9 + COMMAND_WORDS))
            await link.write(list(range(STATUS_WORDS)))
        assert server.status() == list(range(STATUS_WORDS))
        assert server.commands() == list(range(9, 9 + COMMAND_WORDS))   # nothing of it was written over
        await server.stop()
    asyncio.run(body())


@pytest.mark.parametrize("mode,command,status,shared", [
    ("melsec-3e", None, None, False), ("melsec-3e", "D100", "D102", True),    # the map of the version before
    ("melsec-3e", "D100", "D108", True), ("melsec-3e", "D118", "D100", False), ("melsec-3e", "D117", "D100", True),
    ("melsec-3e", "D100", "W64", False), ("melsec-3e-ascii", "R500", "ZR508", True),
    ("melsec-3e", "M1600", "M1728", True), ("melsec-3e", "B0", "B90", False),
    ("xgt-fenet", None, None, False), ("xgt-fenet", "%DB200", "%DB204", True), ("xgt-fenet", "%DB200", "%DB216", True), ("xgt-fenet", "%DB200", "%MB204", False),
    ("ethernet-ip", None, None, False), ("ethernet-ip", "Line", "LINE", True)])
def test_command_and_status_never_share_a_word(tmp_path, mode, command, status, shared):
    """A site file of the version before, with its two command words, is refused instead of written over."""
    def config():
        return Config(mode, "localhost", 5000, "https://localhost/infer", spool=str(tmp_path), command=command, status=status)

    if shared:
        with pytest.raises(ValueError, match="겹칩니다"):
            config()
    else:
        config()


def test_bit_device_word_access_must_start_on_sixteen():
    with pytest.raises(ValueError):
        melsec.McLink(None, None, binary=True, command="M8", status="D0")
    with pytest.raises(ValueError):
        xgt.XgtLink(None, None, command="%MW0", status="%MB0")
