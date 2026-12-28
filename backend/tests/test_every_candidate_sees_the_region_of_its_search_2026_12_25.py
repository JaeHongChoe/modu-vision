"""Every candidate of one search is trained with the photos, the region and the settings of its first candidate, and a
model of an earlier version that was not says so.

The stand-in engine ends at once. The search is told that the training went well, so that it goes on to the next
candidate, which reads the state that the search keeps in the manifest of the first."""
import base64
import io
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
import numpy as np
from PIL import Image
import pytest

from backend.api.v2 import detection, inspection_region, model_manifests, routes, search_jobs, store, training_options
from backend.api.v2.enhancement_options import EnhancementRecipe
from backend.api.v2.region_geometry import FILL
from backend.tests.test_api_v2 import create, wait
from backend.tests.test_evaluation_proves_its_photos_2026_12_25 import mask_the_right_edge, photos_of
from backend.tests.test_model_identity_after_a_move_2026_12_24 import opened
from backend.tests.test_training_after_a_move_2026_12_25 import stopping_engine

TASKS = ["classification", "detection", "segmentation", "anomaly"]
WAYS = ["automatic", "chosen by a person"]
OTHER = dict(classification=dict(inputSize=320), detection=dict(augmentation="none"),
             segmentation=dict(augmentation="none"), anomaly=dict(inputMode="tile"))
# What a training writes of the state it was given into its own record.
RECORDED = ("splitDigest", "splitCounts", "signature", "trainMembership", "driftBaseline", "reviewedBy", "enhancement",
            "photos")


def defects(api, pid):
    files = []
    for number in range(8):
        out = io.BytesIO()
        Image.new("RGB", (81 + number, 64), (200, 20 + number, 40)).save(out, "PNG")
        files.append(("files", (f"d{number}.png", out.getvalue(), "image/png")))
    job = api.post(f"/api/v2/projects/{pid}/imports", files=files, data=dict(label="defect"))
    assert wait(api, pid, job.json()["id"])["state"] == "done"


def half_without_a_defect(project):
    """The automatic search asks for photos with and without a defect in the validation."""
    with store.transaction(project) as state:
        for photo in state["photos"].values():
            if int(photo["name"].split(".")[0]) >= 10:
                photo["boxes"] = []
                if project["task"] == "segmentation":
                    empty = io.BytesIO()
                    Image.new("L", (photo["width"], photo["height"])).save(empty, "PNG")
                    photo.update(maskPng=base64.b64encode(empty.getvalue()).decode("ascii"), defectPixels={})
                    photo.pop("labelmeShapes", None)


def splits_with_both(photos, assigned=None, *, masks=False, kept=None, groups=None):
    """The product divides the photos by ids that differ from run to run, and the validation can then hold photos of
    one kind only. Here every fourth photo is in it, those with a defect and those without."""
    for pid, photo in photos:
        side = "train" if int(photo["name"].split(".")[0]) % 4 else "val"
        photo["split"] = assigned[pid] if assigned else (kept or {}).get(photo["sha256"], side)


def score(request, project, models, split, policy):
    """The second candidate is the better one."""
    second = bool(score.asked)
    score.asked.append((models[0], split))
    row = dict(modelId=models[0], total=8, missed=0 if second else 1, falseRejects=1, flaggedGood=0 if second else 1,
               review=0, wrong=0 if second else 1, photoIdsHash="same", locationHits=1, sufficientLocalization=1)
    return dict(models=[row])


def searched(tmp_path, monkeypatch, task, way, *, region=True, settle=lambda project: None):
    """The project, its search and the records of the two candidates in order."""
    from backend.main import create_app

    app = create_app(str(tmp_path / "projects"))
    app.state.device_preference = "cpu"
    for engine in ("MODU_GETITUNE_PYTHON", "MODU_ANOMALY_PYTHON"):
        monkeypatch.setenv(engine, str(stopping_engine(tmp_path)))
    # Where a server switches the pretrained files off, the further candidates would start from nothing and are left out.
    monkeypatch.delenv("MODU_GETITUNE_PRETRAINED", raising=False)
    if task == "anomaly":
        # create() covers project creation only. Each candidate also checks the stand-in engine at launch.
        monkeypatch.setattr("backend.api.v2.task_availability.anomaly_installed", lambda: True)
    monkeypatch.setattr(training_options, "available", lambda model: True)   # the engine that ends asks for no weights
    shown, score.asked = search_jobs.child_view, []

    def ended_well(request, project, jid, entry=None):
        view = shown(request, project, jid, entry)
        trained = store.job_entry(project, jid).get("manifestDigest")
        return dict(view, state="done", stage="done") if view["state"] == "failed" and trained else view

    monkeypatch.setattr(search_jobs, "child_view", ended_well)
    monkeypatch.setattr(training_options, "compare", score)
    monkeypatch.setattr(detection, "assign_splits", splits_with_both)   # detection and segmentation ask it
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        pid = create(api, "후보 비교", task)
        photos_of(api, pid, task, tmp_path)
        if task == "anomaly":
            defects(api, pid)
        if region:
            mask_the_right_edge(api, pid)
        project = opened(tmp_path, pid)
        if task in ("detection", "segmentation"):
            half_without_a_defect(project)
        settle(project)
        confirmed = dict(confirmations=["pretrained_required"])
        started = api.post(f"/api/v2/projects/{pid}/training", json=dict(candidateBudget=2, **confirmed)) \
            if way == "automatic" else api.post(f"/api/v2/projects/{pid}/training/search", json=dict(
                maxRuns=2, candidates=[{}, OTHER[task]], **confirmed))
        assert started.status_code == 202, started.text
        ended = wait(api, pid, started.json()["id"])
        assert ended["state"] == "done", ended
    jobs = store.read_state(project)["jobs"]
    search = jobs[started.json()["id"]]
    assert [row["state"] for row in search["candidates"]] == ["done", "done"]
    assert search["selectedModelId"] == search["candidates"][1]["jobId"]
    return SimpleNamespace(project=project, search=search, candidates=[
        (row["jobId"], jobs[row["jobId"]]) for row in search["candidates"]])


