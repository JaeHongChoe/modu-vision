"""Use original photo geometry and the existing sealed COCO folds."""
import json
from collections import defaultdict

import numpy as np
import torch
from PIL import Image
from torchvision.transforms.functional import pil_to_tensor

from spikes.detector_candidates.tiles import clip_box, windows


class Photos:
    def __init__(self, store, fold, seed=None, budget=None):
        doc = json.loads((store / f'annotations_{fold}.json').read_text(encoding='utf-8'))
        self.folder = store / 'images' / fold
        self.images = {item['id']: item for item in doc['images']}
        self.classes = [c['name'] for c in sorted(doc['categories'], key=lambda c:c['id'])]
        self.boxes = defaultdict(list)
        for a in doc['annotations']:
            x, y, w, h = a['bbox']
            self.boxes[a['image_id']].append([x, y, x+w, y+h, a['category_id']-1])
        self.ids = list(self.images)
        if fold == 'train':
            self.ids = json.loads((store / f'order_{seed}.json').read_text(encoding='utf-8'))[:budget]
            assert len(self.ids) == budget

    def open(self, i):
        with Image.open(self.folder / self.images[i]['file_name']) as source:
            return source.convert('RGB')

    def views(self, i, tiled):
        w, h = self.images[i]['width'], self.images[i]['height']
        if tiled:
            return list(windows((w,h), 1024, 256))
        return [(0,0,w,h)]

    def view_target(self, i, window, tiled):
        x,y,r,b = window
        scale = 1 if tiled else 1024 / max(r-x,b-y)
        return [[v*scale for v in box[:4]] + [box[4]] for truth in self.boxes[i]
                if (box := clip_box(truth, window))]

    def train_window(self, i, tiled, rng):
        views = self.views(i,tiled)
        if tiled and self.boxes[i] and rng.random() < .75:
            positive = [v for v in views if self.view_target(i,v,True)]
            if positive:
                views = positive
        return views[rng.randrange(len(views))]


def tensor(image, window, tiled):
    crop = image.crop(window) if tiled else image
    if not tiled:
        scale = 1024 / max(crop.size)
        crop = crop.resize(tuple(round(n*scale) for n in crop.size), Image.Resampling.BICUBIC)
    value = pil_to_tensor(crop)
    w, h = crop.size
    padded = torch.zeros(3, (h+31)//32*32, (w+31)//32*32, dtype=torch.uint8)
    padded[:, :h, :w] = value
    return padded


def normalize(value):
    mean = value.new_tensor([.485,.456,.406], dtype=torch.float32)[None,:,None,None]
    std = value.new_tensor([.229,.224,.225], dtype=torch.float32)[None,:,None,None]
    return (value.float()/255-mean)/std


def area_results(rows, threshold, hit_path=None):
    from scripts.research.score_labelled_detection import totals
    from spikes.detector_candidates.contract import iou
    out = totals(rows, threshold)
    buckets = np.zeros((4,2), dtype=int)
    photo_hits = []
    for predictions, truth in rows:
        hit = set()
        for pred in sorted((p for p in predictions if p[-1]>=threshold), key=lambda p:-p[-1]):
            overlap, idx = max(((iou(pred[:4], b[:4]), i) for i,b in enumerate(truth)
                                if i not in hit and b[4]==pred[4]), default=(0,-1))
            if overlap>=.5:
                hit.add(idx)
        photo_hits.append(sorted(hit))
        for i,(x,y,r,b,_) in enumerate(truth):
            bucket = sum((r-x)*(b-y)>=edge**2 for edge in (128,256,512))
            buckets[bucket] += [int(i in hit),1]
    assert buckets[:,0].sum() == out['counts']['matched']
    if hit_path is not None:
        hit_path.write_text(json.dumps(photo_hits), encoding='utf-8')
    out['area'] = buckets.tolist()
    return out
