"""A file with the name of a copy and other bytes than the photo that was judged (R199).

It leaves the pass folder with the verdict all the same, because whoever reads that folder reads names. It gets a name that
says where it came from, is never deleted and never goes back, and a person is told where it lies. The list does not say that
the judged photo lies there."""
import os
import sqlite3
from contextlib import closing

import pytest

from backend.api.v2 import copy_records, decision_records, inspection, live_copies as copies, model_binding, store
from backend.tests.test_copy_folder_mark_2026_12_24 import acknowledge, again, export, exported
from backend.tests.test_crosscheck_allowed_folders_2026_12_20 import isolated, local  # noqa: F401
from backend.tests.test_crosscheck_allowed_folders_round2_2026_12_22 import line, sorted_pass  # noqa: F401
from backend.tests.test_crosscheck_paths import decide, shade, stop, until  # noqa: F401
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_pass_copy_place_2026_12_22 import no_round_by_itself  # noqa: F401

pytestmark = pytest.mark.usefixtures("opened_release")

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
    (model_binding.folder(project, "model") / "weights.bin").write_bytes(b"other files")
    copies.compare(project, again=True)
    again(project)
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
    # Only the photo, under its new name, may ever be subject to retention.
    paths = [f"{REJECT}/{file.name}" for file in rejected.iterdir()]
    until(lambda: [r.path for r in copy_records.written_to(copies._data(project), path.parents[1], paths)] == [f"{REJECT}/{name}"])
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


def stopped_at(monkeypatch, step, work):
    """The service stops at this step of a move, and nothing comes after it: no further look at the file, by whoever asks."""
    stopped, settle_file = [], copies._settle_file

    def stop_here(*args, **kwargs):
        stopped.append(True)
        raise RuntimeError("stopped")

    with monkeypatch.context() as patch:
        patch.setattr(copies, step, stop_here)
        patch.setattr(copies, "_settle_file", lambda *args: None if stopped else settle_file(*args))
        work()
        until(lambda: stopped and not any(one["running"] for one in copies._passes.values()))   # its thread stopped too


def test_it_is_told_after_a_stop_between_the_move_and_the_comparison(sorted_pass, monkeypatch):  # noqa: F811
    """The file has the name of the copy in 불합격 then. It is not the photo: when that passes again, nobody says that the
    copy of the pass lies there."""
    api, project, run, _, _, _, path = sorted_pass
    inode = saved_again(path)
    stopped_at(monkeypatch, "_replaced", lambda: say(api, run, project, "NG"))
    assert lies(path.parents[1], inode) == path.parents[1] / REJECT / path.name
    again(project, start=True)
    file = lies(path.parents[1], inode)
    assert file.parent.name == REJECT and "합격에서_옮김" in file.name
    for word in ("OK", "NG", "OK"):
        item, = copies.issues(project)["items"]
        assert (item["state"], item["place"], item["file"], item["other"]) == ("replaced", REJECT, f"{REJECT}/{file.name}", path.name)
        say(api, run, project, word)
        again(project, start=True)
    assert [one["state"] for one in copies.issues(project)["items"]] == ["replaced"]
    assert not list(path.parent.iterdir()) and file.read_bytes() == shade(12)


def test_after_a_stop_between_its_new_name_and_the_record_the_copy_is_reported_as_replaced(sorted_pass, monkeypatch):  # noqa: F811
    """The plan identifies the replacement by the file that left. A restart reports where it lies."""
    api, project, run, _, _, _, path = sorted_pass
    inode = saved_again(path)
    stopped_at(monkeypatch, "_record", lambda: say(api, run, project, "NG"))
    file = lies(path.parents[1], inode)
    assert file.parent.name == REJECT and "합격에서_옮김" in file.name

    def reported():
        found = lies(path.parents[1], inode)
        item, = copies.issues(project)["items"]
        assert (item["state"], item["place"], item["file"]) == ("replaced", found.parent.name, f"{REJECT}/{found.name}")

    again(project, start=True)
    reported()
    say(api, run, project, "OK")
    again(project, start=True)
    reported()
    assert not list(path.parent.iterdir()) and lies(path.parents[1], inode) == file


