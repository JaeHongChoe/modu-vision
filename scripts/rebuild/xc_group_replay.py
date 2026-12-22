"""Replay recorded cross-check inspections through the field-audit sampling, with and without the group-size cap.

The runs recorded, per photo, its visual fingerprint, whether the model would have passed it and the review stream
it got. This script feeds the same photos, in the same order, through ``field_evidence.assign`` many times with fresh
random draws, once with the old unlimited visual groups and once with the group cap, and counts how often the audit
touches a defect the model would have passed. Aggregates only: no photo name or path is printed.

usage: python xc_group_replay.py <runs dir> <trials> <run prefix> [<run prefix> ...]   (run from the repository root)
"""
from __future__ import annotations

import json
import random
import sys
import tempfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.api.v2 import decision_records as ledger  # noqa: E402
from backend.api.v2 import field_evidence as evidence  # noqa: E402

sys.path.insert(0, str(Path(__file__).parent))
from xc_aggregate import rows_of  # noqa: E402


def load(runs_dir: Path, prefix: str):
    out = []
    for run in sorted(runs_dir.iterdir()):
        if run.is_dir() and run.name.startswith(prefix) and (run / "truth.json").exists():
            rows = rows_of(run)
            truth = json.loads((run / "truth.json").read_text(encoding="utf-8"))
            if rows and all((r.get("fieldAssignment") or {}).get("config") for r in rows):
                out.append((run.name, rows, truth))
    return out


def replay(rows, truth, cap, seed):
    random.seed(seed)
    evidence.BUNDLE_PHOTO_CAP = cap
    # an opened pass gate: the stored configuration of the run, with a manager exception, is what the rows carried
    ordered = sorted(rows, key=lambda r: r["fieldAssignment"].get("receivedAt") or 0)
    cfg = ordered[0]["fieldAssignment"]["config"]
    audited, passed_bad, audited_bad, groups = 0, 0, 0, Counter()
    with tempfile.TemporaryDirectory() as tmp, ledger.connection(Path(tmp)) as db:
        for i, row in enumerate(ordered):
            fa = row["fieldAssignment"]
            assignment = evidence.assign(db, cfg, row["name"], fa.get("group"), "replay", fa.get("visual"), False,
                                         bool(fa.get("wouldPass")), photo_score=fa.get("photoScore"),
                                         received_at=fa.get("receivedAt"))
            ledger.save(db, dict(decisionId=f"d{i}", time=f"{i:06}", modelId="m", reasons=[], photoHash=row["name"],
                                 overrideHistory=[], fieldAssignment=assignment, runId="replay", rowId=f"d{i}"))
            groups[assignment["bundle"]] += 1
            bad = truth.get(row["name"]) not in (None, "ok")
            if assignment["stream"] == "audit":
                audited += 1
                audited_bad += int(bad and bool(fa.get("wouldPass")))
            passed_bad += int(bad and bool(fa.get("wouldPass")))
    return dict(audited=audited, passed_bad=passed_bad, audited_bad=audited_bad,
                groups=len(groups), largest=max(groups.values()))


def main():
    runs_dir, trials, prefixes = Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3:]
    print("| 실행 묶음 | 모델이 합격시킬 불량 | 사진 묶음(무제한) | 가장 큰 묶음(무제한) | 사진 묶음(최대 5장) | 가장 큰 묶음(최대 5장) | "
          "표본에 걸린 불량(무제한) | 표본에 걸린 불량(최대 5장) | 한 번이라도 걸린 실행(무제한) | 한 번이라도 걸린 실행(최대 5장) |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for prefix in prefixes:
        runs = load(runs_dir, prefix)
        if not runs:
            print(f"| {prefix} | (기록 없음) |")
            continue
        stats = {}
        for cap in (10**9, 5):
            total = Counter()
            for name, rows, truth in runs:
                for t in range(trials):
                    r = replay(rows, truth, cap, t)
                    total["trials"] += 1
                    total["passed_bad"] += r["passed_bad"]
                    total["audited_bad"] += r["audited_bad"]
                    total["hit"] += int(r["audited_bad"] > 0)
                    total["has_bad"] += int(r["passed_bad"] > 0)
                    total["groups"] += r["groups"]
                    total["largest"] = max(total["largest"], r["largest"])
            stats[cap] = total
        old, new = stats[10**9], stats[5]
        n = old["trials"]
        print(f"| {prefix} | {old['passed_bad'] / n:.1f}장/회 | {old['groups'] / n:.1f} | {old['largest']} | {new['groups'] / n:.1f} | {new['largest']} | "
              f"{100 * old['audited_bad'] / max(1, old['passed_bad']):.1f}% | {100 * new['audited_bad'] / max(1, new['passed_bad']):.1f}% | "
              f"{100 * old['hit'] / max(1, old['has_bad']):.1f}% | {100 * new['hit'] / max(1, new['has_bad']):.1f}% |")


if __name__ == "__main__":
    main()
