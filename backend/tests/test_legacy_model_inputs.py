"""Safety after upgrading a model that saw only page one of a defective photo."""

import csv
import io
import json
import sqlite3
from contextlib import closing

import pytest

from backend.api.v2 import designation, inspection, inspection_counts, inspection_evidence, model_kind, model_manifests, original_input, store
from backend.api.v2.errors import ApiV2Error
from backend.tests.photo_shown import look
from backend.tests.test_api_v2 import create, folder_drop, png, server, train, wait, wait_for_model_timings
from backend.tests.test_api_v2_reports import files as report_files
from backend.tests.test_inspection_runs import terminal
from backend.tests.test_photo_input_safety import photo


@pytest.mark.parametrize("pending", [False, True])
def test_upgrade_holds_old_model_even_after_the_bad_photo_was_excluded(server, monkeypatch, pending):
    app, api = server
    pid = create(api)
    base = "/api/v2/projects/" + pid
    files, data = folder_drop()
    files[-1] = ("files", ("pages.tif", photo("TIFF", False), "image/tiff"))
    data["relativePaths"][-1] = "data/NG/pages.tif"
    with monkeypatch.context() as old:
        old.setattr(original_input, "representation_error", lambda _: None)
        submission = api.post(base + "/imports", files=files, data=data)
        assert wait(api, pid, submission.json()["id"])["state"] == "done"
        model = train(api, pid)["modelId"]
        root = f"{base}/models/{model}"
        result = api.get(root + "/results").json()
        api.put(root + "/active", json={"reason": "이전 버전의 지정 기록 확인"}).raise_for_status()
        wait_for_model_timings()
        if pending:
            old.setattr(inspection.routes, "_predict", lambda *a, **kw: dict(
                prediction="OK", confidence=1, verdict="REVIEW", reason="pass_candidate_held",
                boxes=[dict(x=3, y=3, w=10, h=10, cls="mark", confidence=1)]))
            submission = api.post(root + "/inspections/upload", files={"files": ("manual.png", png(30))})
            jid = submission.json()["id"]
            run = base + "/inspections/" + jid
            before = terminal(api, run)
            assert before["reviewCount"] == 1
            row, = api.get(run + "/photos").json()["items"]
            assert row["confidence"] == 1 and row["prediction"] == "OK"
            assert api.get(row["overlayPreviewUrl"]).content != api.get(row["previewUrl"]).content
            overlay = row["overlayPreviewUrl"]
            target = f"{run}/photos/{row['id']}/decision"
            stale = dict(revision=row["decisionRevision"], policyRevision=before["policyRevision"], decision="OK")
        item, = (p for p in api.get(base + "/photos").json()["items"] if p["name"] == "pages.tif")
        api.post(base + "/photos/exclude", json={"ids": [item["id"]]}).raise_for_status()
        assert api.get(base).json()["activeModelId"] == model
    path, = app.state.project_dir.glob(f"*-{pid}/v2/catalog.sqlite")
    if pending:
        directory = path.parent / "inspections" / jid
        with inspection.connection(directory) as db:
            db.execute("drop index if exists invalidated_model_ids")
            saved_result = db.execute("select result from photos").fetchone()[0]
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("drop index if exists photo_input_issues")
        db.execute("drop index if exists model_input_issues")
    original_input._header_issue.cache_clear()
    designation.migrate_all(app)
    designation.migrate_all(app)
    project = api.get(base).json()
    assert not api.get(base + "/photos/counts").json().get("inputIssues")
    assert project["activeModelId"] is None
    assert project["blockedModelIds"] == [model]
    assert not project.get("validationPolicy")
    home = next(item for item in api.get("/api/v2/home").json()["items"] if item["projectId"] == pid)
    assert home["nextAction"] == ("review_inspection" if pending else "retrain_model")
    assert api.get(base + "/designations").json()["items"][0]["modelId"] == model
    status = api.get(base + "/operations-status").json()
    assert status["activeModelId"] is None and "다시 학습" in status["designationRemoval"]
    record, = api.get(base + "/models").json()["items"]
    assert record["inputFormatBlocked"] and not record["warmStart"] and not record["canReevaluate"]
    saved = api.get(root + "/results").json()
    assert saved["inputFormatBlocked"] and saved["manifestDigest"] == result["manifestDigest"]
    assert saved["evaluationFacts"] == result["evaluationFacts"]
    assert api.get(root + f"/evidence/photos/{item['id']}/thumbnail").status_code == 422
    for method, url, options in (
        ("get", root + "/designation-preview", {}),
        ("put", root + "/active", {"json": {"reason": "다시 지정 시도"}}),
        ("get", root + "/package", {}),
        ("post", root + "/evaluations", {}),
        ("get", root + "/evaluation-charts", {}),
        ("post", root + "/predict", {"files": {"file": ("new.png", png())}}),
        ("post", root + "/inspections/upload", {"files": {"files": ("new.png", png())}}),
        ("post", base + "/training/preflight", {"json": {"speed": "fast", "advanced": {"warmStart": model}}}),
    ):
        response = api.request(method, url, **options)
        assert response.status_code == 409 and response.json()["code"] == "legacy_model_inputs", (url, response.text[:120])
    # Removing the source protects future training, but can never repair this model's evidence.
    replacement = train(api, pid)["modelId"]
    api.put(f"{base}/models/{replacement}/active", json={"reason": "보완 자료로 다시 학습"}).raise_for_status()
    assert api.get(base).json()["activeModelId"] == replacement
    assert api.get(root + "/designation-preview").json()["code"] == "legacy_model_inputs"
    assert not api.get(base + "/operations-status").json().get("designationRemoval")

    if not pending:
        return
    status = api.get(run).json()
    assert status["needsReviewCount"] == status["modelInputReviewCount"] == status["reviewCount"] == 1
    assert status["heldGoodReviewCount"] == 0 and status["policyRevision"] != stale["policyRevision"]
    row, = api.get(run + "/photos").json()["items"]
    assert row["needsReview"] and row["reasonCode"] == "legacy_model_inputs"
    assert "원본" in row["reasonMessage"] and not row.get("processingError")
    assert not row.get("prediction") and row.get("confidence") is None and row.get("defectScore") is None
    assert not row.get("evidenceHash") and not row["regionDecisions"]
    assert api.get(row["previewUrl"]).status_code == 200
    assert not row.get("boxes") and api.get(overlay).content == api.get(row["previewUrl"]).content
    html, _, sheets = report_files(api, api.post(run + "/reports"))
    assert "모델 사용 중지 · 원본 재검 필요" in sheets
    assert "manual.png" in html
    assert api.post(target, json=stale).json()["code"] == "policy_changed"
    assert api.post(target, json={"decision": "OK"}).json()["code"] == "revision_required"
    look(api, run, row["id"])
    committed = api.post(target, json={**stale, "policyRevision": status["policyRevision"]}).json()
    assert committed["decision"] == "OK" and not committed["needsReview"]
    assert committed["reason"] == "legacy_model_inputs" and committed["reasonCode"] == "legacy_model_reviewed"
    assert "작업자가 확정" in committed["reasonMessage"]
    csv_bytes = b"".join(inspection.csv_chunks(directory))
    saved, = csv.DictReader(io.StringIO(csv_bytes.decode("utf-8-sig")))
    assert "작업자가 확정" in saved["사유"] and "확인해야" not in saved["사유"]
    assert api.get(run).json()["reviewCount"] == 0
    revision = dict(revision=committed["decisionRevision"], policyRevision=status["policyRevision"])
    undone = api.delete(target, params=revision).json()
    assert undone["needsReview"] and undone["reasonCode"] == "legacy_model_inputs"
    assert api.get(run).json()["modelInputReviewCount"] == 1
    with inspection.connection(directory) as db:
        assert db.execute("select result from photos").fetchone()[0] == saved_result


