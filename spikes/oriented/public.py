"""Build a photo-disjoint recipe from the attributed COCO-Text v2 subset."""
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import numpy as np

from backend.engine.oriented_geometry import minimum_box


def prepare(source, out):
    records = json.loads((source/"manifest.json").read_text(encoding="utf-8"))
    with ZipFile(source/"text.zip") as bundle:
        anns = json.load(bundle.open("cocotext.v2.json"))["anns"]
    rows, labels = [], {}
    for r in records:
        if r["license"]["url"].rstrip("/").split("://")[-1] != "creativecommons.org/licenses/by/2.0":
            raise ValueError("unexpected photo licence")
        ann = anns[str(r["annotation"])]
        pts = np.array(ann["mask"]).reshape(-1,2)
        x,y,w,h = ann["bbox"]
        pts = pts - [max(0,int(x)-2),max(0,int(y)-2)]
        box = minimum_box(pts)
        x,y,w,h = box.envelope()
        path = str(source/r["file"])
        split = ("train","train","train","val","test")[len(rows)%5]
        rows.append([path,[[x,y,x+w,y+h,0]],split,r["file"],r["file"]])
        labels[path] = [dict(bbox=[x,y,w,h],rotated=box.model_dump(),category_id=1)]
    recipe = dict(task="detection",rows=rows,orientedLabels=labels,classes=["word"],input_size=320,
                  epochs=8,batch=8,pretrained=False,device="cpu",preset="fast",
                  advanced=dict(model="oriented_yolox_tiny",augmentation="none",learningRate=.001))
    (out/"getitune-input.json").write_text(json.dumps(recipe),encoding="utf-8")


if __name__=="__main__":
    prepare(*map(Path,sys.argv[1:]))
