"""Fit the deployed PP-OCR Korean CTC output head with its feature extractor frozen.

Worker input is a private snapshot of accepted line crops and a frozen photo split.
The non-target logits remain fixed; their combined probability remains in the CTC denominator.
"""

import argparse
import hashlib
import json
from pathlib import Path

import cv2
import numpy as np
import onnx
from onnx import helper, numpy_helper
import onnxruntime as ort
import torch
from backend.engine import ocr_runtime as runtime
from backend.engine.native_threads import allowed_threads


def distance(a, b):
    costs = list(range(len(b) + 1))
    for i, c in enumerate(a):
        row = [i + 1]
        for j, d in enumerate(b):
            row.append(min(row[-1] + 1, costs[j + 1] + 1, costs[j] + (c != d)))
        costs = row
    return costs[-1]


def options(item):
    """The line's own reading options for the policy version and the rule this crop belongs to."""
    return runtime.reading_options(item.get("policyVersion"), item.get("rule") or {})


def variants(crop, item):
    """The enhanced pictures the line also reads for this crop."""
    sparse = options(item)["sparse"]
    return [runtime.enhance(crop, embossed, sparse=sparse) for embossed in (False, True)]


def evaluate(items, session, alphabet, enhanced):
    stats = {}
    for item in items:
        crop = cv2.imread(str(item["path"]))
        text, _ = runtime.read_crop(crop, session, alphabet, enhanced, **options(item))
        for key in {"all", item.get("style", "all")}:
            row = stats.setdefault(key, dict(crops=0, characters=0, edits=0, exact=0))
            row["crops"] += 1
            row["characters"] += len(item["text"])
            row["edits"] += distance(text, item["text"])
            row["exact"] += text == item["text"]
    for row in stats.values():
        row.update(
            characterAccuracy=1 - row["edits"] / row["characters"],
            wholeStringAccuracy=row["exact"] / row["crops"],
        )
    return stats


def train(root, assets, enhanced, epochs):
    torch.manual_seed(42)
    torch.set_num_threads(allowed_threads(2))
    samples = json.loads((root / "samples.json").read_text(encoding="utf-8"))
    train_rows = [r for r in samples if r["split"] == "train"]
    test_rows = [r for r in samples if r["split"] == "test"]
    _, base, alphabet = runtime.load(assets)
    index = {c: i for i, c in enumerate(alphabet)}
    chars = sorted({index[c] for r in train_rows for c in r["text"]})
    active = [0, *chars]
    remap = {idx: i for i, idx in enumerate(active)}
    graph = onnx.load(assets / "rec.onnx")
    matmul = graph.graph.node[-4]
    assert matmul.op_type == "MatMul" and matmul.input[1] == "linear_8.w_0"
    constants = {
        n.output[0]: n.attribute[0].t
        for n in graph.graph.node
        if n.op_type == "Constant"
    }
    w = numpy_helper.to_array(constants["linear_8.w_0"]).copy()
    b = numpy_helper.to_array(constants["linear_8.b_0"]).copy()
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = allowed_threads(2)
    feature_output = helper.make_tensor_value_info(
        matmul.input[0], onnx.TensorProto.FLOAT, [1, None, w.shape[0]]
    )
    graph.graph.output.append(feature_output)
    features = ort.InferenceSession(
        graph.SerializeToString(), opts, providers=["CPUExecutionProvider"]
    )
    del graph.graph.output[-1]
    weight = torch.tensor(w[:, active], requires_grad=True)
    bias = torch.tensor(b[active], requires_grad=True)
    others = np.ones(len(alphabet), dtype=bool)
    others[active] = False
    wo, bo = torch.from_numpy(w[:, others]), torch.from_numpy(b[others])
    dataset = []
    for r in train_rows:
        crop = cv2.imread(str(r["path"]))
        target = torch.tensor([remap[index[c]] for c in r["text"]])
        for variant in [crop, *(variants(crop, r) if enhanced else ())]:
            f = torch.from_numpy(
                features.run([matmul.input[0]], {"x": runtime.input_tensor(variant)})[
                    0
                ][0]
            )
            other = torch.logsumexp(f @ wo + bo, dim=1, keepdim=True)
            if len(f) >= len(target) + sum(
                x == y for x, y in zip(r["text"], r["text"][1:])
            ):
                dataset.append((f, other, target))
    if not dataset:
        raise ValueError("No usable CTC alignments")
    opt = torch.optim.Adam([weight, bias], lr=0.001)
    for epoch in range(epochs):
        order = torch.randperm(len(dataset)).tolist()
        for batch in range(0, len(order), 8):
            losses = []
            for j in order[batch : batch + 8]:
                f, other, target = dataset[j]
                logits = torch.cat([f @ weight + bias, other], dim=1)
                losses.append(
                    torch.nn.functional.ctc_loss(
                        logits.log_softmax(dim=1)[:, None, :],
                        target,
                        [len(f)],
                        [len(target)],
                        blank=0,
                    )
                )
            opt.zero_grad()
            torch.stack(losses).mean().backward()
            torch.nn.utils.clip_grad_norm_([weight, bias], 5.0)
            opt.step()
    w[:, active] = weight.detach().numpy()
    b[active] = bias.detach().numpy()
    for name, value in [("linear_8.w_0", w), ("linear_8.b_0", b)]:
        constants[name].CopyFrom(numpy_helper.from_array(value))
    model = root / "tuned.onnx"
    onnx.save(graph, model)
    trained = ort.InferenceSession(str(model), opts, providers=["CPUExecutionProvider"])
    metrics = dict(
        before=evaluate(test_rows, base, alphabet, enhanced),
        after=evaluate(test_rows, trained, alphabet, enhanced),
        trainCrops=len(train_rows),
        testCrops=len(test_rows),
        epochs=epochs,
        updatedTokens=len(active),
        digest=hashlib.sha256(model.read_bytes()).hexdigest(),
    )
    (root / "metrics.json").write_text(json.dumps(metrics), encoding="utf-8")
    return metrics


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("assets", type=Path)
    p.add_argument("--enhanced", action="store_true")
    p.add_argument("--epochs", type=int, default=10)
    args = p.parse_args()
    print(json.dumps(train(args.root, args.assets, args.enhanced, args.epochs)))
