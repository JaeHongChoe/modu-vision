"""T10 of docs/rebuild/design-release-locks-2026-12-23.md, on the values this release ships with: a pass that an earlier
version gave by the model alone is a re-check at every exit, with its reason, and stands as a pass only where the history
is named. The states and the exits are those of ``test_one_verdict_at_every_exit``; the earlier version is the time in
which the value was open."""
from __future__ import annotations

from dataclasses import replace
import json
import re
from types import SimpleNamespace

import pytest

from backend import release_gate
from backend.api.v2 import (
    decision_records, designation, field_evidence, held_now, inspection, inspection_region, operation_trends, pass_stops, store, verdicts, watch,
)
from backend.assistant import runtime
from backend.tests import test_crosscheck_verdict as stand
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.test_api_v2_report_cover import cover_part, files
from backend.tests.test_crosscheck_paths import today
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401  (fixture)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

PASS, REVIEW = "합격", "재검"
CODE = "automatic_pass_not_offered"
SENTENCE = "이번 버전은 자동 합격을 열지 않습니다. 합격 후보는 사람이 확인합니다."


@pytest.fixture(autouse=True)
def earlier(monkeypatch):
    """``earlier(make, case)``: what an earlier version did, then this release as it ships."""
    def did(make, *args):
        with monkeypatch.context() as then:
            then.setattr(release_gate, "AUTOMATIC_PASS", True)
            then.setattr(release_gate, "LINE", True)
            return make(*args)
    monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", False)
    monkeypatch.setattr(release_gate, "LINE", False)
    return did


def _expected(make, expected):
    """The lock is the last reason: it changes only what the model alone still passed."""
    own = make in (exits.Case.automatic, exits.Case.automatic_with_region)
    return (REVIEW, REVIEW, CODE) if own and expected == (PASS, PASS, None) else expected


@pytest.mark.parametrize("state", exits.STATES)
def test_a_pass_of_an_earlier_version_reads_the_same_at_every_exit(state, reviewers, monkeypatch, earlier):  # noqa: F811
    make, happen, before = exits.STATES[state]
    case = earlier(make, exits.Case(reviewers, monkeypatch))
    case.expected, case.state = expected, _ = _expected(make, before), state
    if happen is not None:
        with monkeypatch.context() as then:   # what happened on a line is of the earlier version too
            then.setattr(release_gate, "LINE", True)
            happen(case)
    listed, handed, reason = expected
    said = {exit.__name__: exit(case) for exit in (*exits.SHOWN, *exits.HANDING_OUT)}
    wanted = {**{exit.__name__: (listed, reason) for exit in exits.SHOWN},
              **{exit.__name__: handed for exit in exits.HANDING_OUT}}
    if handed is None:
        wanted.update({exit.__name__: REVIEW for exit in exits.HANDING_OUT if exit is not exits.notice})
    assert said == wanted


def _passed_by_the_model(reviewers, monkeypatch, earlier):  # noqa: F811
    case = earlier(exits.Case.automatic, exits.Case(reviewers, monkeypatch))
    case.expected, case.state = (REVIEW, REVIEW, CODE), "the model's pass"
    return case


@pytest.mark.parametrize("happen,reason", [(None, CODE), (exits.rejected_elsewhere, verdicts.CONFLICT)], ids=["nothing else", "a reject elsewhere"])
def test_every_count_filter_and_work_list_counts_it_as_a_recheck(happen, reason, reviewers, monkeypatch, earlier):  # noqa: F811
    """The counts and lists do not ask each photo (``held_now``). What a person said of the same picture is named first."""
    case = _passed_by_the_model(reviewers, monkeypatch, earlier)
    case.happened = happen
    if happen is not None:
        happen(case)
    assert {count.__name__: count(case) for count in exits.COUNTS} == {count.__name__: REVIEW for count in exits.COUNTS}
    asked = [item for item in case.api.get(case.base + "/review").raise_for_status().json()["items"] if item["id"].endswith(case.id)]
    assert [item["reason"] for item in asked] == [reason]
    state, held = store.metadata(case.project)[0], None
    with decision_records.preview_connection(store.v2_dir(case.project)) as db:
        held = held_now.read(case.project, state, ledger=db)
    pid = int(case.id.rpartition("-")[2])
    assert held.of(exits.run_id(case.run))[pid].reason == reason
    monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", True)
    assert (held_now.read(case.project, state).of(exits.run_id(case.run)) == {}) is (happen is None)


