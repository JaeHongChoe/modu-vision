"""After a restore nothing repeats a number, and no held pass leaves as a copy (docs/rebuild/restore-seams-2026-12-29.md).

The three cases of the reader are in test_crosscheck_merge_return_2026_12_29.py, those of a return beside the other cases of
a return (test_upgrade_return_losses_2026_12_24.py, test_return_copies_2026_12_24.py)."""
from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3
import time
from types import SimpleNamespace
from xml.etree import ElementTree
import zipfile

import pytest

from backend import restore_notices, team_photo_inventory, team_restore
from backend.api.v2 import decision_records, live_copies, photo_pages, report_files, restored_passes, store, watch
from backend.api.v2.report_tables import Table
from backend.tests.test_api_v2 import png
from backend.tests.test_carried_decisions import run_id
from backend.tests.test_crosscheck_merge_return_2026_12_29 import sorting  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401  (fixture)
from backend.tests.test_notice_follow_2026_12_23 import drain
from backend.tests.test_one_verdict_at_every_exit import PASS, REJECT, REVIEW
from backend.tests.test_restore_followup import isolated, until  # noqa: F401  (fixture)
from backend.tests.test_restored_passes_2026_12_24 import (  # noqa: F401  (fixture)
    FIRST_CLASS, backed_up, case, held, held_names, passed_by_a_person, restored, resumed, said_by_a_person, sorted_by_a_person,
    sorted_photo,
)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)
from backend.tests.test_waiting_pass_outputs_2026_12_22 import percent

DAY = 86_400_000


# ------------------------------------------------------------------------------------------------ the numbers

def saved(root, *, queues=("outbox", "mail_outbox"), last=7):
    """The data of a server with one project, one inspection and this last delivery number."""
    v2 = root / "projects/line-1/v2"
    (v2 / "inspections/run").mkdir(parents=True)
    with closing(sqlite3.connect(v2 / decision_records.FILE)) as db, db:
        db.execute("create table decisions(id text primary key, at text, body text)")
        db.execute("insert into decisions values('run-1','1','{}')")
        db.execute("create table decision_revisions(id text primary key, revision integer not null)")
        db.execute("insert into decision_revisions values('run-1',5)")
        for name in queues:
            db.execute(f"create table {name}(id integer primary key autoincrement, body text)")
            db.execute("insert into sqlite_sequence values(?,?)", (name, last))
    with closing(sqlite3.connect(v2 / "inspections/run/run.sqlite")) as db, db:
        db.execute("create table photos(id integer primary key, decision text, reviewer text, reviewedAt text)")
        db.execute("insert into photos(id) values(1)")
    return root


def first_numbers(root):
    with closing(sqlite3.connect(root / "projects/line-1/v2" / decision_records.FILE)) as db:
        return {**dict(db.execute("select name,last from restored_numbers")),
                "revision": db.execute("select floor from restored_revision").fetchone()[0],
                "photo": db.execute("select first from restored_runs").fetchone()[0]}


@pytest.fixture
def at(monkeypatch):
    """The clock of the restore: so many days after now."""
    real = time.time()

    def moved(days):
        monkeypatch.setattr(restore_notices, "time", SimpleNamespace(time=lambda: real + days * 86400))
        return int(real * 1000) + days * DAY
    return moved


@pytest.mark.parametrize("queues", (("outbox", "mail_outbox"), ("outbox",), ()), ids=("both queues", "no mail", "no queue"))
def test_every_ledger_keeps_the_first_numbers_of_its_restore(tmp_path, at, queues):
    """No address stands in this ledger, and an early one has no queue."""
    root, now = saved(tmp_path / "data", queues=queues), at(0)
    restore_notices.apply(root)
    numbers = first_numbers(root)
    assert set(numbers) == {"outbox", "mail_outbox", "revision", "photo"}
    assert all(now + restore_notices.AHEAD <= number < 10**13 for number in numbers.values()), "13 digits"
    with closing(sqlite3.connect(root / "projects/line-1/v2" / decision_records.FILE)) as db, db:
        for name in queues:   # also for the previous release after a return, which does not know the kept number
            assert db.execute(f"insert into {name}(body) values('{{}}')").lastrowid > numbers[name]


