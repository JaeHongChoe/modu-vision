from copy import deepcopy

import pytest

from backend.api.v2 import model_use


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
    state = dict(photos=photos, normal_label="OK")
    original = deepcopy(state)
    sample = model_use.evaluation_sample(dict(task=task), state)
    assert state == original
    assert sample == dict(split="test" if task == "classification" else "val",
                          good=n if task == "classification" else 0, defects=n, minimum=5)


def test_sorting_has_no_defect_sample():
    state = dict(photos={"a": dict(label="OK")}, variant="kinds")
    assert model_use.evaluation_sample(dict(task="classification"), state) is None
