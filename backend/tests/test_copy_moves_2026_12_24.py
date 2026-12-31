"""What a move of a copy may do in an output folder that people use too (``live_copies._move``). Every file is proven by
itself: out of the pass folder goes the copy or the same photo, between the other two and into the pass folder only the
file on record, never over a file; and the duty to take a copy out ends where it was proven out."""
from contextlib import contextmanager
import errno
import math
import os
import shutil
import threading
import time

import pytest

from backend.api.v2 import copy_records, decision_records, inspection, inspection_folders, inspection_retention, live_copies as live, store
from backend.tests.output_copies import NAME, drain, publish, site  # noqa: F401  (fixture)
from backend.tests.test_carried_decisions import run_id
from backend.tests.test_copy_folders_follow_2026_12_23 import (  # noqa: F401  (floor: fixture)
    PASS, REJECT, REVIEW, a_round_of_the_loop, a_stopped_copy, floor, ledger_goes, until,
)
from backend.tests.test_copy_retention_2026_12_22 import opened
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import percent
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart
from backend.tests.test_team_server import team  # noqa: F401  (fixture)
from backend.tests.test_verdict_enumeration import _copy

pytestmark = pytest.mark.skipif(not os.path.isdir("/proc"), reason="Linux installation")
MINE = b"a file of a person"


def move(site, target, name=NAME, **more):  # noqa: F811
    row = dict(folder="보관함", name=name, exact=True, target=target, **more)
    return live._move(site.project, row, False), row


def there(site):  # noqa: F811
    return sorted(str(path.relative_to(site.out)) for path in site.out.rglob("*") if path.is_file())


def refused(*args, **kwargs):
    raise OSError(errno.ENOTSUP, "not on this volume")


@pytest.fixture(params=["kernel", "links", "copy"])
def volume(request, monkeypatch):
    """A volume that refuses a taken name by itself; one that cannot be asked for that; and one without second names."""
    if request.param == "kernel":
        assert live._renameat2 is not None
        return
    monkeypatch.setattr(live, "_renameat2", None)
    if request.param == "copy":
        monkeypatch.setattr(os, "link", refused)


def store_photo(site, body=b"original"):  # noqa: F811
    """The photo that the inspection of ``NAME`` keeps."""
    photo = inspection.home(site.project) / ("a" * 32) / "1"
    photo.parent.mkdir(parents=True)
    photo.write_bytes(body)
    return dict(run="a" * 32, pid=1)


# ---------------------------------------------------------------- one file

@pytest.mark.parametrize("target", [REJECT, REVIEW])
def test_a_copy_leaves_the_pass_folder_under_a_free_name(site, volume, target):  # noqa: F811
    source, taken = publish(site, PASS), site.out / target / NAME
    taken.parent.mkdir()
    taken.write_bytes(MINE)
    moved, row = move(site, target)
    drain()
    assert moved == (live.NOTED, live.TAKEN, target) and not source.exists()
    free = site.out / target / row["renamed"]
    assert taken.read_bytes() == MINE and free.read_bytes() == b"original" and free.name.startswith("a" * 32 + "-1-image (보존 ")
    # Its record followed, so it goes on from there, and its period removes it and not the other one.
    assert site.recorded() == [f"{target}/{free.name}"]
    assert move(site, PASS, free.name)[0] == (live.MOVED, None, PASS)
    drain()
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
    os.rename(copy, site.out / PASS / NAME)   # a person puts it there: nothing is moved for a pass, and other bytes are named
    assert move(site, PASS)[0] == ((live.FAILED, live.NAMESAKE, PASS) if change in ("bytes", "size") else
                                   (live.MOVED, "already_there", PASS))
    assert move(site, REJECT)[0] == (live.MOVED, None, REJECT)
    assert (site.out / REJECT / NAME).read_bytes() == body


@pytest.mark.parametrize("target", [REJECT, REVIEW])
def test_another_file_under_the_name_stays_in_the_pass_folder_and_is_named(site, target):  # noqa: F811
    copy = publish(site, PASS)
    copy.rename(site.data / "taken")   # the next process took it, and a file of its own has the name now
    copy.write_bytes(MINE)
    assert move(site, target)[0] == (live.FAILED, live.NO_PROOF, PASS)
    assert there(site) == [f"{PASS}/{NAME}"] and copy.read_bytes() == MINE


def damaged(site, how):  # noqa: F811
    store_file = site.data / copy_records.FILE
    if how == "no row":
        with copy_records.connection(site.data) as db, db:
            db.execute("delete from copies")
    elif how == "no store":
        store_file.unlink()
    else:
        store_file.write_bytes(b"damaged" * 1000)


@pytest.mark.parametrize("how", ["no row", "no store", "damaged store"])
def test_without_a_record_and_without_the_photo_no_file_is_moved(site, how):  # noqa: F811
    publish(site, REVIEW)
    damaged(site, how)
    for target in (PASS, REJECT):
        assert move(site, target)[0] == (live.FAILED, live.NO_PROOF, REVIEW)
    os.rename(site.out / REVIEW, site.out / PASS)
    assert move(site, REJECT)[0] == (live.FAILED, live.NO_PROOF, PASS)


def test_without_a_record_the_photo_of_the_inspection_takes_the_copy_out_of_the_pass_folder_only(site):  # noqa: F811
    copy, facts = publish(site, PASS), store_photo(site)
    damaged(site, "no row")
    assert move(site, REJECT, **facts)[0] == (live.MOVED, None, REJECT)
    assert move(site, REJECT, **facts)[0] == (live.MOVED, "already_there", REJECT)
    for target in (REVIEW, PASS):
        assert move(site, target, **facts)[0] == (live.FAILED, live.NO_PROOF, REJECT)
    os.rename(site.out / REJECT / NAME, copy)
    copy.write_bytes(MINE)
    assert move(site, REJECT, **facts)[0] == (live.FAILED, live.NO_PROOF, PASS) and copy.read_bytes() == MINE


# ---------------------------------------------------------------- the file that was compared, and no other

def saved_at(monkeypatch, moment, path):
    """At this moment of a move somebody takes the file away and saves another one under its name."""
    kept = path.with_name("kept")

    def save():
        if not kept.exists():
            path.rename(kept)
            path.write_bytes(MINE)

    if moment == "while the folder is opened":
        real = inspection.child_directory
        monkeypatch.setattr(inspection, "child_directory", lambda parent, name: (save(), real(parent, name))[1])
    elif moment == "while the record is written":
        real = copy_records.claiming
        monkeypatch.setattr(copy_records, "claiming", lambda *args: (save(), real(*args))[1])
    elif moment == "in the last moment":
        real, asked = live.is_file, []

        def answers(file, name, folder):
            found = real(file, name, folder)
            if not asked:
                asked.append(True)
                save()
            return found
        monkeypatch.setattr(live, "is_file", answers)
    return kept


