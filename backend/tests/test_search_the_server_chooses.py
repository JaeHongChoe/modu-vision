"""후보 시험 without named candidates: the server chooses none that starts from nothing while the fast classifier, whose
file is installed, can be trained. It then refuses, and the catalogue gives the form the same sentence before the press."""
import time

import pytest

from backend.tests.test_api_v2 import create, server  # noqa: F401

REFUSED = ("이 서버가 고르는 후보는 모두 사전 학습 파일 없이 처음부터 시작하므로 후보 시험을 시작하지 않습니다. "
           "후보를 비교하려면 관리자가 먼저 ‘분류 경량형’ 모델의 사전 학습 파일을 설치해야 합니다. ")
ONE_BUTTON = "지금 학습하려면 학습 화면에서 기본 모델 1개를 학습하십시오."
CHOOSE_FAST = "지금 학습하려면 ‘고급 학습’에서 ‘빠른 분류’ 모델을 고르십시오."
CHOICE = [("efficientnet_b0", 128), ("efficientnet_b3", 128), ("efficientnet_b0", 224), ("efficientnet_b3", 224)]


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

    def make(*, fast, other, photos=80, split=None):
        monkeypatch.setattr(routes, "_pretrained", lambda task: other)
        monkeypatch.setattr(training_options, "frozen_available", lambda: fast)
        pid = create(api, "서버가 고르는 후보")
        project = dict(_project(app, pid), source_dataset_dir="/unused")
        with photo_pages.connection(project) as db:
            photo_pages.insert_photos(db, {f"p_{i:032x}": dict(
                name=f"{i}.png", label=("양품", "불량")[i % 2], file=f"{i}.png", split=split and split(i), width=64, height=64,
                sha256=f"{i:064x}", added_at=time.time() + i) for i in range(photos)})
        assert api.patch(f"/api/v2/projects/{pid}", json={"normalLabel": "양품"}).status_code == 200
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


def test_named_candidates_are_the_choice_of_the_person(ready):
    api, project, path = ready(fast=True, other=False)
    named = [dict(model="efficientnet_b0", inputSize=128), dict(model="efficientnet_b0", inputSize=224)]
    assert _chosen(_search(api, path, maxRuns=2, candidates=named)) == [("efficientnet_b0", 128), ("efficientnet_b0", 224)]


def test_a_server_that_is_told_not_to_use_the_file_says_so(ready, monkeypatch):
    api, project, path = ready(fast=True, other=False)
    monkeypatch.setenv("MODU_GETITUNE_PRETRAINED", "0")
    said = _search(api, path, maxRuns=2).json()["message"]
    assert "관리자가 먼저 서버의 사전 학습 설정을 확인해야 합니다." in said and "파일을 설치" not in said
    assert said.endswith(ONE_BUTTON)


def test_above_the_size_of_the_default_the_way_on_is_one_the_server_takes(ready, monkeypatch):
    """With more training photos than the fast classifier is the default for, the one button starts from nothing too:
    the refusal names 빠른 분류 in 고급 학습 instead, and a training with that choice is taken."""
    from backend.api.v2 import automatic_training, routes, training_options

    limit = training_options.FROZEN_MAX_TRAIN_PHOTOS
    many = ready(fast=True, other=False, photos=limit + 41, split=lambda i: "train" if i <= limit else ("val", "test")[i % 2])
    api, project, path = many
    plan = api.get(path + "/estimate").json()
    assert plan["singleReason"] == "from_nothing" and plan["fromNothing"]["model"] == "efficientnet_b0"
    assert _search(api, path, maxRuns=2).json()["message"] == REFUSED + CHOOSE_FAST

    from backend.api.v2 import store
    state = store.read_state(project)
    assert automatic_training.from_nothing(None, project, state)
    config = routes._training_request(None, project, "fast", input_state=state, model="frozen_resnet18",
                                      advanced=training_options.Advanced(model="frozen_resnet18"))
    assert config.config_overrides["frozen_backbone"] == "resnet18"
    checked = api.post(path + "/preflight", json={"speed": "fast", "advanced": {"model": "frozen_resnet18"}})
    assert checked.status_code == 200 and checked.json()["fromNothing"] is None
