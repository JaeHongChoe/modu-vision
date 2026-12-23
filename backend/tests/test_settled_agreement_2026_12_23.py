"""An agreement has two origins since J5: a second person's stored agreement, and two people's own goods behind a pass that
a manager settled. Whatever reads when the second person agreed (``field_reviews``) has to know both, and one record that
cannot be interpreted holds its own pass and stops nothing else: no list, no project, no settings, no notice, no start."""
import json
import logging
from itertools import count

import pytest

from backend.api.v2 import decision_records, field_reviews, inspection, notice_follow, review_claims, store
from backend.tests.test_api_v2 import png
from backend.tests.test_carried_decisions import ledger, photo, run_id
from backend.tests.test_crosscheck_paths import today
from backend.tests.test_crosscheck_verdict import decide, terminal, upload
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import percent
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_field_evidence import config
from backend.tests.test_join_fixes_2026_12_23 import third_manager
from backend.tests.test_notice_follow_2026_12_23 import drain
from backend.tests.test_team_server import team  # noqa: F401
from backend.tests.test_verdict_settlement_2026_12_20 import settle
from backend.tests.test_waiting_pass_outputs_2026_12_22 import Receiver

PASS, REVIEW, REJECT = "합격", "재검", "불합격"


@pytest.fixture
def plant(reviewers, team, monkeypatch):  # noqa: F811
    """Two inspectors and a manager, and a model whose photos are counted as evidence, as on every real project."""
    from types import SimpleNamespace

    api, other, base, project = reviewers
    monkeypatch.setattr(inspection, "run_policy", lambda *args: dict(
        fieldConfig=config("model"), reviewThreshold=.8, normalLabel="OK", automaticPassSuspended=True))
    first = third_manager(team[0], api, base)
    try:
        yield SimpleNamespace(manager=api, second=other, first=first, base=base, project=project, monkeypatch=monkeypatch,
                              directory=store.v2_dir(project), dots=count(2))
    finally:
        first.close()


def says(person, run, word, **more):
    """What the review screen sends, with the revision it shows this person."""
    row = photo(person, run)
    return decide(person, run, person.get(run).raise_for_status().json(), 1, word, row["decisionRevision"], visibleMs=700, **more)


def inspected(plant, *said):
    """A picture of its own, with what the people said of it in order; ``settle``: the manager settles it as a pass."""
    picture = ("files", ("part.png", png(dot=next(plant.dots)), "image/png"))
    sent = plant.manager.post(plant.base + "/models/model/inspections/upload", files=[picture]).raise_for_status().json()
    run = plant.base + "/inspections/" + sent["id"]
    terminal(plant.manager, run)
    for who, word in said:
        if word == "settle":
            row, summary = photo(plant.manager, run), plant.manager.get(run).json()
            settle(plant.manager, run, summary, "OK", row["decisionRevision"]).raise_for_status()
        else:
            corrects = photo(getattr(plant, who), run)["decision"] and not checking(plant)   # as the review screen does
            says(getattr(plant, who), run, word, **(dict(override=True) if corrects else {})).raise_for_status()
    record = ledger(plant.manager, plant.base)[run_id(run) + "-1"]
    assert record["fieldAssignment"]["key"], record
    return run


def checking(plant):
    return review_claims.checking(store.metadata(plant.project)[0])


def everything_answers(plant, *, summed=True):
    """What a person opens first: the projects, today, the project, its settings and lists."""
    for person in (plant.manager, plant.second, plant.first):
        for path in ("/api/v2/projects", plant.base, plant.base + "/review/settings", plant.base + "/review",
                     plant.base + "/review?summary=true", plant.base + "/decisions", plant.base + "/operations-status",
                     plant.base + "/inspections"):
            if path.endswith("/settings") and person is not plant.manager:
                continue   # those are the manager's
            answer = person.get(path)
            assert answer.status_code == 200, (path, answer.text)
        if summed:
            today(person, plant.base)
    return plant.manager.get(plant.base + "/review/settings").json()["secondCheckPercent"]


def verdict(plant, run):
    said = ledger(plant.manager, plant.base)[run_id(run) + "-1"]["verdict"]
    item = photo(plant.manager, run)
    assert {PASS: "OK", REVIEW: "REVIEW", REJECT: "NG"}[said] == (item["decision"] or item["verdict"])
    return said


def checked_at(plant, run):
    with decision_records.connection(plant.directory) as db:
        field_reviews.ensure_current(db, plant.project, store.metadata(plant.project)[0])   # whoever reads the evidence asks
        row = db.execute("select agreed_at from mes.field_checks where check_id=?", (run_id(run) + "-1",)).fetchone()
    return row and row[0]


