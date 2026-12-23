"""A pass becomes a label candidate or a frozen truth of the evaluation only while it reads pass, and a frozen pass is
worth what its record reads now.

``test_one_verdict_at_every_exit.py`` asks both for every state of a record. Here: a stop that begins between the first
question and the lock, a reject, which no stop concerns, and what the comparison and the designation make of a frozen
pass that is decided again."""
from types import SimpleNamespace

import pytest

from backend.api.v2 import carried, drift_reference, field_learning, model_manifests, pass_stops, routes, store
from backend.tests import test_crosscheck_verdict as stand
from backend.tests.test_api_v2 import png
from backend.tests.test_crosscheck_verdict import goodbad, terminal, upload  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_line_originals import Line
from backend.tests.test_one_verdict_at_every_exit import (  # noqa: F401  (fixture: later_condition)
    PASS, REJECT, REVIEW, Case, kept_truth, later_condition, passed_again, photo_example, photo_truth, undone,
)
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
    row, = case.api.get(again + "/photos").json()["items"]
    photos = len(store.read_state(case.project)["photos"])
    happened = before_the_lock(monkeypatch, lambda: stand.decide(
        case.other, again, summary, 1, "NG", row["decisionRevision"], override=True).raise_for_status())
    refused = ask(case, path)
    # The photo may have been sent back to a person by then; its decision is another one then.
    assert happened and refused.status_code == 409, refused.text
    assert refused.json()["code"] in ("pass_stopped", "revision_conflict"), refused.text
    assert nothing_kept(case.project, photos)
    assert carried.idle(30)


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
    asked = []

    def predict(request, project, model, data, name, **kwargs):
        asked.append(model)
        return dict(verdict=said[model])
    monkeypatch.setattr(routes, "_predict", predict)
    return asked


def compare(case):
    return case.api.post(case.base + "/field/compare/candidate")


def decide(case, verdict, revision, person=None):
    more = dict(visibleMs=600) if verdict == "OK" else {}
    stand.decide(person or case.api, case.run, case.summary, 1, verdict, revision, override=True, **more).raise_for_status()


def test_a_frozen_pass_rejected_later_is_a_defect_every_model_has_to_catch(reviewers, monkeypatch):  # noqa: F811
    case = Case(reviewers, monkeypatch).by_person()
    asked = frozen_with_a_candidate(case, monkeypatch, model="NG", candidate="OK")
    frozen = store.read_state(case.project)["fieldHoldout"]
    first = compare(case).raise_for_status().json()
    assert first["items"][0]["truth"] == "OK" and first["correct"] == dict(model=0, candidate=1)
    assert (first["facts"]["candidate"]["defects"], first["changedSinceFreeze"]) == (0, 0)
    asked.clear()
    assert compare(case).json() == first and not asked   # nothing changed: the stored report

    decide(case, "NG", 1)
    assert kept_truth(case) == REJECT
    second = compare(case).raise_for_status().json()
    assert sorted(asked) == ["candidate", "model"]       # made again, by both
    assert second["items"][0]["truth"] == "NG" and second["correct"] == dict(model=1, candidate=0)
    assert [second["facts"][model][key] for model in ("model", "candidate") for key in ("defects", "missed")] == [1, 0, 1, 1]
    assert second["changedSinceFreeze"] == 1

    decide(case, "OK", 2)                                # passed again: a good part again
    assert kept_truth(case) == PASS and compare(case).raise_for_status().json() == first
    assert store.read_state(case.project)["fieldHoldout"] == frozen


def test_a_frozen_pass_that_waits_holds_the_comparison_and_says_so(reviewers, monkeypatch):  # noqa: F811
    case = Case(reviewers, monkeypatch).by_person()
    frozen_with_a_candidate(case, monkeypatch, model="OK", candidate="OK")
    compare(case).raise_for_status()
    undone(case)   # a reject taken back brings no pass back: the photo reads re-check
    assert kept_truth(case) == REVIEW
    refused = compare(case)
    assert refused.status_code == 409 and refused.json()["code"] == "invalid_holdout"
    assert "평가 사진 1장이 결정을 기다리고 있어" in refused.json()["message"], refused.text
    assert "출처" not in refused.json()["message"]


def test_a_reject_that_only_the_model_gave_is_no_truth(reviewers, monkeypatch):  # noqa: F811
    """A person passed what the model rejected, and takes that back: the record reads the reject of the model again."""
    case = Case(reviewers, monkeypatch).automatic(lambda name: dict(prediction="NG", confidence=.99, verdict="NG"))
    decide(case, "OK", 0)
    assert (photo_truth(case), kept_truth(case)) == (PASS, PASS)
    case.api.delete(case.run + "/photos/1/decision", params=dict(
        revision=1, policyRevision=case.summary["policyRevision"])).raise_for_status()
    listed, = [row for row in case.api.get(case.base + "/decisions").json()["items"] if row["decisionId"] == case.id]
    assert (listed["verdict"], listed["humanVerdict"]) == (REJECT, None)
    assert kept_truth(case) == REVIEW


def test_a_frozen_reject_that_is_passed_later_stays_a_defect(reviewers, monkeypatch):  # noqa: F811
    case = Case(reviewers, monkeypatch)
    case.run = upload(case.api, case.base, ["part.png"])
    case.summary = terminal(case.api, case.run)
    decide(case, "NG", 0)
    frozen_with_a_candidate(case, monkeypatch, model="OK", candidate="NG")
    first = compare(case).raise_for_status().json()
    decide(case, "OK", 1)
    kept = case.api.get(case.base + "/field").json()["holdout"]
    assert (kept["byDecision"], kept["unverified"], kept["changedSinceFreeze"]) == ({"NG": 1}, 0, 0)
    assert first["items"][0]["truth"] == "NG" and compare(case).raise_for_status().json() == first


def test_a_reject_during_the_comparison_leaves_no_report(reviewers, monkeypatch):  # noqa: F811
    case = Case(reviewers, monkeypatch).by_person()
    asked = frozen_with_a_candidate(case, monkeypatch, model="OK", candidate="OK")
    predict = routes._predict

    def then_reject(*args, **kwargs):
        if not asked:
            decide(case, "NG", 1)
        return predict(*args, **kwargs)
    monkeypatch.setattr(routes, "_predict", then_reject)
    refused = compare(case)
    assert refused.status_code == 409 and refused.json()["code"] == "holdout_changed", refused.text
    assert not store.read_state(case.project).get("fieldComparisons")
    assert compare(case).raise_for_status().json()["items"][0]["truth"] == "NG"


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
    decide(case, "NG", 1)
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
        decide(case, "NG", 1)
        return build(*args, **kwargs)
    monkeypatch.setattr(drift_reference, "build", then_reject)
    refused = designate(case)
    assert refused.status_code == 409 and refused.json()["code"] == "field_comparison_required", refused.text
    assert store.read_state(case.project)["activeModelId"] == "model"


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
