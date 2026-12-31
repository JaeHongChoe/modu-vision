"""Snapshot one settled file relative to a trusted, already-open directory."""

import errno
import hashlib
import io
import os
import stat
import struct
import uuid
from contextlib import suppress
from dataclasses import dataclass

from PIL import Image

from .errors import ApiV2Error
from .original_input import INPUT_GUIDANCE, require_original


class FileChanged(Exception):
    """The producer published different bytes during intake. Restart the quiet timer."""


@dataclass(frozen=True)
class Snapshot:
    data: bytes
    digest: str


class UndecodablePhoto(OSError):
    """A complete, stable byte stream that Pillow could not decode."""

    def __init__(self, photo, reason="unreadable"):
        super().__init__(reason)
        self.photo = photo
        self.reason = reason


def signature(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def digest_now(directory_fd, basename, expected, byte_limit, *, first=None):
    """The digest of the bytes a file has at this moment, or of its ``first`` ones. None when they cannot be read as one
    unchanged file."""
    try:
        with os.fdopen(os.open(basename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory_fd), "rb") as stream:
            if signature(os.fstat(stream.fileno())) != expected or expected[2] > byte_limit:
                return None
            digest = (hashlib.file_digest(stream, "sha256") if first is None else
                      hashlib.sha256(stream.read(first))).hexdigest()
            return digest if signature(os.fstat(stream.fileno())) == expected else None
    except OSError:
        return None


def opens(directory_fd, basename):
    try:
        os.close(os.open(basename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory_fd))
        return True
    except OSError:
        return False


def is_there(directory_fd, basename, expected):
    """Does the name still belong to the file with these attributes?"""
    try:
        return signature(os.stat(basename, dir_fd=directory_fd, follow_symlinks=False))[:4] == tuple(expected[:4])
    except OSError:
        return False


TAIL = 4096


def _has_its_end(stream, size):
    """Does this file say itself that nothing of it is missing? The length in the header is reached (BMP, WebP, TIFF) or the
    end mark stands at its end (PNG, JPEG). A file that gets its full size first and its bytes afterwards has the length
    from the start, and zeros at its end: those say nothing, so a picture that ends in zeros is not known to be whole."""
    head = stream.read(16)
    stream.seek(max(0, size - TAIL))
    tail = stream.read(TAIL)
    if len(head) < 16 or not any(tail):
        return False
    if head[:2] == b"BM":
        return struct.unpack_from("<I", head, 2)[0] == size
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return tail.endswith(b"\0\0\0\0IEND\xaeB`\x82")
    if head[:2] == b"\xff\xd8":
        return tail.endswith(b"\xff\xd9")
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return struct.unpack_from("<I", head, 4)[0] + 8 == size
    if head[:4] in (b"II*\0", b"MM\0*"):
        return _tiff_reaches(stream, "<" if head[:2] == b"II" else ">", size)
    return False


def _tiff_reaches(stream, order, size):
    """Do all pieces that the first directory of the TIFF names lie inside the file?"""
    def read(at, form):
        stream.seek(at)
        return struct.unpack(order + form, stream.read(struct.calcsize(order + form)))
    try:
        start, = read(4, "I")
        count, = read(start, "H")
        pieces = {}
        for number in range(count):
            at = start + 2 + 12 * number
            tag, kind, length = read(at, "HHI")
            wide = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1}.get(kind, 1) * length
            place = at + 8 if wide <= 4 else read(at + 8, "I")[0]
            if place + wide > size:
                return False
            if tag in (273, 279, 324, 325):   # where the strips or tiles begin, and how long they are
                pieces[tag] = read(place, f"{length}{'H' if kind == 3 else 'I'}")
        begins, lengths = pieces.get(273) or pieces.get(324), pieces.get(279) or pieces.get(325)
        return bool(begins and lengths and all(lengths)) and max(a + b for a, b in zip(begins, lengths)) <= size
    except struct.error:
        return False


def _ends(stream, at):
    """The first bytes of a file and those before ``at``, as one digest: a file that only grew keeps both. Bytes 4 to 7 are left
    out: a TIFF or WebP gets a length or a place written there at the end."""
    stream.seek(0)
    head = stream.read(min(16, at))
    found = hashlib.sha256(head[:4] + head[8:])
    stream.seek(max(0, at - TAIL))
    found.update(stream.read(min(TAIL, at)))
    return found.hexdigest()


