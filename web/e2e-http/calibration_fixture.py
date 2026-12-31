"""Seed a designated good/defect model and a confirmed first batch from the line, for day-one calibration.

The model is the saved classification seed of evaluation_charts_fixture with a training pass cut-off (passGate).
The first batch is written to the decision store as people's confirmations: 200 good photos the model passes or
holds, 30 good photos the model calls defects at 0.60 to 0.89 (rejected without a person at the default 0.60),
and 40 defects the model calls defects at 0.95 and above. Prints the project id.
"""
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from backend.tests.model_fixture import write_model
from backend.api.v2 import decision_records as ledger
from backend.api.v2 import model_binding, store
from backend.main import create_app

from .evaluation_charts_fixture import classification, project_of
from .evaluation_fixture import MODEL, record_files, save_scores


def batch():
    return ([("OK", "OK", .99)] * 120 + [("OK", "OK", .9) for _ in range(80)]
            + [("OK", "NG", .6 + i * .01) for i in range(30)] + [("NG", "NG", .95 + i * .001) for i in range(40)])


def pause(db, model, now):
    from backend.api.v2 import calibration
    calibration.schema(db)
    db.execute("insert into mes.reject_safety values(?,?)",
               (model, json.dumps(dict(since=0., suspended=True, suspendedAt=now.isoformat()))))


def pending_review(project, now, receipt, *, deleted):
    """A pending inspection before a later confirmed reject. ``deleted``: an old installation removed the pending one."""
    from backend.api.v2 import field_evidence, inspection
    earlier, later = "a" * 32, "b" * 32
    if deleted:
        with store.transaction(project) as state:
            state.setdefault("archivedInspections", {})[earlier] = dict(
                at=now.isoformat(), modelId=MODEL, deletedAt=now.isoformat())
    cfg = inspection.run_policy(project, MODEL, store.read_state(project))["fieldConfig"]
    with ledger.connection(store.v2_dir(project)) as db:
        for i, run in enumerate((earlier, later)):
            digest = run * 2
            at = (now - timedelta(seconds=2 - i)).isoformat()
            assignment = field_evidence.assign(db, cfg, digest, run, "run", None, False, not i,
                                               photo_score=.99, rejected=bool(i))
            ledger.save(db, dict(receipt, project=project["id"], modelId=MODEL, decisionId=run + "-1",
                                 time=at, name=f"review-{i}.png", photoHash=digest, runId=run, rowId=1,
                                 reasons=[], fieldAssignment=assignment, humanVerdict="NG" if i else None,
                                 modelVerdict="NG" if i else "REVIEW", verdict="불합격" if i else "재검",
                                 overrideHistory=[dict(pid=1, revision=1, event="decision", previous=None, at=at, actor="first",
                                                       decision="NG")] if i else []))


def seed(project_dir, *, no_safe_cutoff=False, only_good=False, perfect=False, paused=False, conflict=False,
         deleted=False, waiting=False, caught=False, one_pass=False, held_out=False):
    from backend.tests.test_operating_model import mark_designated

    app = create_app(project_dir=project_dir)
    api = TestClient(app, headers={"X-Vision-Token": app.state.api_token})
    try:
        project_id = classification(api, project_dir, caught=caught, held_out=held_out)
    finally:
        api.close()
    project = project_of(project_dir, project_id)
    meta = Path(project["models_dir"]) / MODEL / "model_meta.json"
    # Highest good score is .97. Keep one candidate before the project hold when testing workload ranges.
    write_model(meta.parent, passGate={"normalClass": "OK", "cutoff": 1. if perfect else .96 if one_pass else .98})
    if perfect:
        scores = meta.with_name("validation_scores.json")
        labels = [row[0] for row in json.loads(scores.read_text())]
        # The score immediately below 1 must not appear among automatic passes.
        save_scores(meta.parent, [[label, label, 1. if i else .999999999] for i, label in enumerate(labels)])
    record_files(project, MODEL)
    mark_designated(project_dir, project_id, MODEL)
    # This fixture has real model files. Save the same identity as designation before the field rows arrive.
    files = model_binding.identity(project, MODEL)
    with store.transaction(project) as state:
        model_binding.record(state, MODEL, files, "designation")
    rows = batch()[:120] if only_good else batch()
    now = datetime.now(timezone.utc)
    # Include the public decision columns so a link can be checked against the real search results.
    receipt = dict(source="run", modelVersion=None, policy=None, policyVersion=None, regions=[])
    with ledger.connection(store.v2_dir(project)) as db:
        if paused:
            pause(db, MODEL, now)
        for i, (truth, prediction, score) in enumerate(rows):
            if no_safe_cutoff and truth == "OK" and prediction == "NG":
                score = 1.
            at = (now - timedelta(minutes=len(rows) - i)).isoformat()
            if conflict and i == len(rows) - 1:
                # Repeated photo with opposite decisions at an indistinguishable instant.
                at = (now - timedelta(minutes=len(rows))).isoformat()
                ledger.save(db, dict(receipt, decisionId="duplicate", time=at, modelId=MODEL, project=project_id, reasons=[],
                                     photoHash=f"{0:064x}", humanVerdict="NG", modelVerdict="REVIEW",
                                     overrideHistory=[dict(pid=1, revision=1, event="decision", previous=None, at=at, decision="NG",
                                                           actor="inspector")], prediction="OK", score=.99,
                                     verdict="불합격", name="repeat.png"))
            ledger.save(db, dict(receipt, decisionId=f"line-{i}", time=at, modelId=MODEL, project=project_id, reasons=[],
                                 photoHash=f"{i:064x}", humanVerdict=truth, modelVerdict="REVIEW",
                                 overrideHistory=[dict(pid=i, revision=1, event="decision", previous=None, at=at, decision=truth,
                                                      actor="inspector")],
                                 prediction=prediction, score=score, verdict="합격" if truth == "OK" else "불합격",
                                 name=f"line-{i:04}.png"))
    if deleted or waiting:
        pending_review(project, now, receipt, deleted=deleted)
    return project_id


if __name__ == "__main__" and "--pause-existing" in sys.argv:
    test_project = project_of(sys.argv[1], sys.argv[3])
    assert store.metadata(test_project)[0]["activeModelId"] == sys.argv[4]
    with ledger.connection(store.v2_dir(test_project)) as connection:
        pause(connection, sys.argv[4], datetime.now(timezone.utc))
elif __name__ == "__main__":
    print(json.dumps(dict(project=seed(sys.argv[1], no_safe_cutoff="--hold" in sys.argv,
                                       only_good="--good" in sys.argv, perfect="--perfect" in sys.argv,
                                       deleted="--deleted-review" in sys.argv, waiting="--waiting-review" in sys.argv,
                                       paused="--paused" in sys.argv, conflict="--conflict" in sys.argv,
                                       held_out="--held-out" in sys.argv, caught="--caught" in sys.argv,
                                       one_pass="--one-pass" in sys.argv), model=MODEL)))
