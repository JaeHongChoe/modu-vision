"""Many ended passes: nobody who writes to the ledger waits for the whole queue (R255), copies whose output folder an earlier
version did not record leave with the others (R265), and a hold that lasts does not have the list compared for every new photo."""
import sqlite3
import threading
import time
from contextlib import closing
from types import SimpleNamespace

import pytest

from backend.api.v2 import decision_records, inspection, live_copies as copies, store
from backend.tests.test_copy_folder_mark_2026_12_24 import again
from backend.tests.test_crosscheck_allowed_folders_2026_12_20 import isolated, local  # noqa: F401
from backend.tests.test_crosscheck_allowed_folders_round2_2026_12_22 import deliver, line  # noqa: F401
from backend.tests.test_crosscheck_paths import decide, shade, until
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_ended_copies_leave_first_2026_12_25 import Cut, Floor, PARTS, PASS, REJECT, REVIEW, floor  # noqa: F401
from backend.tests.test_every_shared_reason_ends_in_a_round_2026_12_25 import an_unlinked_reject
from backend.tests.test_pass_copy_place_2026_12_22 import no_round_by_itself  # noqa: F401
from backend.tests.test_replaced_copy_2026_12_25 import saved_again

pytestmark = pytest.mark.usefixtures("opened_release")

TIMES = 600   # as many files as 600 per-verdict copies of these five photos


# ---------------------------------------------------------------- whoever else writes to the ledger

def test_nobody_waits_for_the_whole_queue(line, monkeypatch):  # noqa: F811
    """Each file takes a millisecond here. In one step the other writer would wait for all 3,000 of them."""
    floor = Floor(line, "watch")  # noqa: F811
    with floor.ledger() as db:
        columns = [row[1] for row in db.execute("pragma mes.table_info(copy_files)") if row[1] != "snapshot"]
        db.executemany(f"insert into mes.copy_files(snapshot,{','.join(columns)}) select ?,{','.join(columns)} from mes.copy_files where snapshot=''",
                       [(f"copy-{number}",) for number in range(TIMES - 1)])
    floor.ends()
    queue, waits, over = copies._queue, [], threading.Event()

    def slow(*args, **kwargs):
        time.sleep(.001)
        return queue(*args, **kwargs)

    def writer():
        while not over.is_set():
            asked = time.monotonic()
            with closing(sqlite3.connect(store.v2_dir(floor.project) / decision_records.FILE, timeout=60)) as db, db:
                db.execute("update decisions set body=body where rowid=(select min(rowid) from decisions)")
            waits.append(time.monotonic() - asked)
            over.wait(.05)

    monkeypatch.setattr(copies, "_queue", slow)
    other = threading.Thread(target=writer)
    other.start()
    try:
        assert copies.compare(floor.project) == TIMES * PARTS
    finally:
        over.set()
        other.join()
    assert len(waits) > 5 and max(waits) < 2, max(waits)
    assert floor.queue("state") == [("pending",)] * PARTS


def one_by_one(patch, between):
    """Each file is a part of its own, and this happens after each part but the last."""
    patch.setattr(copies, "STORED_SECONDS", 0)
    patch.setattr(copies, "_others_write", between)


@pytest.mark.parametrize("what", ["queue", "plan"])
def test_a_stop_between_two_parts_moves_nothing_and_the_next_start_finds_all(floor, monkeypatch, what):  # noqa: F811
    parts = []

    def between():
        parts.append(1)
        if len(parts) == 2 + (what == "plan") * (PARTS - 1):   # the queue comes first
            raise Cut

    floor.ends()
    with monkeypatch.context() as patch:
        one_by_one(patch, between)
        with pytest.raises(Cut):
            again(floor.project)
    names = [path.name for path in floor.files]
    assert floor.lies()[PASS] == names
    planned = [leaves for leaves, in floor.queue("leaves")]
    assert (len(planned), len([one for one in planned if one])) == ((2, 0) if what == "queue" else (PARTS, 2))
    copies._passes.clear()
    again(floor.project, start=True)
    assert floor.lies() == {PASS: [], REJECT: [], REVIEW: names} and floor.told() == []
    assert floor.queue("state", "leaves") == [("moved", None)] * PARTS and floor.labels() == ([REVIEW] * PARTS,) * 2


def test_what_a_person_decides_between_two_parts_stands(floor, monkeypatch):  # noqa: F811
    done = []
    floor.ends()
    one_by_one(monkeypatch, lambda: done or done.append(1) or floor.reject(monkeypatch))
    copies.compare(floor.project)
    assert done and floor.queue("target") == [(REJECT,)] * PARTS
    again(floor.project)
    assert floor.lies() == {PASS: [], REJECT: [path.name for path in floor.files], REVIEW: []} and floor.told() == []


# ---------------------------------------------------------------- an earlier version recorded 합격, and not which output folder

def recorded_without_folder(floor, by_number=False):  # noqa: F811
    """``by_number``: that version recorded the number of the output folder, and not that of its drive."""
    output = f":{floor.root.stat().st_ino}" if by_number else None
    with inspection.connection(inspection.home(floor.project) / floor.run.split("/")[-1]) as db:
        if floor.publication:
            db.execute("update export_copies set registration=null,output=null,inside=null")
        else:
            db.execute("update run set spec=json_remove(spec,'$.watchCopyIdentity','$.watchCopyInode')")
            db.execute("update snapshots set copiedOutput=?,copiedFolder=null,copiedInside=null", (output,))
    with floor.ledger() as db:
        db.execute("update mes.copy_files set registration=null,output=?,inside=null", (output,))