@pytest.mark.parametrize("source, target", [(PASS, REJECT), (PASS, REVIEW), (REVIEW, REJECT), (REVIEW, PASS)])
@pytest.mark.parametrize("moment", ["while the folder is opened", "while the record is written"])
def test_a_file_that_is_saved_during_the_move_is_left_alone(site, monkeypatch, volume, source, target, moment):  # noqa: F811
    path = publish(site, source)
    kept = saved_at(monkeypatch, moment, path)
    moved, row = move(site, target)
    drain()
    assert moved == (live.FAILED, live.REPLACED, source) and "renamed" not in row and "out" not in row
    assert path.read_bytes() == MINE and kept.read_bytes() == b"original"
    assert there(site) == sorted([f"{source}/{NAME}", f"{source}/kept"]) and site.recorded() == [f"{source}/{NAME}"]
    # Now it is any other file under the name.
    assert move(site, target)[0] == (live.FAILED, live.NO_PROOF, source) and path.read_bytes() == MINE


def test_a_file_that_is_saved_in_the_last_moment_counts_as_nothing(site, monkeypatch, volume):  # noqa: F811
    """Between the last question and the rename. No system call moves an open file, so the kernel moves that file: it is
    named, and the copy has not left. A second name is taken back, and a copy is one of the right file."""
    path = publish(site, PASS)
    kept = saved_at(monkeypatch, "in the last moment", path)
    moved, row = move(site, REJECT)
    drain()
    if live._renameat2 is None:
        assert moved == (live.FAILED, live.REPLACED, PASS) and path.read_bytes() == MINE
        assert there(site) == sorted([f"{PASS}/{NAME}", f"{PASS}/kept"])
    else:
        assert moved == (live.FAILED, live.ANOTHER, None) and (site.out / REJECT / NAME).read_bytes() == MINE
    assert kept.read_bytes() == b"original" and site.recorded() == [f"{PASS}/{NAME}"]
    assert "renamed" not in row and "out" not in row


def test_the_old_name_stays_when_it_belongs_to_another_file_by_then(site, monkeypatch):  # noqa: F811
    """After the second name was given, and before the first is taken away (``_rename``)."""
    path, link = publish(site, PASS), os.link

    def linked(*args, **kwargs):
        link(*args, **kwargs)
        path.unlink()
        path.write_bytes(MINE)
    monkeypatch.setattr(live, "_renameat2", None)
    monkeypatch.setattr(os, "link", linked)
    assert move(site, REJECT)[0] == (live.FAILED, live.REPLACED, PASS)
    drain()
    assert path.read_bytes() == MINE and (site.out / REJECT / NAME).read_bytes() == b"original"
    assert site.recorded() == [f"{REJECT}/{NAME}"], "the copy itself has arrived"
    assert move(site, REJECT)[0] == (live.MOVED, "already_there", REJECT) and path.read_bytes() == MINE


@pytest.mark.parametrize("same", ["file", "bytes"])
def test_the_name_that_is_not_needed_any_more_goes_only_with_its_file(site, monkeypatch, same):  # noqa: F811
    """The target has the copy already, by a second name or by its bytes (``_give``)."""
    path, other, asked = publish(site, PASS), site.out / REJECT / NAME, live.take_away
    other.parent.mkdir()
    os.link(path, other) if same == "file" else other.write_bytes(b"original")

    def late(file, name, folder):
        path.unlink()
        path.write_bytes(MINE)
        return asked(file, name, folder)
    monkeypatch.setattr(live, "take_away", late)
    assert move(site, REJECT)[0] == (live.FAILED, live.REPLACED, PASS)
    assert path.read_bytes() == MINE and other.read_bytes() == b"original"


def test_a_prepared_file_that_somebody_exchanged_stays(site, monkeypatch):  # noqa: F811
    """``_clear_stage``: between the comparison with the plan and the removal."""
    photo = inspection.home(site.project) / ("a" * 32) / "1"
    store_photo(site)
    planned = site.out / ".stage" / PASS / NAME
    planned.parent.mkdir(parents=True)
    planned.write_bytes(b"original")
    real = live._photo_bytes

    def compared(*args):
        found = real(*args)
        planned.unlink()
        planned.write_bytes(MINE)
        return found
    monkeypatch.setattr(live, "_photo_bytes", compared)
    with opened(site.out) as output:
        assert live._clear_stage(output, ".stage", [(PASS, NAME, photo)]) is False
    assert planned.read_bytes() == MINE


@pytest.mark.parametrize("exchanged_by_then", [False, True])
def test_a_photo_that_could_not_be_written_takes_only_its_own_file_away(site, monkeypatch, exchanged_by_then):  # noqa: F811
    """``inspection.copy_file``."""
    source, dest = site.data / "photo", site.out / NAME
    source.write_bytes(b"original")

    class Full:
        def __init__(self, handle, mode):
            self.handle = handle

        def __enter__(self):
            return self

        def __exit__(self, *_):
            os.close(self.handle)

        def write(self, chunk):
            if exchanged_by_then:
                dest.unlink()
                dest.write_bytes(MINE)
            raise OSError(errno.ENOSPC, "full")
    monkeypatch.setattr(inspection.os, "fdopen", Full)
    with opened(site.out) as output, pytest.raises(inspection.ApiV2Error, match="") as raised:
        inspection.copy_file(source, output, NAME)
    assert raised.value.code == "disk_nearly_full"
    assert there(site) == ([NAME] if exchanged_by_then else []) and (not exchanged_by_then or dest.read_bytes() == MINE)


# ---------------------------------------------------------------- into the pass folder

def aside(site):  # noqa: F811
    return [name for name in there(site) if name.startswith(inspection_retention.ASIDE)]


def test_a_copy_enters_after_it_lost_its_public_name_and_was_compared(site, volume):  # noqa: F811
    copy = publish(site, REVIEW)
    found, row = move(site, None, prove=True)
    assert found == (live.FOUND, None, REVIEW) and not copy.exists() and len(aside(site)) == 1
    copy.write_bytes(MINE)   # somebody saves by the public name: another file, and it stays
    assert move(site, PASS, held=row["held"])[0] == (live.MOVED, None, PASS)
    drain()
    assert (site.out / PASS / NAME).read_bytes() == b"original" and copy.read_bytes() == MINE and not aside(site)
    assert site.recorded() == [f"{PASS}/{NAME}"]


