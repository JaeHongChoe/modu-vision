"""Compare fine-tuning with frozen features on the pooled VisA development cohort."""
import argparse
import json
from pathlib import Path
from statistics import mean


def report(root):
    print("| 과제 | 학습/검증 | 클래스 | 검증 불량 | 척도 | 동결 | EfficientNet 5회 평균 [범위] | 동결 학습 초 | EfficientNet 평균 초 |")
    print("|---|---:|---:|---:|---|---:|---|---:|---:|")
    for task in ("object","role"):
        fixed = json.loads((root/task/"frozen/472/summary.json").read_text(encoding="utf-8"))
        base = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((root/task/"efficientnet").glob("*/summary.json"))]
        assert len(base)==5 and all((r["train"],r["validation"])==(fixed["train"],fixed["validation"]) for r in base)
        metric = "macroF1" if task=="object" else "auroc"
        values = [r[metric] for r in base]
        print(f'| {task} | {fixed["train"]}/{fixed["validation"]} | {fixed["classes"]} | {fixed.get("validationDefects","—")} | '
              f'{metric} | {fixed[metric]:.4f} | {mean(values):.4f} [{min(values):.4f}–{max(values):.4f}] | '
              f'{fixed["fitSeconds"]:.0f} | {mean(r["fitSeconds"] for r in base):.0f} |')


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    report(p.parse_args().root)
