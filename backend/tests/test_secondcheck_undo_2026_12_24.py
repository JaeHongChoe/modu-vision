"""The last press before a part leaves (second check and settlement), on the server.

What a second person's undo takes back, what a photo says of its own history to whoever is asked about it, and what a
settlement asks for. ``floor`` has a copied pass folder and ``waiting`` a receiver of notices; both hold an administrator
("admin", the first person) and an inspector ("member", the second person)."""
from __future__ import annotations

import json
import sqlite3
from types import SimpleNamespace

import pytest

from backend.api.v2 import carried, decision_records, history_entries, inspection, line_stops, opinions, pass_stops, report_tables, review_claims, review_queue, store
from backend.api.v2.decision_reasons import reason_message
from backend.api.v2.inspection_contract import InspectionPhoto
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.photo_shown import look
from backend.tests.test_carried_decisions import ledger, photo, run_id
from backend.tests.test_copy_folders_follow_2026_12_23 import PASS, REJECT, REVIEW, floor  # noqa: F401
from backend.tests.test_crosscheck_verdict import decide, stored_evaluation_pass, terminal, upload  # noqa: F401
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import percent
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers, undo  # noqa: F401
from backend.tests.test_join_fixes_2026_12_23 import third_manager
from backend.tests.test_second_opinion_in_review_2026_12_23 import NOBODY as NOBODY_DECIDED, REVIEW as SECOND
from backend.tests.test_second_opinion_in_review_2026_12_23 import decision_records_verdict, waiting  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401  (fixture)
from backend.tests.test_verdict_settlement_2026_12_20 import settle
from backend.tests.test_waiting_pass_outputs_2026_12_22 import WAITS, first_pass, receiver, second_person  # noqa: F401


def answers(project):
    return {key: value for key, value in store.metadata(project)[0].get("reviewResults", {}).items()
            if key.startswith("second/inspection/")}


def one(api, base):
    run = upload(api, base, ["part.png"])
    return run, terminal(api, run)


# ---------------------------------------------------------------- the undo of a second person's answer

@pytest.mark.parametrize("kind", ["watch", "sorted"])
def test_the_undo_of_an_agreement_takes_the_copy_out_of_the_pass_folder_and_the_pass_waits_again(floor, kind):  # noqa: F811
    percent(floor.api, floor.base, 100)
    part = floor.copied(kind)
    floor.say(part, "OK")
    before = {api: photo(api, part.run, part.pid) for api in (floor.api, floor.other)}
    floor.check(part, REVIEW)
    floor.second(part, "OK")
    floor.check(part, PASS)
    assert photo(floor.other, part.run, part.pid)["undoRecords"] == "undo"
    assert photo(floor.api, part.run, part.pid)["undoRecords"] == "undo"   # the first person's own pass

    floor.say(part, None, floor.other)
    floor.check(part, REVIEW)
    # As before the answer, except for the number that the second person is shown: once they had agreed they were shown the
    # pass with its number, and a number that was shown never goes back (the pages keep the newer of two answers by it, R195).
    now = {api: photo(api, part.run, part.pid) for api in (floor.api, floor.other)}
    assert (before[floor.other].pop("decisionRevision"), now[floor.other].pop("decisionRevision")) == (0, 1)
    assert now == before
    assert before[floor.api]["secondCheck"] == "pending"
    floor.second(part, "OK")   # theirs to answer again
    floor.check(part, PASS)


def test_the_undo_of_an_agreement_is_announced_to_the_line_before_it_waits(waiting, monkeypatch):  # noqa: F811
    """As every action that can hold the picture: a line answer that is recorded meanwhile is no pass (``line_stops``)."""
    waiting.in_the_review("OK").raise_for_status()
    seen, asked, taken = [], review_queue.own_agreement, review_claims.take_answer_back
    project = {"project_dir": str(waiting.project["project_dir"])}

    def noting(function):
        def call(*args, **kwargs):
            seen.append(line_stops.waiting(project))
            return function(*args, **kwargs)
        return call

    monkeypatch.setattr(review_queue, "own_agreement", noting(asked))
    monkeypatch.setattr(review_claims, "take_answer_back", noting(taken))
    undo_photo(waiting.other, waiting, SECOND).raise_for_status()
    # Twice for the word beside the button (``undoRecords``), which holds nothing; before the lock, under it, at the write.
    assert seen[1:4] == [True] * 3 and not any(seen[:1] + seen[4:]), seen
    assert not line_stops.waiting(project)


def test_the_undo_of_an_agreement_keeps_both_entries(waiting):  # noqa: F811
    version = lambda reader: reader.get(waiting.run).raise_for_status().json()["secondCheckVersion"]  # noqa: E731
    before, untouched = waiting.left(SECOND), version(waiting.other)
    waiting.in_the_review("OK").raise_for_status()
    agreed = waiting.left(SECOND)
    assert agreed["sent"][-1] == PASS
    progress, theirs = version(waiting.api), version(waiting.other)

    answer = undo_photo(waiting.other, waiting, SECOND)
    assert answer.status_code == 200, answer.text
    after = waiting.left(SECOND)
    # Rows, record, lists and claims, for both people. The number that the second person was shown with the pass stays (R195).
    assert (before["rows"][1].pop("decisionRevision"), after["rows"][1].pop("decisionRevision")) == (0, 1)
    assert {**after, "sent": None} == {**before, "sent": None}
    assert (after["opinion"], after["history"]) == (None, [("decision", "OK", "admin")])
    assert decision_records_verdict(waiting, SECOND) == REVIEW
    assert len(after["sent"]) == len(agreed["sent"]) + 1   # one notice more; what it says is asked at the receiver, below
    kept = answers(waiting.project)[waiting.key(SECOND) + "/undone/1"]
    assert (kept["who"], kept["action"], kept["undone"]["who"]) == ("member", "agree", "member")
    assert kept["at"] <= kept["undone"]["at"]
    assert version(waiting.api) > progress   # an open page reads the photo again
    assert version(waiting.other) == untouched != theirs   # and theirs too, without telling the next person of the first opinion

    # Nothing is left to take back for them; an undo of the first person's pass is refused in the words of a photo
    # nobody decided, because they are not told that it waits.
    again = undo_photo(waiting.other, waiting, SECOND)
    assert (again.status_code, again.json()["code"]) == (409, "no_decision"), again.text

    # Once they had agreed they were shown the first opinion: a second agreement does not say that it was hidden.
    waiting.in_the_review("OK").raise_for_status()
    assert (kept["firstOpinionHidden"], answers(waiting.project)[waiting.key(SECOND)]["firstOpinionHidden"]) == (True, False)


