import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pretrain import synth  # noqa: E402


@pytest.fixture(scope="session")
def synthetic(tmp_path_factory):
    out = tmp_path_factory.mktemp("synthetic")
    manifest = synth.generate(out, count=120, seed=3, min_side=120, max_side=420, groups=12)
    return out, manifest


@pytest.fixture(scope="session")
def smoke_config():
    return str(ROOT / "configs" / "smoke-cpu.json")
