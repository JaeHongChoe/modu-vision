import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

from backend.api.v2 import durations, store
from backend.api.v2.automatic_training import winner
from backend.tests.test_api_v2 import create, imported, server, wait
from backend.tests.test_crosscheck_verdict import project_of
from backend.tests.test_getitune_journey import live_daemon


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
    from backend.api.v2 import automatic_training, routes, store

    splits = dict(donor="train", clear="train", bad="val", good="val")
    photos = {pid: dict(sha256=pid, label="defect" if pid in ("donor", "bad") else "good",
                        reviewed=True, boxes=[dict(cls="pit")] if pid in ("donor", "bad") else [],
                        defectPixels={"pit": 20} if pid in ("donor", "bad") else {}) for pid in splits}
    monkeypatch.setattr(store, "read_state", lambda project: {"photos": photos})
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


def test_the_whole_time_needs_a_record_of_every_candidate_that_would_run(server, monkeypatch):
    """The first candidate can end in seconds and the next one take many minutes: never a partial sum."""
    app, api = server
    monkeypatch.setattr(app.state, "v2_training_profile", "product")
    monkeypatch.setenv("MODU_GETITUNE_PYTHON", sys.executable)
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
    assert first["device"] == "cpu" and first["validationOnly"] and "advanced" not in first
    durations.record(request, pid, "job_first", first, 35)
    assert whole() == nothing
    second = asked[1]
    assert second["advanced"]
    # The same candidate on another device, or on photos of another size, is no record of this one.
    for name, other in (("device", dict(device="cuda")), ("size", dict(photoSizes="0" * 16))):
        durations.record(request, pid, "job_" + name, {**second, **other}, 1)
    assert whole() == nothing
    durations.record(request, pid, "job_second", second, 754)
    assert whole() == dict(estimatedSeconds=789, basis={"automaticRuns": 2})
    # The precise setting compares more candidates, and one more photo is different work.
    assert whole(4) == nothing
    imported(api, pid, per_label=1, offset=100)
    assert whole() == nothing


@pytest.mark.skipif(not os.getenv("MODU_GETITUNE_PYTHON"), reason="isolated product engine required")
@pytest.mark.parametrize("budget", [2, 4])
def test_budget_from_training_endpoint(tmp_path, budget):
    with live_daemon(tmp_path) as start:
        client, _ = start()
        pid = create(client)
        imported(client, pid, per_label=16 if budget == 2 else 12)
        base = f"/api/v2/projects/{pid}"
        body = dict(candidateBudget=budget)
        headers = {"Idempotency-Key": "one-click-normal"}
        first = client.post(base + "/training", json=body, headers=headers)
        assert first.status_code == 202, first.text
        job = first.json()
        assert job["automatic"] and len(job["candidates"]) == budget
        assert client.post(base + "/training", json=body, headers=headers).json()["id"] == job["id"]
        done = wait(client, pid, job["id"], timeout=1200, while_moving=True)
        assert done["state"] == "done", done
        rows = done["candidates"]
        assert [r["state"] for r in rows] == ["done"] * budget, rows
        assert len({r["validation"]["photoIdsHash"] for r in rows}) == 1
        assert done["selectedModelId"] == winner(rows)["jobId"]
        project = client.get(base).json()
        assert project["latestAutoModelId"] == done["selectedModelId"]
        result = client.get(base + "/models/" + done["selectedModelId"] + "/results")
        assert result.status_code == 200, result.text
        assert result.json()["split"] == ("test" if budget == 2 else "val")
        assert result.json()["usedForSelection"] is (budget == 4)
        # Each candidate is found again among the runs of the same condition, and the screen shows their sum.
        plan = client.post(base + "/training/estimate?validationOnly=true",
                           json={"advanced": None, "speed": "fast" if budget == 2 else "precise"}).json()
        assert [s["jobId"] for s in plan["basis"]["samples"]] == [rows[0]["jobId"]]
        assert plan["estimatedSeconds"] == pytest.approx(rows[0]["progress"]["elapsedSeconds"])
        assert all(r["progress"]["elapsedSeconds"] > 0 for r in rows)
        whole = client.post(f"{base}/training/estimate?automaticRuns={budget}", json={}).json()
        assert whole["basis"] == {"automaticRuns": budget}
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
        assert done["state"] == "done", done
        baseline, pasted = done["candidates"]
        assert baseline["state"] == pasted["state"] == "done", done
        assert baseline["validation"]["photoIdsHash"] == pasted["validation"]["photoIdsHash"]
        assert pasted["validation"]["locationHits"] >= 0
        assert api.get(base + "/models/" + done["selectedModelId"] + "/results").status_code == 200
