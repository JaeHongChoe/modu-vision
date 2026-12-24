"""A file with the name of a copy and other bytes than the photo that was judged (R199).

It leaves the pass folder with the verdict all the same, because whoever reads that folder reads names. It gets a name that
says where it came from, is never deleted and never goes back, and a person is told where it lies. The list does not say that
the judged photo lies there."""
import os
import sqlite3
import time
from contextlib import closing

import pytest

from backend.api.v2 import decision_records, inspection, live_copies as copies, model_binding, store
from backend.tests.test_copy_folder_mark_2026_12_24 import acknowledge, again, export, exported
from backend.tests.test_crosscheck_allowed_folders_2026_12_20 import isolated, local  # noqa: F401
from backend.tests.test_crosscheck_allowed_folders_round2_2026_12_22 import line, sorted_pass  # noqa: F401
from backend.tests.test_crosscheck_paths import decide, shade, stop, until  # noqa: F401
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_pass_copy_place_2026_12_22 import no_round_by_itself  # noqa: F401

PASS, REJECT, REVIEW = copies.FOLDERS


def say(api, run, project, word, pid=1):
    rows = {row["id"]: row for row in api.get(run + "/photos").json()["items"]}
    decide(api, run, api.get(run).json(), pid, word, rows[pid]["decisionRevision"], override=True, visibleMs=700).raise_for_status()
    again(project)


def saved_again(path, data=None):
    """As a viewer saves it: a new file takes the place of the old one."""
    new = path.with_name("viewer.tmp")
    new.write_bytes(shade(12) if data is None else data)
    os.replace(new, path)
    return path.stat().st_ino


def lies(root, inode):
    found, = [path for path in root.rglob("*.png") if path.stat().st_ino == inode]
    return found


def on_record(project, run, publication=""):
    """What the list, the queue and the receipt say of the copy."""
    with decision_records.connection(store.v2_dir(project)) as db:
        label, = db.execute("select label from mes.copy_files where snapshot=?", (publication,)).fetchone()
        row = db.execute("select state,detail from mes.live_copy_returns where publication=?", (publication,)).fetchone()
    with closing(sqlite3.connect(inspection.home(project) / run.split("/")[-1] / "run.sqlite")) as db:
        receipt, = db.execute(*(("select label from export_copies where snapshot=?", (publication,)) if publication else
                                ("select copiedLabel from snapshots",))).fetchone()
    return label, row and tuple(row), receipt


def copied(sorted_pass, kind):  # noqa: F811
    """The copy of a watch or of a per-verdict copy: its file, and the name of its publication."""
    api, _, run, share, *_, path = sorted_pass
    if kind == "watch":
        return path, ""
    export(api, run).raise_for_status()
    file, = exported(share)
    return file, file.parents[1].name


@pytest.mark.parametrize("kind", ["watch", "export"])
def test_another_file_under_the_name_of_the_copy_leaves_with_the_reject_and_is_told(sorted_pass, kind):  # noqa: F811
    api, project, run, *_ = sorted_pass
    path, publication = copied(sorted_pass, kind)
    inode = saved_again(path)
    say(api, run, project, "NG")
    file = lies(path.parents[1], inode)
    assert not path.exists() and file.parent.name == REJECT and file.read_bytes() == shade(12)
    assert "합격에서_옮김" in file.name and not (file.parent / path.name).exists()
    item, = copies.issues(project)["items"]
    where = (publication + "/" if publication else "") + f"{REJECT}/{file.name}"
    assert (item["state"], item["place"], item["file"], item["other"]) == ("replaced", REJECT, where, path.name)
    assert on_record(project, run, publication) == (PASS, ("gone", "replaced"), PASS)   # nobody says that the photo lies in 불합격
    again(project, start=True)
    assert [one["state"] for one in copies.issues(project)["items"]] == ["replaced"]   # one line, also after a start
    assert acknowledge(api, run, item).status_code == 200
    again(project, start=True)
    assert copies.issues(project) is None and file.exists()


