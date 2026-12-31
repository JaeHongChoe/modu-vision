"""Where the copy folders meet what the join says since 2026-12-24 of files that cannot be read.

- The server itself takes the pass files out while the decision ledger cannot be read. They go back by themselves, but only
  from the folder the server put them in. A file that the receipt has elsewhere for another reason is a person's finding.
- An inspection that does not open for a moment keeps the copies of no other from being compared, and nothing is concluded
  about its own until the loop has waited for it.
- An entry of a history that the one reader does not take is no judgement of a person."""
import json

import pytest

from backend.api.v2 import carried, decision_records, inspection, live_copies, store, unstarted
from backend.api.v2.operations_status import PassCopyIssues
from backend.tests.test_copy_folders_follow_2026_12_23 import (  # noqa: F401  (fixture)
    KINDS, PASS, REJECT, REVIEW, floor, folders, ledger_goes, team,
)
from backend.tests.test_crosscheck_paths import until
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_join_copy_folders_2026_12_23 import (
    a_round, a_start, findings, on_the_list, stays_until_a_person_confirms, while_the_folder_is_away,
)
from backend.tests.test_one_project_stops_no_start_2026_12_23 import plant  # noqa: F401  (fixture)
from backend.tests.test_review_claude_allowed_folders_2026_12_22 import replace_folder
from backend.tests.test_unreadable_files_2026_12_24 import WAYS, damaged_ledger
from backend.tests.test_verdict_enumeration import _copy


@pytest.fixture
def no_loop(monkeypatch):
    """The follow-up loop makes no round by itself: a test that needs one makes it. Asked for before the application starts."""
    monkeypatch.setattr(carried, "RETRY_SECONDS", 3600)


def moved_to(folder, files):
    file, = files
    (there := file.parent.with_name(folder)).mkdir(exist_ok=True)
    return file.rename(there / file.name)


# ------------------------------------------------------------------ the ledger that could not be read is back

def marked(floor, part):
    with inspection.connection(inspection.home(floor.project) / part.id) as db:
        return [at for table in ("snapshots", "export_copies")
                if db.execute("select 1 from sqlite_master where name=?", (table,)).fetchone()
                for at, in db.execute(f"select {live_copies.BY_RECEIPT} from {table}") if at]


@pytest.mark.parametrize("kind", KINDS)
def test_the_receipts_move_a_file_only_in_its_own_folder_and_it_goes_back_with_the_ledger(no_loop, floor, kind):  # noqa: F811
    part = floor.copied(kind)
    floor.say(part, "OK")
    floor.check(part, PASS)

    def by_receipts():
        live_copies._retry_at.clear()
        live_copies.out_by_receipts(floor.project)
        return live_copies.left_by_receipts(floor.project)

    away, back = replace_folder(floor.out)
    said = PassCopyIssues(**by_receipts())
    assert (said.waiting, said.folderChanged) == (1, 1)
    item, = said.items
    assert (item.run, item.photoId, item.state, item.place, item.target, item.folderChanged) == (
        part.id, part.pid, "waiting", None, REVIEW, True)
    assert [file.parent.name for file in away.rglob("*.png")] == [PASS] and not marked(floor, part)
    back()
    assert by_receipts() is None and folders(floor) == [REVIEW] and marked(floor, part) and on_the_list(floor) == [PASS]
    a_start(floor.project)
    floor.check(part, PASS)
    assert not marked(floor, part)


@pytest.mark.parametrize("count", [20, 21])
def test_a_stopped_project_lists_all_waiting_receipts(plant, monkeypatch, count):  # noqa: F811
    odd = plant.odd
    root = inspection.home(odd.project) / odd.run.split("/")[-1]
    copy, = live_copies._by_receipt(root)
    receipts = [dict(copy, pid=i, name=f"{i}.png") for i in range(1, count + 1)]
    monkeypatch.setattr(live_copies, "_by_receipt", lambda path: receipts if path == root else [])
    monkeypatch.setattr(live_copies, "_out_together", lambda *_: set())
    monkeypatch.setattr(live_copies, "_took_by_receipt", lambda *_: False)
    damaged_ledger(odd)
    until(lambda: live_copies.left_by_receipts(odd.project), 60)
    url = odd.base + "/operations-status"
    status = plant.client.get(url).raise_for_status().json()
    assert status["stopped"]["projectId"] == odd.project["id"]
    first = status["passCopyIssues"]
    assert first["waiting"] == first["inPassFolder"] == count
    assert [item["photoId"] for item in first["items"]] == list(range(1, 21))
    assert first["next"] == (20 if count == 21 else None)
    if count == 21:
        second = plant.client.get(url + "/pass-copies", params={"offset": first["next"]}).raise_for_status().json()
        assert second["waiting"] == second["inPassFolder"] == count
        assert [item["photoId"] for item in second["items"]] == [21]
        assert second["next"] is None


def test_such_a_file_that_somebody_moved_on_meanwhile_does_not_go_back(plant):  # noqa: F811
    odd = plant.odd
    back = damaged_ledger(odd)
    until(lambda: plant.folder(odd) == REVIEW, 60)

    def between():
        back()
        moved_to(REJECT, odd.copy.rglob("*.png"))

    plant.restarted(between)

    def elsewhere():
        said = plant.client.get(odd.base + "/operations-status").json().get("passCopyIssues") or {}
        return [(item["state"], item["place"], item["target"]) for item in said.get("items", [])]

    until(lambda: elsewhere() == [("elsewhere", REJECT, PASS)], 60)
    assert plant.folder(odd) == REJECT


