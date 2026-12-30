"""The files of ended passes of every project leave the pass folder before what became of any is recorded (R221, letter c).

To record a file takes many times as long as to move it. That is done in turns, in threads of its own, and the follow-up loop
goes on to the next project after a bounded time whatever is still to be done for this one."""
import threading
import time

import pytest

from backend.api.v2 import decision_records, live_copies as copies, model_binding, second_check_raise, store
from backend.tests.test_copy_folder_mark_2026_12_24 import again, export, exported
from backend.tests.test_crosscheck_allowed_folders_2026_12_20 import isolated, local  # noqa: F401
from backend.tests.test_crosscheck_allowed_folders_round2_2026_12_22 import line  # noqa: F401
from backend.tests.test_crosscheck_paths import shade, stop, until
from backend.tests.test_crosscheck_verdict import allow_exception, decide, goodbad, stored_evaluation_pass, terminal  # noqa: F401
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import percent
from backend.tests.test_pass_copy_place_2026_12_22 import no_round_by_itself  # noqa: F401

pytestmark = pytest.mark.usefixtures("opened_release")

PASS, REJECT, REVIEW = copies.FOLDERS
PARTS = 5


class Plant:
    """A project with one inspection whose passes were copied by verdict."""

    def __init__(self, api, share, name, first):
        self.api = api
        _, self.base, self.project = goodbad(api.app.core, api, name)
        assert allow_exception(api, self.base).status_code == 200
        sent = api.post(self.base + "/models/model/inspections/upload", files=[
            ("files", (f"p{number}.png", shade(first + number), "image/png")) for number in range(PARTS)]).raise_for_status()
        self.run = self.base + "/inspections/" + sent.json()["id"]
        terminal(api, self.run)
        there = set(exported(share))
        export(api, self.run).raise_for_status()
        self.files = sorted(set(exported(share)) - there, key=lambda path: path.name)
        self.key, self.root = str(store.v2_dir(self.project)), self.files[0].parents[1]
        assert len(self.files) == PARTS
        again(self.project)

    def ends(self):
        model_binding.folder(self.project, "model").joinpath("weights.bin").write_bytes(b"other files")

    def round(self):
        """The loop comes to this project, and a minute has passed."""
        copies._retry_at.pop(self.key, None)
        copies.retry_waiting(self.project)

    def left(self):
        return sum(path.exists() for path in self.files)

    def recorded(self):
        with decision_records.connection(store.v2_dir(self.project)) as db:
            return db.execute("select count(*) from mes.live_copy_returns where state='moved' and leaves is null").fetchone()[0]


@pytest.fixture
def plants(line, monkeypatch):  # noqa: F811
    api, _, run, share, *_ = line
    stop(api, run)
    monkeypatch.setattr(copies, "RECORDED_AT_ONCE", 2)
    return [Plant(api, share, name, first) for name, first in (("첫째", 100), ("둘째", 150))]


def events_of(monkeypatch, plants):
    """In their order: which project's file left, and which project's files were recorded."""
    events, replace, together = [], copies._rename, copies._record_left
    names = {path.name for plant in plants for path in plant.files}

    def renamed(source, src_dir_fd, target, dst_dir_fd, file=None):
        found = replace(source, src_dir_fd, target, dst_dir_fd, file)
        if source in names:
            events.append("out")
        return found

    monkeypatch.setattr(copies, "_rename", renamed)
    monkeypatch.setattr(copies, "_record_left", lambda project, rows: events.append("recorded") or together(project, rows))
    return events


def test_every_project_is_out_before_one_file_is_recorded(plants, monkeypatch):
    events = events_of(monkeypatch, plants)
    for plant in plants:
        plant.ends()
    for plant in plants:
        plant.round()
    assert events == ["out"] * 2 * PARTS and [plant.left() for plant in plants] == [0, 0]
    assert [plant.recorded() for plant in plants] == [0, 0]
    for plant in plants:   # the loop comes round again, a few seconds later
        copies.retry_waiting(plant.project)
    until(lambda: [plant.recorded() for plant in plants] == [PARTS, PARTS], 60)
    assert events.count("recorded") == 6 and copies.issues(plants[0].project) is None is copies.issues(plants[1].project)


def test_a_project_whose_passes_end_while_another_is_recorded_does_not_wait(plants, monkeypatch):
    first, second = plants
    entered, goes_on, together = threading.Event(), threading.Event(), copies._record_left

    def recorded(project, rows):
        if project["project_dir"] == first.project["project_dir"]:
            entered.set()
            assert goes_on.wait(60)
        return together(project, rows)

    monkeypatch.setattr(copies, "_record_left", recorded)
    first.ends()
    first.round()
    assert not entered.is_set() and first.left() == 0
    copies.retry_waiting(first.project)
    try:
        assert entered.wait(30)
        second.ends()
        second.round()
        assert second.left() == 0 and first.recorded() == 0
        copies.retry_waiting(second.project)
        until(lambda: second.recorded() == PARTS, 60)   # nor for its own records
    finally:
        goes_on.set()
    until(lambda: first.recorded() == PARTS, 60)


