"""Day-one calibration walk on public data with an ordered split, through /api/v2 of a running server.

Reproduces the first day of docs/rebuild/sellability-review-2026-12-13.md (section 2.6) and measures what day-one
calibration (backend/api/v2/calibration.py) changes. Photos are split by their number, never at random:

  training   the first photos of each class: imported with their label and trained with the default settings
  batch A    the next photos: inspected with the designated model, then every photo is confirmed by its true label
             (people confirming the first batch from the line, including the rejects)
  batch B    the photos after that: inspected before calibration, calibration applied, inspected again

Only aggregate counts are printed; per-photo rows stay in --out (keep it outside the repository).

  python scripts/rebuild/calibration_walk.py prepare visa  --root DIR --category candle --out LIST.json
  python scripts/rebuild/calibration_walk.py prepare dagm  --root DIR --category Class1  --out LIST.json
  python scripts/rebuild/calibration_walk.py walk URL --list LIST.json [--team PASSWORD] [--out FILE]

The server is started with routing_walk.py serve-team (team mode) or as a single-mode server with
VISION_AI_STUDIO_API_TOKEN set.
"""
import argparse
import csv
import json
import re
import sys
import time
import uuid
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.rebuild.routing_walk import Client  # noqa: E402


def number(path):
    found = re.findall(r"\d+", Path(path).stem)
    return int(found[-1]) if found else 0


def split(goods, defects, sizes):
    """sizes: dict(train=(g, d), a=(g, d), b=(g, d)); each class in its number order."""
    goods, defects = sorted(goods, key=number), sorted(defects, key=number)
    out, gi, di = {}, 0, 0
    for name in ("train", "a", "b"):
        g, d = sizes[name]
        out[name] = [(p, "good") for p in goods[gi:gi + g]] + [(p, "defect") for p in defects[di:di + d]]
        gi, di = gi + g, di + d
    return out


def prepare_visa(args):
    root = Path(args.root) / args.category
    goods, defects = [], []
    with (root / "image_anno.csv").open(encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            path = root.parent / row["image"]
            (goods if row["label"] == "normal" else defects).append(str(path))
    return goods, defects


def prepare_dagm(args):
    # DAGM 2007: ClassN/Train and ClassN/Test; Label/labels.txt lists the defective images (column 2 is 1).
    goods, defects = [], []
    for part in ("Train", "Test"):
        folder = Path(args.root) / args.category / part
        bad = set()
        labels = folder / "Label" / "Labels.txt"
        if labels.is_file():
            for line in labels.read_text(encoding="utf-8").splitlines()[1:]:
                cells = line.split()
                if len(cells) >= 3 and cells[1] == "1":
                    bad.add(cells[2])
        for path in sorted(folder.glob("*.PNG")) + sorted(folder.glob("*.png")):
            (defects if path.name in bad else goods).append(str(path))
    # Train and Test are two halves of one capture series; keep their order by placing Test after Train.
    return goods, defects


def prepare(args):
    goods, defects = (prepare_visa if args.source == "visa" else prepare_dagm)(args)
    sizes = dict(train=tuple(args.train), a=tuple(args.a), b=tuple(args.b))
    parts = split(goods, defects, sizes)
    Path(args.out).write_text(json.dumps(dict(source=args.source, category=args.category, sizes=sizes,
                                              parts=parts), ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: dict(Counter(label for _, label in v)) for k, v in parts.items()}))


def rows_of(client, base, run_id):
    rows, after = [], 0
    while True:
        page = client.call("GET", f"{base}/inspections/{run_id}/photos", params=dict(after=after, limit=500))
        rows += page["items"]
        if not page.get("nextCursor"):
            return rows
        after = page["nextCursor"]


def inspect(client, base, model, photos):
    files = [("files", (Path(p).name, Path(p).read_bytes(), "image/png" if p.lower().endswith(".png") else "image/jpeg"))
             for p, _ in photos]
    began = time.monotonic()
    run = client.call("POST", f"{base}/models/{model}/inspections/upload", files=files)
    while True:
        status = client.call("GET", f"{base}/inspections/{run['id']}")
        if status.get("state") in ("completed", "needs_review", "aborted", "failed", "stopped"):
            break
        time.sleep(2)
    return run["id"], status, rows_of(client, base, run["id"]), round(time.monotonic() - began)


def counts(rows, truth):
    goods = sum(truth[r["name"]] == "OK" for r in rows)
    defects = len(rows) - goods
    review = sum(r.get("verdict") == "REVIEW" for r in rows)
    return dict(photos=len(rows), good=goods, defects=defects, review=review, reviewShare=round(review / len(rows), 4),
                rejected=sum(r.get("verdict") == "NG" for r in rows),
                goodRejectedUnreviewed=sum(r.get("verdict") == "NG" and truth[r["name"]] == "OK" for r in rows),
                defectPassed=sum(r.get("verdict") == "OK" and truth[r["name"]] == "NG" for r in rows),
                # defects the model put above the pass cut-off: held for a person now, passed once evidence opens
                defectPassCandidates=sum(truth[r["name"]] == "NG" and bool((r.get("fieldAssignment") or {}).get(
                    "wouldPass")) for r in rows),
                byTruth={f"{t}->{v}": n for (t, v), n in sorted(Counter(
                    (truth[r["name"]], r.get("verdict")) for r in rows).items(), key=str)},
                reasons=dict(Counter(r.get("reasonCode") for r in rows if r.get("verdict") == "REVIEW")))


