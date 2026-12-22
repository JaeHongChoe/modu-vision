"""Independent tally of one cross-check run: truth vs. what the product returned.

Reads the raw files xc_classify.py saved; prints aggregates only.
"""
from __future__ import annotations

import csv
import io
import json
import math
import sys
from collections import Counter
from pathlib import Path


def cp(k, n, alpha=0.05):
    """Two-sided Clopper-Pearson interval (bisection on the binomial tail, no scipy)."""
    if n == 0:
        return (float("nan"), float("nan"))

    def tail_ge(p, k):  # P[X >= k]
        return sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k, n + 1))

    def solve(f, lo=0.0, hi=1.0):
        for _ in range(80):
            mid = (lo + hi) / 2
            if f(mid):
                hi = mid
            else:
                lo = mid
        return (lo + hi) / 2

    def cdf(p, k):  # P[X <= k]
        return sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(0, k + 1))

    lower = 0.0 if k == 0 else solve(lambda p: tail_ge(p, k) >= alpha / 2)
    upper = 1.0 if k == n else solve(lambda p: cdf(p, k) <= alpha / 2)
    return lower, upper


def fmt(k, n):
    lo, hi = cp(k, n)
    return f"{k}/{n} = {100*k/n:.1f}% [{100*lo:.1f}, {100*hi:.1f}]" if n else f"{k}/0"


def compare_screens(run):
    """Recompute the evaluation-screen numbers from per-photo predictions and compare."""
    tf = next(run.glob("*-predict-tally.json"), None)
    if tf is None:
        return
    tally = json.loads(tf.read_text(encoding="utf-8"))
    res = json.loads(next(run.glob("*-results.json")).read_text(encoding="utf-8"))
    rf = json.loads(next(run.glob("*-routing-forecast.json")).read_text(encoding="utf-8"))
    pol = res.get("validationPolicy") or {}
    for split in ("val", "test"):
        rows = [t for t in tally if t["split"] == split]
        good = [t for t in rows if t["label"] in ("ok", "good")]
        bad = [t for t in rows if t["label"] not in ("ok", "good")]
        c = Counter((("g" if t in good else "d"), t["verdict"]) for t in rows)
        mine = dict(total=len(rows), good=len(good), defects=len(bad),
                    missed=c[("d", "OK")], rejected=c[("g", "NG")], review=c[("g", "REVIEW")] + c[("d", "REVIEW")],
                    reviewGood=c[("g", "REVIEW")], reviewDefect=c[("d", "REVIEW")])
        print(f"[{split}] my predict-tally under live policy:", mine)
        if split == "val":
            print("[val] product validationPolicy.counts :", pol.get("counts"), "| selectedCounts:", pol.get("selectedCounts"))
        else:
            ev = (rf or {}).get("evaluation") or {}
            print("[test] product routing-forecast.evaluation:", {k: ev.get(k) for k in ("photos", "passed", "rejected", "review", "reviewDefects", "reviewGood", "good", "goodRejected")})
            top = Counter((t["label"], t["prediction"]) for t in rows)
            print("[test] my top-class confusion:", dict(top), "| product confusion:", (res.get("confusion") or {}).get("cells"))


def pick(run, base, tag, ext="json"):
    """Newer runs save tagged files (inspect-rows-def / -exc); older ones saved untagged names."""
    if tag:
        hit = list(run.glob(f"*-{base}-{tag}.{ext}")) + list(run.glob(f"{base}-{tag}.{ext}"))
    else:
        hit = list(run.glob(f"*-{base}.{ext}")) + list(run.glob(f"{base}.{ext}"))
    return max(hit, key=lambda f: f.stat().st_mtime)


