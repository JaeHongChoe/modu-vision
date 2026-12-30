"""A miss that a later evaluation or a stored comparison found is told to whoever chooses the operating model (R223).

``designation.known_misses`` had read the evaluation of the training and the newest evaluation only. The model of these
tests has no miss in its own evaluation.
"""
from pathlib import Path

import pytest

from backend.api.v2 import designation, inspection_region, later_results, missed_evidence, routes, store, training_options
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_designation_reasons_2026_12_25 import candidate, evaluated_again  # noqa: F401
from backend.tests.test_evaluation_orientation_2026_12_22 import prepared  # noqa: F401
from backend.tests.test_v2_evaluation_charts import MODEL, seeded  # noqa: F401


def preview_of(api, path):
    return api.get(path + "/designation-preview").raise_for_status().json()


def edit(project):
    return store.edit_job(project, MODEL)


def answers(monkeypatch, called_good=()):
    """What the model says from now on: right about every photo, except that it calls ``called_good`` good."""
    def predict(request, project, model, data, name, **kwargs):
        photo = next(p for p in store.read_state(project)["photos"].values() if p["name"] == name)
        good = photo["label"] == "OK" or name in called_good
        return dict(prediction="OK" if good else "NG", confidence=.98, verdict="REVIEW" if good else "NG",
                    verdictAtThreshold="OK" if good else "NG", heldModelGood=good)
    monkeypatch.setattr(routes, "_predict", predict)


def asked(api, path, kind, missed, *, current=True):
    """``current``: the stored evaluation speaks for the labels of today. Without that none of its counts is given."""
    preview = preview_of(api, path)
    assert preview["candidate"]["missed"] == 0 if current else preview["candidate"] is None
    assert set(preview["candidateLaterResults"]) == {kind}
    assert preview["candidateLaterResults"][kind]["missed"] == missed
    assert preview["candidateMisses"]["missed"] == missed
    assert preview["warning"] == "missed_defects" and preview["reasonRequired"]
    refused = api.put(path + "/active", json={})
    assert refused.status_code == 422 and refused.json()["details"] == {"warning": "missed_defects"}
    api.put(path + "/active", json={"reason": "놓친 사진을 확인함"}).raise_for_status()


def test_a_model_without_a_miss_anywhere_is_asked_nothing(candidate, monkeypatch):  # noqa: F811
    api, project, path = candidate
    answers(monkeypatch)
    api.post(path + "/evaluations", json={}).raise_for_status()
    training_options.compare(None, project, [MODEL], "val")
    preview = preview_of(api, path)
    assert "candidateLaterResults" not in preview and preview["warning"] is None and not preview["reasonRequired"]


def test_the_evaluation_of_the_training(candidate):  # noqa: F811
    api, project, path = candidate
    with edit(project) as entry:
        row = next(row for row in entry["evaluation"]["predictionRows"] if row["truth"] == "NG")
        row["prediction"] = "OK"
        entry["evaluation"]["confusion"]["cells"][0] = [30, 1]
        entry["evaluation"]["correct"] -= 1
        entry["evaluation"]["mistakes"] = [dict(row)]
    preview = preview_of(api, path)
    assert preview["warning"] == "missed_defects" and "candidateLaterResults" not in preview


def test_an_evaluation_with_a_miss_counts_also_when_a_newer_one_has_none(candidate, monkeypatch):  # noqa: F811
    """The examiner's case: the newest evaluation was the only one that was read."""
    api, project, path = candidate
    evaluated_again(api, project, path, monkeypatch)
    answers(monkeypatch)
    newest = api.post(path + "/evaluations", json={}).raise_for_status().json()
    assert newest["metrics"]["missed"] == 0
    asked(api, path, "evaluation", 2)


def a_comparison_with_a_miss(project, monkeypatch):
    missed = next(p for p in store.read_state(project)["photos"].values() if p["split"] == "val" and p["label"] == "NG")
    answers(monkeypatch, {missed["name"]})
    result = training_options.compare(None, project, [MODEL], "val")
    assert result["models"][0]["missed"] == 1
    return missed


