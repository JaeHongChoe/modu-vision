"""A return to the previous release takes out of the pass folder what is no pass by the data that is put back (R125).

The copies are real files in a registered output folder, and the moves are made by the program that a return starts."""
from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tarfile
from types import SimpleNamespace

import pytest

from backend import upgrade_return as undo
from backend.api.v2 import copy_records, live_copies as live
from backend.tests.output_copies import drain, publish, pytestmark, site  # noqa: F401

RUN = "a" * 32
CUT = '{"verdict": "합'
STORES = ("inspection-folders.sqlite", copy_records.FILE)


def name(pid, run=RUN):
    return f"{run}-{pid}-image.jpg"


def ledger(root, copies, *, waiting=(), project="sample", run=RUN):
    """``copies``: {photo: (verdict of its record, a text that cannot be read (``CUT``) or None, folder of the copy by the
    list or None)}."""
    folder = root / "projects" / project
    (folder / "v2").mkdir(parents=True, exist_ok=True)
    (folder / "project.json").write_text(json.dumps(dict(id=project, name=project)))
    path = folder / "v2" / "line-decisions.sqlite"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("attach database ? as mes", (str(path),))
        live.schema(db)
        db.execute("create table mes.decisions(id text primary key, at text, body text)")
        for pid, (verdict, label) in copies.items():
            if verdict:
                db.execute("insert into mes.decisions values(?,?,?)", (f"{run}-{pid}", "today", json.dumps(
                    dict(decisionId=f"{run}-{pid}", name="image.jpg", verdict=verdict)) if verdict != CUT else CUT))
            if label:
                db.execute("""insert into mes.copy_files(run,pid,snapshot,folder,name,photo,label,published,at)
                              values(?,?,'','보관함',?,'image.jpg',?,1,'')""", (run, pid, name(pid, run), label))
        db.executemany("""insert into mes.live_copy_returns(run,pid,publication,name,folder,state,at,target)
                          values(?,?,'',?,'보관함','failed','',?)""",
                       [(RUN, pid, name(pid), target) for pid, target in waiting])


class Return:
    """An installation after an upgrade: ``before`` is what the kept data says, and every copy lies in the pass folder."""

    def __init__(self, site, monkeypatch, before, *, waiting=(), phase="opened", known=True, install=False):  # noqa: F811
        self.site, self.data, self.out = site, site.data, site.out
        self.checkout = site.data.parent / "installation"
        self.kept = site.data / undo.KEPT / "data"
        (self.checkout / undo.RUNTIMES).mkdir(parents=True)
        (self.checkout / undo.RUNTIMES / undo.LINKS).touch()
        self.kept.mkdir(parents=True)
        (self.kept.parent / undo.LINKS).touch()
        for pid, (_, label) in before.items():
            if label:
                publish(site, label, name(pid))
        drain()
        shutil.copyfile(self.data / STORES[0], self.kept / STORES[0])
        if known:
            with copy_records.connection(self.data):
                pass
            shutil.copyfile(self.data / STORES[1], self.kept / STORES[1])
        for pid, (_, label) in before.items():
            if label != live.PASS:
                if label is None:   # made after the upgrade
                    publish(site, live.REVIEW, name(pid))
                assert self.move(pid, live.PASS)[0] == live.MOVED
        ledger(self.kept, before, waiting=waiting)
        ledger(self.data, {pid: (live.PASS, live.PASS) for pid in before})
        names = ["projects", STORES[0], *(STORES[1:] if known else [])]
        facts = dict(phase=phase, checkout=str(self.checkout), previous="a" * 40, branch=None, keptAt=undo.now(),
                     entries=names, decisions={}, runtimes=[], web=False, install=install)
        undo.write_record(self.data, self.checkout, facts, links=undo._digest(self.kept.parent / undo.LINKS), tools={})
        # No checkout and no machine-wide sync in a unit test. The program that moves the copies is the real one.
        self.asked = []

        def run(command, **options):
            if command[0] == "git":
                return SimpleNamespace(stderr="", returncode=128)   # what the earlier version can do is not known
            self.asked.append(json.loads(options["input"]))
            return subprocess.run(command, **options)
        monkeypatch.setattr(undo, "subprocess", SimpleNamespace(
            run=run, SubprocessError=subprocess.SubprocessError, CalledProcessError=subprocess.CalledProcessError))
        monkeypatch.setattr(undo, "_git", lambda _, verb, *args: facts["previous"] if verb == "rev-parse" else "")
        monkeypatch.setattr(undo.os, "sync", lambda: None)

    def move(self, pid, target):
        moved = live._move(self.site.project, dict(folder="보관함", name=name(pid), exact=True, target=target), False)
        drain()
        return moved

    def back(self):
        """Returns (the text before the consent, the notes after the return, what is written in the installation)."""
        rows = undo.losses(self.data)
        _, notes = undo.put_back(self.data, self.checkout, undo.loss_digest(rows))
        written = [path.read_text(encoding="utf-8") for path in (self.checkout / undo.NOTES).glob("*.txt")]
        assert len(written) == bool(rows), "nothing was undone, and nothing is written about it"
        return "\n".join(undo.loss_text(rows)), "\n".join(notes), "".join(written)

    def places(self, pid):
        return [folder for folder in live.FOLDERS if (self.out / folder / name(pid)).exists()]

    def recorded(self, pid):
        with closing(sqlite3.connect(self.data / copy_records.FILE)) as db:
            return [path for path, in db.execute("select path from copies where path like ?", (f"%{name(pid)}",))]


