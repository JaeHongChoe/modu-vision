"""후보 시험 without named candidates: the server chooses none that starts from nothing while the fast classifier, whose
file is installed, can be trained. It then refuses, and the catalogue gives the form the same sentence before the press."""
import time

import pytest

from backend.tests.test_api_v2 import save_good_label, create, server  # noqa: F401

REFUSED = ("이 서버가 고르는 후보는 모두 사전 학습 파일 없이 처음부터 시작하므로 후보 시험을 시작하지 않습니다. "
           "후보를 비교하려면 관리자가 먼저 ‘분류 경량형’ 모델의 사전 학습 파일을 설치해야 합니다. ")
ONE_BUTTON = "지금 학습하려면 학습 화면에서 기본 모델 1개를 학습하십시오."
CHOICE = [("efficientnet_b0", 128), ("efficientnet_b3", 128), ("efficientnet_b0", 224), ("efficientnet_b3", 224)]
CHEAPER = [("efficientnet_b0", size) for size in (128, 224, 320)]  # one model has three sizes, so three at most


@pytest.fixture
def ready(server, monkeypatch):  # noqa: F811
    """A 양품/불량 project whose photos are only rows, on a server with the files the case names."""
    from backend.api.v2 import photo_pages, routes, search_jobs, training_options
    from backend.tests.test_operating_model import _project

    app, api = server
    monkeypatch.delenv("MODU_GETITUNE_PRETRAINED", raising=False)
    monkeypatch.setattr(routes, "_training_profile", lambda request: "product")
    monkeypatch.setattr(routes, "_getitune_device", lambda *a, **k: "cpu")
    monkeypatch.setattr(search_jobs, "run", lambda *a, **k: None)

    installed = training_options.available

    def make(*, fast, other, fine=None, photos=80, split=None):
        """``other`` is the file of 분류 경량형, ``fine`` the one of 분류 정밀형 (as ``other`` where the case does not say)."""
        files = {"resnet18.a1_in1k": fast, "efficientnet_b0": other, "efficientnet_b3": other if fine is None else fine}
        monkeypatch.setattr(training_options, "available", lambda model: files[model] if model in files else installed(model))
        monkeypatch.setattr(training_options, "frozen_available", lambda: fast)
        pid = create(api, "서버가 고르는 후보")
        project = dict(_project(app, pid), source_dataset_dir="/unused")
        with photo_pages.connection(project) as db:
            photo_pages.insert_photos(db, {f"p_{i:032x}": dict(
                name=f"{i}.png", label=("양품", "불량")[i % 2], file=f"{i}.png", split=split and split(i), width=64, height=64,
                sha256=f"{i:064x}", added_at=time.time() + i) for i in range(photos)})
        assert save_good_label(api, f"/api/v2/projects/{pid}", "양품").status_code == 200
        return api, project, f"/api/v2/projects/{pid}/training"

    return make


def _search(api, path, **body):
    answer = api.post(path + "/search", json=body)
    if answer.status_code == 409 and answer.json()["code"] == "confirmation_required":
        answer = api.post(path + "/search", json=dict(body, confirmations=["pretrained_required"]))
    return answer


def _chosen(answer):
    assert answer.status_code == 202, answer.text
    return [(c["options"]["model"], c["options"]["inputSize"]) for c in answer.json()["candidates"]]


@pytest.mark.parametrize("budget", [2, 4])
@pytest.mark.parametrize("fast, other", [(True, False), (False, True), (True, True), (False, False)])
def test_the_server_chooses_no_candidate_from_nothing_while_a_model_with_its_file_can_be_trained(ready, fast, other, budget):
    api, project, path = ready(fast=fast, other=other)
    said = api.get(path + "/catalogue").json()["searchRefusal"]
    answer = _search(api, path, maxRuns=budget)
    if fast and not other:
        assert answer.status_code == 422 and answer.json()["code"] == "invalid_training_option"
        assert answer.json()["message"] == said == REFUSED + ONE_BUTTON
    else:  # without any file of this kind the choice stays as it is
        assert _chosen(answer) == CHOICE[:budget]
        assert said is None