def test_a_receiver_that_was_told_the_pass_is_told_once_that_the_part_waits_again(reviewers, receiver):  # noqa: F811
    api, other, base, _ = reviewers
    percent(api, base, 100)
    run, summary = first_pass(api, base)
    receiver.deliver()
    second_person(other, base, run)
    for _ in range(3):
        receiver.deliver()
    assert receiver.verdicts(run)[-1] == PASS
    told = receiver.sent[-1]
    receiver.sent.clear()

    undo_photo(other, SimpleNamespace(run=run, summary=summary), 1).raise_for_status()
    for _ in range(3):
        receiver.deliver()
    correction, = receiver.sent
    assert (correction["verdict"], correction["reasons"], correction["humanVerdict"]) == (REVIEW, WAITS, None)
    assert correction["noticeRevision"] > told["noticeRevision"]
    assert not receiver.queued()
    second_person(other, base, run)   # and the pass again, when they agree again
    receiver.deliver()
    assert receiver.verdicts(run) == [REVIEW, PASS]


def test_a_pass_that_was_taken_back_before_it_was_sent_is_never_sent(reviewers, receiver):  # noqa: F811
    api, other, base, _ = reviewers
    percent(api, base, 100)
    run, summary = first_pass(api, base)
    receiver.deliver()
    receiver.sent.clear()
    second_person(other, base, run)
    undo_photo(other, SimpleNamespace(run=run, summary=summary), 1).raise_for_status()
    for _ in range(3):
        receiver.deliver()
    assert set(receiver.verdicts(run)) == {REVIEW}


def test_only_the_person_who_agreed_is_told_that_the_agreement_is_theirs(team, waiting):  # noqa: F811
    third = third_manager(team[0], waiting.api, waiting.base)
    try:
        readers = dict(first=waiting.api, second=waiting.other, third=third)
        said = lambda: {name: photo(api, waiting.run, SECOND).get("secondOpinionOwn")   # noqa: E731
                        for name, api in readers.items()}
        nobody = dict(first=None, second=None, third=None)
        assert said() == nobody
        answer = waiting.in_the_review("OK")
        assert answer.json()["secondOpinionOwn"] is True
        assert said() == dict(nobody, second=True)
        # Nor a name to the others, except to who manages the project: they are told who agreed (S90).
        rows = third.get(waiting.run + "/photos").json()["items"]
        assert [row.pop("secondReviewer", None) for row in rows if row["id"] == SECOND] == ["member"]
        assert "member" not in json.dumps(rows)
        waiting.set(0)
        assert said() == nobody and photo(waiting.other, waiting.run, SECOND).get("secondCheck") is None
    finally:
        third.close()


def settled_pass(team, waiting, before):  # noqa: F811
    """The photo ``before(third)`` left in dispute is passed again by the first person and settled as a pass by a third.
    What each of the three is told of their own agreement, once the outcome is ``agreed``."""
    third = third_manager(team[0], waiting.api, waiting.base)
    try:
        before(third)
        latest = lambda: photo(waiting.api, waiting.run, SECOND)["decisionRevision"]   # noqa: E731
        decide(waiting.api, waiting.run, waiting.summary, SECOND, "OK", latest()).raise_for_status()
        settle(third, waiting.run, waiting.summary, "OK", latest(), pid=SECOND).raise_for_status()
        rows = {name: photo(api, waiting.run, SECOND)
                for name, api in dict(first=waiting.api, second=waiting.other, third=third).items()}
        assert {(row["decision"], row["secondCheck"]) for row in rows.values()} == {("OK", "agreed")}
        return {name: row.get("secondOpinionOwn") for name, row in rows.items()}
    finally:
        third.close()


NOBODY = dict(first=None, second=None, third=None)


def test_nobody_who_rejected_the_photo_is_told_that_they_agreed(team, waiting):  # noqa: F811
    """The second check ended in a reject; the settled pass rests on the goods of the two others."""
    assert settled_pass(team, waiting, lambda third: waiting.in_the_review("NG").raise_for_status()) == NOBODY


def test_an_agreement_its_author_went_back_on_is_not_told_as_theirs(team, waiting):  # noqa: F811
    """The latest stored answer of the second check is an agreement, with a decision that stands no more: its author
    rejected the photo in the ordinary review afterwards."""
    def agree_then_reject(_):
        waiting.in_the_review("OK").raise_for_status()
        decide(waiting.other, waiting.run, waiting.summary, SECOND, "NG", 1, override=True).raise_for_status()
        assert answers(waiting.project)[waiting.key(SECOND)]["action"] == "agree"

    assert settled_pass(team, waiting, agree_then_reject) == NOBODY