@pytest.mark.parametrize("taken", [False, True])
def test_a_copy_that_does_not_go_in_gets_its_name_back(site, volume, taken):  # noqa: F811
    copy = publish(site, REVIEW)
    _, row = move(site, None, prove=True)
    if taken:
        copy.write_bytes(MINE)
    live._release(site.project, row)
    drain()
    beside = [name for name in there(site) if name != f"{REVIEW}/{NAME}"]
    assert len(beside) == int(taken) and all(name.startswith(f"{REVIEW}/{'a' * 32}-1-image (보존 ") for name in beside)
    assert copy.read_bytes() == (MINE if taken else b"original")
    if not taken:
        assert move(site, PASS)[0] == (live.MOVED, None, PASS)


@pytest.mark.parametrize("when", ["before the rename", "after it"])
@pytest.mark.parametrize("next_step", ["check", "move"])
def test_a_stop_on_the_way_in_leaves_a_file_that_the_next_step_can_place(site, monkeypatch, when, next_step):  # noqa: F811
    publish(site, REVIEW)

    def stop(*args, **kwargs):
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(live._Copy, "back", stop)
        patch.setattr(live._Copy, "_unset", lambda self, held: held.done())
        patch.setattr(*((live.os, "rename", stop) if when == "before the rename" else (live, "_rename", stop)))
        with pytest.raises(KeyboardInterrupt):
            move(site, PASS)
    copy_records._moving.clear()   # (it was in the memory of the server that stopped)
    assert len(aside(site)) == int(when == "after it")
    if next_step == "check":
        site.sweep(since=math.inf)
        assert there(site) == [f"{REVIEW}/{NAME}"]
    assert move(site, PASS)[0] == (live.MOVED, None, PASS)
    drain()
    assert there(site) == [f"{PASS}/{NAME}"] == site.recorded()


@pytest.mark.parametrize("folder", [PASS, REVIEW])
def test_after_a_stop_only_the_file_on_record_gets_the_name_back_by_itself(site, folder):  # noqa: F811
    """``interrupted`` puts it back before anything is compared, so it asks for the number on record. Another file keeps its
    private name until the check of the folder has compared it."""
    path = publish(site, folder)
    private = site.out / (inspection_retention.ASIDE + "0" * 32)
    with copy_records.connection(site.data) as db, db:
        db.execute("update copies set aside=?", (private.name,))
    kept = path.rename(path.with_name("kept"))
    private.write_bytes(MINE)
    assert move(site, REJECT)[0][0] == live.MISSING
    assert private.read_bytes() == MINE and not path.exists()
    private.unlink()
    kept.rename(private)
    assert move(site, REJECT)[0] == (live.MOVED, None, REJECT) and not private.exists()


def test_the_check_of_the_folder_leaves_a_copy_alone_that_is_on_its_way_in(site):  # noqa: F811
    publish(site, REVIEW)
    _, row = move(site, None, prove=True)
    assert site.sweep().removed == 0 and len(aside(site)) == 1
    with copy_records.connection(site.data) as db, opened(site.out) as fd:
        assert inspection_retention.waiting(db, site.folders()[0]["id"], site.out, fd) == {}
    assert move(site, PASS, held=row["held"])[0] == (live.MOVED, None, PASS)


# ---------------------------------------------------------------- the folder

def exchanged(site, keep=()):  # noqa: F811
    """Another folder has the path of the output folder now, with the files a person copied over."""
    away = site.out.rename(site.out.with_name("away"))
    site.out.mkdir()
    for name in keep:
        (site.out / name).parent.mkdir(exist_ok=True)
        shutil.copy(away / name, site.out / name)
    return away


def back(site, away):  # noqa: F811
    shutil.rmtree(site.out)
    away.rename(site.out)


@pytest.mark.parametrize("target", [REJECT, REVIEW])
@pytest.mark.parametrize("taken", [False, True])
def test_in_another_folder_the_same_photo_leaves_the_pass_folder_and_the_duty_stays(site, volume, target, taken):  # noqa: F811
    publish(site, PASS)
    away = exchanged(site, [f"{PASS}/{NAME}"])   # (the folder it goes to is made there)
    if taken:
        (site.out / target).mkdir()
        (site.out / target / NAME).write_bytes(MINE)
    moved, row = move(site, target)
    drain()
    assert moved == (live.FAILED, live.OTHER_FOLDER, None) and row["out"] and "renamed" not in row
    assert not list((site.out / PASS).iterdir()) and len(there(site)) == 1 + taken
    assert not taken or (site.out / target / NAME).read_bytes() == MINE
    # The record is about the file in the first folder, and that one is still to be moved.
    assert site.recorded() == [f"{PASS}/{NAME}"] and move(site, target)[0] == (live.FAILED, live.OTHER_FOLDER, None)
    back(site, away)
    assert move(site, target)[0] == (live.MOVED, None, target)


@pytest.mark.parametrize("moment", ["while the folder is opened", "while the record is written", "in the last moment"])
def test_in_another_folder_a_file_that_is_saved_during_the_move_is_not_taken_for_the_photo(site, monkeypatch, volume, moment):  # noqa: F811
    """The file with the bytes of the copy is exchanged while it is moved: nothing was taken out, and that is said."""
    publish(site, PASS)
    exchanged(site, [f"{PASS}/{NAME}"])
    kept = saved_at(monkeypatch, moment, site.out / PASS / NAME)
    moved, row = move(site, REJECT)
    drain()
    if moment == "in the last moment" and live._renameat2 is not None:
        assert moved == (live.FAILED, live.ANOTHER, None) and row["other"] == f"{REJECT}/{NAME}"
        assert (site.out / REJECT / NAME).read_bytes() == MINE
    else:
        assert moved == (live.FAILED, live.REPLACED, PASS) and (site.out / PASS / NAME).read_bytes() == MINE
    assert "out" not in row and kept.read_bytes() == b"original" and site.recorded() == [f"{PASS}/{NAME}"]


def test_in_another_folder_a_file_with_other_bytes_stays_and_is_named(site):  # noqa: F811
    publish(site, PASS)
    exchanged(site)
    (site.out / PASS).mkdir()
    (site.out / PASS / NAME).write_bytes(MINE)
    assert move(site, REJECT)[0] == (live.FAILED, live.NAMESAKE, PASS)
    assert (site.out / PASS / NAME).read_bytes() == MINE


