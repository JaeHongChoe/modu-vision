"""The one setting of a classification training that starts from nothing (no pretrained file, no earlier model).

A network without learned weights needs a number of small steps before its answers differ. The two strengths of the
training page gave 5 and 25 rounds; on 20 to 32 photos of each kind 25 rounds are only 50 or 75 steps, and 32 of 48
such trainings ended without a model. With at least 100 steps none of 48 did
(docs/rebuild/small-project-without-pretrained-2026-12-24.md, section 11). So a training from nothing has one length,
whatever strength arrives. A model being left does not make it a usable model: 5 of those 48 met the measure.
Those were trainings on a GPU with 16 photos a step. With the length this file gives, 0 of 24 trainings on a GPU and
0 of 12 on a processor (8 photos a step) ended without a model (section 23). Do not lower the 100: none of those 36
had a usable round by 50 steps, 19 had none by 75, and in the 14 of exactly 100 steps the first came at 60 to 90.

The steps are counted as the engine makes them. It draws every label equally often, so the photos that are left over
when their number is divided by the labels are not drawn: 25 training photos of two labels are 24 a round, three steps
of 8 and not four. Counted from all photos such a training got 75 steps and could end without a model.
"""
from math import ceil
import os

MINIMUM_STEPS = 100
ROUNDS = 25             # the rounds of the thorough strength
VALIDATED_EVERY = 5     # the engine validates every fifth round, so a length between two validations gains nothing
MODELS = ("efficientnet_b0", "efficientnet_b3")


def steps_per_round(photos, batch, labels):
    """As the engine counts (``BalancedSampler``, getitune_fit.py): the same number of photos of each label, a batch never
    larger than the training photos, and the last one may be smaller."""
    if not photos:
        return 0
    drawn = max(photos // labels, 1) * labels
    return ceil(drawn / min(photos, batch))


def rounds(photos, batch, labels):
    needed = ceil(MINIMUM_STEPS / max(steps_per_round(photos, batch, labels), 1))
    return max(ROUNDS, ceil(needed / VALIDATED_EVERY) * VALIDATED_EVERY)


def with_splits(state):
    """The state with every labelled photo in a split, as the start of a training assigns them. The given one stays."""
    from . import store

    if any(p.get("label") and not p.get("split") for p in state["photos"].values()):
        state = {**state, "photos": {pid: dict(p) for pid, p in state["photos"].items()}}
        store.assign_splits(state)
    return state


def training_set(state):
    """The number of training photos, and of the labels they have."""
    labels = [p["label"] for p in with_splits(state)["photos"].values() if p.get("label") and p.get("split") == "train"]
    return len(labels), len(set(labels))


def training_photos(state):
    return training_set(state)[0]


def from_nothing(pretrained, advanced):
    """``pretrained`` is what the server would do by itself, ``advanced`` the person's own options or None."""
    if advanced is None:
        return not pretrained
    if advanced.warmStart or advanced.model not in (None, *MODELS):
        return False
    return not pretrained or advanced.pretrained is False


def facts(state, defaults, options=None):
    """What the training page says before such a start, or None for every other training.

    ``defaults`` are the engine settings of ``_training_request`` and ``options`` the resolved advanced options."""
    from . import store, training_options

    options = options or {}
    if (defaults.get("engine") != "getitune" or defaults.get("backbone") not in MODELS
            or options.get("model", MODELS[0]) not in MODELS or options.get("warmStart")
            or options.get("pretrained", defaults.get("pretrained"))):
        return None
    photos, labels = training_set(state)
    batch = options.get("batchSize", defaults["batch_size"])
    length = options.get("epochs", defaults["epochs"])
    # The fast classification would have trained. Its file is the one an installation can add, and the server's
    # setting does not concern it. So it would have at every number of photos (R357).
    fast = options.get("model") is None and len(store.all_labels(state)) >= 2 and not training_options.frozen_available()
    reason = ("disabled" if defaults.get("pretrained")
              else "server_disabled" if not fast and os.environ.get("MODU_GETITUNE_PRETRAINED") == "0"
              else "environment_missing" if fast and training_options.available("resnet18.a1_in1k")
              else "file_missing")
    model = "frozen_resnet18" if fast else options.get("model", defaults["backbone"])
    return dict(reason=reason, model=model, photos=photos, batchSize=batch, rounds=length,
                steps=length * steps_per_round(photos, batch, labels), minimumSteps=MINIMUM_STEPS)


def choice(request, project, state):
    """For the advanced settings: what a start of an EfficientNet model without pretrained weights would be."""
    from . import routes, store
    from .errors import ApiV2Error
    from .training_options import Advanced

    try:
        defaults = routes._training_request(request, {**project, "source_dataset_dir": str(store.photos_dir(project))}, "fast",
                                            model="recipe", input_state=state,
                                            advanced=Advanced(pretrained=False)).config_overrides or {}
    except ApiV2Error:
        return None
    if defaults.get("engine") != "getitune":
        return None
    photos, labels = training_set(state)
    return dict(photos=photos, labels=labels, rounds=defaults["epochs"], batchSize=defaults["batch_size"],
                minimumSteps=MINIMUM_STEPS)
