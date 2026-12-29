"""Record people's confirmations of photos inspected after an earlier operating model was designated again.

Arguments: projects folder, project id, operating model id. Each photo is assigned by the server's own field
assignment under the model's current inspection policy (a separate part each), then confirmed by a person:
two photos the model held for review and the person rejected (caught), one photo the model would have passed and
the person rejected (a missed defect), and one photo the model would have passed and the person accepted.
The server counts the re-entry evidence from these records. Prints the decision ids.
"""
import json
import sys
from datetime import datetime, timezone

from backend.api.v2 import decision_records as ledger
from backend.api.v2 import designation, drift_watch, field_evidence, inspection, store

from .evaluation_charts_fixture import project_of

PHOTOS = ((False, "NG"), (False, "NG"), (True, "NG"), (True, "OK"))


def record(project_dir, project_id, model):
    project = project_of(project_dir, project_id)
    state = store.read_state(project)
    assert state["activeModelId"] == model and designation.reentry_at(state, model), "not a re-designation"
    config = inspection.run_policy(project, model, state)["fieldConfig"]
    assert config, "no field policy"
    ids = []
    with ledger.connection(store.v2_dir(project)) as db:
        for i, (would_pass, truth) in enumerate(PHOTOS):
            at = datetime.now(timezone.utc).isoformat()
            digest = f"{7100 + i:064x}"
            run = f"{7100 + i:032x}"
            controls = field_evidence.current_controls(config, state, stream=drift_watch.ANY_INPUT)
            assignment = field_evidence.assign(db, controls, digest, run, "run", None, False, would_pass, photo_score=.99 if would_pass else .4)
            item = dict(source="run", modelVersion=None, policy=None, policyVersion=None, regions=[],
                        decisionId=run + "-1", time=at, modelId=model, project=project_id, reasons=["reentry"],
                        photoHash=digest, runId=run, rowId=1, name=f"reentry-{i}.png", fieldAssignment=assignment,
                        modelVerdict="REVIEW", verdict="재검", overrideHistory=[])
            ledger.save(db, item)
            item["overrideHistory"].append(dict(pid=1, revision=1, event="decision", previous=None, at=at, decision=truth,
                                                actor="inspector"))
            item.update(humanVerdict=truth, verdict="합격" if truth == "OK" else "불합격")
            ledger.save(db, item)
            ids.append(item["decisionId"])
    return ids


if __name__ == "__main__":
    print(json.dumps(record(*sys.argv[1:4])))
