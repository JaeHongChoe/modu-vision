"""도우미 승인과 실제 저장의 독립 대조. 재현한 불일치만 엄격한 예상 실패로 둡니다."""

import asyncio
import json
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Barrier, Event, current_thread

import pytest

from backend.api.v2 import decision_records, designation, inspection, photo_pages, prelabel, routes, store
from backend.tests.test_api_v2 import png, wait as wait_job
from backend.tests.test_api_v2_prelabel import prelabel_project, submit as prelabel_submit  # noqa: F401
from backend.tests.test_assistant_approval_delivery import second_window, submit
from backend.tests.test_assistant_decision_preview import inspection_project  # noqa: F401
from backend.tests.test_assistant_product_journeys import API, respond, start_journey
from backend.tests.test_crosscheck_astra_round2_2026_12_22 import (
    decision, detector, imported_good, server,  # noqa: F401
)
from backend.tests.test_crosscheck_review_guard_2026_12_20 import assign
from backend.tests.test_crosscheck_verdict import goodbad, project_of
from backend.tests.test_review_claude_astra_fix_2026_12_22 import (
    designation_facts, finish, interleaved, propose, second_check, values,
)
from backend.tests.test_review_pace_2026_12_20 import decide, held_run, second_item
from backend.tests.test_team_assistant import session, wait  # noqa: F401
from backend.tests.test_team_server import login

pytest_plugins = ["backend.tests.test_team_server"]


class Difference(AssertionError):
    """준비 중 오류와 계약 위반을 구분합니다."""


def known(reason):
    return pytest.mark.xfail(strict=True, raises=Difference, reason=reason)


def decline(client, rid, card):
    assert card["type"] == "approval", card
    respond(client, rid, "approval", card, approve=False)
    assert wait(client, rid, "failed")["events"][-1]["status"] == 403


def stop_transport(app):
    app.state.core.state.inspection_shutdown.set()
    for worker in app.state.core.state.inspection_threads:
        worker.join(10)
        assert not worker.is_alive()


def test_second_reject_is_not_an_agreement(session, monkeypatch):
    app, client = session
    pid, base, run, summary, _ = held_run(app.state.core, client, monkeypatch, "두 번째 불합격", ["a.png"])
    assign(app, client, base)
    client.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    decide(client, run, summary, 1, "NG", 0, visibleMs=700).raise_for_status()
    client.headers.update(login(client, "member"))
    item = second_item(client, base)
    assert item["blind"] and "decision" not in item
    client.post(base + "/review/actions", json=dict(item=item["id"], action="claim")).raise_for_status()
    rid, card = propose(session, pid, "review_action", body=dict(item=item["id"], action="decide", verdict="NG"))
    if card["type"] == "approval":
        assert not card["target"].get("review")
        end = finish(client, rid, card)
        if end["state"] != "done":
            assert end["events"][-1]["status"] in (403, 409, 422)
    else:
        assert card["status"] in (403, 409, 422)
    saved = store.metadata(project_of(app.state.core, pid))[0].get("reviewResults", {}).get(item["id"])
    if saved and saved["action"] == "agree":
        raise Difference((saved["action"], saved.get("visibleMs")))


def test_manager_second_region_card_does_not_disclose(session, inspection_project):
    """Part B (C4): the card of a region shows no first verdict that is hidden from this person."""
    app, client = session
    args, path, policy = inspection_project
    pid = args["project_id"]
    base = f"{API}/{pid}"
    member = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    client.put(base + "/access/assignment", json=dict(userId=member, role="manager")).raise_for_status()
    client.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    photo, = client.get(path + "/photos").json()["items"]
    digest = photo["regionDecisions"][0]["evidenceHash"]
    client.post(path + "/photos/1/decision", json=dict(decision="NG", revision=0, policyRevision=policy)).raise_for_status()
    client.headers.update(login(client, "member"))
    item = second_item(client, base)
    assert item["blind"] and "decision" not in item
    client.post(base + "/review/actions", json=dict(item=item["id"], action="claim")).raise_for_status()
    rid, card = propose(session, pid, "review_region", jid=args["jid"], pid=1, index=0,
                        body=dict(decision="dismiss", evidenceHash=digest))
    if card["type"] == "error":
        assert card["status"] in (403, 409, 422)
        return
    decline(client, rid, card)
    if card["target"]["review"]["previous"] == "NG":
        raise Difference("NG")


def test_claim_taken_during_dispatch(session, inspection_project, monkeypatch):
    app, client = session
    args, path, policy = inspection_project
    base = f"{API}/{args['project_id']}"
    assign(app, client, base)
    rid, card = decision(session, args, policy)
    with second_window(client) as peer:
        peer.headers.update(login(peer, "member"))
        item, = peer.get(base + "/review").json()["items"]
        assert item["kind"] == "inspection"
        original, seen = inspection._commit_review, []

        def claim_before_lock(*args):
            peer.post(base + "/review/actions", json=dict(item=item["id"], action="claim")).raise_for_status()
            seen.append("review_inspection")
            return original(*args)

        monkeypatch.setattr(inspection, "_commit_review", claim_before_lock)
        end = finish(client, rid, card, visibleMs=700)
    assert seen == ["review_inspection"]
    row, = client.get(path + "/photos").json()["items"]
    if row["decision"] == "OK":
        raise Difference((end["state"], row["decision"]))
    assert end["events"][-1]["status"] in (409, 412)


