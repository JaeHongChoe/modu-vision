"""Generate an aggregate-only validation manifest for committing before testing."""
import json
from pathlib import Path
import sys

from .select import choose


def main():
    data=Path(sys.argv[1])
    root=data/'head-fixed'
    view=choose(root,['H1','H2'])
    winner=choose(root,['H1','H2','H3','H4'])
    result={'validation_view':view,'validation_winner':winner}
    for arm in ('H1','H2','H3','H4','P'):
        seeds=[41,42,43] if arm in ('P',winner) else [41]
        for seed in seeds:
            for n in (100,300,1000):
                key=f'{arm}-{seed}-{n}'
                directory=root/key
                assert not (directory/'test-opened').exists() and not (directory/'test.json').exists()
                item=json.loads((directory/'val.json').read_text(encoding='utf-8'))
                assert item['counts']['photos']==283 and item['counts']['objects']==1273
                result[key]={k:item[k] for k in ('threshold','sha256','tiles','area','counts')}
                if arm=='P':
                    assert item['epochs']==10
    path=data/'small-head-reproduction/product-41-100/val.json'
    assert not (path.parent/'test-opened').exists()
    item=json.loads(path.read_text(encoding='utf-8'))
    prior=json.loads((path.parent/'validation-reproduction.json').read_text(encoding='utf-8'))
    assert prior['threshold']==item['threshold'] and prior['validation']['counts']==item['counts']
    result['P-time-41-100']={k:item[k] for k in ('threshold','sha256','tiles','area','counts')}
    print(json.dumps(result,indent=2))


if __name__=='__main__':
    main()
