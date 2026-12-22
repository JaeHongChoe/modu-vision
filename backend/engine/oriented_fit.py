"""Fit a double-angle regression head on original training crops, export as ONNX."""
import math

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper
from PIL import Image
from oriented_portable import features


def fit_head(root, recipe):
    xs, ys = [], []
    head_x, head_y = [], []
    for path, _, split, *_ in recipe["rows"]:
        if split != "train":
            continue
        with Image.open(path) as image:
            gray = image.convert("L")
            for row in recipe["orientedLabels"].get(path, []):
                x,y,w,h = row["bbox"]
                r = row["rotated"]
                if r["width"] <= r["height"]*1.05:
                    continue
                theta = math.radians(2*r["angle"])
                xs.append(features(gray, dict(x=x,y=y,w=w,h=h)))
                ys.append([math.cos(theta),math.sin(theta),r["height"]/r["width"]])
                if r.get("direction") is not None:
                    sign = 1 if r["direction"] else -1
                    head_x.append(xs[-1])
                    head_y.append([sign*math.cos(theta/2), sign*math.sin(theta/2)])
    if not xs:
        raise ValueError("회전 이름표가 있는 길쭉한 학습 부품이 필요합니다.")
    x = np.asarray(xs,dtype=float)
    weight = np.linalg.solve(x.T@x+.01*np.eye(x.shape[1]), x.T@ys).astype(np.float32)
    if head_x:
        hx = np.asarray(head_x,dtype=float)
        directed = np.linalg.solve(hx.T@hx+.01*np.eye(hx.shape[1]), hx.T@head_y)
        weight = np.column_stack([weight,directed]).astype(np.float32)
    graph = helper.make_graph([helper.make_node("MatMul",["features","weight"],["geometry"])],
        "angle_head",[helper.make_tensor_value_info("features",TensorProto.FLOAT,[None,x.shape[1]])],
        [helper.make_tensor_value_info("geometry",TensorProto.FLOAT,[None,weight.shape[1]])],[numpy_helper.from_array(weight,"weight")])
    model = helper.make_model(graph,opset_imports=[helper.make_opsetid("",17)], ir_version=9)
    onnx.checker.check_model(model)
    onnx.save(model, root/"orientation.onnx")
