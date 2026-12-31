"""Independent checks of the merged change watch. Use the shipped watch, one operator."""
import sqlite3

import pytest

from backend.api.v2 import decision_records as ledger, drift_gate, drift_watch as watch, store
from backend.tests.test_api_v2 import png, server  # noqa: F401
from backend.tests.test_drift_gate import reason, watched
from backend.tests.test_drift_watch import _save, _rows
from backend.api.v2 import inspection, line_answers, notice_follow
from backend.tests import drift_seed
from backend.tests.test_crosscheck_drift_2026_12_20 import Unsafe, require, verified_classifier
from backend.tests.test_crosscheck_drift_round3_2026_12_22 import line
from backend.tests.test_crosscheck_paths import watching  # noqa: F401
from backend.tests.test_crosscheck_verdict import goodbad, passed, terminal, upload
from backend.tests.test_review_claude_drift_2026_12_22 import earn, reference
from backend.tests.test_team_server import team  # noqa: F401
from backend.tests.test_waiting_pass_outputs_2026_12_22 import Receiver

pytestmark = pytest.mark.usefixtures("real_watch")


def test_interior_loss(server):  # noqa: F811
    project, directory = watched(*server)
    with sqlite3.connect(directory / ledger.FILE) as db:
        db.execute("delete from decisions where id in (select id from drift_order where seq between 2 and 199)")
    watch.tick(directory, force=True)
    assert len(watch.window(directory, "active", None, stream="run")) == 2
    require(reason(project) is not None, "open")


def interleave(project):
    """Same separate store connection as the background loop. A locked exit wins the race."""
    try:
        drift_seed.found(project)
    except sqlite3.OperationalError as exc:
        if "locked" not in str(exc):
            raise
        return False
    return True


@pytest.mark.usefixtures("opened_release")
@pytest.mark.usefixtures("line_passes")
@pytest.mark.parametrize("resend", [False, True])
@pytest.mark.xfail(strict=True, raises=Unsafe, reason="A2: a change recorded before HTTP hand-over escapes the line check")
def test_line_handover(team, monkeypatch, resend):  # noqa: F811
    _, _, project, _, send = line(team, monkeypatch)
    if resend:
        assert send().raise_for_status().json()["verdict"] == "합격"
    original, written = line_answers._gone, []

    async def during(receive):
        written.append(interleave(project))
        return await original(receive)

    monkeypatch.setattr(line_answers, "_gone", during)
    reply = send().raise_for_status().json()
    assert written
    require(not written[0] or reply["verdict"] != "합격", reply["verdict"])


def model(server, monkeypatch):
    app, api = server
    _, base, project = goodbad(app, api, "변화 감지")
    verified_classifier(project, monkeypatch)
    reference(project)
    earn(project, "run")
    return api, base, project


@pytest.mark.usefixtures("opened_release")
def test_single_exit(server, monkeypatch):  # noqa: F811
    api, base, project = model(server, monkeypatch)
    policy, written = inspection._single_policy, []

    def during(*args):
        result = policy(*args)
        written.append(interleave(project))
        return result

    monkeypatch.setattr(inspection, "_single_policy", during)
    reply = api.post(base + "/models/model/predict", files={"file": ("part.png", png(), "image/png")})
    verdict = reply.raise_for_status().json()["verdict"]
    assert written
    require(not written[0] or verdict != "OK", verdict)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.xfail(strict=True, raises=Unsafe, reason="A4: the notice can claim a pass after a change is stored")
def test_notice_commit(server, monkeypatch):  # noqa: F811
    api, base, project = model(server, monkeypatch)
    receiver = Receiver(monkeypatch, project)
    run = upload(api, base, ["part.png"])
    terminal(api, run)
    assert passed(api, run) == 1
    sending, written = notice_follow.sending, []

    def during(db, oid, notice, item):
        if notice["verdict"] == "합격" and not written:
            written.append(interleave(project))
        return sending(db, oid, notice, item)

    monkeypatch.setattr(notice_follow, "sending", during)
    receiver.deliver(due=True)
    assert written
    require(not written[0] or "합격" not in receiver.verdicts(run), receiver.verdicts(run))


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("damage", ["bad-json", "future", "old"])
def test_unreadable_gate(server, damage):  # noqa: F811
    project, directory = watched(*server)
    with sqlite3.connect(directory / drift_gate.FILE) as db:
        db.execute({"bad-json": "insert into found values('active',2,'[]','{')",
                    "future": "alter table confirmed add column more text",
                    "old": "alter table confirmed drop column at"}[damage])
    assert reason(project) in watch.UNWATCHED
    # The page says that the watch cannot answer, and the next look starts the store again: 200 photos from now on.
    shown = server[1].get(f"/api/v2/projects/{project['id']}/drift/watch").raise_for_status().json()
    assert "calculation" in shown["issues"] and not any(line["cleared"] for line in shown["inputs"])
    watch.tick(directory, force=True)
    assert reason(project) == watch.COLLECTING
    assert watch.history(store.metadata(project)[0])[-1]["cause"] == "store"
    _save(directory, [dict(row, decisionId="new-" + row["decisionId"]) for row in _rows(21, "none", 200)])
    watch.tick(directory, force=True)
    assert reason(project) is None


