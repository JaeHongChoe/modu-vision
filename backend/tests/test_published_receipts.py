"""R799. Let each published writer make the ledger; the actual first notice is the oracle."""
from __future__ import annotations

import ast
from contextlib import closing, nullcontext
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import subprocess
from types import SimpleNamespace

import pytest

from backend.api.v2 import decision_records, field_reviews, inspection, operation_trends
from backend.tests.test_upgrade_receipt_history import warnings

FIRST = "1eb724fa74f1403d8def1695837ec59bdf05b1fe"
SECOND = "9613fe3bc07bfb9f0d597f2ab9cae844ef5ed432"
NO_FETCH = "Could not fetch the published notice writers from the public repository"


def writers(revision, directory):
    """Read only pinned releases. Use their decision and outbox writes, without
    importing their server, routers, transport, scoring or trend indexes."""
    values = dict(vars(decision_records), __package__="backend.api.v2")
    for module, names in [
        ("decision_records", {"attach", "_schema", "save", "inspection_reason", "has_decision_notes", "run_record",
                              "sorting_result", "withdraw_prediction", "_withdrawn_assignment", "connection"}),
        ("line_inference", {"confirm_line"}),
    ]:
        path = f"backend/api/v2/{module}.py"
        source = subprocess.run(["git", "show", f"{revision}:{path}"], cwd=Path(__file__).resolve().parents[2],
                                capture_output=True)
        if source.returncode:
            if os.environ.get("RECEIPT_FETCH_FAILED") == "1" and subprocess.run(
                    ["git", "cat-file", "-e", revision + "^{commit}"], cwd=Path(__file__).resolve().parents[2],
                    capture_output=True).returncode:
                pytest.skip(NO_FETCH)
            source.check_returncode()
        tree = ast.parse(source.stdout)
        tree.body = [f for f in tree.body if isinstance(f, ast.FunctionDef) and f.name in names]
        for function in tree.body:
            if function.name == "confirm_line":
                function.decorator_list = []
        exec(compile(tree, path, "exec"), values)
    old = SimpleNamespace(**values)
    fixture = SimpleNamespace(sync=lambda *a: None, update=lambda *a: None, refresh=lambda *a: None,
                              schema=field_reviews.schema, current_controls=lambda *a: {})
    values.update(decision_records=old, field_reviews=fixture, field_evidence=fixture,
                  reason_details=lambda *args: [], routes=SimpleNamespace(_project=lambda request: {}),
                  store=SimpleNamespace(v2_dir=lambda project: directory, metadata=lambda project: ({},),
                                        project_lock=lambda project: nullcontext()),
                  review_claims=SimpleNamespace(active_claim=lambda *a: {}, require_expected=lambda *a: None),
                  inspection=SimpleNamespace(actor=lambda request: "a", LABEL=inspection.LABEL))
    return old


