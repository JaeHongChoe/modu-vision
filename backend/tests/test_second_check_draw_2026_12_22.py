"""The two-person check and the decisions that stand: a pass that waits for its second person is not repeated in a
later inspection of the same picture, is not copied into the pass folder, and a decision drawn for the check stays
drawn when the percentage is lowered.

The line record keeps its draw (review guard B4, ``line_inference.line_action``). An inspection photo is drawn with
the percentage in force when the person decided it, never less than the current one (``review_claims.draw_percent``,
read from the project's record of percentage changes): lowering the percentage only affects decisions made
afterwards. A decision older than an incomplete record of changes is read as drawn.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from backend.api.v2 import access, inspection, review_claims
from backend.tests.test_api_v2 import server  # noqa: F401  (fixture)
from backend.tests.test_carried_decisions import photo, run_id
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_crosscheck_paths import until, watching  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import decide, goodbad, held_pass, passed, stand_in, terminal, upload


def test_an_inspection_pass_waiting_for_its_second_person_keeps_waiting_when_the_percentage_is_lowered(
        server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, _ = goodbad(app, api, "표본 비율을 낮춘 뒤의 대기")
    stand_in(monkeypatch, held_pass)
    assert api.put(base + "/review/settings", json={"secondCheckPercent": 100}).is_success
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    assert decide(api, run, summary, 1, "OK", 0, visibleMs=500).status_code == 200
    assert passed(api, run) == 0 and photo(api, run)["secondCheck"] == "pending"
    assert api.put(base + "/review/settings", json={"secondCheckPercent": 0}).is_success
    assert passed(api, run) == 0, photo(api, run)


def test_a_pass_waiting_for_its_second_person_is_not_repeated_in_a_later_inspection(team, monkeypatch):  # noqa: F811
    """X17 with X5: one person's pass that waits for its second person is no decision to repeat. The same picture
    inspected again waits for a person, and still does after the second person agrees with the first inspection's
    pass (a person decides it there). An agreed pass is repeated: the enumeration's repeat tier starts from those."""
    from backend.tests.test_verdict_enumeration import _people

    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, _ = goodbad(app.state.core, api, "대기 합격의 반복")
    clients = _people(app, api, base, monkeypatch)
    stand_in(monkeypatch, held_pass)
    assert api.put(base + "/review/settings", json={"secondCheckPercent": 100}).is_success
    first = upload(api, base, ["part.png"])
    summary = terminal(api, first)
    assert decide(api, first, summary, 1, "OK", 0, visibleMs=600).status_code == 200
    second = upload(api, base, ["part.png"])
    terminal(api, second)
    shown = photo(api, second)
    assert shown["decisionSourceRun"] is None and shown["needsReview"], shown
    assert passed(api, second) == 0
    item, = [found for found in clients["member"].get(base + "/review").json()["items"]
             if found["kind"] == "second" and found.get("run") == run_id(first)]
    for step in (dict(action="claim"), dict(action="decide", verdict="OK", visibleMs=600)):   # blind: own verdict
        answer = clients["member"].post(base + "/review/actions", json={"item": item["id"], **step})
        assert answer.status_code == 200, answer.text
    assert passed(api, first) == 1
    shown = photo(api, second)
    assert shown["decisionSourceRun"] is None and shown["needsReview"] and passed(api, second) == 0, shown


def _second_items(api, base):
    return [item for item in api.get(base + "/review").json()["items"] if item["kind"] == "second"]


def _agree(api, base):
    item, = _second_items(api, base)
    for step in (dict(action="claim"), dict(action="agree")):
        api.post(base + "/review/actions", json={"item": item["id"], **step}).raise_for_status()