def whole_digest(directory_fd, basename, expected, byte_limit, known=None):
    """``(whole, ends)`` of a file at this moment. ``whole``: the digest of one that is known to be whole (``_has_its_end``).
    Only that one is read from end to end, unless its digest is ``known``. None: it is not, or nobody can tell. ``ends``: see ``_ends``; None when it cannot be read."""
    try:
        with os.fdopen(os.open(basename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory_fd), "rb") as stream:
            there = signature(os.fstat(stream.fileno()))
            if there != expected:
                # Got more since it was listed: what it had then is still where it was, or its next look could not tell that
                # it grew. Anything else that happened to it says nothing.
                return None, _ends(stream, expected[2]) if there[:2] == expected[:2] and there[2] > expected[2] else None
            ends = _ends(stream, expected[2])
            stream.seek(0)
            whole = _has_its_end(stream, expected[2])
    except OSError:
        return None, None
    return (known or digest_now(directory_fd, basename, expected, byte_limit)) if whole else None, ends


def grew(directory_fd, basename, expected, size, ends):
    """Is this the file that had ``size`` bytes with these ``ends`` before, and got more since?"""
    if ends is None or expected[2] <= size:
        return False
    try:
        with os.fdopen(os.open(basename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory_fd), "rb") as stream:
            return _ends(stream, size) == ends
    except OSError:
        return False


def secure(folder, directory_fd, basename, expected, byte_limit, *, link, note=lambda name, digest, linked: None):
    """Keep a published photo that is still in a customer's folder: ``(name, digest, linked, cause)``.

    ``link``: publication by rename leaves the file itself alone, so a hard link keeps its bytes when another photo
    takes the name, without reading it. A file that is published by a marker can be written again in place, and a link
    would share those bytes: it is copied, as is every file on another file system. ``cause`` says why there is no copy.
    ``note(name, digest, linked)`` stores which copy is about to be made: a service that ends right after it finds the copy.
    """
    kept = uuid.uuid4().hex
    target, digest = folder / kept, None
    try:
        folder.mkdir(exist_ok=True)
        if link:
            note(kept, None, 1)
            try:
                os.link(basename, target, src_dir_fd=directory_fd, follow_symlinks=False)
            except FileNotFoundError:
                return None, None, None, "rewritten"
            except (OSError, NotImplementedError):
                pass  # another file system, or one without links or without the permission to make one
            else:
                if signature(target.lstat())[:4] == tuple(expected[:4]):
                    return kept, None, 1, None
                # another photo took the name just now: the next scan notes it, and the caller lets this link go
                return None, None, None, "rewritten"
        if expected[2] > byte_limit:
            return None, None, None, "too_large"
        with os.fdopen(os.open(basename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory_fd), "rb") as stream:
            data = stream.read(byte_limit + 1) if signature(os.fstat(stream.fileno())) == expected else None
            if data is None or len(data) != expected[2] or signature(os.fstat(stream.fileno())) != expected:
                return None, None, None, "rewritten"
        digest = hashlib.sha256(data).hexdigest()
        note(kept, digest, 0)
        target.write_bytes(data)
        return kept, digest, 0, None
    except OSError as exc:
        with suppress(OSError):
            if is_there(directory_fd, basename, expected):   # a piece of a copy, while the photo itself is still there
                target.unlink(missing_ok=True)
            elif digest and hashlib.sha256(target.read_bytes()).hexdigest() == digest:
                return kept, digest, 0, None   # the error came after the last byte, and this is the only copy left
            # else the caller decides
        return None, None, None, "no_space" if exc.errno in (errno.ENOSPC, errno.EDQUOT) else "read_failed"


def snapshot(directory_fd, basename, expected, byte_limit):
    if os.path.basename(basename) != basename or basename in ("", ".", ".."):
        raise ValueError("Expected one filename")
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(basename, flags, dir_fd=directory_fd), "rb") as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode) or signature(before) != expected:
            raise FileChanged
        if before.st_size > byte_limit:
            raise ValueError("too_large")
        data = stream.read(byte_limit + 1)
        current = os.stat(basename, dir_fd=directory_fd, follow_symlinks=False)
        if (len(data) != before.st_size or signature(current) != expected
                or signature(os.fstat(stream.fileno())) != expected):
            raise FileChanged
    photo = Snapshot(data, hashlib.sha256(data).hexdigest())
    try:
        with Image.open(io.BytesIO(data)) as picture:
            require_original(picture)
            picture.verify()
        with Image.open(io.BytesIO(data)) as picture:
            # require_original accepted one photo. The only possible remaining
            # frames are embedded camera previews, never inspection inputs.
            picture.load()
    except ApiV2Error as exc:
        if exc.code not in INPUT_GUIDANCE:
            raise
        raise UndecodablePhoto(photo, exc.code) from exc
    except (OSError, ValueError, SyntaxError, EOFError, Image.DecompressionBombError) as exc:
        raise UndecodablePhoto(photo) from exc
    return photo
