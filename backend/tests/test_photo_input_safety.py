"""Do not let an invisible scratch become a pass in training or inspection."""
import csv
import hashlib
import io
import json
import sqlite3
import struct
import zlib
from contextlib import closing

import pytest
from PIL import Image

from backend.api.v2 import inspection, watch
from backend.api.v2.errors import ApiV2Error
from backend.api.v2.original_input import require_original_bytes
from backend.tests.test_api_v2 import create, png, server
from backend.tests.test_inspection_runs import terminal


def photo(fmt, depth):
    stream = io.BytesIO()
    if depth:
        image = Image.new("I;16", (24, 12), 51400)
        image.putpixel((8, 4), 21845)
        image.save(stream, fmt)
    else:
        image = Image.new("L", (24, 12), 200)
        second = image.copy()
        second.putpixel((8, 4), 85)
        image.save(stream, fmt, save_all=True, append_images=[second], lossless=True, duration=100)
    return stream.getvalue()


@pytest.mark.parametrize("depth,expected", [(True, "unsupported_depth"), (False, "multiple_frames")])
def test_reference_book_checks_the_original_before_making_a_display_copy(server, monkeypatch, depth, expected):
    from backend.api.v2 import original_input
    from backend.tests.test_api_v2 import wait

    app, api = server
    pid = create(api, task="anomaly")
    base = "/api/v2/projects/" + pid
    book = base + "/defect-book"
    endpoint = book + "/classes/defect/references"
    with monkeypatch.context() as old:
        old.setattr(original_input, "representation_error", lambda _: None)
        job = api.post(base + "/imports", files=[("files", ("hidden.tif", photo("TIFF", depth))),
                                                 ("files", ("visible.png", png()))]).json()
        assert wait(api, pid, job["id"])["state"] == "done"
    ids = {row["name"]: row["id"] for row in api.get(base + "/photos").json()["items"]}
    before = api.get(book).json()
    # Also check a copy whose catalogue entry predates inputIssue.
    for migrated in (False, True):
        if migrated:
            path, = app.state.project_dir.glob(f"*-{pid}/v2/catalog.sqlite")
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("drop index if exists photo_input_issues")
        refused = api.post(endpoint, json={"photoId": ids["hidden.tif"], "kind": "defect"})
        assert refused.status_code == 422 and refused.json()["code"] == expected
        assert api.get(book).json() == before

    result = api.post(endpoint, json={"photoId": ids["visible.png"], "kind": "defect"}).json()
    ref, = next(c["references"] for c in result["classes"] if c["cls"] == "defect")
    assert ref["inputVerified"] and api.get(ref["imageUrl"]).status_code == 200
    # A saved JPEG whose source format was never checked is still available for an audit.
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""update meta set body=json_remove(body,
                    '$.defectBook.classes.defect.references[0].inputVerified')""")
    previous = api.get(book).json()
    unverified, = next(c["references"] for c in previous["classes"] if c["cls"] == "defect")
    assert unverified["inputVerified"] is False and previous["version"] == result["version"]
    assert api.get(unverified["imageUrl"]).status_code == 200


def test_depth_check_precedes_implicit_conversion_to_eight_bit_rgb():
    def chunk(key, data):
        return struct.pack(">I", len(data)) + key + data + struct.pack(">I", zlib.crc32(key + data))

    header = struct.pack(">IIBBBBB", 1, 1, 16, 2, 0, 0, 0)
    raw = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
           + chunk(b"IDAT", zlib.compress(b"\0" + b"\x55" * 6)) + chunk(b"IEND", b""))
    with Image.open(io.BytesIO(raw)) as image:
        assert image.mode == "RGB" and image.getpixel((0, 0)) == (85, 85, 85)
    with pytest.raises(ApiV2Error) as refused:
        require_original_bytes(raw)
    assert refused.value.code == "unsupported_depth"


@pytest.mark.parametrize("fmt,code", [
    ("TIFF", "unsupported_depth"), ("PNG", "unsupported_depth"),
    ("TIFF", "multiple_frames"), ("PNG", "multiple_frames"), ("WEBP", "multiple_frames"),
])
def test_training_import_and_single_prediction_keep_the_reason(server, fmt, code):
    _, api = server
    base = "/api/v2/projects/" + create(api)
    image = ("part.png", photo(fmt, code == "unsupported_depth"), "image/png")
    for route, field in (("/imports", "files"), ("/models/test/predict", "file")):
        response = api.post(base + route, files={field: image})
        assert response.status_code == 422 and response.json()["code"] == code, response.text
    response = api.post(base + "/imports", files=[("files", image), ("files", ("good.png", png()))])
    assert response.status_code == 202, response.text
    assert response.json()["import"]["skipped"] == [{"name": "part.png", "reason": code}]
    assert api.get(base + "/photos/counts").json()["counts"]["total"] == 1


def test_staged_photos_never_reach_the_model_or_an_operator_pass(server, monkeypatch):
    _, api = server
    project = api.post("/api/v2/projects", json={"name": "검사", "variant": "goodbad", "normalLabel": "OK"})
    base = "/api/v2/projects/" + project.json()["id"]
    for label in ("OK", "NG"):
        api.post(base + "/labels", json={"name": label}).raise_for_status()
    monkeypatch.setattr(inspection.routes, "_model", lambda *args, **kwargs: None)
    submitted = []

    def predict(*args, **kwargs):
        submitted.append(args[4])
        return {"verdict": "OK"}

    monkeypatch.setattr(inspection.routes, "_predict", predict)
    files = [("files", ("depth.tif", photo("TIFF", True))), ("files", ("pages.tif", photo("TIFF", False)))]
    submission = api.post(base + "/models/test/inspections/upload", files=files)
    assert submission.status_code == 202, submission.text
    run = base + "/inspections/" + submission.json()["id"]
    summary = terminal(api, run)
    assert summary["mode"] == "inspection"
    assert not submitted and summary["reviewCount"] == 2
    rows = api.get(run + "/photos").json()["items"]
    assert {r["processingError"] for r in rows} == {"unsupported_depth", "multiple_frames"}
    for row in rows:
        assert row["verdict"] == "REVIEW" and row["reasonCode"] == row["processingError"]
        assert "8비트" in row["reasonMessage"] or "한 장" in row["reasonMessage"]
        assert api.get(row["previewUrl"]).status_code == 422
        path = f"{run}/photos/{row['id']}/decision"
        body = {"revision": row["decisionRevision"], "policyRevision": summary["policyRevision"]}
        denied = api.post(path, json={**body, "decision": "OK"})
        assert denied.status_code == 422 and denied.json()["code"] == "processing_failed"
        closed = api.post(path, json={**body, "decision": "NG", "closureReason": "다시 촬영합니다."})
        assert closed.is_success, closed.text


def test_watch_keeps_all_unusable_inputs_once_for_rejection(tmp_path):
    folder = tmp_path / "camera"
    folder.mkdir()
    inputs = {"depth.tif": photo("TIFF", True), "pages.tif": photo("TIFF", False)}
    for name, data in inputs.items():
        (folder / name).write_bytes(data)
    options = watch.Watch(folder="camera", maxAttempts=2).model_dump()
    options["quietSeconds"] = 0
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        watch.initialize(db)
        db.execute("create table photos(id integer primary key,name text,result text)")
        for _ in range(4):
            watch.scan(tmp_path, db, folder, options, {".tif"}, 4096)
        rows = db.execute("select * from photos join snapshots on photos.id=snapshots.pid order by photos.id").fetchall()
        assert len(rows) == 2
        for row, code in zip(rows, ["unsupported_depth", "multiple_frames"]):
            assert json.loads(row["result"]) == dict(verdict="REVIEW", processingError=code, reason=code)
            data = inputs[row["name"]]
            assert row["digest"] == hashlib.sha256(data).hexdigest()
            assert (tmp_path / str(row["id"])).read_bytes() == data


def test_upgrade_protects_an_unfinished_review_without_rewriting_the_original_result(server, monkeypatch):
    from pathlib import Path
    from backend.api.v2 import original_input

    app, api = server
    project = api.post("/api/v2/projects", json={"name": "이전 검사", "variant": "goodbad", "normalLabel": "OK"})
    base = "/api/v2/projects/" + project.json()["id"]
    for label in ("OK", "NG"):
        api.post(base + "/labels", json={"name": label}).raise_for_status()
    # Simulate the older reader. A new model may never infer on either of these files.
    with monkeypatch.context() as old:
        old.setattr(original_input, "representation_error", lambda _: None)
        old.setattr(inspection.routes, "_model", lambda *args, **kwargs: None)
        old.setattr(inspection.routes, "_predict", lambda *args, **kwargs:
                    dict(prediction="OK", confidence=1, verdict="REVIEW", reason="pass_candidate_held"))
        files = [("files", ("depth.tif", photo("TIFF", True))), ("files", ("pages.tif", photo("TIFF", False)))]
        submission = api.post(base + "/models/test/inspections/upload", files=files)
        jid = submission.json()["id"]
        run = base + "/inspections/" + jid
        assert terminal(api, run)["reviewCount"] == 2
    path, = Path(app.state.project_dir).rglob(jid + "/run.sqlite")
    with inspection.connection(path.parent) as db:
        db.execute("drop index invalidated_input_ids")
        saved = [r[0] for r in db.execute("select result from photos order by id")]
    assert all(json.loads(raw)["confidence"] == 1 for raw in saved)
    status = api.get(run).json()
    assert status["invalidatedReviewCount"] == status["needsReviewCount"] == status["reviewCount"] == 2
    revision = status["policyRevision"]
    rows = api.get(run + "/photos").json()["items"]
    assert [row.get("processingError") for row in rows] == ["unsupported_depth", "multiple_frames"]
    for row in rows:
        assert row["verdict"] == "REVIEW" and row.get("confidence") is None
        assert row.get("prediction") is None and row.get("defectScore") is None
        assert api.get(row["previewUrl"]).status_code == 422
        target = f"{run}/photos/{row['id']}/decision"
        body = {"revision": row["decisionRevision"], "policyRevision": revision}
        denied = api.post(target, json={**body, "decision": "OK"})
        assert denied.status_code == 422 and denied.json()["code"] == "processing_failed"
        closed = api.post(target, json={**body, "decision": "NG", "closureReason": "다시 촬영합니다."})
        assert closed.is_success and closed.json()["closureReason"] == "다시 촬영합니다."
    status = api.get(run).json()
    assert status["reviewCount"] == status["needsReviewCount"] == 0
    assert status.get("invalidatedReviewCount", 0) == 0
    with inspection.connection(path.parent) as db:
        assert saved == [r[0] for r in db.execute("select result from photos order by id")]


@pytest.mark.parametrize("mode,decision", [
    ("inspection", None), ("inspection", "OK"), ("sorting", "NG"),
])
def test_legacy_release_cannot_be_copied_or_carried_forward(tmp_path, mode, decision):
    from backend.api.v2 import inspection_counts, inspection_evidence

    root = tmp_path / "previous"
    root.mkdir()
    (root / "1").write_bytes(photo("PNG", True))
    (root / "2").write_bytes(png())
    spec = dict(mode=mode, createdAt="2026-01-01")
    with inspection.connection(root) as db:
        db.execute("create table run(spec)")
        db.execute("insert into run values (?)", (json.dumps(spec),))
        db.execute("create table photos(id integer primary key,name,result,decision,reviewer,reviewedAt)")
        inspection_counts.initialize(db)
        db.execute("drop index invalidated_input_ids")
        for pid in (1, 2):
            verdict = "OK" if mode == "inspection" else None
            result = dict(prediction="정상", verdict=verdict, confidence=1)
            db.execute("insert into photos values(?,?,?,?,null,null)",
                       (pid, f"{pid}.png", json.dumps(result), decision))
            facts = dict(fingerprint="equal", pixels=str(pid), regions=[], sourceRun=None, needsReview=False)
            inspection_evidence.write(db, pid, facts)

    def previous():
        return inspection_evidence.history(tmp_path / "next", "2026-02-01")

    if decision:
        # New inspections can start before the old run has ever been reopened after upgrade.
        old = previous()
        assert ("pixels", "1") not in old or old["pixels", "1"][2]["fingerprint"] is None
        assert old["pixels", "2"][2]["fingerprint"] == "equal"
    inspection_counts.ensure(root)
    inspection_counts.ensure(root)
    assert previous()["pixels", "1"][2]["fingerprint"] is None
    with inspection.connection(root) as db:
        total, blocked, buckets = inspection_counts.read(db)
        assert total == 2 and blocked == 1
        assert inspection_counts.invalidated_review_count(db) == 1
        assert sum(row["n"] for row in buckets if row["pending"]) == 1
        assert db.execute("select decision from photos where id=1").fetchone()[0] == decision
        with pytest.raises(ApiV2Error) as error:
            inspection._copy_plan(db, io.StringIO(), 255)
        assert error.value.code == "needs_review"
    rows = list(csv.DictReader(io.StringIO(b"".join(inspection.csv_chunks(root)).decode("utf-8-sig"))))
    assert "재검" in rows[0]["현재 판정"] and not rows[0]["확신도"]
    assert "8비트" in rows[0]["사유"] and rows[1]["확신도"] == "1"


@pytest.mark.parametrize("task", ["classification", "anomaly", "detection", "segmentation"])
def test_legacy_training_photos_must_be_excluded_or_converted_before_training(server, monkeypatch, task):
    from backend.api.v2 import original_input
    from backend.tests.test_api_v2 import wait

    app, api = server
    pid = create(api, task=task)
    base = "/api/v2/projects/" + pid
    with monkeypatch.context() as old:
        old.setattr(original_input, "representation_error", lambda _: None)
        files = [("files", ("depth.tif", photo("TIFF", True))), ("files", ("pages.tif", photo("TIFF", False))),
                 ("files", ("ordinary.png", png()))]
        submission = api.post(base + "/imports", files=files)
        assert submission.status_code == 202, submission.text
        assert wait(api, pid, submission.json()["id"])["state"] == "done"
    path, = app.state.project_dir.glob(f"*-{pid}/v2/catalog.sqlite")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("drop index if exists photo_input_issues")
    summary = api.get(base + "/photos/counts").json()
    assert summary["counts"]["total"] == 3
    issues = summary.get("inputIssues")
    assert issues and issues["total"] == 2
    assert {item["reason"] for item in issues["samples"]} == {"unsupported_depth", "multiple_frames"}
    ids = issues["excludableIds"]
    assert len(ids) == 2
    rows = api.get(base + "/photos").json()["items"]
    assignable = [item for item in rows if item["id"] not in ids]
    assert len(assignable) == 1
    queue = api.get(base + "/review").json()["items"]
    assert [entry["photoId"] for entry in queue] == [assignable[0]["id"]]
    blocked = api.post(base + "/review/actions", json={"item": f"photo/{ids[0]}", "action": "claim"})
    assert blocked.status_code == 404 and blocked.json()["code"] == "not_found"
    for item in rows:
        if item["id"] in ids:
            assert item["inputIssue"] in {"unsupported_depth", "multiple_frames"}
            assert api.get(item["thumbnailUrl"]).status_code == 422
            assert api.get(f"{base}/photos/{item['id']}/original").status_code == 422
            preview = api.get(f"{base}/photos/{item['id']}/region-preview.jpg")
            assert preview.status_code == 422 and preview.json()["code"] == item["inputIssue"]
            flagged = api.post(base + "/review/flag", json={"photoId": item["id"], "reason": "확인"})
            assert flagged.status_code == 422 and flagged.json()["code"] == item["inputIssue"]
            if task in ("detection", "segmentation"):
                endpoint, key = ("annotation", "boxes") if task == "detection" else ("mask", "strokes")
                saved = api.put(f"{base}/photos/{item['id']}/{endpoint}",
                                json={"revision": item["revision"], "reviewed": True, key: []})
                assert saved.status_code == 422 and saved.json()["code"] == item["inputIssue"]
            else:
                label = "good" if task == "anomaly" else "양품"
                saved = api.patch(f"{base}/photos/{item['id']}", json={"revision": item["revision"], "label": label})
                assert saved.status_code == 422 and saved.json()["code"] == item["inputIssue"]
                moved = api.post(base + "/photos/move", json={"ids": [item["id"]], "label": label,
                                                               "revisions": {item["id"]: item["revision"]}})
                assert moved.status_code == 422 and moved.json()["code"] == item["inputIssue"]
        else:
            assert api.get(item["thumbnailUrl"]).status_code == 200
            assert api.get(f"{base}/photos/{item['id']}/original").status_code == 200
            assert api.get(f"{base}/photos/{item['id']}/region-preview.jpg").status_code == 200
    for endpoint in ("/training/preflight", "/training"):
        response = api.post(base + endpoint, json={"speed": "fast"})
        assert response.status_code == 422 and response.json()["code"] == "legacy_photo_format", response.text
        assert "2장" in response.json()["message"] and "제외" in response.json()["message"]
    api.post(base + "/photos/exclude", json={"ids": ids}).raise_for_status()
    fresh = api.get(base + "/photos/counts").json()
    assert fresh["counts"]["total"] == 1 and not fresh.get("inputIssues")
    excluded = api.get(base + "/photos/excluded").json()["items"]
    assert {row["inputIssue"] for row in excluded} == {"unsupported_depth", "multiple_frames"}
    for item in excluded:
        assert api.get(item["thumbnailUrl"]).status_code == 422
    api.post(base + "/photos/restore", json={"ids": ids}).raise_for_status()
    assert api.get(base + "/photos/counts").json()["inputIssues"]["total"] == 2
    assert api.get(base + "/review").json()["items"] == queue


def test_reports_omit_misleading_legacy_thumbnails(tmp_path):
    from backend.api.v2.report_tables import thumb

    for index, data in enumerate((photo("TIFF", True), photo("TIFF", False), png())):
        path = tmp_path / f"photo-{index}"   # a bare number names a photo of an inspection, which has a record beside it
        path.write_bytes(data)
        assert bool(thumb(path, tmp_path)) == (index == 2)
