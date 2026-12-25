"""A return and the copies in the pass folder that were made after the upgrade (R229).

The version that comes back never looks at a file that its own data does not know, also not when somebody rejects the photo
later. So such a copy leaves the pass folder also where the kept record is a pass, and its name is written down. The other
copies stay under the comparison that the version makes after its start, or that it does not make."""
from contextlib import closing
import json
import shutil
import sqlite3
from types import SimpleNamespace

import pytest

from backend import upgrade_return as undo
from backend.api.v2 import live_copies as live
from backend.tests.output_copies import pytestmark, publish, site  # noqa: F401
from backend.tests.test_return_copies_2026_12_24 import BESIDE, LEDGER, RUN, Return, ledger, name

KNOWN, SINCE = (live.PASS, live.PASS), (live.PASS, None)
AGAIN = ("되돌린 버전은 시작한 뒤 합격 폴더의 사본 {0}장을 다시 확인해 화면에 재검으로 표시된 사진의 사본을 뺍니다. 뺄 사본 1,000장에 약 "
         "4분이 걸리며, {0}장을 모두 빼더라도 최대 약 {1}분입니다. 확인이 끝날 때까지는 화면에 재검으로 표시된 사진의 "
         "사본이 합격 폴더에 남아 있을 수 있으므로, 그동안 합격 폴더만 보고 부품을 넘기지 마십시오.")
NEVER = ("되돌린 버전은 합격 폴더의 사본을 다시 확인하지 않습니다. 화면에 재검으로 표시된 사진의 사본이 합격 폴더에 있으면 직접 "
         "빼십시오. 파일 이름을 화면의 사진과 대조하는 일을 마칠 때까지는 프로젝트의 합격 폴더 전체를 재검으로 취급하십시오.")


def installed(site, monkeypatch, before, compares=True, **more):  # noqa: F811
    """``compares``: the version that comes back compares its copies after a start (None: that cannot be found out)."""
    made, whole = Return(site, monkeypatch, before, **more), undo.subprocess.run

    def run(command, **options):
        if command[:2] == ["git", "grep"]:
            return SimpleNamespace(returncode={True: 0, False: 1, None: 128}[compares])
        return whole(command, **options)
    monkeypatch.setattr(undo.subprocess, "run", run)
    return made


def names(made):
    """The lines of the files with names, or None: there is none."""
    files = list((made.checkout / undo.NOTES).glob("*-copies.txt"))
    assert len(files) < 2
    return files[0].read_text(encoding="utf-8").splitlines() if files else None


def give_back(made):
    rows = undo.losses(made.data)
    _, notes = undo.put_back(made.data, made.checkout, undo.loss_digest(rows))
    return rows, notes, [note.removeprefix("last ") for note in notes if note.startswith("last ")]


