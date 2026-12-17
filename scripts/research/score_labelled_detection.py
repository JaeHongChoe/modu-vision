"""Evaluate a frozen detector. Set the review threshold using validation photos only."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from PIL import Image

from spikes.detector_candidates.contract import iou


def read_fold(store, split):
    data = json.loads((store / f'annotations_{split}.json').read_text(encoding='utf-8'))
    classes = {c['id']: c['name'] for c in data['categories']}
    boxes = defaultdict(list)
    for a in data['annotations']:
        x,y,w,h = a['bbox']
        boxes[a['image_id']].append([x,y,x+w,y+h,classes[a['category_id']]])
    for item in data['images']:
        yield store/'images'/split/item['file_name'], boxes[item['id']]


def totals(rows, threshold):
    counts = Counter()
    by_class, by_size = defaultdict(Counter), defaultdict(Counter)
    for predictions, truth in rows:
        counts['photos'] += 1
        selected = sorted((p for p in predictions if p[-1] >= threshold),key=lambda p:-p[-1])
        counts['defect' if truth else 'empty'] += 1
        counts['flagged_defect'] += bool(truth and selected)
        counts['passed_empty'] += not truth and not selected
        hit = set()
        for pred in selected:
            choices = [(iou(pred[:4],b[:4]),i) for i,b in enumerate(truth) if i not in hit and b[4]==pred[4]]
            overlap, index = max(choices,default=(0,None))
            if overlap >= 0.5:
                hit.add(index)
            else:
                counts['false_boxes'] += 1
        counts['location_hit'] += bool(hit)
        counts['objects'] += len(truth)
        counts['matched'] += len(hit)
        for i,(x,y,x2,y2,cls) in enumerate(truth):
            short = min(x2-x,y2-y)
            for bucket in (by_class[cls],by_size['<64' if short<64 else '64-159' if short<160 else '>=160']):
                bucket['total'] += 1
                bucket['found'] += i in hit
    return dict(counts=counts,by_class=by_class,by_short_edge_px=by_size)


def evaluate(store, predict, root):
    def run(split):
        for path, truth in read_fold(store,split):
            with Image.open(path) as image:
                pred = predict(image)
            yield pred,truth
    val = list(run('val'))
    maxima = [max((p[-1] for p in pred), default=0) for pred,truth in val if truth]
    if not maxima:
        raise ValueError('No defective validation photos')
    threshold = min(maxima)
    results = dict(threshold=threshold, validation=totals(val,threshold))
    # Reserve this checkpoint's single evaluation before loading test photos.
    (root / 'test-opened').touch(exist_ok=False)
    results['test'] = totals(run('test'),threshold)
    (root/'scores.json').write_text(json.dumps(results,indent=2), encoding='utf-8')


def main():
    from backend.engine.getitune_portable import detect
    from backend.engine.inspection_session import session
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('store',type=Path)
    p.add_argument('model',type=Path)
    args = p.parse_args()
    meta = json.loads((args.model/'model_meta.json').read_text(encoding='utf-8'))
    import onnxruntime as ort
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    engine = session(args.model/'detector.onnx', options)

    def predict(image):
        boxes,_ = detect(engine, meta, image)
        return [[b['x'],b['y'],b['x']+b['w'],b['y']+b['h'],b['cls'],float(b['confidence'])] for b in boxes]
    evaluate(args.store,predict,args.model)


if __name__ == '__main__':
    main()
