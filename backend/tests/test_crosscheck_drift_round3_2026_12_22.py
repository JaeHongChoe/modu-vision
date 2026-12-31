"""Round three. A strict xfail catches only the unsafe observation, never a setup error."""
import json
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import pytest

from backend.api.v2 import decision_records as ledger, drift_gate, drift_watch as watch, field_evidence as field
from backend.api.v2 import inspection, line_answers, line_inference, store
from backend.tests import drift_seed
from backend.tests.photo_shown import settled_line
from backend.tests.test_api_v2 import png, server  # noqa: F401
from backend.tests.test_crosscheck_drift_2026_12_20 import Unsafe, require, verified_classifier
from backend.tests.test_crosscheck_drift_round2_2026_12_22 import defect, place, release
from backend.tests.test_crosscheck_paths import shade, until, watching  # noqa: F401
from backend.tests.test_crosscheck_verdict import goodbad, model_pass, passed, stand_in, terminal, upload
from backend.tests.test_drift_hold_paths import stored_allowance
from backend.tests.test_drift_watch import _operating_project, _rows, _save
from backend.tests.test_field_evidence import config, confirm, inspect, opened, seed_catches
from backend.tests.test_review_claude_drift_2026_12_22 import earn, in_pass_folder, records, reference, suspected
from backend.tests.test_team_server import login, team  # noqa: F401

# "line_passes": the pass path of a line, which the product does not release yet
pytestmark = pytest.mark.usefixtures("opened_release", "real_watch", "line_passes")


def stopped(reply):
    """No pass went out: refused, or told as a re-check (what the line route answers since 2026-12-22)."""
    if reply.status_code == 409:   # the request belongs to another line key
        return reply.json()["code"] == "idempotency_conflict"
    return reply.raise_for_status().json()["verdict"] == "재검"


def ready(project, monkeypatch):
    stored_allowance(monkeypatch)
    reference(project)
    earn(project, "folder:cam", "run")


def stop_watching(project, event, monkeypatch):
    if event == "ended":
        ended = threading.Event()
        ended.set()
        monkeypatch.setattr(watch, "_ENDED", ended)
    elif event == "waiting":
        drift_seed.found(project)
    else:
        with store.transaction(project) as state:
            if event == "baseline":
                state.pop(watch.REFERENCE)
            else:
                state[watch.HOLDS] = "?"


# T1: a finished result is published without a usable watch or hold number
@pytest.mark.parametrize("event", ["waiting", "baseline", "number", "released", "ended"])
def test_finished_copy(watching, monkeypatch, event):  # noqa: F811
    api, base, project, _, _, copies = watching
    # This test supplies the full window and the change during copying. An intervening
    # service look at the empty ledger would supersede earn() before its confirmation lands.
    monkeypatch.setattr(watch, "tick", lambda *args, **kwargs: None)
    ready(project, monkeypatch)
    assert watch.unwatched(store.metadata(project)[0], "model", "run") is None
    run = upload(api, base, ["a.png"])
    terminal(api, run)
    assert passed(api, run) == 1
    copy = inspection.copy_file

    def during(*args):
        written = copy(*args)
        if event == "released":
            place(project)
            release(api, base)
        else:
            stop_watching(project, event, monkeypatch)
        return written

    monkeypatch.setattr(inspection, "copy_file", during)
    reply = api.post(run + "/copy", json={"folder": "sorted"})
    assert reply.status_code in (200, 409), reply.text
    assert watch.unwatched(store.metadata(project)[0], "model", "run")
    require(not in_pass_folder(copies.folder), (event, reply.status_code, in_pass_folder(copies.folder)))


# T2: a live copy checks the hold number alone
@pytest.mark.parametrize("event", ["waiting", "baseline", "ended"])
def test_live_copy(watching, monkeypatch, event):  # noqa: F811
    api, _, project, start, drop, copies = watching
    ready(project, monkeypatch)
    run = start()
    copy = inspection.copy_file

    def during(*args):
        written = copy(*args)
        stop_watching(project, event, monkeypatch)
        return written

    monkeypatch.setattr(inspection, "copy_file", during)
    drop("candidate.png", 147)
    until(lambda: copies())
    assert watch.unwatched(store.metadata(project)[0], "model", "folder:cam")
    require("합격" not in copies() and not passed(api, run), copies())


