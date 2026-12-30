"""A miss that a person found by correcting a label is taken back by two people, like one that an evaluation stored (R437)."""
import time

import pytest

from backend.api.v2 import evaluation_orientation, label_requests, later_results, photo_pages, routes, store, training_options
from backend.tests.test_api_v2 import create, seen
from backend.tests.test_crosscheck_verdict import project_of
from backend.tests.test_evaluation_orientation_2026_12_22 import model_from_before, started
from backend.tests.test_label_requests import REASON, act, ask, corrections, one
from backend.tests.test_review_claude_explain_2026_12_22 import join
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)
from backend.tests.test_v2_evaluation_charts import MODEL


@pytest.fixture
def plant(team, monkeypatch):  # noqa: F811
    """A model that was right about every photo when it was compared. (owner, other person, address, project)"""
    app, owner = team
    owner.headers.update(login(owner, "admin"))
    pid = create(owner, "찾은 미검", "classification")
    project, base = project_of(app.state.core, pid), f"/api/v2/projects/{pid}"
    other = join(app, owner, base, "manager")
    model_from_before(project)
    with store.transaction(project) as state:
        state.pop("activeModelId")
        state["designationHistory"] = []
    started(project)

    def predict(request, project, model, data, name, **kwargs):
        good = next(p["label"] for p in store.read_state(project)["photos"].values() if p["name"] == name) == "OK"
        return dict(prediction="OK" if good else "NG", confidence=.98, verdict="OK" if good else "NG",
                    verdictAtThreshold="OK" if good else "NG", heldModelGood=good)

    monkeypatch.setattr(routes, "_predict", predict)
    monkeypatch.setattr(routes, "_job_view", lambda *a, **k: {"state": "done"})
    training_options.compare(None, project, [MODEL], "val")
    yield owner, other, base, project
    other.close()


def photo_of(project, label):
    return next(dict(photo, id=pid) for pid, photo in store.read_state(project)["photos"].items()
                if photo["split"] == "val" and photo["label"] == label)


def put(person, base, photo_id, label, **more):
    return person.patch(f"{base}/photos/{photo_id}", json=dict(label=label, revision=one(person, base, photo_id)["revision"], **more))


def warning(person, base):
    return person.get(f"{base}/models/{MODEL}/designation-preview").raise_for_status().json()["warning"]


def given(project, photo_id, seconds):
    """The label of this photo was given so many seconds ago."""
    with store.transaction(project) as state:
        state["photos"][photo_id]["reviewedAt"] = time.time() - seconds


def undo(person, base, photo_id):
    return person.post(base + "/photos/move/undo", json=dict(revisions={photo_id: one(person, base, photo_id)["revision"]}))


@pytest.fixture
def found(plant):
    """One person alone corrected a photo that the model called good to a defect."""
    owner, other, base, project = plant
    assert warning(owner, base) is None
    photo = photo_of(project, "OK")
    put(owner, base, photo["id"], "NG").raise_for_status()
    given(project, photo["id"], 11 * 60)
    assert warning(owner, base) == "missed_defects"
    return (*plant, photo["id"])


def stays(answer, person, base, photo_id, label="NG"):
    assert (answer.status_code, answer.json().get("code")) == (409, "label_confirmation_required"), answer.text
    assert answer.json()["details"] == {"photoIds": [photo_id]}
    assert one(person, base, photo_id)["label"] == label and warning(person, base) == "missed_defects"


@pytest.mark.parametrize("way", ["patch", "with a reason", "bulk", "undo", "cleared first"])
def test_one_person_does_not_take_it_back(found, way):
    owner, other, base, project, pid = found
    label = "NG"
    if way == "bulk":
        answer = other.post(base + "/photos/move", json=dict(ids=[pid], label="OK", revisions={pid: one(other, base, pid)["revision"]}))
    elif way == "undo":
        answer = undo(owner, base, pid)
    else:
        if way == "cleared first":
            put(other, base, pid, None).raise_for_status()
            label = None
            assert warning(owner, base) == "missed_defects"
        answer = put(other, base, pid, "OK", **({"reason": REASON} if way == "with a reason" else {}))
    stays(answer, owner, base, pid, label)


def test_two_people_take_it_back_and_the_warning_ends(found):
    owner, other, base, project, pid = found
    checked = owner.get(f"{base}/label-requests/photo/{pid}").raise_for_status().json()
    assert checked["missed"] and not checked["unconfirmed"]
    request, = ask(owner, base, one(owner, base, pid), dict(kind="label", label="OK")).raise_for_status().json()["items"]
    assert request["missed"] and warning(owner, base) == "missed_defects"
    item, = corrections(other, base)
    act(other, base, item["id"], "claim").raise_for_status()
    assert act(other, base, item["id"], "agree").status_code == 422   # a defect becomes good: with a written reason
    act(other, base, item["id"], "agree", note=REASON).raise_for_status()
    assert one(owner, base, pid)["label"] == "OK" and warning(owner, base) is None
    # Found again, it needs two again: the record knows it.
    put(other, base, pid, "NG").raise_for_status()
    given(project, pid, 11 * 60)
    stays(put(other, base, pid, "OK"), owner, base, pid)


