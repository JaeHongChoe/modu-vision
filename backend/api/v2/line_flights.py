"""Which line keys have a request in this process right now, and which photo the one line evaluation is working on.

``request`` counts a request from its admission to its answer; an evaluation that outlives its request (a timeout) keeps
its key counted until it really ends. Resuming a line looks at its own key only. ``stuck`` names an evaluation that has run
longer than any request may wait: every line of the server is answered re-check (``inference_busy``) while it lasts."""
from contextlib import contextmanager
import threading
import time

# A request waits at most 30 seconds for its photo. Twice that is no slow photo any more.
STUCK_SECONDS = 60.

_guard = threading.Lock()
_requests: dict[str, int] = {}
_evaluation: dict | None = None


def _enter(key_id):
    with _guard:
        _requests[key_id] = _requests.get(key_id, 0) + 1


def _leave(key_id):
    with _guard:
        _requests[key_id] -= 1
        if not _requests[key_id]:
            del _requests[key_id]


@contextmanager
def request(key_id):
    _enter(key_id)
    try:
        yield
    finally:
        _leave(key_id)


def in_flight(key_id):
    with _guard:
        return key_id in _requests


def any_request():
    """Does any line wait for an answer of this process? Work in the background goes on after it."""
    return bool(_requests)


def evaluating(future, key_id, project_id):
    """The photo of this key holds the line evaluation until ``future`` is done."""
    global _evaluation
    mine = dict(keyId=key_id, projectId=project_id, since=time.time(), started=time.monotonic())
    _enter(key_id)
    with _guard:
        _evaluation = mine

    def ended(_):
        global _evaluation
        with _guard:
            if _evaluation is mine:
                _evaluation = None
        _leave(key_id)

    future.add_done_callback(ended)


def stuck(now=None):
    """The evaluation that does not end: ``{keyId, projectId, since, seconds}``, or None."""
    with _guard:
        found = _evaluation
    if found is None:
        return None
    seconds = (time.monotonic() if now is None else now) - found["started"]
    return dict(keyId=found["keyId"], projectId=found["projectId"], since=found["since"], seconds=seconds) if (
        seconds >= STUCK_SECONDS) else None
