"""The same with a process that starts again between the edits: nothing it kept in its memory is needed or trusted."""
import pytest

from backend.tests.label_save_sequences import sequence


@pytest.mark.parametrize("task", ["classification", "anomaly", "detection", "segmentation"])
def test_every_edit_answers_the_same_after_a_restart(tmp_path, monkeypatch, task):
    sequence(tmp_path, monkeypatch, task, 2, 300, restarted=True)
