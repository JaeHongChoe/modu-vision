"""Refit just the linear readout of an existing EfficientNet, using no test inputs."""
import argparse
import json
from pathlib import Path

import numpy as np
import onnx
import onnxruntime as ort
from onnx import helper, TensorProto
from PIL import Image
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.preprocessing import StandardScaler


def run(root):
    net = onnx.load(root/"classifier.onnx")
    output = net.graph.output[0].name
    node = next(n for n in net.graph.node if output in n.output)
    if node.op_type != "Gemm":
        raise ValueError(f"Expected linear classifier, found {node.op_type}")
    features = node.input[0]
    net.graph.output.append(helper.make_tensor_value_info(features, TensorProto.FLOAT, [1,None]))
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    sess = ort.InferenceSession(net.SerializeToString(), options, providers=["CPUExecutionProvider"])
    metadata = json.loads((root/"model_meta.json").read_text(encoding="utf-8"))
    recipe = json.loads((root/"getitune-input.json").read_text(encoding="utf-8"))
    x,y,val,original = [],[],[],[]
    for path, label, split in recipe["rows"]:
        if split not in ("val","train"):
            continue
        with Image.open(path) as img:
            rgb = img.convert("RGB").resize(tuple(metadata["input_size"]),Image.Resampling.BILINEAR)
        tensor = (np.float32(rgb)/255-np.float32(metadata["mean"]))/np.float32(metadata["std"])
        pred, emb = sess.run([output,features],{sess.get_inputs()[0].name: tensor.transpose(2,0,1)[None]})
        x.append(emb.flatten())
        y.append(label=="ng")
        val.append(split=="val")
        original.append(pred[0,0]-pred[0,1])
    x,y,val = np.asarray(x),np.asarray(y),np.asarray(val)
    scale = StandardScaler().fit(x[~val])
    head = LogisticRegression(class_weight="balanced", max_iter=1000).fit(scale.transform(x[~val]),y[~val])
    score = head.decision_function(scale.transform(x[val]))
    return dict(category=root.parents[1].name,seed=root.name,validationGood=int(sum(~y[val])),
                validationDefect=int(sum(y[val])),original=roc_auc_score(y[val],np.array(original)[val]),
                refit=roc_auc_score(y[val],score))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root",type=Path)
    args = parser.parse_args()
    for cat in ("macaroni1","cashew","pipe_fryum"):
        for folder in sorted((args.root/cat/"fast").glob("seed-*")):
            print(json.dumps(run(folder)),flush=True)
