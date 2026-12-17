"""Export only cell-level and source-area aggregate counts after the release."""
import json
from pathlib import Path
import sys

from .data import Photos


def main():
    data=Path(sys.argv[1])
    release=json.loads(Path(sys.argv[2]).read_text(encoding='utf-8'))
    photos=Photos(data/'store','test')
    root=data/'head-fixed'
    out={}
    for key,info in release.items():
        if key.startswith('validation_'):
            continue
        timed=key=='P-time-41-100'
        dest=data/'small-head-reproduction/product-41-100' if timed else root/key
        res=json.loads((dest/'test.json').read_text(encoding='utf-8'))
        hits=json.loads((dest/'test-hits.json').read_text(encoding='utf-8'))
        assert (dest/'test-opened').exists()
        assert (info['sha256'],info['threshold'])==(res['sha256'],res['threshold'])
        assert len(photos.ids)==len(hits)==res['counts']['photos']==289
        assert res['counts']['objects']==1287 and res['counts']['defect']==237
        if key.startswith('P-'):
            stats={k:res[k] for k in ('train_seconds','peak_reserved','epochs')}
            meta=json.loads((dest/'model_meta.json').read_text(encoding='utf-8'))
            stats['input_size']=meta['input_size'][0]
        else:
            stats=json.loads((dest/'train.json').read_text(encoding='utf-8'))
            _,seed,n=key.split('-')
            base=json.loads((root/f'P-{seed}-{n}'/'test-hits.json').read_text(encoding='utf-8'))
            paired=[[0,0,0] for _ in range(4)]
            for i,hh,pp in zip(photos.ids,hits,base,strict=True):
                for j in set(hh)|set(pp):
                    x,y,r,b,_=photos.boxes[i][j]
                    bracket=sum((r-x)*(b-y)>=edge**2 for edge in (128,256,512))
                    column=0 if j in hh and j in pp else 1 if j in hh else 2
                    paired[bracket][column]+=1
            stats['both_head_only_product_only']=paired
        stats['by_class']={photos.classes[int(idx)]:values for idx,values in res['by_class'].items()}
        out[key]={**stats,**{k:res[k] for k in ('counts','area','latency_ms','threshold','by_short_edge_px')}}
    print(json.dumps(out,indent=2))


if __name__=='__main__':
    main()
