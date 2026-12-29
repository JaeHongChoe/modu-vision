"""An input page holds no snapshot, even when another project is added to the same store."""
from contextlib import contextmanager
import sqlite3

import pytest

from backend.api.v2 import line_keys, operations_status


def test_home_opens_keys_once_per_page_and_reads_changes(tmp_path, monkeypatch):
    folder = tmp_path / "projects"
    folder.mkdir()
    kid = line_keys.issue(folder, "a", "actor", "입고")["id"]
    original = line_keys.connect
    opened = []

    @contextmanager
    def observe(target):
        with original(target) as db:
            opened.append(db)
            yield db

    monkeypatch.setattr(line_keys, "connect", observe)
    with line_keys.input_page():
        assert line_keys.input_sources(folder, "a")[0][1] == 0
        assert line_keys.input_sources(folder, "b") == []
        assert len(opened) == 1
        assert line_keys.revoke(folder, "a", kid, "actor")
        assert line_keys.input_sources(folder, "a")[0][1] == 1
        assert len(opened) == 2  # a separate connection for the write
    with pytest.raises(sqlite3.ProgrammingError):
        opened[0].execute("select 1")
    with line_keys.input_page():
        assert line_keys.input_sources(folder, "a")[0][1] == 1
    assert len(opened) == 3


def test_absent_delivery_ledger_needs_no_scan(tmp_path, monkeypatch):
    project = dict(project_dir=str(tmp_path))
    monkeypatch.setattr(operations_status, "status", lambda *_a, **_kw: pytest.fail("unexpected status scan"))
    operations_status.queue_alerts(project)
    assert not (tmp_path / "v2").exists()
