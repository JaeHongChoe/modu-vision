"""A photo that waits for its second person is an ordinary re-check for them, with the usual buttons. What they decide
there, in the one-by-one review of the inspection, is their second opinion, with the effect it has from the list of
second checks. Photo 1 is answered from the list, photo 2 in the review, photo 3 was decided by nobody."""
from __future__ import annotations

import json
from contextvars import ContextVar

import pytest

from backend.api.v2 import decision_records, store
from backend.api.v2.errors import ApiV2Error
from backend.assistant import own_page
from backend.assistant.decision_preview import decision_preview
from backend.tests.test_carried_decisions import run_id
from backend.tests.photo_shown import look
from backend.tests.test_crosscheck_verdict import decide, terminal, upload
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

LIST, REVIEW, NOBODY = 1, 2, 3
# What differs between two photos of one run, whoever decided them.
OWN = {"claimedAt", "claimExpiresAt",
       "id", "name", "item", "photoId", "photoName", "photoHash", "evidenceHash", "at", "reviewedAt", "time", "visibleMs"}


class Waiting:
    """The check is on, the project has a receiver, and the first person said ``first`` about photos 1 and 2."""

    def __init__(self, reviewers, monkeypatch, first="OK"):  # noqa: F811
        self.api, self.other, self.base, self.project = reviewers
        monkeypatch.setattr(decision_records.webhook_transport, "destination", lambda url: None)
        self.set(100)
        self.api.put(self.base + "/decision-webhook", json={"url": "https://first.test/notices"}).raise_for_status()
        self.run = upload(self.api, self.base, ["a.png", "b.png", "c.png"])
        self.summary = terminal(self.api, self.run)
        for pid in (LIST, REVIEW):
            decide(self.api, self.run, self.summary, pid, first, 0).raise_for_status()

    def set(self, value):
        self.api.put(self.base + "/review/settings", json={"secondCheckPercent": value}).raise_for_status()

    def photos(self, api):
        return {row["id"]: row for row in api.get(self.run + "/photos").raise_for_status().json()["items"]}

    def key(self, pid):
        return f"second/inspection/{run_id(self.run)}-{pid}/1"

    def make(self, role):
        """The second person's role in the project from now on."""
        member = next(user["id"] for user in self.api.app.state.accounts.users() if user["username"] == "member")
        self.api.put(self.base + "/access/assignment", json=dict(userId=member, role=role)).raise_for_status()

    def act(self, api, item, action, **more):
        return api.post(self.base + "/review/actions", json=dict(item=item, action=action, **more))

    def from_the_list(self, word):
        if word == "OK":
            look(self.other, self.run, LIST)   # a pass is given on the photo that was opened
        for step in (dict(action="claim"), dict(action="decide", verdict=word, visibleMs=600)):
            self.act(self.other, self.key(LIST), **step).raise_for_status()

    def in_the_review(self, word, revision=None, **more):
        """With the number the second person is shown, unless a test names another one (R195)."""
        if revision is None:
            revision = self.photos(self.other)[REVIEW]["decisionRevision"]
        return decide(self.other, self.run, self.summary, REVIEW, word, revision, **{"visibleMs": 600, **more})

    def left(self, pid):
        """Everything that is left of a decision: what each person sees, the record, the opinion, the queue, the notices."""
        state, record = store.metadata(self.project)[0], f"{run_id(self.run)}-{pid}"
        with decision_records.connection(store.v2_dir(self.project)) as db:
            body = json.loads(db.execute("select body from mes.decisions where id=?", (record,)).fetchone()[0])
            sent = [json.loads(row[0])["verdict"] for row in db.execute("select body from mes.outbox order by id")
                    if json.loads(row[0]).get("decisionId") == record]
        queue = [item["kind"] for api in (self.api, self.other) for item in api.get(self.base + "/review").json()["items"]
                 if item.get("run") == run_id(self.run) and item.get("photoId") == str(pid)]
        opinion = state.get("reviewResults", {}).get(self.key(pid))
        return dict(rows=[_shared(self.photos(api)[pid]) for api in (self.api, self.other)], verdict=body["verdict"],
                    reasons=body["reasons"], history=[(row["event"], row["decision"], row["actor"]) for row in body["overrideHistory"]],
                    opinion=opinion and _shared(opinion), queue=queue, sent=sent, claims=state.get("reviewClaims") or {})


def _shared(row):
    return {key: value for key, value in row.items() if key not in OWN and not key.endswith(("Url", "url"))}


@pytest.fixture
def waiting(reviewers, monkeypatch):  # noqa: F811
    return Waiting(reviewers, monkeypatch)


