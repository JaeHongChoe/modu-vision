"""Open the automatic-pass gate of a trained classification project the way the product allows: with evidence.

Arguments: projects folder, project id, operating model id. A manager release can no longer open a held row, so this
records what opens it: a saved evaluation that compares enough defect photos without a miss, and field confirmations
(each a separate part: the model held the photo for review and a person rejected it) that bound the miss rate within the
target. The server's own field assignment writes the records under the model's current inspection policy.
Prints the number of confirmed catches. ``--catches N --days D`` stops short of the target: N catches, spread evenly over
the last D days, leave the gate held (used by the progress screen). ``--passing`` gives correctly classified good photos a score above the pass cut-off.

The evaluation counts only photos that the model's training input names as its test photos, so the test photos are added
to the project and to that input; what had been tested before counts as validation.

The scores it writes carry the same record as real ones (read upright). They are files of the model, so a model that is
in operation already is recorded with them again, as designating it once more would. The watch for changes would keep
automatic pass closed until it has seen 200 photos of the input: these specs are not about it, so the project's own
setting "do not hold" is chosen here. A spec about the watch must not use this fixture.
"""
import io
import json
import sys
from pathlib import Path
from datetime import datetime, timedelta, timezone

import numpy as np
from PIL import Image

from backend.api.v2 import decision_records as ledger
from backend.api.v2 import designation, drift_watch, field_evidence, inspection, model_binding, model_manifests, store
from backend.api.v2 import verdict as rule
from backend.tests.evaluation_record import with_compared_inputs
from backend.tests.stored_answers import classified

from .evaluation_charts_fixture import project_of
from .evaluation_fixture import record_files, save_scores

CATCHES = 97


def tested_photos(project, state, entry, truths):
    """Put one photo for each of these labels in the project and make them the test photos of the model's input."""
    added = {}
    for i, label in enumerate(truths):
        pixels = np.random.default_rng(7000 + i).integers(0, 255, (48, 48, 3), dtype=np.uint8)
        out = io.BytesIO()
        Image.fromarray(pixels).save(out, "PNG")
        data = out.getvalue()
        photo = dict(file=f"held-{i}.png", name=f"held-{i}.png", label=label, storageFolder=store.class_folder(label),
                     split="test", sha256=model_manifests.digest_bytes(data), reviewed=True, revision=1, width=48, height=48,
                     added_at=datetime.now(timezone.utc).timestamp())
        path = store.photo_path(project, photo)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        added[f"p_{0xe1d0000 + i:032x}"] = photo
    before = entry["manifestDigest"]
    kept = model_manifests.read(project, before)
    earlier = {pid: dict(photo, split="val") if photo.get("split") == "test" else photo
               for pid, photo in kept["state"]["photos"].items()}
    digest = model_manifests.freeze(project, dict(kept["state"], photos={**earlier, **added}), kept["options"])
    state["photos"].update(added)
    entry.update(manifestDigest=digest, frozenSource=entry["frozenSource"].replace(before, digest),
                 photos={**entry["photos"], **{f"{store.photo_folder(photo)}/{photo['file']}": pid for pid, photo in added.items()}})
    return list(added)


def open_gate(project_dir, project_id, model, catches=CATCHES, days=0., passing=False, audit_all=False):
    project = project_of(project_dir, project_id)
    with store.transaction(project) as state:
        entry = state["jobs"][model]
        # Keep distinct synthetic test rows. The confusion matrix, their scores and the stored counts must agree.
        saved = next(entry[k] for k in ("frozenResults", "resultSummary", "evaluation")
                     if isinstance(entry.get(k), dict) and entry[k].get("confusion"))
        labels = saved["confusion"]["labels"]
        normal = rule.project_normal_classes(labels, state)
        cells = [[0] * len(labels) for _ in labels]
        for i, name in enumerate(labels):
            cells[i][i] = 10 if name in normal else 40
        scores = [[name, name, .99] for i, name in enumerate(labels) for _ in range(cells[i][i])]
        photos = tested_photos(project, state, entry, [name for name, _, _ in scores])
        test = [dict(photoId=photos[i], name=f"held-{i}.png", truth=name, prediction=name,
                     confidence=.97 if name in normal and not passing else .99)
                for i, (name, _, _) in enumerate(scores)]
        result = dict(readUpright=True, usedForSelection=False, **classified(labels, cells, "test"))
        for key in ("frozenResults", "resultSummary", "evaluation"):
            if isinstance(entry.get(key), dict) and entry[key].get("confusion"):
                entry[key].update(result)
        entry.setdefault("evaluation", {}).update(result, predictionRows=test)
        entry.setdefault("splitCounts", {}).update(val=len(scores), test=len(test))
        save_scores(Path(project["models_dir"]) / model, scores)
        if audit_all:
            state["fieldAuditPercent"] = 100
        state[drift_watch.SETTINGS] = dict(drift_watch.settings(state), holdAt="off")
    with_compared_inputs(project, model)
    # The scores are one of the files that do not change once a model is designated (model_binding). This model stands
    # for one that was designated with them, so the project records its files as they are now.
    files = model_binding.identity(project, model)
    with store.transaction(project) as state:
        assert model_binding.recorded(state, model), "the model is not designated"
        model_binding.record(state, model, files, "designation")
    record_files(project, model)
    state = store.read_state(project)
    criterion = designation.model_criterion(project, state, model, designation.stored_pass_facts(project, state, model))
    assert criterion["rule"] == "stored_evaluation", f"the saved evaluation does not meet the minimum: {criterion}"
    config = inspection.run_policy(project, model, state)["fieldConfig"]
    assert config, "no field policy"
    with ledger.connection(store.v2_dir(project)) as db:
        for i in range(catches):
            moment = datetime.now(timezone.utc) - timedelta(days=days * (1 - i / catches))
            at = moment.isoformat()
            digest = f"{9100 + i:064x}"
            run = f"{9100 + i:032x}"
            controls = field_evidence.current_controls(config, state, stream=drift_watch.ANY_INPUT)
            assignment = field_evidence.assign(db, controls, digest, run, "run", None, False, False, photo_score=.4)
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
        gate = field_evidence.permission(field_evidence.current_controls(config, state, stream=drift_watch.ANY_INPUT),
                                         field_evidence.read(db, config["key"]))
    opened = catches >= CATCHES
    assert gate["verified"] is opened and gate["reviewAllNormal"] is not opened, gate
    return catches


if __name__ == "__main__":
    passing = "--passing" in sys.argv
    rest = [a for a in sys.argv[4:] if a not in ("--passing", "--audit-all")]
    options = dict(zip(rest[::2], rest[1::2]))
    print(json.dumps(open_gate(*sys.argv[1:4], catches=int(options.get("--catches", CATCHES)),
                               days=float(options.get("--days", 0)), passing=passing, audit_all="--audit-all" in sys.argv)))
