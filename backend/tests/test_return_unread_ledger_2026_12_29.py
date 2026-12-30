"""A return whose new ledger cannot be read, or not all of it (R203).

Which copies in the pass folders the kept data supports is known from that ledger only. When it cannot be read the return
names every registered output folder and says what a person does, before the consent and after it."""
from contextlib import closing
import json
import shutil
import sqlite3
import subprocess
import sys

import pytest

from backend import upgrade_return as undo
from backend.api.v2 import live_copies as live
from backend.tests.output_copies import publish, pytestmark, site  # noqa: F401
from backend.tests.test_return_copies_2026_12_24 import BESIDE, LEDGER, RUN, Return, ledger, name

KNOWN, SINCE = (live.PASS, live.PASS), (live.PASS, None)
STOP = "이 합격 폴더의 부품을 더 넘기지 마십시오. 모든 파일을 화면의 사진과 하나씩 대조할 때까지 합격 폴더 전체를 재검으로 취급하십시오."
LAST = "판정 기록을 읽지 못한 프로젝트 {}개의 합격 폴더 전체를 재검으로 취급하고 모든 파일을 화면의 사진과 대조하십시오."
FOLDERS = "inspection-folders.sqlite"


def wreck(path, how="closed"):
    """closed: no page can be read. missing: no file. row: one row says no file name. table: the list is gone."""
    if how == "closed":
        path.write_bytes(b"\0" * 4096 + b"damaged" * 1000)
    elif how == "missing":
        path.unlink()
    else:
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("update copy_files set name=cast(x'ff' as text) where pid=2" if how == "row" else "drop table copy_files")


