"""What the comparison of the customer journey accepts as the closed release's own words, by the values.

``closed_release_answers.json`` holds parts of real answers: the published version after a training on synthetic photos, and
the present version after the update of that installation (docs/rebuild/customer-life-2026-12-30.md)."""
from copy import deepcopy
import json
from pathlib import Path
import random
from types import SimpleNamespace

import pytest

from backend.api.v2 import verdict
from scripts.acceptance import customer_api

ANSWERS = json.loads((Path(__file__).parent / "fixtures/closed_release_answers.json").read_text(encoding="utf-8"))
PROJECT = "/projects/project1"
MODEL = PROJECT + "/models/job_model1"
COUNTS = {f".validationPolicy.{name}" for name in (
    "counts.missed", "counts.review", "counts.reviewDefect", "counts.reviewGood", "independentMisses")}
REFUSED = {   # the list of the hosted run 52613434574
    "/projects": {".items[]" + field for field in COUNTS},
    PROJECT: COUNTS,
    PROJECT + "/review/settings": COUNTS,
    PROJECT + "/operations-status": {".lineKeys.length"},
    MODEL + "/results": COUNTS | {".operatingEvidence." + name for name in ("caught", "independentMisses", "validationMisses")},
    MODEL + "/routing-forecast": {".field", ".stored.minimum", ".stored.needed"},
    MODEL + "/evaluation-charts": {".preview.currentThreshold", ".preview.sweep[].opened"},
}


@pytest.fixture
def compared(tmp_path, monkeypatch, capsys):
    """``read(step, answers)``: the lines that refuse something when the server of that step gives these answers."""
    paths = list(ANSWERS["before"])
    before = tmp_path / "before"
    before.mkdir()
    for name, value in dict(urls=["/api/v2" + path for path in paths], events=[], sorted={}).items():
        (before / name).write_text(json.dumps(value), encoding="utf-8")
    for i, path in enumerate(paths):
        (before / str(i)).write_text(json.dumps(ANSWERS["before"][path]), encoding="utf-8")
        (before / f"{i}.status").write_text("200", encoding="utf-8")

    def read(step, answers, line=False):
        def get(path):
            return dict(line=dict(offered=line)) if path == "/capabilities" else deepcopy(answers[path])

        def http(url, timeout):
            body = get(url.removeprefix("/api/v2"))
            return SimpleNamespace(status_code=200, content=json.dumps(body).encode(), json=lambda: body)
        for name, value in dict(root=tmp_path, step=step, get=get, verify_passes=lambda copies: None, expected_copies=dict,
                                api=SimpleNamespace(origin="", http=SimpleNamespace(get=http))).items():
            monkeypatch.setattr(customer_api, name, value, raising=False)
        capsys.readouterr()
        customer_api.snapshot("before", False)
        return [row for row in capsys.readouterr().out.splitlines() if row.startswith("FAILED")]
    return read


def test_the_answers_hold_every_key_that_the_hosted_run_refused():
    for path, fields in REFUSED.items():
        assert fields <= set(customer_api.changes(ANSWERS["before"][path], ANSWERS["compare"][path])), path


def test_an_update_and_a_restore_that_say_the_same_pass(compared):
    for step in ("compare", "restore-1", "restore-2"):
        assert compared(step, ANSWERS["compare"]) == []


@pytest.mark.parametrize("step", ["return", "reinstall"])
def test_the_rules_belong_to_the_update_and_the_restore_only(compared, step):
    failed = "\n".join(compared(step, ANSWERS["compare"]))
    for fields in REFUSED.values():
        assert all(field in failed for field in fields)


SPOILED = {
    "a miss that no defect accounts for": (
        "/results", lambda a: a["validationPolicy"]["counts"].update(missed=2), ".validationPolicy.counts.missed"),
    "the published counts are gone": (
        "/results", lambda a: a["validationPolicy"].pop("heldCounts"), ".validationPolicy.counts.missed"),
    "a measured miss": (
        "/results", lambda a: a["validationPolicy"].update(independentMisses=1), ".validationPolicy.independentMisses"),
    "the model has a pass line": (
        "/results", lambda a: a["validationPolicy"].update(noPassLine=False), ".operatingEvidence.caught"),
    "a caught defect": ("/results", lambda a: a["operatingEvidence"].update(caught=3), ".operatingEvidence.caught"),
    "a lost defect": (
        "/results", lambda a: a["operatingEvidence"].update(independentDefects=9), ".operatingEvidence.independentDefects"),
    "a number that is still missing": (
        "/routing-forecast", lambda a: a["stored"].update(needed=0), ".stored.needed"),
    "nothing says why": ("/routing-forecast", lambda a: a.update(notShown=None), ".field"),
    "another threshold": (
        "/evaluation-charts", lambda a: a["preview"].update(currentThreshold=.7), ".preview.currentThreshold"),
    "a threshold that hides a miss": (
        "/evaluation-charts", lambda a: a["preview"]["sweep"][0].update(passCandidateDefects=0), ".preview.sweep[].opened"),
    "an opened pass": (
        "/evaluation-charts", lambda a: a["preview"]["sweep"][0].update(opened=dict(missed=0)), ".preview.sweep[].opened"),
}


@pytest.mark.parametrize("name, spoil, field", SPOILED.values(), ids=SPOILED)
def test_any_other_value_is_still_refused(compared, name, spoil, field):
    answers = deepcopy(ANSWERS["compare"])
    spoil(answers[MODEL + name])
    failed = [row for row in compared("compare", answers) if f"/models/*{name} " in row]
    assert any(field in row for row in failed), failed


def test_lost_line_keys_are_refused_where_the_line_is_offered(compared):
    row, = compared("compare", ANSWERS["compare"], line=True)
    assert row == "FAILED compare: /api/v2/projects/*/operations-status .lineKeys.length"


def test_a_restore_that_says_something_else_than_the_update_is_refused(compared):
    """Both answers follow the rules, so only their comparison shows it: one defect fewer called good, one more uncertain."""
    assert compared("compare", ANSWERS["compare"]) == []
    other = deepcopy(ANSWERS["compare"])
    counts = other[PROJECT]["validationPolicy"]["counts"]
    counts.update(missed=counts["missed"] - 1, reviewDefect=counts["reviewDefect"] + 1, review=counts["review"] + 1)
    row, = compared("restore-1", other)
    assert row.startswith("FAILED restore-1: /api/v2/projects/* differs from the answer after the update ")
    assert ".validationPolicy.counts.missed" in row


def test_the_two_ways_to_count_a_model_without_a_line_lose_no_photo():
    """The rule itself, on the product's functions: 1 in the place of the line and held, against the ordinary decision."""
    draw = random.Random(7)
    for _ in range(300):
        rows = [(draw.choice(("OK", "NG", "A")), draw.choice(("OK", "NG", "A")), draw.choice((0., .3, .59, .6, .61, .9, 1.)))
                for _ in range(draw.randrange(12))]
        held = verdict.validation_counts(rows, {"OK"}, 1., .6, True)
        new = dict(noPassLine=True, selectedThreshold=1, counts=verdict.called_good_counts(rows, {"OK"}, .6, .6), heldCounts=held,
                   independentMisses=None, missRateUpper95=None)
        left = dict(validationPolicy=dict(selectedThreshold=1, counts=held, independentMisses=0))
        kept = customer_api.without_line(left, dict(validationPolicy=new))["validationPolicy"]
        assert (kept["counts"], kept["independentMisses"]) == (held, 0), rows