def test_the_reason_is_the_sentence_of_the_release_and_the_stored_word_is_not_rewritten(reviewers, monkeypatch, earlier):  # noqa: F811
    case = _passed_by_the_model(reviewers, monkeypatch, earlier)
    row, = case.api.get(case.base + "/decisions").raise_for_status().json()["items"]
    assert row["handoutStop"] == dict(code=CODE, message=SENTENCE) and row["recordedVerdict"] == PASS
    with decision_records.connection(store.v2_dir(case.project)) as db:
        stored = json.loads(db.execute("select body from mes.decisions where id=?", (case.id,)).fetchone()[0])
    assert (stored["verdict"], "handoutStop" in stored) == (PASS, False)


def test_a_notice_that_was_queued_as_a_pass_leaves_as_a_recheck(reviewers, monkeypatch, earlier):  # noqa: F811
    case = _passed_by_the_model(reviewers, monkeypatch, earlier)
    decision_records.announce(case.receiver.directory, case.id)
    case.receiver.deliver(due=True)
    left = [n for n in case.receiver.sent if n.get("decisionId") == case.id]
    assert left and {n["verdict"] for n in left} == {REVIEW} and left[-1]["reasons"] == [CODE]


def test_no_number_of_an_earlier_version_sends_the_models_pass_after_another_start(reviewers, monkeypatch, earlier):  # noqa: F811
    """The number was queued as a pass and tried by the earlier version. This version opens the ledger, does not reach the
    receiver, is started again and reaches it: nothing that it sends is a pass."""
    from backend.api.v2 import notice_follow
    case = _passed_by_the_model(reviewers, monkeypatch, earlier)
    case.receiver.status = 503
    earlier(decision_records.announce, case.receiver.directory, case.id)
    earlier(lambda: case.receiver.deliver(due=True))
    assert [n["verdict"] for n in case.receiver.sent if n.get("decisionId") == case.id][-1:] == [PASS]
    tried = len(case.receiver.sent)
    for status in (503, 204, 204):   # each round is a start of its own: what the process had in its memory is gone
        notice_follow._seen.clear()
        case.receiver.status = status
        for _ in range(3):
            case.receiver.deliver(due=True)
    since = [n for n in case.receiver.sent[tried:] if n.get("decisionId") == case.id]
    assert PASS not in [n["verdict"] for n in since]
    assert since or [n for n in case.receiver.sent[tried:] if n.get("type") == "passes_changed"]   # and the receiver is told


def test_a_person_confirms_it_and_an_undo_brings_no_pass_back(reviewers, monkeypatch, earlier):  # noqa: F811
    case = _passed_by_the_model(reviewers, monkeypatch, earlier)
    answer = stand.decide(case.api, case.run, case.summary, 1, "OK", 0, visibleMs=600)
    answer.raise_for_status()
    assert answer.json()["decision"] == "OK"
    case.expected, case.state = (PASS, PASS, None), "a person's pass"
    assert exits.notice(case) == exits.sorted_folder(case) == PASS
    assert exits.decision_list(case) == exits.photo_list(case) == exits.report(case) == (PASS, None)
    taken = case.api.delete(case.run + "/photos/1/decision", params=dict(revision=1, policyRevision=case.summary["policyRevision"]))
    taken.raise_for_status()
    assert taken.json()["verdict"] != "OK" and taken.json()["decision"] != "OK"
    case.expected, case.state = (REVIEW, REVIEW, None), "a person's pass, a reject after it taken back"
    assert exits.notice(case) == exits.sorted_folder(case) == REVIEW


def test_the_lock_is_the_last_condition_and_is_about_the_models_own_pass_only():
    last, line = pass_stops.CONDITIONS[-2:]
    assert line.name == "line_offered"   # the lock of the line (``test_release_lock_line.py``)
    assert (last.name, last.asked_of) == ("release", frozenset((source, pass_stops.OWN) for source in (pass_stops.LINE, pass_stops.PHOTO)))
    assert [condition.name for condition in pass_stops.CONDITIONS].count("release") == 1
    given = pass_stops.Pass(pass_stops.PHOTO, pass_stops.OWN)
    assert last.ask(None, given) == CODE == last.ask(None, replace(given, source=pass_stops.LINE))