def test_a_copy_that_the_kept_data_does_not_know_leaves_and_is_named(site, monkeypatch, capfd):  # noqa: F811
    made = installed(site, monkeypatch, {1: SINCE, 2: KNOWN, 3: SINCE})
    publish(site, live.REJECT, name(7))   # nobody knows this one either, and it is in no pass folder
    ledger(made.kept, {}, project="beside", run=BESIDE)
    with closing(sqlite3.connect(made.kept / LEDGER.format("beside"))) as db, db:
        db.execute("insert into decisions values(?,'today',?)", (f"{BESIDE}-4", json.dumps(dict(name="image.jpg", verdict=live.PASS))))
    publish(site, live.PASS, name(4, BESIDE))
    ledger(made.data, {4: KNOWN}, project="beside", run=BESIDE)
    rows, notes, last = give_back(made)
    # deploy/upgrade shows the other output only when everything is put back.
    assert capfd.readouterr().err.splitlines() == [
        "합격 폴더에서 뺄 사본 3장을 옮깁니다. 서비스는 멈춰 있으며 1,000장에 약 2분이 걸립니다. 끝날 때까지 기다리십시오."]
    asked = "\n".join(undo.loss_text(rows))
    assert f"합격 폴더의 사본 3장을 뺍니다. {undo.NO_PASS['since']}" in asked and f"- {made.out}/{live.PASS}/{name(1)} → {live.REVIEW}" in asked
    assert [made.places(pid) for pid in (1, 2, 3, 7)] == [[live.REVIEW], [live.PASS], [live.REVIEW], [live.REJECT]]
    assert (made.out / live.REVIEW / name(4, BESIDE)).is_file() and not (made.out / live.PASS / name(4, BESIDE)).exists()
    assert sorted(names(made)) == sorted(
        f"{project}\t{made.out}/{live.PASS}/{file}\t{live.REVIEW}/{file}"
        for project, file in (("beside", name(4, BESIDE)), ("sample", name(1)), ("sample", name(3))))
    path, = (made.checkout / undo.NOTES).glob("*-copies.txt")
    assert last == ["업그레이드 이후에 만들어진 사본 3장은 이전 버전의 기록에 없어 재검 폴더로 옮겼습니다(beside 1장, sample 2장). 목록: "
                    f"{path}. 해당 부품은 다시 검사하십시오. 다른 판정 폴더의 사본은 기록에 없어도 그대로 두었습니다.", AGAIN.format(1, 1)]
    assert path.stat().st_mode & 0o777 == 0o600 and "이전 버전은" not in "\n".join(notes)


def test_a_second_return_moves_nothing_twice(site, monkeypatch):  # noqa: F811
    made = installed(site, monkeypatch, {1: SINCE, 2: KNOWN})
    give_back(made)
    made.asked.clear()
    before = names(made)
    # The same command once more, before anybody let go of the kept copy, and after that.
    undo.put_back(made.data, made.checkout)
    shutil.rmtree(made.data / undo.KEPT)
    with pytest.raises(undo.Refused):
        undo.put_back(made.data, made.checkout)
    assert made.asked == [] and names(made) == before and (made.places(1), made.places(2)) == ([live.REVIEW], [live.PASS])


def test_a_return_that_was_cut_short_still_names_every_copy(site, monkeypatch):  # noqa: F811
    made = installed(site, monkeypatch, {pid: SINCE for pid in (1, 2, 3)})
    rows, whole = undo.losses(made.data), undo.subprocess.run

    def cut(command, **options):
        if command[0] != "git" and "move" in command:
            asked = json.loads(options["input"])
            whole(command, **{**options, "input": json.dumps(dict(asked, rows=asked["rows"][:1]))})
            raise KeyboardInterrupt
        return whole(command, **options)
    with monkeypatch.context() as patch, pytest.raises(KeyboardInterrupt):
        patch.setattr(undo.subprocess, "run", cut)
        undo.put_back(made.data, made.checkout, undo.loss_digest(rows))
    assert names(made) is None
    undo.put_back(made.data, made.checkout)
    assert len(names(made)) == 3 and all(made.places(pid) == [live.REVIEW] for pid in (1, 2, 3))


@pytest.mark.parametrize("compares, said", [(True, [AGAIN.format(2, 1)]), (False, [NEVER]), (None, [
    "되돌린 버전이 사본을 다시 확인하는 버전인지 알 수 없으므로 다음 두 가지를 모두 적습니다.", AGAIN.format(2, 1), NEVER])],
    ids=["compares", "does not compare", "not known"])
def test_a_return_without_a_copy_made_since_moves_nothing(site, monkeypatch, compares, said):  # noqa: F811
    made = installed(site, monkeypatch, {1: KNOWN, 2: KNOWN}, compares)
    assert undo.after_start(made.data, undo.losses(made.data)) == said   # with the list, before the consent
    rows, _, last = give_back(made)
    assert not [row for row in rows if row["kind"] == undo.COPY] and not [asked for asked in made.asked if "rows" in asked]
    assert names(made) is None and last == said and made.places(1) == made.places(2) == [live.PASS]


