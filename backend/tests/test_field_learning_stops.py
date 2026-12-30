"""A pass becomes a label candidate or a frozen truth of the evaluation only while it reads pass, and a frozen pass is
worth what its record reads now.

``test_one_verdict_at_every_exit.py`` asks both for every state of a record. Here: a stop that begins between the first
question and the lock, a reject, which no stop concerns, and what the comparison and the designation make of a frozen
pass that is decided again."""
import json
import sqlite3
from types import SimpleNamespace

import pytest

from backend.api.v2 import carried, decision_records, drift_reference, field_learning, line_originals, model_manifests, pass_stops, project_removal, routes, store
from backend.tests import test_crosscheck_verdict as stand
from backend.tests.test_api_v2 import png
from backend.tests.test_crosscheck_verdict import goodbad, terminal, upload  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_line_originals import Line
from backend.tests.test_one_verdict_at_every_exit import (  # noqa: F401  (fixture: later_condition)
    PASS, REJECT, REVIEW, Case, _undo, as_on_screen, kept_truth, later_condition, passed_again, photo_example, photo_truth,
)
from backend.tests.test_operating_model import stand_in_weights
from backend.tests.test_record_recovery_2026_12_23 import damage_live, spoil
from backend.tests.test_team_server import team  # noqa: F401  (fixture)
from backend.tests.test_waiting_pass_outputs_2026_12_22 import percent

EXITS = {"candidates": photo_example, "holdout": photo_truth}


def ask(case, path, revision=1):
    body = dict(decisionId=case.id, decisionRevision=revision) if path == "candidates" else dict(
        decisionIds=[case.id], decisionRevisions={case.id: revision})
    return case.api.post(f"{case.base}/field/{path}", json=body)


def nothing_kept(project, photos):
    state = store.read_state(project)
    folder = store.v2_dir(project) / "field-holdout"
    return (len(state["photos"]) == photos and not state.get("fieldCandidates") and not state.get("fieldHoldout")
            and not (folder.is_dir() and list(folder.iterdir())))


def before_the_lock(monkeypatch, happen):
    """``happen`` after the record was read and accepted, and before the project's lock is taken."""
    looked_up, happened = field_learning._looked_up, []

    def then(*args, **kwargs):
        if not happened:
            happened.append(True)
            happen()
        return looked_up(*args, **kwargs)
    monkeypatch.setattr(field_learning, "_looked_up", then)
    return happened


@pytest.mark.parametrize("path", EXITS)
def test_a_stop_before_the_request_refuses_a_persons_pass(path, reviewers, monkeypatch):  # noqa: F811
    """The same picture was rejected in another inspection, and the person passed this photo again after it."""
    case = Case(reviewers, monkeypatch).by_person()
    passed_again(case)
    photos = len(store.read_state(case.project)["photos"])
    row, = case.api.get(case.run + "/photos").json()["items"]
    refused = ask(case, path, row["decisionRevision"])
    assert refused.status_code == 409 and refused.json()["code"] == "pass_stopped", refused.text
    assert "재검" in refused.json()["message"] and refused.json()["details"] == {"staleDecisionId": case.id}
    assert nothing_kept(case.project, photos)


@pytest.mark.parametrize("path", EXITS)
def test_a_stop_that_begins_before_the_lock_refuses_a_persons_pass(path, reviewers, monkeypatch, later_condition):  # noqa: F811
    case = Case(reviewers, monkeypatch).by_person()
    photos = len(store.read_state(case.project)["photos"])
    happened = before_the_lock(monkeypatch, later_condition)
    refused = ask(case, path)
    assert happened and refused.status_code == 409 and refused.json()["code"] == "pass_stopped", refused.text
    assert nothing_kept(case.project, photos)


@pytest.mark.parametrize("path", EXITS)
def test_a_reject_of_the_same_picture_before_the_lock_refuses_a_persons_pass(path, reviewers, monkeypatch):  # noqa: F811
    case = Case(reviewers, monkeypatch).by_person()
    again = upload(case.api, case.base, ["copy.png"])
    summary = terminal(case.api, again)
    photos = len(store.read_state(case.project)["photos"])
    happened = before_the_lock(monkeypatch, lambda: as_on_screen(
        case.other, SimpleNamespace(run=again, summary=summary), "NG"))
    refused = ask(case, path)
    # The photo may have been sent back to a person by then; its decision is another one then.
    assert happened and refused.status_code == 409, refused.text
    assert refused.json()["code"] in ("pass_stopped", "revision_conflict"), refused.text
    assert nothing_kept(case.project, photos)
    assert carried.idle(30)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("path", EXITS)
