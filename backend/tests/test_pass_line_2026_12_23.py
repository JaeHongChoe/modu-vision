"""A chosen split keeps the default model kind, and a model that cannot get a pass line says so before and after training."""
import os
import sys
from types import SimpleNamespace

import pytest

from backend import release_gate
from backend.api.v2 import classification_gate, routes, store, training_options
from backend.api.v2.errors import ApiV2Error
from backend.api.v2.training_settings import Advanced
from backend.tests.test_split_record_2026_12_22 import new_project, project_state
from backend.tests.training_end import require_done

SHARES = [.5, .1, .4]
FINE_TUNED = "분류 경량형"
FAST = "‘빠른 분류’를 선택해"


@pytest.fixture
def product(tmp_path, monkeypatch):
    """The product's own choice of models with stand-in interpreters: nothing is trained."""
    from fastapi.testclient import TestClient
    from backend.main import create_app

    for name in ("MODU_GETITUNE_PYTHON", "MODU_ANOMALY_PYTHON"):
        monkeypatch.setenv(name, sys.executable)
    monkeypatch.setattr(training_options, "frozen_available", lambda: True)
    app = create_app(project_dir=str(tmp_path / "projects"))
    app.state.device_preference = "cpu"
    app.state.v2_training_profile = "product"
    return app, TestClient(app, headers={"X-Vision-Token": app.state.api_token})


class Reached(Exception):
    pass


def settings(product, project, advanced, monkeypatch):
    """The engine settings a training start would hand over."""
    seen = {}

    def freeze(_project, _state, options):
        seen.update(options)
        raise Reached
    monkeypatch.setattr(routes.model_manifests, "freeze", freeze)
    request = SimpleNamespace(app=product[0], state=SimpleNamespace())
    with pytest.raises(Reached):
        routes._start_training(request, project, "fast", advanced, child_id="job_new", recorded_state=store.read_state(project))
    return seen["config_overrides"]


def good_label(project, name="OK"):
    with store.transaction(project) as state:
        state.update(normal_label=name, explicit_roles=True)


@pytest.mark.parametrize("given", [dict(splitRatios=SHARES), dict(splitRatios=SHARES, seed=7)])
def test_shares_alone_start_the_default_classifier(product, monkeypatch, given):
    _, project, pid = new_project(product, "classification", 30)
    good_label(project)
    plain = settings(product, project, None, monkeypatch)
    chosen = settings(product, project, Advanced(**given), monkeypatch)
    assert plain["frozen_backbone"] == chosen["frozen_backbone"] == "resnet18"
    assert not chosen["advanced"] and {k: chosen[k] for k in plain} == plain
    # The shares themselves hold: 24 of 60 photos are test photos.
    checked = product[1].post(f"/api/v2/projects/{pid}/training/preflight", json=dict(speed="fast", advanced=given))
    assert checked.status_code == 200, checked.text
    assert checked.json()["heldOutOutlook"]["now"]["ratios"] == SHARES
    assert checked.json()["heldOutOutlook"]["now"]["testDefects"] == 12
    assert checked.json()["passLineNotice"] is None


def test_shares_alone_keep_the_automatic_setting_of_the_other_tasks():
    for task in ("detection", "segmentation", "anomaly"):
        assert training_options.requested_model(task, Advanced(splitRatios=SHARES)) is None
        # A seed starts the training itself there, so it stays an option of its own.
        assert training_options.requested_model(task, Advanced(splitRatios=SHARES, seed=1)) == "recipe"


@pytest.mark.parametrize("given", [
    dict(inputSize=224), dict(epochs=3), dict(patience=3), dict(batchSize=8), dict(learningRate=.001), dict(seed=3),
    dict(augmentation="strong"), dict(classWeights={"OK": 1., "NG": 2.}), dict(pretrained=False),
    dict(model="efficientnet_b0"), dict(model="efficientnet_b3"), dict(splitRatios=SHARES, epochs=3)])
