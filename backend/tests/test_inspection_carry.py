import copy
import pytest
from backend.tests.model_fixture import write_model
from backend.tests.photo_shown import look
from backend.tests.test_api_v2 import server
from backend.api.v2.inspection_evidence import inherit


@pytest.fixture(autouse=True)
def operating_model(monkeypatch):
    """These runs stand in model ids without a training: treat each as the operating model, not a trial."""
    from backend.api.v2 import inspection
    monkeypatch.setattr(inspection, "is_trial", lambda *args: False)


def facts(photo="whole", regions=("region",)):
    return dict(fingerprint=photo, regions=[dict(evidenceHash=key, decision=None, sourceRun=None) for key in regions],
                sourceRun=None, needsReview=False, blockOnUndo=False)


@pytest.mark.parametrize("decision", ["OK", "NG"])
def test_identical_photo_carries_with_original_source(decision):
    old = facts()
    old.update(sourceRun="first")
    new = facts()
    assert inherit(new, (old, decision), "second") == decision
    assert new["sourceRun"] == "first" and not new["needsReview"]


@pytest.mark.parametrize("source", ["run", "photo", "region"])
def test_carried_pass_is_held_when_a_source_disappears_during_inspection(source):
    old = facts()
    old.update(sourceRun="deleted" if source == "photo" else "earlier")
    old["regions"][0].update(decision="dismiss", sourceRun="deleted" if source == "region" else "earlier")
    archives = {"deleted": {"deletedAt": "2026-01-01"}, "earlier": {"at": "2025-12-31"}}
    new = facts()
    assert inherit(new, (old, "OK"), "deleted" if source == "run" else "copy", archives=archives) is None
    assert new["needsReview"] and new["blockOnUndo"]
    assert new["sourceRun"] is None and new["regions"][0]["decision"] is None
    same = facts()
    assert inherit(same, (old, "OK"), "copy", archives={"deleted": {"at": "2025-12-31"}}) == "OK"
    assert same["regions"][0]["decision"] == "dismiss"


@pytest.mark.parametrize("prior_trial", [True, False])
def test_trial_and_operating_decisions_cannot_carry_a_pass_across_designation(prior_trial):
    old = dict(facts(), trial=prior_trial)
    new = dict(facts(), trial=not prior_trial)
    assert inherit(new, (old, "OK"), "prior") is None
    assert inherit(new, (old, "NG"), "prior") is None
    assert new["needsReview"]


@pytest.mark.parametrize("decision,blocked", [("OK", False), ("NG", True)])
def test_changed_photo(decision, blocked):
    new = facts("new")
    assert inherit(new, (facts(), decision), "first") is None
    assert new["needsReview"] == blocked


@pytest.mark.parametrize("regions", [(), ("changed",), ("split1", "split2"), ("merged",)])
@pytest.mark.parametrize("decision,blocked", [("confirm", True), ("dismiss", False)])
def test_changed_region(regions, decision, blocked):
    old = facts()
    old["regions"][0]["decision"] = decision
    new = facts("new", regions)
    assert inherit(new, (old, None), "first") is None
    assert new["needsReview"] == blocked
    assert all(r["decision"] is None for r in new["regions"])


def test_needs_review_names_the_earlier_human_verdict():
    changed = facts("new")
    inherit(changed, (facts(), "NG"), "first")
    assert changed["previousDecision"] == dict(sourceRun="first", decision="NG")
    # a later run with the same evidence still has no verdict of its own: it keeps naming the first one
    again = facts("new")
    assert inherit(again, (changed, None), "second") is None
    assert again["needsReview"] and again["previousDecision"] == dict(sourceRun="first", decision="NG")
    carried = facts()
    carried.update(sourceRun="origin")
    moved = facts("moved")
    inherit(moved, (carried, "NG"), "copy")
    assert moved["previousDecision"] == dict(sourceRun="origin", decision="NG")


def test_region_confirmation_is_named_and_a_plain_pass_is_not():
    old = facts()
    old["regions"][0].update(decision="confirm", sourceRun="first")
    new = facts("new", ("changed",))
    inherit(new, (old, None), "second")
    assert new["previousDecision"] == dict(sourceRun="first", decision=None)
    passed = facts("new")
    inherit(passed, (facts(), "OK"), "first")
    assert not passed["needsReview"] and "previousDecision" not in passed


