"""What a live walk of 2026-12-25 found in the assistant's cards and on two pages, one group of tests for each point."""
import csv
import hashlib
import io
import json

import pytest

from backend.api.v2 import access, decision_records, history_entries, store
from backend.assistant import decision_preview, intent, own_page
from backend.assistant.runtime import approval_target
from backend.tests.photo_shown import look_line
from backend.tests.test_api_v2_reports import files
from backend.tests.test_assistant_cards_match_writes_2026_12_22 import line_record
from backend.tests.test_crosscheck_verdict import goodbad, project_of
from backend.tests.test_review_claude_astra_fix_2026_12_22 import finish, propose
from backend.tests.test_review_pace_2026_12_20 import decide, held_run
from backend.tests.test_team_assistant import session  # noqa: F401
from backend.tests.test_team_server import login

pytest_plugins = ["backend.tests.test_team_server"]
MARK = "viaAssistant"
BESIDE = "(도우미 승인)"


def user_id(app, name):
    return next(user["id"] for user in app.state.accounts.users() if user["username"] == name)


def as_user(client, name):
    client.headers.update(login(client, name))


def two_people(session, monkeypatch, name, photos, **settings):  # noqa: F811
    """A finished inspection of a project with the two-person check on, in which the account ``member`` is an inspector."""
    app, client = session
    pid, base, run, summary, rows = held_run(app.state.core, client, monkeypatch, name, photos)
    client.put(base + "/access/assignment", json=dict(userId=user_id(app, "member"), role="inspector")).raise_for_status()
    client.put(base + "/review/settings", json=dict(secondCheckPercent=100, **settings)).raise_for_status()
    return pid, run, summary, [rows[photo]["id"] for photo in photos]


# ---------------------------------------------------------------- the record says that a decision came through a card

def test_a_photo_decided_on_a_card_says_so_everywhere_and_no_other_does(session, monkeypatch):  # noqa: F811
    app, client = session
    pid, base, run, summary, rows = held_run(app.state.core, client, monkeypatch, "카드의 기록", ["page.png", "card.png"])
    jid, page, card = run.split("/")[-1], rows["page.png"]["id"], rows["card.png"]["id"]
    now = dict(revision=0, policyRevision=summary["policyRevision"])
    decide(client, run, summary, page, "NG", 0, visibleMs=900).raise_for_status()
    rid, asked = propose(session, pid, "review_inspection", jid=jid, pid=card, body=dict(decision="NG", override=False, **now))
    assert finish(client, rid, asked, visibleMs=900)["state"] == "done"

    records = {row["rowId"]: row for row in client.get(base + "/decisions").json()["items"]}
    entries = {photo: records[photo]["overrideHistory"] for photo in (page, card)}
    assert [entry.get(MARK) for entry in entries[card]] == [True] and MARK not in entries[page][0]
    assert {**entries[card][0], MARK: None}.keys() == {**entries[page][0], MARK: None}.keys()   # it adds nothing else
    for photo, history in entries.items():
        assert all(history_entries.accepted(dict(entry, pid=photo), place) for place, entry in enumerate(history, 1))
    assert records[page]["verdict"] == records[card]["verdict"] == "불합격"

    listed = {row["id"]: row for row in client.get(run + "/photos").json()["items"]}
    assert listed[card][MARK] is True and not listed[page].get(MARK)
    sheet = {row["사진"]: row for row in csv.DictReader(io.StringIO(client.get(run + "/results.csv").content.decode("utf-8-sig")))}
    assert sheet["card.png"]["검토자"] == f"{sheet['page.png']['검토자']} {BESIDE}" and BESIDE not in sheet["page.png"]["검토자"]
    html, _, sheets = files(client, client.post(run + "/reports"))
    assert html.count(BESIDE) >= 2 and sheets.count(BESIDE) >= 2   # the verdict of the photo and its history

    # Taken back on the page: the entry stays as it was, and the photo is nobody's decision any more.
    client.request("DELETE", f"{run}/photos/{card}/decision",
                   params=dict(revision=1, policyRevision=summary["policyRevision"])).raise_for_status()
    history = {row["rowId"]: row for row in client.get(base + "/decisions").json()["items"]}[card]["overrideHistory"]
    assert [entry.get(MARK) for entry in history] == [True, None]
    assert not {row["id"]: row for row in client.get(run + "/photos").json()["items"]}[card].get(MARK)


