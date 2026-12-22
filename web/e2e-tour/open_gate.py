"""``web/e2e-http/open_gate_fixture.py`` for a model the product trained itself.

The fixture replaces the validation scores of the model. The product keeps a receipt beside the scores it wrote and a
mark in the evaluation that every photo was read upright, and scores without them open nothing
(``backend/api/v2/evaluation_orientation.py``). The photos of the tour carry no orientation, so the replaced scores get
the same receipt and mark here. Arguments as for the fixture.

Operation stops when a file of the operating model changes after its designation, so the files come first:
``--files`` writes them and ends; designate the model; then the call without it leaves them alone and adds the evidence.
"""
import hashlib
import importlib
import json
import sys
from pathlib import Path

from backend.api.v2 import designation, evaluation_orientation, field_evidence, store

fixture = importlib.import_module("web.e2e-http.open_gate_fixture")
stored_pass_facts = designation.stored_pass_facts
current_controls = field_evidence.current_controls


def controls_of_a_run(config, state, *, stream="run", **more):
    return current_controls(config, state, stream=stream, **more)


class Kept(type(Path())):
    """The files of a designated model stay as they are."""

    def write_text(self, *args, **kwargs):
        return 0


def receipt(folder):
    digest = hashlib.sha256((folder / "validation_scores.json").read_bytes()).hexdigest()
    (folder / "validation-scores-upright.json").write_text(json.dumps(dict(sha256=digest)), encoding="utf-8")


def write_files(project_dir, project_id, model):
    """10 good and 40 defect photos per class, none missed: the counts the fixture puts into the evaluation."""
    project = fixture.project_of(project_dir, project_id)
    folder = Path(project["models_dir"]) / model
    normal = store.normal_label(store.read_state(project))
    labels = json.loads((folder / "model_meta.json").read_text(encoding="utf-8"))["classes"]
    scores = [[name, name, .99] for name in labels for _ in range(10 if name == normal else 40)]
    (folder / "validation_scores.json").write_text(json.dumps(scores), encoding="utf-8")
    receipt(folder)


def with_receipt(project, state, model):
    receipt(fixture.Path(project["models_dir"]) / model)
    with store.transaction(project) as current:
        for key in ("frozenResults", "resultSummary", "evaluation"):
            if isinstance(saved := current["jobs"][model].get(key), dict):
                saved[evaluation_orientation.READ] = True
    return stored_pass_facts(project, store.read_state(project), model)


if __name__ == "__main__":
    if "--files" in sys.argv:
        write_files(*sys.argv[1:4])
    else:
        designation.stored_pass_facts = with_receipt
        field_evidence.current_controls = controls_of_a_run  # the fixture predates the ``stream`` argument
        fixture.Path = Kept
        print(json.dumps(fixture.open_gate(*sys.argv[1:4], passing="--passing" in sys.argv)))