@pytest.mark.parametrize("release", [FIRST, SECOND], ids=["December 4", "December 17"])
def test_each_published_first_notice(tmp_path, monkeypatch, release):
    old = writers(release, tmp_path)
    monkeypatch.setattr(operation_trends, "schema", lambda *args: None)
    monkeypatch.setattr(operation_trends, "record", lambda *args: None)
    photo, facts = {}, {}
    monkeypatch.setattr(inspection, "photo", lambda *a: photo)
    monkeypatch.setattr(inspection.carry, "read", lambda *a: facts)
    root = tmp_path / "inspections" / "run"
    root.mkdir(parents=True)
    expected = set()
    with closing(sqlite3.connect(root / "run.sqlite")) as db, db:
        db.row_factory = sqlite3.Row
        old.attach(db, tmp_path)
        db.execute("insert into mes.hook values(1,'','')")
        db.execute("create table main.decisions(pid,revision,event,previous,decision,actor,at)")
        db.execute("create table main.withdrawn_records(pid integer primary key,body text not null)")
        rows = [
            ("REVIEW", None, ["OK", None]), ("REVIEW", None, ["NG", "OK", "NG"]),
            ("OK", None, ["NG"]), ("OK", None, ["NG", None]), ("REVIEW", "OK", ["NG"]),
            ("REVIEW", None, ["NG"]), ("REVIEW", None, ["NG", None]), ("NG", None, []),
            ("REVIEW", None, []), ("OK", "NG", []), ("REVIEW", "NG", []),
        ]
        if release == SECOND:
            rows.extend([("OK", None, []), ("REVIEW", None, []), ("REVIEW", None, ["OK", "NG"])])
        for pid, (model, carried, words) in enumerate(rows, 1):
            key = f"run-{pid}"
            photo.update(id=pid, name="sample.png", verdict=model, decision=carried)
            facts.clear()
            if carried:
                facts.update(sourceRun="previous")
            spec = dict(modelId="m", mode="inspection")
            old.run_record(db, root, "p", spec, pid)
            if pid > 11:
                old.withdraw_prediction(db, "run", pid, None, dict(needsReview=True, modelInputIssue=True))
                # The photo is readable. A later human OK can be the first
                # pass even though the saved prediction was never a pass.
                facts.update(modelInputIssue=True)
            for revision, word in enumerate(words, 1):
                db.execute("insert into main.decisions values(?,?,?,?,?,?,?)",
                           (pid, revision, "decision" if word else "undo", photo["decision"], word, "a",
                            datetime.now(timezone.utc).isoformat()))
                photo.update(decision=word)
                facts.clear()
                if not word:
                    facts.update(needsReview=True)
                old.run_record(db, root, "p", spec, pid)
            sent = [json.loads(b)["verdict"] for b, in db.execute("select body from mes.outbox order by id")]
            assert sent and len(sent) == 1 + len(words)
            if "합격" in sent:
                expected.add(key)
            db.execute("delete from mes.outbox")
        assert expected == {f"run-{n}" for n in ([1, 2, 3, 4, 5, 12, 14] if release == SECOND else [1, 2, 3, 4, 5])}
    for key, first in (("line-1", "합격"), ("line-2", "재검")):
        with old.connection(tmp_path) as db:
            old.save(db, dict(source="api", decisionId=key, time=datetime.now(timezone.utc).isoformat(),
                              verdict=first, reasons=[], overrideHistory=[], fieldAssignment=dict(config={})))
            assert json.loads(db.execute("select body from mes.outbox").fetchone()[0])["verdict"] == first
            db.execute("delete from mes.outbox")
        old.confirm_line("p", key, SimpleNamespace(verdict="NG", revision=0, expectedClaim=None), None)
        with old.connection(tmp_path) as db:
            assert json.loads(db.execute("select body from mes.outbox").fetchone()[0])["verdict"] == "불합격"
            db.execute("delete from mes.outbox")
    expected.add("line-1")
    with old.connection(tmp_path) as db:
        for key, first, model in (("line-3", "재검", "REVIEW"), ("line-4", "불합격", "NG")):
            old.save(db, dict(source="api", decisionId=key, time=datetime.now(timezone.utc).isoformat(),
                              verdict=first, modelVerdict=model, reasons=[], overrideHistory=[]))
            assert json.loads(db.execute("select body from mes.outbox").fetchone()[0])["verdict"] == first
            db.execute("delete from mes.outbox")
        # One pass had already been offered when the service stopped.
        old.save(db, dict(source="api", decisionId="line-5", time=datetime.now(timezone.utc).isoformat(),
                          verdict="합격", modelVerdict="OK", reasons=[], overrideHistory=[]))
        db.execute("update mes.outbox set attempts=1")
        db.execute("delete from mes.decisions where id='line-5'")
        expected.add("line-5")
    monkeypatch.undo()
    assert set(warnings(tmp_path)) == expected


@pytest.mark.parametrize("word, expected", [(None, "재검"), ("A", "분류 · A")])
def test_the_first_sorting_writer_left_an_ordinary_review(tmp_path, monkeypatch, word, expected):
    """No sorting flag, and the predicted name was not part of the ledger yet."""
    from backend.tests.test_upgrade_receipt_history import confirm_offer

    old = writers(FIRST, tmp_path)
    root = tmp_path / "inspections" / "run"
    root.mkdir(parents=True)
    spec = dict(modelId="m", mode="sorting")
    with monkeypatch.context() as writing, closing(sqlite3.connect(root / "run.sqlite")) as db, db:
        writing.setattr(operation_trends, "schema", lambda *args: None)
        writing.setattr(operation_trends, "record", lambda *args: None)
        writing.setattr(inspection, "photo", lambda *a: dict(id=1, name="sample.png", verdict=None,
                                                              decision=word, prediction="A"))
        writing.setattr(inspection.carry, "read", lambda *a: {})
        db.row_factory = sqlite3.Row
        old.attach(db, tmp_path)
        db.execute("insert into mes.hook values(1,'','')")
        db.execute("create table run(spec text)")
        db.execute("insert into run values(?)", (json.dumps(spec),))
        old.run_record(db, root, "p", spec, 1)
        first = json.loads(db.execute("select body from mes.outbox").fetchone()[0])
        assert "sorting" not in first and "prediction" not in first and first["verdict"] == "재검"
        db.execute("delete from mes.outbox")
    assert warnings(tmp_path) == ["run-1"]
    decision_records.restore_sorting(first, tmp_path, {})
    assert first["verdict"] == expected
    confirm_offer(tmp_path, monkeypatch, expected)
