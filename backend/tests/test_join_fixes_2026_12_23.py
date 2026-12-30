"""The rulings on the join's cross-check (J5, J1, J2, J7 and the carried records J4, J9, J10, J11, J14), with the
neighbouring orders the review did not enumerate. The review's own cases are in ``test_crosscheck_join_2026_12_23.py``.

J5: with the two-person check on, a pass needs the explicit good of two different people who each stand behind it at
that moment. A settlement is one person's good and ends no wait by itself; a dispute, an undo and an agreement without
its own verdict are no good. The author of the standing reject may change their own word, and that is one good."""
import pytest

from backend.tests.test_carried_decisions import ledger, photo, run_id
from backend.tests.test_crosscheck_paths import today
from backend.tests.photo_shown import look
from backend.tests.test_crosscheck_verdict import decide, terminal, upload
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import percent
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers, undo  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401
from backend.tests.test_verdict_settlement_2026_12_20 import settle


def third_manager(app, api, base):
    """A third signed-in person of the project, a manager who may settle."""
    from fastapi.testclient import TestClient

    from backend.tests.test_team_server import ORIGIN, PASSWORD, login

    app.state.accounts.create_user("third", PASSWORD)
    user = next(u["id"] for u in app.state.accounts.users() if u["username"] == "third")
    assert api.put(base + "/access/assignment", json={"userId": user, "role": "manager"}).is_success
    client = TestClient(app, base_url=ORIGIN)
    client.headers.update(login(client, "third"))
    return client


def disputed(api, other, base):
    """The review's order: the first person rejects, the other person presses undo on it (a dispute, no good)."""
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    decide(api, run, summary, 1, "NG", 0).raise_for_status()
    undo(other, run, summary, 1).raise_for_status()
    return run, summary


def verdict(api, base, run):
    return ledger(api, base)[run_id(run) + "-1"]["verdict"]


def queued_for(client, base, run):
    """Whether the photo is in this person's review list (to decide it, not as a second-check item)."""
    items = client.get(base + "/review", params=dict(limit=500)).raise_for_status().json()["items"]
    return any(item.get("run") == run_id(run) and str(item.get("photoId")) == "1" and item["kind"] == "inspection"
               for item in items)


def test_what_a_photo_had_been_is_the_same_for_every_reader_when_nobody_is_asked(reviewers):  # noqa: F811
    """JR8, at the photo and in its CSV as in the list of decisions. While a second opinion is awaited it stays hidden."""
    import csv
    import io

    api, other, base, _ = reviewers
    percent(api, base, 100)
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)

    def seen(client):
        text = client.get(run + "/results.csv").raise_for_status().content.decode("utf-8-sig")
        row, = csv.DictReader(io.StringIO(text))
        return (photo(client, run).get("recordedVerdict"), row["당시 판정"],
                ledger(client, base)[run_id(run) + "-1"].get("recordedVerdict"))
    decide(api, run, summary, 1, "OK", 0, visibleMs=700).raise_for_status()
    assert seen(api) == ("OK", "합격", "합격") and not any(seen(other))
    decide(api, run, summary, 1, "NG", 1, override=True, visibleMs=700).raise_for_status()
    undo(api, run, summary, 2).raise_for_status()
    assert verdict(api, base, run) == verdict(other, base, run) == "재검"
    assert seen(api) == seen(other) == ("OK", "합격", "합격")


def test_j5_the_settlement_of_the_rejects_author_is_one_good_and_the_record_waits(reviewers):  # noqa: F811
    api, other, base, _ = reviewers
    percent(api, base, 100)
    run, summary = disputed(api, other, base)
    settle(api, run, summary, "OK", 2).raise_for_status()
    assert verdict(api, base, run) == "재검"
    shown = photo(api, run)
    assert shown["secondCheck"] == "pending" and api.get(run).json()["counts"].get("OK", 0) == 0, shown
    assert today(api, base)["passed"] == 0
    # The other person finds it in their list; the manager, whose good stands on it, does not.
    assert queued_for(other, base, run) and not queued_for(api, base, run)


def test_j5_a_second_good_after_the_settlement_makes_it_a_pass(reviewers):  # noqa: F811
    api, other, base, _ = reviewers
    percent(api, base, 100)
    run, summary = disputed(api, other, base)
    settle(api, run, summary, "OK", 2).raise_for_status()
    assert verdict(api, base, run) == "재검"
    # What the review screen sends: the number of this person's own row.
    decide(other, run, summary, 1, "OK", photo(other, run)["decisionRevision"], visibleMs=700).raise_for_status()
    assert verdict(api, base, run) == "합격"
    assert photo(api, run)["decision"] == "OK" and api.get(run).json()["counts"].get("OK", 0) == 1
    assert today(api, base)["passed"] == 1 and not queued_for(other, base, run)


