import io
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace

from PIL import Image
import pytest

from backend.api.v2 import durations, store
from backend.api.v2.automatic_training import winner
from backend.tests.learnable_photos import imported_learnable
from backend.tests.test_api_v2 import save_good_label, create, imported, server, wait
from backend.tests.test_crosscheck_verdict import project_of
from backend.tests.test_getitune_journey import EVERY_CANDIDATE, live_daemon
from backend.tests.training_end import require_done


def scored(missed, flagged, hits=4, cohort="val"):
    return dict(state="done", validation=dict(missed=missed, flaggedGood=flagged,
                                               locationHits=hits, photoIdsHash=cohort))


def test_budget_selection_keeps_baseline_for_tradeoffs_and_unmatched_validation():
    baseline = scored(5, 3)
    assert winner([baseline, scored(1, 4), scored(3, 3, 2), scored(0, 0, cohort="other")]) is baseline
    lower_misses = scored(3, 3)
    assert winner([baseline, scored(4, 1), lower_misses]) is lower_misses
    improved = scored(4, 3)
    assert winner([baseline, improved, scored(4, 3), dict(state="failed")]) is improved


def test_detection_selection_considers_the_watch_localization_check():
    from backend.api.v2.localization_gate import sufficient_localization

    def candidate(found, missed, flagged=4):
        row = scored(0, flagged, hits=0)
        counts = {"scratch": {"found": found, "missed": missed}}
        row["validation"]["sufficientLocalization"] = sufficient_localization(counts)
        return row

    baseline = candidate(0, 6)
    usable = candidate(5, 1)
    assert winner([baseline, usable]) is usable
    assert winner([usable, candidate(0, 6, flagged=3)]) is usable
    assert winner([baseline, candidate(5, 1, flagged=5)]) is baseline
    assert winner([baseline, candidate(1, 9)]) is baseline


@pytest.mark.parametrize("task", ["segmentation", "detection", "anomaly"])
def test_plans_use_training_labels_and_require_distinct_validation_groups(monkeypatch, task):
    from backend.api.v2 import automatic_training, missed_evidence, routes, store

    splits = dict(donor="train", clear="train", bad="val", good="val")
    photos = {pid: dict(sha256=pid, label="defect" if pid in ("donor", "bad") else "good",
                        reviewed=True, boxes=[dict(cls="pit")] if pid in ("donor", "bad") else [],
                        defectPixels={"pit": 20} if pid in ("donor", "bad") else {}) for pid in splits}
    monkeypatch.setattr(store, "read_state", lambda project: {"photos": photos})
    monkeypatch.setattr(missed_evidence, "overlay", lambda project, state: state)  # no catalogue to read misses from
    monkeypatch.setattr(routes, "_prepare_split", lambda *args: splits)
    monkeypatch.setattr(automatic_training.options, "available", lambda model: False)
    project = {"task": task}
    plans = automatic_training.candidates(None, project, 4)
    assert len(plans) == 4 and plans[0].model_dump(exclude_none=True) == {}
    if task == "segmentation":
        assert plans[1].synthesis.targetClass == "pit"
        photos["donor"]["defectPixels"] = {}
        assert all(p.synthesis is None for p in automatic_training.candidates(None, project, 4))
    photos["bad"]["groupKey"] = photos["clear"]["groupKey"] = "same physical part"
    assert automatic_training.candidates(None, project, 4) == []


def test_single_training_and_automatic_fallback_keep_working(server):
    _, api = server
    pid = create(api)
    imported(api, pid)
    base = f"/api/v2/projects/{pid}"
    single = api.post(base + "/training", json={"candidateBudget": 1}).json()
    assert single["kind"] == "training"
    assert wait(api, pid, single["id"])["state"] == "done"

    # This server uses the smoke classifier, which supports only the baseline.
    search = api.post(base + "/training", json={"candidateBudget": 4}).json()
    assert len(search["candidates"]) == 1 and not search["usedForSelection"]
    done = wait(api, pid, search["id"])
    assert done["state"] == "done" and done["selectedModelId"] == done["candidates"][0]["jobId"]


