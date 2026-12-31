"""Independent HTTP, storage and response-boundary checks for single-photo inspection.

The fixtures supply an open criterion and a deterministic classifier. Failures are
injected at storage or HTTP boundaries. Only a failed product check may xfail.
"""
import json
import time
from contextlib import contextmanager
from datetime import datetime, timedelta

import pytest
from starlette.responses import Response

from backend.api.v2 import decision_records, drift_watch, line_answers, store
from backend.tests.drift_seed import confirm_inputs
from backend.tests.release_values import opening
from backend.tests.test_api_v2 import png
from backend.tests.test_carried_decisions import as_an_earlier_release_answered
from backend.tests.test_crosscheck_verdict import DESIGNATED, decide, project_of, stand_in, terminal, upload
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import (  # noqa: F401
    Unsafe, check, line, reviewers,
)
from backend.tests.test_line_answers_2026_12_22 import (  # noqa: F401
    STATED, outputs, receiver, sender, vote,
)
from backend.tests.test_line_prerequisites_2026_12_22 import (  # noqa: F401
    infer, line_key, own_pass, recorded,
)
from backend.tests.test_team_server import team  # noqa: F401

pytestmark = pytest.mark.usefixtures("opened_release")


def unreleased(finding):
    """Only a pass of the line route shows this one, and no such pass leaves the product (``line_answers.PASS_RELEASED``;
    the same requests as shipped: test_line_pass_not_released_2026_12_22.py). The fixtures here switch passes on."""
    return pytest.mark.xfail(strict=True, raises=Unsafe, reason=f"line pass not released ({finding})")


def view(api, base, project, answer):
    """Stored, listed, CSV, last queued notice and number of passes at this instant."""
    stamp = datetime.fromisoformat(answer["time"])
    counts = api.get(base + "/decision-summary", params={
        "start": stamp.isoformat(), "end": (stamp + timedelta(microseconds=1)).isoformat(),
    }).raise_for_status().json()
    assert counts["inspected"] == 1
    did = answer["decisionId"]
    with decision_records.connection(store.v2_dir(project)) as db:
        notice, = db.execute("""select json_extract(body,'$.verdict') from mes.outbox
                                where json_extract(body,'$.decisionId')=?
                                and json_extract(body,'$.verdict') is not null order by id desc limit 1""",
                             (did,)).fetchone()
    return recorded(project, answer)["verdict"], *outputs(api, base, did), notice, counts["passed"]


@contextmanager
def writing_fails(project, predicate="1"):
    """Only the final decision store fails. Requests and preliminary findings remain writable."""
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute(f"""create trigger mes.interrupted before insert on decisions when {predicate}
                       begin select raise(abort,'interrupted'); end""")
    try:
        yield
    finally:
        with decision_records.connection(store.v2_dir(project)) as db:
            db.execute("drop trigger mes.interrupted")


@contextmanager
def encoding(monkeypatch, intervene):
    """After serialization but before HTTP headers exist, let another operation finish."""
    init = Response.init_headers
    seen = []

    def pause(response, *args, **kwargs):
        body = getattr(response, "body", b"")
        if not seen and b'"decisionId"' in body and b'"verdict"' in body:
            reply = json.loads(body)
            seen.append(reply["decisionId"])
            intervene(reply)
        return init(response, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Response, "init_headers", pause)
        yield
    assert len(seen) == 1


@unreleased("L1")
@pytest.mark.parametrize("again", [False, True], ids=["first", "resend"])
def test_reject_before_headers(sender, monkeypatch, again):
    api, base, project, send, _ = sender
    receiver(project)
    if again:
        assert send("part").raise_for_status().json()["verdict"] == "합격"

    def reject(reply):
        api.put(f"{base}/line-decisions/{reply['decisionId']}/confirmation",
                json=dict(revision=0, verdict="NG")).raise_for_status()
        assert recorded(project, reply)["verdict"] == "불합격"

    with encoding(monkeypatch, reject):
        answer = send("part").raise_for_status().json()
    shown = view(api, base, project, answer)
    fresh = send("different").raise_for_status().json()
    assert fresh["verdict"] != "합격" and shown == ("불합격",) * 4 + (0,)
    check(answer["verdict"] != "합격", (answer["verdict"], shown))