@pytest.mark.parametrize("source, target", [(REVIEW, PASS), (REVIEW, REJECT), (REJECT, REVIEW)])
def test_in_another_folder_nothing_enters_the_pass_folder_or_changes_between_the_others(site, source, target):  # noqa: F811
    publish(site, source)
    away = exchanged(site, [f"{source}/{NAME}"])
    assert move(site, target)[0] == (live.FAILED, live.OTHER_FOLDER, source) and there(site) == [f"{source}/{NAME}"]
    back(site, away)
    assert move(site, target)[0] == (live.MOVED, None, target)


def test_nobody_can_say_of_another_folder_that_the_copy_was_taken(site):  # noqa: F811
    publish(site, PASS)
    away = exchanged(site)
    assert move(site, REJECT)[0] == (live.FAILED, live.OTHER_FOLDER, None)
    back(site, away)
    (site.out / PASS / NAME).unlink()
    assert move(site, REJECT)[0][0] == live.MISSING


@pytest.mark.parametrize("changed", [False, True])
def test_a_drive_with_a_new_device_number_is_known_by_the_file_itself(site, changed):  # noqa: F811
    """A network drive that is connected again. The file number alone says little: the top of every drive has the same."""
    copy = publish(site, PASS)
    with copy_records.connection(site.data) as db, db:
        assert db.execute("update copies set root_dev=root_dev+1").rowcount == 1
    if changed:
        copy.write_bytes(MINE)
    assert move(site, REJECT)[0] == ((live.FAILED, live.NAMESAKE, PASS) if changed else (live.MOVED, None, REJECT))


def test_a_record_of_an_earlier_version_has_no_device(site):  # noqa: F811
    publish(site, REVIEW)
    with copy_records.connection(site.data) as db, db:
        db.execute("alter table copies drop column root_dev")
    assert move(site, PASS)[0] == (live.MOVED, None, PASS)


def itself_or_bytes(site, target, exchanged_folder):  # noqa: F811
    """An editor saves another file under the name in the pass folder, and in the target lies one with the bytes that were
    copied."""
    path = publish(site, PASS)
    if exchanged_folder:
        exchanged(site)
        path.parent.mkdir()
    else:
        path.rename(site.data / "taken")
    path.write_bytes(MINE)
    (site.out / target).mkdir()
    (site.out / target / NAME).write_bytes(b"original")
    return path


@pytest.mark.parametrize("exchanged_folder", [False, True])
@pytest.mark.parametrize("target", [REJECT, REVIEW])
def test_while_another_file_lies_in_the_pass_folder_its_bytes_elsewhere_end_nothing(site, target, exchanged_folder):  # noqa: F811
    path = itself_or_bytes(site, target, exchanged_folder)
    for _ in range(2):
        assert move(site, target)[0] == (live.FAILED, live.NAMESAKE if exchanged_folder else live.NO_PROOF, PASS)
    assert path.read_bytes() == MINE and len(there(site)) == 2
    path.unlink()
    assert move(site, target)[0][0] == (live.FAILED if exchanged_folder else live.MOVED)


def test_the_copy_itself_in_the_target_ends_the_duty_whatever_lies_in_the_pass_folder(site):  # noqa: F811
    path = publish(site, PASS)
    assert move(site, REJECT)[0] == (live.MOVED, None, REJECT)
    path.write_bytes(MINE)
    assert move(site, REJECT)[0] == (live.MOVED, "already_there", REJECT) and path.read_bytes() == MINE


@pytest.mark.parametrize("target", [PASS, None])
def test_a_pass_file_with_other_bytes_is_named_and_not_touched(site, target):  # noqa: F811
    path = publish(site, PASS)
    path.write_bytes(MINE)
    assert move(site, target)[0] == (live.FAILED, live.NAMESAKE, PASS) and path.read_bytes() == MINE
    path.write_bytes(b"original")   # it is put right, with another time
    assert move(site, target)[0][::2] == (live.MOVED if target else live.FOUND, PASS)


# ---------------------------------------------------------------- the status, and what a person does

def items(floor):  # noqa: F811
    found = floor.api.get(floor.base + "/operations-status").raise_for_status().json()["passCopyIssues"]
    return found and found["items"]


def acknowledge(floor, item):  # noqa: F811
    return floor.api.post(floor.base + "/operations-status/pass-copies/acknowledge", json=dict(
        items=[{key: item[key] for key in ("run", "photoId", "publication", "finding") if key in item}], note="두 파일을 대조했습니다."))


def settled(floor):  # noqa: F811
    live.settle(floor.project, wait=None, join=True)
    drain()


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
    path = floor.out / item["file"]
    had = path.parent / item["other"]
    assert item["finding"] and item["place"] == REJECT
    assert (item["state"], item["reason"]) == ("noted", live.TAKEN) and had == taken and path.parent == taken.parent
    assert had.read_bytes() == MINE and path.read_bytes() != MINE and not copy.exists()
    assert acknowledge(floor, item).status_code == 200 and items(floor) is None
    assert acknowledge(floor, item).status_code == 200
    # The copy follows its record under the new name, and a file that is missing later is reported although this was acknowledged.
    floor.say(part, "OK")
    settled(floor)
    assert (copy.parent / path.name).is_file() and not path.exists() and items(floor) is None
    (copy.parent / path.name).unlink()
    floor.say(part, "NG")
    settled(floor)
    assert [item["state"] for item in items(floor)] == ["missing"] and had.read_bytes() == MINE


@pytest.mark.parametrize("kind", ["watch", "sorted"])
@pytest.mark.parametrize("change", ["edited", "exchanged"])
def test_a_person_who_passes_the_photo_again_hears_of_another_file(floor, kind, change):  # noqa: F811
    part = floor.copied(kind)
    floor.say(part, "OK")
    settled(floor)
    copy, = floor.out.rglob("*.png")
    body = copy.read_bytes()
    floor.say(part, "OK")
    settled(floor)
    assert items(floor) is None and floor.files(part.run) == [(1, PASS)]
    if change == "exchanged":
        copy.unlink()
    copy.write_bytes(MINE)
    round_of_the_loop(floor)
    assert items(floor) is None, "no round reads the pass files"
    floor.say(part, "OK")
    settled(floor)
    item, = items(floor)
    assert (item["state"], item["reason"], item["place"], item["target"]) == ("waiting", live.NAMESAKE, PASS, PASS)
    assert copy.read_bytes() == MINE and acknowledge(floor, item).json()["code"] == "pass_copy_changed"
    copy.write_bytes(body)
    round_of_the_loop(floor)
    assert items(floor) is None


