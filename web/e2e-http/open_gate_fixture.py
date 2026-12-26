"""Open the automatic-pass gate of a trained classification project the way the product allows: with evidence.

Arguments: projects folder, project id, operating model id. A manager release can no longer open a held row, so this
records what opens it: a saved evaluation that compares enough defect photos without a miss, and field confirmations
(each a separate part: the model held the photo for review and a person rejected it) that bound the miss rate within the
target. The server's own field assignment writes the records under the model's current inspection policy.
Prints the number of confirmed catches. ``--catches N --days D`` stops short of the target: N catches, spread evenly over
the last D days, leave the gate held (used by the progress screen). ``--passing`` gives correctly classified good photos a score above the pass cut-off.
"""
import json
import sys
from pathlib import Path
from datetime import datetime, timedelta, timezone

from backend.api.v2 import decision_records as ledger
from backend.api.v2 import designation, field_evidence, inspection, model_binding, store
from backend.api.v2 import verdict as rule
from backend.tests.stored_answers import classified

from .evaluation_charts_fixture import project_of

CATCHES = 97


def open_gate(project_dir, project_id, model, catches=CATCHES, days=0., passing=False):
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
            saved.update(classified(labels, cells, "val"))
            for row in saved.get("predictionRows", []) if passing else ():
                if row["truth"] == row["prediction"] and row["truth"] in normal:
                    row["confidence"] = .99
            # The classification read model replays the model's own validation scores, so they say the same.
            scores = [[name, name, .99] for i, name in enumerate(labels) for _ in range(cells[i][i])]
            (Path(project["models_dir"]) / model / "validation_scores.json").write_text(
                json.dumps(scores), encoding="utf-8")
    # The scores are one of the files that do not change once a model is designated (model_binding). This model stands
    # for one that was designated with them, so the project records its files as they are now.
    files = model_binding.identity(project, model)
    with store.transaction(project) as state:
        assert model_binding.recorded(state, model), "the model is not designated"
        model_binding.record(state, model, files, "designation")
    state = store.read_state(project)
    assert designation.pass_criterion(state, model, designation.stored_pass_facts(project, state, model))["rule"] \
        == "stored_evaluation", "the saved evaluation does not meet the minimum"
    config = inspection.run_policy(project, model, state)["fieldConfig"]
    assert config, "no field policy"
    with ledger.connection(store.v2_dir(project)) as db:
        for i in range(catches):
            moment = datetime.now(timezone.utc) - timedelta(days=days * (1 - i / catches))
            at = moment.isoformat()
            digest = f"{9100 + i:064x}"
            run = f"{9100 + i:032x}"
            assignment = field_evidence.assign(db, field_evidence.current_controls(config, state), digest, run,
                                               "run", None, False, False, photo_score=.4)
            if days:
                assignment.update(assignedAt=moment.timestamp(), receivedAt=moment.timestamp())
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
        gate = field_evidence.permission(field_evidence.current_controls(config, state),
                                         field_evidence.read(db, config["key"]))
    opened = catches >= CATCHES
    assert gate["verified"] is opened and gate["reviewAllNormal"] is not opened, gate
    return catches


if __name__ == "__main__":
    passing = "--passing" in sys.argv
    rest = [a for a in sys.argv[4:] if a != "--passing"]
    options = dict(zip(rest[::2], rest[1::2]))
    print(json.dumps(open_gate(*sys.argv[1:4], catches=int(options.get("--catches", CATCHES)),
                               days=float(options.get("--days", 0)), passing=passing)))
