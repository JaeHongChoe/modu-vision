"""One length for a classification training that starts from nothing, whatever strength arrives (R161)."""
import json
from math import ceil
import os
import subprocess
from types import SimpleNamespace

import pytest

from backend.api.v2 import automatic_training, missed_evidence, routes, scratch_recipe, store, training_options
from backend.api.v2.training_options import Advanced

PROJECT = dict(task="classification", source_dataset_dir="/unused", project_dir="/unused")


@pytest.fixture
def server_of(monkeypatch):
    """A server of the product with neither pretrained file, on a GPU or on a processor."""
    # The project of these cases has no folder: nobody recorded a miss of a model in it.
    monkeypatch.setattr(missed_evidence, "load", lambda *args, **kwargs: missed_evidence.Evidence())

    def make(device, *, file=False):
        monkeypatch.setattr(routes, "_training_profile", lambda request: "product")
        monkeypatch.setattr(routes, "_getitune_device", lambda *args, **kwargs: device)
        monkeypatch.delenv("MODU_GETITUNE_PRETRAINED", raising=False)
        monkeypatch.setattr(training_options, "frozen_available", lambda: False)
        monkeypatch.setattr(training_options, "available", lambda model: file and model == "efficientnet_b0")
        return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace()))
    return make


def photos(each, labels=("양품", "불량")):
    return dict(labels=list(labels), photos={
        f"{label}{n}": dict(label=label, split=None, sha256=f"{label}{n}") for label in labels for n in range(each)})


def sent(request, state, speed, advanced=None):
    config = routes._training_request(request, PROJECT, speed, input_state=state, advanced=advanced,
                                      model="recipe" if advanced else None)
    return config.preset, config.config_overrides


@pytest.mark.parametrize("each, training, gpu, processor", [
    # photos of each kind, training photos of both, rounds with 16 photos a step, rounds with 8
    (20, 28, 50, 25),
    (24, 34, 35, 25),
    (34, 48, 35, 25),
    (35, 50, 25, 25),
    (40, 56, 25, 25),
    (160, 224, 25, 25),
])
@pytest.mark.parametrize("speed", ["fast", "precise"])
def test_the_length_follows_the_training_photos_and_not_the_strength(server_of, each, training, gpu, processor, speed):
    state = photos(each)
    assert scratch_recipe.training_photos(state) == training
    for device, batch, rounds in (("cuda:0", 16, gpu), ("cpu", 8, processor)):
        preset, options = sent(server_of(device), state, speed)
        assert (preset, options["epochs"], options["batch_size"]) == ("precision", rounds, batch)
        steps = rounds * scratch_recipe.steps_per_round(training, batch, 2)
        assert steps >= scratch_recipe.MINIMUM_STEPS and rounds % 5 == 0
        # Five rounds fewer would not do, unless it is the length of the thorough strength.
        assert rounds == 25 or (rounds - 5) * steps / rounds < scratch_recipe.MINIMUM_STEPS
    assert all(p["split"] is None for p in state["photos"].values())  # counting assigns nothing


def test_the_steps_are_counted_as_the_engine_counts_them():
    """Every label equally often, a batch never larger than the training photos, and the last one may be smaller."""
    assert [scratch_recipe.steps_per_round(n, 16, 2) for n in (0, 9, 16, 17, 18, 32, 33, 34)] == [0, 1, 1, 1, 2, 2, 2, 3]
    assert [scratch_recipe.steps_per_round(n, 8, 3) for n in (3, 8, 9, 11, 12, 24, 26, 27)] == [1, 1, 2, 2, 2, 3, 3, 4]
    assert scratch_recipe.rounds(9, 16, 2) == 100


@pytest.mark.parametrize("labels", [2, 3, 7])
def test_every_number_of_photos_gets_the_steps(labels):
    """R410: 9, 17 or 25 photos of two labels with 8 a step got 50, 70 and 75 steps, and 75 could end without a model."""
    for photos in range(labels, 200):
        for batch in (4, 8, 16):
            real = ceil((photos - photos % labels) / min(photos, batch))
            assert scratch_recipe.rounds(photos, batch, labels) * real >= scratch_recipe.MINIMUM_STEPS, (photos, batch)


@pytest.mark.parametrize("device, train, rounds", [("cpu", (13, 12), 35), ("cuda:0", (9, 8), 100), ("cuda:0", (17, 16), 50)])
def test_a_start_with_photos_left_over_is_longer(server_of, device, train, rounds):
    state = dict(labels=["양품", "불량"], photos={
        f"{label}{n}": dict(label=label, split="train" if n < count else "val", sha256=f"{label}{n}")
        for label, count in zip(("양품", "불량"), train) for n in range(count + 3)})
    request = server_of(device)
    assert sent(request, state, "fast")[1]["epochs"] == rounds
    facts = routes._scratch_facts(request, PROJECT, state, "fast")
    assert (facts["photos"], facts["rounds"]) == (sum(train), rounds) and facts["steps"] >= facts["minimumSteps"]


