"""Fifth reading of the open marks: every run goes through the commands of deploy/upgrade (check, capture, compare, missing)
and every approval through the route of the page or the question at the terminal.
OM numbers: docs/rebuild/crosscheck-openmarks-2026-12-30.md."""
import errno
import json
import shutil
import sqlite3
import subprocess
import time
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend import upgrade_comparison as comparison
from backend.api.v2 import carried
from backend.tests.test_crosscheck_openmarks_fourth_2026_12_31 import earlier_release, refused_copy
from backend.tests.test_crosscheck_openmarks_third_2026_12_31 import opened
from backend.tests.test_held_score_recount import project
from backend.tests.test_install_guards import executable, linux, run as script, service, site  # noqa: F401
from backend.tests.test_crosscheck_openmarks_second_2026_12_31 import om
from backend.tests.test_crosscheck_upgrade_merge_2026_12_28 import _fake_answers
from backend.tests.test_upgrade_comparison import (NEXT, PASSWORD, REASON, check, data_of, judged,  # noqa: F401
                                                   ledger, team, tool)

REPO = Path(__file__).resolve().parents[2]
PAGE = "/api/v2/server/upgrade-comparisons"
OK, NG = (comparison.meaning(dict(verdict=verdict, confidence=.95)) for verdict in ("OK", "NG"))
NONE = comparison.meaning(dict(processingError="unreadable"))


def bare(db):
    """The damage of a disk comes after the write: an index over the JSON or a trigger would refuse it here."""
    for kind, name in db.execute("select type,name from sqlite_master where type='trigger' or type='index' and sql like '%json_%'"
                                 ).fetchall():
        db.execute(f'drop {kind} "{name}"')


@pytest.fixture
def way(judged, tmp_path, monkeypatch, capsys):  # noqa: F811
    """Only the answers of the model are a stand-in: two photos, ``a.png`` and ``ng.png``."""
    app, client, *_ = judged
    data, before = data_of(app), tmp_path / "before.json"
    monkeypatch.setenv("MODU_UPGRADE_COMPARISON", "1")

    def run(**new):
        """One upgrade: (exit status, the report as the page shows it, what the terminal said). ``new``: the new answers."""
        old = {"a.png": NG, "ng.png": NG}
        if none := new.pop("neither", ()):
            old |= dict.fromkeys(none, NONE)
        _fake_answers(monkeypatch, old)
        capsys.readouterr()
        status = check(data)
        assert status == 0, capsys.readouterr()
        assert tool(data, "capture", NEXT, before) == 0
        _fake_answers(monkeypatch, old | {f"{name}.png": answer for name, answer in new.items()})
        status = tool(data, "compare", before, "--cause", tmp_path / "cause")
        said = capsys.readouterr()
        return status, client.get(PAGE).json()["reports"][:1], said.out + said.err

    def approve(report):
        return client.post(f"{PAGE}/{report['id']}/approval", json=dict(reason=REASON, password=PASSWORD))

    def damage(*identifiers):
        with ledger(data) as db:
            bare(db)
            db.execute("delete from decisions where cast(body as text)='{'")
            for name in identifiers:
                db.execute("insert into decisions(id,at,body) values(cast(? as text),'9999','{')", (name,))

    yield SimpleNamespace(data=data, client=client, run=run, approve=approve, damage=damage,
                          files=lambda: sorted((data / comparison.REPORTS).glob("*.approval.json")))


def approved(way, **new):
    status, (report,), _ = way.run(**new)
    assert status == comparison.BLOCKED and report["result"] == "blocked"
    assert way.approve(report).status_code == 200
    return report


# ---------------------------------------------------------------- 1: on in a state worse than the approver saw

def test_a_run_that_equals_the_approved_one_goes_on_and_a_worse_one_waits(way):
    way.damage("r1", None)
    approved(way, a=OK)
    assert way.run(a=OK)[0] == way.run()[0] == 0
    way.damage("r1", None, None)
    status, (report,), said = way.run(a=OK)
    assert status == comparison.BLOCKED and "번호 없음" in said
    assert way.approve(report).status_code == 200 and way.run(a=OK)[0] == 0
    way.damage("r2")
    assert way.run(a=OK)[0] == comparison.BLOCKED
    way.damage()
    assert way.run(a=OK)[0] == 0 and way.run(a=OK, ng=OK)[0] == comparison.BLOCKED


def test_more_photos_that_neither_release_judges_wait(way):
    approved(way, neither=["a.png"])
    assert way.run(neither=["a.png"])[0] == 0
    status, (report,), _ = way.run(neither=["a.png", "ng.png"])
    assert status == comparison.BLOCKED
    assert any("1장에서 2장으로 늘었습니다" in line for line in report["notices"]), report["notices"]