def test_a_photo_that_is_passed_again_while_its_folder_is_away_leaves_no_line(floor):  # noqa: F811
    """Nothing was to be moved, so nothing waits."""
    part = floor.copied("watch")
    floor.say(part, "OK")
    settled(floor)
    away = floor.out.rename(floor.out.with_name("away"))
    for exists in (False, True):
        if exists:
            floor.out.mkdir()
        floor.say(part, "OK")
        settled(floor)
        assert items(floor) is None
    floor.out.rmdir()
    away.rename(floor.out)
    floor.say(part, "NG")
    settled(floor)
    assert items(floor) is None and floor.files(part.run) == [(1, REJECT)]


def exchange_during_move(floor, monkeypatch, kind, act):
    # The fixture pauses the minute comparison. Also pause its independent
    # short retries so the first answer can be checked before any second try.
    monkeypatch.setattr(live, "retry_withdrawals", lambda project: 0)
    part = floor.copied(kind)
    floor.say(part, "OK")
    settled(floor)
    copy, = floor.out.rglob("*.png")
    original = copy.read_bytes()
    with monkeypatch.context() as patch:
        kept = saved_at(patch, "while the folder is opened", copy)
        floor.say(part, "NG" if act == "a person rejects" else None)
        settled(floor)
    target = REJECT if act == "a person rejects" else REVIEW
    return copy, kept, original, target


def check_replacement(floor, copy, kept, original, target, retry):
    # A third file has taken the name in the destination in the meantime.
    occupied = copy.parent.parent / target / copy.name
    occupied.parent.mkdir(exist_ok=True)
    occupied.write_bytes(b"another file at the destination")
    retry(floor.project)
    settled(floor)
    assert not copy.exists() and kept.read_bytes() == original
    assert occupied.read_bytes() == b"another file at the destination"
    item, = items(floor)
    assert (item["state"], item["place"], item["other"]) == (live.REPLACED, target, copy.name)
    moved = floor.out / item["file"]
    assert moved.parent == occupied.parent and moved != occupied and moved.read_bytes() == MINE
    assert live.issues(floor.project)["waiting"] == 0


@pytest.mark.parametrize("kind", ["watch", "sorted"])
@pytest.mark.parametrize("act", ["a person rejects", "a label changes"])
def test_the_line_of_a_file_that_was_saved_during_the_move(floor, monkeypatch, kind, act):  # noqa: F811
    retry = live.retry_withdrawals
    copy, kept, original, target = exchange_during_move(floor, monkeypatch, kind, act)
    item, = items(floor)
    assert (item["state"], item["reason"], item["place"], item["target"]) == ("waiting", live.REPLACED, PASS, target)
    assert copy.read_bytes() == MINE and kept.exists() and not (copy.parent.parent / target / copy.name).exists()
    check_replacement(floor, copy, kept, original, target, retry)


@pytest.mark.parametrize("start", [False, True], ids=["minute", "start"])
@pytest.mark.parametrize("kind", ["watch", "sorted"])
def test_a_replacement_leaves_by_the_same_rule_in_a_full_comparison(floor, monkeypatch, start, kind):  # noqa: F811
    copy, kept, original, target = exchange_during_move(floor, monkeypatch, kind, "a person rejects")
    check_replacement(floor, copy, kept, original, target,
                      lambda project: live.settle(project, start=start, retry=True, wait=None, join=True))


@pytest.mark.parametrize("kind", ["watch", "sorted"])
@pytest.mark.parametrize("folder", ["the same", "another", "without records"])
def test_a_reject_is_named_in_the_pass_folder_while_another_file_lies_there(floor, kind, folder):  # noqa: F811
    part = floor.copied(kind)
    floor.say(part, "OK")
    settled(floor)
    copy, = floor.out.rglob("*.png")
    body, reject = copy.read_bytes(), copy.parent.parent / REJECT / copy.name
    if folder == "another":
        floor.out.rename(floor.out.with_name("away"))
        copy.parent.mkdir(parents=True)
    else:
        copy.rename(floor.out / "taken")
        if folder == "without records":
            (store.v2_dir(floor.project).parent.parent.parent / copy_records.FILE).unlink()
    copy.write_bytes(MINE)
    reject.parent.mkdir(exist_ok=True)
    reject.write_bytes(body)
    floor.say(part, "NG")
    settled(floor)
    for _ in range(2):
        if folder == "another":
            item, foreign = items(floor)
            assert item["inPassFolder"] and item["warnsPhoto"] and not foreign["inPassFolder"]
            assert floor.api.get(part.run).raise_for_status().json()["passCopyWarning"] == live.WITHDRAW_WARNING
            assert (foreign["state"], foreign["place"]) == (live.FOREIGN, PASS) and foreign["finding"]
            assert item.get("place") is None and item["folderChanged"]
            assert (item["state"], item["target"], item["reason"]) == ("waiting", REJECT, live.OTHER_FOLDER)
        elif folder == "the same":
            item, = items(floor)
            assert (item["state"], item["place"], item["other"]) == (live.REPLACED, REJECT, copy.name)
            assert not copy.exists() and (floor.out / item["file"]).read_bytes() == MINE
            assert reject.read_bytes() == body
            round_of_the_loop(floor)
            continue
        else:
            item, = items(floor)
            assert (item["place"], item["target"], item["reason"]) == (PASS, REJECT, live.NO_PROOF)
        assert copy.read_bytes() == MINE and reject.read_bytes() == body
        round_of_the_loop(floor)


@pytest.mark.parametrize("kind", ["watch", "sorted"])
def test_a_namesake_in_another_folder_is_not_the_place_of_the_copy(floor, monkeypatch, kind):  # noqa: F811
    """The output folder was exchanged for one with a file of the name in the review folder."""
    from backend import upgrade_return

    part, told = floor.copied(kind), []
    floor.say(part, "OK")
    settled(floor)
    copy, = floor.out.rglob("*.png")
    away = floor.out.rename(floor.out.with_name("away"))
    namesake = copy.parent.parent / REVIEW / copy.name
    namesake.parent.mkdir(parents=True)
    namesake.write_bytes(MINE)
    monkeypatch.setattr(live, "_notify", lambda db, project, row, at, detail=None: told.append(row["pid"]))
    floor.say(part, "NG")
    settled(floor)
    round_of_the_loop(floor)
    item, = items(floor)
    assert item.get("place") is None and item["folderChanged"] and told == [1]
    assert (item["target"], item["reason"]) == (REJECT, live.OTHER_FOLDER)
    listed, = upgrade_return._listed_passes(store.v2_dir(floor.project) / decision_records.FILE)
    assert listed["name"] == copy.name and listed["sure"]
    assert namesake.read_bytes() == MINE
    shutil.rmtree(floor.out)
    away.rename(floor.out)
    round_of_the_loop(floor)
    assert items(floor) is None and floor.files(part.run) == [(1, REJECT)]


