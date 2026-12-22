"""Third security review C, branch au-manual-a: what a rollback says before it undoes a withdrawal.

Run in a copy of the branch; without its code the file is skipped. The test states the safe behaviour last."""
from contextlib import closing
import json
import shutil
import sqlite3

import pytest

team_rollback = pytest.importorskip("backend.team_rollback", reason="only on the reviewed branch")
from backend.api.v2 import line_keys  # noqa: E402

PROJECT = "0123abcd"


def settings(data, **fields):
    path = data / "projects" / PROJECT / "v2" / "catalog.sqlite"
    with closing(sqlite3.connect(path)) as db, db:
        before = json.loads(db.execute("select body from meta where id=1").fetchone()[0])
        db.execute("update meta set body=? where id=1", (json.dumps({**before, **fields}),))


def revoke(data, key):
    assert line_keys.revoke(data / "projects", PROJECT, key["id"], "admin")


CHANGES = {
    "revoked line key": (revoke, "라인 키"),
    "withdrawn project role": (lambda data, key: settings(data, members={}), "역할"),
    "withdrawn operating model": (lambda data, key: settings(data, activeModelId=None), "운영 모델"),
    "changed pass rule": (lambda data, key: settings(data, passRuleRevision=1), "합격 기준"),
}


@pytest.mark.parametrize("change", CHANGES)
def test_a_rollback_names_the_withdrawal_it_will_undo(tmp_path, capsys, change):
    data, work = tmp_path / "data", tmp_path / "work"
    v2 = data / "projects" / PROJECT / "v2"
    v2.mkdir(parents=True)
    with closing(sqlite3.connect(v2 / "catalog.sqlite")) as db, db:
        db.execute("create table meta(id integer primary key, body text)")
        db.execute("insert into meta values(1,?)", (json.dumps(dict(
            activeModelId="model", members={"former": "manager"}, passRuleRevision=0)),))
        db.execute("create table photos(id text)")
        db.execute("create table jobs(id text, body text)")
    key = line_keys.issue(data / "projects", PROJECT, "admin", "라인")
    # What the backup holds, and what the rollback compares the present folder with.
    shutil.copytree(data, work / team_rollback.STORES)
    (work / team_rollback.COUNTED).write_text(json.dumps(
        dict(snapshot=None, expected=dict(photos=0, models=0, decisions=0))))
    apply, word = CHANGES[change]
    apply(data, key)
    if change == "revoked line key":
        checks = [line_keys.authorize(root / "projects", PROJECT, key["key"])[0]
                  for root in (data, work / team_rollback.STORES)]
        if checks != [401, 200]:
            pytest.fail(f"precondition: {checks}")   # Failed is not an AssertionError: the marker does not hide it
    team_rollback.newer(data, work, tmp_path / "kept")
    told = capsys.readouterr().out
    if "사진 0장 · 모델 0개 · 판정 0건" not in told:
        pytest.fail(told)
    assert word in told, told