@pytest.mark.parametrize("release", ("as shipped", "opened_release"))
def test_every_other_option_still_switches_the_kind_and_the_check_says_what_that_costs(
        product, monkeypatch, request, given, release):
    """The sentence is the one of the release that runs: a closed one promises no automatic pass for another choice."""
    if release == "opened_release":
        request.getfixturevalue(release)
    _, project, pid = new_project(product, "classification", 30)
    good_label(project)
    chosen = settings(product, project, Advanced(**given), monkeypatch)
    assert "frozen_backbone" not in chosen and chosen["advanced"]["model"].startswith("efficientnet_")
    checked = product[1].post(f"/api/v2/projects/{pid}/training/preflight", json=dict(speed="fast", advanced=given))
    assert checked.status_code == 200, checked.text
    said = "자동 합격이 열리지 않으므로" if release_gate.automatic_pass() else "합격 후보를 내지 않으므로"
    assert FAST in checked.json()["passLineNotice"] and said in checked.json()["passLineNotice"]


def test_the_fast_classifier_can_be_named_together_with_shares(product, monkeypatch):
    _, project, _ = new_project(product, "classification", 30)
    good_label(project)
    chosen = settings(product, project, Advanced(model="frozen_resnet18", splitRatios=SHARES), monkeypatch)
    assert chosen["frozen_backbone"] == "resnet18" and chosen["advanced"]["splitRatios"] == SHARES
    for given in (dict(epochs=3), dict(seed=3), dict(pretrained=False), dict(splitRatios=[2., -1., 0.])):
        with pytest.raises(ApiV2Error):
            training_options.resolve("classification", Advanced(model="frozen_resnet18", **given), {}, "cpu")


@pytest.mark.parametrize("release", ("as shipped", "opened_release"))
def test_the_screens_before_a_training_say_when_the_default_cannot_get_a_pass_line(product, monkeypatch, request, release):
    if release == "opened_release":
        request.getfixturevalue("opened_release")
    outcome = "자동 합격이 열리지 않" if release == "opened_release" else "합격 후보를 내지 않"
    api, project, pid = new_project(product, "classification", 30)
    base = f"/api/v2/projects/{pid}/training"

    def shown():
        response = api.get(base + "/estimate")
        assert response.status_code == 200, response.text
        return response.json().get("passLineNotice"), response.json().get("comparisonPassLineNotice")

    def models():
        return {m["model"]: m.get("passLineNotice") for m in api.get(base + "/catalogue").json()["models"]}
    # Without a good label no photo passes automatically, so there is nothing to say.
    good_label(project, None)
    assert shown() == (None, None) and not any(models().values())
    good_label(project)
    from backend.api.v2 import automatic_training
    # Where the server trains one model alone, no fine-tuned one can be chosen by a comparison.
    monkeypatch.setattr(automatic_training, "single_reason", lambda *_: "others_from_nothing")
    assert shown() == (None, None)
    monkeypatch.setattr(automatic_training, "single_reason", lambda *_: None)
    notice, comparison = shown()
    from backend.api.v2 import store
    with store.transaction(project) as state:
        compared = {plan.model for plan in training_options.search_choices(project, state)} - {"frozen_resnet18"}
    assert compared and all(training_options.DISPLAY_NAMES[name] in comparison for name in compared)
    assert notice is None and comparison.endswith(outcome + "습니다.")
    assert {name for name, text in models().items() if text} == {"efficientnet_b0", "efficientnet_b3"}
    fast = next(m for m in api.get(base + "/catalogue").json()["models"] if m["model"] == "frozen_resnet18")
    assert fast["ranges"] == dict(splitRatios=[0, 1]) and fast["defaults"]["splitRatios"] == [.7, .15, .15]
    # More photos than the fast classifier is the default for: it can still be chosen.
    monkeypatch.setattr(training_options, "FROZEN_MAX_TRAIN_PHOTOS", 41)
    monkeypatch.setattr(training_options, "starts_from_file", lambda model: model == "efficientnet_b0")
    notice, comparison = shown()
    assert FINE_TUNED in notice and FAST in notice and comparison is None
    # A third label changes nothing: the fast classifier gets its line against every kind of defect.
    with store.transaction(project) as state:
        state["labels"] = [*state.get("labels", []), "SCRATCH"]
    assert shown()[0] and FAST in shown()[0]
    monkeypatch.setattr(training_options, "frozen_available", lambda: False)
    with store.transaction(project) as state:
        state["labels"] = []
    assert outcome + "으며" in shown()[0] and "설치되지 않아" in shown()[0]
    assert outcome + "습니다." in held("efficientnet_b0")["passLine"]["advice"]


