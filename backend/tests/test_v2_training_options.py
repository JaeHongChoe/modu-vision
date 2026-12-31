import os
from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.api.v2 import training_options as opts
from backend.api.v2.errors import ApiV2Error
from backend.tests.learnable_photos import imported_learnable
from backend.tests.test_api_v2 import create, imported, server, wait
from backend.tests.test_getitune_journey import live_daemon, unlearned_is_kept
from backend.tests.training_end import require_done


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
def test_invalid_setting(monkeypatch, setting):
    monkeypatch.setattr(opts, "available", lambda model: False)  # pretrained=True without a file, also where this machine has one
    with pytest.raises((ApiV2Error, ValidationError)):
        opts.resolve(
            "classification", opts.Advanced(**setting), {"pretrained": False}, "cpu"
        )


@pytest.mark.parametrize("task", ["classification", "detection", "segmentation"])
def test_stale_class_weights_rejected_before_accepting_or_estimating_a_job(server, task):
    from backend.tests.test_api_v2_segmentation import sample

    _, api = server
    pid = create(api, "학습 이름표 일치", task)
    base = f"/api/v2/projects/{pid}"
    if task == "classification":
        imported(api, pid)
        weights = {"OK": 1, "NG": 2}
    else:
        job = api.post(base + "/imports", files=[f for i in range(12) for f in sample(i)]).json()
        assert wait(api, pid, job["id"])["state"] == "done"
        api.post(base + "/labels", json={"name": "기타"}).raise_for_status()
        weights = {"pit": 3}
        if task == "segmentation":
            weights["background"] = 1
    invalid = {"classWeights": {**weights, "기타": 1}}
    for path in ("/training/preflight", "/training/estimate", "/training"):
        response = api.post(base + path, json={"advanced": invalid})
        assert response.status_code == 422 and response.json()["code"] == "invalid_training_option"
        assert "가중치" in response.json()["message"]
    response = api.post(base + "/training/search", json={"maxRuns": 2, "candidates": [{}, invalid]})
    assert response.status_code == 422 and "가중치" in response.json()["message"]
    assert api.get(base).json()["lastTraining"] is None


def test_synthesis_crop_uses_the_same_inward_rounding_as_the_trainer():
    request = opts.Advanced(synthesis={"roiFraction": [.1, 0, .2, 1]})
    with pytest.raises(ApiV2Error, match="최대 7픽셀"):
        opts.require_synthesis_fit(request, [(84, 100), (70, 70)])
    opts.require_synthesis_fit(request, [(84, 100), (80, 80)])
    opts.require_synthesis_fit(request, [(84, 100), (None, None)])
    over_tile = opts.Advanced(model="patch_resnet18", synthesis={"size": [257, 300]})
    with pytest.raises(ApiV2Error, match="타일 한 변이 256픽셀"):
        opts.require_synthesis_fit(over_tile, [(500, 500)])


@pytest.mark.parametrize("model", ["patch_resnet18", "segnext_t"])
def test_synthesis_crop_too_small_for_every_photo_rejected_before_reservation(server, model):
    from backend.tests.test_api_v2_segmentation import sample

    _, api = server
    pid = create(api, "합성 가능한 영역", "segmentation")
    base = f"/api/v2/projects/{pid}"
    imported_masks = api.post(base + "/imports", files=[f for i in range(12) for f in sample(i)]).json()
    assert wait(api, pid, imported_masks["id"])["state"] == "done"
    invalid = {"model": model, "synthesis": {"mode": "mixed", "targetClass": "pit",
                                               "roiFraction": [0, 0, .01, 1]}}
    for path in ("/training/preflight", "/training/estimate", "/training", "/training/search"):
        payload = {"maxRuns": 2, "candidates": [{}, invalid]} if path.endswith("search") else {"advanced": invalid}
        response = api.post(base + path, json=payload)
        assert response.status_code == 422 and response.json()["code"] == "invalid_training_option"
        assert "최소 8픽셀" in response.json()["message"] and "관심 영역을 넓히" in response.json()["message"]
    assert api.get(base).json()["lastTraining"] is None


