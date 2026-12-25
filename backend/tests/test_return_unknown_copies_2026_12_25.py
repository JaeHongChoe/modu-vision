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
AGAIN = ("되돌린 버전은 시작한 뒤 합격 폴더의 사본 {}장을 다시 확인합니다. 확인이 끝날 때까지는 화면에 재검으로 표시된 사진의 사본이 합격 "
         "폴더에 남아 있을 수 있으므로, 그동안 합격 폴더만 보고 부품을 넘기지 마십시오.")
NEVER = ("되돌린 버전은 합격 폴더의 사본을 다시 확인하지 않습니다. 화면에 재검으로 표시된 사진의 사본이 합격 폴더에 있으면 직접 "
         "빼십시오.")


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


def test_a_copy_that_the_kept_data_does_not_know_leaves_and_is_named(site, monkeypatch):  # noqa: F811
    made = installed(site, monkeypatch, {1: SINCE, 2: KNOWN, 3: SINCE})
    publish(site, live.REJECT, name(7))   # nobody knows this one either, and it is in no pass folder
    ledger(made.kept, {}, project="beside", run=BESIDE)
    with closing(sqlite3.connect(made.kept / LEDGER.format("beside"))) as db, db:
        db.execute("insert into decisions values(?,'today',?)", (f"{BESIDE}-4", json.dumps(dict(name="image.jpg", verdict=live.PASS))))
    publish(site, live.PASS, name(4, BESIDE))
    ledger(made.data, {4: KNOWN}, project="beside", run=BESIDE)
    rows, notes, last = give_back(made)
    asked = "\n".join(undo.loss_text(rows))
    assert f"합격 폴더의 사본 3장을 뺍니다. {undo.NO_PASS['since']}" in asked and f"- {made.out}/{live.PASS}/{name(1)} → {live.REVIEW}" in asked
    assert [made.places(pid) for pid in (1, 2, 3, 7)] == [[live.REVIEW], [live.PASS], [live.REVIEW], [live.REJECT]]
    assert (made.out / live.REVIEW / name(4, BESIDE)).is_file() and not (made.out / live.PASS / name(4, BESIDE)).exists()
    assert sorted(names(made)) == sorted(
        f"{project}\t{made.out}/{live.PASS}/{file}\t{live.REVIEW}/{file}"
        for project, file in (("beside", name(4, BESIDE)), ("sample", name(1)), ("sample", name(3))))
    path, = (made.checkout / undo.NOTES).glob("*-copies.txt")
    assert last == ["업그레이드 이후에 만들어진 사본 3장은 이전 버전의 기록에 없어 재검 폴더로 옮겼습니다(beside 1장, sample 2장). 목록: "
                    f"{path}. 해당 부품은 다시 검사하십시오. 다른 판정 폴더의 사본은 기록에 없어도 그대로 두었습니다.", AGAIN.format(1)]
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


@pytest.mark.parametrize("compares, said", [(True, [AGAIN.format(2)]), (False, [NEVER]), (None, [
    "되돌린 버전이 사본을 다시 확인하는 버전인지 알 수 없으므로 다음 두 가지를 모두 적습니다.", AGAIN.format(2), NEVER])],
    ids=["compares", "does not compare", "not known"])
def test_a_return_without_a_copy_made_since_moves_nothing(site, monkeypatch, compares, said):  # noqa: F811
    made = installed(site, monkeypatch, {1: KNOWN, 2: KNOWN}, compares)
    assert undo.after_start(made.data, undo.losses(made.data)) == said   # with the list, before the consent
    rows, _, last = give_back(made)
    assert not [row for row in rows if row["kind"] == undo.COPY] and not [asked for asked in made.asked if "rows" in asked]
    assert names(made) is None and last == said and made.places(1) == made.places(2) == [live.PASS]


def test_nothing_is_said_about_a_comparison_where_no_copy_is_left(site, monkeypatch):  # noqa: F811
    made = installed(site, monkeypatch, {1: (live.REJECT, live.REJECT)}, None)
    assert give_back(made)[2] == [] and names(made) is None


@pytest.mark.parametrize("columns, row, table", [
    ("pid integer, copied integer", (1, 1), "snapshots"),   # up to 2026-12-16
    ("pid integer, copied integer, copiedLabel text", (1, 1, None), "snapshots"),
    ("pid integer, copied integer, copiedLabel text", (1, 1, live.REVIEW), "snapshots"),
    ("snapshot text, pid integer", ("", 1), "export_copies"),
    ("snapshot text, pid integer, label text", ("", 1, live.REVIEW), "export_copies"),
], ids=["no folder on record", "no folder said", "another folder", "a per-verdict copy", "a per-verdict copy elsewhere"])
def test_a_copy_that_only_a_receipt_knows_is_known(site, monkeypatch, columns, row, table):  # noqa: F811
    """A release without the list. A copy that is on no receipt is unknown there as well."""
    made = installed(site, monkeypatch, {1: SINCE, 2: SINCE}, False)
    root = made.kept / "projects/sample/v2/inspections" / RUN
    root.mkdir(parents=True)
    with closing(sqlite3.connect(root / "run.sqlite")) as db, db:
        db.execute(f"create table {table}({columns})")
        db.execute(f"insert into {table} values({','.join('?' * len(row))})", row)
    with closing(sqlite3.connect(made.kept / LEDGER.format("sample"))) as db, db:
        db.execute("drop table copy_files")
    give_back(made)
    assert (made.places(1), made.places(2)) == ([live.PASS], [live.REVIEW]) and len(names(made)) == 1
