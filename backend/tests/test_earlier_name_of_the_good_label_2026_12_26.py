"""An earlier name of the good label never makes another label of today good (R349).

The good label 정상 was called FINE once, before any model knew it. Then a defect label gets the name Fine. A model that is
trained after that says "Fine" of a defect. Each case ends with the classes that count as good, the criterion and every door.
The stand-ins are those of ``test_names_of_deleted_labels_2026_12_25``."""
from collections import Counter
from pathlib import Path

from backend.tests.test_api_v2 import seen
import pytest

from backend.api.v2 import inspection, missed_evidence, model_manifests, store, verdict
from backend.engine.getitune_runtime import Classifier
from backend.tests.stored_answers import classified
from backend.tests.test_api_v2 import move_photos, photos
from backend.tests.test_names_of_deleted_labels_2026_12_25 import CRACK, DOORS, MODEL, evaluated_classifier, refused, site  # noqa: F401

OLD, SCRATCH, GOOD = "양품", "긁힘", "정상"
REJECTED = dict.fromkeys(DOORS, "NG")


def new_label(place, name):
    place.api.post(place.base + "/labels", json=dict(name=name)).raise_for_status()


def move(place, label, target):
    ids = [row["id"] for row in photos(place.api, place.project["id"])["items"] if row["label"] == label]
    move_photos(place.api, place.project["id"], ids, target).raise_for_status()


def choose(place, label=GOOD):
    """The manager chooses the good label, and says so again if misses are not settled."""
    answer = place.api.patch(place.base, headers=seen(place.api, place.base), json=dict(normalLabel=label))
    if answer.status_code == 409 and "unsettledMisses" in (answer.json().get("details") or {}):
        misses = answer.json()["details"]["unsettledMisses"]
        answer = place.api.patch(place.base, headers=seen(place.api, place.base), json=dict(normalLabel=label, unsettledMisses=misses))
    answer.raise_for_status()


def train(place, scratch, missed):
    """The model as a training of now leaves it: its classes are the labels of today. It took ``missed`` scratches for good."""
    project, state = place.project, store.read_state(place.project)
    classes, answers = [GOOD, scratch, CRACK], []
    for photo in sorted(state["photos"]):
        truth = state["photos"][photo]["label"]
        said = GOOD if truth == scratch and missed > 0 else truth
        missed -= truth == scratch
        answers.append((photo, truth, said))
    table = Counter((truth, said) for _, truth, said in answers)
    result = classified(classes, [[table[truth, said] for said in classes] for truth in classes])
    name = lambda photo: state["photos"][photo]["name"]  # noqa: E731
    for (photo, _, _), row in zip([row for row in answers if row[1] != row[2]], result["mistakes"]):
        row.update(photoId=photo, name=name(photo))
    result.update(usedForSelection=False, evaluatedAt="2026-12-26T00:00:00+00:00", predictionRows=[
        dict(photoId=photo, name=name(photo), truth=truth, prediction=said, confidence=.99) for photo, truth, said in answers])
    root = Path(project["models_dir"]) / MODEL
    evaluated_classifier(root, dict(classes=classes, passGate=dict(cutoff=.9, normalClass=GOOD)),
                         [(truth, said, .99) for _, truth, said in answers], result)
    with store.edit_job(project, MODEL) as entry:
        for key in ("frozenResults", "resultSummary", "passEvidence", "evaluations"):
            entry.pop(key, None)
        entry.update(evaluation=result, manifestDigest=model_manifests.freeze(project, store.read_state(project), {}))
    with store.transaction(project) as state:
        state["activeModelId"] = MODEL


@pytest.fixture
def named(site):  # noqa: F811
    """``build(way)``: the good photos are in 정상, and the scratches in the label that this returns."""
    def build(way, first="FINE"):
        place = site(OLD, SCRATCH, missed=0)
        if first:
            new_label(place, first)
            place.rename(first, GOOD).raise_for_status()
        else:
            new_label(place, GOOD)
        move(place, OLD, GOOD)
        if way == "new label":
            new_label(place, "Fine")
            move(place, SCRATCH, "Fine")
        elif way == "renamed":
            place.rename(SCRATCH, "Fine").raise_for_status()
        return place
    return build