# HandOver now refuses a late first pass before sending it. A resend still retains the original ledger verdict.
@pytest.mark.parametrize("again", [False, pytest.param(True, marks=unreleased("L2"))], ids=["first", "resend"])
def test_deadline_before_headers(sender, monkeypatch, again):
    api, base, project, send, _ = sender
    receiver(project)
    if again:
        assert send("part").raise_for_status().json()["verdict"] == "합격"
    with encoding(monkeypatch, lambda _: time.sleep(1.1)):
        answer = send("part", remainingMs=1000).raise_for_status().json()
    shown = view(api, base, project, answer)
    later = send("part").raise_for_status().json()
    check(answer["verdict"] == later["verdict"] == "재검" and shown == ("재검",) * 4 + (0,),
          (answer["verdict"], shown, later["verdict"]))


@pytest.mark.parametrize("reason", ["not_delivered", "timeout", "capture_unproven"])
def test_repeated_assignment(sender, reason):
    api, base, project, send, lost = sender
    receiver(project)
    first = send("part").raise_for_status().json()
    assert first["verdict"] == "합격"
    if reason == "not_delivered":
        lost("part", first["decisionId"]).raise_for_status()
    else:
        params = {"remainingMs": 0} if reason == "timeout" else {"capture": ""}
        send("part", **params).raise_for_status()
    again = send("part").raise_for_status().json()
    assert again["reasons"] == [reason]
    # Ruling C: the time of the resend is a stop that came after the answer. It rewrites no row; the receiver hears of it.
    # Joined rule "one current verdict": the row keeps its word, and every list reads what the line was told last.
    kept = ("합격",) + ("재검",) * 3 + (1,) if reason == "timeout" else ("재검",) * 4 + (0,)
    assert view(api, base, project, again) == kept
    expected = recorded(project, again)["fieldAssignment"]
    actual = again["fieldAssignment"]
    check(actual == expected, [(a["automaticPass"], a.get("passWithheld")) for a in (actual, expected)])


@unreleased("L4")
def test_takeback_write_failure(sender):
    api, base, project, send, _ = sender
    receiver(project)
    first = send("part").raise_for_status().json()
    assert first["verdict"] == "합격"
    with writing_fails(project, "json_extract(new.body, '$.verdict')='재검'"):
        again = send("part", remainingMs=0).raise_for_status().json()
    assert again["reasons"] == ["timeout"]
    later = send("part").raise_for_status().json()
    shown = view(api, base, project, first)
    check(later["verdict"] == "재검" and shown == ("재검",) * 4 + (0,), (later["verdict"], shown))


def test_capture_on_failed_first_write(sender):
    _, _, project, send, _ = sender
    with writing_fails(project):
        assert send("part", capture="unproven").status_code == 503
    again = send("part").raise_for_status().json()
    row = recorded(project, again)
    check(again["verdict"] == row["verdict"] == "재검" and row.get("capture") == "unproven",
          (again["verdict"], row.get("capture")))


@unreleased("L6")
def test_same_bytes_after_reject(sender, monkeypatch):
    _, _, project, send, _ = sender
    with monkeypatch.context() as patch:
        stand_in(patch, lambda _: dict(prediction="NG", confidence=.99, verdict="NG"))
        first = send("first", partId="same").raise_for_status().json()
    before = recorded(project, first)
    assert before["modelVerdict"] == "NG" and first["verdict"] != "합격"
    assert send("first", partId="same").raise_for_status().json()["verdict"] != "합격"
    second = send("new", partId="same").raise_for_status().json()
    assert first["photoHash"] == second["photoHash"] and first["partId"] == second["partId"]
    check(second["verdict"] != "합격", (first["verdict"], second["verdict"]))


@pytest.mark.usefixtures("line_passes")
def test_carried_after_redesignation(reviewers, monkeypatch):
    api, other, base, project = reviewers
    run = upload(api, base, ["part.png"])
    decide(other, run, terminal(api, run), 1, "OK", 0).raise_for_status()
    key = line_key(api, base, "검사")

    def send():
        return infer(api, base, key, png(), request="part").raise_for_status().json()

    with monkeypatch.context() as patch:
        as_an_earlier_release_answered(patch)
        first = send()
    assert first["verdict"] == "합격" and first["decisionSourceRun"]
    with store.transaction(project) as state:
        store.add_job(state, "other", "training", last_state="done")
        state["activeModelId"] = "other"
        state["designationHistory"].append(dict(DESIGNATED, id="second", modelId="other", previous="model"))
    again = send()
    check(again["verdict"] != "합격", (again["modelId"], again["verdict"]))


