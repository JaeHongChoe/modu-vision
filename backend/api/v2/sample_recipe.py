"""How the product's own sample trains when the server has no pretrained file for its network.

A network that starts from nothing needs about 200 small steps before its answers differ, and the sample has only 24
photos. The values below are ordinary settings of the advanced training, inside the ranges a customer can choose.
Measured on four processor cores (docs/rebuild/rounds-report-2026-12-24.md, "Second round").

They hold for the sample's own photos only. A person who fills the sample project with photos of their own trains
with the settings of every other project.
"""
from functools import lru_cache

SETTINGS = dict(epochs=60, inputSize=128, batchSize=4, learningRate=.01, patience=50)


@lru_cache(maxsize=1)
def _own_photos():
    from . import model_manifests
    from .sample_project import sample_files

    return frozenset(model_manifests.digest_bytes(path.read_bytes()) for paths in sample_files().values() for path in paths)


def is_sample(project, state):
    """The sample project, and every labelled photo in it is one the product brought."""
    from .sample_project import sample_owner

    return (project.get("task") == "classification" and sample_owner(project) is not None
            and all(p.get("sha256") in _own_photos() for p in state["photos"].values() if p.get("label")))


def settings(project, state, config, advanced, automatic):
    """The options this training runs with: ``advanced`` itself, or with the unset ones filled in for the sample.

    Only a start without chosen settings is filled in: one click, or a candidate of the automatic training. A person
    who sets the options of the sample gets exactly those.
    """
    from .training_options import Advanced

    defaults = config.config_overrides or {}
    if (advanced is not None and not automatic or defaults.get("backbone") != "efficientnet_b0"
            or defaults.get("pretrained") or not is_sample(project, state)):
        return advanced
    from . import scratch_recipe

    chosen = advanced.model_dump(exclude_none=True) if advanced else {}
    settings = {**SETTINGS, **chosen}
    if "epochs" not in chosen:
        photos, labels = scratch_recipe.training_set(state)
        settings["epochs"] = max(settings["epochs"], scratch_recipe.rounds(photos, settings["batchSize"], labels))
    return Advanced(**settings)
