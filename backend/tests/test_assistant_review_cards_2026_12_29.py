"""확인할 일의 항목을 맡거나 풀거나 넘겨받는 카드: 무엇이 적히고 언제 거절되는지 확인합니다. 질문은 화면에서만 끝냅니다."""

import json
from contextlib import contextmanager
from datetime import datetime

import httpx
import pytest

from backend.api.v2 import store
from backend.assistant import review_preview
from backend.tests.test_api_v2 import png
from backend.tests.test_crosscheck_review_guard_2026_12_20 import assign
from backend.tests.test_crosscheck_verdict import goodbad, project_of
from backend.tests.test_review_claude_astra_fix_2026_12_22 import finish, propose, second_check
from backend.tests.test_review_pace_2026_12_20 import held_run
from backend.tests.test_team_assistant import session, wait  # noqa: F401
from backend.tests.test_team_server import ORIGIN, login

pytest_plugins = ["backend.tests.test_team_server"]
QUESTION = "표면의 얇은 선이 긁힘인지\n가공 자국인지 알려 주십시오."


@contextmanager
def member(client):
    """The other person's own window."""
    with httpx.Client(transport=client._transport, base_url=ORIGIN) as peer:
        peer.headers.update(login(peer, "member"))
        yield peer


def step(session, pid, item, action, **more):  # noqa: F811
    return propose(session, pid, "review_action", body=dict(item=item, action=action, **more))


def instant(holder):
    """The same moment, however the queue and the claim write it."""
    return dict(holder, at=datetime.fromisoformat(holder["at"]))


def refused(card, reason):
    assert card["type"] == "error" and card["text"] == reason, card
    assert card["reason"] == "assistant_review_item", card


@pytest.fixture
def asked(session):  # noqa: F811
    """``member`` asked about a photo; ``admin`` is signed in and has taken the question."""
    app, client = session
    client.headers.update(login(client, "admin"))
    pid, base, _ = goodbad(app.state.core, client, "질문")
    client.post(base + "/imports", files=[("files", ("a.png", png(), "image/png"))]).raise_for_status()
    photo, = client.get(base + "/photos").json()["items"]
    user = assign(app, client, base)
    client.put(base + "/access/assignment", json=dict(userId=user["id"], role="labeller")).raise_for_status()
    with member(client) as peer:
        peer.post(base + "/review/flag", json=dict(photoId=photo["id"], reason=QUESTION)).raise_for_status()
    item, = [row["id"] for row in client.get(base + "/review").json()["items"] if row["kind"] == "expert"]
    client.post(base + "/review/actions", json=dict(item=item, action="claim")).raise_for_status()
    return client, base, pid, photo, item


@pytest.mark.parametrize("taken", [True, False], ids=["taken", "nobody took it"])
def test_a_question_is_ended_on_the_page_only(session, asked, taken):  # noqa: F811
    """The page asks for a typed answer (AD-15). The assistant names the photo and shows the way to this very question."""
    client, base, pid, photo, item = asked
    if not taken:
        client.post(base + "/review/actions", json=dict(item=item, action="release")).raise_for_status()
    project = project_of(session[0].state.core, pid)
    before = store.metadata(project)[0]
    rid, end = step(session, pid, item, "resolve", note="모델이 지어낸 답")
    assert (end["type"], end["status"], end["reason"], end["tool"]) == (
        "error", 409, "assistant_own_page", "review_action"), end
    name = photo.get("file") or photo.get("name")
    assert f"‘{name}’" in end["text"] and "질문의 답은 사람이 화면에서 적어야" in end["text"], end
    assert end["place"] == dict(screen="today", question=item)
    assert not [event for event in wait(client, rid, "failed")["events"] if event["type"] == "approval"]
    after = store.metadata(project)[0]
    for part in ("expertFlags", "reviewResults", "reviewClaims"):
        assert after.get(part) == before.get(part), part
    with member(client) as peer:
        row, = peer.get(base + "/review/questions", params=dict(photoId=photo["id"])).raise_for_status().json()["items"]
    assert row["state"] != "answered" and not row.get("answer"), row


def test_the_list_opens_with_the_question_that_the_place_names(session, asked):  # noqa: F811
    """Today shows one row for the questions of a project. The page asks the list for this one."""
    client, base, pid, photo, item = asked
    with member(client) as peer:
        peer.post(base + "/review/flag", json=dict(photoId=photo["id"], reason="다른 질문입니다.")).raise_for_status()
    ids = [row["id"] for row in client.get(base + "/review").json()["items"] if row["kind"] == "expert"]
    assert len(ids) == 2 and item in ids
    for wanted in ids:
        place = step(session, pid, wanted, "resolve")[1]["place"]
        row, = client.get(base + "/review", params=dict(summary=True, kind="expert", focus=place["question"])).json()["items"]
        assert row["id"] == wanted and row["group"]["total"] == 2


def test_an_answer_from_the_page_is_read_by_whoever_asked(session, asked):  # noqa: F811
    client, base, pid, photo, item = asked
    assert step(session, pid, item, "resolve")[1]["reason"] == "assistant_own_page"
    client.post(base + "/review/actions", json=dict(item=item, action="resolve", note="긁힘입니다.")).raise_for_status()
    with member(client) as peer:
        row, = peer.get(base + "/review/questions", params=dict(photoId=photo["id"])).raise_for_status().json()["items"]
    assert (row["state"], row["answer"]) == ("answered", "긁힘입니다.")
    refused(step(session, pid, item, "resolve")[1], review_preview.ANSWERED)