def test_the_first_candidate_time_never_comes_from_other_kinds_of_runs(server):
    app, api = server
    pid = create(api)
    imported(api, pid)
    base = f"/api/v2/projects/{pid}"

    def first(body=None):
        reply = api.post(base + "/training/estimate?validationOnly=true", json=body or {"advanced": None})
        assert reply.status_code == 200, reply.text
        return reply.json()

    assert first() == dict(estimatedSeconds=None, basis=None)
    single = api.post(base + "/training", json={"candidateBudget": 1}).json()
    assert wait(api, pid, single["id"])["state"] == "done"
    # A complete run also evaluates the test photos, so it is not evidence for one candidate.
    assert api.get(base + "/training/estimate?speed=fast").json()["estimatedSeconds"] > 0
    assert first() == dict(estimatedSeconds=None, basis=None)

    recorded = store.job_entry(project_of(app, pid), single["id"])["durationBasis"]
    request = SimpleNamespace(app=app)
    for name, seconds in (("one", 90), ("two", 150), ("three", 600)):
        durations.record(request, pid, "job_" + name, {**recorded, "validationOnly": True}, seconds)
    found = first()
    assert found["estimatedSeconds"] == 150 and len(found["basis"]["samples"]) == 3
    # The precise setting and another number of photos are different work.
    assert first({"advanced": None, "speed": "precise"})["estimatedSeconds"] is None
    imported(api, pid, per_label=1, offset=100)
    assert first() == dict(estimatedSeconds=None, basis=None)


@pytest.mark.parametrize("only_default", [False, True], ids=["only-precision-file", "only-fast-file"])
def test_the_whole_time_needs_a_record_of_every_candidate_that_would_run(server, monkeypatch, only_default):
    """The first candidate can end in seconds and the next one take many minutes: never a partial sum."""
    app, api = server
    monkeypatch.setattr(app.state, "v2_training_profile", "product")
    from backend.api.v2 import routes, training_options
    monkeypatch.setenv("MODU_GETITUNE_PYTHON", sys.executable)
    monkeypatch.delenv("MODU_GETITUNE_PRETRAINED", raising=False)
    monkeypatch.setattr(routes, "_getitune_device", lambda *args, **kwargs: "cpu")
    monkeypatch.setattr(training_options, "frozen_available", lambda: only_default)
    precision = training_options.MODELS["classification"][1]
    monkeypatch.setattr(training_options, "available", lambda model: not only_default and model == precision)
    pid = create(api)
    imported(api, pid, per_label=12)
    asked, estimate, request = [], durations.estimate, SimpleNamespace(app=app)

    def spy(request, project, basis, device=None):
        asked.append(basis)
        return estimate(request, project, basis, device)

    monkeypatch.setattr(durations, "estimate", spy)

    def whole(runs=2):
        asked.clear()
        reply = api.post(f"/api/v2/projects/{pid}/training/estimate?automaticRuns={runs}", json={})
        assert reply.status_code == 200, reply.text
        return reply.json()

    nothing = dict(estimatedSeconds=None, basis=None)
    assert whole() == nothing
    first, = asked
    assert first["device"] == "cpu" and "advanced" not in first
    if only_default:
        assert "validationOnly" not in first
        durations.record(request, pid, "job_only", first, 35)
        assert whole() == dict(estimatedSeconds=35, basis={"automaticRuns": 1, "shortest": 35, "longest": 35})
        assert asked == [first]
        return
    assert first["validationOnly"]
    durations.record(request, pid, "job_first", first, 35)
    assert whole() == nothing
    second = asked[1]
    assert second["advanced"]["model"] == precision and second["advanced"]["pretrained"] is True
    # The same candidate on another device, or on photos of another size, is no record of this one.
    for name, other in (("device", dict(device="cuda")), ("size", dict(photoSizes="0" * 16))):
        durations.record(request, pid, "job_" + name, {**second, **other}, 1)
    assert whole() == nothing
    durations.record(request, pid, "job_second", second, 754)
    assert whole() == dict(estimatedSeconds=789, basis={"automaticRuns": 2, "shortest": 789, "longest": 789})
    durations.record(request, pid, "job_third", first, 95)
    assert whole()["basis"] == {"automaticRuns": 2, "shortest": 789, "longest": 849}
    # The precise setting compares more candidates, and one more photo is different work.
    assert whole(4) == nothing
    imported(api, pid, per_label=1, offset=100)
    assert whole() == nothing