def test_a_changed_copy_waits_with_its_reason_until_a_person_decides(floor):  # noqa: F811
    part = floor.copied("watch")
    copy, = floor.out.rglob("*.png")
    copy.write_bytes(MINE)
    floor.say(part, "OK")
    settled(floor)
    item, = items(floor)
    assert (item["state"], item["place"], item["target"], item["reason"]) == ("waiting", REVIEW, PASS, live.NO_PROOF)
    assert acknowledge(floor, item).json()["code"] == "pass_copy_changed" and floor.files(part.run) == [(1, REVIEW)]
    # Between the other two folders it is not moved either; out of the pass folder it would be.
    floor.say(part, "NG")
    settled(floor)
    item, = items(floor)
    assert (item["place"], item["target"], item["reason"]) == (REVIEW, REJECT, live.NO_PROOF)
    (floor.out / PASS).mkdir(exist_ok=True)
    os.rename(copy, floor.out / PASS / copy.name)
    round_of_the_loop(floor)
    item, = items(floor)
    assert (item["state"], item["place"]) == (live.REPLACED, REJECT)
    assert item["finding"] and (floor.out / item["file"]).read_bytes() == MINE
    assert acknowledge(floor, item).status_code == 200 and items(floor) is None
    assert floor.files(part.run) == [(1, REJECT)]


def round_of_the_loop(floor):  # noqa: F811
    a_round_of_the_loop(floor.project)
    drain()


def audited(floor):  # noqa: F811
    return [row for row in floor.api.get(floor.base + "/access").raise_for_status().json()["history"]
            if row["event"] == "pass_copy_acknowledged"]


@pytest.mark.parametrize("kind", ["watch", "sorted"])
def test_only_the_foreign_finding_can_be_acknowledged_while_the_original_folder_is_away(floor, kind):  # noqa: F811
    part = floor.copied(kind)
    floor.say(part, "OK")
    settled(floor)
    copy, = floor.out.rglob("*.png")
    away = floor.out.rename(floor.out.with_name("away"))
    namesake = floor.out / copy.relative_to(floor.out)
    namesake.parent.mkdir(parents=True)
    namesake.write_bytes(MINE)
    floor.say(part, "NG")
    settled(floor)
    # A file with other bytes lies in the pass folder that is connected now: somebody has to look at it first.
    for number in range(2):
        item, foreign = items(floor)
        assert item["inPassFolder"] and item["warnsPhoto"] and not foreign["inPassFolder"]
        assert floor.api.get(part.run).raise_for_status().json()["passCopyWarning"] == live.WITHDRAW_WARNING
        assert (foreign["state"], foreign["place"]) == (live.FOREIGN, PASS) and foreign["finding"]
        assert item["folderChanged"] and item.get("place") is None
        assert (item["state"], item["target"], item["reason"]) == ("waiting", REJECT, live.OTHER_FOLDER)
        assert acknowledge(floor, item).json()["code"] == "pass_copy_changed" and namesake.read_bytes() == MINE
        namesake.unlink()
        assert acknowledge(floor, foreign).status_code == 200
        assert len(audited(floor)) == number + 1
        line = audited(floor)[0]
        assert line["actor"] and line["at"] and line["note"] == "두 파일을 대조했습니다."
        round_of_the_loop(floor)
        item, = items(floor)
        assert (item["state"], item["target"], item["reason"]) == ("waiting", REJECT, live.OTHER_FOLDER)
        assert acknowledge(floor, item).status_code == 409
        if number == 0:
            namesake.write_bytes(MINE)
            round_of_the_loop(floor)
    # The first folder is connected again: the reject is taken out of its pass folder.
    shutil.rmtree(floor.out)
    away.rename(floor.out)
    round_of_the_loop(floor)
    assert items(floor) is None and floor.files(part.run) == [(1, REJECT)]


def test_a_folder_that_is_silent_for_a_moment_keeps_the_warning(floor, monkeypatch):  # noqa: F811
    part = floor.copied("watch")
    floor.say(part, "OK")
    settled(floor)
    floor.out.rename(floor.out.with_name("away"))
    floor.out.mkdir()
    told = []
    monkeypatch.setattr(live, "_notify", lambda db, project, row, at, detail=None: told.append(row["pid"]))
    floor.say(part, "NG")
    settled(floor)
    item, = items(floor)
    assert acknowledge(floor, item).status_code == 409
    with monkeypatch.context() as patch:
        patch.setattr(live, "_move", lambda *args: (live.FAILED, "timeout", None))
        round_of_the_loop(floor)
        assert [item["reason"] for item in items(floor)] == [live.OTHER_FOLDER]
    round_of_the_loop(floor)
    assert [item["reason"] for item in items(floor)] == [live.OTHER_FOLDER] and told == [1]   # the part may have moved on: said once


def test_a_free_name_given_after_the_time_limit_is_kept(floor, monkeypatch):  # noqa: F811
    part = floor.copied("watch")
    floor.say(part, "OK")
    floor.check(part, PASS)
    file, = (floor.out / PASS).iterdir()
    (floor.out / REJECT).mkdir(exist_ok=True)
    (floor.out / REJECT / file.name).write_bytes(b"annotated")
    opened, slow = live._output, []

    @contextmanager
    def late(project, folder):
        with opened(project, folder) as found:
            if not slow:
                slow.append(True)
                time.sleep(1)
            yield found
    monkeypatch.setattr(live, "MOVE_SECONDS", .3)
    monkeypatch.setattr(live, "_output", late)
    floor.say(part, "NG")
    until(lambda: not file.exists(), 10)
    free, = {one.name for one in (floor.out / REJECT).iterdir()} - {file.name}

    def listed():
        with decision_records.connection(store.v2_dir(floor.project)) as db:
            return db.execute("select name,label from mes.copy_files").fetchall()
    until(lambda: [tuple(row) for row in listed()] == [(free, REJECT)], 10)
    live.settle(floor.project, retry=True, wait=None, join=True)
    missing, _, shown = floor.issues()
    assert not missing and [one[0] for one in shown] == [live.NOTED]