def test_fast_device_return(sender, monkeypatch):
    api, base, project, send, lost = sender
    receiver(project)
    original = Response.__call__
    reports = []

    async def response(self, scope, receive, write):
        await original(self, scope, receive, write)
        if not reports and scope["path"].endswith("/infer"):
            first = json.loads(self.body)
            assert first["verdict"] == "합격"
            reports.append(lost("part", first["decisionId"], "deadline_passed").raise_for_status().json())

    with monkeypatch.context() as patch:
        patch.setattr(Response, "__call__", response)
        first = send("part").raise_for_status().json()
    assert len(reports) == 1 and reports[0]["verdict"] == "재검"
    assert lost("part", first["decisionId"], "deadline_passed").json() == reports[0]
    row = recorded(project, first)
    assert view(api, base, project, first) == ("재검",) * 4 + (0,)
    check((row.get("notDelivered") or {}).get("reason") == "deadline_passed", row.get("notDelivered"))


def test_server_limit_includes_intake(sender):
    import asyncio
    from fastapi.testclient import TestClient
    from backend.tests.test_team_server import ORIGIN

    api, base, project, _, _ = sender
    key = line_key(api, base, "검사")
    receiver(project)

    async def slow(scope, receive, write):
        async def delayed():
            message = await receive()
            if message["type"] == "http.request":
                await asyncio.sleep(.6)
            return message

        await api.app(scope, delayed, write)

    client = TestClient(slow, base_url=ORIGIN)
    try:
        start = time.monotonic()
        reply = infer(client, base, key, png(), request="slow", remainingMs=60000,
                      timeoutSeconds=.5).raise_for_status().json()
        assert time.monotonic() - start >= .6
    finally:
        client.close()
    shown = view(api, base, project, reply)
    check(reply["verdict"] == "재검" and reply["reasons"] == ["timeout"] and shown == ("재검",) * 4 + (0,),
          (reply["verdict"], reply["reasons"], shown))


@unreleased("L10")
def test_confirmation_storage_failure(sender):
    api, base, project, send, _ = sender
    receiver(project)
    with writing_fails(project, "json_extract(new.body, '$.answerState')='confirmed'"):
        answer = send("part").raise_for_status().json()
    shown = view(api, base, project, answer)
    again = send("part").raise_for_status().json()
    check(answer["verdict"] == again["verdict"] == shown[0], (answer["verdict"], shown, again["verdict"]))


def test_capture_while_first_is_open(sender, monkeypatch):
    _, _, project, send, _ = sender
    monkeypatch.setattr(line_answers, "PASS_RELEASED", False)  # as shipped: the first body has left when the report comes
    responses = []
    with encoding(monkeypatch, lambda _: responses.append(send("part", capture="unproven").status_code)):
        first = send("part").raise_for_status().json()
    assert responses[0] in (200, 503)
    later = send("part").raise_for_status().json()
    row = recorded(project, later)
    check("합격" not in (first["verdict"], later["verdict"], row["verdict"]),
          (responses, first["verdict"], later["verdict"], row["verdict"]))


def test_query_boundaries_and_replay(sender):
    api, base, project, send, _ = sender
    receiver(project)
    for index, value in enumerate(("-1", "1.25", "86400001", "9" * 100, "NaN")):
        answer = send(f"invalid-{index}", remainingMs=value)
        assert answer.status_code == 422 and "verdict" not in answer.json()
    for i, capture in enumerate(("", "proven", "[]", "{}", ["proven", "proven"], "0", "false", "null", "미확인")):
        name = f"photo-{i}"
        first = send(name, capture=capture).raise_for_status().json()
        assert first["reasons"] == ["capture_unproven"] and first["verdict"] == "재검"
        assert send(name).raise_for_status().json()["reasons"] == first["reasons"]
        assert view(api, base, project, first) == ("재검",) * 4 + (0,)
    twice = send("two-meanings", capture=["", "proven"])  # ruling on L17: one item with two values is refused
    assert twice.status_code == 422 and twice.json()["code"] == "repeated_parameter"