def test_the_loop_goes_on_while_the_files_of_one_project_do_not_get_out(plants, monkeypatch):
    first, second = plants
    goes_on, ways = threading.Event(), copies._ways_out

    def looks(project, *args):
        if project["project_dir"] == first.project["project_dir"]:
            assert goes_on.wait(60)
        return ways(project, *args)

    monkeypatch.setattr(copies, "_ways_out", looks)
    monkeypatch.setattr(copies, "ROUND_SECONDS", .5)
    first.ends()
    second.ends()
    try:
        began = time.monotonic()
        first.round()
        assert time.monotonic() - began < 10 and first.left() == PARTS
        second.round()
        until(lambda: second.left() == 0, 30)
        assert first.left() == PARTS
    finally:
        goes_on.set()
    again(first.project)
    again(second.project)
    assert [plant.left() for plant in plants] == [0, 0] and [plant.recorded() for plant in plants] == [PARTS, PARTS]


def test_a_pass_that_ends_while_the_others_are_recorded_leaves_before_the_rest_of_them(plants, monkeypatch):
    """The same project: what leaves goes first there as well."""
    plant, = plants[:1]
    rows = plant.api.get(plant.run + "/photos").json()["items"]

    def says(numbers, word):
        for row in rows:
            if row["id"] in numbers:
                decide(plant.api, plant.run, plant.api.get(plant.run).json(), row["id"], word, row["decisionRevision"],
                       override=True, visibleMs=700).raise_for_status()

    says({5}, "OK")   # a person's pass does not end with the files of the model
    again(plant.project)
    rows = plant.api.get(plant.run + "/photos").json()["items"]
    last, seen, together = next(path for path in plant.files if path.name.startswith("5-") or "p4" in path.name), [], copies._record_left

    def recorded(project, group):
        if not seen:
            seen.append("begun")
            with monkeypatch.context() as patch:
                patch.setattr(copies, "REQUEST_SECONDS", 0)
                threading.Thread(target=says, args=({5}, "NG")).start()
                until(lambda: copies._passes[plant.key]["again"], 30)
        else:
            seen.append(last.exists())
        return together(project, group)

    monkeypatch.setattr(copies, "_record_left", recorded)
    plant.ends()
    again(plant.project)
    until(lambda: (plant.root / REJECT / last.name).exists(), 30)
    again(plant.project)
    assert plant.left() == 0 and seen[0] == "begun" and seen[1:] and not any(seen[1:])


def test_what_waits_for_its_turn_is_carried_out_for_whoever_waits_for_the_whole(plants):
    plant, = plants[:1]
    plant.ends()
    plant.round()
    assert plant.left() == 0 and plant.recorded() == 0 and copies._passes[plant.key]["held"]
    again(plant.project)
    assert plant.recorded() == PARTS and copies._passes[plant.key]["running"] is None


def test_the_files_of_people_leave_before_the_inspections_are_asked_when_the_second_check_is_switched_on(plants, monkeypatch):
    plant, = plants[:1]
    for row in plant.api.get(plant.run + "/photos").json()["items"]:
        decide(plant.api, plant.run, plant.api.get(plant.run).json(), row["id"], "OK", row["decisionRevision"],
               override=True, visibleMs=700).raise_for_status()
    again(plant.project)
    assert plant.left() == PARTS
    asked, runs = [], second_check_raise._runs
    monkeypatch.setattr(second_check_raise, "_runs", lambda *args: asked.append(plant.left()) or runs(*args))
    percent(plant.api, plant.base, 100)
    assert asked[0] == 0
    again(plant.project)
    assert plant.recorded() == PARTS and second_check_raise.FOLLOW not in store.metadata(plant.project)[0]
    with decision_records.connection(store.v2_dir(plant.project)) as db:
        reasons = db.execute("select distinct reason,actor from mes.live_copy_returns").fetchall()
    assert len(reasons) == 1 and reasons[0][0] == "second_check_pending", reasons


def test_without_a_ledger_all_leave_by_the_receipts_first_and_each_is_looked_at_in_turns(plants, monkeypatch):
    plant, = plants[:1]
    looked, took = [], copies._took_by_receipt
    monkeypatch.setattr(copies, "_took_by_receipt", lambda *args: looked.append(plant.left()) or took(*args))
    monkeypatch.setattr(copies, "TURN_SECONDS", 0)
    copies._retry_at.pop(plant.key, None)
    for number in range(1, PARTS + 1):   # one of them in each round
        copies.out_by_receipts(plant.project)
        assert looked == [0] * number and plant.left() == 0
    assert copies.left_by_receipts(plant.project) is None and plant.key not in copies._by_receipts
    # The ledger is back: they are passes, and the server had taken them out itself.
    copies.settle(plant.project, start=True, retry=True, wait=None)
    assert plant.left() == PARTS and copies.issues(plant.project) is None
