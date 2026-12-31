"""What the pages about two people tell (docs/rebuild/two-person-pages-2026-12-29.md): asked of the real routes."""
import json
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.api.v2 import carried, decision_records, inspection, review_queue, store
from backend.tests.test_api_v2 import create, server  # noqa: F401  (fixture)
from backend.tests.photo_shown import look
from backend.tests.test_crosscheck_verdict import decide, goodbad, held_pass, project_of, stand_in, terminal, upload
from backend.tests.test_carried_decisions import run_id
from backend.tests.test_one_verdict_at_every_exit import (  # noqa: F401  (fixture)
    SAMPLES, Case, _change, inspection_unread, passed_again, percent, rejected_elsewhere, shift,
)
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401  (fixture)
from backend.tests.test_team_server import ORIGIN, PASSWORD, login, team  # noqa: F401  (fixture)

alone = pytest.mark.nobody_signs_in


@alone
def test_where_nobody_signs_in_the_check_cannot_be_turned_on(server):  # noqa: F811
    app, api = server
    base = f"/api/v2/projects/{create(api, 'nobody signs in')}"
    settings = api.get(base + "/review/settings").raise_for_status().json()
    assert (settings["secondCheckPercent"], settings.get("secondCheckUnavailable")) == (0, review_queue.NEEDS_ACCOUNTS)
    for answer in (api.put(base + "/review/settings", json={"secondCheckPercent": 100}),
                   api.get(base + "/review/settings/raise", params={"percent": 100})):
        assert (answer.status_code, answer.json()["code"]) == (409, "second_check_needs_accounts"), answer.text
        assert "계정" in answer.json()["message"]
    assert api.get(base + "/review/settings").json()["secondCheckPercent"] == 0
    assert api.get(base + "/operations-status").raise_for_status().json()["secondCheckWithoutAccounts"] is False


@alone
def test_where_it_is_on_already_it_stays_until_it_is_turned_off_and_the_overview_says_so(server):  # noqa: F811
    app, api = server
    pid = create(api, "on since an earlier version")
    base = f"/api/v2/projects/{pid}"
    with store.transaction(project_of(app, pid)) as state:
        state["secondCheckPercent"] = 100
    told = lambda: api.get(base + "/operations-status").raise_for_status().json()["secondCheckWithoutAccounts"]  # noqa: E731
    assert told() is True
    # another switch of the same card is saved together with the value that stands
    api.put(base + "/review/settings", json=dict(secondCheckPercent=100, partCheckAllowed=False)).raise_for_status()
    assert api.get(base + "/review/settings").json()["secondCheckPercent"] == 100 and told() is True
    api.get(base + "/review/settings/raise", params={"percent": 0}).raise_for_status()
    api.put(base + "/review/settings", json={"secondCheckPercent": 0}).raise_for_status()
    assert told() is False
    assert api.put(base + "/review/settings", json={"secondCheckPercent": 100}).status_code == 409


@alone
def test_where_people_sign_in_nothing_changes(team):  # noqa: F811
    _, client = team
    admin = login(client, "admin")
    pid = client.post("/api/v2/projects", headers=admin, json=dict(name="signs in", task="classification")).json()["id"]
    path = f"/api/v2/projects/{pid}"
    assert "secondCheckUnavailable" not in client.get(path + "/review/settings").json()
    client.put(path + "/review/settings", headers=admin, json={"secondCheckPercent": 100}).raise_for_status()
    assert client.get(path + "/operations-status").json()["secondCheckWithoutAccounts"] is False


# ---------------------------------------------------------------- settled as good while the reject stands

def _listed(api, base):
    return [(i["source"], i.get("photoId") or i["item"], i.get("settled") and (i["settled"]["by"], i["settled"]["rejectedBy"]))
            for i in api.get(base + "/review/disagreements").raise_for_status().json()["items"]]


