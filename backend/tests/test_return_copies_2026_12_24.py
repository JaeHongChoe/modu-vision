"""A return to the previous release takes out of the pass folder what is no pass by the data that is put back (R125).

The copies are real files in a registered output folder, and the moves are made by the program that a return starts."""
from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
from types import SimpleNamespace

import pytest

from backend import upgrade_return as undo
from backend.api.v2 import copy_records, live_copies as live
from backend.tests.output_copies import drain, publish, pytestmark, site  # noqa: F401

RUN = "a" * 32
CUT = '{"verdict": "합'
STORES = ("inspection-folders.sqlite", copy_records.FILE)


def name(pid):
    return f"{RUN}-{pid}-image.jpg"


def ledger(root, copies, *, waiting=()):
    """``copies``: {photo: (verdict of its record, a text that cannot be read (``CUT``) or None, folder of the copy by the
    list or None)}."""
    folder = root / "projects" / "sample"
    (folder / "v2").mkdir(parents=True, exist_ok=True)
    (folder / "project.json").write_text('{"id":"sample","name":"sample"}')
    path = folder / "v2" / "line-decisions.sqlite"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("attach database ? as mes", (str(path),))
        live.schema(db)
        db.execute("create table mes.decisions(id text primary key, at text, body text)")
        for pid, (verdict, label) in copies.items():
            if verdict:
                db.execute("insert into mes.decisions values(?,?,?)", (f"{RUN}-{pid}", "today", json.dumps(
                    dict(decisionId=f"{RUN}-{pid}", name="image.jpg", verdict=verdict)) if verdict != CUT else CUT))
            if label:
                db.execute("""insert into mes.copy_files(run,pid,snapshot,folder,name,photo,label,published,at)
                              values(?,?,'','보관함',?,'image.jpg',?,1,'')""", (RUN, pid, name(pid), label))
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
                return SimpleNamespace(stderr="")
            self.asked.append(json.loads(options["input"]))
            return subprocess.run(command, **options)
        monkeypatch.setattr(undo, "subprocess", SimpleNamespace(run=run, SubprocessError=subprocess.SubprocessError))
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
        written, = (self.checkout / undo.NOTES).glob("*.txt")
        return "\n".join(undo.loss_text(rows)), "\n".join(notes), written.read_text(encoding="utf-8")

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
    again, = made.asked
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
    (made.out / live.PASS / name(2)).write_bytes(b"of somebody else")
    _, told, _ = made.back()
    (tmp_path / "told").write_text(f"{told}\naside {tmp_path}\n", encoding="utf-8")
    (tmp_path / "return.json").write_text('{"previous": "abc"}')
    source = (Path(undo.__file__).parents[1] / "deploy" / "upgrade").read_text(encoding="utf-8")
    code = source[source.index("put_back() {"):]
    done = subprocess.run(["bash", "-euo", "pipefail", "-c", f"""
{code[:code.index(chr(10) + "}") + 2]}
kept=$1 data=$1 checkout=$1 way=$1 controller=true mode=return confirmed=1
tool() {{ if [[ $2 == put-back ]]; then cat "$kept/told"; fi; }}
git() {{ return 1; }}
start_service() {{ :; }}
confirm_start() {{ :; }}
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
