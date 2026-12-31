"""Do two names of a label mean the same? Every place that compares labels for a verdict gives the one answer of
``label_names.meaning`` (R571, R572).

The rule of the product: a name is stored without the blanks around it (``store.clean_label``), and blanks inside it count.
Names that differ in their Unicode form or in upper and lower case only are one name, unless the project has both as labels, or
had both: then only the one that was named as the good label is good (``verdict.project_normal_classes``)."""
import unicodedata

import pytest

from backend.api.v2 import (classification_gate, evidence_units, inspection_region, label_names, later_results, missed_evidence,
                            model_manifests, store, training_options, verdict)

COMPOSED, OTHER = "정상", "균열"
DECOMPOSED = unicodedata.normalize("NFD", COMPOSED)

# (the good label, the other name, the other name is a label of the project too, both mean the same)
NAMES = {
    "two spellings of the letters, both labels": (COMPOSED, DECOMPOSED, True, False),
    "the decomposed one is good, both labels": (DECOMPOSED, COMPOSED, True, False),
    "another spelling of the only label": (COMPOSED, DECOMPOSED, False, True),
    "capitals, both labels": ("Good", "good", True, False),
    "capitals of the only label": ("Good", "good", False, True),
    "a blank inside, both labels": (COMPOSED, "정 상", True, False),
    "a blank inside": (COMPOSED, "정 상", False, False),
    "blanks around it": (COMPOSED, store.clean_label(f" {COMPOSED} "), False, True),
}


def _state(good, other, listed):
    labels = [good, OTHER, *([other] if listed else [])]
    return dict(labels=labels, photoLabels=labels, normal_label=good, normal_aliases=[], explicit_roles=True, labelRenames=[],
                photos={f"p{n}": dict(label=name, sha256=str(n)) for n, name in enumerate(labels)})


def _changed_input(state, good, other):
    others = label_names.apart(state)
    return model_manifests.truth(dict(label=good), others=others) == model_manifests.truth(dict(label=other), others=others)


def _measured_input(state, good, other):
    one, two = (model_manifests._compared_rows({"p": dict(label=name, sha256="1")}, others=label_names.apart(state)) for name in (good, other))
    return one == two


def _defect_of_the_training(state, good, other):
    return not evidence_units._defect("classification", dict(label=other), evidence_units._good("classification", state))


def _good_answer_of_a_model(state, good, other):
    return inspection_region.evaluation_answers("classification", state).called_good(other)


def _later_result(state, good, other):
    today = later_results._Today(dict(task="classification"), state)
    return today._called_good(dict(prediction=other))


def _class_of_a_mistake(state, good, other):
    return not training_options.classification_comparison(state)[1](other, good)


def _learned(state, good, other):
    """A model that knows the one name knows the other, too. The name of a photo is a label of the project, listed or not, so
    a mere spelling can only be the one that the model learned."""
    if label_names.meaning(good) == label_names.meaning(other) and other not in state["labels"]:
        return not classification_gate.unlearned_defect(dict(state, photos={}, photoLabels=[good]), [other, OTHER])
    return not classification_gate.unlearned_defect(dict(state, photos={}, photoLabels=[other]), [good, OTHER])


def _shows_the_recorded_defect(state, good, other):
    """A miss of the time when ``good`` was good. The photo has the other name now."""
    record = missed_evidence.Record()
    record.add(dict(kind="missed", truth=None, photo="p", sha256="1", body=dict(good=[good], truthAt=1.), at=1.))
    return not missed_evidence.shows_defect(dict(task="classification"), state, record, dict(label=other))


PLACES = (_changed_input, _measured_input, _defect_of_the_training, _good_answer_of_a_model, _later_result, _class_of_a_mistake,
          _learned, _shows_the_recorded_defect)


@pytest.mark.parametrize("place", PLACES, ids=lambda place: place.__name__)
@pytest.mark.parametrize("names", NAMES.values(), ids=NAMES)
def test_every_place_gives_the_same_answer(place, names):
    good, other, listed, same = names
    assert place(_state(good, other, listed), good, other) is same


@pytest.mark.parametrize("names", NAMES.values(), ids=NAMES)
def test_it_is_the_answer_of_the_verdict_where_the_name_is_a_label(names):
    good, other, listed, same = names
    state = _state(good, other, listed)
    if listed:
        assert (other in verdict.project_normal_classes([good, other], state)) is same
    others = label_names.apart(state)
    assert (label_names.meaning(good, others) == label_names.meaning(other, others)) is same


def test_a_label_that_was_deleted_stays_another_one():
    state = dict(_state(COMPOSED, DECOMPOSED, False), labelRenames=[[DECOMPOSED, None]])
    assert label_names.apart(state) == {DECOMPOSED}


@pytest.mark.parametrize("good, other", [(COMPOSED, DECOMPOSED), ("Good", "good")])
def test_the_good_role_goes_to_the_label_that_only_looks_like_it(good, other):
    """An evaluation of the time before is one of another good label."""
    before = _state(good, other, True)
    answers = inspection_region.evaluation_answers("classification", before)
    after = dict(before, normal_label=other)
    assert not inspection_region._normal_changed(before, answers)
    assert inspection_region._normal_changed(after, answers)


def test_a_project_without_a_good_label_knows_no_such_name():
    state = dict(_state(COMPOSED, DECOMPOSED, True), normal_label=None)
    assert not label_names.apart(state) and not label_names.apart(dict(state, explicit_roles=False))
