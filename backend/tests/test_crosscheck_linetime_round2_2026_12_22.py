"""Round two: 31 of these probes failed on the version they were written against.

Where a probe allowed "either counted or marked", only the mark is left: losses are not counted any more. A probe that
read from the beginning of time asks for the reason, because such a period is incomplete anyway."""
import asyncio
import csv
import io
import json
import sqlite3
import statistics
import subprocess
import sys
import threading
import time
from contextlib import closing
from types import SimpleNamespace

import httpx
import pytest

from backend import line_timing as T
from backend.api.v2 import line_inference as I, line_response as R, store
from backend.api.v2.decision_reasons import MESSAGES
from backend.tests.test_crosscheck_linetime_2026_12_22 import (  # noqa: F401
    as_pass, event, reader, request, sample, sink, stop_reason, stopped_resend)
from backend.tests.test_line_timing import forget_start, line, reasons  # noqa: F401
from backend.tests.test_operating_model import _project
from backend.tests.test_team_server import ORIGIN, team  # noqa: F401


def fail(*args, **kwargs):
    raise OSError("injected observation failure")


@pytest.fixture
def recorder(monkeypatch):
    rec = T.Recorder()
    monkeypatch.setattr(T, "RECORDER", rec)
    yield rec
    rec.flush(10)
    for db in rec._stores.values():
        db.close()


def valid(response):
    if response.status_code != 200:
        pytest.fail(f"HTTP {response.status_code}")
    return response.json()["reasons"]


@pytest.mark.usefixtures("opened_release")
def test_slot_start_clock(line, monkeypatch):
    def clock():
        if sys._getframe(1).f_code in (line.evaluate.__code__, T.Observation.occupied.__code__):
            fail()
        return time.perf_counter()

    monkeypatch.setattr(T, "time", SimpleNamespace(perf_counter=clock, monotonic=time.monotonic, time=time.time))
    assert valid(line.send()) == ["low_confidence"]


@pytest.mark.usefixtures("opened_release")
def test_warning_lock(line, recorder, monkeypatch):
    held = threading.Event()

    def hold():
        with recorder._ready:
            held.set()
            time.sleep(.6)

    def broken_end(watch):
        thread.start()
        if not held.wait(3):
            pytest.fail("lock was not acquired")
        fail()

    thread = threading.Thread(target=hold)
    monkeypatch.setattr(T.Observation, "released", broken_end)
    result = valid(line.send(timeout=.2))
    thread.join(5)
    I._executor.submit(lambda: None).result(timeout=5)
    assert result == ["low_confidence"]


@pytest.mark.usefixtures("opened_release")
def test_admit_failure(line, monkeypatch):
    monkeypatch.setattr(T, "admit", fail)
    if valid(line.send()) != ["low_confidence"]:
        pytest.fail("no line answer")
    assert reasons(line.numbers()) == ["unwritten"]


def test_round_after_deciding(tmp_path, monkeypatch):
    req = request(time.time())
    req.query_params = {"timeoutSeconds": "1"}
    events = []
    clock = iter([0, .01, 1.0000004])
    monkeypatch.setattr(T, "time", SimpleNamespace(perf_counter=lambda: next(clock)))
    monkeypatch.setattr(T, "RECORDER", SimpleNamespace(put=lambda path, kind, row: events.append(row)))
    send = T.observe(req, sink, tmp_path, "p")
    T.admit(req, 200, "k")
    req.state.line_timing.engine = "judged"
    asyncio.run(send(dict(type="http.response.start", status=200)))
    asyncio.run(send(dict(type="http.response.body", body=b'{"reasons":["OK"]}')))
    assert T.is_late(events[0])


def test_unlisted_reason_collides_after_switch():
    observed = T.evaluated(dict(modelVerdict="REVIEW", reasons=["judged"]))
    assert T.classify(200, dict(reasons=["model_not_designated"]), engine=observed)[0] == "failed"


