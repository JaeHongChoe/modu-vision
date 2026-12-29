"""Review assignments, searchable decisions and evidence must agree after an input-format upgrade."""

import csv
import io
import json
import sqlite3
from contextlib import closing

import pytest

from backend.api.v2 import decision_records, field_evidence, inspection, inspection_counts, original_input
from backend.tests.photo_shown import look
from backend.tests.test_api_v2 import png, server
from backend.tests.test_field_evidence import config
from backend.tests.test_inspection_runs import terminal
from backend.tests.test_photo_input_safety import photo

# The stops of a model's own pass are the subject: with the value closed they would hold for the lock alone.
pytestmark = pytest.mark.usefixtures("opened_release")


@pytest.mark.parametrize("cause", ["model", "photo"])
def test_upgrade_retracts_an_accept_before_queue_export_or_training(server, monkeypatch, cause):
    app, api = server
    pid = api.post("/api/v2/projects", json=dict(name="이전 판정", variant="goodbad", normalLabel="OK")).json()["id"]
    base = f"/api/v2/projects/{pid}"
    for label in ("OK", "NG"):
        api.post(base + "/labels", json={"name": label}).raise_for_status()
    with monkeypatch.context() as old:
        old.setattr(original_input, "representation_error", lambda _: None)
        old.setattr(inspection.routes, "_model", lambda *args, **kwargs: None)
        old.setattr(inspection.routes, "_predict", lambda *a, **kw: dict(
            prediction="OK", confidence=1, verdict="REVIEW", reason="pass_candidate_held"))
        image = ("valid.png", png(71)) if cause == "model" else ("depth.tif", photo("TIFF", True))
        jid = api.post(base + "/models/test/inspections/upload", files={"files": image}).json()["id"]
        run = base + "/inspections/" + jid
        before = terminal(api, run)
        item, = api.get(run + "/photos").json()["items"]
        target = f"{run}/photos/1/decision"
        look(api, run, 1)
        accepted = api.post(target, json=dict(revision=item["decisionRevision"],
                            policyRevision=before["policyRevision"], decision="OK")).json()
        assert accepted.get("decision") == "OK", accepted
        assert api.get(base + "/review").json()["items"] == []
    did = jid + "-1"
    path, = app.state.project_dir.glob(f"*-{pid}/v2/catalog.sqlite")
    root = path.parent / "inspections" / jid
    with inspection.connection(root) as db:
        db.execute("drop index if exists invalidated_input_ids")
        db.execute("drop index if exists invalidated_model_ids")
        if cause == "model":
            db.execute("drop table if exists withdrawn_records")
        original = db.execute("select result from photos").fetchone()[0]
        old_decisions = list(db.execute("select * from decisions"))
    with closing(sqlite3.connect(path)) as db, db:
        if cause == "model":
            model = dict(kind="training", last_state="done", inputFormatBlocked=True)
            db.execute("insert into jobs values ('test',0,0,?)", (json.dumps(model),))
    cfg = config(model="test")
    with decision_records.connection(path.parent) as db:
        # An old confirmation also contributed to the automatic-pass evidence.
        row = json.loads(db.execute("select body from mes.decisions where id=?", (did,)).fetchone()[0])
        if cause == "photo":
            row.pop("rowId")  # An older decision without a row ID must not recover the withdrawn score.
        row["fieldAssignment"] = field_evidence.assign(db, cfg, row["photoHash"], "part", jid, None, False, True,
                                                       photo_score=.99)
        decision_records.save(db, row)
        assert field_evidence.read(db, cfg["key"])["confirmedGood"] == 1
        history = db.execute("select body from mes.decisions where id=?", (did,)).fetchone()[0]
        assert json.loads(history)["verdict"] == "합격"
        notifications = db.execute("select count(*) from mes.outbox").fetchone()[0]
    original_input._header_issue.cache_clear()
    # No need for an operator to open the inspection before receiving assignments.
    inspection.recover_watches(app)
    inspection.recover_watches(app)
    queue = api.get(base + "/review").json()["items"]
    assert [row["photoId"] for row in queue] == ["1"]
    assert queue[0].get("defectScore") is None
    record, = api.get(base + "/decisions").json()["items"]
    reason = "legacy_model_inputs" if cause == "model" else "unsupported_depth"
    assert record["verdict"] == "재검" and record["reasons"] == [reason]
    assert record["overrideHistory"] == json.loads(history)["overrideHistory"]
    assert record["regions"] == [] and not record.get("fieldAssignment")
    assert api.get(base + "/decisions?reviewedOnly=true").json()["items"] == []
    saved, = csv.DictReader(io.StringIO(api.get(base + "/decisions?format=csv").content.decode("utf-8-sig")))
    assert saved["판정"] == "재검"
    with decision_records.connection(path.parent) as db:
        assert field_evidence.read(db, cfg["key"])["confirmedGood"] == 0
        current = json.loads(db.execute("select body from mes.decisions where id=?", (did,)).fetchone()[0])
        assert current["rowId"] == 1 and current["runId"] == jid
        assert db.execute("select count(*) from mes.outbox").fetchone()[0] == notifications
        assert db.execute("select final,human,would_pass from mes.trend_facts where id=?", (did,)).fetchone() == ("R", None, None)
    with inspection.connection(root) as db:
        assert db.execute("select result from photos").fetchone()[0] == original
        assert list(db.execute("select * from decisions")) == old_decisions
        assert db.execute("select body from withdrawn_records where pid=1").fetchone()[0] == history
    for url, data in [
        ("/field/candidates", dict(decisionId=did, decisionRevision=accepted["decisionRevision"])),
        ("/field/holdout", dict(decisionIds=[did], decisionRevisions={did: accepted["decisionRevision"]})),
    ]:
        response = api.post(base + url, json=data)
        assert response.status_code == 409 and response.json()["code"] == "needs_review"

    status = api.get(run).json()
    assert status["reviewCount"] == status["needsReviewCount"] == 1
    body = dict(revision=accepted["decisionRevision"], policyRevision=status["policyRevision"], decision="NG")
    if cause == "photo":
        body["closureReason"] = "촬영 형식 확인"
    closed = api.post(target, json=body).json()
    assert closed["decision"] == "NG"
    inspection_counts.ensure(root)
    inspection.recover_watches(app)
    record, = api.get(base + "/decisions").json()["items"]
    assert record["verdict"] == "불합격" and len(record["overrideHistory"]) == 2
    assert not record.get("prediction") and record.get("modelWouldPass") is None
    assert record.get("fieldAssignment") is None and not record["regionDecisions"]
    with decision_records.connection(path.parent) as db:
        evidence = field_evidence.read(db, cfg["key"])
        assert evidence["confirmedGood"] == evidence["caught"] == 0
        assert db.execute("select would_pass from mes.trend_facts where id=?", (did,)).fetchone() == (None,)
    assert api.get(base + "/review").json()["items"] == []
    assert api.delete(target, params=dict(revision=closed["decisionRevision"],
                                          policyRevision=status["policyRevision"])).json()["needsReview"]
    assert api.get(base + "/decisions").json()["items"][0]["verdict"] == "재검"
    assert api.get(base + "/review").json()["items"][0]["photoId"] == "1"