@pytest.mark.parametrize("closed", [True, False])
@pytest.mark.parametrize("way,reason", [("settled", watch.NO_SIGNAL), ("rename", None)])
def test_a_fresh_judgment_asks_for_the_completion_signal_before_the_lock(closed, way, reason, monkeypatch):
    """The exit of a fresh judgment (Z63): a candidate that nothing but the lock holds names what the watch lacks. ``route`` is what
    a project with a learned pass rule puts on it first."""
    monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", not closed)
    monkeypatch.setattr(designation, "stored_pass_facts", lambda *args: None)
    monkeypatch.setattr(designation, "model_criterion", lambda *args: dict(rule="stored_evaluation", reason=None))
    monkeypatch.setattr(inspection_region, "run_held", lambda *args: False)
    gate = field_evidence.hold_for_release(dict(reason=None, reviewAllNormal=False))
    result = dict(verdict="OK")
    if closed:
        assignment = dict(stream="held", suspended=True, wouldPass=True, reason=gate["reason"])
        result.update(field_evidence.route("OK", assignment), fieldAssignment=assignment)
        assert result["reason"] == "pass_candidate_held"
    recipe = dict(modelId="m", policy={}, watch=dict(publication=way))
    inspection.hold_pass(result, {}, recipe, dict(activeModelId="m"), {}, SimpleNamespace(digest="d"))
    assert (result["verdict"], result.get("reason")) == (("REVIEW", reason) if reason else
                                                         ("REVIEW", "pass_candidate_held") if closed else ("OK", None))


# ---------------------------------------------------------------- a photo inspected by this release: the places a pass
# that no person confirmed was seen at in the product (docs/rebuild/design-release-locks-2026-12-23.md, 10.4)

def _new(reviewers, monkeypatch):  # noqa: F811
    case = exits.Case(reviewers, monkeypatch).automatic()
    case.expected, case.state = (REVIEW, REVIEW, None), "held by the lock from the start"
    return case


def test_a_photo_that_only_the_model_passes_is_a_recheck_at_every_exit_count_and_filter(reviewers, monkeypatch):  # noqa: F811
    case = _new(reviewers, monkeypatch)
    shown = [exit for exit in exits.SHOWN if exit is not exits.inspection_file]   # its column of a stop is empty here
    said = {exit.__name__: exit(case) for exit in (*shown, *exits.HANDING_OUT, *exits.COUNTS)}
    assert said == {**{exit.__name__: (REVIEW, None) for exit in shown},
                    **{exit.__name__: REVIEW for exit in (*exits.HANDING_OUT, *exits.COUNTS)}}
    assert today(case.api, case.base) == dict(inspected=1, passed=0, failed=0, waiting=1)
    row, = case.api.get(case.base + "/decisions").raise_for_status().json()["items"]
    assert row["reasons"] == ["pass_candidate_held"] and [detail["message"] for detail in row["reasonDetails"]] == [SENTENCE]
    filed = exits._csv(case, case.run + "/results.csv", ("번호", "1"))
    assert (filed["자동 판정"], filed["현재 판정"], filed["사유"], filed["수정 판정"]) == (REVIEW, REVIEW, SENTENCE, "")
    assert PASS not in filed.values()


@pytest.mark.parametrize("role", ("manager", "inspector", "labeller", "viewer"))
def test_every_role_reads_the_same_recheck_in_the_list_and_the_cards(role, reviewers, monkeypatch):  # noqa: F811
    case = _new(reviewers, monkeypatch)
    users = {user["username"]: user["id"] for user in case.api.app.state.accounts.users()}
    access = case.base + "/access"
    losing = case.api.get(access).raise_for_status().json()["losingAccess"]
    case.api.put(access, json=dict(mode="assigned", losingAccess=losing)).raise_for_status()
    case.api.put(access + "/assignment", json=dict(userId=users["member"], role=role)).raise_for_status()
    row, = case.other.get(case.run + "/photos").raise_for_status().json()["items"]
    assert (row["verdict"], row["decision"]) == ("REVIEW", None)
    counts = case.other.get(case.run).raise_for_status().json()["counts"]
    assert (counts.get("OK", 0), counts.get("REVIEW", 0)) == (0, 1)
    assert case.other.get(case.run + "/photos", params=dict(verdict="OK", current=True)).raise_for_status().json()["items"] == []


def test_the_signed_report_the_home_screen_and_the_assistant_name_no_automatic_pass(reviewers, monkeypatch):  # noqa: F811
    case = _new(reviewers, monkeypatch)
    html, _, _ = files(case.api, case.api.post(case.run + "/reports"))
    numbers = dict(re.findall(r'k-label">([^<]+)</p><p class="k-value">([^<]+)</p>', cover_part(html)))
    assert numbers["확인 없이 자동 합격"] == "0장" and numbers["재검률"] == "100.0%"
    home, = [item for item in case.api.get("/api/v2/home").raise_for_status().json()["items"]
             if item["projectId"] == case.base.rsplit("/", 1)[1]]
    assert home["passAuthority"] is None and home["automaticPassHeld"] is not False and home["awaitingReviewCount"] == 1
    told = object.__new__(runtime.Runtime).compact(dict(labels={}), case.api.get(case.run).raise_for_status().json())
    assert told["counts"] == {"REVIEW": 1}


