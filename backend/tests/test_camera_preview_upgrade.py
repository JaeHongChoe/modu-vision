"""Camera-preview recheck for sites that already applied the old, broader MPO hold."""

import json
import sqlite3
from contextlib import closing

import pytest

from backend.api.v2 import (
    decision_records, designation, field_evidence, inspection, inspection_counts, model_manifests,
    original_input, photo_work, store,
)
from backend.tests.photo_shown import look
from backend.tests.test_api_v2 import png, server
from backend.tests.test_api_v2_lifecycle import routes_project
from backend.tests.test_field_evidence import config
from backend.tests.test_inspection_runs import terminal
from backend.tests.test_photo_input_safety import photo
from backend.tests.test_review_upgrade import camera_jpeg


def sealed(project, jobs, model, *images, inherited=None):
    photos = {}
    for i, data in enumerate(images):
        sha = model_manifests.digest_bytes(data)
        path = model_manifests.object_path(project, sha)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        photos[str(i)] = {"sha256": sha}
    body = model_manifests.encoded(dict(state=dict(photos=photos), inheritedInputs=inherited))
    digest = model_manifests.digest_bytes(body)
    folder = model_manifests.directory(project, digest)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "manifest.json").write_bytes(body)
    jobs[model] = dict(kind="training", last_state="done", manifestDigest=digest, inputFormatBlocked=True)
    return list(p["sha256"] for p in photos.values())


def previous_catalog(project):
    with closing(sqlite3.connect(store.v2_dir(project) / "catalog.sqlite")) as db, db:
        db.execute("DROP TABLE IF EXISTS repaired_preview_models")


def test_recheck_catalogue_and_sealed_parents_only_with_intact_originals(tmp_path):
    project = dict(project_dir=str(tmp_path), task="classification")
    store.init_project(project)
    state = store.read_state(project)
    preview = camera_jpeg()
    stereo = camera_jpeg(0x020002)
    for name, data in [("primary", preview), ("stereo", stereo), ("replaced", preview)]:
        entry = dict(file=name + ".jpg", label=None, added_at=1, inputIssue="multiple_frames",
                     sha256=model_manifests.digest_bytes(data) if name != "replaced" else "0" * 64)
        state["photos"][name] = entry
        store.photo_path(project, entry).write_bytes(data)
    jobs = state["jobs"]
    sealed(project, jobs, "child", png(), inherited=dict(modelId="parent"))
    hashes = sealed(project, jobs, "parent", preview, png(2))
    sealed(project, jobs, "sealed-parent", png(), inherited=dict(modelId="removed", hashes=hashes, known=True))
    sealed(project, jobs, "unknown-parent", preview, inherited=dict(modelId="removed", hashes=[], known=False))
    sealed(project, jobs, "mixed", preview, stereo)
    sealed(project, jobs, "depth", preview, photo("TIFF", True))
    sealed(project, jobs, "plain", png())
    sealed(project, jobs, "cycle", preview, inherited=dict(modelId="cycle"))
    sha, = sealed(project, jobs, "changed", camera_jpeg(0x010002))
    model_manifests.object_path(project, sha).write_bytes(preview)
    state["activeModelId"] = "parent"
    store.write_state(project, state)
    folder = photo_work.excluded_dir(project)
    folder.mkdir(exist_ok=True)
    (folder / "archived.jpg").write_bytes(preview)
    with closing(sqlite3.connect(tmp_path / "v2/catalog.sqlite")) as db, db:
        photo_work.ensure(db)
        db.execute("INSERT INTO excluded_photos VALUES ('archived',0,NULL,?)",
                   (json.dumps(state["photos"]["primary"]),))
    previous_catalog(project)
    for _ in range(2):
        designation.migrate(project)
        current = store.read_state(project)
        assert current["activeModelId"] == "parent" and not current.get("designationRemoval")
        assert {k for k, p in current["photos"].items() if p.get("inputIssue")} == {"stereo", "replaced"}
        assert {k for k, job in current["jobs"].items() if not job.get("inputFormatBlocked")} == {
            "parent", "child", "sealed-parent"}
    with closing(sqlite3.connect(tmp_path / "v2/catalog.sqlite")) as db:
        assert "inputIssue" not in json.loads(db.execute("SELECT body FROM excluded_photos").fetchone()[0])