def test_a_photo_settled_as_good_stays_in_the_list_until_somebody_ends_the_reject(shift):  # noqa: F811
    case, people = shift
    manager, first, second = people["manager"], people["first inspector"], people["second inspector"]
    row = lambda: manager.get(case.run + "/photos").raise_for_status().json()["items"][0]  # noqa: E731
    _change(first, case.run, 1, "NG").raise_for_status()
    _change(second, case.run, 1).raise_for_status()   # "다른 의견으로 기록"
    assert _listed(manager, case.base) == [("inspection", "1", None)]
    _change(manager, case.run, 1, "OK", reason="먼지입니다.").raise_for_status()
    assert row()["needsReview"] and _listed(manager, case.base) == [("inspection", "1", ("admin", ["firsthand"]))]
    _change(second, case.run, 1, "OK").raise_for_status()   # the good of one more person
    assert not row()["needsReview"] and _listed(manager, case.base) == []


def test_it_leaves_when_the_reject_is_taken_back_and_one_settled_as_defect_leaves_at_once(shift):  # noqa: F811
    case, people = shift
    manager, first, second = people["manager"], people["first inspector"], people["second inspector"]
    for photo in (1, 2):
        _change(first, case.run, photo, "NG").raise_for_status()
        _change(second, case.run, photo).raise_for_status()
    _change(manager, case.run, 2, "NG", reason="긁힘입니다.").raise_for_status()
    _change(manager, case.run, 1, "OK", reason="먼지입니다.").raise_for_status()
    assert _listed(manager, case.base) == [("inspection", "1", ("admin", ["firsthand"]))]
    _change(first, case.run, 1, "OK").raise_for_status()   # who rejected it says good now
    assert _listed(manager, case.base) == []


def test_a_difference_of_the_second_check_settled_as_good_stays_too(shift):  # noqa: F811
    case, people = shift
    manager, second = people["manager"], people["second inspector"]
    _change(second, case.run, 9, "NG").raise_for_status()   # as the second person of a pass that waits
    assert _listed(manager, case.base) == [("inspection", "9", None)]
    _change(manager, case.run, 9, "OK", reason="먼지입니다.").raise_for_status()
    assert _listed(manager, case.base) == [("inspection", "9", ("admin", ["member"]))]


# ---------------------------------------------------------------- where the reject is that holds a photo

def _first(api, run):
    return api.get(run + "/photos").raise_for_status().json()["items"][0]


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("make,happen", [(Case.automatic, rejected_elsewhere), (Case.by_person, rejected_elsewhere),
                                         (Case.by_person, passed_again)])
def test_a_photo_held_by_a_reject_elsewhere_names_the_photo_of_that_reject(make, happen, reviewers, monkeypatch):  # noqa: F811
    case = make(Case(reviewers, monkeypatch))
    assert not _first(case.api, case.run).get("rejectElsewhere")
    happen(case)
    there = next(run for run in case.api.get(case.base + "/inspections").json()["items"] if run["id"] != run_id(case.run))
    for person in (case.api, case.other):
        told = _first(person, case.run)["rejectElsewhere"]
        assert (told["run"], told["photoId"], told["photoName"], told["disputed"]) == (there["id"], 1, "copy.png", False)
        assert told["runDisplayName"] == there["displayName"]
    assert not _first(case.api, f"{case.base}/inspections/{there['id']}").get("rejectElsewhere")   # it stands on its own