@pytest.mark.parametrize("kind", ["watch", "export"])
def test_the_same_bytes_are_the_copy_whoever_saved_them(sorted_pass, kind):  # noqa: F811
    api, project, run, *_ = sorted_pass
    path, publication = copied(sorted_pass, kind)
    inode = saved_again(path, path.read_bytes())
    say(api, run, project, "NG")
    assert lies(path.parents[1], inode) == path.parents[1] / REJECT / path.name
    assert copies.issues(project) is None and on_record(project, run, publication) == (REJECT, ("moved", None), REJECT)


def test_such_a_file_never_goes_back_and_is_never_deleted(sorted_pass):  # noqa: F811
    api, project, run, _, _, _, path = sorted_pass
    inode = saved_again(path)
    for word in ("NG", "OK", "NG", "OK"):
        say(api, run, project, word)
        again(project, start=True)
        assert not list(path.parent.iterdir()) and lies(path.parents[1], inode).read_bytes() == shade(12)
        assert [one["state"] for one in copies.issues(project)["items"]] == ["replaced"]


def test_a_second_such_file_is_told_by_itself(sorted_pass):  # noqa: F811
    api, project, run, _, _, _, path = sorted_pass
    first = saved_again(path)
    say(api, run, project, "NG")
    second = saved_again(path, shade(13))
    again(project, start=True)
    assert not path.exists() and lies(path.parents[1], first) != lies(path.parents[1], second)
    assert [one["state"] for one in copies.issues(project)["items"]] == ["replaced"] * 2


def test_the_copy_itself_is_still_looked_for(sorted_pass):  # noqa: F811
    """Whoever took the photo away puts it back under its name: it is moved like any copy."""
    api, project, run, _, _, _, path = sorted_pass
    photo = path.read_bytes()
    saved_again(path)
    say(api, run, project, "NG")
    path.write_bytes(photo)
    again(project, start=True)
    assert not path.exists() and (path.parents[1] / REJECT / path.name).read_bytes() == photo
    assert on_record(project, run) == (REJECT, ("moved", None), REJECT)
    assert [one["state"] for one in copies.issues(project)["items"]] == ["replaced"]


def test_a_pass_that_the_project_holds_takes_such_a_file_out_as_well(sorted_pass):  # noqa: F811
    api, project, run, _, _, _, path = sorted_pass
    weights = model_binding.folder(project, "model") / "weights.bin"
    original, inode = weights.read_bytes(), saved_again(path)
    weights.write_bytes(b"other files")
    copies.compare(project, again=True)
    again(project)
    assert lies(path.parents[1], inode).parent.name == REVIEW and not path.exists()
    weights.write_bytes(original)
    copies.compare(project, again=True)
    again(project)
    assert not path.exists() and lies(path.parents[1], inode).parent.name == REVIEW
    assert [one["state"] for one in copies.issues(project)["items"]] == ["replaced"]


def test_the_copy_in_another_folder_goes_on_and_the_other_file_is_told(sorted_pass):  # noqa: F811
    """The copy lies in 재검, and another file came under its name into the pass folder. No file replaces one."""
    api, project, run, _, _, _, path = sorted_pass
    photo = path.read_bytes()
    say(api, run, project, "REVIEW")
    assert (path.parents[1] / REVIEW / path.name).read_bytes() == photo
    path.write_bytes(shade(12))
    (path.parents[1] / REJECT).mkdir(exist_ok=True)
    (path.parents[1] / REJECT / path.name).write_bytes(shade(13))   # and a third one lies where they go
    inode = path.stat().st_ino
    say(api, run, project, "NG")
    rejected = path.parents[1] / REJECT
    assert sorted(file.read_bytes() for file in rejected.iterdir()) == sorted([photo, shade(12), shade(13)])
    assert (rejected / path.name).read_bytes() == shade(13) and not path.exists()
    with decision_records.connection(store.v2_dir(project)) as db:
        label, name = db.execute("select label,name from mes.copy_files").fetchone()
    assert label == REJECT and (rejected / name).read_bytes() == photo
    item, = copies.issues(project)["items"]
    assert item["state"] == "replaced" and item["file"] == f"{REJECT}/{lies(path.parents[1], inode).name}"


