"""A photo the model passes while automatic pass is held, on every inspection path.

Upload, folder, watch and line requests must agree: when the pass criterion is held the photo goes to a person as
a held pass candidate; otherwise, when the inspection region changed after the model was evaluated, it goes to a
person with the region reason. Neither case may end as a pass, and both count as held in the operation trends.
"""
from __future__ import annotations

import json
import time
from io import BytesIO

import pytest
from fastapi import Request, UploadFile

from backend.api.v2 import (decision_records, designation, inspection, inspection_region, line_inference,
                            localization_gate, operation_trends, store)
from backend.tests.evaluation_record import project_with_model
from backend.tests.test_api_v2 import create, png, server  # noqa: F401  (fixtures)
from backend.tests.test_operating_model import _project, mark_designated, stand_in_weights
from backend.tests.whole_records import drawn

# The stops of a model's own pass and the pass path of the line are the subject; the product releases neither yet.
pytestmark = pytest.mark.usefixtures("line_passes", "opened_release")

MODEL = "job_hold_reasons"
SOURCES = ["upload", "folder", "watch", "line"]
CASES = [
    # criterion held, region changed -> verdict, reason
    (False, False, "합격", None),
    (True, False, "재검", "pass_candidate_held"),
    (False, True, "재검", inspection_region.CHANGED_REASON),
    (True, True, "재검", "pass_candidate_held"),
]


def _prepare(server, monkeypatch, tmp_path, criterion_held, region_changed):  # noqa: F811
    app, api = server
    pid = create(api, task="detection")
    project = _project(app, pid)
    stand_in_weights(project, MODEL)
    with store.transaction(project) as state:
        store.add_job(state, MODEL, "training", last_state="done")
    stand_in_weights(project, MODEL)  # a pass names the files that judged it
    mark_designated(app.state.project_dir, pid, MODEL)
    monkeypatch.setattr(inspection.routes, "_model", lambda *_, **kw: {})
    monkeypatch.setattr(inspection, "Detector", lambda *_: object())
    monkeypatch.setattr(inspection.carry, "runtime_identity", lambda *_: "fixture")
    # The detector's own gate is open, so only the pass criterion and the region decide here.
    monkeypatch.setattr(localization_gate, "current", lambda *_: dict(threshold=.5, reviewAllNormal=False))
    monkeypatch.setattr(designation, "stored_pass_facts",
                        lambda *_: dict(split="test", defects=10 if criterion_held else 30, missed=0))
    monkeypatch.setattr(inspection_region, "held", lambda *_: region_changed)
    monkeypatch.setattr(inspection.routes, "_predict", lambda *_, **kw: dict(verdict="OK", boxes=[]))
    return app, api, pid, _project(app, pid)


def _inspect(app, api, pid, project, source, tmp_path, monkeypatch):
    base = f"/api/v2/projects/{pid}"
    if source == "line":
        request = Request(dict(type="http", app=app, path_params={"project_id": pid}))
        request.state.scoped_project = project
        request.state.line_key_id = "fixture"
        row = line_inference.infer(pid, MODEL, request, UploadFile(BytesIO(png()), filename="part.png"), 30)
        return row["verdict"], row["reasons"][0]
    camera = tmp_path / "input"
    camera.mkdir(exist_ok=True)
    (camera / "part.png").write_bytes(png())
    folders = tmp_path / "folders.json"
    folders.write_text(json.dumps({"input": {"camera": str(camera)}}))
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(folders))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(camera))
    post = base + f"/models/{MODEL}/inspections/{source}"
    if source == "upload":
        response = api.post(post, files={"files": ("part.png", png())})
    else:
        response = api.post(post, json=dict(folder="camera", **({"quietSeconds": .1, "publication": "rename"} if source == "watch" else {})))
    response.raise_for_status()
    run = base + "/inspections/" + response.json()["id"]
    try:
        deadline = time.monotonic() + 15
        while not (rows := api.get(run + "/photos").json()["items"]):
            assert time.monotonic() < deadline, api.get(run).json()
            time.sleep(.05)
    finally:
        if source == "watch":
            api.post(run + "/cancel").raise_for_status()
            while api.get(run).json()["state"] not in ("completed", "aborted", "failed"):   # the next case opens this folder
                assert time.monotonic() < deadline + 20, api.get(run).json()
                time.sleep(.05)
    return inspection.LABEL[rows[0]["verdict"]], rows[0].get("reason")


@pytest.fixture(scope="module")
def camera_root(tmp_path_factory):
    # One migrated registration for the module-scoped server.
    return tmp_path_factory.mktemp("camera")