def test_a_stored_comparison_with_a_miss(candidate, monkeypatch):  # noqa: F811
    api, project, path = candidate
    a_comparison_with_a_miss(project, monkeypatch)
    asked(api, path, "comparison", 1)


def relabel(project, label, name=None, **changes):
    with store.transaction(project) as state:
        photo = next(p for p in state["photos"].values() if p["name"] == name)
        photo.update(label=label, **changes)


def later(project):
    return later_results.misses(project, store.read_state(project), MODEL)


def test_the_results_are_read_under_todays_labels(candidate, monkeypatch):  # noqa: F811
    api, project, path = candidate
    missed = a_comparison_with_a_miss(project, monkeypatch)
    relabel(project, "OK", missed["name"])
    # A change by one person cannot remove the miss. It ends when a second person confirms the correction.
    assert later(project)["comparison"]["missed"] == 1
    preview = preview_of(api, path)
    assert preview["warning"] == "missed_defects" and preview["reasonRequired"]
    assert api.put(path + "/active", json={}).status_code == 422
    with store.transaction(project) as state:
        pid, photo = next((pid, p) for pid, p in state["photos"].items() if p["name"] == missed["name"])
        missed_evidence.agree(state, "settled", pid, photo, "correction", "requester", "reviewer")
    # The miss is gone. The stored evaluation still counted the earlier label.
    assert later(project) is None and preview_of(api, path)["warning"] == "evaluation_not_upright"
    good = next(p for p in store.read_state(project)["photos"].values()
                if p["split"] == "val" and p["label"] == "OK" and p["name"] != missed["name"])
    relabel(project, "NG", good["name"])  # called good, and it is a defect
    assert later(project)["comparison"]["missed"] == 1
    asked(api, path, "comparison", 1, current=False)


def test_another_normal_class_does_not_take_a_miss_away(candidate, monkeypatch):  # noqa: F811
    _, project, _ = candidate
    a_comparison_with_a_miss(project, monkeypatch)
    with store.transaction(project) as state:
        store.set_normal_label(state, "NG")
    assert later(project)["comparison"]["missed"] >= 1


@pytest.mark.parametrize("change,counted", [
    (dict(), 0), (dict(label="긁힘"), 1), (dict(recordedMiss=True), 1), (dict(good=frozenset()), 1),
    (dict(log=[["OK", "합격품"]]), 1), (dict(log=[["OK", None]]), 1), (dict(log=[["OK", "합격품"]], label="합격품", gone="OK"), 0),
    (dict(log=[["OK", "합격품"]], label="합격품"), 1)])
def test_a_good_photo_of_the_earlier_role_is_no_miss(change, counted):
    """The good label is another one than when the model answered. What the model called good is right for a photo of the
    earlier good label, and for no other one; a name that can mean another label by now proves nothing."""
    photo = dict(label=change.get("label", "OK"), sha256="1", reviewed=True)
    if change.get("recordedMiss"):
        photo["recordedMiss"] = True
    names = [name for name in ("OK", "NG", "긁힘", "흠", "합격품") if name != change.get("gone")]
    state = dict(photos={"p": photo}, labels=names, normal_label="흠", labelRenames=change.get("log", []))
    row = dict(photoId="p", prediction="OK", verdict="OK", modelVerdict="OK")
    today = later_results._Today(dict(task="classification"), state)
    for comparison in (False, True):
        assert today.count(dict(photos=[row]), {"p": dict(photo, label="OK")}, good=change.get("good", frozenset({"ok"})),
                           comparison=comparison)[0] == counted