def test_a_stop_that_begins_before_the_lock_refuses_a_line_pass(path, team, monkeypatch, later_condition):  # noqa: F811
    line = Line(team, monkeypatch)
    case = SimpleNamespace(api=line.api, base=line.base, id=line.confirmed(png(1), "OK", partId="a")["decisionId"])
    photos = len(store.read_state(line.project)["photos"])
    happened = before_the_lock(monkeypatch, later_condition)
    refused = ask(case, path)
    assert happened and refused.status_code == 409 and refused.json()["code"] == "line_not_confirmed", refused.text
    assert nothing_kept(line.project, photos)


def test_a_frozen_pass_that_ends_later_stays_frozen_and_is_no_truth(reviewers, monkeypatch, later_condition):  # noqa: F811
    case = Case(reviewers, monkeypatch).by_person()
    assert (photo_truth(case), kept_truth(case)) == (PASS, PASS)
    frozen = store.read_state(case.project)["fieldHoldout"]
    model = store.read_state(case.project)["activeModelId"]
    compare = lambda: case.api.post(f"{case.base}/field/compare/{model}").json()["code"]  # noqa: E731
    assert compare() == "comparison_unavailable"   # one model alone; the frozen photos are in order
    conditions = pass_stops.CONDITIONS
    later_condition()
    assert kept_truth(case) == REVIEW and compare() == "invalid_holdout"
    monkeypatch.setattr(pass_stops, "CONDITIONS", conditions)
    assert kept_truth(case) == PASS and store.read_state(case.project)["fieldHoldout"] == frozen


@pytest.mark.parametrize("path", EXITS)
def test_a_second_check_turned_on_before_the_lock_refuses_one_persons_pass(path, reviewers, monkeypatch):  # noqa: F811
    case = Case(reviewers, monkeypatch).by_person()
    photos = len(store.read_state(case.project)["photos"])
    happened = before_the_lock(monkeypatch, lambda: percent(case.api, case.base, 100))
    refused = ask(case, path)
    assert happened and refused.status_code == 409 and refused.json()["code"] == "second_check_pending", refused.text
    assert nothing_kept(case.project, photos)


# ---------------------------------------------------------------- the worth of a frozen truth, and the comparison

def frozen_with_a_candidate(case, monkeypatch, *, word=PASS, used=True, **said):
    """The photo is frozen, and a model is trained after it. ``said``: what the operating model (``model``) and the new
    one (``candidate``) answer. Returns the list of the models that are asked."""
    def manifest(state):
        return model_manifests.freeze(case.project, state, {})

    with store.transaction(case.project) as state:
        state["jobs"]["model"]["manifestDigest"] = manifest(state)
    assert photo_truth(case) == word
    with store.transaction(case.project) as state:
        store.add_job(state, "candidate", "training", last_state="done", manifestDigest=manifest(state),
                      **(dict(usedFieldCandidates=True) if used else {}))
    stand_in_weights(case.project, "candidate")
    asked = []

    def predict(request, project, model, data, name, **kwargs):
        asked.append(model)
        return dict(verdict=said[model])
    monkeypatch.setattr(routes, "_predict", predict)
    return asked


def compare(case):
    return case.api.post(case.base + "/field/compare/candidate")


def decide(case, verdict):
    as_on_screen(case.api, case, verdict)