@pytest.mark.parametrize("budget", [2, 4])
@pytest.mark.parametrize("fast", [True, False])
def test_a_model_whose_file_is_missing_is_in_no_plan_of_the_server(ready, fast, budget):
    """R356: with the file of 분류 경량형 alone, 분류 정밀형 was planned as if its file were there. The engine would then
    have to fetch it, which this product never does by itself. The automatic training compares only 경량형 and 빠른 분류."""
    from backend.api.v2 import automatic_training

    api, project, path = ready(fast=fast, other=True, fine=False)
    catalogue = api.get(path + "/catalogue").json()
    assert {m["model"]: m["pretrainedAvailable"] for m in catalogue["models"] if m["model"].startswith("efficientnet")} == {
        "efficientnet_b0": True, "efficientnet_b3": False}
    assert catalogue["searchRefusal"] is None
    assert _chosen(_search(api, path, maxRuns=budget)) == CHEAPER[:budget]
    plans = automatic_training.candidates(None, project, budget)
    # The first is the one button without settings; each further one names the model and its file (R385).
    assert [(plan.model, plan.pretrained) for plan in plans] == [(None, None)] + [("efficientnet_b0", True)] * (budget - 1)


@pytest.mark.parametrize("setting", [None, "1", "0"], ids=["no setting", "1", "0"])
@pytest.mark.parametrize("other, fine", [(True, True), (True, False), (False, True), (False, False)],
                         ids=["both files", "the file of 경량형", "the file of 정밀형", "neither file"])
@pytest.mark.parametrize("fast", [True, False], ids=["빠른 분류 there", "빠른 분류 missing"])
def test_every_place_asks_for_the_own_file_of_the_model(ready, monkeypatch, fast, other, fine, setting):
    """R379: the file of 경량형 answered for 정밀형 too, and MODU_GETITUNE_PRETRAINED=1 for a file nobody had looked for.
    Now a model starts from its file when that file is there and the setting does not switch it off."""
    from backend.api.v2 import automatic_training, routes, store, training_options

    api, project, path = ready(fast=fast, other=other, fine=fine)
    if setting is not None:
        monkeypatch.setenv("MODU_GETITUNE_PRETRAINED", setting)
    files = {"efficientnet_b0": other, "efficientnet_b3": fine}
    starts = {model: there and setting != "0" for model, there in files.items()}

    catalogue = api.get(path + "/catalogue").raise_for_status().json()
    shown = {m["model"]: m for m in catalogue["models"]}
    for model, own in starts.items():
        # The page prints whether the file is there, also while the setting switches it off.
        assert shown[model]["pretrainedAvailable"] == files[model]
        assert shown[model]["pretrainedChoices"] == ([False, True] if own else [False])
        assert shown[model]["defaults"]["pretrained"] == own
        body = {"advanced": {"model": model}}
        for door in ("/preflight", "/estimate"):
            facts = api.post(path + door, json=body).raise_for_status().json().get("fromNothing")
            assert (facts and (facts["reason"], facts["model"])) == (
                None if own else ("server_disabled" if setting == "0" else "file_missing", model)), (door, model)
        asked = api.post(path + "/preflight", json={"advanced": {"model": model, "pretrained": True}})
        assert asked.status_code == (200 if own else 422)  # nobody can ask for a file that is not there

    # The one button and what the automatic training compares it with: a model that starts from its file, 경량형 before
    # 정밀형, and 경량형 from nothing only where no model has its file (R384).
    taken = next((model for model, own in starts.items() if own), None)
    assert catalogue["default"] == ("frozen_resnet18" if fast else taken or "efficientnet_b0")
    state = store.read_state(project)
    one = routes._training_request(None, project, "fast", input_state=state).config_overrides
    assert (one["backbone"], one["pretrained"]) == (catalogue["default"], fast or taken is not None)
    said = api.get(path + "/estimate").raise_for_status().json()
    for facts in (said, api.post(path + "/preflight", json={}).raise_for_status().json()):
        assert (facts["fromNothing"] is None) == (fast or taken is not None)
    assert said["singleReason"] == (None if taken else "others_from_nothing" if fast else "from_nothing")
    plans = automatic_training.candidates(None, project, 4)
    assert len(plans) == (4 if taken else 1)
    for plan in plans[1:]:
        config = routes._training_request(None, project, "fast", model="recipe", advanced=plan, input_state=state).config_overrides
        chosen = training_options.resolve("classification", plan, config, "cpu")
        assert (chosen["model"], chosen["pretrained"], config["backbone"], config["pretrained"]) == (taken, True, taken, True)

    # The search for which the server chooses: the models with their files, or both from nothing when nothing else can.
    chosen = [model for model in starts if starts[model]] or ([] if fast else list(starts))
    answer = _search(api, path, maxRuns=4)
    if chosen:
        assert _chosen(answer) == [(model, size) for size in (128, 224, 320) for model in chosen][:4]
        assert catalogue["searchRefusal"] is None
    else:
        assert answer.status_code == 422 and answer.json()["message"] == catalogue["searchRefusal"]