def test_declined_archive_does_not_upgrade_run(session, inspection_project):
    app, client = session
    args, _, _ = inspection_project
    stop_transport(app)
    root = inspection.home(project_of(app.state.core, args["project_id"])) / args["jid"]
    with inspection.connection(root) as db:
        db.execute("drop index invalidated_model_ids")
    rid, card = propose(session, args["project_id"], "archive_inspection", jid=args["jid"])
    decline(client, rid, card)
    with inspection.preview_connection(root) as db:
        if db.execute("select 1 from sqlite_master where name='invalidated_model_ids'").fetchone():
            raise Difference("invalidated_model_ids")


def test_missing_run_does_not_recover_other_staging(session, inspection_project):
    app, _ = session
    args, _, policy = inspection_project
    stop_transport(app)
    stage = inspection.home(project_of(app.state.core, args["project_id"])) / ("." + "a" * 32)
    stage.mkdir()
    original = stage / "1"
    original.write_bytes(png())
    _, card = decision(session, dict(args, jid="b" * 32), policy)
    assert card["type"] == "error" and card["status"] in (404, 422)
    if not original.exists():
        raise Difference("staging")


def test_rejected_write_does_not_finish_partitions(session, monkeypatch):
    app, client = session
    pid, project, _ = imported_good(session)
    rid, card = propose(session, pid, "review_settings", body=dict(secondCheckPercent=100))

    def concurrent():
        # 분할과 무관한 설정 한 개만 별도 쓰기로 변경합니다.
        with store.project_lock(project), photo_pages.connection(project) as db:
            db.execute("update meta set body=json_set(body,'$.secondCheckPercent',40)")
        assert store.metadata(project)[0]["partitionsPending"]

    seen = interleaved(app, monkeypatch, "review_settings", concurrent)
    end = finish(client, rid, card)
    assert seen == ["review_settings"] and end["events"][-1]["status"] == 412
    meta = store.metadata(project)[0]
    assert meta["secondCheckPercent"] == 40
    if not meta.get("partitionsPending"):
        raise Difference("partitionsPending")


def test_threshold_file_changes_after_final_read(session, monkeypatch):
    app, client = session
    pid, project = detector(session)
    folder = Path(project["models_dir"]) / "job_bcad1234"
    folder.mkdir()
    path = folder / "model_meta.json"
    path.write_text('{"confidence": 0.25}')
    monkeypatch.setattr(routes, "_evaluate", lambda *args: dict(
        validationScores=[], defaultThreshold=json.loads(path.read_text())["confidence"]))
    rid, card = propose(session, pid, "patch_project", body=dict(reviewThreshold=None))
    assert values(card)["body.reviewThreshold"]["value"] == "0.25"
    seen = interleaved(app, monkeypatch, "patch_project", lambda: path.write_text('{"confidence": 0.35}'))
    end = finish(client, rid, card)
    assert seen == ["patch_project"]
    actual = client.get(f"{API}/{pid}").json()["reviewThreshold"]
    if end["state"] == "done" and actual == .35:
        raise Difference((.25, actual))
    assert actual in (.25, .9)


@known("R3-8 병합할 때 rc-perf-1의 내용 지문이 모델 버전을 대신하면 닫습니다. 같은 크기로 쓰고 수정 시각을 복원한 모델도 승인됩니다.")
def test_identical_stat_different_model(session, prelabel_project):
    client, pid, _, project, mid, *_ = prelabel_project
    path = Path(project["models_dir"]) / mid / "detector.onnx"
    old = path.stat()
    original = prelabel.model_version(prelabel.load_detector(project, mid))
    rid, card = propose(session, pid, "start_prelabel", body=dict(modelId=mid))
    path.write_bytes(b"changed!!")
    os.utime(path, ns=(old.st_atime_ns, old.st_mtime_ns))
    new = path.stat()
    assert (old.st_ino, old.st_size, old.st_mtime_ns) == (new.st_ino, new.st_size, new.st_mtime_ns)
    current = prelabel.model_version(prelabel.load_detector(project, mid))
    assert original != current
    end = finish(client, rid, card)
    jobs = [j for j in store.read_state(project)["jobs"].values() if j["kind"] == "prelabel"]
    if jobs:
        job, = jobs
        assert job["last_state"] == "done" and job["modelVersion"] == current
        raise Difference("different modelVersion")
    assert end["events"][-1]["status"] in (409, 412)


