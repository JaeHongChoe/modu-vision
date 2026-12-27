"""The two pixel hashes of one photo file (evaluation_newness.py), computed here or by a helper process.

* ``file``: as ``duplicate_labels.pixel_digest`` stores it for imported photos;
* ``shown``: as ``inspection_evidence.pixel_identity`` stores it for inspected photos.

Both sides compare stored values, so the formulas are fixed; a test holds them against the two originals. The child
imports nothing of the product: the line hands its photos to it as a process of its own, because decoding a large photo
in the server's process slows the answer to the next one.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import sys

from PIL import Image, ImageOps


def identities(data):
    """(file, shown), or None when the file cannot be decoded. One decode serves both."""
    try:
        with Image.open(io.BytesIO(data)) as image:
            turned = image.getexif().get(0x0112, 1) != 1
            rgb = image.convert("RGB")
            pixels = rgb.tobytes()
            file = hashlib.blake2b(f"{rgb.size[0]}x{rgb.size[1]}".encode(), digest_size=20)
            file.update(pixels)
            if turned:
                rgb = ImageOps.exif_transpose(image).convert("RGB")
                pixels = rgb.tobytes()
        shown = json.dumps([rgb.size, hashlib.sha256(pixels).hexdigest()], separators=(",", ":"))
        return file.hexdigest(), hashlib.sha256(shown.encode()).hexdigest()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return None


class Helper:
    """One process that reads photos one after another, at a lower priority. It ends with the server: its input closes."""

    def __init__(self):
        import threading
        self.child = None
        self._launch = threading.Lock()
        self._stopped = False

    def identities(self, data):
        if getattr(sys, "frozen", False):
            return identities(data)  # a packaged program has no interpreter to start this file with
        try:
            with self._launch:
                if self._stopped:
                    return None
                if self.child is None or self.child.poll() is not None:
                    from backend.engine.process_isolation import session_isolation
                    self.child = subprocess.Popen(
                        [sys.executable, "-I", os.path.abspath(__file__)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                        stderr=subprocess.DEVNULL, **session_isolation())
                child = self.child
            child.stdin.write(len(data).to_bytes(8, "big") + data)
            child.stdin.flush()
            answer = json.loads(child.stdout.readline())
            return tuple(answer) if answer else None
        except (OSError, ValueError):
            self.close()
            return None if self._stopped else identities(data)

    def stop(self):
        """Stop even during a decode. Only the reader handles the pipes, including their close."""
        with self._launch:
            self._stopped = True
            if self.child is not None:
                self.child.kill()
                self.child.wait()

    def close(self):
        with self._launch:
            child, self.child = self.child, None
            if child is not None:
                child.kill()
                child.communicate()


def _lower_priority():
    """The photos of the line come first. Windows has no ``nice``: there the process lowers its own priority class."""
    if hasattr(os, "nice"):
        os.nice(10)
    elif os.name == "nt":
        import ctypes
        kernel = ctypes.WinDLL("kernel32")
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        kernel.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        kernel.SetPriorityClass(kernel.GetCurrentProcess(), subprocess.BELOW_NORMAL_PRIORITY_CLASS)


def _serve(source, target):
    _lower_priority()
    while len(size := source.read(8)) == 8:
        target.write(json.dumps(identities(source.read(int.from_bytes(size, "big")))).encode() + b"\n")
        target.flush()


if __name__ == "__main__":
    _serve(sys.stdin.buffer, sys.stdout.buffer)
