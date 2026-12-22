"""Third security review, branch ft-adminops-1: what a restore says about access that was withdrawn after the backup.

Run in a copy of the branch; without its code the file is skipped. The test states the safe behaviour last."""
import json

import pytest

pytest.importorskip("backend.backup_drill", reason="only on the reviewed branch")
from backend import team_restore  # noqa: E402
from backend.api.v2 import line_keys  # noqa: E402

PROJECT = "0123abcd"


def test_a_restore_that_revives_a_revoked_line_key_says_so(tmp_path, capsys):
    root, target = tmp_path / "data", tmp_path / "restored"
    (root / "projects" / PROJECT).mkdir(parents=True)
    (root / "projects" / PROJECT / "project.json").write_text(
        json.dumps(dict(id=PROJECT, name="검사", project_dir=str(root / "projects" / PROJECT))))
    key = line_keys.issue(root / "projects", PROJECT, "admin", "라인")
    archive = tmp_path / "backup.tar.gz"
    team_restore.backup(root, archive)
    assert line_keys.revoke(root / "projects", PROJECT, key["id"], "admin")
    assert line_keys.authorize(root / "projects", PROJECT, key["key"])[0] == 401
    capsys.readouterr()
    team_restore.restore(target, archive)
    told = capsys.readouterr().out
    assert team_restore.REENTER in told
    revived = line_keys.authorize(target / "projects", PROJECT, key["key"])[0] == 200
    assert not revived or "라인 키" in told, told
