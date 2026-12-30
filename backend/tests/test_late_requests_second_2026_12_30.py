"""The neighbours of the second reader's findings on late requests and on the meaning of label names (2026-12-30,
``docs/rebuild/late-requests-second-2026-12-30.md``)."""
from collections import Counter
from contextlib import closing
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
import unicodedata

from PIL import Image
import pytest

from backend.api.v2 import (classification_gate, designation, duplicate_labels, evaluation_jobs, input_answers, inspection_region,
                            label_names, missed_evidence, model_manifests, one_press, photo_pages, routes, store, verdict)
from backend.tests import test_crosscheck_joins_second_2026_12_29 as joins, test_earlier_good_name_by_a_photo_2026_12_26 as earlier
from backend.tests.label_save_sequences import Site, watch
from backend.tests.test_api_v2 import folder_drop, move_photos
from backend.tests.test_crosscheck_joins_second_2026_12_29 import GOOD, MODEL, _predict, _three_classes, site  # noqa: F401

NFC, NFD = "균열", unicodedata.normalize("NFD", "균열")
HELD = "label_added_after_training"


# ---------------------------------------------------------------- Q1: a class of the same letters is another class

@pytest.mark.parametrize("spatial", [False, True])
@pytest.mark.parametrize("one, other", [(NFC, NFD), (NFD, NFC), ("Crack", "crack"), ("crack", "CRACK")])
def test_a_class_of_the_same_letters_is_not_learned(one, other, spatial):
    state = dict(labels=[GOOD, one, other], photos={}, normal_label=GOOD, explicit_roles=True)

    def held(used, classes):
        return classification_gate.unlearned_defect(dict(state, photoLabels=used), classes, spatial=spatial)
    assert held([GOOD, one, other], [GOOD, one])
    assert held([GOOD, one, other], [GOOD, other])
    assert not held([GOOD, one], [GOOD, one])
    assert not held([GOOD, one, other], [GOOD, one, other])
    # The labels of an older project stand on its photos only.
    assert classification_gate.unlearned_defect(dict(state, labels=[], photoLabels=[GOOD, one, other]), [GOOD, one], spatial=spatial)


def test_a_learned_class_is_followed_by_its_history_and_its_only_spelling():
    state = dict(labels=[GOOD, "갈라짐"], photos={}, normal_label=GOOD, explicit_roles=True, photoLabels=[GOOD, "갈라짐"],
                 labelRenames=[[NFC, "갈라짐"]])
    for name in (NFC, NFD, "갈라짐"):
        assert not classification_gate.unlearned_defect(state, [GOOD, name])
    again = dict(state, labels=[GOOD, "갈라짐", NFD], photoLabels=[GOOD, "갈라짐", NFD])
    assert classification_gate.unlearned_defect(again, [GOOD, NFC])


@pytest.mark.parametrize("opened", [False, True], ids=["closed", "opened"])
def test_the_reason_is_told_with_the_release_closed_and_after_a_restart(site, monkeypatch, request, opened):  # noqa: F811
    if opened:
        request.getfixturevalue("opened_release")
    place = site(GOOD)
    with store.transaction(place.project) as state:
        state["labels"].append(NFD)
    _three_classes(place)
    assert designation.unlearned(place.project, place.state(), MODEL) is None
    pid, row = next((pid, row) for pid, row in place.state()["photos"].items() if row["label"] == NFC)
    place.api.patch(f"{place.base}/photos/{pid}", json=dict(revision=row["revision"], label=NFD)).raise_for_status()
    for _ in range(2):
        assert designation.unlearned(place.project, place.state(), MODEL) == HELD
        assert _predict(place, monkeypatch, place.picture()) == "REVIEW"
        place.restart()


def _hold(place, monkeypatch, state):
    """The state of the older case F8 (a learned photo gets the other spelling, which is in no list) or of Q1 (a new photo of
    a listed second label). Gives the photo."""
    _three_classes(place)
    assert _predict(place, monkeypatch, place.picture()) == "OK"
    pid = next(pid for pid, row in place.state()["photos"].items() if row["label"] == NFC)
    with store.transaction(place.project) as found:
        if state == "F8":
            found["photos"][pid].update(label=NFD, storageFolder=NFC)   # its file stays where it is
        else:
            data = place.picture()
            photo = dict(file="extra.png", name="extra.png", label=NFD, split=None, width=64, height=64, added_at=2000.,
                         revision=1, sha256=hashlib.sha256(data).hexdigest())
            path = store.photo_path(place.project, photo)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            pid = "p_" + "e" * 32
            found["labels"].append(NFD)
            found["photos"][pid] = photo
    assert designation.unlearned(place.project, place.state(), MODEL) == HELD
    assert _predict(place, monkeypatch, place.picture()) == "REVIEW"
    return pid


def _training(place):
    """What the real route of a training answers. Only the engine and the worker behind it are left out."""
    return place.api.post(place.base + "/training", json={})


@pytest.fixture
def no_engine(monkeypatch):
    from backend.api.v2 import duplicate_labels, task_availability, training_preparation
    monkeypatch.setattr(task_availability, "require_engine", lambda *_: None)
    monkeypatch.setattr(duplicate_labels, "require_none", lambda *_: None)
    monkeypatch.setattr(training_preparation, "worker", lambda project, jid, *_: training_preparation.update(
        project, jid, last_state="failed", stage="failed", error="멈춤", code="training_failed"))


@pytest.mark.usefixtures("opened_release", "no_engine")
@pytest.mark.parametrize("state", ["F8", "Q1"])
def test_moving_the_photos_to_the_learned_label_ends_the_hold(site, monkeypatch, state):  # noqa: F811
    place = site(GOOD)
    pid = _hold(place, monkeypatch, state)
    refused = _training(place)
    assert (refused.status_code, refused.json()["code"]) == (422, "ambiguous_label")
    move_photos(place.api, place.project["id"], [pid], NFC).raise_for_status()
    assert place.state()["photos"][pid]["label"] == NFC
    assert designation.unlearned(place.project, place.state(), MODEL) is None
    assert _predict(place, monkeypatch, place.picture()) == "OK"
    # The second spelling stays in the list without a photo: the refusal of a training says what to do with it.
    assert NFD in store.all_labels(place.state())
    refused = _training(place)
    assert (refused.status_code, refused.json()["code"]) == (422, "ambiguous_label")
    assert "사진이 없는 쪽을 삭제하십시오" in refused.json()["message"]
    place.api.delete(place.base + "/labels", params=dict(label=NFD)).raise_for_status()
    assert NFC in store.all_labels(place.state()) and NFD not in store.all_labels(place.state())
    assert _predict(place, monkeypatch, place.picture()) == "OK"
    assert _training(place).status_code == 202


