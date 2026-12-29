"""What the pages about two people tell (docs/rebuild/two-person-pages-2026-12-29.md): asked of the real routes."""
import time

import pytest

from backend.api.v2 import carried, decision_records, inspection, review_queue, store
from backend.tests.test_api_v2 import create, server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import decide, project_of
from backend.tests.test_carried_decisions import run_id
from backend.tests.test_one_verdict_at_every_exit import (  # noqa: F401  (fixture)
    SAMPLES, Case, _change, inspection_unread, passed_again, percent, rejected_elsewhere, shift,
)
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401  (fixture)
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)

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


def test_who_holds_the_project_does_not_wait_for_a_comparison_that_needs_it(reviewers, monkeypatch):  # noqa: F811
    case = Case(reviewers, monkeypatch).automatic()
    with store.project_lock(case.project):
        carried.ask_again(store.v2_dir(case.project), "ledger")
        began = time.monotonic()
        assert not carried.compare(case.project) and time.monotonic() - began < carried.LINE_WAIT_SECONDS
    assert _first(case.api, case.run)["verdict"] == "OK"
