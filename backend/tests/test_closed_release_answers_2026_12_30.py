"""What the comparison of the customer journey accepts as the closed release's own words, by the values.

``closed_release_answers.json`` holds parts of real answers: the published version after a training on synthetic photos, and
the present version after the update of that installation (docs/rebuild/customer-life-2026-12-30.md)."""
from copy import deepcopy
from datetime import datetime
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
    return comparison(ANSWERS["before"], tmp_path, monkeypatch, capsys)


def sent(body):
    return body.encode() if isinstance(body, str) else json.dumps(body).encode()


def comparison(published, tmp_path, monkeypatch, capsys):
    """``read(step, answers)``: the lines that refuse something when the server of that step gives these answers."""
    paths = list(published)
    before = tmp_path / "before"
    before.mkdir()
    (tmp_path / "base").write_text(PROJECT, encoding="utf-8")
    for name, value in dict(urls=["/api/v2" + path for path in paths], events=[], sorted={}).items():
        (before / name).write_text(json.dumps(value), encoding="utf-8")
    for i, path in enumerate(paths):
        (before / str(i)).write_bytes(sent(published[path]))
        (before / f"{i}.status").write_text("200", encoding="utf-8")
    # The day reports end on the day they are asked: these answers were given on their last day.
    days = [answer["days"][-1]["day"] for path, answer in published.items() if path.endswith(("/drift", "/operation-trends"))]
    if days:
        noon = datetime.fromisoformat(max(days) + "T12:00:00+00:00")
        monkeypatch.setattr(customer_api, "clock", lambda: noon)

    def read(step, answers, line=False):
        def get(path):
            return dict(line=dict(offered=line)) if path == "/capabilities" else deepcopy(answers[path])

        def http(url, timeout):
            body = get(url.removeprefix("/api/v2"))
            return SimpleNamespace(status_code=200, content=sent(body), json=lambda: body)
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
    """One defect fewer called good, one more uncertain: the sums still agree."""
    assert compared("compare", ANSWERS["compare"]) == []
    other = deepcopy(ANSWERS["compare"])
    counts = other[PROJECT]["validationPolicy"]["counts"]
    counts.update(missed=counts["missed"] - 1, reviewDefect=counts["reviewDefect"] + 1, review=counts["review"] + 1)
    rows = compared("restore-1", other)
    assert any(row.startswith("FAILED restore-1: /api/v2/projects/* differs from the answer after the update ")
               and ".validationPolicy.counts.missed" in row for row in rows), rows


def test_the_recount_of_the_photos_is_the_count_of_the_product():
    """``Evaluation.counts`` and ``missed`` against the product's own functions, on random photos of both kinds of model."""
    draw = random.Random(7)
    for _ in range(300):
        rows = [(draw.choice(("OK", "NG", "A")), draw.choice(("OK", "NG", "A")), draw.choice((0., .3, .59, .6, .61, .9, 1.)))
                for _ in range(draw.randrange(12))]
        known = object.__new__(customer_api.Evaluation)
        known.normal, known.reject = ["OK"], .6
        known.photos = [dict(defective=truth != "OK", predicted=predicted, score=score) for truth, predicted, score in rows]
        for line in (.6, .9, 1.):
            for held in (False, True):
                assert known.counts(line, held=held) == verdict.validation_counts(rows, {"OK"}, line, .6, held), rows
            assert known.missed(line) == verdict.validation_counts(rows, {"OK"}, line, .6, False)["missed"], rows
        assert known.counts(.6, called=True) == verdict.called_good_counts(rows, {"OK"}, .6, .6), rows


# Part E. Mutate one answer at a time, keeping the original snapshots untouched.
class AcceptedFault(AssertionError):
    """The comparison ran to completion but reported no difference."""


def must_refuse(compared, answers, *, step="compare", line=False):
    if not compared(step, answers, line=line):
        raise AcceptedFault("No FAILED line for the altered answer")


@pytest.mark.parametrize("where", ["project", "results_with_chart", "negative", "old_zero"])
def test_n10_a_balanced_policy_is_not_necessarily_true(compared, where):
    answers = deepcopy(ANSWERS["compare"])
    policy = answers[PROJECT if where == "project" else MODEL + "/results"]["validationPolicy"]
    counts = policy["counts"]
    assert counts["missed"] == 3 and counts["reviewDefect"] == 0
    if where == "old_zero":
        # A missing pass line cannot measure zero misses. The evidence still says unknown.
        policy["independentMisses"] = 0
    elif where == "negative":
        counts.update(reviewGood=-1, review=-1)
    else:
        counts.update(missed=2, reviewDefect=1, review=1)
        if where == "results_with_chart":
            # Both current answers agree with each other but now miss fewer than the stricter 0.75 point.
            chart = answers[MODEL + "/evaluation-charts"]["preview"]
            point, = [p for p in chart["sweep"] if p["threshold"] == chart["currentThreshold"]]
            point["passCandidateDefects"] = 2
            assert any(p["threshold"] > point["threshold"] and p["passCandidateDefects"] > 2 for p in chart["sweep"])
    must_refuse(compared, answers)