@pytest.mark.parametrize("cause", ["photo", "model", "both", "newer", "changed", "still-blocked"])
def test_existing_hold_restores_the_actual_human_result_and_never_replays_it(server, monkeypatch, cause):
    app, api = server
    pid = api.post("/api/v2/projects", json=dict(name="갱신 확인", variant="goodbad", normalLabel="OK")).json()["id"]
    base = f"/api/v2/projects/{pid}"
    for label in ("OK", "NG"):
        api.post(base + "/labels", json={"name": label}).raise_for_status()
    project = routes_project(next(app.state.project_dir.glob(f"*-{pid}")))
    preview = camera_jpeg()
    image = ("plain.png", png(7)) if cause == "model" else ("camera.jpg", preview)
    with monkeypatch.context() as trained:
        trained.setattr(inspection.routes, "_model", lambda *args, **kwargs: None)
        trained.setattr(inspection.routes, "_predict", lambda *a, **kw: dict(
            prediction="OK", confidence=1, verdict="REVIEW", reason="pass_candidate_held"))
        jid = api.post(base + "/models/test/inspections/upload", files={"files": image}).json()["id"]
        run = base + "/inspections/" + jid
        before = terminal(api, run)
        item, = api.get(run + "/photos").json()["items"]
        target = run + "/photos/1/decision"
        look(api, run, 1)
        accepted = api.post(target, json=dict(revision=item["decisionRevision"],
                            policyRevision=before["policyRevision"], decision="OK")).json()
        assert accepted.get("decision") == "OK"
    directory = store.v2_dir(project)
    root = directory / "inspections" / jid
    did = jid + "-1"
    cfg = config(model="test")
    with decision_records.connection(directory) as db:
        row = json.loads(db.execute("SELECT body FROM mes.decisions WHERE id=?", (did,)).fetchone()[0])
        row["fieldAssignment"] = field_evidence.assign(db, cfg, row["photoHash"], "part", jid, None,
                                                       False, True, photo_score=.99)
        decision_records.save(db, row)
        assert field_evidence.read(db, cfg["key"])["confirmedGood"] == 1
    if cause in ("model", "both", "still-blocked"):
        with store.transaction(project) as state:
            source = camera_jpeg(0x020002) if cause == "still-blocked" else preview
            sealed(project, state["jobs"], "test", source)
    with inspection.connection(root) as db:
        db.execute("DROP INDEX invalidated_input_ids")
        db.execute("DROP INDEX invalidated_model_ids")
        original = db.execute("SELECT result FROM photos").fetchone()[0]
        first_decisions = list(db.execute("SELECT * FROM decisions"))
    with monkeypatch.context() as old:
        old.setattr(original_input, "representation_error",
                    lambda im: "multiple_frames" if im.format == "MPO" else None)
        original_input._header_issue.cache_clear()
        inspection_counts.ensure(root)
        assert api.get(run).json()["needsReviewCount"] == 1
        record, = api.get(base + "/decisions").json()["items"]
        assert record["verdict"] == "재검"
        with decision_records.connection(directory) as db:
            assert field_evidence.read(db, cfg["key"])["confirmedGood"] == 0
        if cause == "newer":
            response = api.post(target, json=dict(revision=accepted["decisionRevision"],
                                policyRevision=api.get(run).json()["policyRevision"], decision="NG",
                                closureReason="재촬영으로 확인"))
            assert response.json()["decision"] == "NG"
    if cause == "changed":
        (root / "1").write_bytes(camera_jpeg(0x010002))
    with decision_records.connection(directory) as db:
        pending = db.execute("SELECT count(*) FROM mes.outbox").fetchone()[0]
    previous_catalog(project)
    with inspection.connection(root) as db:
        db.execute("DROP TABLE IF EXISTS preview_repairs")
    original_input._header_issue.cache_clear()
    for _ in range(2):
        designation.migrate_all(app)
        inspection.recover_watches(app)
    row, = api.get(run + "/photos").json()["items"]
    record, = api.get(base + "/decisions").json()["items"]
    if cause in ("changed", "still-blocked"):
        assert row["needsReview"] and not row.get("decision") and record["verdict"] == "재검"
        assert row["reasonCode"] == ("legacy_model_inputs" if cause == "still-blocked" else "multiple_frames")
        return
    assert not row["needsReview"] and row["decision"] == ("NG" if cause == "newer" else "OK")
    assert row["prediction"] == "OK" and row["confidence"] == 1
    assert record["verdict"] == ("불합격" if cause == "newer" else "합격")
    assert record["humanVerdict"] == row["decision"]
    assert len(record["overrideHistory"]) == (2 if cause == "newer" else 1)
    assert api.get(base + "/review").json()["items"] == []
    assert api.get(run).json()["counts"] == {row["decision"]: 1}
    with inspection.connection(root) as db:
        assert db.execute("SELECT result FROM photos").fetchone()[0] == original
        if cause != "newer":
            assert list(db.execute("SELECT * FROM decisions")) == first_decisions
    with decision_records.connection(directory) as db:
        assert db.execute("SELECT count(*) FROM mes.outbox").fetchone()[0] == pending
        assert field_evidence.read(db, cfg["key"])["confirmedGood"] == (0 if cause == "newer" else 1)
        if cause != "newer":
            assert db.execute("SELECT human FROM mes.trend_facts WHERE id=?", (did,)).fetchone()[0] == "OK"


def test_previously_retired_designation_is_explained_without_reviving_approvals(server):
    app, api = server
    pid = api.post("/api/v2/projects", json=dict(name="운영 해제 이력", variant="goodbad", normalLabel="OK")).json()["id"]
    project = routes_project(next(app.state.project_dir.glob(f"*-{pid}")))
    with store.transaction(project) as state:
        sealed(project, state["jobs"], "prior", camera_jpeg())
        state.update(activeModelId=None, designationRemoval=dict(modelId="prior", reason=designation.INPUT_REMOVAL))
    previous_catalog(project)
    designation.migrate(project)
    state = store.read_state(project)
    assert not state["jobs"]["prior"].get("inputFormatBlocked")
    assert state["designationRemoval"]["reason"] == designation.INPUT_REMOVAL
    assert not state.get("activeModelId") and not state.get("autoPassException")
    status = api.get(f"/api/v2/projects/{pid}/operations-status").json()
    assert "다시 지정" in status["designationRemoval"] and "다시 학습" not in status["designationRemoval"]