@pytest.mark.usefixtures("opened_release")
def test_who_gives_an_independent_opinion_is_not_told_of_it(reviewers, monkeypatch):  # noqa: F811
    """The check is on: the reject elsewhere waits for a second person, and the one who may be that person learns nothing."""
    case = Case(reviewers, monkeypatch).automatic()
    inspector, case.other = case.other, case.api   # the manager rejects; the inspector is asked for the second opinion
    rejected_elsewhere(case)
    percent(case.api, case.base, 100)
    inspector, manager = _first(inspector, case.run), _first(case.api, case.run)
    assert manager["rejectElsewhere"]["photoName"] == "copy.png"
    assert "rejectElsewhere" not in inspector or inspector["rejectElsewhere"] is None
    assert inspector["reasonCode"] == manager["reasonCode"] == "conflicting_decisions"   # today's sentence


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("passed_by_one", (False, True))
def test_a_photo_of_the_blind_sample_says_no_more_than_one_that_only_waits(passed_by_one, reviewers, monkeypatch):  # noqa: F811
    """The same picture is rejected elsewhere. The one who still owes an answer cannot tell from it which photo was drawn."""
    def drawn(name):
        return SAMPLES["a photo of the blind sample"](name)

    def waits(name):
        said = drawn(name)
        return dict(said, reason="low_confidence", fieldAssignment=dict(said["fieldAssignment"], stream="held", reason="low_confidence"))

    case, runs = Case(reviewers, monkeypatch), []
    percent(case.api, case.base, 100)
    for answer in (drawn, waits):
        case.automatic(answer)
        runs.append(case.run)
        if passed_by_one:
            decide(case.api, case.run, case.summary, 1, "OK", 0, visibleMs=600).raise_for_status()
    rejected_elsewhere(case)   # both have this picture
    sample, other = (_first(case.other, run) for run in runs)
    assert not sample.keys() - other.keys(), sorted(sample.keys() - other.keys())
    about = ("rejectElsewhere", "returnedFor", "recordedVerdict", "handoutStop", "decision", "verdict", "needsReview", "secondCheck")
    assert {key: sample.get(key) for key in about} == {key: other.get(key) for key in about}


# ---------------------------------------------------------------- what the list had to leave out

def test_the_list_says_how_many_photos_of_unreadable_inspections_it_leaves_out(shift):  # noqa: F811
    case, people = shift
    manager = people["manager"]
    today = lambda: manager.get(case.base + "/review", params=dict(summary="true", includeOtherProjects="true")).raise_for_status().json()  # noqa: E731
    before = today()
    assert before["items"] and not before.get("leftOut")
    file = case.root / "run.sqlite"
    kept = file.read_bytes()
    file.write_bytes(b"no database" * 100)
    left = today()
    pid = case.base.rsplit("/", 1)[1]
    assert not [item for item in left["items"] if item.get("run")] and left["leftOut"] == {pid: dict(inspections=1, photos=17)}
    file.write_bytes(kept)
    assert not today().get("leftOut")


@pytest.mark.usefixtures("opened_release")
def test_the_list_names_an_inspection_the_last_comparison_could_not_read(reviewers, monkeypatch):  # noqa: F811
    """Its file opens now, and every pass in it says re-check until the next comparison (``unread_runs``)."""
    case = Case(reviewers, monkeypatch).automatic()
    pid = case.base.rsplit("/", 1)[1]
    today = lambda: case.api.get(case.base + "/review?summary=true&includeOtherProjects=true").raise_for_status().json().get("leftOut")  # noqa: E731
    status = lambda: case.api.get(case.base + "/operations-status").raise_for_status().json().get("stopped")  # noqa: E731
    assert not today() and not status()
    inspection_unread(case)
    assert _first(case.api, case.run)["reasonCode"] == "inspection_unavailable"
    assert today() == {pid: dict(inspections=1, photos=1)}
    assert (status()["reason"], status()["inspections"]) == ("inspections_unreadable", [run_id(case.run)])   # where the list leads to
    carried.ask_again(store.v2_dir(case.project), run_id(case.run), read=True)
    assert _first(case.api, case.run)["verdict"] == "OK" and not today() and not status()


# ---------------------------------------------------------------- a comparison that becomes due while a photo is read

