"""A good label that no list and no photo has any more is good for nothing (R377).

An earlier version deleted the label "Fine" while the good label was recorded as "FINE", and left the role behind: the pages
named a good label that the list does not have, the model passed parts by it, and a new label "Fine" was good without anybody
choosing it. The repair of a start ends the role and asks for a good label. A write of now that takes the last photo from a
good label which is in no list does the same at once (R387). Site as in
``test_earlier_good_name_by_a_photo_2026_12_26``."""
import pytest

from backend.tests.test_api_v2 import save_good_label
from backend.api.v2 import designation, store
from backend.engine.getitune_runtime import Classifier
from backend.tests.test_api_v2 import move_photos, photos
from backend.tests.test_earlier_good_name_by_a_photo_2026_12_26 import (  # noqa: F401
    CRACK, DOORS, GOOD, MODEL, OLD, SCRATCH, asked, site,
)

HELD = dict.fromkeys(DOORS, ("REVIEW", "normal_label_required"))


def move_the_good(place, label):
    good = [row["id"] for row in photos(place.api, place.project["id"])["items"] if row["label"] == OLD]
    move_photos(place.api, place.project["id"], good, label).raise_for_status()


def test_the_role_that_a_deletion_left_behind_ends_at_a_start(site, monkeypatch):  # noqa: F811
    place = site(OLD)
    place.train()
    move_the_good(place, CRACK)
    with monkeypatch.context() as earlier, store.transaction(place.project) as state:
        earlier.setattr(store, "end_missing_role", lambda *a, **kw: False)   # that version wrote it so
        state.update(labels=[SCRATCH, CRACK], normal_label="FINE", autoPassException=dict(enabled=True, reason="예외 신청"))
    revision, rule, *_ = asked(place.state())
    place.restart()
    state, page = place.state(), place.api.get(place.base).raise_for_status().json()
    assert not page.get("normalLabel") and page["normalLabelRequired"] is True
    assert (state["normal_label"], state["normal_aliases"], store.explicit_roles(state)) == (None, [], True)
    assert state["normalRevision"] == revision + 1 and state["passRuleRevision"] == rule + 1 and not state.get("autoPassException")
    told, = [row for row in state["passCriterionHistory"] if "이름표 목록에 없어" in row["reason"]]
    assert "‘FINE’" in told["reason"]
    assert (told["actor"], told["origin"], told["normalLabel"], told["modelId"]) == ("server", "upgrade", None, MODEL)
    refused = place.api.post(place.base + "/labels", json=dict(name=OLD))
    assert (refused.status_code, refused.json()["code"]) == (409, "label_name_used")
    with store.transaction(place.project) as state:  # The old catalogue could have the new name.
        state["labels"].append(OLD)
    assert not place.api.get(place.base).json().get("normalLabel")   # a new label is good only when somebody says so
    for answer in (OLD, CRACK):   # and no defect is left without a verdict, as sorting would leave it
        monkeypatch.setattr(Classifier, "predict", lambda self, image, answer=answer: (answer, .99))
        assert place.answers() == HELD
    before = asked(place.state())
    place.restart()   # only once
    assert asked(place.state()) == before
    save_good_label(place.api, place.base, OLD).raise_for_status()
    assert "normalLabelRequired" not in place.state()


@pytest.mark.parametrize("recorded, labels, move", [(OLD, [OLD, SCRATCH, CRACK], CRACK), ("FINE", [], None), ("FINE", [OLD, SCRATCH, CRACK], CRACK)],
                         ids=["listed without a photo", "on photos only", "listed in another spelling"])
def test_a_good_label_that_is_somewhere_stays(site, recorded, labels, move):  # noqa: F811
    place = site(OLD)
    place.train()
    if move:
        move_the_good(place, move)
    with store.transaction(place.project) as state:
        state.update(labels=labels, normal_label=recorded)
    before = place.state()
    assert not designation.migrate(place.project)
    assert place.state() == before and store.normal_label(before) == OLD


def test_the_good_label_of_a_new_project_waits_for_its_first_photo(site):  # noqa: F811
    """It is chosen when the project is made, before any label is there (``create_project``)."""
    place = site(OLD)
    move_the_good(place, CRACK)
    with store.transaction(place.project) as state:
        state.update(labels=[SCRATCH, CRACK], normal_label=GOOD)
    place.restart()
    place.api.post(place.base + "/labels", json=dict(name=GOOD)).raise_for_status()
    assert place.api.get(place.base).json()["normalLabel"] == GOOD