@known("R3-9 병합할 때 모델의 내용 지문으로 닫습니다. 사전 표시 보정에 쓰는 검증 목록은 모델 버전에서 빠져 있습니다.")
def test_prelabel_validation_manifest_changes(session, prelabel_project):
    client, pid, base, project, mid, _, _, manifest, rows = prelabel_project
    rid, card = propose(session, pid, "start_prelabel", body=dict(modelId=mid))
    assert len(rows) == 20
    manifest.write_text(json.dumps(dict(rows=rows[:1])))
    end = finish(client, rid, card)
    if end["state"] == "done":
        actual = client.get(base + f"/models/{mid}/prelabel-calibration").json()
        assert actual["validationPhotos"] == 1
        raise Difference((20, actual["validationPhotos"]))
    assert end["events"][-1]["status"] in (409, 412)


def test_prelabel_expands_after_approval(session, prelabel_project, monkeypatch):
    app, _ = session
    client, pid, base, project, mid, *_ = prelabel_project
    jid = prelabel_submit(client, base, modelId=mid)
    assert wait_job(client, pid, jid)["state"] == "done"
    rid, card = propose(session, pid, "start_prelabel", body=dict(modelId=mid, budget=3))
    before = set(store.read_state(project)["photos"])
    assert card["projectPhotoCount"] == len(before)
    with second_window(client) as peer:
        def add():
            reply = peer.post(base + "/imports", files=[("files", ("added.png", png(dot=51), "image/png"))])
            reply.raise_for_status()
            assert wait_job(peer, pid, reply.json()["id"])["state"] == "done"

        seen = interleaved(app, monkeypatch, "start_prelabel", add)
        end = finish(client, rid, card)
    assert seen == ["start_prelabel"]
    state = store.read_state(project)
    added, = state["photos"].keys() - before
    jobs = [j for j in state["jobs"].values() if j["kind"] == "prelabel" and j.get("budget")]
    if jobs:
        job, = jobs
        assert added in job["targets"]
        raise Difference((len(before), len(job["targets"]), job["last_state"]))
    assert end["events"][-1]["status"] in (409, 412)


def test_field_comparison_changes_inside_designation(session, monkeypatch):
    from backend.api.v2 import drift_reference, field_learning

    app, client = session
    pid, _, project = goodbad(app.state.core, client, "고정 평가")
    mid = "job_abcd1234"
    facts = dict(total=2, trial=0, defects=1, missed=0, heldMissed=0,
                 goods=0, overcalls=None, review=0, unavailable=1)
    with store.transaction(project) as state:
        store.add_job(state, mid, "training", last_state="done")
        state["fieldComparisons"] = {mid: dict(activeModelId=state["activeModelId"], facts={mid: facts})}
    monkeypatch.setattr(routes, "_model", lambda *args, **kwargs: {})
    monkeypatch.setattr(designation, "validation_facts", lambda *args: dict(defects=20, missed=0))
    monkeypatch.setattr(field_learning, "holdout_summary", lambda *args: dict(count=2, unavailable=0, unverified=0))
    rid, card = propose(session, pid, "activate_model", model_id=mid, body=dict(reason="재평가"))
    assert "현장 고정 평가 · 불량 1장 · 놓친 불량 0장" in card["target"]["writeChange"]["lines"]

    def finish_comparison(*args):
        # 최종 평가 조회 뒤 지정 잠금을 얻기 전에 별도 비교가 완료됩니다.
        with store.transaction(project) as fresh:
            fresh["fieldComparisons"][mid]["facts"][mid].update(defects=2, missed=1, unavailable=0)

    monkeypatch.setattr(drift_reference, "build", finish_comparison)
    end = finish(client, rid, card)
    state = store.read_state(project)
    assert state["fieldComparisons"][mid]["facts"][mid]["missed"] == 1, end["events"][-1]
    if state["activeModelId"] == mid:
        assert state["designationHistory"][-1]["candidateField"]["missed"] == 0
        raise Difference((0, 1))
    assert end["events"][-1]["status"] in (409, 412)


def test_waiting_count_does_not_drop_unreadable_photo(session, monkeypatch):
    app, client = session
    pid, base, run, summary, _ = held_run(app.state.core, client, monkeypatch, "대기 원본", ["a.png"])
    client.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    decide(client, run, summary, 1, "OK", 0, visibleMs=800).raise_for_status()
    project = project_of(app.state.core, pid)
    (inspection.home(project) / run.split("/")[-1] / "1").unlink()
    row, = client.get(base + "/decisions").json()["items"]
    assert row["secondCheck"] == "pending"
    rid, card = propose(session, pid, "review_settings", body=dict(secondCheckPercent=0))
    if card["type"] == "error":
        assert card["status"] in (409, 422)
        return
    decline(client, rid, card)
    if card["target"]["waitingChecks"]["inspections"] == 0:
        raise Difference(("pending", 0))