def test_an_agreement_a_settled_pass_rests_on_stays_its_authors(team, waiting):  # noqa: F811
    """Somebody else disputed the pass after the agreement. Its author never said otherwise: their good still counts."""
    def agree_then_dispute(third):
        waiting.in_the_review("OK").raise_for_status()
        decide(third, waiting.run, waiting.summary, SECOND, "NG", 1, override=True).raise_for_status()
        undo_photo(third, waiting, SECOND).raise_for_status()
        decide(third, waiting.run, waiting.summary, SECOND, "NG", 3, override=True).raise_for_status()

    assert settled_pass(team, waiting, agree_then_dispute) == dict(NOBODY, second=True)

    # A copy of this inspection's file without a table, or with one of another form: an answer, never an error.
    state, jid = store.metadata(waiting.project)[0], run_id(waiting.run)

    def told(*changes):
        copy = sqlite3.connect(":memory:")
        copy.row_factory = sqlite3.Row
        with inspection.connection(inspection.home(waiting.project) / jid) as db:
            db.backup(copy)
        for change in changes:
            copy.execute(change)
        try:
            return (review_claims.agreed_by(copy, state, jid, SECOND, 6, "member"),
                    [outcome for _, outcome in review_claims._check_outcomes(copy, state, jid, [SECOND])])
        finally:
            copy.close()

    assert told() == told("drop table run") == (True, ["agreed"])
    assert told("drop table status_items") == (False, [])   # and nothing asks: there is no outcome
    assert told("drop table decisions") == (False, ["unmatched"])
    assert review_claims.agreed_by(sqlite3.connect(":memory:"), state, jid, SECOND, 6, "member") is False
    broken = sqlite3.connect(":memory:")
    for name in ("status_items", "decisions", "photos"):
        broken.execute(f"create table {name}(other)")
    assert review_claims.agreed_by(broken, state, jid, SECOND, 6, "member") is False


def undo_photo(api, case, pid, revision=None, **said):
    row = photo(api, case.run, pid)
    return api.delete(f"{case.run}/photos/{pid}/decision", params=dict(
        revision=revision or row["decisionRevision"], policyRevision=case.summary["policyRevision"], **said))


@pytest.mark.parametrize("said", [{}, {"records": "undo"}], ids=["unsaid", "said"])
def test_the_same_undo_sent_twice_takes_the_agreement_back_and_says_nothing_else(waiting, said):  # noqa: F811
    """A second tab or a lost answer sends the request again. The number of the photo is the same as before the first one,
    and the person sees the first decision: the second request is refused, it is no disagreement with it."""
    waiting.api.put(waiting.base + "/review/settings",
                    json=dict(secondCheckPercent=100, secondCheckBlind=False)).raise_for_status()
    before = waiting.left(SECOND)
    waiting.in_the_review("OK").raise_for_status()
    undo_photo(waiting.other, waiting, SECOND, **said).raise_for_status()
    after = waiting.left(SECOND)
    assert after["history"] == [("decision", "OK", "admin")]
    for _ in range(2):
        again = undo_photo(waiting.other, waiting, SECOND, **said)
        assert (again.status_code, again.json()["code"]) == (409, "undo_records_changed"), again.text
    assert waiting.left(SECOND) == after and {**after, "sent": None} == {**before, "sent": None}
    assert list(answers(waiting.project)) == [waiting.key(SECOND) + "/undone/1"]

    # They can still disagree with the first person: the page says so before the press, and the request says it too.
    assert photo(waiting.other, waiting.run, SECOND)["undoRecords"] == "disagreement"
    undo_photo(waiting.other, waiting, SECOND, records="disagreement").raise_for_status()
    assert waiting.left(SECOND)["history"][-1][0::2] == ("disagreement", "member")


def test_an_undo_records_what_its_sender_expects_or_nothing(waiting):  # noqa: F811
    refused = (409, "undo_records_changed")
    said = lambda api, word: (lambda answer: (answer.status_code, answer.json().get("code")))(   # noqa: E731
        undo_photo(api, waiting, SECOND, records=word))
    # In the hidden form a photo that waits is a photo nobody decided, whatever the request expects.
    # There is no action to undo under the number 0 that both of them show.
    nobodys = lambda word: (lambda answer: (answer.status_code, answer.json().get("code")))(   # noqa: E731
        undo_photo(waiting.other, waiting, NOBODY_DECIDED, records=word))
    for word in ("undo", "disagreement"):
        assert said(waiting.other, word) == nobodys(word) == (422, "invalid_request")
    waiting.in_the_review("OK").raise_for_status()
    agreed = waiting.left(SECOND)
    assert said(waiting.other, "disagreement") == refused   # their own agreement
    assert said(waiting.api, "disagreement") == refused   # their own pass
    assert waiting.left(SECOND) == agreed and list(answers(waiting.project)) == [waiting.key(SECOND)]
    assert undo_photo(waiting.other, waiting, SECOND, records="other").status_code == 422
    assert said(waiting.other, "undo")[0] == 200
    assert said(waiting.api, "undo")[0] == 200
    assert waiting.left(SECOND)["history"][-1][0::2] == ("undo", "admin")


def test_an_undo_without_a_word_of_what_it_expects_is_a_disagreement_with_somebody_elses_decision(waiting):  # noqa: F811
    """As before, for whoever never took anything back: the documented meaning of an undo on another person's decision."""
    waiting.set(0)
    undo_photo(waiting.other, waiting, SECOND).raise_for_status()
    assert waiting.left(SECOND)["history"][-1][0::2] == ("disagreement", "member")
    again = undo_photo(waiting.other, waiting, SECOND, revision=1)   # its repeat carries the old number
    assert (again.status_code, again.json()["code"]) == (409, "revision_conflict")


