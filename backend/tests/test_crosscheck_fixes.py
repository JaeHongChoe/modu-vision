"""Fixes that followed the real-data cross-check: a defect never passes, extra review is acceptable.

Each test names the rule it holds; the measured before/after figures are in docs/rebuild.
"""
import io
from pathlib import Path

import pytest
from PIL import Image

from backend.api.v2 import designation, exception_policy, field_evidence as evidence, pass_invariant, store, training_cost
from backend.api.v2.anomaly import capture_fault
from backend.tests.drift_seed import WATCH_OFF
from backend.tests.test_api_v2 import create, png, server, wait  # noqa: F401  (server is a module fixture)
from backend.tests.test_field_evidence import config
from backend.tests.test_operating_model import _project, mark_designated
from backend.api.v2 import decision_records as ledger

# The stops of a model's own pass are the subject: with the value closed they would hold for the lock alone.
pytestmark = pytest.mark.usefixtures("opened_release")


# --- F1: one invariant for every model type -------------------------------------------------------------------------

@pytest.mark.parametrize("task", ["classification", "detection", "segmentation", "anomaly", "text_reading"])
@pytest.mark.parametrize("authority", [None, "verified", "held", "unverified_pass", "manager_release"])
def test_a_row_that_says_miss_bound_exceeded_is_never_ok(task, authority):
    # Decision: no manager exception or release turns such a row into a pass, in any model type.
    verdict, reason, held = pass_invariant.decide(task, verdict="OK", reason="miss_bound_exceeded", authority=authority)
    assert verdict == "REVIEW" and reason == "pass_candidate_held" and held


@pytest.mark.parametrize("task", ["anomaly", "text_reading", "image_enhancement", "classification"])
@pytest.mark.parametrize("authority", ["manager_release", "unverified_pass"])
def test_a_stored_release_is_ignored_where_the_exception_does_not_exist(task, authority):
    verdict, reason, held = pass_invariant.decide(task, verdict="OK", reason=None, authority=authority)
    assert verdict == "REVIEW" and held
    assert pass_invariant.decide(task, verdict="OK", reason=None, authority="verified") == ("OK", None, False)


@pytest.mark.parametrize("task", ["classification", "detection", "segmentation", "anomaly", "text_reading", "image_enhancement"])
@pytest.mark.parametrize("rule", ["manager_exception", "legacy_allowance"])
def test_a_result_that_names_a_release_as_its_rule_is_held_with_or_without_a_field_assignment(task, rule):
    # The invariant does not need a field assignment (a text-reading result has none): the rule the result carries is
    # enough, and it is consulted for every task type.
    result = dict(verdict="OK", reason=None, passCriterion=dict(rule=rule))
    pass_invariant.enforce(result, task)
    assert result["verdict"] == "REVIEW" and result["reason"] == "pass_candidate_held" and result["heldModelGood"]
    item = dict(verdict="합격", reasons=[], policy=dict(passCriterion=dict(rule=rule)))
    pass_invariant.enforce_line(item, task)
    assert item["verdict"] == "재검" and item["reasons"] == ["pass_candidate_held"]
    fine = dict(verdict="OK", reason=None, passCriterion=dict(rule="stored_evaluation"))
    assert pass_invariant.enforce(fine, task)["verdict"] == "OK"


def test_other_verdicts_pass_through_the_invariant_untouched():
    for verdict in ("NG", "REVIEW"):
        assert pass_invariant.decide("anomaly", verdict=verdict, reason="miss_bound_exceeded",
                                     authority="manager_release") == (verdict, "miss_bound_exceeded", False)


