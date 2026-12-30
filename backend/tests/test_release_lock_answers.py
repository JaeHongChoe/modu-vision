"""T11 of docs/rebuild/design-release-locks-2026-12-23.md: while this release opens no automatic pass, no answer tells how
much is still missing, when it will be enough, or what would follow.

Three nets, so that a new field of this kind is caught whatever it is called: the values themselves (a number that only the
stored gate has, looked for in every answer), the names of the numbers in the answers, and the sentences in the code."""
from __future__ import annotations

import ast
import json
from pathlib import Path
import re

import pytest

from backend import release_gate
from backend.api.v2 import (
    calibration, decision_records, evidence_outlook, inspection, pass_progress, release_answers, report_cover, routes,
    routing_forecast, store,
)
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.test_crosscheck_verdict import stand_in, stored_evaluation_pass, terminal, upload  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401  (fixture)
from backend.tests.test_field_evidence import config as field_config
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

BACKEND = Path(__file__).resolve().parents[1]
MARK = 7777   # so many are missing: no other number of the project is this one
SEEN = re.compile(r"(?<![\d.])7,?777(?![\d.])")
REENTRY = dict(since=1., caught=3, missed=0, confirmedGood=2, additionalZeroMissDefectsNeeded=MARK)
CRITERION = dict(rule="held", minimumDefects=30, certification=dict(
    met=False, cohort=None, reason="too_few", notice=(
        f"독립 시험 불량은 3장이며 최소 {MARK:,}장이 필요합니다. 시험 사진은 앞으로 추가해 이름표를 확인한 사진으로 채웁니다. "
        f"시험 불량이 {MARK:,}장 이상 모인 뒤 새로 학습해 주십시오.")))
POLICY = dict(automaticPassSuspended=True, reviewThreshold=.5, defectThreshold=.5, reason="miss_bound_exceeded",
              fieldReason="miss_bound_exceeded", independentDefects=3, independentMisses=0, missRateTarget=.05,
              additionalZeroMissDefectsNeeded=MARK, reentryEvidence=REENTRY, passCriterion=CRITERION)


@pytest.fixture(autouse=True)
def as_shipped(monkeypatch):
    monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", False)
    monkeypatch.setattr(release_gate, "LINE", False)


def holding(value):
    """The paths of what a value must not hold."""
    def walk(value, path):
        if isinstance(value, dict):
            for key, inner in value.items():
                yield from walk(inner, f"{path}.{key}")
        elif isinstance(value, (list, tuple)):
            for inner in value:
                yield from walk(inner, path + "[]")
        elif not isinstance(value, bool) and SEEN.search(str(value)):
            yield path
    return sorted(set(walk(value, "")))


# ---------------------------------------------------------------- by value: every answer of a project with stored gates

def _held(name):
    config = field_config("model")
    return dict(prediction="OK", confidence=.99, verdict="REVIEW", reason="redesignation_confirmation_required", heldModelGood=True,
                passCriterion=CRITERION, fieldAssignment=dict(
                    key=config["key"], config=config, bundle="b", group=None, stream="held", excluded=False, wouldPass=True,
                    photoScore=.98, rejected=False, suspended=True, reason="redesignation_confirmation_required",
                    reentryEvidence=REENTRY))


@pytest.fixture
def stored(reviewers, monkeypatch):  # noqa: F811
    """An inspection whose policy, sample assignment and criterion were kept with the numbers of an earlier version."""
    case = exits.Case(reviewers, monkeypatch)
    stand_in(monkeypatch, _held)
    real = inspection.run_policy
    monkeypatch.setattr(inspection, "run_policy", lambda *args, **known: dict(real(*args, **known) or {}, **POLICY))
    case.run = upload(case.api, case.base, ["part.png"])
    case.summary = terminal(case.api, case.run)
    with store.transaction(case.project) as state:
        state["designationHistory"] = [dict(row, passCriterion=CRITERION) for row in state["designationHistory"]]
    with inspection.connection(case.root) as db:
        assert MARK == inspection.stored_values.run_spec(db)["policy"]["additionalZeroMissDefectsNeeded"]
    with decision_records.connection(store.v2_dir(case.project)) as db:
        assert SEEN.search(db.execute("select body from mes.decisions where id=?", (case.id,)).fetchone()[0])
    return case


FILES = ("/decisions?format=csv", "/decisions?format=jsonl", "/decision-search?verdict=재검&format=csv",
         "/decision-search?verdict=재검&format=jsonl", "/review?summary=true")


def every_answer(case):
    """``{path: text}`` of every GET of the project that answers."""
    core = case.api.app.state.core
    known = dict(project_id=case.base.rsplit("/", 1)[1], model_id="model", inspection_id=exits.run_id(case.run),
                 run_id=exits.run_id(case.run), job_id=exits.run_id(case.run), jid=exits.run_id(case.run), photo_id="1", pid="1",
                 decision_id=case.id)
    found = {}
    paths = [path for path, ways in core.openapi()["paths"].items()
             if "get" in ways and "{project_id}" in path and not re.search(r"image|thumbnail|heatmap|stream|events|explanation", path)]
    for path in paths:
        if set(re.findall(r"{(\w+)(?::\w+)?}", path)) <= known.keys():
            answer = case.api.get(re.sub(r"{(\w+)(?::\w+)?}", lambda name: known[name[1]], path))
            if answer.status_code == 200:
                found[path] = answer.content.decode("utf-8", "replace")
    for path in FILES:
        found[path] = case.api.get(case.base + path).raise_for_status().content.decode("utf-8")
    return found


