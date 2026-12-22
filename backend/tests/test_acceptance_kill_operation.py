"""Acceptance review: a power cut while a model is designated, a folder is inspected and reviews are confirmed.

The template holds a project with a trained model (the smoke recipe on the CPU) and a registered input folder of
four photos. One run through the team listener then designates the model as the operating model (acknowledged),
inspects the folder (acknowledged when accepted and when finished) and confirms two photos held for review as NG
(each acknowledged). The harness cuts the power with SIGKILL before write boundaries of the server process and at
seeded random times, restarts the listener on what is left and checks:

* the operating model and its history agree: designated with one record if acknowledged, otherwise either not
  designated with no record or designated with one;
* an accepted inspection is listed, and every listed inspection reaches an end state after the restart; one
  acknowledged finished has all four photos processed;
* every processed photo has exactly one decision record, whose model verdict and human decision equal the photo's,
  and no unprocessed photo has one;
* every acknowledged review confirmation is still there;
* a new folder inspection afterwards runs to the end.

Every round trains (or inspects with) a model, so the full sweep takes hours: the regular suite runs a short sample
(the same seed, 8 write boundaries and 4 random times) and checks it has no violation; ``MV_FAULT_FULL=1`` runs the
sweep the acceptance ledger records, with its counts.
"""
import json
import os
import time
from pathlib import Path

from backend.tests import fault_harness as h

SEED = 20261218
PHOTOS = 4
ENDED = ("aborted", "completed", "failed", "needs_review")


def folders(ctx):
    os.environ["MODU_INSPECTION_FOLDERS"] = ctx["folders"]
    os.environ["MODU_INSPECTION_ROOTS"] = str(Path(ctx["folders"]).parent / "camera")


def ended(client, headers, base, run, timeout=180):
    deadline = time.monotonic() + timeout
    while True:
        view = client.get(f"{base}/inspections/{run}", headers=headers).json()
        # On a full disk the status read itself answers 507: the run cannot be followed any further.
        if view.get("state") in ENDED or view.get("code") == "disk_nearly_full" or time.monotonic() > deadline:
            return view
        time.sleep(0.1)


