"""A server with both locks of backend/release_gate.py open, for the browser tests of what this release ships closed.

TEST CODE. It is left out of every delivery (.gitattributes, export-ignore) and backend/tests/test_opened_server.py
looks for it in a built archive.

    python -m web.e2e-line.serve_opened                 serve; the description below arrives on standard input
    python -m web.e2e-line.serve_opened MODULE DIR ...  run one module of web/e2e-http that writes test data

It takes no address, no data folder and no other server argument. It makes a data folder of its own under the temporary
folder, prints ``MV_OPENED_DIR=<folder>``, reads one line of JSON, serves on 127.0.0.1 and removes the folder at the end.

    {"env": {...}}                                                    the project server (web/e2e-http)
    {"env": {...}, "team": {"dist", "port", "cert", "key"}}           the team server (web/e2e-team)
    {"env": {...}, "team": {..., "provider": true}}                   the same with the fake assistant (web/e2e-assistant)

A module that writes test data runs in a process of its own and only for a folder that a running server of this file
made.
"""
import json
import os
import re
import runpy
import shutil
import signal
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
MARK = ".opened-for-tests"
FOLDERS = {"VISION_AI_STUDIO_USER_DATA_DIR": "data", "MODU_FLOW_TEMPLATE_DIR": "flow",
           "MODU_SPLIT_MANIFEST_DIR": "splits", "MODU_THUMBNAIL_CACHE_DIR": "thumb"}


def open_both():
    from backend import release_gate

    release_gate.LINE = release_gate.AUTOMATIC_PASS = True


def stop(signum, frame):
    raise SystemExit(128 + signum)


def serve():
    signal.signal(signal.SIGTERM, stop)
    root = Path(tempfile.mkdtemp(prefix="mv-opened-")).resolve()
    try:
        (root / MARK).touch()
        (root / "projects").mkdir()
        print(f"MV_OPENED_DIR={root}", flush=True)
        asked = json.loads(sys.stdin.readline())
        os.environ.update(asked.get("env", {}))
        sys.path[1:1] = [p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p and p not in sys.path]
        os.environ.pop("VISION_RESOURCE_LEASE_DB", None)
        os.environ.update({name: str(root / folder) for name, folder in FOLDERS.items()}, MV_RECEIVER_DIR=str(root))
        team = asked.get("team")
        open_both()
        if team:
            (root / "team/projects").mkdir(parents=True)
            port = str(int(team["port"]))
            sys.argv = ["serve.py", "--data", str(root / "team"), "--dist", team["dist"], "--port", port,
                        "--origin", "https://localhost:" + port, "--cert", team["cert"], "--key", team["key"],
                        *([] if team.get("provider") else ["--no-provider"])]
            if os.environ.get("MV_NOTICE_DIR"):   # the same server with a notice receiver on this computer
                runpy.run_module("web.e2e-team.notice_receiver", run_name="__main__")
            else:
                runpy.run_path(str(REPO / "web/e2e-assistant/serve.py"), run_name="__main__")
        else:
            sys.argv = ["receiver_backend", "--project-dir", str(root / "projects"), "--device", "cpu", "--port", "0"]
            runpy.run_module("web.e2e-http.receiver_backend", run_name="__main__")
    finally:
        shutil.rmtree(root, ignore_errors=True)


def write_data(module, projects, *args):
    if not re.fullmatch(r"\w+_fixture", module):
        raise SystemExit("not a module that writes test data: " + module)
    if not (Path(projects).resolve().parent / MARK).is_file():
        raise SystemExit("not a folder of an opened test server")
    open_both()
    sys.argv = [module, projects, *args]
    runpy.run_module("web.e2e-http." + module, run_name="__main__")


if __name__ == "__main__":
    write_data(*sys.argv[1:]) if len(sys.argv) > 2 else serve() if len(sys.argv) == 1 else sys.exit(__doc__)
