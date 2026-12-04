"""Compare the packaged CPU decoder to RF-DETR's own postprocessed candidates."""
import json
from pathlib import Path
import sys

from libreyolo import LibreYOLO
import numpy as np
import onnxruntime as ort
from PIL import Image
import torch

from backend.engine.getitune_portable import detect
from backend.engine.oriented_geometry import RotatedBox, rotated_iou


def check(recipe, weights, graph):
    cfg = json.loads(recipe.read_text(encoding="utf-8"))
    model = LibreYOLO(str(weights), device="cpu")
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 4
    session = ort.InferenceSession(str(graph), opts, providers=["CPUExecutionProvider"])
    meta = dict(engine="rfdetr_obb", input_size=[384,384], numSelect=model.model.num_select,
                score_floor=.1, classes=cfg["classes"])
    overlaps, differences = [], []
    with torch.inference_mode():
        for row in [r for r in cfg["rows"] if r[2]=="test"][:12]:
            with Image.open(row[0]) as image:
                tensor, _, size, _ = model._preprocess(image)
                output = model._postprocess(model._forward(tensor), .1, .5, size)
                results, _ = detect(session, meta, image)
            valid = [b for b in output["obb"] if int(b[6]) < len(cfg["classes"])]
            assert len(valid) == len(results)
            for reference, result in zip(valid, results, strict=True):
                x,y,w,h,angle,score,label = reference
                angle = np.rad2deg(angle)
                if w < h:
                    w,h,angle = h,w,angle+90
                expected = RotatedBox(cx=x,cy=y,width=w,height=h,angle=(angle+90)%180-90)
                assert result["cls"] == cfg["classes"][int(label)]
                overlaps.append(rotated_iou(expected, RotatedBox(**result["rotated"])))
                differences.append(abs(score-result["confidence"]))
    print(dict(candidates=len(overlaps), minimumIoU=min(overlaps), maxScoreDifference=max(differences)))
    assert min(overlaps) > .995 and max(differences) < .001


if __name__ == "__main__":
    check(*map(Path, sys.argv[1:]))
