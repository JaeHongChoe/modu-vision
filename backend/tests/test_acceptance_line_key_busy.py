"""Acceptance review: a line request that finds the line key store locked is told to try again.

Every line request checks its key in one small SQLite store and counts the use there. In the 200-request burst on a
busy server (the full backend suite running beside it) 7 requests waited past the store's lock wait and got a bare
server error. Such a request now gets the listener's ordinary refusal, 429 with the formal "try again" text: the key
was not checked, nothing was recorded, and the next request is served. Any other store error is still a fault.
"""
import sqlite3

import pytest

from backend.tests.test_team_server import ORIGIN, team  # noqa: F401

pytestmark = pytest.mark.usefixtures("opened_release")


def locked(name="database is locked", code=sqlite3.SQLITE_BUSY):
    error = sqlite3.OperationalError(name)
    error.sqlite_errorcode = code
    return error


def test_a_line_request_that_finds_the_key_store_locked_is_told_to_try_again(team, monkeypatch):
    from backend.api.v2 import line_keys

    app, client = team
    path = "/api/v2/projects/0123abcd/models/operating/infer"
    files = {"file": ("line.png", b"not checked", "image/png")}
    real = line_keys.authorize

    def busy(*args):
        raise locked()

    monkeypatch.setattr(line_keys, "authorize", busy)
    answered = client.post(path, headers={"Authorization": "Bearer k_unchecked"}, files=files)
    assert answered.status_code == 429, answered.text
    assert answered.json()["message"] == "요청이 너무 많습니다. 잠시 뒤 다시 시도하십시오."

    monkeypatch.setattr(line_keys, "authorize", real)
    again = client.post(path, headers={"Authorization": "Bearer k_unchecked"}, files=files)
    assert again.status_code == 401, again.text  # served: an unknown key is refused as before


def test_another_key_store_error_is_still_a_server_fault(team, monkeypatch):
    from fastapi.testclient import TestClient

    from backend.api.v2 import line_keys

    app, _ = team
    client = TestClient(app, base_url=ORIGIN, raise_server_exceptions=False)

    def broken(*args):
        raise locked("disk I/O error", sqlite3.SQLITE_IOERR)

    monkeypatch.setattr(line_keys, "authorize", broken)
    answered = client.post("/api/v2/projects/0123abcd/models/operating/infer",
                           headers={"Authorization": "Bearer k_unchecked"},
                           files={"file": ("line.png", b"not checked", "image/png")})
    assert answered.status_code == 500


def test_the_busy_check_reads_the_result_code_not_the_text(team, monkeypatch):
    """An error that says "locked" with another result code (SQLITE_LOCKED, a table lock) is not taken for busy."""
    from fastapi.testclient import TestClient

    from backend.api.v2 import line_keys

    app, _ = team
    client = TestClient(app, base_url=ORIGIN, raise_server_exceptions=False)

    def table_locked(*args):
        raise locked("database table is locked", sqlite3.SQLITE_LOCKED)

    monkeypatch.setattr(line_keys, "authorize", table_locked)
    answered = client.post("/api/v2/projects/0123abcd/models/operating/infer",
                           headers={"Authorization": "Bearer k_unchecked"},
                           files={"file": ("line.png", b"not checked", "image/png")})
    assert answered.status_code == 500