def test_a_frozen_pass_rejected_later_is_a_defect_every_model_has_to_catch(reviewers, monkeypatch):  # noqa: F811
    case = Case(reviewers, monkeypatch).by_person()
    asked = frozen_with_a_candidate(case, monkeypatch, model="NG", candidate="OK")
    frozen = store.read_state(case.project)["fieldHoldout"]
    first = compare(case).raise_for_status().json()
    assert first["items"][0]["truth"] == "OK" and first["correct"] == dict(model=0, candidate=1)
    assert (first["facts"]["candidate"]["defects"], first["changedSinceFreeze"]) == (0, 0)
    asked.clear()
    assert compare(case).json() == first and not asked   # nothing changed: the stored report

    decide(case, "NG")
    assert kept_truth(case) == REJECT
    second = compare(case).raise_for_status().json()
    assert sorted(asked) == ["candidate", "model"]       # made again, by both
    assert second["items"][0]["truth"] == "NG" and second["correct"] == dict(model=1, candidate=0)
    assert [second["facts"][model][key] for model in ("model", "candidate") for key in ("defects", "missed")] == [1, 0, 1, 1]
    assert second["changedSinceFreeze"] == 1

    decide(case, "OK")                                # passed again: a good part again
    assert kept_truth(case) == PASS and compare(case).raise_for_status().json() == first
    assert store.read_state(case.project)["fieldHoldout"] == frozen


def test_a_frozen_photo_decided_over_a_standing_decision_is_worth_the_new_one(reviewers, monkeypatch):  # noqa: F811
    """One request without an undo before it. The screen does not send it, another client may: the server takes it with the
    revision that stands and ``override``, and with nothing less."""
    case = Case(reviewers, monkeypatch).by_person()
    frozen_with_a_candidate(case, monkeypatch, model="NG", candidate="OK")
    frozen = store.read_state(case.project)["fieldHoldout"]
    first = compare(case).raise_for_status().json()

    def send(verdict, revision, **more):
        return stand.decide(case.api, case.run, case.summary, 1, verdict, revision, **more)

    def recorded():
        with decision_records.connection(store.v2_dir(case.project)) as db:
            body = json.loads(db.execute("select body from mes.decisions where id=?", (case.id,)).fetchone()[0])
        return body["verdict"], body["humanVerdict"], [(e["event"], e["decision"], e["revision"]) for e in body["overrideHistory"]]

    before = recorded()
    assert before == (PASS, "OK", [("decision", "OK", 1)])
    for refused, code in ((send("NG", 1), "already_decided"), (send("NG", 0, override=True), "revision_conflict")):
        assert refused.status_code == 409 and refused.json()["code"] == code, refused.text
    assert recorded() == before and kept_truth(case) == PASS

    answer = send("NG", 1, override=True)
    assert answer.status_code == 200, answer.text
    assert (answer.json()["decision"], answer.json()["decisionRevision"]) == ("NG", 2)
    assert recorded() == (REJECT, "NG", [("decision", "OK", 1), ("decision", "NG", 2)])
    assert kept_truth(case) == REJECT and not waiting(case.api, case)
    second = compare(case).raise_for_status().json()
    assert second["items"][0]["truth"] == "NG" and second["changedSinceFreeze"] == 1

    answer = send("OK", 2, override=True, visibleMs=600)
    assert answer.status_code == 200, answer.text
    assert recorded() == (PASS, "OK", [("decision", "OK", 1), ("decision", "NG", 2), ("decision", "OK", 3)])
    assert kept_truth(case) == PASS and compare(case).raise_for_status().json() == first
    assert store.read_state(case.project)["fieldHoldout"] == frozen


def test_a_frozen_pass_that_waits_holds_the_comparison_and_says_so(reviewers, monkeypatch):  # noqa: F811
    case = Case(reviewers, monkeypatch).by_person()
    frozen_with_a_candidate(case, monkeypatch, model="OK", candidate="OK")
    compare(case).raise_for_status()
    _undo(case.api, case, 1)   # the pass is taken back: the photo reads re-check
    assert kept_truth(case) == REVIEW
    waits, = waiting(case.api, case)
    assert (waits["decisionId"], waits["name"]) == (case.id, "part.png") and waits["openable"]
    assert f"{waits['run']}-{waits['photoId']}" == case.id and "사진 업로드 검사" in waits["inspection"]
    listed, = [row for row in case.api.get(case.base + "/decisions").json()["items"] if row["decisionId"] == case.id]
    assert waits["message"] in [detail["message"] for detail in listed["reasonDetails"]]   # as every list says it
    refused = compare(case)
    assert refused.status_code == 409 and refused.json()["code"] == "invalid_holdout"
    assert "평가 사진 1장이 결정을 기다리고 있어" in refused.json()["message"], refused.text
    assert "출처" not in refused.json()["message"]


