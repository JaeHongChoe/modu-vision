"""A class does not become the good label while its photos wait for an answer, except that a person may confirm the
number of misses that stay in their record (R143, R145). A defect made good on a photo that was never at full size says
so in its record (R144)."""
from backend.tests.test_api_v2 import seen
import pytest

from backend.api.v2 import (
    automatic_training, missed_evidence, routes, routing_forecast, store, synthetic_previews,
)
from backend.tests.test_api_v2 import imported, photos, server  # noqa: F401
from backend.tests.test_crosscheck_labelask_2026_12_22 import evaluate, freeze  # noqa: F401
from backend.tests.test_crosscheck_verdict import goodbad
from backend.tests.test_label_requests import (  # noqa: F401
    act, as_user, ask, give_role, missed, one, record_miss,
)
from backend.tests.test_team_server import team  # noqa: F401

NOTE = "확대해 보니 반사광입니다."


def make_good(client, base, label, **confirmed):
    return client.patch(base, headers=seen(client, base), json=dict(normalLabel=label, **confirmed))


def waits(reply, asked=0, missed=0):  # noqa: F811
    """Refused, with one number for the requests that have to be ended and one for the misses that can be confirmed."""
    assert reply.status_code == 409, reply.text
    body = reply.json()
    assert body["code"] == "good_label_waiting"
    assert body["details"] == dict(openRequests=asked, unsettledMisses=missed)
    kinds = [f"이름표 확인 요청이 열린 사진 {asked}장"] * bool(asked) + [
        f"모델이 찾지 못한 불량으로 남은 사진 {missed}장"] * bool(missed)
    rest = ("확인 요청을 먼저 결정한 뒤 양품 이름표로 지정하십시오." if asked else
            "양품 이름표로 지정해도 이 사진들은 확정할 때까지 불량으로 셉니다. 사진 수를 확인한 뒤 지정하십시오.")
    assert body["message"] == f"‘NG’ 이름표에 {', '.join(kinds)}이 있습니다. {rest}"


def confirm(client, base, request, **extra):
    as_user(client, "member")
    item = "correction/" + request["id"]
    act(client, base, item, "claim").raise_for_status()
    reply = act(client, base, item, "agree", note=NOTE, **extra)
    as_user(client, "admin")
    return reply


def other_defect(client, pid, photo):
    return next(p for p in photos(client, pid)["items"] if p["label"] == "NG" and p["id"] != photo["id"])


@pytest.mark.parametrize("before", ["OK", None])
def test_a_class_with_waiting_photos_does_not_become_the_good_label(missed, before):  # noqa: F811
    _, client, pid, base, project, photo = missed
    if before is None:  # sorting: no class is good yet
        make_good(client, base, None).raise_for_status()
    other = other_defect(client, pid, photo)
    to = "OK"
    request, = ask(client, base, other, dict(kind="label", label=to)).json()["items"]
    waits(make_good(client, base, "NG"), 1, 1)
    waits(client.patch(base, headers=seen(client, base), json=dict(name="다른 이름", normalLabel="ng")), 1, 1)
    # The number confirms the misses. It ends no request.
    waits(make_good(client, base, "NG", unsettledMisses=1), 1, 1)
    assert client.get(base).json()["name"] == "확인 요청"
    assert store.normal_label(store.read_state(project)) == before
    # Excluded photos come back with their label and their request.
    client.post(base + "/photos/exclude", json={"ids": [other["id"]]}).raise_for_status()
    waits(make_good(client, base, "NG"), 1, 1)
    client.post(base + "/photos/restore", json={"ids": [other["id"]]}).raise_for_status()
    confirm(client, base, request).raise_for_status()
    waits(make_good(client, base, "NG"), 0, 1)