@pytest.mark.parametrize("first,word", [("OK", "OK"), ("OK", "NG"), ("NG", "NG"), ("NG", "OK")])
def test_the_decision_in_the_review_is_the_second_opinion(first, word, reviewers, monkeypatch):  # noqa: F811
    case = Waiting(reviewers, monkeypatch, first)
    if first == "OK":
        # Only who is told that a pass waits finds it in the list of second checks; an inspector finds an ordinary
        # re-check (``test_an_inspector_finds_an_unknown_item_under_the_number_of_a_waiting_pass``).
        case.make("manager")
    case.from_the_list(word)
    answer = case.in_the_review(word)
    assert answer.status_code == 200, answer.text
    listed = case.photos(case.other)[REVIEW]
    listed.pop("returnedForDisagreement", None)   # said in a list only
    assert _shared(answer.json()) == _shared(listed)
    listed, reviewed = case.left(LIST), case.left(REVIEW)
    assert reviewed == listed
    assert (reviewed["opinion"]["action"], reviewed["opinion"]["who"]) == ("agree" if word == first else "disagree", "member")
    shown = "재검" if word != first else "합격" if first == "OK" else "불합격"
    assert (decision_records_verdict(case, REVIEW), reviewed["claims"]) == (shown, {})


def decision_records_verdict(case, pid):
    found = case.api.get(case.base + "/decisions").raise_for_status().json()["items"]
    row, = [row for row in found if row["decisionId"] == f"{run_id(case.run)}-{pid}"]
    return row["verdict"]


def test_the_photo_that_waits_looks_like_one_nobody_decided(waiting):
    """Also in the word for an undo, which would say that somebody decided."""
    rows = {pid: {key: value for key, value in _shared(row).items() if key != "decisionRevision"}
            for pid, row in waiting.photos(waiting.other).items()}
    assert rows[REVIEW] == rows[NOBODY]


def test_what_is_refused_leaves_nothing_behind(waiting, monkeypatch):
    before = waiting.left(REVIEW)
    shown = waiting.photos(waiting.other)[REVIEW]["decisionRevision"]
    refused = [waiting.in_the_review("OK", seen=False), waiting.in_the_review("OK", visibleMs=100),
               waiting.in_the_review("OK", revision=5), waiting.in_the_review("maybe"), decide(waiting.other, waiting.run, dict(policyRevision="0" * 64), REVIEW, "OK", shown),
               decide(waiting.api, waiting.run, waiting.summary, REVIEW, "OK", 1)]   # the first person is not the second one
    assert [(answer.status_code, answer.json()["code"]) for answer in refused] == [
        (422, "photo_not_shown"), (422, "pass_too_fast"), (409, "revision_conflict"), (422, "invalid_decision"),
        (409, "policy_changed"), (409, "already_decided")]

    def changed(db, item):
        assert item["decisionId"].endswith("-2") and db.execute("select 1 from mes.decisions").fetchone()
        raise ApiV2Error(412, "photo_changed", "changed")

    with monkeypatch.context() as patch:   # what the assistant binds an approval to
        patch.setattr(decision_records, "check_before_save", ContextVar("asked", default=changed))
        assert waiting.in_the_review("OK").status_code == 412
    assert waiting.left(REVIEW) == before
    assert waiting.in_the_review("OK").status_code == 200
    again = waiting.in_the_review("OK")
    assert (again.status_code, again.json()["code"]) == (409, "already_decided")


def test_a_photo_somebody_else_took_is_theirs(waiting):
    waiting.api.put(waiting.base + "/review/settings", json={"secondCheckPercent": 100, "secondCheckBlind": False}).raise_for_status()
    decide(waiting.other, waiting.run, waiting.summary, NOBODY, "OK", 0).raise_for_status()
    waiting.other.post(waiting.base + "/review/actions", json=dict(item=waiting.key(REVIEW), action="claim")).raise_for_status()
    assert waiting.in_the_review("OK").status_code == 200   # their own
    # The manager may be the second person too, also when what was said is shown to everybody.
    answer = decide(waiting.api, waiting.run, waiting.summary, NOBODY, "OK", 1, visibleMs=600)
    assert (answer.status_code, answer.json()["secondCheck"]) == (200, "agreed")


def test_a_claim_of_a_colleague_is_kept(waiting):
    with store.transaction(waiting.project) as state:
        from backend.api.v2 import review_claims
        state.setdefault("reviewClaims", {})[waiting.key(REVIEW)] = dict(owner="colleague", at=review_claims.utc_now().isoformat())
    answer = waiting.in_the_review("OK")
    assert (answer.status_code, answer.json()["code"]) == (409, "claimed")


def test_without_the_check_a_decided_photo_is_decided(waiting):
    waiting.set(0)
    answer = waiting.in_the_review("OK")
    assert (answer.status_code, answer.json()["code"]) == (409, "already_decided")


