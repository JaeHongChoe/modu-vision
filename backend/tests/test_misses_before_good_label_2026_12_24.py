"""The record of misses and the result page count the same misses, also for a model that was trained and evaluated before
a good label was chosen (R169)."""
import sqlite3
import threading
from contextlib import closing
from types import SimpleNamespace

import pytest

from backend.api.v2 import missed_evidence, store
from backend.tests.test_api_v2 import photos, server  # noqa: F401
from backend.tests.test_crosscheck_labelask_2026_12_22 import evaluate, freeze  # noqa: F401
from backend.tests.test_good_label_waiting_2026_12_24 import confirm, make_good, waits
from backend.tests.test_label_requests import ask, missed, one  # noqa: F401
from backend.tests.test_team_server import login, team  # noqa: F401


def database(project):
    return closing(sqlite3.connect(store.v2_dir(project) / "catalog.sqlite"))


def recorded(project, model="sorter"):
    """The photos in the stored record itself, not what a reader works out."""
    with database(project) as db:
        return [pid for pid, in db.execute(
            "SELECT photo FROM missed_defects WHERE model=? AND kind='missed' ORDER BY photo", (model,))]


def record_of(project, photo_id):
    state = store.read_state(project)
    return missed_evidence.load(project, state).of(photo_id, state["photos"].get(photo_id))


def relabel(client, base, photo_id, label):
    photo = one(client, base, photo_id)
    return client.patch(f"{base}/photos/{photo_id}", json=dict(label=label, revision=photo["revision"]))


@pytest.fixture
def sorted_first(missed):  # noqa: F811
    """No good label. A model of that time called one defective photo OK and one good photo NG, and its results are stored."""
    app, client, pid, base, project, photo = missed
    make_good(client, base, None).raise_for_status()
    freeze(project)  # an input without a good label
    of = {label: [p["id"] for p in photos(client, pid)["items"] if p["label"] == label and p["id"] != photo["id"]]
          for label in ("OK", "NG")}
    defect, good = of["NG"][0], of["OK"][0]
    row = lambda p, truth, prediction: dict(photo=dict(id=p), photoId=p, truth=truth, prediction=prediction)  # noqa: E731
    with store.transaction(project) as state:
        store.add_job(state, "sorter", "training", last_state="done",
                      manifestDigest=state["jobs"]["model"]["manifestDigest"],
                      frozenResults=dict(split="test", total=2, correct=0,
                                         mistakes=[row(defect, "NG", "OK"), row(good, "OK", "NG")]))
    assert recorded(project) == [] and record_of(project, defect) is None
    return SimpleNamespace(app=app, client=client, base=base, project=project, defect=defect, good=good, known=photo["id"])


def as_an_earlier_version_left_it(s, label="OK"):
    """The good label is chosen, the models are marked as read, and the mark does not say under which good label."""
    with database(s.project) as db, db:
        db.execute("UPDATE meta SET body=json_set(body,'$.normal_label',?)", (label,))
        db.execute("UPDATE missed_scans SET stamp=substr(stamp,1,instr(stamp,'|'))")


def test_the_record_and_the_refusals_know_the_misses_once_a_good_label_is_chosen(sorted_first):
    s = sorted_first
    make_good(s.client, s.base, "OK").raise_for_status()
    assert recorded(s.project) == [s.defect]
    assert record_of(s.project, s.defect).evaluated_label == "NG"
    assert relabel(s.client, s.base, s.defect, "OK").json()["code"] == "label_confirmation_required"
    waits(make_good(s.client, s.base, "NG"), 0, 2)


def test_every_model_is_read_again_when_the_good_label_changes(sorted_first):
    """What the page counts under today's good label is recorded, whichever class was good at the training."""
    s = sorted_first
    make_good(s.client, s.base, "OK").raise_for_status()
    freeze(s.project)
    with store.edit_job(s.project, "sorter") as entry:
        entry["manifestDigest"] = store.job_entry(s.project, "model")["manifestDigest"]  # trained with OK as good
    make_good(s.client, s.base, "NG", unsettledMisses=2).raise_for_status()
    assert recorded(s.project) == sorted([s.defect, s.good])
    # Without any good label nothing new is a miss, and what is recorded stays.
    make_good(s.client, s.base, None).raise_for_status()
    assert recorded(s.project) == sorted([s.defect, s.good])
    reply = make_good(s.client, s.base, "OK")
    assert (reply.status_code, reply.json()["details"]["unsettledMisses"]) == (409, 1)