def test_the_change_goes_once_every_photo_is_settled(missed):  # noqa: F811
    _, client, pid, base, project, photo = missed
    other = other_defect(client, pid, photo)
    asked, = ask(client, base, photo, dict(kind="label", label="OK")).json()["items"]
    waits(make_good(client, base, "NG"), 1, 1)
    confirm(client, base, asked).raise_for_status()
    open_, = ask(client, base, one(client, base, other["id"]), dict(kind="label", label="OK")).json()["items"]
    waits(make_good(client, base, "NG"), 1)
    client.post(f"{base}/label-requests/{open_['id']}/withdraw", json={}).raise_for_status()
    make_good(client, base, "NG").raise_for_status()
    assert store.normal_label(store.read_state(project)) == "NG"


def test_a_class_without_waiting_photos_changes_as_before(missed):  # noqa: F811
    _, client, _, base, project, _ = missed
    client.post(base + "/labels", json={"name": "긁힘"}).raise_for_status()
    make_good(client, base, "OK").raise_for_status()  # the good label it already has
    make_good(client, base, "긁힘").raise_for_status()
    assert store.normal_label(store.read_state(project)) == "긁힘"
    make_good(client, base, None).raise_for_status()
    make_good(client, base, "OK").raise_for_status()


def test_a_name_that_means_good_is_the_same_act_without_a_recorded_role(missed):  # noqa: F811
    _, client, _, base, project, _ = missed
    with store.transaction(project) as state:
        state.update(explicit_roles=False, normal_label=None, normal_aliases=[])
    rename = lambda new: client.patch(base + "/labels", params={"label": "NG"}, json={"name": new})  # noqa: E731
    waits(rename("good"), 0, 1)
    rename("찍힘").raise_for_status()


def test_the_number_of_misses_confirms_the_change_and_is_recorded(missed):  # noqa: F811
    _, client, pid, base, project, photo = missed
    other = other_defect(client, pid, photo)
    for number in (None, 0, 2):
        waits(make_good(client, base, "NG", unsettledMisses=number), 0, 1)
    # A miss found in the meantime changes the number: the older confirmation does not hold for it.
    with store.transaction(project) as state:
        store.add_job(state, "next", "training", last_state="done")
        state["jobs"]["next"]["frozenResults"] = dict(
            mistakes=[dict(photo=dict(id=other["id"]), photoId=other["id"], truth="NG", prediction="OK")])
    waits(make_good(client, base, "NG", unsettledMisses=1), 0, 2)
    assert store.normal_label(store.read_state(project)) == "OK"
    make_good(client, base, "ng", unsettledMisses=2).raise_for_status()
    history = client.get(base + "/access").json()["history"]
    entry, = [event for event in history if event["event"] == "good_label_with_missed_defects"]
    assert entry.pop("at")
    assert entry == dict(event="good_label_with_missed_defects", actor="admin", label="NG", previous="OK",
                         unsettledMisses=2, photoIds=sorted([photo["id"], other["id"]]))


@pytest.mark.parametrize("role, allowed", [("labeller", False), ("inspector", False), ("manager", True)])
def test_only_who_may_change_the_good_label_may_confirm_the_number(missed, role, allowed):  # noqa: F811
    app, client, _, base, project, _ = missed
    give_role(app, client, base, role)
    as_user(client, "member")
    reply = make_good(client, base, "NG", unsettledMisses=1)
    assert reply.status_code == (200 if allowed else 403), reply.text
    assert store.normal_label(store.read_state(project)) == ("NG" if allowed else "OK")


def test_the_assistant_cannot_confirm_the_number():
    assert "unsettledMisses" not in routes.ProjectPatchBody.model_fields
    assert "unsettledMisses" in routes.ConfirmedProjectPatch.model_fields


# ---------------------------------------------------------------- what stays true after the confirmed change

@pytest.fixture
def made_good(missed):  # noqa: F811
    """The defect class has the good role now. One of its four photos is a miss that nobody has settled."""
    _, client, _, base, _, _ = missed
    make_good(client, base, "NG", unsettledMisses=1).raise_for_status()
    return missed


