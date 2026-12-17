"""Rank candidate arms on validation using the preregistered tie breakers."""
import argparse
import json
from pathlib import Path


def choose(root,arms):
    scores={}
    for arm in arms:
        rows=[json.loads((root/f'{arm}-41-{n}'/'val.json').read_text(encoding='utf-8')) for n in (100,300,1000)]
        scores[arm]=(sum(r['area'][0][0] for r in rows),
                     sum(r['counts']['matched'] for r in rows),
                     -sum(r['counts']['false_boxes'] for r in rows),-int(arm[1]))
    return max(scores,key=scores.get)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('root',type=Path)
    parser.add_argument('arms',nargs='+')
    a=parser.parse_args()
    print(choose(a.root,a.arms))
