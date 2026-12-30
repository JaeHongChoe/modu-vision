import hashlib
import json
import threading

import pytest

from backend.api.routes_project import _load_project_unfenced
from backend.api.v2 import decision_records, inspection, photo_history, store
from backend.tests.test_api_v2 import create, png, server, wait
from backend.tests.test_operating_model import stand_in_weights


def test_proposal_dedup_and_holdout_refusals(server):
    app, api = server
    pid = create(api)
    project = _load_project_unfenced(next(app.state.project_dir.glob("*-"+pid)))
    root = inspection.home(project)/("a"*32)
    root.mkdir(parents=True)
    data = png()
    digest = hashlib.sha256(data).hexdigest()
    (root/"1").write_bytes(data)
    did = root.name+"-1"
    with inspection.connection(root) as db:
        db.execute("create table photos(id integer primary key,name text,result text,decision text,reviewer text,reviewedAt text)")
        db.execute("insert into photos values(1,'photo.png',?,null,null,null)", (json.dumps({"verdict":"NG"}),))
    with decision_records.connection(store.v2_dir(project)) as db:
        decision_records.save(db,dict(decisionId=did,time="2026-01-01",source="run",name="photo.png",photoHash=digest))
    base = f"/api/v2/projects/{pid}/field"
    assert api.post(base+"/candidates",json={"decisionId":did}).status_code == 409
    missing = api.post(base + "/holdout", json={"decisionIds": [did]})
    assert missing.status_code == 409 and missing.json()["code"] == "invalid_holdout"
    assert "사람의 합격·불합격 판정" in missing.json()["message"]
    assert "겹치" not in missing.json()["message"]
    assert missing.json()["details"] == {"staleDecisionId": did}
    with inspection.connection(root) as db:
        db.execute("update photos set decision='NG',reviewer='operator',reviewedAt='2026-01-02'")
    item = api.post(base+"/candidates",json={"decisionId":did})
    assert item.is_success, item.text
    assert api.post(base+"/candidates",json={"decisionId":did}).json() == item.json()
    state = store.read_state(project)
    photo, = state["photos"].values()
    assert photo["pendingLabel"] == "NG" and photo["label"] is None
    assert item.json()["provenance"][0]["reviewer"] == "operator"
    overlap = api.post(base+"/holdout",json={"decisionIds":[did]})
    assert overlap.status_code == 409 and overlap.json()["code"] == "invalid_holdout"
    assert "평가 목록 1번" in overlap.json()["message"] and "이미 프로젝트" in overlap.json()["message"]
    assert "판정이 없습니다" not in overlap.json()["message"]
    assert overlap.json()["details"] == {"staleDecisionId": did}
    summary = api.get(base).json()
    assert summary["confirmed"] == 0
    assert summary["byDecisionAgreement"] == {"NG": {"agree": 1, "disagree": 0, "unknown": 0}}
    assert item.json()["pendingReview"] is True
    queue = f"/api/v2/projects/{pid}/photos?label=&fieldPending=true"
    assert len(api.get(queue).json()["items"]) == 1
    for assigned in ({"label": "양품", "reviewed": False}, {"label": None, "reviewed": True}):
        with store.transaction(project) as state:
            saved = state["photos"][item.json()["photoId"]]
            saved.update(**assigned, pendingLabel=None, labelSource="manual")
        again = api.post(base + "/candidates", json={"decisionId": did}).json()
        assert again == {**item.json(), "pendingReview": False}
        assert api.get(queue).json()["items"] == []
        photo, = store.read_state(project)["photos"].values()
        assert photo["label"] == assigned["label"] and photo["reviewed"] == assigned["reviewed"]
        assert photo["labelSource"] == "manual" and photo["pendingLabel"] is None


