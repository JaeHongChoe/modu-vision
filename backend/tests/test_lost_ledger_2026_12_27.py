"""R215 and R79. The absence of a known ledger and an empty copy of it are different incidents."""
import json
import sqlite3
from contextlib import closing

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
    assert item["verdictTimeUnknown"] and item["time"] == item["rebuiltAt"]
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