def test_a_line_record_decided_on_a_card_says_so(session):  # noqa: F811
    app, client = session
    pid, base, project = goodbad(app.state.core, client, "카드의 라인 기록")
    idents = [hashlib.sha256(name).hexdigest()[:32] for name in (b"page", b"card")]
    for dot, ident in enumerate(idents, 40):
        line_record(project, pid, ident, "재검", dot)
    client.put(f"{base}/line-decisions/{idents[0]}/confirmation",
               json=dict(revision=0, verdict="NG", visibleMs=900)).raise_for_status()
    rid, asked = propose(session, pid, "confirm_line", decision_id=idents[1], body=dict(revision=0, verdict="NG"))
    assert finish(client, rid, asked, visibleMs=900)["state"] == "done"
    with decision_records.preview_connection(store.v2_dir(project)) as db:
        entries = [json.loads(db.execute("select body from mes.decisions where id=?", (ident,)).fetchone()[0])["overrideHistory"]
                   for ident in idents]
    assert MARK not in entries[0][0] and entries[1][0][MARK] is True
    assert all(history_entries.of_line(history[0], 1) for history in entries)
    assert not history_entries.of_line(dict(entries[1][0], **{MARK: "yes"}), 1)


def test_an_entry_of_before_says_nothing_of_the_way():
    entry = dict(event="decision", revision=1, pid=1, actor="검사자", at="2026-12-10T00:00:00+00:00", decision="NG", previous=None)
    assert history_entries.accepted(entry, 1) and history_entries.accepted(dict(entry, **{MARK: True}), 1)
    assert not history_entries.accepted(dict(entry, **{MARK: False}), 1)


# ------------------------------------------------------------- a card does not tell the second person what is hidden

def test_the_reject_cards_of_a_photo_with_a_hidden_first_opinion_and_of_one_without_are_equal(session, monkeypatch):  # noqa: F811
    """The two photos of the walk. Everything a person can see on the card is compared, not one field of it."""
    client = session[1]
    names = ["waits.png", "plain.png"]
    pid, run, summary, photos = two_people(session, monkeypatch, "가린 의견", names, secondCheckBlind=True)
    decide(client, run, summary, photos[0], "OK", 0, visibleMs=900).raise_for_status()
    as_user(client, "member")
    listed = {row["id"]: row for row in client.get(run + "/photos").json()["items"]}
    cards = []
    for photo, name in zip(photos, names):
        revision = listed[photo]["decisionRevision"]
        _, card = propose(session, pid, "review_inspection", jid=run.split("/")[-1], pid=photo, body=dict(
            decision="NG", override=revision > 0, revision=revision, policyRevision=summary["policyRevision"]))
        assert card["type"] == "approval", card
        cards.append(card)
    first, second = (json.loads(json.dumps(card).replace(name, "사진")) for card, name in zip(cards, names))
    assert first["target"]["override"] is not second["target"]["override"]   # the two requests do differ
    assert [row["path"] for row in first["writeValues"]["rows"] if row["path"].startswith("body.")] == ["body.decision"]
    for card in (first, second):
        for key in ("requestId", "digest", "timestamp", "seq"):   # one of its own for every card
            card.pop(key, None)
        # What the card compares and never shows (web/src/assistant/decisionApproval.ts): the photo is another one, and
        # these are the versions of its record.
        for key in ("pid", "revision", "override", "recordDigest"):
            card["target"].pop(key)
        card["target"]["review"].pop("revision")
        card["writeValues"]["rows"] = [row for row in card["writeValues"]["rows"] if row["path"] != "pid"]
    assert first == second


# ------------------------------------------------------------------------------ a card on two different opinions