@pytest.mark.skipif(not os.getenv("MODU_GETITUNE_PYTHON"), reason="isolated product engine required")
def test_the_engine_makes_as_many_steps():
    """Its own sampler behind the loader it uses, so that a new version which draws in another way is noticed."""
    sets = [([13, 12], 8), ([9, 8], 16), ([9, 9], 16), ([17, 16], 16), ([14, 14], 16), ([30, 3], 16), ([9, 9, 8], 8), ([1, 1], 8)]
    code = """
import json, sys
from torch.utils.data import DataLoader
from getitune.data.samplers.balanced_sampler import BalancedSampler

class Photos:
    def __init__(self, each):
        self.labels = [label for label, count in enumerate(each) for _ in range(count)]
    def __len__(self):
        return len(self.labels)
    def __getitem__(self, index):
        return index
    def get_idx_list_per_classes(self):
        return {label: [i for i, one in enumerate(self.labels) if one == label] for label in set(self.labels)}

def steps(each, batch):
    photos = Photos(each)
    return sum(1 for _ in DataLoader(photos, batch_size=min(len(photos), batch), sampler=BalancedSampler(photos)))

print(json.dumps([steps(*one) for one in json.loads(sys.argv[1])]))
"""
    done = subprocess.run([os.environ["MODU_GETITUNE_PYTHON"], "-I", "-c", code, json.dumps(sets)],
                          capture_output=True, text=True, encoding="utf-8", timeout=300)
    assert done.returncode == 0, done.stderr[-2000:]
    assert json.loads(done.stdout.splitlines()[-1]) == [
        scratch_recipe.steps_per_round(sum(each), batch, len(each)) for each, batch in sets]


def test_every_strength_that_can_arrive_is_the_same_training(server_of, monkeypatch):
    request, state = server_of("cuda:0"), photos(24)
    monkeypatch.setattr(store, "read_state", lambda project: photos(24))
    monkeypatch.setattr(routes, "_prepare_split", lambda *args: None)
    # Quick, usual and thorough arrive as one training, an automatic one with two and one with four candidates.
    for budget in (2, 4):
        plan, = automatic_training.candidates(request, PROJECT, budget)
        assert plan.model_dump(exclude_none=True) == {}
    facts = [routes._scratch_facts(request, PROJECT, state, speed) for speed in ("fast", "precise")]
    assert facts[0] == facts[1] == dict(reason="file_missing", model="frozen_resnet18", photos=34, batchSize=16,
                                        rounds=35, steps=105, minimumSteps=100)
    monkeypatch.setattr(routes.durations, "basis", lambda request, project, state, speed, profile: dict(preset=speed))
    bases = [routes._duration_basis(request, PROJECT, state, speed, facts[0]) for speed in ("fast", "precise")]
    assert bases[0] == bases[1]


def test_a_training_with_its_file_keeps_its_strengths_and_candidates(server_of, monkeypatch):
    request, state = server_of("cuda:0", file=True), photos(24, ("양품", "긁힘", "찍힘"))
    monkeypatch.setattr(store, "read_state", lambda project: photos(24, ("양품", "긁힘", "찍힘")))
    monkeypatch.setattr(routes, "_prepare_split", lambda *args: None)
    assert [sent(request, state, speed)[1]["epochs"] for speed in ("fast", "precise")] == [5, 25]
    assert routes._scratch_facts(request, PROJECT, state, "fast") is None
    assert len(automatic_training.candidates(request, PROJECT, 4)) == 4


@pytest.mark.parametrize("budget", [2, 4], ids=["usual", "thorough"])
@pytest.mark.parametrize("labels", [("양품", "불량"), ("양품", "긁힘", "찍힘")], ids=["two labels", "three labels"])
@pytest.mark.parametrize("fast, other, reason", [
    (True, False, "others_from_nothing"),
    (True, True, None),
    (False, True, None),
    (False, False, "from_nothing"),
], ids=["fast file only", "both files", "the other file only", "no file"])
def test_no_candidate_from_nothing_beside_one_that_has_its_file(server_of, monkeypatch, budget, labels, fast, other, reason):
    """R283: the question is asked for every candidate, not for the default alone."""
    request = server_of("cuda:0", file=other)
    monkeypatch.setattr(training_options, "frozen_available", lambda: fast)
    monkeypatch.setattr(training_options, "available",
                        lambda model: {"resnet18.a1_in1k": fast, "efficientnet_b0": other}.get(model, False))
    monkeypatch.setattr(store, "read_state", lambda project: photos(24, labels))
    monkeypatch.setattr(routes, "_prepare_split", lambda *args: None)
    plans = [p.model_dump(exclude_none=True) for p in automatic_training.candidates(request, PROJECT, budget)]
    further = [] if reason else automatic_training.FURTHER_CLASSIFICATION
    assert plans == [{}, *(dict(one, model="efficientnet_b0", pretrained=True) for one in further)][:budget]
    assert len({str(plan) for plan in plans}) == len(plans)  # none is trained twice
    assert automatic_training.single_reason(request, PROJECT, photos(24, labels)) == reason
    # The trainings that result: beside a file nothing starts without one.
    trained = [sent(request, photos(24, labels), "fast", Advanced(**plan) if plan else None)[1] for plan in plans]
    assert [t["pretrained"] for t in trained] == [fast or other] * len(plans)
    assert trained[0].get("frozen_backbone") == ("resnet18" if fast else None)