def test_no_answer_holds_a_number_that_a_stored_gate_still_needed(stored, monkeypatch):
    said = every_answer(stored)
    assert {path for path, text in said.items() if SEEN.search(text)} == set()
    assert len(said) > 40, sorted(said)
    # What people confirmed and missed stays, and the emptied place says why.
    row, = stored.api.get(stored.base + "/decisions").raise_for_status().json()["items"]
    assert row["fieldAssignment"]["reentryEvidence"] == dict(
        REENTRY, additionalZeroMissDefectsNeeded=None, notShown=release_gate.AUTOMATIC_PASS_CODE)
    # The same walk sees the number wherever it is not taken out: it looks in the right places.
    monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", True)
    monkeypatch.setattr(release_gate, "LINE", True)
    opened = {path for path, text in every_answer(stored).items() if SEEN.search(text)}
    assert {"/decisions?format=csv", "/decisions?format=jsonl"} <= opened and len(opened) >= 6, sorted(opened)


def test_what_is_stored_stays_as_it_was(stored):
    before = json.dumps(POLICY, sort_keys=True)
    every_answer(stored)
    release_answers.public(POLICY)
    assert json.dumps(POLICY, sort_keys=True) == before
    with decision_records.connection(store.v2_dir(stored.project)) as db:
        assert SEEN.search(db.execute("select body from mes.decisions where id=?", (stored.id,)).fetchone()[0])


# ---------------------------------------------------------------- by value: what is computed for an answer

GATE = dict(POLICY, fieldConfig=dict(field_config("model"), target=.05, percent=5), fieldEvidence=dict(lastChange=None),
            verified=False, effectiveThreshold=.5)


def test_the_evidence_and_the_policy_of_a_model_leave_without_it():
    view = routes._evidence_view("model", GATE, .05)
    assert holding(view) == [] and view["additionalZeroMissDefectsNeeded"] is None
    assert (view["independentDefects"], view["independentMisses"]) == (3, 0)
    assert holding(release_answers.public(dict(validationPolicy=GATE))) == []


@pytest.mark.parametrize("reason", ["too_few", "validation_only", "other_criterion", None])
def test_the_progress_the_forecast_and_the_calibration_have_no_road_to_an_open_pass(reason):
    routed = dict(photos=9, reviewed=MARK)
    forecast = routing_forecast.told(dict(
        remedy="photos", defectPhotosToAdd=MARK, fastest=["photos"],
        stored=dict(minimum=MARK, needed=MARK, certification=dict(reason=reason, notice=CRITERION["certification"]["notice"])),
        field=dict(needed=MARK, defects=3)))
    assert holding(forecast) == [] and forecast["fastest"] == [] and forecast["field"]["defects"] == 3
    adjusted = calibration.told(dict(before=dict(opened=routed, held=dict(photos=9)), after=dict(opened=routed, held=dict(photos=9))))
    assert holding(adjusted) == [] and adjusted["before"]["held"] == dict(photos=9)
    assert {forecast["notShown"], adjusted["notShown"]} == {release_gate.AUTOMATIC_PASS_CODE}


def test_the_first_page_of_a_report_draws_only_what_people_confirmed():
    stored_facts = dict(CRITERION, minimumDefects=MARK, facts=dict(split="test", defects=36, missed=1))
    for evidence in (GATE, dict(GATE, reason="redesignation_confirmation_required")):
        chart = report_cover.evidence_chart(stored_facts, evidence)
        assert holding([[bar.text, bar.segments, bar.scale, bar.mark] for bar in chart.bars]) == []
        assert not any(bar.mark for bar in chart.bars) and "필요" not in chart.axis + str(chart.legend)
        assert release_gate.AUTOMATIC_PASS_MESSAGE in chart.note
        assert holding([report_cover.held_reason(evidence["reason"], REENTRY)]) == []
    line = report_cover.stored_line(stored_facts)
    assert not SEEN.search(line) and "36장 중 놓친 불량 1장" in line
    assert report_cover.lock_rows([]) == [["이번 버전", release_gate.AUTOMATIC_PASS_MESSAGE]]
    assert report_cover.lock_rows([["보류 사유", release_gate.AUTOMATIC_PASS_MESSAGE]]) == []


def test_the_outlook_names_the_lock_instead_of_a_number_and_no_later_version():
    known = evidence_outlook.Evidence(state="photos_wait", waiting=3)
    lock = evidence_outlook.NoPlan(why="not_in_this_version")
    assert evidence_outlook.plan(GATE, None, known) == evidence_outlook.first_pass_yield(GATE, None, known) == lock
    assert evidence_outlook.EVIDENCE_FROM[lock.why] == release_gate.AUTOMATIC_PASS_MESSAGE


