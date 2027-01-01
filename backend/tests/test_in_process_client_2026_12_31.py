"""The upgrade asks the installed release in its own process, and its terminal shows no warning for developers (life of 2026-12-31)."""
from pathlib import Path
import subprocess
import sys

from fastapi import BackgroundTasks, FastAPI, UploadFile
import pytest

from backend.upgrade_comparison import in_process

ROOT = Path(__file__).resolve().parents[2]


def test_it_asks_like_the_test_client_did():
    app, done = FastAPI(), []

    @app.post("/photo")
    def photo(file: UploadFile, tasks: BackgroundTasks):
        tasks.add_task(done.append, file.filename)
        return dict(name=file.filename, size=len(file.file.read()))

    @app.get("/broken")
    def broken():
        raise RuntimeError("broken")

    client = in_process(app)
    reply = client.request("POST", "/photo", files={"file": ("part.png", b"1234")})
    assert reply.is_success and reply.json() == dict(name="part.png", size=4) and done == ["part.png"]
    assert client.request("GET", "/broken").status_code == 500 and client.request("GET", "/nowhere").status_code == 404
    with pytest.raises(RuntimeError):
        in_process(app, raises=True).request("GET", "/broken")


def test_no_tool_of_the_upgrade_loads_the_test_client():
    named = [path.name for path in (ROOT / "backend").glob("*.py") if "testclient" in path.read_text(encoding="utf-8")]
    assert not named and "testclient" not in (ROOT / "deploy/upgrade").read_text(encoding="utf-8")


def test_the_warning_is_not_printed():
    code = ("import sys\nfrom fastapi import FastAPI\nfrom backend.upgrade_comparison import in_process\n"
            "assert in_process(FastAPI()).request('GET', '/x').status_code == 404\nassert 'starlette.testclient' not in sys.modules")
    done = subprocess.run([sys.executable, "-W", "always", "-c", code], cwd=ROOT, capture_output=True, text=True)
    assert done.returncode == 0 and "StarletteDeprecationWarning" not in done.stderr, done.stderr
