"""Compare identical YOLOX candidates before and after the orientation stage."""
import json
from pathlib import Path
import sys
import time

import numpy as np
from PIL import Image
import onnxruntime as ort

from backend.engine.getitune_portable import detect
from backend.engine.oriented_geometry import RotatedBox
from backend.engine.oriented_portable import refine
from backend.engine.oriented_metrics import summarize


def measure(root):
    recipe = json.loads((root/"getitune-input.json").read_text(encoding="utf-8"))
    meta = json.loads((root/"model_meta.json").read_text(encoding="utf-8"))
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    detector, head = [ort.InferenceSession(str(root/f),options,providers=["CPUExecutionProvider"]) for f in ("detector.onnx","orientation.onnx")]
    results = {}
    for oriented in (False,True):
        rows,ms = [],[]
        for name,_,split,*_ in recipe["rows"]:
            if split != "test":
                continue
            with Image.open(name) as im:
                start = time.perf_counter()
                boxes,_ = detect(detector,meta,im)
                if oriented:
                    refine(im,boxes,head)
                ms.append((time.perf_counter()-start)*1000)
                if not oriented:
                    for b in boxes:
                        w,h = b["w"],b["h"]
                        b["rotated"] = RotatedBox(cx=b["x"]+w/2,cy=b["y"]+h/2,width=max(w,h),height=min(w,h),
                                                  angle=0 if w>=h else -90).model_dump()
                rows.append((recipe["orientedLabels"][name],boxes))
        results["oriented" if oriented else "axisAligned"] = dict(msPerPhoto=np.mean(ms),**summarize(rows,recipe["classes"],(1,3)))
    print(json.dumps(results))


if __name__=="__main__":
    measure(Path(sys.argv[1]))