@pytest.mark.usefixtures("opened_release", "no_engine")
@pytest.mark.parametrize("state", ["F8", "Q1"])
def test_renaming_one_and_training_again_ends_the_hold(site, monkeypatch, state):  # noqa: F811
    place = site(GOOD)
    pid = _hold(place, monkeypatch, state)
    # A label needs two photos for a training.
    second = next(key for key, row in place.state()["photos"].items() if row["label"] == NFC and key != pid)
    move_photos(place.api, place.project["id"], [second], NFD).raise_for_status()
    assert _training(place).json()["code"] == "ambiguous_label"
    place.rename(NFD, "갈라짐")
    assert designation.unlearned(place.project, place.state(), MODEL) == HELD
    assert _predict(place, monkeypatch, place.picture()) == "REVIEW"
    assert _training(place).status_code == 202
    for module in (earlier, joins):
        monkeypatch.setattr(module, "MODEL", "job_trained_again")
    with store.transaction(place.project) as found:   # the stand-in for the training evaluates every photo as a test photo
        for row in found["photos"].values():
            row["split"] = "test"
    _three_classes(place)
    assert designation.unlearned(place.project, place.state(), "job_trained_again") is None
    assert _predict(place, monkeypatch, place.picture()) == "OK"


@pytest.mark.parametrize("listed", [True, False], ids=["listed", "on-photos-only"])
def test_no_door_makes_a_second_spelling(site, listed):  # noqa: F811
    place = site(GOOD, listed=listed)
    _three_classes(place)
    before = set(store.all_labels(place.state()))
    one, two = [row["id"] for row in place.scratches()[:2]]
    revision = place.state()["photos"][one]["revision"]
    place.api.patch(f"{place.base}/photos/{one}", json=dict(revision=revision, label=NFD)).raise_for_status()
    move_photos(place.api, place.project["id"], [two], NFD).raise_for_status()
    made = place.api.post(place.base + "/labels", json=dict(name=NFD))
    assert (made.status_code, made.json()["code"]) == (409, "label_exists")
    for form in (dict(), dict(label=NFD)):
        files, data = folder_drop(labels=(NFD,), per_label=2, offset=len(form) * 20 + 100)
        place.api.post(place.base + "/imports", files=files, data=dict(data, **form)).raise_for_status()
    state = place.state()
    assert {state["photos"][one]["label"], state["photos"][two]["label"]} == {NFC}
    assert sum(row["label"] == NFC for row in state["photos"].values()) == 46
    assert set(store.all_labels(state)) == before and designation.unlearned(place.project, state, MODEL) is None


# ---------------------------------------------------------------- Q9: a kept count that is older than a correction

@pytest.fixture(params=["classification", "detection"])
def counted(request, tmp_path, monkeypatch):
    watch(monkeypatch, Counter())   # after every save everything is counted in full as well
    place = Site(tmp_path, request.param, 3)
    place.train()
    correct(place, "train")
    return place


def correct(place, split, pid=None):
    """One photo gets another label. Gives its id."""
    pid, row = next((key, row) for key, row in place.rows().items() if row.get("split") == split and pid in (None, key))
    if place.task == "classification":
        reply = place.api.patch(f"{place.base}/photos/{pid}", json=dict(
            label="NG" if row["label"] == "OK" else "OK", revision=row["revision"]))
    else:
        boxes = [] if row["boxes"] else [dict(id="new", cls="점", x=9, y=1, w=9, h=9)]
        reply = place.api.put(f"{place.base}/photos/{pid}/annotation", json=dict(
            boxes=boxes, reviewed=True, revision=row["revision"]))
    reply.raise_for_status()
    return pid


def answers(place):
    with photo_pages.connection(place.project) as db:
        return db.execute("SELECT name,body FROM photo_answers").fetchall()


def put_back(place, rows):
    with photo_pages.connection(place.project) as db:
        db.executemany("INSERT OR REPLACE INTO photo_answers VALUES(?,?)", rows)


def current(place):
    with photo_pages.connection(place.project) as db:
        return input_answers.kept(db)


@pytest.mark.parametrize("restarted", [False, True])
@pytest.mark.parametrize("which", ["base", "all"])
def test_answers_of_an_earlier_commit_are_counted_anew(counted, which, restarted):
    before = [row for row in answers(counted) if which == "all" or row[0] == input_answers.BASE]
    pid = correct(counted, "test")
    put_back(counted, before)
    if restarted:
        counted.restart(server=True)
    correct(counted, "train")   # ``watch`` compares with the full count
    correct(counted, "test", pid)
    assert current(counted)


def test_an_older_answer_beside_the_base_is_not_read(counted):
    """The edits since a training and the sums of the boxes are kept beside it."""
    counted.api.get(counted.base + "/models").raise_for_status()
    correct(counted, "train")
    before = [row for row in answers(counted) if row[0] != input_answers.BASE]
    assert before
    correct(counted, "test")
    put_back(counted, before)
    correct(counted, "train")


@pytest.mark.parametrize("lost", ["DELETE FROM photo_changes", "DELETE FROM photo_writes", "UPDATE photo_writes SET n=0"])
def test_a_change_that_is_not_written_down_is_found(counted, lost):
    """Another process changed a photo, and what the triggers wrote about it is gone."""
    pid = next(pid for pid, row in counted.rows().items() if row.get("split") == "test")
    with photo_pages.connection(counted.project) as db:
        db.execute("UPDATE photos SET body=json_set(body,'$.sha256','other'),digest='other' WHERE id=?", (pid,))
        db.execute(lost)
    assert not current(counted)
    correct(counted, "train")
    assert current(counted)


def test_answers_that_come_back_after_they_were_forgotten(counted):
    before = answers(counted)
    with photo_pages.connection(counted.project) as db:
        input_answers.forget(db)
    pid = next(pid for pid, row in counted.rows().items() if row.get("split") == "test")
    with photo_pages.connection(counted.project) as db:   # nothing is written down while there are no answers
        db.execute("UPDATE photos SET body=json_set(body,'$.sha256','other'),digest='other' WHERE id=?", (pid,))
    put_back(counted, before)
    assert not current(counted)
    correct(counted, "train")


def test_a_change_from_outside_is_followed_without_a_full_count(counted, monkeypatch):
    """What proves itself is still used: a save after a change of another process does not read every photo."""
    pid = next(pid for pid, row in counted.rows().items() if row.get("split") == "test")
    with photo_pages.connection(counted.project) as db:
        for name in ("one", "two"):
            db.execute("UPDATE photos SET body=json_set(body,'$.sha256',?),digest=? WHERE id=?", (name, name, pid))
    assert current(counted)
    monkeypatch.setattr(input_answers._Answers, "everything", None)
    correct(counted, "train")


def test_the_catalogue_of_the_version_before_is_counted_anew(counted):
    """Its answers name no commit and its triggers count nothing."""
    with photo_pages.connection(counted.project) as db:
        for name in ("photo_added_counted", "photo_removed_counted", "photo_changed_counted"):
            db.execute(f"DROP TRIGGER {name}")
        db.execute("DROP TABLE photo_writes")
        body = input_answers._load(db, input_answers.BASE)
        del body["commit"]
        input_answers._store(db, input_answers.BASE, body)
    counted.restart(server=True)
    assert not current(counted)
    correct(counted, "test")
    assert current(counted)


def test_an_old_row_that_is_not_the_old_one_is_found(counted):
    """The number of the writes is right, only what the photo was before is wrong (Q41)."""
    pid = next(pid for pid, row in counted.rows().items() if row.get("split") == "test")
    with photo_pages.connection(counted.project) as db:
        db.execute("UPDATE photos SET body=json_set(body,'$.sha256','other'),digest='other' WHERE id=?", (pid,))
        db.execute("UPDATE photo_changes SET body=(SELECT body FROM photos WHERE id=?1) WHERE id=?1", (pid,))
        assert input_answers._current(db, input_answers.BASE) is not None   # the count alone sees nothing
    assert not current(counted)
    correct(counted, "train")
    assert current(counted)


