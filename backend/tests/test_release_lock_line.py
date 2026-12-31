"""The lock of the line (docs/rebuild/design-release-locks-2026-12-23.md, section 1): T2 to T5. The values of this
release stand; a test that prepares what an earlier version left behind opens the line for that step only."""
from __future__ import annotations

import ast
import asyncio
import hashlib
import json
from pathlib import Path
import re

import pytest

from backend import line_timing, release_gate
from backend.api.v2 import decision_records, line_keys
from backend.tests import line_reach
from backend.tests.test_team_server import ORIGIN, login, team  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]
REFUSAL = {"code": "line_not_offered", "message": release_gate.LINE_MESSAGE, "detail": release_gate.LINE_MESSAGE}
# The keys of an earlier version stay visible and can be revoked.
STAYS_OPEN = {("GET", "list_inference_keys"), ("DELETE", "revoke_inference_key")}
# Handlers that also do other work, by name, and what of the line they touch. No folder with line records opens
# (``test_release_lock_records.py``), so what they read of one is empty.
SHARED = {
    "operations_status": "the state of folders, disk and models; its line cards are empty (T5)",
    "review_queue": "the photos that wait for a person; its rows of line records are a query over an empty table",
    "review_action": "a person's answer about a photo of an inspection; the queue holds no line record",
    "label_check": "the second label of a photo; it reads the queue above",
    "submit_label_check": "the second label of a photo; it reads the queue above",
    "send_candidate": "a decided photo of an inspection goes to the training photos; a line record is not found",
    "freeze_holdout": "decided photos of inspections become test photos; a line record is not found",
}


@pytest.fixture(autouse=True)
def as_shipped(monkeypatch):
    monkeypatch.setattr(release_gate, "LINE", False)


def earlier(monkeypatch, act):
    """What an earlier version did, whose line was open."""
    with monkeypatch.context() as values:
        values.setattr(release_gate, "LINE", True)
        return act()


def refused(answer):
    return (answer.status_code, answer.json()) == (403, REFUSAL)


def filled(path):
    return re.sub(r"\{[^}]+\}", "12345678", path)


# ---------------------------------------------------------------- T2: every address

def unlisted(routes):
    """Routes that reach the line, are not closed and stand in no list; and names of a list that reach nothing."""
    wrong, met = [], set()
    for method, path, handler, reached in routes:
        if not reached or method == "HEAD":
            continue
        name = handler.__name__
        where = [line_keys.refused(method, filled(path)), (method, name) in STAYS_OPEN, name in SHARED]
        met.add(name)
        if where.count(True) != 1:
            wrong.append((method, path, name, reached))
    return wrong, set(SHARED) - met


def test_every_registered_route_that_reaches_the_line_is_closed_or_named(team):
    app, client = team
    routes = list(line_reach.registered(app, app.state.core))
    assert unlisted(routes) == ([], set())
    closed = {(method, path) for method, path, *_ in routes if line_keys.refused(method, filled(path))}
    assert {path.rpartition("}/")[2] for _, path in closed} >= {
        "infer", "line-commissioning", "line-answers/not-delivered", "confirmation", "settlement", "photo", "resume",
        "field/line-photos", "line-response", "line-originals", "line-originals/settings"}, sorted(closed)
    for method, path in sorted(closed):
        assert refused(client.request(method, filled(path))), (method, path)


def test_the_two_functions_that_are_read_here_and_not_followed_are_still_what_was_read():
    import importlib
    import inspect
    for name in line_reach.COMMON:
        module, _, function = name.rpartition(".")
        text = inspect.getsource(getattr(importlib.import_module(module), function))
        assert "authorize" not in text and "line_keys" not in text and "line_inference" not in text, name
        assert text.count("line_key_id") == (1 if function == "_project" else 0), name


