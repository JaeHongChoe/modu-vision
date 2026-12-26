import pytest

from backend import team_restore


@pytest.mark.parametrize("relative,training", [("notes.txt", False), ("projects/p/models/m/data", True)])
def test_the_retry_message_names_the_file_and_only_mentions_training_for_models(tmp_path, monkeypatch, relative, training):
    monkeypatch.setattr(team_restore, "COPY_PAUSE", 0)
    with pytest.raises(ValueError) as failed:
        team_restore._Copied(tmp_path).add(None, tmp_path / relative, relative)
    assert relative in str(failed.value)
    assert ("학습" in str(failed.value)) == training