def test_recheck_keeps_the_source_photo_through_copies_and_preserves_category_meaning():
    old = dict(facts(), photoId=31, sorting=True)
    old["regions"][0].update(decision="confirm")
    copied = facts()
    assert inherit(copied, (old, "NG"), "original") == "NG"
    assert copied["sourceRun"] == "original" and copied["sourcePhotoId"] == 31
    assert copied["regions"][0]["sourcePhotoId"] == 31
    copied["photoId"] = 7
    changed = facts("different", ())
    assert inherit(changed, (copied, "NG"), "copy") is None
    assert changed["needsReview"]
    assert changed["previousDecision"] == dict(sourceRun="original", sourcePhotoId=31,
                                                sourceSorting=True, decision="NG")
    repeated = facts("different", ())
    assert inherit(repeated, (changed, None), "recheck") is None
    assert repeated["needsReview"] and repeated["previousDecision"] == changed["previousDecision"]
    # A confirmed region may have been copied from a different inspection than the photo verdict.
    region_only = facts("different", ())
    assert inherit(region_only, (copied, None), "copy") is None
    assert region_only["previousDecision"] == dict(sourceRun="original", sourcePhotoId=31, decision=None)
    # Do not invent an original id from the intermediate copy when upgrading an old record.
    legacy = dict(facts(), sourceRun="legacy", photoId=7)
    assert inherit(changed, (legacy, "NG"), "copy") is None
    assert changed["previousDecision"] == dict(sourceRun="legacy", decision="NG")


def test_unchanged_dismissal_and_new_region():
    old = facts()
    old["regions"][0]["decision"] = "dismiss"
    new = facts("new", ("region", "extra"))
    inherit(new, (old, None), "first")
    assert new["regions"][0] == dict(evidenceHash="region", decision="dismiss", sourceRun="first")
    assert new["regions"][1]["decision"] is None


def test_no_fingerprint_never_carries():
    old = facts(None)
    new = copy.deepcopy(old)
    assert inherit(new, (old, "OK"), "first") is None


def register_test_models(app, pid, *models):
    # The operating rule requires a readable model record even for the whole photo, and a pass needs files that say
    # which model gave it.
    from pathlib import Path
    from backend.api.v2 import store
    from backend.tests.test_operating_model import _project

    project = _project(app, pid)
    with store.transaction(project) as state:
        for model in models:
            store.add_job(state, model, "training", last_state="done")
            folder = Path(project["models_dir"]) / model
            write_model(folder, "detection")
            (folder / "detector.onnx").write_text(model, encoding="utf-8")


@pytest.mark.usefixtures("opened_release")
def test_worker_carry_block_and_resolution(server, monkeypatch):
    import csv
    import io
    import time
    from backend.api.v2 import inspection
    from backend.tests.test_api_v2 import create, png

    from backend.tests.test_operating_model import mark_designated

    app, api = server
    project = create(api, task="detection")
    base = "/api/v2/projects/" + project
    monkeypatch.setattr(inspection.routes, "_model", lambda *args, **kwargs: None)
    monkeypatch.setattr(inspection, "Detector", lambda *args: object())
    monkeypatch.setattr(inspection.designation, "stored_pass_facts", lambda *_: {"split": "test", "defects": 30, "missed": 0})
    monkeypatch.setattr(inspection, "run_policy", lambda *args: {
        "reviewThreshold": .5,
        "passCriterion": {"rule": "stored_evaluation", "facts": {"split": "test", "defects": 30, "missed": 0}},
    })
    monkeypatch.setattr(inspection.carry, "runtime_identity", lambda *args: "runtime")
    predicted = dict(verdict="REVIEW", boxes=[dict(x=0, y=0, w=2, h=3, confidence=.5)])
    monkeypatch.setattr(inspection.routes, "_predict", lambda *args, **kwargs: copy.deepcopy(predicted))

    def inspect(model):
        submission = api.post(base + "/models/" + model + "/inspections/upload", files={"files": ("x.png", png())})
        submission.raise_for_status()
        run = base + "/inspections/" + submission.json()["id"]
        for _ in range(120):
            status = api.get(run).json()
            if status["state"] in {"completed", "needs_review"}:
                return run, status, api.get(run + "/photos").json()["items"][0]
            time.sleep(.05)
        pytest.fail(str(status))

    register_test_models(app, project, "a", "b")
    mark_designated(app.state.project_dir, project, "a")
    first, _, row = inspect("a")
    key = row["regionDecisions"][0]["evidenceHash"]
    api.put(first + "/photos/1/regions/0/decision", json=dict(evidenceHash=key, decision="confirm")).raise_for_status()
    api.post(first + "/photos/1/decision", json=dict(decision="NG")).raise_for_status()
    second, _, row = inspect("a")
    assert row["decision"] == "NG" and row["decisionSourceRun"] == first.split("/")[-1]
    assert row["regionDecisions"][0]["sourceRun"] == row["decisionSourceRun"]
    assert row["decisionSourcePhotoId"] == row["regionDecisions"][0]["sourcePhotoId"] == 1
    look(api, second, 1)
    api.post(second + "/photos/1/decision", json=dict(decision="OK")).raise_for_status()
    assert api.get(second + "/photos").json()["items"][0]["decisionSourceRun"] is None
    assert api.get(second + "/photos").json()["items"][0]["decisionSourcePhotoId"] is None
    predicted.update(verdict="OK", boxes=[])
    mark_designated(app.state.project_dir, project, "b")
    third, status, row = inspect("b")
    assert status["needsReviewCount"] == 1 and status["state"] == "needs_review"
    assert status["reviewCount"] == 1 and status["counts"] == {"REVIEW": 1}
    assert api.get(third + "/photos?verdict=REVIEW").json()["items"][0]["needsReview"]
    # It waits for a person: the current verdict is re-check, and the model's word is kept beside it.
    assert row["needsReview"] and row["decision"] is None and (row["verdict"], row["recordedVerdict"]) == ("REVIEW", "OK")
    # The first inspection still says reject and the second says pass: the reject is named and a person decides.
    assert row["previousDecision"] == dict(sourceRun=first.split("/")[-1], sourcePhotoId=1,
                                            sourceSorting=False, decision="NG")
    assert row["returnedFor"] == "conflicting_decisions"
    def export():
        res = api.get(third + "/results.csv")
        res.raise_for_status()
        return next(csv.DictReader(io.StringIO(res.content.decode("utf-8-sig"))))

    blocked = export()
    assert (blocked["자동 판정"], blocked["당시 판정"], blocked["수정 판정"]) == ("재검", "합격", "")
    assert blocked["현재 판정"] == "재검" and blocked["재검토 사유"] == row["reasonMessage"]
    assert "판정이 서로 달라" in blocked["재검토 사유"]
    look(api, third, 1)
    api.post(third + "/photos/1/decision", json=dict(decision="OK")).raise_for_status()
    reviewed = export()
    # The first inspection still says reject of the same picture, so the pass given here is no pass now.
    assert reviewed["자동 판정"] == reviewed["수정 판정"] == reviewed["현재 판정"] == "재검"
    assert reviewed["당시 판정"] == "합격" and "같은 사진에 합격이 아니라는" in reviewed["재검토 사유"]
    assert api.get(third).json()["state"] == "completed"
    assert api.get(third + "/photos").json()["items"][0]["previousDecision"] is None


