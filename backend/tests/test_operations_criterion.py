"""A second writer cannot silently relax the settings reviewed in the overview."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from backend.api.v2 import store
from backend.api.v2.errors import ApiV2Error
from backend.tests.test_api_v2 import create, server  # noqa: F401
from backend.tests.test_operating_model import _project, mark_designated
from backend.tests.test_team_server import login, team  # noqa: F401


def draft(api, base, **edit):
    status = api.get(base + "/operations-status")
    status.raise_for_status()
    data = status.json()
    return dict(expectedModelId=data["activeModelId"], expectedRevision=data["passCriterionRevision"],
                reason="저장 평가와 대조", **edit)


def save(api, base, body, **context):
    return api.put(base + "/operations-status/pass-criterion", json=body, **context)


@pytest.mark.parametrize("path", ["/pass-criterion", "/operations-status/pass-criterion"])
def test_both_criterion_routes_bind_a_relaxation_to_the_review_and_typed_phrase(server, path):
    _, api = server
    base = "/api/v2/projects/" + create(api)
    save(api, base, draft(api, base, minimumDefects=120)).raise_for_status()
    request = draft(api, base, minimumDefects=5, confirmation="기준 완화")
    before = api.get(base + "/designations").json()
    for invalid in [
        {k: v for k, v in request.items() if k not in ("expectedRevision", "confirmation")},
        {k: v for k, v in request.items() if k != "expectedRevision"},
        {k: v for k, v in request.items() if k != "confirmation"},
        dict(request, expectedRevision="short"),
        dict(request, reason="\u200b\u3164"),
        dict(request, confirmation="자동 합격 허용"),
        dict(request, confirmation="기준 완화\u200b"),
    ]:
        assert api.put(base + path, json=invalid).status_code == 422
        assert api.get(base + "/designations").json() == before
    assert api.get(base + "/operations-status").json()["passCriterion"]["minimumDefects"] == 120
    response = api.put(base + path, json=request)
    assert response.status_code == 200 and response.json()["minimumDefects"] == 5
    stale = api.put(base + path, json=request)
    assert stale.status_code == 412 and stale.json()["code"] == "pass_criterion_changed"
    after = api.get(base + "/designations").json()["passCriterionHistory"]
    assert [row["minimumDefects"] for row in after] == [120, 5]


@pytest.mark.parametrize("path", ["/pass-criterion", "/operations-status/pass-criterion"])
def test_exception_release_and_retention_require_different_confirmations(server, path):
    app, api = server
    pid = create(api)
    base = "/api/v2/projects/" + pid
    model = "job_reviewed"
    project = _project(app, pid)
    (Path(project["models_dir"]) / model).mkdir(parents=True)
    with store.transaction(project) as state:
        store.add_job(state, model, "training", last_state="done")
    mark_designated(app.state.project_dir, pid, model)
    for edit, word, wrong in [
        (dict(allowException=True), "자동 합격 허용", "기준 완화"),
        (dict(minimumDefects=90), "예외 유지", "자동 합격 허용"),
        (dict(allowException=True), "예외 유지", "자동 합격 허용"),
        (dict(minimumDefects=20, allowException=False), "기준 완화", "예외 유지"),
    ]:
        current = draft(api, base, **edit)
        before = api.get(base + "/designations").json()
        for invalid in [current, dict(current, confirmation=wrong)]:
            reply = api.put(base + path, json=invalid)
            assert reply.status_code == 422 and reply.json()["code"] == "criterion_confirmation_required"
            assert api.get(base + "/designations").json() == before
        api.put(base + path, json=dict(current, confirmation=word)).raise_for_status()
    summary = api.get(base + "/operations-status").json()["passCriterion"]
    assert summary["minimumDefects"] == 20 and not summary["exceptionEnabled"]
    assert len(api.get(base + "/designations").json()["passCriterionHistory"]) == 4


def test_simultaneous_overview_edits_share_one_review(server):
    _, api = server
    base = "/api/v2/projects/" + create(api)
    edits = [draft(api, base, minimumDefects=n) for n in (60, 90)]
    assert edits[0]["expectedRevision"] == edits[1]["expectedRevision"]
    with ThreadPoolExecutor(2) as pool:
        replies = list(pool.map(lambda item: save(api, base, item), edits))
    statuses = [r.status_code for r in replies]
    assert sorted(statuses) == [200, 412]
    assert replies[statuses.index(412)].json()["code"] == "pass_criterion_changed"
    applied = edits[statuses.index(200)]["minimumDefects"]
    recorded = api.get(base + "/designations").json()["passCriterionHistory"]
    assert len(recorded) == 1 and recorded[0]["minimumDefects"] == applied
    assert api.get(base + "/operations-status").json()["passCriterion"]["minimumDefects"] == applied
    save(api, base, draft(api, base, minimumDefects=30, confirmation="기준 완화")).raise_for_status()
    assert save(api, base, edits[0]).status_code == 412
    assert api.get(base + "/operations-status").json()["passCriterion"]["minimumDefects"] == 30


@pytest.mark.parametrize("changed", ["minimum", "exception", "evaluation", "redesignated", "target"])
def test_reviewed_exception_cannot_outlive_its_basis(server, changed):
    app, api = server
    pid = create(api)
    project = _project(app, pid)
    base = "/api/v2/projects/" + pid
    model = "job_criterion"
    (Path(project["models_dir"]) / model).mkdir(parents=True)
    with store.transaction(project) as state:
        state["normal_label"] = "OK"
        store.add_job(state, model, "training", last_state="done",
                      resultSummary=dict(split="test", confusion=dict(labels=["OK", "NG"], cells=[[2, 0], [0, 7]])))
    mark_designated(app.state.project_dir, pid, model)
    facts = api.get(base + "/operations-status").json()["passCriterion"]["facts"]
    assert (facts["defects"], facts["missed"], facts["split"]) == (7, 0, "test")
    proposed = draft(api, base, allowException=True, confirmation="자동 합격 허용")
    assert proposed["expectedModelId"] == model
    if changed in ("minimum", "exception"):
        edit = dict(minimumDefects=120) if changed == "minimum" else dict(allowException=True, confirmation="자동 합격 허용")
        api.put(base + "/pass-criterion", json=dict(draft(api, base, **edit), reason="다른 설정")).raise_for_status()
    elif changed == "redesignated":
        mark_designated(app.state.project_dir, pid, model)
    elif changed == "target":
        with store.transaction(project) as state:
            state["missRateTarget"] = 0.01
    else:
        with store.transaction(project) as state:
            state["jobs"][model]["resultSummary"]["confusion"]["cells"][1] = [1, 6]
    before = api.get(base + "/designations").json()
    stale = save(api, base, proposed)
    assert stale.status_code == 412 and stale.json()["code"] == "pass_criterion_changed"
    assert api.get(base + "/designations").json() == before
    word = "예외 유지" if changed == "exception" else "자동 합격 허용"
    result = save(api, base, draft(api, base, allowException=True, confirmation=word))
    assert result.status_code == 200 and result.json()["exceptionEnabled"]
    assert api.get(base + "/designations").json()["passCriterionHistory"][-1]["reason"] == proposed["reason"]
    assert save(api, base, draft(api, base, allowException=False)).json()["rule"] == "held"


def test_overview_requires_matching_project_reason_and_revision(server):
    _, api = server
    base = "/api/v2/projects/" + create(api)
    new = "/api/v2/projects/" + create(api)
    current = draft(api, base, minimumDefects=20, confirmation="기준 완화")
    for key, value in [("reason", " "), ("minimumDefects", 0), ("minimumDefects", True),
                       ("minimumDefects", 2**53), ("allowException", "true"),
                       ("expectedRevision", None), ("expectedRevision", "short")]:
        assert save(api, base, {**current, key: value}).status_code == 422
    assert save(api, base, {k: v for k, v in current.items() if k != "expectedRevision"}).status_code == 422
    assert save(api, base, dict(current, allowException=True)).status_code == 409
    assert save(api, base, dict(current, expectedModelId="other")).status_code == 412
    assert save(api, new, current).status_code == 412
    assert "passCriterionHistory" not in api.get(base + "/designations").json()
    assert "passCriterionHistory" not in api.get(new + "/designations").json()


def test_repair_keeps_the_exact_legacy_minimum_and_blocks_a_rounded_collision(server):
    _, api = server
    base = "/api/v2/projects/" + create(api)

    def legacy(count, confirmation=None):
        request = draft(api, base, minimumDefects=count, confirmation=confirmation)
        api.put(base + "/pass-criterion", json=dict(request, reason="이전 설치")).raise_for_status()

    def minimum():
        return api.get(base + "/operations-status").json()["passCriterion"]

    legacy(2**53 + 1)
    assert minimum()["minimumDefectsExact"] == "9007199254740993"
    stale = draft(api, base, minimumDefects=90, confirmation="기준 완화")
    legacy(2**53, "기준 완화")
    assert minimum()["minimumDefectsExact"] == "9007199254740992"
    assert save(api, base, stale).status_code == 412
    save(api, base, draft(api, base, minimumDefects=90, confirmation="기준 완화")).raise_for_status()
    assert minimum()["minimumDefects"] == 90 and minimum().get("minimumDefectsExact") is None
    records = api.get(base + "/designations").json()["passCriterionHistory"]
    assert [record["minimumDefects"] for record in records] == [2**53 + 1, 2**53, 90]


def test_overview_reason_needs_visible_text_and_preserves_the_last_character(server):
    _, api = server
    base = "/api/v2/projects/" + create(api)
    request = draft(api, base, minimumDefects=60)
    limit = "사" * 498 + "𠮷유"
    for reason in ("\u200b \ufeff", "\n\u2060\u200e\t", "\u3164\u115f\u1160\uffa0\u2800", "\ufe0f", limit + "문"):
        response = save(api, base, dict(request, reason=reason))
        assert response.status_code == 422, repr(reason)
    assert "passCriterionHistory" not in api.get(base + "/designations").json()
    save(api, base, dict(request, reason=limit)).raise_for_status()
    assert api.get(base + "/designations").json()["passCriterionHistory"][0]["reason"] == limit


def test_existing_write_restriction_is_still_enforced(server):
    _, api = server
    base = "/api/v2/projects/" + create(api)
    current = draft(api, base, minimumDefects=120)

    def reject(project, state):
        raise ApiV2Error(409, "existing_constraint", "다시 확인하십시오.")

    token = store.check_before_update.set(reject)
    try:
        failed = save(api, base, current)
        assert failed.status_code == 409 and failed.json()["code"] == "existing_constraint"
    finally:
        store.check_before_update.reset(token)
    assert "passCriterionHistory" not in api.get(base + "/designations").json()
    assert save(api, base, current).status_code == 200


def test_criterion_revision_does_not_grant_write_permission(team):
    app, api = team
    auth = login(api, "admin")
    pid = api.post("/api/v2/projects", headers=auth, json={"name": "기준 권한"}).json()["id"]
    base = "/api/v2/projects/" + pid
    uid = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    for role in ("viewer", "inspector", "labeller", "manager"):
        auth = login(api, "admin")
        api.put(base + "/access/assignment", headers=auth, json={"userId": uid, "role": role}).raise_for_status()
        viewer = login(api, "member")
        body = draft(api, base, minimumDefects=1, confirmation="기준 완화")
        assert save(api, base, body, headers=viewer).status_code == 403, role
        assert save(api, base, dict(body, expectedRevision="0" * 64), headers=viewer).status_code == 403
    assert "passCriterionHistory" not in api.get(base + "/designations").json()
    auth = login(api, "admin")
    save(api, base, draft(api, base, minimumDefects=60), headers=auth).raise_for_status()
    assert api.get(base + "/operations-status").json()["passCriterion"]["minimumDefects"] == 60