# ---------------------------------------------------------------- a write of now that leaves the role behind (R387)

def the_good(place):
    return [row for row in photos(place.api, place.project["id"])["items"] if row["label"] == OLD]


def read_again(place):
    """Somebody renames the folder of the good label on the disk, and the photo folder is read again."""
    root = store.photos_dir(place.project)
    (root / OLD).rename(root / "다른이름")
    before = place.state()
    place.api.post(place.base + "/photos/reindex-preview").raise_for_status()
    assert place.state() == before   # looking first changes nothing
    place.api.post(place.base + "/photos/reindex").raise_for_status()


def moved(place):
    move_the_good(place, CRACK)


def moved_one_by_one(place):
    for row in the_good(place):
        place.api.patch(f"{place.base}/photos/{row['id']}", json=dict(label=CRACK, revision=row["revision"])).raise_for_status()


def deleted(place):
    for row in the_good(place):
        place.api.delete(f"{place.base}/photos/{row['id']}").raise_for_status()


def excluded(place):
    place.api.post(place.base + "/photos/exclude", json=dict(ids=[row["id"] for row in the_good(place)])).raise_for_status()


def leave_a_file(place):
    """Something that is no photo lies in the folder of the label: the folder never becomes empty."""
    (store.photos_dir(place.project) / OLD / "Thumbs.db").write_bytes(b"x")


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("road", [read_again, moved_one_by_one, deleted], ids=lambda road: road.__name__)
def test_the_role_ends_with_the_write_that_takes_the_last_photo_of_an_unlisted_label(site, monkeypatch, road):  # noqa: F811
    place = site(OLD, listed=False)
    place.train()
    monkeypatch.setattr(Classifier, "predict", lambda self, image: (OLD, .99))
    assert place.answers() == dict.fromkeys(DOORS, ("OK", None))
    with store.transaction(place.project) as state:
        state["autoPassException"] = dict(enabled=True, reason="예외 신청")
    if road is not read_again:
        leave_a_file(place)
    before = asked(place.state())
    road(place)
    state = place.state()   # nobody has opened the project since
    assert OLD not in store.all_labels(state)
    assert (state["normal_label"], state["normalLabelRequired"], state["normalRevision"]) == (None, True, before[0] + 1)
    assert not state.get("autoPassException")
    told, = [row for row in state["passCriterionHistory"] if "이름표 목록에 없어" in row["reason"]]
    assert f"‘{OLD}’" in told["reason"] and "origin" not in told
    assert place.answers() == HELD
    after = asked(place.state())
    place.restart()   # the start finds nothing more to end
    assert asked(place.state()) == after


@pytest.mark.parametrize("road", [moved, moved_one_by_one, deleted, excluded], ids=lambda road: road.__name__)
def test_a_good_label_that_stays_in_the_list_keeps_its_role(site, road):  # noqa: F811
    place = site(OLD, listed=False)
    place.train()
    before = asked(place.state())
    road(place)
    state = place.state()
    assert OLD in state["labels"] and store.normal_label(state) == OLD and asked(state) == before


def test_without_a_training_the_photo_folder_ends_no_role(site):  # noqa: F811
    place = site(OLD, listed=False)
    read_again(place)
    assert place.state()["normal_label"] == OLD and "normalLabelRequired" not in place.state()


def test_an_answer_from_before_a_folder_reread_cannot_replace_the_missing_good_label(site):  # noqa: F811
    place = site(OLD, listed=False)
    place.train()
    before = place.state()
    counts = place.api.get(place.base + "/photos/counts").raise_for_status()
    shown = counts.headers["x-mv-settings-revision"]
    read_again(place)
    ended = place.state()
    assert ended["normalLabelRequired"] and ended["labelRevision"] > before.get("labelRevision", 0)
    refused = place.api.patch(place.base, headers={"If-Match": shown}, json={"normalLabel": SCRATCH})
    assert (refused.status_code, refused.json()["code"]) == (409, "policy_changed")
    assert place.state() == ended
    save_good_label(place.api, place.base, SCRATCH).raise_for_status()
    assert store.normal_label(place.state()) == SCRATCH
