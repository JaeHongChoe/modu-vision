import json
import threading
import time

from backend.api.v2 import inspection
from backend.tests.test_api_v2 import create, png, server


def terminal(api, run):
    for _ in range(200):
        data = api.get(run).json()
        if data["state"] in ("completed", "aborted", "failed"):
            return data
        time.sleep(0.02)
    raise AssertionError(data)


def test_sorting_folder_recovery_and_copy(server, tmp_path, monkeypatch):
    _, api = server
    base = "/api/v2/projects/" + create(api)
    api.post(base + "/labels", json={"name": "나사"}).raise_for_status()
    source = tmp_path / "input"
    source.mkdir()
    for name in ("high.png", "low.png"):
        (source / name).write_bytes(png())
    (source / "link.png").symlink_to(tmp_path / "private.png")
    (tmp_path / "private.png").write_bytes(png())
    config = tmp_path / "folders.json"
    config.write_text(
        json.dumps(
            {"input": {"camera": str(source)}, "output": {"out": str(tmp_path)}}
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(config))
    assert api.get(base + "/inspection-folders").json() == {
        "input": ["camera"],
        "output": ["out"],
    }
    monkeypatch.setattr(inspection.routes, "_model", lambda *args, **kwargs: None)

    def predict(request, project, model, data, name, **kwargs):
        return dict(
            prediction="나사",
            confidence=0.2 if name == "low.png" else 1.0,
            verdict=None,
        )

    monkeypatch.setattr(inspection.routes, "_predict", predict)
    # Simulate death after the receipt has been durably submitted, before a worker starts.
    with monkeypatch.context() as patch:
        patch.setattr(inspection, "launch", lambda *args: None)
        submission = api.post(
            base + "/models/test/inspections/folder", json={"folder": "camera"}
        )
        assert submission.status_code == 202, submission.text
    run = base + "/inspections/" + submission.json()["id"]
    summary = terminal(api, run)
    assert summary["mode"] == "sorting" and summary["counts"] == {"나사": 1}
    assert summary["reviewCount"] == 1 and summary["processed"] == summary["total"] == 2
    (low,) = api.get(run + "/photos?verdict=REVIEW").json()["items"]
    assert low["reason"] == "low_confidence"
    assert summary["displayName"].startswith("폴더 검사 · camera · ")
    assert submission.json()["displayName"] == summary["displayName"]
    home = api.get("/api/v2/home").json()["items"]
    card = next(item for item in home if item["projectId"] == base.rsplit("/", 1)[-1])
    assert (card["stage"], card["nextAction"], card["reviewCount"], card["awaitingReviewCount"]) == (
        "inspection", "review_inspection", 1, 1)
    assert card["latestRun"]["id"] == card["reviewRunId"] == summary["id"]
    assert card["reviewRun"] == card["latestRun"]
    assert card["task"] == "classification"
    params = {"start": summary["createdAt"][:10]}
    records = api.get(base + "/decisions", params=params).json()["items"]
    low_record = next(item for item in records if item["name"] == "low.png")
    assert low_record["reasonDetails"] == [{"code": low["reason"], "message": low["reasonMessage"]}]
    assert api.get(base + "/decisions", params={"end": params["start"]}).json()["items"] == []
    copied = api.post(run + "/copy", json={"folder": "out"}).json()
    assert sorted(p.name for p in (tmp_path / copied["snapshot"]).iterdir()) == [
        "나사",
        "재검",
    ]
    api.post(run + "/photos/2/decision", json={"decision": "나사"}).raise_for_status()
    assert api.get(run).json()["counts"] == {"나사": 2}
    other = "/api/v2/projects/" + create(api)
    assert api.get(other + "/inspections/" + submission.json()["id"]).status_code == 404


def test_cancel_inflight_photo(server, monkeypatch):
    _, api = server
    base = "/api/v2/projects/" + create(api)
    entered = threading.Event()
    release = threading.Event()
    monkeypatch.setattr(inspection.routes, "_model", lambda *args, **kwargs: None)

    def predict(*args, **kwargs):
        entered.set()
        assert release.wait(10)
        return dict(prediction="nut", confidence=0.8, verdict=None)

    monkeypatch.setattr(inspection.routes, "_predict", predict)
    submission = api.post(
        base + "/models/test/inspections/upload",
        files=[("files", ("x.png", png()))] * 3,
    )
    run = base + "/inspections/" + submission.json()["id"]
    try:
        assert entered.wait(5)
        assert api.delete(base).status_code == 409
        assert api.post(run + "/cancel").json()["state"] == "stopping"
    finally:
        release.set()
    final = terminal(api, run)
    assert final["state"] == "aborted" and final["processed"] == 1


def test_legacy_status_counts_track_evidence_and_do_not_read_photo_rows(tmp_path):
    import sqlite3
    from backend.api.v2 import inspection_counts

    with inspection.connection(tmp_path) as db:
        db.execute("CREATE TABLE photos(id INTEGER PRIMARY KEY, result TEXT, decision TEXT)")
        db.executemany("INSERT INTO photos VALUES(?,?,NULL)", [(i, '{"verdict":"OK"}') for i in range(100)])
    inspection_counts.ensure(tmp_path)
    with inspection.connection(tmp_path) as db:
        db.execute("""INSERT INTO evidence VALUES(0,'{"needsReview":true}')""")
        db.execute("""INSERT OR REPLACE INTO evidence VALUES(1,'{"needsReview":true}')""")
        db.execute("""INSERT OR REPLACE INTO evidence VALUES(1,'{"needsReview":false}')""")
        db.execute("UPDATE photos SET decision='NG' WHERE id=1")
        db.execute("DELETE FROM photos WHERE id=2")
        db.execute("INSERT INTO photos VALUES(100,NULL,NULL)")
        def forbid_scan(action, table, column, database, trigger):
            if action == sqlite3.SQLITE_READ and table in ("photos", "evidence", "status_items"):
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK
        db.set_authorizer(forbid_scan)
        total, blocked, buckets = inspection_counts.read(db)
        assert total == 100 and blocked == 1
        assert {(r["bucket"], r["pending"]):r["n"] for r in buckets} == {
            ("OK", 0):97, ("NG", 0):1, ("REVIEW",1):1}


def test_review_order_across_pages_and_held_load(server, monkeypatch):
    _, api = server
    base = "/api/v2/projects/" + create(api)
    monkeypatch.setattr(inspection.routes, "_model", lambda *args, **kwargs: None)
    spec = dict(task="classification", mode="inspection", modelId="test", classes=["OK", "NG"],
                policyState={}, policy={"normalLabel": "OK", "automaticPassSuspended": True},
                holdCountRecorded=True, folder=None)
    monkeypatch.setattr(inspection, "freeze_policy", lambda *args, **kwargs: spec.copy())
    monkeypatch.setattr(inspection, "run_policy", lambda *args: spec["policy"])
    rows = [("OK", .99), ("NG", .8), ("NG", None), ("NG", .8)]
    def predict(request, project, model, data, name, **kwargs):
        label, confidence = rows[int(name[0])]
        return dict(prediction=label, confidence=confidence, verdict="REVIEW", heldModelGood=label=="OK")
    monkeypatch.setattr(inspection.routes, "_predict", predict)
    submission = api.post(base + "/models/test/inspections/upload",
                          files=[("files", (f"{i}.png", png())) for i in range(4)])
    submission.raise_for_status()
    run = base + "/inspections/" + submission.json()["id"]
    summary = terminal(api, run)
    assert summary["automaticPassHeld"] and summary["heldGoodReviewCount"] == 1
    page = api.get(run + "/rows?order=defect&limit=2").json()
    tail = api.get(run + f"/rows?order=defect&limit=2&after={page['nextCursor']}").json()
    ordered = page["items"] + tail["items"]
    assert [r["id"] for r in ordered] == [3, 2, 4, 1]
    assert ordered[0]["defectScore"] is None and ordered[1]["defectScore"] == .8
    queue = api.get(base + "/review").json()["items"]
    assert [int(r["photoId"]) for r in queue] == [3, 2, 4, 1]
    api.post(run + "/photos/1/decision", json={"decision": "NG"}).raise_for_status()
    assert api.get(run).json()["heldGoodReviewCount"] == 1