def test_enable_after_severe(server):  # noqa: F811
    api = server[1]
    project, directory = watched(*server)
    path = f"/api/v2/projects/{project['id']}/drift/watch"
    api.put(path + "/settings", json=dict(holdAt="off", revision=0)).raise_for_status()
    _save(directory, _rows(92, "lighting", 200))
    assert watch.tick(directory, force=True)["level"] == 2
    api.put(path + "/settings", json=dict(holdAt="severe", revision=1)).raise_for_status()
    require(watch.held(store.metadata(project)[0], "active") or reason(project) is not None, "open")


def test_first_look_after_legacy_restore(server, monkeypatch):  # noqa: F811
    project, directory = watched(*server)
    with sqlite3.connect(directory / ledger.FILE) as db:
        db.execute("drop table ledger_identity")
    ledger.forget(directory)
    drift_gate.restored(directory.parent.parent, watch.now_iso())
    drift_seed.restart(monkeypatch)
    assert reason(project) is not None
    watch.tick(directory, force=True)
    require(reason(project) is not None, "open")


def test_older_find(server):  # noqa: F811
    project, directory = watched(*server)
    old = watch._standing(store.metadata(project)[0], "active")
    earlier = drift_gate.number(directory)
    with store.transaction(project) as state:
        state.setdefault("designationHistory", []).append(dict(modelId="active", at=watch.now_iso()))
        watch.designated(state, "active", state[watch.REFERENCE], watch.position(directory))
    _save(directory, [dict(row, decisionId="new-" + row["decisionId"]) for row in _rows(21, "none", 200)])
    watch.tick(directory, force=True)
    assert reason(project) is None
    drift_seed.found(project, "active")
    assert reason(project) == watch.WRITING
    change = drift_gate.read(directory)["found"]["active"]
    drift_gate.find(directory, earlier, "active", old, change)
    require(reason(project) is not None, "open")


@pytest.mark.usefixtures("opened_release")
def test_delayed_copy(watching, monkeypatch):  # noqa: F811
    import os
    import threading
    from backend.api.v2 import live_copies
    from backend.tests.test_crosscheck_drift_round3_2026_12_22 import ready
    from backend.tests.test_review_claude_drift_2026_12_22 import in_pass_folder

    api, base, project, _, _, copies = watching
    ready(project, monkeypatch)
    run = upload(api, base, ["a.png"])
    terminal(api, run)
    assert passed(api, run) == 1
    entered, resume, finished = threading.Event(), threading.Event(), threading.Event()
    appear, rename, visible = live_copies.may_appear, os.rename, []

    def delay(*args):
        entered.set()
        resume.wait(12)
        return appear(*args)

    def observe(*args, **kwargs):
        result = rename(*args, **kwargs)
        if entered.is_set() and resume.is_set():
            visible.extend(in_pass_folder(copies.folder))
        return result

    bounded = live_copies.in_time

    def publish(folder, work, late=None):
        def done():
            try:
                return work()
            finally:
                finished.set()
        return bounded(folder, done, late)

    monkeypatch.setattr(live_copies, "may_appear", delay)
    monkeypatch.setattr(os, "rename", observe)
    monkeypatch.setattr(live_copies, "in_time", publish)
    try:
        api.post(run + "/copy", json={"folder": "sorted"})
        assert entered.is_set()
        written = interleave(project)
    finally:
        resume.set()
    assert finished.wait(10)
    require(not written or not visible, visible)


def test_failed_photo(server):  # noqa: F811
    from backend.tests.test_drift_watch import _operating_project

    _, project, directory = _operating_project(*server)
    rows = _rows(21, "none", 200)
    rows[-1] = dict(decisionId="broken-1", source="run", time=rows[-1]["time"], verdict="재검",
                    modelVerdict="REVIEW", reasons=["processing_failed"], overrideHistory=[],
                    modelWouldPass=False, score=None, inputStats=None, regions=[])
    _save(directory, rows)
    current = watch.tick(directory, force=True)
    found = current["photos"], current["unscored"], reason(project)
    require(found == (199, 1, watch.COLLECTING), found)


