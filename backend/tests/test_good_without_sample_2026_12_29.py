"""A line record of which the sample assignment cannot be read and no photo was kept comes to an end without a pass (R88): a
good is stored as that person's word, nobody is asked any more, and it stays a re-check at every exit."""
import json
from datetime import datetime, timezone

import pytest

from backend.api.v2 import decision_reasons, decision_records, line_inference, operation_trends, store, waiting_records
from backend.tests.test_carried_decisions import ledger, trends
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import percent
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line as earlier_line, reviewers  # noqa: F401  (fixtures)
from backend.tests.test_held_line_sample_2026_12_29 import LINE, overview, waiting
from backend.tests.test_team_server import team  # noqa: F401  (fixture)
from backend.tests.test_unmatched_records_2026_12_23 import PASS, REJECT, REVIEW, day, line_record, without_its_key

pytestmark = pytest.mark.usefixtures("opened_release")

STATED = dict(partChecked=True, note="부품을 직접 확인했습니다.")
SAID = decision_reasons.GOOD_WITHOUT_SAMPLE


@pytest.fixture
def line(earlier_line, reviewers):  # noqa: F811
    """The line record as one of today: the trends and the summary of the day count it."""
    *_, project = reviewers
    item = line_record(project) | dict(time=datetime.now(timezone.utc).isoformat())
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("update mes.decisions set at=?, body=? where id=?", (item["time"], json.dumps(item, ensure_ascii=False), LINE))
        operation_trends.record(db, item)
    return earlier_line


def damage(project, found):
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("update mes.decisions set body=json_set(body,'$.fieldAssignment',json(?)) where id=?", (json.dumps(found), LINE))


def finished(people, base, project, send):
    """Nobody is asked, no count of what waits has it, and it is a re-check wherever a verdict is shown."""
    api = people[0]
    for person in people:
        assert not waiting(person, base)
        row = ledger(person, base)[LINE]
        assert (row["verdict"], row["reasons"]) == (REVIEW, ["record_unmatched"]), row
        assert [detail["message"] for detail in row["reasonDetails"]] == [SAID], row
    assert overview(project) == 0
    assert (day(api, base)["passed"], trends(api, base)["passed"]) == (0, 0) and trends(api, base)["pending"] == 1
    for verdict, number in ((REVIEW, 1), (PASS, 0)):
        found = api.get(base + "/decision-search", params=dict(verdict=verdict)).raise_for_status().json()["items"]
        assert [row["decisionId"] for row in found].count(LINE) == number, verdict
    told = send().raise_for_status().json()
    assert told["verdict"] == REVIEW and SAID not in json.dumps(told, ensure_ascii=False)


@pytest.mark.parametrize("earlier", (False, True), ids=("first good", "the same person again"))
@pytest.mark.parametrize("check", (0, 100))
def test_a_good_ends_the_waiting_and_makes_no_pass(reviewers, line, earlier, check):  # noqa: F811
    api, other, base, project = reviewers
    url, send = line
    percent(api, base, 0)
    if earlier:
        api.put(url, json=dict(revision=0, verdict="OK")).raise_for_status()
    assert (day(api, base)["passed"], trends(api, base)["passed"]) == (1, 1)
    without_its_key(project)
    percent(api, base, check)
    assert waiting(api, base) and waiting(other, base) and overview(project) == 1
    assert (day(api, base)["passed"], trends(api, base)["passed"], trends(api, base)["pending"]) == (0, 0, 1)
    revision = int(earlier)
    bare = api.put(url, json=dict(revision=revision, verdict="OK"))
    assert (bare.status_code, bare.json()["code"]) == (422, "part_check_required")
    answer = api.put(url, json=dict(revision=revision, verdict="OK", **STATED)).raise_for_status().json()
    assert answer["verdict"] == REVIEW and [d["message"] for d in answer["reasonDetails"]] == [SAID], answer
    for _ in range(2):
        finished((api, other), base, project, send)
        _restart(project, upgrade=True, service=True)
    # Said, and there is nothing left to say again. The person's own undo asks everybody anew.
    for person in (api, other):
        assert person.put(url, json=dict(revision=revision + 1, verdict="OK", **STATED)).status_code == 409
    api.put(url, json=dict(revision=revision + 1, verdict=None)).raise_for_status()
    assert waiting(other, base) and overview(project) == 1


def test_a_reject_stays_possible_and_after_its_undo_a_person_is_asked_again(reviewers, line):  # noqa: F811
    api, other, base, project = reviewers
    url, send = line
    percent(api, base, 0)
    without_its_key(project)
    api.put(url, json=dict(revision=0, verdict="OK", **STATED)).raise_for_status()
    other.put(url, json=dict(revision=1, verdict="NG")).raise_for_status()
    assert ledger(api, base)[LINE]["verdict"] == REJECT and not waiting(api, base) and overview(project) == 0
    other.put(url, json=dict(revision=2, verdict=None)).raise_for_status()   # an undo brings no good back (``verdicts`` rule 6)
    assert waiting(api, base) and overview(project) == 1
    api.put(url, json=dict(revision=3, verdict="OK", **STATED)).raise_for_status()
    finished((api, other), base, project, send)


@pytest.mark.parametrize("found", (7, "text", [], {}, [1]))
def test_an_assignment_that_is_no_object_is_decided_on_the_part_by_the_same_rule(reviewers, line, found):  # noqa: F811
    api, other, base, project = reviewers
    url, send = line
    percent(api, base, 0)
    damage(project, found)
    assert line_inference.confirmation_basis(line_record(project)) == "part"
    assert waiting(other, base)
    api.put(url, json=dict(revision=0, verdict="OK", **STATED)).raise_for_status()
    finished((api, other), base, project, send)
    other.put(url, json=dict(revision=1, verdict="NG")).raise_for_status()
    assert ledger(api, base)[LINE]["verdict"] == REJECT


def test_the_query_and_the_program_ask_the_same(reviewers, line):  # noqa: F811
    _, _, _, project = reviewers
    whole = line_record(project)
    last = [None, 7, {}, dict(act=None), dict(act=dict(kind="decide")), dict(act=dict(kind="decide", sampleUnreadable=True)),
            dict(act=dict(kind="decide", sampleUnreadable=1)), dict(act=dict(kind="undo"))]
    with decision_records.connection(store.v2_dir(project)) as db:
        for found in (whole["fieldAssignment"], None, 7, {}, dict(stream="held"), json.dumps(whole["fieldAssignment"]), [1],
                      dict(whole["fieldAssignment"], key="none"), dict(whole["fieldAssignment"], group=3)):
            for human in ("OK", "NG", None):
                for entry in last:
                    item = dict(whole, fieldAssignment=found, humanVerdict=human, overrideHistory=[entry])
                    basis, good = db.execute(f"select {line_inference.BASIS_SQL}, {waiting_records.GOOD_WITHOUT_SAMPLE} "
                                             "from (select ? as body)", (json.dumps(item),)).fetchone()
                    assert basis == line_inference.confirmation_basis(item)
                    assert decision_records.good_without_sample(item) is bool(
                        good and decision_records.sample_unreadable(item)), item
                    for verdict in ("합격", "재검", "불합격"):
                        body = json.dumps(dict(item, verdict=verdict))
                        asked, = db.execute(f"select {waiting_records.line_asked()} from (select ? as body)", (body,)).fetchone()
                        assert waiting_records.asks(json.loads(body)) is bool(asked), body