@pytest.mark.parametrize("notice,left", [
    (CRITERION["certification"]["notice"], "독립 시험 불량은 3장입니다."),
    ("독립 시험 불량은 3장이며 같은 부품을 한 번씩 세면 2건입니다. 최소 30건이 필요합니다. 시험 사진은 앞으로 추가해 이름표를 확인한 "
     "사진으로 채웁니다. 서로 다른 부품의 시험 불량이 30건 이상 모인 뒤 새로 학습해 주십시오.",
     "독립 시험 불량은 3장이며 같은 부품을 한 번씩 세면 2건입니다."),
    ("독립 시험 불량이 부족합니다. (최소 30장)", "독립 시험 불량이 부족합니다."), (None, None)])
def test_a_stored_sentence_keeps_the_count_and_loses_the_number_to_reach(notice, left):
    assert release_answers.without_minimum(notice) == left


def test_with_the_value_open_every_answer_is_as_it_was(monkeypatch):
    monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", True)
    assert release_answers.public(POLICY) is POLICY and release_answers.record(POLICY) is POLICY
    assert report_cover.lock_rows([]) == []


# ---------------------------------------------------------------- by name: a new number of this kind is looked at first

ROAD = re.compile(r"needed|remaining|toadd|fastest|fieldbase|^need$|^opened$|required|daysl|dayshigh", re.I)
# Emptied while the pass is closed (above, and in the tests of each answer).
EMPTIED = {"HeldOutOutlook.need", "OperatingEvidence.additionalZeroMissDefectsNeeded", "ReentryEvidence.additionalZeroMissDefectsNeeded",
           "PassCondition.required", "PassCondition.remaining", "PassPace.remaining", "PassPace.days", "PassPace.daysLow",
           "PassPace.daysHigh", "RoutingForecast.defectPhotosToAdd", "RoutingForecast.fastest", "StoredEvidence.needed",
           "FieldEvidence.needed", "PassProgress.fieldBase", "PassProgress.opened", "CalibrationOutcome.opened", "SweepPoint.opened"}
# About something else, one reason each.
OTHER = {
    "DriftWatch.required": "photos that the comparison of recent photos takes",
    "PrelabelCalibrationResponse.photosNeeded": "proposals of labels",
    "ReaderCalibration.requiredAuditPasses": "text reading, which has no automatic pass",
    "Seen.neededScale": "how large a photo is shown to the eye", "Seen.shareSeenAtNeededScale": "the same",
    "SheetEvidence.requiredParts": "the frozen evaluation sheet, by which a person decides to extend the use",
    "ModelResponse.evaluationRequired": "photos nobody evaluated", "ModelResultsResponse.evaluationRequired": "the same",
    "ServerCertificate.daysLeft": "the certificate", "UsersOverview.passwordChangeRequired": "accounts",
    "LineOriginalStatus.daysToLimit": "disk space", "InspectionPace.remainingSeconds": "a running inspection",
    "TimeEstimate.remainingSeconds": "a running job", "Settings.remainingMs": "the time a line leaves for an answer",
}


def test_every_number_with_such_a_name_is_emptied_or_is_about_something_else(stored):
    found = set()
    for name, schema in stored.api.app.state.core.openapi()["components"]["schemas"].items():
        for field, about in schema.get("properties", {}).items():
            kinds = {part.get("type") or ("$ref" if "$ref" in part else None) for part in (about, *about.get("anyOf", ()))}
            if ROAD.search(field) and kinds & {"integer", "number", "array", "$ref"}:
                found.add(f"{name.rpartition('__')[2]}.{field}")
    assert found - EMPTIED - OTHER.keys() == set(), "does it say when automatic pass opens? Empty it, or say here what it is about"


# ---------------------------------------------------------------- by word: no sentence of the server promises it

PROMISE = re.compile(r"자동 합격[이을은]? ?(?:열립니다|열려면|열 수 있|다시 허용|시작됩니다)|다시 허용합니다|이후 버전|다음 버전|자동 합격을 (?:허용한 뒤|사용하려면)"
                     r"|근거가 모일 때까지|목표 이내가 될 때까지|때까지 (?:자동 합격|합격 후보)|그때까지 자동 합격|전까지 자동 합격|자동 합격을 위해"
                     r"|자동 합격에는|자동 합격 조건을 확인")
# The first two are said only where the value is open (``release_answers.said``); the last is about restoring a backup.
LOOKED_AT = {"api/v2/pass_line.py": 1, "api/v2/model_use.py": 1, "team_restore.py": 1}


def test_no_sentence_of_the_server_says_that_it_will_open():
    found = {}
    for path in BACKEND.rglob("*.py"):
        name = path.relative_to(BACKEND).as_posix()
        if name.startswith("tests/"):
            continue
        said = [node.value for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
                if isinstance(node, ast.Constant) and isinstance(node.value, str) and PROMISE.search(node.value)]
        if said:
            found[name] = said
    assert {name: len(said) for name, said in found.items()} == LOOKED_AT, found


def test_the_progress_of_a_closed_pass_has_only_facts():
    assert pass_progress.missed_so_far(dict(GATE, independentMisses=2)) == 2
