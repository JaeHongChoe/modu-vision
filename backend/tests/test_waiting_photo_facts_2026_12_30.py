"""R728: the photo that holds the field evidence says why it waits and how many caught defects wait behind it.

Nothing that counts changes: ``caught`` stops at the photo as before. The parts and the definition give the same facts (``same``)."""
import pytest

from backend.api.v2 import decision_records, field_evidence, routes
from backend.tests.test_field_evidence import config
from backend.tests.test_field_tally_2026_12_24 import candidate, decided, same, waiting

LATER = "2026-12-24T03:00:00+00:00"


@pytest.fixture
def rule(tmp_path):
    """``count(*items)``: what the evidence says once these records are written."""
    cfg = config(n=0)
    with decision_records.connection(tmp_path) as db:
        def count(*items):
            for item in items:
                decision_records.save(db, item)
            same(db, cfg["key"], None)
            return field_evidence.read(db, cfg["key"])
        yield cfg, db, count


def caught(cfg, *numbers):
    return [decided(waiting(cfg, number), "NG", LATER) for number in numbers]


def taken_back(cfg, number, **more):
    """As the played update left it: a person rejected a photo that the model had passed and took the reject back, in the
    published version. Its history does not say what the undo took back, so a person decides again."""
    history = [dict(pid=number, revision=1, event="decision", previous=None, decision="NG", actor="a", at=LATER),
               dict(pid=number, revision=2, event="undo", previous="NG", decision=None, actor="a", at=LATER, act=dict(kind="legacy"))]
    item = candidate(cfg, number, automaticPass=True, suspended=False)
    return dict(item, overrideHistory=history, **dict(dict(reasons=["changed_evidence", "legacy_history"]), **more))


def test_nothing_is_told_while_no_photo_holds_a_catch(rule):
    cfg, _, count = rule
    assert count()["waitingForReview"] is None
    assert count(*caught(cfg, 1, 2))["waitingForReview"] is None
    found = count(waiting(cfg, 3), taken_back(cfg, 4))   # they wait, and no catch came after them
    assert (found["caught"], found["waitingForReview"]) == (2, None)


def test_a_photo_that_nobody_judged_has_no_reason_and_names_the_catches_behind_it(rule):
    cfg, _, count = rule
    found = count(*caught(cfg, 1), dict(waiting(cfg, 2), reasons=["audit_sample"]), *caught(cfg, 3, 4, 5))
    assert found["caught"] == 1
    assert found["waitingForReview"] == dict(runId="run", rowId=2, decisionId="p-000002", returnedFor=None, heldCaught=3)
    found = count(decided(waiting(cfg, 2), "OK", LATER))
    assert (found["caught"], found["waitingForReview"]) == (4, None)


def test_the_photo_taken_back_in_the_published_version_accounts_for_what_was_caught_before_the_update(rule):
    """The numbers of the played installation: 103 caught before the update, 2 after it."""
    cfg, _, count = rule
    before = count(*caught(cfg, 1, 2), *caught(cfg, *range(4, 105)))
    assert (before["caught"], before["waitingForReview"]) == (103, None)
    after = count(taken_back(cfg, 3))
    assert after["caught"] == 2
    assert after["waitingForReview"] == dict(
        runId="run", rowId=3, decisionId="p-000003", returnedFor="legacy_history", heldCaught=101)
    judged = count(decided(taken_back(cfg, 3), "OK", LATER))
    assert (judged["caught"], judged["waitingForReview"]) == (103, None)


def test_only_the_first_waiting_photo_is_named_and_every_later_catch_is_held(rule):
    cfg, _, count = rule
    found = count(taken_back(cfg, 1), *caught(cfg, 2), waiting(cfg, 3), *caught(cfg, 4))
    assert (found["caught"], found["waitingForReview"]["rowId"], found["waitingForReview"]["heldCaught"]) == (0, 1, 2)
    found = count(decided(taken_back(cfg, 1), "OK", LATER))
    assert (found["caught"], found["waitingForReview"]["rowId"], found["waitingForReview"]["heldCaught"]) == (1, 3, 1)
    assert found["waitingForReview"]["returnedFor"] is None