def test_a_card_on_a_photo_with_two_different_opinions_says_so_as_the_page_does(session, monkeypatch):  # noqa: F811
    client = session[1]
    names = ["split.png", "plain.png"]
    pid, run, summary, (split, plain) = two_people(session, monkeypatch, "갈린 의견", names, secondCheckBlind=False)
    decide(client, run, summary, split, "OK", 0, visibleMs=900).raise_for_status()
    as_user(client, "member")
    decide(client, run, summary, split, "NG", 1, visibleMs=900).raise_for_status()
    seen = {}
    for who in ("member", "admin"):
        as_user(client, who)
        listed = {row["id"]: row for row in client.get(run + "/photos").json()["items"]}
        for photo in (split, plain):
            row = listed[photo]
            _, card = propose(session, pid, "review_inspection", jid=run.split("/")[-1], pid=photo, body=dict(
                decision="NG", override=row["decisionRevision"] > 0, revision=row["decisionRevision"],
                policyRevision=summary["policyRevision"]))
            assert card["type"] == "approval", card
            view = card["target"]["review"]
            assert view.get("returnedForDisagreement", False) is row.get("returnedForDisagreement", False)
            settle = (row.get("settlement") or {}).get("toSettle")
            assert view.get("opinions") == (
                dict(standing=row["disputedDecision"], opinion=row["disputedOpinion"]) if settle else None)
            seen[who, photo] = view.get("returnedForDisagreement"), view.get("opinions")
    assert seen == {("member", split): (True, None), ("member", plain): (None, None), ("admin", plain): (None, None),
                    ("admin", split): (True, dict(standing="OK", opinion="NG"))}


# ------------------------------------------------------------------------------------- the card of a line record

def test_the_card_of_a_line_record_names_the_part_and_what_the_line_was_told(session):  # noqa: F811
    app, client = session
    pid, base, project = goodbad(app.state.core, client, "라인 카드의 부품")
    client.put(base + "/access/assignment", json=dict(userId=user_id(app, "member"), role="inspector")).raise_for_status()
    client.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    named, unnamed, told = (hashlib.sha256(name).hexdigest()[:32] for name in (b"named", b"unnamed", b"told"))
    for dot, (ident, answer) in enumerate(((named, "재검"), (unnamed, "재검"), (told, "합격")), 40):
        line_record(project, pid, ident, answer, dot)
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("update mes.decisions set body=json_set(body,'$.partId','부품-7') where id=?", (named,))

    def card(ident, verdict, revision=0):
        event = propose(session, pid, "confirm_line", decision_id=ident, body=dict(revision=revision, verdict=verdict))[1]
        assert event["type"] == "approval", event
        return event["target"]["review"]

    assert (card(named, "NG")["partId"], card(named, "NG")["lineAnswer"]) == ("부품-7", "REVIEW")
    assert card(unnamed, "NG")["partId"] is None
    assert card(told, "NG")["lineAnswer"] == "OK"
    # A decision changes the verdict of the part, never what the line was told of it. And two people who differ are named.
    look_line(client, base, named)
    client.put(f"{base}/line-decisions/{named}/confirmation",
               json=dict(revision=0, verdict="OK", visibleMs=900)).raise_for_status()
    as_user(client, "member")
    client.put(f"{base}/line-decisions/{named}/confirmation",
               json=dict(revision=1, verdict="NG", visibleMs=900)).raise_for_status()
    end = propose(session, pid, "confirm_line", decision_id=named, body=dict(revision=2, verdict=None))[1]
    assert (end["type"], end["text"]) == ("error", decision_preview.RECHECK), end   # an inspector is told nothing of it
    as_user(client, "admin")
    view = card(named, "NG", 2)
    item = next(row for row in client.get(base + "/review").json()["items"] if row.get("disagreement"))
    assert view["lineAnswer"] == "REVIEW" and view["partId"] == "부품-7"
    assert view["opinions"] == dict(standing=item["disagreement"]["decision"], opinion=item["disagreement"]["opinion"])


# --------------------------------------------------------------------------------------- the owner of a project

@pytest.fixture
def owned(session):  # noqa: F811
    """A project of the account ``member``, and a second person with the right to manage it."""
    app, client = session
    extra = app.state.accounts.create_user("lead", "cobalt rotor cedar glass")
    as_user(client, "member")
    pid = client.post("/api/v2/projects", json=dict(name="소유한 프로젝트")).json()["id"]
    path = f"/api/v2/projects/{pid}/access"
    as_user(client, "admin")
    client.put(path + "/assignment", json=dict(userId=extra["id"], role="manager")).raise_for_status()
    return app, client, pid, path, user_id(app, "member"), extra["id"]


