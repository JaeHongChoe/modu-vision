"""R215 and R79. The absence of a known ledger and an empty copy of it are different incidents."""
import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from backend.api.v2 import carried, decision_records as records, ledger_mark, store, unstarted
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import first_pass
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_ledger_without_records_2026_12_25 import server  # noqa: F401
from backend.tests.test_record_recovery_2026_12_23 import key
from backend.tests.test_team_server import team  # noqa: F401


def make(folder):
    with records.connection(folder):
        pass
    return folder / records.FILE


def test_missing_even_without_inspections(reviewers):
    api, _, base, project = reviewers
    folder = store.v2_dir(project)
    make(folder).unlink()
    records.forget(folder)
    _restart(project, service=True)
    assert ledger_mark.read(folder)["loss"]["hadAddress"] is False
    assert (folder / records.FILE).is_file()


@pytest.mark.parametrize("pages", [False, True])
def test_an_empty_copy_is_never_written(tmp_path, pages):
    file = make(tmp_path)
    file.write_bytes(b"")
    if pages:
        with closing(sqlite3.connect(file)) as db:
            db.execute("vacuum")
    before = file.read_bytes()
    with pytest.raises(sqlite3.DatabaseError):
        make(tmp_path)
    assert file.read_bytes() == before


@pytest.mark.parametrize("lost", [False, True])
def test_interrupted_schema_is_not_published(tmp_path, monkeypatch, lost):
    if lost:
        make(tmp_path).unlink()

    def stop(db):
        db.execute("create table mes.partial(id)")
        raise InterruptedError()

    with monkeypatch.context() as patch:
        patch.setattr(records, "_schema", stop)
        with pytest.raises(InterruptedError):
            make(tmp_path)
    assert not (tmp_path / records.FILE).exists()
    before = ledger_mark.read(tmp_path).get("loss")
    assert bool(before) == lost
    records.forget(tmp_path)
    assert make(tmp_path).stat().st_size
    assert ledger_mark.read(tmp_path).get("loss") == before


def test_first_start_and_upgrade(reviewers):
    _, _, _, project = reviewers
    folder = store.v2_dir(project)
    _restart(project, service=True)
    assert not ledger_mark.read(folder)
    with records.connection(folder) as db:
        db.execute("insert into mes.hook values(1,'','dummy')")
    (folder / ledger_mark.FILE).unlink()
    records.forget(folder)
    _restart(project, service=True)
    assert ledger_mark.read(folder) == {"address": True}