def test_evidence_in_the_settings_that_is_not_the_one_of_the_last_save_is_found_anew(counted):
    from backend.api.v2 import evidence_units
    with photo_pages.connection(counted.project) as db:
        meta = json.loads(db.execute("SELECT body FROM meta").fetchone()[0])
        assert meta[evidence_units.KEY]
        for answer in meta[evidence_units.KEY].values():
            answer["another"] = 1
        db.execute("UPDATE meta SET body=?", (json.dumps(meta),))
    assert current(counted)
    correct(counted, "train")   # ``watch`` compares with the full count
    with photo_pages.connection(counted.project) as db:
        meta = json.loads(db.execute("SELECT body FROM meta").fetchone()[0])
    assert all("another" not in answer for answer in meta[evidence_units.KEY].values())


def test_photos_are_compared_by_their_content_and_changes_can_be_put_back(counted):
    with photo_pages.connection(counted.project) as db:
        then, now = input_answers._photos_digests(db)
        assert then == now == input_answers._load(db, input_answers.BASE)["photos"]
        one, two, three = [pid for pid, in db.execute("SELECT id FROM photos LIMIT 3")]
        db.execute("UPDATE photos SET split='other' WHERE id=?", (one,))
        db.execute("CREATE TEMP TABLE away AS SELECT * FROM photos WHERE id IN (?,?)", (two, three))
        db.execute("DELETE FROM photos WHERE id IN (?,?)", (two, three))
        db.execute("INSERT INTO photos SELECT * FROM away WHERE id=?", (two,))
        db.execute("UPDATE photos SET body=json_set(body,'$.name','other') WHERE id=?", (two,))
        after = input_answers._photos_digests(db)
        assert after[0] == then and after[1] != now


def test_an_answer_beside_the_base_is_for_the_photos_of_the_base(counted):
    with photo_pages.connection(counted.project) as db:
        input_answers._keep(db, input_answers.SUMS, dict(sums={}))
        assert input_answers._current(db, input_answers.SUMS) is not None
        input_answers._keep(db, input_answers.SUMS, dict(sums={}, photos="0" * 64))
        assert input_answers._current(db, input_answers.SUMS) is None


def test_the_record_of_misses_is_compared_by_its_content(counted):
    """Rows are only added to it. Another record of the same length is another record."""
    row = "INSERT INTO missed_defects(kind,sha256,pixels,photo,model,source,truth,at,body) VALUES('missed',?,'',?,'m','s','t',1,'{}')"
    with photo_pages.connection(counted.project) as db:
        missed_evidence._create(db)
        nothing = input_answers._misses(db, input_answers.NO_MISSES)
        assert nothing == (input_answers.NO_MISSES, True)
        db.execute(row, ("a", "p1"))
        first, grown = input_answers._misses(db, input_answers.NO_MISSES)
        assert grown and first != input_answers.NO_MISSES
        db.execute(row, ("b", "p2"))
        assert input_answers._misses(db, first)[1]
        db.execute("DROP TRIGGER missed_defects_update")
        db.execute("UPDATE missed_defects SET sha256='c' WHERE photo='p1'")
        assert not input_answers._misses(db, first)[1]
        db.rollback()


@pytest.mark.usefixtures("opened_release")
def test_a_corrected_photo_holds_after_a_restart_too(site, monkeypatch):  # noqa: F811
    """All kept answers from before the correction are put back, not the base alone."""
    place = site(GOOD)
    _three_classes(place)
    assert _predict(place, monkeypatch, place.picture()) == "OK"
    before = answers(place)
    pid, row = next((pid, row) for pid, row in place.state()["photos"].items() if row["label"] == GOOD)
    place.api.patch(f"{place.base}/photos/{pid}", json=dict(revision=row["revision"], label=NFC)).raise_for_status()
    put_back(place, before)
    place.restart()
    other = place.scratches()[0]["id"]
    with store.transaction(place.project, few=True) as state:
        state["photos"][other]["revision"] += 1
    state = place.state()
    assert state["evaluationInputs"][state["jobs"][MODEL]["manifestDigest"]] == dict(change="labels", photos=1)
    assert model_manifests.input_change(state, state["jobs"][MODEL])
    assert _predict(place, monkeypatch, place.picture()) == "REVIEW"


# ---------------------------------------------------------------- Q2, Q3: one answer to "is this the good label"

NEAR = unicodedata.normalize("NFD", GOOD[0]) + GOOD[1]   # a third spelling of the good label
OTHER_GOOD = unicodedata.normalize("NFD", GOOD)


@pytest.mark.parametrize("name, state, good", [
    (OTHER_GOOD, dict(), True),
    (NEAR, dict(), True),
    (GOOD, dict(labels=[GOOD, OTHER_GOOD, NFC]), True),
    (OTHER_GOOD, dict(labels=[GOOD, OTHER_GOOD, NFC]), False),
    (NEAR, dict(labels=[GOOD, OTHER_GOOD, NFC]), False),         # nobody can tell which of the two it is
    (OTHER_GOOD, dict(labelRenames=[[OTHER_GOOD, None]]), False),  # it was another label's
    (NEAR, dict(labelRenames=[[OTHER_GOOD, NFC]]), False),
    (NEAR, dict(namesOfOthers=[OTHER_GOOD]), False),             # a frozen policy keeps no log
    ("정 상", dict(), False),
    (OTHER_GOOD, dict(normal_label=None), False),
])
def test_the_verdict_and_the_evaluation_give_one_answer(name, state, good):
    state = dict(dict(labels=[GOOD, NFC], photos={}, normal_label=GOOD, explicit_roles=True), **state)
    assert verdict.project_normal_classes([name, NFC], state) == ({name} if good else set())
    assert inspection_region.evaluation_answers("classification", state).called_good(name) is good
    assert label_names.is_good(state, name) is good


def test_two_spellings_among_the_classes_of_a_model_pass_nothing():
    state = dict(labels=[GOOD, NFC], photos={}, normal_label=GOOD, explicit_roles=True)
    normal = verdict.project_normal_classes([GOOD, OTHER_GOOD, NFC], state)
    assert normal == {GOOD, OTHER_GOOD} and not verdict.one_good_class(state, normal)


@pytest.mark.parametrize("good, other", [("Good", "good"), ("good", "Good"), (GOOD, OTHER_GOOD)])
def test_the_destination_is_the_label_and_not_its_twin(good, other):
    from backend.assistant import photo_edits
    state = dict(labels=[good, other], photos={}, normal_label=good, explicit_roles=True)
    for name, said in ((good, True), (other, False)):
        routes.check_destination(state, name, said)
        with pytest.raises(routes.ApiV2Error) as refused:
            routes.check_destination(state, name, not said)
        assert refused.value.code == "label_role_changed"
        bound = photo_edits.bind_destination(dict(label=name, expectedNormal="?"), dict(normalLabel=good), [good, other])
        assert bound["expectedNormal"] is said
    routes.check_import_roles(state, [good, other], good)
    for seen in (other, ""):   # the good role went to the other label, or was given, since the person looked
        with pytest.raises(routes.ApiV2Error):
            routes.check_import_roles(state, [good, other], seen)
    routes.check_import_roles(dict(state, normal_label=None), [good, other], "")


