"""Places where two branches are each right alone and only their merge is wrong (integration rehearsal, 2026-12-22).

Every test names the branches it joins. A strict xfail is a seam nobody has closed yet; its owner removes the mark."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from backend import backup_schedule, team_contents
from backend.api.v2 import access, explanation_access, model_binding, review_counts, routes, routing_forecast, store
from backend.tests.test_api_v2 import server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: F401  (fixtures)
from backend.tests.test_line_answers_2026_12_22 import sender  # noqa: F401  (fixture)
from backend.tests.test_line_prerequisites_2026_12_22 import own_pass  # noqa: F401  (fixture)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)


@pytest.mark.parametrize("level,name", [
    ("root", "line-timing.sqlite"),        # ft-linetime-1
    ("root", "server-settings"),           # ft-adminops-1
    ("root", "upgrade-comparison.json"),   # ft-upgradecmp-1
    ("projects", "deleted-projects.jsonl"),  # ft-lineorig-1
    ("project", "drift-watch.sqlite"),     # rc-drift-1
    ("project", "shown.sqlite"),           # rc-guard-1
    ("project", "line-originals"),         # ft-lineorig-1
    ("project", "line-passes"),            # fx-linehard-1
    ("project", "photo-pixels.sqlite"),    # ft-evalsheet-1
    ("project", "evaluation-sheets"),      # ft-evalsheet-1
])
def test_the_list_of_backup_contents_knows_what_other_branches_write(level, name):
    """au-manual-a lists what the product writes; every other branch that adds a file has to be in that list."""
    names = dict(root=team_contents.ROOT, projects=team_contents.PROJECTS, project=team_contents.V2)[level]
    assert name in names


def test_the_backup_timer_reads_a_unit_with_an_environment_file(tmp_path):
    """ft-adminops-1 asks ``service_environment._assignments`` of au-manual-a, which gives pairs and not lines."""
    named = tmp_path / "team.env"
    named.write_text('MV_BACKUP_DIR="/backup one"\nOTHER=1\n')
    values = {"Environment": ["MV_BACKUP_DIR=/old"], "EnvironmentFiles": [f"{named} (ignore_errors=no)"]}
    assert backup_schedule.unit_settings(values, {"MV_BACKUP_DIR"}) == {"MV_BACKUP_DIR": "/backup one"}


def test_a_map_stays_withheld_after_the_percentage_is_lowered(monkeypatch):
    """rc-explain-1 withheld a map by the present percentage; rc-guard-1 keeps a drawn decision drawn."""
    monkeypatch.setattr(explanation_access, "awaiting_second", lambda *_: {1})
    monkeypatch.setattr(explanation_access.review_claims, "checking", lambda state: state["wasOn"])
    request = SimpleNamespace(state=SimpleNamespace(inspection_check_state=dict(secondCheckPercent=0, wasOn=True),
                                                    team_actor=dict(username="두 번째")))
    items = [dict(id=1, explanationUrl="map"), dict(id=2, explanationUrl="map")]
    explanation_access.withhold(None, request, "run", items)
    assert "explanationUrl" not in items[0] and items[1]["explanationUrl"] == "map"


@pytest.mark.parametrize("hidden", [True, False])
def test_the_progress_beside_the_forecast_is_hidden_with_the_field_figures(monkeypatch, hidden):
    """ft-evalsheet-1 adds ``progress`` (confirmed defective parts) to the answer in which rc-guard-1 hides them."""
    outlook = dict(field=dict(met=False), fieldBatch={}, progress=dict(conditions=[]), fastest=["confirm_defects"])
    monkeypatch.setattr(routes, "_project", lambda request: {})
    monkeypatch.setattr(routes, "_model", lambda *_: None)
    monkeypatch.setattr(review_counts, "model_outlook", lambda *_: dict(outlook))
    monkeypatch.setattr(store, "metadata", lambda project: ({}, {}))
    monkeypatch.setattr(access, "hides_field_figures", lambda *_: hidden)
    answer = routing_forecast.routing_forecast("p", "m", SimpleNamespace(state=SimpleNamespace()))
    assert (answer["progress"] is None) == (answer["field"] is None) == hidden


@pytest.mark.xfail(strict=True, reason="rc-perf-1 offers model_binding.pass_stop and no product code calls it: "
                                       "fx-linehard-1 has to ask it in automatic_pass_stop")
def test_a_resend_asks_whether_the_model_files_are_still_those_of_the_pass(sender, monkeypatch):  # noqa: F811
    _, _, _, infer, _ = sender
    first = infer("part").raise_for_status().json()
    if first["verdict"] != "합격":
        pytest.skip("the model did not pass this photo by itself")
    monkeypatch.setattr(model_binding, "pass_stop", lambda *_: model_binding.REASON)
    assert infer("part").raise_for_status().json()["verdict"] == "재검"