def test_a_reject_that_only_the_model_gave_is_no_truth(reviewers, monkeypatch):  # noqa: F811
    """A person passed what the model rejected, and takes that back: the record reads the reject of the model again."""
    case = Case(reviewers, monkeypatch).automatic(lambda name: dict(prediction="NG", confidence=.99, verdict="NG"))
    decide(case, "OK")
    assert (photo_truth(case), kept_truth(case)) == (PASS, PASS)
    case.api.delete(case.run + "/photos/1/decision", params=dict(
        revision=1, policyRevision=case.summary["policyRevision"])).raise_for_status()
    listed, = [row for row in case.api.get(case.base + "/decisions").json()["items"] if row["decisionId"] == case.id]
    assert (listed["verdict"], listed["humanVerdict"]) == (REJECT, None)
    assert kept_truth(case) == REVIEW
    assert [row["reason"] for row in waiting(case.api, case)] == ["model_reject"]


def waiting(api, case):
    """The frozen photos that wait, as the screen of the comparison names them."""
    return api.get(case.base + "/field").raise_for_status().json()["holdout"]["waiting"]


def test_a_second_person_is_not_told_that_a_first_opinion_waits(reviewers, monkeypatch):  # noqa: F811
    case = Case(reviewers, monkeypatch).by_person()
    assert (photo_truth(case), kept_truth(case)) == (PASS, PASS) and not waiting(case.api, case)
    percent(case.api, case.base, 100)
    assert [row["reason"] for row in waiting(case.api, case)] == ["second_check_pending"]
    hidden, = waiting(case.other, case)
    assert hidden["reason"] == "waits" and hidden["decisionId"] == case.id and "한 사람" not in hidden["message"]


@pytest.mark.usefixtures("opened_release")
def test_a_record_that_cannot_be_read_waits_by_name_and_the_others_answer(team, monkeypatch):  # noqa: F811
    line = Line(team, monkeypatch)
    good, bad, third = (line.confirmed(png(n), word, partId=str(n)) for n, word in ((1, "OK"), (2, "NG"), (3, "NG")))
    case = SimpleNamespace(api=line.api, base=line.base, id=good["decisionId"])
    line.field("holdout", decisionIds=[good["decisionId"], bad["decisionId"]],
               decisionRevisions={good["decisionId"]: 1, bad["decisionId"]: 1}).raise_for_status()
    damage_live(line.project, good["decisionId"])
    kept = line.api.get(line.base + "/field").raise_for_status().json()["holdout"]
    assert (kept["byDecision"], kept["unverified"]) == ({"NG": 1}, 1)
    waits, = kept["waiting"]
    assert (waits["decisionId"], waits["reason"], waits["openable"], waits["run"]) == (case.id, "record_missing", False, None)
    listed = line.api.get(line.base + "/field/line-photos").raise_for_status().json()["items"]
    assert {row["decision"]["decisionId"] for row in listed} == {bad["decisionId"], third["decisionId"]}
    # It may name the very part of another photo: nothing becomes an example while that cannot be known.
    refused = line.field("candidates", decisionId=third["decisionId"], decisionRevision=1)
    assert refused.status_code == 409 and refused.json()["code"] == "record_damaged", refused.text
    assert refused.json()["details"] == {"staleDecisionId": case.id} and case.id in refused.json()["message"]
    assert line.field("candidates", decisionId=case.id, decisionRevision=1).json()["code"] == "record_damaged"


def same_photo_twice(line):
    """One file, sent for two parts and decided for both, and the index of the kept photos knows both records."""
    first, second = (line.confirmed(png(1), "NG", partId=part) for part in ("a", "b"))
    assert line_originals.drain()
    line_originals.sweep(line.project)
    return first["decisionId"], second["decisionId"]