def test_pixels_model_runtime_and_policy_are_all_required():
    import io
    from PIL import Image
    from backend.api.v2.inspection_evidence import evidence

    def encoded(color, level):
        out = io.BytesIO()
        Image.new("RGB", (4, 4), color).save(out, format="PNG", compress_level=level)
        return out.getvalue()

    spec = dict(modelId="a", policyState={}, policy={"threshold": .5}, mode="inspection", classes=[])
    result = dict(verdict="NG", boxes=[dict(x=2, y=3, w=1, h=1, confidence=.8)])
    original = encoded("red", 1)
    first = evidence(original, spec, result, "runtime")
    other_encoding = evidence(encoded("red", 9), spec, result, "runtime")
    assert original != encoded("red", 9) and first == other_encoding
    for changed in [evidence(encoded("blue", 1), spec, result, "runtime"),
                    evidence(original, dict(spec, modelId="b"), result, "runtime"),
                    evidence(original, spec, result, "other-runtime"),
                    evidence(original, dict(spec, policy={"threshold": .6}), result, "runtime")]:
        assert changed["fingerprint"] != first["fingerprint"]
        assert changed["regions"] != first["regions"]
        assert inherit(changed, (first, "NG"), "prior") is None
        assert changed["needsReview"]


def test_status_cannot_combine_old_evidence_with_new_completion(tmp_path, monkeypatch):
    import json
    import uuid
    from contextlib import contextmanager
    from backend.api.v2 import inspection

    jid = uuid.uuid4().hex
    root = tmp_path / jid
    root.mkdir()
    (root / "1").write_bytes(b"photo")   # a re-check whose photo is gone waits for nobody (R830)
    real_connection = inspection.connection
    with real_connection(root) as db:
        db.execute("create table run(spec text)")
        db.execute("insert into run values(?)", (json.dumps({"modelId": "m", "mode": "inspection"}),))
        db.execute("create table photos(id integer primary key,result text,decision text)")
        db.execute("insert into photos(id) values(1)")
        db.execute("create table evidence(pid integer primary key,details text)")
    book = inspection.ledger()
    record = book.submit(dict(workspace_id="local", project_id="p", actor_id="test", mode="local"),
                         str(tmp_path), "inspection", {}, job_id=jid)
    book.transition(jid, record.revision, "start")

    @contextmanager
    def finish_after_snapshot(directory):
        # Complete the worker between the status snapshot and its return.
        with real_connection(directory) as db:
            yield db
        with real_connection(directory) as db:
            db.execute("update photos set result=?", (json.dumps({"verdict": "OK"}),))
            inspection.carry.write(db, 1, dict(facts(), needsReview=True))
        book.transition(jid, book.get(jid).revision, "complete")

    with monkeypatch.context() as hooked:
        hooked.setattr(inspection, "connection", finish_after_snapshot)
        status = inspection.status(root)
    assert status["state"] == "running"
    assert status["processed"] == status["needsReviewCount"] == 0
    finished = inspection.status(root)
    assert finished["state"] == "needs_review"
    assert finished["processed"] == finished["needsReviewCount"] == finished["reviewCount"] == 1


