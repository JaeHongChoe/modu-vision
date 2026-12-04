"""Train and measure single-part alignment at the product operating point."""
import json
from pathlib import Path
import random
import sys

import numpy as np
import onnxruntime as ort
from PIL import Image,ImageDraw
from backend.engine.getitune_portable import detect
from backend.engine.oriented_geometry import RotatedBox, angle_error
from backend.engine.oriented_portable import alignment, aligned_crop, refine


def generate(root):
    rows, labels = [], {}
    rng = random.Random(915)
    for i in range(176):
        r = RotatedBox(cx=rng.uniform(50,78),cy=rng.uniform(50,78),width=rng.uniform(55,78),
                       height=rng.uniform(9,15),angle=rng.uniform(-90,90))
        im = Image.new("RGB",(128,128),(24,28,32))
        ImageDraw.Draw(im).polygon([tuple(p) for p in r.corners()],fill=(201,196,184))
        path = str(root/f"{i}.png")
        im.save(path)
        x,y,w,h = r.envelope()
        labels[path] = [dict(category_id=1,rotated=r.model_dump(),bbox=[x,y,w,h])]
        split = "train" if i<112 else "val" if i<144 else "test"
        rows.append([path,[[x,y,x+w,y+h,0]],split,str(i),str(i)])
    cfg = dict(task="detection",rows=rows,classes=["part"],input_size=320,epochs=55,batch=8,
               pretrained=False,device="cpu",preset="fast",orientedLabels=labels,
               advanced=dict(model="oriented_yolox_tiny",augmentation="none",learningRate=.001,patience=20))
    (root/"getitune-input.json").write_text(json.dumps(cfg),encoding="utf-8")


def evaluate(root):
    recipe=json.loads((root/"getitune-input.json").read_text(encoding="utf-8"))
    meta=json.loads((root/"model_meta.json").read_text(encoding="utf-8"))
    opts=ort.SessionOptions()
    opts.intra_op_num_threads=4
    model,head=[ort.InferenceSession(str(root/file),opts,providers=["CPUExecutionProvider"])
                for file in ("detector.onnx","orientation.onnx")]
    errors=[]
    total=0
    for path,_,split,*_ in recipe["rows"]:
        if split!="test":
            continue
        total+=1
        with Image.open(path) as im:
            boxes,cap=detect(model,meta,im,.4)
            refine(im,boxes,head)
            decision=alignment(boxes,.6,cap is not None)
            if decision["verdict"]=="ALIGNED":
                errors.append(angle_error(recipe["orientedLabels"][path][0]["rotated"]["angle"],decision["angle"]))
                aligned_crop(im,boxes[0]).save(root/f"aligned-{Path(path).name}")
    print(json.dumps(dict(total=total,aligned=len(errors),review=total-len(errors),
                          median=float(np.median(errors)) if errors else None,
                          p90=float(np.percentile(errors,90)) if errors else None)))


if __name__=="__main__":
    (generate if sys.argv[1]=="generate" else evaluate)(Path(sys.argv[2]))
