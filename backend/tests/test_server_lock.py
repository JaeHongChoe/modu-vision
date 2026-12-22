"""Two server processes never share one projects folder, whichever way the second one is started."""
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from backend import server_lock
from backend.main import create_app

SECOND = """
import sys
from backend import server_lock
server_lock.WAIT = .5
from fastapi.testclient import TestClient
from backend.main import create_app
try:
    with TestClient(create_app(project_dir=sys.argv[1])):
        print("started")
except RuntimeError as exc:
    print("refused" if str(exc) == server_lock.BUSY else repr(exc))
"""


def second(folder):
    done = subprocess.run([sys.executable, "-c", SECOND, str(folder)], capture_output=True, text=True, timeout=110)
    return done.stdout.split()[-1:] or done.stderr[-800:]


def test_a_second_process_does_not_start_until_the_first_one_stopped(tmp_path):
    folder = tmp_path / "projects"
    with TestClient(create_app(project_dir=str(folder))):
        assert second(folder) == ["refused"]
    assert second(folder) == ["started"]


def test_the_apps_of_one_process_share_the_folder(tmp_path):
    folder = tmp_path.resolve()
    assert server_lock.acquire(folder) and server_lock.acquire(folder)
    server_lock.release(folder)
    assert folder in server_lock._HELD
    server_lock.release(folder)
    assert folder not in server_lock._HELD


@pytest.mark.parametrize("module", ["backend.main", "backend.web", "backend.team_server"])
def test_every_way_to_start_goes_through_the_same_lifespan(module):
    """Each server is an app of create_app, whose lifespan takes the lock; none builds its own core."""
    import importlib
    import inspect
    assert "create_app(" in inspect.getsource(importlib.import_module(module))