def test_photos_move_to_the_twin_of_the_good_label(site):  # noqa: F811
    place = site("Good")
    with store.transaction(place.project) as state:
        state["labels"].append("good")
    row = place.scratches()[0]
    pid, url = row["id"], f"{place.base}/photos/{row['id']}"
    for label, wrong in (("good", True), ("Good", False)):
        revision = place.state()["photos"][pid]["revision"]
        refused = place.api.patch(url, json=dict(label=label, revision=revision, expectedNormal=wrong))
        assert (refused.status_code, refused.json()["code"]) == (409, "label_role_changed")
        place.api.patch(url, json=dict(label=label, revision=revision, expectedNormal=not wrong)).raise_for_status()
        assert place.state()["photos"][pid]["label"] == label


# ---------------------------------------------------------------- Q4: a deletion whose record was lost

PROJECTS = "/api/v2/projects"
CREATE = dict(headers={"Idempotency-Key": "late"}, json=dict(name="늦은 요청"))


def _made(root):
    from backend.tests.test_one_press_one_thing_2026_12_29 import client
    api = client(root)
    return api, api.post(PROJECTS, **CREATE).raise_for_status().json()["id"]


def _without_receipt(root):
    """As a server of the version before left it."""
    with closing(sqlite3.connect(root / ".context.sqlite3")) as db, db:
        assert db.execute("DELETE FROM deleted_requests").rowcount == 1


@pytest.mark.parametrize("line", ["cut", "no request", "whole", "of another"])
def test_the_line_of_a_deletion_by_the_version_before(tmp_path, line):
    from backend.api.v2 import project_removal
    from backend.tests.test_one_press_one_thing_2026_12_29 import client
    root = tmp_path / "projects"
    api, pid = _made(root)
    api.delete(f"{PROJECTS}/{pid}").raise_for_status()
    _without_receipt(root)
    record = root / project_removal.RECORD
    row = json.loads(record.read_text(encoding="utf-8"))
    number = row["request"]
    if line == "cut":
        record.write_bytes(record.read_bytes()[:-(len(number) + 5)])
    elif line == "no request":
        record.write_text(json.dumps({k: v for k, v in row.items() if k != "request"}) + "\n", encoding="utf-8")
    elif line == "of another":   # a project with the same first letters, made by another request
        record.write_text(json.dumps(dict(row, request=number[:8] + "0" * 56)) + "\n", encoding="utf-8")
    again = client(root).post(PROJECTS, **CREATE)
    assert again.status_code == (201 if line == "of another" else 410)


def test_a_deletion_that_cannot_be_recorded_is_not_begun(tmp_path, monkeypatch):
    from backend.contracts.context import ContextRegistry
    root = tmp_path / "projects"
    api, pid = _made(root)

    def full(*_):
        raise sqlite3.OperationalError("database or disk is full")
    with monkeypatch.context() as patch:
        patch.setattr(ContextRegistry, "request_deleted", full)
        refused = api.delete(f"{PROJECTS}/{pid}")
    assert (refused.status_code, refused.json()["code"]) == (503, "storage_unavailable")
    again = api.post(PROJECTS, **CREATE)
    assert again.status_code == 201 and again.json()["id"] == pid and again.json()["idempotentReplay"]


def test_a_deletion_that_stopped_after_its_receipt_leaves_the_project(tmp_path, monkeypatch):
    from backend.tests.test_one_press_one_thing_2026_12_29 import client
    root = tmp_path / "projects"
    api, pid = _made(root)
    with monkeypatch.context() as patch, pytest.raises(OSError):
        patch.setattr(routes.os, "replace", lambda *_: (_ for _ in ()).throw(OSError("stopped")))
        api.delete(f"{PROJECTS}/{pid}")
    again = client(root).post(PROJECTS, **CREATE)
    assert again.status_code == 201 and again.json()["id"] == pid


def test_the_deleted_project_of_one_person_is_not_the_request_of_another(tmp_path):
    from backend.tests.test_one_press_one_thing_2026_12_29 import client
    root = tmp_path / "projects"
    api = client(root)
    mine, other = (dict(CREATE, headers={**CREATE["headers"], "test-actor": who}) for who in ("one", "two"))
    pid = api.post(PROJECTS, **mine).raise_for_status().json()["id"]
    api.delete(f"{PROJECTS}/{pid}", headers={"test-actor": "one"}).raise_for_status()
    assert api.post(PROJECTS, **mine).status_code == 410
    assert api.post(PROJECTS, **other).raise_for_status().json()["id"] != pid


# ---------------------------------------------------------------- Q5, Q6: a reference photo of the defect book

@pytest.fixture
def catalogue(tmp_path):
    return Site(tmp_path / "data", "classification", 3)


def _reference(place, name, api=None, pid=None):
    pid = pid or next(pid for pid, row in place.rows().items() if row["label"] == "NG")
    return (api or place.api).post(place.base + "/defect-book/classes/references", params=dict(cls=name),
                                   headers={"Idempotency-Key": "late"}, json=dict(photoId=pid, kind="defect", caption="기준"))


def _pictures(answer):
    return sum(len(row["references"]) for row in [*answer["classes"], *answer["orphans"]])


def test_a_reference_answers_when_its_photo_or_its_class_is_gone(catalogue):
    place = catalogue
    pid = next(pid for pid, row in place.rows().items() if row["label"] == "NG")
    assert _pictures(_reference(place, "NG", pid=pid).raise_for_status().json()) == 1
    place.api.post(place.base + "/photos/exclude", json=dict(ids=[pid])).raise_for_status()
    place.restart(server=True)
    again = _reference(place, "NG", pid=pid).raise_for_status().json()
    assert again["idempotentReplay"] and _pictures(again) == 1
    with store.transaction(place.project) as state:   # the class goes, its definition stays
        state["labels"] = [name for name in state["labels"] if name != "NG"]
        for row in state["photos"].values():
            if row["label"] == "NG":
                row["label"] = None
    again = _reference(place, "NG", pid=pid).raise_for_status().json()
    assert again["idempotentReplay"] and _pictures(again) == 1


def test_a_deleted_reference_stays_deleted_and_belongs_to_one_person(catalogue):
    place = catalogue
    pid = next(pid for pid, row in place.rows().items() if row["label"] == "NG")
    first = _reference(place, "NG", pid=pid).raise_for_status().json()
    ref = next(item["id"] for row in first["classes"] for item in row["references"])
    place.api.delete(f"{place.base}/defect-book/references/{ref}").raise_for_status()
    place.api.post(place.base + "/photos/exclude", json=dict(ids=[pid])).raise_for_status()
    for name in ("NG", "점"):
        refused = _reference(place, name, pid=pid)
        assert (refused.status_code, refused.json()["code"]) == (410, "request_item_deleted")
    assert _pictures(_reference(place, "점", place.member).raise_for_status().json()) == 1


# ---------------------------------------------------------------- Q7, Q8: the number of an import

def _drop(place, api, offset, number="late"):
    files, data = folder_drop(per_label=1, offset=offset)
    return api.post(place.base + "/imports", files=files, data=data, headers={"Idempotency-Key": number})