# The first inspector rejects, the second says good in so many words, the manager settles it as good.
TWO_GOODS = (("first", "NG"), ("second", "OK"), ("manager", "settle"))


@pytest.mark.parametrize("begin", ["as it is", "a restart", "the first start of this version"])
def test_the_check_can_be_switched_on_over_a_settled_pass_of_two_people(plant, begin):
    run = inspected(plant, *TWO_GOODS)
    assert verdict(plant, run) == PASS
    percent(plant.manager, plant.base, 100)
    if begin != "as it is":
        if "version" in begin:   # an earlier version had not counted the evidence with the setting
            with decision_records.connection(plant.directory) as db:
                db.execute("delete from mes.field_checks")
                db.execute("delete from mes.field_review_state")
            decision_records._sure.clear()
        _restart(plant.project, upgrade="version" in begin, service=True)
    assert everything_answers(plant) == 100
    assert verdict(plant, run) == PASS   # two people's own goods stand on it: the second inspector's and the manager's
    said = ledger(plant.manager, plant.base)[run_id(run) + "-1"]["overrideHistory"]
    assert checked_at(plant, run) == next(entry["at"] for entry in said if entry["event"] == "settlement")
    percent(plant.manager, plant.base, 0)
    assert everything_answers(plant) == 0 and verdict(plant, run) == PASS and checked_at(plant, run) is None


def test_the_first_persons_new_good_after_the_settlement_is_stored(plant):
    """Check on: good, reject, settled as good, and the first person is asked and says good again. The manager and they
    are two people whose own good stands, both given after the reject: it is a pass."""
    percent(plant.manager, plant.base, 100)
    run = inspected(plant, ("first", "OK"), ("second", "NG"), ("manager", "settle"))
    assert verdict(plant, run) == REVIEW   # after the reject only the manager stands behind it
    stored = says(plant.first, run, "OK")
    assert stored.status_code == 200, stored.text
    assert verdict(plant, run) == PASS and everything_answers(plant) == 100
    said = ledger(plant.manager, plant.base)[run_id(run) + "-1"]["overrideHistory"]
    assert checked_at(plant, run) == said[-1]["at"]


def test_a_pass_that_was_told_is_corrected_while_a_settled_pass_stands_beside_it(plant):
    case = type("Case", (), dict(receiver=Receiver(plant.monkeypatch, plant.project)))
    settled, single = inspected(plant, *TWO_GOODS), upload(plant.manager, plant.base, ["zero.png", "one.png"])
    summary = terminal(plant.manager, single)
    decide(plant.first, single, summary, 2, "OK", 0, visibleMs=700).raise_for_status()
    drain(case)

    def told(identifier):
        return [n["verdict"] for n in case.receiver.sent if n.get("decisionId") == identifier]
    single, settled = run_id(single) + "-2", run_id(settled) + "-1"
    assert told(single)[-1] == told(settled)[-1] == PASS
    count = len(told(settled))
    percent(plant.manager, plant.base, 100)
    drain(case)
    assert told(single)[-2:] == [PASS, REVIEW] and len(told(settled)) == count


def test_a_setting_that_cannot_be_carried_out_is_not_stored(plant):
    inspected(plant, *TWO_GOODS)

    def breaks(*args):
        raise RuntimeError("the evidence cannot be counted")
    before = store.metadata(plant.project)[0]
    with plant.monkeypatch.context() as patch:
        patch.setattr(field_reviews, "_rebuild", breaks)
        try:
            assert plant.manager.put(plant.base + "/review/settings", json=dict(secondCheckPercent=100)).status_code == 500
        except RuntimeError:
            pass   # the test client hands the error of the server on
    assert store.metadata(plant.project)[0] == before and everything_answers(plant) == 0


def test_a_setting_that_is_stored_answers_although_its_copies_wait(plant):
    from backend.api.v2 import second_check_raise

    def breaks(*args):
        raise RuntimeError("the copies cannot be reached")
    with plant.monkeypatch.context() as patch:
        patch.setattr(second_check_raise, "follow", breaks)
        percent(plant.manager, plant.base, 100)
    assert everything_answers(plant) == 100
    assert store.metadata(plant.project)[0][second_check_raise.FOLLOW]   # the minute loop carries it out


def no_time(row, state, key):
    state["reviewResults"][key]["at"] = "soon"


def no_agreement(row, state, key):
    state["reviewResults"][key] = 7


def odd_entry(row, state, key):
    row["overrideHistory"][-1] = 7


def without_revision(row, state, key):
    del row["overrideHistory"][-1]["revision"]


