"""Frozen warm-up then partial unfreeze, expressed as the flags each trainer accepts.

RF-DETR has ``freeze_encoder``. D-FINE and RT-DETRv2 do not, so the schedule is a
backbone learning rate of zero for the warm-up and a reduced rate afterwards.
"""

from __future__ import annotations


def stages(options):
    warm = {
        "epochs": options.frozen_warmup_epochs,
        "freeze_backbone": True,
        "backbone_lr": 0.0,
        "trainable": "head",
    }
    rates = {"head": 0.0, "last_stage": 1e-5, "all": 1e-4}
    fine = {
        "epochs": max(0, options.epochs - options.frozen_warmup_epochs),
        "freeze_backbone": options.unfreeze == "head",
        "backbone_lr": rates[options.unfreeze],
        "trainable": options.unfreeze,
    }
    return [warm, fine] if options.frozen_warmup_epochs else [fine]


def rfdetr_kwargs(stage):
    return {
        "epochs": stage["epochs"],
        "freeze_encoder": stage["freeze_backbone"],
        "lr_encoder": stage["backbone_lr"],
    }


def yaml_backbone_lr(stage):
    """Learning rate to write into a D-FINE or RT-DETRv2 backbone param group."""
    return stage["backbone_lr"]