@pytest.mark.parametrize("missing", ["plan", "identity"])
def test_a_similar_name_without_proof_of_the_move_gives_no_location(sorted_pass, monkeypatch, missing):  # noqa: F811
    api, project, run, _, _, _, path = sorted_pass
    inode = saved_again(path)
    stopped_at(monkeypatch, "_record", lambda: say(api, run, project, "NG"))
    file = lies(path.parents[1], inode)
    if missing == "plan":
        with decision_records.connection(store.v2_dir(project)) as db:
            db.execute("update mes.live_copy_returns set leaves=null,leftAt=null,leftFile=null")
    else:
        saved_again(file)   # same name and bytes, a different file
    again(project, start=True)
    item, = copies.issues(project)["items"]
    assert (item["state"], item.get("place")) == ("missing", None)
    assert file.exists() and not list(path.parent.iterdir())


def test_the_name_of_a_watch_copy_is_never_that_of_another_photo(line):  # noqa: F811
    """An outside tool takes the first copy away, and a later photo with the same file name passes: its copy has its own
    number in its name. The first reject reports its copy as gone and touches nothing else."""
    api, project, run, share, *_ = line
    (share / "in" / "part.png").write_bytes(shade(200))
    until(lambda: len(list((share / "out" / PASS).glob("*.png"))) == 1)
    first, = (share / "out" / PASS).glob("*.png")
    first.unlink()
    (share / "in" / "part.png").unlink()
    (share / "in" / "part.png").write_bytes(shade(210))
    until(lambda: api.get(run).json()["processed"] == 2)
    until(lambda: len(list((share / "out" / PASS).glob("*.png"))) == 1)
    stop(api, run)
    later, = (share / "out" / PASS).glob("*.png")
    assert later.name != first.name
    inode = later.stat().st_ino
    say(api, run, project, "NG", pid=min(row["id"] for row in api.get(run + "/photos").json()["items"]))
    assert later.exists() and later.stat().st_ino == inode
    item, = copies.issues(project)["items"]
    assert (item["state"], item["file"]) == ("missing", first.name)


@pytest.fixture
def one_name(line, monkeypatch, request):  # noqa: F811
    """Two inspections, each with a passed photo of one name. The per-verdict copy of the first was taken away whole, and that
    of the second got its name, because both were made in one second (the clock stands still here)."""
    from datetime import datetime, timezone

    class Still(datetime):
        @classmethod
        def now(cls, tz=None):
            return fixed.astimezone(tz) if tz else fixed.replace(tzinfo=None)

    api, project, watch, share, *_ = line
    stop(api, watch)
    fixed, base, runs = datetime.now(timezone.utc), watch.split("/inspections")[0], []
    monkeypatch.setattr(inspection, "datetime", Still)
    for number, data in enumerate((shade(200), shade(200 if request.param == "the same picture" else 210))):
        sent = api.post(base + "/models/model/inspections/upload", files=[("files", ("part.png", data, "image/png"))])
        sent.raise_for_status()
        runs.append(base + "/inspections/" + sent.json()["id"])
        until(lambda: api.get(runs[-1]).json()["state"] == "completed")
        export(api, runs[-1]).raise_for_status()
        path, = exported(share)
        if not number:
            first = path
            path.parents[1].rename(share / "collected")
    assert path == first
    return api, project, runs, path, data


