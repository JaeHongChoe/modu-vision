"""Start the browser fixture's backend and a temporary HTTPS notification receiver."""
import json
import os
from pathlib import Path
import ssl
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_address
from urllib.parse import urlsplit

from backend import webhook_transport


class Receiver(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.send_response(204 if self.path == "/quality" and body.get("type") == "test" else 400)
        self.end_headers()

    def log_message(self, *args):
        pass


def plan_every_candidate():
    """Automatic training plans no candidate that would start from nothing beside one that has its file, and this
    server has no file of the EfficientNet model. A case that needs several candidates names its project so."""
    from backend.api.v2 import automatic_training, routes

    # These two projects only query the time of a two-model comparison. The fixture records that plan even
    # on a server without either file. Other projects, including the training journeys, keep their actual default.
    facts = routes._scratch_facts
    routes._scratch_facts = lambda request, project, *args, **kwargs: (
        None if project["name"].endswith("(후보 시간)") else facts(request, project, *args, **kwargs))
    ask = automatic_training.from_nothing
    automatic_training.from_nothing = lambda request, project, state, plan=None: (
        not (plan and project["name"].endswith("(여러 후보)")) and ask(request, project, state, plan))


def keep_unlearned_detectors():
    """A detector trained from nothing learns nothing in the time a test has. global-setup.ts leaves the check of the
    finished training out for detection; this leaves out the same check where candidates are compared. Whether there are
    several depends on the split, which follows the random ids of the photos. Only the score of a detector says whether
    its places suffice."""
    from backend.api.v2 import search_jobs

    ask = search_jobs.learned_nothing
    search_jobs.learned_nothing = lambda metrics: "sufficientLocalization" not in metrics and ask(metrics)


def allow_receiver(url):
    original = webhook_transport.destination
    webhook_transport.destination = lambda target: (
        (urlsplit(target), ip_address("127.0.0.1")) if target == url else original(target)
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["--deliver"]:
        allow_receiver(os.environ["MV_FIXTURE_RECEIVER"])
        webhook_transport._deliver_from_stdin()
    else:
        from backend.tests.steady_disk.sitecustomize import install

        install()
        from backend import main as server
        from backend.team_server import AccountStore, SessionPolicy, TeamAccess

        def with_registry_session(core):
            # The fixture proxy supplies a real cookie and CSRF token only for the admin routes.
            accounts = AccountStore(Path(core.state.project_dir).parent / "accounts/accounts.sqlite")
            team = TeamAccess(core, core, accounts, "https://localhost", SessionPolicy.from_environment())

            async def listener(scope, receive, send):
                if scope.get("path", "").startswith("/api/v2/server/inspection-folders"):
                    return await team({**scope, "scheme": "https"}, receive, send)
                return await core(scope, receive, send)
            return listener

        server.served_app = with_registry_session
        from .evaluation_fixture import allow_saved_model

        allow_saved_model()
        plan_every_candidate()
        keep_unlearned_detectors()
        root = Path(os.environ["MV_RECEIVER_DIR"])
        cert, key = root / "receiver.crt", root / "receiver.key"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                        "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost",
                        "-out", str(cert), "-keyout", str(key)], check=True, stderr=subprocess.DEVNULL)
        with ThreadingHTTPServer(("127.0.0.1", 0), Receiver) as receiver:
            tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            tls.load_cert_chain(cert, key)
            receiver.socket = tls.wrap_socket(receiver.socket, server_side=True)
            url = f"https://localhost:{receiver.server_port}/quality"
            (root / "receiver-url").write_text(url)
            os.environ.update(MV_FIXTURE_RECEIVER=url, SSL_CERT_FILE=str(cert))
            allow_receiver(url)
            webhook_transport._DELIVERY_HELPER = [sys.executable, "-m", "web.e2e-http.receiver_backend", "--deliver"]
            threading.Thread(target=receiver.serve_forever, daemon=True).start()
            # 메일 알림: 같은 인증서로 STARTTLS를 받는 시험용 SMTP 수신기. 받은 메일은 root/mail에 남는다.
            from backend.tests.mail_listener import MailListener

            (root / "mail").mkdir(exist_ok=True)
            with MailListener(out=root / "mail", cert=cert, key=key) as relay:
                os.environ.update(MODU_SMTP_HOST="localhost", MODU_SMTP_PORT=str(relay.port),
                                  MODU_SMTP_SECURITY="starttls", MODU_SMTP_CA_FILE=str(cert),
                                  MODU_SMTP_FROM="@".join(["vision-alerts", "plant.test"]))
                try:
                    server.main()
                finally:
                    receiver.shutdown()
