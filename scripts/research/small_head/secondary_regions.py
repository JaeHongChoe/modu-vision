"""Compare rasterized box detections to the same semantic components as the published report."""
from collections import Counter,defaultdict
import json
import math
from pathlib import Path
import sys

import numpy as np
from PIL import Image

from backend.engine.segmentation_runtime import compare
from .data import Photos
from .secondary import CLASSES


def main():
    root=Path(sys.argv[1])
    model=root/'H3-41-194'
    photos=Photos(root/'store','test')
    outputs=json.loads((model/'mask-input.json').read_text(encoding='utf-8'))
    totals=defaultdict(Counter)
    for i,boxes in zip(photos.ids,outputs,strict=True):
        with Image.open(root/'store/masks/test'/f'{i}.png') as img:
            truth=np.asarray(img)
        pred=np.zeros_like(truth)
        confidence=np.zeros(truth.shape,dtype=np.float32)
        for x,y,r,b,cls,score in sorted(boxes,key=lambda box:box[-1]):
            left,top,right,bottom=[math.ceil(v-.5) for v in (x,y,r,b)]
            pred[top:bottom,left:right]=int(cls)+1
            confidence[top:bottom,left:right]=score
        result=compare(truth,pred,CLASSES,confidence)
        for cls,counts in result['perClass'].items():
            totals[cls].update(counts)
    print(json.dumps(totals,indent=2))


if __name__=='__main__':
    main()