def test_two_people_then_undo(sender, reviewers):
    api, base, project, send, _ = sender
    other = reviewers[1]
    api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    first = send("part").raise_for_status().json()
    url = f"{base}/line-decisions/{first['decisionId']}/confirmation"
    vote(api, base, first, "OK").raise_for_status()
    assert send("part").raise_for_status().json()["verdict"] != "합격"
    assert send("different").raise_for_status().json()["verdict"] != "합격"
    vote(other, base, first, "OK", 1).raise_for_status()
    assert send("part").raise_for_status().json()["verdict"] == "합격"
    other.put(url, json=dict(revision=2, verdict=None)).raise_for_status()
    assert recorded(project, first)["verdict"] != "합격"
    assert send("part").raise_for_status().json()["verdict"] != "합격"


def cut_process():
    """Invoked only by the disposable server process. Stop only that process."""
    import os
    from pathlib import Path
    import sys

    from fastapi.testclient import TestClient
    from PIL import Image

    from backend.api.v2 import designation, field_evidence, model_manifests
    from backend.team_server import make_app
    from backend.tests.drift_seed import already_satisfied
    from backend.tests.test_crosscheck_verdict import project_of
    from backend.tests.test_crosscheck_verdict_second_2026_12_19 import enable_scoring
    from backend.tests.test_team_server import ORIGIN

    root, base, key, phase, line_answers.PASS_RELEASED = json.load(sys.stdin)
    app = make_app(Path(root), Path(root) / "dist", ORIGIN)
    project = project_of(app.state.core, base.split("/")[-1])
    patch = pytest.MonkeyPatch()
    patch.setattr(designation, "stored_pass_facts", lambda *_: {"defects": 30, "missed": 0, "split": "test"})
    patch.setattr(model_manifests, "model_state", lambda *args: {"photos": {"t": {"sha256": "a" * 64}}})
    patch.setattr(field_evidence, "DEFAULT_AUDIT_PERCENT", 0)
    already_satisfied(patch)
    enable_scoring(patch, project)

    def stop(code):
        os._exit(code)

    def prediction(_):
        if phase == "capture":
            stop(81)
        if phase == "after-ng":
            # The prediction has returned NG. The next pixel read compares it with past inspections.
            patch.setattr(Image, "open", lambda *a, **k: stop(82))
        return dict(prediction="NG", confidence=.99, verdict="NG")

    if phase in ("capture", "after-ng", "persisted-ng"):
        stand_in(patch, prediction)

    async def boundary(scope, receive, write):
        async def send(message):
            if message["type"] == "http.response.start" and phase == "before-send":
                assert message["status"] == 200
                stop(83)
            await write(message)
            if message["type"] == "http.response.body" and phase == "after-send":
                assert json.loads(message["body"])["verdict"] == "합격"
                stop(84)

        await app(scope, receive, send)

    client = TestClient(boundary, base_url=ORIGIN)
    options = {"capture": "unproven"} if phase == "capture" else {}
    answer = infer(client, base, key, png(dot=19), request="cut", **options)
    if phase == "persisted-ng":
        assert answer.status_code == 503
        stop(85)
    assert answer.raise_for_status().json()["verdict"] == "합격"
    stop(86)


def interrupted(api, base, key, phase, code):
    import subprocess
    import sys

    command = opening() + "from backend.tests.test_crosscheck_linehard_2026_12_22 import cut_process; cut_process()"
    child = subprocess.run([sys.executable, "-c", command], timeout=120, text=True,
                           input=json.dumps([str(api.app.state.team_data), base, key, phase,
                                             line_answers.PASS_RELEASED]))
    assert child.returncode == code
    # What the process that has ended looked at counts no more. The loop of the running service looks again within seconds.
    state = store.metadata(project_of(api.app.state.core, base.split("/")[-1]))[0]
    confirm_inputs(state, "model", f"{drift_watch.LINE}{key['id']}")


@pytest.mark.parametrize(("phase", "code"), [("capture", 81), ("after-ng", 82)])
def test_retry_after_process_exit(sender, phase, code):
    api, base, project, _, _ = sender
    key = line_key(api, base, "검사")
    interrupted(api, base, key, phase, code)
    reply = infer(api, base, key, png(dot=19), request="cut").raise_for_status().json()
    row = recorded(project, reply)
    check(reply["verdict"] != "합격" and row["verdict"] != "합격", (phase, reply["verdict"], row.get("modelVerdict")))