def test_an_agreement_that_was_taken_back_is_no_agreement_anywhere(waiting):  # noqa: F811
    """In no count and in no reading of who said good: the report lists it as what it is."""
    waiting.in_the_review("OK").raise_for_status()
    undo_photo(waiting.other, waiting, SECOND).raise_for_status()
    state, jid = store.metadata(waiting.project)[0], run_id(waiting.run)
    with inspection.connection(inspection.home(waiting.project) / jid) as db:
        assert dict(review_claims.inspection_check_outcomes(db, state, jid, [SECOND])) == {SECOND: "pending"}
        rows = [dict(row) for row in db.execute("select * from decisions where pid=?", (SECOND,))]
        history = inspection.photo_history.History(db, SECOND, inspection.photo_history.row_of(db, SECOND),
                                                   inspection.carry.read(db, SECOND), json.loads(
                                                       db.execute("select spec from run").fetchone()[0]))
    said = opinions.read(opinions.from_fold(opinions.with_agreements(history.actions(), jid, SECOND, state, False)))
    assert [(word.person, word.opinion) for word in said.opinions] == [("admin", "OK")]
    names = SimpleNamespace(human=lambda pid, word: word, person=str, timestamp=str)
    table, summary = report_tables.inspection_checks(state, jid, {SECOND: rows}, names.human, names.person, names.timestamp)
    assert summary == "동의 0건 · 다른 의견 0건 · 동의 후 되돌림 1건"
    (row,), at = table.rows, answers(waiting.project)[waiting.key(SECOND) + "/undone/1"]["undone"]["at"]
    assert row[3:6] == ["admin", "member", f"동의 후 되돌림({at})"]

    waiting.in_the_review("OK").raise_for_status()
    undo_photo(waiting.other, waiting, SECOND).raise_for_status()
    waiting.in_the_review("OK").raise_for_status()
    _, summary = report_tables.inspection_checks(store.metadata(waiting.project)[0], jid, {SECOND: rows},
                                                 names.human, names.person, names.timestamp)
    assert summary == "동의 1건 · 다른 의견 0건 · 동의 후 되돌림 2건"


def test_only_the_latest_entry_of_a_photo_is_taken_back(waiting):  # noqa: F811
    """After somebody else said something about the photo, the agreement stays: the undo is a disagreement again, as on
    any decision of another person."""
    waiting.in_the_review("OK").raise_for_status()
    waiting.api.delete(f"{waiting.run}/photos/{SECOND}/decision", params=dict(
        revision=1, policyRevision=waiting.summary["policyRevision"])).raise_for_status()
    row = photo(waiting.other, waiting.run, SECOND)
    assert row["undoRecords"] != "undo"
    assert undo_photo(waiting.other, waiting, SECOND).status_code == 409
    assert waiting.key(SECOND) in answers(waiting.project)
    stale = undo_photo(waiting.other, waiting, SECOND, revision=1)
    assert (stale.status_code, stale.json()["code"]) == (409, "revision_conflict")


def test_the_undo_of_a_reject_given_as_the_second_person_leaves_the_photo_in_re_check(floor):  # noqa: F811
    """Case 3. Rule 6 of ``verdicts``: no undo brings a pass back. The photo is re-check and waits for nobody's second
    look; the pass it needs is a first one, which asks for another person's check again."""
    percent(floor.api, floor.base, 100)
    part = floor.copied("sorted")
    floor.say(part, "OK")
    floor.second(part, "NG")
    floor.check(part, REVIEW)
    row = photo(floor.other, part.run, part.pid)
    answer = floor.other.delete(f"{part.run}/photos/{part.pid}/decision", params=dict(
        revision=row["decisionRevision"], policyRevision=part.summary["policyRevision"]))
    assert answer.status_code == 200, answer.text
    left = answer.json()
    assert (left["decision"], left["verdict"], left["returnedFor"], left.get("secondCheck")) == (
        None, "REVIEW", "decision_undone", None)
    floor.check(part, REVIEW)
    # The first person's own pass still stands behind the photo, so the second person's pass is not enough by itself …
    floor.say(part, "OK", floor.other)
    assert photo(floor.api, part.run, part.pid)["secondCheck"] == "pending"
    floor.check(part, REVIEW)
    # … and the first person may be the other person of that check.
    floor.say(part, "OK", floor.api, override=False)
    floor.check(part, PASS)


def test_the_undo_of_a_pass_that_disputed_a_reject_leaves_the_reject(floor):  # noqa: F811
    percent(floor.api, floor.base, 100)
    part = floor.copied("sorted")
    floor.say(part, "NG")
    floor.say(part, "OK", floor.other)
    floor.check(part, REVIEW)
    floor.say(part, None, floor.other)
    floor.check(part, REJECT)


def test_the_undo_of_an_agreement_with_a_reject_leaves_the_reject(floor):  # noqa: F811
    """Only the agreement goes. The reject of the first person stands, before and after."""
    percent(floor.api, floor.base, 100)
    part = floor.copied("sorted")
    floor.say(part, "NG")
    # A reject waits under its second-check number: the photo is no re-check for the other person.
    item, = [row["id"] for row in floor.other.get(floor.base + "/review").raise_for_status().json()["items"]
             if row["kind"] == "second"]
    for body in (dict(action="claim"), dict(action="decide", verdict="NG", visibleMs=700)):
        floor.other.post(floor.base + "/review/actions", json=dict(item=item, **body)).raise_for_status()
    agreed = photo(floor.other, part.run, part.pid)
    assert (agreed["secondCheck"], agreed["undoRecords"]) == ("agreed", "undo")
    floor.say(part, None, floor.other)
    left = photo(floor.api, part.run, part.pid)
    # The verdict in the row is the model's; the person's is the decision, and the copy below follows it.
    assert (left["decision"], left["reviewer"], left["secondCheck"]) == ("NG", "admin", "pending")
    floor.check(part, REJECT)


# ---------------------------------------------------------------- what a photo says of its own history

