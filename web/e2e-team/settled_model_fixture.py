"""Give a trained good/defect project answers that are certain by construction (test code only).

    python -m web.e2e-team.settled_model_fixture DATA PROJECT MODEL

A running server knows a finished training only from the training itself, so the test trains first. This writer then puts
another classifier in the place of the trained one: a real ONNX model in the product's contract, with which the shipped
server judges. The darkest spot of the photo decides. A scratch of ``partImage`` (web/e2e-http/images.ts) is darker than
60 of 255 and nothing on a good part is darker than 150, so a good part is always a candidate for a pass and a scratched
one is always a reject. The saved evaluation is written to match. Call it before the model is designated.
"""
import os
from pathlib import Path
import sys

import numpy as np

SIZE = 64      # the photos of the test are of this size: nothing is scaled away


def darkest_spot(root):
    import onnx
    from onnx import TensorProto, helper, numpy_helper

    nodes = [helper.make_node("Conv", ["x", "dark"], ["d"]), helper.make_node("GlobalMaxPool", ["d"], ["peak"]),
             helper.make_node("Flatten", ["peak"], ["flat"]), helper.make_node("Gemm", ["flat", "w", "b"], ["logits"], transB=1)]
    # logit of the defect: 60 x (0.4 - the darkest red value); of the good part: 0
    tensors = [numpy_helper.from_array(np.float32([-1, 0, 0]).reshape(1, 3, 1, 1), "dark"),
               numpy_helper.from_array(np.float32([[0], [60]]), "w"), numpy_helper.from_array(np.float32([0, 24]), "b")]
    body = helper.make_graph(nodes, "darkest-spot", [helper.make_tensor_value_info("x", TensorProto.FLOAT, [1, 3, SIZE, SIZE])],
                             [helper.make_tensor_value_info("logits", TensorProto.FLOAT, [1, 2])], tensors)
    onnx.save(helper.make_model(body, opset_imports=[helper.make_opsetid("", 17)], ir_version=8), root / "classifier.onnx")


def seed(data, project_id, model):
    data = Path(data).resolve()
    os.environ["VISION_AI_STUDIO_USER_DATA_DIR"] = str(data / "state")   # as web/e2e-assistant/serve.py
    from importlib import import_module
    from backend.api.routes_project import _load_project_unfenced
    from backend.api.v2 import store
    from backend.tests.model_fixture import write_model

    saved = import_module("web.e2e-http.evaluation_fixture")
    folder, = (data / "projects").glob(f"*-{project_id}")
    project = _load_project_unfenced(folder)
    root = Path(project["models_dir"]) / model
    with store.transaction(project) as state:
        good = state["normal_label"]
        bad, = {photo["label"] for photo in state["photos"].values()} - {good}
        rows = [dict(photoId=key, name=photo["name"], truth=photo["label"], prediction=photo["label"], confidence=.99)
                for key, photo in state["photos"].items() if photo["split"] == "test"]
        counts = [sum(row["truth"] == label for row in rows) for label in (good, bad)]
        darkest_spot(root)
        write_model(root, "frozen_classifier", classes=[good, bad], input_size=[SIZE, SIZE], mean=[0] * 3, std=[1] * 3,
                    passGate=dict(cutoff=.8, normalClass=good))
        saved.save_scores(root, [[photo["label"], photo["label"], .99] for photo in state["photos"].values()
                                 if photo["split"] == "val"])
        state["jobs"][model]["evaluation"] = dict(
            split="test", usedForSelection=False, total=len(rows), correct=len(rows), mistakes=[], readUpright=True,
            predictionRows=rows, evaluatedAt="2026-12-12T00:00:00+00:00",
            confusion=dict(labels=[good, bad], cells=[[counts[0], 0], [0, counts[1]]]))
    saved.record_files(project, model)


if __name__ == "__main__":
    seed(*sys.argv[1:])
