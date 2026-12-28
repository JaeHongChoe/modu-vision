"""Every missed defect that is known of a model asks for a written reason when the model is put into operation (R193).

The dialog of the designation shows a miss from several records: the stored validation and test results, a comparison on
line photos, the training record and the newest evaluation under today's labels and the present region. The server asks for
a reason for each of them, from one place (``designation.known_misses``), and a reason has at least two readable characters.
"""
import re
from types import UnionType
from typing import Annotated, Union, get_args, get_origin

from pydantic import BaseModel
import pytest

from backend.api.v2 import designation, routes, store
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_evaluation_orientation_2026_12_22 import model_from_before, prepared, started  # noqa: F401
from backend.tests.test_v2_evaluation_charts import MODEL, seeded  # noqa: F401


@pytest.fixture
def candidate(prepared, monkeypatch):  # noqa: F811
    """A model that is not in operation yet. Its stored evaluation has no miss."""
    api, project, base = prepared
    model_from_before(project)
    with store.transaction(project) as state:
        state.pop("activeModelId")
        state["designationHistory"] = []
    started(project)
    return api, project, f"{base}/models/{MODEL}"


def evaluated_again(api, project, path, monkeypatch, missed=2):
    """``missed`` test photos were called good at training. A person labels them as defects now and evaluates again."""
    with store.transaction(project) as state:
        good = [photo for photo in state["photos"].values() if photo["split"] == "test" and photo["label"] == "OK"]
        for photo in good[:missed]:
            photo["label"] = "NG"
    truth = {photo["name"]: photo["label"] for photo in store.read_state(project)["photos"].values()}
    called_good = {photo["name"] for photo in good}

    def predict(request, project, model, data, name, **kwargs):
        good = truth[name] == "OK" or name in called_good
        return dict(prediction="OK" if good else "NG", confidence=.98, verdict="REVIEW" if good else "NG",
                    heldModelGood=good)

    monkeypatch.setattr(routes, "_predict", predict)
    reply = api.post(path + "/evaluations", json={})
    reply.raise_for_status()
    assert reply.json()["metrics"]["missed"] == missed, reply.json()


def test_a_miss_of_the_newest_evaluation_alone_asks_for_a_reason(candidate, monkeypatch):
    """What the live walk met: no stored miss, two under today's labels."""
    api, project, path = candidate
    before = api.get(path + "/designation-preview").json()
    assert before["candidate"]["missed"] == 0 and not before["reasonRequired"], before["warning"]
    evaluated_again(api, project, path, monkeypatch)
    preview = api.get(path + "/designation-preview").json()
    assert preview["candidate"]["missed"] == 0
    assert preview["passCriterion"]["regionEvaluation"]["missed"] == 2
    assert preview["warning"] == "missed_defects" and preview["reasonRequired"]
    refused = api.put(path + "/active", json={})
    assert refused.status_code == 422 and refused.json()["details"] == {"warning": "missed_defects"}
    assert store.metadata(project)[0].get("activeModelId") is None
    api.put(path + "/active", json={"reason": "두 장을 확인함"}).raise_for_status()
    assert api.get(path.rsplit("/models/", 1)[0] + "/designations").json()["items"][0]["warning"] == "missed_defects"


def models_in(annotation):
    """The pydantic models inside a field's type."""
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return [annotation]
    if get_origin(annotation) in (Union, UnionType, list, Annotated, dict):
        return [model for item in get_args(annotation) for model in models_in(item)]
    return []


def miss_counts(model, path=()):
    """Every number below ``model`` whose name says that it counts a miss, as the path to it."""
    for name, field in model.model_fields.items():
        nested = models_in(field.annotation)
        for item in nested:
            yield from miss_counts(item, (*path, name))
        if not nested and re.search("miss|misclass|wrong", name, re.I) and int in (get_args(field.annotation) or (field.annotation,)):
            yield *path, name