def page(path, table):
    """One page in the middle of the table is overwritten."""
    with closing(sqlite3.connect(path)) as db:
        size = db.execute("pragma page_size").fetchone()[0]
        numbers = [number for number, in db.execute("select pageno from dbstat where name=? and pagetype='leaf' order by pageno", (table,))]
    with path.open("r+b") as stream:
        stream.seek((numbers[len(numbers) // 2] - 1) * size)
        stream.write(b"\xff" * size)


def back(made):
    """(the text before the consent, the notes after the return, what is written in the installation)."""
    rows = undo.losses(made.data)
    _, notes = undo.put_back(made.data, made.checkout, undo.loss_digest(rows))
    written = [path.read_text(encoding="utf-8") for path in (made.checkout / undo.NOTES).glob("*.txt")]
    return "\n".join(undo.loss_text(rows)), "\n".join(notes), "".join(written)


def beside(made):
    """A second project whose ledger is whole, with one copy that the kept data does not know."""
    ledger(made.kept, {}, project="beside", run=BESIDE)
    with closing(sqlite3.connect(made.kept / LEDGER.format("beside"))) as db, db:
        db.execute("insert into decisions values(?,'today',?)", (f"{BESIDE}-4", json.dumps(dict(name="image.jpg", verdict=live.PASS))))
    publish(made.site, live.PASS, name(4, BESIDE))
    ledger(made.data, {4: KNOWN}, project="beside", run=BESIDE)


@pytest.mark.parametrize("install", [False, True], ids=["kept copy", "from a backup"])
@pytest.mark.parametrize("projects", [1, 2])
@pytest.mark.parametrize("folders", ["readable", "damaged", "missing"])
@pytest.mark.parametrize("damage", ["closed", "missing"])
def test_the_return_names_the_folders_it_cannot_vouch_for(site, monkeypatch, damage, folders, projects, install):  # noqa: F811
    made = Return(site, monkeypatch, {1: SINCE}, install=install)
    if projects == 2:
        beside(made)
    wreck(made.data / LEDGER.format("sample"), damage)
    if folders != "readable":
        wreck(made.data / FOLDERS, {"damaged": "closed"}.get(folders, folders))
    asked, told, written = back(made)
    assert made.places(1) == [live.PASS], "nobody knows of this copy"
    for text in asked, told, written:
        assert "비교하지 못한 프로젝트가 1개 있습니다" in text and "- sample · projects/sample/v2/line-decisions.sqlite · " in text
        assert f"- {made.out}/합격 · 보관함 · 프로젝트 sample" in text and STOP in text
        assert ("등록한 출력 폴더의 목록(inspection-folders.sqlite)도 읽을 수 없어" in text) == (folders != "readable")
        assert ("관리 → 서버 폴더에서 출력 폴더의 경로를 확인하십시오" in text) == (folders != "readable")
        assert "프로젝트 beside" not in text
    last, = [line for line in told.splitlines() if line.startswith("last 라인 입력")]
    assert LAST.format(1) in last
    if projects == 2:
        assert name(4, BESIDE) in asked and name(4, BESIDE) in written, "it is named, also where nobody can say its folder"
    if projects == 2 and folders == "readable":   # one project holds no other back
        assert not (made.out / live.PASS / name(4, BESIDE)).exists() and (made.out / live.REVIEW / name(4, BESIDE)).is_file()


def test_no_list_of_folders_anywhere_is_said_as_it_is(site, monkeypatch):  # noqa: F811
    made = Return(site, monkeypatch, {1: SINCE})
    wreck(made.data / LEDGER.format("sample"))
    for root in made.data, made.kept:
        wreck(root / FOLDERS)
    text = "\n".join(undo.loss_text(undo.losses(made.data)))
    assert "도 읽을 수 없어(읽을 수 없음(DatabaseError)) 어느 폴더인지 모두 적지 못합니다" in text and STOP in text
    assert str(made.out) not in text


@pytest.mark.parametrize("copies", ["watch", "per verdict"])
@pytest.mark.parametrize("how, said", [
    ("row", "사본 목록이 손상됨 · 읽지 못한 행 1개 · 읽은 행 2개로만 비교함"),
    ("table", "사본 목록이 손상됨")])
def test_a_ledger_damaged_in_part_is_judged_by_the_rest(site, monkeypatch, how, said, copies):  # noqa: F811
    made = Return(site, monkeypatch, {pid: SINCE for pid in (1, 2, 3)})
    path = made.data / LEDGER.format("sample")
    if copies == "per verdict":
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("update copy_files set snapshot='20261229-1'")
        (made.out / "20261229-1").mkdir()
        shutil.move(made.out / live.PASS, made.out / "20261229-1" / live.PASS)
    wreck(path, how)
    text = "\n".join(undo.loss_text(undo.losses(made.data)))
    assert f"- sample · projects/sample/v2/line-decisions.sqlite · {said}" in text and STOP in text
    place = f"{made.out}/20261229-1/합격/" if copies == "per verdict" else f"{made.out}/합격/"
    assert (f"- {place}{name(1)}" in text) == (f"- {place}{name(3)}" in text) == (how == "row")
    assert name(2) not in text
    if copies == "per verdict":
        assert "날짜별 폴더의 합격 폴더도 해당합니다" in text


def test_a_damaged_page_hides_only_its_own_rows(site, monkeypatch):  # noqa: F811
    made = Return(site, monkeypatch, {1: SINCE})
    path = made.data / LEDGER.format("sample")
    with closing(sqlite3.connect(path)) as db, db:
        db.executemany("""insert into copy_files(run,pid,snapshot,folder,name,photo,label,published,at)
                          values(?,?,'','보관함',?,'image.jpg','합격',1,'')""", [(RUN, pid, name(pid)) for pid in range(2, 1001)])
        if "ENABLE_DBSTAT_VTAB" not in {row[0] for row in db.execute("pragma compile_options")}:
            pytest.skip("this SQLite cannot say where a page is")
    page(path, "copy_files")
    copies, lost = undo._copies_now(path, made.kept / LEDGER.format("sample"))
    assert lost["why"] == "사본 목록이 손상됨" and 0 < lost["count"] < 200 and lost["count"] + lost["read"] == 1000
    assert len(copies) == lost["read"] and {copy["pid"] for copy in copies} >= {1, 1000}


def test_nothing_is_said_about_a_ledger_that_can_be_read(site, monkeypatch):  # noqa: F811
    made = Return(site, monkeypatch, {1: SINCE, 2: KNOWN})
    texts = back(made)
    assert not any("비교하지 못한 프로젝트" in text or STOP in text or "대조하십시오" in text for text in texts)
    assert (made.places(1), made.places(2)) == ([live.REVIEW], [live.PASS])


def test_a_project_that_never_had_a_ledger_is_not_named(site, monkeypatch):  # noqa: F811
    made = Return(site, monkeypatch, {1: KNOWN})
    for root in made.data, made.kept:
        (root / "projects/new/v2").mkdir(parents=True)
        (root / "projects/new/project.json").write_text('{"id": "new", "name": "new"}')
    assert "비교하지 못한 프로젝트" not in "\n".join(undo.loss_text(undo.losses(made.data)))


def test_a_return_that_was_cut_short_still_says_it(site, monkeypatch):  # noqa: F811
    made = Return(site, monkeypatch, {1: SINCE})
    wreck(made.data / LEDGER.format("sample"))
    rows, whole = undo.losses(made.data), undo._exchange

    def cut(*given):
        whole(*given)
        raise KeyboardInterrupt
    with monkeypatch.context() as patch, pytest.raises(KeyboardInterrupt):
        patch.setattr(undo, "_exchange", cut)
        undo.put_back(made.data, made.checkout, undo.loss_digest(rows))
    _, notes = undo.put_back(made.data, made.checkout)
    assert STOP in notes and any(note.startswith("last ") and LAST.format(1) in note for note in notes)


def test_what_the_tool_prints_before_the_consent(site, monkeypatch):  # noqa: F811
    """The command that deploy/upgrade runs, with its real output."""
    made = Return(site, monkeypatch, {1: SINCE})
    wreck(made.data / LEDGER.format("sample"))
    done = subprocess.run([sys.executable, "-m", "backend.upgrade_return", "losses", made.data], capture_output=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    assert STOP in done.stdout and f"- {made.out}/합격 · 보관함 · 프로젝트 sample" in done.stdout
    assert "digest " in done.stdout, "so the return is asked about"
