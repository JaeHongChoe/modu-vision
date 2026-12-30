"""Independent review of the first whole-product walk (ed1050b21..1a988e892), 2026-12-19.

Each test states the behaviour the product should have. A strict xfail marks a defect that is still
present; it starts to pass, and therefore fails the suite, once the defect is fixed.
"""

import pytest

from backend.api.v2 import decision_records, store
from backend.tests.photo_shown import look_line
from backend.tests.test_api_v2 import png, server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import goodbad, held_pass, stand_in
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("line_passes")  # the pass path, which the product does not release yet


# ------------------------------------------------------------------ AW-1: line pass before a second person agrees

# AW-1, fixed by the verdict rewrite of the base (no pass after one person on a line photo): a line
# resend stays unanswered until a second person agrees.
@pytest.mark.usefixtures("opened_release")
def test_a_line_pass_is_not_answered_before_a_second_person_agrees(team, monkeypatch):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "라인 두 사람 확인")
    stand_in(monkeypatch, held_pass)
    person = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    api.put(base + "/access/assignment", json=dict(userId=person, role="inspector")).raise_for_status()
    settings = api.put(base + "/review/settings", json={"secondCheckPercent": 100})
    assert settings.status_code == 200, settings.text
    key = api.post(base + "/inference-keys", json={"name": "검사 라인"}).json()["key"]

    def send():
        return api.post(base + "/models/operating/infer", files={"file": ("part.png", png(dot=0), "image/png")},
                        headers={"Authorization": "Bearer " + key, "Idempotency-Key": "part-1"})

    first = send()
    assert first.status_code == 200, first.text
    answer = first.json()
    assert answer["verdict"] == "재검", answer
    look_line(api, base, answer["decisionId"])
    confirmed = api.put(base + f"/line-decisions/{answer['decisionId']}/confirmation",
                        json={"revision": 0, "verdict": "OK"})
    assert confirmed.status_code == 200, confirmed.text
    with decision_records.connection(store.v2_dir(project)) as db:
        assert db.execute("select count(*) from mes.decisions").fetchone()[0] >= 1
    # Only one person has looked at the photo. The resend must not be answered as a pass yet.
    again = send()
    assert confirmed.json()["overrideHistory"][-1]["secondCheck"] == "pending"
    assert again.status_code == 200, again.text
    pending = again.json()
    assert (pending["decisionId"], pending["verdict"], pending["reasons"]) == (
        answer["decisionId"], "재검", ["second_check_pending"])
    endpoint = base + f"/line-decisions/{answer['decisionId']}/confirmation"
    refused = api.put(endpoint, json=dict(revision=1, verdict="OK"))
    assert refused.status_code == 409 and refused.json()["code"] == "second_check_same_person"
    assert send().json()["verdict"] == "재검"
    api.headers.update(login(api, "member"))
    look_line(api, base, answer["decisionId"])
    api.put(endpoint, json=dict(revision=1, verdict="OK")).raise_for_status()
    final = send()
    assert final.status_code == 200
    result = final.json()
    assert (result["decisionId"], result["verdict"], result["reasons"]) == (
        answer["decisionId"], "합격", ["operator_decision"])


# ------------------------------------------------------------------ AW-2: card values the route will not store

def _card(app, tool, args, target=None):
    from backend.assistant import approval_values
    from backend.assistant.catalogue import catalogue

    entry = catalogue(app.openapi())[tool]
    review = approval_values.ReviewedWrite.prepare(tool, entry["schema"], args, target or {})
    return {row["path"]: row for row in review.fields["rows"]}


# AW-2 (7c6b56085), fixed: a partial update keeps a left-out value, so the card shows no default for it.
@pytest.mark.parametrize("tool,args,omitted", [
    ("patch_project", dict(project_id="p", body={"fieldSettings": {
        "fieldAuditPercent": 10, "goodOnlyStartingMode": "hold_until_verified",
        "expected": {"fieldPendingHours": 48, "fieldAuditPercent": 5, "goodOnlyStartingMode": "hold_until_verified"},
    }}), "body.fieldSettings.fieldPendingHours"),
], ids=["project-field-settings"])
def test_the_card_does_not_show_a_default_for_a_value_the_partial_update_keeps(server, tool, args, omitted):  # noqa: F811
    app, _ = server
    rows = _card(app, tool, args)
    assert omitted not in rows, rows[omitted]


# ------------------------------------------------------------------ AW-3: one word for one thing

# AW-3 (7c6b56085), fixed: the card uses the glossary name for the seed.
def test_approval_card_labels_use_the_glossary_name_for_the_seed():
    from backend.assistant.approval_labels import FIELDS

    assert FIELDS["seed"] == "무작위 시작값"


# ------------------------------------------------------------------ AW-4: a read must not fail an approval

def test_a_value_a_read_records_does_not_move_the_approval_revision():
    from copy import deepcopy

    from backend.api.v2 import approval_revision

    state = {"version": 2, "photos": {"a": {"label": "불량"}}, "jobs": {"m": {"kind": "training", "last_state": "done"}},
             "review_threshold": .5, "secondCheckPercent": 10}
    before = approval_revision.revision(state)
    opened = deepcopy(state)
    opened["jobs"]["m"].update(frozenResults={"correct": 3}, evaluation={"total": 4}, comparisonScores={"k": 1},
                               durationRecorded=True)
    assert approval_revision.revision(opened) == before
    moved = deepcopy(opened)
    moved["photos"]["a"]["label"] = "양품"
    moved["review_threshold"] = .6
    moved["somethingAddedLater"] = 1
    assert approval_revision.changed(before, approval_revision.revision(moved)) == [
        "사진 기록", "판정 기준", "그 밖의 프로젝트 설정"]
    stopped = deepcopy(state)
    stopped["jobs"]["m"]["last_state"] = "failed"
    assert approval_revision.changed(before, approval_revision.revision(stopped)) == ["모델과 작업 기록"]
    named = approval_revision.with_name(before, "이름")
    assert approval_revision.changed(named, approval_revision.with_name(before, "새 이름")) == ["프로젝트 이름"]
    assert approval_revision.changed('"0123"', before) == ["프로젝트 전체"]
    assert "사진 기록, 판정 기준" in approval_revision.message(["사진 기록", "판정 기준"])


def test_a_stale_approval_names_what_changed():
    from starlette.requests import Request

    from backend.api.v2 import approval_revision, routes
    from backend.api.v2.errors import ApiV2Error

    state = {"version": 2, "photos": {}, "jobs": {"m": {"kind": "training"}}, "secondCheckPercent": 10}
    expected = approval_revision.revision(state)
    request = Request({"type": "http", "headers": [(b"if-match", expected.encode())]})
    routes._check_approval_revision(request, dict(state, jobs={"m": {"kind": "training", "frozenResults": {}}}))
    with pytest.raises(ApiV2Error) as refused:
        routes._check_approval_revision(request, dict(state, secondCheckPercent=100))
    assert refused.value.status == 412
    assert "현장 확인 설정" in refused.value.message