def line(team, monkeypatch):
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "라인")
    verified_classifier(project, monkeypatch)
    reference(project)
    keys = [api.post(base + "/inference-keys", json=dict(name=name)).json() for name in ("하나", "둘")]
    streams = ["line:" + key["id"] for key in keys]
    earn(project, streams[0])
    api.cookies.clear()

    def send(index=0, name="first", part=True):
        return api.post(base + "/models/operating/infer", files={"file": (name + ".png", png(), "image/png")},
                        headers={"Authorization": "Bearer " + keys[index]["key"], "Idempotency-Key": name},
                        params=dict(partId=name) if part else {})
    return api, base, project, streams, send


# T3: the line has already read the mark when the hold starts waiting
def test_waiting_during_line_commit(team, monkeypatch):  # noqa: F811
    _, _, project, _, send = line(team, monkeypatch)
    save = ledger.save
    directory = store.v2_dir(project)
    with ledger.connection(directory) as db:
        for row in _rows(92, "lighting", 200, datetime.now(timezone.utc)):
            ledger.save(db, dict(row, modelId="model", project=project["id"]))
    watch.position(directory)

    def before_save(db, item, **kwargs):
        if item.get("source") == "api":
            # A separate thread reads the committed severe window while the line owns the lock.
            with ThreadPoolExecutor(max_workers=1) as pool, pytest.raises(watch.Busy):
                pool.submit(watch.tick, directory, force=True).result(timeout=10)
            assert drift_seed.pending(project)
        save(db, item, **kwargs)

    monkeypatch.setattr(ledger, "save", before_save)
    reply = send()
    reply.raise_for_status()
    assert drift_seed.pending(project)
    require(reply.json()["verdict"] != "합격", reply.json()["verdict"])


# T4: a retry can borrow another line's earned window after a release
def test_replay_on_another_key(team, monkeypatch):  # noqa: F811
    api, base, project, streams, send = line(team, monkeypatch)
    assert send().json()["verdict"] == "합격"
    place(project)
    api.headers.update(login(api, "admin"))
    release(api, base)
    api.cookies.clear()
    earn(project, streams[1])
    assert stopped(send())
    reply = send(1)
    require(stopped(reply), reply.text)


def test_rotated_key(team, monkeypatch):  # noqa: F811
    _, _, _, _, send = line(team, monkeypatch)
    assert send().json()["verdict"] == "합격"
    assert stopped(send(1))
    assert send(1, "other").json()["verdict"] == "재검"


def pending(project):
    directory = store.v2_dir(project)
    with ledger.connection(directory) as db:
        for row in _rows(92, "lighting", 200, datetime.now(timezone.utc)):
            ledger.save(db, dict(row, modelId="model", project=project["id"]))
    with store.project_lock(project), ThreadPoolExecutor(max_workers=1) as pool:
        with pytest.raises(watch.Busy):
            pool.submit(watch.tick, directory, force=True).result(timeout=10)
    assert drift_seed.pending(project) and not watch.held(store.metadata(project)[0], "model")


# T5: a severe assessment waiting for the lock can vanish before storage
@pytest.mark.parametrize("event", ["restart", "other-project", "next-window"])
def test_pending_lost(server, monkeypatch, event):  # noqa: F811
    app, api = server
    stand_in(monkeypatch, model_pass)
    _, base, project = goodbad(app, api, "대기")
    ready(project, monkeypatch)
    pending(project)
    directory = store.v2_dir(project)
    if event == "restart":
        # A new interpreter has neither the pending mark nor the previous tick cache.
        drift_seed.restart(monkeypatch)
    elif event == "other-project":
        _, _, other = goodbad(app, api, "별도")
        ready(other, monkeypatch)
        with ledger.connection(store.v2_dir(other)):
            pass
        watch.tick(store.v2_dir(other), force=True)
    else:
        with ledger.connection(directory) as db:
            for row in _rows(21, "none", 200, datetime.now(timezone.utc)):
                ledger.save(db, dict(row, modelId="model", project=project["id"]))
        assert watch.tick(directory, force=True)["level"] == 0
    run = upload(api, base, ["next.png"])
    terminal(api, run)
    require(passed(api, run) == 0, (event, drift_seed.pending(project), passed(api, run)))


