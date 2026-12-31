"""두 번째 사람이 본인의 답을 도우미로 되돌립니다. 카드가 말한 기록과 서버가 남긴 기록이 같아야 합니다."""

from contextlib import contextmanager

import pytest
from httpx import Cookies

from backend.api.v2 import pass_releases, review_claims, store
from backend.tests.test_crosscheck_review_guard_2026_12_20 import assign
from backend.tests.test_crosscheck_verdict import project_of
from backend.tests.test_review_claude_astra_fix_2026_12_22 import finish, propose
from backend.tests.test_review_pace_2026_12_20 import decide, held_run
from backend.tests.test_team_assistant import session  # noqa: F401
from backend.tests.test_team_server import login

pytest_plugins = ["backend.tests.test_team_server"]
SHORT = {"합격": "OK", "불합격": "NG", "재검": "REVIEW"}
# What the model writes as ``records``: nothing, or the opposite of what an own answer taken back records.
WRITTEN = pytest.mark.parametrize("written", [{}, dict(records="disagreement")], ids=["left out", "wrong"])
HIDDEN = pytest.mark.parametrize("hidden", [True, False], ids=["hidden", "shown"])


class Second:
    """``admin`` decides first and ``member``, an inspector, answers second on the review page."""

    def __init__(self, session, monkeypatch, sent, first, answer, hidden):  # noqa: F811
        self.session, (self.app, self.client) = session, session
        # One session for each person: a card is approved in the session it was shown in.
        self.people = {name: (login(self.client, name), Cookies(self.client.cookies)) for name in ("member", "admin")}
        self.admin()
        self.pid, self.base, self.run, self.summary, rows = held_run(
            self.app.state.core, self.client, monkeypatch, "두 번째 답 되돌리기", ["a.png"])
        self.photo = rows["a.png"]["id"]
        assign(self.app, self.client, self.base)
        self.settings(100, hidden)
        decide(self.client, self.run, self.summary, self.photo, first, 0, visibleMs=900).raise_for_status()
        self.member()
        self.sent = sent
        # Whoever is not told of a first pass is shown the number 0 as well. A reject is one at once, for everybody.
        shown = self.row()["decisionRevision"]
        assert shown == (0 if hidden and first == "OK" else 1)
        decide(self.client, self.run, self.summary, self.photo, answer, shown, visibleMs=900).raise_for_status()

    def settings(self, percent, hidden):
        path = self.base + "/review/settings"
        seen = dict(secondCheckPercent=self.client.get(path).json()["secondCheckPercent"])   # an off beside another setting
        self.client.put(path, json=dict(                                                     # has to say what was read
            secondCheckPercent=percent, secondCheckBlind=hidden, expected=seen)).raise_for_status()

    def sign_in(self, name):
        headers, self.client.cookies = self.people[name]
        self.client.headers.update(headers)

    def admin(self):
        self.sign_in("admin")

    def member(self):
        self.sign_in("member")

    def row(self):
        row, = [r for r in self.client.get(self.run + "/photos").raise_for_status().json()["items"] if r["id"] == self.photo]
        return row

    def verdict(self):
        """What every list says the photo is now."""
        found, = self.client.get(self.base + "/decisions").raise_for_status().json()["items"]
        return SHORT[found["verdict"]]

    def answers(self):
        state = store.metadata(project_of(self.app.state.core, self.pid))[0]
        return {key: (said["action"], said["who"], (said.get("undone") or {}).get("who"))
                for key, said in state.get("reviewResults", {}).items()}

    def left(self):
        """Everything that is recorded of the photo, as the first person reads it."""
        self.admin()
        record, = self.client.get(self.base + "/decisions").raise_for_status().json()["items"]
        history = [(entry["event"], entry.get("decision"), entry["actor"], entry.get("secondCheck"))
                   for entry in record["overrideHistory"]]
        self.member()
        return history, self.answers()

    def undo(self, **written):
        row = self.row()
        return propose(self.session, self.pid, "undo_inspection", jid=self.run.split("/")[-1], pid=self.photo,
                       revision=row["decisionRevision"], policyRevision=self.summary["policyRevision"], **written)

    def approve(self, rid, card):
        self.sent.clear()
        end = finish(self.client, rid, card)
        after = end["events"][[event["type"] for event in end["events"]].index("decision"):]   # what came of the approval
        results = [event["result"] for event in after if event["type"] == "result" and event.get("result")]
        return end, results[-1] if results else None


@pytest.fixture
def sent(monkeypatch):
    """What each undo said it expects to record, once for each time it was stored. The question what would count as passed
    (``pass_releases``) makes the same writes and takes them back: for the card, and again before an approved undo."""
    said, tried, ask, taken_back = [], [], review_claims.require_records, pass_releases._taken_back

    @contextmanager
    def trying(db):
        tried.append(True)
        try:
            with taken_back(db):
                yield
        finally:
            tried.pop()

    def records(expected, kind):
        if not tried and not pass_releases.only_asked():
            said.append(expected)
        return ask(expected, kind)

    monkeypatch.setattr(pass_releases, "_taken_back", trying)
    monkeypatch.setattr(review_claims, "require_records", records)
    return said