def _bare(place, number="late"):
    """The last import as the version before kept it: without the person."""
    with store.transaction(place.project) as state:
        keys = state["import_keys"]
        keys[number] = keys.pop(max(keys, key=lambda key: keys[key]["at"]))


def test_a_bare_import_number_answers_its_sender_by_excluded_photos_too(catalogue):
    place = catalogue
    before = set(place.rows())
    first = _drop(place, place.api, 170).raise_for_status().json()["id"]
    _bare(place)
    ids = sorted(set(place.rows()) - before)
    place.api.post(place.base + "/photos/exclude", json=dict(ids=ids)).raise_for_status()
    place.restart(server=True)
    again = _drop(place, place.api, 170).raise_for_status().json()
    assert again["id"] == first and again["idempotentReplay"] and not set(place.rows()) & set(ids)
    assert _drop(place, place.member, 170).raise_for_status().json()["id"] != first


def test_a_bare_import_number_whose_sender_is_unknown_is_refused(catalogue):
    place = catalogue
    before = set(place.rows())
    first = _drop(place, place.api, 170).raise_for_status().json()["id"]
    _bare(place)
    with store.transaction(place.project) as state:
        for pid in state["photos"].keys() - before:
            state["photos"][pid].pop("addedById")
    count = len(place.rows())
    for api in (place.api, place.member):
        refused = _drop(place, api, 170)
        assert (refused.status_code, refused.json()["code"]) == (409, "import_sender_unknown")
        assert "확인할 수 없어" in refused.json()["message"]
    assert len(place.rows()) == count
    assert _drop(place, place.member, 190).raise_for_status().json()["id"] != first   # other photos are another request


@pytest.mark.parametrize("bare", [False, True], ids=["of a person", "of the version before"])
def test_an_import_number_is_never_forgotten(catalogue, monkeypatch, bare):
    place = catalogue
    monkeypatch.setattr(routes, "IDEMPOTENCY_KEPT", 2)
    first = _drop(place, place.api, 170).raise_for_status().json()["id"]
    if bare:
        _bare(place)
    for n in range(3):
        _drop(place, place.member, 180 + 10 * n, f"next{n}").raise_for_status()
    assert len(place.meta()["import_keys"]) == 2
    place.restart(server=True)
    count = len(place.rows())
    again = _drop(place, place.api, 170).raise_for_status().json()
    assert again["id"] == first and again["idempotentReplay"] and len(place.rows()) == count
    refused = _drop(place, place.api, 240)
    if bare:   # other photos under a number without a person are another request
        assert refused.raise_for_status().json()["id"] != first
    else:
        assert (refused.status_code, refused.json()["code"]) == (409, "idempotency_conflict")
    from backend import upgrade_changes
    assert "import_receipts" in upgrade_changes.LEFT[upgrade_changes.CATALOG]


# ---------------------------------------------------------------- Q10, Q11, Q12: the receipt of an evaluation

@pytest.fixture
def asked(catalogue, monkeypatch):
    """A place, its model and a request of this number (another person's with ``who``)."""
    monkeypatch.setattr(routes, "_project", lambda *_: catalogue.project)

    def request(who=None):
        actor = dict(team_actor=dict(id=who, username=who)) if who else {}
        return SimpleNamespace(headers={"idempotency-key": "same"}, state=SimpleNamespace(**actor))
    return catalogue, next(iter(store.read_state(catalogue.project)["jobs"])), request


def _deleted(place, mid):
    with store.edit_job(place.project, mid) as job:
        job["deletedAt"] = "2026-12-30T00:00:00Z"


@pytest.mark.parametrize("saved", ["done", "failed", "none"])
def test_a_comparison_with_a_deleted_model_is_gone(asked, saved):
    place, mid, request = asked
    calls = []

    def compare(who=None):
        def begin(receipt):
            calls.append(receipt)
            if saved != "none":
                evaluation_jobs._write(place.project, dict(
                    id="eval_" + receipt[0][:32], projectId=place.id, inputDigest=receipt[1], kind="comparison", state=saved,
                    stage=saved, **(dict(result=dict(best=mid)) if saved == "done" else {})))
            return dict(best=mid)
        return evaluation_jobs.comparison(request(who), place.project, "compare", [mid], begin, models=[mid])
    compare()
    if saved == "done":
        assert compare() == dict(best=mid, idempotentReplay=True)
    _deleted(place, mid)
    if saved == "none":   # no answer was kept: the comparison itself refuses a deleted model
        compare()
        assert len(calls) == 2
        return
    with pytest.raises(routes.ApiV2Error) as gone:
        compare()
    assert (gone.value.status, gone.value.code) == (410, "request_item_deleted") and len(calls) == 1
    compare("another")   # another person asks for the first time
    assert len(calls) == 2


def test_a_committed_evaluation_of_a_deleted_model_is_gone(asked, monkeypatch):
    place, mid, request = asked
    number = one_press.digest([one_press.number(request(), "reevaluation"), evaluation_jobs.asked_now(place.project)])
    report = dict(id="e1", modelId=mid, requestDigest=number, inputDigest=one_press.digest([mid, None]))
    monkeypatch.setattr(routes.stored_results, "row", lambda project, model: dict(store.job_entry(project, model), evaluations=[report]))
    assert routes.reevaluate(place.id, mid, request(), None)["idempotentReplay"]
    _deleted(place, mid)
    with pytest.raises(routes.ApiV2Error) as gone:
        routes.reevaluate(place.id, mid, request(), None)
    assert (gone.value.status, gone.value.code) == (410, "request_item_deleted")


def test_one_revision_of_unseen_photos_is_one_question(asked, monkeypatch):
    from backend.api.v2 import unseen_comparison as unseen
    place, _, request = asked
    begun = []

    def start(_, project, body, receipt):
        begun.append(body.revision[0])
        return evaluation_jobs.run(project, "comparison", lambda: dict(revision=body.revision), receipt=receipt)
    monkeypatch.setattr(unseen, "_begin_comparison", start)

    def ask(revision, models=("one", "two")):
        return unseen.compare_unseen(place.id, request(), unseen.UnseenRequest(models=list(models), revision=revision * 64))
    ask("a"), ask("b")
    assert ask("a")["idempotentReplay"] and begun == ["a", "b"]
    with pytest.raises(routes.ApiV2Error) as refused:
        ask("a", ("one", "three"))
    assert refused.value.code == "idempotency_conflict"


@pytest.mark.parametrize("ended", ["error", "restart", "running"])
def test_the_repetition_tells_how_the_job_ended(asked, monkeypatch, ended):
    place, _, _ = asked
    number, more = "a" * 64, dict(code="photo_integrity", error="사진이 바뀌었습니다.") if ended == "error" else {}
    state = "failed" if ended == "error" else "running"
    evaluation_jobs._write(place.project, dict(id="eval_" + number[:32], projectId=place.id, inputDigest="f",
                                               kind="comparison", state=state, stage=state if more else "waiting", **more))
    if ended == "restart":
        monkeypatch.setattr(evaluation_jobs, "_instance", "another")
    told = json.loads(evaluation_jobs.previous(place.project, number, "f").body)
    evaluation_jobs.EvaluationPending.model_validate(told)
    if ended == "running":
        assert (told["state"], told["stage"]) == ("running", "waiting") and "error" not in told
    else:
        assert (told["state"], told["stage"]) == ("failed", "failed")
        assert told["code"] == (more.get("code") or "evaluation_failed")
        assert told["error"] == (more.get("error") or "서버가 다시 시작되었습니다.")


