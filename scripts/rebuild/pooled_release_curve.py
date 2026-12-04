"""Actual nested defect-release cohorts for one fixed mixed-product VisA project."""
import argparse
import hashlib
import json
from pathlib import Path
import random

from PIL import Image
from sklearn.metrics import roc_auc_score

from backend.api.v2.classification_gate import policy
from backend.api.v2.verdict import validation_counts
from backend.engine.getitune_runtime import Classifier
from scripts.rebuild.visa_classification import split_rows


def digest(path):
    with open(path,"rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def run(visa, folder):
    recipe=json.loads((folder/"getitune-input.json").read_text(encoding="utf-8"))
    model=Classifier(folder)
    train={digest(p) for p,_,s in recipe["rows"] if s=="train"}
    seen=set(train)
    validation=[]
    test=[]
    categories=sorted(p.name for p in visa.iterdir() if (p/"Data/Images").is_dir())
    all_rows=[r for cat in categories for r in split_rows(visa,cat)]
    assert set(tuple(r) for r in all_rows if r[2]!="test")==set(map(tuple,recipe["rows"]))
    for split,target in [("val",validation),("test",test)]:
        for path, truth, member in all_rows:
            if member!=split:
                continue
            sha=digest(path)
            if sha in seen:
                continue
            seen.add(sha)
            with Image.open(path) as source:
                predicted,confidence=model.predict(source)
            target.append((sha,[truth,predicted,round(confidence,4)]))
    good=[r for r in validation if r[1][0]=="ok"]
    defects=sorted(r for r in validation if r[1][0]=="ng")
    random.Random(42).shuffle(defects)
    testrows=[r for _,r in test]
    auc=roc_auc_score([r[0]=="ng" for r in testrows],[r[2] if r[1]=="ng" else 1-r[2] for r in testrows])
    print(f'학습 {len(train)}개 고유 사진, 검증 양품 {len(good)}장·불량 {len(defects)}장. 미리 고정한 동결 모델의 독립 시험 AUROC는 {auc:.4f}였다.\n')
    print("| 심사 불량 | 검증 양/불 | 관측 미검/독립 불량 | 상한 / 추가 필요 | 자동 합격 | 독립 시험 양/불 | 시험 미검/과검/재검 | 시험 합격 수 |")
    print("|---:|---:|---:|---|---|---:|---|---:|")
    results=[]
    for n in (12,30,60,120):
        assert n<=len(defects)
        held=good+defects[:n]
        facts=policy([r for _,r in held],{"ok"},model.metadata,[sha for sha,_ in held],{},"fixed")
        c=validation_counts(testrows,{"ok"},facts["effectiveThreshold"],facts["effectiveDefectThreshold"],facts["reviewAllNormal"])
        passed=c["good"]-c["rejected"]-c["reviewGood"]+c["missed"]
        results.append(dict(n=n,policy=facts,test=c,auroc=auc))
        print(f'| {n} | {len(good)}/{n} | {facts["independentMisses"]}/{facts["independentDefects"]} | '
              f'{facts["missRateUpper95"]:.1%} / {facts["additionalZeroMissDefectsNeeded"]} | '
              f'{"보류" if facts["reviewAllNormal"] else "허용"} | {c["good"]}/{c["defects"]} | '
              f'{c["missed"]}/{c["rejected"]}/{c["review"]} | {passed} |')
    (folder/"release-curve.json").write_text(json.dumps(results),encoding="utf-8")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("visa",type=Path)
    p.add_argument("folder",type=Path)
    args=p.parse_args()
    run(args.visa,args.folder)