@pytest.mark.parametrize("model", ["patch_resnet18", "segnext_t"])
def test_synthesis_target_is_not_a_paste_donor(server, model, monkeypatch):
    import json
    from backend.api.v2 import routes
    from backend.tests.test_api_v2 import png

    monkeypatch.setattr(routes, "_getitune_device", lambda *args, **kwargs: "cpu")
    monkeypatch.setattr(opts, "available", lambda name: name == opts.BACKBONES["patch_resnet18"][0])
    _, api = server
    pid = create(api, "합성용 양품", "segmentation")
    base = f"/api/v2/projects/{pid}"
    files = []
    for i in range(12):
        name = f"{i}.png"
        annotation = dict(imageWidth=64, imageHeight=64, imagePath=name, shapes=[])
        files.extend([("files", (name, png(dot=i), "image/png")),
                      ("files", (f"{i}.json", json.dumps(annotation), "application/json"))])
    imported_masks = api.post(base + "/imports", files=files).json()
    assert wait(api, pid, imported_masks["id"])["state"] == "done"
    assert api.get(base + "/photos/counts").json()["counts"]["reviewed"] == 12
    synthesis = {"mode": "mixed", "targetClass": "pit", "pasteFraction": .25}
    options = {"model": model, "synthesis": synthesis}
    for path in ("/training/preflight", "/training/estimate", "/training", "/training/search"):
        payload = {"maxRuns": 2, "candidates": [{}, options]} if path.endswith("search") else {"advanced": options}
        response = api.post(base + path, json=payload)
        assert response.status_code == 422 and response.json()["code"] == "invalid_training_option"
        assert "실제 불량을 붙여넣을 확률을 0으로" in response.json()["message"]
    assert api.get(base).json()["lastTraining"] is None
    synthesis["pasteFraction"] = 0
    response = api.post(base + "/training/preflight", json={"advanced": options})
    assert response.status_code == 200, response.text