@pytest.mark.parametrize("failure", ["engine_error", "closure_only"])
def test_disposition_after_failure_is_not_a_label_or_ground_truth(server, failure):
    app, api = server
    pid = create(api)
    project = _load_project_unfenced(next(app.state.project_dir.glob("*-" + pid)))
    root = inspection.home(project) / ("f" * 32)
    root.mkdir(parents=True)
    data = png()
    (root / "1").write_bytes(data)
    did = root.name + "-1"
    result = {"verdict": "REVIEW"}
    if failure == "engine_error":
        result["processingError"] = failure
    with inspection.connection(root) as db:
        db.execute("create table photos(id integer primary key,name text,result text,decision text,reviewer text,reviewedAt text)")
        db.execute("insert into photos values(1,'part.png',?,'NG','operator','2026-01-02')",
                   (json.dumps(result),))
    history = [{"closureReason": "다시 촬영합니다."}] if failure == "closure_only" else []
    with decision_records.connection(store.v2_dir(project)) as db:
        decision_records.save(db, dict(decisionId=did, time="2026-01-01", source="run", name="part.png",
                                       photoHash=hashlib.sha256(data).hexdigest(), overrideHistory=history))
    base = f"/api/v2/projects/{pid}/field"
    for flagged in (False, True):
        refusal = api.post(base + "/candidates", json={"decisionId": did, "flagged": flagged})
        assert refusal.status_code == 409 and refusal.json()["code"] == "invalid_field_candidate"
    rejected = api.post(base + "/holdout", json={"decisionIds": [did]})
    assert rejected.status_code == 409 and rejected.json()["code"] == "invalid_holdout"
    assert "처리하지 못해" in rejected.json()["message"]
    assert not store.read_state(project)["photos"]
    assert not api.get(base).json()["holdout"]


@pytest.mark.parametrize("slow", [False, True])
def test_frozen_holdout_comparison_precedes_activation(server, monkeypatch, slow):
    _exercise_comparison(server, monkeypatch, slow, held=False)


def test_a_miss_routed_to_review_still_requires_a_designation_reason(server, monkeypatch):
    _exercise_comparison(server, monkeypatch, False, held=True)


def test_holdout_image_requires_a_frozen_record_and_its_unchanged_pixels(server):
    import io
    from PIL import Image

    app, api = server
    pid = create(api)
    project = _load_project_unfenced(next(app.state.project_dir.glob("*-" + pid)))
    run = "b" * 32
    did = run + "-1"
    base = f"/api/v2/projects/{pid}/field/holdout/"
    path = base + did + "/image"
    folder = store.v2_dir(project) / "field-holdout"
    folder.mkdir()
    data = png(99)
    digest = hashlib.sha256(data).hexdigest()
    original = folder / digest
    original.write_bytes(data)
    assert api.get(path).status_code == 404
    with store.transaction(project) as state:
        state["fieldHoldout"] = {digest: dict(decisionId=did, name="held.png", decision="NG", trial=True, sorting=False)}
    assert api.get(base + run + "-2/image").status_code == 404
    assert api.get(base + digest + "/image").status_code == 404
    # The inspection working copy is independent of the sealed evaluation.
    source = inspection.home(project) / run / "1"
    source.parent.mkdir(parents=True)
    source.write_bytes(png(23))
    result = api.get(path)
    assert result.status_code == 200
    assert result.headers["content-type"] == "image/png"
    assert "no-store" in result.headers["cache-control"]
    with Image.open(io.BytesIO(data)) as expected, Image.open(io.BytesIO(result.content)) as actual:
        assert actual.size == expected.size
        assert actual.convert("RGB").tobytes() == expected.convert("RGB").tobytes()
    original.write_bytes(source.read_bytes())
    altered = api.get(path)
    assert altered.status_code == 409 and altered.json()["code"] == "original_changed"
    original.unlink()
    assert api.get(path).status_code == 409
    source.write_bytes(data)
    original.symlink_to(source)
    assert api.get(path).status_code == 409


