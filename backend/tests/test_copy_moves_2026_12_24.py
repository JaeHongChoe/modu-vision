"""What a move of a copy may do in an output folder that people use too (``live_copies._move``): into the pass folder with
proof only, out of it always, never over a file, and never in another folder that has the same path now."""
import os
import shutil
import time

import pytest

from backend.api.v2 import copy_records, decision_records, inspection, live_copies as live, store
from backend.tests.test_carried_decisions import run_id
from backend.tests.test_copy_folders_follow_2026_12_23 import PASS, REJECT, REVIEW, a_stopped_copy, floor  # noqa: F401
from backend.tests.test_crosscheck_deletion_2026_12_24 import NAME, publish, site  # noqa: F401  (fixture)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

pytestmark = pytest.mark.skipif(not os.path.isdir("/proc"), reason="Linux installation")
MINE = b"a file of a person"


def move(site, target, name=NAME, **more):  # noqa: F811
    row = dict(folder="보관함", name=name, exact=True, target=target, **more)
    return live._move(site.project, row, False), row


def drained():
    live._recorder.submit(lambda: None).result(30)


def there(site):  # noqa: F811
    return sorted(str(path.relative_to(site.out)) for path in site.out.rglob("*") if path.is_file())


@pytest.fixture(params=["kernel", "network drive"])
def volume(request, monkeypatch):
    """A volume that refuses a taken name by itself, and one that cannot be asked for that."""
    if request.param != "kernel":
        monkeypatch.setattr(live, "_renameat2", None)
    else:
        assert live._renameat2 is not None


# ---------------------------------------------------------------- one file

@pytest.mark.parametrize("target", [REJECT, REVIEW])
def test_a_copy_leaves_the_pass_folder_under_a_free_name(site, volume, target):  # noqa: F811
    source, taken = publish(site, PASS), site.out / target / NAME
    taken.parent.mkdir()
    taken.write_bytes(MINE)
    moved, row = move(site, target)
    drained()
    assert moved == (live.NOTED, live.TAKEN, target) and not source.exists()
    free = site.out / target / row["renamed"]
    assert taken.read_bytes() == MINE and free.read_bytes() == b"original" and free.name.startswith("a" * 32 + "-1-image (보존 ")
    # Its record followed, so it goes on from there, and its period removes it and not the other one.
    assert site.recorded() == [f"{target}/{free.name}"]
    assert move(site, PASS, free.name)[0] == (live.MOVED, None, PASS)
    drained()
    assert site.sweep().removed == 1 and there(site) == [f"{target}/{NAME}"]


@pytest.mark.parametrize("source, target", [(REVIEW, REJECT), (REJECT, REVIEW), (REVIEW, PASS)])
def test_a_copy_outside_the_pass_folder_waits_for_a_name_that_is_taken(site, volume, source, target):  # noqa: F811
    copy, taken = publish(site, source), site.out / target / NAME
    taken.parent.mkdir()
    taken.write_bytes(MINE)
    assert move(site, target)[0] == (live.FAILED, live.TAKEN, source)
    assert copy.read_bytes() == b"original" and taken.read_bytes() == MINE
    taken.unlink()
    assert move(site, target)[0] == (live.MOVED, None, target)


def test_the_same_bytes_under_the_name_are_enough(site, volume):  # noqa: F811
    source, other = publish(site, PASS), site.out / REJECT / NAME
    other.parent.mkdir()
    other.write_bytes(b"original")
    kept = other.stat()
    assert move(site, REJECT)[0] == (live.MOVED, None, REJECT)
    assert there(site) == [f"{REJECT}/{NAME}"] and os.path.samestat(kept, other.stat())


def test_a_long_name_stays_within_the_limit_of_the_volume(site):  # noqa: F811
    name = "a" * 32 + "-1-" + "나" * 70 + ".png"
    publish(site, PASS, name)
    (site.out / REJECT).mkdir()
    (site.out / REJECT / name).write_bytes(MINE)
    moved, row = move(site, REJECT, name)
    assert moved[0] == live.NOTED and row["renamed"].endswith(".png") and len(os.fsencode(row["renamed"])) <= 255


def bytes_changed(path):
    before = path.stat()
    path.write_bytes(b"0riginal")   # as long, and the time is put back
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))


def replaced(path):
    before = path.stat()
    shutil.copy(path, path.with_name("other"))
    os.replace(path.with_name("other"), path)
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))


CHANGES = dict(bytes=bytes_changed, time=lambda path: os.utime(path, ns=(1, 1)), number=replaced,
               size=lambda path: path.write_bytes(MINE))


@pytest.mark.parametrize("change", CHANGES)
def test_a_file_that_is_not_the_one_on_record_enters_no_pass_folder_and_leaves_it(site, change):  # noqa: F811
    copy = publish(site, REVIEW)
    CHANGES[change](copy)
    body = copy.read_bytes()
    assert move(site, PASS)[0] == (live.FAILED, live.NO_PROOF, REVIEW)
    assert there(site) == [f"{REVIEW}/{NAME}"]
    (site.out / PASS).mkdir(exist_ok=True)
    os.rename(copy, site.out / PASS / NAME)   # a person puts it there: nothing is moved for a pass
    assert move(site, PASS)[0][0] == live.MOVED
    assert move(site, REJECT)[0] == (live.MOVED, None, REJECT)
    assert (site.out / REJECT / NAME).read_bytes() == body


