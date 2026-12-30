"""Pool the held-out tallies of several xc_classify runs (disjoint hold-outs) and print aggregate CIs."""
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from xc_analyze import fmt, pick  # noqa: E402


def main(pattern_dir, tag, *names):
    tot = Counter()
    per = []
    for n in names:
        run = Path(pattern_dir) / n
        truth = json.loads((run / "truth.json").read_text(encoding="utf-8"))
        rows = json.loads(pick(run, "inspect-rows", None if tag == "-" else tag).read_text(encoding="utf-8"))["items"]
        t = Counter((truth[r["name"]], r["verdict"]) for r in rows)
        per.append((n, dict(t)))
        tot.update(t)
    ng = sum(v for (a, _), v in tot.items() if a == "ng")
    ok = sum(v for (a, _), v in tot.items() if a == "ok")
    for n, t in per:
        print(n, t)
    print("pooled truth x verdict:", dict(tot))
    print("MISS (defect passed):", fmt(tot[("ng", "OK")], ng))
    print("defect auto-rejected:", fmt(tot[("ng", "NG")], ng), "| defect to review:", fmt(tot[("ng", "REVIEW")], ng))
    print("OVER-REJECTION (good auto-rejected):", fmt(tot[("ok", "NG")], ok))
    print("good to review:", fmt(tot[("ok", "REVIEW")], ok), "| good auto-passed:", fmt(tot[("ok", "OK")], ok))
    n = ng + ok
    print("review share:", fmt(tot[("ok", "REVIEW")] + tot[("ng", "REVIEW")], n))


if __name__ == "__main__":
    main(*sys.argv[1:])
