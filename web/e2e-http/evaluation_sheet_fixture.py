"""Seed a designated good/defect model and inspected new parts for the evaluation sheet (품목 평가표).

The model and its input manifest are the saved classification seed of evaluation_charts_fixture. The inspected parts are
written to the decision store as confirmations of the policy in force: 100 defective parts the model held or rejected
and 60 good parts, one every three minutes. They are photos of one folder inspection, deleted since, each part in a
subfolder of its own: the name of that folder stands for the part number. (No line records: this release opens no data folder with one.)
``--missed`` adds one defective part the model would pass, ``--waiting`` two photos nobody has judged, ``--few`` keeps
only five defective parts, ``--unnumbered`` puts seven of the defective photos in no subfolder. The pixels of every photo
are stored as an inspection stores them.
Prints the project id. ``--crowded`` prints instead the HTML report of a sheet with every line its signed page can carry,
made in an installation of its own: a restore belongs to the data folder that the other tests share.
"""
import hashlib
import json
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.tests.model_fixture import write_model
from backend.api.v2 import decision_records as ledger
from backend.api.v2 import drift_watch, evaluation_newness, field_evidence, inspection, store
from backend.main import create_app

from .evaluation_charts_fixture import classification, project_of
from .evaluation_fixture import MODEL


def parts(missed, waiting, few):
    """(person's verdict, the model would pass it, score)"""
    rows = [("NG", False, .97)] * (5 if few else 100) + [("OK", True, .995)] * 60
    return rows + [("NG", True, .999)] * missed + [(None, True, .99)] * (2 * waiting)


def seed(project_dir, *, missed=False, waiting=False, few=False, unnumbered=False, extra=()):
    from backend.tests.test_operating_model import mark_designated

    app = create_app(project_dir=project_dir)
    api = TestClient(app, headers={"X-Vision-Token": app.state.api_token})
    try:
        project_id = classification(api, project_dir, caught=True)
    finally:
        api.close()
    project = project_of(project_dir, project_id)
    meta = Path(project["models_dir"]) / MODEL / "model_meta.json"
    write_model(meta.parent, passGate={"normalClass": "OK", "cutoff": .98})
    mark_designated(project_dir, project_id, MODEL)
    now = datetime.now(timezone.utc)
    rows = parts(missed, waiting, few)
    start = now - timedelta(minutes=3 * len(rows) + 5)
    run = uuid4().hex
    with store.transaction(project) as state:
        for entry in state["designationHistory"]:
            entry["at"] = (start - timedelta(hours=1)).isoformat()
        state.pop(store.CRITERION_EVENTS, None)
        # A pass counts only while its inspection is there or a person deleted it. Of a deleted one the ledger keeps the records.
        state.setdefault("archivedInspections", {})[run] = dict(deletedAt=now.isoformat())
    digests = [hashlib.sha256(f"{project_id}/{i}".encode()).hexdigest() for i in range(len(rows))]
    evaluation_newness.put(project, {digest: ("file:" + digest, "shown:" + digest) for digest in digests})
    state = store.read_state(project)
    policy = inspection.freeze_policy(project_of(project_dir, project_id), MODEL)["policy"]
    config = inspection.run_policy(project, MODEL, state)["fieldConfig"]
    assert config, "no field policy"
    controls = field_evidence.current_controls(config, state, stream=drift_watch.ANY_INPUT)

    def said(row, at, decision, **more):
        return dict(pid=row, revision=1, event="decision", previous=None, at=at, decision=decision, actor="inspector",
                    act=dict(kind="decide", verdict=decision), **more)   # without it a good may be a repeated one

    with ledger.connection(store.v2_dir(project)) as db:
        def photo(row, at, digest, part, candidate, score, truth, name, history):
            moment = datetime.fromisoformat(at).timestamp()
            assignment = field_evidence.assign(db, controls, digest, part, run, None, False, candidate,
                                               photo_score=score, received_at=moment)
            assignment.update(assignedAt=moment)
            return dict(source="run", runId=run, rowId=row, decisionId=f"{run}-{row}", modelVersion=None, policy=policy,
                        policyVersion="p", regions=[], time=at, modelId=MODEL, project=project_id,
                        reasons=["low_confidence"], photoHash=digest, pixels="shown:" + digest,
                        fieldAssignment=assignment, name=f"{part}/{name}" if part else name, modelVerdict="REVIEW",
                        modelWouldPass=candidate, initialVerdict="재검",
                        prediction="OK" if candidate else "NG", score=score, humanVerdict=truth,
                        verdict={"OK": "합격", "NG": "불합격", None: "재검"}[truth], overrideHistory=history)

        for i, (truth, candidate, score) in enumerate(rows):
            at = (start + timedelta(minutes=3 * i)).isoformat()
            ledger.save(db, photo(i + 1, at, digests[i], None if unnumbered and i < 7 else f"SYN-{i:04}", candidate, score,
                                  truth, f"part-{i:04}.png", [said(i + 1, at, truth, visibleMs=4500)] if truth else []))
        for i, changes in enumerate(extra):
            at, row = (start + timedelta(minutes=i + 1)).isoformat(), len(rows) + i + 1
            record = photo(row, at, hashlib.sha256(f"{project_id}/extra-{i}".encode()).hexdigest(), f"EXTRA-{i}", True, .999,
                           "NG", f"extra-{i}.png", [said(row, at, "NG")])
            ledger.save(db, record | changes(record))
    return project_id


