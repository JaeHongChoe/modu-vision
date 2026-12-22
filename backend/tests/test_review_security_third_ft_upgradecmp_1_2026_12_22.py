"""Third security review, branch ft-upgradecmp-1: what the list of a return leaves out.

Run in a copy of the branch; without its code the file is skipped. Each test states the safe behaviour last."""
import json
import sqlite3
import subprocess

import pytest

upgrade_return = pytest.importorskip("backend.upgrade_return", reason="only on the reviewed branch")
from backend.api.v2 import line_keys  # noqa: E402

PROJECT = "0123abcd"


def settings(data, **fields):
    path = data / "projects" / PROJECT / "v2" / "catalog.sqlite"
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as db:
        db.execute("create table if not exists meta(id integer primary key, body text)")
        row = db.execute("select body from meta where id=1").fetchone()
        db.execute("insert or replace into meta values(1,?)", (json.dumps(dict(json.loads(row[0]) if row else {}, **fields)),))
    db.close()


@pytest.fixture
def site(tmp_path):
    """An installation whose previous release was kept a moment ago: (data folder, line key)."""
    data, checkout = tmp_path / "data", tmp_path / "checkout"
    (data / "projects" / PROJECT).mkdir(parents=True)
    (data / "projects" / PROJECT / "project.json").write_text(json.dumps(dict(id=PROJECT, name="검사")))
    settings(data, activeModelId="model", members={"former": "manager"}, passRuleRevision=0)
    key = line_keys.issue(data / "projects", PROJECT, "admin", "라인")
    checkout.mkdir()
    subprocess.run(["git", "init", "-q", str(checkout)], check=True)
    upgrade_return.keep(data, checkout, "previous", "next", data / "archive")
    assert upgrade_return.losses(data) == []
    return data, key


def revoke(data, key):
    assert line_keys.revoke(data / "projects", PROJECT, key["id"], "admin")
    assert line_keys.authorize(data / "projects", PROJECT, key["key"])[0] == 401
    kept = data / upgrade_return.KEPT / "data" / "projects"
    assert line_keys.authorize(kept, PROJECT, key["key"])[0] == 200   # what a return puts back


CHANGES = {
    "revoked line key": revoke,
    "withdrawn project role": lambda data, key: settings(data, members={}),
    "withdrawn operating model": lambda data, key: settings(data, activeModelId=None),
    "changed pass rule": lambda data, key: settings(data, passRuleRevision=1),
}


@pytest.mark.parametrize("change", CHANGES)
def test_a_return_that_undoes_a_withdrawal_asks_first(site, change):
    data, key = site
    CHANGES[change](data, key)
    rows = upgrade_return.losses(data)
    text = "\n".join(upgrade_return.loss_text(rows))
    assert rows, text
