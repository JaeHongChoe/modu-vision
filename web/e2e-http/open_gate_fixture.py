"""Open the automatic-pass gate of a trained classification project the way the product allows: with evidence.

Arguments: projects folder, project id, operating model id. A manager release can no longer open a held row, so this
records what opens it: a saved evaluation that compares enough defect photos without a miss, and field confirmations
(each a separate part: the model held the photo for review and a person rejected it) that bound the miss rate within the
target. The server's own field assignment writes the records under the model's current inspection policy.
Prints the number of confirmed catches.

The scores it writes carry the same record as real ones (read upright). They are files of the model, so a model that is
in operation already is recorded with them again, as designating it once more would. The watch for changes would keep
automatic pass closed until it has seen 200 photos of the input: these specs are not about it, so the project's own
setting "do not hold" is chosen here. A spec about the watch must not use this fixture.
"""
import inspect
import json
import sys
from pathlib import Path
from datetime import datetime, timezone

from backend.api.v2 import decision_records as ledger
from backend.api.v2 import designation, drift_watch, field_evidence, inspection, model_binding, store
from backend.api.v2 import verdict as rule

from .evaluation_charts_fixture import project_of
from .evaluation_fixture import record_files, save_scores

CATCHES = 97


def controls(config, state):
    """The rule for photos of an ordinary inspection. Later versions ask which input a photo came from."""
    asks = "stream" in inspect.signature(field_evidence.current_controls).parameters
    return field_evidence.current_controls(config, state, **(dict(stream="run") if asks else {}))


def open_gate(project_dir, project_id, model):
    project = project_of(project_dir, project_id)
    with store.transaction(project) as state:
        entry = state["jobs"][model]
        for key in ("frozenResults", "resultSummary", "evaluation"):
            saved = entry.get(key)
            if not isinstance(saved, dict) or not saved.get("confusion"):
                continue
            labels = saved["confusion"]["labels"]
            normal = rule.project_normal_classes(labels, state)
            # 10 normal and 40 defect validation photos per class, none missed.
            cells = [[0] * len(labels) for _ in labels]
            for i, name in enumerate(labels):
                cells[i][i] = 10 if name in normal else 40
            saved.update(split="val", confusion=dict(labels=labels, cells=cells), readUpright=True)
            # The classification read model replays the model's own validation scores, so they say the same.
            scores = [[name, name, .99] for i, name in enumerate(labels) for _ in range(cells[i][i])]
            save_scores(Path(project["models_dir"]) / model, scores)
        state[drift_watch.SETTINGS] = dict(drift_watch.settings(state), holdAt="off")
    # The scores are one of the files that do not change once a model is designated (model_binding). This model stands
    # for one that was designated with them, so the project records its files as they are now.
    files = model_binding.identity(project, model)
    with store.transaction(project) as state:
        assert model_binding.recorded(state, model), "the model is not designated"
        model_binding.record(state, model, files, "designation")
    record_files(project, model)
    state = store.read_state(project)
    assert designation.pass_criterion(state, model, designation.stored_pass_facts(project, state, model))["rule"] \
        == "stored_evaluation", "the saved evaluation does not meet the minimum"
    config = inspection.run_policy(project, model, state)["fieldConfig"]
    assert config, "no field policy"
    with ledger.connection(store.v2_dir(project)) as db:
        for i in range(CATCHES):
            at = datetime.now(timezone.utc).isoformat()
            digest = f"{9100 + i:064x}"
            run = f"{9100 + i:032x}"
            assignment = field_evidence.assign(db, controls(config, state), digest, run,
                                               "run", None, False, False, photo_score=.4)
            item = dict(source="run", modelVersion=None, policy=None, policyVersion=None, regions=[],
                        decisionId=run + "-1", time=at, modelId=model, project=project_id, reasons=["evidence"],
                        photoHash=digest, runId=run, rowId=1, name=f"evidence-{i}.png", fieldAssignment=assignment,
                        modelVerdict="REVIEW", verdict="재검", overrideHistory=[])
            ledger.save(db, item)
            item["overrideHistory"].append(dict(pid=1, revision=1, event="decision", previous=None, at=at, decision="NG",
                                                actor="inspector"))
            item.update(humanVerdict="NG", verdict="불합격")
            ledger.save(db, item)
    with ledger.connection(store.v2_dir(project)) as db:
        gate = field_evidence.permission(controls(config, state), field_evidence.read(db, config["key"]))
    assert gate["verified"] and not gate["reviewAllNormal"], gate
    return CATCHES


if __name__ == "__main__":
    print(json.dumps(open_gate(*sys.argv[1:4])))
