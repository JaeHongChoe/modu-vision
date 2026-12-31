"""What unpublished tools between two releases left behind: a return that does not say what a person was asked (K124), a copy without
a seal (K125), and the two procedures of docs/deploy.md that a person follows by hand (K119, K125)."""
from contextlib import closing
import json
import re
import shutil
import sqlite3
import subprocess
import sys

import pytest

from backend import upgrade_return as undo
from backend.api.v2 import live_copies as live
from backend.tests import test_return_before_switch_2026_12_31 as earlier
from backend.tests import test_upgrade_return_2026_12_22 as upgrades
from backend.tests.test_return_before_switch_2026_12_31 import site  # noqa: F401  (fixture)
from backend.tests.test_return_goes_on_2026_12_31 import prepared

pytestmark = earlier.pytestmark
MANUAL = (upgrades.REPO / "docs/deploy.md").read_text(encoding="utf-8")
SHAPES = [dict(phase=phase, **words, **asked) for phase in ("switching", "starting", "opened", "returning")
          for words in ({}, dict(openedAt=None), dict(openedAt=earlier.LATER), dict(installing=False, openedAt=None),
                        dict(installing=True, openedAt=None), dict(installing=True, openedAt=earlier.LATER))
          for asked in ({}, dict(asked=[]), dict(asked=["0" * 16]))]


def block(heading, after=""):
    """The first command block below that heading of the manual, as it is typed."""
    text = MANUAL.partition(heading)[2]
    text = text.partition(after)[2] if after else text
    found = re.search(r"^( *)```bash\n(.*?)^\1```", text, re.M | re.S)
    return re.sub(f"^{found[1]}", "", found[2], flags=re.M)


def test_python_the_shell_and_the_start_tell_an_earlier_record_alike(tmp_path, monkeypatch):
    shell = (upgrades.REPO / "deploy/upgrade").read_text(encoding="utf-8")
    functions = "\n".join([re.search(r"^going_back\(\) .*", shell, re.M)[0], re.search(r"^begun_earlier\(\) \{\n.*?^\}", shell, re.M | re.S)[0]])
    start, kept = prepared(), tmp_path / ".before-upgrade"
    kept.mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("MV_RETURN_TOOL", raising=False)
    found = {True: 0, False: 0}
    for facts in SHAPES:
        # The words can stand in a text of the record too: a name is no key.
        (kept / "return.json").write_text(json.dumps(dict(facts, archive='"asked": "installing": '), ensure_ascii=False), encoding="utf-8")
        said = undo.begun_earlier(facts)
        answer = subprocess.run(["bash", "-c", f'kept=$1\n{functions}\nbegun_earlier', "-", str(kept)])
        assert (answer.returncode == 0) is said, facts
        if facts["phase"] in ("switching", "returning"):   # the start is stopped, and names a tool
            with pytest.raises(ValueError) as stopped:
                start._unfinished(tmp_path, True, False, False)
            assert (earlier.SAID in str(stopped.value)) is said is not (earlier.KEPT_TOOL in str(stopped.value)), facts
        found[said] += 1
    assert found[True] and found[False]


def test_a_return_by_kept_programs_of_before_leaves_this_tool_for_the_next_step(site):  # noqa: F811
    """They take back an opened upgrade themselves. Cut short, their record does not say what was asked: the next command is that of
    this tool, whose place in the checkout can be exchanged by then."""
    root = site.checkout.parent
    tools = earlier.earlier_tools(earlier.WRITER, root / "earlier")
    controller = site.checkout / "deploy/teamctl"
    for file in (tools / "backend").iterdir():
        shutil.copyfile(file, site.checkout / "backend" / file.name)
    release = site.release("deploy/install", earlier.INSTALLS)
    done = site.run(tools / "deploy/upgrade", site.checkout, controller, release, check=False)
    assert done.returncode == 0 and undo.record(site.data)["phase"] == "opened", (done.stdout, done.stderr)
    obstruction = site.data / (undo.MARKER_FILE + ".tmp")
    obstruction.mkdir()
    cut = site.run(upgrades.REPO / "deploy/upgrade", "--return", site.checkout, controller, check=False)
    if cut.returncode == 3:
        cut = earlier.by_hand(site, earlier.printed(cut.stdout + cut.stderr))
    facts, command = undo.record(site.data), earlier.printed(cut.stdout + cut.stderr)
    assert cut.returncode == 1 and facts["phase"] == "returning" and "asked" not in facts, (cut.stdout, cut.stderr)
    assert " " + str(site.checkout / ".team-previous/running/upgrade") + " --return " in command
    obstruction.rmdir()
    earlier.judged(site, live.REJECT)
    asked = earlier.by_hand(site, command)
    assert asked.returncode == 3 and "- 새 판정 1건" in asked.stdout and "--accept-loss" in asked.stdout, (asked.stdout, asked.stderr)
    back = earlier.by_hand(site, earlier.printed(asked.stdout))
    assert back.returncode == 0, (back.stdout, back.stderr)
    site.returned()


