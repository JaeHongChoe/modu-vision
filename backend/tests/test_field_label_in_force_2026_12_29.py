"""A label that a person's pass proposed is offered only while that pass stands (R274)."""
import json

import pytest

from backend.api.v2 import decision_records, store
from backend.tests.photo_shown import look
from backend.tests.test_api_v2 import server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_review_guard_2026_12_20 import assign
from backend.tests.test_crosscheck_verdict import decide, goodbad, held_pass, project_of, stand_in, terminal, upload
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)


@pytest.fixture
def sent(team, monkeypatch):  # noqa: F811
    """A photo that ``admin`` passed while one person was enough, sent as a candidate for a label."""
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