def test_a_part_that_is_caught_and_waits_itself_is_one_of_the_held(rule):
    """Two photos of one part: a person found the defect on one, the other waits."""
    cfg, _, count = rule
    pair = [dict(item, photoHash="one part") for item in (waiting(cfg, 1), *caught(cfg, 2))]
    found = count(*pair, *caught(cfg, 3))
    assert (found["caught"], found["waitingForReview"]["heldCaught"]) == (0, 2)


def test_a_second_person_who_is_asked_is_no_reason_to_return(rule):
    cfg, db, count = rule
    item = decided(waiting(cfg, 1), "NG", LATER)
    db.execute("insert into mes.field_checks values(?,?,null)", (item["decisionId"], cfg["key"]))
    waits = count(item, *caught(cfg, 2))["waitingForReview"]
    assert waits["secondCheck"] and waits["returnedFor"] is None and waits["heldCaught"] == 1


@pytest.mark.parametrize("reasons, told", [
    (["changed_evidence", "opinions_differ"], "opinions_differ"), (["changed_evidence"], None), (["source_decision_changed"],
     "source_decision_changed"), ("legacy_history", "legacy_history"), (["low_confidence", 7], None), (None, None)])
def test_the_reason_is_one_that_an_inspected_photo_can_have(rule, reasons, told):
    cfg, _, count = rule
    assert count(dict(waiting(cfg, 1), reasons=reasons), *caught(cfg, 2))["waitingForReview"]["returnedFor"] == told


def test_what_is_only_supposed_says_the_same_as_the_written_record(rule):
    cfg, db, count = rule
    good = decided(candidate(cfg, 1), "OK", LATER)
    assert count(good, *caught(cfg, 2, 3))["caught"] == 2
    returned = dict(taken_back(cfg, 1), fieldAssignment=good["fieldAssignment"])
    others = {key: returned[key] for key in ("humanVerdict", "verdict", "reasons", "overrideHistory")}
    supposed = field_evidence.count_with(db, cfg["key"], {returned["decisionId"]: others})
    assert supposed["waitingForReview"]["returnedFor"] == "legacy_history" and supposed["waitingForReview"]["heldCaught"] == 2
    written = count(returned)
    assert (supposed["caught"], supposed["waitingForReview"]) == (written["caught"], written["waitingForReview"])


def test_a_start_adds_them_to_the_count_of_an_earlier_version(rule):
    cfg, db, count = rule
    count(taken_back(cfg, 1), *caught(cfg, 2))
    db.execute("update mes.field_summary set body=json_remove(body,'$.waitingForReview.returnedFor','$.waitingForReview.heldCaught')")
    assert "heldCaught" not in field_evidence.read(db, cfg["key"])["waitingForReview"]
    field_evidence.finish(db)
    assert field_evidence.read(db, cfg["key"])["waitingForReview"] == dict(
        runId="run", rowId=1, decisionId="p-000001", returnedFor="legacy_history", heldCaught=1)


@pytest.mark.parametrize("reason, told", [("source_decision_waiting", None), ("legacy_history", "legacy_history")])
def test_an_account_that_is_not_told_of_a_waiting_second_person_is_not_told_here(reason, told):
    waits = dict(runId="run", rowId=1, decisionId="p", returnedFor=reason, heldCaught=4, secondCheck=True)
    facts = dict(fieldEvidence=field_evidence.empty() | dict(waitingForReview=waits))
    shown = routes._evidence_view("m", facts, .05, tell_waiting=False)["fieldEvidence"]["waitingForReview"]
    assert shown == dict(runId="run", rowId=1, decisionId="p", returnedFor=told, heldCaught=4)
    assert routes._evidence_view("m", facts, .05)["fieldEvidence"]["waitingForReview"] == waits