@pytest.mark.parametrize("before,ends", [
    ((live.REJECT, live.REJECT), live.REJECT),
    ((live.REVIEW, live.REVIEW), live.REVIEW),
    ((live.PASS, live.REVIEW), live.REVIEW),   # held then
    ((None, None), live.REVIEW),
], ids=["reject", "review", "held", "unknown"])
@pytest.mark.parametrize("install", [False, True], ids=["kept copy", "from a backup"])
def test_a_pass_of_the_new_release_leaves_the_pass_folder(site, monkeypatch, before, ends, install):  # noqa: F811
    made = Return(site, monkeypatch, {1: before, 2: (live.PASS, live.PASS)}, install=install)
    asked, told, written = made.back()
    path = f"{made.out}/{live.PASS}/{name(1)}"
    assert (made.places(1), made.places(2)) == ([ends], [live.PASS])
    assert f"{live.PASS} 폴더의 사본 1장을 뺍니다" in asked and f"- {path} → {ends}" in asked
    for text in told, written:
        assert f"{live.PASS} 폴더의 사본 1장을 뺐습니다" in text and f"- {path} → {ends}/{name(1)}" in text
        assert "그대로 남습니다" not in text and name(2) not in text
    # The clean-up of the data that is back finds the copy at its new place.
    assert made.recorded(1) == [f"{ends}/{name(1)}"] and made.recorded(2) == [f"{live.PASS}/{name(2)}"]


def test_a_rejection_that_still_waited_for_its_folder_decides(site, monkeypatch):  # noqa: F811
    """DR12: the kept data has the copy in the pass folder and its verdict is a reject."""
    made = Return(site, monkeypatch, {1: (live.REJECT, live.PASS)}, waiting=[(1, live.REJECT)])
    asked, _, _ = made.back()
    assert made.places(1) == [live.REJECT] and name(1) in asked


@pytest.mark.parametrize("before, ends", [((None, live.PASS), live.REVIEW), ((CUT, live.PASS), live.REVIEW),
                                          ((live.REJECT, live.PASS), live.REJECT)],
                         ids=["no record", "a record that cannot be read", "a reject that nothing waits for"])