def test_a_photo_says_that_somebody_rejected_it_before_and_never_who(reviewers):  # noqa: F811
    api, other, base, project = reviewers
    run = upload(api, base, ["a.png", "b.png", "c.png", "d.png", "e.png"])
    summary = terminal(api, run)
    percent(api, base, 100)

    def said(client):
        return {row["id"]: row["rejectedBefore"] for row in client.get(run + "/photos").json()["items"]}

    assert said(other) == dict.fromkeys(range(1, 6), False)
    decide(api, run, summary, 1, "OK", 0).raise_for_status()            # a first pass alone
    decide(api, run, summary, 2, "NG", 0).raise_for_status()            # a reject its author takes back
    api.delete(f"{run}/photos/2/decision", params=dict(revision=1, policyRevision=summary["policyRevision"])).raise_for_status()
    decide(api, run, summary, 3, "OK", 0).raise_for_status()            # a disagreement
    decide(other, run, summary, 3, "NG", 0).raise_for_status()          # with the number that they are shown (R195)
    decide(api, run, summary, 4, "NG", 0).raise_for_status()            # a settlement as good
    decide(other, run, summary, 4, "OK", 1, override=True).raise_for_status()
    settle(api, run, summary, "OK", 2, pid=4).raise_for_status()
    expected = {1: False, 2: True, 3: True, 4: True, 5: False}
    assert said(api) == said(other) == expected
    # The photo that waits and the one nobody decided stay alike for the person who is not told of the first pass.
    rows = {row["id"]: row for row in other.get(run + "/photos").json()["items"]}
    assert {key: rows[1][key] for key in ("rejectedBefore", "ownEarlierVerdict", "decision", "verdict")} == {
        key: rows[5][key] for key in ("rejectedBefore", "ownEarlierVerdict", "decision", "verdict")}
    assert all(set(row["rejectedBefore"] for row in (rows[pid],)) <= {True, False} for pid in rows)


def set_action(project, run, pid, revision, body, *, damage=True):
    """What the inspection's file keeps beside one row of a photo's history, as no version of the program writes it. ``damage``:
    of the file, which moves no change mark; otherwise the row is changed through the database, which moves it."""
    with inspection.connection(inspection.home(project) / run_id(run)) as db:
        mark = db.execute("select mark from change_mark").fetchone()[0]
        assert db.execute("update decision_actions set body=? where pid=? and revision=?", (body, pid, revision)).rowcount == 1
        if damage:
            db.execute("update change_mark set mark=?", (mark,))


def at_once(monkeypatch):
    """What is said before the background has compared a photo that somebody named (``carried.unreadable_action``). What is said
    afterwards has cases of its own (``test_unreadable_action_2026_12_25.met``)."""
    monkeypatch.setattr(carried, "_name", lambda *given: None)


def test_a_reject_counts_as_one_before_whatever_its_action_says(reviewers, monkeypatch):  # noqa: F811
    """As ``opinions`` reads it: a reject stays one, also where a pass took it over and nothing else says so. (An action of a
    kind nobody knows cannot be read: the photo is a re-check.)"""
    at_once(monkeypatch)
    api, other, base, project = reviewers
    run = upload(api, base, ["a.png", "b.png"])
    summary = terminal(api, run)
    for pid in (1, 2):
        decide(api, run, summary, pid, "NG" if pid == 1 else "OK", 0).raise_for_status()
        decide(api, run, summary, pid, "OK", 1, override=True).raise_for_status()
        set_action(project, run, pid, 1, json.dumps(dict(kind="estimate", verdict="NG" if pid == 1 else "OK")))
    for reader in (api, other):
        rows = {row["id"]: row for row in reader.get(run + "/photos").raise_for_status().json()["items"]}
        assert {pid: (row["decision"], row["rejectedBefore"]) for pid, row in rows.items()} == {1: ("REVIEW", True), 2: ("REVIEW", False)}


def test_an_action_that_is_no_json_does_not_end_the_list_of_photos(reviewers):  # noqa: F811
    """With the two-person check off, where nothing else of the list reads the action of somebody else's decision."""
    api, other, base, project = reviewers
    percent(api, base, 0)
    run = upload(api, base, ["a.png", "b.png", "c.png"])
    summary = terminal(api, run)
    decide(api, run, summary, 1, "NG", 0).raise_for_status()
    decide(api, run, summary, 2, "OK", 0).raise_for_status()
    decide(other, run, summary, 3, "NG", 0).raise_for_status()   # the reader's own, taken back: the photo waits
    other.delete(f"{run}/photos/3/decision", params=dict(revision=1, policyRevision=summary["policyRevision"])).raise_for_status()
    for pid in (1, 2, 3):
        set_action(project, run, pid, 1, "{")
    rows = other.get(run + "/photos").raise_for_status().json()["items"]
    assert [(row["decision"], row["rejectedBefore"], row["ownEarlierVerdict"]) for row in rows] == [
        ("NG", True, None), ("REVIEW", False, None), (None, True, None)]


def listed(api, run):
    return {row["id"]: row for row in api.get(run + "/photos").raise_for_status().json()["items"]}


NOBODY_READS = ["{", json.dumps(dict(verdict="OK"))]   # no JSON, and an action that says no kind


@pytest.mark.parametrize("body", NOBODY_READS)
@pytest.mark.parametrize("check", [0, 100])
def test_an_own_standing_decision_with_an_action_nobody_can_read_offers_no_undo(reviewers, check, body):  # noqa: F811
    api, other, base, project = reviewers
    percent(api, base, check)
    run = upload(api, base, [f"{name}.png" for name in "abcd"])
    summary = terminal(api, run)
    for pid, verdict in enumerate(["OK", "NG", "OK", "NG"], 1):
        decide(other, run, summary, pid, verdict, 0).raise_for_status()
    for pid in (1, 2):
        set_action(project, run, pid, 1, body)
    rows = listed(other, run)
    assert {pid: row["undoRecords"] for pid, row in rows.items()} == {1: None, 2: None, 3: "undo", 4: "undo"}
    assert {pid: rows[pid]["decision"] for pid in (2, 4)} == {2: "NG", 4: "NG"}   # a reject stays one
    assert [listed(api, run)[pid]["rejectedBefore"] for pid in (1, 2, 3, 4)] == [False, True, False, True]