def test_a_comparison_judges_again_after_the_model_files_changed(candidate, monkeypatch):  # noqa: F811
    """R292: the kept answers belong to the files that gave them. What the earlier files missed is still told."""
    _, project, _ = candidate
    a_comparison_with_a_miss(project, monkeypatch)
    judged, compare = [], lambda: training_options.compare(None, project, [MODEL], "val")["models"][0]["missed"]
    answers(monkeypatch)
    predict = routes._predict
    monkeypatch.setattr(routes, "_predict", lambda *args, **more: judged.append(1) or predict(*args, **more))
    assert compare() == 1 and not judged   # the same files: kept
    weights = next((Path(project["models_dir"]) / MODEL).glob("*.onnx"))
    weights.write_bytes(weights.read_bytes() + b"other weights under the same name")
    assert compare() == 0 and judged
    count = len(judged)
    assert compare() == 0 and len(judged) == count
    assert later(project)["comparison"]["missed"] == 1


@pytest.mark.parametrize("gone", ["replaced", "removed", "unlabelled", "input record", "rows"])
def test_what_cannot_be_asked_again_counts_as_it_was_recorded(candidate, monkeypatch, gone):  # noqa: F811
    _, project, _ = candidate
    missed = a_comparison_with_a_miss(project, monkeypatch)
    if gone == "input record":
        with edit(project) as entry:
            entry["manifestDigest"] = "0" * 64
    elif gone == "rows":
        with edit(project) as entry:
            for result in entry["comparisonScores"].values():
                del result["models"][0]["photos"]
    else:
        state = store.read_state(project)
        photo = next(p for p in state["photos"].values() if p["name"] == missed["name"])
        photo.update(dict(replaced=dict(label="OK", sha256="0" * 64), removed={}, unlabelled=dict(label=None, reviewed=False))[gone])
        if gone == "removed":
            state["photos"] = {pid: p for pid, p in state["photos"].items() if p["name"] != missed["name"]}
        assert later_results.misses(project, state, MODEL)["comparison"]["missed"] == 1
        return
    assert later(project)["comparison"]["missed"] == 1


def test_a_result_of_another_inspection_region_says_nothing_about_the_present_one(candidate, monkeypatch):  # noqa: F811
    api, project, path = candidate
    evaluated_again(api, project, path, monkeypatch)
    a_comparison_with_a_miss(project, monkeypatch)
    state = store.read_state(project)
    assert set(later_results.misses(project, state, MODEL)) == {"evaluation", "comparison"}
    state[inspection_region.KEY] = dict(include=[dict(kind="rect", points=[[.1, .1], [.6, .6]])], exclude=[], revision=1)
    assert later_results.misses(project, state, MODEL) is None
    # A setting that cannot be read is no reason to leave a miss out.
    state[inspection_region.KEY] = dict(include=[dict(kind="unknown", points=[])], exclude=[], revision=1)
    assert set(later_results.misses(project, state, MODEL)) == {"evaluation", "comparison"}


@pytest.mark.parametrize("task,defect,good", [
    ("detection", dict(boxes=[dict(cls="pit", x=1, y=1, w=2, h=2)], reviewed=True), dict(boxes=[], reviewed=True)),
    ("segmentation", dict(maskClasses=["pit"], defectPixels=4, reviewed=True), dict(maskClasses=[], defectPixels=0, reviewed=True)),
    ("anomaly", dict(label="defect"), dict(label="good")),
])
def test_every_kind_of_model(task, defect, good):
    def misses(then, now, row):
        state = dict(photos={"p": dict(now, sha256="a")}, jobs={})
        return later_results._Today(dict(task=task), state).count(dict(photos=[dict(row, photoId="p")]),
                                                                {"p": dict(then, sha256="a")})[0]
    passed, rejected = dict(modelVerdict="OK", missed=False), dict(modelVerdict="NG", missed=False)
    assert misses(defect, defect, dict(passed, missed=True)) == 1
    assert misses(good, defect, passed) == 1 and misses(good, defect, rejected) == 0
    assert misses(defect, good, dict(passed, missed=True)) == 0


def test_the_answer_of_the_choice_has_both_kinds():
    found = designation.known_misses(dict(candidateLaterResults=dict(
        evaluation=dict(missed=1, misclassifiedDefects=0), comparison=dict(missed=0, misclassifiedDefects=3))))
    assert found == dict(missed=1, misclassifiedDefects=3, missedLocations=0)