def test_legacy_photo_rejection_blocks_without_carry(tmp_path):
    import json
    from backend.api.v2.inspection import connection
    from backend.api.v2.inspection_evidence import history
    old = tmp_path / "old"
    old.mkdir()
    with connection(old) as db:
        db.execute("create table run(spec text)")
        db.execute("insert into run values(?)", (json.dumps({"createdAt":"1"}),))
        db.execute("create table photos(name text,decision text,reviewer text,reviewedAt text)")
        db.execute("insert into photos values('x.png','NG','a','1')")
    record = history(tmp_path / "new", "2")[("name", "x.png")]
    fresh = facts()
    assert inherit(fresh, (record[2], record[3]), record[1]) is None
    assert fresh["needsReview"]
    assert fresh["previousDecision"] == {"sourceRun": "old", "decision": "NG"}


def held_worker(server, monkeypatch, cfg):
    """A detection project whose model is held with a frozen field configuration."""
    import time
    from pathlib import Path
    from backend.api.v2 import inspection, model_manifests
    from backend.tests.test_api_v2 import create

    app, api = server
    project_id = create(api, task="detection")
    base = "/api/v2/projects/" + project_id
    policies = {}
    monkeypatch.setattr(inspection.routes, "_model", lambda *args, **kwargs: None)
    monkeypatch.setattr(inspection, "Detector", lambda *args: object())
    monkeypatch.setattr(inspection.designation, "stored_pass_facts", lambda *_: {"split": "test", "defects": 30, "missed": 0})
    monkeypatch.setattr(inspection, "run_policy", lambda project, model, state: dict(
        fieldConfig=policies.get(model, cfg), reviewThreshold=cfg["cutoff"], automaticPassSuspended=True,
        passCriterion={"rule": "stored_evaluation", "facts": {"split": "test", "defects": 30, "missed": 0}}))
    monkeypatch.setattr(inspection.carry, "runtime_identity", lambda *args: "runtime")
    monkeypatch.setattr(model_manifests, "model_state", lambda *args: {"photos": {"t": {"sha256": "a"*64}}})
    # The model would pass every photo; the hold sends each one to a person.
    monkeypatch.setattr(inspection.routes, "_predict", lambda *args, **kwargs: dict(verdict="OK", boxes=[]))

    def inspect(model, photos):
        from backend.tests.test_operating_model import mark_designated, _project
        if inspection.store.metadata(_project(app, project_id))[0].get("activeModelId") != model:
            mark_designated(app.state.project_dir, project_id, model)
        files = [("files", (name, data)) for name, data in photos]
        submission = api.post(base + "/models/" + model + "/inspections/upload", files=files)
        submission.raise_for_status()
        run = base + "/inspections/" + submission.json()["id"]
        for _ in range(200):
            status = api.get(run).json()
            if status["state"] in {"completed", "needs_review"}:
                rows = {r["name"]: r for r in api.get(run + "/photos?limit=100").json()["items"]}
                return run, status, rows
            time.sleep(.05)
        pytest.fail(str(status))

    def ledger_rows():
        return {r["decisionId"]: r for r in api.get(base + "/decisions?limit=1000").json()["items"]}

    directory = next(Path(app.state.project_dir).glob(f"*{project_id}*")) / "v2"
    return api, inspect, ledger_rows, directory, policies


def field_numbers(directory, key, without=None):
    from backend.api.v2 import decision_records, field_evidence
    with decision_records.connection(directory) as db:
        db.execute("begin")   # one moment: a photo that is returned in the background is saved between two reads
        stored = field_evidence.read(db, key)
        rows = [r for r in field_evidence.assignments(db, key)]
    records = rows if without is None else [r for r in rows if not without(r)]
    return stored, field_evidence.summarize(rows), field_evidence.summarize(records)


