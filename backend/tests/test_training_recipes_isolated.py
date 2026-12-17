"""The training process imports the weight check with only the engine folder on its path."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

ENGINE = Path(__file__).resolve().parents[1] / "engine"

# Mirrors how the fit scripts start: isolated interpreter, engine folder first on the path.
SCRIPT = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import training_recipes
cache = Path(sys.argv[2])
training_recipes.PINNED_WEIGHTS["yolox_tiny"] = ("weights.pth", sys.argv[3])
assert "backend" not in sys.modules
print(training_recipes.weight_state("yolox_tiny", cache, refresh=True))
print(training_recipes.verified_dense_weights("yolox_tiny", cache).name)
"""


def run(cache, digest):
    return subprocess.run(
        [sys.executable, "-I", "-c", SCRIPT, str(ENGINE), str(cache), digest],
        capture_output=True, text=True, encoding="utf-8", cwd=cache, timeout=60)


@pytest.fixture
def cache(tmp_path):
    (tmp_path / "weights.pth").write_bytes(b"approved weights")
    return tmp_path


def test_isolated_training_process_accepts_an_approved_file(cache):
    digest = hashlib.sha256(b"approved weights").hexdigest()
    (cache / f"{digest}.approval.json").write_text(
        json.dumps({"sha256": digest, "licenceNote": "reviewed"}), encoding="utf-8")
    result = run(cache, digest)
    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == ["verified", "weights.pth"]


def test_isolated_training_process_refuses_an_unapproved_file(cache):
    digest = hashlib.sha256(b"approved weights").hexdigest()
    result = run(cache, digest)
    assert result.returncode != 0
    assert "ModuleNotFoundError" not in result.stderr
    assert result.stdout.split() == ["missing"]
    assert "SHA-256" in result.stderr


def test_isolated_training_process_refuses_a_changed_file(cache):
    digest = hashlib.sha256(b"approved weights").hexdigest()
    (cache / f"{digest}.approval.json").write_text(
        json.dumps({"sha256": digest, "licenceNote": "reviewed"}), encoding="utf-8")
    (cache / "weights.pth").write_bytes(b"other weights")
    result = run(cache, digest)
    assert result.returncode != 0
    assert result.stdout.split() == ["invalid"]
