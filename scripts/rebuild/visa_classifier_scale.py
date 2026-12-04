"""Stress the one-button eligibility rule with pooled official high-shot training photos."""
import argparse
import json
import fcntl
import os
from pathlib import Path
import subprocess
from time import perf_counter

from PIL import Image
from sklearn.metrics import accuracy_score, f1_score, roc_auc_score

from backend.engine.getitune_runtime import Classifier
from scripts.rebuild.benchmark_device import gpu_fit
from scripts.rebuild.visa_classification import split_rows


def run(args):
    root = args.output/args.labels/args.method/str(args.seed)
    root.mkdir(parents=True, exist_ok=True)
    with (root/"benchmark.lock").open("a",encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        fit_and_measure(args,root)


def fit_and_measure(args,root):
    categories = sorted(p.name for p in args.root.iterdir() if (p/"Data/Images").is_dir())
    rows = [[p, cat if args.labels == "object" else role, split] for cat in categories
            for p,role,split in split_rows(args.root,cat) if split != "test"]
    classes = sorted({r[1] for r in rows})
    frozen = args.method == "frozen"
    recipe = dict(rows=rows,classes=classes,normal_classes=[] if args.labels=="object" else ["ok"],
                  advanced=dict(seed=args.seed),epochs=5, batch=16, pretrained=False,
                  device="cpu" if frozen else "cuda",preset="fast")
    if frozen:
        recipe["frozenBackbone"] = "resnet18"
    config=root/"getitune-input.json"
    completed=root/"summary.json"
    if not args.force and completed.is_file() and config.is_file() and json.loads(config.read_text(encoding="utf-8"))==recipe:
        return
    config.write_text(json.dumps(recipe),encoding="utf-8")
    script = "frozen_classifier_fit.py" if frozen else "getitune_fit.py"
    interpreter = os.environ["MODU_ANOMALY_PYTHON"] if frozen else os.environ["MODU_GETITUNE_PYTHON"]
    with gpu_fit(not frozen), (root/"fit.log").open("w",encoding="utf-8") as log:
        start = perf_counter()
        subprocess.run([interpreter,"-I","backend/engine/"+script,str(config)],stdout=log,stderr=subprocess.STDOUT,check=True)
        fit_seconds=perf_counter()-start
    runtime=Classifier(root)
    truths,labels,ranking=[],[],[]
    for path,truth,split in rows:
        if split!="val":
            continue
        with Image.open(path) as im:
            predicted,confidence=runtime.predict(im)
        truths.append(truth)
        labels.append(predicted)
        ranking.append(confidence if predicted=="ng" else 1-confidence)
    result=dict(classes=len(classes),train=sum(r[2]=="train" for r in rows),validation=len(truths),
                fitSeconds=fit_seconds,accuracy=accuracy_score(truths,labels),
                macroF1=f1_score(truths,labels,average="macro"))
    if args.labels=="role":
        result.update(auroc=roc_auc_score([t=="ng" for t in truths],ranking), validationDefects=truths.count("ng"))
    (root/"summary.json").write_text(json.dumps(result),encoding="utf-8")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("root",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("labels",choices=["object","role"])
    parser.add_argument("method",choices=["frozen","efficientnet"])
    parser.add_argument("seed",type=int)
    parser.add_argument("--force",action="store_true")
    run(parser.parse_args())
