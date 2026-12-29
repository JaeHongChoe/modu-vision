"""What a live walk of 2026-12-25 found in the assistant's cards and on two pages, one group of tests for each point."""
import csv
import hashlib
import io
import json

import pytest

from backend.api.v2 import access, decision_records, field_settings, history_entries, record_recovery, shown, store
from backend.assistant import decision_preview, intent, own_page
from backend.assistant.runtime import approval_target
from backend.tests.photo_shown import look_line
from backend.tests.test_api_v2_reports import files
from backend.tests.test_assistant_cards_match_writes_2026_12_22 import line_record
from backend.tests.test_assistant_decision_preview import inspection_project  # noqa: F401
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


@pytest.mark.usefixtures("opened_release")   # a person confirms a line record only where the line is offered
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


def test_an_answer_to_a_region_on_a_card_says_so_in_the_record(session, inspection_project):  # noqa: F811
    """A confirmed region is a person's word for a defect. The ledger and the report say how it was given; the answer after
    it says the way of its own."""
    client = session[1]
    args, path, _ = inspection_project
    base = path.split("/inspections/")[0]
    region, = client.get(path + "/photos").json()["items"][0]["regionDecisions"]
    answer = dict(evidenceHash=region["evidenceHash"], decision="confirm")
    rid, card = propose(session, args["project_id"], "review_region", "영역을 불량으로 확인하십시오.", jid=args["jid"], pid=1,
                        index=0, body=answer)
    assert finish(client, rid, card)["state"] == "done"
    record, = client.get(base + "/decisions").json()["items"]
    assert record["regionDecisions"][0][MARK] is True
    assert BESIDE in files(client, client.post(path + "/reports"))[2]
    hidden, = decision_records.unanswered_regions(record["regionDecisions"], "another")
    assert MARK not in hidden and hidden["decision"] is None
    client.put(path + "/photos/1/regions/0/decision", json=dict(answer, decision="dismiss")).raise_for_status()
    record, = client.get(base + "/decisions").json()["items"]
    assert MARK not in record["regionDecisions"][0]
    project = project_of(session[0].state.core, args["project_id"])
    with decision_records.preview_connection(store.v2_dir(project)) as db:
        history = json.loads(db.execute("select body from mes.decisions").fetchone()[0])["regionHistory"]
    assert [entry.get(MARK) for entry in history] == [True, None]


def test_the_mark_goes_with_the_first_opinion_that_is_hidden(session, monkeypatch):  # noqa: F811
    """No card gives a pass today; an entry of an earlier version, or one that an undo brought back, can carry the mark."""
    client = session[1]
    pid, run, summary, (photo,) = two_people(session, monkeypatch, "가린 표시", ["waits.png"], secondCheckBlind=True)
    with monkeypatch.context() as earlier:
        earlier.setattr(shown, "by_assistant", lambda request: {MARK: True})
        decide(client, run, summary, photo, "OK", 0, visibleMs=900).raise_for_status()
    seen = {}
    for who in ("admin", "member"):
        as_user(client, who)
        row, = client.get(run + "/photos").json()["items"]
        seen[who] = MARK in row and row[MARK]
    assert seen["admin"] is True and not seen["member"]
    assert MARK not in json.dumps(client.get(run.split("/inspections/")[0] + "/decisions").json())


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
    # The second person is shown the number 0 for both, so the two requests differ in the photo alone.
    assert [(card["target"]["revision"], card["target"]["override"]) for card in (first, second)] == [(0, False)] * 2
    assert [row["path"] for row in first["writeValues"]["rows"] if row["path"].startswith("body.")] == ["body.decision"]
    for card in (first, second):
        for key in ("requestId", "digest", "timestamp", "seq"):   # one of its own for every card
            card.pop(key, None)
        # What the card compares and never shows (web/src/assistant/decisionApproval.ts): the photo is another one, and
        # this is the version of its record.
        for key in ("pid", "recordDigest"):
            card["target"].pop(key)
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

@pytest.mark.usefixtures("opened_release")   # a person confirms a line record only where the line is offered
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


