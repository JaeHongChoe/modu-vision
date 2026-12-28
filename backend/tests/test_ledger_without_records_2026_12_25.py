"""A ledger without its table of decisions stops no backup, and is never passed over in silence (R251)."""
import json
from pathlib import Path
import sqlite3

import pytest
from fastapi.testclient import TestClient

from backend import team_restore
from backend.api.v2 import decision_records
from backend.main import create_app
from backend.tests.test_api_v2 import create, imported

LEFT = {"no bytes": "빈 파일(0바이트)", "never committed": "표가 하나도 없습니다", "another table": "결정의 표가 없습니다"}


@pytest.fixture
def server(tmp_path):
    """Two projects with photos: the ledger of the first is replaced, the second has two records."""
    root = tmp_path / "server"
    app = create_app(project_dir=str(root / "projects"))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        first, second = create(api, "첫 라인"), create(api, "둘째 라인")
        for pid in (first, second):
            imported(api, pid, per_label=2)
    homes = {pid: next((root / "projects").glob(f"*-{pid}/v2")) for pid in (first, second)}
    with decision_records.connection(homes[second]) as db:
        for number in range(2):
            at = f"2026-12-0{number + 1}T00:00:00+00:00"
            db.execute("insert into mes.decisions(id,at,body) values(?,?,?)", (f"d{number}", at, json.dumps(dict(
                decisionId=f"d{number}", time=at, source="run"))))
    return root, first, homes[first] / decision_records.FILE


def leave(ledger, how):
    for path in ledger.parent.glob(ledger.name + "*"):
        path.unlink()
    ledger.touch()
    if how == "no bytes":
        return
    db = sqlite3.connect(ledger, isolation_level=None)
    db.execute("pragma journal_mode=wal")   # writes the first page of the file and no table
    if how == "another table":
        db.execute("create table hook(id integer primary key, url text, secret text)")
        db.execute("insert into hook values(1,'','the secret of the hook')")
    else:
        db.execute("begin immediate")
        db.execute("create table decisions(id text primary key, at text, body text)")
        db.execute("rollback")
    db.close()
    assert ledger.stat().st_size


@pytest.mark.parametrize("how", LEFT)
def test_it_is_backed_up_and_named_and_restored_as_it_was(server, tmp_path, capsys, how):
    root, pid, ledger = server
    leave(ledger, how)
    archive, target = tmp_path / "backup.tar.gz", tmp_path / "restored"
    said = f"결정 기록 없음 · 프로젝트 {pid} · "
    record = team_restore.backup(root, archive)
    line, = [line for line in capsys.readouterr().out.splitlines() if line.startswith("결정 기록 없음")]
    assert line.startswith(said) and LEFT[how] in line
    assert (record["result"], record["projects"], record["photos"], record["decisions"]) == ("succeeded", 2, 8, 2)
    assert record["warnings"] == []   # that sentence is about photos, and none is missing here

    team_restore.restore(target, archive)   # the times of the other project's records are read as well
    line, = [line for line in capsys.readouterr().out.splitlines() if line.startswith("결정 기록 없음")]
    # The copy without secrets of a file of no bytes is a database without tables.
    assert line.startswith(said) and LEFT["never committed" if how == "no bytes" else how] in line
    receipt = json.loads((target / "backups" / team_restore.RESTORE_STATUS).read_bytes())
    assert (receipt["decisions"], receipt["latestDecisionAt"]) == (2, "2026-12-02T00:00:00+00:00")
    assert receipt["warnings"] == [] and receipt["verified"]
    restored = target / ledger.relative_to(root)
    with sqlite3.connect(restored) as db:
        assert not db.execute("select 1 from sqlite_master where name='decisions'").fetchall()
    assert b"the secret of the hook" not in restored.read_bytes()


def test_a_ledger_that_sqlite_cannot_open_still_stops_the_backup_and_names_the_project(server, tmp_path):
    root, pid, ledger = server
    for path in ledger.parent.glob(ledger.name + "*"):
        path.unlink()
    ledger.write_bytes(b"not a database at all" * 100)
    with pytest.raises(ValueError, match=pid):
        team_restore.backup(root, tmp_path / "backup.tar.gz")
    assert not Path(tmp_path / "backup.tar.gz").exists()