def test_automatic_sample_time_uses_the_same_rounds_as_training(server, monkeypatch):
    from backend.api.v2 import automatic_training, routes, sample_recipe, training_options

    app, api = server
    monkeypatch.setattr(app.state, "v2_training_profile", "product")
    monkeypatch.setenv("MODU_GETITUNE_PYTHON", sys.executable)
    monkeypatch.setenv("MODU_GETITUNE_PRETRAINED", "0")
    monkeypatch.setattr(routes, "_getitune_device", lambda *args, **kwargs: "cpu")
    monkeypatch.setattr(training_options, "frozen_available", lambda: True)
    # The same two planned candidates as EVERY_CANDIDATE in the engine test below.
    monkeypatch.setattr(automatic_training, "from_nothing", lambda *args: None)
    pid = api.post("/api/v2/sample-project").json()["id"]
    asked = []

    def record_basis(request, project, basis):
        asked.append(basis)
        return dict(estimatedSeconds=12, basis=None)

    monkeypatch.setattr(durations, "estimate", record_basis)
    response = api.post(f"/api/v2/projects/{pid}/training/estimate?automaticRuns=2", json={})
    assert response.status_code == 200, response.text
    first, second = asked
    assert first["sample"] and "advanced" not in first
    assert second["scratchRounds"] == sample_recipe.SETTINGS["epochs"]
    assert second["advanced"]["batchSize"] == sample_recipe.SETTINGS["batchSize"]
    assert second["advanced"]["augmentation"] == "strong"


def test_every_look_before_the_start_of_the_sample_names_its_own_rounds(server, monkeypatch):
    """Without a pretrained file the sample trains with settings of its own. The time of one candidate was asked with the
    rounds of a customer's project, so an earlier training of the sample was never found."""
    from backend.api.v2 import routes, sample_recipe, training_options

    app, api = server
    monkeypatch.setattr(app.state, "v2_training_profile", "product")
    monkeypatch.setenv("MODU_GETITUNE_PYTHON", sys.executable)
    monkeypatch.setenv("MODU_GETITUNE_PRETRAINED", "0")
    monkeypatch.setattr(routes, "_getitune_device", lambda *args, **kwargs: "cpu")
    monkeypatch.setattr(training_options, "frozen_available", lambda: False)
    pid = api.post("/api/v2/sample-project").json()["id"]
    asked = []
    monkeypatch.setattr(durations, "estimate", lambda request, project, basis, device=None: asked.append(basis) or dict(
        estimatedSeconds=None, basis=None))
    base = f"/api/v2/projects/{pid}/training"
    looks = [api.get(base + "/estimate"), api.post(base + "/estimate?validationOnly=false", json={}),
             api.post(base + "/preflight", json={})]
    assert [look.status_code for look in looks] == [200] * 3, [look.text for look in looks]
    assert [look.json()["fromNothing"]["rounds"] for look in looks] == [sample_recipe.SETTINGS["epochs"]] * 3
    page, alone = asked
    assert alone == {**page, "device": "cpu"} and "advanced" not in alone