@pytest.mark.parametrize("copies, minutes", [(250, "1"), (251, "2"), (1040, "5"), (300_000, "1,200")])
def test_the_longest_time_of_the_comparison_follows_the_number_of_copies(site, monkeypatch, copies, minutes):  # noqa: F811
    made = installed(site, monkeypatch, {1: KNOWN})
    monkeypatch.setattr(undo, "_listed_passes", lambda ledger: [dict(sure=True)] * copies)
    assert undo.after_start(made.data, []) == [AGAIN.format(f"{copies:,}", minutes)]


def test_the_longest_time_counts_the_moves_that_the_returned_version_has_waiting(site, monkeypatch):  # noqa: F811
    """It carries them out first, also where the return has moved the file already: 44 copies waited for 976 others."""
    made = installed(site, monkeypatch, {1: KNOWN})
    monkeypatch.setattr(undo, "_listed_passes", lambda ledger: [dict(sure=True)] * 44)
    with closing(sqlite3.connect(made.kept / LEDGER.format("sample"))) as db, db:
        db.executemany("insert into live_copy_returns(run,pid,publication,name,folder,state,at) values(?,?,'','a','보관함',?,'')",
                       [(RUN, pid, live.MOVED if pid > 976 else live.FAILED if pid % 2 else live.PENDING) for pid in range(1, 1500)])
    said, = undo.after_start(made.data, [])
    assert "약 4분이 걸리며, 이전 버전이 옮기려던 사본 976장을 먼저 처리하므로 44장을 모두 빼더라도 최대 약 5분입니다." in said


def test_nothing_is_said_about_a_comparison_where_no_copy_is_left(site, monkeypatch):  # noqa: F811
    made = installed(site, monkeypatch, {1: (live.REJECT, live.REJECT)}, None)
    assert give_back(made)[2] == [] and names(made) is None


def only_a_receipt(made, columns, row, table, queue=None, state=live.MOVED):
    """The kept data is of a release without the list. ``queue``: the first form of its queue, with one row in this table."""
    root = made.kept / "projects/sample/v2/inspections" / RUN
    root.mkdir(parents=True)
    with closing(sqlite3.connect(root / "run.sqlite")) as db, db:
        db.execute(f"create table {table}({columns})")
        db.execute(f"insert into {table} values({','.join('?' * len(row))})", row)
    with closing(sqlite3.connect(made.kept / LEDGER.format("sample"))) as db, db:
        db.execute("drop table copy_files")
        db.execute("drop table live_copy_returns")
        db.execute("create table live_copy_returns(run text, pid integer, name text, state text, primary key(run, pid))")
        db.execute("create table export_copy_returns(run text, pid integer, snapshot text, name text, state text, primary key(run, pid, snapshot))")
        if queue:
            db.execute(f"insert into {queue}(run,pid,name,state) values(?,1,?,?)", (RUN, name(1), state))


WATCH = "pid integer, copied integer, copiedLabel text"


@pytest.mark.parametrize("columns, row, table, ends", [
    ("pid integer, copied integer", (1, 1), "snapshots", live.PASS),   # up to 2026-12-16
    (WATCH, (1, 1, None), "snapshots", live.PASS),
    (WATCH, (1, 1, live.PASS), "snapshots", live.PASS),
    (WATCH, (1, 1, live.REVIEW), "snapshots", live.REVIEW),
    (WATCH, (1, 1, live.REJECT), "snapshots", live.REJECT),
    ("snapshot text, pid integer", ("", 1), "export_copies", live.PASS),
    ("snapshot text, pid integer, label text", ("", 1, live.REVIEW), "export_copies", live.REVIEW),
], ids=["no folder on record", "no folder said", "the pass folder", "another folder", "the reject folder", "a per-verdict copy",
        "a per-verdict copy elsewhere"])
