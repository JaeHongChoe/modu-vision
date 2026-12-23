"""Temporary: what a backup does with a folder that holds only the waiting mark."""
import pytest

from backend import team_restore as restore


def test_zz_a_folder_with_the_waiting_mark_alone(tmp_path):
    root = tmp_path / "data"
    (root / "projects").mkdir(parents=True)
    restore.backup(root, tmp_path / "plain.tar.gz")
    (root / restore.AWAITING).write_text("{}")
    with pytest.raises(ValueError) as said:
        restore.backup(root, tmp_path / "marked.tar.gz")
    print("ZZ", said.value)
    assert "복원 중단 표시" in str(said.value)
    assert not (tmp_path / "marked.tar.gz").exists()