def test_a_second_restore_of_one_backup_repeats_nothing_also_when_its_numbers_lie_ahead_of_the_clock(tmp_path, at):
    """The backup is of a server that was restored itself: its numbers are two days ahead of every clock."""
    root = saved(tmp_path / "data")
    at(0)
    restore_notices.apply(root)
    of_the_backup = first_numbers(root)
    places = []
    for name, days in (("first", 1), ("second", 2)):
        places.append(tmp_path / name)
        shutil.copytree(root, places[-1])
        at(days)
        restore_notices.apply(places[-1])
    first, second = map(first_numbers, places)
    for kind in ("outbox", "mail_outbox", "photo"):
        assert of_the_backup[kind] < first[kind] and first[kind] + DAY <= second[kind], kind
    assert of_the_backup["revision"] < first["revision"] < second["revision"]


@pytest.mark.usefixtures("opened_release")
def test_a_skipped_photo_after_the_restore_gets_a_number_the_original_server_never_used(sorting):  # noqa: F811
    live = sorting
    live.arrives("first.png", 1, 1)
    backed_up(live)
    live.ends()
    resumed(live)
    (live.inbox / "again.png").write_bytes(png(dot=1))   # the same bytes: skipped, and recorded

    def skipped():
        with decision_records.connection(live.receiver.directory) as db:
            return [identifier for identifier, in db.execute("select id from mes.decisions where id like '%-skip-%'")]

    until(skipped)
    identifier, = skipped()
    assert int(identifier.rpartition("-")[2]) == live.first
    folder = live.receiver.directory / "inspections" / run_id(live.run)
    with closing(sqlite3.connect(folder / "run.sqlite")) as db:
        assert watch.duplicate_frames(db)["skipped"] == 1, "one file was skipped, whatever its number"
    live.arrives("other.png", 5, live.first)


def test_a_workbook_shows_every_digit_of_a_photo_number_of_a_restored_server(tmp_path):
    """Without a number format a sheet shows 1.77E+12, and a narrow column shows #### for it."""
    number = 1_770_000_000_123
    rows = [[n, "a.png"] for n in range(1, 150)] + [[number, "b.png"]]
    report_files.write_xlsx(tmp_path / "report.xlsx", [Table("사진별 판정", ("번호", "사진"), rows)])
    space = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with zipfile.ZipFile(tmp_path / "report.xlsx") as book:
        sheet, styles = (ElementTree.fromstring(book.read(f"xl/{name}.xml")) for name in ("worksheets/sheet1", "styles"))
    cells = {cell.findtext(f"{space}v"): cell.get("s") for cell in sheet.iter(f"{space}c")}
    formats = [style.get("numFmtId") for style in styles.find(f"{space}cellXfs")]
    assert formats[int(cells[str(number)])] == "1" and formats[int(cells["1"])] == "0"   # 1: all digits, no separator
    assert float(sheet.find(f"{space}cols")[0].get("width")) >= len(str(number)) + 2


# ------------------------------------------------------------------------------------------------ the copies

def places(live, name):
    """The verdict folders with a copy of this photo, of the watch and of every copy asked for."""
    return sorted(path.parent.name for path in live.out.rglob(f"*{name}")
                  if not any(part.startswith(".") for part in path.relative_to(live.out).parts))


def settled(live):
    live_copies.settle(live.project, wait=None, join=True)
    drain(live)


def copied(live):
    return live.api.post(live.run + "/copy", json=dict(folder="sorted")).raise_for_status().json()


def shown(live, name):
    return next(row["verdict"] for row in live.api.get(live.run + "/photos").raise_for_status().json()["items"]
                if row["name"] == name)