def test_a_copy_that_only_a_receipt_knows_is_known(site, monkeypatch, columns, row, table, ends):  # noqa: F811
    """A release without the list. A copy that is on no receipt is unknown there as well; one that the receipt has in another
    folder goes there, because that release takes no copy out that it does not have in the pass folder (R269)."""
    made = installed(site, monkeypatch, {1: SINCE, 2: SINCE}, False)
    only_a_receipt(made, columns, row, table)
    rows, _, _ = give_back(made)
    assert (made.places(1), made.places(2)) == ([ends], [live.REVIEW]) and len(names(made)) == 1
    said = f"합격 폴더의 사본 1장을 뺍니다. {undo.NO_PASS['elsewhere']}\n- {made.out}/{live.PASS}/{name(1)} → {ends}"
    assert (said in "\n".join(undo.loss_text(rows))) == (ends != live.PASS)


@pytest.mark.parametrize("state", [live.MOVED, live.MISSING])
def test_a_copy_that_the_kept_queue_took_out_goes_to_the_review_folder(site, monkeypatch, state):  # noqa: F811
    """Its receipt still says the pass folder, and that release never takes the copy out a second time."""
    made = installed(site, monkeypatch, {1: SINCE, 2: SINCE}, False)
    only_a_receipt(made, WATCH, (1, 1, live.PASS), "snapshots", "live_copy_returns", state)
    rows, _, _ = give_back(made)
    assert made.places(1) == [live.REVIEW] and len(names(made)) == 1   # the other one is the copy that nobody knows
    assert undo.NO_PASS["elsewhere"] in "\n".join(undo.loss_text(rows))


@pytest.mark.parametrize("queue, ends", [("export_copy_returns", live.REVIEW), (None, live.PASS)], ids=["taken out", "never taken out"])
def test_a_per_verdict_copy_follows_its_own_queue(site, monkeypatch, queue, ends):  # noqa: F811
    """The photo has a watch copy as well, and each of the two is asked about by itself."""
    made, moment = installed(site, monkeypatch, {1: KNOWN}, False), "20261220-090000"
    only_a_receipt(made, WATCH, (1, 1, live.PASS), "snapshots")
    with closing(sqlite3.connect(made.kept / "projects/sample/v2/inspections" / RUN / "run.sqlite")) as db, db:
        db.execute("create table export_copies(snapshot text, pid integer)")
        db.execute("insert into export_copies values(?,1)", (moment,))
    with closing(sqlite3.connect(made.kept / LEDGER.format("sample"))) as db, db:
        if queue:
            db.execute(f"insert into {queue} values(?,1,?,?,?)", (RUN, moment, name(1), live.MOVED))
    with closing(sqlite3.connect(made.data / LEDGER.format("sample"))) as db, db:
        db.execute("""insert into copy_files(run,pid,snapshot,folder,name,photo,label,published,at)
                      values(?,1,?,'보관함',?,'image.jpg',?,1,'')""", (RUN, moment, name(1), live.PASS))
    (made.out / moment).mkdir()
    publish(site, f"{moment}/{live.PASS}", name(1))
    give_back(made)
    assert made.places(1) == [live.PASS] and names(made) is None
    assert [folder for folder in live.FOLDERS if (made.out / moment / folder / name(1)).exists()] == [ends]


def test_a_line_break_in_a_name_makes_no_second_line(site, monkeypatch):  # noqa: F811
    monkeypatch.setattr("backend.tests.test_return_copies_2026_12_24.name", lambda pid, run=RUN: f"{run}-{pid}-a\nb.jpg")
    made = installed(site, monkeypatch, {1: SINCE})
    _, notes, _ = give_back(made)
    file = f"{RUN}-1-a\nb.jpg"
    assert (made.out / live.REVIEW / file).is_file()
    clean = file.replace("\n", "?")
    assert names(made) == [f"sample\t{made.out}/{live.PASS}/{clean}\t{live.REVIEW}/{clean}"]
    assert f"- {made.out}/{live.PASS}/{clean} → {live.REVIEW}/{clean}" in "\n".join(notes)
