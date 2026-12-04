import os
from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.api.v2 import training_options as opts
from backend.api.v2.errors import ApiV2Error
from backend.tests.test_api_v2 import create, imported, wait
from backend.tests.test_getitune_journey import live_daemon


@pytest.mark.parametrize(
    "setting",
    [
        dict(inputSize=191),
        dict(epochs=0),
        dict(patience=0),
        dict(batchSize=33),
        dict(learningRate=1),
        dict(classWeights={"ok": 0}),
        dict(splitRatios=[0.7, 0.5, 0]),
        dict(seed=-1),
        dict(pretrained=True),
        dict(model="yolo26"),
        dict(tileSize=512),
        dict(augmentation="flip"),
        dict(warmStart="../model"),
        dict(batchSize="4"),
    ],
)
def test_invalid_setting(setting):
    with pytest.raises((ApiV2Error, ValidationError)):
        opts.resolve(
            "classification", opts.Advanced(**setting), {"pretrained": False}, "cpu"
        )


def test_memory_refusal_before_start(monkeypatch):
    monkeypatch.setenv("MODU_GETITUNE_PYTHON", "unused")
    monkeypatch.setattr(
        opts.subprocess, "check_output", lambda *args, **kw: str(3 * 1024**3)
    )
    with pytest.raises(ApiV2Error, match="GPU"):
        opts.resolve(
            "classification",
            opts.Advanced(batchSize=32),
            dict(pretrained=False, batch_size=2),
            "cuda:0",
        )


@pytest.mark.skipif(
    not os.getenv("MODU_GETITUNE_PYTHON"),
    reason="isolated training interpreter required",
)
def test_advanced_journey(tmp_path):
    with live_daemon(tmp_path) as start:
        api, _ = start()
        project = create(api)
        imported(api, project, per_label=12)
        base = f"/api/v2/projects/{project}"
        catalogue = api.get(base + "/training/catalogue").json()
        expected = "frozen_resnet18" if opts.frozen_available() else "efficientnet_b0"
        assert catalogue["default"] == expected
        candidates = [
            dict(
                model=m,
                inputSize=128,
                batchSize=4,
                epochs=1,
                patience=2,
                learningRate=0.002,
                seed=7,
                augmentation=a,
                classWeights={"OK": 1, "NG": 2},
                pretrained=False,
                splitRatios=[0.6, 0.2, 0.2],
            )
            for m, a in zip(opts.MODELS["classification"], ["none", "strong"])
        ]
        import requests

        search = requests.post(
            api.base + base + "/training/search",
            headers=api.headers,
            json=dict(maxRuns=2, candidates=candidates),
            timeout=420,
        )
        assert search.status_code == 202, search.text
        assert search.json()["runs"] == 0
        ranked = wait(api, project, search.json()["id"], timeout=420)
        assert ranked["state"] == "done", ranked
        assert (
            ranked["runs"] == 2
            and ranked["usedForSelection"]
            and ranked["split"] == "val"
        )
        models = [r["modelId"] for r in ranked["models"]]
        response = api.patch(base + "/models/" + models[0], json={"name": "후보 A", "note": "기록"})
        assert response.json() == {"id": models[0], "name": "후보 A", "note": "기록"}
        entries = {row["id"]: row for row in api.get(base + "/models").json()["items"]}
        row = entries[models[0]]
        assert row["name"] == "후보 A" and row["searchId"] == search.json()["id"]
        assert row["validationOnly"] and row["trainingOptions"]["inputSize"] == 128
        assert row["metrics"]["val"]["total"] == row["splitCounts"]["val"]
        compared = api.post(base + "/models/compare", json=dict(models=models))
        assert compared.status_code == 200, compared.text
        comparison = compared.json()
        assert all(row["total"] == comparison["total"] and row["photoIdsHash"] == comparison["photoIdsHash"]
                   for row in comparison["models"])
        assert (
            compared.json()["split"] == "test"
            and not compared.json()["usedForSelection"]
        )
        assert (
            api.put(base + f"/models/{models[1]}/active").json()["activeModelId"]
            == models[1]
        )
        settings = api.get(base + f"/models/{models[1]}/results").json()[
            "trainingOptions"
        ]
        assert all(settings[k] == v for k, v in candidates[1].items())
        assert settings["effectiveBatch"] == 4 and settings["epochsRun"] == 1
        transforms = settings["transforms"]
        assert all(
            "Flip" not in t["class_path"] for t in transforms["cpu"] + transforms["gpu"]
        )
        (jitter,) = [
            t for t in transforms["gpu"] if t["class_path"].endswith("ColorJiggle")
        ]
        assert jitter["init_args"]["brightness"] == 0.25
        assert api.get(base).json()["activeModelId"] == models[1]
        assert {r["id"] for r in api.get(base + "/models").json()["items"]} == set(
            models
        )
        mismatch = dict(candidates[0], inputSize=224, warmStart=models[0])
        assert (
            api.post(base + "/training", json=dict(advanced=mismatch)).status_code
            == 422
        )
        warm = api.post(
            base + "/training",
            json=dict(advanced=dict(**candidates[0], warmStart=models[0])),
        )
        assert warm.status_code == 202, warm.text
        assert wait(api, project, warm.json()["id"])["state"] == "done"
        results_url = base + f"/models/{models[1]}/results"
        before = api.get(results_url).json()
        held = [p for p in api.get(base + "/photos").json()["items"] if p["split"] == "test"]
        assert len(held) >= 2
        edit, remove = held[:2]
        assert api.patch(base + "/photos/" + edit["id"], json={"label": "NG" if edit["label"] == "OK" else "OK"}).status_code == 200
        assert api.delete(base + "/photos/" + remove["id"]).status_code == 200
        assert api.get(results_url).json() == before
        assert api.post(base + "/models/compare", json=dict(models=models)).json() == comparison
        url = base + f"/models/{models[1]}/evaluations"
        evaluated = api.post(url)
        assert evaluated.status_code == 201, evaluated.text
        record = evaluated.json()
        assert record["exclusions"] == {remove["id"]: "removed"}
        assert record["evaluated"] == len(held) - 1
        assert record["partial"] == (record["coverage"] < .9)
        assert api.get(url).json() == [record]
        assert api.get(results_url).json() == before