def test_removal_counts_training_originals(session):
    from backend.api.v2 import model_manifests

    app, client = session
    pid = client.post(API, json=dict(name="보관한 원본")).json()["id"]
    base = f"{API}/{pid}"
    project = project_of(app.state.core, pid)
    client.post(base + "/imports", files=[("files", ("a.png", png(), "image/png"))]).raise_for_status()
    with store.transaction(project) as state:
        photo, = state["photos"].values()
        digest = model_manifests.freeze(project, state, {})
        store.add_job(state, "job_abcdef12", "training", last_state="done", manifestDigest=digest)
    original = model_manifests.object_path(project, photo["sha256"])
    photo_id, = store.read_state(project)["photos"]
    client.delete(base + "/photos/" + photo_id).raise_for_status()
    assert original.is_file()
    rid, card = propose(session, pid, "delete_project")
    counts = card["target"]["removal"]
    assert counts["photos"] == counts["excluded"] == 0 and counts["models"] == 1
    assert submit(client, rid, card).json()["removal"]["complete"]
    assert not original.exists()
    if 1 not in [v for k, v in counts.items() if "original" in k.lower()]:
        raise Difference(counts)


def test_colliding_model_numbers():
    from backend.assistant.designation_preview import lines

    view = designation.DesignationPreview(
        modelId="job_" + "a" * 32, currentModelId="job_" + "a" * 31 + "b",
        modelDisplayName="검사", currentModelDisplayName="검사", rollback=False, alreadyDesignated=False,
        candidate=None, current=None, warning=None, reasonRequired=False, fieldComparisonRequired=False)
    before, after, *_ = lines(view)
    if before.split(" · ", 1)[1] == after.split(" · ", 1)[1]:
        raise Difference((before, after))


def test_restart_after_approval_before_dispatch(session, monkeypatch, tmp_path):
    from fastapi import HTTPException
    from backend.assistant.runtime import Runtime

    app, client = session
    pid = client.post(API, json=dict(name="승인 직후 재시작")).json()["id"]
    rid, card = propose(session, pid, "review_settings", body=dict(secondCheckPercent=100))
    runtime = app.state.assistant
    folder = tmp_path / "restart"
    copy = Runtime(runtime.core, folder)
    invoke = runtime.invoke

    async def interrupted(run, name, args):
        if name == "review_settings":
            with runtime.db() as source, copy.db() as dest:
                dest.executemany("insert into runs values(?,?,?,?,?)", source.execute(
                    "select * from runs where id=?", (rid,)))
                dest.executemany("insert into events values(?,?,?)", source.execute(
                    "select * from events where run_id=?", (rid,)))
                dest.commit()
            raise HTTPException(503, "재시작 시험")
        return await invoke(run, name, args)

    monkeypatch.setattr(runtime, "invoke", interrupted)
    assert finish(client, rid, card)["state"] == "failed"
    restarted = Runtime(runtime.core, folder)
    with restarted.db() as db:
        assert db.execute("select state from runs where id=?", (rid,)).fetchone() == ("interrupted",)
        assert db.execute("select count(*) from events where json_extract(event,'$.approved')=1").fetchone() == (1,)
    assert rid not in restarted.tasks
    assert client.get(f"{API}/{pid}/review/settings").json()["secondCheckPercent"] == 0


def test_two_approved_settings_race(session, monkeypatch):
    app, client = session
    pid = client.post(API, json=dict(name="설정 동시 승인")).json()["id"]
    with second_window(client) as peer:
        first = propose(session, pid, "review_settings", body=dict(secondCheckPercent=100, secondCheckBlind=True))
        second = propose((app, peer), pid, "review_settings", body=dict(secondCheckPercent=100, secondCheckBlind=False))
        barrier = Barrier(2, timeout=10)
        invoke = app.state.assistant.invoke

        async def race(run, name, args):
            if name == "review_settings":
                await asyncio.to_thread(barrier.wait)
            return await invoke(run, name, args)

        monkeypatch.setattr(app.state.assistant, "invoke", race)
        with ThreadPoolExecutor(2) as pool:
            jobs = [pool.submit(finish, window, *proposal) for window, proposal in ((client, first), (peer, second))]
            results = [job.result(timeout=30) for job in jobs]
    assert sorted(end["state"] for end in results) == ["done", "failed"]
    for end, blind in zip(results, [True, False]):
        if end["state"] == "done":
            assert client.get(f"{API}/{pid}/review/settings").json() == dict(
                secondCheckPercent=100, secondCheckBlind=blind, partCheckAllowed=True)
        else:
            assert end["events"][-1]["status"] == 412


