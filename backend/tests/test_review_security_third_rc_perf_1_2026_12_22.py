"""Third security review, branch rc-perf-1: a model session reads nothing but the bytes that were hashed.

Skipped without the branch's code. The report is docs/rebuild/review-security-third-open-branches-2026-12-22.md.
"""
import os

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper
import pytest

model_files = pytest.importorskip("backend.engine.model_files")


def graph(location, *, value_first=False):
    """A graph that adds one external tensor to its input."""
    tensor = numpy_helper.from_array(np.full(4, 7, np.float32), "w")
    tensor.ClearField("raw_data")
    tensor.data_location = TensorProto.EXTERNAL
    for key, value in (("location", location), ("offset", "0"), ("length", "16")):
        tensor.external_data.add(key=key, value=value)
    made = helper.make_graph([helper.make_node("Add", ["x", "w"], ["y"])], "g",
                             [helper.make_tensor_value_info("x", TensorProto.FLOAT, [4])],
                             [helper.make_tensor_value_info("y", TensorProto.FLOAT, [4])], [tensor])
    data = helper.make_model(made, opset_imports=[helper.make_opsetid("", 17)], ir_version=8).SerializeToString()
    if value_first:  # the same entry with its two fields in the other order, which protobuf reads alike
        name = location.encode()
        key, value = b"\x0a\x08location", b"\x12" + bytes([len(name)]) + name
        assert key + value in data
        data = data.replace(key + value, value + key)
    onnx.load_model_from_string(data)
    return data


def answer(root):
    files = model_files.read(root)
    opened = files.session("classifier.onnx")
    try:
        return files, opened.run(None, {"x": np.zeros(4, np.float32)})[0].tolist()
    except Exception:  # refused: what the module promises for a tensor nobody hashed
        return files, None


@pytest.fixture
def folder(tmp_path, monkeypatch):
    root, place = tmp_path / "models" / "job", tmp_path / "place"
    root.mkdir(parents=True)
    place.mkdir()
    monkeypatch.chdir(place)
    return root, place


def test_a_tensor_beside_the_process_is_not_read(folder):
    root, place = folder
    (root / "classifier.onnx").write_bytes(graph("w.bin"))
    (place / "w.bin").write_bytes(np.full(4, 7, np.float32).tobytes())
    files, said = answer(root)
    assert "w.bin" not in files.digests
    assert said is None, said


@pytest.mark.parametrize("name", ["../../place/w.bin", "{place}/w.bin"])
def test_a_tensor_outside_the_model_folder_is_not_read(folder, name):
    root, place = folder
    (root / "classifier.onnx").write_bytes(graph(name.format(place=place)))
    (place / "w.bin").write_bytes(np.full(4, 7, np.float32).tobytes())
    assert answer(root)[1] is None


def test_a_tensor_named_with_its_fields_in_the_other_order_is_hashed_or_refused(folder):
    root, _ = folder
    (root / "classifier.onnx").write_bytes(graph("weights.dat", value_first=True))
    (root / "weights.dat").write_bytes(np.full(4, 7, np.float32).tobytes())
    files, said = answer(root)
    assert "weights.dat" in files.digests or said is None, (sorted(files.digests), said)


def test_a_linked_folder_inside_the_model_folder_is_not_followed(folder):
    root, place = folder
    (root / "classifier.onnx").write_bytes(graph("inner/w.bin"))
    (place / "w.bin").write_bytes(np.full(4, 7, np.float32).tobytes())
    os.symlink(place, root / "inner")
    try:
        files, said = answer(root)
    except ValueError:
        return  # refused as a whole, like a linked file
    assert said is None and "inner/w.bin" not in files.digests, (sorted(files.digests), said)