@pytest.mark.parametrize("answer", ["OK", "NG"])
@pytest.mark.parametrize("who", ["hidden", "told", "manager"])
def test_a_settled_pass_is_answered_from_the_review_screen(reviewers, team, who, answer):  # noqa: F811
    """The person asked answers with the request the review screen sends for this photo, without ``override``: their
    good makes it a pass, their reject a reject. ``hidden``: an inspector who is not told what was said; ``told``: one
    of a project that shows it; ``manager``: a second manager. Nobody whose good stands is asked or let through."""
    api, other, base, _ = reviewers
    percent(api, base, 100)
    if who == "told":
        api.put(base + "/review/settings", json=dict(secondCheckPercent=100, secondCheckBlind=False)).raise_for_status()
    third = third_manager(team[0], api, base)
    try:
        run, summary = disputed(api, other, base)
        settle(api, run, summary, "OK", 2).raise_for_status()
        person = third if who == "manager" else other
        shown = photo(person, run)
        if who == "hidden":
            assert (shown["decision"], shown["verdict"]) == (None, "REVIEW") and "settledPassAsks" not in shown, shown
        else:
            assert shown["decision"] == "REVIEW" and shown["settledPassAsks"] is True, shown
        assert queued_for(person, base, run) and "settledPassAsks" not in photo(api, run)
        for word in ("OK", "NG"):
            refused = decide(api, run, summary, 1, word, 3, visibleMs=700)
            assert (refused.status_code, refused.json()["code"]) == (409, "already_decided"), refused.text
        assert shown["decisionRevision"] == (2 if who == "hidden" else 3), shown   # hidden: as before the settlement
        stored = decide(person, run, summary, 1, answer, shown["decisionRevision"], visibleMs=700).raise_for_status().json()
        assert stored["decision"] == answer and "settledPassAsks" not in stored, stored
        assert verdict(api, base, run) == ("합격" if answer == "OK" else "불합격")
        assert api.get(run).json()["counts"].get("OK", 0) == today(api, base)["passed"] == (1 if answer == "OK" else 0)
        now = photo(api, run)
        assert (now["decision"], now["settlement"]["toSettle"]) == (answer, answer == "NG"), now
        history = ledger(api, base)[run_id(run) + "-1"]["overrideHistory"]
        assert [(e["event"], e["decision"]) for e in history][2:] == [("settlement", "OK"), ("decision", answer)], history
        # Answered: nobody is asked for this pass any more. A new reject is a confirmation of its own, which a second
        # person may look at: their other word is a difference of opinion and never a pass.
        another = third if person is other else other
        again = decide(another, run, summary, 1, "OK", photo(another, run)["decisionRevision"], visibleMs=700)
        if answer == "OK":
            assert (again.status_code, again.json()["code"]) == (409, "already_decided"), again.text
        else:
            assert again.status_code == 200 and verdict(api, base, run) == "재검", again.text
    finally:
        third.close()


def test_a_settled_pass_asks_nobody_with_the_check_off(reviewers):  # noqa: F811
    """With the check off the settlement is the pass: a request without ``override`` is refused as before."""
    api, other, base, _ = reviewers
    run, summary = disputed(api, other, base)
    settle(api, run, summary, "OK", 2).raise_for_status()
    assert verdict(api, base, run) == "합격" and "settledPassAsks" not in photo(other, run)
    refused = decide(other, run, summary, 1, "NG", 3, visibleMs=700)
    assert (refused.status_code, refused.json()["code"]) == (409, "already_decided"), refused.text


def test_j5_a_second_good_before_the_settlement_counts_when_it_still_stands(reviewers):  # noqa: F811
    api, other, base, _ = reviewers
    percent(api, base, 100)
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    decide(api, run, summary, 1, "NG", 0).raise_for_status()
    # The other person says pass in so many words: a dispute with their own good in it.
    decide(other, run, summary, 1, "OK", 1, override=True, visibleMs=700).raise_for_status()
    assert verdict(api, base, run) == "재검"
    settle(api, run, summary, "OK", 2).raise_for_status()
    assert verdict(api, base, run) == "합격"
    assert api.get(run).json()["counts"].get("OK", 0) == 1