def decided(live, name, word):
    from backend.tests import test_crosscheck_verdict as stand
    row, = [row for row in live.api.get(live.run + "/photos").raise_for_status().json()["items"] if row["name"] == name]
    stand.decide(live.api, live.run, live.api.get(live.run).json(), row["id"], word, row["decisionRevision"], override=True,
                 visibleMs=700).raise_for_status()


@pytest.mark.usefixtures("opened_release")
def test_a_photo_that_lay_in_the_folder_is_copied_as_a_re_check_until_a_person_passes_it(sorting):  # noqa: F811
    live = sorting
    live.arrives("first.png", 1, 1)
    until(lambda: places(live, "first.png") == [PASS])
    backed_up(live)
    live.ends()
    (live.inbox / "lay.png").write_bytes(png(dot=2))   # the original server judged it after the backup
    resumed(live)
    until(lambda: places(live, "lay.png"))
    settled(live)
    assert places(live, "lay.png") == [REVIEW] and held_names(live) == ["lay.png"]
    assert shown(live, "lay.png") == "OK", "the page shows the verdict it showed"
    decided(live, "lay.png", "OK")
    settled(live)
    until(lambda: places(live, "lay.png") == [PASS])
    assert held(live) is None and places(live, "first.png") == [PASS]


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("known", ("by the list", "by the receipt of an earlier version"))
def test_what_lay_in_the_pass_folder_stays_and_a_copy_asked_for_now_is_a_re_check(sorting, known):  # noqa: F811
    live = sorting
    live.arrives("first.png", 1, 1)
    until(lambda: places(live, "first.png") == [PASS])
    live.ends()
    before = copied(live)
    assert places(live, "first.png") == [PASS] * 2
    if known != "by the list":
        with decision_records.connection(live.receiver.directory) as db:
            db.execute("delete from mes.copy_files")
    backed_up(live)
    restored(live)
    for upgrade in (False, True):   # nor does a start take it out, the first one of another version neither
        _restart(live.project, upgrade=upgrade)
        settled(live)
        assert places(live, "first.png") == [PASS] * 2
    answer = copied(live)
    assert answer["copied"] == {REVIEW: 1} and (before["restoredHeld"], answer["restoredHeld"]) == (0, 1)
    settled(live)
    assert places(live, "first.png") == [REVIEW, PASS, PASS] and shown(live, "first.png") == "OK"
    decided(live, "first.png", "NG")
    settled(live)
    until(lambda: places(live, "first.png") == [REJECT] * 3)
    decided(live, "first.png", "OK")
    settled(live)
    until(lambda: places(live, "first.png") == [PASS] * 3)


@pytest.mark.usefixtures("opened_release")
def test_a_pass_that_waited_for_its_second_person_stays_out_when_the_setting_goes(sorting):  # noqa: F811
    live = sorting
    live.arrives("first.png", 1, 1)
    decided(live, "first.png", "NG")
    decided(live, "first.png", "OK")
    percent(live.api, live.base, 100)
    settled(live)
    until(lambda: places(live, "first.png") == [REVIEW])
    live.ends()
    backed_up(live)
    restored(live)
    percent(live.api, live.base, 0)
    settled(live)
    _restart(live.project)
    settled(live)
    assert places(live, "first.png") == [REVIEW] and held_names(live) == ["first.png"]
    assert copied(live)["restoredHeld"] == 1 and places(live, "first.png") == [REVIEW] * 2


@pytest.mark.usefixtures("opened_release")
def test_the_class_of_a_restored_sorting_inspection_is_copied_after_a_person_named_it(sorting):  # noqa: F811
    live = sorting
    live.ends()
    live.number = 1
    sorted_photo(live)
    backed_up(live)
    restored(live)
    assert (copied(live)["copied"], places(live, "part.png")) == ({REVIEW: 1}, [REVIEW])
    sorted_by_a_person(live, "OK")
    settled(live)
    answer = copied(live)   # (no copy of a sorting inspection is moved later: a new one is asked for)
    assert (answer["copied"], answer["restoredHeld"]) == ({FIRST_CLASS: 1}, 0)
    assert places(live, "part.png") == sorted([FIRST_CLASS, REVIEW])