def main(run, tag=None):
    run = Path(run)
    truth = json.loads((run / "truth.json").read_text(encoding="utf-8"))
    rows = json.loads(pick(run, "inspect-rows", tag).read_text(encoding="utf-8"))["items"]
    status = json.loads(pick(run, "inspect-status", tag).read_text(encoding="utf-8"))
    t = Counter()
    byname = {}
    for r in rows:
        tr = truth.get(r["name"])
        v = r["verdict"]
        t[(tr, v)] += 1
        byname[r["name"]] = r
    n_ok = sum(1 for v in truth.values() if v == "ok")
    n_ng = len(truth) - n_ok
    print(f"held-out: good {n_ok}, defective {n_ng}, rows returned {len(rows)}, distinct names matched {sum(1 for r in rows if r['name'] in truth)}")
    print("truth x verdict:", dict(t))
    missed = sum(c for (tr, v), c in t.items() if tr == "ng" and v in ("PASS", "OK"))
    caught = sum(c for (tr, v), c in t.items() if tr == "ng" and v == "NG")
    rev_ng = sum(c for (tr, v), c in t.items() if tr == "ng" and v == "REVIEW")
    over = sum(c for (tr, v), c in t.items() if tr == "ok" and v == "NG")
    rev_ok = sum(c for (tr, v), c in t.items() if tr == "ok" and v == "REVIEW")
    passed_ok = sum(c for (tr, v), c in t.items() if tr == "ok" and v in ("PASS", "OK"))
    print("MISS (defect passed):", fmt(missed, n_ng))
    print("defect auto-rejected:", fmt(caught, n_ng), "| defect to review:", fmt(rev_ng, n_ng))
    print("OVER-REJECTION (good auto-rejected):", fmt(over, n_ok))
    print("good sent to review:", fmt(rev_ok, n_ok), "| good auto-passed:", fmt(passed_ok, n_ok))
    print("review share overall:", fmt(rev_ok + rev_ng, len(rows)))
    print("--- product's own figures")
    print("status counts:", status.get("counts"), "reviewCount:", status.get("reviewCount"), "total:", status.get("total"),
          "heldGoodReviewCount:", status.get("heldGoodReviewCount"), "heldRejectReviewCount:", status.get("heldRejectReviewCount"))
    cnt = Counter(r["verdict"] for r in rows)
    print("my tally of rows by verdict:", dict(cnt))
    # CSV
    raw = pick(run, "inspect-results", tag, "csv").read_bytes().decode("utf-8-sig")
    rd = list(csv.DictReader(io.StringIO(raw)))
    cc = Counter(r["자동 판정"] for r in rd)
    print("csv automatic verdict counts:", dict(cc), "csv rows:", len(rd))
    # per-row agreement csv vs rows
    mism = 0
    for r in rd:
        row = byname.get(r["사진"])
        if row is None:
            mism += 1
            continue
        mp = {"재검": "REVIEW", "불합격": "NG", "합격": "OK"}.get(r["자동 판정"], r["자동 판정"])
        if mp != row["verdict"]:
            mism += 1
    print("csv vs rows disagreements:", mism)
    held = sum(1 for r in rows if r.get("heldModelGood"))
    pred_ok_review = sum(1 for r in rows if r.get("prediction") == "ok" and r["verdict"] == "REVIEW")
    print("rows heldModelGood:", held, "| prediction ok & REVIEW:", pred_ok_review)
    # model-level misses: a defect the model would pass, whether or not a random audit happened to catch it
    would = Counter()
    for r in rows:
        fa = r.get("fieldAssignment") or {}
        tr = truth.get(r["name"])
        would[(tr, bool(fa.get("wouldPass")) or r["verdict"] == "OK", fa.get("stream"))] += 1
    wp_ng = sum(v for (tr, wp, st), v in would.items() if tr == "ng" and wp)
    wp_ok = sum(v for (tr, wp, st), v in would.items() if tr == "ok" and wp)
    print("MODEL-LEVEL miss (defect the model would pass, before audit sampling):", fmt(wp_ng, n_ng), "| good the model would pass:", fmt(wp_ok, n_ok))
    compare_screens(run)
    reasons = Counter((truth.get(r["name"]), r.get("reasonCode")) for r in rows)
    print("reason codes by truth:", dict(reasons))


if __name__ == "__main__":
    main(*sys.argv[1:3])