@pytest.mark.parametrize("by", ["list", "receipt"])
def test_only_a_kept_verdict_keeps_a_copy_in_the_pass_folder(site, monkeypatch, before, ends, by):  # noqa: F811
    """The kept data says where the program put the file, and that is no word about the part (R125, DC02)."""
    made = Return(site, monkeypatch, {1: before, 2: (live.PASS, live.PASS)})
    if by == "receipt":
        with closing(sqlite3.connect(made.kept / "projects/sample/v2/line-decisions.sqlite")) as db, db:
            db.execute("delete from copy_files")
        root = made.kept / "projects/sample/v2/inspections" / RUN
        root.mkdir(parents=True)
        with closing(sqlite3.connect(root / "run.sqlite")) as db, db:
            db.execute("create table snapshots(pid integer, copied integer, copiedLabel text, copiedName text)")
            db.executemany("insert into snapshots values(?,1,?,?)", [(pid, live.PASS, name(pid)) for pid in (1, 2)])
    asked, told, written = made.back()
    assert (made.places(1), made.places(2)) == ([ends], [live.PASS])
    path = f"{made.out}/{live.PASS}/{name(1)}"
    assert f"- {path} → {ends}" in asked and all(f"- {path} → {ends}/{name(1)}" in text for text in (told, written))
    assert name(2) not in asked


def test_a_previous_release_without_records_of_its_copies(site, monkeypatch):  # noqa: F811
    made = Return(site, monkeypatch, {1: (live.REJECT, live.REJECT)}, known=False)
    made.back()
    assert made.places(1) == [live.REJECT] and not (made.data / copy_records.FILE).exists()


def test_a_start_that_nobody_confirmed_does_the_same(site, monkeypatch):  # noqa: F811
    made = Return(site, monkeypatch, {1: (live.REJECT, live.REJECT)}, phase="starting")
    ledger_of = made.data / "projects/sample/v2/line-decisions.sqlite"
    with closing(sqlite3.connect(ledger_of)) as db, db:   # only the copy moved: no new record that a person has to accept
        db.execute("delete from decisions")
        db.execute("insert into decisions select * from (select ?,'today',?)", (f"{RUN}-1", json.dumps(
            dict(decisionId=f"{RUN}-1", name="image.jpg", verdict=live.REJECT))))
    undo.put_back(made.data, made.checkout)
    assert made.places(1) == [live.REJECT]


@pytest.mark.parametrize("phase", ["opened", "starting"])
def test_a_folder_that_is_away_keeps_the_copy_and_it_is_named(site, monkeypatch, phase):  # noqa: F811
    made = Return(site, monkeypatch, {1: (live.REJECT, live.REJECT)}, phase=phase)
    away = made.out.rename(made.out.with_name("away"))
    asked, told, written = made.back()
    assert (away / live.PASS / name(1)).is_file()
    for text in asked, told, written:
        assert "사본 1장이 그대로 남습니다" in text
        assert f"- {made.out}/{live.PASS}/{name(1)} · {undo.STAYS['folder_missing']}" in text


def test_a_folder_that_does_not_answer_is_waited_for_once(site, monkeypatch):  # noqa: F811
    made = Return(site, monkeypatch, {pid: (live.REJECT, live.REJECT) for pid in (1, 2)})
    monkeypatch.setattr(undo, "ASK_COPIES", undo.PACKAGES + """
import time
from backend.api.v2 import live_copies, return_copies
live_copies.MOVE_SECONDS = .2
live_copies._output = lambda *asked: time.sleep(60)
return_copies.main()
""")
    asked, told, _ = made.back()
    assert made.places(1) == made.places(2) == [live.PASS]
    assert asked.count(undo.STAYS["timeout"]) == told.count(undo.STAYS["timeout"]) == 2


