from copy import deepcopy

import pytest

from backend.api.v2 import missed_evidence, model_use


@pytest.fixture(autouse=True)
def in_memory_records(monkeypatch):
    # The synthetic rows already carry the marks the catalogue would supply.
    monkeypatch.setattr(missed_evidence, "overlay", lambda project, state: state)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("task", ["classification", "detection", "segmentation"])
@pytest.mark.parametrize("n", [4, 5])
def test_evaluation_sample_counts_photos(task, n):
    photos = {}
    if task == "classification":
        for label in ("OK", "NG"):
            for i in range(10):
                photos[label+str(i)] = dict(label=label, split="test" if i < n else "val")
    else:
        for i in range(n * 4):
            photos[str(i)] = dict(reviewed=True, boxes=[{"cls": "a"}, {"cls": "b"}],
                                  defectPixels={"a": 10, "b": 20})
        photos["draft"] = dict(reviewed=False)
    state = dict(photos=photos, normal_label="OK", autoPassMinimumDefects=47)
    original = deepcopy(state)
    sample = model_use.evaluation_sample(dict(task=task), state)
    assert state == original
    assert sample == dict(split="test" if task == "classification" else "val",
                          good=n if task == "classification" else 0, defects=n, minimum=5, passMinimum=47)


def test_sorting_has_no_defect_sample():
    state = dict(photos={"a": dict(label="OK")}, variant="kinds")
    assert model_use.evaluation_sample(dict(task="classification"), state) is None


def test_unsettled_miss_does_not_count_as_a_good_example():
    state = dict(photos={
        "a": dict(label="OK", split="test"),
        "b": dict(label="NG", split="test"),
        "c": {"label": "OK", "split": "test", missed_evidence.FLAG: {"carried": True}},
    }, normal_label="OK")
    sample = model_use.evaluation_sample(dict(task="classification"), state)
    assert (sample["good"], sample["defects"]) == (1, 1)