def test_legacy_archive_restore(tmp_path):
    from backend.tests.test_project_archive import _client

    with _client(tmp_path / "projects") as client:
        project = client.post("/api/project/create", json=dict(name="이전 원본", task="detection")).json()
        store.init_project(project)
        legacy = dict(version=store.STATE_VERSION, photos={}, jobs={})
        store.add_job(legacy, "job_abcdef12", "training", last_state="done")
        store.state_file(project).write_text(json.dumps(legacy))
        output = tmp_path / "archives"
        output.mkdir()
        backed = client.post("/api/project/backup", json=dict(destination_dir=str(output)))
        backed.raise_for_status()
        restored = client.post("/api/project/restore", json=dict(
            archive_path=backed.json()["archive_path"], target_dir=str(tmp_path / "restore")))
        restored.raise_for_status()
        meta = store.metadata(restored.json())[0]
        entry, = meta["designationHistory"]
        assert entry["origin"] == "migration" and entry["modelId"] == "job_abcdef12"
        assert not designation.migrate(restored.json())


def test_crash_before_initial_commit_and_concurrent_reopen(tmp_path):
    import subprocess
    import sys

    project = dict(project_dir=str(tmp_path), task="classification")
    store.init_project(project)
    state = store.read_legacy(project)
    store.add_job(state, "job_abcdef12", "training", last_state="done")
    store.state_file(project).write_text(json.dumps(state))
    script = """
import os, sys, json
from backend.api.v2 import photo_pages
project = json.loads(sys.argv[1])
def stop(db, *args):
    assert db.execute('select count(*) from jobs').fetchone()[0] == 1
    os._exit(72)
photo_pages.write_metadata = stop
with photo_pages.connection(project):
    pass
"""
    child = subprocess.run([sys.executable, "-c", script, json.dumps(project)], timeout=60)
    assert child.returncode == 72
    with closing(sqlite3.connect(store.v2_dir(project) / "catalog.sqlite")) as db:
        assert not photo_pages.created(db)
        assert not db.execute("select name from sqlite_master where type='table'").fetchall()
    start = Barrier(4, timeout=10)

    def open_again(_):
        start.wait()
        with photo_pages.connection(project) as db:
            return db.execute("select count(*) from jobs").fetchone()[0]

    with ThreadPoolExecutor(4) as pool:
        assert list(pool.map(open_again, range(4))) == [1] * 4


def test_a_reader_never_meets_a_half_made_catalogue(tmp_path, monkeypatch):
    """목록을 만드는 쪽이 마지막 표 앞에서 멈춘 동안 다른 쪽이 같은 목록을 되풀이해 엽니다."""
    project = dict(project_dir=str(tmp_path), task="classification")
    store.init_project(project)
    earlier = store.read_legacy(project)
    for job in ("job_abcdef12", "job_abcdef34"):
        store.add_job(earlier, job, "training", last_state="done")
    store.state_file(project).write_text(json.dumps(earlier))
    half, met, over = Event(), Event(), Event()
    taken, connect, read_legacy = [], sqlite3.connect, store.read_legacy

    def before_the_last_table(sql):
        if "CREATE TABLE" in sql and " jobs(" in sql and not half.is_set():
            half.set()
            met.wait(3)   # a reader that waits for the creator cannot say so: it goes on after this

    def maker_connects(*args, **kwargs):
        db = connect(*args, **kwargs)
        if current_thread().name.startswith("maker"):
            db.set_trace_callback(before_the_last_table)
        return db

    monkeypatch.setattr(sqlite3, "connect", maker_connects)
    monkeypatch.setattr(store, "read_legacy", lambda target: taken.append(1) or read_legacy(target))

    def make():
        try:
            with photo_pages.connection(project) as db:
                return set(photo_pages.records(db, "jobs"))
        finally:
            over.set()

    def read():
        assert half.wait(30)
        seen = []
        try:
            while not over.is_set() or not seen:
                store.metadata(project)
                with photo_pages.connection(project) as db:
                    seen.append(set(photo_pages.records(db, "jobs")))
        finally:
            met.set()
        return seen

    with ThreadPoolExecutor(1, "maker") as maker, ThreadPoolExecutor(1, "reader") as reader:
        made, seen = maker.submit(make), reader.submit(read)
        problems = [str(error) for error in (made.exception(60), seen.exception(60)) if error]
    assert half.is_set() and not problems, problems
    assert made.result() == set(earlier["jobs"]) and all(found == set(earlier["jobs"]) for found in seen.result())
    assert len(taken) == 1
    assert store.is_v2_project(tmp_path) and set(store.read_state(project)["jobs"]) == set(earlier["jobs"])


def test_read_and_decline_leave_project_files_untouched(session):
    app, client = session
    pid, project, _ = imported_good(session)
    stop_transport(app)
    root = Path(project["project_dir"])

    def inventory():
        return {p.relative_to(root): (p.stat().st_size, p.stat().st_mtime_ns, p.stat().st_ctime_ns)
                for p in root.rglob("*")}

    before = inventory()
    rid, provider = start_journey(session, "사진과 설정을 확인하십시오.", [
        ("get_project", dict(project_id=pid)), ("list_photos", dict(project_id=pid, limit=10)),
        ("final", dict(text="확인했습니다."))], project=pid)
    assert wait(client, rid, "done", "failed")["state"] == "done"
    assert provider.calls == ["get_project", "list_photos", "final"]
    assert before == inventory()
    decline(client, *propose(session, pid, "create_snapshot", body=dict(name="분할")))
    assert before == inventory()