@pytest.mark.parametrize("damage", ["no row", "no store", "damaged store"])
def test_a_copy_without_a_record_only_leaves_the_pass_folder(site, damage):  # noqa: F811
    publish(site, REVIEW)
    store_file = site.data / copy_records.FILE
    if damage == "no row":
        with copy_records.connection(site.data) as db, db:
            db.execute("delete from copies")
    elif damage == "no store":
        store_file.unlink()
    else:
        store_file.write_bytes(b"damaged" * 1000)
    assert move(site, PASS)[0] == (live.FAILED, live.NO_PROOF, REVIEW)
    os.rename(site.out / REVIEW, site.out / PASS)
    assert move(site, REJECT)[0] == (live.MOVED, None, REJECT)


def test_the_proof_of_the_look_holds_for_the_same_file_only(site, monkeypatch):  # noqa: F811
    """The file is read before the locks are taken. Under them only one that changed since is read again."""
    copy, read = publish(site, REVIEW), []
    digest = copy_records.digest
    monkeypatch.setattr(copy_records, "digest", lambda fd: (read.append(fd), digest(fd))[1])
    found, row = move(site, None, prove=True)
    assert found == (live.FOUND, None, REVIEW) and len(read) == 1
    before = copy.stat()
    bytes_changed(copy)
    assert move(site, PASS, proof=row["proof"])[0] == (live.FAILED, live.NO_PROOF, REVIEW) and len(read) == 2
    copy.write_bytes(b"original")
    os.utime(copy, ns=(before.st_atime_ns, before.st_mtime_ns))
    _, row = move(site, None, prove=True)
    read.clear()
    assert move(site, PASS, proof=row["proof"])[0] == (live.MOVED, None, PASS) and not read


# ---------------------------------------------------------------- the folder

@pytest.mark.parametrize("target", [REJECT, REVIEW, PASS])
def test_nothing_is_moved_in_another_folder_at_the_same_path(site, target):  # noqa: F811
    source = REVIEW if target == PASS else PASS
    publish(site, source)
    away = site.out.rename(site.out.with_name("away"))
    shutil.copytree(away, site.out)
    assert move(site, target)[0] == (live.FAILED, live.OTHER_FOLDER, source)
    assert there(site) == [f"{source}/{NAME}"]
    shutil.rmtree(site.out)
    away.rename(site.out)
    assert move(site, target)[0] == (live.MOVED, None, target)


@pytest.mark.parametrize("changed", [False, True])
def test_a_drive_with_a_new_device_number_is_known_by_the_file_itself(site, changed):  # noqa: F811
    """A network drive that is connected again. The file number alone says little: the top of every drive has the same."""
    copy = publish(site, PASS)
    with copy_records.connection(site.data) as db, db:
        assert db.execute("update copies set root_dev=root_dev+1").rowcount == 1
    if changed:
        copy.write_bytes(MINE)
    assert move(site, REJECT)[0] == ((live.FAILED, live.OTHER_FOLDER, PASS) if changed else (live.MOVED, None, REJECT))


def test_a_record_of_an_earlier_version_has_no_device(site):  # noqa: F811
    publish(site, REVIEW)
    with copy_records.connection(site.data) as db, db:
        db.execute("alter table copies drop column root_dev")
    assert move(site, PASS)[0] == (live.MOVED, None, PASS)


# ---------------------------------------------------------------- the status, and what a person does

def items(floor):  # noqa: F811
    found = floor.api.get(floor.base + "/operations-status").raise_for_status().json()["passCopyIssues"]
    return found and found["items"]


def acknowledge(floor, item):  # noqa: F811
    return floor.api.post(floor.base + "/operations-status/pass-copies/acknowledge", json=dict(
        items=[dict(run=item["run"], photoId=item["photoId"])], note="두 파일을 대조했습니다."))


def settled(floor):  # noqa: F811
    live.settle(floor.project, wait=None, join=True)
    drained()


@pytest.mark.parametrize("kind", ["watch", "sorted"])
def test_the_status_names_both_files_until_somebody_has_looked(floor, kind):  # noqa: F811
    part = floor.copied(kind)
    floor.say(part, "OK")
    settled(floor)
    copy, = floor.out.rglob("*.png")
    taken = copy.parent.parent / REJECT / copy.name
    taken.parent.mkdir(exist_ok=True)
    taken.write_bytes(MINE)
    floor.say(part, "NG")
    settled(floor)
    item, = items(floor)
    path, had = floor.out / item["path"], floor.out / item["taken"]
    assert (item["state"], item["reason"]) == ("noted", live.TAKEN) and had == taken and path.parent == taken.parent
    assert had.read_bytes() == MINE and path.read_bytes() != MINE and not copy.exists()
    assert acknowledge(floor, item).status_code == 200 and items(floor) is None
    assert acknowledge(floor, item).json()["code"] == "pass_copy_changed"
    # The copy follows its record under the new name, and a file that is missing later is reported although this was acknowledged.
    floor.say(part, "OK")
    settled(floor)
    assert (copy.parent / path.name).is_file() and not path.exists() and items(floor) is None
    (copy.parent / path.name).unlink()
    floor.say(part, "NG")
    settled(floor)
    assert [item["state"] for item in items(floor)] == ["missing"] and had.read_bytes() == MINE