def crowded(folder):
    """The report of a sheet that is held for many reasons and reaches back over a restore."""
    from backend.team_restore import RESTORE_STATUS
    from backend.tests.test_api_v2_reports import files

    now = datetime.now(timezone.utc)
    undone = (lambda row: [
        dict(pid=row, at=now.isoformat(), actor="first", decision="NG", previous=None, revision=1, event="decision"),
        dict(pid=row, at=now.isoformat(), actor="first", decision=None, previous="NG", event="undo", revision=2)])
    project = seed(folder + "/projects", missed=True, waiting=True, unnumbered=True, extra=(
        # one more miss, of a part that was caught in another photo
        lambda record: dict(fieldAssignment=dict(record["fieldAssignment"], group="SYN-0050")),
        lambda record: dict(humanVerdict=None, verdict="재검", overrideHistory=undone(record["rowId"])),
        lambda record: dict(modelWouldPass=False, prediction="NG", time=(now - timedelta(days=9)).isoformat(),
                            fieldAssignment=dict(record["fieldAssignment"], wouldPass=False),
                            policy=dict(record["policy"], inspectionRegion=dict(digest="another", revision=1))),
    ))
    (Path(folder) / "backups").mkdir(exist_ok=True)
    (Path(folder) / "backups" / RESTORE_STATUS).write_text(json.dumps(dict(
        finishedAt=now.isoformat(), snapshotAt=(now - timedelta(days=1)).isoformat(), verified=True,
        decisionFilesVerified=True, undatedDecisions=0, projects=1, photos=0, models=0, decisions=0, modelFiles=0)))
    app = create_app(project_dir=folder + "/projects")
    api = TestClient(app, headers={"X-Vision-Token": app.state.api_token})
    base = f"/api/v2/projects/{project}"
    try:
        seen = api.get(base + "/evaluation-sheet-preview").json()
        made = api.post(base + "/evaluation-sheets", json=dict(expected=seen["inputs"])).json()
        html = files(api, api.post(f"{base}/evaluation-sheets/{made['id']}/reports"))[0]
        return dict(html=html, holds=[hold["code"] for hold in made["holds"]], unanswered=made["misses"]["unanswered"])
    finally:
        api.close()


if __name__ == "__main__":
    if "--crowded" in sys.argv:
        with tempfile.TemporaryDirectory(dir=Path(sys.argv[1]).parent) as folder:
            print(json.dumps(crowded(folder)))
        sys.exit()
    print(json.dumps(dict(project=seed(sys.argv[1], missed="--missed" in sys.argv, waiting="--waiting" in sys.argv,
                                       few="--few" in sys.argv, unnumbered="--unnumbered" in sys.argv))))