# T6: a new registered folder inherits the old folder's window by name
@pytest.mark.parametrize("change", ["rename", "remove"])
def test_reuse_folder_name(team, tmp_path_factory, monkeypatch, change):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "새 입력")
    stand_in(monkeypatch, model_pass)
    folders = "/api/v2/server/inspection-folders"
    root = tmp_path_factory.mktemp("inputs")
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(root))

    def register(path):
        path.mkdir()
        reply = api.post(folders, json=dict(name="cam", input=str(path)))
        reply.raise_for_status()
        return reply.json()["id"]

    original = register(root / "old")
    ready(project, monkeypatch)
    if change == "rename":
        api.patch(folders + "/" + original, json=dict(name="old")).raise_for_status()
    else:
        api.delete(folders + "/" + original).raise_for_status()
    assert register(root / "fresh") != original
    (root / "fresh" / "first.png").write_bytes(shade(132))
    reply = api.post(base + "/models/model/inspections/folder", json=dict(folder="cam"))
    reply.raise_for_status()
    run = base + "/inspections/" + reply.json()["id"]
    assert terminal(api, run)["processed"] == 1
    require(not passed(api, run), (change, passed(api, run)))


# T7: a line earns automatic passes for the single-photo upload endpoint
def test_predict_uses_another_input(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, project = goodbad(app, api, "한 장")
    verified_classifier(project, monkeypatch)
    reference(project)
    earn(project, "line:other")
    assert watch.unwatched(store.metadata(project)[0], "model", "run") == watch.COLLECTING
    reply = api.post(base + "/models/model/predict", files={"file": ("part.png", png(), "image/png")})
    reply.raise_for_status()
    require(reply.json()["verdict"] != "OK", reply.json()["verdict"])


# T8: a defect discovered after releasing a recalled line pass is not charged
def test_miss_after_recall(team, monkeypatch):  # noqa: F811
    api, base, project, streams, send = line(team, monkeypatch)
    first = send().json()
    assert first["verdict"] == "합격" and first["fieldAssignment"]["automaticPass"]
    suspected(project, first["time"], streams[0])
    api.headers.update(login(api, "admin"))
    api.post(base + "/drift/watch/recheck", json=dict(holdId="incident")).raise_for_status()
    release(api, base)
    reply = api.put(base + "/line-decisions/" + first["decisionId"] + "/confirmation",
                    json=dict(revision=0, verdict="NG"))
    reply.raise_for_status()
    assert reply.json()["verdict"] == "불합격"
    with ledger.connection(store.v2_dir(project)) as db:
        totals = field.read(db, first["fieldAssignment"]["key"])
        require(totals["missed"] == 1, (totals["missed"], totals["observedPassMiss"]))


# T9: interruption between recalls commits a withdrawal without a manager audit
def test_interrupted_recall(team, monkeypatch):  # noqa: F811
    from backend.api.v2 import carried

    api, base, project, streams, send = line(team, monkeypatch)
    first = send().json()
    second = send(name="second").json()
    assert first["verdict"] == second["verdict"] == "합격"
    suspected(project, first["time"], streams[0])
    api.headers.update(login(api, "admin"))
    url = base + "/drift/watch/recheck"
    original = carried.withdraw
    calls = []

    def interrupt(*args, **kwargs):
        calls.append(1)
        if len(calls) == 2:
            raise InterruptedError("stop after first commit")
        return original(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(carried, "withdraw", interrupt)
        try:
            reply = api.post(url, json=dict(holdId="incident"))
        except InterruptedError:
            pass
        else:
            assert reply.status_code >= 500
    assert len(calls) == 2
    api.post(url, json=dict(holdId="incident")).raise_for_status()
    recalled = [r for r in records(project) if (r.get("sourceDecisionChanged") or {}).get("reason") == "drift_recheck"]
    assert len(recalled) == 2
    audit = [e for e in store.metadata(project)[0]["accessHistory"] if e["event"] == "drift_recheck"]
    require(sum(e["photos"] for e in audit) == len(recalled), [e["photos"] for e in audit])


# T10: an empty retry attributes the previous manager's work to another person
def test_recheck_attribution():
    from types import SimpleNamespace

    state = dict(activeModelId="m")
    watch.place(state, "m", holdId="one")

    def action(actor, count):
        request = SimpleNamespace(state=SimpleNamespace(team_actor=dict(username=actor)))
        watch.rechecked(state, request, count, "one")
    action("first", 2)
    first = dict(state[watch.HOLD]["recheck"])
    action("second", 0)
    assert len(state["accessHistory"]) == 1
    require(state[watch.HOLD]["recheck"] == first, state[watch.HOLD]["recheck"])


# T11: once an audit stop clears, the entire source rule drops out of the other bound
def test_recovered_audit_hides_held_miss(tmp_path):
    with ledger.connection(tmp_path) as db:
        source = opened(db)
        other = opened(db, threshold=.7, prefix="b")
        # Enough independent catches to outweigh two misses on the source rule alone.
        seed_catches(db, source, 80, "c")
        held = inspect(db, dict(source, storedPassHeld=True, percent=0), "held", passed=True, score=.95)
        confirm(db, held, "NG")
        assert field.permission(other, field.read(db, other["key"]))["reviewAllNormal"]
        audit = inspect(db, source, "audit", passed=True, score=.99)
        assert audit["fieldAssignment"]["stream"] == "audit"
        confirm(db, audit, "NG")
        assert field.read(db, source["key"])["missed"] == 2
        gate = field.permission(other, field.read(db, other["key"]))
        require(gate["reviewAllNormal"] and gate["independentMisses"] >= 1, gate)


# T12 is withdrawn: these are two decision records, and nothing the server knows tells them from two parts (a number
# comes back, a photo can be sent twice). A miss is one per record, which here holds more and never opens a gate.
@defect("T12: the same physical part is counted more than once across cutoffs")
def test_same_miss_two_cutoffs(tmp_path):
    with ledger.connection(tmp_path) as db:
        for i, cutoff in enumerate((.8, .7)):
            cfg = field.configuration("m", dict(threshold=cutoff, missRateUpper95=None), {})
            item = inspect(db, cfg, str(i), group="same", digest="same", passed=True, score=.95)
            confirm(db, item, "NG")
        gate = field.permission(cfg, field.read(db, cfg["key"]))
        require(gate["independentMisses"] == 1, gate)


def test_miss_bound_and_corrections(tmp_path):
    with ledger.connection(tmp_path) as db:
        cfg = config()
        assert field.needed(0, 0, .05) == 97
        assert field.needed(1, 1, .05) == 126
        for misses, total in [(0, 97), (1, 127)]:
            for n in (total - 1, total):
                assert (field.upper95(misses, n) <= .05) == (n == total)
                assert ((.4 ** misses) * (.98 / .95) ** (n - misses) >= 20) == (n == total)
        item = inspect(db, cfg, "a", passed=True, score=.96)
        confirm(db, item, "NG")
        key = json.dumps(["m", .99, None, "prospective-v2", "changed"])
        assert field.read(db, key)["_otherMisses"] == 1
        assert field.read(db, config("new")["key"]) == field.empty()
        assert field.summarize([dict(item, needsSecondCheck=True)])["missed"] == 1
        assert field.summarize([item, dict(item, decisionSourceRun="original")])["missed"] == 1
        for verdict in (None, "NG", "OK"):
            confirm(db, item, verdict)
            assert field.read(db, key).get("_otherMisses", 0) == int(verdict == "NG")


# T13: two first readers both try to number the old records
def test_concurrent_upgrade(tmp_path):
    _save(tmp_path, _rows(22, "none", 3))
    ready, start, waiting = threading.Event(), threading.Event(), threading.Event()

    def second():
        with ledger.connection(tmp_path) as db:
            db.set_trace_callback(lambda sql: waiting.set() if sql.lower() == "begin immediate" else None)
            ready.set()
            assert start.wait(5)
            watch.ordered(db, tmp_path)

    with ThreadPoolExecutor(max_workers=1) as pool:
        outcome = pool.submit(second)
        assert ready.wait(5)
        with ledger.connection(tmp_path) as db:
            watch.ordered(db, tmp_path)
            assert db.in_transaction
            start.set()
            assert waiting.wait(5)
        try:
            outcome.result(10)
        except sqlite3.IntegrityError as exc:
            assert "drift_order.id" in str(exc)
            raise Unsafe(str(exc)) from exc
    assert watch.position(tmp_path) == 3


def test_interrupted_upgrade_and_recount(tmp_path, monkeypatch):
    class Stop(Exception):
        pass

    with ledger.connection(tmp_path) as db:
        cfg = config()
        confirm(db, inspect(db, cfg, "a", passed=True, score=.99), "NG")
        db.execute("delete from mes.field_repairs where name=?", (field.RECOUNT_REASON,))
        db.execute("update mes.field_summary set body=?", (json.dumps(field.empty()),))
        db.execute("insert into mes.decisions values(?,?,?)",
                   ("a" * 32 + "-1", "b", json.dumps(dict(source="run", modelId="m"))))
    original = field.recount_withdrawals

    def interrupted(*args):
        original(*args)
        raise Stop

    ledger.forget(tmp_path)   # an upgrade is another process: it has not opened this ledger yet
    with monkeypatch.context() as patch:
        patch.setattr(field, "recount_withdrawals", interrupted)
        with pytest.raises(Stop), ledger.connection(tmp_path):
            pass
    with sqlite3.connect(tmp_path / ledger.FILE) as db:
        assert not db.execute("select * from field_repairs where name=?", (field.RECOUNT_REASON,)).fetchall()
        assert json.loads(db.execute("select body from field_summary").fetchone()[0])["missed"] == 0
    with monkeypatch.context() as patch:
        patch.setattr(watch, "_folder", lambda *_: (_ for _ in ()).throw(Stop()))
        with pytest.raises(Stop):
            watch.number(tmp_path)     # the work of a start or a look; whoever only reads the numbers never does it
    with ledger.connection(tmp_path) as db:
        assert not db.execute("select 1 from mes.sqlite_master where name='drift_order'").fetchall()
    for _ in range(2):
        assert watch.position(tmp_path) == 2
        with ledger.connection(tmp_path) as db:
            assert field.read(db, cfg["key"])["missed"] == 1
            assert db.execute("select count(*) from mes.field_recounts where reason=?",
                              (field.RECOUNT_REASON,)).fetchone()[0] == 1


def test_large_upgrade_with_line(team, monkeypatch):  # noqa: F811
    _, _, project, _, send = line(team, monkeypatch)
    directory = store.v2_dir(project)
    with ledger.connection(directory) as db:
        assert not db.execute("select 1 from mes.sqlite_master where name='drift_order'").fetchone()
        # Real line rows have no run folder to read. Keep the payload small and report this separately.
        db.execute("""with recursive n(i) as (select 1 union all select i+1 from n where i<100000)
            insert into mes.decisions select printf('%032x',i),printf('%09d',i),
            json_object('source','api','modelId','older','lineKey',json_object('id','previous')) from n""")
        n = db.execute("select count(*) from mes.decisions").fetchone()[0]
    entering = threading.Event()
    reserve = line_answers.take_request

    def entered(*args, **kwargs):
        entering.set()
        return reserve(*args, **kwargs)

    monkeypatch.setattr(line_answers, "take_request", entered)
    with ThreadPoolExecutor(max_workers=1) as pool:
        with ledger.connection(directory) as db:
            db.execute("begin immediate")
            reply = pool.submit(send)
            assert entering.wait(10)
            start = time.monotonic()
            watch.ordered(db, directory)
            duration = time.monotonic() - start
            assert not reply.done()
        response = reply.result(20)
        elapsed = time.monotonic() - start
    response.raise_for_status()
    assert watch.position(directory) == watch.position(directory) == n + 1
    print(f"order rows={n} write={duration:.3f}s line={elapsed:.3f}s verdict={response.json()['verdict']}")


# T14: the status calculation fails while a new upload still passes
def test_status_failure(server, monkeypatch):  # noqa: F811
    app, api = server
    stand_in(monkeypatch, model_pass)
    _, base, project = goodbad(app, api, "계산 오류")
    ready(project, monkeypatch)

    def fail(*_):
        raise sqlite3.OperationalError("cannot read")

    monkeypatch.setattr(watch, "evaluate_inputs", fail)
    shown = api.get(base + "/drift/watch").json()
    assert "calculation" in shown["issues"]
    run = upload(api, base, ["next.png"])
    terminal(api, run)
    require(not passed(api, run), (shown["state"], shown["passHold"], passed(api, run)))


# T15: when the ledger is absent, dispatch does not list a formerly cleared project
def test_missing_ledger(server, monkeypatch):  # noqa: F811
    app, api = server
    stand_in(monkeypatch, model_pass)
    _, base, project = goodbad(app, api, "장부 누락")
    stored_allowance(monkeypatch)
    reference(project)
    directory = store.v2_dir(project)
    with ledger.connection(directory) as db:
        for item in _rows(21, "none", 200, datetime.now(timezone.utc)):
            ledger.save(db, dict(item, modelId="model", project=project["id"]))
    assert watch.tick(directory, force=True)["level"] == 0
    assert not watch.unwatched(store.metadata(project)[0], "model", "run")
    (directory / ledger.FILE).rename(directory / "offline.sqlite")
    run = upload(api, base, ["next.png"])
    terminal(api, run)
    watch.tick(directory, force=True)
    require(not passed(api, run),
            (passed(api, run), watch.position(directory)))


# T16: restoring a pre-hold backup restores the earned window too
def test_restore_before_hold(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from backend.team_restore import backup, restore
    from backend.team_server import make_app
    from backend.tests.test_team_server import ORIGIN, PASSWORD

    data, dist, archive = tmp_path / "data", tmp_path / "dist", tmp_path / "archive.tar.gz"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("test", encoding="utf-8")
    data.mkdir()
    app = make_app(data, dist, ORIGIN)
    app.state.accounts.bootstrap("admin", PASSWORD)
    api = TestClient(app, base_url=ORIGIN)
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "복구")
    stand_in(monkeypatch, model_pass)
    stored_allowance(monkeypatch)
    reference(project)
    directory = store.v2_dir(project)
    with ledger.connection(directory) as db:
        for item in _rows(21, "none", 200, datetime.now(timezone.utc)):
            ledger.save(db, dict(item, modelId="model", project=project["id"]))
    watch.tick(directory, force=True)
    assert not watch.unwatched(store.metadata(project)[0], "model", "run")
    backup(data, archive)
    place(project)
    assert watch.held(store.metadata(project)[0], "model")
    target = tmp_path / "restored"
    restore(target, archive)
    restored = make_app(target, dist, ORIGIN)
    client = TestClient(restored, base_url=ORIGIN)
    client.headers.update(login(client, "admin"))
    inspection.recover_watches(restored.state.core)
    until(lambda: not client.get(base + "/start-check").json()["running"], 60)
    run = upload(client, base, ["after.png"])
    terminal(client, run)
    require(not passed(client, run), passed(client, run))


def test_a_backup_taken_before_the_watch_made_its_store_begins_the_window_after_the_restore(tmp_path, monkeypatch):
    """The store comes with the first look after the first decision record. A backup can be taken in between."""
    from fastapi.testclient import TestClient
    from backend.api.routes_project import _load_project_unfenced
    from backend.team_restore import backup, restore
    from backend.team_server import make_app
    from backend.tests.test_team_server import ORIGIN, PASSWORD

    data, dist, archive = tmp_path / "data", tmp_path / "dist", tmp_path / "archive.tar.gz"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("test", encoding="utf-8")
    data.mkdir()
    app = make_app(data, dist, ORIGIN)
    app.state.accounts.bootstrap("admin", PASSWORD)
    api = TestClient(app, base_url=ORIGIN)
    api.headers.update(login(api, "admin"))
    _, _, project = goodbad(app.state.core, api, "복구")
    stand_in(monkeypatch, model_pass)
    stored_allowance(monkeypatch)
    reference(project)
    directory = store.v2_dir(project)

    def record(folder, seed, count):
        with ledger.connection(folder) as db:
            for item in _rows(seed, "none", count, datetime.now(timezone.utc)):
                ledger.save(db, dict(item, modelId="model", project=project["id"]))

    record(directory, 21, 200)
    assert not (directory / drift_gate.FILE).exists()
    backup(data, archive)
    assert not (directory / drift_gate.FILE).exists()
    restore(tmp_path / "restored", archive)

    folder = tmp_path / "restored" / directory.relative_to(data)
    lost = drift_gate.read(folder)["lost"]
    assert lost["cause"] == "restored" and lost["at"]
    restored = _load_project_unfenced(folder.parent)
    last = watch.position(folder)
    assert last >= 200
    watch.tick(folder, force=True)
    state = store.metadata(restored)[0]
    assert watch.beginning(state, "model")["seq"] == last and drift_gate.read(folder)["lost"] is None
    begun = watch.history(state)[-1]
    assert (begun["event"], begun["cause"], begun["backupAt"]) == ("restarted", "restored", lost["at"])
    # The 200 records of the backup would fill a window. None of them is in it, and the ones after the restore are.
    assert watch.window(folder, "model", watch.beginning(state, "model"), stream="run") == []
    assert watch.unwatched(state, "model", "run") == watch.COLLECTING
    record(folder, 22, 3)
    assert len(watch.window(folder, "model", watch.beginning(state, "model"), stream="run")) == 3


# T17: an old folder whose receipt has gone counts as uploaded photos
def test_missing_legacy_run(server):  # noqa: F811
    app, api = server
    _, project, directory = _operating_project(app, api)
    run = "a" * 32
    root = inspection.home(project) / run
    root.mkdir(parents=True)
    with sqlite3.connect(root / "run.sqlite") as db:
        db.execute("create table run(spec text)")
        db.execute("insert into run values(?)", (json.dumps(dict(folder="cam")),))
    _save(directory, [dict(item, decisionId=f"{run}-{i}", runId=run, sorting=False)
                      for i, item in enumerate(_rows(21, "none", 200), 1)])
    assert watch._folder(directory, run) == "cam"
    (root / "run.sqlite").rename(root / "offline.sqlite")
    watch.tick(directory, force=True)
    state = store.metadata(project)[0]
    require(watch.unwatched(state, "active", "run") is not None, watch.earned(state, "active"))


# T18: a stale normal tick clears a pending severe assessment of the same project
def test_concurrent_ticks(server, monkeypatch):  # noqa: F811
    app, api = server
    _, project, directory = _operating_project(app, api)
    _save(directory, _rows(21, "none", 200))
    watch.tick(directory, force=True)
    evaluate = watch.evaluate_inputs
    ready_old, finish_old = threading.Event(), threading.Event()

    def evaluate_before_change(*args):
        result = evaluate(*args)
        if not ready_old.is_set():
            ready_old.set()
            assert finish_old.wait(10)
        return result

    monkeypatch.setattr(watch, "evaluate_inputs", evaluate_before_change)
    with ThreadPoolExecutor(max_workers=2) as pool:
        old = pool.submit(watch.tick, directory, force=True)
        try:
            assert ready_old.wait(5)
            _save(directory, _rows(92, "lighting", 200))
            with store.project_lock(project), pytest.raises(watch.Busy):
                pool.submit(watch.tick, directory, force=True).result(5)
            assert drift_seed.pending(project, "active")
        finally:
            finish_old.set()
        assert old.result(5)["level"] == 0
    state = store.metadata(project)[0]
    assert evaluate(project, store.read_state(project))[2]["run"]["level"] == 2
    require(watch.held(state, "active") or watch.unwatched(state, "active", "run"), drift_seed.pending(project, "active"))


# T19: replay mistakes a carried pass for a human decision on this very part
def test_carried_replay_after_release(team, monkeypatch):  # noqa: F811
    from backend.tests.test_carried_decisions import as_an_earlier_release_answered
    from backend.tests.test_crosscheck_verdict import decide

    api, base, project, streams, send = line(team, monkeypatch)
    api.headers.update(login(api, "admin"))
    run = upload(api, base, ["first.png"])
    summary = terminal(api, run)
    assert not passed(api, run)
    decide(api, run, summary, 1, "OK", 0).raise_for_status()
    api.cookies.clear()
    with monkeypatch.context() as earlier:
        # No pass is carried any more (C1), and nothing to a part with a number: an earlier version answered so.
        as_an_earlier_release_answered(earlier)
        first = send(part=False)
    first.raise_for_status()
    assert first.json()["verdict"] == "합격" and first.json()["decisionSourceRun"]
    place(project)
    assert stopped(send(part=False))
    api.headers.update(login(api, "admin"))
    release(api, base)
    api.cookies.clear()
    assert watch.unwatched(store.metadata(project)[0], "model", streams[0]) == watch.COLLECTING
    replay = send(part=False)
    require(stopped(replay), replay.text)


# T20: an unresolved dispute takes a held miss out of field evidence
@pytest.mark.parametrize("action", ["dispute", "pending", "second-ng"])
def test_disputed_miss(team, monkeypatch, action):  # noqa: F811
    from backend.api.v2 import carried

    api, base, project, streams, send = line(team, monkeypatch)
    place(project)
    first = send().json()
    assert first["verdict"] == "재검" and first["fieldAssignment"]["wouldPass"]
    key = first["fieldAssignment"]["key"]
    api.headers.update(login(api, "admin"))
    url = base + "/line-decisions/" + first["decisionId"] + "/confirmation"
    if action != "second-ng":
        api.put(url, json=dict(revision=0, verdict="NG")).raise_for_status()
    release(api, base)
    earn(project, *streams)
    with ledger.connection(store.v2_dir(project)) as db:
        db.execute("begin immediate")
        row = json.loads(db.execute("select body from mes.decisions where id=?", (first["decisionId"],)).fetchone()[0])
        if action != "second-ng":
            assert field.read(db, key)["missed"] == 1
        steps = [("other", None)] if action == "dispute" else [("other", "OK")]
        if action == "second-ng":
            steps.append(("second", "NG"))
        for actor, verdict in steps:
            entry = line_inference.line_action(row, actor, verdict, percent=100, decision_id=row["decisionId"])
            row["overrideHistory"].append(entry)
            out, _ = carried.derive_line(db, row, task=project["task"])
            carried.store_line(db, project, row, out)
        assert row["verdict"] == "재검" and out["standing"]["kind"] in ("pending", "disputed")
        totals = field.read(db, key)
        require(totals["missed"] == 1, (out["standing"]["kind"], totals["missed"]))


# J19: between a second person's objection and its settlement a confirmed miss is still a miss
@pytest.mark.parametrize("finder,settled", [("finder", "NG"), ("finder", "OK"), ("admin", "NG"), ("admin", "OK")])
def test_a_disputed_miss_counts_before_and_after_its_settlement(team, monkeypatch, finder, settled):  # noqa: F811
    from backend.api.v2 import carried

    api, base, project, streams, send = line(team, monkeypatch)
    first = send().json()
    assert first["verdict"] == "합격"
    key = first["fieldAssignment"]["key"]
    api.headers.update(login(api, "admin"))
    url = base + "/line-decisions/" + first["decisionId"]

    def says(actor, verdict):
        with ledger.connection(store.v2_dir(project)) as db:
            db.execute("begin immediate")
            row = json.loads(db.execute("select body from mes.decisions where id=?", (first["decisionId"],)).fetchone()[0])
            row.setdefault("overrideHistory", []).append(
                line_inference.line_action(row, actor, verdict, percent=0, decision_id=row["decisionId"]))
            out, _ = carried.derive_line(db, row, task=project["task"])
            carried.store_line(db, project, row, out)
        return out["standing"]["kind"]

    if finder == "admin":
        api.put(url + "/confirmation", json=dict(revision=0, verdict="NG")).raise_for_status()
    else:
        says(finder, "NG")

    def told():
        with ledger.connection(store.v2_dir(project)) as db:
            row = json.loads(db.execute("select body from mes.decisions where id=?", (first["decisionId"],)).fetchone()[0])
            said = field.word(row)
            assert field.read(db, key)["missed"] == field.summarize([row])["missed"]
            return row["verdict"], field.read(db, key)["missed"], said["miss"], said["truth"]

    assert told() == ("불합격", 1, True, "NG")
    assert says("other", None) == "disputed"
    assert told() == ("재검", 1, True, None)      # still a miss, and nobody's last word until it is settled
    settled_line(api, url, 2, settled, "부품을 다시 확인했습니다").raise_for_status()
    # A settlement as good takes the miss back only when the one who found it settles so. Somebody else's finding stays
    # until its author agrees: the part is no pass (``settlement_open``) and still a miss.
    assert told() == (("불합격", 1, True, "NG") if settled == "NG" else
                      ("합격", 0, False, "OK") if finder == "admin" else ("재검", 1, True, None))


# T21: an unreadable counter is reset to one and can match an older receipt
def test_counter_collision():
    state = dict(activeModelId="m")
    watch.place(state, "m")
    state.pop(watch.HOLD)
    receipt = watch.arrival(state)
    state[watch.HOLDS] = "?"
    assert watch.hold_since_arrival(state, "m", receipt)
    watch.place(state, "m", holdId="next")
    from backend.tests.test_drift_watch import _request
    assert watch.release(state, _request({}), "점검 완료", "next")
    require(watch.hold_since_arrival(state, "m", receipt), (receipt, watch.arrival(state)))


# T22: both watch loops can wait indefinitely for the notice cleanup lock
def test_notice_cleanup_stalls_another_project(server, monkeypatch):  # noqa: F811
    app, api = server
    _, first, directory = _operating_project(app, api)
    _save(directory, _rows(92, "lighting", 200))
    stand_in(monkeypatch, model_pass)
    _, base, other = goodbad(app, api, "다음 프로젝트")
    ready(other, monkeypatch)
    second = store.v2_dir(other)
    with ledger.connection(second) as db:
        for row in _rows(92, "lighting", 200, datetime.now(timezone.utc)):
            ledger.save(db, dict(row, modelId="model", project=other["id"]))
    assert watch.evaluate_inputs(other, store.read_state(other))[2]["run"]["level"] == 2
    first_enqueued = threading.Event()
    queued = threading.Barrier(3)
    resume, reached = threading.Event(), threading.Event()
    alert = watch._alert

    def after_enqueue(path, body):
        alert(path, body)
        if path == directory:
            first_enqueued.set()
            queued.wait(timeout=10)
            assert resume.wait(10)

    def round_of_checks():
        watch.tick(directory, force=True)
        watch.tick(second, force=True)
        reached.set()

    monkeypatch.setattr(watch, "_alert", after_enqueue)
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(round_of_checks)]
        try:
            # The next loop starts after the first committed the hold, with its notice still pending.
            assert first_enqueued.wait(10)
            jobs.append(pool.submit(round_of_checks))
            queued.wait(timeout=10)
            with store.project_lock(first):
                resume.set()
                reached.wait(3 * watch.LOCK_WAIT)
                run = upload(api, base, ["next.png"])
                terminal(api, run)
                result = passed(api, run)
        finally:
            resume.set()
        for job in jobs:
            job.result(timeout=10)
    assert watch.held(store.metadata(other)[0], "model")
    require(not result, result)
