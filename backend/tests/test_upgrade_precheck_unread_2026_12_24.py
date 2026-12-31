"""The check before an upgrade says which project it could not count. Silence reads as "nothing changes here"."""
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import threading

import pytest

from backend import upgrade_readiness
from backend.api.v2 import store
from backend.tests import opened_precheck

pytestmark = pytest.mark.usefixtures("opened_release")   # its records are line records

RECORDS = "기록을 읽지 못해 세지 못함 | {}"
ONE_RECORD = ("업그레이드 시 읽을 수 없는 결정 기록 확인 예정 | {} | 1건 | 이 안내의 다른 건수에는 포함하지 않았습니다. "
              "업그레이드 뒤 처음 시작할 때 원문을 따로 보관하고, 검사 기록으로 다시 만들 수 없으면 재검으로 둡니다.")
SETTINGS = "프로젝트 설정을 읽지 못해 확인하지 못함 | {}"
NOTICE = "업그레이드 뒤 달라지는 점:"


@pytest.fixture
def project(tmp_path):
    def make(name, bodies=(), task="detection"):
        folder = tmp_path / "projects" / name
        folder.mkdir(parents=True)
        (folder / "project.json").write_text(json.dumps({"task": task}))
        store.init_project(dict(project_dir=str(folder), task=task))
        with sqlite3.connect(folder / "v2" / "line-decisions.sqlite") as db:
            db.execute("create table decisions(id text primary key, at text, body text)")
            db.executemany("insert into decisions values(?,'',?)", enumerate(bodies))
        db.close()
        return folder
    make.data = tmp_path
    return make


def said(data):
    """What the installer reads at the first step of deploy/upgrade, which has only the standard library there."""
    script = opened_precheck.script()
    result = subprocess.run([sys.executable, "-I", "-", str(data)], input=script, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    # What changes with this release is said ahead of everything else; test_release_lock_upgrade has that line.
    return [line for line in result.stderr.splitlines() if not line.startswith(NOTICE)]


GOOD = json.dumps(dict(source="api", verdict="불합격"))


def damaged_record(folder):
    with sqlite3.connect(folder / "v2" / "line-decisions.sqlite") as db:
        db.execute("insert into decisions values('broken','','{\"source\":\"api\"')")
    db.close()


@pytest.mark.parametrize("damage", [
    lambda folder: (folder / "v2" / "line-decisions.sqlite").write_bytes(b"no store" * 1000),
    damaged_record,
], ids=["the whole ledger", "one record"])
def test_a_ledger_that_cannot_be_read_is_named_once_with_its_folder(project, damage, monkeypatch, tmp_path_factory):
    project("sound", [GOOD])
    damage(project("damaged", [GOOD, GOOD]))
    expected = (ONE_RECORD if damage is damaged_record else RECORDS).format("damaged")
    assert said(project.data) == [expected]
    # The same line stands in the check an administrator starts on the screen.
    monkeypatch.setattr(upgrade_readiness, "REPOSITORY", opened_precheck.installed(tmp_path_factory.mktemp("checkout") / "release"))
    check = upgrade_readiness.run_check(project.data, threading.Event())
    assert (check["state"], check["lines"]) == ("succeeded", [expected])


def test_an_inspection_that_cannot_be_read_is_named_too(project):
    run = project("line", [GOOD]) / "v2" / "inspections" / ("a" * 32)
    run.mkdir(parents=True)
    (run / "run.sqlite").write_bytes(b"no store" * 1000)
    assert said(project.data) == [RECORDS.format("line")]


@pytest.mark.parametrize("damage", ["state", "description"])
def test_settings_that_cannot_be_read_do_not_end_the_check(project, damage):
    folder = project("broken")
    if damage == "state":
        (folder / "v2" / "catalog.sqlite").unlink(missing_ok=True)
        (folder / "v2" / "state.json").write_text("{")
    else:
        (folder / "project.json").write_text("{")
    damaged_record(project("line", [GOOD]))
    assert said(project.data) == [ONE_RECORD.format("line"), SETTINGS.format("broken")]


def test_a_readable_installation_says_nothing(project):
    project("sound", [GOOD])
    assert not said(project.data)