def test_a_route_that_somebody_adds_is_found_under_any_name(team):
    app, _ = team
    core = app.state.core

    @core.get("/api/v2/projects/{project_id}/planted-global")
    def planted_global(project_id: str):
        return keys_by_another_name.list_keys(None, project_id)

    @core.get("/api/v2/projects/{project_id}/planted-import")
    def planted_import(project_id: str):
        from backend.api.v2.line_inference import confirm_line as harmless
        return harmless

    @core.get("/api/v2/projects/{project_id}/planted-helper")
    def planted_helper(project_id: str):
        return helper_of_a_handler()

    @core.get("/api/v2/projects/{project_id}/planted-mark")
    def planted_mark(request):
        return getattr(request.state, "line_key_id", None)

    wrong, _ = unlisted(line_reach.registered(core))
    assert {name for *_, name, _ in wrong} == {"planted_global", "planted_import", "planted_helper", "planted_mark"}


keys_by_another_name = line_keys


def helper_of_a_handler():
    return line_timing.nearest_rank([1], .5)


FORMS = ["line-response", "line-response/", "line-answers/received-different", "line-anything/new/below",
         "line-originals/settings", "line-originals/", "field/line-photos", "field/line-photos/", "models/operating/infer",
         "models/operating/infer/", "models/a%20b/infer", "inference-keys/", "inference-keys/k/resume", "inference-keys/k/resume/"]


@pytest.mark.parametrize("method", ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
def test_every_written_form_of_an_address_gets_the_same_answer(team, method):
    _, client = team
    for project in ("12345678", "0123ABCD", "x", "a" * 40, "한글"):
        for form in FORMS:
            answer = client.request(method, f"/api/v2/projects/{project}/{form}", follow_redirects=False)
            assert answer.status_code == 403, (method, project, form, answer.status_code)
            if method != "HEAD":
                assert answer.json() == REFUSAL
            assert answer.headers["cache-control"] == "no-store"


def test_what_is_no_address_of_the_line_is_answered_as_before(team):
    _, client = team
    base = "/api/v2/projects/12345678"
    for form in ("//line-response", "/Line-Response", "/x/line-response", "/models/a/b/infer", "/models/infer", "/lines", ""):
        assert client.get(base + form).status_code == 401, form
    admin = login(client, "admin")
    for form in ("//line-response", "/Line-Response", "/models/a/b/infer"):
        assert client.get(base + form, headers=admin).status_code == 404, form
    assert client.get(base + "/inference-keys").status_code == 404    # the project; the list itself is open


def test_the_addresses_in_the_programs_of_the_line_are_closed():
    source = (ROOT / "integrations/python/modu_line/__init__.py").read_text(encoding="utf-8")
    texts = {node.value for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Constant) and isinstance(node.value, str)}
    paths = {text for text in texts if re.fullmatch(r"/line-[a-z/-]+", text)}
    assert paths == {"/line-commissioning", "/line-answers/not-delivered", "/line-answers/received-different"}
    assert all(line_keys.refused("POST", "/api/v2/projects/p" + path) for path in paths)
    # The .NET program sends to the one address it is given, which is the address of a photo.
    program = "".join(path.read_text(encoding="utf-8-sig") for path in (ROOT / "integrations/dotnet/Modu.Line").rglob("*.cs"))
    assert set(re.findall(r'"(/[^"\s]*(?:line-|infer|api/)[^"\s]*)"', program)) == set()
    assert line_keys.refused("POST", "/api/v2/projects/PROJECT/models/operating/infer")


def test_the_mark_of_a_line_request_is_written_and_a_key_is_checked_in_one_file():
    writes, asks = set(), set()
    for path in (ROOT / "backend").rglob("*.py"):
        name = path.relative_to(ROOT).as_posix()
        if "/tests/" in name or name.endswith("conftest.py"):
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Attribute) and node.attr == "line_key_id" and isinstance(node.ctx, ast.Store):
                writes.add(name)
            if (isinstance(node, ast.Call) and getattr(node.func, "id", "") == "setattr"
                    and any(getattr(argument, "value", None) == "line_key_id" for argument in node.args)):
                writes.add(name)
            if isinstance(node, ast.ImportFrom) and (node.module or "").endswith("line_keys") and any(
                    alias.name == "authorize" for alias in node.names):
                asks.add(name)
            if (isinstance(node, ast.Attribute) and node.attr == "authorize"
                    and getattr(node.value, "id", "") == "line_keys"):
                asks.add(name)
    assert writes == asks == {"backend/team_server.py"}


