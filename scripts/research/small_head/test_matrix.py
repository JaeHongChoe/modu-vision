"""Run only committed, validated checkpoints and retain object matches on the server."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import time


def wait_gpu():
    while True:
        result=subprocess.check_output(['nvidia-smi','-i','0','--query-gpu=memory.used,utilization.gpu',
                                        '--format=csv,noheader,nounits'],text=True,encoding='utf-8')
        used,util=map(int,result.strip().split(','))
        if used<64 and util==0 and os.getloadavg()[0]<=40:
            return
        time.sleep(30)


def main():
    p=argparse.ArgumentParser()
    for key in ('data','weights','release','engine','backend'):
        p.add_argument(key,type=Path)
    a=p.parse_args()
    release=a.release
    assert not subprocess.check_output(['git','diff','HEAD','--',str(release)])
    subprocess.run(['git','ls-files','--error-unmatch',str(release)],check=True)
    root=a.data/'head-fixed'
    os.environ['CUDA_VISIBLE_DEVICES']='0'
    for key,info in json.loads(release.read_text(encoding='utf-8')).items():
        if key.startswith('validation_'):
            continue
        timed=key=='P-time-41-100'
        dest=a.data/'small-head-reproduction/product-41-100' if timed else root/key
        if (dest/'test.json').exists():
            previous=json.loads((dest/'test.json').read_text(encoding='utf-8'))
            assert previous['sha256']==info['sha256'] and previous['threshold']==info['threshold']
            continue
        wait_gpu()
        if key.startswith('P-'):
            cmd=[a.backend,'-m','scripts.research.small_head.product',a.data/'store',dest,'--name',key]
        else:
            arm,seed,n=key.split('-')
            cmd=[a.engine,'-m','scripts.research.small_head.run',a.data/'store',root,a.weights,arm,n,seed]
            if info['tiles']:
                cmd.append('--tiles')
        subprocess.run([*cmd,'--release',release],check=True)


if __name__=='__main__':
    main()
