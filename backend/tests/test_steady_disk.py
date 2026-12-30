"""The capacity rules see one disk, including when a test launches a separate interpreter."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from backend import disk_space
from backend.api.v2 import lifecycle, line_originals

GIB = 1024**3
EXPECTED = (1000 * GIB, 600 * GIB, 5 * GIB)


def test_default_and_overrides(tmp_path, monkeypatch):
    assert disk_space.capacity(tmp_path) == lifecycle.capacity(tmp_path) == EXPECTED
    with pytest.raises(FileNotFoundError):
        disk_space.capacity(tmp_path / "missing")
    usage = shutil.disk_usage(tmp_path)
    with monkeypatch.context() as patch:
        patch.setattr(shutil, "disk_usage", lambda _: usage._replace(total=10 * GIB, free=0))
        assert lifecycle.capacity(tmp_path) == (10 * GIB, 0, 256 * 1024**2)
    assert lifecycle.capacity(tmp_path) == EXPECTED
    monkeypatch.setattr(lifecycle, "capacity", lambda _: (20 * GIB, 0, GIB))
    assert line_originals.limit_bytes(dict(project_dir=tmp_path), line_originals.settings({})) == GIB


def test_startup_file_in_a_separate_process(tmp_path):
    start = Path(__file__).resolve().parent / "steady_disk"
    env = dict(os.environ, PYTHONPATH=str(start))
    subprocess.run([sys.executable, "-c", f"import shutil; assert shutil.disk_usage('.') == {tuple(x * GIB for x in (1000, 400, 600))}"],
                   cwd=tmp_path, env=env, check=True, timeout=30)