def test_a_question_that_is_not_theirs_to_answer_shows_no_way(session, asked):  # noqa: F811
    client, base, pid, photo, item = asked
    project = project_of(session[0].state.core, pid)
    with store.transaction(project) as state:
        state["reviewClaims"][item]["owner"] = "member"
    refused(step(session, pid, item, "resolve")[1], review_preview.HELD)
    client.headers.update(login(client, "member"))
    refused(step(session, pid, item, "resolve")[1], review_preview.UNLISTED)   # the list of a labeller has no questions
    client.headers.update(login(client, "admin"))
    with store.transaction(project) as state:
        del state["expertFlags"][photo["id"]]
    refused(step(session, pid, item, "resolve")[1], review_preview.WITHDRAWN)


@pytest.fixture
def two_runs(session, monkeypatch):  # noqa: F811
    """A photo of the same name in two inspections, both to be confirmed. ``admin`` is signed in."""
    app, client = session
    pid, base, *_ = held_run(app.state.core, client, monkeypatch, "같은 이름", ["a.png"])
    assign(app, client, base)
    items = [row for row in client.get(base + "/review").json()["items"] if row["kind"] == "inspection"]
    return client, base, pid, items[0]


def test_the_card_names_the_photo_its_list_and_its_inspection(session, two_runs):  # noqa: F811
    client, base, pid, row = two_runs
    rid, card = step(session, pid, row["id"], "claim")
    assert card["target"]["reviewItem"] == dict(
        kind="inspection", listed=True, holder=None, photoName="a.png", inspection=row["runDisplayName"])
    assert finish(client, rid, card)["state"] == "done"
    held, = [r for r in client.get(base + "/review").json()["items"] if r["id"] == row["id"]]
    _, card = step(session, pid, row["id"], "release")
    assert instant(card["target"]["reviewItem"]["holder"]) == instant(dict(who="admin", at=held["claimedAt"], mine=True))
    refused(step(session, pid, row["id"], "takeover")[1], review_preview.OWN)


def test_who_holds_the_item_stands_on_the_card(session, two_runs):  # noqa: F811
    client, base, pid, row = two_runs
    refused(step(session, pid, row["id"], "takeover")[1], review_preview.FREE)
    refused(step(session, pid, row["id"], "release")[1], review_preview.FREE)
    with member(client) as peer:
        held = peer.post(base + "/review/actions", json=dict(item=row["id"], action="claim")).raise_for_status().json()
        refused(step(session, pid, row["id"], "claim")[1], review_preview.HELD)
        for action in ("release", "takeover"):
            _, card = step(session, pid, row["id"], action)
            assert instant(card["target"]["reviewItem"]["holder"]) == instant(dict(who="member", at=held["claimedAt"], mine=False))
        rid, card = step(session, pid, row["id"], "takeover")
        # The same person gives it back and takes it again: another assignment, and no longer the one of the card.
        for action in ("release", "claim"):
            peer.post(base + "/review/actions", json=dict(item=row["id"], action=action)).raise_for_status()
    last = finish(client, rid, card)["events"][-1]
    assert (last["status"], last["text"]) == (412, review_preview.HOLDER_CHANGED), last
    rid, card = step(session, pid, row["id"], "takeover")
    assert finish(client, rid, card)["state"] == "done"
    assert store.metadata(project_of(session[0].state.core, pid))[0]["reviewClaims"][row["id"]]["owner"] == "admin"


def test_an_unknown_item_has_no_card(session, two_runs):  # noqa: F811
    _, _, pid, row = two_runs
    for item in ("inspection/" + "0" * 32 + "-1", "second/" + row["id"] + "/1"):
        for action in ("claim", "takeover"):
            refused(step(session, pid, item, action)[1], review_preview.UNLISTED)
    refused(step(session, pid, row["id"], "resolve")[1], review_preview.NO_QUESTION)


def test_a_second_check_tells_nothing_of_the_first_opinion(session, monkeypatch):  # noqa: F811
    """A manager is told that the photo waits for a second person, as in their list. Nothing of the first one."""
    _, pid, item = second_check(session, monkeypatch, blind=True)
    _, card = step(session, pid, item, "release")
    view = card["target"]["reviewItem"]
    assert view.keys() == {"kind", "listed", "holder", "photoName", "inspection"} and view["kind"] == "second"
    assert "admin" not in json.dumps(card, ensure_ascii=False) and view["holder"]["who"] == "member"


def test_whoever_is_not_told_reads_the_same_card(session, monkeypatch):  # noqa: F811
    """For an inspector a photo that waits for its second person is a re-check like any other (``blind_role``)."""
    from backend.tests.test_review_pace_2026_12_20 import decide

    app, client = session
    pid, base, run, summary, _ = held_run(app.state.core, client, monkeypatch, "두 사람 확인", ["a.png"])
    person = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    client.put(base + "/access/assignment", json=dict(userId=person, role="inspector")).raise_for_status()
    client.put(base + "/review/settings", json=dict(secondCheckPercent=100, secondCheckBlind=True)).raise_for_status()
    item = f"inspection/{run.rsplit('/', 1)[1]}-1"
    cards = []
    for first in (False, True):
        if first:
            client.headers.update(login(client, "admin"))
            decide(client, run, summary, 1, "OK", 0, visibleMs=900).raise_for_status()
        client.headers.update(login(client, "member"))
        _, card = step(session, pid, item, "claim")
        cards.append(card["target"]["reviewItem"])
        # The number of the second check itself is no item of theirs, in the words for any unknown one.
        hidden = f"second/{item}/1"
        for action in ("claim", "release"):
            refused(step(session, pid, hidden, action)[1], review_preview.UNLISTED)
    assert cards[0] == cards[1] and cards[0]["kind"] == "inspection"
    assert "admin" not in json.dumps(cards)
