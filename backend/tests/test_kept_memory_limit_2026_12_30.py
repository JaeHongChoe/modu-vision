"""The limit on the memory that malloc keeps for each thread (R696) holds for the server and not for the jobs it starts.

``deploy/run`` is started for real; only the serving is replaced by one that starts a process as the product does."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
SERVER = '''
import json, os, sys, threading
from pathlib import Path
sys.path.insert(0, {root!r})
from backend import team_server
from backend.api.v2 import ocr_learning
from backend.engine import getitune_adapter

SAY = "import json, os, sys; json.dump(dict(os.environ), open(sys.argv[1], 'w', encoding='utf-8'))"

def serve(parser, args, data):
    folder = Path({out!r})
    first = dict(item.split("=", 1) for item in Path("/proc/self/environ").read_text(encoding="utf-8").split("\\0") if "=" in item)
    (folder / "server").write_text(json.dumps(first), encoding="utf-8")
    ocr_learning.run_worker([sys.executable, "-c", SAY, str(folder / "job")], threading.Event())
    # The second interpreter is started by the training, which has the environment of a job.
    getitune_adapter._run_engine([sys.executable, "-c", SAY, str(folder / "engine")], os.environ.copy(), None,
                                 threading.Event(), dict(), None)

team_server.serve = serve
sys.argv = ["team_server", *sys.argv[1:]]
team_server.main()
'''


def started(tmp_path, **chosen):
    """The environments that malloc and the program found: of the server and of the processes it started."""
    checkout, out = tmp_path / "checkout", tmp_path / "out"
    python = checkout / ".team-backend/bin/python"
    for folder in (checkout / "deploy", python.parent, out, tmp_path / "data"):
        folder.mkdir(parents=True)
    (tmp_path / "data/accounts").mkdir()
    from backend.tests.prepared_installation import prepare
    prepare(tmp_path / "data")
    for script in ("run", "require-data", "prepared.py"):
        shutil.copy2(ROOT / "deploy" / script, checkout / "deploy")
    (tmp_path / "server.py").write_text(SERVER.format(root=str(ROOT), out=str(out)), encoding="utf-8")
    python.write_text(f'#!/bin/sh\n[ "$2" = backend.team_server ] || exit 1\nshift 2\nexec "{sys.executable}" "{tmp_path}/server.py" "$@"\n',
                      encoding="utf-8")
    python.chmod(0o755)
    env = {name: value for name, value in os.environ.items() if not name.startswith(("MALLOC_", "MODU_"))}
    done = subprocess.run(["bash", str(checkout / "deploy/run"), "--behind-proxy"], capture_output=True, encoding="utf-8",
                          errors="replace", timeout=120, stdin=subprocess.DEVNULL,
                          env={**env, "MV_DATA": str(tmp_path / "data"), "HOME": str(tmp_path), **chosen})
    assert done.returncode == 0, done.stderr
    return {name: json.loads((out / name).read_text(encoding="utf-8")) for name in ("server", "job", "engine")}


@pytest.mark.skipif(sys.platform != "linux", reason="reads the environment a process was started with from /proc")
@pytest.mark.parametrize("chosen", [{}, {"MALLOC_ARENA_MAX": ""}], ids=["nothing set", "empty, as Compose passes it"])
def test_the_server_has_the_limit_and_its_jobs_do_not(tmp_path, chosen):
    found = started(tmp_path, **chosen)
    assert found["server"]["MALLOC_ARENA_MAX"] == "2"
    for job in ("job", "engine"):
        assert found[job]["MV_DATA"] and not {"MALLOC_ARENA_MAX", "MODU_MALLOC_ARENA_DEFAULT"} & found[job].keys(), job


@pytest.mark.skipif(sys.platform != "linux", reason="reads the environment a process was started with from /proc")
@pytest.mark.parametrize("value", ["2", "8"])
def test_a_value_of_the_customer_holds_everywhere(tmp_path, value):
    found = started(tmp_path, MALLOC_ARENA_MAX=value)
    assert {name: env.get("MALLOC_ARENA_MAX") for name, env in found.items()} == dict(server=value, job=value, engine=value)


def test_every_way_to_install_starts_the_server_with_the_command_that_sets_it():
    def text(name):
        return (ROOT / name).read_text(encoding="utf-8")
    assert "ExecStart=%h/modu-vision/deploy/run " in text("deploy/modu-team.service")
    assert text("deploy/offline/start").rstrip().endswith('exec deploy/run "$@"')
    assert 'ENTRYPOINT ["deploy/offline/start"]' in text("deploy/offline/Dockerfile")
    assert 'MALLOC_ARENA_MAX: "${MALLOC_ARENA_MAX:-}"' in text("deploy/offline/compose.yaml")
    # One place: a value in the unit would look like one the customer chose.
    assert "MALLOC_ARENA_MAX" not in text("deploy/modu-team.service") + text("deploy/offline/start")