@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("act", ("the list", "a decision", "a photo of the blind sample"))
def test_a_request_that_has_the_inspection_open_waits_for_no_comparison(act, shift, monkeypatch):  # noqa: F811
    """The comparison reads the inspection, and the request had it open: both waited, and the answer was "come back"."""
    case, people = shift
    manager = people["manager"]
    if act == "a photo of the blind sample":
        case.automatic(SAMPLES[act])
    else:
        _change(people["first inspector"], case.run, 1, "NG").raise_for_status()
        _change(people["second inspector"], case.run, 1).raise_for_status()
        _change(manager, case.run, 1, "OK", reason="먼지입니다.").raise_for_status()
    row = _first(manager, case.run)
    summary, real, due = manager.get(case.run).raise_for_status().json(), inspection.photo_view, []

    def view(*args, **kwargs):
        if not due:
            due.append(carried.ask_again(store.v2_dir(case.project), "ledger"))
        return real(*args, **kwargs)
    monkeypatch.setattr(inspection, "photo_view", view)
    began = time.monotonic()
    answer = decide(manager, case.run, summary, 1, "NG", row["decisionRevision"], seen=False) if act == "a decision" else (
        manager.get(case.run + "/photos"))
    assert answer.status_code == 200 and due, answer.text
    assert time.monotonic() - began < carried.START_WAIT_SECONDS
    assert _first(manager, case.run)["decision"] == ("NG" if act == "a decision" else row.get("decision"))


@pytest.mark.usefixtures("opened_release")
def test_who_holds_the_project_does_not_wait_for_a_comparison_that_needs_it(reviewers, monkeypatch):  # noqa: F811
    case = Case(reviewers, monkeypatch).automatic()
    with store.project_lock(case.project):
        carried.ask_again(store.v2_dir(case.project), "ledger")
        began = time.monotonic()
        assert not carried.compare(case.project) and time.monotonic() - began < carried.LINE_WAIT_SECONDS
    assert _first(case.api, case.run)["verdict"] == "OK"


# ---------------------------------------------------------------- a record that nobody can read

@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("damage", (lambda body: body.replace(b"part.png", b"p\xffrt.png"), lambda body: body[:-1] + b",}"),
                         ids=("no UTF-8", "a trailing comma"))
@pytest.mark.parametrize("make", (Case.automatic, Case.by_person))
def test_a_photo_whose_record_cannot_be_read_asks_nobody_and_the_server_restores_it(make, damage, reviewers, monkeypatch):  # noqa: F811
    """Its page offers no verdict and no list holds it, so it says that nothing is to be done; the next request compares."""
    case, passed = make(Case(reviewers, monkeypatch)), lambda row: "OK" in (row["decision"], row["verdict"]) and not row.get("handoutStop")
    for again in range(2):   # also when the same damage comes back
        assert passed(_first(case.api, case.run)), again
        with decision_records.connection(store.v2_dir(case.project)) as db:
            whole, = db.execute("select cast(body as blob) from mes.decisions where id=?", (case.id,)).fetchone()
            db.execute("update mes.decisions set body=cast(? as text) where id=?", (damage(whole), case.id))
        row = _first(case.api, case.run)
        assert row["handoutStop"]["code"] == row["reasonCode"] == "record_behind" and not row.get("settledPassAsks")
        assert "지금 할 일은 없습니다" in row["handoutStop"]["message"] and "다시 판정해야" not in row["reasonMessage"]
        assert passed(_first(case.api, case.run)), again
        with decision_records.connection(store.v2_dir(case.project)) as db:
            now, = db.execute("select body from mes.decisions where id=?", (case.id,)).fetchone()
        assert json.loads(now)["verdict"] == json.loads(whole)["verdict"] == "합격"


# ---------------------------------------------------------------- a photo that waits stands in the list of somebody who can end it

