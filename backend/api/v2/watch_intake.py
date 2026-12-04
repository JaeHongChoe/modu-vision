"""Snapshot one settled file relative to a trusted, already-open directory."""

import hashlib
import io
import os
import stat
from dataclasses import dataclass

from PIL import Image

from .original_input import require_original


class FileChanged(Exception):
    """The producer published different bytes during intake. Restart the quiet timer."""


@dataclass(frozen=True)
class Snapshot:
    data: bytes
    digest: str


class UndecodablePhoto(OSError):
    """A complete, stable byte stream that Pillow could not decode."""

    def __init__(self, photo):
        super().__init__("unreadable")
        self.photo = photo


def signature(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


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
            for index in range(getattr(picture, "n_frames", 1)):
                picture.seek(index)
                picture.load()
    except (OSError, ValueError, SyntaxError, EOFError, Image.DecompressionBombError) as exc:
        raise UndecodablePhoto(photo) from exc
    return photo
