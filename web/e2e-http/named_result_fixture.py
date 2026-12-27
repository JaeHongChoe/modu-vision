"""Two stored answers to the same test photos, without an engine run."""
from copy import deepcopy
import json
from pathlib import Path
import sys

from backend.api.routes_project import _load_project_unfenced
from backend.api.v2 import store
from backend.tests.model_fixture import write_model
from .evaluation_fixture import MODEL, PEER
from .model_use_fixture import seed


def pair(directory, changed=False):
    pid = seed(directory, 6, 5, 1, 0)
    folder, = Path(directory).glob(f"*-{pid}")
    project = _load_project_unfenced(folder)
    root = Path(project["models_dir"]) / PEER
    write_model(root, classes=["OK", "NG"], passGate=dict(cutoff=.6, normalClass="OK"))
    (root / "validation_scores.json").write_text(json.dumps([["OK", "OK", .99], ["NG", "NG", .99]]))
    with store.transaction(project) as state:
        older = deepcopy(state["jobs"][MODEL])
        older["created_at"] -= 60
        saved = older["evaluation"]
        row, = saved["mistakes"]
        for answer in saved["predictionRows"]:
            answer["prediction"] = answer["truth"]
        saved.update(mistakes=[], correct=11, confusion=dict(labels=["OK", "NG"], cells=[[6, 0], [0, 5]]))
        state["jobs"][PEER] = older
        state["activeModelId"] = PEER
        if changed:
            from backend.api.v2 import model_manifests
            first = next(iter(state["photos"]))
            state["photos"]["p_" + "f" * 32] = dict(state["photos"][first], name="added.png")
            # Only the operating model has seen the additional photo.
            older["manifestDigest"] = model_manifests.freeze(project, state, {})
    return dict(pid=pid, active=PEER, latest=MODEL, photo=row["photoId"])


if __name__ == "__main__":
    print(json.dumps(pair(sys.argv[1], "--changed" in sys.argv)))