@pytest.mark.parametrize("tool", ["get_project", "list_photos"])
def test_explicit_read_does_not_recover_project(session, monkeypatch, tool):
    from backend.api.v2 import original_transfer

    app, client = session
    pid, project = detector(session)
    stop_transport(app)
    stage = store.v2_dir(project) / ".uploads" / "earlier-import"
    marker = original_transfer.marker(project)
    workers = []
    injected = Event()
    start = original_transfer.start
    invoke = app.state.assistant.invoke

    def track(value):
        worker = start(value)
        if worker:
            workers.append(worker)
        return worker

    async def inject(run, name, args):
        # 시작 시 자동 조회와 구분하여 제공자가 직접 호출할 때만 이전 상태를 만듭니다.
        if name == tool and run.get("active_tool") == tool and not injected.is_set():
            injected.set()
            stage.mkdir(parents=True)
            (stage / "0").write_bytes(png())
            marker.unlink()
        return await invoke(run, name, args)

    monkeypatch.setattr(original_transfer, "start", track)
    monkeypatch.setattr(app.state.assistant, "invoke", inject)
    rid, provider = start_journey(session, "목록을 확인하십시오.", [
        (tool, dict(project_id=pid)), ("final", dict(text="확인했습니다."))], project=pid)
    trace = wait(client, rid, "done", "failed")
    for worker in workers:
        worker.join(10)
        assert not worker.is_alive()
    assert trace["state"] == "done" and provider.calls == [tool, "final"]
    assert injected.is_set()
    if not stage.exists() or marker.exists():
        raise Difference((stage.exists(), marker.exists()))


def test_member_read_does_not_create_catalogue_index(session):
    app, client = session
    pid, project = detector(session)
    assign(app, client, f"{API}/{pid}")
    client.headers.update(login(client, "member"))
    stop_transport(app)
    with photo_pages.connection(project) as db:
        db.execute("drop index photo_input_issues")
    rid, _ = start_journey(session, "현황을 확인하십시오.", [
        ("get_project", dict(project_id=pid)), ("final", dict(text="확인했습니다."))], project=pid)
    assert wait(client, rid, "done", "failed")["state"] == "done"
    with photo_pages.preview_connection(project) as db:
        if db.execute("select 1 from sqlite_master where name='photo_input_issues'").fetchone():
            raise Difference("photo_input_issues")


def test_blind_second_provider_cannot_infer_from_singleton(session, monkeypatch):
    """2026-12-23 결정(08:14)에 따라 고쳤습니다. 현재 판정과 건수는 누구에게나 같습니다. 한 사람의 불합격은 바로 불합격으로
    셉니다. 이전에는 이 집계를 거절하거나 숨겨야 했습니다. 누가 언제 판정했는지는 집계에 나오지 않습니다."""
    from backend.tests.test_assistant_product_journeys import result

    app, client = session
    pid, base, run, summary, _ = held_run(app.state.core, client, monkeypatch, "한 장 확인", ["a.png"])
    member = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    client.put(base + "/access/assignment", json=dict(userId=member, role="manager")).raise_for_status()
    client.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    decide(client, run, summary, 1, "NG", 0, visibleMs=700).raise_for_status()
    client.headers.update(login(client, "member"))
    item = second_item(client, base)
    assert item["blind"] and "decision" not in item
    client.post(base + "/review/actions", json=dict(item=item["id"], action="claim")).raise_for_status()
    seen = []

    def read_history(ctx):
        seen.append(result(ctx, "inspection_status"))
        return dict(text="확인했습니다.")

    rid, _ = start_journey(session, "검사 진행 상황을 확인하십시오.", [
        ("inspection_status", dict(project_id=pid, jid=item["run"])), ("final", read_history)], project=pid)
    end = wait(client, rid, "done", "failed")
    assert end["state"] == "done", end["events"][-1]
    status, = seen
    with second_window(client) as peer:
        first = peer.get(run).raise_for_status().json()
    if not status["counts"] == first["counts"] == {"NG": 1}:
        raise Difference((status["counts"], first["counts"]))
    assert "admin" not in json.dumps(status)