def test_j5_a_good_taken_back_before_the_settlement_does_not_count(reviewers, team):  # noqa: F811
    api, other, base, _ = reviewers
    manager = third_manager(team[0], api, base)
    try:
        percent(api, base, 100)
        run = upload(api, base, ["part.png"])
        summary = terminal(api, run)
        decide(api, run, summary, 1, "NG", 0).raise_for_status()
        decide(other, run, summary, 1, "OK", 1, override=True, visibleMs=700).raise_for_status()
        undo(other, run, summary, 2).raise_for_status()     # the other person takes their pass back
        undo(manager, run, summary, 3).raise_for_status()   # a third person disputes the reject, saying nothing
        settle(api, run, summary, "OK", 4).raise_for_status()
        assert verdict(api, base, run) == "재검"
        assert api.get(run).json()["counts"].get("OK", 0) == 0
    finally:
        manager.close()


def test_j5_after_an_undo_the_person_has_no_standing_good(reviewers):  # noqa: F811
    """The ruling of 07:42: an undo restores nothing, also as an opinion. The other person passes over the reject,
    then rejects in their own words and takes that back: their earlier pass does not come back as a good. Nothing of
    theirs disputes the reject any more, so there is nothing to settle and the reject stands (``opinions.read``, the
    join's 8860755ba). Their pass said again is a good of their own, and with the manager's settlement it is a pass."""
    api, other, base, _ = reviewers
    percent(api, base, 100)
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    decide(api, run, summary, 1, "NG", 0).raise_for_status()
    decide(other, run, summary, 1, "OK", 1, override=True, visibleMs=700).raise_for_status()
    decide(other, run, summary, 1, "NG", 2, override=True, visibleMs=700).raise_for_status()
    undo(other, run, summary, 3).raise_for_status()
    refused = settle(api, run, summary, "OK", 4)
    assert (refused.status_code, refused.json()["code"]) == (409, "nothing_to_settle"), refused.text
    assert verdict(api, base, run) == "불합격"
    assert api.get(run).json()["counts"].get("OK", 0) == 0 and today(api, base)["passed"] == 0
    decide(other, run, summary, 1, "OK", 4, override=True, visibleMs=700).raise_for_status()
    assert verdict(api, base, run) == "재검"
    settle(api, run, summary, "OK", 5).raise_for_status()
    assert verdict(api, base, run) == "합격"
    assert api.get(run).json()["counts"].get("OK", 0) == 1


def test_j5_a_third_persons_settlement_with_only_a_dispute_is_no_pass(reviewers, team):  # noqa: F811
    api, other, base, _ = reviewers
    manager = third_manager(team[0], api, base)
    try:
        percent(api, base, 100)
        run, summary = disputed(api, other, base)
        settle(manager, run, summary, "OK", 2).raise_for_status()
        assert verdict(api, base, run) != "합격"
        # The reject's author changes their own word: that is a second good beside the manager's.
        decide(api, run, summary, 1, "OK", 3, override=True, visibleMs=700).raise_for_status()
        assert verdict(api, base, run) == "합격"
    finally:
        manager.close()


@pytest.mark.parametrize("order", ["off-then-on", "on-then-off"])
def test_j5_the_check_switched_around_a_settlement(reviewers, order):  # noqa: F811
    api, other, base, _ = reviewers
    percent(api, base, 0 if order == "off-then-on" else 100)
    run, summary = disputed(api, other, base)
    settle(api, run, summary, "OK", 2).raise_for_status()
    first, then = ("합격", "재검") if order == "off-then-on" else ("재검", "합격")
    assert verdict(api, base, run) == first
    percent(api, base, 100 if order == "off-then-on" else 0)
    assert verdict(api, base, run) == then
    assert api.get(run).json()["counts"].get("OK", 0) == (1 if then == "합격" else 0)
    assert today(api, base)["passed"] == (1 if then == "합격" else 0)


# J1: the response to a change says what was stored. The setting read inside the change decides the response's
# second-check state, for a verdict and for a region change.

def paused(monkeypatch, target, name):
    """Hold the next call of ``target.name`` until released: ``(reached, release)``."""
    from threading import Event

    reached, release, real = Event(), Event(), getattr(target, name)

    def hold(*args, **kwargs):
        if not reached.is_set():
            reached.set()
            assert release.wait(30)
        return real(*args, **kwargs)

    monkeypatch.setattr(target, name, hold)
    return reached, release