def test_recorded_class_weights_retain_frozen_order_without_rewriting_the_model():
    values = [1, 7.2664524874423835]
    original = {"classWeights": values, "tileSize": 0}
    meta = {"trainingOptions": original, "classes": ["background", "얼룩"]}
    assert opts.recorded_options(meta) == {**original, "classWeightNames": ["background", "얼룩"]}
    assert original == {"classWeights": values, "tileSize": 0}
    assert opts.recorded_options({"advanced": original, "classes": ["기포", "금"]})["classWeightNames"] == ["기포", "금"]
    for names in (None, [], ["기포"], ["금", "금"], ["", "금"], [None, "금"], [["금"], "기포"]):
        assert opts.recorded_options(dict(meta, classes=names)) == original
    manual = {"classWeights": {"background": 1, "얼룩": 4}}
    assert opts.recorded_options(dict(meta, trainingOptions=manual)) == manual
    assert opts.recorded_options({}) is None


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
def test_advanced_journey(tmp_path, unlearned_is_kept):
    with live_daemon(tmp_path, setup=unlearned_is_kept) as start:
        api, _ = start()
        project = create(api)
        imported_learnable(api, project, per_label=32)
        base = f"/api/v2/projects/{project}"
        catalogue = api.get(base + "/training/catalogue").json()
        expected = "frozen_resnet18" if opts.frozen_available() else "efficientnet_b0"
        assert catalogue["default"] == expected
        fast = next(m for m in catalogue["models"] if m["model"] == "frozen_resnet18")
        assert "이름표가 2개 이상일 때 기본으로" in fast["typicalUse"] and "불량 종류의 수와 관계없이 학습하면서 합격 기준을 정합니다" in fast["typicalUse"]
        # R357: above that number only a server with the file of the other model takes the other model.
        assert "5,195장보다 많고 서버에 분류 경량형의 사전 학습 파일이 있으면 분류 경량형을" in fast["typicalUse"]
        candidates = [
            dict(
                model=m,
                inputSize=128,
                batchSize=4,
                epochs=20,
                patience=20,
                learningRate=0.01,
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
        require_done(ranked)
        assert (
            ranked["runs"] == 2
            and ranked["usedForSelection"]
            and ranked["split"] == "val"
        )
        models = [r["modelId"] for r in ranked["models"]]
        assert len(models) == 2, ranked["candidates"]
        response = api.patch(base + "/models/" + models[0], json={"name": "후보 A", "note": "기록"})
        assert response.json() == {"id": models[0], "name": "후보 A", "note": "기록"}
        entries = {row["id"]: row for row in api.get(base + "/models").json()["items"]}
        row = entries[models[0]]
        assert row["name"] == "후보 A" and row["searchId"] == search.json()["id"]
        assert row["validationOnly"] and row["trainingOptions"]["inputSize"] == 128
        assert row["metrics"]["val"]["total"] == row["splitCounts"]["val"]
        receipt = api.get(base + "/jobs/" + models[0]).json()
        assert receipt["splitCounts"] == row["splitCounts"]
        assert receipt["validationOnly"] is True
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
            api.put(base + f"/models/{models[1]}/active", json={"reason": "비교 확인"}).json()["activeModelId"]
            == models[1]
        )
        settings = api.get(base + f"/models/{models[1]}/results").json()[
            "trainingOptions"
        ]
        expected = candidates[1]
        if settings.get("startNumber") == 2:
            assert settings["firstSeed"] == expected["seed"]
            expected = dict(expected, seed=expected["seed"] + 1)
        assert all(settings[k] == v for k, v in expected.items())
        assert settings["effectiveBatch"] == 4 and settings["epochsRun"] == 20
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
        require_done(wait(api, project, warm.json()["id"]))
        results_url = base + f"/models/{models[1]}/results"
        before = api.get(results_url).json()
        held = [p for p in api.get(base + "/photos").json()["items"] if p["split"] == "test"]
        assert len(held) >= 2
        edit, remove = held[:2]
        assert api.patch(base + "/photos/" + edit["id"], json={"label": "NG" if edit["label"] == "OK" else "OK",
                                                              "revision": edit["revision"]}).status_code == 200
        assert api.delete(base + "/photos/" + remove["id"]).status_code == 200
        changed = api.get(results_url).json()
        for key in ("evaluationOrientation", "evaluationRequired"):
            notice = changed.pop(key)
            assert (notice["status"], notice["change"], notice["photos"]) == ("inputs", "gone", 1)
        earlier = before["operatingEvidence"]
        evidence = changed.pop("operatingEvidence")
        criterion = evidence["passCriterion"]
        assert criterion["rule"] == "held" and criterion["facts"] is None
        assert criterion["certification"]["reason"] == "other_criterion"
        assert criterion["certification"]["notice"] == (
            "평가한 사진 1장이 현재 목록에 없습니다. 다시 학습하십시오.")
        assert criterion["approvalRevision"] != earlier["passCriterion"]["approvalRevision"]
        assert criterion == dict(earlier["passCriterion"], facts=None, certification=criterion["certification"],
                                 approvalRevision=criterion["approvalRevision"])
        assert evidence == dict(earlier, passCriterion=criterion)
        assert dict(changed, operatingEvidence=earlier) == before
        assert api.post(base + "/models/compare", json=dict(models=models)).json() == comparison
        url = base + f"/models/{models[1]}/evaluations"
        evaluated = api.post(url)
        assert evaluated.status_code == 201, evaluated.text
        record = evaluated.json()
        assert record["exclusions"] == {remove["id"]: "removed"}
        assert record["evaluated"] == len(held) - 1
        assert record["partial"] == (record["coverage"] < .9)
        assert api.get(url).json() == [record]
        after = api.get(results_url).json()
        # The original evaluation stays frozen. The current automatic-pass
        # decision must account for the newly recorded evaluation separately.
        original_evidence = before.pop("operatingEvidence")
        current_evidence = after.pop("operatingEvidence")
        assert after.pop("currentEvaluation")["id"] == record["id"]
        assert after == before
        assert current_evidence["passCriterion"]["rule"] == "held"
        assert current_evidence["passCriterion"]["facts"] is None
        assert original_evidence["passCriterion"]["minimumDefects"] == 30


@pytest.mark.parametrize("task", ["segmentation", "detection", "anomaly"])
def test_other_models(tmp_path, task, unlearned_is_kept):
    import requests
    from backend.tests.test_api_v2_segmentation import sample
    from backend.tests.test_api_v2_patchcore import upload

    if (
        not os.getenv("MODU_GETITUNE_PYTHON")
        or task == "anomaly"
        and not os.getenv("MODU_ANOMALY_WEIGHTS")
    ):
        pytest.skip("isolated engines and approved weights required")
    with live_daemon(tmp_path, setup=unlearned_is_kept) as start:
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
            json=dict(maxRuns=2, candidates=options, confirmations=["pretrained_required"]),
            timeout=420,
        )
        assert reply.status_code == 202, reply.text
        done = wait(api, project, reply.json()["id"], timeout=420)
        require_done(done)
        entries = done["models"]
        assert len(entries) == 2
        ids = [e["modelId"] for e in entries]
        for model in ids:
            receipt = api.get(base + "/jobs/" + model).json()
            assert receipt["validationOnly"] is True
            assert receipt["splitCounts"]["train"] > 0
            assert receipt["splitCounts"]["val"] > 0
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
    pytest.param([dict(model=""), dict(model="efficientnet_b0")], id="blank-model"),
    pytest.param([dict(model="efficientnet_b0"), dict(model="unlisted")], id="unknown-model"),
])
def test_search_refuses_invalid_plan_before_start(monkeypatch, candidates):
    import asyncio
    from backend.api.v2 import routes, search_jobs

    monkeypatch.setattr(search_jobs, "submit", lambda *args, **kwargs: pytest.fail("unexpected search job"))
    monkeypatch.setattr(routes, "_project", lambda request: {"task": "classification"})
    monkeypatch.setattr(routes, "_start_training", lambda *args, **kwargs: pytest.fail("unexpected launch"))
    with pytest.raises(ApiV2Error) as refused:
        asyncio.run(opts.search_models("project", None, opts.Search(maxRuns=2, candidates=candidates)))
    assert (refused.value.status, refused.value.code) == (422, "invalid_training_option")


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
            # The search continues after the restart with the same child; it is then stopped as usual.
            resumed = api.get(base+f"/jobs/{search}").json()
            assert resumed["state"] == "running" and resumed["candidates"][0]["jobId"] == child, resumed
        assert api.post(base+f"/jobs/{search}/cancel").status_code == 202
        ended = wait(api, pid, search)
        assert ended["state"] == "stopped", ended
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