def test_result_and_line_item_are_both_enforced():
    result = dict(verdict="OK", reason="miss_bound_exceeded", fieldAssignment=dict(passAuthority="unverified_pass"))
    pass_invariant.enforce(result, "classification")
    assert result["verdict"] == "REVIEW" and result["reason"] == "pass_candidate_held" and result["heldModelGood"]
    item = dict(verdict="합격", reasons=["miss_bound_exceeded"], fieldAssignment=dict(passAuthority="held", automaticPass=True))
    pass_invariant.enforce_line(item, "detection")
    assert item["verdict"] == "재검" and not item["fieldAssignment"]["automaticPass"]
    released = dict(verdict="합격", reasons=["miss_bound_exceeded"], fieldAssignment=dict(passAuthority="manager_release"))
    pass_invariant.enforce_line(released, "detection")
    assert released["verdict"] == "재검" and released["reasons"] == ["pass_candidate_held"]


@pytest.mark.parametrize("reason", ["model_not_ready", "training_history_unavailable"])
def test_a_model_that_is_not_ready_passes_nothing(reason):
    """R379, row 22, and R384: the third list that has to know a reason with which no photo was judged."""
    for verdict in ("OK", "REVIEW"):
        assert pass_invariant.decide("classification", verdict=verdict, reason=reason, authority=None) == (
            "REVIEW", reason, False)
    item = dict(verdict="합격", reasons=[reason])
    assert pass_invariant.enforce_line(item, "classification") == dict(verdict="재검", reasons=[reason])


def test_a_photo_of_a_model_that_is_not_ready_was_judged_in_no_list():
    """R385, row 31: the reason alone says it, without the flag an ordinary record carries beside it."""
    import json
    import sqlite3

    from backend.api.v2 import inspection, inspection_counts, training_options

    def places(reason):
        result = dict(verdict="OK", prediction="OK", confidence=.97, reason=reason)
        with sqlite3.connect(":memory:") as db:
            db.executescript("create table photos(id,decision,result); create table evidence(pid,details);")
            db.execute("insert into photos values(1,null,?)", (json.dumps(result),))
            inspection_counts._create_status_view(db)
            shown = db.execute("select json_extract(bucket,'$'), pending from status_values").fetchone()
        return inspection.failed(result), shown, training_options._scorable("classification", result)

    assert places("model_not_ready") == (True, ("REVIEW", 1), False)
    assert places(None) == (False, ("OK", 0), True)


@pytest.mark.parametrize("task", ["classification", "detection", "segmentation", "anomaly", "text_reading", "image_enhancement"])
@pytest.mark.parametrize("model", [None, "resnet50", "patch_resnet", "oriented_yolox_tiny"])
def test_no_type_and_no_model_has_an_exception(task, model):
    entry = dict(trainingOptions=dict(model=model)) if model else {}
    code, message = exception_policy.refusal(dict(task=task), entry)
    assert code == ("exception_miss_bound_exceeded" if task == "classification" else "exception_unavailable")
    assert message
    assert {"text_reading": "문자 읽기", "image_enhancement": "이미지 개선"}.get(task, "") in message
    # The dialog offers nothing and says why, whatever the evaluation shows.
    jobs = dict(jobs=dict(m={}))
    for facts in (dict(split="test", defects=40, missed=0), dict(split="test", defects=3, missed=3), dict(defects=0), None):
        shown = exception_policy.describe(dict(task=task), jobs, "m", dict(facts=facts))
        assert shown == dict(exceptionAvailable=False, exceptionNotice=message)
    assert exception_policy.describe(dict(task=task), jobs, None, {}) == {}
    with pytest.raises(Exception) as refused:
        exception_policy.require_available(dict(task=task), jobs, "m")
    assert refused.value.code == code


