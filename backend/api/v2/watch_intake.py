"""Snapshot one settled file relative to a trusted, already-open directory."""

import errno
import hashlib
import io
import os
import stat
import uuid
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


def secure(folder, directory_fd, basename, expected, byte_limit, *, link, note=lambda name, digest, linked: None):
    """Keep a published photo that is still in a customer's folder: ``(name, digest, linked, cause)``.

    ``link``: publication by rename leaves the file itself alone, so a hard link keeps its bytes when another photo
    takes the name, without reading it. A file that is published by a marker can be written again in place, and a link
    would share those bytes: it is copied, as is every file on another file system. ``cause`` says why there is no copy.
    ``note(name, digest, linked)`` stores which copy is about to be made: a service that ends right after it finds the copy.
    """
    kept = uuid.uuid4().hex
    target = folder / kept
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
                target.unlink()
                return None, None, None, "rewritten"  # another photo took the name just now: the next scan notes it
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
        target.unlink(missing_ok=True)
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