def check(client, base, photo):
    return client.get(f"{base}/label-requests/photo/{photo['id']}").json()


def test_the_miss_stays_a_defect_until_two_people_settle_it(missed, evaluate):  # noqa: F811
    _, client, _, base, project, photo = missed
    freeze(project)
    make_good(client, base, "NG", unsettledMisses=1).raise_for_status()
    pid = photo["id"]
    assert check(client, base, photo)["missed"]
    report, state = evaluate(project)
    assert report["recordedMisses"]["total"] == 1 and missed_evidence.flag(state["photos"][pid], "count")
    live = store.read_state(project)
    used = missed_evidence.trainable(project, missed_evidence.overlay(project, live))
    assert set(live["photos"]) - set(used["photos"]) == {pid}
    assert set(missed_evidence.left_out(project, used)) == {pid}
    # A second person looks at the photo and agrees that it is good. Its label stays the same.
    request, = ask(client, base, one(client, base, pid), dict(kind="label", label="NG")).json()["items"]
    confirm(client, base, request, reducedScale=18).raise_for_status()
    done = check(client, base, photo)
    assert not done["missed"] and done["request"]["reducedScale"] == 18
    assert evaluate(project)[0]["recordedMisses"]["total"] == 0
    live = store.read_state(project)
    assert missed_evidence.trainable(project, missed_evidence.overlay(project, live))["photos"].keys() == live["photos"].keys()


def test_the_misses_of_a_model_that_only_sorted_stay_too(missed, evaluate):  # noqa: F811
    """Its answers are read under the good label of today and recorded."""
    _, client, _, base, project, photo = missed
    other = next(pid for pid, row in store.read_state(project)["photos"].items()
                 if row["label"] == "NG" and pid != photo["id"])
    make_good(client, base, None).raise_for_status()
    freeze(project)  # an input without a good label
    make_good(client, base, "OK").raise_for_status()
    with store.transaction(project) as state:
        store.add_job(state, "sorter", "training", last_state="done",
                      manifestDigest=state["jobs"]["model"]["manifestDigest"], frozenResults=dict(
                          split="test", total=1, mistakes=[
                              dict(photo=dict(id=other), photoId=other, truth="NG", prediction="OK")]))
    waits(make_good(client, base, "NG"), 0, 2)
    make_good(client, base, "NG", unsettledMisses=2).raise_for_status()
    assert check(client, base, dict(id=other))["missed"] and check(client, base, photo)["missed"]
    make_good(client, base, "OK").raise_for_status()
    waits(make_good(client, base, "NG"), 0, 2)  # stored once, not counted twice


def test_the_miss_is_no_source_for_synthetic_defects(made_good, monkeypatch):
    _, client, pid, base, project, photo = made_good
    monkeypatch.setattr(synthetic_previews, "_training_ids", lambda project, state: set(state["photos"]))
    other = other_defect(client, pid, photo)
    page = client.post(base + "/photo-search", json=dict(syntheticSources=True, withIds=True)).json()
    assert set(page["ids"]) == {p["id"] for p in photos(client, pid)["items"] if p["label"] == "NG"} - {photo["id"]}
    assert page["synthetic"]["good"] == 3
    preview = lambda source: client.post(base + "/synthetic", json=dict(  # noqa: E731
        photoId=source["id"], options=dict(size=[8, 12])))
    refused = preview(photo)
    assert (refused.status_code, refused.json()["code"]) == (422, "good_photo_required")
    assert refused.json()["message"] == "검토된 양품을 선택하십시오."
    assert preview(other).status_code == 200


def test_the_forecast_counts_the_miss_as_a_labelled_defect(missed):  # noqa: F811
    _, client, _, base, project, _ = missed
    assert routing_forecast.labelled_defects(project, store.read_state(project)) == 4
    make_good(client, base, "NG", unsettledMisses=1).raise_for_status()
    assert routing_forecast.labelled_defects(project, store.read_state(project)) == 5  # four OK and the miss