@pytest.mark.parametrize("mode", ["inspection", "sorting"])
def test_old_watch_holds_only_affected_models_before_carry_or_export(tmp_path, mode):
    root = tmp_path / "inspections" / "previous"
    root.mkdir(parents=True)
    with closing(sqlite3.connect(tmp_path / "catalog.sqlite")) as db, db:
        db.execute("create table jobs(id text primary key,body text)")
        db.execute("insert into jobs values('old',?)", (json.dumps(dict(inputFormatBlocked=True)),))
    spec = dict(mode=mode, createdAt="2026-01-01", modelId="other", watch={"enabled": True})
    with inspection.connection(root) as db:
        db.execute("create table run(spec)")
        db.execute("insert into run values (?)", (json.dumps(spec),))
        db.execute("create table watch_models(seq integer primary key, last_photo, previous_spec)")
        for index, model in [(1, "other"), (5, "old")]:
            db.execute("insert into watch_models(last_photo,previous_spec) values(?,?)",
                       (index, json.dumps(dict(spec, modelId=model))))
        db.execute("create table photos(id integer primary key,name,result,decision,reviewer,reviewedAt)")
        inspection_counts.initialize(db)
        db.execute("drop index if exists invalidated_model_ids")
        for pid, decision in enumerate(("OK", None, None, "OK", "NG", "OK"), 1):
            (root / str(pid)).write_bytes(png(20 + pid))
            result = dict(prediction="OK", verdict=None if mode == "sorting" else ("NG" if pid == 3 else "OK"),
                          confidence=1, fieldAssignment={"stream": "audit"})
            db.execute("insert into photos values(?,?,?,?,null,null)",
                       (pid, f"{pid}.png", json.dumps(result), decision))
            facts = dict(fingerprint="equal", pixels=str(pid), regions=[], sourceRun=None, needsReview=False)
            inspection_evidence.write(db, pid, facts)
    history = inspection_evidence.history(root.parent / "next", "2026-02-01")
    for pid in range(1, 7):
        assert history["pixels", str(pid)][2]["fingerprint"] == ("equal" if pid in (1, 6) else None)
    inspection_counts.ensure(root)
    inspection_counts.ensure(root)
    with inspection.connection(root) as db:
        total, blocked, buckets = inspection_counts.read(db)
        assert total == 6 and blocked == (4 if mode == "sorting" else 3)
        assert sum(b["n"] for b in buckets if b["pending"]) == blocked
        assert db.execute("select decision from photos where id=4").fetchone()[0] == "OK"
        with pytest.raises(ApiV2Error) as error:
            inspection._copy_plan(db, io.StringIO(), 255)
        assert error.value.code == "needs_review"
    rows = list(csv.DictReader(io.StringIO(b"".join(inspection.csv_chunks(root)).decode("utf-8-sig"))))
    for row in rows[1:4]:
        assert "재검" in row["현재 판정"] and not row["확신도"] and "원본" in row["사유"]
    assert not rows[4]["확신도"] and rows[0]["확신도"] == rows[-1]["확신도"] == "1"


