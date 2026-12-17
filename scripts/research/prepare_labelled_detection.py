"""Build a common detection store from a private, read-only rectangle export."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
import os
from pathlib import Path
import random

from PIL import Image


def rectangles(annotation):
    boxes = []
    for shape in annotation["result"]:
        value = shape["value"]
        if shape["type"] != "rectanglelabels" or len(value["rectanglelabels"]) != 1:
            raise ValueError("Unsupported geometry")
        w, h = shape["original_width"], shape["original_height"]
        if shape.get("image_rotation", 0):
            raise ValueError("Rotated image coordinate frame")
        x, y = value["x"] * w / 100, value["y"] * h / 100
        dx, dy = value["width"] * w / 100, value["height"] * h / 100
        angle = math.radians(value.get("rotation", 0))
        corners = [(x + a*math.cos(angle) - b*math.sin(angle),
                    y + a*math.sin(angle) + b*math.cos(angle))
                   for a in (0, dx) for b in (0, dy)]
        xs, ys = zip(*corners)
        left, top = max(0, min(xs)), max(0, min(ys))
        width, height = min(w, max(xs)) - left, min(h, max(ys)) - top
        if min(width, height) <= 0:
            raise ValueError("Empty enclosure")
        boxes.append((value["rectanglelabels"][0], left, top, width, height, w, h))
    return sorted(boxes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("records", type=Path)
    parser.add_argument("images", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--uncertain-label", action="append", default=[])
    args = parser.parse_args()
    photos = defaultdict(list)
    for line in args.records.read_text(encoding='utf-8').splitlines():
        row = json.loads(line)
        path = (args.images / row["path"]).resolve()
        if not path.is_relative_to(args.images.resolve()):
            raise ValueError("Image outside supplied directory")
        photos[path].append(row)
    eligible = []
    labels = set()
    excluded = Counter()
    digests = {}
    for path, rows in sorted(photos.items()):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest in digests:
            photos[digests[digest]].extend(rows)
        else:
            digests[digest] = path
    for digest, path in sorted(digests.items()):
        rows = photos[path]
        groups = {r["group"] for r in rows}
        if not all(groups):
            raise ValueError('Missing part group')
        variants = {tuple(rectangles(a)) for r in rows for a in r["annotations"]}
        if len(groups) != 1 or len(variants) != 1:
            excluded["conflicting"] += 1
            continue
        boxes = variants.pop()
        if any(b[0] in args.uncertain_label for b in boxes):
            excluded["uncertain"] += 1
            continue
        with Image.open(path) as image:
            w, h = image.size
            image.verify()
        if any(b[-2:] != (w, h) for b in boxes):
            raise ValueError("Image dimensions disagree with annotation")
        eligible.append((digest, path, groups.pop(), boxes, w, h))
        labels.update(b[0] for b in boxes)
    labels = sorted(labels)
    groups = sorted({r[2] for r in eligible})
    random.Random(41).shuffle(groups)
    n = max(1, round(0.15 * len(groups)))
    mapping = {g: ('test' if i<n else 'val' if i<2*n else 'train') for i,g in enumerate(groups)}
    args.output.mkdir(parents=True, exist_ok=False)
    categories = [dict(id=i+1, name=name) for i,name in enumerate(labels)]
    for split in ('train','val','test'):
        target = args.output / 'images' / split
        target.mkdir(parents=True)
        images, annotations = [], []
        for digest, path, group, boxes, w, h in eligible:
            if mapping[group] != split:
                continue
            name = digest + path.suffix.lower()
            os.link(path, target / name)
            idx = len(images)+1
            images.append(dict(id=idx, photoId=digest, originalName=name, file_name=name, width=w, height=h, group=group,
                               groundTruthMarked=any(a['gold'] for r in photos[path] for a in r['annotations']),
                               independentlyReviewed=None))
            for label,x,y,bw,bh,*_ in boxes:
                annotations.append(dict(id=len(annotations)+1,image_id=idx,category_id=labels.index(label)+1,
                                        bbox=[x,y,bw,bh],area=bw*bh,iscrowd=0))
        data = dict(images=images,annotations=annotations,categories=categories)
        (args.output / f'annotations_{split}.json').write_text(json.dumps(data), encoding='utf-8')
        print(split,len(images),len(annotations),len({i['group'] for i in images}))
        if split == 'train':
            for seed in (41,42,43):
                order = [i['id'] for i in images]
                random.Random(seed).shuffle(order)
                (args.output / f'order_{seed}.json').write_text(json.dumps(order), encoding='utf-8')
    print('unique content',len(digests),'excluded',dict(excluded))


if __name__ == "__main__":
    main()