def folders_on_record(floor):  # noqa: F811
    with floor.ledger() as db:
        return [bool(output and inside) for output, inside in db.execute(
            "select output,inside from mes.copy_files where snapshot=? order by name", (floor.publication,))]


@pytest.fixture
def together(monkeypatch):
    """How many files left together, before one of them was recorded."""
    found, record = [], copies._record_left
    monkeypatch.setattr(copies, "_record_left", lambda project, rows: found.append(len(rows)) or record(project, rows))
    return found


def test_they_leave_with_the_start_like_the_others(floor, together):  # noqa: F811
    recorded_without_folder(floor)
    floor.ends()
    again(floor.project, start=True)
    assert together == [PARTS]
    assert floor.lies() == {PASS: [], REJECT: [], REVIEW: [path.name for path in floor.files]}
    assert floor.told() == [] and floor.labels() == ([REVIEW] * PARTS,) * 2


def test_a_folder_known_by_its_number_only_is_one_of_them(line, together):  # noqa: F811
    floor = Floor(line, "watch")  # noqa: F811
    recorded_without_folder(floor, by_number=True)
    floor.ends()
    again(floor.project, start=True)
    assert together == [PARTS] and floor.lies()[REVIEW] == [path.name for path in floor.files] and floor.told() == []


def test_a_file_with_other_bytes_records_nothing_and_is_left_to_a_person(floor, together):  # noqa: F811
    recorded_without_folder(floor)
    odd = floor.files[-1]
    inode = saved_again(odd)
    floor.ends()
    for _ in range(2):
        again(floor.project, start=True)
        # R204/R265: no receipt identifies the original folder. Only the four byte-for-byte copies can move.
        assert floor.lies() == {PASS: [odd.name], REJECT: [], REVIEW: [part.name for part in floor.files[:-1]]}
        assert odd.stat().st_ino == inode and odd.read_bytes() == shade(12)
        assert [state for state, _ in floor.told()] == ["unconfirmed"]
        assert floor.queue("name", "detail")[-1] == (odd.name, copies.PLACE_UNKNOWN)
        assert folders_on_record(floor) == [True] * (PARTS - 1) + [False]
    assert together == [PARTS - 1]


def test_those_that_stand_are_recorded_at_the_start_as_well_and_only_then(floor, together):  # noqa: F811
    recorded_without_folder(floor)
    copies._starting.clear()
    copies._unseen.clear()
    copies._unnamed.clear()
    again(floor.project)
    assert folders_on_record(floor) == [False] * PARTS
    again(floor.project, start=True)
    assert folders_on_record(floor) == [True] * PARTS and floor.lies()[PASS] == [path.name for path in floor.files]
    floor.ends()
    again(floor.project)
    assert together == [PARTS] and floor.lies()[PASS] == [] and floor.told() == []


def test_the_files_of_ended_passes_do_not_wait_for_those_that_stand(floor, together, monkeypatch):  # noqa: F811
    """One photo is rejected; the others are looked at in the next round, for a turn."""
    recorded_without_folder(floor)
    with monkeypatch.context() as patch:
        patch.setattr(copies, "settle", lambda *args, **kwargs: 0)
        row = floor.api.get(floor.run + "/photos").json()["items"][0]
        decide(floor.api, floor.run, floor.api.get(floor.run).json(), row["id"], "NG", row["decisionRevision"],
               override=True, visibleMs=700).raise_for_status()
    again(floor.project, start=True)
    assert sum(folders_on_record(floor)) == 1 and len(floor.lies()[REJECT]) == 1 and floor.told() == []
    again(floor.project)
    assert folders_on_record(floor) == [True] * PARTS and len(floor.lies()[PASS]) == PARTS - 1


# ---------------------------------------------------------------- a hold that lasts

def test_new_photos_during_a_hold_have_nothing_compared(line, monkeypatch):  # noqa: F811
    api, project, run, share, *_ = line
    first, review, key = deliver(share), share / "out" / REVIEW, str(store.v2_dir(project))
    again(project)
    whole, real = [], copies._compare

    def compare(project_, state, where, *args, **kwargs):
        whole.append(where in ("1", copies._PASSES))
        return real(project_, state, where, *args, **kwargs)

    monkeypatch.setattr(copies, "_compare", compare)
    an_unlinked_reject(SimpleNamespace(ledger=lambda: decision_records.connection(store.v2_dir(project))))
    counted = []
    for number in range(1, 7):
        if number in (3, 4, 5):
            (share / "in" / f"new{number}.png").write_bytes(shade(150 + number))
            until(lambda: len(list(review.glob("*.png"))) == number - 1)
        copies._compare_at[key] = time.monotonic() + 3600, copies._compare_at[key][1]
        whole.clear()
        again(project)
        counted.append(sum(whole))
    assert counted == [1, 0, 0, 0, 0, 0] and not first.exists()
    with decision_records.connection(store.v2_dir(project)) as db:   # they are new passes that the hold ended
        assert db.execute("select count(*) from mes.copy_files where depends=1").fetchone()[0] == 4
