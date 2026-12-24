"""A designated good/defect model whose automatic rejection the server stopped, for the operation screen.

The project and its saved model come from evaluation_charts_fixture (no training). Four rejects of the operating
model are drawn as random samples by the server's own field assignment (sample rate 100%) and a person confirms each
as good; the server stops automatic rejection itself after the second, so the stop keeps two samples, two good, and
the current count is four of four. A model that is no longer operating keeps an older stop without its evidence.
Prints the project, model and stop time.

With --legacy <project id>, the operating model's stop is rewritten without its original counts, as older
installations kept it.
"""
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from backend.api.v2 import calibration, field_evidence, store
from backend.api.v2 import decision_records as ledger
from backend.main import create_app

from .evaluation_charts_fixture import classification, project_of
from .evaluation_fixture import MODEL, record_files

OTHER = "job_01234567"


def seed(project_dir):
    from backend.tests.test_operating_model import mark_designated

    app = create_app(project_dir=project_dir)
    api = TestClient(app, headers={"X-Vision-Token": app.state.api_token})
    try:
        project_id = classification(api, project_dir)
    finally:
        api.close()
    project = project_of(project_dir, project_id)
    # A training pass cut-off, as a trained model has it: without one the server offers no calibration at all.
    meta = Path(project["models_dir"]) / MODEL / "model_meta.json"
    meta.write_text(json.dumps(dict(json.loads(meta.read_text()), passGate=dict(normalClass="OK", cutoff=.98))))
    record_files(project, MODEL)
    mark_designated(project_dir, project_id, MODEL)
    config = field_evidence.configuration(MODEL, dict(
        independentDefects=12, independentMisses=0, missRateUpper95=None, threshold=.8,
        reason="miss_bound_exceeded"), {"fieldAuditPercent": 100})
    now = datetime.now(timezone.utc)
    with ledger.connection(store.v2_dir(project)) as db:
        calibration.schema(db)
        for i in range(4):
            at = (now - timedelta(minutes=10 - i)).isoformat()
            digest = f"{9000 + i:064x}"
            assignment = field_evidence.assign(db, dict(config, percent=100), digest, None, "run", None, False,
                                               False, photo_score=.9, rejected=True)
            assert assignment["rejected"] and assignment["sampled"], assignment
            item = dict(source="run", modelVersion=None, policy=None, policyVersion=None, regions=[],
                        decisionId=f"reject-sample-{i}", time=at, modelId=MODEL, project=project_id,
                        reasons=["reject_sample"], photoHash=digest, overrideHistory=[], fieldAssignment=assignment,
                        runId="reject-samples", rowId=i + 1, name=f"reject-sample-{i}.png", modelVerdict="NG",
                        prediction="NG", score=.9, verdict="재검")
            ledger.save(db, item)
            item["overrideHistory"].append(dict(pid=i + 1, revision=1, event="decision", previous=None, at=at, decision="OK",
                                                actor="inspector"))
            item.update(humanVerdict="OK", verdict="합격")
            ledger.save(db, item)
        stop = calibration.safety_row(db, MODEL)
        assert stop.get("suspended") and (stop.get("samples"), stop.get("overturned")) == (2, 2), stop
        db.execute("insert or replace into mes.reject_safety values(?,?)", (OTHER, json.dumps(
            dict(since=0., suspended=True, suspendedAt=stop["suspendedAt"]))))
    return dict(project=project_id, model=MODEL, suspendedAt=stop["suspendedAt"])


def legacy(project_dir, project_id):
    project = project_of(project_dir, project_id)
    with ledger.connection(store.v2_dir(project)) as db:
        stop = calibration.safety_row(db, MODEL)
        kept = {key: stop[key] for key in ("since", "suspended", "suspendedAt")}
        db.execute("insert or replace into mes.reject_safety values(?,?)", (MODEL, json.dumps(kept)))


if __name__ == "__main__" and "--legacy" in sys.argv:
    legacy(sys.argv[1], sys.argv[3])
elif __name__ == "__main__":
    print(json.dumps(seed(sys.argv[1])))
