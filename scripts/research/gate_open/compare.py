"""How often does the automatic comparison choose a model that can never open automatic pass?

For each plan: a good/defect project from its pool and the product's one-button comparison with four candidates. Only the
stored rows of the comparison are read. A candidate without a pass line shows the reason no_training_pass_cutoff.

  python scripts/research/gate_open/compare.py --out FILE.json PLAN.json [PLAN.json ...]
"""
import argparse
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "recheck_burden"))
from walk import Server, create, model_view  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("plans", type=Path, nargs="+")
    args = parser.parse_args()
    found = json.loads(args.out.read_text(encoding="utf-8")) if args.out.is_file() else {}
    work = Path(tempfile.mkdtemp(prefix="compare-"))
    server = Server(work)
    try:
        for path in args.plans:
            if path.stem in found:
                continue
            began = time.monotonic()
            pool = [r[:3] for r in json.loads(path.read_text(encoding="utf-8"))["parts"]["pool"]]
            project, base = create(server, "classification", pool)
            search = server.call("POST", f"{base}/training", json=dict(candidateBudget=4))["id"]
            while True:
                state = server.call("GET", f"{base}/jobs/{search}")
                if state["state"] in ("done", "failed", "stopped"):
                    break
                time.sleep(2)
            rows = []
            for c in state["candidates"]:
                scores = c.get("validation") or {}
                rows.append(dict(state=c["state"], model=c.get("jobId"), advanced=c.get("advanced"), chosen=c.get("jobId") == state["selectedModelId"],
                                 **{k: scores.get(k) for k in ("missed", "flaggedGood", "wrong", "review")}))
                if c["state"] == "done":
                    seen = model_view(server, base, c["jobId"])
                    rows[-1].update(split=seen["split"], confusion=seen["confusion"], reason=seen["policy"].get("reason"),
                                    line=seen["policy"].get("effectiveThreshold"))
            found[path.stem] = dict(state=state["state"], error=state.get("error"), photos=len(pool), candidates=rows,
                                    seconds=round(time.monotonic() - began))
            args.out.write_text(json.dumps(found, ensure_ascii=False, indent=1), encoding="utf-8")
            print(path.stem, json.dumps(found[path.stem], ensure_ascii=False), flush=True)
    finally:
        server.stop()
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
