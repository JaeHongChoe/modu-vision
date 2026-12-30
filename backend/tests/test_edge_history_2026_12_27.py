"""A saved count describes the good label at evaluation time."""
import pytest

from backend.api.v2 import inspection_region, store


@pytest.mark.parametrize("missed", [0, 2])
def test_history_requires_same_good_label(tmp_path, monkeypatch, missed):
    project = dict(project_dir=tmp_path, task="classification")
    state = dict(normal_label="양품", labels=["양품", "긁힘"], explicit_roles=True)
    answers = inspection_region.evaluation_answers("classification", dict(state, photos={
        "p": dict(label="긁힘", split="test")}), "a" * 64)
    monkeypatch.setattr(inspection_region, "_manifest_region", lambda *_: (None, 0, answers))
    monkeypatch.setattr(store, "metadata", lambda *_: (state, {}))
    row = dict(manifestDigest="a" * 64, rankingAllowed=True, metrics=dict(missed=missed))
    assert inspection_region.history_record(project, row) == row
    state.update(normal_label="긁힘")
    view = inspection_region.history_record(project, row)
    assert view["metrics"]["missed"] is None and view["rankingAllowed"] is False
    assert row["metrics"]["missed"] == missed and row["rankingAllowed"]