@pytest.mark.parametrize("task", ["classification", "detection", "segmentation", "anomaly", "text_reading"])
def test_withdrawal_turns_off_every_stored_release_in_every_type_and_counts_them(task):
    meta = dict(activeModelId="m", goodOnlyStartingMode="pass_while_unverified",
                autoPassException=dict(modelId="m", enabled=True, reason="x"),
                autoOkOverride=dict(modelId="m", enabled=True), legacyUnverifiedPass=True)
    assert exception_policy.withdraw(dict(task=task), meta, {})
    assert meta["goodOnlyStartingMode"] == "hold_until_verified"
    assert "autoPassException" not in meta and "autoOkOverride" not in meta and not meta.get("legacyUnverifiedPass")
    assert meta["exceptionWithdrawal"]["modelId"] == "m"
    assert meta["exceptionWithdrawal"]["releases"] == 4   # starting mode, exception, release, legacy allowance
    assert meta["passCriterionHistory"][-1]["allowException"] is False
    # Nothing stored: nothing recorded.
    assert not exception_policy.withdraw(dict(task=task), meta, {})
    assert meta["exceptionWithdrawal"]["releases"] == 4
    # Another restore later adds to the count the administrator sees.
    meta["autoPassException"] = dict(modelId="m", enabled=True, reason="y")
    assert exception_policy.withdraw(dict(task=task), meta, {})
    assert meta["exceptionWithdrawal"]["releases"] == 5
    assert meta["exceptionWithdrawal"]["reason"] == (
        exception_policy.MISS_BOUND if task == "classification" else exception_policy.WITHDRAWN)


def _anomaly_project(app, api, name):
    pid = create(api, name, "anomaly")
    project = _project(app, pid)
    (Path(project["models_dir"]) / "job_a").mkdir(parents=True)
    with store.transaction(project) as state:
        store.add_job(state, "job_a", "training", last_state="done")
    mark_designated(app.state.project_dir, pid, "job_a")
    return pid, project


def test_the_exception_is_refused_at_the_api_for_anomaly_and_upgrade_withdraws_an_old_one(server):
    app, api = server
    pid, project = _anomaly_project(app, api, "이상 탐지 예외")
    base = f"/api/v2/projects/{pid}"
    status = api.get(base + "/operations-status").json()
    assert status["passCriterion"]["exceptionAvailable"] is False
    assert status["passCriterion"]["exceptionNotice"]
    answer = api.put(base + "/pass-criterion", json=dict(
        expectedModelId="job_a", expectedRevision=status["passCriterionRevision"], allowException=True,
        reason="평가를 확인했습니다.", confirmation="자동 합격 허용"))
    assert answer.status_code == 409 and answer.json()["code"] == "exception_unavailable"
    settings = api.get(base + "/review/field-settings").json()
    answer = api.put(base + "/review/field-settings", json=dict(settings, goodOnlyStartingMode="pass_while_unverified"))
    assert answer.status_code == 409 and answer.json()["code"] == "exception_unavailable", answer.text

    # A project saved by an earlier version carries an enabled exception and the open starting mode.
    with store.transaction(project) as state:
        state["autoPassException"] = dict(modelId="job_a", enabled=True, reason="이전 버전", writtenReason="이전 버전",
                                          actor="test", at=1.0, ruleRevision=0)
        state["goodOnlyStartingMode"] = "pass_while_unverified"
    assert designation.withdraw_unavailable_exceptions(project)
    state = store.read_state(project)
    assert not (state.get("autoPassException") or {}).get("enabled")
    assert state["goodOnlyStartingMode"] == "hold_until_verified"
    notice = api.get(base + "/operations-status").json()["exceptionWithdrawal"]
    assert notice["modelId"] == "job_a" and "해제" in notice["message"] and notice["heldOpenCount"] == 0
    assert notice["releasesWithdrawn"] == 2   # the written exception and the open starting mode
    assert not designation.withdraw_unavailable_exceptions(project)   # nothing left to withdraw


def _classification_project(app, api, name):
    pid = create(api, name, "classification")
    project = _project(app, pid)
    (Path(project["models_dir"]) / "job_k").mkdir(parents=True)
    with store.transaction(project) as state:
        store.add_job(state, "job_k", "training", last_state="done")
    mark_designated(app.state.project_dir, pid, "job_k")
    return pid, project