def test_a_drawn_pass_is_still_offered_to_a_second_person_after_the_percentage_is_lowered(server, monkeypatch):  # noqa: F811
    """At 0% the drawn pass keeps its second item; the second person's agreement makes it a pass. A decision made
    after the percentage was lowered is not drawn: one person's pass is final, as decided for 0%."""
    app, api = server
    _, base, _ = goodbad(app, api, "낮춘 비율 뒤의 두 번째 확인")
    stand_in(monkeypatch, held_pass)
    assert api.put(base + "/review/settings", json={"secondCheckPercent": 100, "secondCheckBlind": False}).is_success
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    with monkeypatch.context() as person:
        person.setattr(inspection, "actor", lambda request: "첫 확인")
        assert decide(api, run, summary, 1, "OK", 0, visibleMs=500).status_code == 200
    assert api.put(base + "/review/settings", json={"secondCheckPercent": 0}).is_success
    assert passed(api, run) == 0 and photo(api, run)["secondCheck"] == "pending"
    _agree(api, base)
    assert passed(api, run) == 1 and photo(api, run)["secondCheck"] == "agreed"
    later = upload(api, base, ["other.png"])
    later_summary = terminal(api, later)
    with monkeypatch.context() as person:
        person.setattr(inspection, "actor", lambda request: "첫 확인")
        assert decide(api, later, later_summary, 1, "OK", 0, visibleMs=500).status_code == 200
    assert passed(api, later) == 1 and not _second_items(api, base)


def _state(current, *changes, size=None):
    history = [dict(event="second_check_percent", at=at.isoformat(), previous=previous) for at, previous in changes]
    if size is not None:
        history = [dict(event="assign", at=(changes[0][0] - timedelta(days=1)).isoformat())] * (size - len(history)) + history
    return dict(secondCheckPercent=current, accessHistory=history)


def test_the_draw_uses_the_percentage_in_force_when_the_decision_was_made():
    t = datetime(2026, 12, 22, 9, tzinfo=timezone.utc)
    hour = timedelta(hours=1)
    lowered = _state(0, (t, 100))                     # 100% until t, 0% since
    assert review_claims.draw_percent(lowered, (t - hour).isoformat()) == 100
    assert review_claims.draw_percent(lowered, (t + hour).isoformat()) == 0
    assert review_claims.checking(lowered) and not review_claims.checking(_state(0))
    raised = _state(100, (t, 0))                      # raising draws earlier decisions too
    assert review_claims.draw_percent(raised, (t - hour).isoformat()) == 100
    steps = _state(10, (t, 50), (t + 2 * hour, 30))   # 50% until t, 30% until t+2h, 10% since
    assert [review_claims.draw_percent(steps, (t + k * hour).isoformat()) for k in (-1, 1, 3)] == [50, 30, 10]
    assert review_claims.draw_percent(steps, "not a time") == 100
    # A record that an earlier version trimmed says nothing about decisions older than its first entry.
    trimmed = _state(0, (t, 0), size=access.HISTORY_LIMIT)
    first = trimmed["accessHistory"][0]["at"]
    assert review_claims.draw_percent(trimmed, (datetime.fromisoformat(first) - hour).isoformat()) == 100
    assert review_claims.draw_percent(trimmed, (t + hour).isoformat()) == 0
    assert review_claims.checking(trimmed)


def test_histories_of_equal_length_and_end_times_are_each_read_for_themselves():
    """Integration-map finding 3: the draw read from one history is never given for another of the same length and
    the same first and last times (another project, or the same project after a restore)."""
    t = datetime(2026, 12, 22, 9, tzinfo=timezone.utc)
    hour = timedelta(hours=1)
    before = (t - hour).isoformat()

    def state(previous):
        return dict(secondCheckPercent=0, accessHistory=[
            dict(event="assign", at=(t - 3 * hour).isoformat()),
            dict(event="second_check_percent", at=t.isoformat(), previous=previous),
            dict(event="assign", at=(t + 3 * hour).isoformat())])

    for order in ((100, 0), (0, 100)):
        review_claims._trails.clear()
        for previous in order:
            asked = state(previous)
            assert review_claims.draw_percent(asked, before) == previous
            assert review_claims.checking(asked) is bool(previous)
    # The same list, changed in the middle with its length and end times kept, is read again.
    asked = state(100)
    assert review_claims.draw_percent(asked, before) == 100
    asked["accessHistory"][1] = dict(asked["accessHistory"][1], previous=0)
    assert review_claims.draw_percent(asked, before) == 0 and not review_claims.checking(asked)
    # A slot left by another list that had the same identity does not answer for this one.
    drawn, other = state(100), state(0)
    review_claims._trails[id(other["accessHistory"])] = (list(drawn["accessHistory"]),
                                                         review_claims.percent_trail(drawn))
    assert review_claims.draw_percent(other, before) == 0 and not review_claims.checking(other)


