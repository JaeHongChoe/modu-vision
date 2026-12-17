"""Measure end-to-end held-out latency of existing ONNX product exports on CUDA."""
import argparse
import json
from pathlib import Path
import time

import onnxruntime as ort
from PIL import Image

from backend.engine.getitune_portable import detect


def main():
    p=argparse.ArgumentParser()
    p.add_argument('data',type=Path)
    args=p.parse_args()
    data=args.data
    assert 'CUDAExecutionProvider' in ort.get_available_providers()
    models=[*sorted((data/'head-fixed').glob('P-*')),data/'small-head-reproduction/product-41-100']
    if not all((m/'test.json').exists() for m in models):
        raise ValueError('Complete released test scoring before timing the same photos')
    photos=json.loads((data/'store/annotations_test.json').read_text(encoding='utf-8'))['images'][:17]
    timings={}
    opts=ort.SessionOptions()
    opts.intra_op_num_threads=2
    opts.inter_op_num_threads=1
    for model in models:
        net=ort.InferenceSession(str(model/'detector.onnx'),sess_options=opts,
                                 providers=[('CUDAExecutionProvider',{'device_id':0}),'CPUExecutionProvider'])
        assert net.get_providers()[0]=='CUDAExecutionProvider'
        meta=json.loads((model/'model_meta.json').read_text(encoding='utf-8'))
        times=[]
        for idx,item in enumerate(photos):
            start=time.monotonic()
            with Image.open(data/'store/images/test'/item['file_name']) as img:
                detect(net,meta,img.convert('RGB'))
            if idx:
                times.append(time.monotonic()-start)
        key=model.name if model.parent.name=='head-fixed' else 'P-time-41-100'
        timings[key]=sum(times)*1000/len(times)
        (model/'gpu-latency.json').write_text(json.dumps(dict(ms=sum(times)*1000/len(times),photos=len(times))), encoding='utf-8')
        del net
    print(json.dumps(timings,indent=2))


if __name__=='__main__':
    main()