@pytest.mark.parametrize("automatic", [False, True])
def test_box_limit_retains_elapsed_time_without_ranking_or_clearing_a_hold(tmp_path, monkeypatch, automatic):
    from PIL import Image
    from backend.api.v2 import model_manifests, model_timing, routes, search_jobs, store
    from backend.engine import patch_runtime

    project = dict(task="detection", project_dir=tmp_path, models_dir=tmp_path)
    source = tmp_path / "a.png"
    Image.new("RGB", (64, 64)).save(source)
    photo = dict(name="a.png", split="val", sha256=store.sha256_file(source), label=None, boxes=[dict(cls="pit")])
    state = dict(photos={"a": photo}, jobs={"m": {}})
    monkeypatch.setattr(model_manifests, "object_path", lambda *_: source)
    monkeypatch.setattr(model_timing, "record_comparison", lambda *args: {"medianMs": 3.5})
    monkeypatch.setattr(patch_runtime, "load", lambda *_: object())
    limited = dict(verdict="REVIEW", reason="box_limit", truncated=True, boxes=[dict(confidence=.9)] * 100)
    monkeypatch.setattr(routes, "_predict", lambda *a, **kw: limited)
    metrics = opts._score(None, project, ["m"], "val", state, ranking_candidates=True, comparison=True)["models"][0]
    assert metrics["failed"] == metrics["review"] == 1
    assert metrics["missed"] is metrics["falseRejects"] is metrics["wrong"] is None
    assert metrics["msPerPhoto"] == 3.5 and "locationHits" not in metrics
    assert metrics["photos"][0]["missed"] is None
    reassessed = opts._score(None, project, ["m"], "val", state)["models"][0]
    assert reassessed["failed"] == 1 and reassessed["missed"] is None

    bad = dict(state="done", jobId="m", validation=metrics)
    good = dict(state="done", jobId="n", validation=dict(metrics, failed=0, missed=1, flaggedGood=0))
    for rows in [[bad, good], [good, bad]]:
        search = dict(automatic=automatic, candidates=rows)
        search_jobs.select(search)
        assert search["last_state"] == "done" and search["selectedModelId"] == "n"
    search = dict(automatic=automatic, candidates=[bad])
    search_jobs.select(search)
    assert search["last_state"] == "failed" and "selectedModelId" not in search
    limited["processingError"] = "processing_failed"
    with pytest.raises(ApiV2Error):
        opts._score(None, project, ["m"], "val", state, comparison=True)