@om(33, "records whose number is damaged text become one record, and a second one goes on under the approval of the first")
def test_two_records_with_a_damaged_number_are_two(way):
    way.damage(b"\xff1")
    approved(way)
    way.damage(b"\xff1", b"\xfe1")
    status, (report,), _ = way.run()
    assert status == comparison.BLOCKED, (report["result"], report["unreadRecords"])


def test_no_comparison_is_approved_only_as_such(way, tmp_path):
    assert tool(way.data, "missing", NEXT, "comparison_failed", "--cause", tmp_path / "none") == comparison.BLOCKED
    report = way.client.get(PAGE).json()["reports"][0]
    assert report["withoutComparison"] and way.approve(report).status_code == 200
    way.damage("r1")
    assert way.run()[0] == way.run(a=OK)[0] == comparison.BLOCKED


# ---------------------------------------------------------------- 2: read as an approval that is none

def change(path, **fields):
    path.write_text(json.dumps(json.loads(path.read_text(encoding="utf-8")) | fields), encoding="utf-8")


@pytest.mark.parametrize("spoil", ["bytes", "cut", "folder", "another report", "another name", "another release", "no person",
                                   "bool", "negative", "deep"])
def test_what_is_no_approval_is_none_on_the_terminal_and_on_the_page(way, spoil):
    report = approved(way, a=OK)
    path, = way.files()
    whole = path.read_text(encoding="utf-8")
    if spoil == "bytes":
        path.write_bytes(b"\xff\x00")
    elif spoil == "cut":
        path.write_text(whole[:-9], encoding="utf-8")
    elif spoil == "folder":
        path.unlink()
        path.mkdir()
    elif spoil == "another report":
        change(path, report="20260101T000000000000Z-aaaaaaaaaaaa")
    elif spoil == "another name":
        path.rename(path.with_name("20260101T000000000000Z-aaaaaaaaaaaa.approval.json"))
    elif spoil == "another release":
        change(path, next="b" * 40)
    elif spoil == "no person":
        change(path, by=None)
    elif spoil == "deep":
        path.write_text("[" * 200_000, encoding="utf-8")
    else:
        covers = json.loads(whole)["covers"]
        entry = json.loads(covers[-1])
        entry[1][0][2] = True if spoil == "bool" else -1
        change(path, covers=[*covers[:-1], json.dumps(entry)])
    status, (later,), said = way.run(a=OK)
    assert status == comparison.BLOCKED and later["approval"] is None
    if spoil != "another release":
        assert path.name in said or spoil == "another name"
        shown, = [row for row in way.client.get(PAGE).json()["reports"] if row["id"] == report["id"]]
        assert shown["approval"] is None
    # The way out: the new report can be approved, and the switch goes on beside the damaged file.
    assert way.approve(later).status_code == 200 and way.run(a=OK)[0] == 0


def test_a_damaged_approval_can_be_given_again(way):
    report = approved(way, a=OK)
    path, = way.files()
    path.write_text("{")
    assert way.approve(report).status_code == 200 and way.run(a=OK)[0] == 0
    assert way.approve(report).status_code == 409


def test_the_form_without_counts_is_read_as_no_more_than_it_is(way):
    def published():
        for path in way.files():
            covers = [item for item in json.loads(path.read_text(encoding="utf-8"))["covers"] if len(json.loads(item)) == 6]
            change(path, covers=covers)

    approved(way, a=OK)
    published()
    assert way.run(a=OK)[0] == 0
    assert way.run(a=OK, neither=["ng.png"])[0] == comparison.BLOCKED
    way.damage("r1")
    status, (report,), said = way.run(a=OK)
    assert status == comparison.BLOCKED and f"--approve-comparison \"$PWD\" {report['id']}" in said
    assert any(report["id"] in line and "MV_DATA" in line for line in report["notices"])   # the page says it too
    assert way.approve(report).status_code == 200   # as the new tool at the terminal writes it
    assert way.run(a=OK)[0] == 0


# ---------------------------------------------------------------- 3: no way out

def test_the_command_of_the_notice_arrives_as_the_tool_reads_it(way, tmp_path):
    """Pasted in the installation folder: the tool of the new release, its option, the checkout and the report."""
    line = comparison._legacy_notice("HEAD", "20260101T000000000000Z-aaaaaaaaaaaa")
    line = line[line.index('MV_DATA="$MV_DATA"'):]
    checkout = tmp_path / "설치 폴더"
    (checkout / "deploy").mkdir(parents=True)
    (checkout / "deploy/upgrade").write_text('printf "%s\\n" "$MV_DATA" "$@"\n')
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@localhost", "-C", str(checkout)]
    for command in (["init", "-q"], ["add", "."], ["commit", "-qm", "x"]):
        subprocess.run([*git, *command], check=True)
    done = subprocess.run(["bash", "-c", line], cwd=checkout, env={"PATH": "/usr/bin:/bin", "MV_DATA": "/data 폴더"},
                          capture_output=True, text=True)
    assert done.stdout.splitlines() == ["/data 폴더", "--approve-comparison", str(checkout),
                                        "20260101T000000000000Z-aaaaaaaaaaaa"], done.stderr