def test_the_access_record_keeps_every_change_of_the_percentage_when_it_is_trimmed():
    t = datetime(2026, 12, 22, 9, tzinfo=timezone.utc)
    state = _state(0, (t, 100))
    state["accessHistory"] += [dict(event="assign", at=(t + timedelta(seconds=1)).isoformat())] * access.HISTORY_LIMIT
    request = SimpleNamespace(state=SimpleNamespace(team_actor={"username": "관리 담당"}))
    access.audit(state, request, "assign")
    history = state["accessHistory"]
    assert history[0]["event"] == "second_check_percent" and len(history) == access.HISTORY_LIMIT + 1
    assert review_claims.draw_percent(state, (t - timedelta(hours=1)).isoformat()) == 100


def test_a_pass_waiting_for_its_second_person_is_copied_to_the_review_folder(watching, monkeypatch):  # noqa: F811
    """The copy of a finished inspection puts each photo where the summary counts it: a pass that waits for its
    second person in 재검, never in 합격. After the agreement the next copy has it in 합격."""
    api, base, _, _, _, copies = watching
    out = copies.folder
    stand_in(monkeypatch, held_pass)
    assert api.put(base + "/review/settings", json={"secondCheckPercent": 100, "secondCheckBlind": False}).is_success
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    with monkeypatch.context() as person:
        person.setattr(inspection, "actor", lambda request: "첫 확인")
        assert decide(api, run, summary, 1, "OK", 0, visibleMs=500).status_code == 200
    assert api.get(run).json()["counts"] == {"REVIEW": 1}
    reply = api.post(run + "/copy", json={"folder": "sorted"})
    assert reply.status_code == 200, reply.text
    assert reply.json()["copied"] == {"재검": 1}
    assert not list(out.glob("*/합격/*")) and [p.name.split("-", 1)[1] for p in out.glob("*/재검/*")] == ["part.png"]
    _agree(api, base)
    again = api.post(run + "/copy", json={"folder": "sorted"})
    assert again.status_code == 200, again.text
    assert again.json()["copied"] == {"합격": 1}


def test_a_live_pass_waiting_for_its_second_person_is_copied_to_the_review_folder(watching, monkeypatch):  # noqa: F811
    """A watch copies each photo once, into the folder of its verdict at that moment. A person who passes the photo
    before its copy is made (the output folder was not answering) sends it to 재검 while the pass waits."""
    api, base, _, start, drop, copies = watching
    stand_in(monkeypatch, held_pass)
    assert api.put(base + "/review/settings", json={"secondCheckPercent": 100, "secondCheckBlind": False}).is_success
    real, held = inspection.copy_watch_results, [True]

    def copy_later(*args, **kwargs):
        if not held[0]:
            return real(*args, **kwargs)

    monkeypatch.setattr(inspection, "copy_watch_results", copy_later)
    run = start()
    drop("a.png", 200)
    until(lambda: api.get(run).json()["processed"] == 1)
    summary = api.get(run).json()
    with monkeypatch.context() as person:
        person.setattr(inspection, "actor", lambda request: "첫 확인")
        assert decide(api, run, summary, 1, "OK", 0, visibleMs=500).status_code == 200
    assert photo(api, run)["secondCheck"] == "pending" and passed(api, run) == 0
    held[0] = False
    until(lambda: sum(map(len, copies().values())) == 1, 30)
    assert copies() == {"재검": ["a.png"]}