# ------------------------------------------------------------------------------------------------ the overview

def test_a_project_without_an_address_names_the_passes_that_wait(case):  # noqa: F811
    passed_by_a_person(case)
    backed_up(case)
    restored(case)
    with decision_records.connection(case.receiver.directory) as db:
        db.execute("delete from mes.hook")
        db.execute("delete from mes.outbox")
    sent = len(case.receiver.sent)   # up to here an address was there
    percent(case.api, case.base, 100)
    drain(case)
    assert held(case) is None, "it reads as a re-check"
    percent(case.api, case.base, 0)
    drain(case)
    assert held(case) == dict(count=1, reason=restored_passes.HELD, message=restored_passes.WITHOUT_ADDRESS.format(1),
                              items=[dict(decisionId=case.id, name="part.png", line=False, run=run_id(case.run), photoId=1)])
    assert len(case.receiver.sent) == sent
    said_by_a_person(case, PASS)
    drain(case)
    assert held(case) is None


# ------------------------------------------------------------------------------------------------ R74: a catalogue without tables

UNFINISHED = pytest.mark.parametrize("statements", ("", "create table other(id integer)"), ids=("empty", "another table only"))


def unfinished(root, statements):
    """What a server leaves that is stopped in the middle of creating a project."""
    v2 = root / "projects/line-0badc0de/v2"
    v2.mkdir(parents=True)
    with closing(sqlite3.connect(v2 / "catalog.sqlite")) as db, db:
        db.executescript(statements)
    (v2 / "catalog.sqlite").touch()
    return dict(id="0badc0de", project_dir=str(v2.parent), task="classification")


@UNFINISHED
def test_a_restore_ends_the_jobs_of_the_other_projects_beside_an_unfinished_one(tmp_path, capsys, statements):
    unfinished(tmp_path, statements)
    for name in ("a-line-11111111", "z-line-22222222"):   # one on each side of it, in whatever order they are read
        sound = tmp_path / "projects" / name / "v2"
        sound.mkdir(parents=True)
        with closing(sqlite3.connect(sound / "catalog.sqlite")) as db, db:
            db.executescript(photo_pages.SCHEMA)
            db.execute("insert into jobs(id,body,active,pending) values('j','{}',1,1)")
    team_restore.settle(tmp_path)
    assert [line for line in capsys.readouterr().out.splitlines() if "line-0badc0de" in line] == [
        "재확인 필요 · 프로젝트 line-0badc0de · 사진 목록에 작업 기록이 없어 중단 처리할 작업이 없습니다."]
    for name in ("a-line-11111111", "z-line-22222222"):
        with closing(sqlite3.connect(tmp_path / "projects" / name / "v2/catalog.sqlite")) as db:
            (body, active, pending), = db.execute("select body,active,pending from jobs")
        assert (json.loads(body)["last_state"], active, pending) == ("failed", 0, 0)


@UNFINISHED
def test_the_photo_inventory_names_an_unfinished_project_in_its_own_sentence(tmp_path, monkeypatch, statements):
    project = unfinished(tmp_path, statements)
    monkeypatch.setattr(store, "read_legacy", lambda project: {})
    with pytest.raises(ValueError, match="^재확인 필요 · 프로젝트 0badc0de · 사진 목록 정보 누락$"):
        with team_photo_inventory._catalogue(project):
            pass


def test_any_other_error_of_a_catalogue_still_ends_the_restore(tmp_path):
    unfinished(tmp_path, "")
    (tmp_path / "projects/line-0badc0de/v2/catalog.sqlite").write_bytes(b"no database" * 200)
    with pytest.raises(sqlite3.DatabaseError):
        team_restore.settle(tmp_path)