def _exercise_comparison(server, monkeypatch, slow, held):
    from datetime import datetime, timezone
    from backend.api.v2 import routes
    app, api = server
    pid = create(api)
    project = _load_project_unfenced(next(app.state.project_dir.glob("*-"+pid)))
    root = inspection.home(project)/("b"*32)
    root.mkdir(parents=True)
    data = png(99)
    (root/"1").write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    did = root.name+"-1"
    with inspection.connection(root) as db:
        db.execute("create table photos(id integer primary key,name text,result text,decision text,reviewer text,reviewedAt text)")
        db.execute("insert into photos values(1,'held.png',?,'NG','reviewer','2026-01-02')",(json.dumps({"verdict":"REVIEW"}),))
    with decision_records.connection(store.v2_dir(project)) as db:
        decision_records.save(db,dict(decisionId=did,time=datetime.now(timezone.utc).isoformat(),source="run",name="held.png",photoHash=digest))
    base = f"/api/v2/projects/{pid}"
    with store.transaction(project) as state:
        from backend.api.v2 import model_manifests
        store.add_job(state,"active","training",last_state="done", manifestDigest=model_manifests.freeze(project, state, {}))
        state["activeModelId"]="active"
    assert api.get(base + "/field").json().get("holdout") is None
    assert api.post(base+"/field/holdout",json={"decisionIds":[did]}).json() == {"count":1}
    frozen = api.get(base + "/field").json()["holdout"]
    assert frozen["count"] == 1 and frozen["trial"] == 0 and frozen["unverified"] == 0
    assert frozen["frozenAt"] == store.read_state(project)["fieldFrozenAt"]
    assert frozen["byDecision"] == {"NG": 1}
    assert api.post(base+"/field/candidates",json={"decisionId":did}).status_code == 409
    assert api.post(base+"/imports",files={"files":("copy.png",data)}).status_code == 409
    with store.transaction(project) as state:
        digest = model_manifests.freeze(project, state, {})
        store.add_job(state,"candidate","training",usedFieldCandidates=True,last_state="done", manifestDigest=digest)
    monkeypatch.setattr(routes, "_model", lambda *args, **kwargs: {})
    stand_in_weights(project, "candidate")
    release = threading.Event()
    if slow:
        from backend.api.v2 import evaluation_jobs
        monkeypatch.setattr(evaluation_jobs, "WAIT_SECONDS", .05)
    def predict(request, project, mid, image, name, **kwargs):
        if slow:
            assert release.wait(5)
        assert image == data
        return {"verdict":"OK" if mid == "active" else "NG"}
    monkeypatch.setattr(routes,"_predict",predict)
    assert api.put(base+"/models/candidate/active").status_code == 409
    report = api.post(base+"/field/compare/candidate")
    if slow:
        try:
            assert report.status_code == 202
            with store.transaction(project) as live:
                live["variant"] = "edited during field inference"
        finally:
            release.set()
        result = wait(api,pid,report.json()["id"])["result"]
    else:
        assert report.status_code == 200
        result = report.json()
    assert result["correct"] == {"active":0,"candidate":1}, result
    assert result["items"][0]["name"] == "held.png"
    assert result["items"][0]["modelVerdicts"] == {"active": "OK", "candidate": "NG"}
    assert result["facts"]["active"]["missed"] == 1
    assert result["facts"]["candidate"]["missed"] == 0
    assert result["facts"]["candidate"]["overcalls"] is None
    counts = result["facts"]["candidate"]
    if not held and not slow:
        # A recorded score is not evidence that the required original is still available.
        original = store.v2_dir(project) / "field-holdout" / hashlib.sha256(data).hexdigest()
        original.write_bytes(png(23))
        broken = api.get(base + "/field").json()["holdout"]
        assert broken["unavailable"] == 1
        compare = api.post(base + "/field/compare/candidate")
        assert compare.status_code == 409 and compare.json()["code"] == "original_changed"
        preview = api.get(base + "/models/candidate/designation-preview").json()
        assert preview["fieldComparisonRequired"] and preview["candidateField"] is None
        blocked = api.put(base + "/models/candidate/active", json={"reason": "현장 비교 확인"})
        assert blocked.status_code == 409 and blocked.json()["code"] == "field_comparison_required"
        assert store.read_state(project)["activeModelId"] == "active"
        original.write_bytes(data)
        assert api.get(base + "/field").json()["holdout"]["unavailable"] == 0
        restored = api.post(base + "/field/compare/candidate")
        assert restored.status_code == 200 and restored.json() == result
    if held:
        # Re-run a record from the previous format. Both models defer to a person,
        # but the candidate would have passed the defect without the safety hold.
        with store.transaction(project) as state:
            state["fieldComparisons"]["candidate"].pop("facts")
        monkeypatch.setattr(routes, "_predict", lambda *args, **kwargs:
                            dict(verdict="REVIEW", heldModelGood=args[2] == "candidate"))
        second = api.post(base + "/field/compare/candidate")
        checked = wait(api, pid, second.json()["id"])["result"] if second.status_code == 202 else second.json()
        assert checked["correct"] == {"active": 0, "candidate": 0}
        counts = checked["facts"]["candidate"]
        assert counts["missed"] == counts["heldMissed"] == counts["review"] == counts["defects"] == 1
        assert checked["facts"]["active"]["missed"] == 0
        preview = api.get(base + "/models/candidate/designation-preview").json()
        assert preview["reasonRequired"] and preview["warning"] == "missed_defects"
        assert preview["candidateField"] == counts
    assert store.read_state(project)["activeModelId"] == "active"
    # The stand-in models carry no validation record, so the designation needs a reason.
    assert api.put(base+"/models/candidate/active").json()["code"] == "reason_required"
    designated = api.put(base+"/models/candidate/active", json={"reason": "현장 비교 확인"}).json()
    assert designated["activeModelId"] == "candidate" and designated["entry"]["previousModelId"] == "active"
    assert designated["entry"]["candidateField"] == counts


