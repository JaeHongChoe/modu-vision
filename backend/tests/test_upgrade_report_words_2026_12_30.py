"""R725, R726: what the person sees after an upgrade that cannot attest to the earlier files."""
from backend import release_gate
from backend.api.v2 import designation, model_binding, pass_stops
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_release_lock_exits import _several, earlier  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401


def test_the_release_comes_first_without_changing_which_photos_wait(reviewers, monkeypatch, earlier):  # noqa: F811
    case, ids = _several(reviewers, monkeypatch, earlier, 2)
    exits.without_model_files(case)

    def waiting():
        # A file warning in the shipped release never replaces a person's decision.
        rows = case.api.get(case.base + "/decision-search", params=dict(verdict="재검")).raise_for_status().json()["items"]
        queue = case.api.get(case.base + "/review").raise_for_status().json()
        searched = {row["decisionId"] for row in rows}
        listed = {item["id"].removeprefix("inspection/") for item in queue["items"] if item["kind"] == "inspection"}
        if release_gate.automatic_pass():
            assert "modelWarnings" not in queue
            assert queue["modelStops"] == [dict(projectId=case.project["id"], reason=model_binding.UNCONFIRMED, count=1, page="model")]
            assert case.id not in listed and listed == searched - {case.id}
        else:
            assert "modelStops" not in queue and listed == searched
            assert queue["modelWarnings"] == {case.project["id"]: model_binding.UNCONFIRMED}
        return searched, listed

    def old_words(code, assignment=None):
        return dict(code=code, message=pass_stops.SINCE.get(code) or pass_stops.reason_message(code, assignment)) if code else None

    with monkeypatch.context() as before:
        before.setattr(pass_stops, "shown", old_words)
        was = waiting()
    assert waiting() == was
    assert set(ids) <= was[0]
    earlier(waiting)

    photo, = case.api.get(case.run + "/photos").raise_for_status().json()["items"]
    words = release_gate.AUTOMATIC_PASS_MESSAGE + " 운영 모델의 파일이 이 사진을 판정한 파일과 같은지는 확인되지 않았습니다."
    assert photo["handoutStop"] == dict(code=model_binding.UNCONFIRMED, message=words)
    assert (photo["verdict"], photo["recordedVerdict"], photo["reasonCode"], photo["reasonMessage"]) == (
        "REVIEW", "OK", model_binding.UNCONFIRMED, words)
    decisions = case.api.get(case.base + "/decisions").raise_for_status().json()["items"]
    assert next(row for row in decisions if row["decisionId"] == case.id)["handoutStop"] == photo["handoutStop"]


def test_the_missing_fingerprint_alone_is_named_when_open(opened_release):
    assert pass_stops.shown(model_binding.UNCONFIRMED) == dict(
        code=model_binding.UNCONFIRMED, message="운영 모델의 파일이 이 사진을 판정한 파일과 같은지 확인되지 않아 사람이 판정을 확인합니다.")


def _upgrade_notice(monkeypatch):
    monkeypatch.setattr(designation, "reevaluated", lambda *_: False)
    facts = designation.PassFacts(split="test", defects=60, missed=0, total=120)
    facts.files = model_binding.EvaluationFiles(same=True, origin="upgrade")
    criterion = designation.model_criterion({}, dict(activeModelId="model"), "model", facts)
    assert (criterion["rule"], criterion["certification"]["reason"]) == ("held", "no_evaluation")
    return criterion["certification"]["notice"]


def test_the_unconfirmed_evaluation_names_only_the_fact(monkeypatch):
    assert _upgrade_notice(monkeypatch) == "이전 평가에 쓴 모델 파일을 확인할 수 없습니다."


def test_the_unconfirmed_evaluation_still_advises_training_when_open(monkeypatch, opened_release):
    assert _upgrade_notice(monkeypatch) == "이전 평가에 쓴 모델 파일을 확인할 수 없습니다. 다시 학습하십시오."
