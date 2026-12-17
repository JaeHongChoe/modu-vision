"""Best integer-grid IoU per source box, including clipping to each possible tile."""
from itertools import product
from math import floor,ceil
from pathlib import Path
import argparse
import json

from spikes.detector_candidates.contract import iou
from spikes.detector_candidates.tiles import windows
from .data import Photos


def reachable(box, window, sx, sy):
    left,top,right,bottom=window
    local=[(box[0]-left)*sx,(box[1]-top)*sy,(box[2]-left)*sx,(box[3]-top)*sy]
    w,h=round((right-left)*sx),round((bottom-top)*sy)
    if local[2]<=0 or local[3]<=0 or local[0]>=w or local[1]>=h:
        return False
    choices=[]
    for v,limit in zip(local,(w,h,w,h)):
        v=min(max(v,0),limit)
        choices.append({floor(v),ceil(v)})
    return any(iou(candidate,local)>=.5 for candidate in product(*choices))


def main():
    p=argparse.ArgumentParser()
    p.add_argument('store',type=Path)
    p.add_argument('fold',choices=['val','test'])
    p.add_argument('--release',type=Path)
    args=p.parse_args()
    if args.fold=='test':
        assert args.release and 'validation_winner' in json.loads(args.release.read_text(encoding='utf-8'))
    photos=Photos(args.store,args.fold)
    counts={k:[[0,0] for _ in range(4)] for k in ['416','640','1024','tiles']}
    for i in photos.ids:
        w,h=photos.images[i]['width'],photos.images[i]['height']
        for box in photos.boxes[i]:
            area=(box[2]-box[0])*(box[3]-box[1])
            b=sum(area>=v**2 for v in (128,256,512))
            for k in counts:
                if k=='tiles':
                    found=any(reachable(box,v,1,1) for v in windows((w,h),1024,256))
                else:
                    ratio=int(k)/max(w,h)
                    found=reachable(box,(0,0,w,h),round(w*ratio)/w,round(h*ratio)/h)
                counts[k][b][0]+=found
                counts[k][b][1]+=1
    print(json.dumps(counts))


if __name__=='__main__':
    main()