# ---------------------------------------------------------------- the rows "after 19" of 10.4: a pass of an earlier version

# No request meets a pass that was taken over before the comparison of this start has ended it (``carried.require_ready``
# answers 503 until then, ``end_carried_passes``): what is counted is the state after it, "..., compared again".
NOT_SERVED = "a pass taken over by an earlier version"


@pytest.mark.parametrize("state", [pytest.param(state, marks=exits.STILL_OPEN if state == exits.UNNAMED else ())
                                   for state in exits.STATES if state != NOT_SERVED])
def test_every_count_and_filter_follows_every_state_of_an_earlier_version(state, reviewers, monkeypatch, earlier):  # noqa: F811
    """Also a pass whose basis nobody kept, and the stops of a whole period: while the value is closed one condition holds
    them all, so no number has a pass that the lists show as a re-check."""
    make, happen, before = exits.STATES[state]
    case = earlier(make, exits.Case(reviewers, monkeypatch))
    case.expected, case.state, case.happened = _expected(make, before), state, happen
    if happen is not None:
        with monkeypatch.context() as then:
            then.setattr(release_gate, "LINE", True)
            happen(case)
    assert {count.__name__: count(case) for count in exits.COUNTS} == {count.__name__: case.expected[0] for count in exits.COUNTS}


@pytest.mark.parametrize("role", ("manager", "inspector", "labeller", "viewer"))
def test_every_role_counts_a_pass_of_an_earlier_version_as_a_recheck(role, reviewers, monkeypatch, earlier):  # noqa: F811
    case = _passed_by_the_model(reviewers, monkeypatch, earlier)
    users = {user["username"]: user["id"] for user in case.api.app.state.accounts.users()}
    access = case.base + "/access"
    losing = case.api.get(access).raise_for_status().json()["losingAccess"]
    case.api.put(access, json=dict(mode="assigned", losingAccess=losing)).raise_for_status()
    case.api.put(access + "/assignment", json=dict(userId=users["member"], role=role)).raise_for_status()

    def read(path, **params):
        return case.other.get(path, params=params).raise_for_status().json()

    summary = read(case.run)
    assert (summary["counts"].get("OK", 0), summary["counts"]["REVIEW"], summary["reviewCount"]) == (0, 1, 1)
    assert [len(read(case.run + "/photos", verdict=verdict, current=True)["items"]) for verdict in ("OK", "REVIEW")] == [0, 1]
    assert [len(read(case.base + "/decision-search", verdict=verdict)["items"]) for verdict in (PASS, REVIEW)] == [0, 1]
    listed, = [run for run in read(case.base + "/inspections")["items"] if run["id"] == exits.run_id(case.run)]
    assert (listed["counts"].get("OK", 0), listed["reviewCount"]) == (0, 1)
    trend = read(case.base + "/operation-trends")
    assert (trend["totals"]["passed"], trend["totals"]["pending"]) == (0, 1)
    assert sum(day["passed"] for day in trend["days"]) == 0


def test_the_report_and_the_assistant_count_it_as_a_recheck(reviewers, monkeypatch, earlier):  # noqa: F811
    case = _passed_by_the_model(reviewers, monkeypatch, earlier)
    html, _, _ = files(case.api, case.api.post(case.run + "/reports"))
    assert SENTENCE in cover_part(html)
    told = object.__new__(runtime.Runtime).compact(dict(labels={}), case.api.get(case.run).raise_for_status().json())
    assert told["counts"] == {"REVIEW": 1}


def _several(reviewers, monkeypatch, earlier, runs):  # noqa: F811
    """One earlier pass in each inspection; the time of each is set, the first inspection being the newest."""
    case = _passed_by_the_model(reviewers, monkeypatch, earlier)
    names = [case.id]
    for number in range(1, runs):
        again = earlier(stand.upload, case.api, case.base, ["blank.png"] * number + [f"part-{number}.png"])
        earlier(stand.terminal, case.api, again)
        names.append(f"{exits.run_id(again)}-{number + 1}")
    with decision_records.connection(store.v2_dir(case.project)) as db:
        for age, identifier in enumerate(names):
            at = f"2026-11-{20 - age:02d}T00:00:00"
            # Date the records themselves so the index and summaries read the same time.
            db.execute("update mes.decisions set at=? where id=?", (at, identifier))
        db.commit()
        while not operation_trends._fill_lookup(db):
            pass
    return case, names