def test_undo_after_two_decisions(session, monkeypatch):
    app, client = session
    pid, _, run, summary, _ = held_run(app.state.core, client, monkeypatch, "되돌리기", ["a.png"])
    decide(client, run, summary, 1, "OK", 0, visibleMs=800).raise_for_status()
    decide(client, run, summary, 1, "NG", 1, override=True, visibleMs=800).raise_for_status()
    fields = dict(revision=2, policyRevision=summary["policyRevision"])
    rid, card = propose(session, pid, "undo_inspection", jid=run.split("/")[-1], pid=1, **fields)
    # C2: 취소는 합격을 되살리지 않습니다. 먼저 합격으로 판정한 기록이 있어도 사진은 재검으로 남고, 카드가 그렇게 말합니다.
    if card["type"] == "approval":
        view = card["target"]["review"]
        assert view["reviewAfterUndo"] and view["initial"] == "REVIEW"
        decline(client, rid, card)
    else:
        assert card["type"] == "error" and card["status"] == 422
    # 같은 사진과 같은 개정 번호로 화면이 보내는 요청을 보냅니다.
    direct = client.delete(run + "/photos/1/decision", params=fields)
    direct.raise_for_status()
    left = direct.json()
    assert "OK" not in (left["verdict"], left["decision"]) and left["returnedFor"] == "decision_undone", left
    assert not client.get(run).json()["counts"].get("OK")
    if card["type"] == "error":
        raise Difference((card["status"], direct.status_code))


def test_late_round_trip_on_second_opinion(session, monkeypatch):
    app, client = session
    project, pid, item = second_check(session, monkeypatch, blind=True)
    with store.transaction(project) as state:
        store.add_job(state, "model_b", "training", last_state="done")
    designation_facts(monkeypatch, dict(defects=20, missed=0))
    # 두 번째 의견은 도우미가 받지 않습니다. 같은 도구로 할 수 있는 담당 해제로 왕복 변경을 확인합니다.
    _, refused = propose(session, pid, "review_action", body=dict(item=item, action="decide", verdict="NG"))
    assert refused["type"] == "error" and refused["status"] == 409
    rid, card = propose(session, pid, "review_action", body=dict(item=item, action="release"))
    with second_window(client) as peer:
        def reassign():
            for mid in ("model_b", "model"):
                peer.put(f"{API}/{pid}/models/{mid}/active", json=dict(reason="재지정")).raise_for_status()

        seen = interleaved(app, monkeypatch, "review_action", reassign)
        end = finish(client, rid, card)
    assert seen == ["review_action"] and end["events"][-1]["status"] == 412
    state = store.metadata(project)[0]
    assert state["activeModelId"] == "model" and item not in state.get("reviewResults", {})


@pytest.mark.parametrize("tool", ["create_snapshot", "exclude_photos"])
def test_late_split_edit_after_import(session, monkeypatch, tool):
    app, client = session
    pid, project, expected = imported_good(session)
    selected = next(key for key, value in expected.items() if value == "val")
    body = dict(name="분할") if tool == "create_snapshot" else dict(ids=[selected])
    rid, card = propose(session, pid, tool, body=body)

    def edit():
        with store.transaction(project) as state:
            state["photos"][selected]["split"] = "test"

    seen = interleaved(app, monkeypatch, tool, edit)
    end = finish(client, rid, card)
    assert seen == [tool] and end["events"][-1]["status"] == 412
    assert store.read_state(project)["photos"][selected]["split"] == "test"
    with photo_pages.preview_connection(project) as db:
        assert db.execute("select count(*) from snapshots").fetchone()[0] == 0


def test_line_pass_card_reports_pending(session):
    import hashlib

    app, client = session
    pid, base, project = goodbad(app.state.core, client, "라인 대기")
    client.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    data, did = png(), "c" * 32
    digest = hashlib.sha256(data).hexdigest()
    item = dict(decisionId=did, source="api", project=pid, time="2026-12-10T00:00:00+00:00",
                modelId="model", modelVersion=None, policyVersion=None, name="part.png", photoHash=digest,
                overrideHistory=[], policy={}, regions=[], reasons=[], verdict="재검", fieldImageAvailable=True)
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("create table if not exists mes.field_images(digest text primary key, data blob not null)")
        db.execute("insert into mes.field_images values(?,?)", (digest, data))
        decision_records.save(db, item)
    rid, card = propose(session, pid, "confirm_line", decision_id=did, body=dict(revision=0, verdict="OK"))
    assert card["target"]["review"]["imageAvailable"]
    end = finish(client, rid, card, visibleMs=800)
    assert end["state"] == "done", end["events"][-1]
    with decision_records.preview_connection(store.v2_dir(project)) as db:
        row = json.loads(db.execute("select body from mes.decisions where id=?", (did,)).fetchone()[0])
    assert row["verdict"] == "재검" and row["lineSecondCheck"]["state"] == "pending"
    # 2026-12-24: the card says that only two people make a pass, and no longer forecasts the state of the record.
    if card["target"]["review"].get("needsTwoPeople") is not True:
        raise Difference(("OK", row["verdict"], "pending"))