def test_reviewed_decisions_filter_before_paging_and_order_by_last_review(server):
    app, api = server
    pid = create(api)
    project = _load_project_unfenced(next(app.state.project_dir.glob("*-" + pid)))
    def put(db, key, *, history=(), source="run"):
        row = dict(decisionId=key, time="2026-01-01T00:00:00+00:00", source=source, name=key + ".png",
                   modelId="m", modelVersion=None, modelDisplayName="검사", project=pid, policy=None,
                   policyVersion=None, photoHash=key, verdict="합격", reasons=[], regions=[], overrideHistory=history)
        decision_records.save(db, row)

    early = dict(decision="OK", at="2026-01-01T00:00:02+00:00")
    late = dict(decision="NG", at="2026-01-01T00:00:03+00:00")
    with decision_records.connection(store.v2_dir(project)) as db:
        for i in range(50):
            put(db, f"alone-{i}")
        put(db, "b", history=[early, late])
        put(db, "c", history=[early], source="watch")
        put(db, "a", history=[late])
        put(db, "undone", history=[late, dict(decision=None)])
        put(db, "line", history=[late], source="api")
    path = f"/api/v2/projects/{pid}/decisions"
    with store.transaction(project) as state:
        state["fieldHoldout"] = {"a": {"decisionId": "other-run"}}
        state["frozenTrainingSplits"] = {"b": "train"}
    page = api.get(path, params=dict(reviewedOnly=True, limit=2)).json()
    assert [row["decisionId"] for row in page["items"]] == ["b", "a"]
    assert page["nextCursor"] == "a"
    assert [row["reservedHoldout"] for row in page["items"]] == [False, True]
    assert [row["reservedTraining"] for row in page["items"]] == [True, False]
    last = api.get(path, params=dict(reviewedOnly=True, limit=2, after=page["nextCursor"])).json()
    assert [row["decisionId"] for row in last["items"]] == ["c"]
    assert last["items"][0]["reservedTraining"] is False
    assert last["nextCursor"] is None
    assert len(api.get(path).json()["items"]) == 55


