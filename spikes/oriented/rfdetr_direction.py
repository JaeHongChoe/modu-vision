"""Evaluate signed end prediction on detected boxes, including review coverage."""
import json
from pathlib import Path
import sys

import numpy as np
import onnxruntime as ort
from PIL import Image

from backend.engine.getitune_portable import detect
from backend.engine.oriented_geometry import RotatedBox, rotated_iou
from backend.engine.oriented_portable import features
from spikes.oriented.head_trial import generate


def measure(cfg, graph):
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 4
    session = ort.InferenceSession(str(graph), opts, providers=["CPUExecutionProvider"])
    meta = dict(engine="rfdetr_obb",numSelect=300,score_floor=.5,input_size=[384,384],classes=["part"])
    train_x, train_y, test = [], [], []
    targets = 0
    for name, _, split, *_ in cfg["rows"]:
        labels = [a for a in cfg["orientedLabels"][name] if a["rotated"].get("direction") is not None]
        with Image.open(name) as im:
            gray = im.convert("L")
            boxes = detect(session, meta, im)[0] if split == "test" else []
            for a in labels:
                r = RotatedBox(**a["rotated"])
                truth = np.radians(r.angle + (0 if r.direction else 180))
                if split == "train":
                    train_x.append(features(gray,dict(zip(("x","y","w","h"),a["bbox"]))))
                    train_y.append([np.cos(truth),np.sin(truth)])
                else:
                    targets += 1
                    if not boxes:
                        continue
                    overlaps = [rotated_iou(r, RotatedBox(**b["rotated"])) for b in boxes]
                    if max(overlaps) < .5:
                        continue
                    b = boxes.pop(int(np.argmax(overlaps)))
                    test.append((features(gray,b),np.radians(b["rotated"]["angle"]),truth))
    x,y=np.array(train_x),np.array(train_y)
    coef=np.linalg.solve(x.T@x+.01*np.eye(x.shape[1]),x.T@y)
    accepted, reversed_ends = 0, 0
    for f, angle, truth in test:
        score = f @ coef @ [np.cos(angle),np.sin(angle)]
        if abs(score) >= .8:
            accepted += 1
            reversed_ends += int(np.cos(angle+(np.pi if score < 0 else 0)-truth) < 0)
    print(dict(targets=targets, localized=len(test), decisive=accepted, reversed=reversed_ends))


if __name__ == "__main__":
    root, graph = map(Path,sys.argv[1:])
    if (root/"attribution.json").exists():
        cfg=json.loads((root/"getitune-input.json").read_text(encoding="utf-8"))
        for row in cfg["rows"][:len(cfg["rows"])//2]:
            row[2]="train"
        measure(cfg,graph)
    else:
        root.mkdir(exist_ok=True)
        for asymmetric in (True,False):
            rows,labels=generate(root,asymmetric)
            measure(dict(rows=rows,orientedLabels=labels),graph)