@pytest.mark.parametrize("way", ["exclude", "delete"])
def test_a_photo_that_leaves_the_project_leaves_its_miss(found, way):
    owner, other, base, project, pid = found
    owner.post(f"{base}/photos/{way}", json=dict(ids=[pid])).raise_for_status()
    assert pid not in store.read_state(project)["photos"]
    with photo_pages.connection(project) as db:
        assert db.execute("select model from missed_defects where kind='missed' and photo=?", (pid,)).fetchall() == [(MODEL,)]


def test_the_label_of_the_miss_becomes_the_good_one_only_with_the_number(found):
    owner, other, base, project, pid = found
    refused = owner.patch(base, headers=seen(owner, base), json=dict(normalLabel="NG"))
    assert refused.status_code == 409 and refused.json()["details"]["unsettledMisses"] == 1, refused.text


def test_a_defect_that_no_model_called_good_changes_as_before(plant):
    owner, _, base, project = plant
    photo = photo_of(project, "NG")
    put(owner, base, photo["id"], "OK").raise_for_status()
    assert one(owner, base, photo["id"])["label"] == "OK"
    put(owner, base, photo["id"], "NG").raise_for_status()


def test_only_a_defect_that_loses_its_label_asks_for_the_results(plant, monkeypatch):
    owner, _, base, project = plant
    photo, asked, real = photo_of(project, "OK"), [], later_results.found_misses
    monkeypatch.setattr(label_requests.later_results, "found_misses", lambda *args: asked.append(1) or real(*args))
    put(owner, base, photo["id"], "NG").raise_for_status()
    given(project, photo["id"], 11 * 60)
    assert not asked
    assert put(owner, base, photo["id"], "OK").status_code == 409 and asked == [1]


@pytest.fixture
def slip(plant):
    """One person has just marked a photo that the model called good as a defect."""
    owner, other, base, project = plant
    photo = photo_of(project, "OK")
    put(owner, base, photo["id"], "NG").raise_for_status()
    return (*plant, photo["id"])


@pytest.mark.parametrize("way", ["undo", "patch after nine minutes", "bulk"])
def test_a_slip_of_the_hand_is_taken_back_by_the_same_person(slip, way):
    owner, other, base, project, pid = slip
    given(project, pid, 9 * 60)
    if way == "undo":
        answer = undo(owner, base, pid)
    elif way == "bulk":
        answer = owner.post(base + "/photos/move", json=dict(ids=[pid], label="OK", revisions={pid: one(owner, base, pid)["revision"]}))
    else:
        answer = put(owner, base, pid, "OK")
    answer.raise_for_status()
    assert one(owner, base, pid)["label"] == "OK" and warning(owner, base) is None


@pytest.mark.parametrize("why", ["eleven minutes", "another person", "no time", "a time to come", "nobody named",
                                 "given again", "cleared"])
def test_what_is_no_slip_needs_two(slip, why):
    owner, other, base, project, pid = slip
    who, label = other if why == "another person" else owner, "NG"
    if why == "given again":     # the last word replaced a defect label, not a good one
        put(owner, base, pid, "NG").raise_for_status()
    elif why == "cleared":
        put(owner, base, pid, None).raise_for_status()
        label = None
    else:
        given(project, pid, {"eleven minutes": 11 * 60, "a time to come": -3600}.get(why, 60))
        with store.transaction(project) as state:
            for key in {"no time": ["reviewedAt"], "nobody named": ["reviewedBy"]}.get(why, ()):
                state["photos"][pid].pop(key)
    stays(put(who, base, pid, "OK"), owner, base, pid, label)


def test_an_evaluation_in_between_records_the_miss(slip):
    owner, _, base, project, pid = slip
    with store.transaction(project) as state:
        state["jobs"][MODEL]["frozenResults"] = dict(modelId=MODEL, split="val", total=1, correct=0, mistakes=[
            dict(photo=dict(id=pid), photoId=pid, truth="NG", prediction="OK")], **{evaluation_orientation.READ: True})
    started(project)   # every new stored result is followed by a check of the photos' directions
    stays(undo(owner, base, pid), owner, base, pid)


def test_the_only_person_of_an_installation_corrects_their_slip(slip, monkeypatch):
    owner, _, base, project, pid = slip
    other_name = "process-token"    # the name of the one local operator, on the photo and on what the change replaced
    with store.transaction(project) as state:
        state["photos"][pid]["reviewedBy"] = other_name
    with photo_pages.connection(project) as db:
        db.execute("update label_undo set actor=?", (other_name,))
    state = store.read_state(project)
    label_requests.refuse_label(project, state, [pid], "OK", other_name)
    with pytest.raises(label_requests.ApiV2Error):
        label_requests.refuse_label(project, state, [pid], "OK", None)