@pytest.fixture
def four(team, monkeypatch):  # noqa: F811
    """A manager and two inspectors, each with an account, on a project whose model holds every good photo for a person."""
    app, api = team
    api.headers.update(login(api, "admin"))
    pid, base, project = goodbad(app.state.core, api, "held photos")
    stand_in(monkeypatch, held_pass)
    people, ids = {}, {}
    for name, role in (("mgr", "manager"), ("first", "inspector"), ("second", "inspector")):
        app.state.accounts.create_user(name, PASSWORD)
        ids[name] = next(user["id"] for user in app.state.accounts.users() if user["username"] == name)
        people[name] = TestClient(app, base_url=ORIGIN)
        people[name].headers.update(login(people[name], name))
    plant = SimpleNamespace(app=app, admin=api, base=base, project=project, pid=pid, ids=ids, **people)
    plant.role = lambda name, role: api.put(base + "/access/assignment", json=dict(userId=ids[name], role=role)).raise_for_status()
    for name, role in (("mgr", "manager"), ("first", "inspector"), ("second", "inspector")):
        plant.role(name, role)
    yield plant
    for person in people.values():
        person.close()


def _says(api, run, decision, *, settle=None):
    look(api, run, 1)
    row, body = _first(api, run), dict(policyRevision=api.get(run).json()["policyRevision"], visibleMs=600)
    way = "settlement" if settle else "decision"
    return api.post(f"{run}/photos/1/{way}", json=dict(body, decision=decision, revision=row["decisionRevision"],
                                                       **(dict(reason=settle) if settle else dict(override=True))))


def _agrees(api, base, run, revision):
    look(api, run, 1)
    for action in ("claim", "agree"):
        api.post(base + "/review/actions", json=dict(item=f"second/inspection/{run_id(run)}-1/{revision}", action=action,
                                                     note="확인")).raise_for_status()


def _in_list(api, base, run):
    return [item for item in api.get(base + "/review?limit=100").raise_for_status().json()["items"] if item.get("run") == run_id(run)]


def _passed(row):
    return row["decision"] == "OK" and not row.get("handoutStop")


def _agreed_reject_then_passed(plant):
    """``first`` passes and ``mgr`` agrees; ``first`` rejects and ``second`` agrees; ``first`` passes again. Then the check goes off."""
    settings = lambda **values: plant.admin.put(plant.base + "/review/settings", json=values).raise_for_status()  # noqa: E731
    settings(secondCheckPercent=100, secondCheckBlind=False)
    run = upload(plant.admin, plant.base, ["part.png"])
    terminal(plant.admin, run)
    _says(plant.first, run, "OK").raise_for_status()
    _agrees(plant.mgr, plant.base, run, 1)
    _says(plant.first, run, "NG").raise_for_status()
    _agrees(plant.second, plant.base, run, 2)
    _says(plant.first, run, "OK").raise_for_status()
    settings(secondCheckPercent=0)   # by its own name: beside another setting it would have to say what was read
    return run


def test_a_good_said_before_the_agreed_reject_takes_nobody_off_the_list(four):
    """Only a good that came after an agreed reject counts toward ending it. The manager's came before, and it was taken for
    one that counts, so with the second person's role gone nobody was asked about a photo that waited."""
    run = _agreed_reject_then_passed(four)
    four.role("second", "viewer")
    row = _first(four.mgr, run)
    assert (row["verdict"], row["reasonCode"], row["settledPassAsks"]) == ("REVIEW", "conflicting_decisions", True)
    item, = _in_list(four.mgr, four.base, run)
    assert item["reason"] == "conflicting_decisions" and "지정하거나" not in item["reasonText"]
    assert not _in_list(four.first, four.base, run) and not _in_list(four.second, four.base, run)
    _says(four.mgr, run, "OK").raise_for_status()   # and what the list asks for ends it
    assert _passed(_first(four.mgr, run)) and not _in_list(four.mgr, four.base, run)


def test_when_nobody_is_left_to_say_good_the_manager_is_told_what_ends_it(four):
    """Everybody who may decide has a good that counts already: the list of the one who passed it last, a manager now, names the
    photo, says that nobody else can confirm it, and what to do."""
    run = _agreed_reject_then_passed(four)
    for name, role in (("second", "viewer"), ("mgr", "viewer"), ("first", "manager")):
        four.role(name, role)
    assert _in_list(four.admin, four.base, run) and not _in_list(four.first, four.base, run)   # the administrator can still
    accounts = four.app.state.accounts
    real = accounts.users
    accounts.users = lambda **how: [user for user in real(**how) if user["username"] != "admin"]
    try:
        item, = _in_list(four.first, four.base, run)
        row = _first(four.first, run)
    finally:
        accounts.users = real
    assert item["reason"] == row["reasonCode"] == "conflicting_decisions"
    for text in (item["reasonText"], row["handoutStop"]["message"]):
        assert "다른 사람이 없습니다" in text and "한 명 더 지정하거나" in text
    four.role("second", "inspector")
    assert _in_list(four.second, four.base, run) and not _in_list(four.first, four.base, run)