def test_the_search_does_not_plan_with_the_miss_as_its_good_validation_photo(made_good, monkeypatch):
    _, client, pid, _, project, photo = made_good
    monkeypatch.setattr(routes, "_training_profile", lambda request: "product")
    monkeypatch.setattr(automatic_training, "from_nothing", lambda *args: None)
    monkeypatch.setattr(store, "assign_splits", lambda state: None)
    other = other_defect(client, pid, photo)
    defect = next(p["id"] for p in photos(client, pid)["items"] if p["label"] == "OK")

    def plans(*validation):
        with store.transaction(project) as state:
            for photo_id, row in state["photos"].items():
                row["split"] = "val" if photo_id in validation else "train"
        return len(automatic_training.candidates(None, project, 4))

    assert plans(other["id"], defect) == 4
    assert plans(photo["id"], defect) == 0


def test_a_wrong_first_choice_can_be_corrected_and_its_miss_settled_honestly(team):  # noqa: F811
    """The good label was chosen wrongly and one evaluation recorded a good photo as a missed defect. One person alone
    corrects the choice; a second one confirms that the photo is good."""
    app, client = team
    as_user(client, "admin")
    pid, base, project = goodbad(app.state.core, client, "처음 선택")
    imported(client, pid, per_label=4)
    give_role(app, client, base, "labeller")
    make_good(client, base, "NG").raise_for_status()
    photo = next(p for p in photos(client, pid)["items"] if p["label"] == "OK")
    record_miss(project, photo["id"], prediction="NG", truth="OK")
    # Until the choice is corrected the only proposal is the wrong label.
    good = dict(kind="label", label="OK")
    assert good not in check(client, base, photo)["proposals"]
    refused = make_good(client, base, "OK")
    assert refused.status_code == 409 and refused.json()["details"] == dict(openRequests=0, unsettledMisses=1)
    make_good(client, base, "OK", unsettledMisses=1).raise_for_status()
    shown = check(client, base, photo)
    assert shown["missed"] and good in shown["proposals"]
    request, = ask(client, base, one(client, base, photo["id"]), good).json()["items"]
    confirm(client, base, request).raise_for_status()
    assert not check(client, base, photo)["missed"]
    state = store.read_state(project)
    assert state["photos"][photo["id"]]["label"] == store.normal_label(state) == "OK"
    make_good(client, base, "NG").raise_for_status()  # nothing waits any more


@pytest.mark.parametrize("scale", [18, 100, None])
def test_a_defect_made_good_on_a_reduced_photo_says_so(missed, scale):  # noqa: F811
    _, client, _, base, project, photo = missed
    request, = ask(client, base, photo, dict(kind="label", label="OK")).json()["items"]
    assert request["reducedScale"] is None
    confirm(client, base, request, **({} if scale is None else dict(reducedScale=scale))).raise_for_status()
    listed, = client.get(base + "/label-requests").json()["items"]
    latest = client.get(f"{base}/label-requests/photo/{photo['id']}").json()["request"]
    for shown in (listed, latest, client.get(f"{base}/label-requests/{request['id']}").json()):
        assert (shown["state"], shown["reducedScale"]) == ("confirmed", scale)
    event, = store.read_state(project)["photos"][photo["id"]]["labelCorrections"]
    assert event.get("reducedScale") == scale


def test_only_a_defect_made_good_has_the_scale(missed):  # noqa: F811
    _, client, pid, base, _, photo = missed
    client.post(base + "/labels", json={"name": "긁힘"}).raise_for_status()
    request, = ask(client, base, other_defect(client, pid, photo), dict(kind="label", label="긁힘")).json()["items"]
    assert confirm(client, base, request, reducedScale=101).status_code == 422
    as_user(client, "member")
    act(client, base, "correction/" + request["id"], "agree", note=NOTE, reducedScale=18).raise_for_status()
    assert client.get(base + "/label-requests").json()["items"][0]["reducedScale"] is None