def test_classification_exception_is_refused_at_both_api_routes_and_not_offered(server, monkeypatch):
    # Decision: no manager exception or release turns a miss_bound_exceeded row into a pass, in any model type.
    # A classification row is held on that reason until evidence meets the bound, so the control is not offered and
    # the server refuses the calls even when the evaluation itself has plenty of defect photos and no misses.
    app, api = server
    pid, project = _classification_project(app, api, "분류 예외")
    base = f"/api/v2/projects/{pid}"
    monkeypatch.setattr(designation, "stored_pass_facts", lambda *args, **kw: dict(
        split="test", total=200, defects=100, missed=0, overcalls=0, missedLocations=None))
    status = api.get(base + "/operations-status").json()
    assert status["passCriterion"]["exceptionAvailable"] is False
    assert "합격시킬 수 없습니다" in status["passCriterion"]["exceptionNotice"]
    answer = api.put(base + "/pass-criterion", json=dict(
        expectedModelId="job_k", expectedRevision=status["passCriterionRevision"], allowException=True,
        reason="평가를 확인했습니다.", confirmation="자동 합격 허용"))
    assert answer.status_code == 409 and answer.json()["code"] == "exception_miss_bound_exceeded", answer.text
    from backend.api.v2 import routes
    monkeypatch.setattr(routes, "_model", lambda *args, **kw: {})   # the stub model has no training receipt
    direct = api.put(base + "/models/job_k/auto-ok", json=dict(
        enabled=True, writtenReason="담당자가 확인했습니다.", reason="miss_bound_exceeded", threshold=.5))
    assert direct.status_code == 409 and direct.json()["code"] == "exception_miss_bound_exceeded", direct.text
    settings = api.get(base + "/review/field-settings").json()
    mode = api.put(base + "/review/field-settings", json=dict(settings, goodOnlyStartingMode="pass_while_unverified"))
    assert mode.status_code == 409 and mode.json()["code"] == "exception_miss_bound_exceeded", mode.text
    state = store.read_state(project)
    assert not (state.get("autoPassException") or {}).get("enabled") and not (state.get("autoOkOverride") or {}).get("enabled")


def test_upgrade_turns_off_stored_classification_releases_and_shows_how_many(server):
    app, api = server
    pid, project = _classification_project(app, api, "분류 예외 업그레이드")
    base = f"/api/v2/projects/{pid}"
    with store.transaction(project) as state:
        state["autoPassException"] = dict(modelId="job_k", enabled=True, reason="이전 버전", writtenReason="이전 버전",
                                          actor="test", at=1.0, ruleRevision=0)
        state["autoOkOverride"] = dict(modelId="job_k", enabled=True, reason="miss_bound_exceeded", threshold=.5,
                                       writtenReason="이전 버전", actor="test", at=1.0)
    assert designation.withdraw_unavailable_exceptions(project)
    state = store.read_state(project)
    assert not (state.get("autoPassException") or {}).get("enabled")
    assert not (state.get("autoOkOverride") or {}).get("enabled")
    notice = api.get(base + "/operations-status").json()["exceptionWithdrawal"]
    assert notice["modelId"] == "job_k" and notice["releasesWithdrawn"] == 2
    assert notice["message"] == exception_policy.MISS_BOUND
    criterion = api.get(base + "/operations-status").json()["passCriterion"]
    assert criterion["rule"] == "held" and criterion["exceptionEnabled"] is False
    assert not designation.withdraw_unavailable_exceptions(project)   # nothing left to withdraw


@pytest.mark.parametrize("dense", [False, True])
def test_no_stored_exception_or_release_opens_a_miss_bound_exceeded_row(dense):
    # Gate level: the same evidence and the stored approvals that used to open the row now leave it held.
    facts = dict(independentDefects=12, independentMisses=0, missRateUpper95=None, threshold=.8,
                 reason="miss_bound_exceeded", onlyGoodCalibration=True, dense=dense)
    cfg = evidence.configuration("m", facts, dict(activeModelId="m", fieldAuditPercent=100, **WATCH_OFF))
    exception = dict(modelId="m", enabled=True, reason="서면 예외", ruleRevision=0)
    override = dict(enabled=True, modelId="m", threshold=cfg["cutoff"], reason="miss_bound_exceeded",
                    independentDefects=0, independentMisses=0, missRateTarget=cfg["target"])
    for approvals in (dict(managerException=exception), dict(override=override),
                      dict(managerException=exception, override=override), dict(mode="pass_while_unverified")):
        gate = evidence.permission(dict(cfg, **approvals), evidence.empty())
        assert gate["reason"] == "miss_bound_exceeded" and gate["reviewAllNormal"], (dense, approvals)
        assert gate["autoOkOverride"] is None and not gate["verified"]
    # Evidence that meets the bound still opens it: that is the way out.
    enough = dict(evidence.empty(), caught=97)
    assert not evidence.permission(dict(cfg, managerException=exception), enough)["reviewAllNormal"]


