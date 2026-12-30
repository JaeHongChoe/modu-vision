"""R211: a pass that is a re-check now because of the watch over changes, of a reject of the same picture or of a reject nobody can
link is counted and listed as one on the overview, on 오늘, in the work lists and in what the assistant is told
(``held_now``), as the rows, files and notices say it (``test_one_verdict_at_every_exit``).

The rule for the work lists: a photo whose current verdict is 재검 is in the list of at least one person who can end that state.
A held pass of a person stays in the list of the manager, with its reason, until a statement ends the hold."""
import pytest

from backend.tests.test_carried_decisions import run_id
from backend.tests.test_crosscheck_paths import today
from backend.tests.test_crosscheck_verdict import decide, stored_evaluation_pass  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401  (fixture)
from backend.tests.test_one_verdict_at_every_exit import STATES, Case, passed_again, photo_list, rejected_elsewhere
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

# A pass that waits exists only where the automatic pass is offered: this release holds every pass of the model
# back as a re-check (``pass_candidate_held``), so the scenes of this file are built with the release opened.
pytestmark = pytest.mark.usefixtures("opened_release")

AGAIN = "a person's pass given after that reject"
UNLINKED = "a person's pass, a reject nobody can link to its photo"
HELD = "held by the drift watch"
RELEASED = "held and released since it arrived"
UNWATCHED = "the drift watch has no reference"
EARLIER = "no arrival kept"
ELSEWHERE = "the same picture rejected in another inspection"
MODELS_UNLINKED = "a reject nobody can link to its photo"


@pytest.fixture
def case(request, reviewers, monkeypatch):  # noqa: F811
    """One photo in the named state, a re-check in its row."""
    make, happen, expected = STATES[request.param]
    found = make(Case(reviewers, monkeypatch))
    found.state, found.expected, found.happened = request.param, expected, happen
    happen(found)
    # The same picture stands in the other inspection as a reject: one more photo of the day, and none that waits.
    found.others = int(happen in (passed_again, rejected_elsewhere))
    if photo_list(found) != ("재검", expected[2]):
        pytest.fail("the photo is no re-check in its row")   # not what the marks are for
    return found


each = pytest.mark.parametrize("case", [state for state in (HELD, RELEASED, UNWATCHED, EARLIER, ELSEWHERE, MODELS_UNLINKED, AGAIN, UNLINKED)], indirect=True)


def items(case, person, **query):
    return person.get(case.base + "/review", params=query).raise_for_status().json()["items"]


def its_own(case, rows):
    return [row for row in rows if str(row["id"]).endswith(case.id)
            or row.get("run") == run_id(case.run) and str(row.get("photoId")) == "1"]


@each
def test_todays_inspections_on_the_overview_count_it_as_a_recheck(case):
    assert today(case.api, case.base) == dict(inspected=1 + case.others, passed=0, failed=case.others, waiting=1)


@each
def test_the_number_of_what_is_to_do_on_the_overview_counts_it(case):
    """``지금 할 일`` adds up ``reviewCount`` of the inspections in the list."""
    runs = case.api.get(case.base + "/inspections").raise_for_status().json()["items"]
    assert sum(run["reviewCount"] for run in runs) == 1


@each
def test_the_page_of_today_has_it(case):
    shown = [row for person in (case.api, case.other) for row in items(case, person, summary="true", includeOtherProjects="true")]
    assert its_own(case, shown), [(row["kind"], row["id"]) for row in shown]


@each
def test_it_is_in_the_work_list_of_the_manager_with_its_reason(case):
    found = its_own(case, items(case, case.api, limit=500))
    assert [row.get("reason") for row in found] == [case.expected[2]]


@each
def test_it_is_in_the_work_list_of_somebody_who_can_end_it(case):
    """For a person's pass, the one who gave it (the manager here) and the one who rejected the picture; for a model's, anybody
    who may decide."""
    assert any(its_own(case, items(case, person, limit=500)) for person in (case.api, case.other))


@each
def test_the_assistant_is_told_the_totals_that_stand(case):
    """The totals of the inspection, as the model behind the assistant receives them."""
    from backend.assistant import runtime

    known = object.__new__(runtime.Runtime).compact(dict(labels={}), case.api.get(case.run).raise_for_status().json())
    counts = {name: known["counts"].get(name, 0) for name in ("OK", "NG", "REVIEW")}
    assert counts == dict(OK=0, NG=0, REVIEW=1)


@each
def test_the_filter_the_search_and_the_trends_say_the_same_number(case):
    pages = {verdict: case.api.get(case.run + "/photos", params=dict(verdict=verdict, current=True)).raise_for_status().json()
             for verdict in ("OK", "REVIEW")}
    assert {verdict: (page["total"], [row["id"] for row in page["items"]]) for verdict, page in pages.items()} == dict(
        OK=(0, []), REVIEW=(1, [1]))
    found = {verdict: [row["decisionId"] for row in case.api.get(case.base + "/decision-search", params=dict(
        verdict=verdict)).raise_for_status().json()["items"]] for verdict in ("합격", "재검")}
    assert found == {"합격": [], "재검": [case.id]}
    totals = case.api.get(case.base + "/operation-trends").raise_for_status().json()["totals"]
    assert (totals["passed"], totals["pending"]) == (0, 1)


@each
def test_the_days_of_the_change_watch_count_no_pass(case):
    """``검사량과 현재 판정``. What the model said on that day stays: only the verdict of now is another one."""
    days = case.api.get(case.base + "/drift", params=dict(days=7)).raise_for_status().json()["days"]
    mix = {}
    for day in days:
        for verdict, number in day["verdictMix"].items():
            mix[verdict] = mix.get(verdict, 0) + number
    assert mix == {"재검": 1, **({"불합격": 1} if case.others else {})}


@pytest.mark.parametrize("case", [HELD, ELSEWHERE], indirect=True)
def test_whoever_decides_it_takes_it_and_it_leaves_the_list(case):
    """The model's pass waits for anybody who may decide: they take the item and give their own word."""
    item, = its_own(case, items(case, case.other, limit=500))
    case.other.post(case.base + "/review/actions", json=dict(item=item["id"], action="claim")).raise_for_status()
    assert [row["claimedBy"] is not None for row in its_own(case, items(case, case.other, summary="true"))] == [True]
    assert not its_own(case, items(case, case.api, limit=500))   # taken: nobody else is offered it
    row, = case.other.get(case.run + "/photos").raise_for_status().json()["items"]
    decide(case.other, case.run, case.summary, 1, "NG", row["decisionRevision"], override=True).raise_for_status()
    assert not its_own(case, items(case, case.other, limit=500))
