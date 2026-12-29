"""A name receives the good role by the narrow comparison and ends it by the wide one (R371).

The good label was recorded in composed letters and a folder brought the same word in decomposed ones. The two look the same
on every page, and the narrow comparison does not take them for one: the rename of that label left the role behind on a name
that nobody had, and a defect label that took this name later was the good label. The other way round, two spellings that only
the case comparison takes for one left an earlier name of the good label standing next to the defect label that had it."""
import unicodedata

import pytest

from backend.tests.test_api_v2 import save_good_label
from backend.api.v2 import store
from backend.tests.test_a_good_role_without_its_label_ends_2026_12_26 import HELD
from backend.tests.test_api_v2 import move_photos, photos
from backend.tests.test_earlier_good_name_by_a_photo_2026_12_26 import (  # noqa: F401
    CRACK, DOORS, GOOD, RECORDS, SCRATCH, said, site,
)

COMPOSED = "양품"
APART = unicodedata.normalize("NFD", COMPOSED)
IOTA, FOLDED = "\u03b1\u0345\u0301", "\u03b1\u03b9\u0301"   # one by casefold, two by label_key


def recorded_in_other_letters(site):  # noqa: F811
    """The photos carry the word in decomposed letters, the project names it in composed ones."""
    place = site(APART)
    with store.transaction(place.project) as state:
        state.update(normal_label=COMPOSED, normal_aliases=[], autoPassException=dict(enabled=True, reason="예외 신청"))
    return place


@pytest.mark.parametrize("record", RECORDS)
def test_the_rename_of_a_label_that_looks_like_the_good_one_ends_the_role(site, monkeypatch, record):  # noqa: F811
    place = recorded_in_other_letters(site)
    before = place.state()
    place.rename(APART, GOOD)
    state, page = place.state(), place.api.get(place.base).raise_for_status().json()
    assert not page.get("normalLabel") and page["normalLabelRequired"] is True
    assert (state["normal_label"], state["normal_aliases"]) == (None, []) and not state.get("autoPassException")
    assert state["normalRevision"] > before.get("normalRevision", 0) and state["passRuleRevision"] > before.get("passRuleRevision", 0)
    told, = [row for row in state["passCriterionHistory"] if f"‘{COMPOSED}’" in row["reason"]]
    assert told["normalLabel"] is None
    place.move(COMPOSED)   # a defect takes the name
    place.train(**RECORDS[record](COMPOSED))
    assert not place.api.get(place.base).json().get("normalLabel")
    monkeypatch.setattr(place, "doors", place.answers)
    assert said(place, monkeypatch, GOOD, COMPOSED) == {GOOD: HELD, COMPOSED: HELD}


@pytest.mark.usefixtures("opened_release")
def test_a_person_names_the_good_label_again(site, monkeypatch):  # noqa: F811
    place = recorded_in_other_letters(site)
    place.rename(APART, GOOD)
    save_good_label(place.api, place.base, GOOD).raise_for_status()
    before = place.state()
    refused = move_photos(place.api, place.project["id"], [row["id"] for row in place.scratches()], COMPOSED)
    assert (refused.status_code, refused.json()["code"]) == (409, "label_name_used")
    assert place.state()["photos"] == before["photos"]
    with store.transaction(place.project) as state:  # Made with an earlier version.
        for photo in state["photos"].values():
            if photo["label"] == SCRATCH:
                photo.update(storageFolder=store.photo_folder(photo), label=COMPOSED)
    place.train()
    assert said(place, monkeypatch, GOOD, COMPOSED) == {GOOD: dict.fromkeys(DOORS, "OK"), COMPOSED: dict.fromkeys(DOORS, "NG")}


def test_the_deletion_of_a_label_that_looks_like_the_good_one_ends_the_role(site):  # noqa: F811
    place = recorded_in_other_letters(site)
    good = [row["id"] for row in photos(place.api, place.project["id"])["items"] if row["label"] == APART]
    move_photos(place.api, place.project["id"], good, CRACK).raise_for_status()
    place.api.delete(place.base + "/labels", params=dict(label=APART)).raise_for_status()
    place.move(COMPOSED)
    assert not place.api.get(place.base).json().get("normalLabel") and place.state()["normal_label"] is None


def test_the_rename_of_another_label_leaves_the_role(site):  # noqa: F811
    place = recorded_in_other_letters(site)
    place.rename(SCRATCH, "찍힘")
    state = place.state()
    assert state["normal_label"] == COMPOSED and not state.get("normalLabelRequired") and state["autoPassException"]


def test_the_rename_of_the_good_label_to_other_letters_keeps_its_earlier_name(site):  # noqa: F811
    """The narrow comparison finds this label, so the role goes with it; a model of before knows it by the old letters."""
    place = site(COMPOSED)
    place.rename(COMPOSED, APART)
    state = place.state()
    assert (state["normal_label"], state["normal_aliases"]) == (APART, [COMPOSED]) and not state.get("normalLabelRequired")


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("left_by_an_earlier_version", [False, True])
def test_an_earlier_name_ends_when_a_defect_has_it_by_the_case_comparison(site, monkeypatch, left_by_an_earlier_version):  # noqa: F811
    assert IOTA.casefold() == FOLDED.casefold() and store.label_key(IOTA) != store.label_key(FOLDED)
    place = site(IOTA)
    place.rename(IOTA, GOOD)
    assert place.state()["normal_aliases"] == [IOTA]
    if left_by_an_earlier_version:
        with store.transaction(place.project) as state:
            for photo in state["photos"].values():
                if photo["label"] == SCRATCH:
                    photo.update(storageFolder=store.photo_folder(photo), label=FOLDED)
        place.restart()
        assert place.state()["normal_aliases"] == []
    else:
        reply = move_photos(place.api, place.project["id"], [row["id"] for row in place.scratches()], FOLDED)
        assert (reply.status_code, reply.json()["code"]) == (409, "label_name_used")
        assert place.state()["normal_aliases"] == [IOTA]
        return
    place.train()
    assert said(place, monkeypatch, GOOD, FOLDED) == {GOOD: dict.fromkeys(DOORS, "OK"), FOLDED: dict.fromkeys(DOORS, "NG")}