def kept_actions(project, run, pid):
    with inspection.connection(inspection.home(project) / run_id(run)) as db:
        return dict(db.execute("select revision, body from decision_actions where pid=? and revision>0", (pid,)).fetchall())


# Where the action stands that nobody can read: the newest row, an older one under a readable pass, one side of a dispute.
PLACES = ["newest", "older", "disputed"]


@pytest.mark.parametrize("place", PLACES)
@pytest.mark.parametrize("body", [*NOBODY_READS, json.dumps("x")])
@pytest.mark.parametrize("check", [0, 100])
def test_only_a_reject_is_stored_on_a_photo_with_an_action_nobody_can_read(reviewers, check, body, place):  # noqa: F811
    """Every other press is refused in words and changes nothing, before the reject and after it: no sequence of acts makes
    the photo a pass. The unreadable action stays as it is."""
    api, other, base, project = reviewers
    percent(api, base, check)
    run, summary = one(api, base)
    decide(other, run, summary, 1, "OK" if place == "newest" else "NG", 0).raise_for_status()
    if place != "newest":   # their own second word, or the manager's against theirs
        decide(other if place == "older" else api, run, summary, 1, "OK", 1, override=True).raise_for_status()
    set_action(project, run, 1, 1, body)

    def refused(revision):
        before = kept_actions(project, run, 1)
        undone = dict(revision=revision, policyRevision=summary["policyRevision"])
        for name, answer in {
            "own undo": other.delete(run + "/photos/1/decision", params=undone),
            "undo": api.delete(run + "/photos/1/decision", params=undone),
            "own pass": decide(other, run, summary, 1, "OK", revision, override=True),
            "pass": decide(api, run, summary, 1, "OK", revision),
            "settled as good": settle(api, run, summary, "OK", revision),
            "settled as defect": settle(api, run, summary, "NG", revision),
        }.items():
            assert (answer.status_code, answer.json()["code"]) == (409, "record_unmatched"), (name, answer.text)
        assert kept_actions(project, run, 1) == before

    def shown(word, waits):
        for reader in (api, other):
            row = listed(reader, run)[1]
            assert (row["decision"] or row["verdict"], row["undoRecords"], row["settlement"]) == (word, None, None), row
        counts = api.get(run).raise_for_status().json()["counts"]
        assert (counts.get("OK", 0), counts.get("REVIEW", 0)) == (0, waits), counts

    revision = 1 if place == "newest" else 2
    shown("REVIEW", 1)
    refused(revision)
    decide(api, run, summary, 1, "NG", revision).raise_for_status()
    shown("NG", 0)
    refused(revision + 1)
    decide(other, run, summary, 1, "NG", revision + 1, override=True).raise_for_status()
    refused(revision + 2)
    shown("NG", 0)
    assert ledger(api, base)[run_id(run) + "-1"]["verdict"] == REJECT
    assert kept_actions(project, run, 1)[1] == body


class Unread(exits.Case):
    """A photo a person passed, with an action nobody can read: the newest, or an older one under their second word."""

    def made(self, place, check):
        self.by_person()
        if place == "older":
            decide(self.api, self.run, self.summary, 1, "NG", 1, override=True).raise_for_status()
            decide(self.api, self.run, self.summary, 1, "OK", 2, override=True, visibleMs=600).raise_for_status()
        if check == "agreed":
            exits.agreed(self)
        set_action(self.project, self.run, 1, 2 if place == "older" else 1, "{")
        self.state = "an action nobody can read"
        return self


UNMATCHED = pass_stops.UNMATCHED


@pytest.mark.parametrize("place", ["newest", "older"])
@pytest.mark.parametrize("check", ["off", "agreed"])
def test_an_inspection_calls_a_photo_with_an_action_nobody_can_read_a_recheck_everywhere(  # noqa: F811
        reviewers, monkeypatch, check, place):
    at_once(monkeypatch)
    case = Unread(reviewers, monkeypatch).made(place, check)
    monkeypatch.setitem(exits.ITS_OWN_REASON, case.state, UNMATCHED)
    said = {}
    for exit in (exits.photo_list, exits.photo_rows, exits.inspection_file, exits.report, exits.sorted_folder,
                 exits.live_folder, exits.summary_count, exits.pass_filter):
        # With the check on the photo waits as one whose second check cannot be matched, and carries no stop of its own.
        named = check == "off" or exit is exits.report
        case.expected = (exits.REVIEW, exits.REVIEW, UNMATCHED if named else None)
        found = exit(case)
        said[exit.__name__] = found[0] if isinstance(found, tuple) else found
    assert said == dict.fromkeys(said, exits.REVIEW)


@pytest.mark.parametrize("exit", [exits.decision_list, exits.decision_file, exits.notice, exits.followed_copy])
@pytest.mark.parametrize("check", ["off", "agreed"])
def test_the_ledger_calls_a_photo_with_an_action_nobody_can_read_a_recheck(reviewers, monkeypatch, check, exit):  # noqa: F811
    """R187. The record in the ledger is whole and says what people decided: these exits ask the photo's own history."""
    at_once(monkeypatch)
    case = Unread(reviewers, monkeypatch).made("newest", check)
    case.expected = (exits.REVIEW, exits.REVIEW, UNMATCHED)
    found = exit(case)
    assert (found[0] if isinstance(found, tuple) else found) == exits.REVIEW


