"""An evaluation opens the automatic pass only for what it really measured (R458, R459, R460, R463, R465)."""
import pytest

from backend.api.v2 import designation, store
from backend.tests.test_certifying_cohort_2026_12_22 import STATE, stored
from backend.tests.test_v2_evaluation_charts import MODEL
from backend.tests.test_weak_model_no_pass_2026_12_25 import product  # noqa: F401


def report_figure(doors, label):
    """What the workbook of the model report says beside this label. Its rows are taken from the tables themselves."""
    from datetime import datetime, timezone
    from types import SimpleNamespace

    from backend.api.v2 import report_tables

    request = SimpleNamespace(app=doors.team.state.core, state=SimpleNamespace(), headers={}, query_params={},
                              path_params=dict(project_id=doors.project["id"]))
    info = report_tables.make_model(request, doors.project, MODEL, datetime.now(timezone.utc))[0]
    value, = (row[1] for row in info.rows if row[0] == label)
    return value


@pytest.mark.parametrize("measured_at", [.5, .9])
def test_the_page_the_report_the_forecast_and_the_pass_count_the_same_located_defects(product, measured_at):  # noqa: F811
    """Thirty defects are marked with 95%, ten with 80%. At 90% those ten places are not found, whichever criterion the
    training counted with: an area below the criterion was counted as found while the photo itself went to a person."""
    doors = product("segmentation", [.95] * 30 + [.8] * 10)
    doors.api.patch(doors.base, json={"reviewThreshold": measured_at}).raise_for_status()
    with store.edit_job(doors.project, MODEL) as entry:
        entry.pop("frozenResults")
    assert doors.api.get(doors.model + "/results").raise_for_status().json()["threshold"] == measured_at

    for in_use, unlocated in ((.5, 0), (.8, 0), (.9, 10)):
        doors.api.patch(doors.base, json={"reviewThreshold": in_use}).raise_for_status()
        state = store.read_state(doors.project)
        behind = designation.stored_pass_facts(doors.project, state, MODEL)
        page = doors.api.get(doors.model + "/results").raise_for_status().json()["evaluationFacts"]
        forecast = doors.api.get(doors.model + "/routing-forecast").raise_for_status().json()["stored"]
        said = dict(behind=behind["missedLocations"], page=page["missedLocations"], forecast=forecast["missedLocations"],
                    report=report_figure(doors, "위치를 찾지 못한 불량 사진"))
        assert said == dict.fromkeys(said, unlocated), (in_use, said)
        missed = dict(behind=behind["missed"], page=page["missed"], forecast=forecast["missed"],
                      report=report_figure(doors, "놓친 불량"))
        assert missed == dict.fromkeys(missed, 0), (in_use, missed)
        rule = designation.model_criterion(doors.project, state, MODEL, behind)["rule"]
        assert rule == ("held" if unlocated else "stored_evaluation")


@pytest.mark.parametrize("threshold", [.9, None])
def test_a_validation_defect_whose_area_stays_below_the_criterion_closes_the_pass(tmp_path, monkeypatch, threshold):
    """The part that chose the model is counted the same way, also when the record does not name its criterion."""
    def row(pid, split, sure):
        return dict(photoId=pid, split=split, defective=True, score=sure, verdictAtThreshold="NG",
                    foundRegions=[dict(cls="pit", confidence=sure)], perClass={"pit": dict(found=1, missed=0)})
    in_use, unsure = threshold or .5, (threshold or .5) - .1
    result = dict(threshold=threshold, splitCounts=dict(val=10, test=30),
                  photos=[*(row(f"v{i}", "val", unsure if i < 2 else .95) for i in range(10)),
                          *(row(f"t{i}", "test", .95) for i in range(30))])
    state = {**STATE, **({} if threshold is None else dict(review_threshold=in_use))}
    criterion = stored(tmp_path, monkeypatch, "segmentation", result, state=state)
    assert criterion["facts"]["selectionMissed"] == 2 and criterion["facts"]["missedLocations"] == 0
    assert criterion["rule"] == "held"
