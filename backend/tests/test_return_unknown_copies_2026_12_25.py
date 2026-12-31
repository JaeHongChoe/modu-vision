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


MOMENT = "20261220-090000"


class NoFolder:
    """Copies whose folder no receipt names: of photo 1 the watch copy or a per-verdict one (``MOMENT``), as an earlier
    release made them. That one kept no record of the file, so only the stored photo proves it. The list of the new version
    has them without a folder."""

    def __init__(self, site, monkeypatch, compares, *others, queue=None):  # noqa: F811
        self.made = made = installed(site, monkeypatch, {1: SINCE, **dict(others)}, compares)
        only_a_receipt(made, "pid integer, copied integer", (1, 1), "snapshots", queue and "live_copy_returns", queue)
        with closing(sqlite3.connect(made.kept / "projects/sample/v2/inspections" / RUN / "run.sqlite")) as db, db:
            db.executemany("insert into snapshots values(?,1)", [(pid,) for pid, _ in others])
            db.execute("create table export_copies(snapshot text, pid integer)")
            db.execute("insert into export_copies values(?,1)", (MOMENT,))
        with closing(sqlite3.connect(made.kept / LEDGER.format("sample"))) as db, db:
            if queue:
                db.execute("insert into export_copy_returns values(?,1,?,?,?)", (RUN, MOMENT, name(1), queue))
        with closing(sqlite3.connect(made.data / LEDGER.format("sample"))) as db, db:
            db.execute("update copy_files set label=null where pid=1")
            db.execute("""insert into copy_files(run,pid,snapshot,folder,name,photo,label,published,at)
                          values(?,1,?,'보관함',?,'image.jpg',null,1,'')""", (RUN, MOMENT, name(1)))
        photo = made.data / "projects/sample/v2/inspections" / RUN / "1"
        photo.parent.mkdir(parents=True)
        photo.write_bytes(b"original")
        self.watch, self.verdict = made.out, made.out / MOMENT
        (self.verdict / live.PASS).mkdir(parents=True)
        (self.verdict / live.PASS / name(1)).write_bytes(b"original")

    def places(self):
        return [[folder for folder in live.FOLDERS if (root / folder / name(1)).exists()] for root in (self.watch, self.verdict)]

    def put(self, folder):
        """Both files into another verdict folder, or away (None), long before the return."""
        for root in (self.watch, self.verdict):
            file = root / live.PASS / name(1)
            if folder:
                (root / folder).mkdir(exist_ok=True)
                file.rename(root / folder / name(1))
            else:
                file.unlink()

    def rejected(self):
        """Somebody rejects photo 1 in the release that is back, which leaves a copy alone that it has as moved or missing."""
        with closing(sqlite3.connect(self.made.data / LEDGER.format("sample"))) as db:
            for root, table in ((self.watch, "live_copy_returns"), (self.verdict, "export_copy_returns")):
                left = db.execute(f"select 1 from {table} where pid=1 and state in ('moved','missing')").fetchone()
                if not left and (root / live.PASS / name(1)).exists():
                    (root / live.REVIEW).mkdir(exist_ok=True)
                    (root / live.PASS / name(1)).rename(root / live.REVIEW / name(1))


@pytest.mark.parametrize("compares, said", [(True, AGAIN.format(2, 1)), (False, NEVER)], ids=["compares", "does not compare"])
def test_the_sentence_is_said_when_only_copies_without_a_folder_stay(site, monkeypatch, compares, said):  # noqa: F811
    held = NoFolder(site, monkeypatch, compares)
    assert undo.after_start(held.made.data, undo.losses(held.made.data)) == [said]   # with the list, before the consent
    rows, _, last = give_back(held.made)
    assert not [row for row in rows if row["kind"] == undo.COPY] and last == [said] and names(held.made) is None
    assert held.places() == [[live.PASS], [live.PASS]]   # both are valid passes
    held.rejected()
    assert held.places() == [[live.REVIEW], [live.REVIEW]]