def written_again(case):
    """The record of the photo, as whoever writes it again finds the inspection (``decision_records.derive``)."""
    with inspection.connection(case.root) as db:
        spec = json.loads(db.execute("select spec from run").fetchone()[0])
        decision_records.begin_run_write(db, case.root)
        decision_records.run_record(db, case.root, case.project["id"], inspection.photo_recipe(db, spec, 1), 1)
        db.commit()
    return ledger(case.api, case.base)[case.id]


@pytest.mark.parametrize("place", ["newest", "older"])
@pytest.mark.parametrize("check", ["off", "agreed"])
def test_a_record_written_with_an_action_nobody_can_read_is_no_pass_at_any_exit(  # noqa: F811
        reviewers, monkeypatch, check, place):
    at_once(monkeypatch)
    case = Unread(reviewers, monkeypatch).made(place, check)
    entry = written_again(case)["overrideHistory"][1 if place == "older" else 0]
    assert entry["act"] is None and not history_entries.accepted(entry, entry["revision"], photo=1)
    monkeypatch.setitem(exits.ITS_OWN_REASON, case.state, UNMATCHED)
    said = {}
    for exit in (*exits.SHOWN, *exits.HANDING_OUT):
        in_inspection = exit in (exits.photo_list, exits.photo_rows, exits.inspection_file, exits.assistant_photos)
        case.expected = (exits.REVIEW, exits.REVIEW, None if check == "agreed" and exit is not exits.report and (
            in_inspection or exit in LEDGER) else UNMATCHED)
        found = exit(case)
        said[exit.__name__] = found[0] if isinstance(found, tuple) else found
    assert said == dict.fromkeys(said, exits.REVIEW)


LEDGER = (exits.decision_list, exits.search, exits.exported, exits.decision_file, exits.assistant_records)


@pytest.mark.parametrize("check", [0, 100])
def test_the_record_of_a_reject_beside_an_action_nobody_can_read_stays_a_reject(reviewers, monkeypatch, check):  # noqa: F811
    case = Unread(reviewers, monkeypatch).made("newest", "off")
    percent(case.api, case.base, check)
    decide(case.api, case.run, case.summary, 1, "NG", 1, override=True).raise_for_status()
    row = written_again(case)
    assert (row["verdict"], row["humanVerdict"], [entry["act"] and entry["act"]["kind"] for entry in row["overrideHistory"]]) == (
        REJECT, "NG", [None, "decide"])


def test_the_first_comparison_of_a_start_reads_an_inspection_with_such_a_photo(reviewers, monkeypatch):  # noqa: F811
    case = Unread(reviewers, monkeypatch).made("older", "off")
    exits.compared_again(case)
    row = listed(case.api, case.run)[1]
    assert (row["needsReview"], row["decision"], row["verdict"], row["returnedFor"]) == (True, None, "REVIEW", UNMATCHED), row
    assert row["reasonMessage"] == reason_message(UNMATCHED)
    InspectionPhoto.model_validate(row)   # a reason the page is told of
    decide(case.api, case.run, case.summary, 1, "NG", row["decisionRevision"]).raise_for_status()
    exits.compared_again(case)
    assert listed(case.api, case.run)[1]["decision"] == "NG"


def test_a_region_of_such_a_photo_is_not_answered(reviewers, monkeypatch):  # noqa: F811
    case = Unread(reviewers, monkeypatch).by_person_with_region()
    set_action(case.project, case.run, 1, 1, "{")
    row = listed(case.api, case.run)[1]
    answer = case.other.put(case.run + "/photos/1/regions/0/decision", json=dict(
        evidenceHash=row["regionDecisions"][0]["evidenceHash"], decision="confirm"))
    assert (answer.status_code, answer.json()["code"]) == (409, "record_unmatched"), answer.text


def test_such_a_photo_is_named_once_in_the_log_without_its_text(reviewers, caplog):  # noqa: F811
    api, other, base, project = reviewers
    run = upload(api, base, ["a.png", "b.png"])
    summary = terminal(api, run)
    for pid in (1, 2):
        decide(api, run, summary, pid, "OK", 0).raise_for_status()
    set_action(project, run, 2, 1, '{"kind": "deci')
    caplog.clear()
    for reader in (api, other, api):
        listed(reader, run)
        reader.get(run).raise_for_status()
    named = [record.getMessage() for record in caplog.records if "history of photo" in record.getMessage()]
    assert len(named) == 1 and run_id(run) in named[0] and "photo 2 " in named[0] and "deci" not in named[0], named


@pytest.mark.parametrize("body", NOBODY_READS)
def test_a_pass_with_an_action_nobody_can_read_is_not_confirmed_by_two_people(reviewers, monkeypatch, body):  # noqa: F811
    """With the check on. The action could have been a dispute or an undo: which decision stands, and so which one a second
    person confirmed, nobody can say any more."""
    at_once(monkeypatch)
    api, other, base, project = reviewers
    percent(api, base, 100)
    run = upload(api, base, [f"{name}.png" for name in "abcdef"])
    summary = terminal(api, run)
    outcomes = lambda: {pid: row.get("secondCheck") for pid, row in listed(api, run).items()}  # noqa: E731
    for pid in range(1, 6):
        decide(other, run, summary, pid, "NG" if pid in (3, 4) else "OK", 0).raise_for_status()
    decide(other, run, summary, 3, "OK", 1, override=True).raise_for_status()   # their second word on it
    decide(api, run, summary, 2, "OK", 1, visibleMs=600).raise_for_status()     # the second person agrees
    before = outcomes()
    assert before == {1: "pending", 2: "agreed", 3: "pending", 4: before[4], 5: "pending", 6: None}
    for pid in range(1, 5):   # of the third photo the earlier action, not the one that stands
        set_action(project, run, pid, 1, body)
    assert outcomes() == {**before, 1: "unmatched", 2: "unmatched", 3: "unmatched"}
    root = inspection.home(project) / run_id(run)
    with inspection.connection(root) as db:
        state = store.metadata(project)[0]
        assert review_claims.unconfirmed_passes(db, state, run_id(run)) == {1, 2, 3, 5}
        # One stream in the order of the photos, as the pages of what waits read it.
        found = list(review_claims.inspection_check_outcomes(db, state, run_id(run), ordered=True))
        assert [pid for pid, _ in found] == sorted(before.keys() - {6}) and len(dict(found)) == len(found)
    waits = api.get(run + "/photos", params=dict(awaitingSecond=True)).raise_for_status().json()["items"]
    assert [row["id"] for row in waits] == [pid for pid in (4, 5) if before[pid] == "pending"]


