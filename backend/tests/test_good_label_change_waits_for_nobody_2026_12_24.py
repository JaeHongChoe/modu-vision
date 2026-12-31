"""While the good label changes, every stored evaluation is read again. Neither the project's lock nor a write of the
catalogue is held meanwhile, and nothing that one person does makes a missed defect good."""
import sqlite3
import threading
from contextlib import closing

from backend.tests.test_api_v2 import seen
import pytest

from backend.api.v2 import missed_evidence, photo_pages, store
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_good_label_waiting_2026_12_24 import make_good
from backend.tests.test_label_requests import missed, one  # noqa: F401
from backend.tests.test_misses_before_good_label_2026_12_24 import (  # noqa: F401
    as_an_earlier_version_left_it, record_of, recorded, relabel, sorted_first,
)
from backend.tests.test_team_server import team  # noqa: F401


class Act(threading.Thread):
    """One request beside others."""

    def __init__(self, call):
        super().__init__(daemon=True)
        self.call, self.reply = call, None
        self.start()

    def run(self):
        self.reply = self.call()

    def answered(self, seconds=20):
        self.join(seconds)
        return self.reply is not None


def free(project):
    """Somebody else could take the project and write to its catalogue at this moment."""
    found = []

    def look():
        lock = store.project_lock(project)
        found.append(lock.acquire(blocking=False))
        if found[0]:
            lock.release()
        with closing(sqlite3.connect(store.v2_dir(project) / "catalog.sqlite", timeout=0)) as db:
            try:
                db.execute("BEGIN IMMEDIATE")
                found.append(True)
            except sqlite3.OperationalError:
                found.append(False)

    thread = threading.Thread(target=look)
    thread.start()
    thread.join()
    return tuple(found)


@pytest.fixture
def slowed(sorted_first, monkeypatch):  # noqa: F811
    """Each reading of the model ``sorter`` stands still until ``go`` is set, and says whether the project was free."""
    s, real = sorted_first, missed_evidence._rows
    s.begun, s.go, s.free = threading.Event(), threading.Event(), []

    def rows(db, project, meta, model_id, *rest):
        if model_id == "sorter":
            s.free.append(free(project))
            s.begun.set()
            s.go.wait(60)
        return list(real(db, project, meta, model_id, *rest))

    s.slow = lambda: (s.begun.clear(), s.go.clear(), monkeypatch.setattr(missed_evidence, "_rows", rows))
    yield s
    s.go.set()


def test_a_save_beside_a_change_does_not_wait_for_the_reading(slowed):
    s = slowed
    s.slow()
    change = Act(lambda: make_good(s.client, s.base, "OK"))
    assert s.begun.wait(20)
    save = Act(lambda: relabel(s.client, s.base, s.good, "NG"))
    assert save.answered(), "the save waited for the reading"
    assert save.reply.status_code == 200 and change.is_alive()
    s.go.set()
    assert change.answered() and change.reply.status_code == 200, change.reply
    assert one(s.client, s.base, s.good)["label"] == "NG" and recorded(s.project) == [s.defect]


@pytest.mark.parametrize("act", ["choice", "change", "rename", "rename photos only", "with a name"])
def test_the_reading_holds_neither_the_project_nor_the_catalogue(slowed, act):
    s = slowed
    if act == "rename photos only":
        with store.transaction(s.project) as state:
            state["labels"] = [label for label in state["labels"] if label != "OK"]
        act = "rename"
    if act in ("change", "rename"):
        make_good(s.client, s.base, "OK").raise_for_status()
    s.slow()
    change = Act({
        "choice": lambda: make_good(s.client, s.base, "OK"),
        "change": lambda: make_good(s.client, s.base, "NG", unsettledMisses=2),
        "rename": lambda: s.client.patch(s.base + "/labels/OK", json=dict(name="양호")),
        "with a name": lambda: s.client.patch(s.base, headers=seen(s.client, s.base), json=dict(name="다른 이름", normalLabel="OK")),
    }[act])
    assert s.begun.wait(20)
    line = Act(lambda: store.metadata(s.project))  # what the line and every page read
    assert line.answered()
    s.go.set()
    assert change.answered() and change.reply.status_code == 200, change.reply.text
    assert s.free == [(True, True)], "read once, with the project and the catalogue free"
    assert store.metadata(s.project)[0]["normal_label"] == {"change": "NG", "rename": "양호"}.get(act, "OK")
    assert recorded(s.project) == sorted([s.defect, s.good] if act == "change" else [s.defect])


def test_one_person_makes_no_defect_good_while_the_good_label_changes(slowed, monkeypatch):
    s = slowed
    make_good(s.client, s.base, "OK").raise_for_status()
    s.slow()
    change = Act(lambda: make_good(s.client, s.base, "NG", unsettledMisses=2))
    assert s.begun.wait(20)
    for photo in (s.defect, s.known):
        save = Act(lambda photo=photo: relabel(s.client, s.base, photo, "OK"))
        assert save.answered(), "the refusal waited for the reading"
        assert (save.reply.status_code, save.reply.json()["code"]) == (409, "label_confirmation_required")
    # No moment between the new good label and its misses: both are in one commit.
    kept, write = [], photo_pages.write_metadata

    def written(db, project, state, *, first=False):
        kept.append((state["normal_label"], {pid for pid, in db.execute(
            "SELECT photo FROM missed_defects WHERE model='sorter'")}))
        return write(db, project, state, first=first)

    monkeypatch.setattr(photo_pages, "write_metadata", written)
    s.go.set()
    assert change.answered() and change.reply.status_code == 200, change.reply.text
    assert kept[0] == ("NG", {s.defect, s.good})
    assert relabel(s.client, s.base, s.good, "NG").json()["code"] == "label_confirmation_required"


