"""Run the whole fault matrix in random order, round after round, for at least an hour.

Each round is one pytest run of test_faults.py with pytest-randomly and a fresh seed drawn
from one master seed, so the order of the cases differs every round and the whole sequence
can be replayed. One JSON line per round records the seed, the counts, the failing node ids
and the first cases in the order they ran. The ledger cites that file.

usage: python fault_hour.py OUT.jsonl [seconds]   (PYTHONPATH as in server-test.sh)
"""
import json
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ElementTree

HERE = Path(__file__).resolve().parent


def read_report(path):
    cases = []
    for case in ElementTree.parse(path).getroot().iter("testcase"):
        outcome = "passed"
        for child in case:
            if child.tag in ("failure", "error", "skipped"):
                outcome = {"failure": "failed", "error": "error", "skipped": "skipped"}[child.tag]
        cases.append((f"{case.get('classname')}::{case.get('name')}", outcome))
    return cases


def main():
    out = Path(sys.argv[1]).resolve()
    seconds = float(sys.argv[2]) if len(sys.argv) > 2 else 3600.0
    master = int(os.environ.get("MODU_FAULT_HOUR_SEED", str(time.time_ns() % 2**31)))
    rng = random.Random(master)
    out.parent.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    number = 0
    totals = {"passed": 0, "failed": 0, "error": 0, "skipped": 0}
    while time.monotonic() - started < seconds:
        number += 1
        seed = rng.randrange(2**31)
        report = out.parent / f"{out.stem}-round{number}.xml"
        basetemp = out.parent / f"{out.stem}-round{number}"
        began = time.monotonic()
        process = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-p", "randomly", f"--randomly-seed={seed}",
             "-p", "no:cacheprovider", f"--junitxml={report}", f"--basetemp={basetemp}",
             str(HERE / "test_faults.py")] + (["-k", os.environ["MODU_FAULT_HOUR_K"]] if os.environ.get("MODU_FAULT_HOUR_K") else []),
            capture_output=True, encoding="utf-8")
        cases = read_report(report) if report.exists() else []
        counts = {key: sum(1 for _, outcome in cases if outcome == key) for key in totals}
        for key in totals:
            totals[key] += counts[key]
        row = {"round": number, "master_seed": master, "seed": seed, "seconds": round(time.monotonic() - began, 1),
               "exit": process.returncode, **counts,
               "failures": [name for name, outcome in cases if outcome in ("failed", "error")],
               "first_in_order": [name for name, _ in cases[:5]],
               "elapsed_total": round(time.monotonic() - started, 1)}
        with out.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row) + "\n")
        if not cases:
            # Nothing ran (a collection or usage error): stop instead of spinning empty rounds.
            (out.parent / f"{out.stem}-round{number}.log").write_text(process.stdout[-200000:] + process.stderr[-50000:], encoding="utf-8")
            break
        if not row["failures"] and process.returncode == 0:
            shutil.rmtree(basetemp, ignore_errors=True)
        else:
            (out.parent / f"{out.stem}-round{number}.log").write_text(process.stdout[-200000:] + process.stderr[-50000:], encoding="utf-8")
    with out.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"summary": True, "master_seed": master, "rounds": number,
                                 "seconds": round(time.monotonic() - started, 1), **totals}) + "\n")


if __name__ == "__main__":
    main()