@pytest.mark.parametrize("source", SOURCES)
@pytest.mark.parametrize(("criterion_held", "region_changed", "verdict", "reason"), CASES)
def test_a_model_pass_is_held_with_the_same_reason_on_every_path(
        server, camera_root, monkeypatch, source, criterion_held, region_changed, verdict, reason):  # noqa: F811
    tmp_path = camera_root
    app, api, pid, project = _prepare(server, monkeypatch, tmp_path, criterion_held, region_changed)
    got, why = _inspect(app, api, pid, project, source, tmp_path, monkeypatch)
    assert got == verdict
    if verdict == "합격":
        return
    assert why == reason
    # The ledger keeps the same reason and counts the photo as held: the model passed it, a person decides.
    with decision_records.connection(store.v2_dir(project)) as db:
        records = [json.loads(body) for body, in db.execute("select body from mes.decisions")]
        facts = db.execute("select final, routed, would_pass, held from mes.trend_facts").fetchall()
    record, = records
    assert record["verdict"] == "재검" and record["reasons"] == [reason]
    assert record["modelWouldPass"] is True
    assert [tuple(row) for row in facts] == [("R", 1, 1, 1)]


@pytest.mark.parametrize("reason", ["pass_candidate_held", "automatic_pass_suspended", "field_confirmation"])
def test_trends_count_a_held_pass_candidate_whichever_reason_the_record_carries(reason):
    """Records written before and after the routing change: the reason alone, without the kept model fact."""
    item = dict(decisionId="d", time="2026-12-01T00:00:00+00:00", modelId="m", verdict="재검", reasons=[reason],
                source="run", modelVerdict="REVIEW", name="a.png")
    if reason == "field_confirmation":
        # The older reason did not say what the model thought; the stream assignment does.
        assert operation_trends.fact(item)["held"] == 0
        item["fieldAssignment"] = drawn(key='["m"]', config=dict(modelId="m"), stream="held", wouldPass=True)
    fact = operation_trends.fact(item)
    assert (fact["routed"], fact["would_pass"], fact["held"]) == (1, 1, 1)
    # A reject sampled for a person is review work, not a held pass.
    sampled = dict(item, reasons=["reject_sample"], modelWouldPass=False,
                   fieldAssignment=drawn(key='["m"]', config=dict(modelId="m"), stream="rejected", wouldPass=False,
                                        sampled=True))
    assert (operation_trends.fact(sampled)["routed"], operation_trends.fact(sampled)["held"]) == (1, 0)


@pytest.mark.parametrize(("gate", "reported", "steps"), [
    # A detection gate counts no confirmed bundles: no field line and no advice to confirm rejects.
    (dict(independentDefects=0, independentMisses=0, reviewAllNormal=True), False, ["add_defects_and_retrain"]),
    (dict(independentDefects=0, independentMisses=0, additionalZeroMissDefectsNeeded=59, missRateTarget=.05), True,
     ["add_defects_and_retrain", "confirm_defects"]),
])
def test_forecast_reports_field_evidence_only_for_a_gate_that_counts_it(monkeypatch, tmp_path, gate, reported, steps):
    from backend.api.v2 import report_tables, routing_forecast
    rows = [dict(verdict="REVIEW", defective=False)] * 3 + [dict(verdict="NG", defective=True)]
    monkeypatch.setattr(report_tables, "model_rows",
                        lambda *_: (dict(split="test"), None, None, dict(automaticPassSuspended=True), rows, True))
    monkeypatch.setattr(routing_forecast, "daily_volume", lambda project: None)
    monkeypatch.setattr(routing_forecast.designation, "stored_pass_facts", lambda *_: dict(split="test", defects=1, missed=0))
    monkeypatch.setattr(routing_forecast, "field_gate", lambda *_: gate)
    out = routing_forecast.forecast(None, project_with_model(tmp_path, "m"), "m")
    assert ("field" in out) is reported and out["fastest"] == steps
    assert out["evaluation"]["review"] == 3 and out["evaluation"]["rejected"] == 1


def test_line_region_changes_while_scoring(server, monkeypatch, tmp_path):
    app, api, pid, project = _prepare(server, monkeypatch, tmp_path, False, False)
    # Both regions have separately passed evaluation. The scored prediction must still belong
    # to the rule in force when the decision is published.
    original = line_inference.evaluate

    def change_after_prediction(*args, **kwargs):
        item = original(*args, **kwargs)
        assert item["verdict"] == "합격"
        with store.transaction(project) as state:
            state["inspectionRegion"] = dict(revision=1, include=[dict(kind="rect", points=[[0, 0], [.6, 1]])])
        return item

    monkeypatch.setattr(line_inference, "evaluate", change_after_prediction)
    assert _inspect(app, api, pid, project, "line", tmp_path, monkeypatch) == ("재검", inspection_region.CHANGED_REASON)
