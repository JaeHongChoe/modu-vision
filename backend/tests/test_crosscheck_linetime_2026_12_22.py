"""Independent probes of the line timing contract. They were written against a version that failed 23 of them.

Where a probe counted lost requests it now asks for the mark of the time they were lost in: what is lost is marked
and not counted, because the count itself was what went wrong.

Three probes of the estimate "if overlapping requests had waited" are gone with the estimate itself: requests that do
not wait today cannot show what waiting would do, and nothing publishes such a number any more (the last test here)."""
import asyncio
import csv
import io
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend import line_timing as timing, team_server
from backend.api.v2 import line_inference, line_response, store
from backend.api.v2.decision_reasons import MESSAGES
from backend.tests.test_line_timing import line, reasons  # noqa: F401
from backend.tests.test_operating_model import _project
from backend.tests.test_team_server import ORIGIN, login, team  # noqa: F401


def sample(at, *, project="p", value="judged", ms=1000, deadline=5, hold=1000):
    return dict(project=project, at=at, key="k", outcome=value, ms=ms, deadline=deadline,
                commissioning=False, slotMs=hold, reason=None)


def event(at, key="k", project="p"):
    return dict(id=f"{at}-{key}", project=project, key=key, at=at, deadline=5, ms=2,
                commissioning=False, status=429, body=[], slotMs=None)


def request(at):
    return SimpleNamespace(state=SimpleNamespace(line_received_at=at), query_params={})


async def sink(message):
    pass


@pytest.mark.usefixtures("opened_release")
def test_observe_call_cannot_replace_the_answer(line, monkeypatch):
    def fail(*args):
        raise RuntimeError("observer unavailable")

    monkeypatch.setattr(timing, "observe", fail)
    client = TestClient(line.app, base_url=ORIGIN, raise_server_exceptions=False)
    from backend.tests.test_api_v2 import png
    response = client.post(line.base + "/models/operating/infer",
                           headers={"Authorization": "Bearer " + line.key},
                           files={"file": ("sample.png", png(), "image/png")})
    assert response.status_code == 200 and response.json()["reasons"] == ["low_confidence"]


@pytest.mark.usefixtures("opened_release")
def test_setup_failure_is_a_loss(line, monkeypatch):
    def fail(*args):
        raise OSError("entropy source unavailable")

    monkeypatch.setattr(timing, "uuid", SimpleNamespace(uuid4=fail))
    response = line.send()
    if response.status_code != 200:
        pytest.fail("the fallback did not answer")
    assert reasons(line.numbers()) == ["unwritten"]


def test_slot_preserves_identity_and_exception_even_on_release_error():
    def fail():
        raise OSError("cannot post slot end")

    req = request(0)
    req.state.line_timing = SimpleNamespace(released=fail)
    sentinel, error = object(), ValueError("inference failed")

    @timing.holds_slot
    def evaluate(request, value):
        if isinstance(value, Exception):
            raise value
        return value

    assert evaluate(req, sentinel) is sentinel
    with pytest.raises(ValueError) as raised:
        evaluate(req, error)
    assert raised.value is error


def test_worker_start_failure_does_not_double_count(tmp_path, monkeypatch):
    recorder = timing.Recorder()
    monkeypatch.setattr(timing, "RECORDER", recorder)
    folder = tmp_path / "projects"
    now = time.time()
    req = request(now)
    send = timing.observe(req, sink, folder, "p")
    timing.admit(req, 200, "k")

    def fail(thread):
        raise RuntimeError("cannot start writer")

    with monkeypatch.context() as patch:
        patch.setattr(threading.Thread, "start", fail)
        asyncio.run(send(dict(type="http.response.start", status=429)))
        asyncio.run(send(dict(type="http.response.body", body=b"{}")))
        timing.read(folder, "p", 0)  # and a reader without a thread writes itself
    recorder.put(tmp_path / timing.FILE, "request", event(now + .01))
    kept = timing.read(folder, "p", 0, now + 1)
    assert len(kept["rows"]) == 2 and "unwritten" not in reasons(kept)


def test_inflight_write_cannot_report_a_clean_line(tmp_path, monkeypatch):
    recorder = timing.Recorder()
    monkeypatch.setattr(timing, "RECORDER", recorder)
    release, started = threading.Event(), threading.Event()
    recorder.LINGER = 0
    original = recorder._store

    def blocked(path):
        started.set()
        release.wait(15)
        return original(path)

    monkeypatch.setattr(recorder, "_store", blocked)
    try:
        recorder.put(tmp_path / timing.FILE, "request", event(time.time()))
        recorder.flush(0)
        if not started.wait(5):
            pytest.fail("writer did not start")
        monkeypatch.setattr(timing, "SETTLE", 0)  # "writing" is then said for the write alone
        snapshot = timing.read(tmp_path / "projects", "p", 0)
        assert len(snapshot["rows"]) == 1 or "writing" in reasons(snapshot)
    finally:
        release.set()
        recorder.flush(10)