def test_the_list_counts_every_line_and_shows_the_newest_first(floor):  # noqa: F811
    with decision_records.connection(store.v2_dir(floor.project)) as db:
        db.executemany("""insert into mes.live_copy_returns(run,pid,publication,name,photo,folder,state,at,detail,target,ackAt)
                          values(?,?,'',?,?,'sorted','failed',?,?,?,?)""",
                       [("b" * 32, n, f"{n}.png", f"{n}.png", f"2026-12-24T01:{n:02d}:00+00:00", live.RELEASED if n > 30 else live.PLACE_CHANGED, REJECT,
                         "2026-12-24T02:00:00+00:00" if n > 30 else None) for n in range(1, 41)])
    found = floor.api.get(floor.base + "/operations-status").raise_for_status().json()["passCopyIssues"]
    assert found["acknowledged"] == 10 and found["folderChanged"] == 30
    assert found["waiting"] == 30 and [item["photoId"] for item in found["items"]] == list(range(30, 30 - live.SHOWN, -1))


# ---------------------------------------------------------------- a copy that an earlier version made

@pytest.mark.parametrize("photo", ["kept", "another file", "deleted inspection"])
def test_a_pass_of_a_version_without_records_that_is_rejected_after_the_upgrade(floor, photo):  # noqa: F811
    part = floor.copied("sorted")
    floor.say(part, "OK")
    settled(floor)
    copy, = floor.out.rglob("*.png")
    (store.v2_dir(floor.project).parent.parent.parent / copy_records.FILE).unlink()
    if photo == "another file":
        copy.write_bytes(MINE)
    elif photo == "deleted inspection":
        floor.api.post(part.run + "/archive", json={}).raise_for_status()
        floor.api.delete(part.run).raise_for_status()
        percent(floor.api, floor.base, 100)
    if photo != "deleted inspection":
        floor.say(part, "NG")
    settled(floor)
    if photo == "kept":
        assert items(floor) is None and floor.files(part.run) == [(1, REJECT)]
        return
    item, = items(floor)
    assert (item["state"], item["place"], item["reason"]) == ("waiting", PASS, live.NO_PROOF) and copy.is_file()
    assert acknowledge(floor, item).json()["code"] == "pass_copy_changed"


# ---------------------------------------------------------------- a copy that was never published

def test_an_unfinished_folder_loses_the_files_of_the_plan_only(floor, monkeypatch):  # noqa: F811
    run, summary = floor.inspected("a.png")
    with monkeypatch.context() as patch:
        patch.setattr(live, "not_published", lambda *args, **kwargs: None)   # the server stops: it takes nothing away itself
        a_stopped_copy(floor, monkeypatch, run, False)
    stage, = (path for path in floor.out.iterdir() if path.name != inspection_folders.MARK)
    planned, = (path for path in stage.rglob("*") if path.is_file())
    assert stage.name.startswith(".")
    note, edited = stage / "note.txt", planned.with_name("b.png")
    note.write_bytes(MINE)
    # A second planned file, which a person has changed since.
    with decision_records.connection(store.v2_dir(floor.project)) as db:
        db.execute("""insert into mes.copy_files(run,pid,snapshot,folder,name,exact,photo,label,pixels,published,
                      depends,stage,at,earlier) select run,2,snapshot,folder,'b.png',exact,photo,label,pixels,published,
                      depends,stage,at,earlier from mes.copy_files""")
    edited.write_bytes(MINE)
    shutil.copy(inspection.home(floor.project) / run_id(run) / "1", inspection.home(floor.project) / run_id(run) / "2")
    assert live.unfinished(floor.project) == 1
    withdrawn = stage.with_name(stage.name + live._OFF)
    edited, note = (withdrawn / file.relative_to(stage) for file in (edited, note))
    assert not stage.exists() and not (withdrawn / planned.relative_to(stage)).exists()
    assert edited.read_bytes() == note.read_bytes() == MINE
    item, = items(floor)
    assert (item["state"], item["reason"], item["file"], item["photoId"]) == ("noted", live.STAGE, withdrawn.name, 1)
    assert live.unfinished(floor.project) == 0
    assert acknowledge(floor, item).status_code == 200 and items(floor) is None and note.exists()


def test_an_unfinished_folder_of_the_server_alone_goes_whole(floor, monkeypatch):  # noqa: F811
    run, _ = floor.inspected("a.png")
    with monkeypatch.context() as patch:
        patch.setattr(live, "not_published", lambda *args, **kwargs: None)
        a_stopped_copy(floor, monkeypatch, run, False)
    contents = {file.name for file in floor.out.iterdir()}
    assert inspection_folders.MARK in contents and len(contents) == 2
    assert live.unfinished(floor.project) == 1 and items(floor) is None
    assert {file.name for file in floor.out.iterdir()} == {inspection_folders.MARK}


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
    drain()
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
    # The server took it out itself for the ledger alone, so it goes back when the ledger can be read again.
    _restart(floor.project, service=True)
    live.starting(floor.project)
    a_round_of_the_loop(floor.project)
    drain()
    assert (copy.parent / now.name).is_file() and not now.exists() and items(floor) is None


@pytest.mark.parametrize("kind", ["watch", "sorted"])
@pytest.mark.parametrize("lies", ["in the review folder", "in both"])
def test_a_file_of_the_name_does_not_end_the_duty_of_a_receipt(floor, kind, lies):  # noqa: F811
    """The output folder was exchanged for one with other files of the name while the ledger cannot be read."""
    part = floor.copied(kind)
    floor.say(part, "OK")
    settled(floor)
    copy, = floor.out.rglob("*.png")
    key, root = str(store.v2_dir(floor.project)), inspection.home(floor.project) / part.id
    away = floor.out.rename(floor.out.with_name("away"))
    for place in (REVIEW, PASS)[:1 + (lies == "in both")]:
        namesake = copy.parent.parent / place / copy.name
        namesake.parent.mkdir(parents=True)
        namesake.write_bytes(MINE)

    def leaves():
        live._retry_at.pop(key, None)
        live.out_by_receipts(floor.project)
        drain()
        live._retry_at[key] = time.monotonic() + 3600
        left = live.left_by_receipts(floor.project)
        table, label = ("snapshots", "copiedLabel") if kind == "watch" else ("export_copies", "label")
        with inspection.connection(root) as db:
            return left and [(item["place"], item["target"], item["folderChanged"]) for item in left["items"]], db.execute(
                f"select {label} from {table}").fetchone()[0]
    # The original pass is still due. Its actual folder is unknown while the volume is away.
    assert leaves() == ([(None, REVIEW, True)], PASS) and (away / copy.relative_to(floor.out)).is_file()
    assert namesake.read_bytes() == MINE
    shutil.rmtree(floor.out)
    away.rename(floor.out)
    assert leaves() == (None, REVIEW)
    assert not copy.exists() and (copy.parent.parent / REVIEW / copy.name).is_file()