@pytest.mark.parametrize(
    "task,source",
    [
        ("classification", "양품과 불량 이름표로 학습합니다. 사진에 불량 위치를 표시할 필요는 없습니다."),
        ("detection", "확인한 박스로 불량 위치를 학습합니다."),
        ("segmentation", "사진에 칠하고 확인한 불량 영역으로 학습합니다."),
    ],
)
def test_patch_catalogue_describes_the_projects_annotation_method(server, task, source):
    from backend.tests.test_api_v2_segmentation import sample

    _, api = server
    pid = create(api, "위치 학습 확인", task)
    base = f"/api/v2/projects/{pid}"
    if task == "classification":
        imported(api, pid)
    else:
        job = api.post(base + "/imports", files=[f for i in range(12) for f in sample(i)]).json()
        assert wait(api, pid, job["id"])["state"] == "done"
    entries = api.get(base + "/training/catalogue").json()["models"]
    patch = [item for item in entries if item["model"] in opts.PATCH_MODELS]
    assert len(patch) == len(opts.PATCH_MODELS) > 0
    for item in patch:
        assert source in item["typicalUse"]
        assert "실제 사진 시험에서는 기본 모델보다 낫다는 근거를 얻지 못했습니다." in item["typicalUse"]


@pytest.mark.parametrize("task", ["classification", "detection", "segmentation"])
def test_the_shown_patience_is_the_one_a_start_from_nothing_uses(server, monkeypatch, task):
    """getitune_fit.default_patience: a detector from nothing runs all its rounds, one with its file waits 10."""
    from backend.tests.test_api_v2_segmentation import sample

    _, api = server
    pid = create(api, "기다릴 회차", task)
    base = f"/api/v2/projects/{pid}"
    if task == "classification":
        imported(api, pid)
    else:
        job = api.post(base + "/imports", files=[f for i in range(12) for f in sample(i)]).json()
        assert wait(api, pid, job["id"])["state"] == "done"

    def shown():
        rows = {m["model"]: m for m in api.get(base + "/training/catalogue").json()["models"]}
        return {name: rows[name] for name in opts.MODELS[task]}

    monkeypatch.setattr(opts, "starts_from_file", lambda model: False)
    nothing = shown()
    monkeypatch.setattr(opts, "starts_from_file", lambda model: True)
    file = shown()
    for name in nothing:
        if task == "detection":
            # The number shown must be one that the same dialog accepts.
            assert nothing[name]["ranges"]["patience"] == nothing[name]["ranges"]["epochs"] == [1, 200]
            assert nothing[name]["defaults"]["patience"] == nothing[name]["defaults"]["epochs"]
            assert file[name]["defaults"]["patience"] == 10
            assert nothing[name]["patienceWithWeights"] == file[name]["patienceWithWeights"] == 10
        else:
            assert nothing[name]["ranges"]["patience"] == [1, 50]
            assert nothing[name]["defaults"]["patience"] == file[name]["defaults"]["patience"]
            assert nothing[name].get("patienceWithWeights") is None