@pytest.mark.parametrize("issue", [dict(modelInputIssue=True), dict(inputIssue="unsupported_depth")],
                         ids=["model", "photo"])
def test_machine_filter_and_rank_cannot_show_a_withdrawn_prediction(server, monkeypatch, issue):
    from backend.tests.test_photo_tiles import inspected

    app, api = server
    run = inspected(api, monkeypatch, png()).rsplit("/photos/", 1)[0]
    path, = app.state.project_dir.rglob(run.rsplit("/", 1)[1] + "/run.sqlite")
    with inspection.connection(path.parent) as db:
        db.execute("UPDATE photos SET result=json_set(result,'$.verdict','NG','$.defectScore',0.9)")
        inspection_counts._hold(db, 1, None, False, **issue)
        db.execute("INSERT INTO photos(id,name,result) VALUES(2,'other.png',?)",
                   (json.dumps(dict(verdict="REVIEW", defectScore=.95)),))
    for order in ("id", "defect"):
        for current in (True, False):
            options = dict(order=order, current=current, limit=1)
            for verdict in ("OK", "NG"):
                page = api.get(run + "/photos", params=dict(options, verdict=verdict)).json()
                assert page["total"] == 0 and not page["items"]
            options["verdict"] = "REVIEW"
            page = api.get(run + "/photos", params=options).json()
            assert page["total"] == 2 and page["nextCursor"] == 1
            row, = page["items"]
            assert row["id"] == 1 and row["verdict"] == "REVIEW" and not row.get("defectScore")
            last = api.get(run + "/photos", params=dict(options, after=1)).json()
            assert last["nextCursor"] is None and [photo["id"] for photo in last["items"]] == [2]


@pytest.mark.parametrize("task", ["classification", "anomaly", "detection", "segmentation"])
def test_held_inputs_follow_the_sealed_sources_and_warm_start_chain(tmp_path, task):
    project = dict(project_dir=str(tmp_path), task=task)
    store.init_project(project)
    state = store.read_state(project)
    jobs = state["jobs"]

    def record(name, data, parent=None, hashes=()):
        sha = model_manifests.digest_bytes(data)
        obj = model_manifests.object_path(project, sha)
        obj.parent.mkdir(parents=True, exist_ok=True)
        obj.write_bytes(data)
        body = dict(state=dict(photos={"same-id": {"sha256": sha}}),
                    inheritedInputs=dict(modelId=parent, hashes=hashes))
        encoded = model_manifests.encoded(body)
        digest = model_manifests.digest_bytes(encoded)
        directory = model_manifests.directory(project, digest)
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "manifest.json").write_bytes(encoded)
        jobs[name] = dict(kind="training", last_state="done", manifestDigest=digest)
        return sha

    record("clean", png())
    record("grandchild", png(), parent="child")
    record("child", png(), parent="affected")
    bad = record("affected", photo("TIFF", True))
    record("copied", png(), parent="no-longer-present", hashes=[bad])
    store.write_state(project, state)
    with closing(sqlite3.connect(tmp_path / "v2" / "catalog.sqlite")) as db, db:
        db.execute("drop index if exists model_input_issues")
    assert model_kind.require_model_kind(project, "clean") == jobs["clean"]
    for model in ("affected", "grandchild", "child", "copied"):
        with pytest.raises(ApiV2Error) as refused:
            model_kind.require_model_kind(project, model)
        assert refused.value.code == "legacy_model_inputs"
        assert model_kind.require_model_kind(project, model, kind="managed")["inputFormatBlocked"] is True