@pytest.mark.usefixtures("opened_release")   # a person confirms a line record only where the line is offered
@pytest.mark.parametrize("kept", [None, "합격"], ids=["nobody knows", "the answer was kept"])
def test_an_answer_to_the_line_that_nobody_knows_is_not_told_as_a_pass(session, kept):  # noqa: F811
    """The stand-in of a damaged record says that its answer changed, because it may have been a pass. The card and the
    list on the page say what the line was told only when that is known."""
    app, client = session
    pid, base, project = goodbad(app.state.core, client, "손상된 라인 기록")
    ident = hashlib.sha256(b"damaged").hexdigest()[:32]
    stub = record_recovery.placeholder(None, ident, "2026-12-10T00:00:00+00:00", {"part": "부품-9"}, None, pid)
    assert stub["firstAnswerUnknown"] and stub["sourceDecisionChanged"]
    if kept:
        del stub["firstAnswerUnknown"]
    with decision_records.connection(store.v2_dir(project)) as db:
        decision_records.save(db, stub)
    item, = [row for row in client.get(base + "/review").json()["items"] if row["kind"] == "line"]
    card = propose(session, pid, "confirm_line", decision_id=ident, body=dict(revision=0, verdict="NG"))[1]
    assert card["type"] == "approval", card
    assert (item.get("automaticResult"), card["target"]["review"]["lineAnswer"]) == (kept, "OK" if kept else None)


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


def test_only_the_server_administrator_takes_a_standing_role_from_an_owner(owned):
    """The page shows the button to nobody else, so the route and the card ask for the same."""
    app, client, pid, path, owner, _ = owned
    free = dict(userId=owner, role=None)
    as_lead(client)
    # Nothing stands: nobody's rights change, for anybody who manages the project.
    client.put(path + "/assignment", json=free).raise_for_status()
    for standing in ("inspector", "manager"):
        with store.transaction(project_of(app.state.core, pid)) as state:
            state.setdefault("projectRoles", {})[owner] = standing
        for become in (lambda: as_lead(client), lambda: as_user(client, "member")):
            become()
            answer = client.put(path + "/assignment", json=free)
            assert answer.status_code == 403
        as_lead(client)   # the owner with a lower role does not read the list of the members
        assert role_of(client, path, owner) == standing
        assert client.put(path + "/assignment", json=free).json()["message"] == access.OWNER_ROLE_KEPT
        end = propose((app, client), pid, "assign_role", "member의 개별 역할을 해제하십시오.", body=free)[1]
        assert (end["type"], end["reason"], end["text"], end["place"]) == (
            "error", own_page.REASON, access.OWNER_ROLE_KEPT, dict(screen="settings#project-members"))
        as_user(client, "admin")
        rid, card = propose((app, client), pid, "assign_role", "member의 개별 역할을 해제하십시오.", body=free)
        assert finish(client, rid, card)["state"] == "done"
        assert role_of(client, path, owner) == "manager"
        assert owner not in store.read_state(project_of(app.state.core, pid))["projectRoles"]


def test_a_new_account_with_the_owners_name_starts_without_an_individual_role(session):  # noqa: F811
    """A project can name an owner who has no account, for example after a restore."""
    app, client = session
    pid = client.post("/api/v2/projects", json=dict(name="계정이 없는 소유자")).json()["id"]
    other = client.post("/api/v2/projects", json=dict(name="다른 프로젝트")).json()["id"]
    project = project_of(app.state.core, pid)
    with store.transaction(project) as state:
        state["projectOwner"] = "gone"

    def add(**roles):
        return client.post("/api/session/users", json=dict(
            username="gone", password="cobalt rotor cedar glass", administrator=False, projectRoles=roles))

    refused = add(**{other: "viewer", pid: "viewer"})
    assert (refused.status_code, refused.json()["code"], refused.json()["message"]) == (409, "owner_role", access.OWNER_ROLE)
    assert "gone" not in [user["username"] for user in app.state.accounts.users()]
    for one in (project, project_of(app.state.core, other)):
        assert not store.read_state(one).get("projectRoles")   # none of the chosen roles is left behind
    add(**{other: "viewer"}).raise_for_status()
    assert role_of(client, f"/api/v2/projects/{pid}/access", user_id(app, "gone")) == "manager"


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


