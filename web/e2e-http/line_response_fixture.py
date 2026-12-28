"""Line response notes as the team server's own recorder writes them. Arguments: projects folder, project id, line
key id (or ``damage`` to replace the notes by a file that is no database). With a fourth argument ``fast`` a second
line sends 100 photos 0.4 s apart instead, with ``bare`` four photos come without a deadline, with ``lost`` two
requests are marked as not recorded.

A quarter of an hour ago the line sent 24 judged photos 1.5 s apart; 12 more met a photo being judged and were
answered busy at once. One request each was late, over its deadline, repeated and over the key's limit."""
from contextlib import closing
import json
import sqlite3
import sys
import time

from backend import line_timing

VERDICT = dict(verdict="재검", policyVersion="v", reasons=["low_confidence"])


def main(projects, project, key, pace=None):
    path = line_timing.store_path(projects)
    if key == "damage":
        for name in (path.name + "-wal", path.name + "-shm"):
            path.with_name(name).unlink(missing_ok=True)
        path.write_bytes(b"not a database" * 100)
        return
    if pace == "lost":
        for ago in (400, 500):
            line_timing.RECORDER.lose(path, project, time.time() - ago)
        return written(path)
    begin = time.time() - (900 if pace is None else 600)
    number = iter(range(1000 * (None, "fast", "bare").index(pace), 10_000))

    def note(at, ms, body, status=200, slot=None, stored=False, deadline=5.0):
        line_timing.RECORDER.put(path, "request", dict(
            id=f"{next(number):032x}", at=at, project=project, key=key, deadline=deadline, ms=ms, status=status,
            body=[json.dumps(body).encode()], commissioning=False, stored=stored, limited=status == 429,
            engine="judged" if slot is not None and body is VERDICT else None, slotMs=slot))

    if pace == "fast":
        for i in range(100):
            note(begin + .4 * i, 300, VERDICT, slot=250)
    if pace == "bare":
        for i in range(4):
            note(begin + 200 + 2 * i, 800, VERDICT, slot=600, deadline=None)
    for i in range(24 if pace is None else 0):
        note(begin + 1.5 * i, 300 + i, VERDICT, slot=250)
        if i % 2:
            note(begin + 1.5 * i + .01, 4, dict(verdict="재검", reasons=["inference_busy"]))
    if pace is None:
        others(note, begin)
    written(path)


def written(path):
    """As if one server had recorded since long ago: this process is neither its start nor a second server."""
    assert line_timing.RECORDER.flush(30)
    with closing(sqlite3.connect(path, timeout=10)) as db, db:
        db.execute("delete from gaps where reason in ('start','stopped')")


def others(note, begin):
    note(begin + 60, 5600, VERDICT, slot=250)
    note(begin + 70, 5010, dict(verdict="재검", reasons=["timeout"]), slot=5200)
    note(begin + 80, 3, VERDICT, stored=True)
    note(begin + 90, 1, dict(code="rate_limited"), status=429)


if __name__ == "__main__":
    main(*sys.argv[1:])