def test_a_value_somebody_typed_stays_and_an_empty_one_follows_the_rule(server_of):
    request, state = server_of("cuda:0", file=True), photos(24)

    def resolved(**chosen):
        advanced = Advanced(model="efficientnet_b0", **chosen)
        defaults = sent(request, state, "fast", advanced)[1]
        options = training_options.resolve("classification", advanced, defaults, "cuda:0", enforce_memory=False)
        return defaults, options, scratch_recipe.facts(state, defaults, options)

    # Switched off by the person: from nothing although the file is there.
    defaults, options, facts = resolved(pretrained=False)
    assert defaults["epochs"] == 35 and "epochs" not in options
    assert (facts["reason"], facts["model"], facts["steps"]) == ("disabled", "efficientnet_b0", 105)
    # Smaller batches are more steps a round, so fewer rounds do.
    assert resolved(pretrained=False, batchSize=4)[0]["epochs"] == 25
    _, options, facts = resolved(pretrained=False, epochs=12)
    assert options["epochs"] == 12 and facts["steps"] == 36 < facts["minimumSteps"]
    # With the file, and from an earlier model, nothing changes.
    assert resolved()[0]["epochs"] == 5 and resolved()[2] is None
    assert resolved(warmStart="job_" + "0" * 32)[0]["epochs"] == 5


def test_the_advanced_settings_know_the_length_of_a_start_from_nothing(server_of, tmp_path):
    # As the catalogue calls it: a project of the store has no folder of training photos of its own yet.
    project = dict(task="classification", project_dir=str(tmp_path))
    assert scratch_recipe.choice(server_of("cuda:0", file=True), project, photos(24)) == dict(
        photos=34, labels=2, rounds=35, batchSize=16, minimumSteps=100)


def test_the_page_names_the_file_that_would_change_the_training(server_of, monkeypatch):
    request = server_of("cpu")
    # The fast classification is the default for two or more labels (R224), and the server's setting does not concern
    # its file.
    monkeypatch.setenv("MODU_GETITUNE_PRETRAINED", "0")
    for state in (photos(24), photos(24, ("양품", "긁힘", "찍힘"))):
        facts = routes._scratch_facts(request, PROJECT, state, "fast")
        assert (facts["reason"], facts["model"]) == ("file_missing", "frozen_resnet18")
    # With the file but without the environment that reads it, nobody has to look for a file.
    with monkeypatch.context() as patch:
        patch.setattr(training_options, "available", lambda model: model == "resnet18.a1_in1k")
        assert routes._scratch_facts(request, PROJECT, photos(24), "fast")["reason"] == "environment_missing"
    # R357: also above the number of photos up to which it is the default whatever is installed, since its file alone is
    # enough there too.
    monkeypatch.setattr(training_options, "FROZEN_MAX_TRAIN_PHOTOS", 10)
    for _ in ("0", None):
        facts = routes._scratch_facts(request, PROJECT, photos(24), "fast")
        assert (facts["reason"], facts["model"]) == ("file_missing", "frozen_resnet18")
        monkeypatch.delenv("MODU_GETITUNE_PRETRAINED", raising=False)


def test_the_settings_of_the_sample_hold_only_for_the_photos_it_came_with(server_of, monkeypatch):
    """R101: a person empties the sample project and fills it with photos of their own."""
    from backend.api.v2 import sample_project, sample_recipe

    request = server_of("cuda:0")
    monkeypatch.setattr(sample_project, "sample_owner", lambda project: "member")

    def trained(state):
        config = routes._training_request(request, PROJECT, "fast", input_state=state)
        facts = routes._scratch_facts(request, PROJECT, state, "fast")
        return sample_recipe.settings(PROJECT, state, config, None, False), facts["rounds"], facts["batchSize"]

    own = sorted(sample_recipe._own_photos())
    assert len(own) == 24
    brought = dict(labels=["양품", "불량"], photos={
        digest: dict(label=("양품", "불량")[n % 2], split=None, sha256=digest) for n, digest in enumerate(own)})
    settings, rounds, batch = trained(brought)
    assert (settings.model_dump(exclude_none=True), rounds, batch) == (sample_recipe.SETTINGS, 60, 4)
    # One photo of their own among them, and every photo their own: the rule of every other project.
    mixed = dict(brought, photos={**brought["photos"], "own": dict(label="양품", split=None, sha256="own")})
    for state in (mixed, photos(24)):
        assert trained(state) == (None, scratch_recipe.rounds(scratch_recipe.training_photos(state), 16, 2), 16)
    # A photo without a label is not trained on and changes nothing.
    waiting = dict(brought, photos={**brought["photos"], "own": dict(label=None, split=None, sha256="own")})
    assert trained(waiting)[0] is not None