@pytest.mark.usefixtures("opened_release")
def test_a_record_whose_text_is_no_utf8_stops_no_list_of_line_photos(team, monkeypatch):  # noqa: F811
    """The index names it beside the other record of the same photo, and the ledger is read on a connection of its own."""
    line = Line(team, monkeypatch)
    first, second = same_photo_twice(line)
    for index in ("index", "whole ledger"):
        listed = line.api.get(line.base + "/field/line-photos").raise_for_status().json()["items"]
        assert {row["decision"]["decisionId"] for row in listed} == {first, second}
        if index == "whole ledger":
            with line_originals._index(store.v2_dir(line.project)) as db:
                db.execute("delete from facts")
        sound = spoiled(line.project, second)
        listed = line.api.get(line.base + "/field/line-photos").raise_for_status().json()["items"]
        assert [row["decision"]["decisionId"] for row in listed] == [first] and listed[0]["originalAvailable"], index
        assert line.api.get(f"{line.base}/line-originals/{first}").raise_for_status().json()["state"] == "kept"
        with sqlite3.connect(store.v2_dir(line.project) / decision_records.FILE) as db:
            db.execute("update decisions set body=? where id=?", (sound, second))
        assert carried.idle(30)


def spoiled(project, identifier):
    with sqlite3.connect(store.v2_dir(project) / decision_records.FILE) as db:
        sound, = db.execute("select body from decisions where id=?", (identifier,)).fetchone()
    spoil(project, identifier)
    return sound


@pytest.mark.usefixtures("opened_release")
def test_a_record_whose_part_nobody_can_interpret_is_no_photo_without_a_part(team, monkeypatch):  # noqa: F811
    line = Line(team, monkeypatch)
    first, second = same_photo_twice(line)
    with decision_records.connection(store.v2_dir(line.project)) as db:
        db.execute("""update mes.decisions set body=json_set(json_remove(body,'$.partId'),'$.fieldAssignment','odd')
                      where id=?""", (second,))
    listed = line.api.get(line.base + "/field/line-photos").raise_for_status().json()["items"]
    assert {row["decision"]["decisionId"] for row in listed} == {first, second}
    for path, body in (("candidates", dict(decisionId=first, decisionRevision=1)),
                       ("holdout", dict(decisionIds=[first], decisionRevisions={first: 1}))):
        refused = line.field(path, **body)
        assert refused.status_code == 409 and refused.json()["code"] == "record_damaged", refused.text
        assert refused.json()["details"] == {"staleDecisionId": second}


@pytest.mark.usefixtures("opened_release")
def test_a_record_that_is_damaged_before_the_lock_is_no_example(team, monkeypatch):  # noqa: F811
    line = Line(team, monkeypatch)
    did = line.confirmed(png(1), "NG", partId="a")["decisionId"]
    happened = before_the_lock(monkeypatch, lambda: None)
    require = field_learning._require_unchanged

    def damaged_first(*args):
        damage_live(line.project, did)
        return require(*args)
    monkeypatch.setattr(field_learning, "_require_unchanged", damaged_first)
    refused = line.field("candidates", decisionId=did, decisionRevision=1)
    assert happened and refused.status_code == 409 and refused.json()["code"] == "record_damaged", refused.text
    assert not store.read_state(line.project).get("fieldCandidates")


def say(api, case, verdict):
    """A person's word on a photo that waits for one, over what was said of it before."""
    row, = api.get(case.run + "/photos").raise_for_status().json()["items"]
    stand.decide(api, case.run, case.summary, 1, verdict, row["decisionRevision"], override=row["decisionRevision"] > 0,
                 visibleMs=700).raise_for_status()


@pytest.mark.parametrize("path", EXITS)
def test_a_pass_of_a_picture_rejected_in_a_deleted_inspection_is_no_example(path, reviewers, monkeypatch):  # noqa: F811
    case = Case(reviewers, monkeypatch)
    first = upload(case.api, case.base, ["first.png"])
    say(case.other, SimpleNamespace(run=first, summary=terminal(case.api, first)), "NG")
    case.api.post(first + "/archive", json={}).raise_for_status()
    case.api.delete(first).raise_for_status()
    case.by_person()
    assert carried.idle(30) and EXITS[path](case) == REVIEW
    assert not store.read_state(case.project).get("fieldHoldout")
    say(case.other, case, "OK")
    assert carried.idle(30) and EXITS[path](case) == PASS