def test_the_stored_evaluation_never_allows_an_exception_to_a_detection_model(server, monkeypatch):
    # Detection and segmentation had a stored-evaluation exception; it is gone, whatever the evaluation holds.
    app, api = server
    pid = create(api, "예외 없음", "detection")
    project = _project(app, pid)
    (Path(project["models_dir"]) / "job_c").mkdir(parents=True)
    with store.transaction(project) as state:
        store.add_job(state, "job_c", "training", last_state="done")
    mark_designated(app.state.project_dir, pid, "job_c")
    base = f"/api/v2/projects/{pid}"
    for facts in (None, dict(split="val", total=8, defects=4, missed=1, overcalls=0, missedLocations=None),
                  dict(split="val", total=8, defects=4, missed=0, overcalls=0, missedLocations=None)):
        monkeypatch.setattr(designation, "stored_pass_facts", lambda *args, facts=facts, **kw: facts)
        revision = api.get(base + "/operations-status").json()["passCriterionRevision"]
        refused = api.put(base + "/pass-criterion", json=dict(
            expectedModelId="job_c", expectedRevision=revision, allowException=True,
            reason="평가를 확인했습니다.", confirmation="자동 합격 허용"))
        assert refused.status_code == 409 and refused.json()["code"] == "exception_unavailable", refused.text
        shown = api.get(base + "/operations-status").json()["passCriterion"]
        assert shown["exceptionAvailable"] is False and shown["exceptionNotice"]
    assert not (store.read_state(project).get("autoPassException") or {}).get("enabled")


# --- F2: a sampled group never stands for dozens of photos -----------------------------------------------------------

def test_a_large_visual_group_is_split_into_small_groups_that_are_still_one_unit(tmp_path):
    cfg = config()
    sizes = {}
    with ledger.connection(tmp_path) as db:
        bundles = []
        for i in range(23):
            assignment = evidence.assign(db, cfg, f"photo-{i}", None, "run", "0000", False, True)
            bundles.append(assignment["bundle"])
            if i >= evidence.BUNDLE_PHOTO_CAP:
                assert assignment["linkedBundles"], "a later group stays linked to the group it matched visually"
            ledger.save(db, dict(decisionId=f"p{i}", time=f"{i:03}", modelId="m", reasons=[], photoHash=f"photo-{i}",
                                 overrideHistory=[], fieldAssignment=assignment, runId="run", rowId=f"p{i}"))
        for bundle in bundles:
            sizes[bundle] = sizes.get(bundle, 0) + 1
    assert len(sizes) == 5 and max(sizes.values()) == evidence.BUNDLE_PHOTO_CAP   # 5+5+5+5+3
    assert sorted(sizes.values()) == [3, 5, 5, 5, 5]


# --- F3: large photos are priced before the start -----------------------------------------------------------------

def test_tile_count_and_time_range_for_large_photos_and_the_warning_threshold():
    assert training_cost.tiles_per_photo(224, 224) == 1
    assert training_cost.tiles_per_photo(5472, 3648) > 300   # combined grid plus the whole photo
    state = dict(photos={f"p{i}": dict(label="good", width=5472, height=3648) for i in range(40)})
    large = training_cost.estimate(state)
    assert large["tilesPerPhoto"] > 300 and large["warning"] and "조각" in large["warning"]
    assert large["trainingSecondsLow"] < large["trainingSecondsHigh"]
    assert large["inspectionSecondsPerPhotoHigh"] > 10
    small = training_cost.estimate(dict(photos={f"p{i}": dict(label="good", width=640, height=480) for i in range(40)}))
    assert small["warning"] is None and small["tilesPerPhoto"] < 20
    assert training_cost.estimate(dict(photos={})) is None


