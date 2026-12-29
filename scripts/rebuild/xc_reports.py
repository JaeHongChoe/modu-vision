"""Fetch the model report and the inspection report of a finished run and print their headline numbers
next to what the same run's raw rows give. Aggregates only."""
import csv
import io
import json
import os
import re
import sys
import time
from collections import Counter

sys.path.insert(0, os.path.dirname(__file__))
from xc_client import Client  # noqa: E402
from xc_analyze import pick  # noqa: E402
from pathlib import Path


def wait(c, pid, job):
    for _ in range(120):
        s = c.json("GET", f"/api/v2/projects/{pid}/report-jobs/{job}")
        if s.get("state") in ("completed", "failed"):
            return s
        time.sleep(1)
    return s


def main(run, tag):
    run = Path(run)
    c = Client()
    ids = json.load(open(run / "ids.json", encoding="utf-8"))
    pid, mid = ids["projectId"], ids["modelId"]
    jid = ids["inspectionId"]
    out = {}
    for kind, path in (("inspection", f"/inspections/{jid}/reports"), ("model", f"/models/{mid}/reports")):
        r = c.call("POST", f"/api/v2/projects/{pid}{path}")
        job = r.json()["id"]
        st = wait(c, pid, job)
        print(kind, "report state", st.get("state"))
        for fmt in (("html", "xlsx") if kind == "inspection" else ("csv", "html", "xlsx")):
            rr = c.call("GET", f"/api/v2/projects/{pid}/report-jobs/{job}/{fmt}")
            out[(kind, fmt)] = rr.content
            print(" ", fmt, rr.status_code, len(rr.content))
    rows = json.loads(pick(run, "inspect-rows", None if tag == "-" else tag).read_text(encoding="utf-8"))["items"]
    truth = json.loads((run / "truth.json").read_text(encoding="utf-8"))
    mine = Counter(r["verdict"] for r in rows)
    print("my verdict counts from rows:", dict(mine))
    html = out[("inspection", "html")].decode()
    plain = re.sub(r"<[^>]+>", " ", re.sub(r"<style.*?</style>", "", html, flags=re.S))
    plain = re.sub(r"\s+", " ", plain)
    print("inspection html (text) head:", plain[:2500])
    try:
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(out[("inspection", "xlsx")]))
        for ws in wb.worksheets:
            print("sheet", ws.title, ws.max_row, ws.max_column)
            for row in list(ws.iter_rows(values_only=True))[:12]:
                print("  ", [v for v in row if v is not None][:8])
    except Exception as exc:  # noqa: BLE001
        print("xlsx not read:", exc)
    txt = out[("model", "csv")].decode("utf-8-sig")
    print("model csv head:\n" + "\n".join(txt.splitlines()[:25]))
    plain = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"<style.*?</style>", "", out[("model", "html")].decode(), flags=re.S)))
    print("model html (text):", plain[:2500])


if __name__ == "__main__":
    main(*sys.argv[1:3])