@pytest.mark.parametrize("task", ["segmentation", "detection", "anomaly"])
def test_other_models(tmp_path, task):
    import requests
    from backend.tests.test_api_v2_segmentation import sample
    from backend.tests.test_api_v2_patchcore import upload

    if (
        not os.getenv("MODU_GETITUNE_PYTHON")
        or task == "anomaly"
        and not os.getenv("MODU_ANOMALY_WEIGHTS")
    ):
        pytest.skip("isolated engines and approved weights required")
    with live_daemon(tmp_path) as start:
        api, _ = start()
        project = create(api, task, task)
        base = f"/api/v2/projects/{project}"
        if task == "anomaly":
            upload(api, project, 12)
        else:
            job = api.post(
                base + "/imports", files=[f for i in range(12) for f in sample(i)]
            ).json()
            assert wait(api, project, job["id"])["state"] == "done"
        # A two-run search accepts two candidates even when the catalogue is larger.
        models = opts.MODELS[task][:2]
        options = [dict(model=m, inputSize=opts.SIZES[task][0], seed=9) for m in models]
        for option in options:
            if task != "anomaly":
                option.update(epochs=1, batchSize=2, augmentation="standard")
            if task == "detection":
                option.update(classWeights={"pit": 2})
            if task == "segmentation":
                option.update(tileSize=256, classWeights={"background": 1, "pit": 5})
        reply = requests.post(
            api.base + base + "/training/search",
            headers=api.headers,
            json=dict(maxRuns=2, candidates=options),
            timeout=420,
        )
        assert reply.status_code == 202, reply.text
        done = wait(api, project, reply.json()["id"], timeout=420)
        assert done["state"] == "done", done
        entries = done["models"]
        assert len(entries) == 2
        ids = [e["modelId"] for e in entries]
        if task != "detection":
            for model in ids:
                (root,) = tmp_path.glob(f"projects/*/models/{model}")
                assert not (root / f"{task}-results.json").exists()
                assert (root / "validation-only.json").is_file()
        compared = api.post(base + "/models/compare", json=dict(models=ids))
        assert compared.status_code == 200, compared.text
        assert all(
            e["sizeBytes"] > 0 and e["msPerPhoto"] > 0
            for e in compared.json()["models"]
        )


