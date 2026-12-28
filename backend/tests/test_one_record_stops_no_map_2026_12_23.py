"""One thing that cannot be read stops itself and nothing beside it: a stored key of a photo's evidence, the file of an
inspection with the same picture, and a step of a start that raises for one project."""
from __future__ import annotations

import logging

import pytest

from backend.api.v2 import designation, evaluation_orientation, inspection, model_binding, store, unstarted
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_crosscheck_explain_2026_12_20 import inspected
from backend.tests.test_crosscheck_explain_round2_2026_12_22 import local_cache, same_photo  # noqa: F401
from backend.tests.test_crosscheck_verdict import project_of
from backend.tests.test_explanation_access_2026_12_22 import details
from backend.tests.test_one_project_stops_no_start_2026_12_23 import plant  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401
from backend.tests.test_unreadable_files_2026_12_24 import WAYS


@pytest.mark.parametrize("key", ("mapModel", "pixels", "photoContent", "regions", "fingerprint", "needsReview"))
def test_a_missing_key_of_the_evidence_stops_no_page_and_no_map_of_another_photo(server, monkeypatch, key):  # noqa: F811
    _, _, root, url = inspected(*server, monkeypatch)
    api, run = server[1], url.split("/photos/")[0]
    assert api.get(url).json()["available"]
    details(root, lambda found: found.pop(key))
    one, two = api.get(run + "/photos").raise_for_status().json()["items"]
    said = api.get(url).raise_for_status().json()
    if key in ("mapModel", "pixels"):   # nobody can say which files judged it, or which picture
        assert (said["available"], said["reasonCode"]) == (False, "unrecorded"), said
    if key in ("regions", "fingerprint", "needsReview"):   # what it held against the photo is not known
        assert one["needsReview"] and one["decision"] is None, one
    assert not two["needsReview"]
    assert api.get(run + "/photos/2/explanation").json()["available"]


def test_a_damaged_inspection_with_the_same_picture_gives_no_map_and_no_error(same_photo, team):  # noqa: F811
    _, _, duplicate, evaluation, _, _, _ = same_photo
    owner, base = team[1], evaluation.split("/models/")[0]
    assert owner.get(evaluation).json()["available"]   # the first person of the photo that waits
    run = duplicate.split("/inspections/")[1].split("/")[0]
    file = inspection.home(project_of(team[0].state.core, base.rsplit("/", 1)[1])) / run / "run.sqlite"
    size = file.stat().st_size
    for more in file.parent.glob("run.sqlite-*"):
        more.unlink()
    file.write_bytes(b"\xff" * size)
    said = owner.get(evaluation).raise_for_status().json()
    assert (said["available"], said["reasonCode"]) == (False, "second_check"), said
    stopped = owner.get(base + "/operations-status").raise_for_status().json()["stopped"]
    assert stopped["inspections"] == [run], stopped


@pytest.mark.parametrize("closes", WAYS)
def test_an_inspection_that_does_not_open_gives_no_map_and_no_error(same_photo, team, closes):  # noqa: F811
    """Its file is there: the photo in it may wait for a second person, and is not taken for one of an inspection that is gone."""
    _, _, duplicate, evaluation, _, _, _ = same_photo
    owner, base = team[1], evaluation.split("/models/")[0]
    assert owner.get(evaluation).json()["available"]   # the first person of the photo that waits
    run = duplicate.split("/inspections/")[1].split("/")[0]
    core = team[0].state.core
    project = project_of(core, base.rsplit("/", 1)[1])
    back = closes(inspection.home(project) / run / "run.sqlite")
    try:
        said = owner.get(evaluation).raise_for_status().json()
        assert (said["available"], said["reasonCode"]) == (False, "second_check"), said
        for _ in range(unstarted.ROUNDS):   # of the follow-up loop, which this server does not run
            unstarted.inspections_again(core, project)
        assert owner.get(base + "/operations-status").raise_for_status().json()["stopped"]["inspections"] == [run]
        assert owner.get(evaluation).raise_for_status().json()["reasonCode"] == "second_check"
    finally:
        back()
    unstarted.inspections_again(core, project)
    assert owner.get(evaluation).raise_for_status().json()["available"]


@pytest.mark.parametrize("module,step", ((evaluation_orientation, "check_project"), (model_binding, "upgrade")),
                         ids=("evaluation photos", "model files"))
def test_a_step_of_the_start_that_raises_for_one_project_stops_no_start(plant, monkeypatch, module, step):  # noqa: F811
    odd, other, real, done = plant.odd, plant.other, getattr(module, step), []

    def odd_one_raises(project, *args):
        if project["project_dir"] == odd.project["project_dir"]:
            raise RuntimeError("something nobody thought of")
        done.append(project["project_dir"])
        return real(project, *args)

    monkeypatch.setattr(module, step, odd_one_raises)
    plant.restarted(lambda: None)
    assert evaluation_orientation.idle(timeout=30)
    assert other.project["project_dir"] in done
    owner = module if module is evaluation_orientation else designation
    named = [record.getMessage() for record in plant.caplog.records if record.levelno == logging.ERROR
             and record.name == owner.__name__]
    assert len(named) == 1 and store.v2_dir(odd.project).parent.name in named[0], named
    plant.works(other)
    plant.works(odd)