def _rejected_and_gone(plant, leaves):
    """``first`` rejects a photo, its inspection is deleted, ``first`` leaves, and ``second`` passes the same picture later."""
    old = upload(plant.admin, plant.base, ["part.png"])
    name = terminal(plant.admin, old)["displayName"]
    _says(plant.first, old, "NG").raise_for_status()
    plant.admin.post(old + "/archive").raise_for_status()
    plant.admin.delete(old).raise_for_status()
    leaves(plant)
    run = upload(plant.admin, plant.base, ["part.png"])
    terminal(plant.admin, run)
    _says(plant.second, run, "OK").raise_for_status()
    return run, name


def _switched_off(plant):
    users = plant.app.state.accounts
    administrator = next(user["id"] for user in users.users() if user["username"] == "admin")
    users.set_disabled(plant.ids["first"], True, administrator)


@pytest.mark.parametrize("leaves", (lambda plant: plant.role("first", "viewer"), _switched_off), ids=("a viewer", "switched off"))
def test_a_manager_is_told_of_a_reject_whose_inspection_is_gone_when_its_author_cannot_act(four, leaves):
    """Only its author ends such a reject. When they may not decide any more, no list held the photo."""
    run, name = _rejected_and_gone(four, leaves)
    row = _first(four.mgr, run)
    assert (row["verdict"], row["reasonCode"]) == ("REVIEW", "deleted_inspection_reject") and not row.get("rejectIsOwn")
    for person in (four.mgr, four.admin):
        item, = _in_list(person, four.base, run)
        assert item["reason"] == "deleted_inspection_reject"
        for text in (item["reasonText"], row["handoutStop"]["message"]):
            assert name in text and "first 계정" in text and time.strftime("%Y-") in text
            assert "역할을 다시 주어" in text and "불합격으로 판정" in text
    # Nobody else is told who it was.
    assert not _in_list(four.second, four.base, run) and "first" not in _first(four.second, run)["handoutStop"]["message"]
    assert _says(four.mgr, run, "NG").is_success and not _in_list(four.mgr, four.base, run)


def test_its_author_alone_is_asked_while_they_can_act(four):
    run, _ = _rejected_and_gone(four, lambda plant: None)
    assert _in_list(four.first, four.base, run) and not _in_list(four.mgr, four.base, run)
    assert "first" not in _first(four.mgr, run)["handoutStop"]["message"]
    four.role("first", "viewer")
    assert _in_list(four.mgr, four.base, run)
    four.role("first", "inspector")   # what the sentence says ends it
    _says(four.first, run, "OK").raise_for_status()
    assert _passed(_first(four.mgr, run)) and not _in_list(four.mgr, four.base, run)


def test_a_manager_settles_such_a_reject_with_a_reason(four):
    """The manager cannot settle a deleted inspection's reject on another photo."""
    run, _ = _rejected_and_gone(four, lambda plant: plant.role("first", "viewer"))
    answer = _says(four.mgr, run, "OK", settle="부품을 다시 확인했습니다.")
    assert answer.status_code == 409, answer.text
    assert answer.json()["code"] == "nothing_to_settle"
    assert answer.json()["message"] == "정리할 이견이 없습니다. 최신 판정을 다시 확인하십시오."
    assert _first(four.mgr, run)["handoutStop"]["code"] == "deleted_inspection_reject"
    assert _in_list(four.mgr, four.base, run)