@pytest.mark.usefixtures("opened_release")
def test_busy_during_rule_change(line, monkeypatch):
    project = _project(line.core, line.pid)
    save = I.record_line

    def switched(*args, **kwargs):
        with store.transaction(project) as state:
            state["passRuleRevision"] = state.get("passRuleRevision", 0) + 1
        return save(*args, **kwargs)

    monkeypatch.setattr(I, "record_line", switched)
    if not I._slot.acquire(blocking=False):
        pytest.fail("slot unavailable")
    try:
        if valid(line.send()) != ["pass_rule_changed"]:
            pytest.fail("missed rule change")
    finally:
        I._slot.release()
    out = line.numbers()
    assert (out["totals"] or {}).get("busy") == 1


@pytest.mark.usefixtures("opened_release")
def test_external_rule_change(line, monkeypatch):
    from scripts.rebuild.measure_inspection_throughput import line_row

    project = _project(line.core, line.pid)

    @T.holds_slot
    def broken(request, *_):
        with store.transaction(project) as state:
            state["passRuleRevision"] = state.get("passRuleRevision", 0) + 1
        return dict(verdict="재검", modelVerdict="REVIEW", reasons=["processing_failed"], policyVersion="v")

    monkeypatch.setattr(I, "evaluate", broken)
    reply = line.send()
    if valid(reply) != ["pass_rule_changed"] or line.numbers()["totals"]["failed"] != 1:
        pytest.fail("processing failure was not rewritten")
    assert line_row(0, .01, 5, 200, reply.json())["outcome"] != "judged"