# What a preview holds that is no record of the model to be designated: the model in operation now, and the answer itself.
OTHERS = {"current", "currentTest", "currentTraining", "currentReevaluation", "currentPhotos", "candidateMisses"}
SHOWN = [path for path in miss_counts(designation.DesignationPreview) if path[0] not in OTHERS]


def test_the_walk_finds_every_record_of_a_miss():
    assert {path[:-1] for path in SHOWN} == {
        ("passCriterion", "facts"), ("passCriterion", "regionEvaluation"), ("candidate",), ("candidateTest",),
        ("candidateField",), ("candidateTraining",), ("candidateTraining", "evaluation"),
        ("candidateLaterResults", "evaluation"), ("candidateLaterResults", "comparison")}


@pytest.mark.parametrize("path", SHOWN, ids=".".join)
def test_every_count_of_a_miss_in_the_preview_is_asked_about(path):
    """Fails for a new field that ``designation.MISS_FIELDS`` does not know."""
    record = 3
    for name in reversed(path):
        record = {name: record}
    assert designation.known_misses(record) != designation.known_misses({}), ".".join(path)


def test_the_model_in_operation_now_is_not_asked_about():
    facts = dict(missed=2, missedLocations=1, misclassifiedDefects=4)
    assert not any(designation.known_misses(dict(current=facts, currentTest=facts, currentTraining=facts)).values())


def test_a_miss_of_the_model_list_asks_for_a_reason(candidate, monkeypatch):
    """The dialog shows the list's figures where the preview holds none of its own."""
    from backend.api.v2 import training_options

    api, _, path = candidate
    monkeypatch.setattr(training_options, "listed_metrics", lambda *args, **kwargs: (
        dict(val=dict(total=7, missed=1), test=None), None))
    preview = api.get(path + "/designation-preview").json()
    assert preview["candidateMisses"]["missed"] == 1 and preview["warning"] == "missed_defects"


@pytest.mark.parametrize("reason,accepted", [
    (None, False), ("", False), ("  ", False), ("가", False), (" 가 ", False), ("가\u3164", False), ("a\u200b", False),
    ("가 나", True), ("확인", True), ("ok", True)])
def test_a_required_reason_has_two_readable_characters(candidate, monkeypatch, reason, accepted):
    api, project, path = candidate
    evaluated_again(api, project, path, monkeypatch, missed=1)
    reply = api.put(path + "/active", json=dict(reason=reason))
    assert reply.status_code == (200 if accepted else 422), reply.text
    if not accepted:
        assert reply.json()["code"] == "reason_required"
        assert ("두 글자 이상" in reply.json()["message"]) == bool((reason or "").strip())


def test_a_reason_nobody_asked_for_may_be_short(candidate):
    api, _, path = candidate
    api.put(path + "/active", json=dict(reason="가")).raise_for_status()


def test_every_photo_to_review_needs_a_reason_even_without_a_miss(prepared, monkeypatch):  # noqa: F811
    from backend.tests import test_evaluation_orientation_2026_12_22 as old

    api, project, base = prepared
    monkeypatch.setattr(old, "TEST", [(truth, prediction, .51) for truth, prediction, _ in old.TEST])
    model_from_before(project)
    with store.transaction(project) as state:
        state.pop("activeModelId")
        state["designationHistory"] = []
    started(project)
    path = f"{base}/models/{MODEL}"
    use = api.get(path + "/routing-forecast").raise_for_status().json()["modelUse"]
    assert use["code"] == "not_usable" and use["review"] == len(old.TEST) and use["missed"] == 0
    preview = api.get(path + "/designation-preview").raise_for_status().json()
    assert preview["warning"] == "classification_not_usable" and preview["reasonRequired"]
    assert api.put(path + "/active", json={}).status_code == 422
    api.put(path + "/active", json=dict(reason="모든 사진을 확인합니다")).raise_for_status()
    record = api.get(base + "/designations").raise_for_status().json()["items"][0]
    assert record["warning"] == preview["warning"] and record["reason"] == "모든 사진을 확인합니다"
