"""Aggregate cross-check runs into one before/after line per run set (aggregates only, no photo names).

usage: xc_aggregate.py <runs dir> <prefix> [<prefix> ...]
A run set is every run folder whose name starts with the prefix, or matches it when it has a wildcard
(folds / sizes of one setting).
Reads truth.json and the inspect rows each run saved; prints counts with exact 95% intervals.
"""
from __future__ import annotations

import fnmatch
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from xc_analyze import cp  # noqa: E402


def fmt(k, n):
    if not n:
        return f"{k}/0"
    lo, hi = cp(k, n)
    return f"{k}/{n} = {100 * k / n:.1f}% [{100 * lo:.1f}, {100 * hi:.1f}]"


def rows_of(run: Path):
    tag = "def" if run.name.endswith("-def") else "exc" if run.name.endswith("-exc") else None
    files = sorted(run.glob(f"*inspect-rows-{tag}.json")) if tag else sorted(run.glob("*inspect-rows*.json"))
    files = files or sorted(run.glob("*inspect-rows*.json"))
    return json.loads(files[-1].read_text(encoding="utf-8"))["items"] if files else None


def collect(runs_dir: Path, prefix: str):
    total = Counter()
    sizes, sampled_units, units = [], 0, 0
    runs = [r for r in sorted(runs_dir.iterdir()) if r.is_dir() and fnmatch.fnmatch(r.name, prefix if any(c in prefix for c in "*?[") else prefix + "*") and (r / "truth.json").exists()]
    for run in runs:
        rows = rows_of(run)
        if rows is None:
            continue
        truth = json.loads((run / "truth.json").read_text(encoding="utf-8"))
        bundles = Counter()
        sampled = set()
        for r in rows:
            kind = truth.get(r["name"])
            if kind is None:
                continue
            bad = kind != "ok"
            v = "OK" if r["verdict"] in ("OK", "PASS") else r["verdict"]
            total["bad" if bad else "good"] += 1
            total[("bad" if bad else "good", v)] += 1
            fa = r.get("fieldAssignment") or {}
            if bad and (fa.get("wouldPass") or v == "OK"):
                total["bad_model_pass"] += 1
            if bad and v == "OK":
                total["bad_unsampled_pass"] += int(fa.get("stream") == "unsampled")
            if fa.get("bundle"):
                bundles[fa["bundle"]] += 1
                if fa.get("stream") == "audit":
                    sampled.add(fa["bundle"])
        sizes += list(bundles.values())
        units += len(bundles)
        sampled_units += len(sampled)
    return runs, total, sizes, units, sampled_units


def main():
    runs_dir = Path(sys.argv[1])
    print("| 실행 묶음 | 실행 수 | 놓침(불량 합격) | 모델 수준 합격 불량 | 불량 불합격 | 불량 재검 | 과검출(양품 불합격) | 양품 자동 합격 | 재검 비율 | 묶음 수 | 가장 큰 묶음 | 6장 이상 묶음 |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for prefix in sys.argv[2:]:
        runs, t, sizes, units, _ = collect(runs_dir, prefix)
        if not runs:
            print(f"| {prefix} | 0 | (실행 없음) |")
            continue
        nb, ng = t["bad"], t["good"]
        review = t[("bad", "REVIEW")] + t[("good", "REVIEW")]
        print(f"| {prefix} | {len(runs)} | {fmt(t[('bad', 'OK')], nb)} | {fmt(t['bad_model_pass'], nb)} | {t[('bad', 'NG')]}/{nb} | "
              f"{t[('bad', 'REVIEW')]}/{nb} | {fmt(t[('good', 'NG')], ng)} | {fmt(t[('good', 'OK')], ng)} | "
              f"{100 * review / max(1, nb + ng):.1f}% | {units} | {max(sizes) if sizes else 0} | {sum(1 for s in sizes if s > 5)} |")


if __name__ == "__main__":
    main()
