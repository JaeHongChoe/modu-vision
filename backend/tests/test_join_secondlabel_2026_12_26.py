"""Five histories. Each uses 100 individual decisions and all six ways of asking for a verdict."""
import pytest

from backend.api.v2 import field_evidence, store
from backend.tests.test_api_v2 import save_good_label
from backend.tests.test_earlier_name_of_the_good_label_2026_12_26 import (
    GOOD, REJECTED, SCRATCH, choose, move, new_label, says,
)
from backend.tests.test_ended_name_of_the_good_label_2026_12_26 import OLD, PRODUCT, left, reject, rename  # noqa: F401
from backend.tests.test_names_of_deleted_labels_2026_12_25 import CRACK, DOORS, HELD, PASSES, refused, site  # noqa: F401
from backend.tests.test_only_the_learned_good_class_passes_2026_12_26 import caught


@pytest.fixture(autouse=True)
def actual_evidence(site, monkeypatch):  # noqa: F811
    for name, value in PRODUCT.items():
        monkeypatch.setattr(field_evidence, name, value)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("name", [OLD, "FINE"], ids=["1a", "1b"])
def test_a_defect_keeps_its_old_name_out_of_the_good_class(left, monkeypatch, name):  # noqa: F811
    place = left(name)
    reject(place, monkeypatch)
    assert caught(place) == 100
    says(monkeypatch, GOOD)
    assert place.doors() == PASSES
    rename(place, name)
    assert place.counted_good(GOOD, name, CRACK) == {GOOD}
    says(monkeypatch, name)
    assert place.doors() == REJECTED


@pytest.mark.usefixtures("opened_release")
def test_2_two_model_classes_have_good_names(site, monkeypatch):  # noqa: F811
    place = site("양품", GOOD, missed=0)
    place.move_to_crack(GOOD)
    place.delete(GOOD)
    refused(place.rename("양품", GOOD))
    # An earlier version let the rename through after the deletion.
    with store.transaction(place.project) as state:
        for photo in state["photos"].values():
            if photo["label"] == "양품":
                photo.update(storageFolder=store.photo_folder(photo), label=GOOD)
        state.update(labels=[GOOD, CRACK], normal_label=GOOD, normal_aliases=["양품"])
        state["labelRenames"].append(["양품", GOOD])
    reject(place, monkeypatch)
    assert place.counted_good("양품", GOOD, CRACK) == {"양품", GOOD}
    assert caught(place) == 0
    says(monkeypatch, GOOD)
    assert place.doors() == HELD
    says(monkeypatch, CRACK)
    assert place.doors() == HELD


@pytest.mark.usefixtures("opened_release")
def test_3_a_single_class_but_no_pass_line(site, monkeypatch):  # noqa: F811
    place = site("양품", GOOD, missed=0, pass_line=False)
    new_label(place, "다른 종류")
    choose(place, "다른 종류")
    place.move_to_crack(GOOD)
    place.delete(GOOD)
    refused(place.rename("다른 종류", GOOD))
    new_label(place, GOOD)
    move(place, "양품", GOOD)
    save_good_label(place.api, place.base, GOOD).raise_for_status()
    reject(place, monkeypatch)
    assert place.counted_good("양품", GOOD, CRACK) == {GOOD}
    assert caught(place) == 0
    says(monkeypatch, GOOD)
    assert place.doors() == HELD
    says(monkeypatch, CRACK)
    assert place.doors() == REJECTED


@pytest.mark.usefixtures("opened_release")
def test_4_the_role_is_gone_before_a_new_label_takes_the_name(site, monkeypatch):  # noqa: F811
    place = site(OLD, SCRATCH, missed=0)
    with store.transaction(place.project) as state:
        state["normal_label"] = "FINE"
    reject(place, monkeypatch)
    assert caught(place) == 100
    says(monkeypatch, OLD)
    assert place.doors() == PASSES
    place.move_to_crack(OLD)
    place.delete(OLD)
    new_label(place, OLD)
    assert store.normal_names(store.read_state(place.project)) is None
    assert place.doors() == {door: "REVIEW" if door.startswith("line") else None for door in DOORS}


def test_the_forecast_counts_the_other_spelling_as_a_defect(site):  # noqa: F811
    from backend.api.v2 import routing_forecast
    from backend.tests.test_names_of_deleted_labels_2026_12_25 import NFC, NFD

    place = site(NFC, NFD, missed=0)
    assert routing_forecast.labelled_defects(place.project, store.read_state(place.project)) == 50


def test_a_recorded_good_role_uses_the_names_of_then(site):  # noqa: F811
    from backend.api.v2 import classification_assessment
    from backend.tests.test_names_of_deleted_labels_2026_12_25 import MODEL

    place = site(OLD, SCRATCH, missed=0)
    place.rename(OLD, GOOD).raise_for_status()
    recorded = store.read_state(place.project)
    live = dict(recorded, labels=[GOOD, OLD, SCRATCH, CRACK])
    entry = store.job_entry(place.project, MODEL)
    assert classification_assessment.read(place.project, live, MODEL, entry) is None
    assert classification_assessment.read(place.project, live, MODEL, entry, recorded_roles=recorded) is not None


def test_excluded_photos_cannot_restore_a_defect_under_a_good_alias(site):  # noqa: F811
    place = site(GOOD, OLD, missed=0)
    ids = [pid for pid, photo in store.read_state(place.project)["photos"].items() if photo["label"] == OLD]
    place.api.post(place.base + "/photos/exclude", json=dict(ids=ids)).raise_for_status()
    place.delete(OLD)
    with store.transaction(place.project) as state:  # A catalogue predating the rename log.
        state.update(normal_aliases=[OLD], labelRenames=[])
    denied = place.api.post(place.base + "/photos/restore", json=dict(ids=ids))
    assert (denied.status_code, denied.json()["code"]) == (409, "label_source_name_used")
    assert denied.json()["message"] == (
        f"다른 이름표에서 ‘{OLD}’ 이름을 쓴 적이 있어 선택한 사진을 되돌리지 않고 ‘제외한 사진’ 목록에 그대로 두었습니다.")
    assert place.api.get(place.base + "/photos/excluded").json()["total"] == len(ids)
    assert store.normal_names(store.read_state(place.project)) == [GOOD, OLD]