def manifest(found, entry):
    return model_manifests.read(found.project, entry["manifestDigest"])["state"]


def hidden_edges(entry):
    """For every photo that the engine was given: whether its right edge is painted."""
    files = [path for path in sorted(Path(entry["frozenSource"]).rglob("*"))
             if path.suffix in inspection_region.IMAGE_SUFFIXES and not path.name.endswith("-mask.png")]
    assert files
    painted = []
    for path in files:
        with Image.open(path) as image:
            painted.append(bool((np.asarray(image.convert("RGB"))[:, -2:] == FILL).all()))
    return painted


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("task", TASKS)
def test_every_candidate_is_trained_with_the_painted_photos(tmp_path, monkeypatch, task, way):
    found = searched(tmp_path, monkeypatch, task, way)
    region = store.metadata(found.project)[0][inspection_region.KEY]
    for model, entry in found.candidates:
        frozen = manifest(found, entry)
        assert inspection_region.digest_of(frozen.get(inspection_region.APPLIED)) == inspection_region.digest_of(region)
        assert all(hidden_edges(entry)), model
        assert not inspection_region.lost_in_search(found.project, entry)


def with_every_setting(project, *, enhanced=True):
    """What a training reads of the project beside the photos and the region."""
    with store.transaction(project) as state:
        state.update(missRateTarget=.02, targetReviewShare=.2, fieldFrozenAt=1.0, passRuleRevision=3)
        if enhanced and project["task"] != "anomaly":
            state["enhancementRecipe"] = EnhancementRecipe(name="밝기", method="illumination", gamma=.5).resolved()


@pytest.mark.parametrize("region", [True, False])
@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("task", TASKS)
def test_the_candidates_differ_in_their_options_only(tmp_path, monkeypatch, task, way, region):
    # The second plan of an automatic segmentation makes synthetic defects, which no enhancement goes with.
    enhanced = (task, way) != ("segmentation", "automatic")
    found = searched(tmp_path, monkeypatch, task, way, region=region,
                     settle=lambda project: with_every_setting(project, enhanced=enhanced))
    (_, first), (_, second) = found.candidates
    assert manifest(found, first) == manifest(found, second)
    for key in RECORDED:
        assert first.get(key) == second.get(key), key
    assert {split for _, split in score.asked} == {"val"}


def as_before(monkeypatch):
    """The start of a later candidate as an earlier version had it."""
    monkeypatch.setattr(inspection_region, "training_state", dict)


@pytest.mark.parametrize("task", TASKS)
def test_a_model_that_was_trained_without_the_region_of_its_search_is_known(tmp_path, monkeypatch, task):
    as_before(monkeypatch)
    found = searched(tmp_path, monkeypatch, task, "automatic")
    (_, first), (_, second) = found.candidates
    assert all(hidden_edges(first)) and not any(hidden_edges(second))
    lost = lambda entry: inspection_region.lost_in_search(found.project, entry)   # noqa: E731
    assert [lost(first), lost(second)] == [False, True]
    # The photos of the first candidate went with it. The search itself holds the region of its start.
    model_manifests.directory(found.project, first["manifestDigest"]).rename(tmp_path / "gone")
    assert lost(second)
    # A single training belongs to no search.
    assert not lost({key: value for key, value in second.items() if key != "searchId"})


@pytest.mark.parametrize("region", [None, "outside is reviewed"])
def test_nothing_is_said_where_nothing_was_hidden(tmp_path, monkeypatch, region):
    """An area that a person looks at is not painted, so the photos of the candidates are the same."""
    as_before(monkeypatch)

    def settle(project):
        if region:
            with store.transaction(project) as state:
                state[inspection_region.KEY] = dict(inspection_region.empty(1), include=[
                    dict(kind="rect", points=[[0, 0], [.9, 1]])])

    found = searched(tmp_path, monkeypatch, "classification", "automatic", region=False, settle=settle)
    assert not any(inspection_region.lost_in_search(found.project, entry) for _, entry in found.candidates)


@pytest.mark.parametrize("task", ["classification", "detection"])
def test_the_result_page_is_told_and_the_designation_is_not_refused(tmp_path, monkeypatch, task):
    as_before(monkeypatch)
    found = searched(tmp_path, monkeypatch, task, "automatic")
    monkeypatch.setattr(routes, "_model", lambda request, project, model, **given: store.job_entry(project, model))
    monkeypatch.setattr(routes, "_project", lambda request: found.project)
    said = []
    for model, _ in found.candidates:
        with store.edit_job(found.project, model) as entry:
            entry.update(last_state="done", frozenResults=dict(modelId=model, split="test", total=2, correct=2))
        answer = routes.model_results(found.project["id"], model, SimpleNamespace(headers={}, state=SimpleNamespace()))
        said.append(answer.get("regionLostInTraining", False))
    assert said == [False, True]
    # The approval does not ask it: the region that is in force sends every pass of the project to a person.
    state = store.read_state(found.project)
    assert inspection_region.hidden(state)
    first, second = (inspection_region.pass_context(found.project, model, state) for model, _ in found.candidates)
    assert first["regionHold"] == second["regionHold"] == inspection_region.HIDDEN_REASON
