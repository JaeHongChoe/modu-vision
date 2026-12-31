"""The shipped team server with a notice receiver on the same machine (test code only).

    MV_NOTICE_DIR=DIR python -m web.e2e-team.notice_receiver <arguments of web/e2e-assistant/serve.py>

The product refuses a receiver on its own machine. This start lets one address pass, as
web/e2e-http/receiver_backend.py does for the other browser tests, and changes nothing else. DIR/url holds the
address, DIR/received.jsonl every notice that arrived, one line each. While a file DIR/refuse exists the receiver
answers 503: it has the notice and does not confirm it.
"""
import importlib
import os
import runpy
import ssl
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class Receiver(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        with self.server.lock, (self.server.out / "received.jsonl").open("ab") as kept:
            kept.write(body.replace(b"\n", b" ") + b"\n")
        self.send_response(503 if (self.server.out / "refuse").exists() else 204)
        self.end_headers()

    def log_message(self, *args):
        pass


def main():
    from backend import webhook_transport

    shared = importlib.import_module("web.e2e-http.receiver_backend")
    arguments = sys.argv[1:]
    cert, key = (arguments[arguments.index(name) + 1] for name in ("--cert", "--key"))
    out = Path(os.environ["MV_NOTICE_DIR"])
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(cert, key)
    with ThreadingHTTPServer(("127.0.0.1", 0), Receiver) as receiver:
        receiver.out, receiver.lock = out, threading.Lock()
        receiver.socket = tls.wrap_socket(receiver.socket, server_side=True)
        url = f"https://localhost:{receiver.server_port}/notices"
        os.environ.update(MV_FIXTURE_RECEIVER=url, SSL_CERT_FILE=cert)
        shared.allow_receiver(url)
        webhook_transport._DELIVERY_HELPER = [sys.executable, "-m", "web.e2e-http.receiver_backend", "--deliver"]
        threading.Thread(target=receiver.serve_forever, daemon=True).start()
        (out / "url").write_text(url)
        serve = Path(__file__).resolve().parents[1] / "e2e-assistant/serve.py"
        sys.argv = [str(serve), *arguments]
        try:
            runpy.run_path(str(serve), run_name="__main__")
        finally:
            receiver.shutdown()


if __name__ == "__main__":
    main()