def test_held_model_carries_identical_decision_without_new_evidence(server, monkeypatch):
    from backend.api.v2 import carried
    from backend.tests.test_api_v2 import png
    from backend.tests.test_field_evidence import config
    cfg = config("held", n=12)
    api, inspect, ledger_rows, directory, _ = held_worker(server, monkeypatch, cfg)
    photos = [("x.png", png(10)), ("y.png", png(200))]
    first, status, rows = inspect("held", photos)
    assert status["automaticPassHeld"] and status["heldGoodReviewCount"] == 2
    assert all(r["verdict"] == "REVIEW" and r["reason"] == "pass_candidate_held" for r in rows.values())
    look(api, first, rows["y.png"]["id"])
    for name, decision in (("x.png", "NG"), ("y.png", "OK")):
        api.post(first + f"/photos/{rows[name]['id']}/decision", json=dict(decision=decision)).raise_for_status()
    decided = {r["name"]: r for r in api.get(first + "/photos").json()["items"]}
    before, recomputed, _ = field_numbers(directory, cfg["key"])
    # The model would have passed the defect: one miss, counted once.
    assert before == recomputed and before["missed"] == 1

    # Rule 1: identical content, model, cutoff and criteria carry the person's reject. C1 (round 6; adjusted by
    # the worker): a pass is not carried, so y.png waits for a person as a held candidate (before C1 both carried).
    second, status, rows = inspect("held", photos)
    first_id, second_id = first.rsplit("/", 1)[1], second.rsplit("/", 1)[1]
    assert status["needsReviewCount"] == 0
    # Rule 5: carried rows add no held review load; the pass that is not carried is the one held photo.
    assert status["heldGoodReviewCount"] == 1
    assert rows["y.png"]["decision"] is None and rows["y.png"]["decisionSourceRun"] is None
    assert rows["y.png"]["verdict"] == "REVIEW" and rows["y.png"]["reason"] == "pass_candidate_held"
    records = ledger_rows()
    assert records[f"{second_id}-{rows['y.png']['id']}"]["carriedDecision"] is None
    for name in ("x.png",):
        row = rows[name]
        # Rule 2: marked as carried with the original decider and time.
        assert row["decision"] == decided[name]["decision"] and row["decisionSourceRun"] == first_id
        assert (row["reviewer"], row["reviewedAt"]) == (decided[name]["reviewer"], decided[name]["reviewedAt"])
        record = records[f"{second_id}-{row['id']}"]
        assert record["decisionSourceRun"] == first_id
        assert record["carriedDecision"] == dict(sourceRun=first_id, decision=decided[name]["decision"],
                                                 reviewer=decided[name]["reviewer"], reviewedAt=decided[name]["reviewedAt"])
        assert records[f"{first_id}-{row['id']}"]["carriedDecision"] is None
    # Rule 3: the repeated inspection adds no field evidence; recompute agrees with and without it.
    after, recomputed, without = field_numbers(directory, cfg["key"],
                                               without=lambda r: r["decisionSourceRun"] == first_id)
    assert after == before == recomputed == without

    # A person decides the waiting photo; that is their own decision on this run.
    api.post(second + f"/photos/{rows['y.png']['id']}/decision", json=dict(decision="NG")).raise_for_status()
    assert carried.idle(30)   # the same picture in the first run is returned in the background after this reject
    redecided = ledger_rows()[f"{second_id}-{rows['y.png']['id']}"]
    assert redecided["carriedDecision"] is None and redecided["decisionSourceRun"] is None
    stored, recomputed, _ = field_numbers(directory, cfg["key"])
    assert stored == recomputed


@pytest.mark.parametrize("change", ["photo", "model", "cutoff"])
def test_held_model_any_difference_requires_review(server, monkeypatch, change):
    from backend.tests.test_api_v2 import png
    from backend.tests.test_field_evidence import config
    cfg = config("held", n=12)
    api, inspect, _, directory, policies = held_worker(server, monkeypatch, cfg)
    first, _, rows = inspect("held", [("x.png", png(10))])
    api.post(first + f"/photos/{rows['x.png']['id']}/decision", json=dict(decision="NG")).raise_for_status()
    model, data = "held", png(10)
    if change == "photo":
        data = png(10, dot=5)
    elif change == "model":
        model = "other"
    else:
        policies["held"] = dict(cfg, cutoff=.7)
    _, status, rows = inspect(model, [("x.png", data)])
    row = rows["x.png"]
    assert row["decision"] is None and row["decisionSourceRun"] is None
    assert row["needsReview"] and status["state"] == "needs_review" and status["needsReviewCount"] == 1


