"""The reason beside a photo comes from stored values and from the policy that photo was judged under (S478)."""
from __future__ import annotations

import csv
import io
import json
import sqlite3
import time
from pathlib import Path

import pytest

from backend.api.v2 import decision_records, decision_reasons, store
from backend.tests.test_api_v2 import png, server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import (
    decide, goodbad, held_pass, model_pass, stand_in, terminal, upload)
from backend.tests.test_day_one_routing import FakeClassifier, _held_project, _image, _inspect
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)
from backend.tests.test_verdict_enumeration import _people

THREE_LABELS = decision_reasons.NEVER_OPENS["more_than_two_labels"]


@pytest.fixture
def inspected(server, monkeypatch, tmp_path):  # noqa: F811
    """An inspection of three photos by a model of three labels: a held pass, a pass below 100% and an unsure defect."""
    import backend.engine.getitune_runtime as runtime_module
    from backend.api.v2 import inspection
    _, api, pid, project = _held_project(server, monkeypatch, "classification")
    base = f"/api/v2/projects/{pid}"
    for name in ("good", "defect", "dent"):
        api.post(base + "/labels", json={"name": name}).raise_for_status()
    api.patch(base, json={"normalLabel": "good"}).raise_for_status()
    root = tmp_path / "model"
    root.mkdir()
    fake = FakeClassifier(root, {10: ("good", 1.), 20: ("good", .9999), 40: ("defect", .55)}, cutoff=None)
    fake.metadata.update(engine="frozen_classifier", classes=["defect", "dent", "good"])
    monkeypatch.setattr(runtime_module, "classifier", lambda *args, **kwargs: fake)
    monkeypatch.setattr(inspection, "classifier", lambda *args, **kwargs: fake)
    rows = _inspect(api, pid, [(f"{shade}.png", _image(shade)) for shade in (10, 20, 40)])
    run = base + "/inspections/" + api.get(base + "/inspections").json()["items"][0]["id"]
    return api, project, base, run, rows


def _run_file(project):
    return next(Path(project["project_dir"]).rglob("run.sqlite"))


def _edit_policy(project, **values):
    with sqlite3.connect(_run_file(project)) as db:
        spec = json.loads(db.execute("select spec from run").fetchone()[0])
        spec["policy"].update(values)
        db.execute("update run set spec=?", (json.dumps(spec),))


def _file(api, run):
    """The rows of the result file by the name of the photo."""
    answer = api.get(run + "/results.csv")
    assert answer.status_code == 200, answer.text
    return {row["사진"]: row for row in csv.DictReader(io.StringIO(answer.content.decode("utf-8-sig")))}


def _report(api, base, run):
    accepted = api.post(run + "/reports")
    assert accepted.status_code == 202, accepted.text
    job = f"{base}/report-jobs/{accepted.json()['id']}"
    for _ in range(300):
        state = api.get(job).json()["state"]
        if state in ("completed", "failed"):
            break
        time.sleep(.1)
    return state, api.get(job + "/html").text if state == "completed" else ""


@pytest.mark.parametrize("change", [
    lambda policy: "text", lambda policy: [1], lambda policy: 5,
    lambda policy: dict(policy, noCutoffReason=["more_than_two_labels"]),
    lambda policy: dict(policy, noCutoffReason={"a": 1}),
], ids=["policy is a text", "policy is a list", "policy is a number", "reason is a list", "reason is an object"])
def test_one_kept_record_of_another_form_takes_no_list_of_decisions(inspected, change):
    api, project, base, _, _ = inspected
    with decision_records.connection(store.v2_dir(project)) as db:
        found = [(did, json.loads(body)) for did, body in db.execute("select id, body from mes.decisions")]
        did, body = next(row for row in found if row[1]["name"] == "10.png")
        broken = dict(body, policy=change(body["policy"]))
        db.execute("update mes.decisions set body=? where id=?", (json.dumps(broken), did))
        db.commit()
    items = {row["name"]: row for row in api.get(base + "/decisions").raise_for_status().json()["items"]}
    # The record itself falls back to the general sentence of its code; its neighbour keeps the reason of the model.
    assert items["10.png"]["reasonDetails"][0]["message"] == decision_reasons.MESSAGES["pass_candidate_held"]
    assert items["20.png"]["reasonDetails"][0]["message"] == THREE_LABELS
    lines = api.get(base + "/decisions?format=jsonl").raise_for_status().text.splitlines()
    assert len(lines) == 3
    if isinstance(broken["policy"], dict):
        table = api.get(base + "/decisions?format=csv").raise_for_status().content.decode("utf-8-sig")
        assert len(list(csv.reader(io.StringIO(table)))) == 4


@pytest.mark.parametrize("reason", [["more_than_two_labels"], {"a": 1}], ids=["a list", "an object"])
def test_an_inspection_with_a_reason_of_another_form_keeps_its_lists_its_file_and_its_report(inspected, reason):
    api, project, base, run, _ = inspected
    _edit_policy(project, noCutoffReason=reason)
    for page in ("/photos", "/rows"):
        items = {row["name"]: row for row in api.get(run + page).raise_for_status().json()["items"]}
        assert items["10.png"]["passHoldReason"] is None
        assert items["10.png"]["reasonMessage"] == decision_reasons.MESSAGES["pass_candidate_held"]
    assert _file(api, run)["10.png"]["사유"] == decision_reasons.MESSAGES["pass_candidate_held"]
    assert _report(api, base, run)[0] == "completed"