@pytest.mark.skipif(not os.getenv("MODU_GETITUNE_PYTHON"), reason="isolated product engine required")
@pytest.mark.parametrize("budget, photos, setup", [
    (2, 160, EVERY_CANDIDATE), (4, 40, EVERY_CANDIDATE), (2, "sample", EVERY_CANDIDATE), (4, 40, None),
], ids=["2", "4", "few photos and no test photos", "as installed"])
def test_budget_from_training_endpoint(tmp_path, budget, photos, setup):
    with live_daemon(tmp_path, setup=setup) as start:
        client, _ = start()
        few = photos == "sample"
        if few:
            # The product's own sample: 24 photos, so none is set aside as a test photo.
            pid = client.post("/api/v2/sample-project").json()["id"]
        else:
            pid = create(client)
            imported_learnable(client, pid, per_label=photos)
        base = f"/api/v2/projects/{pid}"
        body = dict(candidateBudget=budget)
        headers = {"Idempotency-Key": "one-click-normal"}
        first = client.post(base + "/training", json=body, headers=headers)
        assert first.status_code == 202, first.text
        job = first.json()
        # A training from nothing has one setting (scratch_recipe), so without the feature model it is one candidate.
        # With it, the others have no file here (MODU_GETITUNE_PRETRAINED=0) and none is planned beside it (R283).
        fast = client.get(base + "/training/catalogue").json()["default"] == "frozen_resnet18"
        reason = "from_nothing" if not fast else None if setup else "others_from_nothing"
        assert job["singleReason"] == client.get(base + "/training/estimate").json()["singleReason"] == reason
        if reason:
            budget = 1
        assert job["automatic"] and len(job["candidates"]) == budget
        assert client.post(base + "/training", json=body, headers=headers).json()["id"] == job["id"]
        done = wait(client, pid, job["id"], timeout=1200, while_moving=True)
        assert done["state"] == "done", done
        rows = done["candidates"]
        assert [r["state"] for r in rows] == ["done"] * budget, rows
        if budget == 1:  # one candidate is not compared with anything, so it has no scores for a choice
            assert done["selectedModelId"] == rows[0]["jobId"]
        else:
            assert len({r["validation"]["photoIdsHash"] for r in rows}) == 1
            assert done["selectedModelId"] == winner(rows)["jobId"]
        project = client.get(base).json()
        assert project["latestAutoModelId"] == done["selectedModelId"]
        result = client.get(base + "/models/" + done["selectedModelId"] + "/results")
        assert result.status_code == 200, result.text
        assert result.json()["split"] == ("val" if few else "test")
        assert result.json()["usedForSelection"] is few
        # Each candidate is found again among the runs of the same condition, and the screen shows their sum.
        plan = client.post(f"{base}/training/estimate?validationOnly={str(len(rows) > 1).lower()}",
                           json={"advanced": None, "speed": "fast" if body["candidateBudget"] == 2 else "precise"}).json()
        assert [s["jobId"] for s in plan["basis"]["samples"]] == [rows[0]["jobId"]]
        assert plan["estimatedSeconds"] == pytest.approx(rows[0]["progress"]["elapsedSeconds"])
        assert all(r["progress"]["elapsedSeconds"] > 0 for r in rows)
        whole = client.post(f"{base}/training/estimate?automaticRuns={body['candidateBudget']}", json={}).json()
        assert whole["basis"]["automaticRuns"] == len(rows)
        assert whole["estimatedSeconds"] == pytest.approx(sum(r["progress"]["elapsedSeconds"] for r in rows))

