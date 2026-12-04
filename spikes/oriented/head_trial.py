"""Oracle-crop direction trial: tapered versus symmetric parts, balanced labelled ends."""
import math
from pathlib import Path
import random
import sys

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageDraw

from backend.engine.oriented_geometry import RotatedBox
from backend.engine.oriented_portable import refine

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"backend/engine"))
from oriented_fit import fit_head


def generate(root, asymmetric):
    rng = random.Random(825)
    rows, labels = [], {}
    for i in range(240):
        angle = rng.uniform(-90,90)
        direction = bool(i%2)
        theta = math.radians(angle)
        r = RotatedBox(cx=40,cy=40,width=rng.uniform(35,55),height=rng.uniform(7,12),
                       angle=angle,direction=direction)
        center = np.array([r.cx,r.cy])
        along = np.array([math.cos(theta),math.sin(theta)])*(1 if direction else -1)
        across = np.array([-along[1],along[0]])
        pts = [(center + x*r.width*along + y*r.height*across).tolist()
               for x,y in ([(-.5,-.5),(.28,-.5),(.5,0),(.28,.5),(-.5,.5)] if asymmetric else
                            [(-.5,-.5),(.5,-.5),(.5,.5),(-.5,.5)])]
        image = Image.new("RGB",(80,80),(42,42,42))
        ImageDraw.Draw(image).polygon([tuple(p) for p in pts], fill=(187,187,187))
        name = str(root/f"{i}.png")
        image.save(name)
        rows.append([name,[],"train" if i<160 else "test"])
        labels[name] = [dict(bbox=r.envelope(),rotated=r.model_dump())]
    return rows, labels


def trial(root, asymmetric):
    rows, labels = generate(root, asymmetric)
    fit_head(root,dict(rows=rows,orientedLabels=labels))
    head = ort.InferenceSession(str(root/"orientation.onnx"),providers=["CPUExecutionProvider"])
    error, decisive = [],[]
    for name,_,split in rows:
        if split!="test":
            continue
        sample = labels[name][0]
        expected = sample["rotated"]
        truth = expected["angle"]+(0 if expected["direction"] else 180)
        b = dict(zip(("x","y","w","h"),sample["bbox"]))
        with Image.open(name) as image:
            refine(image,[b],head)
        predicted = b["rotated"]["angle"]+(180 if b["headScore"] < 0 else 0)
        err = abs((truth-predicted+180)%360-180)
        error.append(err)
        if abs(b["headScore"])>=.8:
            decisive.append(err)
    print(dict(asymmetric=asymmetric,total=len(error),correctEnd=sum(e<90 for e in error),
               median=float(np.median(error)),p90=float(np.percentile(error,90)),
               highScore=len(decisive),wrongHigh=sum(e>=90 for e in decisive)))


if __name__=="__main__":
    for asymmetric in (True,False):
        trial(Path(sys.argv[1]),asymmetric)