@pytest.mark.parametrize("remedy", [["fast_classifier"], "another_model_of_a_later_version"], ids=["a list", "an unknown word"])
def test_a_remedy_this_version_does_not_know_is_no_remedy_in_the_report(inspected, remedy):
    from backend.api.v2.report_cover import CUTOFF_REMEDY, HELD_REASONS
    api, project, base, run, _ = inspected
    _edit_policy(project, cutoffRemedy=remedy)
    state, page = _report(api, base, run)
    assert state == "completed"
    assert f"{HELD_REASONS['more_than_two_labels']} {CUTOFF_REMEDY[None]}" in page
    assert api.get(run + "/photos").json()["items"][0]["reasonMessage"] == THREE_LABELS


def _model_changed(project, *, first_with_cutoff, last_photo):
    """Make a live inspection of it whose model changed after ``last_photo``: one of the two gives no pass cutoff."""
    with sqlite3.connect(_run_file(project)) as db:
        without = json.loads(db.execute("select spec from run").fetchone()[0])
        without.update(watch={"publication": None, "folder": "watched"}, folder="watched", modelDisplayName="기준 없는 모델")
        without["policy"].update(noCutoffReason="more_than_two_labels", cutoffRemedy=None)
        having = json.loads(json.dumps(without))
        having["modelDisplayName"] = "기준 있는 모델"
        for key in ("noCutoffReason", "cutoffRemedy"):
            having["policy"].pop(key)
        before, after = (having, without) if first_with_cutoff else (without, having)
        db.execute("""create table if not exists watch_models(
                      seq integer primary key, last_photo integer, at text, previous_spec text, model text)""")
        db.execute("insert into watch_models(last_photo,at,previous_spec,model) values(?,'2026-12-25T00:00:00+00:00',?,'model')",
                   (last_photo, json.dumps(before)))
        db.execute("update run set spec=?", (json.dumps(after),))


@pytest.mark.parametrize("first_with_cutoff", [True, False], ids=["to a model without a cutoff", "to a model with one"])
def test_a_photo_keeps_the_reason_of_the_model_that_judged_it(inspected, first_with_cutoff):
    api, project, _, run, _ = inspected
    _model_changed(project, first_with_cutoff=first_with_cutoff, last_photo=1)
    general = decision_reasons.MESSAGES
    first, second = general["pass_candidate_held"], THREE_LABELS
    if not first_with_cutoff:
        first, second = THREE_LABELS, general["low_confidence"]
    expected = {"10.png": first, "20.png": second, "40.png": general["low_confidence"]}
    for page in ("/photos", "/rows"):
        assert {row["name"]: row["reasonMessage"] for row in api.get(run + page).json()["items"]} == expected
    assert {name: row["사유"] for name, row in _file(api, run).items()} == expected


@pytest.mark.parametrize("first_with_cutoff", [True, False], ids=["to a model without a cutoff", "to a model with one"])
def test_a_hidden_opinion_shows_the_reason_of_the_model_that_judged_the_photo(team, monkeypatch, first_with_cutoff):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "모델이 바뀐 실시간 검사")
    other = _people(app, api, base, monkeypatch)["member"]
    try:
        stand_in(monkeypatch, held_pass)
        api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
        run = upload(api, base, ["first.png", "second.png"])
        summary = terminal(api, run)
        for pid in (1, 2):
            decide(api, run, summary, pid, "OK", 0).raise_for_status()
        _model_changed(project, first_with_cutoff=first_with_cutoff, last_photo=1)
        # The first opinion is hidden from the second person, who sees the reason from before it.
        rows = other.get(run + "/photos").json()["items"]
        assert [row["decision"] for row in rows] == [None, None]
        general = decision_reasons.MESSAGES["pass_candidate_held"]
        reasons = [general, THREE_LABELS] if first_with_cutoff else [THREE_LABELS, general]
        assert [row["reasonMessage"] for row in rows] == reasons
        assert [row["사유"] for row in _file(other, run).values()] == reasons
    finally:
        other.close()


def test_a_line_photo_that_was_not_kept_waits_with_the_reason_of_its_record(team, monkeypatch):  # noqa: F811
    from backend.api.v2 import inspection, line_inference
    from backend.tests.test_operating_model import judged_by
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "라인 사진의 사유")
    stand_in(monkeypatch, model_pass)
    spec = inspection.freeze_policy(project, "model")
    spec["modelFingerprint"] = judged_by(project, "model")["modelFingerprint"]
    spec["policy"].update(automaticPassSuspended=True, normalLabel="OK", noCutoffReason="more_than_two_labels", cutoffRemedy=None)
    monkeypatch.setattr(line_inference, "prepare_line_model", lambda *args: (spec, None, "runtime"))
    key = api.post(base + "/inference-keys", json={"name": "라인"}).raise_for_status().json()["key"]
    answer = api.post(base + "/models/operating/infer", files={"file": ("part.png", png(), "image/png")},
                      headers={"Authorization": "Bearer " + key, "Idempotency-Key": "part"}).raise_for_status().json()
    assert answer["reasonDetails"] == [dict(code="pass_candidate_held", message=THREE_LABELS)]
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("update mes.decisions set body=json_remove(json_set(body,'$.photoHash',null),'$.photo') where id=?",
                   (answer["decisionId"],))
        db.commit()
    for path in store.v2_dir(project).rglob(f"*{answer['decisionId']}*"):
        path.unlink()
    waiting, = api.get(base + "/review").raise_for_status().json()["items"]
    record, = api.get(base + "/decisions").raise_for_status().json()["items"]
    assert waiting["photoAvailable"] is False
    assert waiting["reasonText"] == record["reasonDetails"][0]["message"] == THREE_LABELS