@pytest.mark.skipif(not os.getenv("MODU_GETITUNE_PYTHON"), reason="isolated product engine required")
def test_segmentation_compares_real_masks_with_training_only_paste(tmp_path):
    from backend.tests.test_api_v2_segmentation import sample

    with live_daemon(tmp_path) as start:
        api, _ = start()
        pid = create(api, task="segmentation")
        base = f"/api/v2/projects/{pid}"
        files = []
        for i in range(24):
            image, ann = sample(i)
            if i % 2:
                obj = json.loads(ann[1][1])
                obj["shapes"] = []
                ann = ("files", (ann[1][0], json.dumps(obj), "application/json"))
                plain = io.BytesIO()   # a good photo shows no defect (R789)
                Image.new("RGB", (96, 96), (20 + i, 25, 25)).save(plain, "PNG")
                image = ("files", (image[1][0], plain.getvalue(), "image/png"))
            files.extend((image, ann))
        imported_job = api.post(base + "/imports", files=files)
        assert wait(api, pid, imported_job.json()["id"])["state"] == "done"
        # Each part has one normal view and one defect view. Whole-part splits
        # keep both roles in validation regardless of the generated photo IDs.
        photos = api.get(base + "/photos").json()["items"]
        assert len(photos) == 24
        for photo in photos:
            part = int(Path(photo["name"]).stem) // 2
            grouped = api.patch(f'{base}/photos/{photo["id"]}', json={"groupKey": f"part-{part}"})
            assert grouped.status_code == 200, grouped.text
        job = api.post(base + "/training", json={"candidateBudget": 2, "confirmations": ["pretrained_required"]}).json()
        assert len(job["candidates"]) == 2, job
        assert job["candidates"][1]["options"]["synthesis"]["mode"] == "mixed"
        done = wait(api, pid, job["id"], timeout=1200, while_moving=True)
        require_done(done)
        baseline, pasted = done["candidates"]
        assert baseline["state"] == pasted["state"] == "done", done
        assert baseline["validation"]["photoIdsHash"] == pasted["validation"]["photoIdsHash"]
        assert pasted["validation"]["locationHits"] >= 0
        assert api.get(base + "/models/" + done["selectedModelId"] + "/results").status_code == 200


# The comparison and the check at the end of the training disagree about the first model a server compares.
FIRST_IS_DROPPED = """
from backend.api.v2 import search_jobs
first = []
def dropped(metrics):
    first.append(metrics["modelId"])
    return metrics["modelId"] == first[0]
search_jobs.learned_nothing = dropped
"""


@pytest.mark.skipif(not os.getenv("MODU_GETITUNE_PYTHON"), reason="isolated product engine required")
def test_a_candidate_the_comparison_drops_is_no_model_at_any_door(tmp_path):
    """R284: its training had ended as completed, and the model was listed, judged photos and could be designated."""
    from backend.tests.learnable_photos import coloured

    with live_daemon(tmp_path, setup=FIRST_IS_DROPPED) as start:
        api, daemon = start()
        pid = create(api)
        base = f"/api/v2/projects/{pid}"
        imported_learnable(api, pid, per_label=24)
        save_good_label(api, base, "OK").raise_for_status()
        same = dict(model=api.get(base + "/training/catalogue").json()["default"])
        started = api.post(base + "/training/search", json=dict(maxRuns=2, candidates=[same, same]))
        assert started.status_code == 202, started.text
        done = wait(api, pid, started.json()["id"], timeout=1200, while_moving=True)
        dropped, kept = done["candidates"]
        assert (done["state"], dropped["state"], kept["state"]) == ("done", "failed", "done"), done
        assert done["selectedModelId"] == kept["jobId"]

        def closed():
            job, model = dropped["jobId"], f"{base}/models/{dropped['jobId']}"
            view = api.get(f"{base}/jobs/{job}").json()
            assert (view["state"], view["failure"]["code"], view.get("modelId")) == ("failed", "nothing_learned", None)
            assert [m["id"] for m in api.get(base + "/models").json()["items"]] == [kept["jobId"]]
            assert api.get(base).json()["latestModelId"] == kept["jobId"]
            refused = [api.post(model + "/predict", files={"file": coloured("OK", 90)}), api.get(model + "/results"),
                       api.get(model + "/designation-preview"), api.get(model + "/routing-forecast"),
                       api.put(model + "/active", json={"reason": "지정 시도"}),
                       api.post(base + "/models/compare", json={"models": [job, kept["jobId"]]})]
            assert [r.status_code // 100 for r in refused] == [4] * len(refused), [r.text[:200] for r in refused]
            curves = api.get(f"{base}/trainings/{done['id']}/curves").json()["series"]
            assert [c["state"] for c in curves] == ["failed", "done"]

        closed()
        assert api.post(f"{base}/models/{kept['jobId']}/predict", files={"file": coloured("OK", 90)}).status_code == 200
        daemon.kill()
        daemon.wait(timeout=30)
        api, _ = start()
        closed()