@pytest.mark.usefixtures("opened_release")
def test_prior_version_resend(line, recorder):
    path = T.store_path(line.core.state.project_dir)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""create table requests(id text primary key, at real not null, project text not null,
                   key text not null, ms real not null, deadline real not null, outcome text not null, reason text,
                   commissioning integer not null, slot_at real, slot_ms real) without rowid""")
        db.execute("create table lost(at real not null, project text not null, n integer not null)")
        db.execute("insert into requests values(?,?,?,?,?,?,?,?,?,?,?)",
                   ("prior", time.time() - 20, line.pid, "k", 1, 5, "resent", "pass_rule_changed", 0, None, None))
    valid(line.send())
    csv_reply = reader(line, "viewer").get(line.base + "/line-response?format=csv")
    assert csv_reply.status_code == 200 and csv_reply.headers["X-Record-Count"] == "1"
    assert MESSAGES["pass_rule_changed"] not in csv_reply.text


@pytest.mark.usefixtures("opened_release")
def test_missing_began(line):
    path = T.store_path(line.core.state.project_dir)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("create table lost(at real not null, project text not null, n integer not null)")
        db.execute("insert into lost values(?,?,?)", (time.time() - 10, line.pid, 3))
    out = line.api.get(line.base + "/line-response")
    assert reasons(out.json()) == ["start"]


def test_cycle_epsilon():
    rows = [{"at": 1.8e9 + i * .49999995} for i in range(62)]
    assert T.cycle(rows) < 500


def test_clock_rollback_of_loss(tmp_path, recorder):
    now = time.time()
    recorder.lose(tmp_path / T.FILE, "p", now + 300)
    kept = T.read(tmp_path / "projects", "p", now - 3600, now)
    assert "clock" in reasons(kept)


@pytest.mark.parametrize("spread", [.3, 90])
def test_loss_windows(tmp_path, recorder, spread):
    edge = int(time.time() // 3600) * 3600 - 1800
    path = tmp_path / T.FILE
    for at in (edge + .5 - spread, edge + .5 + spread):
        recorder.lose(path, "p", at)
    recorder.flush()
    forget_start(path)
    for since, until in ((edge + .5, None), (edge - 600, edge + .5 - spread), (edge + .5 + spread, None)):
        assert reasons(T.read(tmp_path / "projects", "p", since, until)) == ["unwritten"]
    # Whole minutes are marked, and nothing beside them.
    assert reasons(T.read(tmp_path / "projects", "p", edge - 600, edge - 121)) == []
    assert reasons(T.read(tmp_path / "projects", "p", edge + 181)) == []


def test_log_failure_on_full_disk(tmp_path, recorder, monkeypatch):
    monkeypatch.setattr(recorder, "_store", fail)
    monkeypatch.setattr(T, "LOG", SimpleNamespace(warning=lambda *a, **kw: None if kw.get("exc_info") else fail()))
    recorder.put(tmp_path / T.FILE, "request", event(time.time()))
    kept = T.read(tmp_path / "projects", "p", 0, time.time() + 1)
    assert {"unwritten", "writing"} <= set(reasons(kept))
    assert recorder.missing(tmp_path / T.FILE, "p")


@pytest.mark.usefixtures("opened_release")
def test_lost_commissioning(line, recorder):
    valid(line.send())
    line.numbers()
    recorder.MAX_EVENTS = 0
    valid(line.send(params={"commissioningRun": "0" * 16}))
    assert reasons(line.numbers()) == ["unwritten"] and line.numbers()["totals"]["requests"] is None


def test_retention_edge(tmp_path, recorder, monkeypatch):
    monkeypatch.setattr(T, "RETENTION_ROWS", 1)
    at = time.time() - 30
    recorder._write(tmp_path / T.FILE, [
        ("request", dict(event(at), id="a")),
        ("request", dict(event(at), id="b", engine="judged", status=200, body=[b'{"reasons":["OK"]}'])),
    ])
    kept = T.read(tmp_path / "projects", "p", at)
    assert "expired" in reasons(kept)


@pytest.mark.usefixtures("opened_release")
def test_partial_csv(line, recorder, monkeypatch):
    monkeypatch.setattr(T, "RETENTION_ROWS", 1)
    now = time.time()
    path = T.store_path(line.core.state.project_dir)
    recorder._write(path, [("request", event(now - 400, project=line.pid)),
                           ("request", dict(event(now - 5, project=line.pid), engine="judged",
                                            status=200, body=[b'{"reasons":["OK"]}']))])
    if line.numbers()["totals"]["judged"] != 1:
        pytest.fail("no retained judgement")
    result = line.api.get(line.base + "/line-response?format=csv")
    rows = list(csv.reader(io.StringIO(result.content.decode("utf-8-sig"))))
    assert [row[3] for row in rows[2:]] == [R.INCOMPLETE_LABELS["expired"]] and rows[2][10]


def test_installation_excludes_second_server(tmp_path, recorder):
    from backend.team_restore import data_lock

    path = tmp_path / T.FILE
    recorder._write(path, [("request", event(time.time()))])
    with recorder._ready, data_lock(tmp_path):
        recorder.lose(path, "p", time.time())
        code = """
import sys
from pathlib import Path
from backend import line_timing as T
from backend.team_restore import data_lock
try:
    with data_lock(Path(sys.argv[1]).parent):
        raise RuntimeError("second instance allowed")
except ValueError:
    print("excluded")
s = T.read(sys.argv[1], "p", 0)
print("independent reader sees warning:", bool(s["incomplete"]))
"""
        result = subprocess.check_output([sys.executable, "-c", code, str(tmp_path / "projects")], timeout=15)
    print(result.decode())
    assert result.startswith(b"excluded")


@pytest.mark.parametrize("mode", ["crash", "readonly", "slow_exit", "last_write_failed"])
def test_restart(tmp_path, mode, recorder):
    code = """
import os, sys, time
from pathlib import Path
from backend import line_timing as T
r = T.RECORDER
path = Path(sys.argv[1])
mode = sys.argv[2]
def entry(key):
    return dict(id=key, at=time.time(), project="p", key="k", ms=1, deadline=5,
                commissioning=False, status=429, body=[], slotMs=None)