class Operation:
    timeout = 600
    every_boundary = 400

    def prepare(self, client, headers, work):
        from backend.tests.test_api_v2 import png

        # Exercise review writes even when the smoke model confidently rejects
        # all four photos at the default threshold.
        project = h.create_project(client, headers, "운영 절단", reviewThreshold=1.0)
        h.import_photos(client, headers, project, {"OK": 6, "NG": 6})
        base = f"/api/v2/projects/{project}"
        started = client.post(f"{base}/training", headers=headers, json={"speed": "fast"})
        assert started.status_code == 202, started.text
        model = started.json()["id"]
        assert h.wait_job(client, headers, project, model)["state"] == "done"
        camera = work / "camera"
        camera.mkdir()
        for index in range(PHOTOS):
            (camera / f"line-{index}.png").write_bytes(png(dot=900 + index * 37))
        config = work / "folders.json"
        config.write_text(json.dumps({"input": {"camera": str(camera)}, "output": {}}), encoding="utf-8")
        return {"project": project, "model": model, "folders": str(config)}

    def read_only(self, ctx, work):
        """The photos the model was trained on. On a full-disk volume they stay the very files the training saw: the
        product recognises a finished model after a restart by their fingerprint, change times included."""
        receipt = next((work / "data").glob(f"projects/*/models/{ctx['model']}/job_receipt.json"))
        recorded = json.loads(receipt.read_text(encoding="utf-8"))
        sources = {recorded.get(key) for key in ("source_dataset_path", "dataset_path")} - {None}
        return sorted(str(Path(source).relative_to(work)) for source in sources)

    def operate(self, client, headers, ctx, ack):
        folders(ctx)
        base = f"/api/v2/projects/{ctx['project']}"
        designated = client.put(f"{base}/models/{ctx['model']}/active", headers=headers, json={"reason": "절단 시험"})
        assert designated.status_code == 200, designated.text
        ack({"designated": ctx["model"]})
        submitted = client.post(f"{base}/models/{ctx['model']}/inspections/folder", headers=headers,
                                json={"folder": "camera"})
        assert submitted.status_code == 202, submitted.text
        run = submitted.json()["id"]
        ack({"accepted": run})
        view = ended(client, headers, base, run)
        assert view.get("state") in ENDED and view["processed"] == view["total"] == PHOTOS, view
        ack({"finished": run})
        held = client.get(f"{base}/inspections/{run}/photos", headers=headers,
                          params={"verdict": "REVIEW", "limit": 100}).json()["items"]
        assert len(held) >= 2, held
        for item in held[:2]:
            assert item["verdict"] == "REVIEW" and not item.get("processingError"), item
            confirmed = client.post(f"{base}/inspections/{run}/photos/{item['id']}/decision", headers=headers,
                                    json={"decision": "NG"})
            assert confirmed.status_code == 200, confirmed.text
            ack({"confirmed": [run, item["id"]]})

    def check(self, client, headers, ctx, acks, work):
        folders(ctx)
        project, model = ctx["project"], ctx["model"]
        base = f"/api/v2/projects/{project}"
        problems = []
        active = client.get(base, headers=headers).json().get("activeModelId")
        history = client.get(f"{base}/designations", headers=headers).json()["items"]
        if any("designated" in a for a in acks) and active != model:
            problems.append(f"designation: acknowledged but the operating model is {active}")
        if active not in (None, model) or len(history) != (0 if active is None else 1):
            problems.append(f"designation: operating model {active} with {len(history)} history records")
        runs = [row["id"] for row in client.get(f"{base}/inspections", headers=headers).json()["items"]]
        accepted = next((a["accepted"] for a in acks if "accepted" in a), None)
        if accepted and accepted not in runs:
            problems.append(f"lost: accepted inspection {accepted} is not listed")
        # An inspection the power cut interrupted resumes after the restart (writing the records it still owes):
        # compare the records once every run has ended.
        views = {run: ended(client, headers, base, run) for run in runs}
        records = client.get(f"{base}/decisions", headers=headers, params={"limit": 1000}).json()["items"]
        for run, view in views.items():
            if view.get("state") not in ENDED:
                problems.append(f"stuck: inspection {run} reads {view.get('state')} after the restart")
                continue
            if any(a.get("finished") == run for a in acks) and view["processed"] != PHOTOS:
                problems.append(f"lost: finished inspection {run} now has {view['processed']} processed")
            photos = client.get(f"{base}/inspections/{run}/photos", headers=headers,
                                params={"limit": 100}).json()["items"]
            mine = {}
            for record in records:
                if record.get("runId") == run:
                    mine.setdefault(record.get("rowId"), []).append(record)
            for item in photos:
                kept = mine.pop(item["id"], [])
                if item["verdict"] is None:
                    if kept:
                        problems.append(f"record: unprocessed photo {run}/{item['id']} has a decision record")
                    continue
                if len(kept) != 1:
                    problems.append(f"record: photo {run}/{item['id']} has {len(kept)} decision records")
                    continue
                if (kept[0].get("modelVerdict"), kept[0].get("humanVerdict")) != (item["verdict"], item["decision"]):
                    problems.append(f"record: photo {run}/{item['id']} reads {item['verdict']}/{item['decision']} "
                                    f"but its record {kept[0].get('modelVerdict')}/{kept[0].get('humanVerdict')}")
            if mine:
                problems.append(f"record: inspection {run} has records for unknown photos {sorted(mine)}")
            for a in acks:
                if "confirmed" in a and a["confirmed"][0] == run:
                    item = next((p for p in photos if p["id"] == a["confirmed"][1]), None)
                    if not item or item["decision"] != "NG":
                        problems.append(f"lost: confirmed review {a['confirmed']} reads {item and item['decision']}")
        again = client.post(f"{base}/models/{model}/inspections/folder", headers=headers, json={"folder": "camera"})
        if again.status_code != 202:
            problems.append(f"retry: a new inspection is refused {again.status_code} {again.text[:200]}")
        else:
            view = ended(client, headers, base, again.json()["id"])
            if view.get("state") not in ENDED or view.get("processed") != PHOTOS:
                problems.append(f"retry: a new inspection ends {view.get('state')} {view.get('processed')}")
        return problems


SCENARIO = Operation()


def test_power_cut_during_designation_inspection_and_review_keeps_records_true(tmp_path):
    summary = h.sweep(tmp_path, f"{__name__}:SCENARIO", points=200, seed=SEED, timeout=14400,
                      short=(12, 8))
    assert summary["calibration"] == [], summary
    assert summary["violation_rounds"] == 0, summary
    if summary["points"] >= 200:  # the full sweep (MV_FAULT_FULL=1): the cuts land across the whole run
        assert summary["acks"] == list(range(6)), summary
        assert summary["killed"] >= 150 and summary["completed"] >= 1, summary