@pytest.mark.parametrize("source", ["classification_rows", "live", "validation_rows"])
def test_an_all_good_candidate_misses_the_recorded_defect(tmp_path, monkeypatch, source):
    import json
    from PIL import Image
    from backend.api.v2 import inspection_region, model_manifests, model_timing, routes, search_jobs, store
    from backend.engine import getitune_runtime, patch_runtime

    project = dict(task="classification", project_dir=tmp_path, models_dir=tmp_path)
    root = tmp_path / "m"
    root.mkdir()
    photos = {}
    for index, pid in enumerate(("miss", "good")):
        path = tmp_path / f"{pid}.png"
        Image.new("RGB", (16, 16), (index, 0, 0)).save(path)
        photos[pid] = dict(name=path.name, label="정상", split="val", sha256=store.sha256_file(path))
    photos["miss"]["recordedMiss"] = {"count": 1}
    state = dict(photos=photos, jobs={"m": {}}, normalLabel="정상", labels=["정상", "불량"])
    monkeypatch.setattr(inspection_region, "same_as_training", lambda *_: True)
    if source == "validation_rows":
        project["task"] = "segmentation"
        rows = [dict(photoId=pid, defective=False, split="val", score=0, perClass={}, falseRegions=[])
                for pid in photos]
        # A stored validation row outlives a removed project photo. Its own answer still counts.
        rows.append(dict(rows[0], photoId="removed"))
        (root / "validation-only.json").write_text(json.dumps(rows), encoding="utf-8")
    else:
        answer = dict(prediction="정상", confidence=1.0, verdict="OK")
        monkeypatch.setattr(getitune_runtime, "classifier", lambda *_: object())
        if source == "classification_rows":
            state["jobs"]["m"]["evaluation"] = dict(split="val", readUpright=True, predictionRows=[
                dict(answer, photoId=pid, truth=photos[pid]["label"]) for pid in photos])
            monkeypatch.setattr(routes, "_validation_policy", lambda *_: {})
        else:
            paths = {p["sha256"]: tmp_path / p["name"] for p in photos.values()}
            monkeypatch.setattr(model_manifests, "object_path", lambda project, digest: paths[digest])
            monkeypatch.setattr(patch_runtime, "load", lambda *_: None)
            monkeypatch.setattr(model_timing, "record_comparison", lambda *_: None)
            monkeypatch.setattr(routes, "_predict", lambda *args, **kwargs: answer)

    score, = opts._score(None, project, ["m"], "val", state, ranking_candidates=True)["models"]
    goods = 2 if source == "validation_rows" else 1
    assert (score["defects"], score["goods"], score["missed"], score["rejectedGoods"]) == (1, goods, 1, 0)
    assert search_jobs.learned_nothing(score)

    if source == "live":
        # If that photo has no answer, no partial count may look like a complete evaluation.
        monkeypatch.setattr(routes, "_predict", lambda *args, **kwargs: None if args[4] == "miss.png" else answer)
        failed, = opts._score(None, project, ["m"], "val", state, ranking_candidates=True)["models"]
        assert failed["total"] == 2 and failed["failed"] == 1 and failed["missed"] is None
        assert "defects" not in failed and "goods" not in failed


def test_a_comparison_names_the_two_parts_of_what_a_person_sees():
    from backend.api.v2.training_options import review_parts

    def call(verdict, model, missed=False):
        return dict(verdict=verdict, modelVerdict=model, missed=missed)

    photos = [call("REVIEW", "OK"), call("REVIEW", "OK", missed=True), call("REVIEW", "REVIEW"),
              # Called good without being sure: a missed defect, and no photo of the model's own doubt.
              call("REVIEW", "REVIEW", missed=True), call("NG", "NG"), call("OK", "OK")]
    assert review_parts(dict(photos=photos, review=4)) == dict(modelReview=1, heldPasses=3)
    # A record that does not add up, or that has no calls, gives no parts.
    assert review_parts(dict(photos=photos, review=5)) == review_parts(dict(review=0)) == {}