def test_another_file_in_a_replaced_folder_stays_and_is_named(site, monkeypatch):  # noqa: F811
    made = Return(site, monkeypatch, {pid: (live.REJECT, live.REJECT) for pid in (1, 2)})
    made.out.rename(made.out.with_name("earlier"))
    (made.out / live.PASS).mkdir(parents=True)
    (made.out / live.PASS / name(1)).write_bytes(b"of somebody else")
    (made.out / live.PASS / name(2)).write_bytes(b"original")
    _, told, _ = made.back()
    assert (made.places(1), made.places(2)) == ([live.PASS], [live.REJECT]), "the same photo leaves, nothing else does"
    assert undo.STAYS["folder_changed_name_taken"] in told and undo.STAYS["folder_changed"] in told


def test_a_copy_that_somebody_took_is_named(site, monkeypatch):  # noqa: F811
    made = Return(site, monkeypatch, {1: (live.REJECT, live.REJECT)})
    (made.out / live.PASS / name(1)).unlink()
    asked, told, _ = made.back()
    assert all("이미 가져갔을 수 있으므로" in text and name(1) in text for text in (asked, told))


def test_a_return_that_was_cut_short_goes_on_and_repeats_nothing(site, monkeypatch):  # noqa: F811
    made = Return(site, monkeypatch, {pid: (live.REJECT, live.REJECT) for pid in (1, 2, 3)})
    rows = undo.losses(made.data)
    whole = undo.subprocess.run

    def cut(command, **options):
        if command[0] != "git" and "move" in command:
            asked = json.loads(options["input"])
            whole(command, **{**options, "input": json.dumps(dict(asked, rows=asked["rows"][:1]))})
            raise KeyboardInterrupt
        return whole(command, **options)
    with monkeypatch.context() as patch, pytest.raises(KeyboardInterrupt):
        patch.setattr(undo.subprocess, "run", cut)
        undo.put_back(made.data, made.checkout, undo.loss_digest(rows))
    first = [pid for pid in (1, 2, 3) if made.places(pid) == [live.REJECT]]
    assert len(first) == 1 and (made.data / undo.MARKER_FILE).exists(), "no server starts on this"
    made.asked.clear()
    undo.put_back(made.data, made.checkout)
    *_, again = made.asked   # before it, the data is compared once more
    assert sorted(row["pid"] for row in again["rows"]) == sorted({1, 2, 3} - set(first))
    assert all(made.places(pid) == [live.REJECT] for pid in (1, 2, 3))
    assert all(made.recorded(pid) == [f"{live.REJECT}/{name(pid)}"] for pid in (1, 2, 3))
    written, = (made.checkout / undo.NOTES).glob("*.txt")
    assert "사본 3장을 뺐습니다" in written.read_text(encoding="utf-8")


def test_a_program_that_cannot_move_them_stops_no_return(site, monkeypatch):  # noqa: F811
    made = Return(site, monkeypatch, {1: (live.REJECT, live.REJECT)})
    monkeypatch.setattr(undo, "ASK_COPIES", "raise SystemExit(1)")
    asked, told, written = made.back()
    assert made.places(1) == [live.PASS]
    assert all("사본 1장이 그대로 남습니다" in text and name(1) in text for text in (asked, told, written))


