"""What a listed photo says of why it is a re-check, read by the screens (``web/src/domain/inspection.ts``).

- A decision taken back from a photo that the model itself sent to a person: the photo is the model's re-check again and
  has no reason code of its own. The screens know it from the number of its records (``undoneToRecheck``).
- A pass that waits for its second person: only a reader who may see that sign is told (``isWaitingPass``).
- The home screen names the reason of the photos sent back, and says whether it is the reason of all of them."""
from __future__ import annotations

import pytest

from backend.api.v2 import review_queue
from backend.api.v2.decision_reasons import MESSAGES
from backend.tests.test_crosscheck_review_guard_2026_12_20 import assign
from backend.tests.test_crosscheck_verdict import decide
from backend.tests.test_review_pace_2026_12_20 import held_run
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)


def listed(api, run, name):
    row, = [item for item in api.get(run + "/photos").json()["items"] if item["name"] == name]
    return row


def undone_to_recheck(row):
    """``undoneToRecheck`` of the screens."""
    return (not row["needsReview"] and row["decision"] is None and row["verdict"] == "REVIEW"
            and row["decisionRevision"] >= 2 and not row.get("returnedForDisagreement") and not row.get("secondCheck")
            and row["reasonCode"] not in ("operator_decision", "legacy_model_reviewed"))


@pytest.mark.parametrize("said", ["OK", "NG"])
def test_a_decision_taken_back_from_a_recheck_of_the_model_can_be_told(team, monkeypatch, said):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    _, _, run, summary, rows = held_run(app.state.core, api, monkeypatch, "되돌린 확정의 이유", ["a.png", "b.png"])
    assert not undone_to_recheck(rows["a.png"])
    decide(api, run, summary, rows["a.png"]["id"], said, 0, visibleMs=600).raise_for_status()
    assert not undone_to_recheck(listed(api, run, "a.png"))
    api.delete(f"{run}/photos/{rows['a.png']['id']}/decision",
               params=dict(revision=1, policyRevision=summary["policyRevision"])).raise_for_status()
    row = listed(api, run, "a.png")
    assert undone_to_recheck(row), row
    # No code says it: the reason is the model's own, and the count of the photos sent back does not hold it.
    assert row["returnedFor"] is None and row["reasonCode"] == row["reason"], row
    after = api.get(run).json()
    assert (after["needsReviewCount"], after["reviewCount"]) == (0, 2), after
    assert not undone_to_recheck(listed(api, run, "b.png"))


def test_only_a_reader_who_may_see_it_is_told_that_a_pass_waits(team, monkeypatch):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, run, summary, rows = held_run(app.state.core, api, monkeypatch, "기다리는 합격의 이유", ["a.png"])
    assign(app, api, base)
    api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    pid = rows["a.png"]["id"]
    # A pass, taken back and given again: for the second person the photo is an ordinary re-check, not an undone one.
    decide(api, run, summary, pid, "OK", 0, visibleMs=600).raise_for_status()
    api.delete(f"{run}/photos/{pid}/decision",
               params=dict(revision=1, policyRevision=summary["policyRevision"])).raise_for_status()
    decide(api, run, summary, pid, "OK", 2, visibleMs=600).raise_for_status()
    first = listed(api, run, "a.png")
    assert (first["decision"], first["recordedVerdict"], first["secondCheck"]) == ("REVIEW", "OK", "pending"), first
    api.headers.update(login(api, "member"))
    second = listed(api, run, "a.png")
    assert second["decision"] is None and second.get("recordedVerdict") is None and second["reviewer"] is None, second
    assert second["decisionRevision"] == 3 and not undone_to_recheck(second), second


def test_a_group_says_whether_its_reason_is_the_reason_of_all():
    def row(number, reason):
        said = dict(reason=reason, reasonText=MESSAGES[reason]) if reason else {}
        return dict(id=f"inspect/r-{number}", kind="blocked", run="r", claimedBy=None, **said)

    ended, undone = "carried_pass_ended", "decision_undone"
    for reasons, same in (([ended], True), ([ended, ended], True), ([ended, undone], False), ([ended, None], False),
                          ([None, None], True)):
        (group,), _ = review_queue._overview([row(n, reason) for n, reason in enumerate(reasons)], "admin")
        assert group["group"]["sameReason"] is same and group.get("reason") == reasons[0], (reasons, group)
