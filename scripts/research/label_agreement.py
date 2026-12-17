"""Compare submissions per identical image, distinguishing repeated and different authors."""
import argparse
from collections import Counter, defaultdict
import hashlib
from itertools import combinations
import json
from pathlib import Path

from scripts.research.prepare_labelled_detection import rectangles
from spikes.detector_candidates.contract import iou


def object_agreement(left, right):
    candidates = []
    for i,(name,x,y,w,h,*_) in enumerate(left):
        for j,(other,a,b,c,d,*_) in enumerate(right):
            score = iou((x,y,x+w,y+h),(a,b,a+c,b+d))
            if name == other and score >= .5:
                candidates.append((score,i,j))
    used_left, used_right = set(),set()
    for _,i,j in sorted(candidates,reverse=True):
        if i not in used_left and j not in used_right:
            used_left.add(i)
            used_right.add(j)
    return len(used_left)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('records',type=Path)
    parser.add_argument('images',type=Path)
    args = parser.parse_args()
    digests, groups = {},defaultdict(list)
    for line in args.records.read_text(encoding='utf-8').splitlines():
        row = json.loads(line)
        path = (args.images/row['path']).resolve()
        if not path.is_relative_to(args.images.resolve()):
            raise ValueError("Image outside source")
        if path not in digests:
            digests[path] = hashlib.sha256(path.read_bytes()).digest()
        for a in row['annotations']:
            groups[digests[path]].append((a['user'],row['project'],rectangles(a)))
    report = defaultdict(Counter)
    for annotations in groups.values():
        kinds = set()
        for (u,p,a),(v,q,b) in combinations(annotations,2):
            comparisons=['all']
            if p!=q:
                comparisons.append('different_project')
            if u is not None and v is not None:
                comparisons.append('different_author' if u!=v else 'same_author')
            matched = object_agreement(a,b)
            for kind in comparisons:
                counts=report[kind]
                kinds.add(kind)
                counts.update(pairs=1,exact=int(a==b),same_presence=int(bool(a)==bool(b)),
                              both_empty=int(not a and not b),matched=matched,boxes=len(a)+len(b))
        for kind in kinds:
            report[kind]['photos']+=1
    print(json.dumps(report))


if __name__=='__main__':
    main()
