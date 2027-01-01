"""Let one trained detector of the browser suite mark the same place on every photo (R843).

Two detectors that were trained for a few minutes without weights can both find nothing. Then they differ on no photo and a
comparison has none to open. This one marks every photo, a good one as well. The other stays as it was trained.
"""
import json
from pathlib import Path
import sys

from onnx import TensorProto, helper

from backend.api.v2 import store
from backend.engine import model_files
from backend.engine.getitune_detection import Detector, OWN_EVALUATION

from .evaluation_charts_fixture import project_of
from .evaluation_fixture import record_files

PLACE = (.31, .35, .66, .59)   # left, top, right, bottom as shares of a square photo


def graph(width, height):
    left, top, right, bottom = PLACE
    box = [left * width, top * height, right * width, bottom * height, .99]
    made = helper.make_model(helper.make_graph(
        [helper.make_node("ReduceMax", ["image"], ["most"], keepdims=0),
         helper.make_node("Mul", ["most", "nothing"], ["zero"]),
         helper.make_node("Add", ["box", "zero"], ["boxes"]),
         helper.make_node("Identity", ["label"], ["labels"])], "fixed_place",
        [helper.make_tensor_value_info("image", TensorProto.FLOAT, [1, 3, height, width])],
        [helper.make_tensor_value_info("boxes", TensorProto.FLOAT, [1, 1, 5]),
         helper.make_tensor_value_info("labels", TensorProto.INT64, [1, 1])],
        [helper.make_tensor("box", TensorProto.FLOAT, [1, 1, 5], box),
         helper.make_tensor("nothing", TensorProto.FLOAT, [], [0]),
         helper.make_tensor("label", TensorProto.INT64, [1, 1], [0])]),
        opset_imports=[helper.make_opsetid("", 13)])
    made.ir_version = 8
    return made.SerializeToString()


def fix(project, model):
    root = Path(project["models_dir"]) / model
    width, height = json.loads((root / "model_meta.json").read_text(encoding="utf-8"))["input_size"]
    (root / "detector.onnx").write_bytes(graph(width, height))
    # The stored evaluation and the frozen result were made with the trained graph.
    evaluation = Detector(project, model).evaluate()
    with model_files.measuring(root, OWN_EVALUATION) as written:
        (root / OWN_EVALUATION).write_text(json.dumps(evaluation), encoding="utf-8")
        written()
    with store.edit_job(project, model) as entry:
        entry.pop("frozenResults", None)
    record_files(project, model)


if __name__ == "__main__":
    fix(project_of(sys.argv[1], sys.argv[2]), sys.argv[3])