def test_failed_batch_survives_restart_as_a_warning(tmp_path, monkeypatch):
    folder = tmp_path / "projects"
    path = timing.store_path(folder)
    recorder = timing.Recorder()
    monkeypatch.setattr(timing, "RECORDER", recorder)
    db = recorder._store(path)
    db.execute("pragma query_only=on")
    recorder._write(path, [("request", event(time.time()))])
    if not recorder.missing(path, "p"):
        pytest.fail("failed to simulate a read-only database")
    recorder.flush()
    monkeypatch.setattr(timing, "RECORDER", timing.Recorder())
    assert "unwritten" in reasons(timing.read(folder, "p", 0, time.time()))


def test_losses_in_distinct_hours(tmp_path):
    recorder = timing.Recorder()
    now = time.time()
    for at in (now - 3700, now):
        recorder.lose(tmp_path / timing.FILE, "p", at)
    assert sum(end >= now - 3600 for _, end, _ in recorder.missing(tmp_path / timing.FILE, "p")) == 1


@pytest.mark.usefixtures("opened_release")
def test_same_timestamp_replay_is_not_a_second_judgment(line, monkeypatch):
    now = time.time()
    monkeypatch.setattr(team_server, "time", SimpleNamespace(time=lambda: now, monotonic=time.monotonic))
    first = line.send(request_key="repeat").json()
    again = line.send(request_key="repeat").json()
    if first["decisionId"] != again["decisionId"]:
        pytest.fail("replay did not hit the stored answer")
    totals = line.numbers()["totals"]
    assert (totals["judged"], totals["resent"]) == (1, 1)


@pytest.mark.usefixtures("opened_release")
def test_model_switch_does_not_turn_processing_failure_into_judgment(line, monkeypatch):
    project = _project(line.core, line.pid)

    @timing.holds_slot
    def failed(request, *_):
        with store.transaction(project) as state:
            store.add_job(state, "other", "training", last_state="done")
            state.update(activeModelId="other", designationHistory=[dict(modelId="m"), dict(modelId="other")])
        return dict(verdict="재검", modelVerdict="REVIEW", reasons=["processing_failed"], policyVersion="v")

    monkeypatch.setattr(line_inference, "evaluate", failed)
    answer = line.send().json()
    if answer["verdict"] != "재검":
        pytest.fail("expected a review")
    totals = line.numbers()["totals"]
    assert (totals["judged"], totals["failed"]) == (0, 1)


def test_observation_includes_time_already_spent_at_ingress(tmp_path, monkeypatch):
    now = time.time()
    clock = SimpleNamespace(perf_counter=lambda: 10.0, time=lambda: now)
    req = request(now)
    rows = []

    class Ingress:
        state = req.state

        @property
        def query_params(self):
            clock.perf_counter = lambda: 10.2
            clock.time = lambda: now + .2
            return {"timeoutSeconds": ".1"}

    monkeypatch.setattr(timing, "time", clock)
    monkeypatch.setattr(timing, "RECORDER", SimpleNamespace(put=lambda path, kind, row: rows.append(row)))
    send = timing.observe(Ingress(), sink, tmp_path, "p")
    timing.admit(req, 200, "k")
    asyncio.run(send(dict(type="http.response.start", status=200)))
    asyncio.run(send(dict(type="http.response.body", body=b"{}")))
    assert rows[0]["ms"] >= 199


def test_fastest_qualifying_interval_includes_its_last_burst():
    arrivals = [0] + [30 + i * .01 for i in range(70)]
    assert timing.cycle([{"at": at} for at in arrivals]) == pytest.approx(1000 * 30.69 / 70)


def reader(line, role):
    if role == "admin":
        return line.api
    client = TestClient(line.app, base_url=ORIGIN)
    login(client, "member")
    member = client.get("/api/session/me").json()["id"]
    project = _project(line.core, line.pid)
    with store.transaction(project) as state:
        state.update(accessMode="assigned", secondCheckBlind=True,
                     projectRoles={member: role} if role else {})
    return client


@pytest.mark.usefixtures("opened_release")
def test_both_formats_scope_readers_and_omit_part_photo_and_request_key(line):
    response = line.send(name="unique-image.png", request_key="private-repeat", params={"partId": "private-part"})
    assert response.status_code == 200
    path = line.base + "/line-response"
    for role in ("admin", "manager", "team", "inspector", "labeller", "viewer", None):
        client = reader(line, role)
        for fmt in ("csv", "json"):
            out = client.get(path, params={"format": fmt})
            if role:
                assert out.status_code == 200, role
                for secret in ("unique-image.png", "private-repeat", "private-part", line.key, "low_confidence"):
                    assert secret not in out.text
            else:
                assert out.status_code in (403, 404)
    client = TestClient(line.app, base_url=ORIGIN)
    for fmt in ("csv", "json"):
        for headers in ({}, {"Authorization": "Bearer " + line.key}):
            assert client.get(path, params={"format": fmt}, headers=headers).status_code == 401