def held(recipe, labels=("OK", "NG")):
    state = project_state("classification", 3, 3, labels=[], photoLabels=list(labels))
    for number, photo in enumerate(state["photos"].values()):
        photo["label"] = labels[number % len(labels)]
    meta = dict(classes=list(labels), recipe=recipe, passGate=dict(cutoff=None, normalClass="OK"))
    return classification_gate.policy([], {"OK"}, meta, [], state, "job_a")


def test_the_advice_for_a_missing_pass_line_names_its_cause_and_never_more_defect_photos(monkeypatch):
    from backend.api.v2 import report_cover

    monkeypatch.setattr(training_options, "frozen_available", lambda: True)
    works, more, fast = held("efficientnet_b0"), held("frozen_resnet18", ("OK", "NG", "SCRATCH")), held("frozen_resnet18")
    assert all(facts["reason"] == "no_training_pass_cutoff" for facts in (works, fast))
    assert more["reason"] == "more_than_two_labels" and more["reviewAllNormal"]   # trained by an earlier version
    assert works["passLine"]["cause"] == more["passLine"]["cause"] == "model_kind"
    assert works["passLine"]["retrain"] and FINE_TUNED in works["passLine"]["advice"] and FAST in works["passLine"]["advice"]
    assert more["passLine"]["retrain"] and "이전 버전에서 학습한 모델" in more["passLine"]["advice"]
    assert FAST in more["passLine"]["advice"]
    # The fast classifier normally gets a line; when it finds none, the labels of its training photos are the thing to check.
    assert fast["passLine"]["cause"] == "training_photos" and "이름표가 맞는지" in fast["passLine"]["advice"]
    for text in (*(facts["passLine"]["advice"] for facts in (works, more, fast)), report_cover.HELD_REASONS["no_training_pass_cutoff"]):
        assert "불량 사진" not in text
    seen = routes._evidence_view("job_a", works, .05)
    assert seen["status"] == "held" and seen["passLine"] == works["passLine"]
    # A model with a line carries no such advice.
    state = project_state("classification", 2, 2)
    meta = dict(classes=["good", "pit"], recipe="frozen_resnet18", passGate=dict(cutoff=.9, normalClass="good"))
    assert "passLine" not in classification_gate.policy([], {"good"}, meta, [], state, "job_a")


@pytest.mark.skipif(not os.getenv("MODU_ANOMALY_PYTHON") or not os.getenv("MODU_ANOMALY_WEIGHTS"),
                    reason="Requires the admitted offline feature engine and weights")
def test_a_training_with_chosen_shares_and_nothing_else_gets_its_pass_line(tmp_path):
    import json
    from backend.tests.test_getitune_journey import create, imported, live_daemon, wait

    with live_daemon(tmp_path) as start:
        api, _ = start()
        pid = create(api)
        imported(api, pid, per_label=32)
        base = f"/api/v2/projects/{pid}"
        response = api.post(base + "/training", json=dict(speed="fast", advanced=dict(splitRatios=SHARES)))
        assert response.status_code == 202, response.text
        job = response.json()["id"]
        done = wait(api, pid, job)
        require_done(done)
        result = api.get(f"{base}/models/{job}/results").json()
        assert result["trainingOptions"]["model"] == "frozen_resnet18"
        meta, = tmp_path.glob(f"projects/*/models/{job}/model_meta.json")
        assert json.loads(meta.read_text(encoding="utf-8"))["passGate"]["cutoff"] is not None
        assert result["validationPolicy"]["reason"] != "no_training_pass_cutoff"
        assert result["splitCounts"]["test"] >= 24 and result["split"] == "test"
