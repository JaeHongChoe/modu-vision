"""Sixth reading of the open marks: the repairs of OM33, OM34 and OM35 and their neighbours. Every run goes through the commands
of deploy/upgrade and every approval through the route of the page.
OM numbers: docs/rebuild/crosscheck-openmarks-2026-12-30.md."""
import json
import shutil
import sqlite3
import subprocess
import time
import unicodedata
from contextlib import closing
from pathlib import Path

import pytest

from backend import upgrade_comparison as comparison
from backend.tests.test_crosscheck_openmarks_fifth_2026_12_31 import (OK, approved, bare, judged,  # noqa: F401
                                                                      team, way)
from backend.tests.test_crosscheck_openmarks_second_2026_12_31 import om
from backend.tests.test_install_guards import executable, linux, run as script, service, site  # noqa: F401
from backend.tests.test_upgrade_comparison import ledger

REPO = Path(__file__).resolve().parents[2]
THREE = b"\xff1", b"\xfe1", "바이트[ff 31]".encode()


def shown(report):
    row, = report["unreadRecords"]
    assert row["total"] == len(row["records"])
    return row["records"]


# ---------------------------------------------------------------- OM33: numbers that are no text, and text like their escape

def test_two_damaged_numbers_and_a_number_that_reads_like_the_escape_stay_three(way):
    way.damage(*THREE)
    status, (report,), said = way.run()
    assert status == comparison.BLOCKED and "기록 3건" in said
    names = shown(report)
    assert len(set(names)) == 3 and all(name in said for name in names)     # page and terminal tell the three apart
    assert way.approve(report).status_code == 200
    path, = way.files()
    assert json.loads(path.read_text(encoding="utf-8"))["unread"][0]["records"] == names
    assert way.run()[0] == 0


@pytest.mark.parametrize("gone", range(3))
@pytest.mark.parametrize("new", [*THREE, b"\xfd1", "\ufffd1".encode(), "번호 없음".encode(), None])
def test_another_record_in_the_place_of_an_approved_one_waits_and_is_named(way, gone, new):
    left = [name for name in THREE if name != THREE[gone]]
    if new in left:
        new = THREE[gone]
    way.damage(*THREE)
    before = shown(approved(way))
    way.damage(*left, new)
    status, (report,), said = way.run()
    if new == THREE[gone]:
        assert status == 0
        return
    added, = set(shown(report)) - set(before)
    assert status == comparison.BLOCKED and any("1건" in line and added in line for line in report["notices"]), said


def test_every_number_has_its_own_text_and_the_text_leads_back_to_the_bytes(way):
    """Also the escape of an escape, a number cut inside a letter, one with a zero byte and one that only looks like another."""
    numbers = [bytes([n]) for n in range(256)] + [b"r1\0a", b"r1\0b", "가".encode()[:2], "r\u200b1".encode(), "r\u202e1".encode()]
    escaped = THREE[0]
    for _ in range(4):
        escaped = comparison._record_number(escaped).encode()
        numbers.append(escaped)
    way.damage(*numbers)
    _, (report,), _ = way.run()
    file = comparison.recent(way.data)[0]
    texts = file["models"][0]["unread"]
    assert len(set(texts)) == len(texts) == len(numbers) == report["unreadRecords"][0]["total"]
    assert {bytes.fromhex(text[4:-1]) if text.startswith("바이트[") else text.encode() for text in texts} == set(numbers)


@om(38, "numbers that differ in spaces or in composed letters look the same on the page")
def test_numbers_that_look_the_same_are_told_apart_on_the_page(way):
    """A browser shows several spaces as one, and letters composed or not in one shape."""
    way.damage(b"\xff1", unicodedata.normalize("NFD", "바이트[ff 31]").encode(), b" r1", b"r1", b"r  1", b"r 1")
    names = shown(way.run()[1][0])
    assert len({" ".join(unicodedata.normalize("NFC", name).split()) for name in names}) == len(names), names


@om(36, "two unreadable records whose numbers have the same bytes are counted as one, and the second goes on")
def test_two_records_with_the_same_number_are_two(way):
    """One flipped bit in the header of a row makes its number a blob, and the key of the table then holds it twice."""
    way.damage("r1")
    approved(way)
    with ledger(way.data) as db:
        db.execute("insert into decisions(id,at,body) values(?,'9999','{')", (b"r1",))
        assert db.execute("select count(*) from decisions where body='{'").fetchone() == (2,)
    status, (report,), _ = way.run()
    assert status == comparison.BLOCKED, (report["result"], report["unreadRecords"])


