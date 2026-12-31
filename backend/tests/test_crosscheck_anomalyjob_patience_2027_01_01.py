"""Read the detector patience while the installed scheduler is active, and again when it is saved."""
import json
import os
from pathlib import Path
import subprocess

import pytest

from backend.api.v2 import training_options

ENGINE = os.getenv("MODU_GETITUNE_PYTHON")
CHECK = """
import json, sys
from types import SimpleNamespace as Record
from getitune.backend.lightning.engine import LightningEngine
from getitune.backend.lightning.callbacks.adaptive_train_scheduling import AdaptiveTrainScheduling
from getitune.backend.lightning.callbacks.adaptive_early_stopping import EarlyStoppingWithWarmup

chosen = int(sys.argv[1])
def during(batches):
    early = EarlyStoppingWithWarmup(monitor="val/mar_100", mode="max", patience=chosen,
                                    warmup_iters=30, warmup_epochs=3, check_on_train_epoch_end=False)
    state = Record(_cache=Record(args={"callbacks": [early]}), work_dir=sys.argv[2],
                   _build_gpu_augmentation_callback=lambda: None, _setup_augmentation_scheduler=lambda: None)
    LightningEngine.configure_callbacks(state)
    callbacks = state._cache.args["callbacks"]
    trainer = Record(max_epochs=36, train_dataloader=range(batches), check_val_every_n_epoch=1,
                     callbacks=callbacks, lr_scheduler_configs=[], log_every_n_steps=1)
    for callback in callbacks:
        if isinstance(callback, AdaptiveTrainScheduling):
            callback.on_train_start(trainer, None)
    active = [trainer.check_val_every_n_epoch, early.patience]
    for callback in callbacks:
        if isinstance(callback, AdaptiveTrainScheduling):
            callback.on_train_end(trainer, None)
    return active + [early.patience]

print(json.dumps([during(100), during(7)]))
"""


class ChangedWait(AssertionError):
    pass


@pytest.mark.skipif(not ENGINE or not Path(ENGINE).is_file(), reason="isolated CPU engine required")
@pytest.mark.xfail(strict=True, raises=ChangedWait, reason="AJ11. The effective wait exceeds the explicit choice")
def test_one_round_chosen_in_the_settings(tmp_path):
    given = training_options.resolve("detection", training_options.Advanced(
        model="yolox_tiny", pretrained=False, epochs=36, patience=1), {}, "cpu", enforce_memory=False)
    assert given["patience"] == 1
    run = subprocess.run([ENGINE, "-I", "-c", CHECK, str(given["patience"]), str(tmp_path)],
                         env=dict(os.environ, CUDA_VISIBLE_DEVICES=""), capture_output=True, text=True, timeout=240)
    assert run.returncode == 0, run.stderr[-1500:]
    regular, small = json.loads(run.stdout.splitlines()[-1])
    assert regular == [1, 1, 1]
    interval, effective, saved = small
    assert saved == given["patience"]
    if effective > given["patience"]:
        raise ChangedWait((interval, effective, saved))
