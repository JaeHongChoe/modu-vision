"""Seed a designated good/defect model and inspected new parts for the evaluation sheet (품목 평가표).

The model and its input manifest are the saved classification seed of evaluation_charts_fixture. The inspected parts are
written to the decision store as confirmations of the policy in force: 100 defective parts the model held or rejected
and 60 good parts, one every three minutes. ``--missed`` adds one defective part the model would pass, ``--waiting``
two photos nobody has judged, ``--few`` keeps only five defective parts, ``--unnumbered`` sends seven of the defective
photos without a part number. The pixels of every photo are stored as an inspection stores them.
Prints the project id. ``--crowded`` prints instead the HTML report of a sheet with every line its signed page can carry,
made in an installation of its own: a restore belongs to the data folder that the other tests share.
"""
import hashlib
import json
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from backend.api.v2 import decision_records as ledger
from backend.api.v2 import evaluation_newness, inspection, store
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
    meta.write_text(json.dumps({"classes": ["NG", "OK"], "passGate": {"normalClass": "OK", "cutoff": .98}}))
    mark_designated(project_dir, project_id, MODEL)
    now = datetime.now(timezone.utc)
    rows = parts(missed, waiting, few)
    start = now - timedelta(minutes=3 * len(rows) + 5)
    with store.transaction(project) as state:
        for entry in state["designationHistory"]:
            entry["at"] = (start - timedelta(hours=1)).isoformat()
        state.pop(store.CRITERION_EVENTS, None)
    digests = [hashlib.sha256(f"{project_id}/{i}".encode()).hexdigest() for i in range(len(rows))]
    evaluation_newness.put(project, {digest: ("file:" + digest, "shown:" + digest) for digest in digests})
    policy = inspection.freeze_policy(project_of(project_dir, project_id), MODEL)["policy"]
    with ledger.connection(store.v2_dir(project)) as db:
        for i, (truth, candidate, score) in enumerate(rows):
            at = (start + timedelta(minutes=3 * i)).isoformat()
            ledger.save(db, dict(
                source="api", modelVersion=None, policy=policy, policyVersion="p", regions=[],
                decisionId=f"part-{i}", time=at, modelId=MODEL, project=project_id, reasons=["low_confidence"],
                photoHash=digests[i], partId=None if unnumbered and i < 7 else f"SYN-{i:04}",
                name=f"part-{i:04}.png", modelVerdict="REVIEW", modelWouldPass=candidate, initialVerdict="재검",
                prediction="OK" if candidate else "NG", score=score, humanVerdict=truth,
                verdict={"OK": "합격", "NG": "불합격", None: "재검"}[truth],
                overrideHistory=[dict(at=at, actor="inspector", decision=truth, previous=None, revision=1,
                                      visibleMs=4500)]
                if truth else []))
        for i, changes in enumerate(extra):
            at = (start + timedelta(minutes=i + 1)).isoformat()
            record = dict(
                source="api", modelVersion=None, policy=policy, policyVersion="p", regions=[], decisionId=f"extra-{i}",
                time=at, modelId=MODEL, project=project_id, reasons=["low_confidence"], name=f"extra-{i}.png",
                photoHash=hashlib.sha256(f"{project_id}/extra-{i}".encode()).hexdigest(), partId=f"EXTRA-{i}",
                modelVerdict="REVIEW", modelWouldPass=True, initialVerdict="재검", prediction="OK", score=.999,
                humanVerdict="NG", verdict="불합격", overrideHistory=[
                    dict(at=at, actor="inspector", decision="NG", previous=None, revision=1)])
            ledger.save(db, record | changes(record))
    return project_id


def crowded(folder):
    """The report of a sheet that is held for many reasons and reaches back over a restore."""
    from backend.team_restore import RESTORE_STATUS
    from backend.tests.test_api_v2_reports import files

    now = datetime.now(timezone.utc)
    undone = [dict(at=now.isoformat(), actor="first", decision="NG", previous=None, revision=1),
              dict(at=now.isoformat(), actor="first", decision=None, previous="NG", event="undo", revision=2)]
    project = seed(folder + "/projects", missed=True, waiting=True, unnumbered=True, extra=(
        lambda record: dict(partId="SYN-0050"),  # one more miss, of a part that was caught in another photo
        lambda record: dict(humanVerdict=None, verdict="재검", overrideHistory=undone),
        lambda record: dict(modelWouldPass=False, prediction="NG", policy=dict(
            record["policy"], inspectionRegion=dict(digest="another", revision=1)), time=(now - timedelta(days=9)).isoformat()),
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