@pytest.mark.usefixtures("opened_release")
def test_audit_sample_is_reviewed_again_and_recorded_separately(server, monkeypatch):
    from backend.api.v2 import field_evidence
    from backend.tests.test_api_v2 import png
    from backend.tests.test_field_evidence import config
    monkeypatch.setattr(field_evidence, "DEFAULT_AUDIT_PERCENT", 100)
    cfg = config("open", n=59)
    api, inspect, ledger_rows, directory, _ = held_worker(server, monkeypatch, cfg)
    from backend.api.v2 import decision_records
    from backend.tests.test_field_evidence import seed_catches
    with decision_records.connection(directory) as db:
        seed_catches(db, cfg, 97)
    photos = [("x.png", png(10))]
    first, _, rows = inspect("open", photos)
    assert rows["x.png"]["fieldAssignment"]["stream"] == "audit"
    api.post(first + f"/photos/{rows['x.png']['id']}/decision", json=dict(decision="NG")).raise_for_status()
    second, status, rows = inspect("open", photos)
    row = rows["x.png"]
    # Rule 4: the earlier decision exists, but the sample is looked at again by a person.
    assert row["fieldAssignment"]["stream"] == "audit"
    assert row["decision"] is None and row["decisionSourceRun"] is None and row["verdict"] == "REVIEW"
    look(api, second, row["id"])
    api.post(second + f"/photos/{row['id']}/decision", json=dict(decision="OK")).raise_for_status()
    records = ledger_rows()
    first_id, second_id = first.rsplit("/", 1)[1], second.rsplit("/", 1)[1]
    assert records[f"{first_id}-{row['id']}"]["humanVerdict"] == "NG"
    assert records[f"{second_id}-{row['id']}"]["humanVerdict"] == "OK"
    assert records[f"{second_id}-{row['id']}"]["carriedDecision"] is None
    stored, recomputed, _ = field_numbers(directory, cfg["key"])
    assert stored == recomputed


def test_carried_rows_never_count_in_field_summary():
    from backend.api.v2 import field_evidence as evidence
    from backend.tests.test_field_evidence import config
    cfg = config()
    a = dict(key=cfg["key"], config=cfg, bundle="b1", group=None, scope="r", visual=None, seed="00", draw="00",
             stream="held", excluded=False, wouldPass=False, suspended=True, automaticPass=False, percent=5, newBundle=True)
    said = dict(pid=1, event="decision", revision=1, previous=None, decision="NG", actor="first")
    original = dict(fieldAssignment=a, photoHash="h", rowId=1, humanVerdict="NG", decisionSourceRun=None,
                    overrideHistory=[dict(said, at="2026-01-01T00:00:00Z")])
    carried = dict(fieldAssignment=dict(a, newBundle=False), photoHash="h", humanVerdict="NG",
                   decisionSourceRun="run1", overrideHistory=[])
    later = dict(fieldAssignment=dict(a, bundle="b2"), photoHash="k", rowId=1, humanVerdict="NG", decisionSourceRun=None,
                 overrideHistory=[dict(said, at="2026-01-02T00:00:00Z")])
    assert evidence.summarize([original, carried, later]) == evidence.summarize([original, later])
    assert evidence.summarize([original, carried, later])["caught"] == 2

@pytest.mark.usefixtures("opened_release")
def test_running_inspection_uses_new_target_on_next_photo(server, monkeypatch):
    from backend.api.v2 import decision_records, field_evidence, inspection
    from backend.tests.test_api_v2 import png
    from backend.tests.test_operating_model import mark_designated
    from backend.tests.test_field_evidence import config, seed_catches
    cfg = config("frozen")
    api, inspect, _, directory, _ = held_worker(server, monkeypatch, cfg)
    with decision_records.connection(directory) as db:
        seed_catches(db, cfg, 97)
    # A deterministic unsampled draw. The real project keeps its configured minimum.
    monkeypatch.setattr(field_evidence.secrets, "token_hex",
                        lambda n: ("ab" if n == 32 else "cd") * n)
    base = "/api/v2/projects/" + directory.parent.name.rsplit("-", 1)[-1]
    register_test_models(server[0], base.rsplit("/", 1)[1], "frozen")
    mark_designated(server[0].state.project_dir, base.rsplit("/", 1)[1], "frozen")

    def predict(request, project, model_id, data, name, **kwargs):
        if name == "second.png":
            changed = api.patch(base, json={"missRateTarget": .01})
            changed.raise_for_status()
        elif name == "third.png":
            api.patch(base, json={"missRateTarget": .05}).raise_for_status()
        return dict(verdict="OK", boxes=[])
    monkeypatch.setattr(inspection.routes, "_predict", predict)
    run, _, rows = inspect("frozen", [("first.png", png(10)), ("second.png", png(200)), ("third.png", png(80))])
    # The rule its pass was given by was changed since, so the first photo is a re-check now and says what it was.
    first = rows["first.png"]
    assert (first["verdict"], first["recordedVerdict"], first["reasonCode"]) == ("REVIEW", "OK", "pass_rule_changed")
    assert rows["first.png"]["fieldAssignment"]["config"]["target"] == .05
    assert rows["second.png"]["verdict"] == "REVIEW"
    assert rows["second.png"]["fieldAssignment"]["config"]["target"] == .01
    # A target set back up to the default (the loosest anyone may set) must not clear a hold on an already admitted
    # photo either. The target equals the one the run started with, so the photo is not credited to any evidence
    # (no assignment); it is only held for a person.
    third = rows["third.png"]
    assert third["verdict"] == "REVIEW" and third["reason"] == "pass_rule_changed"
    assert "fieldAssignment" not in third
    row = rows["second.png"]
    assert row["verdict"] == "REVIEW" and row["reason"] == "pass_rule_changed"
    assignment = row["fieldAssignment"]
    assert assignment["excluded"] and assignment["suspended"] and not assignment["automaticPass"]
    assert assignment["passAuthority"] == "held"
    old_id = run.rsplit("/", 1)[1] + "-" + str(rows["first.png"]["id"])
    assert api.get(base).json()["passesBeforeTightening"] == [old_id]