@WRITTEN
@HIDDEN
@pytest.mark.parametrize("word", ["OK", "NG"])
def test_an_own_agreement_is_taken_back_and_the_first_decision_waits_again(session, monkeypatch, sent, word, hidden, written):  # noqa: F811
    case = Second(session, monkeypatch, sent, word, word, hidden)
    before, answers = case.left()
    (item, agreed), = answers.items()
    assert agreed == ("agree", "member", None)
    rid, card = case.undo(**written)
    view = card["target"]["review"]
    waits = word == "OK"   # one person's reject is a reject at once; their pass is none until a second person agrees
    assert (view["recordedAs"], view["takesBack"], view["previous"]) == ("undo", "agreement", word), view
    assert (view["reviewAfterUndo"], view["initial"]) == (waits, word) and "admin" not in str(view), view
    assert all(row["path"] != "records" for row in card["writeValues"]["rows"])
    end, told = case.approve(rid, card)
    assert end["state"] == "done" and sent == ["undo"], end["events"][-1]
    history, answers = case.left()
    assert history == before and not [entry for entry in history if "disagree" in f"{entry[0]} {entry[3]}"]
    assert answers == {item + "/undone/1": ("agree", "member", "member")}
    assert (told["tookBack"], told["standing"], "recordedAs" in told) == ("agreement", "REVIEW" if waits else "NG", False), told
    assert case.verdict() == told["standing"]
    case.admin()
    assert case.row()["secondCheck"] == "pending"


@WRITTEN
@HIDDEN
@pytest.mark.parametrize(("first", "answer", "after"), [("NG", "OK", "NG"), ("OK", "NG", "REVIEW")],
                         ids=["with a reject", "with a pass"])
def test_an_own_disagreement_is_taken_back(session, monkeypatch, sent, first, answer, after, hidden, written):  # noqa: F811
    """With a reject: the reject stands again. With a pass: no undo brings a pass back (rule 6 of ``verdicts``), and the card
    says before the approval that the photo stays a re-check."""
    case = Second(session, monkeypatch, sent, first, answer, hidden)
    before, answers = case.left()
    assert before[-1][:3] == ("decision", None, "member") and case.verdict() == "REVIEW", before
    assert list(answers.values()) == [("disagree", "member", None)], answers
    rid, card = case.undo(**written)
    view = card["target"]["review"]
    assert (view["recordedAs"], view["takesBack"], view["previous"]) == ("undo", "opinion", None), view
    assert ("REVIEW" if view["reviewAfterUndo"] else view["initial"]) == after and "admin" not in str(view), view
    end, told = case.approve(rid, card)
    assert end["state"] == "done" and sent == ["undo"], end["events"][-1]
    history, kept = case.left()
    assert history[:-1] == before and (history[-1][0], history[-1][2]) == ("undo", "member"), (before, history)
    assert kept == answers, (answers, kept)
    assert (told["tookBack"], told["standing"]) == ("opinion", after) and case.verdict() == after, told
    row = case.row()
    assert row["decision"] == ("NG" if first == "NG" else None)
    if first == "OK":
        assert row["needsReview"] and row["returnedFor"] == "decision_undone", row


@HIDDEN
def test_a_card_whose_word_is_no_longer_true_records_nothing(session, monkeypatch, sent, hidden):  # noqa: F811
    """The same agreement is taken back in another window while the card is open."""
    case = Second(session, monkeypatch, sent, "OK", "OK", hidden)
    rid, card = case.undo()
    assert card["target"]["review"]["takesBack"] == "agreement"
    case.client.delete(f"{case.run}/photos/{case.photo}/decision", params=dict(
        revision=1, policyRevision=case.summary["policyRevision"])).raise_for_status()
    left = case.left()
    end, told = case.approve(rid, card)
    assert end["state"] == "failed" and "standing" not in (told or {}) and case.left() == left, end["events"][-1]


@pytest.mark.parametrize("written", [{}, dict(records="undo")], ids=["left out", "wrong"])
def test_after_an_agreement_was_taken_back_the_word_of_the_card_is_sent(session, monkeypatch, sent, written):  # noqa: F811
    """The server reads a silent undo at this number as a repeat and refuses it. The card says that a disagreement with the
    other person's decision will be recorded, so the approved request says that too."""
    case = Second(session, monkeypatch, sent, "OK", "OK", False)
    rid, card = case.undo()
    assert case.approve(rid, card)[0]["state"] == "done"
    # While the photo waits for a second person, the assistant records nothing of theirs on it.
    _, refused = case.undo(**written)
    assert (refused["type"], refused["status"]) == ("error", 409), refused
    case.admin()
    case.settings(0, False)
    case.member()
    rid, card = case.undo(**written)
    view = card["target"]["review"]
    assert view["recordedAs"] == "disagreement" and "takesBack" not in view, view
    end, told = case.approve(rid, card)
    assert end["state"] == "done" and sent == ["disagreement"], end["events"][-1]
    assert told["recordedAs"] == "disagreement" and "tookBack" not in told and told["standing"] == case.verdict() == "REVIEW"
    entry = case.left()[0][-1]
    assert (entry[0], entry[2]) == ("disagreement", "member"), entry


def test_an_undo_that_nobody_can_make_gets_no_card(session, monkeypatch, sent):  # noqa: F811
    """A waiting pass is a photo nobody decided for whoever is not told of it, and a photo about which others disagree holds
    nothing of this person's."""
    case = Second(session, monkeypatch, sent, "OK", "OK", True)
    rid, card = case.undo()
    assert case.approve(rid, card)[0]["state"] == "done"
    left = case.left()
    _, refused = case.undo()
    assert (refused["type"], refused["status"]) == ("error", 412) and "admin" not in str(refused), refused
    assert case.left() == left
