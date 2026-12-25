from types import SimpleNamespace

from backend.api.v2 import routes, training_options


def test_the_default_classifier_and_explicit_finetuning(monkeypatch):
    monkeypatch.setattr(routes, "_training_profile", lambda request: "product")
    monkeypatch.setattr(routes, "_getitune_device", lambda *args, **kwargs: "cpu")
    monkeypatch.setattr(training_options, "frozen_available", lambda: True)
    # R357: the number of photos decides only where the file of 분류 경량형 is there; without it the default stays.
    installed = [True]
    monkeypatch.setattr(routes, "_pretrained", lambda task: installed[0])
    monkeypatch.setattr(training_options, "available", lambda model: installed[0] and model == "efficientnet_b0")
    project = dict(task="classification", source_dataset_dir="/unused")
    state = dict(photos={"1": {"label": "ok","split":"train"}, "2": {"label": "ng","split":"train"}}, labels=["ok", "ng"])
    def options(model=None):
        return routes._training_request(SimpleNamespace(), project, "fast", model=model,
                                        input_state=state).config_overrides
    assert options()["frozen_backbone"] == "resnet18"
    assert "frozen_backbone" not in options("efficientnet_b0")
    # Three and four labels take the same default (R224), and a chosen model still wins.
    for number, label in ((3, "other"), (4, "fourth")):
        state["photos"][str(number)] = {"label": label, "split": "train"}
        assert options()["frozen_backbone"] == "resnet18"
        assert "frozen_backbone" not in options("efficientnet_b0")
    del state["photos"]["4"]
    assert options("efficientnet_b0")["requirePassEvidence"] is True
    # A label without a training photo cannot be learned by the last step.
    state["photos"]["3"]["split"] = "val"
    assert "frozen_backbone" not in options()
    del state["photos"]["3"]
    state["photos"].update({str(i): {"label": "ok", "split": "train"} for i in range(3, 5196)})
    assert options()["frozen_backbone"] == "resnet18"
    state["photos"]["5196"] = {"label": "ok", "split": "train"}
    assert "frozen_backbone" not in options()
    installed[0] = False
    assert options()["frozen_backbone"] == "resnet18"
    installed[0] = True
    del state["photos"]["5196"]
    # The cap counts the photos of every label.
    state["photos"]["5195"] = {"label": "other", "split": "train"}
    assert options()["frozen_backbone"] == "resnet18"
    state["photos"]["5196"] = {"label": "other", "split": "train"}
    assert "frozen_backbone" not in options()
    del state["photos"]["5196"]
    monkeypatch.setattr(training_options, "frozen_available", lambda: False)
    assert "frozen_backbone" not in options()
