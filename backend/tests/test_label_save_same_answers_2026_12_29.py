"""A save compares only what it changed, and answers as the comparison of everything did."""
import pytest

from backend.tests.label_save_sequences import sequence


@pytest.mark.parametrize("task", ["classification", "anomaly", "detection", "segmentation"])
def test_every_edit_answers_as_a_comparison_of_everything(tmp_path, monkeypatch, task):
    sequence(tmp_path, monkeypatch, task, 1, 300)
