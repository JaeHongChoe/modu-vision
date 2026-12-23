"""문구 검토. 사전 조건 실패와 실제 문구 차이를 분리한다."""
from backend.api.v2 import exception_policy, field_evidence, report_sample
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_crosscheck_verdict import goodbad, held_pass, stand_in, terminal, upload


class CopyMismatch(AssertionError):
    pass


def test_field_evidence_can_meet_target_even_with_a_miss():
    field = dict(field_evidence.empty(), caught=199, missed=1, observedPassMiss=True, auditMissed=1)
    config = dict(version=2, baseReason=None, target=.05)
    assert field_evidence.permission(config, field)["reviewAllNormal"] is False
    assert field_evidence.permission(dict(config, storedPassHeld=True), field)["reviewAllNormal"] is True


def test_exception_refusal_does_not_promise_release_after_one_check():
    config = dict(version=2, baseReason=None, target=.05)
    assert field_evidence.permission(config, field_evidence.empty())["reviewAllNormal"]
    field = dict(field_evidence.empty(), caught=200)
    assert field_evidence.permission(dict(config, storedPassHeld=True), field)["reviewAllNormal"]
    code, message = exception_policy.refusal({"task": "detection"})
    assert code == "exception_unavailable"
    if "새 평가나 현장 표본 확인이 끝나면 자동 합격을 허용합니다" in message:
        raise CopyMismatch(message)


def test_already_decided_names_pending_review(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, _ = goodbad(app, api, "확정 경합")
    stand_in(monkeypatch, held_pass)
    run = upload(api, base, ["a.png"])
    terminal(api, run)
    url = run + "/photos/1/decision"
    assert api.post(url, json={"decision": "NG"}).status_code == 200
    late = api.post(url, json={"decision": "OK"})
    assert (late.status_code, late.json()["code"]) == (409, "already_decided")
    if "확인 대기" not in late.json()["message"]:
        raise CopyMismatch(late.json()["message"])


def test_inspection_cover_names_initial_review():
    kpi = report_sample.inspection_tables().cover.kpis[1]
    assert kpi.label == "재검률" and "확인 대기 4장" in kpi.detail
    if "처음 재검 35장" not in kpi.detail:
        raise CopyMismatch(kpi.detail)


def test_box_limit_names_boxes():
    from backend.api.v2.decision_reasons import MESSAGES

    if "박스" not in MESSAGES["box_limit"]:
        raise CopyMismatch(MESSAGES["box_limit"])


def test_distribution_change_does_not_require_a_lower_median():
    from backend.api.v2 import drift_reference, drift_watch

    ref = drift_reference.summary([i / 100 for i in range(1, 100)] * 2, sample=True)
    recent = [dict(defectScore=v) for v in [0., .5, .5, 1.] * 50]
    measure = drift_watch.score_measure({"score": ref}, recent, "anomaly")
    assert measure["level"] > 0
    assert measure["recent"] == measure["reference"] == .5
