"""Validate or evaluate an exported product checkpoint with the original CPU decoder."""
import argparse
import hashlib
import json
from pathlib import Path
import time

import numpy as np
import onnxruntime as ort

from backend.engine.getitune_portable import detect
from backend.engine.inspection_session import session
from .data import Photos, area_results


def main():
    p=argparse.ArgumentParser()
    p.add_argument('store',type=Path)
    p.add_argument('model',type=Path)
    p.add_argument('--release',type=Path)
    p.add_argument('--name')
    args=p.parse_args()
    dest=args.model
    with (dest/'detector.onnx').open('rb') as f:
        digest=hashlib.file_digest(f,'sha256').hexdigest()
    opts=ort.SessionOptions()
    opts.intra_op_num_threads=2
    opts.inter_op_num_threads=1
    engine=session(dest/'detector.onnx',opts)
    meta=json.loads((dest/'model_meta.json').read_text(encoding='utf-8'))
    fold='test' if args.release else 'val'
    if args.release:
        frozen=json.loads(args.release.read_text(encoding='utf-8'))[args.name or dest.name]
        assert frozen['sha256']==digest
        (dest/'test-opened').touch(exist_ok=False)
    photos=Photos(args.store,fold)
    rows,times=[],[]
    for j,i in enumerate(photos.ids):
        start=time.monotonic()
        image=photos.open(i)
        boxes,_=detect(engine,meta,image)
        if 1<=j<=16:
            times.append(time.monotonic()-start)
        pred=[[b['x'],b['y'],b['x']+b['w'],b['y']+b['h'],photos.classes.index(b['cls']),float(b['confidence'])] for b in boxes]
        rows.append((pred,photos.boxes[i]))
    threshold=frozen['threshold'] if args.release else min(max((p[-1] for p in pred),default=0) for pred,truth in rows if truth)
    out=area_results(rows,threshold,dest/'test-hits.json' if args.release else None)
    out.update(threshold=threshold,sha256=digest,tiles=False,latency_ms=1000*np.mean(times),
               peak_reserved=meta['peak_reserved_bytes'],epochs=meta['epochsRun'],
               train_seconds=(dest/'detector.onnx').stat().st_mtime-(dest/'getitune-input.json').stat().st_mtime)
    (dest/f'{fold}.json').write_text(json.dumps(out), encoding='utf-8')
    print(dest.name,fold,out['area'],out['counts'],flush=True)


if __name__=='__main__':
    main()