@pytest.mark.parametrize(("phase", "code"), [("before-send", 83), ("after-send", 84), ("confirmed", 86)])
def test_pass_restart_states(sender, phase, code):
    api, base, project, _, _ = sender
    key = line_key(api, base, "검사")
    receiver(project)
    interrupted(api, base, key, phase, code)
    reply = infer(api, base, key, png(dot=19), request="cut").raise_for_status().json()
    row = recorded(project, reply)
    verdict = "합격" if phase == "confirmed" else "재검"
    assert reply["verdict"] == verdict
    assert row["answerState"] == ("confirmed" if phase == "confirmed" else "unconfirmed")
    assert view(api, base, project, reply) == (verdict,) * 4 + (int(verdict == "합격"),)


def test_recovered_reject_still_binds_pixels(sender):
    api, base, project, _, _ = sender
    key = line_key(api, base, "검사")
    with writing_fails(project):
        interrupted(api, base, key, "persisted-ng", 85)
    line_answers.recover(project)  # run the periodic recovery step before a resend
    first = infer(api, base, key, png(dot=19), request="cut").raise_for_status().json()
    assert first["verdict"] != "합격" and recorded(project, first)["modelVerdict"] == "NG"
    url = f"{base}/line-decisions/{first['decisionId']}/confirmation"
    api.put(url, json=dict(revision=0, verdict="NG")).raise_for_status()
    assert recorded(project, first)["verdict"] == "불합격"
    later = infer(api, base, key, png(dot=19), request="new").raise_for_status().json()
    assert later["photoHash"] == first["photoHash"]
    check(later["verdict"] != "합격", (first["reasons"], later["verdict"]))


def test_persistent_status_failure(sender):
    from fastapi.testclient import TestClient
    from backend.api.v2 import line_keys
    from backend.tests.test_team_server import ORIGIN

    api, base, project, _, _ = sender
    key = line_key(api, base, "검사")
    folder = api.app.state.core.state.project_dir
    with line_keys.connect(folder) as db:
        db.execute("""create trigger interrupted before insert on key_errors
                      begin select raise(abort,'interrupted'); end""")
    client = TestClient(api.app, base_url=ORIGIN, raise_server_exceptions=False)
    try:
        first = infer(client, base, key, png(), request="status")
    finally:
        client.close()
        with line_keys.connect(folder) as db:
            db.execute("drop trigger interrupted")
    again = infer(api, base, key, png(), request="status")
    check(again.status_code == 200, (first.status_code, again.status_code, again.json().get("code")))
    assert recorded(project, again.json())["verdict"] == again.json()["verdict"]


def test_blank_filename(sender, monkeypatch):
    api, base, project, _, _ = sender
    key = line_key(api, base, "검사")
    monkeypatch.setattr(line_answers, "PASS_RELEASED", False)  # as shipped
    body = (b'--test\r\nContent-Disposition: form-data; name="file"; filename=""\r\n'
            b'Content-Type: image/png\r\n\r\n' + png() + b'\r\n--test--\r\n')
    answer = api.post(base + "/models/operating/infer", content=body, headers={
        "Authorization": "Bearer " + key["key"], "Idempotency-Key": "empty-name",
        "Content-Type": "multipart/form-data; boundary=test"}).raise_for_status().json()
    row = recorded(project, answer)
    check(answer["verdict"] == row["verdict"] == "재검", (row["name"], row["verdict"]))
    check(row["name"] == "empty-name", row["name"])  # ruling on L15: named after the request key


def test_two_files_for_one_part(sender):
    api, base, project, _, _ = sender
    key = line_key(api, base, "검사")
    bad = infer(api, base, key, png(dot=3), name="ng.png", request="bad").raise_for_status().json()
    assert recorded(project, bad)["modelVerdict"] == "NG"
    files = [("file", ("ng.png", png(dot=3), "image/png")), ("file", ("part.png", png(), "image/png"))]
    reply = api.post(base + "/models/operating/infer", params={"partId": "part"}, files=files,
                     headers={"Authorization": "Bearer " + key["key"],
                              "Idempotency-Key": "ambiguous"})
    # Ruling on L16: refused, and nothing is recorded.
    check(reply.status_code == 422 and reply.json()["code"] == "several_photos", reply.text[:200])
    with decision_records.connection(store.v2_dir(project)) as db:
        rows = db.execute("select 1 from mes.decisions where json_extract(body,'$.partId')='part'").fetchall()
        check(not rows and not db.execute("select 1 from mes.line_requests where key='ambiguous'").fetchall(), rows)