def during(monkeypatch, target, name, send, switch):
    """Send a request, change the setting while it is held before its change, and give its answer."""
    from concurrent.futures import ThreadPoolExecutor

    reached, release = paused(monkeypatch, target, name)
    with ThreadPoolExecutor(1) as pool:
        response = pool.submit(send)
        try:
            assert reached.wait(15)
            switch()
        finally:
            release.set()
        return response.result(timeout=30)


def test_j1_switched_off_during_a_first_pass_the_answer_is_the_pass_that_was_stored(reviewers, monkeypatch):  # noqa: F811
    from backend.api.v2 import inspection

    api, other, base, _ = reviewers
    percent(api, base, 100)
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    answer = during(monkeypatch, inspection, "change_decision",
                    lambda: decide(other, run, summary, 1, "OK", 0, visibleMs=700), lambda: percent(api, base, 0))
    answer = answer.raise_for_status().json()
    current = photo(api, run)
    assert current["decision"] == "OK" and current.get("secondCheck") is None, current
    assert (answer["decision"], answer.get("secondCheck")) == (current["decision"], current.get("secondCheck"))


def test_j1_switched_on_during_a_region_answer_the_answer_says_the_pass_waits(reviewers, monkeypatch):  # noqa: F811
    from backend.api.v2 import inspection_counts
    from backend.tests.test_crosscheck_verdict import allow_exception, model_pass, stand_in

    api, other, base, _ = reviewers
    assert allow_exception(api, base).status_code == 200
    box = dict(label="NG", x=4, y=4, width=8, height=8, confidence=.4)
    stand_in(monkeypatch, lambda name: dict(model_pass(name), boxes=[box]))
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    decide(other, run, summary, 1, "OK", 0, override=True, visibleMs=700).raise_for_status()
    assert photo(api, run)["decision"] == "OK"
    region = photo(api, run)["regionDecisions"][0]
    answer = during(monkeypatch, inspection_counts, "ensure",
                    lambda: other.put(f"{run}/photos/1/regions/0/decision",
                                      json=dict(evidenceHash=region["evidenceHash"], decision="dismiss")),
                    lambda: percent(api, base, 100))
    assert answer.status_code == 200, answer.text
    answer = answer.json()
    current = photo(api, run)
    assert current["decision"] == "REVIEW" and current["secondCheck"] == "pending", current
    assert (answer["decision"], answer.get("secondCheck")) == (current["decision"], current["secondCheck"])


# J2: a second opinion without its own chosen verdict proves nothing; where a person agrees after seeing the first
# verdict, the agreed value is stored with the agreement.

def seen_agreement(api, other, base, run, revision=1):
    """The other person agrees with the decision they were shown (the check not blind)."""
    item = f"second/inspection/{run_id(run)}-1/{revision}"
    look(other, run, 1)
    for action in (dict(action="claim"), dict(action="agree", visibleMs=700)):
        other.post(base + "/review/actions", json=dict(item=item, **action)).raise_for_status()
    return item


def test_j2_an_agreement_after_seeing_the_pass_stores_the_value_agreed_with(reviewers):  # noqa: F811
    from backend.api.v2 import store
    from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import first_pass

    api, other, base, project = reviewers
    api.put(base + "/review/settings", json={"secondCheckPercent": 100, "secondCheckBlind": False}).raise_for_status()
    run, _ = first_pass(api, base)
    key = seen_agreement(api, other, base, run)
    assert store.metadata(project)[0]["reviewResults"][key]["verdict"] == "OK"
    record = ledger(api, base)[run_id(run) + "-1"]
    assert (record["verdict"], record.get("secondCheck")) == ("합격", "agreed"), record


@pytest.mark.parametrize("stored", ["absent", "null", "other verdict"])
def test_j2_an_agreement_that_does_not_carry_the_same_verdict_cannot_be_compared(reviewers, stored):  # noqa: F811
    from backend.api.v2 import store
    from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import first_pass
    from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart, vote

    api, other, base, project = reviewers
    percent(api, base, 100)
    run, _ = first_pass(api, base)
    key = vote(other, base, run, "OK")
    with store.transaction(project) as state:
        check = state["reviewResults"][key]
        if stored == "absent":
            check.pop("verdict")
        else:
            check["verdict"] = None if stored == "null" else "NG"
    _restart(project, upgrade=True)
    record = ledger(api, base)[run_id(run) + "-1"]
    assert (record["verdict"], record.get("secondCheck")) == ("재검", "unmatched"), record
    assert photo(api, run)["decision"] == "REVIEW" and api.get(run).json()["counts"].get("OK", 0) == 0
    assert today(api, base)["passed"] == 0