@pytest.mark.usefixtures("opened_release")   # a person confirms a line record only where the line is offered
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


SAME = "현재 설정과 같습니다."


def settings_kinds(project):
    """What a person asks for, and what the settings page sends for it: only the values that differ from the shown ones,
    and the field check on its own route when no target changes with it (``ProjectSettings.tsx``)."""
    now = field_settings.snapshot(store.read_state(project)).model_dump()
    stricter = dict(now, fieldAuditPercent=now["fieldAuditPercent"] + 20, expected=now)
    return {
        "the value in force": (dict(missRateTarget=.05), None),
        "the default by its name": (dict(missRateTarget=None), None),
        "every value in force": (dict(missRateTarget=.05, targetReviewShare=.10, reviewThreshold=None, directionEnabled=False,
                                      name="같은 값", normalLabel="OK"), None),
        "with a stricter field check": (dict(missRateTarget=.05, fieldSettings=stricter), ("put", "/review/field-settings", stricter)),
        "with a new name": (dict(missRateTarget=.05, name="새 이름"), ("patch", "", dict(name="새 이름"))),
        "a stricter target": (dict(missRateTarget=.03, fieldSettings=now | dict(expected=now)),
                              ("patch", "", dict(missRateTarget=.03))),
        "the stored value of an earlier version": (dict(missRateTarget=.05), ("patch", "", dict(missRateTarget=.05))),
    }


@pytest.mark.parametrize("kind, withdrawn", [
    ("the value in force", False), ("the default by its name", False), ("every value in force", False),
    ("with a stricter field check", False), ("with a new name", False), ("a stricter target", True),
    ("the stored value of an earlier version", True)])
def test_a_card_leaves_the_settings_as_the_page_does(session, kind, withdrawn):  # noqa: F811
    """W8. The card names only what the call changes, and the route has one rule for it and for the page: an early release
    ends with a save of the target. Two equal projects, one changed on a card and one as the page saves."""
    app, client = session
    stored = {}
    for way in ("card", "page"):
        pid, base, project = goodbad(app.state.core, client, "같은 값")
        with store.transaction(project) as state:
            state["autoOkOverride"] = dict(modelId="model", enabled=True)
            if kind.startswith("the stored"):
                state["missRateTarget"] = .2   # shown and used as 5 percent
        asked, page = settings_kinds(project)[kind]
        before = store.read_state(project)
        if way == "card":
            rid, card = propose(session, pid, "patch_project", "말한 값으로 설정을 바꾸십시오.", body=asked)
            if page is None:
                assert (card["type"], card["status"], card["reason"]) == ("error", 409, "assistant_same_settings"), card
                assert card["text"].startswith(SAME) and store.read_state(project) == before
                return
            changed = page[2] if page[0] == "patch" else dict(fieldSettings=page[2])
            assert {key: card["target"][key] for key in changed} == changed
            assert card["target"].keys() - changed.keys() == {"project_id", "projectName", "previousProject"}
            if kind.startswith("the stored"):
                assert card["target"]["previousProject"] == dict(missRateTarget=.2)
            assert finish(client, rid, card)["state"] == "done"
        else:
            getattr(client, page[0])(base + page[1], json=page[2]).raise_for_status()
        after = store.read_state(project)
        assert bool((after.get("autoOkOverride") or {}).get("enabled")) is not withdrawn
        # When a thing was done and the counters of the saves are of each project itself.
        stored[way] = {key: value for key, value in after.items() if value != before.get(key) and key not in (
            "accessHistory", "passCriterionHistory", "stateRevision")}
        stored[way]["name"] = client.get(base).json()["name"]
    assert stored["card"] == stored["page"]


def test_a_save_of_the_target_in_force_ends_the_early_release(session):  # noqa: F811
    """The route's own rule, whoever sends it."""
    app, client = session
    _, base, project = goodbad(app.state.core, client, "직접 저장")
    with store.transaction(project) as state:
        state["autoOkOverride"] = dict(modelId="model", enabled=True)
    client.patch(base, json=dict(missRateTarget=.05)).raise_for_status()
    assert not store.read_state(project).get("autoOkOverride")