@pytest.mark.usefixtures("opened_release")
def test_review_can_confirm_or_overturn_an_automatic_detection_reject(server, monkeypatch):
    from backend.api.v2 import inspection
    from backend.tests.test_api_v2 import png
    from backend.tests.test_field_evidence import config
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from datetime import datetime

    api, inspect, ledger_rows, directory, _ = held_worker(server, monkeypatch, config("model"))
    register_test_models(server[0], directory.parent.name.rsplit("-", 1)[-1], "model")   # a project whose settings can be read
    monkeypatch.setattr(inspection.routes, "_predict", lambda *args, **kwargs: dict(verdict="NG", boxes=[]))
    monkeypatch.setattr(inspection, "run_policy", lambda *args: None)
    run, status, rows = inspect("model", [("a.png", png(dot=1)), ("b.png", png(dot=2))])
    assert api.get(run).json()["uncheckedRejects"] == dict(count=2, first=min(r["id"] for r in rows.values()))
    for name, verdict in (("a.png", "OK"), ("b.png", "NG")):
        row = rows[name]
        assert row["verdict"] == "NG" and row["decision"] is None
        path = run + f"/photos/{row['id']}/decision"
        decision = dict(decision=verdict, revision=row["decisionRevision"], policyRevision=status["policyRevision"])
        assert api.post(path, json=decision).json()["code"] == "already_decided"
        look(api, run, row["id"])
        before = api.get(run).json()
        barrier = Barrier(2)
        def overturn():
            barrier.wait(timeout=10)
            return api.post(path, json=dict(decision, override=True))

        with ThreadPoolExecutor(2) as executor:
            replies = [executor.submit(overturn) for _ in range(2)]
            confirmed, conflict = sorted((reply.result() for reply in replies), key=lambda r: r.status_code)
        assert conflict.status_code == 409 and conflict.json()["code"] == "revision_conflict"
        confirmed.raise_for_status()
        after = api.get(run).json()
        assert after["decisionVersion"] == before["decisionVersion"] + 1
        assert after.get("uncheckedRejects") == (dict(count=1, first=rows["b.png"]["id"]) if verdict == "OK" else None)
        if verdict == "NG":
            assert after["counts"] == before["counts"]
        assert confirmed.json()["decision"] == verdict
        assert confirmed.json()["verdict"] == "NG"
        record = ledger_rows()[run.rsplit("/", 1)[1] + "-" + str(row["id"])]
        assert record["modelVerdict"] == "NG" and record["humanVerdict"] == verdict
        event, = record["overrideHistory"]
        assert event["actor"] and datetime.fromisoformat(event["at"]).tzinfo
        assert event["decision"] == verdict