def role_of(client, path, uid):
    return next(user["role"] for user in client.get(path).json()["users"] if user["userId"] == uid)


def as_lead(client):
    answer = client.post("/api/session/login", headers={"Origin": str(client.base_url).rstrip("/")},
                         json=dict(username="lead", password="cobalt rotor cedar glass"))
    answer.raise_for_status()
    client.headers["X-CSRF-Token"] = answer.json()["csrf_token"]


def test_nobody_gives_the_owner_an_individual_role(owned):
    app, client, pid, path, owner, _ = owned
    for become in (lambda: as_lead(client), lambda: as_user(client, "member"), lambda: as_user(client, "admin")):
        become()
        for role in ("viewer", "inspector", "labeller", "manager"):
            answer = client.put(path + "/assignment", json=dict(userId=owner, role=role))
            assert (answer.status_code, answer.json()["code"], answer.json()["message"]) == (409, "owner_role", access.OWNER_ROLE)
        assert role_of(client, path, owner) == "manager"
    assert "소유권" in access.OWNER_ROLE and "이전" in access.OWNER_ROLE
    assert not [event for event in client.get(path).json()["history"] if event.get("userId") == owner]


def test_a_card_for_the_owners_role_is_the_page_instead(owned):
    app, client, pid, path, owner, lead = owned
    as_user(client, "admin")
    end = propose((app, client), pid, "assign_role", "member의 역할을 검사자로 지정하십시오.",
                  body=dict(userId=owner, role="inspector"))[1]
    assert (end["type"], end["reason"], end["text"], end["place"]) == (
        "error", own_page.REASON, access.OWNER_ROLE, dict(screen="settings#project-members"))
    other = propose((app, client), pid, "assign_role", "lead의 역할을 검사자로 지정하십시오.",
                    body=dict(userId=lead, role="inspector"))[1]
    assert other["type"] == "approval" and other["target"]["ownerAssignment"] is False


def test_a_role_that_stands_on_an_owner_is_taken_away(owned):
    """An earlier version let anybody with the right to manage lower the owner."""
    app, client, pid, path, owner, _ = owned
    with store.transaction(project_of(app.state.core, pid)) as state:
        state["projectRoles"][owner] = "inspector"
    as_user(client, "member")
    assert client.put(path + "/assignment", json=dict(userId=owner, role=None)).status_code == 403
    as_user(client, "admin")
    assert role_of(client, path, owner) == "inspector"
    client.put(path + "/assignment", json=dict(userId=owner, role=None)).raise_for_status()
    assert role_of(client, path, owner) == "manager"


def test_the_transfer_takes_the_new_owners_role_away_and_frees_the_old_owner(owned):
    app, client, pid, path, owner, lead = owned
    client.put(path + "/assignment", json=dict(userId=lead, role="viewer")).raise_for_status()
    client.put(path + "/owner", json=dict(userId=lead)).raise_for_status()
    assert role_of(client, path, lead) == "manager"
    client.put(path + "/assignment", json=dict(userId=owner, role="inspector")).raise_for_status()
    assert role_of(client, path, owner) == "inspector"
    assert client.put(path + "/assignment", json=dict(userId=lead, role="viewer")).json()["code"] == "owner_role"


# -------------------------------------------------------------------------------------------------- the small points

@pytest.mark.parametrize("said", [dict(override=True), dict(override=True, revision=0), dict(policyRevision="무효"),
                                  dict(override=True, revision=-3)], ids=["none", "half", "policy", "negative"])
def test_a_refused_pass_keeps_its_sentence_without_the_version_of_the_record(session, monkeypatch, said):  # noqa: F811
    app, client = session
    pid, _, run, _, rows = held_run(app.state.core, client, monkeypatch, "빠진 값", ["a.png"])
    jid, photo = run.split("/")[-1], rows["a.png"]["id"]
    end = propose(session, pid, "review_inspection", jid=jid, pid=photo, body=dict(decision="OK", **said))[1]
    assert (end["reason"], end["place"]) == (own_page.REASON, dict(screen="photo", run=jid, photo=photo)), end
    assert end["text"] == own_page.photo_pass(jid, photo, "a.png").detail


