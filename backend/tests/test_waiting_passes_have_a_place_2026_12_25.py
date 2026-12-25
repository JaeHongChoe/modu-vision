"""R211, open: a pass that is a re-check now is counted and listed as one on the overview, on 오늘, in the work lists and in what
the assistant is told. The rows, files and notices already say so (``test_one_verdict_at_every_exit``). These numbers and lists read
the stored word. Every mark is strict and comes off with the commit that builds it, the one of the holds kept with the records.

The rule for the work lists: a photo whose current verdict is 재검 is in the list of at least one person who can end that state.
A held pass of a person stays in the list of the manager, with its reason, until a statement ends the hold."""
import pytest

from backend.tests.test_carried_decisions import run_id
from backend.tests.test_crosscheck_paths import today
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401  (fixture)
from backend.tests.test_one_verdict_at_every_exit import STATES, Case, passed_again, photo_list, rejected_elsewhere
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

AGAIN = "a person's pass given after that reject"
UNLINKED = "a person's pass, a reject nobody can link to its photo"
HELD = "held by the drift watch"
OPEN = pytest.mark.xfail(strict=True, raises=AssertionError, reason="R211: read the stored word, open until the holds are kept with the records")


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


each = pytest.mark.parametrize("case", [pytest.param(state, marks=OPEN) for state in (HELD, AGAIN, UNLINKED)], indirect=True)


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