def test_a_reject_of_a_deleted_inspection_goes_on_holding_a_frozen_pass(reviewers, monkeypatch):  # noqa: F811
    """The rule J2-1 at the exits of this module: until the person who gave the reject decides the picture again."""
    case = Case(reviewers, monkeypatch).by_person()
    assert (photo_truth(case), kept_truth(case)) == (PASS, PASS)
    model = store.read_state(case.project)["activeModelId"]
    again = upload(case.api, case.base, ["copy.png"])
    summary = terminal(case.api, again)
    say(case.other, SimpleNamespace(run=again, summary=summary), "NG")
    assert carried.idle(30) and kept_truth(case) == REVIEW
    case.api.post(again + "/archive", json={}).raise_for_status()
    case.api.delete(again).raise_for_status()

    def asked(why):
        assert carried.idle(30) and kept_truth(case) == REVIEW
        waits, = waiting(case.api, case)
        assert waits["openable"] and waits["message"].startswith(why), waits
        assert case.api.post(f"{case.base}/field/compare/{model}").json()["code"] == "invalid_holdout"

    asked("같은 사진에 사람이 내린 판정이 서로 달라")   # why it was sent back, while that inspection was there
    say(case.api, case, "OK")                       # somebody else's pass does not end it
    asked("기록이 바뀐 검사나 삭제한 검사에서 사람이 같은 사진을 불합격으로 판정했습니다.")
    say(case.other, case, "OK")
    assert carried.idle(30) and kept_truth(case) == PASS and not waiting(case.api, case)


@pytest.mark.parametrize("path", EXITS)
@pytest.mark.parametrize("held", (False, True), ids=("check off", "check on"))
def test_a_pass_with_a_history_nobody_can_read_is_no_example(held, path, reviewers, monkeypatch):  # noqa: F811
    case = Case(reviewers, monkeypatch).by_person()
    if held:
        percent(case.api, case.base, 100)
    with decision_records.connection(store.v2_dir(case.project)) as db:
        db.execute("update mes.decisions set body=json_insert(body,'$.overrideHistory[#]','unreadable') where id=?", (case.id,))
    refused = ask(case, path)
    assert refused.status_code == 409 and refused.json()["code"] == "pass_stopped", refused.text
    assert not store.read_state(case.project).get("fieldHoldout")


def unsigned(project, identifier):
    """The number of the entry that says good is no number any more: the record says pass and does not support it."""
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("update mes.decisions set body=json_set(body,'$.overrideHistory[0].revision','1') where id=?", (identifier,))


@pytest.mark.parametrize("held", (False, True), ids=("check off", "check on"))
def test_a_frozen_pass_that_its_record_supports_no_longer_is_no_truth(held, reviewers, monkeypatch):  # noqa: F811
    case = Case(reviewers, monkeypatch).by_person()
    assert (photo_truth(case), kept_truth(case)) == (PASS, PASS)
    if held:
        percent(case.api, case.base, 100)
    unsigned(case.project, case.id)
    assert kept_truth(case) == REVIEW


@pytest.mark.usefixtures("opened_release")
def test_a_line_pass_that_its_record_does_not_support_is_not_listed_as_decided(team, monkeypatch):  # noqa: F811
    line = Line(team, monkeypatch)
    first, second = (line.confirmed(png(number), "OK", partId=part)["decisionId"] for number, part in ((1, "a"), (2, "b")))
    listed = lambda: [row["decision"]["decisionId"] for row in line.api.get(  # noqa: E731
        line.base + "/field/line-photos").raise_for_status().json()["items"]]
    line.field("holdout", decisionIds=[first], decisionRevisions={first: 1}).raise_for_status()
    unverified = lambda: field_learning.holdout_summary(line.project, store.read_state(line.project))["unverified"]  # noqa: E731
    assert listed() == [second, first] and unverified() == 0
    for identifier in (first, second):
        unsigned(line.project, identifier)
    assert listed() == [] and unverified() == 1
    assert {item["id"] for item in line.queue()} == {f"line/{first}", f"line/{second}"}   # somebody is asked instead
    refused = line.field("candidates", decisionId=second, decisionRevision=1)
    assert refused.status_code == 409 and refused.json()["code"] == "line_not_confirmed", refused.text
    assert line.api.get(line.base + "/field/line-photos", params=dict(after=second)).status_code == 422


