"""How the product's own sample trains when the server has no pretrained file for its network.

The default classification recipe is five short rounds. A network that starts from nothing needs about 200 small steps
before its answers differ, so on such a server the sample would end as failed. The values below are ordinary
settings of the advanced training, inside the ranges a customer can choose. Measured on four processor cores
(docs/rebuild/rounds-report-2026-12-24.md, "Second round").
"""
from math import ceil

ROUNDS, STEPS = 60, 300
SETTINGS = dict(inputSize=128, batchSize=4, learningRate=.01, patience=50)


def is_sample(project):
    from .sample_project import sample_owner
    return project.get("task") == "classification" and sample_owner(project) is not None


def settings(project, state, config, advanced, automatic):
    """The options this training runs with: ``advanced`` itself, or with the unset ones filled in for the sample.

    Only a start without chosen settings is filled in: one click, or a candidate of the automatic training. A person
    who sets the options of the sample gets exactly those.
    """
    from .training_options import Advanced

    defaults = config.config_overrides or {}
    if (advanced is not None and not automatic or defaults.get("backbone") != "efficientnet_b0"
            or defaults.get("pretrained") or not is_sample(project)):
        return advanced
    photos = sum(bool(p.get("label")) and p.get("split") == "train" for p in state["photos"].values())
    # Photos somebody added make a round longer. The number of steps stays, down to the recipe's own rounds.
    rounds = max(defaults["epochs"], min(ROUNDS, ceil(STEPS / ceil(max(photos, 1) / SETTINGS["batchSize"]))))
    chosen = advanced.model_dump(exclude_none=True) if advanced else {}
    return Advanced(**{**SETTINGS, "epochs": rounds, **chosen})