# ---------------------------------------------------------------- Q16, Q17: which test files a job runs

def _tests(root, **files):
    folder = root / "backend/tests"
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (folder / f"{name}.py").write_text(text, encoding="utf-8")


def test_both_forms_of_a_test_file_are_found_once_and_chosen_by_the_name_of_the_module(tmp_path):
    from scripts.ci import related_checks as related, suite
    _tests(tmp_path, test_one="", two_test="", test_three_test="", helper="")
    lines = tmp_path / "integrations/tests"
    lines.mkdir(parents=True)
    (lines / "gateway_test.py").write_text("")
    names = [f"backend/tests/{name}.py" for name in ("test_one", "test_three_test", "two_test")]
    assert suite.discover("backend", tmp_path) == names
    assert related.select_pytest(["backend/api/two.py"], tmp_path) == names[2:]
    assert related.select_pytest(["backend/api/one.py"], tmp_path) == names[:1]
    assert related.select_line(["integrations/gateway/x.py"], tmp_path) == ["integrations/tests/gateway_test.py"]


SKIP = "@pytest.mark.skipif(not {}, reason='')\ndef test_it(): pass\n"


@pytest.mark.parametrize("source, chosen", [
    ("import backend.tests.support\n" + SKIP.format("backend.tests.support.ENGINE"), True),
    ("import backend.tests.support as s\n@s.NEEDED\ndef test_it(): pass\n", True),
    ("from . import support\n" + SKIP.format("support.ENGINE"), True),
    ("from .support import ENGINE as E\n" + SKIP.format("E"), True),
    ("from backend import tests\n" + SKIP.format("tests.support.ENGINE"), True),
    ("from backend.tests.support import *\n" + SKIP.format("ENGINE"), True),
    ("from backend.tests.support import *\ndef test_it(trained): pass\n", True),
    ("pytest_plugins = ['backend.tests.support']\ndef test_it(trained): pass\n", True),
    ("from backend.tests.again import support\n" + SKIP.format("support.ENGINE"), True),
    ("from backend.tests.support import ENGINE\nif not ENGINE:\n    pytest.skip('', allow_module_level=True)\n", True),
    ("try:\n    from backend.tests.support import ENGINE\n    HERE = bool(ENGINE)\nexcept ImportError:\n    HERE = False\n"
     + SKIP.format("HERE"), True),
    ("from pytest import mark\nfrom backend.tests.support import ENGINE\n@mark.skipif(not ENGINE, reason='')\ndef test_it(): pass\n", True),
    ("import backend.tests.support as s\ndef test_it(): s.helper(s.ENGINE)\n", False),
    ("pytest_plugins = ['backend.tests.support']\ndef test_it(): pass\n", False),
])
def test_the_word_for_an_engine_is_followed_through_every_form_of_import(tmp_path, source, chosen):
    from scripts.ci import suite
    _tests(tmp_path, again="from backend.tests import support\n", test_sample="import pytest\n" + source, support=(
        "import os\nimport pytest\nENGINE = os.getenv('MODU_" + "GETITUNE_PYTHON')\nNEEDED = pytest.mark.skipif(not ENGINE, reason='')\n"
        "@pytest.fixture\ndef trained():\n    if not ENGINE:\n        pytest.skip('')\ndef helper(value): pass\n"))
    assert ("backend/tests/test_sample.py" in suite.discover("engine", tmp_path)) is chosen


ENGINE_FIXTURE = ("import os\nimport pytest\n@pytest.fixture{}\ndef train():\n"
                  "    if not os.getenv('MODU_" + "GETITUNE_PYTHON'):\n        pytest.skip('')\n")


FOLLOWED = [
    ("", "def test_it(train): pass\n", True),
    ("", "import pytest\n@pytest.mark.usefixtures('train')\ndef test_it(): pass\n", True),
    ("", "def test_it(request): request.getfixturevalue('train')\n", True),
    ("(autouse=True)", "def test_it(): pass\n", True),
    ("(name='engine')", "def test_it(engine): pass\n", True),
    ("", "import pytest\n@pytest.fixture\ndef model(train): pass\ndef test_it(model): pass\n", True),
    ("", "def test_it(): pass\n", False),
    ("(autouse=False)", "def test_it(): pass\n", False),
    ("", "import pytest\n@pytest.fixture\ndef train(): pass\ndef test_it(train): pass\n", False),
]


# Through another fixture one way of writing it is enough. The others are not made, so that none is skipped.
@pytest.mark.parametrize("place, fixture, source, chosen", [
    (place, *case) for place in ("beside", "above", "imported", "all-of-it", "through-another") for case in FOLLOWED
    if place != "through-another" or not case[0] and "def model" not in case[1] and "def train" not in case[1]])
def test_a_fixture_of_a_conftest_is_followed(tmp_path, place, fixture, source, chosen):
    from scripts.ci import suite
    text = ENGINE_FIXTURE.format(fixture)
    if place in ("imported", "all-of-it"):
        _tests(tmp_path, support=text, conftest=f"from .support import {'train' if place == 'imported' else '*'}\n")
    elif place == "through-another":
        _tests(tmp_path, conftest=text.replace("def train", "def engine") + "@pytest.fixture\ndef train(engine): pass\n")
    else:
        _tests(tmp_path, conftest=text)
    folder = tmp_path / "backend/tests" / ("group" if place == "above" else "")
    folder.mkdir(exist_ok=True)
    (folder / "test_sample.py").write_text(source)
    path = (folder / "test_sample.py").relative_to(tmp_path).as_posix()
    assert (path in suite.discover("engine", tmp_path)) is chosen


@pytest.mark.parametrize("conftest", [
    "def engine(): needs()\nstarted = pytest.fixture(autouse=True)(engine)\n",
    "def pytest_runtest_setup(item): needs()\n",
    "@pytest.fixture(autouse=True)\ndef started(train): pass\n",
    "from .support import other\n@pytest.fixture(autouse=True)\ndef started(engine): pass\n",
])
def test_what_runs_for_every_test_is_followed(tmp_path, conftest):
    """Q50."""
    from scripts.ci import suite
    _tests(tmp_path, support=ENGINE_FIXTURE.format("") + "def needs():\n    if not os.getenv('MODU_" + "GETITUNE_PYTHON'): pytest.skip('')\n"
           "@pytest.fixture(name='engine')\ndef other(train): pass\n", conftest="import pytest\nfrom .support import needs, train\n" + conftest, test_sample="def test_it(): pass\n")
    assert suite.discover("engine", tmp_path) == ["backend/tests/test_sample.py"]


@pytest.mark.parametrize("changed, source, chosen", [
    ("backend/tests/helper.py", "from .. import helper\n", True),
    ("backend/tests/helper.py", "from ..helper import (\n    VALUE,\n)\n", True),
    ("backend/tests/group/near.py", "def test_it():\n    from . import near\n", True),
    ("backend/tests/group/__init__.py", "from . import VALUE\n", True),
    ("backend/tests/helper.py", "from . import near\n", False),
    ("backend/tests/helper.py", "from .helper import VALUE\n", False),   # the one in its own folder
])
def test_a_relative_import_selects_the_file(tmp_path, changed, source, chosen):
    from scripts.ci import related_checks as related
    _tests(tmp_path, helper="", test_user="from . import helper\n")
    folder = tmp_path / "backend/tests/group"
    folder.mkdir()
    for name, text in {"near.py": "", "__init__.py": "", "sample_test.py": source}.items():
        (folder / name).write_text(text)
    user = ["backend/tests/test_user.py"] * (changed == "backend/tests/helper.py")
    assert related.select_pytest([changed], tmp_path) == ["backend/tests/group/sample_test.py"] * chosen + user