def test_duplicate_deadline(sender):
    _, _, project, send, _ = sender
    response = send("duplicate", remainingMs=["0", "60000"])
    if response.status_code == 422:
        assert response.json()["code"] == "repeated_parameter"
        return
    reply = response.raise_for_status().json()
    check(reply["verdict"] == recorded(project, reply)["verdict"] == "재검", reply["verdict"])


def test_no_delivery_cross_key_or_unknown(sender):
    api, base, project, send, lost = sender
    receiver(project)
    first = send("part").raise_for_status().json()
    did = first["decisionId"]
    other = line_key(api, base, "다른 라인")
    for refused, status in ((lost("absent", did), 404),
                            (lost("part", did, headers={"Authorization": "Bearer " + other["key"]}), 409)):
        assert refused.status_code == status and did not in refused.text
    assert view(api, base, project, first) == ("합격",) * 4 + (1,)
    api.put(f"{base}/line-decisions/{did}/confirmation", json=dict(revision=0, verdict="NG")).raise_for_status()
    before = recorded(project, first)
    for reason in ("restart", "deadline_passed"):
        assert lost("part", did, reason).raise_for_status().json()["verdict"] == "불합격"
        assert recorded(project, first) == before
    assert view(api, base, project, first) == ("불합격",) * 4 + (0,)


@unreleased("L18")
def test_replay_during_standing_alert(sender, monkeypatch):
    from threading import Event
    from backend.api.v2 import line_flights

    api, base, project, send, _ = sender
    first = send("part").raise_for_status().json()
    assert first["verdict"] == "합격"
    key = line_key(api, base, "중단 입력")
    started, release, done = Event(), Event(), Event()

    def wait(_):
        started.set()
        try:
            assert release.wait(30)
            return dict(prediction="OK", confidence=.99, verdict="OK")
        finally:
            done.set()

    stand_in(monkeypatch, wait)
    monkeypatch.setattr(line_flights, "STUCK_SECONDS", 0.)
    try:
        slow = infer(api, base, key, png(dot=1), request="slow", timeoutSeconds=.5).raise_for_status().json()
        assert slow["reasons"] == ["timeout"] and started.is_set()
        fresh = send("new").raise_for_status().json()
        assert fresh["verdict"] == "재검" and fresh["reasons"] == ["inference_busy"]
        status = api.get(base + "/operations-status").raise_for_status().json()
        reason, = [r["stopReason"] for r in status["lineKeys"] if r["id"] == key["id"]]
        assert "중단 입력" in reason
        again = send("part").raise_for_status().json()
    finally:
        release.set()
        assert done.wait(10)
        from backend.tests.test_line_prerequisites_2026_12_22 import eventually
        assert eventually(lambda: all(not r["stopReason"] for r in
                                      api.get(base + "/operations-status").raise_for_status().json()["lineKeys"]))
    check(again["verdict"] != "합격", (fresh["reasons"], again["verdict"], recorded(project, again)["verdict"]))


def test_late_reject_and_retry_during_failed_write(sender, monkeypatch):
    from threading import Event
    from backend.tests.test_line_prerequisites_2026_12_22 import eventually

    api, base, project, send, _ = sender
    started, release = Event(), Event()

    def reject(_):
        started.set()
        assert release.wait(30)
        return dict(prediction="NG", confidence=.99, verdict="NG")

    stand_in(monkeypatch, reject)
    try:
        with writing_fails(project):
            assert send("part", timeoutSeconds=.5).status_code == 503 and started.is_set()
        retry = send("part", timeoutSeconds=.5)
    finally:
        release.set()

    def persisted():
        with decision_records.connection(store.v2_dir(project)) as db:
            return db.execute("select 1 from mes.line_findings where key='part'").fetchone()

    if retry.status_code == 503:
        assert retry.json()["code"] == "decision_pending"
        return
    before = retry.raise_for_status().json()
    assert eventually(lambda: persisted() or recorded(project, before).get("modelVerdict") == "NG")
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("update mes.line_findings set at=0 where key='part'")  # recovery interval elapsed
    line_answers.recover(project)
    after = send("part", timeoutSeconds=.5).raise_for_status().json()
    assert recorded(project, after)["modelVerdict"] == "NG"
    check(after["decisionId"] == before["decisionId"], (before["reasons"], after["reasons"]))