def stopped_resend(line, answer, reason):
    """The precondition of a resend whose stored pass is stopped: a re-check with ``reason``, no pass, one resend."""
    return (answer.status_code == 200 and answer.json()["verdict"] == "재검" and answer.json()["reasons"] == [reason]
            and line.numbers()["totals"]["resent"] == 1)


@pytest.fixture(params=["passes_released", "as_shipped"])
def stop_reason(request):
    """The reason such a resend is answered with: the guard's own where the line route may answer a pass, and in the
    product as it is shipped the one of the release rule (``line_answers.PASS_RELEASED``)."""
    if request.param == "passes_released":
        request.getfixturevalue("line_passes")
        return lambda guard: guard
    return lambda guard: "line_pass_not_released"


def as_pass(first, **changed):
    """The answered re-check as a pass of the model, in the form in which the line stores one."""
    return dict(first, verdict="합격", reasons=["OK"], policy=dict(automaticPassSuspended=False), **changed)


@pytest.mark.usefixtures("opened_release")
def test_blind_csv_hides_pass_only_resend_reason(line, monkeypatch, stop_reason):
    """Part B (C4): the file of this screen adds no way to read a verdict that another screen hides."""
    line.send(request_key="repeat")
    # Isolate the replay guard from model calibration. The current ledger answer is a pass.
    monkeypatch.setattr(line_inference, "current_answer",
                        lambda project, first, **kw: as_pass(first, passRuleRevision=1))   # the project is at 0
    refusal = line.send(request_key="repeat")
    reason = stop_reason("pass_rule_changed")
    if not stopped_resend(line, refusal, reason):
        pytest.fail("did not reach the pass-only guard")
    client = reader(line, "inspector")
    download = client.get(line.base + "/line-response", params={"format": "csv"})
    assert MESSAGES["pass_rule_changed"] not in download.text
    assert download.status_code == 200 and MESSAGES[reason] not in download.text and reason not in download.text


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("hours", [1, 24, 168, 720])
def test_window_excludes_future_rows(line, hours, monkeypatch):
    now = time.time()
    start = now - hours * 3600
    monkeypatch.setattr(line_response, "time", SimpleNamespace(time=lambda: now))
    recorder = timing.Recorder()
    db = recorder._store(timing.store_path(line.core.state.project_dir))
    with db:
        for value in (start - .001, start, now - .001, now + 3600):
            db.execute("insert into requests values(?,?,?,?,?,?,?,?,?,?)",
                       timing._row(event(value, project=line.pid)))
        db.execute("update state set running=0")
    db.close()
    out = line.numbers(hours=hours)
    # The one from after the period is not counted; that it is there says that the clock went back.
    assert out["totals"]["failed"] == 2 and reasons(out) == ["clock"]


def test_csv_preserves_both_offsets_of_a_repeated_site_hour(monkeypatch):
    monkeypatch.setenv("MV_TIMEZONE", "America/New_York")
    moments = [datetime(2026, 11, 1, hour, 30, tzinfo=timezone.utc).timestamp() for hour in (5, 6)]
    data = line_response._csv([sample(t) for t in moments], {}).body.decode("utf-8-sig")
    _, first, second = csv.reader(io.StringIO(data))
    assert first[0].endswith("01:30:00.000-04:00")
    assert second[0].endswith("01:30:00.000-05:00")


@pytest.mark.usefixtures("opened_release")
def test_replay_does_not_claim_to_know_which_429(line, monkeypatch):
    from scripts.rebuild.measure_inspection_throughput import line_row
    from backend import credential_admission
    monkeypatch.setattr(credential_admission.FailureWindow, "reserve", lambda *args: None)
    refused = line.send()
    if refused.status_code != 429:
        pytest.fail("expected a refusal before key validation")
    result = line_row(0, .1, 5, refused.status_code, refused.json())
    assert result["outcome"] != "limited"


@pytest.mark.usefixtures("opened_release")
def test_redesignated_pass_replay_stays_a_resend(line, monkeypatch, stop_reason):
    line.send(request_key="repeat")
    monkeypatch.setattr(line_inference, "current_answer",
                        lambda project, first, **kw: as_pass(first, modelId="old"))
    refused = line.send(request_key="repeat")
    if not stopped_resend(line, refused, stop_reason("model_not_designated")):
        pytest.fail("did not reach the designation guard")
    assert line.numbers()["totals"]["resent"] == 1


