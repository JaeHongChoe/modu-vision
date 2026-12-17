"""An anomaly model opens its ONNX session once; every photo of an inspection is judged with that session."""
import json

import numpy as np
import pytest
from PIL import Image


def graph(size):
    from onnx import TensorProto, helper

    weight = helper.make_tensor("w", TensorProto.FLOAT, [1, 3, 3, 3], [1 / 27] * 27)
    body = helper.make_graph(
        [helper.make_node("Conv", ["x", "w"], ["c"], pads=[1, 1, 1, 1]), helper.make_node("Abs", ["c"], ["y"])],
        "anomaly-map", [helper.make_tensor_value_info("x", TensorProto.FLOAT, [1, 3, size, size])],
        [helper.make_tensor_value_info("y", TensorProto.FLOAT, [1, 1, size, size])], [weight])
    model = helper.make_model(body, opset_imports=[helper.make_opsetid("", 17)])
    model.ir_version = 8
    return model.SerializeToString()


def test_every_photo_is_judged_with_the_session_opened_once(tmp_path, monkeypatch):
    pytest.importorskip("onnx")
    from backend.engine import inspection_session, patchcore_runtime

    root = tmp_path / "model"
    root.mkdir()
    (root / "patchcore.onnx").write_bytes(graph(32))
    (root / "patchcore-input.json").write_text(
        json.dumps({"tileSize": 32, "overlap": 8, "inputMode": "combined"}), encoding="utf-8")
    opened = []
    reference = inspection_session._reference
    monkeypatch.setattr(inspection_session, "_reference",
                        lambda path, options: opened.append(str(path)) or reference(path, options))
    monkeypatch.setenv("MODU_PATCH_ORT_DEVICE", "cpu")
    patchcore_runtime.session.cache_clear()
    rng = np.random.default_rng(3)
    try:
        # What the inspection worker does before the first photo, then one evaluation per photo.
        patchcore_runtime.session(root)
        for index in range(6):
            photo = tmp_path / f"{index}.png"
            Image.fromarray(rng.integers(0, 255, (70, 90, 3), dtype=np.uint8)).save(photo)
            scores, _ = patchcore_runtime.evaluate(root, photo)
            assert scores.shape == (70, 90)
            png, _ = patchcore_runtime.render(scores, float(scores.mean()))
            assert png.startswith(b"\x89PNG")
    finally:
        patchcore_runtime.session.cache_clear()
    assert opened == [str(root / "patchcore.onnx")]
