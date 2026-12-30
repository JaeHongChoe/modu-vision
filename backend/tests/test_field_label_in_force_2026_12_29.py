"""A label that a person's pass proposed is offered only while that pass stands (R274)."""
import json
import sqlite3

import pytest

from backend.api.v2 import decision_records, store
from backend.tests.photo_shown import look
from backend.tests.test_api_v2 import server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_review_guard_2026_12_20 import assign
from backend.tests.test_crosscheck_verdict import decide, goodbad, held_pass, project_of, stand_in, terminal, upload
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)


@pytest.fixture(params=[100, 0], ids=["one by one", "together"])
def sent(request, team, monkeypatch):  # noqa: F811
    """A photo that ``admin`` passed while one person was enough, sent as a candidate for a label."""
    from backend.api.v2 import field_learning

    monkeypatch.setattr(field_learning, "ONE_BY_ONE", request.param, raising=False)
    app, api = team
    api.headers.update(login(api, "admin"))
    stand_in(monkeypatch, held_pass)
    pid, base, _ = goodbad(app.state.core, api, "이름표 후보")
    assign(app, api, base)
    run = upload(api, base, ["a.png"])
    summary = terminal(api, run)
    decide(api, run, summary, 1, "OK", 0, visibleMs=900).raise_for_status()
    answer = api.post(base + "/field/candidates", json=dict(decisionId=run.rsplit("/", 1)[1] + "-1", decisionRevision=1))
    assert answer.raise_for_status().json()["pendingReview"] is True, answer.text
    return app, api, base, run, summary


def offered(api, base):
    """What each person is offered and counted, which is one and the same."""
    found = []
    for name in ("admin", "member"):
        api.headers.update(login(api, name))
        photos = api.get(base + "/photos").raise_for_status().json()["items"]
        waiting = api.get(base + "/photos?fieldPending=true").raise_for_status().json()["items"]
        totals = api.get(base + "/field").raise_for_status().json()
        found.append(([p["pendingLabel"] for p in photos if p.get("labelSource") == "field"],
                      [p["pendingLabel"] for p in waiting], totals["byDecision"], totals["byDecisionAgreement"], totals["confirmed"]))
    assert found[0] == found[1]
    return found[0][:3]


def test_the_label_of_a_pass_that_began_to_wait_is_offered_to_nobody_until_it_is_settled(sent):
    app, api, base, run, summary = sent
    names, waiting, counted = stands = offered(api, base)
    assert names == waiting and len(names) == 1 and names[0] and sum(counted.values()) == 1
    api.headers.update(login(api, "admin"))
    api.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    assert offered(api, base) == ([None], [], {})
    api.headers.update(login(api, "member"))   # the second person agrees, takes it back, and agrees again
    look(api, run, 1)
    decide(api, run, summary, 1, "OK", 0, visibleMs=900).raise_for_status()
    assert offered(api, base) == stands
    api.headers.update(login(api, "member"))
    api.delete(run + "/photos/1/decision", params=dict(revision=1, policyRevision=summary["policyRevision"])).raise_for_status()
    assert offered(api, base) == ([None], [], {})
    api.headers.update(login(api, "member"))
    decide(api, run, summary, 1, "OK", 1, visibleMs=900).raise_for_status()
    assert offered(api, base) == stands


def test_a_pass_that_became_a_reject_offers_no_good_label(sent):
    app, api, base, run, summary = sent
    api.headers.update(login(api, "admin"))
    decide(api, run, summary, 1, "NG", 1, override=True, visibleMs=900).raise_for_status()
    assert offered(api, base) == ([None], [], {})


def test_a_record_that_cannot_be_read_offers_no_good_label(sent):
    app, api, base, *_ = sent
    project = project_of(app.state.core, base.rsplit("/", 1)[1])
    with decision_records.connection(store.v2_dir(project)) as db:
        body, = db.execute("select body from mes.decisions").fetchone()
        db.execute("update mes.decisions set body=?", (json.dumps(json.loads(body))[:-1] + ",}",))
    from backend.api.v2 import field_learning

    state = store.read_state(project)
    assert field_learning.out_of_force(project, state) == set(state["fieldCandidates"])


def in_the_inspection(sql):
    def harm(app, api, base, run, project):
        with sqlite3.connect(store.v2_dir(project) / "inspections" / run.rsplit("/", 1)[1] / "run.sqlite") as db:
            assert db.execute(sql).rowcount == 1
    return harm


def in_the_ledger(sql):
    def harm(app, api, base, run, project):
        with decision_records.connection(store.v2_dir(project)) as db:
            db.execute(sql, dict(run=run.rsplit("/", 1)[1]))
    return harm


def rejected_elsewhere(app, api, base, run, project):
    other = upload(api, base, ["a.png"])
    decide(api, other, terminal(api, other), 1, "NG", 0, visibleMs=900).raise_for_status()


def another_answer(app, api, base, run, project):
    with store.transaction(project) as state:
        state["reviewResults"] = {f"second/inspection/{run.rsplit('/', 1)[1]}-1/1": "no answer"}


HARMS = {
    "nothing": None, "a reject of the same picture elsewhere": rejected_elsewhere,
    "an action nobody can read": in_the_inspection("update decision_actions set body='{' where revision=1"),
    "a result nobody can read": in_the_inspection("update photos set result='{\"regions\": 5, \"verdict\": 7}'"),
    "no result": in_the_inspection("update photos set result=null"),
    "an inspection nobody could read": in_the_ledger("insert into mes.unread_runs values(:run,'2026-12-29')"),
    "a reject without its photo": in_the_ledger("insert into mes.unlinked_words values('x','other',7,'a.png','line','2026-12-29')"),
    "an odd answer of a second person": another_answer,
}


@pytest.mark.parametrize("harm", HARMS)
def test_many_labels_are_asked_about_together_with_the_answer_of_each(sent, harm, monkeypatch):
    from backend.api.v2 import field_learning

    app, api, base, run, _ = sent
    api.headers.update(login(api, "admin"))
    project = project_of(app.state.core, base.rsplit("/", 1)[1])
    if HARMS[harm]:
        HARMS[harm](app, api, base, run, project)
    found = []
    for number in (100, 0):
        monkeypatch.setattr(field_learning, "ONE_BY_ONE", number, raising=False)
        state = store.read_state(project)
        found.append(field_learning.out_of_force(project, state))
    assert found[0] == found[1]
    if harm != "an odd answer of a second person":
        assert bool(found[0]) == (harm != "nothing")