def test_expiry_without_a_new_line_request(tmp_path, monkeypatch):
    now = time.time()
    recorder = timing.Recorder()
    path = tmp_path / timing.FILE
    recorder._write(path, [("request", event(now))])
    db = recorder._store(path)
    later = now + 31 * 86400
    monkeypatch.setattr(timing, "time", SimpleNamespace(time=lambda: later, monotonic=time.monotonic))
    timing.read(tmp_path / "projects", "p", later - 30 * 86400)
    count = db.execute("select count(*) from requests").fetchone()[0]
    db.close()
    assert count == 0


def test_sqlite_full_and_locked_then_recovery(tmp_path):
    recorder = timing.Recorder()
    path = tmp_path / timing.FILE
    now = time.time()
    db = recorder._store(path)
    pages = db.execute("pragma page_count").fetchone()[0]
    db.execute(f"pragma max_page_count={pages}")
    recorder._write(path, [("request", event(now, str(n))) for n in range(400)])
    minute, = recorder.missing(path, "p")
    assert minute[0] <= now <= minute[1]
    db = recorder._store(path)
    db.execute("pragma busy_timeout=1")
    with sqlite3.connect(path) as other:
        other.execute("begin immediate")
        recorder._write(path, [("request", event(now))])
    other.close()
    assert recorder.missing(path, "p") == [minute]
    recorder._write(path, [("request", event(now + .5))])
    db = recorder._store(path)
    assert db.execute("select start,end,reason from gaps where project='p'").fetchall() == [minute]
    assert not recorder.missing(path, "p")
    assert db.execute("select count(*) from requests").fetchone() == (1,)
    db.close()


def test_killed_writer_preserves_previous_commit(tmp_path):
    path = tmp_path / timing.FILE
    recorder = timing.Recorder()
    recorder._write(path, [("request", event(time.time()))])
    recorder._store(path).close()
    # Cut the isolated recorder process off after INSERT and before COMMIT.
    code = """
import os, sys, time
from pathlib import Path
from backend import line_timing as timing
timing.Recorder._clean = lambda *_: os._exit(42)
item = dict(id="second", at=time.time(), project="p", key="k", ms=1, deadline=5,
            status=429, body=[], commissioning=False, slotMs=None)
timing.Recorder()._write(Path(sys.argv[1]), [("request", item)])
"""
    assert subprocess.run([sys.executable, "-c", code, str(path)], timeout=30).returncode == 42
    with sqlite3.connect(path) as db:
        assert db.execute("pragma integrity_check").fetchone() == ("ok",)
        assert db.execute("select count(*) from requests").fetchone() == (1,)
    db.close()


@pytest.mark.usefixtures("opened_release")
def test_slow_warning_after_measurement_error_cannot_time_out_the_line(line, monkeypatch):
    release = threading.Event()
    logged = threading.Event()

    def fail(self):
        raise OSError("clock unavailable")

    def slow_warning(*args, **kwargs):
        logged.set()
        release.wait(5)

    monkeypatch.setattr(timing.Observation, "released", fail)
    monkeypatch.setattr(timing, "LOG", SimpleNamespace(warning=slow_warning))
    try:
        response = line.send(timeout=.2)
        assert not logged.is_set()  # nothing is logged on the way to an answer, so nothing can block there
    finally:
        release.set()
        line_inference._executor.submit(lambda: None).result(timeout=10)
    assert response.json()["reasons"] == ["low_confidence"]


def test_tied_arrivals_keep_the_latest_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(timing, "RETENTION_ROWS", 3)
    recorder = timing.Recorder()
    path = tmp_path / timing.FILE
    now = time.time()
    recorder._write(path, [("request", event(now, str(i))) for i in range(4)])
    db = recorder._store(path)
    count = db.execute("select count(*) from requests").fetchone()[0]
    db.close()
    assert count == 3


def test_overflow_recovery(tmp_path, monkeypatch):
    recorder = timing.Recorder()
    recorder.MAX_EVENTS = 2
    recorder.LINGER = 60
    monkeypatch.setattr(timing, "RECORDER", recorder)
    now = time.time()
    path = tmp_path / timing.FILE
    for i in range(5):
        recorder.put(path, "request", event(now, str(i)))
    assert recorder.flush(10)
    kept = timing.read(tmp_path / "projects", "p", 0, now + 1)
    assert len(kept["rows"]) == 2 and "unwritten" in reasons(kept)


@pytest.mark.usefixtures("opened_release")
def test_no_number_claims_what_waiting_would_have_done(line):
    line.send()
    assert not hasattr(timing, "if_waited")
    assert not {"waiting", "slot"} & set(line.numbers())
    with sqlite3.connect(timing.store_path(line.core.state.project_dir)) as db:
        assert db.execute("select slot_ms from requests").fetchone()[0] is not None  # the raw time stays for a replay
    db.close()
