"""``web/e2e-http/open_gate_fixture.py`` for a model the product trained itself.

The fixture replaces the validation scores of the model. The product keeps a receipt beside the scores it wrote and a
mark in the evaluation that every photo was read upright, and scores without them open nothing
(``backend/api/v2/evaluation_orientation.py``). The photos of the tour carry no orientation, so the replaced scores get
the same receipt and mark here. Arguments as for the fixture.

Operation stops when a file of the operating model changes after its designation, so the files come first:
``--files`` writes them and ends; designate the model; then the call without it writes the same bytes and the evidence.
"""
import hashlib
import importlib
import json
import sys
from pathlib import Path

from backend.api.v2 import designation, evaluation_orientation, store

fixture = importlib.import_module("web.e2e-http.open_gate_fixture")
stored_pass_facts = designation.stored_pass_facts


def with_receipt(project, state, model):
    folder = Path(project["models_dir"]) / model
    digest = hashlib.sha256((folder / "validation_scores.json").read_bytes()).hexdigest()
    (folder / "validation-scores-upright.json").write_text(json.dumps(dict(sha256=digest)), encoding="utf-8")
    with store.transaction(project) as current:
        for key in ("frozenResults", "resultSummary", "evaluation"):
            if isinstance(saved := current["jobs"][model].get(key), dict):
                saved[evaluation_orientation.READ] = True
    return stored_pass_facts(project, store.read_state(project), model)


if __name__ == "__main__":
    designation.stored_pass_facts = with_receipt
    if "--files" in sys.argv:
        def written(*args):
            with_receipt(*args)
            sys.exit(0)

        designation.stored_pass_facts = written
    print(json.dumps(fixture.open_gate(*sys.argv[1:4], passing="--passing" in sys.argv)))