# ---------------------------------------------------------------- T3: one answer, and nothing is touched

def contents(folder):
    return {path.relative_to(folder).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in Path(folder).rglob("*") if path.is_file()}


@pytest.fixture
def site(team, monkeypatch, tmp_path):
    """A project as an earlier version left it: two keys, one of them revoked, and a commissioning window."""
    app, client = team
    admin = login(client, "admin")
    pid = client.post("/api/v2/projects", json={"name": "이전 라인", "task": "classification"}, headers=admin).json()["id"]
    base = f"/api/v2/projects/{pid}"

    def prepare():
        made = [client.post(base + "/inference-keys", headers=admin, json={"name": name, "monitor": True}).json()
                for name in ("검사 라인", "회수한 라인")]
        assert client.delete(f"{base}/inference-keys/{made[1]['id']}", headers=admin).status_code == 200
        opened = client.post(base + "/line-commissioning", headers={"Authorization": "Bearer " + made[0]["key"]},
                             json={"run": "0123456789abcdef", "seconds": 300})
        assert opened.status_code == 200, opened.text
        return made
    keys = earlier(monkeypatch, prepare)
    client.cookies.clear()
    return app, client, base, keys


def callers(app, client, keys):
    """Everybody who can ask, by what they send: the cookies are set for the sign-in only."""
    yield "no key", {}
    yield "a wrong key", {"Authorization": "Bearer wrong"}
    yield "a good key", {"Authorization": "Bearer " + keys[0]["key"]}
    yield "a revoked key", {"Authorization": "Bearer " + keys[1]["key"]}
    yield "the token of the server", {"X-Vision-Token": app.state.core.state.api_token}
    yield "another site", {"Authorization": "Bearer " + keys[0]["key"], "Origin": "https://elsewhere.test"}
    yield "an administrator", login(client, "admin")
    client.cookies.clear()


def test_everybody_gets_one_answer_and_nothing_is_read_counted_or_written(site, tmp_path, monkeypatch):
    app, client, base, keys = site
    core = app.state.core
    calls = []

    def counted(owner, name):
        real = getattr(owner, name)

        def call(*args, **kwargs):
            calls.append(name)
            return real(*args, **kwargs)
        monkeypatch.setattr(owner, name, call)

    from backend.api.v2 import inspection, line_answers, lifecycle, routes
    from backend.engine import shared_accounts
    asked = [(line_keys, "connect"), (line_keys, "authorize"), (line_timing, "observe"), (line_timing, "admit"),
             (line_timing, "ended"), (decision_records, "connection"), (inspection, "open_runtime"), (routes, "_project"),
             (line_answers, "take_request"), (lifecycle, "append_audit")]
    middleware = app.middleware_stack
    while type(middleware).__name__ != "TeamAccess":
        middleware = middleware.app
    path = base + "/models/operating/infer"
    photo = {"file": ("part.png", b"a photo", "image/png")}
    window = {"run": "0123456789abcdef", "seconds": 60}
    requests = [("POST", path, dict(files=photo)), ("POST", path, dict(content=b"no form")),
                ("POST", path, dict(content=iter([b"no", b" length"]))),
                ("POST", path.replace(base, "/api/v2/projects/ffffffff"), dict(files=photo)),
                ("POST", base + "/line-commissioning", dict(json=window)),
                ("POST", base + "/line-commissioning", dict(json={"run": 1})),
                ("POST", base + "/line-answers/not-delivered", dict(json={})),
                ("POST", base + "/line-answers/received-different", dict(json={})),
                ("PUT", base + "/line-decisions/" + "a" * 32 + "/confirmation", dict(json={"verdict": "NG"})),
                ("PUT", base + "/line-decisions/" + "a" * 32 + "/settlement", dict(json={"verdict": "NG"})),
                ("GET", base + "/line-decisions/" + "a" * 32 + "/photo", {}), ("GET", base + "/field/line-photos", {}),
                ("GET", base + "/line-originals", {}), ("GET", base + "/line-originals/" + "a" * 32, {}),
                ("PUT", base + "/line-originals/settings", dict(json={"days": 1})),
                ("GET", base + "/line-response", {}), ("GET", base + "/line-response?format=csv", {}),
                ("POST", base + "/inference-keys", dict(json={"name": "새 라인"})),
                ("PUT", base + "/inference-keys/" + keys[0]["id"], dict(json={"name": "새 이름"})),
                ("POST", base + "/inference-keys/" + keys[0]["id"] + "/resume", {})]
    people = list(callers(app, client, keys))
    login(client, "admin")
    signed_in = dict(client.cookies)
    client.cookies.clear()
    for owner, name in asked:
        counted(owner, name)
    counted(shared_accounts.AccountStore, "cookie_session")
    counted(type(middleware.line_checks), "reserve")
    before = contents(tmp_path)
    for who, headers in people:
        if who == "an administrator":
            client.cookies.update(signed_in)
        for method, address, more in requests:
            answer = client.request(method, address, headers=headers, **more)
            assert refused(answer), (who, method, address, answer.status_code, answer.text)
        client.cookies.clear()
    assert calls == []
    assert contents(tmp_path) == before
    assert core.state.project_dir.exists()