@pytest.mark.usefixtures("opened_release")
def test_an_automatic_pass_needs_the_carried_decision_rule_and_the_pass_invariant_to_allow_it(server, monkeypatch):
    """Two independent rules guard a pass: the people's standing word on the pixels (carried decisions) and the pass
    invariant of the task type. Either one withdrawing leaves the photo with a person."""
    import time
    from backend.api.v2 import inspection
    from backend.tests.test_api_v2 import create, png
    from backend.tests.test_operating_model import _project, mark_designated, stand_in_weights

    app, api = server
    project = create(api, task="detection")
    base = "/api/v2/projects/" + project
    monkeypatch.setattr(inspection.routes, "_model", lambda *args, **kwargs: None)
    monkeypatch.setattr(inspection, "Detector", lambda *args: object())
    monkeypatch.setattr(inspection.designation, "stored_pass_facts", lambda *_: {"split": "test", "defects": 30, "missed": 0})
    monkeypatch.setattr(inspection, "run_policy", lambda *args: {
        "reviewThreshold": .5, "passCriterion": {"rule": "stored_evaluation", "facts": {"split": "test", "defects": 30, "missed": 0}}})
    monkeypatch.setattr(inspection.carry, "runtime_identity", lambda *args: "runtime")
    predicted = dict(verdict="REVIEW", boxes=[dict(x=0, y=0, w=2, h=3, confidence=.5)])
    monkeypatch.setattr(inspection.routes, "_predict", lambda *args, **kwargs: copy.deepcopy(predicted))

    def inspect(model, name, data):
        submission = api.post(base + "/models/" + model + "/inspections/upload", files={"files": (name, data)})
        submission.raise_for_status()
        run = base + "/inspections/" + submission.json()["id"]
        for _ in range(120):
            status = api.get(run).json()
            if status["state"] in {"completed", "needs_review"}:
                return run, status, api.get(run + "/photos").json()["items"][0]
            time.sleep(.05)
        pytest.fail(str(status))

    register_test_models(app, project, "a")
    stand_in_weights(_project(app, project), "a")  # a pass names the files that judged it
    mark_designated(app.state.project_dir, project, "a")
    # Two parts. "stands": one person decided it, nobody disagrees. "disputed": two people disagree.
    stands, disputed = ("stands.png", png(20)), ("disputed.png", png(120))
    first, _, row = inspect("a", *stands)
    look(api, first, 1)
    api.post(first + "/photos/1/decision", json=dict(decision="OK")).raise_for_status()
    first, _, row = inspect("a", *disputed)
    api.post(first + "/photos/1/decision", json=dict(decision="NG")).raise_for_status()
    second, _, row = inspect("a", *disputed)
    look(api, second, 1)
    api.post(second + "/photos/1/decision", json=dict(decision="OK")).raise_for_status()
    predicted.update(verdict="OK", boxes=[])

    # Both rules allow: the model's pass stands.
    _, status, row = inspect("a", *stands)
    assert status["state"] == "completed" and status["counts"] == {"OK": 1}
    assert row["verdict"] == "OK" and not row["needsReview"]
    # Only the carried rule withdraws (the people disagree): a person has to decide, the pass is not automatic.
    _, status, row = inspect("a", *disputed)
    assert status["state"] == "needs_review" and status["counts"] == {"REVIEW": 1}
    assert row["needsReview"] and row["decision"] is None and row["returnedFor"] == "conflicting_decisions"
    # Only the invariant withdraws (the result says the miss bound is not shown): the people's word on the pixels
    # does not let the model pass the part.
    predicted.update(verdict="OK", reason="miss_bound_exceeded", boxes=[])
    _, status, row = inspect("a", *stands)
    assert status["counts"] == {"REVIEW": 1}
    assert row["verdict"] == "REVIEW" and row["reason"] == "pass_candidate_held" and not row["needsReview"]
    # Both withdraw: the photo is with a person on both counts.
    _, status, row = inspect("a", *disputed)
    assert status["state"] == "needs_review" and status["counts"] == {"REVIEW": 1}
    assert row["verdict"] == "REVIEW" and row["needsReview"] and row["decision"] is None


@pytest.mark.usefixtures("line_passes")
def test_the_line_answer_that_repeats_a_decision_is_taken_back_by_the_invariant_too(server, monkeypatch):
    """The same combination for a line answer: a pass that repeats a person's decision but claims a release is held
    for a person, and then repeats nothing."""
    from backend.api.v2 import decision_records, line_inference, store
    from backend.tests.test_api_v2 import create
    from backend.tests.test_operating_model import _project

    app, api = server
    project = _project(app, create(api, task="detection"))
    monkeypatch.setattr(line_inference.designation, "stored_pass_facts", lambda *_: {"split": "test", "defects": 30, "missed": 0})
    saved = []
    monkeypatch.setattr(decision_records, "save", lambda db, item: saved.append(item))
    with store.transaction(project) as state:
        store.add_job(state, "current", "training", last_state="done")
        state["activeModelId"] = "current"
    carried = dict(sourceRun="run1", decision="합격", reviewer="r", reviewedAt="t")
    item = {"modelId": "current", "verdict": "합격", "reasons": ["operator_decision"], "decisionSourceRun": "run1",
            "carriedDecision": dict(carried), "regionDecisions": [],
            "fieldAssignment": dict(passAuthority="manager_release", automaticPass=True),
            "policy": {"passCriterion": {"rule": "stored_evaluation", "facts": {"split": "test", "defects": 30, "missed": 0}}}}
    monkeypatch.setattr(line_inference, "still_carried", lambda *args: {"run": "run1"})
    line_inference.record_line(project, item,
                               region_revision=None, wait_limit=None, deadline=None, answering=False)
    assert item["verdict"] == "재검" and item["reasons"] == ["pass_candidate_held"]
    assert item["carriedDecision"] is None and item["decisionSourceRun"] is None
    assert not item["fieldAssignment"]["automaticPass"]