def test_only_pending_proposals_fill_the_review_pages(server):
    app, api = server
    pid = create(api)
    project = _load_project_unfenced(next(app.state.project_dir.glob("*-" + pid)))
    base = f"/api/v2/projects/{pid}"
    uploaded = api.post(base + "/imports", files=[("files", (f"{i}.png", png(90 + i))) for i in range(19)])
    assert uploaded.is_success, uploaded.text
    photos = api.get(base + "/photos?label=").json()["items"]
    assert len(photos) == 19
    with store.transaction(project) as state:
        for row in photos[-3:]:
            state["photos"][row["id"]].update(pendingLabel="NG", labelSource="field")
        state["photos"][photos[-3]["id"]]["reviewed"] = True
    url = base + "/photos?label=&fieldPending=true&limit=1"
    first = api.get(url).json()
    assert [p["id"] for p in first["items"]] == [photos[-2]["id"]]
    assert first["nextCursor"]
    last = api.get(url, params=dict(cursor=first["nextCursor"], label="", fieldPending=True, limit=1)).json()
    assert [p["id"] for p in last["items"]] == [photos[-1]["id"]]
    assert last["nextCursor"] is None
    # A deep link can name a proposal outside the first page. It cannot broaden
    # any other filter or return a different photo in place of a missing one.
    linked = api.get(url, params=dict(photoId=photos[-1]["id"], label="", fieldPending=True, limit=1)).json()
    assert [p["id"] for p in linked["items"]] == [photos[-1]["id"]]
    assert linked["nextCursor"] is None and linked["counts"]["total"] == 19
    for target in (photos[0]["id"], "p_" + "0" * 32):
        assert api.get(base + "/photos", params=dict(photoId=target, fieldPending=True)).json()["items"] == []
    assert api.get(base + "/photos", params={"photoId": ""}).status_code == 422


SAID_AT = "2026-01-02T00:00:00+00:00"   # with its offset, as every version writes a time


def said_good(pid):
    """The history of a person's pass as every version writes it: without one nobody signed the pass, and it is held."""
    return [dict(event="decision", pid=pid, revision=1, actor="operator", at=SAID_AT,
                 decision="OK", previous=None)]


def test_proposals_and_holdouts_are_bound_to_the_displayed_review(server):
    app, api = server
    pid = create(api)
    project = _load_project_unfenced(next(app.state.project_dir.glob("*-" + pid)))
    root = inspection.home(project) / ("e" * 32)
    root.mkdir(parents=True)
    base = f"/api/v2/projects/{pid}/field"
    acted = "insert into decisions(pid,revision,event,previous,decision,actor,at) values(?,?,'decision',?,?,'operator',?)"
    first, second = (root.name + "-" + str(i) for i in (1, 2))
    with inspection.connection(root) as db, decision_records.connection(store.v2_dir(project)) as ledger:
        db.execute("create table photos(id integer primary key,name text,result text,decision text,reviewer text,reviewedAt text)")
        # A whole inspection: the passes of one that cannot be read are held.
        db.execute(photo_history.HISTORY)
        db.execute("create table run(spec text)")
        db.execute("insert into run values(?)", (json.dumps(dict(mode="inspection", createdAt="2026-01-01", modelId="model")),))
        for i, did in enumerate((first, second), 1):
            data = png(90 + i)
            (root / str(i)).write_bytes(data)
            db.execute("insert into photos values(?, ?, ?, 'OK','operator','2026-01-02')",
                       (i, f"{i}.png", json.dumps({"verdict": "REVIEW"})))
            db.execute(acted, (i, 1, None, "OK", SAID_AT))
            decision_records.save(ledger, dict(decisionId=did, time="2026-01-01", source="run", name=f"{i}.png",
                                               photoHash=hashlib.sha256(data).hexdigest(), verdict="합격", humanVerdict="OK",
                                               overrideHistory=said_good(i)))
    with store.transaction(project) as state:   # a project without any model has lost its settings: no pass of it is one
        store.add_job(state, "model", "training", last_state="done")
    body = {"decisionId": first, "decisionRevision": 1}
    proposed = api.post(base + "/candidates", json=body).json()
    assert proposed["proposedLabel"] == "OK"
    assert api.post(base + "/candidates", json=body).json() == proposed
    with inspection.connection(root) as db:
        db.execute("update photos set decision='NG', reviewedAt='2026-01-03'")
        for i in (1, 2):
            db.execute(acted, (i, 3, "OK", "NG", "2026-01-03"))
    stale = api.post(base + "/candidates", json=body)
    assert stale.status_code == 409 and stale.json()["code"] == "revision_conflict"
    frozen = {"decisionIds": [second], "decisionRevisions": {second: 1}}
    conflict = api.post(base + "/holdout", json=frozen)
    assert conflict.status_code == 409 and conflict.json()["code"] == "revision_conflict"
    assert conflict.json()["details"]["staleDecisionId"] == second
    assert not store.read_state(project).get("fieldHoldout")
    assert api.post(base + "/holdout", json=dict(frozen, decisionRevisions={})).status_code == 409
    assert api.post(base + "/holdout", json=dict(frozen, decisionRevisions={second: 3})).json() == {"count": 1}
    again = api.post(base + "/candidates", json=dict(body, decisionRevision=3)).json()
    assert again["proposedLabel"] == "NG" and len(again["provenance"]) == 2
    photo = store.read_state(project)["photos"][again["photoId"]]
    assert photo["pendingLabel"] == "NG" and photo["revision"] == 1
    old = api.patch(f"/api/v2/projects/{pid}/photos/" + again["photoId"], json={"label": "양품", "revision": 0})
    assert old.status_code == 409 and old.json()["code"] == "revision_conflict"


