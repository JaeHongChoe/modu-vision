"""Rebuild one fold of the published ceramic comparison from its hash-verified receipt."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from backend.engine.segmentation_geometry import components

CLASSES=['background','Bow','Crack']


def main():
    p=argparse.ArgumentParser()
    for arg in ('source','receipt','store'):
        p.add_argument(arg,type=Path)
    p.add_argument('fold',choices=['train','val','test'])
    p.add_argument('--release',type=Path)
    args=p.parse_args()
    if args.fold=='test':
        assert args.release and 'H3-41-194' in json.loads(args.release.read_text(encoding='utf-8'))
    rows=json.loads(args.receipt.read_text(encoding='utf-8'))
    rows=sorted((r for r in rows if r['split']==args.fold),key=lambda r:r['photoId'])
    assert len(rows)=={'train':194,'val':25,'test':25}[args.fold]
    sources=defaultdict(list)
    for path in args.source.rglob('*'):
        if path.is_file():
            sources[path.name].append(path)
    images,annotations=[],[]
    folder=args.store/'images'/args.fold
    masks=args.store/'masks'/args.fold
    folder.mkdir(parents=True,exist_ok=True)
    masks.mkdir(parents=True,exist_ok=True)
    shapes=set()
    for i,r in enumerate(rows):
        for photo in sources[r['name']]:
            sidecar=photo.with_suffix('.json')
            if sidecar.is_file() and hashlib.sha256(photo.read_bytes()).hexdigest()==r['photoId']:
                break
        else:
            raise ValueError('Archived source image could not be verified')
        data=json.loads(sidecar.read_text(encoding='utf-8-sig'))
        with Image.open(photo) as im:
            w,h=im.size
        assert (w,h)==(data['imageWidth'],data['imageHeight'])
        mask=Image.new('L',(w,h))
        draw=ImageDraw.Draw(mask)
        for shape in data['shapes']:
            draw.polygon([tuple(p) for p in shape['points']],CLASSES.index(shape['label']))
        _,regions=components(np.asarray(mask),CLASSES)
        mask.save(masks/f'{i}.png')
        name=f'{i}{photo.suffix}'
        dest=folder/name
        if not dest.exists():
            dest.symlink_to(photo.resolve())
        images.append(dict(id=i,width=w,height=h,file_name=name))
        shapes.add((w,h))
        for region in regions:
            annotations.append(dict(image_id=i, category_id=CLASSES.index(region['cls']),
                                    bbox=[region[k] for k in ('x','y','w','h')]))
    categories=[dict(id=i,name=name) for i,name in enumerate(CLASSES) if i]
    (args.store/f'annotations_{args.fold}.json').write_text(json.dumps(dict(images=images,annotations=annotations,categories=categories)), encoding='utf-8')
    if args.fold=='train':
        (args.store/'order_41.json').write_text(json.dumps(list(range(len(images)))), encoding='utf-8')
    print(args.fold,len(images),len(annotations),sorted(shapes))


if __name__=='__main__':
    main()