def test_the_training_screen_data_carries_the_large_photo_estimate(server):
    _, api = server
    pid = create(api, "큰 사진", "anomaly")
    base = f"/api/v2/projects/{pid}"
    data = api.get(base + "/training/estimate").json()
    assert data["largePhotos"] is None and data["designationBlocker"] is None and data["conflictingDuplicates"] is None


# --- F4: a scratch detection model is started only after reading why it cannot be designated -------------------------

def test_scratch_detection_training_asks_for_confirmation_and_names_the_way_out(server):
    _, api = server
    pid = create(api, "사전 학습 파일 없음", "detection")
    base = f"/api/v2/projects/{pid}"
    plan = api.get(base + "/training/estimate").json()
    blocker = plan["designationBlocker"]
    if blocker is None:      # an approved file is registered on this machine: nothing to confirm
        pytest.skip("an approved pretrained file is registered here")
    assert blocker["code"] == "pretrained_required" and "등록" in blocker["howToRegister"]
    assert "불량을 거의 찾지 못할 수 있으며" in blocker["message"]      # the rule, and the measured fact beside it
    refused = api.post(base + "/training", json={"speed": "fast"})
    assert refused.status_code in (409, 422)
    if refused.status_code == 409:
        assert refused.json()["code"] == "confirmation_required"


def test_only_detection_says_what_was_measured_without_the_file(monkeypatch):
    from backend.api.v2 import routes
    from backend.engine import training_recipes
    scratch = dict(initialization="scratch")
    monkeypatch.setattr(training_recipes, "initialization", lambda task, options: scratch)
    detection, segmentation = (routes._designation_blocker(task)["message"] for task in ("detection", "segmentation"))
    assert detection == f"{segmentation} {routes.DETECTION_FROM_NOTHING}"
    scratch.update(initialization="pretrained")
    assert routes._designation_blocker("detection") is None


# --- F8: a photo that cannot be a part is a suspected capture fault, and never passes -------------------------------

def _gray(value, size=64):
    buffer = io.BytesIO()
    Image.new("L", (size, size), value).save(buffer, "PNG")
    return buffer.getvalue()


def _noisy(size=64):
    import numpy as np

    pixels = np.random.default_rng(1).integers(0, 255, (size, size), dtype=np.uint8)
    buffer = io.BytesIO()
    Image.fromarray(pixels, "L").save(buffer, "PNG")
    return buffer.getvalue()


def test_flat_or_wildly_out_of_range_photos_are_suspected_capture_faults():
    facts = dict(threshold=.5, failThreshold=.9)
    assert capture_fault(.2, facts, _gray(120)) == "flat_image"
    assert capture_fault(.9999, facts, _noisy()) == "score_out_of_range"
    assert capture_fault(.8, facts, _noisy()) is None
    assert capture_fault(None, facts, b"not a photo") is None


# --- F7: a label upload over the limit names the registered-folder route ---------------------------------------------

def test_label_upload_over_the_limit_names_the_registered_folder_route(server, monkeypatch):
    import json

    from backend.api.v2 import routes

    _, api = server
    pid = create(api, "큰 이름표 묶음", "detection")
    monkeypatch.setattr(routes, "MAX_UPLOAD_BYTES", 20)
    answer = api.post(f"/api/v2/projects/{pid}/label-imports",
                      params={"options": json.dumps(dict(format="yolo", reviewed=False))},
                      files=[("files", ("a.png", png()))], data={"relativePaths": ["images/a.png"]})
    assert answer.status_code == 413 and answer.json()["code"] == "too_large"
    assert "서버에 등록한 폴더" in answer.json()["message"]
    assert answer.json()["details"]["scope"] == "upload"