def test_a_changed_copy_waits_with_its_reason_until_a_person_decides(floor):  # noqa: F811
    part = floor.copied("watch")
    copy, = floor.out.rglob("*.png")
    copy.write_bytes(MINE)
    floor.say(part, "OK")
    settled(floor)
    item, = items(floor)
    assert (item["state"], item["place"], item["target"], item["reason"]) == ("waiting", REVIEW, PASS, live.NO_PROOF)
    assert acknowledge(floor, item).json()["code"] == "pass_copy_changed" and floor.files(part.run) == [(1, REVIEW)]
    floor.say(part, "NG")
    settled(floor)
    assert items(floor) is None and floor.files(part.run) == [(1, REJECT)]


# ---------------------------------------------------------------- a copy that was never published

def test_an_unfinished_folder_loses_the_files_of_the_plan_only(floor, monkeypatch):  # noqa: F811
    run, summary = floor.inspected("a.png")
    with monkeypatch.context() as patch:
        patch.setattr(shutil, "rmtree", lambda *args, **kwargs: None)   # the server stops: it takes nothing away itself
        a_stopped_copy(floor, monkeypatch, run, False)
    stage, = floor.out.iterdir()
    planned, = (path for path in stage.rglob("*") if path.is_file())
    assert stage.name.startswith(".")
    note, edited = stage / "note.txt", planned.with_name("b.png")
    note.write_bytes(MINE)
    # A second planned file, which a person has changed since.
    with decision_records.connection(store.v2_dir(floor.project)) as db:
        db.execute("""insert into mes.copy_files select run,2,snapshot,folder,'b.png',exact,photo,label,pixels,published,
                      depends,stage,at,earlier from mes.copy_files""")
    edited.write_bytes(MINE)
    shutil.copy(inspection.home(floor.project) / run_id(run) / "1", inspection.home(floor.project) / run_id(run) / "2")
    assert live.unfinished(floor.project) == 1
    assert not planned.exists() and edited.read_bytes() == note.read_bytes() == MINE
    item, = items(floor)
    assert (item["state"], item["reason"], item["path"], item["photoId"]) == ("noted", live.STAGE, stage.name, 1)
    assert live.unfinished(floor.project) == 0
    assert acknowledge(floor, item).status_code == 200 and items(floor) is None and note.exists()


def test_an_unfinished_folder_of_the_server_alone_goes_whole(floor, monkeypatch):  # noqa: F811
    run, _ = floor.inspected("a.png")
    with monkeypatch.context() as patch:
        patch.setattr(shutil, "rmtree", lambda *args, **kwargs: None)
        a_stopped_copy(floor, monkeypatch, run, False)
    assert len(list(floor.out.iterdir())) == 1
    assert live.unfinished(floor.project) == 1 and not list(floor.out.iterdir()) and items(floor) is None


# ---------------------------------------------------------------- the ledger is lost

@pytest.mark.parametrize("kind", ["watch", "sorted"])
@pytest.mark.parametrize("taken", [False, True])
def test_what_leaves_by_its_receipt_is_recorded_at_its_new_place(floor, monkeypatch, kind, taken):  # noqa: F811
    """``out_by_receipts``. The comparison of an upgrade moves nothing: a return would not bring the file back."""
    part = floor.copied(kind)
    floor.say(part, "OK")
    settled(floor)
    copy, = floor.out.rglob("*.png")
    other = copy.parent.parent / REVIEW / copy.name
    if taken:
        other.write_bytes(MINE)
    data, key = store.v2_dir(floor.project).parent.parent.parent, str(store.v2_dir(floor.project))
    live._retry_at.pop(key, None)
    monkeypatch.setenv("MODU_UPGRADE_COMPARISON", "1")
    live.out_by_receipts(floor.project)
    assert copy.is_file() and key not in live._retry_at
    monkeypatch.delenv("MODU_UPGRADE_COMPARISON")
    live.out_by_receipts(floor.project)
    drained()
    live._retry_at[key] = time.monotonic() + 3600
    now, = (path for path in other.parent.iterdir() if not taken or path.name != copy.name)
    assert not copy.exists() and live.left_by_receipts(floor.project) is None
    assert not taken or other.read_bytes() == MINE
    with copy_records.connection(data) as db:
        row, = db.execute("select * from copies").fetchall()
    assert floor.out / row["path"] == now and row["ino"] == now.stat().st_ino
    root = inspection.home(floor.project) / part.id
    with inspection.connection(root) as db:
        table, name, label = (("snapshots", "copiedName", "copiedLabel") if kind == "watch" else ("export_copies", "name", "label"))
        assert tuple(db.execute(f"select {name},{label} from {table}").fetchone()) == (now.name, REVIEW)
