"""Third security review, branch rc-line-1: photos put aside whose file name is not plain ASCII.

Run in a copy of the branch; without its code the file is skipped. The test states the safe behaviour last.
``protocols`` (PLC libraries) is replaced by a stand-in: nothing here talks to a PLC. The server is a listener of
this process on the same machine."""
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import re
import sys
import threading
import time
import types

import pytest

ROOT = Path(__file__).resolve().parents[2] / "integrations"
if not (ROOT / "gateway" / "handshake.py").is_file():
    pytest.skip("only on the reviewed branch", allow_module_level=True)
# What the server takes as a request key (``backend/api/v2/line_inference.py``: 422 ``invalid_key`` without a part number).
REQUEST_KEY = re.compile(r"[A-Za-z0-9._:-]{1,128}")


@pytest.fixture
def gateway(monkeypatch):
    for folder in ("tests", "collector", "gateway", "python"):
        monkeypatch.syspath_prepend(str(ROOT / folder))
    monkeypatch.setitem(sys.modules, "protocols", types.SimpleNamespace(INITIAL=[0, 0, 3, 0, 1] + [0] * 13, transport=None))
    monkeypatch.delitem(sys.modules, "gateway", raising=False)
    import gateway
    monkeypatch.setattr(gateway.Unattributed, "LOOK", .01)
    monkeypatch.setattr(gateway.Unattributed, "RETRY", .05)
    yield gateway
    sys.modules.pop("gateway", None)


@pytest.fixture
def requests():
    keys = []

    class Server(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            keys.append(self.headers["Idempotency-Key"])
            self.send_response(422)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/api/v2/projects/0123abcd/models/operating/infer", keys
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize("name", ["part{trigger}.jpg", "상부{trigger}.jpg", "cam {trigger}.jpg", "상부 카메라 {trigger}.jpg",
                                  "a" * 150 + "{trigger}.jpg"])
def test_a_photo_put_aside_reaches_the_server_whatever_its_name(gateway, requests, tmp_path, name):
    """The photo of a part that was left when the gateway stopped: nobody else will ever inspect it."""
    from modu_line import Client

    url, keys = requests
    (tmp_path / name.replace("{trigger}", "12")).write_bytes(b"\xff\xd8photo\xff\xd9")
    inspector = gateway.Inspector(Client(url, "fixture", retries=0), gateway.TemplateFrames(str(tmp_path / name), 5))
    inspector.startup()
    try:
        until = time.monotonic() + 3
        while not keys and time.monotonic() < until:
            time.sleep(.01)
    finally:
        inspector.apart.stop.set()
    assert len(list((tmp_path / "unattributed").iterdir())) == 1
    assert keys and REQUEST_KEY.fullmatch(keys[0]), keys[:1]
