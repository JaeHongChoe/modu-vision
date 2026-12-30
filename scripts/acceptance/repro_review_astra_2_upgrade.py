"""REPRODUCTION harness from the independent review of the polish branch (2026-12-17).

Seed realistic stored data with the OLD installation's code, then read the same data with the
NEW installation's code after ``deploy/upgrade``. Check both intended withdrawals and decisions
that must survive the upgrade (see docs/rebuild/review-polish-astra-2026-12-17.md).

    PYTHONPATH=<install checkout> <install>/.team-backend/bin/python repro_review_astra_2_upgrade.py seed DATA SNAPSHOT
    PYTHONPATH=<install checkout> <install>/.team-backend/bin/python repro_review_astra_2_upgrade.py compare DATA SNAPSHOT

Only synthetic images are used. Run in a disposable data folder on the development server.
"""
import argparse
import io
import json
import os
import time
import traceback
from pathlib import Path

from PIL import Image


def png(shade, dot, mode="RGB"):
    if mode == "I;16":
        image = Image.new("I;16", (64, 64), 300 + shade * 40)
        image.putpixel((dot % 64, dot // 64 % 64), 4000)
        fmt = "PNG"
    else:
        image = Image.new("RGB", (64, 64), (shade, 120, 60))
        image.putpixel((dot % 64, dot // 64 % 64), (0, 0, 0))
        fmt = "MPO" if mode == "MPO" else "PNG"
    stream = io.BytesIO()
    if fmt == "MPO":
        from mpo_fixture import camera_file
        return camera_file(image, 0x010001 if dot % 2 else 0x010002)
    image.save(stream, format=fmt)
    return stream.getvalue()


def drop(labels, per_label, mode="RGB"):
    files, paths = [], []
    suffix = "jpg" if mode == "MPO" else "png"
    for li, label in enumerate(labels):
        for i in range(per_label):
            name = f"{label}-{i}.{suffix}"
            shade = 90 if li == 0 else 160
            files.append(("files", (name, png(shade, li * per_label + i, mode), "image/png")))
            paths.append(f"data/{label}/{name}")
    return files, {"relativePaths": paths}


PROJECTS = (
    # key, create body, labels, image mode
    ("operating", {"name": "갱신 양불 운영", "task": "classification", "variant": "goodbad", "normalLabel": "OK"}, ("OK", "NG"), "RGB"),
    ("depth16", {"name": "갱신 16비트", "task": "classification", "variant": "goodbad", "normalLabel": "OK"}, ("OK", "NG"), "I;16"),
    ("camera", {"name": "갱신 카메라 JPEG", "task": "classification", "variant": "goodbad", "normalLabel": "OK"}, ("OK", "NG"), "MPO"),
    ("implicit", {"name": "갱신 양불 이름표 미지정", "task": "classification", "variant": "goodbad"}, ("OK", "NG"), "RGB"),
)


def app_for(data):
    for variable, folder in (("VISION_AI_STUDIO_USER_DATA_DIR", "state"), ("MODU_FLOW_TEMPLATE_DIR", "flows"),
                             ("MODU_SPLIT_MANIFEST_DIR", "splits"), ("MODU_THUMBNAIL_CACHE_DIR", "thumbs")):
        os.environ[variable] = str(data / folder)
    from backend.main import create_app
    app = create_app(project_dir=str(data / "projects"))
    app.state.device_preference = "cpu"
    app.state.v2_training_profile = "smoke"
    return app


def wait(api, base, job, timeout=600):
    deadline = time.time() + timeout
    while time.time() < deadline:
        response = api.get(f"{base}/jobs/{job}")
        if response.status_code == 200 and response.json().get("state") in ("done", "failed", "stopped"):
            return response.json()
        time.sleep(1)
    raise TimeoutError(job)


def terminal(api, url, timeout=300):
    deadline = time.time() + timeout
    while time.time() < deadline:
        body = api.get(url).json()
        if body.get("state") in ("completed", "needs_review", "failed", "aborted"):
            return body
        time.sleep(.5)
    raise TimeoutError(url)


def observe(api, base, inspections):
    view = api.get(base).json()
    out = dict(activeModelId=view.get("activeModelId"), normalLabel=view.get("normalLabel"),
               photoCount=view.get("photoCount"))
    status = api.get(base + "/operations-status")
    out["operationsStatus"] = status.status_code
    if status.status_code == 200:
        body = status.json()
        removal = body.get("designationRemoval")
        out["designationRemoval"] = removal.get("reason") if isinstance(removal, dict) else removal
        out["storageIssues"] = body.get("storageIssues")
    designations = api.get(base + "/designations").json()
    out["designations"] = [[item.get("origin"), item.get("modelId")] for item in designations.get("items", [])]
    out["passCriterionHistory"] = [[item.get("origin"), item.get("allowException"), item.get("reason")]
                                   for item in designations.get("passCriterionHistory", [])]
    listed = api.get(base + "/inspections", params={"archive": "all"})
    out["inspectionList"] = listed.status_code
    out["inspectionIds"] = sorted(item["id"] for item in listed.json().get("items", [])) if listed.status_code == 200 else None
    out["inspections"] = {}
    for jid in inspections:
        url = f"{base}/inspections/{jid}"
        status = api.get(url)
        rows = api.get(url + "/photos")
        csv = api.get(url + "/results.csv")
        summary = status.json() if status.status_code == 200 else {"error": status.text[:300]}
        out["inspections"][jid] = dict(
            status=status.status_code, state=summary.get("state"), counts=summary.get("counts"),
            needsReviewCount=summary.get("needsReviewCount"), mode=summary.get("mode"),
            rows=[{k: row.get(k) for k in ("name", "verdict", "decision", "reason", "needsReview")}
                  for row in rows.json().get("items", [])] if rows.status_code == 200 else rows.status_code,
            csvRows=len(csv.content.decode("utf-8-sig").splitlines()) - 1 if csv.status_code == 200 else csv.status_code)
    decisions = api.get(base + "/decisions", params={"limit": 1000})
    out["decisionRecords"] = len(decisions.json().get("items", [])) if decisions.status_code == 200 else decisions.status_code
    out["humanDecisions"] = sorted([row["overrideHistory"][-1]["decision"], row["verdict"]]
                                   for row in decisions.json()["items"] if row["overrideHistory"])
    return out


def seed(api, data):
    snapshot = {}
    for key, body, labels, mode in PROJECTS:
        record = snapshot[key] = dict(steps=[])
        try:
            project = api.post("/api/v2/projects", json=body)
            project.raise_for_status()
            pid = project.json()["id"]
            base = f"/api/v2/projects/{pid}"
            record["base"] = base
            files, form = drop(labels, 12, mode)
            imported = api.post(base + "/imports", files=files, data=form)
            record["steps"].append(("import", imported.status_code, imported.json().get("import", {}).get("skipped")))
            imported.raise_for_status()
            assert wait(api, base, imported.json()["id"])["state"] == "done"
            if key == "implicit" and api.get(base).json().get("normalLabel"):
                record["steps"].append(("implicit-normal-label-already-set", True))
            training = api.post(base + "/training", json={"speed": "fast"})
            record["steps"].append(("training", training.status_code))
            training.raise_for_status()
            done = wait(api, base, training.json()["id"], timeout=900)
            record["steps"].append(("trained", done.get("state")))
            assert done["state"] == "done"
            model = done.get("modelId") or training.json()["id"]
            record["model"] = model
            designated = api.put(f"{base}/models/{model}/active", json={"reason": "갱신 시험 지정"})
            record["steps"].append(("designate", designated.status_code, designated.text[:200]))
            designated.raise_for_status()
            photos = [("files", (f"new-{i}.{'jpg' if mode == 'MPO' else 'png'}",
                                 png(90 if i % 2 else 160, 500 + i, mode), "image/png")) for i in range(6)]
            run = api.post(f"{base}/models/{model}/inspections/upload", files=photos)
            record["steps"].append(("inspect", run.status_code))
            run.raise_for_status()
            jid = run.json()["id"]
            summary = terminal(api, f"{base}/inspections/{jid}")
            record["inspections"] = [jid]
            rows = api.get(f"{base}/inspections/{jid}/photos").json()["items"]
            # A person decides two photos: one pass and one reject.
            for row, decision in zip([r for r in rows if r.get("verdict") == "REVIEW"][:2], ("OK", "NG")):
                api.get(f"{base}/inspections/{jid}/photos/{row['id']}/image")   # a pass needs the photo opened first
                time.sleep(.5)
                decided = api.post(f"{base}/inspections/{jid}/photos/{row['id']}/decision",
                                   json={"decision": decision, "revision": row.get("decisionRevision", 0),
                                         "policyRevision": summary.get("policyRevision")})
                record["steps"].append(("decide", decision, decided.status_code, decided.text[:160]))
                decided.raise_for_status()
            if key == "operating":
                settings = api.put(base + "/review/settings", json={"secondCheckPercent": 100})
                record["steps"].append(("second-check-100", settings.status_code, settings.text[:160]))
                exception = api.put(base + "/pass-criterion", json={
                    "expectedModelId": model, "allowException": True, "reason": "갱신 시험 담당자 예외"})
                record["steps"].append(("manager-exception", exception.status_code, exception.text[:200]))
                settings.raise_for_status()
                exception.raise_for_status()
        except Exception:
            record["error"] = traceback.format_exc()[-1500:]
    for key, record in snapshot.items():
        if record.get("base"):
            record["observed"] = observe(api, record["base"], record.get("inspections", []))
    return snapshot


def compare(api, data, snapshot):
    report = {}
    for key, record in snapshot.items():
        if not record.get("base"):
            continue
        base = record["base"]
        now = observe(api, base, record.get("inspections", []))
        before = record["observed"]
        changes = {name: {"before": before.get(name), "after": now.get(name)}
                   for name in sorted(set(before) | set(now)) if before.get(name) != now.get(name)}
        entry = report[key] = dict(changes=changes, observed=now)
        model = record.get("model")
        if model and now.get("activeModelId") is None:
            entry["designatedAfterUpgrade"] = False
        photos = api.get(base + "/photos")
        entry["photosAfter"] = len(photos.json().get("items", [])) if photos.status_code == 200 else photos.status_code
        project = api.get(base).json()
        entry["inputIssues"] = api.get(base + "/photos/counts").json().get("inputIssues")
        entry["blockedModelIds"] = project.get("blockedModelIds")
        entry["classificationMode"] = project.get("classificationMode")
        training = api.post(base + "/training", json={"speed": "fast"})
        entry["retrainingRequest"] = (training.status_code, training.json().get("code"))
        if training.status_code == 202:
            api.post(f"{base}/jobs/{training.json()['id']}/cancel")
        if model:
            mid = now.get("activeModelId") or model
            run = api.post(f"{base}/models/{mid}/inspections/upload",
                           files=[("files", ("after.png", png(160, 900), "image/png"))])
            entry["newInspection"] = (run.status_code, run.json().get("code"))
            if run.status_code == 202:
                summary = terminal(api, f"{base}/inspections/{run.json()['id']}")
                entry["newInspection"] += (summary.get("mode"), summary.get("counts"))
    return report


def verify_upgrade(snapshot, report):
    assert set(snapshot) == set(report) == {key for key, *_ in PROJECTS}
    for key, record in snapshot.items():
        before = record["observed"]
        entry = report[key]
        now = entry["observed"]
        assert before["photoCount"] == now["photoCount"] == entry["photosAfter"] == 24, key
        assert before["operationsStatus"] == now["operationsStatus"] == 200, key
        assert before["designations"] == now["designations"], key
        assert before["inspectionIds"] == now["inspectionIds"] == record["inspections"], key
        assert before["decisionRecords"] == now["decisionRecords"] == 6, key
        jid, = record["inspections"]
        old_run, current = before["inspections"][jid], now["inspections"][jid]
        assert old_run["csvRows"] == current["csvRows"] == 6, key
        assert old_run["status"] == current["status"] == 200, key
        assert before["activeModelId"] == record["model"], key
        if key == "depth16":
            assert now["activeModelId"] is None and now["designationRemoval"]
            assert "designation_removed" in now["storageIssues"]
            assert entry["blockedModelIds"] == [record["model"]]
            assert entry["inputIssues"]["total"] == 24
            assert entry["retrainingRequest"] == (422, "legacy_photo_format")
            assert entry["newInspection"] == (409, "legacy_model_inputs")
            assert not current["counts"].get("OK")
            assert all(row["reason"] == "unsupported_depth" for row in current["rows"])
            continue
        assert now["activeModelId"] == record["model"] and not now["designationRemoval"], key
        assert not entry["inputIssues"] and not entry["blockedModelIds"], key
        if key == "operating":
            # The project asks two people. Its one pass by one person waits for the second: it reads as a re-check
            # everywhere, also in what the release before had counted as a pass (ruling C3, one current verdict).
            waiting, = [row for row in old_run["rows"] if row["decision"] == "OK"]
            waiting["decision"] = "REVIEW"
            old_run["counts"]["REVIEW"] += old_run["counts"].pop("OK")
            before["humanDecisions"][before["humanDecisions"].index(["OK", "합격"])] = ["OK", "재검"]
        assert now["inspections"] == before["inspections"], key
        assert now["humanDecisions"] == before["humanDecisions"], key
        assert entry["classificationMode"] == "inspection", key
        assert entry["retrainingRequest"][0] == 202, key
        assert entry["newInspection"][:3] == (202, None, "inspection"), key
        counts = entry["newInspection"][3]
        assert sum(counts.values()) == 1 and set(counts) <= {"OK", "NG", "REVIEW"}, key
        if key == "camera":
            assert {row["decision"] for row in current["rows"] if row["decision"]} == {"OK", "NG"}
            assert now["humanDecisions"] == [["NG", "불합격"], ["OK", "합격"]]
        if key == "implicit":
            assert before["normalLabel"] is None and now["normalLabel"] == "OK"
            assert now["passCriterionHistory"][:-1] == before["passCriterionHistory"]
            origin, approval, reason = now["passCriterionHistory"][-1]
            assert origin == "upgrade" and approval is None and "양품 이름표" in reason and "OK" in reason
        if key == "operating":
            assert now["passCriterionHistory"][:-1] == before["passCriterionHistory"]
            assert now["passCriterionHistory"][-1][:2] == ["upgrade", False]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("seed", "compare"))
    parser.add_argument("data", type=Path)
    parser.add_argument("snapshot", type=Path)
    args = parser.parse_args()
    from fastapi.testclient import TestClient
    app = app_for(args.data.resolve())
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        if args.action == "seed":
            snapshot = seed(api, args.data.resolve())
            args.snapshot.write_text(json.dumps(snapshot, ensure_ascii=False, indent=1), encoding="utf-8")
            print(json.dumps({k: dict(steps=v.get("steps"), error=v.get("error"), observed=v.get("observed"))
                              for k, v in snapshot.items()}, ensure_ascii=False, indent=1))
            assert not [key for key, v in snapshot.items() if v.get("error")], "Could not seed all four projects"
        else:
            snapshot = json.loads(args.snapshot.read_text(encoding="utf-8"))
            report = compare(api, args.data.resolve(), snapshot)
            print(json.dumps(report, ensure_ascii=False, indent=1))
            verify_upgrade(snapshot, report)


if __name__ == "__main__":
    main()