def test_named_candidates_are_the_choice_of_the_person(ready):
    api, project, path = ready(fast=True, other=False)
    named = [dict(model="efficientnet_b0", inputSize=128), dict(model="efficientnet_b0", inputSize=224)]
    assert _chosen(_search(api, path, maxRuns=2, candidates=named)) == [("efficientnet_b0", 128), ("efficientnet_b0", 224)]


def test_the_estimate_of_a_candidate_says_that_it_starts_from_nothing(ready):
    """R358: the form of the search shows it at the candidate, with the facts a single training is asked with."""
    api, project, path = ready(fast=True, other=False)
    said = {}
    for model in ("frozen_resnet18", "efficientnet_b0"):
        body = {"advanced": {"model": model}}
        estimate = api.post(path + "/estimate?validationOnly=true", json=body).raise_for_status().json()
        said[model] = estimate.get("fromNothing")
        assert said[model] == api.post(path + "/preflight", json=body).raise_for_status().json()["fromNothing"]
    assert said["frozen_resnet18"] is None
    assert (said["efficientnet_b0"]["reason"], said["efficientnet_b0"]["model"]) == ("file_missing", "efficientnet_b0")


def test_a_named_candidate_without_its_file_is_taken_and_starts_from_nothing(ready):
    """R379: beside the file of 경량형 정밀형 was sent to the engine as a start from a file that nobody has."""
    from backend.api.v2 import routes, store, training_options

    api, project, path = ready(fast=False, other=True, fine=False)
    named = [dict(model="efficientnet_b0", inputSize=128), dict(model="efficientnet_b3", inputSize=128)]
    said = [api.post(path + "/estimate", json={"advanced": one}).raise_for_status().json().get("fromNothing") for one in named]
    assert said[0] is None and (said[1]["reason"], said[1]["model"]) == ("file_missing", "efficientnet_b3")
    assert _chosen(_search(api, path, maxRuns=2, candidates=named)) == [("efficientnet_b0", 128), ("efficientnet_b3", 128)]
    for one, own in zip(named, (True, False)):
        plan = training_options.Advanced(**one)
        config = routes._training_request(None, project, "fast", model=plan.model, advanced=plan,
                                          input_state=store.read_state(project)).config_overrides
        assert training_options.resolve("classification", plan, config, "cpu")["pretrained"] is own


def test_a_server_that_is_told_not_to_use_the_file_says_so(ready, monkeypatch):
    api, project, path = ready(fast=True, other=False)
    monkeypatch.setenv("MODU_GETITUNE_PRETRAINED", "0")
    said = _search(api, path, maxRuns=2).json()["message"]
    assert "관리자가 먼저 서버의 사전 학습 설정을 확인해야 합니다." in said and "파일을 설치" not in said
    assert said.endswith(ONE_BUTTON)


LARGE = 5196   # one training photo more than the number up to which 빠른 분류 is the default whatever is installed


@pytest.mark.parametrize("fast, other, model", [(True, False, "frozen_resnet18"), (True, True, "efficientnet_b0"),
                                                (False, True, "efficientnet_b0"), (False, False, None)],
                         ids=["the file of 빠른 분류", "both files", "the file of 경량형", "no file"])
