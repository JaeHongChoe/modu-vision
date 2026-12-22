"""Recognise private keys by their content, and the certificate that belongs to one. Nothing read here is returned."""

import re
import ssl

# Overlap between two reads. The PEM text of a 16,384-bit RSA key has about 13,000 characters.
WINDOW = 1 << 16
CHUNK = 1 << 20
_BEGIN = re.compile(rb"-----BEGIN ((?:[A-Z0-9-]+ )*PRIVATE KEY(?: BLOCK)?)-----[ \t]*(?=[\r\n]|\\+(?:[rn]|u000[adAD]))")
# Stored inside JSON or program text, line ends and some base64 characters can be written as escapes.
_ESCAPED = re.compile(rb"\\+(?:u00([0-9a-fA-F]{2})|([rnt/]))")
_BASE64 = re.compile(rb"[A-Za-z0-9+/=]+")


def _body(raw):
    """The base64 characters of a PEM body, or b"" when it holds anything else, such as an explanation."""
    text = _ESCAPED.sub(lambda m: bytes([int(m[1], 16)]) if m[1] else b"/" if m[2] == b"/" else b"\n", raw)
    lines = [line.strip().strip(b"\"',\\").strip() for line in re.split(rb"[\r\n]", text)]
    # "Proc-Type: 4,ENCRYPTED" and the like stand before the body.
    joined = b"".join(line for line in lines if not re.match(rb"[A-Za-z][A-Za-z0-9-]*: ", line))
    return joined if _BASE64.fullmatch(joined) else b""


def _pem(data):
    for begin in _BEGIN.finditer(data):
        rest = data[begin.end():begin.end() + WINDOW]
        end = rest.find(b"-----END " + begin[1] + b"-----")
        if end >= 0:
            if _body(rest[:end]):
                return True
            continue
        # Cut off or damaged at its end, most of a key is still secret.
        first = _ESCAPED.sub(b"\n", rest).split(b"-----")[0].split(maxsplit=1)
        if first and len(first[0]) >= 60 and _BASE64.fullmatch(first[0]):
            return True
    return False


def _elements(data, at=0, end=None):
    """[(tag, content)] of consecutive DER elements. Raises ValueError for anything else."""
    end, found = len(data) if end is None else end, []
    while at < end:
        if at + 2 > end:
            raise ValueError("DER")
        tag, size = data[at], data[at + 1]
        at += 2
        if size >= 0x80:
            count = size & 0x7F
            if not 1 <= count <= 4 or at + count > end:
                raise ValueError("DER")
            size = int.from_bytes(data[at:at + count])
            at += count
        if at + size > end:
            raise ValueError("DER")
        found.append((tag, data[at:at + size]))
        at += size
    return found


INTEGER, OCTETS, OBJECT, SEQUENCE = 0x02, 0x04, 0x06, 0x30
_PASSWORD_ENCRYPTION = (bytes.fromhex("2a864886f70d0105"), bytes.fromhex("2a864886f70d010c01"))  # PKCS #5, PKCS #12
_CONTENT_TYPES = bytes.fromhex("2a864886f70d0107")  # PKCS #7


def _object(content):
    """The object identifier a SEQUENCE starts with, or b""."""
    try:
        first = _elements(content)[:1]
    except ValueError:
        return b""
    return first[0][1] if first and first[0][0] == OBJECT else b""


def _der(data):
    """A file that is one private key or one key store (PKCS #8, PKCS #1, SEC 1, DSA or PKCS #12), and nothing else."""
    if data[:1] != b"\x30":
        return False
    if data[1:2] == b"\x80":  # PKCS #12 of indefinite length
        return data[2:5] == b"\x02\x01\x03" and _CONTENT_TYPES in data[5:32]
    try:
        (tag, content), = _elements(data.rstrip(b"\r\n") if len(data) > 2 else data)
    except ValueError:
        try:
            (tag, content), = _elements(data)
        except ValueError:
            return False
    try:
        parts = _elements(content)
    except ValueError:
        return False
    tags = [part[0] for part in parts]
    if tags[:2] == [SEQUENCE, OCTETS] and len(tags) == 2:
        return _object(parts[0][1]).startswith(_PASSWORD_ENCRYPTION)
    if tags[:1] != [INTEGER] or len(parts[0][1]) != 1:
        return False
    version = parts[0][1][0]
    if tags[1:3] == [SEQUENCE, OCTETS]:
        return version in (0, 1) and bool(_object(parts[1][1]))
    if version == 3 and tags[1:2] == [SEQUENCE]:
        return _object(parts[1][1]).startswith(_CONTENT_TYPES)
    if tags[1:2] == [OCTETS]:
        return version == 1 and 16 <= len(parts[1][1]) <= 72 and all(tag in (0xA0, 0xA1) for tag in tags[2:])
    # RSA has nine numbers or more, DSA six.
    return version in (0, 1) and set(tags) == {INTEGER} and len(tags) in (6, 9) or \
        version == 1 and set(tags[:9]) == {INTEGER} and len(tags) == 10


def private_key(path):
    """Does this file hold a private key? PEM is found anywhere in it, also in a database or JSON; DER as a whole file."""
    with path.open("rb") as stream:
        data = stream.read(CHUNK)
        if len(data) < CHUNK and _der(data):
            return True
        while True:
            if b"PRIVATE KEY" in data and _pem(data):
                return True
            more = stream.read(CHUNK)
            if not more:
                return False
            data = data[-2 * WINDOW:] + more


def certificate(path):
    """Does this file start with a PEM certificate, as a server's certificate file does? The text before it may vary."""
    try:
        with path.open("rb") as stream:
            data = stream.read(CHUNK)
    except OSError:
        return False
    return b"-----BEGIN CERTIFICATE-----" in data and not (b"PRIVATE KEY" in data and _pem(data))


def belong_together(certificate_path, key_path):
    """Can a server start HTTPS with this certificate and this key? A key that needs a password counts as no."""
    def no_password():
        raise ValueError("password")

    try:
        ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(certificate_path, key_path, password=no_password)
        return True
    except (ssl.SSLError, OSError, ValueError):
        return False