@pytest.mark.parametrize("scenario, stays", [("none", True), ("lighting", False)])
def test_a_changed_setting_waits_for_one_look_and_for_no_new_photos(server, scenario, stays):  # noqa: F811
    api = server[1]
    project, directory = watched(*server)
    path = f"/api/v2/projects/{project['id']}/drift/watch/settings"
    api.put(path, json=dict(holdAt="off", revision=0)).raise_for_status()
    _save(directory, _rows(92, scenario, 200))
    watch.tick(directory, force=True)
    api.put(path, json=dict(holdAt="caution", revision=1)).raise_for_status()
    assert reason(project) == watch.COLLECTING
    watch.tick(directory, force=True)
    assert (reason(project) is None and not watch.held(store.metadata(project)[0], "active")) is stays


def test_unknown_input(server):  # noqa: F811
    from backend.tests.test_drift_watch import _operating_project

    pid, project, directory = _operating_project(*server)
    run = "a" * 32
    _save(directory, [dict(row, decisionId=f"{run}-{i}", runId=run, sorting=False)
                      for i, row in enumerate(_rows(21, "none", 200), 1)])
    watch.tick(directory, force=True)
    assert reason(project) is not None
    reply = server[1].get(f"/api/v2/projects/{pid}/drift/watch").raise_for_status().json()
    assert reply["inputs"] == [] and reply["passHold"] == watch.COLLECTING   # as the manual says: counted for no input


@pytest.mark.usefixtures("opened_release")
@pytest.mark.usefixtures("line_passes")
@pytest.mark.parametrize("missing", ["held", "boolean_counter"])
def test_partial_intake(team, monkeypatch, missing):  # noqa: F811
    _, _, project, _, send = line(team, monkeypatch)
    assert send().raise_for_status().json()["verdict"] == "합격"
    with ledger.connection(store.v2_dir(project)) as db:
        for table, column in (("decisions", "body"), ("line_requests", "decision")):
            expr = (f"json_remove({column},'$.intake.driftSeen.held')" if missing == "held"
                    else f"json_set({column},'$.intake.driftSeen.holds',json('false'))")
            db.execute(f"update mes.{table} set {column}={expr}")
    verdict = send().raise_for_status().json()["verdict"]
    require(verdict != "합격", verdict)


def test_status_on_damage(server):  # noqa: F811
    from backend.api.v2 import drift
    from types import SimpleNamespace

    project, directory = watched(*server)
    (directory / drift_gate.FILE).write_bytes(b"broken" * 100)
    view = drift._watch(project, SimpleNamespace(state=SimpleNamespace()), drift.model_state(project))
    assert view["state"] == "incomplete" and view["passHold"] in watch.UNWATCHED
    # Nobody has to act: the next look puts a new store in its place, and the inputs are checked from the beginning.
    watch.tick(directory, force=True)
    assert reason(project) == watch.COLLECTING
    assert watch.history(store.metadata(project)[0])[-1]["cause"] == "store"


def test_the_page_opens_although_a_failure_cannot_be_written_down(server, monkeypatch):  # noqa: F811
    project, directory = watched(*server)
    (directory / drift_gate.FILE).write_bytes(b"broken" * 100)
    monkeypatch.setattr(watch, "evaluate_inputs", lambda *_: 1 / 0)
    shown = server[1].get(f"/api/v2/projects/{project['id']}/drift/watch").raise_for_status().json()
    assert shown["state"] == "incomplete" and shown["passHold"] in watch.UNWATCHED and "calculation" in shown["issues"]


@pytest.mark.usefixtures("opened_release")
def test_daily_pass_after_stop(server, monkeypatch):  # noqa: F811
    from backend.tests.test_drift_hold_paths import hold

    api, base, project = model(server, monkeypatch)
    run = upload(api, base, ["part.png"])
    terminal(api, run)

    def passes():
        days = api.get(base + "/drift?days=7").raise_for_status().json()["days"]
        return sum(day["verdictMix"].get("합격", 0) for day in days)

    before = passes()
    assert passed(api, run) == 1 and before > 0
    hold(project)
    from backend.tests.test_crosscheck_verdict import rows
    from backend.tests.test_carried_decisions import ledger as decisions, run_id
    shown = decisions(api, base)[run_id(run) + "-1"]
    assert shown["verdict"] == "재검" and rows(api, run)["part.png"][0] == "REVIEW"
    found = passes(), passed(api, run)
    require(found == (before - 1, 0), found)