def test_above_the_size_of_the_default_the_one_button_takes_a_model_whose_file_is_there(ready, fast, other, model):
    """R357: it started from nothing beside the installed file of 빠른 분류, and the refused search had to name another way."""
    from backend.api.v2 import automatic_training, routes, store, training_options

    assert training_options.FROZEN_MAX_TRAIN_PHOTOS + 1 == LARGE
    api, project, path = ready(fast=fast, other=other, photos=LARGE + 40,
                               split=lambda i: "train" if i < LARGE else ("val", "test")[i // 2 % 2])
    chosen = routes._training_request(None, project, "fast", input_state=store.read_state(project)).config_overrides
    assert (chosen["backbone"], chosen["pretrained"]) == (model or "efficientnet_b0", model is not None)

    plan = api.get(path + "/estimate").raise_for_status().json()
    checked = api.post(path + "/preflight", json={"speed": "fast"}).raise_for_status().json()
    if model:
        assert plan["fromNothing"] is checked["fromNothing"] is None
    else:  # the file that would change it is the one of the fast classifier, as with fewer photos
        assert plan["fromNothing"] == checked["fromNothing"]
        assert (plan["fromNothing"]["reason"], plan["fromNothing"]["model"]) == ("file_missing", "frozen_resnet18")
    alone = {(True, False): "others_from_nothing", (False, False): "from_nothing"}.get((fast, other))
    assert plan["singleReason"] == alone
    for budget in (2, 3, 4):  # every strength of the automatic training
        plans = automatic_training.candidates(None, project, budget)
        assert len(plans) == (1 if alone else budget)
        if model:
            assert not any(automatic_training.from_nothing(None, project, store.read_state(project), None if n == 0 else one)
                           for n, one in enumerate(plans))

    catalogue = api.get(path + "/catalogue").raise_for_status().json()
    assert catalogue["default"] == (model or "efficientnet_b0")
    answer = _search(api, path, maxRuns=2)
    if fast and not other:
        assert answer.status_code == 422
        assert answer.json()["message"] == catalogue["searchRefusal"] == REFUSED + ONE_BUTTON
    else:
        assert _chosen(answer) == CHOICE[:2] and catalogue["searchRefusal"] is None


def test_above_that_size_the_setting_alone_is_not_the_file(ready, monkeypatch):
    """R357: MODU_GETITUNE_PRETRAINED=1 without the file of 분류 경량형, at the size at which it would be the default."""
    from backend.api.v2 import routes, store

    api, project, path = ready(fast=True, other=False, photos=LARGE + 40,
                               split=lambda i: "train" if i < LARGE else ("val", "test")[i // 2 % 2])
    monkeypatch.setenv("MODU_GETITUNE_PRETRAINED", "1")
    chosen = routes._training_request(None, project, "fast", input_state=store.read_state(project)).config_overrides
    assert chosen["backbone"] == "frozen_resnet18"
    assert api.get(path + "/catalogue").raise_for_status().json()["default"] == "frozen_resnet18"


@pytest.mark.parametrize("fast", [True, False], ids=["빠른 분류 is the default", "경량형 is the default"])
@pytest.mark.parametrize("other, fine", [(True, True), (True, False), (False, True), (False, False)])
@pytest.mark.parametrize("speed", ["fast", "precise"])
def test_each_model_shows_the_settings_it_trains_with(ready, fast, other, fine, speed):
    """Row 21: beside 빠른 분류 경량형 was shown with the 256 pixels and the one round of that model; it trains with 224."""
    from backend.api.v2 import routes, store, training_options

    api, project, path = ready(fast=fast, other=other, fine=fine)
    models = api.get(path + "/catalogue", params={"speed": speed}).raise_for_status().json()["models"]
    for shown in (m for m in models if m["model"].startswith("efficientnet")):
        plan = training_options.Advanced(model=shown["model"])
        config = routes._training_request(None, project, speed, model=plan.model, advanced=plan,
                                          input_state=store.read_state(project)).config_overrides
        options = training_options.resolve("classification", plan, config, "cpu")
        batch, size = training_options.memory_inputs("classification", options, config)
        assert size == 224 and options["pretrained"] == shown["defaults"]["pretrained"]
        assert {key: shown["defaults"][key] for key in ("inputSize", "batchSize", "epochs")} == {
            "inputSize": size, "batchSize": batch, "epochs": config["epochs"]}


@pytest.mark.parametrize("model", ["efficientnet_b0", "efficientnet_b3"])
def test_the_engine_trains_the_model_the_one_button_took(tmp_path, monkeypatch, model):
    """R384: a training without settings names its model only as the backbone, and the engine took 경량형 for each."""
    import json
    from types import SimpleNamespace

    from backend.api.v2 import training_options
    from backend.engine import getitune_adapter

    class Started(Exception):
        pass

    def start(*args, **kwargs):
        raise Started

    monkeypatch.setattr(getitune_adapter, "ClassificationDataset", lambda *a, **k: SimpleNamespace(samples=[], classes=["NG", "OK"]))
    monkeypatch.setattr(training_options, "available", lambda name: name == model)
    monkeypatch.setattr(getitune_adapter.subprocess, "Popen", start)
    monkeypatch.setenv("MODU_GETITUNE_PYTHON", "/unused")
    spec = dict(task="classification", preset="fast", dataset_path=str(tmp_path), output_dir=str(tmp_path), device="cpu",
                config_overrides=dict(engine="getitune", backbone=model, epochs=1, batch_size=8, pretrained=True, getitune_device="cpu"))
    with pytest.raises(Started):
        getitune_adapter.train(spec, SimpleNamespace(on_training_start=lambda info: None), None)
    recipe = json.loads((tmp_path / "getitune-input.json").read_text(encoding="utf-8"))
    assert recipe["model"] == model and "advanced" not in recipe   # what getitune_fit.fit reads without settings


@pytest.mark.parametrize("door", ["single", "search"])
def test_the_start_refuses_a_file_that_is_not_there_as_the_look_before_it_does(ready, monkeypatch, door):
    """R385, row 30: the start took the order, and a search paid for the first candidate before the second failed."""
    from backend.api.v2 import store, training_preparation

    monkeypatch.setattr(training_preparation, "worker", lambda *args: False)
    api, project, path = ready(fast=False, other=True, fine=False)
    missing = {"model": "efficientnet_b3", "pretrained": True}
    look = api.post(path + "/preflight", json={"advanced": missing})
    known = set(store.read_state(project)["jobs"])
    if door == "single":
        answer = api.post(path, json={"advanced": missing})
    else:
        answer = _search(api, path, maxRuns=2, candidates=[{"model": "efficientnet_b0", "pretrained": True}, missing])
    assert look.status_code == answer.status_code == 422
    assert (answer.json()["code"], answer.json()["message"]) == (look.json()["code"], look.json()["message"])
    assert set(store.read_state(project)["jobs"]) == known
    # The same order with the file that is there is taken.
    there = dict(missing, model="efficientnet_b0")
    if door == "single":
        assert api.post(path, json={"advanced": there}).status_code == 202
    else:
        assert _search(api, path, maxRuns=2, candidates=[there, dict(there, inputSize=128)]).status_code == 202


@pytest.mark.parametrize("automatic, budget", [(True, 2), (True, 4), (False, 2), (False, 4)])
def test_a_waiting_candidate_keeps_the_start_it_was_chosen_with(ready, monkeypatch, automatic, budget):
    """R385, row 29: its file went away while it waited, and it started from nothing instead."""
    from backend.api.v2 import routes, store, training_options
    from backend.api.v2.errors import ApiV2Error
    from backend.api.v2.training_history import failure_code

    api, project, path = ready(fast=True, other=True, fine=True)
    answer = (api.post(path, json={"candidateBudget": budget}) if automatic else _search(api, path, maxRuns=budget))
    rows = store.job_entry(project, answer.raise_for_status().json()["id"])["candidates"]
    assert len(rows) == budget

    def start(row):
        option = training_options.Advanced(**row["options"])
        config = routes._training_request(None, project, "fast", model=option.model or "recipe", advanced=option,
                                          input_state=store.read_state(project))
        return training_options.resolve("classification", option, config.config_overrides, "cpu")

    waiting = rows[1:]
    models = [start(row)["model"] for row in waiting]
    assert all(start(row)["pretrained"] for row in waiting)
    installed = training_options.available
    for model in set(models):
        monkeypatch.setattr(training_options, "available", lambda name, gone=model: name != gone and installed(name))
        for row, own in zip(waiting, models):
            if own != model:   # the other model keeps its file and its turn
                assert start(row)["model"] == own and start(row)["pretrained"]
                continue
            with pytest.raises(ApiV2Error) as refused:
                start(row)
            assert refused.value.status == 422 and failure_code(str(refused.value)) == "pretrained_missing"
