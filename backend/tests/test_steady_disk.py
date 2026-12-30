"""The capacity rules see one disk, including when a test launches a separate interpreter."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from backend import disk_space
from backend.api.v2 import drift_watch, lifecycle, line_originals
from backend.tests.test_api_v2 import png
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401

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
    expected = tuple(x * GIB for x in (1000, 400, 600))
    code = f"import shutil; assert shutil.disk_usage('.') == {expected}"
    subprocess.run([sys.executable, "-c", code], cwd=tmp_path, env=env, check=True, timeout=30)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("spare, reason", [(-1, "disk_low"), (len(png(dot=0)) - 1, "disk_low"), (len(png(dot=0)), None)])
def test_the_fifth_protects_space_without_changing_a_replay(request, monkeypatch, reviewers, spare, reason):  # noqa: F811
    api, _, base, _ = reviewers
    usage = shutil.disk_usage(".")
    free = usage.total // 5 + spare
    monkeypatch.setattr(shutil, "disk_usage", lambda path: usage._replace(free=free, used=usage.total - free))
    # Keep an empty service round from superseding the fixture's confirmation of the new key.
    monkeypatch.setattr(drift_watch, "tick", lambda *args, **kwargs: None)
    # Create the record only after setting the disk. Ask again once the writer has finished.
    _, send = request.getfixturevalue("line")
    assert line_originals.drain()
    answer = send().raise_for_status().json()
    assert (answer["verdict"], answer["reasons"]) == ("합격", ["OK"])
    original = api.get(f"{base}/line-originals/{answer['decisionId']}").raise_for_status().json()
    assert original["reason"] == reason
    assert original["state"] == ("not_kept" if reason else "kept")
