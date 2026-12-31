"""A list never waits for model weights. Only a later list may use a background reading.

An inspection, designation or report always reads its own identity through model_binding.
"""
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
import os
from threading import Lock

from backend.engine import model_files

_listing = ContextVar("listed_files", default=None)
_reader = ThreadPoolExecutor(max_workers=1, thread_name_prefix="listed-files")
_guard = Lock()
_pending = set()
_readings = OrderedDict()


@contextmanager
def listing():
    token = _listing.set({})
    try:
        yield
    finally:
        _listing.reset(token)


def active():
    return _listing.get() is not None


def leave():
    """For work that a list starts and does not wait for: it reads the files that it needs."""
    _listing.set(None)


def awaited(root):
    """Whether this list does not know the files of the model yet, because they are being read behind it."""
    return root in (_listing.get() or ())


def waits():
    """Does this list go on without the files of a model that are being read behind it?"""
    return any(answer is True and not isinstance(root, tuple) for root, answer in (_listing.get() or {}).items())


def unchanged_since_note(root):
    """Distinguish an older, untouched file from one whose digest could not be read."""
    return (_listing.get() or {}).get((root, "before-note")) is True


def _marks(root):
    unscanned = set()
    listed = model_files.paths(root, unscanned=unscanned)
    return {p: model_files._stamp(p) for p in listed if not p.is_dir()}, unscanned


def _read(root, before):
    try:
        # The first read discovers external tensors as well. Keep even a failed attempt until
        # the files change. Fresh files cannot yet populate the regular digest cache.
        try:
            files = model_files.digests(root)
        except OSError:
            files = None
        marks, unscanned = _marks(root)
        if not before.items() <= marks.items():
            return
        if files is not None and (unscanned or set(files) != {p.relative_to(root).as_posix() for p in marks}):
            return
        with _guard:
            _readings[root] = marks, files
            _readings.move_to_end(root)
            while len(_readings) > 256:
                _readings.popitem(last=False)
    finally:
        with _guard:
            _pending.discard(root)


def _earlier(marks, at, root, noted):
    if os.name == "nt" or not marks or not at:
        return False
    try:
        when = datetime.fromisoformat(at).timestamp() if isinstance(at, str) else float(at)
    except (OverflowError, OSError, ValueError, TypeError):
        return False
    return (all(0 < stamp[-1] < when * 1e9 for stamp in marks.values())
            and (not noted or isinstance(noted, dict) and noted.keys() <= {p.relative_to(root).as_posix() for p in marks}))


def digests(root, at=None, noted=None):
    """A cached comparison or None. Missing digests never make the list read a model synchronously."""
    answers = _listing.get()
    key = root, str(at)
    if key in answers:
        return answers[key]
    answers[key] = None
    try:
        marks, unscanned = _marks(root)
        if not unscanned and marks:
            kept = {p.relative_to(root).as_posix(): model_files.kept_digest(p) for p in marks}
            if all(kept.values()):
                answers[key] = kept
                return kept
        with _guard:
            saved = _readings.get(root)
            if saved and marks == saved[0]:
                answers[key] = saved[1]
                return saved[1]
        if _earlier(marks, at, root, noted):
            answers[root, "before-note"] = True
            return None  # No indication of other files. No need to read their contents.
        answers[root] = True
        with _guard:
            if root not in _pending:
                _pending.add(root)
                _reader.submit(_read, root, marks)
    except OSError:
        pass
    return None
