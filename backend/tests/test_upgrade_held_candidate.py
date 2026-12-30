"""An upgrade can change one verdict and ask a person about another unchanged candidate."""
import pytest

from backend import upgrade_comparison as comparison
from backend.tests.test_crosscheck_upgrade_merge_2026_12_28 import _comparison_project, _fake_answers


@pytest.mark.parametrize("reason", ["pass_candidate_held", "automatic_pass_not_offered"])
def test_only_the_held_candidate_is_set_aside(tmp_path, monkeypatch, capsys, reason):
    data, photos = _comparison_project(tmp_path, count=4)
    names = [photo["name"] for photo in photos]
    passed = comparison.meaning(dict(prediction="A", verdict="OK"))
    rejected = comparison.meaning(dict(prediction="B", verdict="NG"))
    held = comparison.meaning(dict(prediction="A", verdict="REVIEW", heldModelGood=True, reason=reason))
    replies = dict.fromkeys(names, passed)
    replies[names[3]] = rejected
    _fake_answers(monkeypatch, replies)
    before = comparison.capture(data, "a" * 40)
    replies[names[0]] = held
    replies[names[1]] = rejected
    replies[names[2]] = comparison.meaning(dict(prediction="A", verdict="REVIEW", reason="low_confidence"))
    replies[names[3]] = held  # a new candidate must still block the switch
    facts = comparison.compare(data, before)
    model, = facts["models"]
    assert (model["unchanged"], model["heldCandidates"], model["lostPass"], model["newPass"]) == (1, 1, 2, 1)
    assert {row["name"]: row["what"] for row in facts["rows"]} == {
        names[1]: "lost_pass", names[2]: "lost_pass", names[3]: "new_pass"}
    assert comparison.finish(data, before["next"], facts) == comparison.BLOCKED
    output = capsys.readouterr().out
    assert "합격에서 재검·불합격 2장" in output
    assert "같은 판정 중 1장은 모델이 두 버전 모두 합격 후보" in output
    assert "자동 합격 보류와 사람의 판정은 넣지 않았" not in output
