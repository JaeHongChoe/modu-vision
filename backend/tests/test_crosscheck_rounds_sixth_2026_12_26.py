"""여섯 번째 검토에서 확인한 사례. 학습 계획은 엔진을 실행하기 전에 확인합니다."""
import json
import sqlite3

import pytest

from backend.api.v2 import decision_reasons, decision_records, routes, store, training_options
from backend.tests.test_reason_of_the_photo import (
    _edit_policy, _report, _run_file, inspected, server,  # noqa: F401
)
from backend.tests.test_search_the_server_chooses import _search, ready  # noqa: F401
from backend.tests.test_line_pass_stop_2026_12_22 import (
    change_record, line, listed, outputs, own_pass, reviewers, sender, team,  # noqa: F401
)


def _large(ready, fast=True, other=False):
    return ready(fast=fast, other=other, fine=False, photos=5236,
                 split=lambda i: "train" if i < 5196 else ("val", "test")[i // 2 % 2])


def test_automatic_competitors_need_an_installed_file(ready, monkeypatch):
    api, project, path = _large(ready)
    monkeypatch.setenv("MODU_GETITUNE_PRETRAINED", "1")
    answer = api.post(path, json={"candidateBudget": 4, "speed": "precise"})
    candidates = answer.raise_for_status().json()["candidates"]
    assert not training_options.starts_from_file("efficientnet_b0")
    assert len(candidates) == 1


def test_default_cannot_use_a_missing_file(ready, monkeypatch):
    api, project, path = _large(ready, fast=False)
    monkeypatch.setenv("MODU_GETITUNE_PRETRAINED", "1")
    checked = api.post(path + "/preflight", json={})
    checked.raise_for_status()
    default = routes._training_request(None, project, "fast", input_state=store.read_state(project))
    assert not default.config_overrides["pretrained"] and checked.json()["fromNothing"]


def test_named_search_must_not_accept_a_missing_file(ready):
    api, project, path = ready(fast=False, other=True, fine=False)
    named = [{"model": model, "inputSize": 128} for model in ("efficientnet_b0", "efficientnet_b3")]
    answer = _search(api, path, maxRuns=2, candidates=named)
    assert answer.status_code == 202
    rows = answer.json()["candidates"]
    assert [r["options"]["model"] for r in rows] == [m["model"] for m in named]
    for row, expected in zip(rows, (True, False)):
        option = training_options.Advanced(**row["options"])
        assert training_options.starts_from_file(option.model) is expected
        assert _resolved(project, option)["pretrained"] is expected
        facts = api.post(path + "/estimate", json={"advanced": row["options"]}).raise_for_status().json()
        assert (facts.get("fromNothing") or {}).get("reason") == (None if expected else "file_missing")


def _resolved(project, option, speed="fast"):
    config = routes._training_request(None, project, speed, model=option.model or "recipe",
                                      advanced=option, input_state=store.read_state(project))
    return training_options.resolve("classification", option, config.config_overrides, "cpu")


def test_estimate_separates_the_two_default_models(ready, monkeypatch):
    from backend.api.v2 import durations

    api, _, path = _large(ready)
    estimate = path + "/estimate"
    saved = durations.estimate

    def record(request, project_id, basis, *device):
        durations.record(request, project_id, "first", basis, 123)
        return saved(request, project_id, basis, *device)

    catalogue = path + "/catalogue"
    assert api.get(catalogue).raise_for_status().json()["default"] == "frozen_resnet18"
    with monkeypatch.context() as patch:
        patch.setattr(durations, "estimate", record)
        assert api.get(estimate).raise_for_status().json()["estimatedSeconds"] == 123
    available = training_options.available
    monkeypatch.setattr(training_options, "available", lambda m: m == "efficientnet_b0" or available(m))
    assert api.get(catalogue).raise_for_status().json()["default"] == "efficientnet_b0"
    assert api.get(estimate).raise_for_status().json()["estimatedSeconds"] is None


@pytest.mark.parametrize("device", ["cpu", "cuda:0"])
@pytest.mark.parametrize("model", ["frozen_resnet18", "efficientnet_b0", "efficientnet_b3"])
def test_duration_basis_matches_the_engine_start(server, monkeypatch, device, model):
    import sys
    from types import SimpleNamespace
    from backend.api import routes_training
    from backend.api.v2 import durations
    from backend.tests.test_api_v2 import create, imported, wait
    from backend.tests.test_crosscheck_verdict import project_of

    app, api = server
    pid = create(api)
    imported(api, pid)
    project = project_of(app, pid)
    path = f"/api/v2/projects/{pid}/training"
    monkeypatch.setenv("MODU_GETITUNE_PYTHON", sys.executable)
    monkeypatch.delenv("MODU_GETITUNE_PRETRAINED", raising=False)
    monkeypatch.setattr(app.state, "v2_training_profile", "product")
    monkeypatch.setattr(routes, "_getitune_device", lambda *args, **kwargs: device)
    monkeypatch.setattr(routes, "_duration_device", lambda *args: durations.device_kind(device))
    monkeypatch.setattr(training_options, "frozen_available", lambda: model == "frozen_resnet18")
    monkeypatch.setattr(training_options, "available", lambda name: name == model)
    asked, launched = [], []
    estimate = durations.estimate

    def observe(request, project_id, basis, *args):
        asked.append(dict(basis))
        return estimate(request, project_id, basis, *args)

    def start(config, request):
        launched.append(config.config_overrides)
        raise routes.ApiV2Error(409, "test_stop", "학습 시작 요청을 확인했습니다.")

    monkeypatch.setattr(durations, "estimate", observe)
    monkeypatch.setattr(routes_training, "start_training", start)
    api.get(path + "/estimate").raise_for_status()
    before, = asked
    job = api.post(path, json={"candidateBudget": 1}).raise_for_status().json()["id"]
    assert wait(api, pid, job)["state"] == "failed"  # the stand-in stops before any computation
    config, = launched
    basis = store.job_entry(project, job)["durationBasis"]
    assert basis == dict(before, device=durations.device_kind(device))
    assert basis["model"] == config["backbone"] == model
    assert config["getitune_device"] == device

    # A pre-upgrade job finishes now. Its duration is kept verbatim but cannot supply the new estimate.
    old = dict(basis)
    del old["model"]
    current = dict(durationBasis=old)
    request = SimpleNamespace(app=app)
    routes._record_training_duration(request, project, job + "_old", current, dict(elapsedSeconds=999, finishedAt=1))
    assert current["durationRecorded"] and estimate(request, pid, old)["estimatedSeconds"] == 999
    assert api.get(path + "/estimate").raise_for_status().json()["estimatedSeconds"] is None
    durations.record(request, pid, job + "_new", basis, 45)
    for answer in (api.get(path + "/estimate"), api.post(path + "/estimate?validationOnly=false", json={})):
        result = answer.raise_for_status().json()
        assert result["estimatedSeconds"] == 45 and result["basis"]["model"] == model


def test_model_not_ready_belongs_to_both_unjudged_sets():
    from backend.api.v2 import pass_invariant
    from backend.tests import test_field_tally_2026_12_24 as tally, test_line_timing as timing

    assert "model_not_ready" in decision_reasons.MESSAGES
    assert "model_not_ready" in timing.FAILURES & tally.NOT_JUDGED & set(pass_invariant.FAILURES)


def test_manual_candidate_displays_its_own_size(ready):
    api, project, path = _large(ready)
    models = api.get(path + "/catalogue").raise_for_status().json()["models"]
    light = next(m for m in models if m["model"] == "efficientnet_b0")
    choice = training_options.Advanced(model=light["model"])
    defaults = routes._training_request(None, project, "fast", model=choice.model,
                                        input_state=store.read_state(project), advanced=choice).config_overrides
    options = training_options.resolve("classification", choice, defaults, "cpu")
    _, size = training_options.memory_inputs("classification", options, defaults)
    assert light["defaults"]["inputSize"] == size


def test_other_reasons_have_sentences():
    # routes._predict_photo, _anomaly_predict, line_inference._infer, inspection의 사진별 처리 오류
    # unsupported_model은 라인에서는 HTTP 오류로 거절합니다.
    codes = {"model_deleted", "not_found", "line_model_mode", "enhancement_mismatch", "unsupported_model",
             "learned_enhancement_requires_review", "calibration_processing_failed",
             "insufficient_good_score_variation"}
    assert not codes.difference(decision_reasons.MESSAGES)


def test_every_server_reason_has_its_own_sentence():
    from backend.api.v2 import pass_stops

    for code in pass_stops.REASONS:
        assert decision_reasons.MESSAGES.get(code, "").strip(), code
        assert decision_reasons.reason_message(code) != "서버가 알려 준 이유 코드입니다.", code


def _reasons(project, reasons):
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("update mes.decisions set body=json_set(body,'$.reasons',json(?)) "
                   "where json_extract(body,'$.name')='10.png'", (json.dumps(reasons),))
        db.commit()


def test_malformed_reasons_do_not_erase_a_recheck_explanation(inspected):
    api, project, base, _, _ = inspected
    _reasons(project, [["pass_candidate_held"]])
    rows = api.get(base + "/decisions").raise_for_status().json()["items"]
    row = next(r for r in rows if r["name"] == "10.png")
    assert row["verdict"] == "재검" and row["reasonDetails"]


def test_changed_evidence_cannot_become_an_ordinary_review(inspected):
    api, project, base, _, _ = inspected

    def kind(reasons):
        _reasons(project, reasons)
        rows = api.get(base + "/review").raise_for_status().json()["items"]
        return next(r["kind"] for r in rows if r["photoName"] == "10.png")

    if kind(["changed_evidence"]) != "blocked":
        raise RuntimeError("대조군이 차단되지 않았습니다.")
    assert kind("changed_evidence") == "blocked"


def test_old_sorting_does_not_restore_a_label_on_changed_evidence():
    record = dict(verdict="재검", reasons="changed_evidence", humanVerdict="A")
    decision_records.sorting_result(record)
    assert record["verdict"] == "재검"


def test_unrecorded_misses_are_not_zero(inspected):
    api, project, base, run, _ = inspected
    _edit_policy(project, passCriterion={"rule": "held", "facts": {"defects": 5}})
    status, page = _report(api, base, run)
    assert status == "completed" and "비교 불량 사진 5장 중 놓친 불량 0장" not in page


def test_field_verification_requires_boolean_true(inspected):
    api, project, base, run, _ = inspected
    _edit_policy(project, noCutoffReason=None, verified="false")
    status, page = _report(api, base, run)
    assert status == "completed" and "불량을 놓치는 비율 목표 충족" not in page


def test_damaged_exception_is_not_normal_permission(inspected):
    from backend.api.v2.report_cover import status_text

    api, project, base, run, _ = inspected
    _edit_policy(project, automaticPassSuspended=False, autoOkOverride=None,
                 passCriterion={"rule": ["manager_exception"], "reason": "한시적 예외"})
    status, page = _report(api, base, run)
    assert status == "completed" and status_text("open") not in page


@pytest.mark.usefixtures("opened_release")
def test_a_field_stop_survives_a_policy_of_the_wrong_type(sender, monkeypatch):
    from backend.api.v2 import field_evidence, line_answers

    # 과거에 허용되던 자동 합격을 한 번 기록하고 출하판의 라인 응답 제한을 복구합니다.
    api, base, project, infer, _ = sender
    first = infer("sample").raise_for_status().json()
    monkeypatch.setattr(line_answers, "PASS_RELEASED", False)
    read = field_evidence.read
    monkeypatch.setattr(field_evidence, "read", lambda *a, **kw: dict(
        read(*a, **kw), observedPassMiss=True, unmeasuredPassMiss=True))
    before = listed(api, base, first)
    if before["verdict"] != "재검" or before["reasons"] != ["unmeasured_pass_miss"]:
        raise RuntimeError(before["reasons"])
    change_record(project, first["decisionId"], "json_set(body,'$.policy',json('false'))")
    rows = api.get(base + "/decisions?limit=1000&format=jsonl").raise_for_status().text.splitlines()
    saved = next(r for r in map(json.loads, rows) if r["decisionId"] == first["decisionId"])
    assert (*outputs(api, base, first["decisionId"]), saved["verdict"]) == ("재검", "재검", "재검")


@pytest.mark.usefixtures("opened_release")
def test_an_explicit_reject_in_broken_reasons_blocks_a_line_pass(sender, monkeypatch):
    from backend.api.v2 import line_answers

    api, base, project, infer, _ = sender
    first = infer("sample").raise_for_status().json()
    monkeypatch.setattr(line_answers, "PASS_RELEASED", False)
    change_record(project, first["decisionId"], """json_set(body,'$.reasons',json('["NG",["x"]]'))""")
    assert "합격" not in outputs(api, base, first["decisionId"])


@pytest.mark.usefixtures("opened_release")
def test_a_replay_with_an_unreadable_policy_returns_review(sender, monkeypatch):
    from fastapi.exceptions import ResponseValidationError
    from backend.api.v2 import line_answers

    _, _, project, infer, _ = sender
    first = infer("sample").raise_for_status().json()
    monkeypatch.setattr(line_answers, "PASS_RELEASED", False)
    change_record(project, first["decisionId"], "json_set(body,'$.policy',json('false'))")
    try:
        answer = infer("sample")
    except ResponseValidationError as error:
        if error.errors()[0]["loc"][-1] != "policy":
            raise
        raise AssertionError("잘못 저장된 정책이 응답에 그대로 남았습니다.") from error
    assert answer.status_code == 200 and answer.json()["verdict"] == "재검"


def test_non_object_evaluation_does_not_take_the_inspection_report(inspected):
    api, project, base, run, _ = inspected
    _edit_policy(project, passCriterion={"rule": "held", "facts": [[1]]})
    assert _report(api, base, run)[0] == "completed"


def _photo_result(project, **fields):
    with sqlite3.connect(_run_file(project)) as db:
        result = json.loads(db.execute("select result from photos where id=1").fetchone()[0])
        db.execute("update photos set result=? where id=1", (json.dumps(dict(result, **fields)),))


def test_a_bad_photo_rule_keeps_the_report(inspected):
    api, project, base, run, _ = inspected
    _photo_result(project, passCriterion={"rule": [["held"]]})
    assert _report(api, base, run)[0] == "completed"


def test_a_bad_photo_reason_keeps_the_page(inspected):
    api, project, _, run, _ = inspected
    _photo_result(project, reason=[["pass_candidate_held"]])
    page = api.get(run + "/photos")
    assert page.status_code == 200 and len(page.json()["items"]) == 3


def test_invalid_override_does_not_take_the_report(inspected):
    api, project, base, run, _ = inspected
    _edit_policy(project, autoOkOverride=True)
    assert _report(api, base, run)[0] == "completed"


def test_invalid_field_reason_does_not_take_the_report(inspected):
    api, project, base, run, _ = inspected
    _edit_policy(project, noCutoffReason=None, verified=False, fieldReason=[["overdue_audit"]])
    assert _report(api, base, run)[0] == "completed"


@pytest.mark.usefixtures("opened_release")
def test_queue_names_a_record_with_a_number_among_its_reasons_as_unreadable(team, monkeypatch):
    """No page is taken from anybody, and a damaged record is never shown with the reason that is left of it."""
    from fastapi.exceptions import ResponseValidationError
    from backend.api.v2 import inspection, line_inference
    from backend.tests.test_operating_model import judged_by
    from backend.tests.test_reason_of_the_photo import goodbad, login, model_pass, png, stand_in

    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "라인 재검 사유")
    stand_in(monkeypatch, model_pass)
    spec = inspection.freeze_policy(project, "model")
    spec["modelFingerprint"] = judged_by(project, "model")["modelFingerprint"]
    spec["policy"].update(automaticPassSuspended=True, normalLabel="OK", noCutoffReason="more_than_two_labels")
    monkeypatch.setattr(line_inference, "prepare_line_model", lambda *args: (spec, None, "runtime"))
    key = api.post(base + "/inference-keys", json={"name": "라인"}).raise_for_status().json()["key"]
    answer = api.post(base + "/models/operating/infer", files={"file": ("part.png", png(), "image/png")},
                      headers={"Authorization": "Bearer " + key, "Idempotency-Key": "part"}).raise_for_status().json()
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("update mes.decisions set body=json_remove(json_set(body,'$.reasons',json(?),'$.photoHash',null),"
                   "'$.photo') where id=?", (json.dumps([12, "pass_candidate_held"]), answer["decisionId"]))
        db.commit()
    try:
        response = api.get(base + "/review")
    except ResponseValidationError as error:
        if error.errors()[0]["loc"][-1] != "reason":
            raise
        raise AssertionError("재검 사유가 숫자입니다.") from error
    assert response.status_code == 200 and response.json()["items"][0]["reason"] == "stored_unreadable"


def test_default_preflight_warns_if_features_cannot_fit(ready, monkeypatch):
    import psutil

    api, _, path = _large(ready)
    # 남은 메모리만 모의합니다. 실제로 메모리를 소진하거나 학습하지 않습니다.
    memory = psutil.virtual_memory()._replace(available=64 * 1024**2)
    monkeypatch.setattr(psutil, "virtual_memory", lambda: memory)
    response = api.post(path + "/preflight", json={})
    if response.status_code in (409, 422, 507):
        return
    checked = response.raise_for_status().json()
    assert checked["status"] == "insufficient" or (checked.get("memory") or {}).get("fits") is False


def test_move_fixture_waits_for_the_background_measurement(tmp_path_factory, monkeypatch):
    import tarfile
    import threading
    from pathlib import Path

    from backend.api.v2 import model_timing
    from backend.tests.test_model_identity_after_a_move_2026_12_24 import installation

    # 같은 시험의 실제 백그라운드 작업을 백업 진입 지점까지만 늦춥니다.
    # 백업 직전 겹침 여부를 기록한 뒤에는 경쟁시키지 않고 측정을 끝까지 기다립니다.
    started, resume, ended = (threading.Event() for _ in range(3))
    measure, add = model_timing.measure, tarfile.TarFile.add
    overlap = []

    def paused(*args, **kwargs):
        started.set()
        resume.wait(5)
        try:
            return measure(*args, **kwargs)
        finally:
            ended.set()

    def at_backup(archive, name, *args, **kwargs):
        if Path(name).name == "server" and Path(archive.name).name == "kept.tar":
            overlap.append(started.is_set() and not ended.is_set())
            resume.set()
            model_timing._background.submit(lambda: None).result(timeout=60)
        return add(archive, name, *args, **kwargs)

    monkeypatch.setattr(model_timing, "measure", paused)
    monkeypatch.setattr(tarfile.TarFile, "add", at_backup)
    try:
        installation.__wrapped__(tmp_path_factory)
    finally:
        resume.set()
        model_timing._background.submit(lambda: None).result(timeout=60)
    if not overlap:
        raise RuntimeError("백업 관찰 지점을 확인하지 못했습니다.")
    assert overlap == [False]


# 일곱 번째 수정분 재검토. 외부 연결 없이 접수·대기·엔진 인계 시점을 구분합니다.


@pytest.mark.parametrize("door", ["single", "search"])
def test_explicit_missing_file_is_refused_before_acceptance(ready, monkeypatch, door):
    from backend.api.v2 import training_preparation

    api, _, path = ready(fast=False, other=True, fine=False)
    missing = {"model": "efficientnet_b3", "pretrained": True}
    if api.post(path + "/preflight", json={"advanced": missing}).status_code != 422:
        raise RuntimeError("시작 전 확인이 파일 없는 모델을 거절하지 않았습니다.")
    if door == "single":
        monkeypatch.setattr(training_preparation, "worker", lambda *args: False)
        response = api.post(path, json={"advanced": missing})
    else:
        response = _search(api, path, maxRuns=2, candidates=[{"model": "efficientnet_b0"}, missing])
    assert response.status_code in (409, 422), response.status_code


@pytest.mark.parametrize("automatic", [True, False], ids=["automatic", "search"])
@pytest.mark.parametrize("budget", [2, 4])
def test_queued_candidate_keeps_its_promised_start(ready, monkeypatch, automatic, budget):
    from backend.api.v2.errors import ApiV2Error

    api, project, path = ready(fast=True, other=True, fine=True)
    response = (api.post(path, json={"candidateBudget": budget}) if automatic
                else _search(api, path, maxRuns=budget))
    job = response.raise_for_status().json()
    # search_jobs.run이 대기 중인 두 번째 후보를 꺼낼 때처럼, 저장된 선택으로 학습 설정을 만듭니다.
    option = training_options.Advanced(**store.job_entry(project, job["id"])["candidates"][1]["options"])
    speed = "precise" if automatic and budget == 4 else "fast"
    before = _resolved(project, option, speed)
    if not before["pretrained"]:
        raise RuntimeError("파일을 사용하는 대조군이 필요합니다.")
    installed = training_options.available
    monkeypatch.setattr(training_options, "available", lambda m: m != before["model"] and installed(m))
    try:
        after = _resolved(project, option, speed)
    except ApiV2Error as error:
        if error.status not in (409, 422):
            raise
        return
    assert after["pretrained"] and training_options.available(after["model"]), (before, after)


def test_empty_light_checkpoint_is_not_an_installed_start(tmp_path, monkeypatch):
    monkeypatch.setenv("PRETRAINED_WEIGHTS_CACHE_DIR", str(tmp_path))
    monkeypatch.delenv("MODU_GETITUNE_PRETRAINED", raising=False)
    model = "efficientnet_b0"
    (tmp_path / training_options.CACHE_FILES[model]).touch()
    assert not training_options.starts_from_file(model)


@pytest.mark.parametrize("model", ["efficientnet_b0", "efficientnet_b3"])
def test_file_gone_at_engine_handoff(tmp_path, monkeypatch, model):
    from types import SimpleNamespace
    from backend.engine import getitune_adapter as adapter

    # 실제 설치 폴더는 건드리지 않습니다. 파일이 보이는지는 시작 알림에서 바뀝니다.
    present = {model}
    monkeypatch.setattr(training_options, "available", present.__contains__)
    monkeypatch.setattr(adapter, "ClassificationDataset", lambda *a, **k: SimpleNamespace(samples=[], classes=["NG", "OK"]))
    monkeypatch.setenv("MODU_GETITUNE_PYTHON", "/unused")
    handed = []

    class Intercepted(Exception):
        pass

    def intercept(*args, **kwargs):
        handed.append(json.loads((tmp_path / "getitune-input.json").read_text(encoding="utf-8")))
        raise Intercepted

    monkeypatch.setattr(adapter.subprocess, "Popen", intercept)
    config = dict(engine="getitune", epochs=1, batch_size=8, pretrained=True, getitune_device="cpu",
                  advanced=dict(model=model, pretrained=True))
    spec = dict(task="classification", preset="fast", dataset_path=str(tmp_path), output_dir=str(tmp_path),
                device="cpu", config_overrides=config)
    try:
        adapter.train(spec, SimpleNamespace(on_training_start=lambda info: present.clear()), None)
    except Intercepted:
        pass
    except RuntimeError as error:
        if "사전 학습 파일" not in str(error):
            raise
    assert not any(recipe["pretrained"] and model not in present for recipe in handed)


def test_form_batch_fits_the_training_split(ready):
    from backend.api.v2 import scratch_recipe

    api, project, path = ready(fast=True, other=True, photos=8,
                               split=lambda i: "train" if i < 4 else "val" if i < 6 else "test")
    count = scratch_recipe.training_photos(store.read_state(project))
    if count != 4:
        raise RuntimeError("학습 네 장과 검증·시험 각 두 장이 필요합니다.")
    models = api.get(path + "/catalogue").raise_for_status().json()["models"]
    shown = {m["model"]: m["defaults"]["batchSize"] for m in models if m["model"].startswith("efficientnet")}
    assert shown == {"efficientnet_b0": 4, "efficientnet_b3": 4}


@pytest.mark.usefixtures("opened_release")
def test_one_failure_reason_stops_a_replayed_pass(sender, monkeypatch):
    from backend.api.v2 import line_answers

    # 이전에 허용했던 자동 합격을 하나 남기고 현재의 라인 응답 제한을 복구합니다.
    api, base, project, infer, _ = sender
    first = infer("part").raise_for_status().json()
    if first["verdict"] != "합격":
        raise RuntimeError("과거 자동 합격 기록이 필요합니다.")
    monkeypatch.setattr(line_answers, "PASS_RELEASED", False)
    change_record(project, first["decisionId"],
                  "json_remove(json_set(body,'$.reasons','model_not_ready'),'$.initialReasons','$.initialVerdict')")
    answer = infer("part").raise_for_status().json()
    assert (answer["verdict"], answer["reasons"], outputs(api, base, first["decisionId"])) == (
        "재검", ["model_not_ready"], ("재검", "재검"))


@pytest.mark.usefixtures("opened_release")
def test_repeat_review_reads_one_reason_as_one_code(sender):
    from fastapi.exceptions import ResponseValidationError

    _, _, project, infer, _ = sender
    first = infer("part").raise_for_status().json()
    change_record(project, first["decisionId"],
                  "json_set(body,'$.verdict','재검','$.initialVerdict','재검',"
                  "'$.initialReasons','model_not_ready','$.reasons','model_not_ready')")
    try:
        answer = infer("part").raise_for_status().json()
    except ResponseValidationError as error:
        if error.errors()[0]["loc"][-1] != "reasons":
            raise
        raise AssertionError("재검 사유가 목록으로 반환되지 않았습니다.") from error
    assert (answer["verdict"], answer["reasons"]) == ("재검", ["model_not_ready"])


def test_recovery_preserves_a_hold_stored_as_one_reason():
    from backend.api.v2 import record_recovery, verdicts

    def index(reasons):
        row = dict(verdict="재검", reasons=reasons, overrideHistory=[{"act": {"kind": verdicts.UNDO}}])
        return record_recovery.word_in(row, "run", 1, "picture")

    control = index(["changed_evidence"])
    if not all(control):
        raise RuntimeError("대조군에 보류가 없습니다.")
    assert index("changed_evidence") == control


def test_line_queue_keeps_a_single_reason():
    from backend.api.v2 import history_entries, review_queue

    with sqlite3.connect(":memory:") as db:
        history_entries.register(db)   # as every connection to the ledger has it
        sql = f"select reason from (select {review_queue._LINE_COLUMNS} from (select ? as body))"
        body = dict(source="api", verdict="재검", reasons="pass_candidate_held")
        assert db.execute(sql, (json.dumps(body),)).fetchone()[0] == body["reasons"]


def test_live_copy_reads_the_whole_reason():
    from backend.api.v2 import live_copies

    body = json.dumps(dict(verdict="재검", reasons="changed_evidence"))
    assert live_copies.verdict_now(None, None, None, "run", 1, body=body).why == "changed_evidence"


def test_one_reason_counts_as_a_held_candidate():
    from backend.api.v2 import operation_trends

    item = dict(source="run", decisionId="r-1", verdict="재검", modelVerdict="REVIEW", time="2026-01-01T00:00:00Z")
    code = "pass_candidate_held"
    if operation_trends.fact(dict(item, reasons=[code]))["held"] != 1:
        raise RuntimeError("대조군의 보류가 집계되지 않았습니다.")
    assert operation_trends.fact(dict(item, reasons=code))["held"] == 1


def test_one_reason_still_marks_a_skipped_arrival():
    from backend.api.v2 import operation_trends

    item = dict(source="watch", decisionId="r-1", verdict="건너뜀", time="2026-01-01T00:00:00Z",
                name="part.png", modelId="m")
    code = "duplicate_content"
    control = operation_trends.fact(dict(item, reasons=[code]))
    try:
        actual = operation_trends.fact(dict(item, reasons=code))
    except ValueError as error:
        if str(error) != "unrecognized verdict":
            raise
        raise AssertionError("건너뛴 기록을 판독하지 못했습니다.") from error
    assert actual == control


def _restored_hold(tmp_path, monkeypatch, reasons):
    from backend.api.v2 import preview_repair

    monkeypatch.setattr(preview_repair, "_catalogue_holds", lambda root: (set(), set(), set()))
    monkeypatch.setattr(preview_repair, "_verified", lambda *a, **kw: True)
    old = dict(decisionId=f"{tmp_path.name}-1", modelId="m", photoHash="photo", reasons=reasons)
    details = dict(inputIssue="multiple_frames", needsReview=True, regions=[], fingerprint="f")
    with sqlite3.connect(":memory:") as db:
        db.executescript("""create table photos(id,decision); insert into photos values(1,null);
                            create table evidence(pid,details);
                            create table withdrawn_records(pid,body);
                            create table run(spec);""")
        db.execute("insert into run values(?)", (json.dumps(dict(modelId="m")),))
        db.execute("insert into evidence values(1,?)", (json.dumps(details),))
        db.execute("insert into withdrawn_records values(1,?)", (json.dumps(old),))
        preview_repair.receipts(db, tmp_path, False)
        return json.loads(db.execute("select details from evidence").fetchone()[0])["needsReview"]


def test_preview_repair_matches_only_the_whole_reason(tmp_path, monkeypatch):
    if not _restored_hold(tmp_path, monkeypatch, "changed_evidence"):
        raise RuntimeError("대조군의 근거 변경 보류가 없습니다.")
    assert not _restored_hold(tmp_path, monkeypatch, "not_changed_evidence")


def test_model_not_ready_without_a_second_error_flag():
    from backend.api.v2 import inspection, inspection_counts

    result = dict(verdict="OK", prediction="OK", confidence=0.97, reason="model_not_ready")
    with sqlite3.connect(":memory:") as db:
        db.executescript("create table photos(id,decision,result); create table evidence(pid,details);")
        db.execute("insert into photos values(1,null,?)", (json.dumps(result),))
        inspection_counts._create_status_view(db)
        counts = db.execute("select bucket, pending from status_values").fetchone()
    assert (inspection.failed(result), counts, training_options._scorable("classification", result)) == (
        True, (json.dumps("REVIEW"), 1), False)


def test_removed_inspection_dispute_survives_one_reason():
    from backend.api.v2 import carried

    run = "a" * 32
    with sqlite3.connect(":memory:") as db:
        db.executescript("""attach database ':memory:' as mes;
                            create table mes.photo_decisions(pid,pixels,decision,run,sorting);
                            create table mes.photo_disputes(run,pid);
                            create table mes.deleted_words(run,pid,pixels,person,opinion,at);
                            create table mes.decisions(id,body);""")

        def kept(reasons):
            # 사라진 검사에서 취소만 적힌 예전 이력을 온전히 읽을 수 없으면 불합격 근거를 남깁니다.
            row = dict(verdict="재검", pixels="picture", reasons=reasons, overrideHistory=[dict(event="undo")])
            db.execute("delete from mes.decisions")
            db.execute("insert into mes.decisions values(?,?)", (run + "-1", json.dumps(row)))
            return carried.words_of(db, run, {}, "2026-01-01T00:00:00Z")

        control = kept(["changed_evidence"])
        if not control or control[0][4] != "NG":
            raise RuntimeError("대조군에서 불합격 근거를 보존하지 못했습니다.")
        assert kept("changed_evidence") == control


def test_unlinked_pass_is_found_with_a_text_initial_reason():
    from backend.api.v2 import carried

    with sqlite3.connect(":memory:") as db:
        db.executescript("""attach database ':memory:' as mes;
                            create table mes.decisions(id, body);
                            create table mes.line_copies(id);""")
        db.execute(f"create index mes.decisions_line_unlinked on decisions(id) where {carried.LINE_UNLINKED}")

        def found(reasons):
            item = dict(source="api", verdict="합격", humanVerdict="OK", initialReasons=reasons)
            db.execute("delete from mes.decisions")
            db.execute("insert into mes.decisions values('d',?)", (json.dumps(item),))
            return [key for key, _ in carried.unlinked(db)]

        if found(["operator_decision"]) != ["d"]:
            raise RuntimeError("연결할 대조 기록이 없습니다.")
        assert found("operator_decision") == ["d"]


def test_first_line_reject_keeps_its_reason_during_recovery():
    from backend.api.v2 import carried

    with sqlite3.connect(":memory:") as db:
        db.executescript("attach database ':memory:' as mes; create table mes.line_requests(decision);")
        item = dict(source="api", decisionId="d", verdict="불합격", reasons="NG")
        db.execute("insert into mes.line_requests values(?)", (json.dumps(item),))
        try:
            told = carried._told(db)
        except json.JSONDecodeError as error:
            raise AssertionError("문자열 사유를 다시 해석했습니다.") from error
        assert told["d"] == ("불합격", ["NG"])


@pytest.mark.parametrize("read", ["answer", "recovery"])
def test_original_line_reason_is_one_code(read):
    from backend.api.v2 import line_answers, record_recovery

    item = dict(source="api", decisionId="d", verdict="불합격", reasons="NG")
    if read == "answer":
        reasons = line_answers.first_answer(item)[1]
    else:
        with sqlite3.connect(":memory:") as db:
            db.executescript("attach database ':memory:' as mes; create table mes.line_requests(decision);")
            db.execute("insert into mes.line_requests values(?)", (json.dumps(item),))
            reasons = record_recovery.line_record(db, "d", {}, None)["initialReasons"]
    assert reasons == ["NG"]


def test_incomplete_transfer_recognizes_a_single_reason():
    from backend.api.v2 import line_answers

    before, after = json.dumps(["m", None, None, "part"]), json.dumps(["m", "image", "digest", "part"])
    assert line_answers._completes((before, json.dumps({"reasons": "photo_incomplete"})), after)


def test_the_index_of_an_earlier_version_is_made_anew(tmp_path):
    """It passes over a reason that is kept as one text, and the query would read every record instead."""
    from backend.api.v2 import carried, decision_records

    with decision_records.connection(tmp_path) as db:
        db.execute("drop index mes.decisions_line_unlinked")
        old = carried.LINE_UNLINKED.replace(
            "coalesce(json_extract(body,'$.initialReasons[0]'),json_extract(body,'$.initialReasons'))",
            "json_extract(body,'$.initialReasons[0]')")
        assert old != carried.LINE_UNLINKED
        db.execute(f"create index mes.decisions_line_unlinked on decisions(id) where {old}")
        carried.schema(db)
        made, = db.execute("select sql from mes.sqlite_master where name='decisions_line_unlinked'").fetchone()
        assert carried.LINE_UNLINKED in made