def test_the_answer_is_sent_before_any_of_the_body_is_asked_for(team):
    app, _ = team
    sent = []

    async def receive():
        raise AssertionError("the body was asked for")

    async def send(message):
        sent.append(message)
    scope = dict(type="http", http_version="1.1", method="POST", scheme="https", query_string=b"", root_path="",
                 path="/api/v2/projects/12345678/models/operating/infer", raw_path=b"", client=("192.0.2.1", 1),
                 server=("localhost", 443), headers=[(b"host", b"localhost"), (b"content-length", b"999999999")])
    asyncio.run(app(scope, receive, send))
    assert sent[0]["status"] == 403
    assert json.loads(b"".join(message.get("body", b"") for message in sent)) == REFUSAL


def closed(call, *args, **kwargs):
    from backend.api.v2.errors import ApiV2Error
    with pytest.raises(ApiV2Error) as error:
        call(*args, **kwargs)
    return (error.value.status, error.value.code, error.value.message) == (403, "line_not_offered", release_gate.LINE_MESSAGE)


def test_what_a_device_calls_refuses_by_itself(tmp_path):
    from backend.api.v2 import line_commissioning, line_inference
    assert closed(line_keys.authorize, tmp_path / "projects", "12345678", "token")
    assert closed(line_commissioning.change, None, "k", None, "0123456789abcdef", 60)
    assert closed(line_inference.infer, "12345678", "m", None, None)
    assert closed(line_inference.line_commissioning_window, "12345678", None, None)
    assert closed(line_inference.line_answer_not_delivered, "12345678", None, None)
    assert list(tmp_path.iterdir()) == []


def test_the_programs_of_the_line_read_the_refusal_as_a_recheck(team, monkeypatch):
    """The refusal as the server sends it, given to the Python client and to the gateway's rule for refusals."""
    import http.server
    import sys
    import threading
    _, client = team
    said = client.post("/api/v2/projects/12345678/models/operating/infer", content=b"x")

    class Answer(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(said.status_code)
            self.send_header("Content-Length", str(len(said.content)))
            self.end_headers()
            self.wfile.write(said.content)

        def log_message(self, *args):
            pass
    monkeypatch.setattr(sys, "path", [str(ROOT / "integrations/python"), str(ROOT / "integrations/gateway"), *sys.path])
    import modu_line
    import refusals
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Answer)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/api/v2/projects/12345678/models/operating/infer"
        line = modu_line.Client(url, "key", retries=3)
        decision = line.inspect_bytes(b"photo")
        assert (decision.verdict, decision.reasons, decision.refusal) == ("재검", ["http_403"], "line_not_offered")
        report = line.not_delivered("k", "a" * 32, "restart")
        assert report == 403 and refusals.judge(report, "line_not_offered") == refusals.KEY
    finally:
        server.shutdown()
        server.server_close()