@pytest.mark.parametrize("ours", [False, True])
@pytest.mark.parametrize("kind", ["watch", "sorted"])
def test_a_receipt_without_a_folder_is_not_ended_by_a_file_of_the_name(floor, kind, ours):  # noqa: F811
    """The branch of ``_settle_file`` for a copy of an earlier version, whose receipt does not say where it was put. When
    only another file has its name the copy is in no folder, and nobody knows that it never was in the pass folder."""
    part = floor.copied(kind)
    settled(floor)
    copy, = floor.out.rglob("*.png")   # in the review folder
    if not ours:
        copy.write_bytes(MINE)
    data = store.v2_dir(floor.project).parent.parent.parent
    (data / copy_records.FILE).unlink()
    with inspection.connection(inspection.home(floor.project) / part.id) as db:
        db.execute("update snapshots set copiedLabel=null" if kind == "watch" else "update export_copies set label=null")
    with decision_records.connection(store.v2_dir(floor.project)) as db:
        db.execute("delete from mes.copy_files")
    _restart(floor.project, service=True)
    live.starting(floor.project)
    round_of_the_loop(floor)
    with inspection.connection(inspection.home(floor.project) / part.id) as db:
        said, = db.execute("select copiedLabel from snapshots" if kind == "watch" else "select label from export_copies").fetchone()
    if ours:
        assert items(floor) is None and said == REVIEW
    else:
        item, = items(floor)
        assert (item["state"], said) == (live.MISSING, None) and copy.read_bytes() == MINE
    assert [path for path in floor.out.rglob("*.png")] == [copy]


@pytest.mark.parametrize("meanwhile, ends", [("nothing", PASS), ("a person rejects the photo", REJECT),
                                             ("somebody writes into the file", REVIEW)])
@pytest.mark.parametrize("kind", ["watch", "sorted"])
def test_a_stop_while_the_pass_folder_does_not_answer(floor, monkeypatch, kind, meanwhile, ends):  # noqa: F811
    """The copy has only its private name then. Nothing calls it a pass or lost, and the next start puts it where the
    verdict of that moment says, into the pass folder only after another comparison."""
    part = floor.copied(kind)
    settled(floor)
    entered, stops, rename = threading.Event(), threading.Event(), live._rename

    def hangs(*args):
        if threading.current_thread().name != "PassCopyMove":
            return rename(*args)
        entered.set()
        assert stops.wait(60)
        raise SystemExit   # the thread ends with its service, and does nothing more

    with monkeypatch.context() as patch:
        patch.setattr(live, "LOCKED_SECONDS", .3)
        patch.setattr(live, "retry_waiting", lambda project: 0)
        patch.setattr(live, "_rename", hangs)
        patch.setattr(live._Copy, "back", lambda self, held: None)
        floor.say(part, "OK")
        assert entered.wait(10)
        until(lambda: live._stuck and items(floor), 10)
        thread, = live._stuck.values()
        try:
            if meanwhile == "a person rejects the photo":
                floor.say(part, "NG")
            assert floor.on_its_way(part)
            # A receipt for review cannot say where the move into pass stopped.
            place, target = (None, REJECT) if ends == REJECT else (REVIEW, PASS)
            assert floor.issues() == (0, 1, [("waiting", place, target)])
            if ends == REJECT:
                item, = items(floor)
                assert item["inPassFolder"] and item["warnsPhoto"]
                assert floor.api.get(part.run).raise_for_status().json()["passCopyWarning"] == live.WITHDRAW_WARNING
            data = store.v2_dir(floor.project).parent.parent.parent
            with copy_records.connection(data) as db, opened(floor.out) as fd:
                row, = db.execute("select * from copies").fetchall()
                assert row["path"].split("/")[-2] == REVIEW
                assert inspection_retention.waiting(db, row["registration"], floor.out, fd) == {}
            with decision_records.connection(store.v2_dir(floor.project)) as db:
                assert db.execute("select label from mes.copy_files").fetchone()[0] == REVIEW
            if meanwhile == "somebody writes into the file":
                next(floor.out.glob(".modu-expired-*")).write_bytes(MINE)
        finally:
            # Even a failed assertion must release the simulated outage before the next test.
            stops.set()
            thread.join(30)
            copy_records._moving.clear()
            live._stuck.clear()
    _restart(floor.project, service=True)
    live.starting(floor.project)
    a_round_of_the_loop(floor.project)
    drain()
    assert not list(floor.out.glob(".modu-expired-*")) and floor.files(part.run) == [(1, ends)]
    if meanwhile == "somebody writes into the file":
        item, = items(floor)
        assert (item["reason"], item["place"], item["target"]) == (live.NO_PROOF, REVIEW, PASS)
    else:
        assert items(floor) is None


@pytest.mark.parametrize("kind", ["watch", "sorted"])
def test_a_file_that_an_older_ledger_has_in_the_pass_folder_does_not_go_back_by_itself(floor, kind):  # noqa: F811
    """R142: the ledger that would say why it was taken out is the one that was replaced."""
    part = floor.copied(kind)
    floor.say(part, "OK")
    settled(floor)
    older = _copy(store.v2_dir(floor.project) / decision_records.FILE)
    percent(floor.api, floor.base, 100)
    settled(floor)
    assert floor.files(part.run) == [(1, REVIEW)]
    ledger_goes(floor, older, False)
    a_round_of_the_loop(floor.project)
    percent(floor.api, floor.base, 0)   # the record is a pass again, and nobody judged the photo
    for _ in range(2):
        settled(floor)
        item, = items(floor)
        assert item["finding"] and (item["state"], item["place"], item["target"]) == (live.ELSEWHERE, REVIEW, PASS)
        assert floor.said(part) == PASS and floor.files(part.run) == [(1, REVIEW)]
        _restart(floor.project, service=True)
        live.starting(floor.project)
        a_round_of_the_loop(floor.project)
    assert acknowledge(floor, item).status_code == 200
    a_round_of_the_loop(floor.project)
    assert items(floor) is None and floor.files(part.run) == [(1, REVIEW)]
    floor.say(part, "OK")
    settled(floor)
    assert items(floor) is None and floor.files(part.run) == [(1, PASS)]