def says(monkeypatch, name):
    monkeypatch.setattr(Classifier, "predict", lambda self, image: (name, .99))


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("missed", [0, 2])
@pytest.mark.parametrize("way, first", [("renamed", "FINE"), ("new label", "FINE"), ("renamed", None)],
                         ids=["renamed", "new label", "no first name"])
def test_a_label_of_today_is_not_good_by_an_earlier_name_of_the_good_label(named, monkeypatch, way, first, missed):
    place = named(way, first)
    choose(place)
    train(place, "Fine", missed)
    says(monkeypatch, "Fine")

    assert place.counted_good(GOOD, "Fine", "FINE", CRACK) == {GOOD}
    assert place.rule() == (("held", 2) if missed else ("stored_evaluation", 0))
    assert place.doors() == REJECTED


def test_the_name_is_refused_once_the_good_label_is_chosen(named):
    place = named(None)
    choose(place)

    refused(place.rename(SCRATCH, "Fine"))
    refused(place.api.post(place.base + "/labels", json=dict(name="Fine")))
    assert place.counted_good(GOOD, "FINE", SCRATCH) == {GOOD, "FINE"}  # Its own earlier name stays good.


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("after", ["stays", "is renamed", "is deleted"])
def test_a_project_that_an_earlier_version_left_like_that(named, monkeypatch, after):
    """The list of the good label has the name already, and its results were read as if Fine were good."""
    place = named("renamed")
    with store.transaction(place.project) as state:
        state.update(normal_label=GOOD, normal_aliases=["FINE"])
    train(place, "Fine", 2)
    says(monkeypatch, "Fine")
    if after != "stays":
        place.rename("Fine", "흠").raise_for_status()
    if after == "is deleted":
        place.settle(place.move_to_crack("흠")[:2])
        place.delete("흠")

    assert place.counted_good(GOOD, "Fine", CRACK) == {GOOD}
    if after == "is deleted":
        place.assert_changed("평가한 뒤 사진 10장의 이름표가 바뀌었습니다.")
    else:
        assert place.rule() == ("held", 2)
    assert place.doors() == REJECTED
    policy = inspection.freeze_policy(place.project, MODEL)["policyState"]  # It has no log of the names.
    assert verdict.project_normal_classes([GOOD, "Fine", CRACK], dict(policy, photos={})) == {GOOD}


def test_a_reading_under_the_wider_good_label_is_read_again(named):
    """Read while Fine counted as good, a scratch that was called 정상 is no miss. It is one now."""
    place = named("renamed")
    choose(place)
    train(place, "Fine", 2)
    wide = missed_evidence._encoded(["fine", GOOD])
    now = missed_evidence._good_names(store.read_state(place.project))

    assert now == missed_evidence._encoded([GOOD]) == missed_evidence._good_names(store.metadata(place.project)[0])
    assert not missed_evidence._covers(place.project, "digest|" + wide, now)
    assert missed_evidence._covers(place.project, "digest|" + wide, "")  # No good label: nothing to miss.
    assert len(missed_evidence.load(place.project, store.read_state(place.project)).unsettled()) == 2


def test_a_deleted_label_is_not_back_under_a_name_in_between(site):  # noqa: F811
    """양품, 정상, x, deleted. Only x is the name it was deleted under. A new 정상 is a new label, and what was called 양품
    does not count as good for it: the strict side."""
    place = site(OLD, SCRATCH, missed=0)
    place.rename(OLD, GOOD).raise_for_status()
    place.rename(GOOD, "x").raise_for_status()
    place.move_to_crack("x")
    place.api.patch(place.base, headers=seen(place.api, place.base), json=dict(normalLabel=SCRATCH)).raise_for_status()
    place.delete("x")
    new_label(place, GOOD)
    choose(place)

    assert place.counted_good(GOOD, OLD, SCRATCH, CRACK) == {GOOD}