r._write(path, [("request", entry("first"))])
db = r._store(path)
if mode == "slow_exit":
    get = r._store
    r._store = lambda path: (time.sleep(4), get(path))[1]
    r.put(path, "request", entry("last"))
else:
    db.execute("pragma query_only=on")
    if mode == "last_write_failed":
        r.put(path, "request", entry("last"))
    else:
        r._write(path, [("request", entry("last"))])
        if not r.missing(path, "p"):
            raise RuntimeError("missing fault")
        if mode == "crash":
            os._exit(42)
        r._store = lambda path: (_ for _ in ()).throw(PermissionError())
"""
    proc = subprocess.run([sys.executable, "-c", code, str(tmp_path / T.FILE), mode], timeout=15)
    if proc.returncode != (42 if mode == "crash" else 0):
        pytest.fail("unexpected subprocess termination")
    # Finish the new recorder's first open before asking for the restart reason.
    # A read while that transaction is pending can only promise "writing".
    recorder._store(tmp_path / T.FILE)
    assert "stopped" in reasons(T.read(tmp_path / "projects", "p", 0))


def assistant(line, monkeypatch, fmt):
    runtime = line.app.state.assistant
    monkeypatch.setattr(runtime, "event", lambda *a, **kw: None)

    async def invoke():
        def serve(req):
            # The answer of the synchronous test client as one an asynchronous client can read.
            answer = line.api.get(str(req.url))
            return httpx.Response(answer.status_code, content=answer.content,
                                  headers={"content-type": answer.headers["content-type"]})

        async with httpx.AsyncClient(base_url=ORIGIN, transport=httpx.MockTransport(serve)) as client:
            run = dict(project=line.pid, labels={}, actor="reader", usage=0, admin=True, client=client)
            return await runtime.invoke(run, "line_response", dict(project_id=line.pid, format=fmt))
    return asyncio.run(invoke())


@pytest.mark.usefixtures("opened_release")
def test_assistant_receives_warning(line, recorder, monkeypatch):
    valid(line.send())
    path = T.store_path(line.core.state.project_dir)
    recorder.lose(path, line.pid, time.time())
    if reasons(line.numbers()) != ["unwritten"]:
        pytest.fail("loss not injected")
    monkeypatch.setattr(recorder, "flush", lambda *a, **kw: False)
    shown = assistant(line, monkeypatch, "json")
    assert reasons(shown) == ["unwritten", "writing"]
    assert shown["totals"]["requests"] is None and shown["totals"]["judged"] == 1
    assert "=1+1" not in json.dumps(shown, ensure_ascii=False)  # the name of the line stays on the server


@pytest.mark.usefixtures("opened_release")
def test_assistant_csv(line, monkeypatch):
    assert assistant(line, monkeypatch, "csv") == {"downloadReady": True}


def test_retired_estimate_and_assumed_csv():
    from backend.assistant.tool_help import HELP
    from scripts.rebuild.measure_inspection_throughput import response_report, line_row

    rows = [sample(1, deadline=None, ms=550), sample(2, deadline=.6, ms=550)]
    data = R._csv(rows, {}, assumed=.5, incomplete=[dict(start=1, end=2, reason="writing")]).body.decode("utf-8-sig")
    header, bare, explicit, warning = csv.reader(io.StringIO(data))
    assert bare[3:7] == ["늦게 판정", "550", "", "0.5"]
    assert explicit[3:7] == ["제시간에 판정", "550", "0.6", ""]
    assert warning[3] == R.INCOMPLETE_LABELS["writing"]
    output = response_report([line_row(0, .1, 5, 429, {})], 0)
    assert output["refused429"] == 1 and output["limited"] is None
    for surface in (json.dumps(R.LineResponse.model_json_schema()), HELP["line_response"], str(header), str(output)):
        for removed in ("waiting", "wouldFit", "wouldReach", "displaced", "waitMedianMs", "기다렸다면", "추정"):
            assert removed not in surface


@pytest.mark.usefixtures("opened_release")
def test_roles_empty_incomplete_and_resend(line, monkeypatch, recorder, stop_reason):
    path = line.base + "/line-response"
    for role in ("admin", "manager", "team", "labeller", "inspector", "viewer", None):
        client = reader(line, role)
        for fmt in ("json", "csv"):
            empty = client.get(path, params={"format": fmt})
            if role:
                assert empty.status_code == 200
                if fmt == "json":
                    assert empty.json()["state"] == "none"
                else:
                    assert empty.headers["X-Record-Count"] == "0"
            else:
                assert empty.status_code in (403, 404)
    valid(line.send(request_key="resend", timeout=None))
    monkeypatch.setattr(I, "current_answer", lambda p, first, **kw: as_pass(first, normalRevision=99))   # not the project's
    refusal = line.send(request_key="resend", timeout=None)
    reason = stop_reason("normal_label_changed")
    assert stopped_resend(line, refusal, reason)
    forget_start(T.store_path(line.core.state.project_dir))
    monkeypatch.setattr(recorder, "flush", lambda *a, **kw: False)
    for role in ("admin", "manager", "team", "labeller", "inspector", "viewer", None):
        client = reader(line, role)
        for fmt in ("json", "csv"):
            out = client.get(path, params={"format": fmt})
            if not role:
                assert out.status_code in (403, 404)
                continue
            assert out.status_code == 200
            assert not any(secret in out.text for secret in ("normal_label_changed", MESSAGES["normal_label_changed"],
                                                             "low_confidence", "합격", "불합격"))
            assert reason not in out.text and MESSAGES[reason] not in out.text
            if fmt == "json":
                body = out.json()
                assert body["totals"]["resent"] == 1 and reasons(body) == ["writing"]
            else:
                header, _, resent, warning = csv.reader(io.StringIO(out.content.decode("utf-8-sig")))
                assert len(header) == 11 and resent[3] == "재전송" and not resent[9]
                assert warning[3] == R.INCOMPLETE_LABELS["writing"]


@pytest.mark.usefixtures("opened_release")
def test_line_under_storage_faults(line, recorder, monkeypatch):
    """Paired requests through the team application, with the evaluator stub of the author's fixture."""
    path = T.store_path(line.core.state.project_dir)
    recorder.LINGER = 0
    valid(line.send())
    assert recorder.flush()
    original = recorder._store
    for mode in ("locked", "full", "missing", "slow", "stalled"):
        released = threading.Event()
        entered = threading.Event()
        errors = []
        plain, observed = [], []

        def storage(where):
            entered.set()
            if mode == "missing":
                raise FileNotFoundError()
            if mode == "slow":
                time.sleep(.35)
            if mode == "stalled":
                released.wait(10)
            db = original(where)
            if mode == "locked":
                db.execute("pragma busy_timeout=10")
            if mode == "full":
                pages = db.execute("pragma page_count").fetchone()[0]
                db.execute(f"pragma max_page_count={pages}")
                # Exhaust the remaining free space on this test connection only.
                with db:
                    db.execute("create table padding as select zeroblob(1000000) as n")
            return db

        def log(text, *args, **kwargs):
            errors.append(text)

        def measure(values):
            start = time.perf_counter()
            answer = line.send(timeout=1)
            values.append(1000 * (time.perf_counter() - start))
            return answer.status_code, answer.json()["verdict"], valid(answer)

        with monkeypatch.context() as patch, closing(sqlite3.connect(path)) as other:
            patch.setattr(recorder, "_store", storage)
            patch.setattr(T, "LOG", SimpleNamespace(warning=log))
            if mode == "locked":
                other.execute("begin immediate")
            try:
                for i in range(6):
                    with monkeypatch.context() as off:
                        off.setattr(T, "observe", lambda request, send, *a: send)
                        off.setattr(T, "admit", lambda *a: None)
                        control = measure(plain)
                    assert measure(observed) == control == (200, "재검", ["low_confidence"])
                    assert entered.wait(5)
                if mode in ("full", "locked", "missing"):
                    recorder.flush(5)
                    assert errors and recorder.missing(path, line.pid)
            finally:
                released.set()
                other.rollback()
        assert recorder.flush(10)
        print(mode, "off/on median, max, paired median delta (ms)",
              *(round(v, 3) for v in (statistics.median(plain), statistics.median(observed), max(plain),
                                     max(observed), statistics.median(b - a for a, b in zip(plain, observed)))))
        # Start the next condition with nothing left in memory.
        assert not recorder.missing(path, line.pid)