def confirm_all(client, base, run_id, status, rows, truth):
    policy = status.get("policyRevision")
    done = 0
    # A pass is taken only for a photo this account was sent 0.4 s or more ago.
    for r in rows:
        if truth[r["name"]] == "OK":
            client.http.get(f"{client.url}{base}/inspections/{run_id}/photos/{r['id']}/image", timeout=600)
    time.sleep(.5)
    for r in rows:
        body = dict(decision=truth[r["name"]])
        if r.get("verdict") != "REVIEW":
            body.update(override=True, revision=r.get("decisionRevision", 1), policyRevision=policy)
        client.call("POST", f"{base}/inspections/{run_id}/photos/{r['id']}/decision", json=body)
        done += 1
    return done


def walk(args):
    listing = json.loads(Path(args.list).read_text(encoding="utf-8"))
    parts = listing["parts"]
    truth = {Path(p).name: ("OK" if label == "good" else "NG") for part in parts.values() for p, label in part}
    client = Client(args.url, args.team)
    report = dict(source=listing["source"], category=listing["category"],
                  sizes={k: dict(Counter(label for _, label in v)) for k, v in parts.items()})
    created = client.call("POST", "/api/v2/projects", json=dict(
        name=f"calibration-walk-{listing['category']}-{uuid.uuid4().hex[:4]}", variant="goodbad", normalLabel="good"))
    project = created["id"]
    base = f"/api/v2/projects/{project}"
    train = parts["train"]
    for start in range(0, len(train), 50):
        chunk = train[start:start + 50]
        files = [("files", (Path(p).name, Path(p).read_bytes(), "image/png" if p.lower().endswith(".png") else "image/jpeg"))
                 for p, _ in chunk]
        job = client.call("POST", f"{base}/imports", files=files,
                          data={"relativePaths": [f"{label}/{Path(p).name}" for p, label in chunk]},
                          headers={"Idempotency-Key": f"cal-{project}-{start}"})
        assert client.wait(base, job["id"])["state"] == "done", job
    began = time.monotonic()
    done = client.wait(base, client.call("POST", f"{base}/training", json={})["id"])
    assert done["state"] == "done", done
    report["trainingSeconds"] = round(time.monotonic() - began)
    model = done["modelId"]
    result = client.call("GET", f"{base}/models/{model}/results")
    policy = result.get("validationPolicy") or {}
    report["resultScreen"] = dict(split=result.get("split"), total=result.get("total"), correct=result.get("correct"),
                                  passCutoff=policy.get("effectiveThreshold"), counts=policy.get("counts"))
    preview = client.call("GET", f"{base}/models/{model}/designation-preview")
    client.call("PUT", f"{base}/models/{model}/active",
                json=dict(reason="첫날 기준 맞춤 측정") if preview.get("reasonRequired") else {})
    forecast = client.call("GET", f"{base}/models/{model}/routing-forecast")
    report["forecast"] = dict(evaluation=forecast.get("evaluation"), daily=forecast.get("daily"), basis=forecast.get("basis"))

    run_a, status_a, rows_a, secs = inspect(client, base, model, parts["a"])
    report["batchA"] = dict(counts(rows_a, truth), seconds=secs)
    report["batchA"]["confirmed"] = confirm_all(client, base, run_a, status_a, rows_a, truth)

    _, _, rows_b0, secs = inspect(client, base, model, parts["b"])
    report["batchB_before"] = dict(counts(rows_b0, truth), seconds=secs)

    shown = client.call("GET", f"{base}/models/{model}/calibration")
    report["calibration"] = {k: shown.get(k) for k in ("confirmed", "confirmedGood", "confirmedDefects",
                                                     "confirmedRejectCandidates", "current", "proposed", "changed",
                                                     "rejectReason", "passReason", "suggestRetrain", "retrainReason")}
    report["calibration"]["batchA_before"] = (shown.get("before") or {}).get("held")
    report["calibration"]["batchA_after"] = (shown.get("after") or {}).get("held")
    report["calibration"]["batchA_afterOpened"] = (shown.get("after") or {}).get("opened")
    rows_b1 = []
    if shown.get("changed") and shown.get("canApply"):
        client.call("POST", f"{base}/models/{model}/calibration",
                    json=dict(reason="첫 묶음 확인 후 기준 맞춤", expected=shown["proposed"],
                              expectedPreviewRevision=shown["previewRevision"],
                              expectedRegionRevision=shown["regionRevision"]))
        _, _, rows_b1, secs = inspect(client, base, model, parts["b"])
        report["batchB_after"] = dict(counts(rows_b1, truth), seconds=secs)
    else:
        report["batchB_after"] = "calibration not applied (no change proposed)"
    report["forecastAfter"] = client.call("GET", f"{base}/models/{model}/routing-forecast").get("fieldBatch")
    report["project"], report["model"] = project, model
    if args.out:
        Path(args.out).write_text(json.dumps(dict(a=rows_a, b=rows_b0, b_after=rows_b1), ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("source", choices=("visa", "dagm"))
    p.add_argument("--root", required=True)
    p.add_argument("--category", required=True)
    p.add_argument("--train", type=int, nargs=2, default=(270, 30), metavar=("GOOD", "DEFECT"))
    p.add_argument("--a", type=int, nargs=2, default=(300, 35), metavar=("GOOD", "DEFECT"))
    p.add_argument("--b", type=int, nargs=2, default=(320, 30), metavar=("GOOD", "DEFECT"))
    p.add_argument("--out", required=True)
    w = sub.add_parser("walk")
    w.add_argument("url")
    w.add_argument("--list", required=True)
    w.add_argument("--team", metavar="PASSWORD")
    w.add_argument("--out")
    args = parser.parse_args()
    (prepare if args.command == "prepare" else walk)(args)