def _chosen(root, *changed):
    from scripts.ci import related_checks as related
    return [Path(path).stem.removeprefix("test_") for path in related.select_pytest([*changed], root)]


def test_a_change_selects_whoever_loads_it_by_any_number_of_steps(tmp_path):
    """Q51."""
    _tests(tmp_path, base="", support="from .base import *\n", named="", test_far="from .support import x\n", test_other="",
           test_plugin="pytest_plugins = ['backend.tests.named']\n")
    group = tmp_path / "backend/tests/group"
    group.mkdir()
    for name, text in {"__init__": "", "shared": "", "conftest": "from .shared import size\n", "test_in": ""}.items():
        (group / f"{name}.py").write_text(text)
    assert _chosen(tmp_path, "backend/tests/base.py") == ["far"]
    assert _chosen(tmp_path, "backend/tests/named.py") == ["plugin"]
    for name in ("__init__", "shared", "conftest"):
        assert _chosen(tmp_path, f"backend/tests/group/{name}.py") == ["in"], name


def test_a_change_without_a_place_selects_every_test(tmp_path, capsys):
    """Q51."""
    _tests(tmp_path, alone="", test_one="", test_two="")
    (tmp_path / "backend/tests/values.json").write_text("{}")
    every = ["one", "two"]
    for path in ("backend/tests/alone.py", "backend/tests/values.json", "backend/api/nobody_knows.py", "scripts/nobody_knows.sh"):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).touch()
        assert _chosen(tmp_path, path) == every, path
        assert path in capsys.readouterr().err
    assert _chosen(tmp_path, "backend/tests/deleted_helper.py") == every, "whoever used it may be broken"
    assert _chosen(tmp_path, "backend/api/one.py") == ["one"]
    for path in ("backend/tests/test_deleted.py", "docs/a.md", "web/src/a.ts", "backend/README.md"):
        assert _chosen(tmp_path, path) == [], path


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the script needs setsid")
@pytest.mark.parametrize("empty", [False, True])
def test_the_whole_run_on_a_server_takes_the_files_of_the_hosted_run(tmp_path, empty):
    root, called = tmp_path / "tree", tmp_path / "called"
    for name in ("scripts/rebuild/run_backend_tests.sh", "scripts/ci/related_checks.py"):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(Path(__file__).parents[2] / name, root / name)
    names = [] if empty else ["group/test_far.py", "one_test.py", "test_two.py", "test_three_test.py"]
    (root / "backend/tests/group").mkdir(parents=True)
    for name in names:
        (root / "backend/tests" / name).touch()
    python = tmp_path / "python"
    python.write_text(f'#!/bin/sh\n[ "$1" = -c ] && exec "{sys.executable}" "$@"\nprintf "%s\\n" "$@" "a part" >> "{called}"\nexit 1\n')
    python.chmod(0o755)
    env = {name: value for name, value in os.environ.items() if name not in ("MV_TEST_NO_FSYNC", "MV_TEST_ONE_API_DESCRIPTION")}
    done = subprocess.run(["bash", "scripts/rebuild/run_backend_tests.sh"], cwd=root, capture_output=True, text=True, timeout=60,
                          env=dict(env, TMPDIR=str(tmp_path), VISION_AI_PYTHON=str(python)))
    assert done.returncode == 1
    lines = called.read_text().splitlines() if called.exists() else []
    run = [line for line in lines if line.startswith("backend/tests/")]
    assert lines.count("-m") == len(names), "a part without a file would run what pytest finds by itself"
    assert sorted(run) == sorted(f"backend/tests/{name}" for name in names)
    assert ("no test file found" in done.stderr) is empty


# ---------------------------------------------------------------- Q52: the first start after an update

