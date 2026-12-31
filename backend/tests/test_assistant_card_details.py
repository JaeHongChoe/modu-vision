"""The operator can distinguish the exact targets of an approved call."""

from backend.assistant import card_models


def test_same_name_shows_distinct_training_and_operating_history(monkeypatch):
    ids = ["job_123456a", "job_123456b"]
    jobs = {mid: dict(kind="training", created_at=1700000000 + i) for i, mid in enumerate(ids)}
    state = dict(jobs=jobs, designationHistory=[dict(modelId=ids[0])])
    monkeypatch.setattr(card_models.display_names, "model_reference", lambda *a, **kw: "같은 이름")
    assert card_models.references(dict(model_id=ids[0]), {}) == ids[:1]
    assert card_models.references(dict(body=dict(models=ids)), {}) == ids
    a, b = card_models.describe({}, state, ids)
    assert "같은 이름" in a and "모델 번호 123456a" in a and "이전 운영 모델" in a
    assert "같은 이름" in b and "모델 번호 123456b" in b and "지정 이력 없음" in b
    assert a.split("학습 시작 ")[1].split(" · ")[0] != b.split("학습 시작 ")[1].split(" · ")[0]
    # Even a single target must be distinguishable from a namesake outside this card.
    assert card_models.describe({}, state, ids[:1]) == [a]
    state.update(designationHistory=[])
    jobs[ids[1]].update(created_at=jobs[ids[0]]["created_at"])
    a, b = card_models.describe({}, state, ids)
    assert a != b and "123456a" in a and "123456b" in b
    assert "이름을 확인할 수 없는 모델" in card_models.describe({}, state, ["job_gone12"])[0]


def test_different_names_need_no_number(monkeypatch):
    ids = ["job_123456a", "job_123456b"]
    state = dict(jobs={mid: dict(kind="training", created_at=1700000000) for mid in ids})
    monkeypatch.setattr(card_models.display_names, "model_reference",
                        lambda project, mid, **kw: "첫 모델" if mid == ids[0] else "둘째 모델")
    a, b = card_models.describe({}, state, ids)
    assert "첫 모델" in a and "둘째 모델" in b
    assert "모델 번호" not in a + b


def test_the_review_screens_blind_sample_and_withdrawn_score_are_absent_from_the_card():
    from backend.assistant.decision_preview import _model_opinion

    row = dict(prediction="검사", confidence=.89, verdict="REVIEW")
    recipe = dict(task="classification", policy=dict(normalLabel="통과"))
    shown = _model_opinion(row, {}, recipe)["modelOpinion"]
    assert (shown["prediction"], shown["confidence"], shown["normal"]) == ("검사", .89, "통과")
    assert not _model_opinion(dict(row, fieldAssignment={"stream": "audit"}), {}, recipe)
    assert not _model_opinion(row, dict(modelInputIssue=True), recipe)


def test_irreversible_operations_name_their_loss():
    from backend.assistant.approval_loss import LOSS

    assert "시점" in LOSS["delete_snapshot"]
    assert LOSS["patch_project"] is None and LOSS["exclude_photos"] is None
    assert "사진" in LOSS["purge_excluded"] and "모델 파일" in LOSS["delete_model"]
    assert "키" in LOSS["revoke_inference_key"]