@pytest.mark.parametrize("threshold", [None, .615])
def test_n11_a_current_threshold_must_be_a_number_in_the_sweep(compared, threshold):
    answers = deepcopy(ANSWERS["compare"])
    chart = answers[MODEL + "/evaluation-charts"]["preview"]
    assert all(p["threshold"] != threshold for p in chart["sweep"])
    chart["currentThreshold"] = threshold
    answers[MODEL + "/results"]["validationPolicy"]["ordinaryThreshold"] = threshold
    must_refuse(compared, answers)


@pytest.mark.parametrize("where", ["needed", "opened", "field"])
def test_n12_an_old_open_answer_must_not_survive_the_update(compared, where):
    answers = deepcopy(ANSWERS["compare"])
    forecast = MODEL + "/routing-forecast"
    chart = MODEL + "/evaluation-charts"
    if where == "needed":
        answers[forecast]["stored"] = deepcopy(ANSWERS["before"][forecast]["stored"])
    elif where == "opened":
        for old, new in zip(ANSWERS["before"][chart]["preview"]["sweep"], answers[chart]["preview"]["sweep"], strict=True):
            new["opened"] = deepcopy(old["opened"])
    else:
        # The new forecast still claims measured field evidence where results say no measurement exists.
        answers[forecast]["field"] = deepcopy(ANSWERS["before"][forecast]["field"])
    must_refuse(compared, answers)


@pytest.mark.parametrize("offered", [False, True])
def test_n13_a_running_line_input_is_wrong_even_if_capabilities_agree(compared, offered):
    answers = deepcopy(ANSWERS["compare"])
    path = PROJECT + "/operations-status"
    answers[path] = deepcopy(ANSWERS["before"][path])
    assert answers[path]["lineKeys"][0]["state"] == "running"
    must_refuse(compared, answers, line=offered)


@pytest.mark.parametrize("step", ["restore-1", "restore-2"])
@pytest.mark.parametrize("lost", ["whole_answer", "counts", "new_field"])
def test_n14_a_restore_must_preserve_the_update_even_when_a_value_reverts(compared, step, lost):
    assert compared("compare", ANSWERS["compare"]) == []
    answers = deepcopy(ANSWERS["compare"])
    if lost == "whole_answer":
        answers[PROJECT] = deepcopy(ANSWERS["before"][PROJECT])
    elif lost == "counts":
        policy = answers[PROJECT]["validationPolicy"]
        policy["counts"] = policy.pop("heldCounts")
    else:
        # The ordinary threshold is new since publication. The prior value has no old path to release.
        answers[PROJECT]["validationPolicy"].pop("ordinaryThreshold")
    must_refuse(compared, answers, step=step)


@pytest.mark.parametrize("change", ["fewer", "more", "reordered"])
def test_e_project_positions_do_not_hide_a_lost_or_reordered_project(compared, tmp_path, change):
    answers = deepcopy(ANSWERS["compare"])
    before = tmp_path / "before" / str(list(ANSWERS["before"]).index("/projects"))
    old = json.loads(before.read_text(encoding="utf-8"))
    for body in (old, answers["/projects"]):
        body["items"].append(dict(deepcopy(body["items"][0]), id="project2"))
    before.write_text(json.dumps(old), encoding="utf-8")
    # A twin of the first project, with the photos from which its figures are counted.
    urls = json.loads((tmp_path / "before/urls").read_text(encoding="utf-8"))
    for path in (PROJECT, MODEL + "/evaluation-charts", MODEL + "/results"):
        twin = path.replace("project1", "project2")
        own = dict(id="project2") if path == PROJECT else {}   # the project says the number that the list gives it
        answers[twin] = answers[path] | own
        (tmp_path / f"before/{len(urls)}").write_text(json.dumps(ANSWERS["before"][path] | own), encoding="utf-8")
        (tmp_path / f"before/{len(urls)}.status").write_text("200", encoding="utf-8")
        urls.append("/api/v2" + twin)
    (tmp_path / "before/urls").write_text(json.dumps(urls), encoding="utf-8")
    items = answers["/projects"]["items"]
    assert compared("compare", answers) == []
    if change == "fewer":
        items.pop()
    elif change == "more":
        items.append(dict(deepcopy(items[0]), id="project3"))
    else:
        items.reverse()
    field = ".items[].id" if change == "reordered" else ".items.length"
    assert any(field in row for row in compared("compare", answers))


@pytest.mark.parametrize("change", ["shorter", "reordered"])
def test_e_changed_sweep_length_and_order_are_refused(compared, change):
    answers = deepcopy(ANSWERS["compare"])
    points = answers[MODEL + "/evaluation-charts"]["preview"]["sweep"]
    if change == "shorter":
        points.pop()
    else:
        points.reverse()
    field = ".preview.sweep.length" if change == "shorter" else ".preview.sweep[].threshold"
    assert any(field in row for row in compared("compare", answers))