def test_what_its_record_does_not_support_waits_for_a_decision_and_not_for_a_second_person(reviewers, monkeypatch):  # noqa: F811
    """The numbers a person sees before a project is deleted."""
    case = Case(reviewers, monkeypatch).by_person()
    percent(case.api, case.base, 100)
    work = lambda: [project_removal.preview(case.project).counts()[key] for key in ("secondChecks", "undecided")]  # noqa: E731
    waiting, undecided = work()
    assert waiting == 1
    unsigned(case.project, case.id)
    assert work() == [0, undecided + 1]


def test_an_inspection_with_a_frozen_photo_is_not_deleted(reviewers, monkeypatch):  # noqa: F811
    case = Case(reviewers, monkeypatch).by_person()
    free = upload(case.api, case.base, ["free.png"])
    terminal(case.api, free)
    assert photo_truth(case) == PASS
    for run in (case.run, free):
        case.api.post(run + "/archive").raise_for_status()
    refused = case.api.delete(case.run)
    assert refused.status_code == 409 and refused.json()["code"] == "inspection_in_holdout", refused.text
    assert refused.json()["details"] == {"count": 1} and "사진 1장이 고정 평가에 있어" in refused.json()["message"]
    assert case.api.get(case.run + "/archive").json()["deletedAt"] is None
    decide(case, "NG")                                   # the way out stays open
    assert kept_truth(case) == REJECT
    case.api.delete(free).raise_for_status()


def test_a_frozen_photo_whose_inspection_an_earlier_version_deleted_is_named(reviewers, monkeypatch):  # noqa: F811
    case = Case(reviewers, monkeypatch).by_person()
    assert photo_truth(case) == PASS
    _undo(case.api, case, 1)
    with store.transaction(case.project) as state:
        state.setdefault("archivedInspections", {})[case.id.rpartition("-")[0]] = dict(
            at="2026-12-01T00:00:00+00:00", deletedAt="2026-12-01T00:00:00+00:00", modelId="model")
    waits, = waiting(case.api, case)
    assert (waits["reason"], waits["openable"]) == ("inspection_deleted", False)


def test_a_frozen_reject_that_is_passed_later_stays_a_defect(reviewers, monkeypatch):  # noqa: F811
    case = Case(reviewers, monkeypatch)
    case.run = upload(case.api, case.base, ["part.png"])
    case.summary = terminal(case.api, case.run)
    decide(case, "NG")
    frozen_with_a_candidate(case, monkeypatch, model="OK", candidate="NG")
    first = compare(case).raise_for_status().json()
    decide(case, "OK")
    kept = case.api.get(case.base + "/field").json()["holdout"]
    assert (kept["byDecision"], kept["unverified"], kept["changedSinceFreeze"]) == ({"NG": 1}, 0, 0)
    assert first["items"][0]["truth"] == "NG" and compare(case).raise_for_status().json() == first


def test_a_reject_during_the_comparison_leaves_no_report(reviewers, monkeypatch):  # noqa: F811
    case = Case(reviewers, monkeypatch).by_person()
    asked = frozen_with_a_candidate(case, monkeypatch, model="OK", candidate="OK")
    predict = routes._predict

    def then_reject(*args, **kwargs):
        if not asked:
            decide(case, "NG")
        return predict(*args, **kwargs)
    monkeypatch.setattr(routes, "_predict", then_reject)
    refused = compare(case)
    assert refused.status_code == 409 and refused.json()["code"] == "holdout_changed", refused.text
    assert not store.read_state(case.project).get("fieldComparisons")
    assert compare(case).raise_for_status().json()["items"][0]["truth"] == "NG"


@pytest.mark.usefixtures("opened_release")
def test_a_frozen_line_pass_is_worth_what_its_record_reads_now(team, monkeypatch):  # noqa: F811
    line = Line(team, monkeypatch)
    item = line.confirmed(png(1), "OK", partId="a")
    case = SimpleNamespace(api=line.api, base=line.base, id=item["decisionId"])
    ask(case, "holdout").raise_for_status()
    assert kept_truth(case) == PASS
    line.decide(item, "NG", 1).raise_for_status()
    assert kept_truth(case) == REJECT
    line.decide(item, None, 2).raise_for_status()        # the reject taken back: no pass by an undo
    assert kept_truth(case) == REVIEW
    waits, = waiting(case.api, case)
    assert (waits["decisionId"], waits["name"], waits["run"], waits["openable"]) == (case.id, "part.png", None, True)
    line.decide(item, "OK", 3).raise_for_status()
    assert kept_truth(case) == PASS


