"""The stopped-service comparison still has readers and a writer in the release it asks."""
from contextlib import closing
import sqlite3
from types import SimpleNamespace

from fastapi import FastAPI, UploadFile
from fastapi.testclient import TestClient
import pytest

from backend import upgrade_comparison as comparison
from backend.api.v2.errors import install_error_handlers
from backend.tests.test_crosscheck_upgrade_merge_2026_12_28 import _comparison_project
from backend.tests.test_upgrade_comparison import NEXT, tool


@pytest.mark.parametrize("question", ["preview", "predict"])
@pytest.mark.parametrize("hold", ["short", "persistent", "slow_request"])
def test_upgrade_waits_for_record_file(tmp_path, monkeypatch, capsys, question, hold):
    data, photos = _comparison_project(tmp_path, count=1)
    ledger = data / "projects" / "p1" / "v2" / "line-decisions.sqlite"
    api = FastAPI()
    install_error_handlers(api)
    waits, attempts, now = [], [], 0

    def read(which):
        nonlocal now
        if which == question and ledger.exists():
            attempts.append(now)
            if hold == "slow_request":
                now += 11
            with closing(sqlite3.connect(ledger, timeout=0)) as reader:
                reader.execute("select count(*) from decisions").fetchone()

    @api.get("/api/v2/projects/p1/models/m1/designation-preview")
    def preview():
        read("preview")
        return dict(passCriterion=dict(rule="stored_evaluation"))

    @api.post("/api/v2/projects/p1/models/m1/predict")
    def predict(file: UploadFile):
        assert file.filename == photos[0]["name"] and file.file.read() == b"photo-bytes-0"
        read("predict")
        return dict(verdict="OK", confidence=.95)

    class Answers(comparison.Answers):
        def __init__(self, _):
            self.client, self.device = client, "cpu"
            self.recover = lambda model: None

    def sleep(seconds):
        nonlocal now
        waits.append(seconds)
        now += seconds
        if hold == "short":
            writer.commit()

    monkeypatch.setattr(comparison, "Answers", Answers)
    monkeypatch.setattr(comparison, "time", SimpleNamespace(monotonic=lambda: now, sleep=sleep))
    monkeypatch.setenv("MODU_UPGRADE_COMPARISON", "1")
    before = tmp_path / "before.json"
    with TestClient(api) as client:
        assert tool(data, "capture", NEXT, before) == 0
        with closing(sqlite3.connect(ledger)) as writer:
            writer.execute("create table decisions(id text)")
            writer.execute("begin exclusive")
            status = tool(data, "compare", before)
    if hold == "short":
        assert status == 0 and attempts == [0, 5] and waits == [5]
        report, = comparison.recent(data)
        assert report["result"] == "passed" and report["models"][0]["unchanged"] == 1
    else:
        assert status == comparison.BUSY and not comparison.recent(data)
        assert attempts == ([0, 16] if hold == "slow_request" else [0, 5, 10, 15, 20, 25])
        assert waits == [5] * (len(attempts) - 1)
        output = capsys.readouterr().err
        assert "서버가 바빠" in output and "업그레이드를 다시 시도" in output and "30초" in output