def test_a_refused_pass_of_a_line_record_keeps_its_sentence_too(session):  # noqa: F811
    app, client = session
    pid, _, project = goodbad(app.state.core, client, "빠진 값")
    ident = "e" * 32
    line_record(project, pid, ident, "재검", 40)
    for body in (dict(verdict="OK"), dict(verdict="OK", revision=-1)):
        end = propose(session, pid, "confirm_line", decision_id=ident, body=body)[1]
        assert end["place"] == dict(screen="line", decision=ident), end


@pytest.mark.parametrize("request_, change", [
    ("표본 확인 비율을 1%로 낮춰 주십시오", True), ("표본 비율을 1%로 낮추고 대기 시간을 늘려 주십시오", True),
    ("목표 미검률의 비율을 높여 주십시오", True), ("확인 비율을 높이고 싶습니다", True), ("대기 시간 상태를 늘리십시오", True),
    ("보관하는 모델 목록을 줄여 주십시오", True), ("표본 비율을 줄이십시오", True),
    ("표본 확인 비율을 알려 주십시오", False), ("비율을 낮추지 말고 현황만 알려 주십시오", False), ("대기 시간은 얼마입니까?", False),
])
def test_the_words_for_a_smaller_or_larger_value_ask_for_a_change(request_, change):
    assert intent.classify(request_) == (intent.CHANGE if change else intent.READ_ONLY)


def test_the_model_in_operation_has_no_card_for_its_deletion(session):  # noqa: F811
    app, client = session
    pid, base, project = goodbad(app.state.core, client, "운영 모델 삭제")
    with store.transaction(project) as state:
        store.add_job(state, "earlier", "training", last_state="done")
    end = propose(session, pid, "delete_model", "모델 파일을 삭제하십시오.", model_id="model")[1]
    assert (end["type"], end["reason"], end["place"]) == ("error", own_page.REASON, dict(screen=own_page.MODEL)), end
    assert end["text"] == "이 모델은 지금 사용 중입니다. 다른 모델을 사용하도록 바꾸기 전에는 삭제할 수 없습니다."
    assert propose(session, pid, "delete_model", "모델 파일을 삭제하십시오.", model_id="earlier")[1]["type"] == "approval"


def test_the_kind_of_inspection_is_no_setting_of_a_card(session):  # noqa: F811
    app, client = session
    pid, base, _ = goodbad(app.state.core, client, "검사 구분")
    schema = app.state.assistant.entries["patch_project"]["schema"]["properties"]["body"]["properties"]
    assert "variant" not in schema and "name" in schema
    end = propose(session, pid, "patch_project", "검사 구분을 바꾸십시오.", body=dict(variant="multiclass"))[1]
    assert (end["type"], end["status"]) == ("error", 422)
    with pytest.raises(Exception, match="422"):
        approval_target("patch_project", dict(project_id=pid, body=dict(name="새 이름", variant="multiclass")))


def test_a_card_that_names_the_value_in_force_changes_nothing(session):  # noqa: F811
    """The card says "현재 설정과 같습니다." and no side effect. A save on the page still ends the early release."""
    app, client = session
    pid, base, project = goodbad(app.state.core, client, "같은 값")
    with store.transaction(project) as state:
        state["autoOkOverride"] = dict(modelId="model", enabled=True)
        target = store.miss_rate_target(state)
    rid, card = propose(session, pid, "patch_project", "목표 미검률을 5%로 바꾸십시오.", body=dict(missRateTarget=target))
    assert card["target"]["previousProject"] == dict(missRateTarget=target) and target == .05
    assert finish(client, rid, card)["state"] == "done"
    assert store.read_state(project)["autoOkOverride"]["enabled"] is True
    client.patch(base, json=dict(missRateTarget=target)).raise_for_status()
    assert not store.read_state(project).get("autoOkOverride")
