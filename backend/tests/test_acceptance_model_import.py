"""Acceptance review: model weight import takes the safe format only.

A pickled checkpoint (``torch.save`` zip or the older raw pickle) can run code when it is read; below torch 2.10 even
``torch.load(weights_only=True)`` can be made to corrupt memory (CVE-2026-24747). The import action stores a file
that training later reads, so it takes safetensors only: a pickled file under any name, a safetensors file under a
pickle name and a pickle under a safetensors name are all refused, and nothing is stored.
"""
import pickle

import pytest

from backend.engine import training_workspace

HEADER = b'{"__metadata__":{"fixture":"official bytes"}}'
SAFETENSORS = len(HEADER).to_bytes(8, "little") + HEADER


class Payload:
    def __reduce__(self):
        import os

        return (os.getcwd, ())


def torch_zip(path):
    import torch

    torch.save({"weight": torch.zeros(2)}, path)


@pytest.mark.parametrize("name,make", [
    ("weights.pt", lambda p: torch_zip(p)),
    ("weights.pth", lambda p: torch_zip(p)),
    ("legacy.pth", lambda p: p.write_bytes(pickle.dumps(Payload(), protocol=2))),
    ("pickle.safetensors", lambda p: p.write_bytes(pickle.dumps(Payload(), protocol=2))),
    ("zip.safetensors", lambda p: torch_zip(p)),
    ("renamed.pt", lambda p: p.write_bytes(SAFETENSORS)),
    ("weights.bin", lambda p: p.write_bytes(SAFETENSORS)),
])
def test_weight_import_refuses_everything_but_safetensors(tmp_path, name, make):
    project = {"project_dir": str(tmp_path / "project"), "models_dir": str(tmp_path / "project" / "models")}
    source = tmp_path / name
    make(source)
    with pytest.raises(ValueError) as refused:
        training_workspace.import_pretrained_weight(project, "classification", "dinov3_vits16", str(source))
    assert str(refused.value) == training_workspace.SAFE_FORMAT_ONLY
    assert training_workspace.imported_weight(project, "classification", "dinov3_vits16") is None
    stored = tmp_path / "project"
    assert not stored.exists() or not any(p.is_file() for p in stored.rglob("*"))


def test_weight_import_takes_a_safetensors_file(tmp_path):
    project = {"project_dir": str(tmp_path / "project"), "models_dir": str(tmp_path / "project" / "models")}
    source = tmp_path / "official.safetensors"
    source.write_bytes(SAFETENSORS)
    saved = training_workspace.import_pretrained_weight(project, "classification", "dinov3_vits16", str(source))
    assert training_workspace.imported_weight(project, "classification", "dinov3_vits16") == saved["pretrained_checkpoint"]


def test_inference_reads_a_checkpoint_without_running_code_planted_in_it(tmp_path):
    """A restored or swapped checkpoint with a planted object is refused, and the object never runs."""
    import pathlib

    import numpy as np
    import torch

    from backend.engine import trainer

    marker = tmp_path / "ran"

    class Planted:
        def __reduce__(self):
            return (pathlib.Path.touch, (marker,))

    model = tmp_path / "best_model.pt"
    torch.save({"model_state_dict": {}, "task": "classification", "classes": ["OK", "NG"], "planted": Planted()},
               model)
    with pytest.raises(pickle.UnpicklingError):
        trainer.infer("classification", model, np.zeros((8, 8, 3), np.uint8), device="cpu")
    assert not marker.exists()


def test_export_and_benchmark_read_a_checkpoint_without_running_code_planted_in_it(tmp_path):
    """The loader behind evaluation benchmarks, export, the OpenVINO runtime and trials refuses a planted object."""
    import pathlib

    import torch

    from backend.engine.exporter import load_checkpoint_and_reconstruct_model

    marker = tmp_path / "ran"

    class Planted:
        def __reduce__(self):
            return (pathlib.Path.touch, (marker,))

    model = tmp_path / "best_model.pt"
    torch.save({"model_state_dict": {}, "task": "classification", "classes": ["OK", "NG"], "planted": Planted()},
               model)
    with pytest.raises(pickle.UnpicklingError):
        load_checkpoint_and_reconstruct_model(model)
    assert not marker.exists()


# The detector and segmenter fit reads back the Lightning checkpoint it wrote moments earlier in its own job folder
# (in the isolated engine environment) to convert it to safetensors; nothing else unpickles a whole checkpoint.
OWN_FILE_READS = {"engine/getitune_fit.py"}


def test_no_server_route_unpickles_a_checkpoint():
    """Every checkpoint read in the backend uses ``weights_only=True`` (a source check), except the one above."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    found = [f"{path.relative_to(root)}:{number}" for path in root.rglob("*.py")
             if "tests" not in path.relative_to(root).parts and str(path.relative_to(root)) not in OWN_FILE_READS
             for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
             if "weights_only=False" in line]
    assert not found, found
