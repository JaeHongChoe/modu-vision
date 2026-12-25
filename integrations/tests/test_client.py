from modu_line import Client
from proven_gateway import proven  # noqa: F401 (stand-in for capture evidence)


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
        image = tmp_path / "검사 카메라.jpg"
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


def test_a_pass_is_returned_only_for_the_part_the_server_names(tmp_path):
    """The answer names the part the server stored for the request key. A pass is used only when that is
    the part that was sent; a reject or a review is used as it is."""
    import hashlib
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import json
    from threading import Thread
    from urllib.parse import parse_qs, urlsplit

    data = b"camera bytes"
    answers, sent = [], []

    class Endpoint(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            sent.append(parse_qs(urlsplit(self.path).query).get("partId", [None])[0])
            body = json.dumps(dict(dict(decisionId="ab" * 16, reasons=["OK"], regions=[],
                                        modelId="m", policyVersion="rule",
                                        photoHash=hashlib.sha256(data).hexdigest()), **answers.pop(0))).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Endpoint)
    thread = Thread(target=server.serve_forever)
    thread.start()
    try:
        client = Client(f"http://127.0.0.1:{server.server_port}/infer?timeoutSeconds=5", "token", retries=0)

        def ask(part, **answer):
            answers.append(answer)
            return client.inspect_bytes(data, request_id="key-1", part_id=part)

        part = "부품 7"
        passed = ask(part, verdict="합격", partId=part)
        assert (passed.verdict, passed.part_id, passed.decision_id) == ("합격", part, "ab" * 16)
        # The same key again after a person rejected the part, after that reject was taken back, and after
        # a pass by hand: the record's current decision, for the same part.
        assert ask(part, verdict="불합격", partId=part, reasons=["operator_decision"]).verdict == "불합격"
        assert ask(part, verdict="재검", partId=part, reasons=["REVIEW"]).verdict == "재검"
        assert ask(part, verdict="합격", partId=part, reasons=["operator_decision"]).verdict == "합격"
        # No part is named, or another one: a pass is not used. The decision is still named for the record.
        for answer in [dict(), dict(partId=None), dict(partId="부품 8"), dict(partId=part + " "), dict(partId=[part]),
                       dict(partId=7)]:
            unverified = ask(part, verdict="합격", **answer)
            assert unverified.verdict == "재검" and unverified.reasons == ["part_unverified"]
            assert unverified.decision_id == "ab" * 16 and unverified.part_id is None
        # A pass without its model or its criterion: nobody could say later what passed the part.
        for answer in (dict(modelId=None), dict(modelId=""), dict(policyVersion=None), dict(policyVersion=3)):
            incomplete = ask(part, verdict="합격", partId=part, **answer)
            assert (incomplete.verdict, incomplete.reasons) == ("재검", ["answer_incomplete"])
            assert (incomplete.decision_id, incomplete.stored) == ("ab" * 16, "합격")
            assert ask(part, verdict="불합격", partId=part, **answer).verdict == "불합격"
        # A reject or a review is acted on all the same.
        assert ask(part, verdict="불합격").verdict == "불합격"
        assert ask(part, verdict="불합격", partId="부품 8").verdict == "불합격"
        assert ask(part, verdict="재검", partId=None).verdict == "재검"
        # Nothing was sent: the answer names no part, and a pass that names one is for something else.
        assert ask(None, verdict="합격").verdict == "합격"
        assert ask(None, verdict="합격", partId=None).part_id is None
        assert ask(None, verdict="합격", partId=part).verdict == "재검"
        assert ask(None, verdict="불합격", partId=part).verdict == "불합격"
        assert sent == [part] * 21 + [None] * 4 and not answers
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


def test_the_gateway_writes_a_pass_only_for_the_part_the_answer_names(tmp_path, proven):  # noqa: F811
    import time

    import pytest

    from gateway import Inspector, Part, TemplateFrames
    from modu_line import Decision

    answer = []

    class ClientStub:
        def inspect_bytes(self, data, name, request_id=None, part_id=None, **_):
            assert part_id == "41"
            return answer[0]

    inspector = Inspector(ClientStub(), TemplateFrames(str(tmp_path / "{trigger}.jpg"), 2))

    def inspect():
        part = Part(41, "token-41", time.monotonic() + 2)
        inspector.arm(part)
        time.sleep(.02)
        (tmp_path / "41.jpg").write_bytes(b"frame")  # each trigger needs a new photo, saved after it
        try:
            return inspector(part)
        finally:
            inspector.close(part)

    answer[:] = [Decision("합격", ["OK"], [], "ab" * 16, "41")]
    assert inspect().verdict == "합격"
    for unverified in [Decision("합격", ["OK"], [], "ab" * 16), Decision("합격", ["OK"], [], "ab" * 16, "42")]:
        answer[:] = [unverified]
        with pytest.raises(ValueError):  # written as a recheck with error 4
            inspect()
    for verdict in ("불합격", "재검"):
        answer[:] = [Decision(verdict, ["NG"], [], "ab" * 16)]
        assert inspect().verdict == verdict