@pytest.mark.usefixtures("opened_release")
def test_mid_minute_retention(line, monkeypatch, recorder):
    now = time.time()
    monkeypatch.setattr(R, "time", SimpleNamespace(time=lambda: now))
    monkeypatch.setattr(T, "RETENTION_ROWS", 1)
    recorder._write(T.store_path(line.core.state.project_dir), [
        ("request", event(now - 3570, project=line.pid)),
        ("request", dict(event(now - 1, project=line.pid), status=200, body=[b'{"reasons":["OK"]}'], engine="judged")),
    ])
    out = line.numbers(hours=1)
    assert reasons(out) == ["expired"] and out["totals"]["requests"] is None


def test_idle_retry(tmp_path, recorder, monkeypatch):
    path = tmp_path / T.FILE
    recorder.LINGER = .04
    recorder.put(path, "request", event(time.time()))
    assert recorder.flush()
    recorder.lose(path, "p", time.time())
    time.sleep(.4)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("select count(*) from gaps where project='p' and reason='unwritten'").fetchone()[0] == 1


def test_dead_thread_and_ordinary_loss_retry(tmp_path, recorder):
    stopped = threading.Thread(target=lambda: None)
    stopped.start()
    stopped.join()
    recorder._thread = stopped
    recorder.lose(tmp_path / T.FILE, "p", time.time())
    assert recorder.flush(10) and not recorder.missing(tmp_path / T.FILE, "p")
    assert recorder._thread is not stopped and recorder._thread.is_alive()
    with closing(sqlite3.connect(tmp_path / T.FILE)) as db:
        assert db.execute("select count(*) from gaps where project='p' and reason='unwritten'").fetchone()[0] == 1