def test_trial_proposals_keep_their_origin_and_compare_before_a_pass_hold(server):
    app, api = server
    pid = create(api)
    project = _load_project_unfenced(next(app.state.project_dir.glob("*-" + pid)))
    root = inspection.home(project) / ("c" * 32)
    root.mkdir(parents=True)
    data = png()
    digest = hashlib.sha256(data).hexdigest()
    (root / "1").write_bytes(data)
    did = root.name + "-1"
    base = f"/api/v2/projects/{pid}"
    with inspection.connection(root) as db:
        db.execute("create table photos(id integer primary key,name text,result text,decision text,reviewer text,reviewedAt text)")
        db.execute("insert into photos values(1,'trial.png',?,'OK','operator','2026-01-02')",
                   (json.dumps({"verdict": "REVIEW", "heldModelGood": True}),))
        db.execute("create table run(spec text)")
        db.execute("insert into run values(?)", (json.dumps(dict(mode="inspection", trial=True, classes=["NG", "OK"])),))
    with decision_records.connection(store.v2_dir(project)) as db:
        decision_records.save(db, dict(decisionId=did, time="2026-01-01", source="run", name="trial.png",
                                       photoHash=digest, trial=True, modelVerdict="REVIEW", modelWouldPass=True,
                                       verdict="합격", humanVerdict="OK", overrideHistory=said_good(1)))
    body = {"decisionId": did}
    sent = api.post(base + "/field/candidates", json=body).json()
    event, = sent["provenance"]
    assert event["trial"] is True and event["modelDecision"] == "OK"
    assert api.post(base + "/field/candidates", json=body).json() == sent
    assert api.get(base + "/photos?label=&fieldPending=true").json()["items"][0]["pendingTrial"] is True
    # Records written before the origin was stored on the proposal still use the inspection ledger.
    with store.transaction(project) as state:
        old = state["fieldCandidates"][digest]["events"][0]
        old.pop("trial")
        old.pop("sorting", None)
        old["modelDecision"] = "REVIEW"
    assert api.get(base + "/photos?label=&fieldPending=true").json()["items"][0]["pendingTrial"] is True
    summary = api.get(base + "/field").json()
    assert summary["byDecision"] == {} and summary["confirmed"] == 0
    assert summary["trial"]["byDecisionAgreement"] == {"OK": {"agree": 1, "disagree": 0, "unknown": 0}}
    # A new human verdict supersedes the displayed proposal.
    with inspection.connection(root) as db:
        db.execute("update photos set decision='NG', reviewedAt='2026-01-03'")
    changed = api.post(base + "/field/candidates", json=body).json()
    assert len(changed["provenance"]) == 2
    new = api.get(base + "/photos?label=&fieldPending=true").json()["items"][0]
    assert new["revision"] == 1 and new["pendingLabel"] == "NG"
    assert api.get(base + "/field").json()["trial"]["byAgreement"] == {"disagree": 1}
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("delete from mes.decisions")
    with store.transaction(project) as state:
        state["fieldCandidates"][digest]["events"][-1].pop("trial")
    unverified = api.get(base + "/field").json()
    assert unverified["byDecision"] == {} and unverified["unverifiedCount"] == 1