def test_what_a_person_has_to_do_is_said_last(site, monkeypatch, tmp_path):  # noqa: F811
    """The lists before it can be many screens long. The function is the one of ``deploy/upgrade``."""
    made = Return(site, monkeypatch, {pid: (live.REJECT, live.REJECT) for pid in (1, 2, 3)})
    (made.out / live.PASS / name(1)).unlink()
    (made.out / live.PASS / name(2)).rename(made.out / "taken")   # keep its file number in use
    (made.out / live.PASS / name(2)).write_bytes(b"of somebody else")
    _, told, _ = made.back()
    (tmp_path / "told").write_text(f"{told}\naside {tmp_path}\n", encoding="utf-8")
    (tmp_path / "return.json").write_text('{"previous": "abc"}')
    source = (Path(undo.__file__).parents[1] / "deploy" / "upgrade").read_text(encoding="utf-8")
    code = source[source.index("put_back() {"):]
    done = subprocess.run(["bash", "-euo", "pipefail", "-c", f"""
{code[:code.index(chr(10) + "}") + 2]}
kept=$1 data=$1 checkout=$1 way=$1 controller=true mode=return confirmed=1 none_runs=
tool() {{ if [[ $2 == put-back ]]; then cat "$kept/told"; fi; }}
git() {{ return 1; }}
start_service() {{ :; }}
confirm_start() {{ :; }}
report_projects() {{ :; }}
put_back""", "bash", str(tmp_path)], capture_output=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    *before, started, last = done.stdout.splitlines()
    assert started.startswith("이전 버전으로 되돌리고") and not any(line.startswith("last ") for line in before)
    assert last == (f"라인 입력을 열기 전에 할 일이 있습니다. {live.PASS} 폴더에 그대로 남은 사본 1장을 빼십시오. {live.PASS} 폴더에 없는 "
                    "사본 1장의 부품을 찾아 확인하십시오. 파일의 경로는 위 목록에 있습니다.")


def test_nothing_is_left_to_do_about_copies_that_were_moved(site, monkeypatch):  # noqa: F811
    made = Return(site, monkeypatch, {1: (live.REJECT, live.REJECT)})
    _, told, _ = made.back()
    assert "\nlast " not in told


@pytest.mark.parametrize("verdict", [live.PASS, live.REJECT])
@pytest.mark.parametrize("beside", ["skip-000000000001", "2-1"], ids=["a skipped frame", "a run whose name begins the same"])
def test_the_record_of_something_else_is_no_word_about_the_photo(site, monkeypatch, verdict, beside):  # noqa: F811
    made = Return(site, monkeypatch, {1: (verdict, verdict)})
    other = live.REVIEW if beside.startswith("skip") else live.REJECT if verdict == live.PASS else live.PASS
    with closing(sqlite3.connect(made.kept / "projects/sample/v2/line-decisions.sqlite")) as db, db:
        db.execute("insert into decisions values(?,'today',?)", (f"{RUN}-{beside}", json.dumps(
            dict(decisionId=f"{RUN}-{beside}", name="image.jpg", verdict=other))))
    asked, told, _ = made.back()
    assert made.places(1) == [verdict] and (name(1) in asked) == (name(1) in told) == (verdict == live.REJECT)


def test_another_file_that_went_instead_of_the_copy_is_named_with_its_new_place(site, monkeypatch):  # noqa: F811
    """Somebody saved it under the name in the last moment of the move. Neither it nor the copy is in the pass folder."""
    made = Return(site, monkeypatch, {1: (live.REJECT, live.REJECT)})
    monkeypatch.setattr(undo, "ASK_COPIES", undo.PACKAGES + """
import sys
from backend.api.v2 import live_copies, return_copies
real, asked = live_copies.is_file, []
def saved(file, name, folder):
    found = real(file, name, folder)
    if not asked and sys.argv[2] == "move":
        asked.append(True)
        import os
        os.rename(name, "taken", src_dir_fd=folder, dst_dir_fd=folder)
        with open(name, "wb", opener=lambda path, flags: os.open(path, flags, 0o600, dir_fd=folder)) as stream:
            stream.write(b"of somebody else")
    return found
live_copies.is_file = saved
return_copies.main()
""")
    asked, told, written = made.back()
    path, now = f"{made.out}/{live.PASS}/{name(1)}", f"{live.REJECT}/{name(1)}"
    assert (made.out / now).read_bytes() == b"of somebody else" and not (made.out / live.PASS / name(1)).exists()
    assert f"→ {live.REJECT}" in asked
    for text in told, written:
        assert f"- {path} · {undo.STAYS['copy_replaced_moved']}: {now}" in text and "그대로 남습니다" not in text
        assert f"사본 1장이 {live.PASS} 폴더에 없습니다" in text and "이미 가져갔을 수 있으므로" in text
    assert f"{live.PASS} 폴더에 없는 사본 1장의 부품을 찾아 확인하십시오." in told.splitlines()[-1]


LEDGER = "projects/{}/v2/line-decisions.sqlite"
BESIDE = "b" * 32


def damage(path, table=None):
    """One page of the file is lost: the root of this table or index. None: the first one, and the file does not open."""
    with closing(sqlite3.connect(path)) as db:
        size, = db.execute("pragma page_size").fetchone()
        number = db.execute("select rootpage from sqlite_master where name=?", (table,)).fetchone()[0] if table else 1
    with path.open("r+b") as stream:
        stream.seek((number - 1) * size)
        stream.write(b"\xff" * size)


def untouched(made, phase, *photos):
    assert undo.record(made.data)["phase"] == phase and not (made.data / undo.MARKER_FILE).exists()
    assert all(made.places(pid) == [live.PASS] for pid in photos)
    with closing(sqlite3.connect(made.data / LEDGER.format("sample"))) as db:
        assert db.execute("select count(*) from decisions").fetchone() == (len(photos),)
    assert not (made.checkout / undo.NOTES).exists() and not list(made.data.parent.glob("*after-upgrade*"))


@pytest.mark.parametrize("table", ["decisions", "copy_files", "sqlite_autoindex_decisions_1"])
def test_a_kept_ledger_with_a_damaged_page_proves_no_pass(site, monkeypatch, table):  # noqa: F811
    """Two kept rejects and a kept pass. What the page had is not known, so no copy keeps its place by what is left."""
    made = Return(site, monkeypatch, {1: (live.REJECT, live.REJECT), 2: (live.REJECT, live.REJECT), 3: (live.PASS, live.PASS)})
    undo.mark(made.data, made.checkout, decisions={"sample": 3}, archive="/backups/before.tar.gz")
    damage(made.kept / LEDGER.format("sample"), table)
    asked, told, written = made.back()
    assert [made.places(pid) for pid in (1, 2, 3)] == [[live.REVIEW]] * 3
    for text, moved in ((asked, "뺍니다"), (told, "뺐습니다"), (written, "뺐습니다")):
        assert f"{live.PASS} 폴더의 사본 3장을 {moved}. {undo.NO_PASS['damaged']}" in text
        assert all(name(pid) in text for pid in (1, 2, 3)) and LEDGER.format("sample") in text and "파일이 손상됨" in text
    assert "되돌린 판정 기록 파일이 손상되어 있습니다" in told and "/backups/before.tar.gz" in told
    assert "last 라인 입력을 열기 전에 할 일이 있습니다. 손상된 판정 기록 파일 1개를 복원하십시오." in told


@pytest.mark.parametrize("phase", ["opened", "switching"])
def test_a_healthy_ledger_beside_a_damaged_one_keeps_its_passes(site, monkeypatch, phase):  # noqa: F811
    made = Return(site, monkeypatch, {1: (live.PASS, live.PASS), 2: (live.PASS, live.PASS)}, phase=phase)
    publish(site, live.PASS, name(1, BESIDE))
    drain()
    for root in made.data, made.kept:
        ledger(root, {1: (live.PASS, live.PASS)}, project="beside", run=BESIDE)
    undo.mark(made.data, made.checkout, decisions={"sample": 2, "beside": 1})
    damage(made.kept / LEDGER.format("beside"), "decisions")
    asked, told, _ = made.back()
    assert (made.places(1), made.places(2)) == ([live.PASS], [live.PASS])
    assert (made.out / live.REVIEW / name(1, BESIDE)).is_file() and not (made.out / live.PASS / name(1, BESIDE)).exists()
    assert name(1, BESIDE) in told and name(1) not in told + asked and "판정 기록 2건 확인" in told


def test_a_damaged_ledger_of_a_project_that_was_deleted_since_is_named(site, monkeypatch):  # noqa: F811
    made = Return(site, monkeypatch, {1: (live.PASS, live.PASS)})
    ledger(made.kept, {1: (live.PASS, live.PASS)}, project="beside", run=BESIDE)
    damage(made.kept / LEDGER.format("beside"), "decisions")
    asked, told, _ = made.back()
    assert LEDGER.format("beside") in asked and LEDGER.format("beside") in told and made.places(1) == [live.PASS]


def test_a_damaged_ledger_of_an_early_version_beside_the_projects_is_named_and_stops_no_return(site, monkeypatch):  # noqa: F811
    """Early versions left it directly in the data folder. No project reads it."""
    made = Return(site, monkeypatch, {1: (live.PASS, live.PASS)})
    for root in made.data, made.kept:
        shutil.copyfile(made.kept / LEDGER.format("sample"), root / "line-decisions.sqlite")
        damage(root / "line-decisions.sqlite", "decisions")
    undo.mark(made.data, made.checkout, archive="/backups/before.tar.gz",
              entries=[*undo.record(made.data)["entries"], "line-decisions.sqlite"])
    asked, told, _ = made.back()
    assert "이전 데이터의 판정 기록" in asked and "line-decisions.sqlite" in asked and "파일이 손상됨" in asked
    assert "- line-decisions.sqlite · 파일이 손상됨" in told and "되돌리기는 끝났습니다" in told and "/backups/before.tar.gz" in told
    assert "판정 기록 1건 확인" in told and "last 라인 입력" not in told
    assert made.places(1) == [live.PASS] and not (made.data / undo.MARKER_FILE).exists()


def closes(path, how):
    if how == "does not open":
        damage(path)
    elif how == "is gone":
        path.unlink()
    else:
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("delete from decisions where id=?", (f"{RUN}-1",))


@pytest.mark.parametrize("how", ["does not open", "is gone", "has fewer verdicts"])
def test_a_person_does_not_return_to_a_ledger_that_does_not_open(site, monkeypatch, how):  # noqa: F811
    """Refused before the service is stopped (``ready``), and again before anything is exchanged."""
    made = Return(site, monkeypatch, {1: (live.REJECT, live.REJECT), 2: (live.PASS, live.PASS)})
    archive = made.data / "backups" / "before.tar.gz"
    archive.parent.mkdir(exist_ok=True)
    archive.touch()
    undo.mark(made.data, made.checkout, decisions={"sample": 2}, archive=str(archive))
    path = made.kept / LEDGER.format("sample")
    closes(path, how)
    accepted = undo.loss_digest(undo.losses(made.data))
    for ask in (lambda: undo.ready(made.data, made.checkout), lambda: undo.put_back(made.data, made.checkout, accepted)):
        with pytest.raises(undo.Refused) as said:
            ask()
        assert not isinstance(said.value, undo.LossNotAccepted)
        assert all(text in str(said.value) for text in (str(path), "아무것도 바꾸지 않았습니다", "--discard-previous",
                                                        "--from-backup before.tar.gz"))
        untouched(made, "opened", 1, 2)
    archive.unlink()   # then the copy is the only thing that is left, and nobody is told to delete it
    with pytest.raises(undo.Refused, match="되돌리기용 사본을 지우지 마십시오") as said:
        undo.ready(made.data, made.checkout)
    assert "--discard-previous" not in str(said.value)


@pytest.mark.parametrize("table", [None, "decisions"], ids=["does not open", "a damaged page"])
def test_a_started_version_stays_when_the_kept_ledger_is_broken(site, monkeypatch, table):  # noqa: F811
    """By itself. Whether the new version recorded something cannot be told without the kept ledger."""
    made = Return(site, monkeypatch, {1: (live.PASS, live.PASS)}, phase="starting")
    archive = made.data / "backups" / "before.tar.gz"
    archive.parent.mkdir(exist_ok=True)
    archive.touch()
    undo.mark(made.data, made.checkout, decisions={"sample": 1}, archive=str(archive))
    damage(made.kept / LEDGER.format("sample"), table)
    with pytest.raises(undo.LossNotAccepted, match="판정 기록을 읽을 수 없어"):
        undo.put_back(made.data, made.checkout)
    untouched(made, "starting", 1)
    if table is None:   # a person who comes to an upgrade that was cut short there can give up the copy and use the backup
        with pytest.raises(undo.Refused, match="--discard-previous"):
            undo.ready(made.data, made.checkout)
        untouched(made, "opened", 1)


@pytest.mark.parametrize("how", ["does not open", "is gone", "a damaged page"])
def test_an_unfinished_upgrade_goes_back_by_itself_and_no_pass_stays(site, monkeypatch, how):  # noqa: F811
    """The new version may not even be installed, so there has to be a way back. Nothing is asked."""
    made = Return(site, monkeypatch, {1: (live.PASS, live.PASS), 2: (live.REJECT, live.REJECT)}, phase="switching")
    undo.mark(made.data, made.checkout, decisions={"sample": 2}, archive="/backups/before.tar.gz")
    path = made.kept / LEDGER.format("sample")
    damage(path, "decisions") if how == "a damaged page" else closes(path, how)
    undo.ready(made.data, made.checkout)
    aside, notes = undo.put_back(made.data, made.checkout, unattended=True)
    told = "\n".join(notes)
    assert made.places(1) == made.places(2) == [live.REVIEW]
    assert f"사본 2장을 뺐습니다. {undo.NO_PASS['damaged']}" in told and LEDGER.format("sample") in told
    assert undo.KEEP_ASIDE in notes and (aside / LEDGER.format("sample")).is_file(), "the ledger that can be read stays"


def test_an_unfinished_upgrade_with_a_whole_copy_moves_nothing(site, monkeypatch):  # noqa: F811
    made = Return(site, monkeypatch, {1: (live.PASS, live.PASS)}, phase="switching")
    undo.mark(made.data, made.checkout, decisions={"sample": 1})
    _, notes = undo.put_back(made.data, made.checkout)
    assert made.places(1) == [live.PASS] and undo.KEEP_ASIDE not in notes
    assert made.asked and all("check" in asked for asked in made.asked), "the opinions are compared, and no copy is asked about"


@pytest.mark.parametrize("what", ["the previous commit is missing", "the accounts cannot be read",
                                  "a changed file is not in the backup", "an entry is missing"])
def test_what_would_end_a_return_is_asked_before_anything_is_exchanged(site, monkeypatch, what):  # noqa: F811
    made = Return(site, monkeypatch, {1: (live.PASS, live.PASS)})
    archive = made.data / "backups" / "before.tar.gz"
    archive.parent.mkdir(exist_ok=True)
    with tarfile.open(archive, "w:gz"):
        pass
    undo.mark(made.data, made.checkout, decisions={"sample": 1}, archive=str(archive))
    if what.startswith("the previous"):
        def git(_, verb, *args):
            raise subprocess.CalledProcessError(1, "git")
        monkeypatch.setattr(undo, "_git", git)
    elif what.startswith("the accounts"):
        (made.kept / "accounts").mkdir()
        (made.kept / "accounts" / "accounts.sqlite").write_bytes(b"no database" * 100)
    elif what.startswith("a changed"):
        links = made.kept.parent / undo.LINKS
        links.write_text(json.dumps(["projects/sample/project.json", 1, 1]) + "\n")
        undo.write_record(made.data, made.checkout, undo.record(made.data), links=undo._digest(links))
    else:
        (made.kept / STORES[0]).unlink()
    with pytest.raises(undo.Refused):
        undo.put_back(made.data, made.checkout, undo.loss_digest(undo.losses(made.data)))
    untouched(made, "opened", 1)
