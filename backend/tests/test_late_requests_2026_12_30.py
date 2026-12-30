"""A request number answers for one press of one person (R574, R575, R576). Everything it makes that can be deleted stays
deleted when the same request arrives again; the next press has another number and works."""
from concurrent.futures import ThreadPoolExecutor
import json
import threading
import time
from types import SimpleNamespace
from uuid import uuid4

import pytest

from backend.api.routes_project import _load_project_unfenced
from backend.api.v2 import duplicate_labels, project_removal, store, task_availability, training_preparation
from backend.tests.label_save_sequences import Site
from backend.tests.test_api_v2 import folder_drop
from backend.tests.test_one_press_one_thing_2026_12_29 import saved, submit  # noqa: F401

PATH = "/api/v2/projects"
KINDS = ["project", "reference", "reference with its class", "snapshot", "model", "inspection"]


@pytest.fixture(scope="module")
def place(tmp_path_factory):
    return Site(tmp_path_factory.mktemp("late"), "classification", 3)


@pytest.fixture
def made(request, monkeypatch):
    """What one kind of request makes: ``send(number, second)``, ``ids`` of what is there, ``delete(id)``."""
    kind = request.param
    if kind == "inspection":
        press = request.getfixturevalue("submit")

        def delete(found):
            press.finish()
            directory, pid = request.getfixturevalue("saved")[:2]
            with store.transaction(_load_project_unfenced(next(directory.glob("*-" + pid)))) as state:
                state.setdefault("archivedInspections", {})[found] = dict(deletedAt="2026-12-30T00:00:00Z")

        def send(number, second=False):
            return press.api.post(press.scope + "/models/" + press.model + "/inspections/folder", json=dict(folder="camera"),
                                  headers={"Idempotency-Key": number, **({"test-actor": "second"} if second else {})})

        press.model = request.getfixturevalue("saved")[2]
        yield SimpleNamespace(kind=kind, send=send, found=lambda reply: reply.json()["id"], delete=delete,
                              ready=press.finish)
        return
    site = request.getfixturevalue("place")
    api, member, base = site.api, site.member, site.base

    def post(path, body):
        return lambda number, second=False: (member if second else api).post(path, json=body, headers={"Idempotency-Key": number})

    def nothing():
        return None
    if kind == "project":
        made = SimpleNamespace(send=post(PATH, dict(name="늦은 요청")), found=lambda reply: reply.json()["id"],
                               delete=lambda pid: api.delete(f"{PATH}/{pid}").raise_for_status(), ready=nothing)
    elif kind.startswith("reference"):
        cls = f"긁힘 {uuid4().hex[:6]}"
        with store.transaction(site.project) as state:
            state["labels"].append(cls)
        photo = next(pid for pid, row in site.rows().items() if row["label"] == "NG")

        def delete(found):
            if kind == "reference":
                return api.delete(f"{base}/defect-book/references/{found}").raise_for_status()
            with store.transaction(site.project) as state:
                state["labels"].remove(cls)
            api.delete(base + "/defect-book/classes", params=dict(cls=cls)).raise_for_status()
            with store.transaction(site.project) as state:
                state["labels"].append(cls)   # the name is used again
        made = SimpleNamespace(
            send=lambda number, second=False: (member if second else api).post(
                base + "/defect-book/classes/references", params=dict(cls=cls), headers={"Idempotency-Key": number},
                json=dict(photoId=photo, kind="defect", caption="기준")),
            found=lambda reply: [row["references"][-1]["id"] for row in reply.json()["classes"] if row["cls"] == cls][0],
            delete=delete, ready=nothing)
    elif kind == "snapshot":
        # Two names, because a name is taken once whoever asks.
        made = SimpleNamespace(
            send=lambda number, second=False: (member if second else api).post(
                base + "/snapshots", json=dict(name=f"{number[:9]}{second}"), headers={"Idempotency-Key": number}),
            found=lambda reply: reply.json()["id"],
            delete=lambda sid: api.delete(f"{base}/snapshots/{sid}").raise_for_status(), ready=nothing)
    else:
        def ended(project, jid, ref, prepare):
            training_preparation.update(project, jid, last_state="failed", stage="failed", finished_ns=time.time_ns(),
                                        error="멈춤", code="training_failed")
        monkeypatch.setattr(training_preparation, "worker", ended)
        monkeypatch.setattr(task_availability, "require_engine", lambda *_: None)
        monkeypatch.setattr(duplicate_labels, "require_none", lambda *_: None)   # some photos of the site are copies
        with store.transaction(site.project) as state:
            state["labels"] = ["OK", "NG"]   # a training refuses a label without two photos
            for row in state["photos"].values():
                if row["label"] not in (None, "OK", "NG"):
                    row["label"] = "NG"

        def ready():
            limit = time.monotonic() + 20
            while any(job.get("last_state") == "queued" for job in store.read_state(site.project)["jobs"].values()):
                assert time.monotonic() < limit
                time.sleep(.02)

        def delete(jid):
            ready()
            with store.transaction(site.project) as state:
                state["jobs"][jid]["deletedAt"] = "2026-12-30T00:00:00Z"
        made = SimpleNamespace(send=post(base + "/training", {}), found=lambda reply: reply.json()["id"], delete=delete,
                               ready=ready)
    made.kind = kind
    yield made
    made.ready()


def fine(reply):
    assert reply.status_code < 300, reply.text
    return reply


def gone(reply):
    assert reply.status_code == 410, reply.text
    answer = reply.json()
    assert answer["code"] == "request_item_deleted" and answer["message"].endswith("삭제되어 다시 만들지 않았습니다.")
    return True


