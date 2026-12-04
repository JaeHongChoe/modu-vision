"""Generate deterministic rotated parts and thin defects with crowded and empty frames."""
import json
from pathlib import Path
import random
import sys

from PIL import Image, ImageDraw
from backend.engine.oriented_geometry import RotatedBox


def generate(root):
    rng = random.Random(472)
    rows, annotations = [], {}
    for i in range(156):
        im = Image.new("RGB",(192,192),(34,35,32))
        draw = ImageDraw.Draw(im)
        count = (0,1,1,2,4,5)[i%6]
        locations = rng.sample([(x,y) for x in (36,96,156) for y in (36,96,156)],count)
        name = str(root/f"{i}.png")
        labels, annotations[name] = [], []
        for cx,cy in locations:
            box = RotatedBox(cx=cx+rng.uniform(-6,6),cy=cy+rng.uniform(-6,6),
                             width=rng.uniform(28,50),height=rng.uniform(3,14),angle=rng.uniform(-90,90))
            draw.polygon([tuple(p) for p in box.corners()],fill=(193,186,177))
            x,y,w,h = box.envelope()
            labels.append([x,y,x+w,y+h,0])
            annotations[name].append(dict(bbox=[x,y,w,h],rotated=box.model_dump(),category_id=1))
        im.save(name)
        rows.append([name,labels,"train" if i<108 else "val" if i<132 else "test",str(i),str(i)])
    cfg=dict(task="detection",rows=rows,classes=["part"],input_size=320,epochs=15,batch=8,
             pretrained=False,device="cpu",preset="fast",advanced=dict(model="oriented_yolox_tiny",augmentation="none",learningRate=.001),
             orientedLabels=annotations)
    (root/"getitune-input.json").write_text(json.dumps(cfg),encoding="utf-8")


if __name__=="__main__":
    generate(Path(sys.argv[1]))