def _unhashed(root, task="classification", count=301, checked=True, twice=()):
    """A project of an earlier version. ``twice``: pairs of positions with the same picture under two file hashes."""
    place = Site(root, task, 3, count=count)
    with store.transaction(place.project) as state:
        photos = list(state["photos"].values())
        for number, photo in enumerate(photos):
            _write(place, photo, Image.new("RGB", (32, 24), (number % 251, number // 251, 7)))
        for one, other in twice:
            _write(place, photos[other], Image.open(store.photo_path(place.project, photos[one])), compress_level=0)
        state[duplicate_labels.UPRIGHT] = dict(checked=checked, hashes={})
        state.pop("partitionsPending", None)
    return place


def _write(place, photo, image, **options):
    data = io.BytesIO()
    image.save(data, format="PNG", **options)
    photo["sha256"] = hashlib.sha256(data.getvalue()).hexdigest()
    photo.pop("pixelSha256", None)
    store.photo_path(place.project, photo).write_bytes(data.getvalue())


def _saves(monkeypatch):
    """How many photos had their hash at each save of the whole project."""
    seen, write = [], store.write_state

    def counted(project, state, *args, **kwargs):
        seen.append(sum(bool(photo.get("pixelSha256")) for photo in state["photos"].values()))
        return write(project, state, *args, **kwargs)
    monkeypatch.setattr(store, "write_state", counted)
    return seen


def _mark(place):
    return (place.meta().get(duplicate_labels.UPRIGHT) or {}).get("unsettled", False)


@pytest.mark.parametrize("task", ["classification", "anomaly"])
@pytest.mark.parametrize("checked", [True, False])
def test_the_whole_project_is_saved_once_after_all_photos_have_their_hash(tmp_path, monkeypatch, task, checked):
    place = _unhashed(tmp_path, task, checked=checked)
    before, saves = place.rows(), _saves(monkeypatch)
    assert duplicate_labels.fill_pixel_hashes(place.project) == 301
    assert saves == [301]
    after = place.rows()
    assert len({photo["pixelSha256"] for photo in after.values()}) == 301
    assert {pid: {key: value for key, value in photo.items() if key != "pixelSha256"} for pid, photo in after.items()} == before
    assert not _mark(place) and place.meta()[duplicate_labels.UPRIGHT]["checked"] is True
    assert duplicate_labels.fill_pixel_hashes(place.project) == 0
    assert saves == [301], "the second start has nothing to save"


@pytest.mark.parametrize("left", ["photos", "nothing"])
def test_a_start_that_was_cut_off_is_finished_by_the_next(tmp_path, monkeypatch, left):
    """The mark is stored before the first hash, so also a start that finds no photo without a hash looks at the project."""
    place = _unhashed(tmp_path)
    keep, chunks = duplicate_labels._keep_pixels, []

    def cut(*args):
        done = keep(*args)
        chunks.append(done)
        if left == "photos" or len(chunks) == 4:
            raise OSError("the server stopped here")
        return done
    monkeypatch.setattr(duplicate_labels, "_keep_pixels", cut)
    with pytest.raises(OSError):
        duplicate_labels.fill_pixel_hashes(place.project)
    monkeypatch.setattr(duplicate_labels, "_keep_pixels", keep)
    kept = {"photos": 100, "nothing": 301}[left]
    assert _mark(place) and sum("pixelSha256" in photo for photo in place.rows().values()) == kept
    saves = _saves(monkeypatch)
    assert duplicate_labels.fill_pixel_hashes(place.project) == 301 - kept
    assert saves == [301] and not _mark(place)


def test_a_stop_leaves_the_rest_to_the_next_start(tmp_path, monkeypatch):
    place, stop = _unhashed(tmp_path), threading.Event()
    keep = duplicate_labels._keep_pixels
    monkeypatch.setattr(duplicate_labels, "_keep_pixels", lambda *args: (keep(*args), stop.set())[0])
    saves = _saves(monkeypatch)
    assert duplicate_labels.fill_pixel_hashes(place.project, stop) == 100
    assert saves == [] and _mark(place)
    assert duplicate_labels.fill_pixel_hashes(place.project) == 201
    assert saves == [301] and not _mark(place)


def test_the_same_picture_twice_is_told_before_the_end(tmp_path, monkeypatch):
    """It can take evidence away from a pass, so it does not wait for the other photos."""
    place = _unhashed(tmp_path, twice=[(3, 40)])
    saves = _saves(monkeypatch)
    assert duplicate_labels.fill_pixel_hashes(place.project) == 301
    assert saves == [100, 301]


def test_many_pictures_twice_do_not_bring_back_a_save_for_each_chunk(tmp_path, monkeypatch):
    place = _unhashed(tmp_path, twice=[(number, number + 1) for number in range(0, 300, 10)])
    monkeypatch.setattr(duplicate_labels, "SETTLED_SHARE", 10 ** 9)
    saves = _saves(monkeypatch)
    assert duplicate_labels.fill_pixel_hashes(place.project) == 301
    assert saves == [100, 301]


def test_a_photo_that_gets_another_label_in_between_has_its_hash_too(tmp_path, monkeypatch):
    """The new label moves its file. A deleted photo has none."""
    place = _unhashed(tmp_path)
    keep, late = duplicate_labels._keep_pixels, list(place.rows().items())[250:252]

    def between(*args):
        rows = place.rows()
        if late[1][0] in rows:
            (pid, photo), (gone, _) = late
            label = next(name for name in place.classes if name != photo["label"])
            before = store.photo_path(place.project, photo)
            move_photos(place.api, place.id, [pid], label)
            assert store.photo_path(place.project, place.rows()[pid]) != before
            place.api.delete(f"{place.base}/photos/{gone}").raise_for_status()
        return keep(*args)
    monkeypatch.setattr(duplicate_labels, "_keep_pixels", between)
    assert duplicate_labels.fill_pixel_hashes(place.project) == 300
    assert all(photo.get("pixelSha256") for photo in place.rows().values())


def test_a_photo_that_moves_twice_while_it_is_looked_for_has_its_hash(tmp_path, monkeypatch):
    """Q55. Each move is held between its rename and its save."""
    place = _unhashed(tmp_path, count=30)
    (pid, photo), _ = list(place.rows().items())[10:12]
    first = store.photo_path(place.project, photo)
    others = [name for name in place.classes if name != photo["label"]]
    read, replace, looked, renamed, commits = Path.read_bytes, os.replace, threading.Event(), threading.Event(), []

    def read_bytes(path):
        if path == first and not looked.is_set():
            looked.set()
            assert renamed.wait(15)
        return read(path)

    def rename(src, dst, *args, **kwargs):
        done = replace(src, dst, *args, **kwargs)
        if Path(dst).name == first.name and Path(src) != Path(dst) and Path(dst).suffix == ".png":
            commits.append(Path(dst))
            renamed.set()
            time.sleep(.5)   # the fill looks for the photo now, and has to wait for the save
        return done
    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    monkeypatch.setattr(os, "replace", rename)
    filling = threading.Thread(target=duplicate_labels.fill_pixel_hashes, args=(place.project,))
    filling.start()
    assert looked.wait(15)
    for label in others:
        move_photos(place.api, place.id, [pid], label).raise_for_status()
    filling.join(60)
    assert len(commits) == 2 and not filling.is_alive()
    row = place.rows()[pid]
    assert row["label"] == others[-1] and row["pixelSha256"]
    assert all(other.get("pixelSha256") for other in place.rows().values())


def test_the_name_that_a_moved_photo_left_can_be_another_photos(tmp_path):
    """Q55. The file at the listed place is there and is not this photo."""
    place = _unhashed(tmp_path, count=30)
    (pid, photo), (_, other) = list(place.rows().items())[10:12]
    listed = store.photo_path(place.project, other)
    data = duplicate_labels._content(place.project, pid, photo["sha256"], listed)
    assert hashlib.sha256(data).hexdigest() == photo["sha256"]
    assert duplicate_labels._content(place.project, "p_gone", photo["sha256"], listed) is None
    store.photo_path(place.project, photo).write_bytes(b"changed")
    assert duplicate_labels._content(place.project, pid, photo["sha256"], listed) is None


def test_an_older_photo_that_moves_has_its_upright_hash_in_the_same_fill(tmp_path, monkeypatch):
    """Q55, for photos that were hashed before the upright rule."""
    place = _unhashed(tmp_path, count=30, checked=False)
    pid, photo = list(place.rows().items())[10]
    exif = Image.Exif()
    exif[274] = 6
    with store.transaction(place.project) as state:
        _write(place, state["photos"][pid], Image.new("RGB", (32, 24), (9, 9, 9)), exif=exif)
        for row in state["photos"].values():
            row["pixelSha256"] = "0" * 39 + "1"
    label = next(name for name in place.classes if name != photo["label"])
    inner, moved = duplicate_labels._upright_hashes, []

    def before(*args):
        moved.append(move_photos(place.api, place.id, [pid], label).raise_for_status())
        return inner(*args)
    monkeypatch.setattr(duplicate_labels, "_upright_hashes", before)
    assert duplicate_labels.fill_pixel_hashes(place.project) == 1 and moved
    kept = place.meta()[duplicate_labels.UPRIGHT]
    assert kept["checked"] and set(kept["hashes"]) == {place.rows()[pid]["sha256"]}


def test_a_save_in_between_and_a_changed_file_are_kept(tmp_path, monkeypatch):
    place = _unhashed(tmp_path)
    ids = list(place.rows())
    changed, moved = ids[150], ids[250]
    path = store.photo_path(place.project, place.rows()[changed])
    path.write_bytes(path.read_bytes() + b"x")
    keep, chunks = duplicate_labels._keep_pixels, []

    def between(*args):
        chunks.append(1)
        if len(chunks) == 2:
            with store.transaction(place.project) as state:
                assert sum("pixelSha256" in photo for photo in state["photos"].values()) == 100
                state["photos"][moved]["note"] = "by a person"
                state["photos"][ids[260]]["sha256"] = "f" * 64
        return keep(*args)
    monkeypatch.setattr(duplicate_labels, "_keep_pixels", between)
    assert duplicate_labels.fill_pixel_hashes(place.project) == 299
    rows = place.rows()
    assert {pid for pid, photo in rows.items() if "pixelSha256" not in photo} == {changed, ids[260]}
    assert rows[moved]["note"] == "by a person"
