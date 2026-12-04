"""Summarize repeated training runs without printing any photo identifiers."""
import argparse
import json
from pathlib import Path
from statistics import mean


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def spread(values):
    return f"{mean(values):.4f} [{min(values):.4f}–{max(values):.4f}]"


def report(root):
    print("\n### 분류 학습 불안정성의 대조 실험\n")
    print("| 품목 | 검증 양/불 | 시험 양/불 | 기존 검증 순위 | 같은 특징에 선형 헤드만 재학습 | 무작위 ResNet-18 특징 검증 | 새 기본 5회 검증 AUROC | 새 기본 5회 시험 AUROC | CPU 학습 시간 범위(초) |")
    print("|---|---:|---:|---|---|---|---|---|---:|")
    heads = lines(root/"head-control.jsonl")
    cold = [r for p in root.glob("cold-control-*.jsonl") for r in lines(p)]
    for cat in ["macaroni1", "cashew", "pipe_fryum"]:
        data = [r for r in heads if r["category"]==cat]
        repeats = sorted((root/"stable"/cat/"resnet18").glob("*/summary.json"))
        results = [read(p) for p in repeats]
        times = [read(p.with_name("model_meta.json"))["trainingOptions"]["trainingSeconds"] for p in repeats]
        cols = [[r[key] for r in data] for key in ["original","refit"]]
        cols += [[r["validationAuroc"] for r in cold if r["category"]==cat]]
        cols += [[r[key] for r in results] for key in ["validationAuroc","auroc"]]
        assert all(len(c)==5 for c in cols)
        print(f'| {cat} | {data[0]["validationGood"]}/{data[0]["validationDefect"]} | '
              f'{results[0]["good"]}/{results[0]["defects"]} | {" | ".join(map(spread,cols))} | {min(times):.1f}–{max(times):.1f} |')
    print("\n#### 사전학습 특징 비교\n")
    probes = [lines(root/f"probe-{b}.jsonl") for b in ("resnet18","resnet34","dinov2_s","wide_resnet50_2")]
    print("| 품목 | 검증 양/불 | ResNet-18 | ResNet-34 | DINOv2-S | Wide-ResNet-50-2 |\n|---|---:|---:|---:|---:|---:|")
    for rows in zip(*probes, strict=True):
        r = rows[0]
        assert len({r["category"] for r in rows})==1
        print(f'| {r["category"]} | {r["validationGood"]}/{r["validationDefect"]} | '
              + " | ".join(f'{r["validationAuroc"]:.4f}' for r in rows)+" |")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    report(p.parse_args().root)