# ---------------------------------------------------------------- T4: the keys

def test_a_key_is_neither_issued_nor_changed_nor_resumed_and_no_store_is_opened(tmp_path):
    projects = tmp_path / "projects"
    assert closed(line_keys.issue, projects, "12345678", "admin", "검사 라인")
    assert closed(line_keys.configure, projects, "12345678", "k", "admin", "검사 라인", False)
    assert closed(line_keys.error_number, projects, "k")
    assert closed(line_keys.resume, projects, "12345678", "k", "admin", seen=0)
    assert list(tmp_path.iterdir()) == []


def test_what_a_person_opens_of_the_line_refuses_before_it_looks_at_the_project():
    from backend.api.v2 import field_learning, line_inference, line_originals, line_response
    for page, given in ((line_inference.create_inference_key, 3), (line_inference.configure_inference_key, 4),
                        (line_inference.resume_inference_key, 3), (line_inference.confirm_line, 4),
                        (line_inference.settle_line, 4), (line_inference.line_review_photo, 3),
                        (line_originals.line_original_status, 2), (line_originals.line_original_settings, 3),
                        (line_originals.line_original, 3), (line_response.line_response, 2),
                        (field_learning.decided_line_photos, 2)):
        assert closed(page, *[None] * given), page.__name__


def test_the_keys_of_an_earlier_version_are_listed_and_can_be_revoked(site):
    app, client, base, keys = site
    admin = login(client, "admin")
    shown = {key["id"]: key["revoked"] for key in client.get(base + "/inference-keys").json()["items"]}
    assert shown == {keys[0]["id"]: False, keys[1]["id"]: True}
    path = f"{base}/inference-keys/{keys[0]['id']}"
    assert client.delete(path, headers=admin).json() == {"revoked": True}
    assert all(key["revoked"] for key in client.get(base + "/inference-keys").json()["items"])
    login(client, "member")
    assert client.delete(path, headers=admin).status_code in (403, 404)   # rights are asked as before
    client.cookies.clear()
    assert client.get(base + "/inference-keys").status_code == 401


# ---------------------------------------------------------------- T5: scheduled work and notices

LINE_STOP = dict(type="input_stopped", inputType="line", inputId="k", project="p", modelId="m", lastPhotoAt=None,
                 expectedIntervalSeconds=60, time="2026-12-01T00:00:00+00:00", message="예상한 시간 안에 새 사진이 들어오지 않았습니다.")
FOLDER_STOP = dict(LINE_STOP, inputType="watch", inputId="folder")