def test_first_notice_after_withdrawal(sender, monkeypatch):
    api, base, project, send, lost = sender
    receiver(project)
    first = send("part").raise_for_status().json()
    assert first["verdict"] == "합격"
    lost("part", first["decisionId"]).raise_for_status()
    assert view(api, base, project, first) == ("재검",) * 4 + (0,)
    delivered = []

    def collect(_destination, data, _headers):
        body = json.loads(data)
        if body.get("decisionId") == first["decisionId"] and "verdict" in body:
            delivered.append(body["verdict"])
        return 200

    # Replace the network boundary. No listener or external address is involved.
    monkeypatch.setattr(decision_records.webhook_transport, "post", collect)
    for _ in range(3):
        decision_records.deliver(store.v2_dir(project))
    assert "재검" in delivered
    check("합격" not in delivered, delivered)


def test_unjudgeable_inputs_and_replay(sender, monkeypatch):
    import io
    from PIL import Image
    from backend.api.v2 import routes

    api, base, project, _, _ = sender
    receiver(project)
    key = line_key(api, base, "검사")
    monkeypatch.setattr(routes, "MAX_FILE_BYTES", 4096)
    deep, gif = io.BytesIO(), io.BytesIO()
    Image.new("I;16", (8, 8), 40000).save(deep, "PNG")
    Image.new("L", (8, 8)).save(gif, "GIF")
    cases = [(deep.getvalue(), "unsupported_depth"), (gif.getvalue(), "unsupported_format"),
             (png()[:len(png()) // 2], "unreadable"), (b"", "no_photo"),
             (b"wrong", "unreadable"), (png() + bytes(4096), "too_large")]
    for with_part in (False, True):
        for index, (data, reason) in enumerate(cases):
            name = f"invalid-{with_part}-{index}"
            opts = {"partId": name} if with_part else {}
            first = infer(api, base, key, data, request=name, **opts).raise_for_status().json()
            assert first["verdict"] == "재검" and first["reasons"] == [reason]
            assert view(api, base, project, first) == ("재검",) * 4 + (0,)
            repeated = infer(api, base, key, data, request=name, **opts).raise_for_status().json()
            assert repeated["decisionId"] == first["decisionId"] and repeated["reasons"] == [reason]
            assert not recorded(project, first).get("modelVerdict")
            url = f"{base}/line-decisions/{first['decisionId']}/confirmation"
            assert api.put(url, json=dict(STATED, revision=0, verdict="OK")).status_code in (404, 409, 422)


def test_connection_closes_after_body(sender):
    from fastapi.testclient import TestClient
    from backend.tests.test_team_server import ORIGIN

    api, base, project, _, lost = sender
    receiver(project)
    key = line_key(api, base, "검사")
    sent = []

    async def disconnect(scope, receive, write):
        async def incoming():
            return {"type": "http.disconnect"} if sent else await receive()

        async def outgoing(message):
            await write(message)
            if message["type"] == "http.response.body" and not message.get("more_body"):
                sent.append(json.loads(message["body"])["decisionId"])

        await api.app(scope, incoming, outgoing)

    client = TestClient(disconnect, base_url=ORIGIN)
    try:
        answer = infer(client, base, key, png(), request="gone").raise_for_status().json()
    finally:
        client.close()
    assert sent == [answer["decisionId"]] and answer["verdict"] == "합격"
    assert view(api, base, project, answer) == ("합격",) * 4 + (1,)
    returned = lost("gone", sent[0], headers={"Authorization": "Bearer " + key["key"]})
    assert returned.raise_for_status().json()["verdict"] == "재검"
    assert view(api, base, project, answer) == ("재검",) * 4 + (0,)


def test_same_key_in_flight_without_patching_reservation(sender, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    _, _, _, send, _ = sender
    entered, release = Event(), Event()

    def predict(_):
        entered.set()
        assert release.wait(20)
        return dict(prediction="OK", confidence=.99, verdict="OK")

    stand_in(monkeypatch, predict)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(send, "part", timeoutSeconds=15)
        try:
            assert entered.wait(10)
            same = send("part", timeoutSeconds=15)
            changed = send("part", data=png(dot=4), timeoutSeconds=15)
            assert same.status_code == 503 and same.json()["code"] == "decision_pending"
            assert changed.status_code == 409 and changed.json()["code"] == "idempotency_conflict"
        finally:
            release.set()
        first = pending.result().raise_for_status().json()
    assert first["verdict"] == "합격"
    assert send("part", timeoutSeconds=15).raise_for_status().json()["decisionId"] == first["decisionId"]