@pytest.mark.parametrize("would_pass", [False, True])
def test_withdrawal_removes_favorable_evidence_and_preserves_an_audit_stop(tmp_path, would_pass):
    cfg = config()
    with decision_records.connection(tmp_path) as db:
        db.execute("create table withdrawn_records(pid integer primary key, body text)")
        assigned = field_evidence.assign(db, cfg, "photo", "part", "run", None, False, would_pass)
        assigned.update(stream="audit", sampled=True, rejected=not would_pass)
        at = "2026-01-01T00:00:00+00:00"
        record = dict(decisionId="run-1", source="watch", time=at, modelId="m", runId="run", rowId=1,
                      project="p", fieldAssignment=assigned, photoHash="photo", reasons=["operator_decision"],
                      humanVerdict="NG", verdict="불합격", overrideHistory=[dict(
                          pid=1, event="decision", revision=1, previous=None, decision="NG", actor="first", at=at)])
        decision_records.save(db, record)
        before = field_evidence.read(db, cfg["key"])
        assert before["caught"] == int(not would_pass) and before["missed"] == int(would_pass)
        saved_config = decision_records.withdraw_prediction(db, "run", 1, "NG",
                                                           dict(inputIssue="multiple_frames", needsReview=False))
        field_evidence.recount_withdrawals(db, {cfg["key"]: saved_config})
        updated = json.loads(db.execute("select body from mes.decisions").fetchone()[0])
        assert updated["verdict"] == "불합격" and updated["fieldAssignment"]["excluded"]
        after = field_evidence.read(db, cfg["key"])
        assert after["caught"] == after["auditEligibleCaught"] == after["confirmedGood"] == 0
        assert after["observedPassMiss"] is would_pass
        if would_pass:
            assert after["unmeasuredPassMiss"] and field_evidence.permission(cfg, after)["reviewAllNormal"]
