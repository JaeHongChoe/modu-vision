"""Read the complete frame. Never choose one of two different part identities.

A part identity is a symbol's raw bytes together with the character encoding the symbol
declares (ECI, Extended Channel Interpretation). Readers turn the same bytes into different
text under different declared encodings, so a symbol that declares anything other than UTF-8
or ASCII, or whose bytes are not UTF-8, is a conflict rather than a code. Two symbols are the
same code only when their bytes and their declared encodings are both equal.
"""
from io import BytesIO

from PIL import Image

# ECI 26 is UTF-8; 27 and 170 are US-ASCII and its invariant subset.
PLAIN = {26: "utf-8", 27: "ascii", 170: "ascii"}


def declared(transmission, raw):
    """The ECI numbers a symbol declares, from its ISO 15424 transmission (zxing HexECI).

    The transmission is the symbology identifier (three characters), then the data with every
    ECI written as a backslash and six digits and every data backslash doubled. Returns None
    when the transmission does not reproduce the raw bytes exactly.
    """
    if len(transmission) < 3 or transmission[:1] != b"]":
        return None
    body, data, ecis, i = transmission[3:], bytearray(), [], 0
    while i < len(body):
        if body[i:i + 1] == b"\\":
            if body[i + 1:i + 2] == b"\\":
                data += b"\\"
                i += 2
                continue
            digits = body[i + 1:i + 7]
            if len(digits) == 6 and digits.isdigit():
                ecis.append(int(digits))
                i += 7
                continue
            break
        data += body[i:i + 1]
        i += 1
    else:
        if bytes(data) == raw:
            return tuple(ecis)
    # Without ECI some symbologies pass backslashes through undoubled.
    return () if body == raw else None


def read(jpeg):
    """(code, declared ECIs, reason): the one identity in the frame, or a reason it has none."""
    import zxingcpp as zx

    formats = (zx.BarcodeFormat.DataMatrix, zx.BarcodeFormat.QRCode, zx.BarcodeFormat.Code128)
    with Image.open(BytesIO(jpeg)) as image:
        symbols = zx.read_barcodes(image.convert("L"), formats=formats, text_mode=zx.TextMode.HexECI)
    identities = set()
    for symbol in symbols:
        if not symbol.valid:
            continue
        raw = bytes(symbol.bytes)
        ecis = declared(bytes.fromhex(symbol.text.replace(" ", "")), raw)
        if ecis is None or any(eci not in PLAIN for eci in ecis):
            return None, None, "code_conflict"
        try:
            for eci in set(ecis) | {26}:
                raw.decode(PLAIN[eci])
        except UnicodeDecodeError:
            return None, None, "code_conflict"
        identities.add((raw, ecis))
    if len(identities) > 1:
        return None, None, "code_conflict"
    raw, ecis = next(iter(identities), (b"", ()))
    value = raw.decode("utf-8")
    if not value or len(value) > 128 or not value.isprintable() or value.strip() != value:
        return None, None, "code_unreadable"
    return value, list(ecis), None


def decode(jpeg):
    code, _, reason = read(jpeg)
    return code, reason