def test_thread_constructor(tmp_path, recorder, monkeypatch):
    req = request(time.time())
    projects = tmp_path / "projects"
    send = T.observe(req, sink, projects, "p")
    T.admit(req, 429, "k")
    with monkeypatch.context() as patch:
        patch.setattr(T, "threading", SimpleNamespace(Thread=fail))
        # Nothing on the way to an answer starts a thread.
        asyncio.run(send(dict(type="http.response.start", status=429)))
        asyncio.run(send(dict(type="http.response.body", body=b"{}")))
    kept = T.read(projects, "p", 0, time.time() + 1)
    assert len(kept["rows"]) == 1 and "unwritten" not in reasons(kept)


def test_readonly_expiry(tmp_path, recorder):
    now = time.time()
    path = tmp_path / T.FILE
    recorder._write(path, [("request", event(now))])
    db = recorder._store(path)
    with db:
        db.execute("update requests set at=?", (now - 32 * 86400,))
    db.execute("pragma query_only=on")
    kept = T.read(tmp_path / "projects", "p", now - 3600, now - 60)
    with closing(sqlite3.connect(path)) as check:
        assert "writing" in reasons(kept) and check.execute("select count(*) from requests").fetchone()[0]


def test_arrival_during_read(tmp_path, recorder, monkeypatch):
    now = time.time()
    path = tmp_path / T.FILE
    recorder._write(path, [("request", event(now - 4))])
    flush = recorder.flush

    def after_flush(**kw):
        done = flush(**kw)
        recorder.put(path, "request", event(now - 1))
        return done

    with recorder._ready, monkeypatch.context() as patch:
        patch.setattr(recorder, "flush", after_flush)
        kept = T.read(tmp_path / "projects", "p", now - 10, now)
    assert "writing" in reasons(kept)
    # Without an end the reader takes the settled part, and there nothing is missing.
    assert T.read(tmp_path / "projects", "p", now - 10)["until"] <= time.time() - T.SETTLE