def test_an_unsealed_copy_is_named_and_the_manual_keeps_the_live_work(site):  # noqa: F811
    today = earlier.begun_by(site, "d7cd1b7ff6", stand_in=False)
    key, calls = earlier.rejected_by_a_person(site, 0), site.calls()
    kept, controller = site.data / ".before-upgrade", site.checkout / "deploy/teamctl"
    before = (kept / "return.json").read_bytes()
    tool = upgrades.REPO / "deploy/upgrade"
    for done in (site.upgrade(today), site.run(tool, "--return", site.checkout, controller, check=False),
                 site.run(tool, "--return", "--from-backup", "any.tar.gz", site.checkout, controller, check=False),
                 site.run(tool, "--discard-previous", site.checkout, check=False)):
        said = done.stderr
        assert done.returncode == 1 and str(kept) in said and "아무것도 바꾸지 않았습니다" in said, (done.stdout, said)
        assert f"지금 실행 중인 버전: {site.previous}" in said and f"‘{undo.BY_HAND}’ 절" in said and "사본이 없습니다" not in said
        assert "되돌릴 수 있는 업그레이드 전 백업도 없습니다" not in said and "--return" not in said
        assert (kept / "return.json").read_bytes() == before and site.calls() == calls and key in earlier.rejects(site.ledger)
    assert f"#### {undo.BY_HAND}\n" in MANUAL

    by_hand = block(f"#### {undo.BY_HAND}\n", "3. 운영 데이터는 그대로 두고")
    moved = site.run("bash", "-c", f'cd "$1" && {by_hand}', "-", site.checkout, check=False)
    assert moved.returncode == 0 and not kept.exists() and not (site.checkout / ".team-previous").exists(), (moved.stdout, moved.stderr)
    aside, = site.data.parent.glob("before-upgrade-*")
    assert (aside / ".before-upgrade/return.json").read_bytes() == before and key in earlier.rejects(site.ledger) and site.health() == 200
    again = site.upgrade(today)
    assert again.returncode == 0 and site.head() == today and key in earlier.rejects(site.ledger), (again.stdout, again.stderr)


def test_the_manual_finds_a_reject_that_only_the_aside_has(tmp_path):
    def ledger(folder, project, rows):
        path = tmp_path / folder / "projects" / project / "v2/line-decisions.sqlite"
        path.parent.mkdir(parents=True)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("create table decisions(id text primary key, at text, body text)")
            db.executemany("insert into decisions values(?,'',?)", [(key, body if isinstance(body, str) else json.dumps(body)) for key, body in rows])
        return path

    ng, ok = dict(humanVerdict="NG", name="part 7.png"), dict(humanVerdict="OK", name="part 7.png")
    ledger("aside", "one", [("run-a-7", ng), ("run-a-8", ng), ("run-a-9", ok), ("run-a-10", "{")])
    ledger("live", "one", [("run-a-7", ok), ("run-a-8", ng)])
    ledger("aside", "two", [("run-b-1", ng)])   # a project that the live data does not have
    python = tmp_path / ".team-backend/bin/python"
    python.parent.mkdir(parents=True)
    python.symlink_to(sys.executable)
    before = {path: path.read_bytes() for path in tmp_path.rglob("*.sqlite")}
    command = block("**불합격 기록이 `.after-upgrade-` 폴더에만 있을 때.**").replace("aside=되돌리기가_출력한_폴더\n", "aside=aside\n")
    done = subprocess.run(["bash", "-c", command], cwd=tmp_path, env=dict(PATH="/usr/bin:/bin", MV_DATA="live", LC_ALL="C.UTF-8"),
                          capture_output=True, text=True, encoding="utf-8")
    lines = done.stdout.splitlines()
    assert done.returncode == 0 and len(lines) == 3 and lines[0].startswith("읽을 수 없는 기록 · ") and lines[0].endswith(" · run-a-10"), (lines, done.stderr)
    assert lines[1:] == ["프로젝트 one · 검사 run-a · 사진 번호 7 · part 7.png", "프로젝트 two · 검사 run-b · 사진 번호 1 · part 7.png"]
    assert {path: path.read_bytes() for path in tmp_path.rglob("*.sqlite")} == before