@pytest.mark.parametrize("word", ["OK", "NG"])
def test_the_card_of_the_assistant_is_the_card_of_any_recheck(word, waiting):
    app = waiting.api.app
    user = next(user for user in app.state.accounts.users() if user["username"] == "member")

    def card(pid, revision):
        target = dict(project_id=waiting.project["id"], jid=run_id(waiting.run), pid=pid, revision=revision, override=False,
                      policyRevision=waiting.summary["policyRevision"], decision=word, closureReason=None)
        if word == "OK":   # R148: a pass is given on the review screen, and the sentence is that of any photo
            with pytest.raises(own_page.OwnPage) as refused:
                decision_preview(app.state.core, user, "review_inspection", target)
            name = next(row["name"] for row in waiting.other.get(waiting.run + "/photos").json()["items"] if row["id"] == pid)
            assert refused.value.detail == own_page.photo_pass(run_id(waiting.run), pid, name).detail
            return refused.value.detail.replace(name, "")
        view = decision_preview(app.state.core, user, "review_inspection", target)["review"]
        return {key: value for key, value in view.items() if key not in ("photoName", "revision", "blind", "reviewAfterUndo")}

    shown = {pid: row["decisionRevision"] for pid, row in waiting.photos(waiting.other).items()}
    assert shown[REVIEW] == shown[NOBODY] == 0 and card(REVIEW, shown[REVIEW]) == card(NOBODY, shown[NOBODY])


ACTIONS = [dict(action="claim"), dict(action="release"), dict(action="takeover"), dict(action="resolve", note="확인했습니다."),
           dict(action="agree"), dict(action="disagree", note="긁힘이 보입니다."), dict(action="decide", verdict="OK", visibleMs=600),
           dict(action="decide", verdict="NG", visibleMs=600), dict(action="decide"),
           dict(action="claim", expectedClaim=dict(claimedBy="someone", claimedAt="2026-12-20T00:00:00Z"))]


@pytest.mark.parametrize("held", ["by nobody", "by the person", "by a colleague"])
def test_an_inspector_finds_an_unknown_item_under_the_number_of_a_waiting_pass(waiting, held):
    """Every action that takes an item, by a number of kind second that the person's own list does not give: a first
    pass waits (photo 2), nobody decided (photo 3), no such photo, no such inspection. One answer, word for word, also
    while the photo is taken."""
    look(waiting.other, waiting.run, REVIEW)
    if held != "by nobody":
        who, item = ((waiting.other, f"inspection/{run_id(waiting.run)}-{REVIEW}") if held == "by the person"
                     else (waiting.api, None))
        if item:
            waiting.act(who, item, "claim").raise_for_status()   # by the number their list gives
        else:
            with store.transaction(waiting.project) as state:
                from backend.api.v2 import review_claims
                state.setdefault("reviewClaims", {})[waiting.key(REVIEW)] = dict(
                    owner="colleague", at=review_claims.utc_now().isoformat())
    before = waiting.left(REVIEW)
    numbers = [waiting.key(REVIEW), waiting.key(NOBODY), waiting.key(99), "second/inspection/never-1/1"]
    for step in ACTIONS:
        answers = [waiting.act(waiting.other, number, **step) for number in numbers]
        told = {(answer.status_code, answer.content) for answer in answers}
        assert len(told) == 1, (step, told)
        assert (answers[0].status_code, answers[0].json()["code"]) == (404, "not_found"), (step, answers[0].text)
    assert waiting.left(REVIEW) == before


@pytest.mark.parametrize("role", ["manager", "inspector"])
def test_who_is_told_still_works_by_the_number_of_the_list(role, reviewers, monkeypatch):  # noqa: F811
    """A manager on a pass that waits, an inspector on a reject to confirm: the number is in their own list, and it is
    taken, given back, taken again and decided by it."""
    case = Waiting(reviewers, monkeypatch, "OK" if role == "manager" else "NG")
    case.make(role)
    listed = [item["id"] for item in case.other.get(case.base + "/review?kind=second").raise_for_status().json()["items"]]
    assert sorted(listed) == [case.key(LIST), case.key(REVIEW)]
    word = "OK" if role == "manager" else "NG"
    look(case.other, case.run, LIST)
    for step in (dict(action="claim"), dict(action="release"), dict(action="claim"),
                 dict(action="decide", verdict=word, visibleMs=600)):
        answer = case.act(case.other, case.key(LIST), **step)
        assert (answer.status_code, answer.json()["item"]) == (200, case.key(LIST)), answer.text
    assert case.photos(case.api)[LIST]["secondCheck"] == "agreed"
    # A number their list does not give is unknown to them as well.
    assert case.act(case.other, case.key(NOBODY), "claim").status_code == 404