@pytest.mark.parametrize("remove", [False, True])
def test_slow_copy_and_automatic_restart(team, reviewers, remove):
    app, api = team
    _, _, base, project = reviewers
    run, summary = first_pass(api, base)
    folder = store.v2_dir(project)
    file = folder / records.FILE
    older = file.read_bytes()
    api.post(run + "/photos/1/decision", json=dict(decision="NG", revision=1,
             policyRevision=summary["policyRevision"], override=True)).raise_for_status()
    with file.open("wb", buffering=0) as copy:
        for part in (b"", older[:64], older[64:4096], older[4096:len(older)//2]):
            copy.write(part)
            unstarted.look_at_ledger(folder)
            assert unstarted.ledger_lost(project) and not carried.ready(project)
            assert api.get(base + "/operations-status").json()["stopped"]["message"] == unstarted.LEDGER
            assert api.get(base + "/decisions").status_code == 503
            assert file.read_bytes() == older[:copy.tell()]
        if not remove:
            copy.write(older[copy.tell():])
    if remove:
        file.unlink()
    unstarted.look_at_ledger(folder)
    assert unstarted.start_again(app.state.core, folder.parent)
    assert bool(ledger_mark.read(folder).get("loss")) == remove
    with records.connection(folder) as db:
        item = json.loads(db.execute("select body from mes.decisions where id=?", (key(run),)).fetchone()[0])
    assert item["verdict"] != "합격"


def test_rebuilt_verdict_time(reviewers):
    api, _, base, project = reviewers
    run, _ = first_pass(api, base)
    folder = store.v2_dir(project)
    (folder / records.FILE).unlink()
    _restart(project)
    with records.connection(folder) as db:
        item = json.loads(db.execute("select body from mes.decisions where id=?", (key(run),)).fetchone()[0])
    assert item["time"] == item["overrideHistory"][-1]["at"]
    assert item["rebuiltAt"] and not item.get("inputStats")


def test_no_known_verdict_time(reviewers):
    from backend.tests.test_quiet_ledger_2026_12_23 import inspected

    api, _, base, project = reviewers
    run = inspected(api, base)
    folder = store.v2_dir(project)
    (folder / records.FILE).unlink()
    carried.ensure(project)
    with records.connection(folder) as db:
        item = json.loads(db.execute("select body from mes.decisions where id=?", (key(run),)).fetchone()[0])
    assert item["verdictTimeUnknown"] and item["time"] == datetime.fromtimestamp(item["receivedAt"], timezone.utc).isoformat()
    assert item["time"] != item["rebuiltAt"]
    assert not item.get("inputStats")


@pytest.fixture
def address(monkeypatch):
    import socket

    # Only exercise saving/removing the setting. No delivery worker is started.
    with socket.socket() as receiver:
        receiver.bind(("localhost", 0))
        receiver.listen()
        monkeypatch.setattr(records.webhook_transport, "destination", lambda url: None)
        yield f"http://localhost:{receiver.getsockname()[1]}/receive"


@pytest.mark.parametrize("enabled", [True, False])
def test_address_and_acknowledgement(team, reviewers, address, caplog, enabled):
    app, _ = team
    api, member, base, project = reviewers
    folder = store.v2_dir(project)
    hook = base + "/decision-webhook"
    status = base + "/operations-status"
    ack = status + "/ledger-loss/acknowledge"
    api.put(hook, json=dict(url=address)).raise_for_status()
    assert ledger_mark.read(folder) == dict(address=True)
    if not enabled:
        api.put(hook, json=dict(url=None)).raise_for_status()
        assert ledger_mark.read(folder) == dict(address=False)
    (folder / records.FILE).unlink()
    records.forget(folder)
    _restart(project, service=True)
    loss = api.get(status).raise_for_status().json()["ledgerLoss"]
    assert loss["hadAddress"] == enabled and loss["foundAt"]
    assert api.get("/api/v2/home").json()["items"][0]["ledgerLoss"] == loss
    api.put(hook, json=dict(url=address)).raise_for_status()
    assert api.get(status).json()["ledgerLoss"] == loss
    assert len([line for line in caplog.messages if "Line ledger missing" in line]) == 1
    uid = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    for role in ("inspector", "viewer", "manager"):
        api.put(base + "/access/assignment", json=dict(userId=uid, role=role)).raise_for_status()
        if role != "manager":
            assert member.post(ack, json=loss).status_code == 403
            assert not member.get("/api/v2/home").json()["items"][0].get("ledgerLoss")
    member.post(ack, json=loss).raise_for_status()
    audit = store.read_state(project)["accessHistory"][-1]
    assert audit["event"] == "ledger_loss_acknowledged" and audit["actor"] == "member" and audit["at"]
    assert not api.get(status).json().get("ledgerLoss")
    (folder / records.FILE).unlink()
    assert not carried.ready(project)
    carried.ensure(project)
    again = api.get(status).json()["ledgerLoss"]
    assert again["hadAddress"] and again["foundAt"] != loss["foundAt"]
    assert api.post(ack, json=loss).status_code == 409
    api.post(ack, json=again).raise_for_status()
    assert not api.get("/api/v2/home").json()["items"][0].get("ledgerLoss")


def test_backup_restores_the_warning(server, tmp_path):
    from backend import team_restore

    root, _, file = server
    make(file.parent).unlink()
    make(file.parent)
    mark = ledger_mark.read(file.parent)
    assert mark["loss"]["foundAt"]
    target, archive = tmp_path / "restored", tmp_path / "backup.tar.gz"
    team_restore.backup(root, archive)
    team_restore.restore(target, archive)
    restored = target / file.relative_to(root)
    make(restored.parent)
    assert ledger_mark.read(restored.parent) == mark


def test_empty_at_start_names_ledger_immediately_and_only_stops_one_project(team, reviewers):
    from backend.api.v2 import inspection
    from backend.tests.test_api_v2 import create

    app, api = team
    _, _, base, project = reviewers
    other = create(api, "다른 검사")
    folder = store.v2_dir(project)
    file = make(folder)
    file.write_bytes(b"")
    records.forget(folder)
    carried.begin_again(project)
    assert not inspection.start_project(app.state.core, folder.parent)
    assert api.get(base + "/operations-status").json()["stopped"]["message"] == unstarted.LEDGER
    api.get(f"/api/v2/projects/{other}/operations-status").raise_for_status()
    assert not file.stat().st_size


@pytest.mark.parametrize("bad", [b"", b'{"address":', b"[]", b'{"address":false,"loss":{"hadAddress":false}}', None],
                         ids=["empty", "partial", "list", "loss-without-time", "denied"])
def test_bad_mark_at_pages_start_and_loss(reviewers, bad, monkeypatch, caplog):
    api, _, base, project = reviewers
    folder = store.v2_dir(project)
    ledger = make(folder)
    path = folder / ledger_mark.FILE
    original = Path.read_bytes
    denied = []

    def read(current):
        if current == path and any(os.path.samestat(current.stat(), os.fstat(stream.fileno())) for stream in denied):
            raise PermissionError()
        return original(current)

    def damage():
        if bad is None:
            # Kept open. The number of a closed file may be given to the file that takes its place.
            denied.append(path.open("rb"))
        else:
            path.write_bytes(bad)

    def pages():
        home = api.get("/api/v2/home").raise_for_status().json()["items"][0]
        status = api.get(base + "/operations-status").raise_for_status().json()
        assert status.get("ledgerLoss") == home.get("ledgerLoss")
        return home.get("ledgerLoss")

    monkeypatch.setattr(Path, "read_bytes", read)
    damage()
    assert not pages()
    make(folder)
    assert json.loads(original(path)) == {"address": False}
    assert len([line for line in caplog.messages if "Cannot read line ledger mark" in line]) == 1
    damage()
    records.forget(folder)
    _restart(project, service=True)
    if denied:
        with pytest.raises(PermissionError):
            ledger_mark.read(folder, require_open=True)
        for stream in denied:
            stream.close()
        denied.clear()
        make(folder)
    assert ledger_mark.read(folder) == {"address": False}
    assert not pages()
    damage()
    ledger.unlink()
    records.forget(folder)
    if denied:
        with pytest.raises(PermissionError):
            make(folder)
        assert not ledger.exists()
        for stream in denied:
            stream.close()
        denied.clear()
    _restart(project, service=True)
    assert pages()["hadAddress"] is (bad is not None)
    for stream in denied:
        stream.close()


@pytest.mark.parametrize("invalid", [
    {}, {"address": 0}, {"address": False, "creating": "false"},
    {"address": False, "creating": True}, {"address": False, "loss": []},
    {"address": False, "loss": {"foundAt": "yesterday", "hadAddress": False}},
    {"address": False, "loss": {"foundAt": "2026-12-01T00:00:00Z", "hadAddress": 0}},
    {"address": False, "loss": {"foundAt": "2026-12-01T00:00:00Z", "hadAddress": False, "missingSince": "bad"}},
])
def test_unchecked_mark_never_suppresses_a_loss(tmp_path, invalid):
    (tmp_path / ledger_mark.FILE).write_text(json.dumps(invalid), encoding="utf-8")
    make(tmp_path)
    assert ledger_mark.read(tmp_path)["loss"]["hadAddress"] is True


def full(*args, **kwargs):
    raise OSError("disk full")


@pytest.mark.parametrize("existing", [False, True])
def test_unwritable_mark_retried_on_next_open(tmp_path, monkeypatch, caplog, existing):
    if existing:
        make(tmp_path)
        records.forget(tmp_path)
        (tmp_path / ledger_mark.FILE).unlink()
    with monkeypatch.context() as patch:
        patch.setattr(ledger_mark, "save", full)
        with records.connection(tmp_path) as db:
            assert not db.execute("select 1 from mes.decisions").fetchone()
        assert str(tmp_path / records.FILE) not in records._sure
        assert any("Cannot write line ledger mark" in line for line in caplog.messages)
    make(tmp_path)
    assert ledger_mark.read(tmp_path) == {"address": False}


def test_loss_receipt_is_required_before_publication(tmp_path, monkeypatch):
    file = make(tmp_path)
    file.unlink()
    with monkeypatch.context() as patch:
        patch.setattr(ledger_mark, "save", full)
        with pytest.raises(OSError):
            make(tmp_path)
    assert not file.exists()
    make(tmp_path)
    assert ledger_mark.read(tmp_path)["loss"]["hadAddress"] is False


def test_new_signing_key_survives_failed_mark_write(reviewers, address, monkeypatch):
    api, _, base, project = reviewers
    folder = store.v2_dir(project)
    file = make(folder)
    with monkeypatch.context() as patch:
        patch.setattr(ledger_mark, "save", full)
        response = api.put(base + "/decision-webhook", json=dict(url=address)).raise_for_status().json()
        assert response["enabled"] and response["secret"]
        assert str(file) not in records._sure
    make(folder)
    assert ledger_mark.read(folder) == {"address": True}


def test_rebuilt_days_stay_on_the_original_days(reviewers):
    from backend.tests.test_crosscheck_verdict import decide, terminal, upload

    api, _, base, project = reviewers
    folder = store.v2_dir(project)
    run = upload(api, base, ["first.png", "second.png", "third.png"])
    decide(api, run, terminal(api, run), 1, "NG", 0).raise_for_status()
    now = datetime.now(timezone.utc).replace(hour=12, minute=0, second=0, microsecond=0)
    dates = [now - timedelta(days=days) for days in (3, 2, 1)]
    with closing(sqlite3.connect(folder / "inspections" / run.split("/")[-1] / "run.sqlite")) as db, db:
        db.execute("update photos set reviewedAt=? where id=1", (dates[0].isoformat(),))
        db.execute("update decisions set at=? where pid=1", (dates[0].isoformat(),))
        db.execute("update run set spec=json_set(spec,'$.createdAt',?)", (dates[2].isoformat(),))
        db.execute("update photos set result=json_set(result,'$.receivedAt',?) where id in (1,2)",
                   (dates[1].timestamp(),))
        db.execute("update photos set result=json_remove(result,'$.receivedAt') where id=3")
    with records.connection(folder) as db:
        for pid, at in enumerate(dates, 1):
            row = db.execute("select body from mes.decisions where id=?", (key(run, pid),)).fetchone()
            records.save(db, dict(json.loads(row[0]), time=at.isoformat()))

    def days():
        with records.connection(folder) as db:
            return dict(db.execute("select substr(q,1,10),sum(total) from mes.trend_totals group by 1 having sum(total)>0"))

    before = days()
    assert before == {date.date().isoformat(): 1 for date in dates}
    (folder / records.FILE).unlink()
    _restart(project)
    assert days() == before
    with records.connection(folder) as db:
        items = [json.loads(row[0]) for row in db.execute("select body from mes.decisions order by id")]
    assert [item["verdictTimeUnknown"] for item in items] == [False, True, True]


def test_rebuilt_time_sources_in_order():
    times = [f"2026-01-0{i}T12:00:00+00:00" for i in range(1, 6)]
    confirmation, history, trend, receipt, start = times
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("create table photos(id, reviewedAt)")
        db.execute("insert into photos values(1, ?)", (confirmation,))
        for index, expected in enumerate(times + [None]):
            if index:
                db.execute("update photos set reviewedAt=null")
            record = dict(overrideHistory=[{"at": confirmation}, {"at": history}] if index < 2 else [],
                          receivedAt=datetime.fromisoformat(receipt).timestamp() if index < 4 else 0)
            records.rebuilt(record, db, 1, {"time": trend} if index < 3 else None, start if index < 5 else None)
            assert record["time"] == (expected or record["rebuiltAt"])
            assert record["verdictTimeUnknown"] == (index >= 3)


def without_ledger(project):
    assert carried.idle(30)
    folder = store.v2_dir(project)
    (folder / records.FILE).unlink(missing_ok=True)
    (folder / ledger_mark.FILE).unlink(missing_ok=True)
    records.forget(folder)
    return folder


@pytest.mark.parametrize("evidence", ["inspection", "line", "old line"])
def test_start_without_ledger_or_receipt_still_notices_earlier_use(reviewers, monkeypatch, evidence, request):
    from backend.tests.test_api_v2 import png
    from backend.tests.test_line_prerequisites_2026_12_22 import enable_scoring, infer, line_key

    if evidence != "inspection":
        request.getfixturevalue("opened_release")
    api, _, base, project = reviewers
    if evidence == "inspection":
        first_pass(api, base)
    else:
        enable_scoring(monkeypatch, project)
        issued = line_key(api, base, "검사")
        infer(api, base, issued, png(dot=0), request="used").raise_for_status()
        keys = store.v2_dir(project).parents[2] / "line-keys.sqlite"
        with closing(sqlite3.connect(keys)) as db, db:
            assert db.execute("select 1 from key_stats where last_used is not null").fetchone()
            if evidence == "old line":
                db.execute("drop table key_stats")
                db.execute("pragma user_version=0")
            else:
                db.execute("delete from audit")  # the retained summary alone is sufficient
    folder = without_ledger(project)
    _restart(project, service=True)
    assert ledger_mark.read(folder)["loss"]["hadAddress"] is True


@pytest.mark.parametrize("evidence", ["unused key", "empty watch", "staged photo"])
def test_no_loss_before_the_first_judgement_or_on_it(reviewers, monkeypatch, tmp_path_factory, evidence, request):
    from backend.api.v2 import inspection
    from backend.tests.test_api_v2 import png
    from backend.tests.test_crosscheck_paths import until
    from backend.tests.test_crosscheck_verdict import terminal, upload
    from backend.tests.test_line_prerequisites_2026_12_22 import enable_scoring, infer, line_key

    if evidence == "unused key":
        request.getfixturevalue("opened_release")
    api, _, base, project = reviewers
    if evidence == "unused key":
        enable_scoring(monkeypatch, project)
        issued = line_key(api, base, "검사")
    else:
        # End the service after the run was published and before its worker opens the ledger.
        with monkeypatch.context() as paused:
            paused.setattr(inspection, "launch", lambda *args: None)
            if evidence == "empty watch":
                place = tmp_path_factory.mktemp("empty-watch")
                inbox = place / "cam"
                inbox.mkdir()
                config = place / "folders.json"
                config.write_text(json.dumps({"input": {"cam": str(inbox)}, "output": {}}), encoding="utf-8")
                monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(config))
                monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(inbox))
                monkeypatch.setattr(inspection, "load_watch_model", lambda *args: object())
                started = api.post(base + "/models/model/inspections/watch", json={"folder": "cam", "quietSeconds": 0.1})
                assert started.status_code == 202, started.text
                run = base + "/inspections/" + started.json()["id"]
            else:
                run = upload(api, base, ["waiting.png"])
        root = inspection.home(project) / run.split("/")[-1]
        with inspection.connection(root) as db:
            assert [row[0] for row in db.execute("select result from photos")] == (
                [] if evidence == "empty watch" else [None])

    folder = without_ledger(project)
    _restart(project, service=True)
    assert not (folder / records.FILE).exists() and not (folder / ledger_mark.FILE).exists()
    if evidence == "unused key":
        infer(api, base, issued, png(dot=0), request="first").raise_for_status()
    else:
        inspection.launch(inspection.project_request(api.app.state.core, project), project, root)
        if evidence == "empty watch":
            try:
                (inbox / "first.png").write_bytes(png(dot=0))
                until(lambda: api.get(run).raise_for_status().json().get("processed") == 1, 30)
            finally:
                api.post(run + "/cancel")
                until(lambda: root not in inspection._workers, 30)
        else:
            assert terminal(api, run)["processed"] == 1
    assert (folder / records.FILE).is_file()
    assert ledger_mark.read(folder) == {"address": False}  # ordinary receipt only, no loss


@pytest.mark.parametrize("state", ["held", "damaged"])
def test_an_unreadable_inspection_cannot_rule_out_loss(tmp_path, state):
    from contextlib import nullcontext
    from backend.tests.test_held_files_2026_12_27 import held

    root = tmp_path / "inspections" / "run"
    root.mkdir(parents=True)
    file = root / "run.sqlite"
    with closing(sqlite3.connect(file)) as db:
        db.execute("create table photos(result,decision)")
    if state == "damaged":
        file.write_bytes(b"broken" * 100)
    with held(file) if state == "held" else nullcontext():
        assert ledger_mark.expected({"id": "project"}, tmp_path, [root])
        assert not (tmp_path / records.FILE).exists() and not (tmp_path / ledger_mark.FILE).exists()
    make(tmp_path)
    assert ledger_mark.read(tmp_path)["loss"]["hadAddress"] is True
