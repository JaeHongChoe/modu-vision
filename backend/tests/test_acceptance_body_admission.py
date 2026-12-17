"""Acceptance review: the team listener reads a request body with a deadline, without holding it in memory.

The listener reads the declared body before any handler runs, so a client that announces more than it sends is cut
off. The deadline is 30 seconds plus one second per MiB: an import batch of a few hundred MiB over a slow line still
arrives, a stalled one does not. A body over 1 MiB waits in a temporary file, so concurrent large uploads do not
each take their size in memory. The listener is driven directly over ASGI with a clock that advances one second per
received chunk; no socket is opened.
"""
import asyncio
import hashlib
import io
import random
import tracemalloc
import types

from backend.team_server import COOKIE
from backend.tests.test_team_server import ORIGIN, login, team  # noqa: F401

MIB = 1024 ** 2


def drive(app, path, cookie, csrf, chunks, declared, clock, stall_after=None):
    """POST ``chunks`` to ``path`` as one HTTP request; each receive advances ``clock`` by a second (or by an hour
    after ``stall_after`` chunks). Returns the response status."""
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "https",
             "path": path, "raw_path": path.encode(), "query_string": b"", "root_path": "",
             "headers": [(b"host", b"team.test"), (b"origin", ORIGIN.encode()), (b"x-csrf-token", csrf.encode()),
                         (b"cookie", f"{COOKIE}={cookie}".encode()), (b"content-type", b"application/octet-stream"),
                         (b"content-length", str(declared).encode())],
             "client": ("127.0.0.1", 50000), "server": ("team.test", 443)}
    sent, answer = iter(enumerate(chunks)), {}

    async def receive():
        index, chunk = next(sent, (None, None))
        clock[0] += 3600 if stall_after is not None and index is not None and index >= stall_after else 1
        if chunk is None:
            await asyncio.sleep(0)
            return {"type": "http.request", "body": b"", "more_body": False}
        return {"type": "http.request", "body": chunk, "more_body": index < len(chunks) - 1}

    async def send(message):
        if message["type"] == "http.response.start":
            answer["status"] = message["status"]

    asyncio.run(app(scope, receive, send))
    return answer["status"]


def test_a_large_body_over_a_slow_line_arrives_and_a_stalled_one_is_cut_off(team, monkeypatch):
    import backend.team_server as team_server

    app, client = team
    headers = login(client, "admin")
    cookie, csrf = client.cookies.get(COOKIE), headers["X-CSRF-Token"]
    clock = [1000.0]
    monkeypatch.setattr(team_server, "time", types.SimpleNamespace(monotonic=lambda: clock[0], time=__import__("time").time))
    # No such project: the core answers 404 from the path, before any handler reads the body. Anything else than 404
    # here is the listener's own answer about the body.
    path = "/api/v2/projects/0000abcd/imports"
    chunks = [bytes([index % 251]) * MIB for index in range(48)]  # 48 MiB, one MiB per simulated second

    tracemalloc.start()
    try:
        status = drive(app, path, cookie, csrf, chunks, 48 * MIB, clock)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert status == 404, status  # 48 seconds is past 30, but within 30 + 48
    assert peak < 16 * MIB, f"the body was held in memory: peak {peak / MIB:.1f} MiB"

    # The same body, stalled after 8 MiB: refused with 408 once the deadline passes.
    assert drive(app, path, cookie, csrf, chunks, 48 * MIB, clock, stall_after=8) == 408
    # A client that ends early (sends 2 MiB of a declared 3 MiB) gets 400.
    assert drive(app, path, cookie, csrf, chunks[:2], 3 * MIB, clock) == 400


def test_a_body_over_one_mebibyte_reaches_the_handler_intact(team, tmp_path):
    """A photo of a few MiB goes through the temporary file and is stored byte for byte."""
    from PIL import Image

    app, client = team
    headers = login(client, "admin")
    project = client.post("/api/v2/projects", headers=headers,
                          json={"name": "큰 본문", "task": "classification"}).json()["id"]
    noise = random.Random(7).randbytes(1200 * 1200 * 3)
    buffer = io.BytesIO()
    Image.frombytes("RGB", (1200, 1200), noise).save(buffer, format="PNG", compress_level=0)
    photo = buffer.getvalue()
    assert len(photo) > 3 * MIB
    sent = client.post(f"/api/v2/projects/{project}/imports", headers=headers,
                       files=[("files", ("OK-big.png", photo, "image/png"))], data={"relativePaths": ["OK/OK-big.png"]})
    assert sent.status_code == 202, sent.text
    from backend.tests.fault_harness import photo_rows, wait_job

    assert wait_job(client, headers, project, sent.json()["id"])["state"] == "done"
    assert len(photo_rows(client, headers, project)) == 1
    (stored,) = (tmp_path / "projects").glob(f"*{project}/v2/photos/*/OK-big.png")
    assert hashlib.sha256(stored.read_bytes()).hexdigest() == hashlib.sha256(photo).hexdigest()


def test_a_body_that_finds_no_room_in_the_temporary_folder_is_refused_as_a_full_disk(team, monkeypatch):
    """The body waits in a temporary file; when that folder is full the answer is the free-space refusal (507), not a
    server fault, and the next request is served."""
    import errno
    import tempfile

    app, client = team
    headers = login(client, "admin")
    cookie, csrf = client.cookies.get(COOKIE), headers["X-CSRF-Token"]
    real = tempfile.SpooledTemporaryFile

    class Full(real):
        def write(self, data):
            if self.tell() + len(data) > MIB:
                raise OSError(errno.ENOSPC, "No space left on device")
            return super().write(data)

    monkeypatch.setattr(tempfile, "SpooledTemporaryFile", Full)
    chunks = [b"x" * MIB for _ in range(3)]
    clock = [0.0]
    assert drive(app, "/api/v2/projects/0000abcd/imports", cookie, csrf, chunks, 3 * MIB, clock) == 507
    monkeypatch.setattr(tempfile, "SpooledTemporaryFile", real)
    assert client.get("/api/session/me").status_code == 200