@pytest.mark.parametrize("kind", KINDS)
def test_an_older_ledger_brings_no_file_back_that_a_reject_took_out(no_loop, floor, kind):  # noqa: F811
    """The list has the file in 합격 and the receipt in 불합격, and the server did not take it out for the ledger."""
    part = floor.copied(kind)
    floor.say(part, "OK")
    floor.check(part, PASS)
    older = _copy(store.v2_dir(floor.project) / decision_records.FILE)
    floor.say(part, "NG")
    floor.check(part, REJECT)
    while_the_folder_is_away(floor, lambda: floor.say(part, "OK"))
    ledger_goes(floor, older, False)
    a_start(floor.project)
    assert floor.said(part) == PASS and folders(floor) == [REJECT]
    stays_until_a_person_confirms(floor, part, REJECT)


# ------------------------------------------------------------------ an inspection that does not open

@pytest.mark.parametrize("way", WAYS)
def test_an_inspection_that_does_not_open_keeps_no_other_copy_from_being_compared(no_loop, floor, way):  # noqa: F811
    part = floor.copied("watch")
    floor.say(part, "NG")
    floor.check(part, REJECT)
    other, _ = floor.inspected(value=90)
    moved_to(PASS, floor.out.rglob("*.png"))
    back = way(inspection.home(floor.project) / other.rsplit("/", 1)[1] / "run.sqlite")
    try:
        a_start(floor.project)
        assert folders(floor) == [REJECT]
        assert live_copies.open_questions(floor.project)["inspections"] == 1
    finally:
        back()
    a_round(floor.project)
    assert live_copies.open_questions(floor.project) is None and [item["state"] for item in findings(floor)] == ["found"]


@pytest.mark.parametrize("way", WAYS)
def test_its_own_file_leaves_the_pass_folder_when_the_loop_has_waited_for_it(no_loop, floor, way):  # noqa: F811
    part = floor.copied("watch")
    floor.say(part, "NG")
    floor.check(part, REJECT)
    moved_to(PASS, floor.out.rglob("*.png"))
    back = way(inspection.home(floor.project) / part.id / "run.sqlite")
    try:
        a_start(floor.project)
        assert folders(floor) == [PASS] and live_copies.open_questions(floor.project)["inspections"] == 1
        for _ in range(unstarted.ROUNDS):
            unstarted.inspections_again(floor.api.app, floor.project)
        assert list(unstarted.unreadable_inspections(floor.project)) == [part.id]
        a_round(floor.project)
        assert folders(floor) == [REJECT]
    finally:
        back()
        unstarted.inspections_again(floor.api.app, floor.project)


# ------------------------------------------------------------------ two smaller places

def test_a_file_that_is_renamed_while_the_folders_are_listed_is_counted(no_loop, floor, monkeypatch):  # noqa: F811
    part = floor.copied("watch")
    floor.say(part, "OK")
    floor.check(part, PASS)
    real, first = live_copies._names, [True]

    def names(output, snapshot):
        found = real(output, snapshot)
        if first:
            first.clear()
            return {place: set() for place in found}
        return found

    monkeypatch.setattr(live_copies, "_names", names)
    assert live_copies.to_move(floor.project, [f"{part.id}-{part.pid}"], into_pass_folder=False) == 1 and not first


def test_only_an_entry_the_one_reader_takes_is_a_judgement():
    good = dict(event="decision", act=dict(kind="decide", verdict="OK"), revision=1, pid=1, actor="kim",
                at="2026-12-24T00:00:00+00:00", decision="OK", previous=None)
    undo = dict(good, event="undo", act=dict(kind="undo", target=1), revision=2, decision=None, previous="OK")

    def undone(*history, **more):
        return live_copies._undone(json.dumps(dict(rowId=1, verdict="재검", overrideHistory=list(history), **more)))

    assert not undone(good) and not undone() and undone(good, undo)
    for damage in (dict(revision=7), dict(at="then"), dict(actor=" "), dict(event="other"), dict(pid=2)):
        assert undone(dict(good, **damage)), damage
    assert live_copies._undone(json.dumps(dict(rowId=1, verdict="재검", overrideHistory="kim")))


@pytest.mark.parametrize("kind,table,column", [("watch", "snapshots", "copiedInside"), ("sorted", "export_copies", "inside")])
def test_a_receipt_without_a_column_keeps_no_file_of_the_inspection_off_the_list(no_loop, floor, kind, table, column, caplog):  # noqa: F811
    """A receipt of another layout names nothing that the server took out. Its files are listed all the same."""
    part = floor.copied(kind)
    floor.say(part, "OK")
    floor.check(part, PASS)
    with decision_records.connection(store.v2_dir(floor.project)) as db:
        db.execute("delete from mes.copy_files")
    with inspection.connection(inspection.home(floor.project) / part.id) as db:
        db.execute(f"alter table {table} rename column {column} to another")
    caplog.clear()
    live_copies.list_receipts(floor.project, store.metadata(floor.project)[0])
    assert on_the_list(floor) == [PASS]
    assert "could not be listed" not in caplog.text
