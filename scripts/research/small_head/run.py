"""Fit and validate one cell, or score a committed cell on the held-out fold."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import time

import numpy as np
import torch
from torchvision.ops import batched_nms

from .data import Photos, area_results, normalize, tensor
from .model import Head, backbone, features, loss, proposals


class Detector:
    def __init__(self,args,classes):
        size = 'base' if args.arm == 'H4' else 'large'
        self.adapt = args.arm == 'H3'
        weights, = args.weights.glob(f'vit_{size}_patch16_dinov3.*/*/model.safetensors')
        self.net = backbone(size,weights,self.adapt)
        self.head = Head(self.net.embed_dim,classes).cuda()
        self.cache = args.root/'features'/size/('tiles' if args.tiles else 'full')
        self.tiles = args.tiles

    def maps(self, photos, requests, cache=True, opened=None):
        folder = self.cache/photos.folder.name
        if cache and not self.adapt:
            folder.mkdir(parents=True,exist_ok=True)
        maps, missing, files = [None]*len(requests), [], []
        for j,(i,v) in enumerate(requests):
            file = folder/f'{i}-{v[0]}-{v[1]}.npy'
            files.append(file)
            if cache and not self.adapt and file.exists():
                maps[j] = torch.from_numpy(np.load(file)).cuda()
            else:
                missing.append(j)
        if missing:
            buffers = []
            for j in missing:
                i,v = requests[j]
                image = opened if opened is not None else photos.open(i)
                buffers.append(tensor(image,v,self.tiles))
            with torch.set_grad_enabled(self.adapt and torch.is_grad_enabled()), torch.autocast('cuda',dtype=torch.bfloat16):
                result = features(self.net,normalize(torch.stack(buffers).cuda()))
            for j, fmap in zip(missing,result.unbind()):
                maps[j] = fmap.half()
                if cache and not self.adapt:
                    np.save(files[j],maps[j].detach().cpu().numpy())
        return torch.stack(maps)

    def run_head(self, fmap):
        with torch.autocast('cuda',dtype=torch.bfloat16):
            return self.head(fmap)

    @torch.no_grad()
    def predict(self,photos,i,cache):
        image = photos.open(i)
        views = photos.views(i,self.tiles)
        results = []
        for start in range(0,len(views),2):
            group = views[start:start+2]
            f = self.maps(photos,[(i,v) for v in group],cache,image)
            scale = 1 if self.tiles else 1024/max(image.size)
            w,h = group[0][2]-group[0][0], group[0][3]-group[0][1]
            for pred,v in zip(proposals(self.run_head(f),round(w*scale),round(h*scale)),group):
                pred[:,:4] /= scale
                pred[:,:4] += pred.new_tensor([v[0],v[1],v[0],v[1]])
                results.append(pred)
        out = torch.cat(results)
        keep = batched_nms(out[:,:4],out[:,5],out[:,4].long(),.5)[:100] if self.tiles else slice(None)
        return out[keep].cpu().tolist()


def train(args, model, photos):
    params = [{'params':model.head.parameters(),'lr':.0003}]
    if model.adapt:
        params.append({'params':[p for p in model.net.parameters() if p.requires_grad],'lr':.0001})
    optim = torch.optim.AdamW(params,weight_decay=.01)
    rng = random.Random(args.seed)
    torch.cuda.reset_peak_memory_stats()
    started = time.monotonic()
    for epoch in range(10):
        ids = photos.ids.copy()
        rng.shuffle(ids)
        for j in range(0,len(ids),2):
            requests = [(i,photos.train_window(i,model.tiles,rng)) for i in ids[j:j+2]]
            targets = [torch.tensor(photos.view_target(i,v,model.tiles),device='cuda').reshape(-1,5) for i,v in requests]
            fmap = model.maps(photos,requests)
            cost = loss(model.run_head(fmap),targets)
            if not torch.isfinite(cost):
                raise ValueError('Non-finite loss')
            optim.zero_grad(set_to_none=True)
            cost.backward()
            optim.step()
        print(args.arm,args.budget,args.seed,'epoch',epoch+1,flush=True)
    torch.cuda.synchronize()
    return dict(train_seconds=time.monotonic()-started,peak_reserved=torch.cuda.max_memory_reserved())


def checkpoint(model):
    return dict(head=model.head.state_dict(),adapters={n:p.detach() for n,p in model.net.named_parameters() if p.requires_grad})


def main():
    p=argparse.ArgumentParser()
    for arg in ('store','root','weights'):
        p.add_argument(arg,type=Path)
    p.add_argument('arm',choices=['H1','H2','H3','H4'])
    p.add_argument('budget',type=int)
    p.add_argument('seed',type=int)
    p.add_argument('--tiles',action='store_true')
    p.add_argument('--release',type=Path)
    p.add_argument('--save-mask-input',action='store_true',help='Retain selected boxes on server for region comparison')
    args=p.parse_args()
    assert torch.cuda.device_count()==1
    torch.manual_seed(args.seed)
    torch.set_num_threads(2)
    name=f'{args.arm}-{args.seed}-{args.budget}'
    dest=args.root/name
    dest.mkdir(parents=True,exist_ok=True)
    fold='test' if args.release else 'val'
    if args.release:
        frozen=json.loads(args.release.read_text(encoding='utf-8'))[name]
        assert frozen['tiles']==args.tiles
    photos=Photos(args.store,'train',args.seed,args.budget)
    model=Detector(args,len(photos.classes))
    path=dest/'detector.pt'
    if not path.exists():
        if args.release:
            raise ValueError('Missing frozen checkpoint')
        stats=train(args,model,photos)
        torch.save(checkpoint(model),path.with_suffix('.part'))
        path.with_suffix('.part').replace(path)
        (dest/'train.json').write_text(json.dumps(stats), encoding='utf-8')
    else:
        ck=torch.load(path,weights_only=True)
        model.head.load_state_dict(ck['head'])
        with torch.no_grad():
            for n,w in ck['adapters'].items():
                model.net.get_parameter(n).copy_(w)
    with path.open('rb') as f:
        digest=hashlib.file_digest(f,'sha256').hexdigest()
    if args.release:
        assert frozen['sha256']==digest
        (dest/'test-opened').touch(exist_ok=False)
    photos=Photos(args.store,fold)
    model.head.eval()
    rows,times=[],[]
    for j,i in enumerate(photos.ids):
        # Include decoding and NMS; bypass the feature cache for timing.
        start=time.monotonic()
        pred=model.predict(photos,i,cache=j>=17)
        if 1<=j<=16:
            times.append(time.monotonic()-start)
        rows.append((pred,photos.boxes[i]))
    threshold = frozen['threshold'] if args.release else min(max((p[-1] for p in preds),default=0) for preds,truth in rows if truth)
    out=area_results(rows,threshold,dest/'test-hits.json' if args.release else None)
    out.update(threshold=threshold,sha256=digest,tiles=args.tiles,latency_ms=1000*np.mean(times))
    if args.save_mask_input:
        assert args.release
        selected=[[p for p in pred if p[-1]>=threshold] for pred,_ in rows]
        (dest/'mask-input.json').write_text(json.dumps(selected), encoding='utf-8')
    (dest/f'{fold}.json').write_text(json.dumps(out), encoding='utf-8')
    print(name,fold,out['area'],out['counts'],flush=True)


if __name__=='__main__':
    main()
