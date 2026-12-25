"""The kept round of real trainings with the product's CPU engine (S151)."""
import json
import os
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from backend.engine.training_rounds import FROM_NOTHING_EXIT, NOTHING_LEARNED, tells_nothing
from backend.tests.test_api_v2 import create, imported, wait
from backend.tests.test_getitune_journey import live_daemon

ENGINE = os.environ.get("MODU_GETITUNE_PYTHON")
ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(not ENGINE or not Path(ENGINE).is_file(),
                                reason="Set MODU_GETITUNE_PYTHON to the separate GetiTune 0.4.0 interpreter")
GOOD, DEFECT = (110, 130, 60), (200, 60, 50)


def fit(root, photos, **options):
    """Run the engine script alone, as the adapter starts it. ``photos`` are (colour, label, split)."""
    rows = []
    for n, (colour, label, split) in enumerate(photos):
        path = root / f"{n}.png"
        Image.new("RGB", (64, 64), colour).save(path)
        rows.append([str(path), label, split])
    recipe = root / "getitune-input.json"
    recipe.write_text(json.dumps(dict(
        rows=rows, classes=["NG", "OK"], normal_classes=["OK"], batch=4, pretrained=False, device="cpu",
        preset="fast", **options)), encoding="utf-8")
    run = subprocess.run([ENGINE, "-I", "-u", str(ROOT / "backend/engine/getitune_fit.py"), str(recipe)],
                         capture_output=True, text=True, timeout=900, env=dict(os.environ, CUDA_VISIBLE_DEVICES=""))
    lines = [json.loads(line[11:]) for line in run.stdout.splitlines() if line.startswith("MODU_EPOCH ")]
    keys = ("missed", "rejected", "defects", "goods")
    rounds = [dict(epoch=line["epoch"], **{key: line["metrics"][key] for key in keys})
              for line in lines if "missed" in line["metrics"]]
    print("rounds", [(row["epoch"], row["missed"], row["rejected"]) for row in rounds], "exit", run.returncode)
    return run, rounds


def test_a_round_with_a_missed_defect_beats_the_round_that_rejects_everything(tmp_path):
    # One validation defect is the very picture of a good photo. A round either misses it, or rejects all four good
    # photos with it.
    photos = ([(GOOD, "OK", "train")] * 12 + [(DEFECT, "NG", "train")] * 12
              + [(GOOD, "OK", "val")] * 4 + [(DEFECT, "NG", "val")] * 3 + [(GOOD, "NG", "val")])
    # Which early round rejects everything depends on the seed and on the processor's rounding, and about half of the
    # seeds have none. The first seed that has one is looked at.
    for seed in (7, 4, 1, 2, 3, 5):
        folder = tmp_path / str(seed)
        folder.mkdir()
        run, rounds = fit(folder, photos, epochs=30, advanced=dict(seed=seed, inputSize=64, batchSize=4, learningRate=.01))
        before = min(rounds, key=lambda row: (row["missed"], row["rejected"]))  # what the earlier order kept
        if run.returncode == 0 and (before["missed"], before["rejected"]) == (0, 4):
            break
    else:
        pytest.fail("no seed gave a round that rejects everything beside one that learned")
    tmp_path = folder
    metadata = json.loads((tmp_path / "model_meta.json").read_text(encoding="utf-8"))
    kept = dict(metadata["checkpoint_selection"])
    print("kept", kept)
    assert kept.pop("metric") == "defect_recall"
    assert kept in rounds and not tells_nothing(kept)
    assert kept["missed"] >= 1 and kept["rejected"] < 4 and (kept["defects"], kept["goods"]) == (4, 4)
    assert metadata["trainingOptions"]["checkpointSelection"] == metadata["checkpoint_selection"]
    # The exported model is the kept round, not the last one or the one that rejects everything.
    from backend.engine.getitune_runtime import Classifier
    model = Classifier(tmp_path)
    recipe = json.loads((tmp_path / "getitune-input.json").read_text(encoding="utf-8"))
    answers = [(label, model.predict(Image.open(path))[0])
               for path, label, split in recipe["rows"] if split == "val"]
    assert sum(pair == ("NG", "OK") for pair in answers) == kept["missed"], answers
    assert sum(pair == ("OK", "NG") for pair in answers) == kept["rejected"], answers


def test_validation_photos_of_one_kind_still_end_with_a_model(tmp_path):
    photos = [(GOOD, "OK", "train")] * 12 + [(DEFECT, "NG", "train")] * 12 + [(DEFECT, "NG", "val")] * 4
    run, rounds = fit(tmp_path, photos, epochs=40, patience=40,
                      advanced=dict(seed=7, inputSize=64, batchSize=4, learningRate=.01))
    assert run.returncode == 0, (run.stdout + run.stderr)[-3000:]
    kept = json.loads((tmp_path / "model_meta.json").read_text(encoding="utf-8"))["checkpoint_selection"]
    assert (kept["defects"], kept["goods"]) == (4, 0) and rounds
    # A round that finds none of the four defects is not the kept one.
    assert kept["missed"] < 4


def test_a_training_that_only_gives_one_answer_ends_as_failed_with_the_reason(tmp_path):
    sentence = NOTHING_LEARNED[FROM_NOTHING_EXIT]
    with live_daemon(tmp_path) as start:
        api, _ = start()
        project = create(api)
        # These photos share one colour in both classes: nothing can be learned from them.
        imported(api, project, per_label=16)
        base = f"/api/v2/projects/{project}"
        job = api.post(base + "/training", json={"speed": "fast", "advanced": {
            "model": "efficientnet_b0", "inputSize": 128, "pretrained": False, "epochs": 5}}).json()["id"]
        ended = wait(api, project, job, timeout=600, while_moving=True)
        assert ended["state"] == "failed", ended
        assert ended["failure"] == {"code": "nothing_learned", "detail": sentence}
        assert f"종료 코드 {FROM_NOTHING_EXIT}" in ended["error"]
        latest = api.get(base).json()
        assert latest["lastTraining"]["failure"]["detail"] == sentence and not latest["latestModelId"]
        assert api.get(base + "/trainings").json()["items"][0]["failure"]["detail"] == sentence
        assert api.get(base + "/models").json()["items"] == []
        folder, = tmp_path.glob(f"projects/*/models/{job}")
        assert not list(folder.glob("*.onnx")) and not (folder / "model_meta.json").exists()
        assert "No round kept" in (folder / "local_worker.log").read_text(encoding="utf-8")
