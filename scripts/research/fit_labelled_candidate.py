"""Fit the Nano candidate in its native framework and score original photos."""
import argparse
import hashlib
import json
from pathlib import Path

from rfdetr import RFDETRNano

from scripts.research.score_labelled_detection import evaluate, read_fold
from spikes.detector_candidates.dataset import write_coco
from spikes.detector_candidates.tiles import tiled_infer, write_training_tiles


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('store',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('weights',type=Path)
    p.add_argument('--budget',required=True)
    p.add_argument('--seed',required=True,type=int)
    p.add_argument('--epochs',required=True,type=int)
    p.add_argument('--tile',action='store_true')
    args = p.parse_args()
    digest = hashlib.sha256(args.weights.read_bytes()).hexdigest()
    if digest != 'd8d6b9ee57d4d0ed2b1f305163624712a0532cb7bce0c747317984fc5457440d':
        raise ValueError('Unexpected candidate weight digest')
    args.output.mkdir(parents=True,exist_ok=False)
    data = json.loads((args.store/'annotations_train.json').read_text(encoding='utf-8'))
    names = [c['name'] for c in data['categories']]
    order = json.loads((args.store/f'order_{args.seed}.json').read_text(encoding='utf-8'))
    budget = len(order) if args.budget == 'all' else int(args.budget)
    if not 0 < budget <= len(order):
        raise ValueError('Unavailable photo count')
    selected = set(order[:budget])
    allowed = {i['file_name'] for i in data['images'] if i['id'] in selected}
    rows = []
    for split in ('train','val'):
        for path,boxes in read_fold(args.store,split):
            if split == 'val' or path.name in allowed:
                rows.append((str(path),[[*b[:4],names.index(b[4])] for b in boxes],split))
    if args.tile:
        rows = write_training_tiles(rows,args.output/'tiles',1024,256)
    dataset = write_coco(args.output/'coco',names,rows)
    model = RFDETRNano(pretrain_weights=str(args.weights))
    model.train(dataset_dir=str(dataset),output_dir=str(args.output),epochs=args.epochs,
                seed=args.seed,batch_size=4,grad_accum_steps=1,num_workers=0,run_test=False,
                tensorboard=False,wandb=False,multi_scale=False,devices=1)
    model = RFDETRNano.from_checkpoint(args.output/'checkpoint_best_total.pth')

    def predict(image):
        detections = model.predict(image,threshold=0.001)
        return [[*map(float,box),int(cls),float(score)]
                for box,cls,score in zip(detections.xyxy,detections.class_id,detections.confidence)
                if 0 <= cls < len(names)]

    def full_photo(image):
        boxes = tiled_infer(image,predict,1024,256) if args.tile else predict(image)
        return [[*box[:4],names[box[4]],box[5]] for box in sorted(boxes,key=lambda b:-b[5])[:100]]
    evaluate(args.store,full_photo,args.output)


if __name__=='__main__':
    main()