def test_a_label_given_while_the_first_good_label_is_chosen_hides_no_miss(slowed):
    s = slowed
    s.slow()
    change = Act(lambda: make_good(s.client, s.base, "OK"))
    assert s.begun.wait(20)
    save = Act(lambda: relabel(s.client, s.base, s.defect, "OK"))  # an ordinary class at this moment
    assert save.answered() and save.reply.status_code == 200
    s.go.set()
    assert change.answered() and change.reply.status_code == 200, change.reply.text
    state = store.read_state(s.project)
    assert record_of(s.project, s.defect)
    counted = missed_evidence.overlay(s.project, state)["photos"][s.defect]
    assert counted["label"] == "NG" and counted[missed_evidence.FLAG], "a defect until two people settle it"


@pytest.mark.parametrize("names", [("OK",), ("OK", None, "NG"), ("NG",), ("NG", "OK")])
def test_page_and_record_agree_after_every_order_of_choices(slowed, names):
    s = slowed
    s.slow()
    s.go.set()
    for name in names:
        reply = make_good(s.client, s.base, name)
        if reply.status_code == 409:
            reply = make_good(s.client, s.base, name, unsettledMisses=reply.json()["details"]["unsettledMisses"])
        reply.raise_for_status()
    live = store.read_state(s.project)
    entry = live["jobs"]["sorter"]
    kinds = missed_evidence.mistake_kinds(s.project, "sorter", entry, live, entry["frozenResults"]["mistakes"])
    page = {row["photoId"] for row in kinds if row["kind"] == "missed"}
    assert page and page == set(recorded(s.project)) & page
    assert set(recorded(s.project)) == {s.defect if name == "OK" else s.good for name in names if name}
    # To take the good label away reads nothing: without one nothing new is a miss.
    assert s.free == [(True, True)] * len([name for name in names if name])


def test_a_result_stored_during_the_reading_is_read_in_the_commit(slowed):
    s = slowed
    s.slow()
    change = Act(lambda: make_good(s.client, s.base, "OK"))
    assert s.begun.wait(20)
    others = [p for p, photo in store.read_state(s.project)["photos"].items()
              if photo["label"] == "NG" and p not in (s.defect, s.known)]

    def store_a_result():
        with store.transaction(s.project) as state:
            row = dict(photo=dict(id=others[0]), photoId=others[0], truth="NG", prediction="OK")
            store.add_job(state, "new", "training", last_state="done",
                          manifestDigest=state["jobs"]["sorter"]["manifestDigest"],
                          frozenResults=dict(split="test", total=1, correct=0, mistakes=[row]))
        return True

    assert Act(store_a_result).answered()
    s.go.set()
    # The set of finished models is part of the revision. A fresh choice includes the new result.
    assert change.answered()
    assert (change.reply.status_code, change.reply.json()["code"]) == (409, "policy_changed")
    assert not store.normal_label(store.read_state(s.project))
    make_good(s.client, s.base, "OK").raise_for_status()
    assert recorded(s.project) == [s.defect] and recorded(s.project, "new") == others[:1]


def test_a_reading_that_fails_leaves_the_rest_to_the_next_reader(sorted_first, monkeypatch, caplog):  # noqa: F811
    s = sorted_first
    with monkeypatch.context() as patch:
        patch.setattr(missed_evidence, "_rows", lambda *a: 1 / 0)
        make_good(s.client, s.base, "OK").raise_for_status()
    assert recorded(s.project) == [] and "could not be read" in caplog.text
    assert relabel(s.client, s.base, s.defect, "OK").json()["code"] == "label_confirmation_required"
    assert recorded(s.project) == [s.defect]


def test_what_was_left_unread_is_recorded_before_the_good_label_goes(slowed):
    s = slowed
    as_an_earlier_version_left_it(s)
    s.slow()
    change = Act(lambda: make_good(s.client, s.base, None))
    assert s.begun.wait(20)
    s.go.set()
    assert change.answered() and change.reply.status_code == 200, change.reply.text
    assert s.free == [(True, True)] and recorded(s.project) == [s.defect]


def test_a_new_name_during_the_reading_after_a_start_is_read_there_too(slowed):
    s = slowed
    as_an_earlier_version_left_it(s)
    missed_evidence.refresh_at_start(s.project)
    s.slow()
    thread = missed_evidence.start_reading(getattr(s.app.state, "core", s.app))
    assert s.begun.wait(20)
    rename = Act(lambda: s.client.patch(s.base + "/labels/OK", json=dict(name="양호")))
    assert rename.answered() and rename.reply.status_code == 200, "a new name waited for the reading"
    s.go.set()
    thread.join(30)
    assert not thread.is_alive() and not missed_evidence.reading(s.project)
    assert s.free == [(True, True)] * 2 and recorded(s.project) == [s.defect]
    assert record_of(s.project, s.defect) and len(s.free) == 2, "nothing is left for the next reader"