@pytest.mark.parametrize("one_name", ["another picture"], indirect=True)
@pytest.mark.parametrize("same_folder", [False, True])
def test_the_copy_of_another_record_is_not_taken_for_this_one(one_name, same_folder):
    """``same_folder``: the file system gave the new folders the numbers of the old ones."""
    api, project, (first, second), path, data = one_name
    if same_folder:
        with decision_records.connection(store.v2_dir(project)) as db:
            db.execute("update mes.copy_files set inside=(select inside from mes.copy_files where run=?)", (second.split("/")[-1],))
    inode = path.stat().st_ino
    say(api, first, project, "NG")
    assert path.stat().st_ino == inode and path.read_bytes() == data
    item, = copies.issues(project)["items"]
    assert (item["state"], item["run"]) == ("missing", first.split("/")[-1])
    again(project, start=True)
    assert path.stat().st_ino == inode and len(copies.issues(project)["items"]) == 1
    say(api, second, project, "NG")   # it follows its own record
    assert not path.exists() and (path.parents[1] / REJECT / path.name).stat().st_ino == inode
    assert len(copies.issues(project)["items"]) == 1


@pytest.mark.parametrize("one_name", ["the same picture"], indirect=True)
def test_the_copy_of_another_record_of_the_same_picture_is_that_records(one_name):
    _, project, (first, _), path, data = one_name
    inode = path.stat().st_ino
    with decision_records.connection(store.v2_dir(project)) as db:
        copy, = copies._listed(db, "run=?", (first.split("/")[-1],))
    row = dict(copy, target=REVIEW, tells=True, seen={}, passes=False, given_up=None, detail=None)
    assert copies._move(project, row, True)[:2] == (copies.MISSING, "copy_folder_gone")
    assert path.stat().st_ino == inode and path.read_bytes() == data


@pytest.mark.parametrize("held", ["the photo", "another file"])
def test_in_another_pass_folder_only_the_bytes_prove(sorted_pass, held):  # noqa: F811
    """The pass folder was put aside and another one made in its place. The photo itself leaves that one with the verdict, another
    file stays. Either way the copy stays due at its own folder, and nobody can record that as dealt with."""
    api, project, run, share, _, _, path = sorted_pass
    aside, photo = share / "aside", path.read_bytes()
    path.parent.rename(aside)
    path.parent.mkdir()
    path.write_bytes(photo if held == "the photo" else shade(12))
    rejected = path.parents[1] / REJECT / path.name
    rejected.parent.mkdir(exist_ok=True)
    rejected.write_bytes(shade(13))
    say(api, run, project, "NG")
    assert path.exists() == (held == "another file") and rejected.read_bytes() == shade(13)
    assert (aside / path.name).read_bytes() == photo
    with decision_records.connection(store.v2_dir(project)) as db:
        found, = db.execute("select kind,went,reason from mes.copy_findings").fetchall()
    assert tuple(found) == (("found", REJECT, "other_folder") if held == "the photo" else ("foreign", PASS, "other_folder"))
    shown = copies.issues(project)
    waiting, = [item for item in shown["items"] if item["state"] == "waiting"]
    assert waiting["folderChanged"] and shown["folderChanged"] == 1
    refused = acknowledge(api, run, dict(waiting, finding=None))
    assert (refused.status_code, refused.json()["code"]) == (409, "pass_copy_changed")
    again(project, start=True)
    assert copies.issues(project)["folderChanged"] == 1


def test_a_replaced_pass_folder_after_withdrawal_is_not_the_original_one(sorted_pass):  # noqa: F811
    api, project, run, share, _, _, path = sorted_pass
    photo = path.read_bytes()
    (model_binding.folder(project, "model") / "weights.bin").write_bytes(b"other files")
    copies.compare(project, again=True)
    again(project)
    held = path.parents[1] / REVIEW / path.name
    assert held.read_bytes() == photo
    path.parent.rename(share / "away")
    path.parent.mkdir()
    path.write_bytes(shade(12))
    say(api, run, project, "NG")
    assert path.read_bytes() == shade(12) and held.read_bytes() == photo
    item, = copies.issues(project)["items"]
    assert (item["state"], item["reason"]) == ("waiting", copies.NO_PROOF)
