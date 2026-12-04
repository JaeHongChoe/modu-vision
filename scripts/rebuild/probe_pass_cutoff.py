"""Training-only alternative to the maximum observed defect score. Never loads the official test set."""
import argparse
import json
from pathlib import Path
import sys

import numpy as np
from scipy.special import softmax
from sklearn.model_selection import StratifiedKFold
import torch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"backend/engine"))
from frozen_classifier_fit import coefficients
from frozen_features import Features, extract
from scipy.stats import beta


def upper95(k,n):
    return 1.0 if k==n else float(beta.ppf(.95,k+1,n-k))


def measure(root):
    recipe=json.loads((root/"getitune-input.json").read_text(encoding="utf-8"))
    rows=recipe["rows"]
    assert all(split in ("train","val") for _,_,split in rows)
    train=sorted((p,recipe["classes"].index(y)) for p,y,s in rows if s=="train")
    val=[(p,recipe["classes"].index(y)) for p,y,s in rows if s=="val"]
    meta=json.loads((root/"model_meta.json").read_text(encoding="utf-8"))
    normal=recipe["classes"].index("ok")
    torch.set_num_threads(3)
    encoder=Features("resnet18").eval()
    x=extract(encoder,[p for p,_ in train],"cpu")
    y=np.array([t for _,t in train])
    assert len(set(p for p,_ in train))==len(train)
    logits=np.zeros((len(y),2))
    for fit,hold in StratifiedKFold(3,shuffle=True,random_state=42).split(x,y):
        w,b=coefficients(x[fit],y[fit])
        logits[hold]=x[hold]@w.T+b
    temperature=meta["trainingOptions"]["temperature"]
    prob=np.round(softmax(logits/temperature,axis=1)[:,normal],4)
    bad=sorted(prob[y!=normal],reverse=True)
    good=sorted(prob[y==normal])
    # Predeclared development budget, half the default 5% release target.
    allowed=max((k for k in range(len(bad)) if upper95(k,len(bad))<=.025),default=0)
    candidate=max(.60,good[int(len(good)*.10)],round(bad[allowed]+.0001,4))
    w,b=coefficients(x,y)
    held=extract(encoder,[p for p,_ in val],"cpu")
    score=np.round(softmax((held@w.T+b)/temperature,axis=1)[:,normal],4)
    truth=np.array([t for _,t in val])
    results=[]
    for cutoff in [meta["passGate"]["cutoff"],candidate]:
        n=int(sum(truth!=normal))
        k=int(sum((truth!=normal)&(score>=cutoff)))
        results.append(dict(cutoff=cutoff,validationGood=int(sum(truth==normal)),validationDefects=n,
                            goodPass=int(sum((truth==normal)&(score>=cutoff))),missed=k,upper95=upper95(k,n)))
    print(json.dumps(dict(trainingDefects=len(bad),allowed=allowed,alternatives=results)))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("folder",type=Path)
    measure(parser.parse_args().folder)
