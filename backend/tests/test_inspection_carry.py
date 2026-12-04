import copy
import pytest
from backend.tests.test_api_v2 import server
from backend.api.v2.inspection_evidence import inherit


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


def test_worker_carry_block_and_resolution(server, monkeypatch):
    import time
    from backend.api.v2 import inspection
    from backend.tests.test_api_v2 import create, png

    _, api = server
    base = "/api/v2/projects/" + create(api, task="detection")
    monkeypatch.setattr(inspection.routes, "_model", lambda *args, **kwargs: None)
    monkeypatch.setattr(inspection, "Detector", lambda *args: object())
    monkeypatch.setattr(inspection, "run_policy", lambda *args: {})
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

    first, _, row = inspect("a")
    key = row["regionDecisions"][0]["evidenceHash"]
    api.put(first + "/photos/1/regions/0/decision", json=dict(evidenceHash=key, decision="confirm")).raise_for_status()
    api.post(first + "/photos/1/decision", json=dict(decision="NG")).raise_for_status()
    second, _, row = inspect("a")
    assert row["decision"] == "NG" and row["decisionSourceRun"] == first.split("/")[-1]
    assert row["regionDecisions"][0]["sourceRun"] == row["decisionSourceRun"]
    api.post(second + "/photos/1/decision", json=dict(decision="OK")).raise_for_status()
    assert api.get(second + "/photos").json()["items"][0]["decisionSourceRun"] is None
    predicted.update(verdict="OK", boxes=[])
    third, status, row = inspect("b")
    assert status["needsReviewCount"] == 1 and status["state"] == "needs_review"
    assert status["reviewCount"] == 1 and status["counts"] == {"REVIEW": 1}
    assert api.get(third + "/photos?verdict=REVIEW").json()["items"][0]["needsReview"]
    assert row["needsReview"] and row["decision"] is None and row["verdict"] == "OK"
    api.post(third + "/photos/1/decision", json=dict(decision="OK")).raise_for_status()
    assert api.get(third).json()["state"] == "completed"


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
    monkeypatch.setattr(inspection, "run_policy", lambda project, model, state: dict(
        fieldConfig=policies.get(model, cfg), reviewThreshold=cfg["cutoff"], automaticPassSuspended=True))
    monkeypatch.setattr(inspection.carry, "runtime_identity", lambda *args: "runtime")
    monkeypatch.setattr(model_manifests, "model_state", lambda *args: {"photos": {"t": {"sha256": "training"}}})
    # The model would pass every photo; the hold sends each one to a person.
    monkeypatch.setattr(inspection.routes, "_predict", lambda *args, **kwargs: dict(verdict="OK", boxes=[]))

    def inspect(model, photos):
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
        stored = field_evidence.read(db, key)
        rows = [r for r in field_evidence.assignments(db, key)]
    records = rows if without is None else [r for r in rows if not without(r)]
    return stored, field_evidence.summarize(rows), field_evidence.summarize(records)


def test_held_model_carries_identical_decision_without_new_evidence(server, monkeypatch):
    from backend.tests.test_api_v2 import png
    from backend.tests.test_field_evidence import config
    cfg = config("held", n=12)
    api, inspect, ledger_rows, directory, _ = held_worker(server, monkeypatch, cfg)
    photos = [("x.png", png(10)), ("y.png", png(200))]
    first, status, rows = inspect("held", photos)
    assert status["automaticPassHeld"] and status["heldGoodReviewCount"] == 2
    assert all(r["verdict"] == "REVIEW" and r["reason"] == "field_confirmation" for r in rows.values())
    for name, decision in (("x.png", "NG"), ("y.png", "OK")):
        api.post(first + f"/photos/{rows[name]['id']}/decision", json=dict(decision=decision)).raise_for_status()
    decided = {r["name"]: r for r in api.get(first + "/photos").json()["items"]}
    before, recomputed, _ = field_numbers(directory, cfg["key"])
    # The model would have passed the defect: one miss, counted once.
    assert before == recomputed and before["missed"] == 1

    # Rule 1: identical content, model, cutoff and criteria carry the person's decision.
    second, status, rows = inspect("held", photos)
    first_id, second_id = first.rsplit("/", 1)[1], second.rsplit("/", 1)[1]
    assert status["state"] == "completed" and status["needsReviewCount"] == 0
    # Rule 5: carried rows add no held review load.
    assert status["heldGoodReviewCount"] == 0
    records = ledger_rows()
    for name in ("x.png", "y.png"):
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

    # A person may still decide again; that becomes their own decision on this run.
    api.post(second + f"/photos/{rows['y.png']['id']}/decision", json=dict(decision="NG")).raise_for_status()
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


def test_audit_sample_is_reviewed_again_and_recorded_separately(server, monkeypatch):
    from backend.api.v2 import field_evidence
    from backend.tests.test_api_v2 import png
    from backend.tests.test_field_evidence import config
    monkeypatch.setattr(field_evidence, "DEFAULT_AUDIT_PERCENT", 100)
    cfg = config("open", n=59)
    api, inspect, ledger_rows, directory, _ = held_worker(server, monkeypatch, cfg)
    photos = [("x.png", png(10))]
    first, _, rows = inspect("open", photos)
    assert rows["x.png"]["fieldAssignment"]["stream"] == "audit"
    api.post(first + f"/photos/{rows['x.png']['id']}/decision", json=dict(decision="NG")).raise_for_status()
    second, status, rows = inspect("open", photos)
    row = rows["x.png"]
    # Rule 4: the earlier decision exists, but the sample is looked at again by a person.
    assert row["fieldAssignment"]["stream"] == "audit"
    assert row["decision"] is None and row["decisionSourceRun"] is None and row["verdict"] == "REVIEW"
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
    original = dict(fieldAssignment=a, photoHash="h", humanVerdict="NG", decisionSourceRun=None,
                    overrideHistory=[dict(at="1", decision="NG")])
    carried = dict(fieldAssignment=dict(a, newBundle=False), photoHash="h", humanVerdict="NG",
                   decisionSourceRun="run1", overrideHistory=[])
    later = dict(fieldAssignment=dict(a, bundle="b2"), photoHash="k", humanVerdict="NG", decisionSourceRun=None,
                 overrideHistory=[dict(at="2", decision="NG")])
    assert evidence.summarize([original, carried, later]) == evidence.summarize([original, later])
    assert evidence.summarize([original, carried, later])["caught"] == 2
