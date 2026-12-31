"""A miss that a person found by correcting a label survives every change of the good label (R546). In three ordinary steps
it became good without a second person: another good label, the photo moved between two defect classes, the first one back."""
import json

import pytest

from backend.api.v2 import designation, label_requests, photo_pages, store
from backend.tests.test_found_miss_needs_two_2026_12_29 import (  # noqa: F401
    found, photo_of, plant, put, team, warning,
)
from backend.tests.test_good_label_waiting_2026_12_24 import make_good
from backend.tests.test_label_requests import REASON, act, ask, corrections, one


def recorded(project):
    with photo_pages.connection(project) as db:
        if not db.execute("select 1 from sqlite_master where name='missed_defects'").fetchone():
            return []
        return [(pid, json.loads(body)["good"]) for pid, body in db.execute(
            "select photo,body from missed_defects where kind='missed' order by seq")]


def third_label(person, base):
    person.post(base + "/labels", json={"name": "긁힘"}).raise_for_status()
    return "긁힘"


def asked_for_two(answer):
    assert (answer.status_code, answer.json().get("code")) == (409, "label_confirmation_required"), answer.text


def comes_back_only_with_the_number(owner, base, pid):
    """The former good label becomes the good one again: the miss is counted and stays a miss."""
    reply = make_good(owner, base, "OK")
    assert reply.status_code in (200, 409), reply.text
    if reply.status_code == 409:
        number = reply.json()["details"]["unsettledMisses"]
        assert number == 1
        make_good(owner, base, "OK", unsettledMisses=number).raise_for_status()
    assert owner.get(f"{base}/label-requests/photo/{pid}").raise_for_status().json()["missed"]
    assert warning(owner, base) == "missed_defects"


@pytest.mark.parametrize("to", ["another label", "none"])
def test_the_three_steps_need_a_second_person(found, to):
    owner, other, base, project, pid = found
    make_good(owner, base, third_label(owner, base) if to == "another label" else None).raise_for_status()
    assert recorded(project) == [(pid, ["OK"])]
    asked_for_two(put(other, base, pid, "OK"))      # between two defect classes, and one of them was the good one
    comes_back_only_with_the_number(owner, base, pid)
    assert one(owner, base, pid)["label"] == "NG"
    asked_for_two(put(other, base, pid, "OK"))


def test_a_label_that_was_moved_before_is_counted_when_the_role_returns(found):
    """Whatever way brought the photo there (here the catalogue itself), the role does not make it good."""
    owner, _, base, project, pid = found
    make_good(owner, base, third_label(owner, base)).raise_for_status()
    with store.transaction(project) as state:
        state["photos"][pid]["label"] = "OK"
    reply = make_good(owner, base, "OK")
    assert (reply.status_code, reply.json()["code"]) == (409, "good_label_waiting")
    assert reply.json()["details"]["unsettledMisses"] == 1
    comes_back_only_with_the_number(owner, base, pid)


def test_two_people_settle_it_under_the_other_good_label_too(found):
    owner, other, base, project, pid = found
    make_good(owner, base, third_label(owner, base)).raise_for_status()
    asked_for_two(put(other, base, pid, "긁힘"))
    make_good(owner, base, "OK").raise_for_status()
    request, = ask(owner, base, one(owner, base, pid), dict(kind="label", label="OK")).raise_for_status().json()["items"]
    item, = corrections(other, base)
    act(other, base, item["id"], "claim").raise_for_status()
    act(other, base, item["id"], "agree", note=REASON).raise_for_status()
    make_good(owner, base, "긁힘").raise_for_status()
    make_good(owner, base, "OK").raise_for_status()
    assert one(owner, base, pid)["label"] == "OK" and warning(owner, base) is None


def test_the_good_label_is_renamed_on_the_way(found):
    owner, other, base, project, pid = found
    owner.patch(base + "/labels", params={"label": "OK"}, json={"name": "합격품"}).raise_for_status()
    make_good(owner, base, third_label(owner, base)).raise_for_status()
    asked_for_two(put(other, base, pid, "합격품"))


def test_the_good_label_is_deleted(found):
    owner, _, base, project, pid = found
    for photo_id in [key for key, row in store.read_state(project)["photos"].items() if row["label"] == "OK"]:
        put(owner, base, photo_id, None).raise_for_status()
    owner.delete(base + "/labels", params={"label": "OK"}).raise_for_status()
    assert store.normal_label(store.read_state(project)) is None
    assert recorded(project) == [(pid, ["OK"])]


def test_a_role_that_only_the_name_gave_is_renamed_away(found):
    owner, other, base, project, pid = found
    with store.transaction(project) as state:
        state.update(explicit_roles=False, normal_label=None, normal_aliases=[])
    owner.patch(base + "/labels", params={"label": "OK"}, json={"name": "합격품"}).raise_for_status()
    assert [photo for photo, _ in recorded(project)] == [pid]
    make_good(owner, base, "합격품").raise_for_status()
    asked_for_two(put(other, base, pid, "합격품"))


def test_an_excluded_photo_comes_back_as_a_miss(found):
    owner, other, base, project, pid = found
    owner.post(base + "/photos/exclude", json={"ids": [pid]}).raise_for_status()
    make_good(owner, base, third_label(owner, base)).raise_for_status()
    owner.post(base + "/photos/restore", json={"ids": [pid]}).raise_for_status()
    asked_for_two(put(other, base, pid, "OK"))
    comes_back_only_with_the_number(owner, base, pid)


def test_a_photo_that_an_earlier_version_excluded_is_kept_with_the_change(found, monkeypatch):
    owner, other, base, project, pid = found
    with monkeypatch.context() as patch:
        patch.setattr(label_requests, "keep_found_misses", lambda *args, **more: None)
        owner.post(base + "/photos/exclude", json={"ids": [pid]}).raise_for_status()
    assert recorded(project) == []
    make_good(owner, base, third_label(owner, base)).raise_for_status()
    assert recorded(project) == [(pid, ["OK"])]


def test_the_update_that_ends_the_role_keeps_the_miss(found):
    """A copy from a backup or an earlier version whose good label is in no list any more: the start ends its role."""
    owner, _, base, project, pid = found
    with photo_pages.connection(project) as db:
        meta = json.loads(db.execute("select body from meta").fetchone()[0])
        assert store.normal_label(dict(meta, photos={}, labels=["OK"])) == "OK"
        meta["labels"] = [label for label in meta.get("labels", []) if label != "OK"]
        db.execute("update meta set body=? where id=1", (json.dumps(meta),))
        db.execute("delete from photos where label='OK'")
    assert recorded(project) == []
    assert designation.migrate(project)
    assert store.normal_label(store.read_state(project)) is None
    assert recorded(project) == [(pid, ["OK"])]


def test_a_look_at_the_change_saves_nothing(found):
    owner, _, base, project, pid = found
    third_label(owner, base)
    state = store.read_state(project)
    label_requests.refuse_good_class(project, state, "긁힘", keep=False)
    assert not state.get("missedAgreements") and recorded(project) == []


def test_a_change_without_a_found_miss_records_nothing(plant):
    owner, _, base, project = plant
    make_good(owner, base, third_label(owner, base)).raise_for_status()
    make_good(owner, base, "OK").raise_for_status()
    photo = photo_of(project, "NG")
    put(owner, base, photo["id"], "OK").raise_for_status()
    assert recorded(project) == []