def test_no_notice_about_the_input_of_a_line_leaves_and_the_others_do(site, monkeypatch):
    import time

    from backend import mail_transport
    from backend.api.v2 import alert_mail, operations_status, store
    app, client, base, _ = site
    core = app.state.core
    pid = base.rpartition("/")[2]
    folder, = Path(core.state.project_dir).glob(f"*{pid}")
    project = dict(id=pid, task="classification", project_dir=str(folder))
    directory = store.v2_dir(project)
    sent, mailed = [], []
    monkeypatch.setattr(decision_records.webhook_transport, "post", lambda url, body, headers: sent.append(json.loads(body)) or 200)
    monkeypatch.setattr(alert_mail, "compose", lambda directory, notice, *rest: notice)
    monkeypatch.setattr(mail_transport, "send", lambda recipients, message: mailed.append(message) or [])
    monkeypatch.setattr(mail_transport, "summary", lambda: dict(configured=True))
    now = time.time()
    with decision_records.connection(directory) as db:
        db.execute("insert into mes.hook values(1,'https://receiver.invalid/',?)", ("secret",))
        db.execute("insert into mes.mail_route(id,recipients,updated_at) values(1,?,'2026-12-01T00:00:00+00:00')",
                   (json.dumps(["quality" + "@" + "plant.test"]),))
        for number, body in ((1, LINE_STOP), (2, FOLDER_STOP)):
            text = json.dumps(body)
            db.execute("insert into mes.outbox(id,body) values(?,?)", (number, text))
            db.execute("insert into mes.mail_outbox(id,body) values(?,?)", (number, text))
            # One that failed two hours ago: its next hourly round is due.
            for table, first in (("failed_alerts", "alert_first_failure"), ("mail_failed", "mail_first_failure")):
                db.execute(f"insert into mes.{table} values(?,?,?,'2026-12-01T00:00:00+00:00',10)", (number + 10, body["type"], text))
                db.execute(f"insert into mes.{first} values(?,?)", (number + 10, now - 7200))
    for _ in range(6):
        decision_records.deliver(directory)
        alert_mail.deliver(directory)
    assert [(n["inputType"], n["inputId"]) for n in sent] == [("watch", "folder")] * 2
    assert [(n["inputType"], n["inputId"]) for n in mailed] == [("watch", "folder")] * 2
    with decision_records.connection(directory) as db:
        for table in ("outbox", "mail_outbox"):
            assert db.execute(f"select id from mes.{table}").fetchall() == [(1,)], table   # kept, and never sent
        for table in ("failed_alerts", "mail_failed"):
            assert db.execute(f"select id from mes.{table}").fetchall() == [(11,)], table
        assert not decision_records._anything_due(db, time.time()) and not alert_mail._anything_due(db, time.time())
    admin = login(client, "admin")
    for path in (f"{base}/operations-status/alerts/11/retry", f"{base}/alert-mail/failures/11/retry"):
        answer = client.post(path, headers=admin)
        assert (answer.status_code, answer.json()["code"]) == (403, "line_not_offered"), answer.text
    # A key that is watched and sends nothing starts no new one, and the overview names no line.
    monkeypatch.setattr(operations_status, "expected_interval", lambda: 0)
    assert operations_status.status(project)["lineKeys"] == []
    operations_status.queue_alerts(project, now=now + 10**6)
    with decision_records.connection(directory) as db:
        assert db.execute("select count(*) from mes.outbox where body like '%\"line\"%'").fetchone() == (1,)
    overview = client.get(base + "/operations-status").json()
    assert overview["lineKeys"] == [] and overview.get("lineCommissioning") is None


def test_the_work_of_the_line_is_not_started_and_the_log_says_so_once(tmp_path, monkeypatch, caplog):
    from fastapi.testclient import TestClient

    from backend.api.v2 import line_answers, line_originals
    from backend.team_server import make_app
    called = []
    for owner, name in ((line_answers, "recover"), (line_originals, "start"), (line_timing, "start"), (line_timing, "stop")):
        monkeypatch.setattr(owner, name, lambda *_, name=name: called.append(name))
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("frontend", encoding="utf-8")
    rounds = []
    from backend.api.v2 import operations_status
    monkeypatch.setattr(operations_status, "queue_alerts", lambda project, **_: rounds.append(project["id"]))
    app = make_app(tmp_path / "data", dist, ORIGIN)
    app.state.accounts.bootstrap("admin", "Release-lock-2026-line")
    with TestClient(app, base_url=ORIGIN) as client:
        answer = client.post("/api/session/login", headers={"Origin": ORIGIN}, json=dict(username="admin", password="Release-lock-2026-line"))
        client.post("/api/v2/projects", json={"name": "폴더 검사", "task": "classification"},
                    headers={"Origin": ORIGIN, "X-CSRF-Token": answer.json()["csrf_token"]}).raise_for_status()
        for _ in range(200):   # the loop looks at the inputs every five seconds
            if rounds:
                break
            app.state.core.state.inspection_shutdown.wait(.1)
    assert rounds and called == []
    said = [record.message for record in caplog.records if "라인 연동이 잠겨 있어" in record.message]
    assert said == ["라인 연동이 잠겨 있어 답 복구, 라인 알림, 라인 사진 정리, 응답 시간 기록을 실행하지 않습니다."]
    assert not list((tmp_path / "data").rglob("line-timing.sqlite"))


def test_the_recovery_of_answers_refuses_by_itself():
    from backend.api.v2 import line_answers
    assert closed(line_answers.recover, None)
