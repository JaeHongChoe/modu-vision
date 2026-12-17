"""Fit one product-default detection configuration without reading the test fold."""
import argparse
import json
import os
from pathlib import Path
import subprocess

from backend.api.v2.training_options import dense_epochs, memory_estimate
from backend.engine.getitune_adapter import dense_time_budget, detection_input_policy
from backend.engine.training_recipes import verified_dense_weights


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('store', type=Path)
    p.add_argument('output', type=Path)
    p.add_argument('--seed', required=True, type=int)
    p.add_argument('--budget', required=True, help="Photo count or all")
    p.add_argument('--fixed-epochs', type=int, help='Use a fixed number of epochs without the wall-clock cap')
    args = p.parse_args()
    if args.fixed_epochs is not None and args.fixed_epochs < 1:
        p.error('--fixed-epochs must be positive')
    device = 'cuda:0'
    verified_dense_weights('yolox_tiny', os.environ['PRETRAINED_WEIGHTS_CACHE_DIR'])
    rows = []
    classes = None
    for split in ('train','val'):
        data = json.loads((args.store / f'annotations_{split}.json').read_text(encoding='utf-8'))
        classes = [item['name'] for item in data['categories']]
        if split == 'train':
            order = json.loads((args.store / f'order_{args.seed}.json').read_text(encoding='utf-8'))
            count = len(order) if args.budget == 'all' else int(args.budget)
            if count <= 0 or count > len(order):
                raise ValueError("Unavailable training budget")
            selected = set(order[:count])
            data['images'] = [i for i in data['images'] if i['id'] in selected]
            data['annotations'] = [a for a in data['annotations'] if a['image_id'] in selected]
            sizing = detection_input_policy(data, device)
            if sizing['inputSize'] == 640 and not memory_estimate('detection',4,640,device)['fits']:
                sizing.update(inputSize=416,reason='gpu_memory_limit')
        boxes = {}
        for a in data['annotations']:
            x,y,w,h = a['bbox']
            boxes.setdefault(a['image_id'], []).append([x,y,x+w,y+h,a['category_id']-1])
        for i in data['images']:
            path = (args.store / 'images' / split / i['file_name']).resolve()
            rows.append([str(path), boxes.get(i['id'], []), split,i['photoId'],i['originalName']])
    recipe = dict(task='detection',preset='fast',device=device,pretrained=True,classes=classes,
                  advanced=dict(seed=args.seed),denseDefaults=True,batch=4,input_size=sizing['inputSize'],
                  inputSizePolicy=sizing,epochs=dense_epochs(count,device),validation_only=True,
                  trainingBudgetSeconds=dense_time_budget(count,device),rows=rows)
    if args.fixed_epochs is not None:
        recipe['epochs'] = args.fixed_epochs
        recipe['advanced']['patience'] = args.fixed_epochs + 1
        del recipe['trainingBudgetSeconds']
    args.output.mkdir(parents=True,exist_ok=False)
    spec = args.output.resolve() / 'getitune-input.json'
    spec.write_text(json.dumps(recipe), encoding='utf-8')
    with (args.output/'fit.log').open('w', encoding='utf-8') as log:
        subprocess.run([os.environ['MODU_GETITUNE_PYTHON'],'-I','backend/engine/getitune_fit.py',str(spec)],
                       stdout=log,stderr=subprocess.STDOUT,check=True)


if __name__ == '__main__':
    main()