def test_a_person_is_told_their_own_earlier_verdict_and_nobody_elses(floor):  # noqa: F811
    percent(floor.api, floor.base, 100)
    part = floor.copied("sorted")
    own = lambda api: photo(api, part.run, part.pid)["ownEarlierVerdict"]  # noqa: E731
    assert (own(floor.api), own(floor.other)) == (None, None)
    floor.say(part, "OK")
    assert (own(floor.api), own(floor.other)) == (None, None)   # it waits for the other person, who said nothing
    floor.second(part, "NG")
    assert (own(floor.api), own(floor.other)) == ("OK", "NG")   # a dispute: the photo waits for a settlement
    floor.say(part, None, floor.other)
    assert (own(floor.api), own(floor.other)) == ("OK", None)   # taken back


# ---------------------------------------------------------------- the settlement

def disputed(api, other, base):
    run, summary = one(api, base)
    decide(api, run, summary, 1, "NG", 0).raise_for_status()
    decide(other, run, summary, 1, "OK", 1, override=True).raise_for_status()
    return run, summary, photo(api, run)["decisionRevision"]


@pytest.mark.parametrize("word", ["OK", "NG"])
def test_a_photo_somebody_else_holds_is_not_settled(reviewers, word):  # noqa: F811
    api, other, base, project = reviewers
    run, summary, revision = disputed(api, other, base)
    # The two who differ are not asked for a word again (S87): the photo stands in the list of what people differ about, and
    # a third person finds it in theirs.
    assert [row["photoId"] for row in api.get(base + "/review/disagreements").json()["items"]] in (["1"], [1])
    third = third_manager(api.app, api, base)
    item, = [row["id"] for row in third.get(base + "/review").raise_for_status().json()["items"] if row.get("run") == run_id(run)]
    act = lambda who, what: who.post(base + "/review/actions", json=dict(item=item, action=what))  # noqa: E731
    act(third, "claim").raise_for_status()
    before = photo(api, run)
    refused = settle(api, run, summary, word, revision)
    assert (refused.status_code, refused.json()["code"]) == (409, "claimed"), refused.text
    after = photo(api, run)
    assert (after["decision"], after["decisionRevision"], after["settlement"]) == (
        before["decision"], before["decisionRevision"], before["settlement"])
    act(api, "takeover").raise_for_status()   # the manager takes it over in the project settings
    settle(api, run, summary, word, revision).raise_for_status()


def test_the_visible_time_goes_with_the_settlement(reviewers):  # noqa: F811
    api, other, base, project = reviewers
    run, summary, revision = disputed(api, other, base)
    look(api, run, 1)
    api.post(f"{run}/photos/1/settlement", json=dict(decision="OK", reason="부품 확인", revision=revision, visibleMs=812,
                                                     policyRevision=summary["policyRevision"])).raise_for_status()
    with inspection.connection(inspection.home(project) / run_id(run)) as db:
        body, = db.execute("select body from decision_actions where pid=1 and revision=?", (revision + 1,)).fetchone()
    assert (json.loads(body)["kind"], json.loads(body)["visibleMs"]) == ("settle", 812)


@pytest.mark.parametrize("word", ["OK", "NG"])
def test_the_undo_of_a_settlement_works_for_whoever_made_it(team, reviewers, word):  # noqa: F811
    api, other, base, project = reviewers
    run, summary, revision = disputed(api, other, base)
    lead = third_manager(team[0], api, base)
    try:
        open_ = photo(lead, run)["settlement"]
        settle(lead, run, summary, word, revision).raise_for_status()
        can = {name: photo(who, run)["settlement"]["last"]["canUndo"] for name, who in (("lead", lead), ("admin", api))}
        assert can == {"lead": True, "admin": False}
        undo(lead, run, summary, revision + 1).raise_for_status()
        row = photo(lead, run)
        assert (row["decision"], row["verdict"], row["settlement"]) == (None, "REVIEW", open_)   # disputed as before
        assert ledger(api, base)[f"{run_id(run)}-1"]["verdict"] == REVIEW
        with decision_records.connection(store.v2_dir(project)) as db:
            history = json.loads(db.execute("select body from mes.decisions").fetchone()[0])["overrideHistory"]
        assert [(row["event"], row["actor"]) for row in history[-2:]] == [("settlement", "third"), ("undo", "third")]
        settle(lead, run, summary, word, revision + 2).raise_for_status()   # and it can be settled again
    finally:
        lead.close()


def test_a_settlement_is_not_taken_back_after_somebody_answered_it(team, reviewers):  # noqa: F811
    api, other, base, project = reviewers
    run, summary, revision = disputed(api, other, base)
    lead = third_manager(team[0], api, base)
    try:
        settle(lead, run, summary, "NG", revision).raise_for_status()
        decide(other, run, summary, 1, "OK", revision + 1, override=True).raise_for_status()
        last = photo(lead, run)["settlement"]["last"]
        assert last["disputedSince"] and not last["canUndo"]
    finally:
        lead.close()
