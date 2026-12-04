from modu_line import Client


def test_unreachable_and_bad_name(tmp_path):
    client = Client("http://127.0.0.1:1/infer", "test", timeout=.2)
    for result in [client.inspect_bytes(b"a"), client.inspect_file(tmp_path / "missing"),
                   client.inspect_bytes(b"a", "bad\rname")]:
        assert result.verdict == "재검" and result.decision_id is None


def test_lost_reply_reuses_same_key_and_checks_evidence(tmp_path):
    import hashlib
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import json
    import os
    import subprocess
    from threading import Thread

    data = b"unique camera bytes"
    decision = {"verdict":"불합격", "decisionId":"ab"*16, "reasons":["NG"], "regions":[{"x":4}],
                "photoHash":hashlib.sha256(data).hexdigest()}
    class Endpoint(BaseHTTPRequestHandler):
        def do_POST(self):
            key = self.headers["Idempotency-Key"]
            seen.append(key)
            assert self.headers["Authorization"] == "Bearer token"
            assert data in self.rfile.read(int(self.headers["Content-Length"]))
            if len(seen) == 1:
                self.close_connection = True
                return
            body = json.dumps(decision).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
    seen = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), Endpoint)
    thread = Thread(target=server.serve_forever)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/infer"
        client = Client(url, "token")
        image = tmp_path / "카메라.jpg"
        image.write_bytes(data)
        result = client.inspect_file(image)
        assert result.verdict == "불합격" and result.decision_id == decision["decisionId"]
        assert result.regions == decision["regions"] and result.reasons == decision["reasons"]
        assert len(seen) == 2 and seen[0] == seen[1]
        if executable := os.getenv("MODU_CPP_EXAMPLE"):
            seen.clear()
            output = subprocess.run([executable, url, str(image), "example-id"],
                                    env={**os.environ, "MODU_LINE_KEY":"token"}, capture_output=True, check=True)
            assert json.loads(output.stdout) == decision and seen == ["example-id"] * 2
        decision.update(verdict="합격", photoHash="00"*32)
        assert client.inspect_bytes(data).verdict == "재검"
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
