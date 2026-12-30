"""The neighbours of the second reader's findings on late requests and on the meaning of label names (2026-12-30,
``docs/rebuild/late-requests-second-2026-12-30.md``)."""
from collections import Counter
import hashlib
import unicodedata

import pytest

from backend.api.v2 import (classification_gate, designation, input_answers, inspection_region, label_names, model_manifests,
                            photo_pages, routes, store, verdict)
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
            found["photos"][pid]["label"] = NFD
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