def test_e_disabled_line_still_requires_the_separate_key_inventory(compared, tmp_path):
    path = PROJECT + "/inference-keys"
    before = tmp_path / "before"
    urls = json.loads((before / "urls").read_text(encoding="utf-8"))
    (before / str(len(urls))).write_text(json.dumps(dict(items=[dict(revoked=False)])), encoding="utf-8")
    (before / f"{len(urls)}.status").write_text("200", encoding="utf-8")
    (before / "urls").write_text(json.dumps([*urls, "/api/v2" + path]), encoding="utf-8")
    answers = deepcopy(ANSWERS["compare"])
    answers[path] = dict(items=[])
    assert any("/inference-keys .items.length" in row for row in compared("compare", answers))


def test_what_is_in_no_backup_is_no_difference_of_the_restore(tmp_path, monkeypatch):
    """After the update the operator takes the reported copy out of the pass folder, and a restore has no address of the
    receiver. Both change the answers in exactly these places. (What the notices say: test_journey_notices_2026_12_30.py.)"""
    (tmp_path / "base").write_text(PROJECT, encoding="utf-8")
    monkeypatch.setattr(customer_api, "root", tmp_path, raising=False)
    monkeypatch.setattr(customer_api, "step", "restore-1", raising=False)
    hook = dict(enabled=False)
    monkeypatch.setattr(customer_api, "published", lambda path: hook)
    status, server, webhook = ((group, group.replace("/*", "/project1")) for group in (
        customer_api.PROJECT + "/operations-status", customer_api.SERVER + "/admin-summary",
        customer_api.PROJECT + "/decision-webhook"))

    def unlike(where, updated, restored):
        return customer_api.unlike_the_update(*where, *(
            json.dumps(customer_api.still(where[0], body)).encode() for body in (updated, restored)))

    def alerts(copies, held):
        named = {name: ["project1"] for name, count in dict(copyNotices=copies, heldAlerts=held).items() if count}
        return dict(alerts=dict(copyNotices=copies, heldAlerts=held, projectIdsByAlert=named, projectsWithIssues=int(bool(named)),
                                affectedProjects=[dict(id="project1")] if named else []))
    reported = dict(passCopyIssues=dict(unlisted=1, items=[dict(state="unlisted")]), receiverReentry=None)
    quiet = dict(passCopyIssues=None, receiverReentry=None)
    assert unlike(status, reported, quiet) and unlike(server, alerts(1, 0), alerts(0, 0))
    (tmp_path / "operator-move").write_text("[]", encoding="utf-8")
    assert not unlike(status, reported, quiet) and not unlike(server, alerts(1, 0), alerts(0, 0))
    assert unlike(status, reported, reported) and unlike(server, alerts(1, 0), alerts(1, 0))
    two = dict(reported, passCopyIssues=dict(unlisted=1, items=[dict(state="unlisted"), dict(state="missing")]))
    assert unlike(status, two, quiet)
    asked = dict(quiet, receiverReentry=dict(message="주소를 다시 입력하십시오.", heldCount=3))
    open_hook = dict(enabled=True, url="u", pendingCount=0, configuredBy="a", reentryRequired=False, attempts=[])
    gone = dict(enabled=False, url=None, pendingCount=3, configuredBy=None, reentryRequired=True, attempts=[])
    waits = (status, reported, asked), (webhook, open_hook, gone)
    assert all(unlike(*case) for case in waits)
    hook.update(enabled=True)
    assert not any(unlike(*case) for case in waits)
    assert not unlike(server, alerts(1, 0), alerts(0, 2))
    assert unlike(webhook, open_hook, dict(gone, reentryRequired=False))
    lost = alerts(1, 2)
    assert unlike(server, alerts(1, 0), lost)


@pytest.mark.parametrize("wrong", ["old_place", "other_threshold", "other_counts", "no_revision", "forecast_revision", "forecast_evaluation"])
def test_what_follows_the_settings_is_apart_and_names_them(compared, wrong):
    """The measured part never holds the threshold in force. What does is named by the settings it was computed for."""
    answers = deepcopy(ANSWERS["compare"])
    results, forecast = answers[MODEL + "/results"], answers[MODEL + "/routing-forecast"]
    if wrong == "old_place":
        results["validationPolicy"]["ordinaryThreshold"] = .6
    elif wrong == "other_threshold":
        results["settingsForecast"]["ordinaryThreshold"] = .7
    elif wrong == "other_counts":
        results["settingsForecast"]["counts"].update(missed=2)
    elif wrong == "no_revision":
        results["settingsForecast"]["settingsRevision"] = None
    elif wrong == "forecast_revision":
        forecast["settingsRevision"] = "unknown"
    else:
        forecast["evaluationId"] = "unknown"
    must_refuse(compared, answers)
