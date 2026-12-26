"""A good label that no list and no photo has any more is good for nothing (R377).

An earlier version deleted the label "Fine" while the good label was recorded as "FINE", and left the role behind: the pages
named a good label that the list does not have, the model passed parts by it, and a new label "Fine" was good without anybody
choosing it. The repair of a start ends the role and asks for a good label. Site as in
``test_earlier_good_name_by_a_photo_2026_12_26``."""
import pytest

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
    with store.transaction(place.project) as state:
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
    place.api.post(place.base + "/labels", json=dict(name=OLD)).raise_for_status()
    assert not place.api.get(place.base).json().get("normalLabel")   # a new label is good only when somebody says so
    for answer in (OLD, CRACK):   # and no defect is left without a verdict, as sorting would leave it
        monkeypatch.setattr(Classifier, "predict", lambda self, image, answer=answer: (answer, .99))
        assert place.answers() == HELD
    before = asked(place.state())
    place.restart()   # only once
    assert asked(place.state()) == before
    place.api.patch(place.base, json=dict(normalLabel=OLD)).raise_for_status()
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