def odd_act(row, state, key):
    row["overrideHistory"][-1]["act"] = dict(kind="settle", verdict=["OK"])


def odd_actor(row, state, key):
    row["overrideHistory"][-1].update(actor=7, at=7)


@pytest.mark.parametrize("origin,damage", [
    ("agreed", no_time), ("agreed", no_agreement), ("agreed", odd_entry), ("agreed", without_revision),
    ("settled", odd_entry), ("settled", without_revision), ("settled", odd_act), ("settled", odd_actor)],
    ids=lambda value: getattr(value, "__name__", value))
def test_one_record_that_cannot_be_interpreted_stops_nothing_else(plant, origin, damage, caplog):
    case = type("Case", (), dict(receiver=Receiver(plant.monkeypatch, plant.project)))
    run = inspected(plant, *TWO_GOODS) if origin == "settled" else upload(plant.manager, plant.base, ["zero.png", "one.png"])
    percent(plant.manager, plant.base, 100)
    good = inspected(plant, ("first", "OK"), ("second", "OK")) if origin == "settled" else None
    if origin == "agreed":
        summary = terminal(plant.manager, run)
        for person in (plant.first, plant.second):
            decide(person, run, summary, 2, "OK", 0 if person is plant.first else 1, visibleMs=700).raise_for_status()
        good = inspected(plant, ("first", "OK"), ("second", "OK"))
    identifier = f"{run_id(run)}-{1 if origin == 'settled' else 2}"
    drain(case)
    assert ledger(plant.manager, plant.base)[identifier]["verdict"] == PASS
    with decision_records.connection(plant.directory) as db, store.transaction(plant.project) as state:
        row = json.loads(db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()[0])
        damage(row, state, f"second/inspection/{identifier}/1")
        state["inspectionReviewRevision"] = "damaged"
        db.execute("update mes.decisions set body=? where id=?", (json.dumps(row, ensure_ascii=False), identifier))
    decision_records._uninterpreted.clear()

    def others_go_on(value):
        # The sum of a day over a record that no longer has its form is refused in words (``decision-summary``): a number
        # that leaves a part out would be read as all of them. That answer is of before, and it stops nothing else.
        assert everything_answers(plant, summed=damage is not odd_entry) == value
        assert ledger(plant.manager, plant.base)[run_id(good) + "-1"]["verdict"] == PASS
    with caplog.at_level(logging.WARNING):
        others_go_on(100)
        # A settlement whose entry says neither who nor what is no good of the manager: the pass waits for a second
        # person, as it says. One without its revision can be read: its place in the history is its revision.
        seen = ledger(plant.manager, plant.base)[identifier]
        readable = origin == "settled" and damage is not odd_entry
        assert (seen["verdict"], seen["secondCheck"]) == (
            (REVIEW, "unmatched") if not readable else (PASS, "agreed") if damage is without_revision else (REVIEW, "pending"))
        assert readable or identifier in caplog.text
    for value in (0, 100):
        percent(plant.manager, plant.base, value)
        others_go_on(value)
    # The sender goes on as well: another pass that ends is corrected in its next rounds.
    says(plant.first, good, "NG", override=True).raise_for_status()
    notice_follow._seen.clear()
    drain(case)
    assert [n["verdict"] for n in case.receiver.sent if n.get("decisionId") == run_id(good) + "-1"][-1] != PASS
    _restart(plant.project, service=True)
    assert everything_answers(plant, summed=damage is not odd_entry) == 100


def test_a_row_that_is_no_json_any_more_stops_nothing_else(plant):
    """While the server runs. The next start puts a re-check in its place (``record_recovery.set_aside``)."""
    from backend.tests.test_record_recovery_2026_12_23 import damage_live

    percent(plant.manager, plant.base, 100)
    run = inspected(plant, ("first", "OK"), ("second", "OK"))
    good = inspected(plant, ("first", "OK"), ("second", "OK"))
    case = type("Case", (), dict(receiver=Receiver(plant.monkeypatch, plant.project)))
    drain(case)
    damage_live(plant.project, run_id(run) + "-1")
    for value in (100, 0, 100):
        percent(plant.manager, plant.base, value)
        assert everything_answers(plant, summed=False) == value
        assert photo(plant.manager, good)["decision"] == "OK" and photo(plant.manager, run)["decision"] != "OK"
    says(plant.first, good, "NG", override=True).raise_for_status()
    notice_follow._seen.clear()
    drain(case)
    assert [n["verdict"] for n in case.receiver.sent if n.get("decisionId") == run_id(good) + "-1"][-1] != PASS
    _restart(plant.project, service=True)
    assert everything_answers(plant) == 100
