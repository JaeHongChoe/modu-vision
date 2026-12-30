"""Two stored answers to the same test photos, without an engine run."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys

from backend.api.routes_project import _load_project_unfenced
from backend.api.v2 import store
from backend.api.v2.training_options import split_digest
from backend.tests.model_fixture import write_model
from .evaluation_fixture import MODEL, PEER, record_files, save_scores
from .model_use_fixture import seed


def pair(directory, changed=False):
    pid = seed(directory, 6, 5, 1, 0)
    folder, = Path(directory).glob(f"*-{pid}")
    project = _load_project_unfenced(folder)
    root = Path(project["models_dir"]) / PEER
    write_model(root, classes=["OK", "NG"], passGate=dict(cutoff=.6, normalClass="OK"))
    save_scores(root, [["OK", "OK", .99], ["NG", "NG", .99]])
    with store.transaction(project) as state:
        state["jobs"][MODEL]["speed"] = "precise"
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
            from backend.tests.test_api_v2 import png
            data = png(dot=300)
            added = dict(next(iter(state["photos"].values())), file="added.png", name="added.png",
                         sha256=hashlib.sha256(data).hexdigest(), split="train", added_at=5000.)
            path = store.photo_path(project, added)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            state["photos"]["p_" + "f" * 32] = added
            # Only the operating model has seen the additional photo.
            older["manifestDigest"] = model_manifests.freeze(project, state, {})
    record_files(project, PEER)
    return dict(pid=pid, active=PEER, latest=MODEL, photo=row["photoId"])


def work(directory):
    """R739, eleven test photos each and no mistake: the first model passes 3, is unsure of 3 and rejects 5, the second
    passes 6, is unsure of 2 and rejects 3."""
    made = pair(directory)
    folder, = Path(directory).glob(f"*-{made['pid']}")
    project = _load_project_unfenced(folder)
    with store.transaction(project) as state:
        for model, passes, rejects in ((PEER, 3, 5), (MODEL, 6, 3)):
            saved = state["jobs"][model]["evaluation"]
            rows = saved["predictionRows"]
            good = [row for row in rows if row["truth"] == "OK"]
            bad = [row for row in rows if row["truth"] == "NG"]
            for group, sure in ((good, passes), (bad, rejects)):
                for place, answer in enumerate(group):
                    answer.update(prediction=answer["truth"], confidence=.99 if place < sure else .5)
            saved.update(mistakes=[], correct=11, confusion=dict(labels=["OK", "NG"], cells=[[6, 0], [0, 5]]))
            state["jobs"][model]["splitDigest"] = split_digest(state)
    record_files(project, PEER)
    record_files(project, MODEL)
    return dict(pid=made["pid"], more=PEER, less=MODEL)


if __name__ == "__main__":
    print(json.dumps(work(sys.argv[1]) if "--work" in sys.argv else pair(sys.argv[1], "--changed" in sys.argv)))