@pytest.mark.usefixtures("opened_release")
def test_upload_cancelled(line):
    async def cancel():
        raise asyncio.CancelledError()

    scope = dict(type="http", asgi={"version": "3.0"}, method="POST", scheme="https", http_version="1.1",
                 path=line.base + "/models/operating/infer", query_string=b"",
                 headers=[(b"authorization", ("Bearer " + line.key).encode()), (b"content-length", b"100")])
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(line.app(scope, cancel, sink))
    if not scope["state"].get("line_key_id"):
        pytest.fail("cancelled before admission")
    assert reasons(line.numbers()) == ["cut"]


def test_replay_rounding(capsys):
    from scripts.rebuild.measure_inspection_throughput import line_row, print_response, response_report

    result = dict(policyVersion="v", reasons=["NG"], verdict="불합격")
    rows = [line_row(i, .1, 1, 200, result) for i in range(2000)]
    rows.append(line_row(2000, 1.1, 1, 200, result))
    print_response(response_report(rows, 0))
    assert "2000/2001 (99.9%)" in capsys.readouterr().out


@pytest.mark.usefixtures("opened_release")
def test_previous_note_stalls_other_answer(line, recorder, monkeypatch):
    from backend.tests.test_api_v2 import png

    def run(observe):
        evaluating = threading.Event()
        finish = threading.Event()
        held = threading.Event()
        arrived = threading.Event()
        let_go = threading.Event()

        def inside():
            evaluating.set()
            finish.wait(3)

        def stall():
            with recorder._ready:
                held.set()
                time.sleep(.6)
                arrived.wait(5)  # however slow the server is: only an answer that waits for the lock comes after it
                let_go.set()

        line.act.during = inside

        async def serve():
            prior = request(time.time())
            send = T.observe(prior, sink, line.core.state.project_dir, line.pid) if observe else sink
            if observe:
                T.admit(prior, 429, "k")
            await send(dict(type="http.response.start", status=429))
            async with httpx.AsyncClient(base_url=ORIGIN, transport=httpx.ASGITransport(app=line.app)) as client:
                start = time.perf_counter()
                task = asyncio.create_task(client.post(
                    line.base + "/models/operating/infer?timeoutSeconds=30",
                    headers={"Authorization": "Bearer " + line.key},
                    files={"file": ("probe.png", png(), "image/png")}))
                if not await asyncio.to_thread(evaluating.wait, 5):
                    pytest.fail("second evaluation never began")
                thread = threading.Thread(target=stall)
                thread.start()
                if not held.wait(3):
                    pytest.fail("failed to stall writer")
                finish.set()
                await send(dict(type="http.response.body", body=b"{}"))
                response = await task
                elapsed = time.perf_counter() - start
                while_held = not let_go.is_set()
                arrived.set()
                thread.join(5)
                if valid(response) != ["low_confidence"]:
                    pytest.fail("unexpected verdict")
                return elapsed, while_held

        with monkeypatch.context() as patch:
            if not observe:
                patch.setattr(T, "observe", lambda request, send, *a: send)
                patch.setattr(T, "admit", lambda *a: None)
            return asyncio.run(serve())

    valid(line.send())
    recorder.flush()
    (off, _), (on, while_held) = run(False), run(True)
    print("shared loop off/on (ms)", round(1000 * off, 3), round(1000 * on, 3))
    assert while_held, "the answer came only after the writer let go of the lock"
    assert on < off + .3  # half of the time for which the writer holds the lock at least