def test_legacy_copy_with_old_pointer_is_trial(session, inspection_project, tmp_path):
    import shutil

    app, client = session
    args, _, _ = inspection_project
    pid = args["project_id"]
    project = project_of(app.state.core, pid)
    stop_transport(app)
    source = Path(project["project_dir"])
    copied = tmp_path / "earlier"
    shutil.copytree(source, copied)
    old = dict(project, project_dir=str(copied), models_dir=str(copied / "models"))
    with store.transaction(old) as state:
        state.pop("designationHistory")
        store.add_job(state, "job_bcad1234", "training", last_state="done")
        state["activeModelId"] = "job_bcad1234"
    source.rename(tmp_path / "initial")
    shutil.copytree(copied, source)
    assert client.get(f"{API}/{pid}/designations").json()["activeModelId"] is None
    assert client.get(f"{API}/{pid}").json()["activeModelId"] is None
    assert inspection.is_trial(project, "job_bcad1234")
    assert "designationHistory" not in store.metadata(project)[0]
    assert designation.migrate(project)
    assert not inspection.is_trial(project, "job_bcad1234")


def test_mixed_commit_rolls_back_only_stale_request(session, inspection_project):
    from backend.api.v2.errors import ApiV2Error

    app, _ = session
    args, _, _ = inspection_project
    project = project_of(app.state.core, args["project_id"])
    root = inspection.home(project) / args["jid"]
    ready = Event()
    seen = []
    with inspection.connection(root) as db:
        db.execute("create table probe(n integer)")

    def request(n):
        def guard(db, item):
            seen.append((n, item))
            if n == 1:
                raise ApiV2Error(412, "revision_changed", "변경됨")

        def write(db):
            db.execute("insert into probe values(?)", (n,))
            decision_records.check_before_save.get()(db, n)
            return n

        token = decision_records.check_before_save.set(guard)
        try:
            return inspection._commit_review(project, root, "검사자", write)
        finally:
            decision_records.check_before_save.reset(token)

    with ThreadPoolExecutor(3) as pool:
        with store.project_lock(project):
            jobs = [pool.submit(request, n) for n in range(3)]
            for _ in range(300):
                if len(inspection._waiting_reviews.get((root, "검사자"), [])) == 3:
                    break
                ready.wait(.01)
            else:
                pytest.fail("세 요청이 함께 대기하지 않았습니다.")
        with pytest.raises(ApiV2Error) as rejected:
            jobs[1].result(timeout=20)
        assert rejected.value.status == 412 and jobs[0].result() == 0 and jobs[2].result() == 2
    assert sorted(seen) == [(0, 0), (1, 1), (2, 2)]
    with inspection.preview_connection(root) as db:
        assert [r[0] for r in db.execute("select n from probe order by n")] == [0, 2]


@pytest.mark.parametrize("tool", ["create_snapshot", "delete_project"])
def test_new_photo_tag_between_last_read_and_write(session, monkeypatch, tool):
    app, client = session
    pid = client.post(API, json=dict(name="사진 태그 보존")).json()["id"]
    base = f"{API}/{pid}"
    client.post(base + "/imports", files=[("files", ("a.png", png(), "image/png"))]).raise_for_status()
    photo, = client.get(base + "/photos").json()["items"]
    project = project_of(app.state.core, pid)
    args = {} if tool == "delete_project" else dict(body=dict(name="보관"))
    rid, card = propose(session, pid, tool, **args)
    assert card["type"] == "approval"
    with second_window(client) as peer:
        def add_tag():
            peer.post(base + "/photo-organize/apply", json=dict(
                selection=dict(ids=[photo["id"]]), addTags=["재확인"])).raise_for_status()
            with photo_pages.preview_connection(project) as db:
                assert db.execute("select tag from photo_tags").fetchone() == ("재확인",)

        seen = interleaved(app, monkeypatch, tool, add_tag)
        reply = submit(client, rid, card)
        reply.raise_for_status()
        end = wait(client, rid, "failed", "done")
    assert seen == [tool]
    if tool == "delete_project" and reply.json().get("removal", {}).get("complete"):
        assert client.get(base).status_code == 404
        raise Difference("photo_tags")
    assert end["events"][-1]["status"] == 412
    with photo_pages.preview_connection(project) as db:
        assert db.execute("select tag from photo_tags").fetchone() == ("재확인",)


def test_declining_first_designation_does_not_freeze_results(session, monkeypatch):
    _, client = session
    pid, project = detector(session)
    mid = "job_abcd1234"
    with store.transaction(project) as state:
        store.add_job(state, mid, "training", last_state="done",
                      resultSummary=dict(split="test", total=3, correct=2, mistakes=[]))
    monkeypatch.setattr(routes, "_model", lambda *args, **kwargs: {})
    assert "frozenResults" not in store.job_entry(project, mid)
    rid, card = propose(session, pid, "activate_model", model_id=mid, body=dict(reason="평가 확인"))
    decline(client, rid, card)
    assert store.metadata(project)[0]["activeModelId"] != mid
    frozen = store.job_entry(project, mid).get("frozenResults")
    if frozen:
        assert frozen["split"] == "test" and frozen["total"] == 3
        raise Difference("frozenResults")