def test_category_named_like_a_verdict_is_never_pass_fail_evidence(server):
    app, api = server
    pid = create(api)
    project = _load_project_unfenced(next(app.state.project_dir.glob("*-" + pid)))
    root = inspection.home(project) / ("d" * 32)
    root.mkdir(parents=True)
    data = png()
    digest = hashlib.sha256(data).hexdigest()
    (root / "1").write_bytes(data)
    did = root.name + "-1"
    base = f"/api/v2/projects/{pid}"
    with inspection.connection(root) as db:
        db.execute("create table photos(id integer primary key,name text,result text,decision text,reviewer text,reviewedAt text)")
        db.execute("insert into photos values(1,'kind.png',?,'NG','operator','2026-01-02')",
                   (json.dumps({"prediction": "NG", "verdict": None}),))
    with decision_records.connection(store.v2_dir(project)) as db:
        decision_records.save(db, dict(decisionId=did, time="2026-01-01", source="run", name="kind.png",
                                       photoHash=digest, sorting=True, prediction="NG"))
    refusal = api.post(base + "/field/holdout", json={"decisionIds": [did]})
    assert refusal.status_code == 409 and refusal.json()["code"] == "invalid_holdout"
    proposal = api.post(base + "/field/candidates", json={"decisionId": did})
    assert proposal.status_code == 409 and proposal.json()["code"] == "human_review_required"
    sent = api.post(base + "/field/candidates", json={"decisionId": did, "flagged": True}).json()
    assert sent["provenance"][0]["sorting"] is True
    assert api.get(base + "/photos?fieldPending=true").json()["items"][0]["pendingSorting"] is True
    assert api.get(base + "/field").json()["byDecisionAgreement"] == {
        "분류 · NG": {"agree": 1, "disagree": 0, "unknown": 0}
    }


def test_ten_confirmed_trials_do_not_trigger_field_retraining(server):
    app, api = server
    pid = create(api)
    project = _load_project_unfenced(next(app.state.project_dir.glob("*-" + pid)))
    base = f"/api/v2/projects/{pid}"
    uploaded = api.post(base + "/imports", files=[("files", (f"{i}.png", png(90 + i))) for i in range(19)])
    assert uploaded.is_success, uploaded.text
    with store.transaction(project) as state:
        candidates = state["fieldCandidates"] = {}
        for index, (key, photo) in enumerate(state["photos"].items()):
            photo.update(reviewed=True, reviewedBy="operator", reviewedAt=5)
            event = dict(trial=index < 10, sorting=False, decision="NG", reviewer="operator",
                         decisionId=f"run-{index}", modelDecision="NG" if index else None)
            candidates[photo["sha256"]] = dict(photoId=key, events=[event], sentAt=4)
    result = api.get(base + "/field").json()
    assert result["trial"]["confirmed"] == 10
    assert result["trial"]["byAgreement"] == {"agree": 9, "unknown": 1}
    assert result["confirmed"] == 9 and not result["suggestRetraining"]
    assert result["reasons"] == [] and result["byDecision"] == {"NG": 9}
    with store.transaction(project) as state:
        item = next(c for c in state["fieldCandidates"].values() if c["events"][-1]["trial"])
        item["events"].append({**item["events"][-1], "trial": False, "sentAt": 6})
    result = api.get(base + "/field").json()
    assert result["confirmed"] == 10 and result["suggestRetraining"]
    assert result["trial"]["confirmed"] == 9


def test_field_comparison_marks_missing_defect_evidence_unavailable():
    from backend.api.v2 import field_learning
    assert field_learning._at_threshold({"verdict": "REVIEW", "processingError": "unreadable"}) is None
    assert field_learning._at_threshold({"verdict": "REVIEW", "verdictAtThreshold": "OK"}) == "OK"
    assert field_learning._at_threshold({"verdict": "REVIEW", "reason": "unverified_empty_detection"}) == "OK"
    assert field_learning._at_threshold({"verdict": "REVIEW", "heldModelGood": False}) == "REVIEW"
    rows = [
        dict(truth="NG", trial=True, modelVerdicts={"m": None}, predictions={"m": None}),
        dict(truth="OK", trial=False, modelVerdicts={"m": "NG"}, predictions={"m": "NG"}),
    ]
    facts = field_learning.assessment(rows, "m")
    assert facts == dict(total=2, trial=1, defects=0, missed=None, heldMissed=0, goods=1,
                         overcalls=1, review=0, unavailable=1)