def test_custom_split_keeps_existing_photos_and_places_new_groups():
    photos = {
        str(i): dict(sha256=str(i), label="OK", split=None) for i in range(12)
    }
    state = dict(photos=photos, jobs={})
    first = opts.apply_split(dict(task="classification"), state, [.6, .2, .2], 7)
    state.update(jobs={"j": dict(kind="training")}, frozenTrainingSplits=first)
    held = next(pid for pid, split in first.items() if split == "test")
    photos["duplicate"] = dict(sha256=held, label="OK", split=None)
    photos["new"] = dict(sha256="new", label="OK", split=None)
    second = opts.apply_split(dict(task="classification"), state, [.6, .2, .2], 7)
    assert second["duplicate"] == "test"
    assert all(second[pid] == split for pid, split in first.items())
    assert second["new"] in ("train", "val", "test")


@pytest.mark.parametrize("bad", [
    dict(epochs=2), dict(batchSize=4), dict(patience=2), dict(learningRate=.01),
    dict(augmentation="strong"), dict(classWeights={"good": 2}), dict(pretrained=False),
    dict(warmStart="job_prior"),
])
def test_anomaly_refuses_inapplicable_settings(bad):
    with pytest.raises(ApiV2Error):
        opts.resolve("anomaly", opts.Advanced(**bad), {}, "cpu")


@pytest.mark.parametrize("candidates", [
    [{}, {}, {}],
    [dict(splitRatios=[.6, .2, .2], seed=7), dict(splitRatios=[.6, .2, .2], seed=8)],
])
def test_search_refuses_invalid_plan_before_start(monkeypatch, candidates):
    import asyncio
    from backend.api.v2 import routes

    monkeypatch.setattr(routes, "_project", lambda request: {"task": "classification"})
    monkeypatch.setattr(routes, "_start_training", lambda *args, **kwargs: pytest.fail("unexpected launch"))
    with pytest.raises(ApiV2Error):
        asyncio.run(opts.search_models("project", None, opts.Search(maxRuns=2, candidates=candidates)))


@pytest.mark.skipif(not os.environ.get("MODU_GETITUNE_PYTHON"), reason="isolated engine required")
@pytest.mark.parametrize("restart", [False, True])
def test_search_cancels_current_child_and_never_launches_next(tmp_path, restart):
    with live_daemon(tmp_path) as start:
        api, daemon = start()
        pid = create(api)
        imported(api, pid, per_label=12)
        base = f"/api/v2/projects/{pid}"
        plan = dict(maxRuns=2, candidates=[dict(inputSize=128, epochs=100)] * 2)
        headers = {"Idempotency-Key": "same-plan"}
        accepted = api.post(base+"/training/search", json=plan, headers=headers)
        assert accepted.status_code == 202, accepted.text
        search = accepted.json()["id"]
        assert api.post(base+"/training/search", json=plan, headers=headers).json()["id"] == search
        assert api.get(base).json()["latestSearchId"] == search
        live = wait(api, pid, search, condition=lambda v: any(
            c.get("progress", {}).get("stage") == "training" for c in v["candidates"]))
        child = live["candidates"][0]["jobId"]
        assert live["runs"] == 1
        if restart:
            daemon.kill()
            daemon.wait(timeout=30)
            api, _ = start()
        else:
            assert api.post(base+f"/jobs/{search}/cancel").status_code == 202
        ended = wait(api, pid, search)
        assert ended["state"] == ("failed" if restart else "stopped"), ended
        if restart:
            assert "재시작" in ended["error"]
        assert ended["candidates"][0]["state"] in ("failed", "cancelled")
        assert ended["candidates"][1]["state"] == "cancelled" and ended["runs"] == 1
        assert ended["selectedModelId"] is None
        assert wait(api, pid, child)["state"] in ("failed", "stopped")


def test_assistant_receives_search_winner_and_candidate_metrics():
    from backend.assistant.runtime import Runtime

    runtime = object.__new__(Runtime)
    result = runtime.compact({}, {
        "selectedModelId": "job_winner", "runs": 2, "maxRuns": 3,
        "candidates": [{"jobId": "job_winner", "state": "done",
                        "validation": {"missed": 0, "falseRejects": 2, "review": 5}}],
    })
    assert result["selectedModelId"] == "job_winner" and result["runs"] == 2
    assert result["candidates"][0]["validation"] == dict(missed=0, falseRejects=2, review=5)