def test_a_removed_project_can_be_approved_away(way):
    approved(way, a=OK)
    folder, = (way.data / "projects").glob("*/project.json")
    away = way.data.parent / "removed"
    shutil.move(folder.parent, away)
    before = way.data.parent / "empty.json"
    before.write_text(json.dumps(dict(models=[], blocks=[], next=NEXT, capturedAt=comparison.now(), device="cpu")))
    assert tool(way.data, "compare", before) == comparison.BLOCKED
    assert any(line.startswith("업그레이드 대조 · ") and "0장으로 줄었습니다" in line   # by the names people gave (OM28)
               for line in comparison.recent(way.data)[0]["notices"])
    report = way.client.get(PAGE).json()["reports"][0]
    assert way.approve(report).status_code == 200
    assert tool(way.data, "compare", before) == 0


@om(34, "a damaged entry of the model list ends the whole comparison, only because its display name is looked up")
@pytest.mark.parametrize("body", ["{", "[1]", '{"created_at":"yesterday"}'])
def test_a_display_name_that_cannot_be_read_ends_no_comparison(way, body):
    path, = way.data.glob("projects/*/v2/catalog.sqlite")
    model = comparison.in_use(way.data)[0]["model"]
    with closing(sqlite3.connect(path, isolation_level=None)) as db:
        bare(db)
        db.execute("create table if not exists jobs(id text primary key, body text)")
        db.execute("delete from jobs where id=?", (model,))
        columns = [row[1] for row in db.execute("pragma table_info(jobs)")]
        db.execute(f"insert into jobs({','.join(columns)}) values({','.join('?' * len(columns))})",
                   [dict(id=model, body=body).get(name, 0) for name in columns])
    try:
        status, _, said = way.run()
    except (AttributeError, TypeError) as exc:   # ``main`` lets these through: the tool ends with a traceback
        pytest.fail(repr(exc))
    assert status == 0, said


# ---------------------------------------------------------------- the neighbours of OM29, OM30 and OM32

@pytest.mark.parametrize("asks", [1, 2, 3])
def test_a_stop_after_any_rule_loses_nothing_and_the_next_start_counts(tmp_path, asks):
    directory = project(tmp_path, "p1")
    earlier_release(directory, rules=4)
    asked = []

    def stop():
        asked.append(1)
        return len(asked) >= asks

    with pytest.raises(carried.Stopped):
        carried.ensure(opened(directory), stop=stop)
    assert len(asked) == asks and not carried.ready(opened(directory))
    carried.ensure(opened(directory), stop=lambda: False)
    assert carried.ready(opened(directory))


@pytest.mark.parametrize("code, says", [(errno.EPERM, "권한"), (errno.ENOENT, "찾을 수 없습니다"), (errno.EIO, "확인하십시오"),
                                        (errno.ENOTCONN, "연결")])
def test_the_other_causes_name_a_step_that_can_help(monkeypatch, code, says):
    causes, message = refused_copy(monkeypatch, code)
    assert causes == ["unavailable"] and says in message and "서비스를 다시 시작" not in message, message


@linux
@om(35, "a stop refused by a backup that a person runs asks for the state of the scheduled one, which is inactive")
def test_a_stop_beside_a_backup_run_by_hand_names_that_backup(service):  # noqa: F811
    root, env, tmp = service
    executable(tmp / "bin/hold", '#!/bin/bash\ntouch "$REACHED"\nfor n in {1..300}; do [[ -e $REACHED ]] || exit 0; sleep .1; done\n')
    with subprocess.Popen(["bash", "deploy/backup", "--stop-service", str(tmp / "a.tar.gz")], cwd=root,
                          env={**env, "VISION_AI_PYTHON": str(tmp / "bin/hold")}) as backup:
        try:
            deadline = time.monotonic() + 30
            while not (tmp / "reached").exists():
                assert backup.poll() is None and time.monotonic() < deadline
                time.sleep(.05)
            refused = script(service, "teamctl", "stop")
        finally:
            (tmp / "reached").unlink(missing_ok=True)
    assert refused.returncode and "deploy/backup" in refused.stderr, refused.stderr