def test_the_first_start_after_an_update_reads_them_after_the_start(sorted_first, monkeypatch):
    s = sorted_first
    as_an_earlier_version_left_it(s)
    assert recorded(s.project) == []
    calls, started = [], []
    found = missed_evidence._found
    monkeypatch.setattr(missed_evidence, "_found", lambda *a: calls.append(threading.current_thread().name) or found(*a))
    real = missed_evidence.start_reading
    monkeypatch.setattr(missed_evidence, "start_reading", started.append)
    with s.client as client:
        client.headers.update(login(client, "admin"))
        assert started and not calls, "the start read the evaluations itself"
        # Until the reading ends, no single person makes a defect good, and a save does not wait for it.
        for reply in (relabel(client, s.base, s.defect, "OK"), make_good(client, s.base, "NG", unsettledMisses=1)):
            assert (reply.status_code, reply.json()["code"]) == (409, "missed_defects_unread"), reply.text
        assert reply.json()["message"] == (
            "저장된 모델 평가에서 놓친 불량을 다시 확인하고 있습니다. 확인이 끝날 때까지 사진을 양품으로 바꿀 수 없습니다. "
            "잠시 뒤 다시 시도하십시오.")
        relabel(client, s.base, s.good, None).raise_for_status()
        relabel(client, s.base, s.good, "NG").raise_for_status()
        # The numbers of a stored evaluation, which a start asks for as well, need only what is recorded.
        assert missed_evidence.still_missed(s.project, "model", [s.known]) == {s.known}
        assert not calls and recorded(s.project) == []
        thread = real(started[0])
        thread.join(30)
        assert set(calls) == {"MissedDefects"}
        assert recorded(s.project) == [s.defect] and not missed_evidence.reading(s.project)
        assert relabel(client, s.base, s.defect, "OK").json()["code"] == "label_confirmation_required"
        assert make_good(client, s.base, "NG").json()["code"] == "good_label_waiting"
        # A second reading, a second start and an ordinary save find nothing new and read nothing.
        calls.clear()
        with database(s.project) as db:
            before = db.execute("SELECT * FROM missed_defects ORDER BY seq").fetchall()
        missed_evidence.refresh(s.project)
        missed_evidence.refresh_at_start(s.project)
        make_good(client, s.base, "OK").raise_for_status()
        with database(s.project) as db:
            assert db.execute("SELECT * FROM missed_defects ORDER BY seq").fetchall() == before
        assert not calls and not missed_evidence.reading(s.project)


def test_whoever_needs_the_record_before_that_reads_it(sorted_first):
    s = sorted_first
    as_an_earlier_version_left_it(s)
    assert record_of(s.project, s.defect).last["model"] == "sorter"
    assert recorded(s.project) == [s.defect]


def test_a_reading_that_fails_leaves_the_rest_to_the_next_reader(sorted_first, monkeypatch, caplog):
    s = sorted_first
    as_an_earlier_version_left_it(s)
    missed_evidence.refresh_at_start(s.project)
    assert missed_evidence.reading(s.project)
    with monkeypatch.context() as patch:
        patch.setattr(missed_evidence, "scan", lambda *a: 1 / 0)
        missed_evidence.start_reading(s.app.state.core if hasattr(s.app.state, "core") else s.app).join(30)
    assert not missed_evidence.reading(s.project) and "after the start" in caplog.text
    assert relabel(s.client, s.base, s.defect, "OK").json()["code"] == "label_confirmation_required"


def test_a_settled_miss_stays_settled(sorted_first):
    s = sorted_first
    make_good(s.client, s.base, "OK").raise_for_status()
    request, = ask(s.client, s.base, one(s.client, s.base, s.defect), dict(kind="label", label="OK")).json()["items"]
    confirm(s.client, s.base, request).raise_for_status()
    assert record_of(s.project, s.defect) is None
    rows = recorded(s.project)
    as_an_earlier_version_left_it(s)
    missed_evidence.refresh(s.project)
    assert recorded(s.project) == rows and record_of(s.project, s.defect) is None
    assert record_of(s.project, s.known), "the other one is still open"


def test_a_good_label_that_is_not_saved_is_not_recorded(sorted_first):
    """A reader inside a change sees the misses under the new good label. They are recorded with the change."""
    s = sorted_first
    state = dict(store.read_state(s.project), normal_label="NG")
    assert missed_evidence.load(s.project, state).of(s.good, state["photos"][s.good])
    assert recorded(s.project) == []
