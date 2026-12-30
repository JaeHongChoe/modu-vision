"""The start of a server with both locks open, for the browser tests of what this release ships closed
(web/e2e-line/serve_opened.py): it serves only a folder of its own, on this computer only, and no delivery carries it.
"""
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

REPO = Path(__file__).resolve().parents[2]
START = [sys.executable, "-m", "web.e2e-line.serve_opened"]


def run(*args, **options):
    return subprocess.run([*START, *args], cwd=REPO, capture_output=True, text=True, timeout=120, **options)


def test_a_delivery_made_of_the_commit_does_not_carry_it(tmp_path):
    """deploy/offline/build unpacks ``git archive`` of the commit. The rest of web/ is in it."""
    source, git = tmp_path / "source", ["git", "-c", "user.name=t", "-c", "user.email=t@localhost"]
    for name in (".gitattributes", "web/e2e-line/serve_opened.py", "web/e2e-http/opened.ts", "deploy/RELEASE",
                 "backend/tests/steady_disk/sitecustomize.py"):
        (source / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO / name, source / name)
    for command in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "one"], ["archive", "-o", str(tmp_path / "a.tar"), "HEAD"]):
        subprocess.run([*git, *command], cwd=source, check=True)
    with tarfile.open(tmp_path / "a.tar") as delivered:
        names = delivered.getnames()
    assert "web/e2e-http/opened.ts" in names and "deploy/RELEASE" in names
    assert not [name for name in names if "e2e-line" in name or "steady_disk" in name]
    assert 'archive "$commit"' in (REPO / "deploy/offline/build").read_text(encoding="utf-8")


def test_nothing_else_of_the_repository_opens_the_locks_outside_a_test_of_python():
    found = subprocess.run(["grep", "-rlE", r"release_gate\.(LINE|AUTOMATIC_PASS)\s*=", "--include=*.py", "--include=*.sh",
                            "backend", "web/e2e-line", "web/e2e-http", "web/e2e-assistant", "web/scripts", "scripts", "deploy",
                            "integrations"], cwd=REPO, capture_output=True, text=True).stdout.split()
    assert [name for name in found if not name.startswith("backend/tests/")] == ["web/e2e-line/serve_opened.py"]


def test_it_takes_no_server_argument_and_writes_only_into_a_folder_it_made(tmp_path):
    assert run("--port").returncode != 0
    for module, words in (("receiver_backend", "not a module that writes test data"),
                          ("line_review_fixture", "not a folder of an opened test server")):
        (tmp_path / "projects").mkdir(exist_ok=True)
        refused = run(module, str(tmp_path / "projects"), "p", "1")
        assert refused.returncode != 0 and words in refused.stderr
    assert list((tmp_path / "projects").iterdir()) == []


@pytest.mark.skipif(sys.platform != "linux" or not shutil.which("openssl"), reason="starts a real server")
def test_it_serves_a_folder_of_its_own_on_this_computer_and_removes_it(tmp_path):
    elsewhere = tmp_path / "a folder somebody names"
    elsewhere.mkdir()
    log = tmp_path / "log"
    with log.open("w") as out:
        server = subprocess.Popen(START, cwd=REPO, stdin=subprocess.PIPE, stdout=out, stderr=out, text=True,
                                  env={**os.environ, "PYTHONUNBUFFERED": "1", "TMPDIR": str(tmp_path),
                                       "VISION_AI_STUDIO_USER_DATA_DIR": str(elsewhere)})
    try:
        server.stdin.write(json.dumps(dict(env=dict(VISION_AI_STUDIO_API_TOKEN="t" * 64, CUDA_VISIBLE_DEVICES="",
                                                    MV_RECEIVER_DIR=str(elsewhere),
                                                    VISION_AI_STUDIO_USER_DATA_DIR=str(elsewhere)))) + "\n")
        server.stdin.close()
        end = time.monotonic() + 120
        while not (port := re.search(r"VISION_AI_STUDIO_PORT=(\d+)", log.read_text())):
            assert server.poll() is None and time.monotonic() < end, log.read_text()[-3000:]
            time.sleep(.2)
        own = Path(re.search(r"MV_OPENED_DIR=(.+)", log.read_text()).group(1))
        assert own.is_dir() and own.parent == tmp_path.resolve() and list(elsewhere.iterdir()) == []

        def status(path):
            for _ in range(100):
                try:
                    with urlopen(Request(f"http://127.0.0.1:{port.group(1)}{path}", headers={"X-Vision-Token": "t" * 64})) as answer:
                        return answer.status, answer.read()
                except HTTPError as error:
                    return error.code, error.read()
                except OSError:
                    time.sleep(.2)
            raise AssertionError(log.read_text()[-3000:])

        code, body = status("/api/v2/projects/none/line-originals")
        assert code == 404 and b"line_not_offered" not in body
        listening = subprocess.run(["ss", "-ltnH", f"sport = :{port.group(1)}"], capture_output=True, text=True).stdout
        assert not listening or "127.0.0.1:" in listening and "0.0.0.0" not in listening.split()[3]
    finally:
        server.send_signal(signal.SIGTERM)
        try:
            server.wait(30)
        except subprocess.TimeoutExpired:
            server.kill()
            raise
    assert not own.exists() and list(elsewhere.iterdir()) == []
