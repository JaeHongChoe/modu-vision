"""Stops on their way to the store: a drift hold, or a person's reject, that has been decided but not written yet.

A writer that has to wait (another record holds the project lock, another connection holds the ledger) would otherwise be
unseen by the line answers recorded before it, and a part it was meant to stop would pass. The writer says so before it
waits (``writing``, ``announces``); while anything is announced for a project, its line answers no pass
(``line_inference.record_line`` and its resend path).

The announcement lives in this process. One server process owns a data folder (``line_inference._PROCESS_INSTANCE``), and
every writer of a hold or a decision is a request or a thread of that process.
"""
from contextlib import contextmanager
import functools
import inspect
from pathlib import Path
import threading

_guard = threading.Lock()
_announced: dict[str, int] = {}


def _key(project):
    return str(Path(project["project_dir"]).resolve())


@contextmanager
def writing(project, stop=True):
    """Announce a stop from before its first wait until it is stored, or was refused."""
    if not stop:
        yield
        return
    key = _key(project)
    with _guard:
        _announced[key] = _announced.get(key, 0) + 1
    try:
        yield
    finally:
        with _guard:
            _announced[key] -= 1
            if not _announced[key]:
                del _announced[key]


def waiting(project):
    """Is a stop of this project announced and not stored yet?"""
    with _guard:
        return _key(project) in _announced


def announces(is_stop):
    """For a function that takes ``request`` and stores a person's decision: announce it when ``is_stop(arguments)``.
    The whole call is covered, so it does not matter which lock inside it is the one that waits."""
    def wrap(function):
        signature = inspect.signature(function)

        @functools.wraps(function)
        def call(*args, **kwargs):
            given = signature.bind(*args, **kwargs)
            given.apply_defaults()
            if not is_stop(given.arguments):
                return function(*args, **kwargs)
            from . import routes
            with writing(routes._project(given.arguments["request"])):
                return function(*args, **kwargs)
        return call
    return wrap