@pytest.mark.parametrize("made", KINDS, indirect=True)
def test_what_was_deleted_stays_deleted_when_its_request_comes_again(made):
    number = uuid4().hex
    first = made.found(fine(made.send(number)))
    made.ready()
    assert made.found(fine(made.send(number))) == first
    made.delete(first)
    assert gone(made.send(number)) and gone(made.send(number))
    # Another press, and the same number from another person, are other requests.
    again = made.found(fine(made.send(uuid4().hex)))
    made.ready()
    other = made.found(fine(made.send(number, second=True)))
    assert len({first, again, other}) == 3
    made.ready()
    assert gone(made.send(number))


@pytest.mark.parametrize("made", KINDS, indirect=True)
def test_a_number_belongs_to_one_person(made):
    number = uuid4().hex
    first = made.found(fine(made.send(number)))
    made.ready()
    second = made.found(fine(made.send(number, second=True)))
    made.ready()
    assert first != second
    made.delete(first)
    assert gone(made.send(number))
    if made.kind == "reference with its class":   # the class took the photos of both persons with it
        assert gone(made.send(number, second=True))
    else:
        assert made.found(fine(made.send(number, second=True))) == second


@pytest.mark.parametrize("made", KINDS, indirect=True)
def test_one_request_that_arrives_twice_at_the_same_time_makes_one_thing(made):
    number, gate = uuid4().hex, threading.Barrier(2)

    def send(_):
        gate.wait(timeout=10)
        return fine(made.send(number))
    with ThreadPoolExecutor(2) as pool:
        first, second = pool.map(send, range(2))
    assert made.found(first) == made.found(second)
    made.ready()
    made.delete(made.found(first))
    gate.reset()

    def late(_):
        gate.wait(timeout=10)
        return gone(made.send(number))
    with ThreadPoolExecutor(2) as pool:
        assert all(pool.map(late, range(2)))


def test_a_project_whose_deletion_was_cut_off_stays_deleted(place, monkeypatch):
    """The folder is put aside, then the deletion is written down: a server that stops in between has neither project nor line."""
    number = uuid4().hex
    body = dict(json=dict(name="중단"), headers={"Idempotency-Key": number})
    pid = place.api.post(PATH, **body).raise_for_status().json()["id"]

    def stopped(*_, **__):
        raise OSError("stopped")
    with monkeypatch.context() as patch:
        patch.setattr(project_removal, "write_record", stopped)
        with pytest.raises(OSError):
            place.api.delete(f"{PATH}/{pid}")
    assert gone(place.api.post(PATH, **body))


def test_a_broken_line_of_the_deletions_hides_none(place):
    number = uuid4().hex
    body = dict(json=dict(name="기록"), headers={"Idempotency-Key": number})
    pid = place.api.post(PATH, **body).raise_for_status().json()["id"]
    place.api.delete(f"{PATH}/{pid}").raise_for_status()
    record, = place.root.rglob(project_removal.RECORD)
    line = record.read_text(encoding="utf-8").splitlines()[-1]
    assert json.loads(line)["project"] == pid
    record.write_text(line[:-20] + "\n[]\n" + line + "\n", encoding="utf-8")
    assert gone(place.api.post(PATH, **body))


def drop(place, api, number, offset):
    files, data = folder_drop(per_label=1, offset=offset)
    return api.post(place.base + "/imports", files=files, data=data, headers={"Idempotency-Key": number})


def test_an_import_number_belongs_to_one_person(place):
    number = uuid4().hex
    before = len(place.rows())
    first = drop(place, place.api, number, 130).raise_for_status().json()["id"]
    one = len(place.rows()) - before
    assert one
    second = drop(place, place.member, number, 140).raise_for_status().json()["id"]
    assert len(place.rows()) == before + 2 * one and first != second
    assert drop(place, place.api, number, 130).json()["id"] == first
    assert drop(place, place.member, number, 140).json()["id"] == second
    refused = drop(place, place.api, number, 150)
    assert refused.status_code == 409 and refused.json()["code"] == "idempotency_conflict"
    assert len(place.rows()) == before + 2 * one


def test_an_import_that_arrives_twice_at_the_same_time_is_one(place):
    number, gate, before = uuid4().hex, threading.Barrier(2), len(place.rows())

    def send(_):
        gate.wait(timeout=10)
        return drop(place, place.api, number, 160).raise_for_status().json()
    with ThreadPoolExecutor(2) as pool:
        first, second = pool.map(send, range(2))
    assert first["id"] == second["id"] and {first["idempotentReplay"], second["idempotentReplay"]} == {True, False}
    # Photos that a person took out since do not come back with the repetition either.
    added = [pid for pid, row in place.rows().items() if row["added_at"] > 1e9][-1:]
    place.api.post(place.base + "/photos/exclude", json=dict(ids=added)).raise_for_status()
    left = len(place.rows())
    assert drop(place, place.api, number, 160).raise_for_status().json()["id"] == first["id"] and len(place.rows()) == left > before


def test_an_import_number_of_the_version_before_answers_its_own_photos(place):
    """It was kept without the person: the same photos are its repetition, other photos are another person's request."""
    number = uuid4().hex
    first = drop(place, place.api, number, 170).raise_for_status().json()["id"]
    with store.transaction(place.project) as state:
        kept = state["import_keys"]
        newest = max(kept, key=lambda key: kept[key]["at"])
        assert newest != number
        kept[number] = kept.pop(newest)
    assert drop(place, place.api, number, 170).raise_for_status().json()["id"] == first
    assert drop(place, place.member, number, 180).raise_for_status().json()["id"] != first