def preview(case):
    return case.api.get(case.base + "/models/candidate/designation-preview").raise_for_status().json()


def designate(case):
    return case.api.put(case.base + "/models/candidate/active", json=dict(reason="현장 비교 확인"))


@pytest.mark.parametrize("used", (True, False), ids=("trained with field candidates", "trained without"))
def test_a_report_with_other_truths_designates_no_model(used, reviewers, monkeypatch):  # noqa: F811
    case = Case(reviewers, monkeypatch).by_person()
    frozen_with_a_candidate(case, monkeypatch, used=used, model="NG", candidate="OK")
    compare(case).raise_for_status()
    before = preview(case)
    assert before["candidateField"]["missed"] is None and not before["fieldComparisonRequired"]
    decide(case, "NG")
    stale = preview(case)
    assert stale["candidateField"] is None and stale["fieldComparisonRequired"]
    refused = designate(case)
    assert refused.status_code == 409 and refused.json()["code"] == "field_comparison_required", refused.text
    compare(case).raise_for_status()
    now = preview(case)
    assert now["candidateField"]["missed"] == 1 and not now["fieldComparisonRequired"]
    assert now["warning"] == "missed_defects" and now["reasonRequired"]
    entry = designate(case).raise_for_status().json()["entry"]
    assert entry["candidateField"] == now["candidateField"]


def test_a_reject_between_the_preview_and_the_designation_is_seen(reviewers, monkeypatch):  # noqa: F811
    case = Case(reviewers, monkeypatch).by_person()
    frozen_with_a_candidate(case, monkeypatch, model="OK", candidate="OK")
    compare(case).raise_for_status()
    build = drift_reference.build

    def then_reject(*args, **kwargs):   # after the preview was read, before the project's lock is taken
        decide(case, "NG")
        return build(*args, **kwargs)
    monkeypatch.setattr(drift_reference, "build", then_reject)
    refused = designate(case)
    assert refused.status_code == 409 and refused.json()["code"] == "field_comparison_required", refused.text
    assert store.read_state(case.project)["activeModelId"] == "model"


def test_figures_that_came_after_the_preview_are_not_designated_unseen(reviewers, monkeypatch):  # noqa: F811
    """The photo is rejected and the comparison made again while the evaluation of the model is read: the new report
    stands, but the person saw the old one, and was asked for no reason."""
    case = Case(reviewers, monkeypatch).by_person()
    frozen_with_a_candidate(case, monkeypatch, model="OK", candidate="OK")
    compare(case).raise_for_status()
    build = drift_reference.build

    def then_again(*args, **kwargs):
        decide(case, "NG")
        compare(case).raise_for_status()
        return build(*args, **kwargs)
    with monkeypatch.context() as during:
        during.setattr(drift_reference, "build", then_again)
        refused = designate(case)
    assert refused.status_code == 409 and refused.json()["code"] == "field_comparison_required", refused.text
    assert store.read_state(case.project)["activeModelId"] == "model"
    assert preview(case)["candidateField"]["missed"] == 1
    assert designate(case).raise_for_status().json()["entry"]["candidateField"]["missed"] == 1


@pytest.mark.parametrize("path", EXITS)
def test_a_reject_needs_no_stop(path, reviewers, monkeypatch, later_condition):  # noqa: F811
    case = Case(reviewers, monkeypatch)
    case.run = upload(case.api, case.base, ["part.png"])
    stand.decide(case.api, case.run, terminal(case.api, case.run), 1, "NG", 0).raise_for_status()
    asked = later_condition()
    answer = ask(case, path)
    assert answer.is_success, answer.text
    if path == "candidates":
        assert answer.json()["proposedLabel"] == "NG"
    else:
        kept = case.api.get(case.base + "/field").json()["holdout"]
        assert (kept["byDecision"], kept["unverified"]) == ({"NG": 1}, 0)
    assert not asked
