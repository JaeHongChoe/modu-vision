"""A remedy for a whole model is not a decision on each photo."""
import pytest

from backend import release_gate
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_held_numbers_2026_12_30 import case, grow  # noqa: F401
from backend.tests.test_one_verdict_at_every_exit import STATES
from backend.tests.test_team_server import team  # noqa: F401


@pytest.mark.parametrize("shipped", [False, True])
@pytest.mark.parametrize("change,page", [
    ("another operating model", "model"), ("another pass criterion", "settings"),
    ("another good label", "settings"), ("no good label", "settings"),
    ("another inspection region", "region"), ("something is hidden from the model now", "region"),
    ("other model files", "model"), ("the evaluation no longer allows it", "evidence"),
])
def test_one_action_for_the_model(case, monkeypatch, change, page, shipped):  # noqa: F811
    grow(case, 2, 5)
    _, act, (_, _, reason) = STATES[change]
    act(case)
    monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", not shipped)
    # One dirty record of the same group. Its old and new contributions must not both count.
    case.record(lambda row: row.update(name="changed.png"))
    for options in ({}, dict(summary=True), dict(summary=True, includeOtherProjects=True)):
        answer = case.api.get(case.base + "/review", params=options).raise_for_status().json()
        stops = [dict(projectId=case.project["id"], reason=reason, count=4, page=page)]
        assert answer.get("modelStops", []) == ([] if shipped else stops)
        photos = [item for item in answer["items"] if item.get("run") == case.root.name]
        assert sum(item.get("group", {}).get("total", 1) for item in photos) == (4 if shipped else 0)
        if shipped:
            assert case.api.get(case.run).raise_for_status().json()["reviewCount"] == 4


@pytest.mark.parametrize("model_pass", [False, True])
def test_overview_and_list_with_both_stored_spellings(reviewers, monkeypatch, opened_release, model_pass):  # noqa: F811
    from backend.api.v2 import carried, decision_records, operation_trends, store
    from backend.tests import test_crosscheck_verdict as stand
    from backend.tests.test_drift_hold_paths import hold
    from backend.tests.test_one_verdict_at_every_exit import Case

    inspected = Case(reviewers, monkeypatch).automatic(stand.model_pass if model_pass else stand.held_pass)
    assert carried.idle(30)
    monkeypatch.setattr(carried, "follows", lambda *_, **__: None)
    monkeypatch.setattr(carried, "ready", lambda *_, **__: True)
    if model_pass:
        hold(inspected.project)
    folder = store.v2_dir(inspected.project)
    for word in (("합격", "OK") if model_pass else ("재검", "REVIEW")):
        inspected.record(lambda item: item.update(verdict=word))
        with decision_records.connection(folder) as db:
            while operation_trends.prepare(db, directory=folder) is not None or not operation_trends._fill_lookup(db):
                pass
            assert db.execute("select coalesce(sum(n),0) from mes.trend_run_passes").fetchone()[0] == int(model_pass)
        for shipped in (False, True):
            monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", not shipped)
            for options in ({}, dict(summary=True, includeOtherProjects=True)):
                queue = inspected.api.get(inspected.base + "/review", params=options).raise_for_status().json()
                assert [row["id"] for row in queue["items"] if row.get("run")] == ["inspection/" + inspected.id]
            home = inspected.api.get("/api/v2/home").raise_for_status().json()
            assert [p["awaitingReviewCount"] for p in home["items"] if p["projectId"] == inspected.project["id"]] == [1]


@pytest.mark.parametrize("shipped", [False, True])
def test_a_pass_has_only_one_place_until_the_photo_obligation_ends(case, monkeypatch, shipped):  # noqa: F811
    from backend.api.v2 import decision_records, store
    from backend.tests.test_one_verdict_at_every_exit import another_model, unlinked_reject
    from backend.tests.test_crosscheck_heldjoin_2026_12_30 import _reject

    grow(case, 2, 5)
    another_model(case)
    monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", not shipped)
    folder = store.v2_dir(case.project)

    def check(model, photos):
        if shipped:
            model, photos = 0, 4
        for options in (dict(summary=True), dict(summary=True, includeOtherProjects=True), {}):
            answer = case.api.get(case.base + "/review", params=options).raise_for_status().json()
            stops = [row for row in answer.get("modelStops", []) if row["projectId"] == case.project["id"]]
            assert [(row["reason"], row["count"]) for row in stops] == ([("model_not_designated", model)] if model else [])
            group = sum(row.get("group", {}).get("total", 1) for row in answer["items"] if row.get("run") == case.root.name)
            assert group == photos and model + group == 4, answer

    check(4, 0)
    unlinked_reject(case)
    check(0, 4)
    # Withdraw exactly the objection this synthetic fixture added.
    with decision_records.connection(folder) as db:
        db.execute("delete from mes.unlinked_words where id=?", ("f" * 32 + "-1",))
    check(4, 0)
    # A known picture only takes its own place back. A repair marks it dirty
    # before the next fill and must not subtract it a second time.
    other = "b" * 32
    with decision_records.connection(folder) as db:
        _reject(db, other, f"{2:064x}"[::-1])
    check(3, 1)
    with decision_records.connection(folder) as db:
        db.execute("update mes.decisions set at=at where id=?", (case.root.name + "-2",))
    check(3, 1)
    with decision_records.connection(folder) as db:
        db.execute("delete from mes.photo_decisions where run=?", (other,))
        db.execute("delete from mes.decisions where id=?", (other + "-1",))
    check(4, 0)