def test_nothing_changes_where_the_bytes_of_the_photo_are_not_on_record(sorted_pass, monkeypatch):  # noqa: F811
    api, project, run, _, _, _, path = sorted_pass
    inode = saved_again(path)
    monkeypatch.setattr(copies, "_digests", lambda root, pid: set())
    say(api, run, project, "NG")
    assert lies(path.parents[1], inode) == path.parents[1] / REJECT / path.name and copies.issues(project) is None


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads every file")
def test_a_file_that_cannot_be_read_is_not_called_another_one(sorted_pass):  # noqa: F811
    api, project, run, _, _, _, path = sorted_pass
    path.chmod(0)
    say(api, run, project, "NG")
    assert (path.parents[1] / REJECT / path.name).exists() and copies.issues(project) is None


def test_it_is_told_after_a_drive_that_confirmed_the_move_only_later(sorted_pass, monkeypatch):  # noqa: F811
    api, project, run, _, _, _, path = sorted_pass
    inode, flush, refused = saved_again(path), copies._flush, []

    def once(*files):
        if not refused:
            refused.append(True)
            raise OSError(5, "not yet")
        flush(*files)

    monkeypatch.setattr(copies, "_flush", once)
    say(api, run, project, "NG")
    again(project)
    assert refused and "합격에서_옮김" in lies(path.parents[1], inode).name and not path.exists()
    assert [one["state"] for one in copies.issues(project)["items"]] == ["replaced"]


@pytest.mark.parametrize("kind", ["watch", "export"])
def test_the_name_of_a_copy_is_never_that_of_another_record(line, kind):  # noqa: F811
    """An outside tool takes the first copy away, and a later photo with the same file name passes: its copy has its own
    number in its name, or lies in a folder of its own. The first reject reports its copy as gone and touches nothing else."""
    api, project, run, share, *_ = line
    (share / "in" / "part.png").write_bytes(shade(200))
    until(lambda: len(list((share / "out" / PASS).glob("*.png"))) == 1)
    first, = (share / "out" / PASS).glob("*.png")
    if kind == "export":
        stop(api, run)
        export(api, run).raise_for_status()
        first, = exported(share)
    first.unlink()
    if kind == "export":
        first.parent.rmdir()
        for left in first.parents[1].iterdir():
            left.rmdir()
        first.parents[1].rmdir()
        time.sleep(1.1)   # a per-verdict copy is named with the second it was made in
        export(api, run).raise_for_status()
        later, = exported(share)
        assert later.parents[1] != first.parents[1]
    else:
        (share / "in" / "part.png").unlink()
        (share / "in" / "part.png").write_bytes(shade(210))
        until(lambda: api.get(run).json()["processed"] == 2)
        until(lambda: len(list((share / "out" / PASS).glob("*.png"))) == 1)
        stop(api, run)
        later, = (share / "out" / PASS).glob("*.png")
    assert (later.parents[1], later.name) != (first.parents[1], first.name)
    inode = later.stat().st_ino
    if kind == "watch":
        say(api, run, project, "NG", pid=min(row["id"] for row in api.get(run + "/photos").json()["items"]))
        assert later.exists() and later.stat().st_ino == inode
    else:   # the same photo: each of its copies follows it, and only the one that is there moves
        say(api, run, project, "NG")
        assert lies(share / "out", inode).parent.name == REJECT
    item, = copies.issues(project)["items"]
    assert (item["state"], item["file"].endswith(first.name)) == ("missing", True)