def test_the_review_list_keeps_them_in_a_group_of_their_own_the_oldest_first(reviewers, monkeypatch, earlier):  # noqa: F811
    case, names = _several(reviewers, monkeypatch, earlier, 3)
    stand._STORED_EVALUATION_PASSES["on"] = False
    stand.stand_in(monkeypatch, stand.held_pass)
    new = stand.upload(case.api, case.base, ["new-0.png", "new-1.png", "new-2.png", "new-3.png", "new-4.png"])
    stand.terminal(case.api, new)
    # This release still requires a person even with a model-wide stop.
    closed = case.api.get(case.base + "/review").raise_for_status().json()
    assert not closed.get("modelStops")
    with monkeypatch.context() as when_open:
        when_open.setattr(release_gate, "AUTOMATIC_PASS", True)
        blocked = case.api.get(case.base + "/review").raise_for_status().json()
        assert not any(item["id"].removeprefix("inspection/") in names for item in blocked["items"])
    stand._STORED_EVALUATION_PASSES["on"] = True
    items = case.api.get(case.base + "/review").raise_for_status().json()["items"]
    old = [item["id"].removeprefix("inspection/") for item in items if item.get("earlierPass")]
    assert [item["id"] for item in closed["items"]] == [item["id"] for item in items]
    assert blocked["modelStops"] == [dict(projectId=case.project["id"], reason="pass_candidate_held", count=len(old), page="evidence")]
    dated = [identifier for identifier in old if identifier in names]
    assert dated == list(reversed(names))
    marks = [bool(item.get("earlierPass")) for item in items]
    assert marks == sorted(marks) and marks.count(False) == 5   # the new ones first
    today = case.api.get(case.base + "/review", params=dict(summary=True)).raise_for_status().json()
    groups = {bool(item.get("earlierPass")): item for item in today["items"] if item["kind"] == "inspection"}
    assert set(groups) == {False, True} and groups[True]["id"] == "inspection/" + names[-1]
    assert groups[True]["group"]["total"] == len(old) and today["counts"]["inspection"] == len(items)


def test_a_version_that_opens_counts_them_anew_by_itself(reviewers, monkeypatch, earlier):  # noqa: F811
    """Nothing of the lock is written beside a record: the same rows give the other answer once the value is open."""
    case = _passed_by_the_model(reviewers, monkeypatch, earlier)
    assert {count.__name__: count(case) for count in exits.COUNTS} == {count.__name__: REVIEW for count in exits.COUNTS}
    monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", True)
    case.expected = PASS, PASS, None
    assert {count.__name__: count(case) for count in exits.COUNTS} == {count.__name__: PASS for count in exits.COUNTS}


# ---------------------------------------------------------------- with the lock open: an evaluation whose files nobody measured

def _files_noted(monkeypatch, origin):
    """The stored evaluation meets the condition; ``origin`` says how the files it measured are known."""
    real = designation.pass_criterion
    facts = designation.PassFacts(split="test", defects=60, missed=0, total=120)
    facts.files = SimpleNamespace(same=True, origin=origin)
    monkeypatch.setattr(designation, "stored_pass_facts", lambda project, state, model_id: facts)
    monkeypatch.setattr(designation, "pass_criterion", lambda state, model_id, given, **known: dict(
        real(state, model_id, None, **known), **(dict(rule="stored_evaluation") if given else {})))


def test_an_evaluation_that_an_upgrade_noted_opens_no_pass_until_the_model_is_trained_again(reviewers, monkeypatch, opened_release):  # noqa: F811
    _files_noted(monkeypatch, "evaluation")
    monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", True)   # also where ``opened_release`` opens nothing
    case = exits.Case(reviewers, monkeypatch).automatic()
    stand._STORED_EVALUATION_PASSES["on"] = False
    case.expected, case.state = (PASS, PASS, None), "measured by the evaluation"
    assert exits.decision_list(case) == (PASS, None) and exits.notice(case) == exits.sorted_folder(case) == PASS
    _files_noted(monkeypatch, "upgrade")
    case.expected, case.state = (REVIEW, REVIEW, "pass_candidate_held"), "noted by an upgrade"
    assert exits.decision_list(case) == exits.photo_list(case) == (REVIEW, "pass_candidate_held")
    assert exits.notice(case) == exits.sorted_folder(case) == REVIEW
    api, _, base, _ = reviewers
    run = stand.upload(api, base, ["another.png", "part-2.png"])   # photos judged now
    stand.terminal(api, run)
    assert "OK" not in {row[0] for row in stand.rows(api, run).values()}