def test_a_copy_without_a_folder_follows_the_same_rules(site, monkeypatch):  # noqa: F811
    """Two copies of one photo that the earlier release has as missing: a later reject there would reach neither of them."""
    held = NoFolder(site, monkeypatch, False, queue=live.MISSING)
    rows, _, last = give_back(held.made)
    assert held.places() == [[live.REVIEW], [live.REVIEW]] and last == [] and names(held.made) is None
    text = "\n".join(undo.loss_text(rows))
    assert f"합격 폴더의 사본 2장을 뺍니다. {undo.NO_PASS['elsewhere']}" in text
    assert all(f"- {root}/{live.PASS}/{name(1)} → {live.REVIEW}" in text for root in (held.watch, held.verdict))
    held.rejected()
    assert held.places() == [[live.REVIEW], [live.REVIEW]]


@pytest.mark.parametrize("queue", [None, live.MISSING], ids=["a valid pass", "under a rule"])
@pytest.mark.parametrize("folder", [None, live.REVIEW, live.REJECT], ids=["taken", "in the review folder", "in the reject folder"])
def test_a_copy_without_a_folder_counts_only_while_it_lies_in_a_pass_folder(site, monkeypatch, folder, queue):  # noqa: F811
    held = NoFolder(site, monkeypatch, None, queue=queue)
    held.put(folder)
    rows, notes, last = give_back(held.made)
    assert not [row for row in rows if row["kind"] == undo.COPY] and last == [] and names(held.made) is None
    assert name(1) not in "\n".join(notes) and held.places() == [[folder] if folder else []] * 2


def test_copies_without_a_folder_are_in_the_count_and_in_the_longest_time(site, monkeypatch):  # noqa: F811
    held = NoFolder(site, monkeypatch, True, (2, SINCE), (3, SINCE), (4, (live.REJECT, None)), (5, SINCE))
    with closing(sqlite3.connect(held.made.data / LEDGER.format("sample"))) as db, db:
        db.execute("update copy_files set label=null where pid in (4,5)")
    (held.made.out / live.PASS / name(5)).unlink()
    monkeypatch.setattr(undo, "COMPARED", 1000)   # a minute for each copy
    rows, _, last = give_back(held.made)
    # Two with a folder (2, 3) and two without (1) stay; of the others without one, 4 leaves and 5 was taken long ago.
    assert [row["pid"] for row in rows if row["kind"] == undo.COPY] == [4] and held.made.places(4) == [live.REJECT]
    assert "합격 폴더의 사본 4장을 다시 확인해" in last[0] and "4장을 모두 빼더라도 최대 약 4분입니다." in last[0]


def test_a_copy_without_a_folder_that_cannot_be_looked_at_is_not_passed_over(site, monkeypatch):  # noqa: F811
    held = NoFolder(site, monkeypatch, False, (2, (live.REJECT, None)))
    with closing(sqlite3.connect(held.made.data / LEDGER.format("sample"))) as db, db:
        db.execute("update copy_files set label=null")
    held.made.out.rename(held.made.out.with_name("away"))
    rows, notes, last = give_back(held.made)
    line = f"{name(2)} (폴더가 기록되지 않아 다른 판정 폴더에 있을 수 있음) · {undo.STAYS['folder_missing']}"
    assert line in "\n".join(undo.loss_text(rows)) and line in "\n".join(notes) and last[0] == NEVER


def test_a_line_break_in_a_name_makes_no_second_line(site, monkeypatch):  # noqa: F811
    monkeypatch.setattr("backend.tests.test_return_copies_2026_12_24.name", lambda pid, run=RUN: f"{run}-{pid}-a\nb.jpg")
    made = installed(site, monkeypatch, {1: SINCE})
    _, notes, _ = give_back(made)
    file = f"{RUN}-1-a\nb.jpg"
    assert (made.out / live.REVIEW / file).is_file()
    clean = file.replace("\n", "�")
    assert names(made) == [f"sample\t{made.out}/{live.PASS}/{clean}\t{live.REVIEW}/{clean}"]
    assert f"- {made.out}/{live.PASS}/{clean} → {live.REVIEW}/{clean}" in "\n".join(notes)


def test_an_unread_ledger_has_one_name_in_every_return_list():
    folder = "가\n\t나"
    shown = "projects/가��나/v2/line-decisions.sqlite"
    entry = dict(kind=undo.PASS_FOLDERS, id=folder, projectName=folder, why="손상", read=0, count=None,
                 folders=[], listUnread=None)
    assert f"- 가��나 · {shown} · 손상" in undo.loss_text([entry])
    assert f"- 가��나 · {shown} · 손상" in undo.again_text([entry]).splitlines()
    assert f"- {shown} · 손상" in undo._damaged_text({folder: entry}, "backup")