@om(37, "of two folders with one project number only the last one approved and compared counts")
def test_a_second_folder_of_the_project_does_not_hide_the_first(way):
    """A folder copied beside the project, as people keep one before they repair something."""
    from contextlib import redirect_stdout
    from io import StringIO

    from backend.tests.test_crosscheck_openmarks_fifth_2026_12_31 import PAGE
    from backend.tests.test_upgrade_comparison import check, tool

    way.damage("r1")
    assert [row["records"] for row in approved(way)["unreadRecords"]] == [["r1"]]
    assert way.run()[0] == 0
    _, (older,), _ = way.run(a=OK)
    assert older["result"] == "blocked"
    folder, = (path.parent for path in (way.data / "projects").glob("*/project.json"))
    copy = folder.with_name(folder.name + "-copy")
    shutil.copytree(folder, copy)
    terminal = StringIO()
    with redirect_stdout(terminal):
        assert check(way.data) == 5
    file = comparison.recent(way.data)[0]
    card = way.client.get(PAGE).json()["reports"][0]
    assert card["result"] == file["result"] == "blocked" and card["id"] == file["id"]
    for text in ("\n".join(file["notices"]), "\n".join(card["notices"]), terminal.getvalue()):
        assert all(word in text for word in (f"‘{folder.name}’", f"‘{copy.name}’", "사본", "projects 폴더 밖으로")), text
    for report in (older, card):
        assert way.approve(report).status_code == 409
        assert tool(way.data, "approve", report["id"]) == 5
    assert len(way.files()) == 1
    shutil.move(copy, way.data.parent / "removed")
    assert way.approve(card).status_code == 409
    way.damage("r1", "r2")
    status, (report,), _ = way.run()
    assert status == comparison.BLOCKED, (report["result"], report["unreadRecords"])


# ---------------------------------------------------------------- OM34: the display name

def catalogue(way, body):
    path, = way.data.glob("projects/*/v2/catalog.sqlite")
    model = comparison.in_use(way.data)[0]["model"]
    with closing(sqlite3.connect(path, isolation_level=None)) as db:
        bare(db)
        db.execute("create table if not exists jobs(id text primary key, body text)")
        db.execute("delete from jobs where id=?", (model,))
        columns = [row[1] for row in db.execute("pragma table_info(jobs)")]
        db.execute(f"insert into jobs({','.join(columns)}) values({','.join('?' * len(columns))})",
                   [dict(id=model, body=body).get(name, 0) for name in columns])


@pytest.mark.parametrize("body", [b"\xff\xfe{", b'{"displayName":"\xff"}', "7", '{"created_at":-1e300}', '{"recipe":[1]}',
                                  '{"displayName":{"a":1}}', '{"enhancement":7}', pytest.param("[" * 100_000, id="deep")])
def test_a_damaged_name_neither_ends_nor_excuses_the_comparison(way, body):
    """The name may come back or go between the runs: an approval stands for the counts and the numbers, not for the label."""
    way.damage("r1")
    catalogue(way, body)
    status, (report,), said = way.run(a=OK)
    assert status == comparison.BLOCKED and "새로 합격 1장" in said and shown(report) == ["r1"]
    assert way.approve(report).status_code == 200 and way.run(a=OK)[0] == 0
    assert way.run(a=OK, ng=OK)[0] == way.run(a=OK, neither=["ng.png"])[0] == comparison.BLOCKED
    catalogue(way, '{"displayName":"새 이름"}')
    assert way.run(a=OK)[0] == 0
    way.damage("r1", "r2")
    assert way.run(a=OK)[0] == comparison.BLOCKED


@om(39, "a model name with a wide or fixed space or a joined sign is reported as unreadable")
@pytest.mark.parametrize("name", ["라인\u00a01", "라인\u30001", "검사 👩\u200d🔧"])
def test_a_name_that_people_gave_is_not_called_unreadable(way, name):
    target, = comparison.in_use(way.data)
    path = f"/api/v2/projects/{target['project']}/models/{target['model']}"
    done = way.client.patch(path, json=dict(name=name))
    assert done.status_code == 200 and done.json()["name"] == name
    _, (report,), _ = way.run()
    assert not any("표시 이름을 읽을 수 없습니다" in line for line in report["notices"]), report["notices"]


@om(40, "a project name that is no text ends the comparison with a traceback")
def test_a_project_name_that_is_no_text_ends_no_comparison(way):
    path, = way.data.glob("projects/*/project.json")
    path.write_text(json.dumps(json.loads(path.read_text(encoding="utf-8")) | dict(name=7)), encoding="utf-8")
    try:
        way.run(a=OK)
    except AttributeError as exc:   # ``main`` lets it through; deploy/upgrade then reports ``comparison_failed``
        pytest.fail(repr(exc))


# ---------------------------------------------------------------- OM35: the refusal of a stop

@linux
def test_the_refused_stop_works_after_the_backup_it_names_and_the_guide_says_the_same(service):  # noqa: F811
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
    line = refused.stderr.strip()
    assert refused.returncode == 1 and "> " + line in (REPO / "docs/deploy.md").read_text(encoding="utf-8").splitlines()
    assert "modu-team-backup.service" in line and "deploy/backup --stop-service" in line and "deploy/teamctl stop을 다시" in line
    done = script(service, "teamctl", "stop")
    assert done.returncode == 0, done.stderr
