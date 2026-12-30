"""Independent checks of records shared by the December 29 changes."""
import pytest

from backend.api.v2 import evaluation_orientation as orientation, routes, store
from backend.tests import test_evaluation_orientation_2026_12_22 as old
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_assistant_photo_edits import two_photos  # noqa: F401
from backend.tests.test_team_assistant import session  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401
from backend.tests.test_evaluation_orientation_2026_12_22 import prepared, verified  # noqa: F401
from backend.tests.test_evaluation_seams_2026_12_29 import fast_model, inputs_known
from backend.tests.test_found_miss_needs_two_2026_12_29 import found, plant  # noqa: F401
from backend.tests.test_restore_followup import camera, isolated  # noqa: F401
from backend.tests.test_seams_second_2026_12_29 import on_validation
from backend.tests.test_v2_evaluation_charts import MODEL, seeded  # noqa: F401


def test_repeated_photo_number_in_old_result(prepared):
    _, project, _ = prepared
    fast_model(project, evaluation={("test", 0)})
    with store.edit_job(project, MODEL) as job:
        rows = job["evaluation"]["predictionRows"]
        assert rows[0]["name"] != rows[1]["name"]
        rows[0]["photoId"] = rows[1]["photoId"]
    inputs_known(project)
    old.started(project)
    assert old.rule(project) == "held"


def test_first_view_finishes_after_test_measurement(prepared, monkeypatch):
    _, project, _ = prepared
    fast_model(project)
    with store.edit_job(project, MODEL) as job:
        test = dict(job["evaluation"], readUpright=True, heldOut=True)
        job["evaluation"] = on_validation(readUpright=True)
    entry = old.started(project)
    assert orientation.stands(project, MODEL)

    calls = []

    def finish_test(*args):
        calls.append(True)
        if len(calls) == 2:
            return {k: test[k] for k in orientation.SAME}
        # The first reader already has its validation figures. The search ends
        # and a second reader publishes the held-out evaluation before it returns.
        first = {k: entry["evaluation"][k] for k in orientation.SAME}
        routes._evaluate_classes(None, project, MODEL, None, entry, {}, True)
        assert orientation.idle(60) and orientation.stands(project, MODEL)
        return first

    monkeypatch.setattr(routes, "_model_results", finish_test)
    monkeypatch.setattr(routes, "_measure", lambda *args: (test, entry["evaluatedFiles"]["files"]))
    assert routes._record_results(None, project, MODEL, "후보", entry)["split"] == "test"
    assert orientation.idle(60)
    latest = store.job_entry(project, MODEL)
    assert latest["evaluation"]["split"] == "test"
    assert latest["frozenResults"]["split"] == "test" and len(calls) == 2
    assert orientation.stands(project, MODEL)


def test_first_view_stops_after_two_builds_on_manifest_changes(prepared, monkeypatch):
    _, project, _ = prepared
    fast_model(project)
    initial = store.job_entry(project, MODEL)
    builds = []

    def change_manifest(*args):
        builds.append(True)
        with store.edit_job(project, MODEL) as job:
            job["manifestDigest"] = str(len(builds)) * 64
        return dict(total=len(builds))

    monkeypatch.setattr(routes, "_model_results", change_manifest)
    result = routes._record_results(None, project, MODEL, "후보", initial)
    assert result["total"] == len(builds) == 2
    assert "frozenResults" not in store.job_entry(project, MODEL)


def test_failed_orientation_thread_start(prepared, monkeypatch):
    from collections import deque

    _, project, _ = prepared
    fast_model(project)
    assert orientation.idle(60)
    monkeypatch.setattr(orientation, "_work", orientation.threading.Condition())
    monkeypatch.setattr(orientation, "_worker", None)
    monkeypatch.setattr(orientation, "_waiting", deque())
    monkeypatch.setattr(orientation, "_again", {})

    def fail(thread):
        assert thread.name == "PhotoOrientation"
        raise RuntimeError("thread unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(orientation.threading.Thread, "start", fail)
        orientation.schedule(project)
    assert not orientation.stands(project, MODEL)
    assert not orientation.checking(project) and not orientation.required(project, MODEL).get("checking")
    assert orientation._worker is None and str(project["project_dir"]) in orientation._again


@pytest.mark.parametrize("tool", ["patch_photo", "bulk_move"])
@pytest.mark.parametrize("good", [False, True])
def test_card_after_destination_changes_role(session, two_photos, tool, good):
    from backend.tests.test_api_v2 import photos, save_good_label
    from backend.tests.test_assistant_approval_door_2026_12_24 import propose
    from backend.tests.test_assistant_product_journeys import respond
    from backend.tests.test_team_assistant import wait

    api = session[1]
    pid, (photo, _) = two_photos
    base = "/api/v2/projects/" + pid
    for name in ("일반", "찍힘"):
        api.post(base + "/labels", json=dict(name=name)).raise_for_status()
    save_good_label(api, base, "찍힘" if good else "일반").raise_for_status()
    body = dict(label="찍힘", expectedNormal=not good)
    args = dict(photo_id=photo, body=body) if tool == "patch_photo" else dict(body=dict(body, ids=[photo]))
    rid, card = propose(session, pid, "선택한 사진을 찍힘으로 옮기십시오.",
                        ("list_photos", dict(project_id=pid, limit=2)), (tool, dict(project_id=pid, **args)))
    assert card["type"] == "approval" and card["target"]["label"] == "찍힘"
    assert card["target"].get("destinationNormal", False) is good
    changed = "일반" if good else "찍힘"
    save_good_label(api, base, changed).raise_for_status()
    assert api.get(base).json()["normalLabel"] == changed
    respond(api, rid, "approval", card, approve=True)
    end = wait(api, rid, "done", "failed")
    saved = next(row for row in photos(api, pid)["items"] if row["id"] == photo)
    assert end["state"] == "failed" and saved["label"] is None


def test_project_deletion_with_new_excluded_original(session):
    import json
    from backend.tests.test_api_v2 import create, imported, photos

    api = session[1]
    pid = create(api)
    base = "/api/v2/projects/" + pid
    preview = base + "/removal-holds?includeProject=true"
    shown = api.get(preview).raise_for_status().json()
    assert shown["photos"] == shown["excluded"] == 0
    imported(api, pid, per_label=1)
    chosen = {p["id"]: p["revision"] for p in photos(api, pid)["items"]}
    assert len(chosen) == 2
    api.post(base + "/photos/exclude", json=dict(ids=list(chosen), revisions=chosen)).raise_for_status()
    assert api.get(base + "/photos/excluded").json()["total"] == 2
    result = api.delete(base, params=dict(expectedPhotos=0, expectedExcluded=0, expectedName=shown["name"], expectedModels=shown["models"],
                                          expectedHolds=json.dumps(shown["holds"])))
    assert result.status_code == 409 and api.get(base + "/photos/excluded").json()["total"] == 2
    assert result.json()["details"]["excluded"] == api.get(preview).json()["excluded"] == 2
    assert api.delete(base).raise_for_status().json()["removed"]["excluded"] == 2


def _misses(project, pid):
    from backend.api.v2 import photo_pages

    with photo_pages.connection(project) as db:
        return db.execute("select model,sha256 from missed_defects where kind='missed' and photo=?", (pid,)).fetchall()


@pytest.mark.parametrize("after", [-1, 0, 500, 1000], ids=["before-commit", "before-files", "half", "before-unlink"])
def test_delete_thousand_interrupted(found, monkeypatch, after):
    import hashlib

    from backend.api.v2 import model_manifests, moves
    from backend.tests.test_api_v2 import png

    api, _, base, project, pid = found
    with store.transaction(project) as state:
        source = state["photos"][pid]
        chosen = {pid: source["revision"]}
        digest = source["sha256"]
        for number in range(999):
            data = png(70, number)
            key = store.new_photo_id()
            name = f"batch-{number}.png"
            photo = dict(source, file=name, name=name, sha256=hashlib.sha256(data).hexdigest())
            store.photo_path(project, photo).write_bytes(data)
            state["photos"][key] = photo
            chosen[key] = photo["revision"]
        paths = [store.photo_path(project, state["photos"][key]) for key in chosen]
        left = set(state["photos"]) - chosen.keys()

    finish = moves._finish_delete
    count = 0

    def cut(*args):
        nonlocal count
        if count == after:
            raise OSError(28, "interrupted cleanup")
        finish(*args)
        count += 1
        if count == after == 1000:
            raise OSError(28, "interrupted after the last file")

    def before_commit(*args):
        assert moves.journal(project).exists()
        raise OSError(28, "catalogue not committed")

    with monkeypatch.context() as patch:
        if after == -1:
            patch.setattr(routes, "_commit_photos", before_commit)
            # A stopped process cannot perform the in-request recovery.
            patch.setattr(moves, "recover", lambda *_: None)
        patch.setattr(moves, "_finish_delete", cut)
        try:
            failed = api.post(base + "/photos/delete", json=dict(ids=list(chosen), revisions=chosen))
        except OSError as exc:
            assert exc.errno == 28
        else:
            assert failed.status_code >= 500
    assert count == max(after, 0) and moves.journal(project).exists()
    assert sum(p.is_file() for p in paths) == 1000 - count
    moves.recover(project)
    moves.recover(project)
    assert not moves.journal(project).exists()
    state = store.read_state(project)
    if after == -1:
        from backend.tests.test_found_miss_needs_two_2026_12_29 import warning
        assert all(p.is_file() for p in paths) and set(state["photos"]) == left | chosen.keys()
        assert warning(api, base) == "missed_defects"
        return
    assert not any(p.exists() for p in paths)
    assert set(state["photos"]) == left
    assert _misses(project, pid) == [(MODEL, digest)]
    assert model_manifests.object_path(project, digest).is_file()
    assert model_manifests.input_change(state, state["jobs"][MODEL]) == dict(change="gone", photos=1)


def test_one_found_miss_after_restore_then_exclude(found):
    api, _, base, project, pid = found
    path = base + "/photos/"
    revision = store.read_state(project)["photos"][pid]["revision"]
    original = dict(ids=[pid], revisions={pid: revision})
    api.post(path + "exclude", json=original).raise_for_status()
    once = _misses(project, pid)
    assert len(once) == 1
    api.post(path + "restore", json=original).raise_for_status()
    current = store.read_state(project)["photos"][pid]
    assert current["revision"] > revision
    api.post(path + "exclude", json=dict(ids=[pid], revisions={pid: current["revision"]})).raise_for_status()
    assert api.post(path + "excluded/delete", json=original).status_code == 409
    assert _misses(project, pid) == once


def test_unseen_workload_without_old_scores_during_reject_hold(server, monkeypatch, tmp_path):
    import hashlib

    from backend.api.v2 import calibration, report_tables, unseen_comparison
    from backend.tests.test_day_one_routing import _inspect
    from backend.tests.test_reject_samples_2026_12_29 import cases, prepare

    api, pid, project = prepare(server, monkeypatch, tmp_path, 1)
    data = cases()["other.png"]
    with store.transaction(project) as state:
        state[calibration.STATE] = {"model": dict(automaticReject=False)}
    assert calibration.project_reject_hold(project, state, "model") == "calibration"
    actual = _inspect(api, pid, [("other.png", data)])["other.png"]
    assert actual["verdict"] == "REVIEW" and actual["reason"] == "reject_suspended"
    model_state = {"photos": {"other": {"sha256": hashlib.sha256(data).hexdigest()}}}
    policy = {"automaticPassSuspended": True, "automaticRejectHeld": True}
    monkeypatch.setattr(report_tables, "model_rows", lambda *_: ({}, model_state, {}, policy, [], False))
    report = dict(calls={"model": {"other": "NG"}}, basis=model_state, result={"counts": {"model": {}}})
    unseen_comparison.current_workload(None, project, report)
    counts = report["result"]["counts"]["model"]
    assert counts["failed"] == 1
    assert counts["toPerson"] == 1


@pytest.mark.parametrize("cutoff", [None, .99])
def test_repeating_a_persons_reject(server, monkeypatch, tmp_path, cutoff):
    from backend.tests.photo_shown import look
    from backend.tests.test_api_v2 import png
    from backend.tests.test_day_one_routing import _inspect
    from backend.tests.test_reject_samples_2026_12_29 import prepare

    api, pid, project = prepare(server, monkeypatch, tmp_path, 100)
    if cutoff:
        from backend.api.v2 import inspection
        inspection.classifier().metadata["passGate"]["cutoff"] = cutoff
    files = [("again.png", png(120))]
    first = _inspect(api, pid, files)["again.png"]
    assert first["reason"] == "reject_sample"
    url = first["previewUrl"].split("/photos/")[0]
    look(api, url, first["id"])
    api.post(f"{url}/photos/{first['id']}/decision", json=dict(
        decision="NG", revision=0, policyRevision=api.get(url).json()["policyRevision"])).raise_for_status()
    repeated = _inspect(api, pid, files)["again.png"]
    assert not repeated.get("rejectSample") and repeated["decision"] == "NG"
    assert repeated["decisionSourceRun"] == url.rsplit("/", 1)[1]
    if cutoff:
        assert repeated["sampleOf"] == "NG" and repeated["fieldAssignment"]["sampled"]
    else:
        assert not repeated.get("sampleOf") and repeated["verdict"] == "NG"
    second = repeated["previewUrl"].split("/photos/")[0]
    assert url != second
    count = api.get(second).raise_for_status().json()["reviewCount"]
    assert count == 0
    from backend.api.v2 import calibration, decision_records
    with decision_records.connection(store.v2_dir(project)) as db:
        assert calibration.sampled_rejects(db, "model", 0.) == (1, 0)
    api.delete(f"{url}/photos/{first['id']}/decision", params=dict(
        revision=1, policyRevision=api.get(url).json()["policyRevision"])).raise_for_status()
    assert api.get(second).raise_for_status().json()["reviewCount"] == 1


def test_device_after_runtime_fallback(tmp_path, monkeypatch):
    from backend import inspection_device as device
    from backend.api.v2 import acceleration
    from backend.engine import inspection_session
    from backend.tests.test_inspection_device import FakeSession, fake_ort, gpus

    monkeypatch.setenv("MV_DATA", str(tmp_path))
    monkeypatch.delenv("MV_INSPECTION_DEVICE", raising=False)
    monkeypatch.setattr(device, "_cpu_graphs", {})
    ort = fake_ort(monkeypatch)
    gpus(monkeypatch, ["A"])
    probe = device.probe({})
    assert probe["device"] == "cuda:0"
    from backend.tests.prepared_installation import prepare
    prepare(tmp_path)
    device.write(tmp_path, probe)
    monkeypatch.setenv("MODU_PATCH_ORT_DEVICE", probe["device"])
    engine = FakeSession(ort, ["CUDAExecutionProvider"])
    monkeypatch.setattr(inspection_session, "_reference", lambda *_: engine)
    runtime = inspection_session.session(tmp_path / "model.onnx")
    assert device.fallback() is None
    engine.cuda = False
    runtime.run(None, {})
    assert "CPU" in device.fallback()["message"]
    view = acceleration.inspection_device_view()
    assert view == dict(device="cpu", **device.fallback())


@pytest.mark.parametrize("fail_write", [False, True])
def test_resumed_watch_releases_old_directory(camera, monkeypatch, fail_write):
    import json
    from backend.api.v2 import inspection
    from backend.api.v2.errors import ApiV2Error
    from backend.api.v2.inspection_folders import folder_mark
    from backend.tests.folder_admin import admin_client, grant
    from backend.tests.test_api_v2 import png
    from backend.tests.test_restore_followup import client, until

    root, share, pid, run, seen = camera
    folders = "/api/v2/server/inspection-folders"
    status = f"/api/v2/projects/{pid}/operations-status"
    with client(root) as api, admin_client(api.app) as admin:
        pending, = admin.get(folders).json()["allowedFolders"]
        grant(admin, share, pendingId=pending["id"]).raise_for_status()
        before, = api.get(status).json()["watches"]
        assert before["canResume"] and before["state"] == "stopped"
        original, = admin.get(folders).json()["items"]
        admin.delete(f"{folders}/{original['id']}", headers={
            "X-Modu-Folder-Revision": original["revision"]}).raise_for_status()
        other = share / "other"
        other.mkdir()
        added = admin.post(folders, json=dict(name=original["name"], input=str(other))).raise_for_status().json()
        assert added["id"] != original["id"]
        if fail_write:
            def refuse(*args, **kwargs):
                if kwargs.get("watch_folders"):
                    raise ApiV2Error(503, "busy", "작업 기록을 저장하지 못했습니다.")
                return transition(*args, **kwargs)

            transition = type(inspection.ledger()).transition
            monkeypatch.setattr(type(inspection.ledger()), "transition", refuse)
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event

        start = f"/api/v2/projects/{pid}/models/test/inspections/watch"
        claimed, proceed = Event(), Event()
        only = inspection._only_watch

        def before_ledger(*args):
            claimed.set()
            assert proceed.wait(30)
            return only(*args)

        monkeypatch.setattr(inspection, "_only_watch", before_ledger)
        with ThreadPoolExecutor(1) as pool:
            pending = pool.submit(api.post, run + "/watch/resume", params=dict(expectedStop=before["stopNumber"]))
            try:
                assert claimed.wait(30)
                racing = api.post(start, json=dict(folder=added["name"], folderMark=folder_mark(added, "input"),
                                                   quietSeconds=.1))
                assert racing.status_code == 409 and racing.json()["code"] == "watch_input_in_use"
            finally:
                proceed.set()
            resumed = pending.result(30)
        jid = run.rsplit("/", 1)[1]
        if fail_write:
            assert resumed.status_code == 503
            assert inspection.ledger().get(jid).state == "interrupted"
            assert api.get(status).json()["watches"][0]["state"] == "stopped"
            assert seen == ["first.png"]
        else:
            assert resumed.status_code == 200, resumed.text
            spec = json.loads(inspection.ledger().record(jid)["spec_json"])
            assert spec["watchFolderIdentity"] == [other.stat().st_dev, other.stat().st_ino]
            (other / "different.png").write_bytes(png(118))
            until(lambda: "different.png" in seen or api.get(run).json()["state"] == "failed")
            assert "different.png" in seen and api.get(run).json()["state"] == "running"
            # A deliberate migration. A free folder is assigned to another camera.
            free = admin.post(folders, json=dict(name="이전 위치", input=str(share / "in"))).raise_for_status().json()
            assert free["id"] != added["id"]
            second = api.post(start, json=dict(folder=free["name"], folderMark=folder_mark(free, "input"),
                                               quietSeconds=.1))
            assert second.status_code == 202


def test_change_watch_reads_model_call_before_draw(server, monkeypatch, tmp_path):
    import csv
    from backend.api.v2 import drift_watch
    from backend.tests.test_api_v2 import png
    from backend.tests.test_crosscheck_paths import today
    from backend.tests.test_day_one_routing import _inspect
    from backend.tests.test_reject_samples_2026_12_29 import prepare

    api, pid, project = prepare(server, monkeypatch, tmp_path, 100)
    row = _inspect(api, pid, [("sample.png", png(101))])["sample.png"]
    assert row["reason"] == "reject_sample" and row["sampleOf"] == "NG"
    base = f"/api/v2/projects/{pid}"
    run = row["previewUrl"].split("/photos/")[0]
    table = api.get(run + "/results.csv").raise_for_status().content.decode("utf-8-sig")
    line, = csv.DictReader(table.splitlines())
    assert line["현재 판정"] == "재검"
    assert today(api, base) == dict(inspected=1, passed=0, failed=0, waiting=1)
    assert api.get(base + "/operation-trends").raise_for_status().json()["totals"]["pending"] == 1
    record, = drift_watch.window(store.v2_dir(project), "model", None)
    assert record["rejectSample"] and not record.get("fieldAssignment")
    from backend.api.v2 import drift, operation_trends
    assert record["modelVerdict"] == "NG"
    for saved in (record, dict(record, modelVerdict="REVIEW")):
        assert drift_watch.ledger_call(saved) == "reject"
        assert drift.summarize([saved], {}, drift.Thresholds())["reviewRate"] == 0
        assert operation_trends.initial_verdict(dict(saved, overrideHistory=[{}])) == "재검"


def test_validation_photo_in_place_of_turned_test_photo(prepared, verified, monkeypatch):
    from backend.api.v2 import designation

    api, project, base = prepared
    photos = fast_model(project, evaluation={("test", 0)})
    old.no_samples(project)
    other = next(pid for pid, photo in photos.items() if photo["split"] == "val" and photo["label"] == "NG")
    with store.edit_job(project, MODEL) as job:
        rows = job["evaluation"]["predictionRows"]
        assert rows[0]["name"] == "photo-0.jpg" and rows[0]["truth"] == "NG"
        rows[0].update(photoId=other, name=photos[other]["name"])
        assert len(set(row["photoId"] for row in rows)) == len(rows)
    inputs_known(project)
    kept = old.started(project)[orientation.KEY]
    state = store.read_state(project)
    facts = designation.stored_pass_facts(project, state, MODEL)
    rule = designation.model_criterion(project, state, MODEL, facts)["rule"]
    # Simulate sufficient field evidence and one confident good prediction.
    # The product still determines whether that answer may go out as a pass.
    old.stand_in(monkeypatch, old.model_pass)
    run = old.upload(api, base, ["part.png"], model=MODEL)
    status = old.terminal(api, run)
    assert status["state"] in ("completed", "needs_review"), status
    passes = old.passed(api, run)
    from backend.api.v2 import classification_assessment
    assessment = classification_assessment.read(project, state, MODEL, state["jobs"][MODEL])
    assert assessment.held_out_problem["reason"] == "manifest_mismatch"
    assert kept["status"] == "unknown" and kept["unread"] == 1
    assert rule == "held" and passes == 0, (kept, rule, status)


@pytest.mark.parametrize("part", ["test", "val"])
@pytest.mark.parametrize("bad", ["duplicate", "missing", "other"])
def test_rows_belong_to_one_partition(prepared, part, bad):
    _, project, _ = prepared
    photos = fast_model(project)
    with store.edit_job(project, MODEL) as entry:
        evaluation = entry["evaluation"]
        ids = [pid for pid, photo in photos.items() if photo["split"] == part]
        if part == "val":
            evaluation.update(on_validation(predictionRows=[
                dict(photoId=pid, name=photos[pid]["name"], truth=t, prediction=p, confidence=c)
                for pid, (t, p, c) in zip(ids, old.VALIDATION)
            ]))
        first = evaluation["predictionRows"][0]
        if bad == "missing":
            first.pop("photoId")
        elif bad == "duplicate":
            first["photoId"] = ids[1]
        else:
            first["photoId"] = next(pid for pid, photo in photos.items() if photo["split"] != part)
    inputs_known(project)
    assert old.started(project)[orientation.KEY]["status"] == "unknown"


def test_destination_role_seen_by_page_and_legacy_caller(session, two_photos):
    from backend.tests.test_api_v2 import photos, save_good_label

    api = session[1]
    pid, (one, two) = two_photos
    base = f"/api/v2/projects/{pid}"
    for label in ("일반", "찍힘"):
        api.post(base + "/labels", json=dict(name=label)).raise_for_status()
    save_good_label(api, base, "일반").raise_for_status()
    body = dict(ids=[one], revisions={one: 0}, label="찍힘", expectedNormal=False)
    save_good_label(api, base, "찍힘").raise_for_status()
    refused = api.post(base + "/photos/move", json=body)
    assert refused.status_code == 409 and refused.json()["code"] == "label_role_changed"
    assert refused.json()["details"]["normalLabel"] == "찍힘"
    assert all(not p.get("label") for p in photos(api, pid)["items"])
    # A script from before the role check has only the photo revision.
    api.patch(base + "/photos/" + two, json=dict(label="찍힘", revision=0)).raise_for_status()
    save_good_label(api, base, "일반").raise_for_status()
    api.post(base + "/photos/move", json=body).raise_for_status()
    assert all(p["label"] == "찍힘" for p in photos(api, pid)["items"])


@pytest.mark.parametrize("failure", ["timeout", "signal"])
def test_failed_device_child_falls_back_once(tmp_path, monkeypatch, capsys, failure):
    import subprocess

    from backend import inspection_device as device

    calls = []

    def child(argv, *, capture_output, timeout):
        calls.append((capture_output, timeout))
        if failure == "timeout":
            raise subprocess.TimeoutExpired(argv, timeout)
        return subprocess.CompletedProcess(argv, -9, b"", b"")

    from backend.tests.prepared_installation import prepare
    prepare(tmp_path)
    with monkeypatch.context() as patch:
        patch.setattr(device.subprocess, "run", child)
        assert device.main(["probe", "--data", str(tmp_path), "--print-device"]) == 0
    output = capsys.readouterr()
    record = device.read(tmp_path)
    assert calls == [(True, 120)]
    assert record["device"] == output.out.strip() == "cpu"
    assert record["reason"] == "provider_failed"
    assert output.err.splitlines() == [record["message"], record["fix"]]
    assert ("시간 안에" if failure == "timeout" else "신호 9") in record["message"]


@pytest.fixture
def no_thread(monkeypatch, tmp_path):
    import threading

    def fail(thread):
        raise RuntimeError("thread unavailable")

    monkeypatch.setattr(threading.Thread, "start", fail)
    (tmp_path / "v2").mkdir()
    return dict(id="test", project_dir=str(tmp_path), task="classification")


def test_no_pending_model_or_project_check(no_thread, monkeypatch):
    from types import SimpleNamespace
    from backend.api.v2 import missed_evidence, original_transfer, session_reuse

    project = no_thread
    with pytest.raises(RuntimeError, match="thread unavailable"):
        session_reuse.schedule(project, MODEL)
    assert (project["id"], MODEL) not in session_reuse._checking
    with pytest.raises(RuntimeError, match="thread unavailable"):
        original_transfer.start(project)
    assert original_transfer.marker(project) not in original_transfer._workers
    monkeypatch.setattr(missed_evidence, "_late", {str(store.v2_dir(project)): project})
    with pytest.raises(RuntimeError, match="thread unavailable"):
        missed_evidence.start_reading(SimpleNamespace(state=SimpleNamespace(inspection_shutdown=None)))
    assert not missed_evidence.reading(project)


def test_no_pending_return_or_comparison(no_thread, monkeypatch):
    from collections import deque
    from backend.api.v2 import carried

    project = no_thread
    key = carried._key(project)
    monkeypatch.setattr(carried, "_tasks", deque())
    monkeypatch.setattr(carried, "_work", carried.threading.Condition())
    monkeypatch.setattr(carried, "_worker", None)
    monkeypatch.setattr(carried, "_open", {key: 1})
    monkeypatch.setattr(carried, "_failed", {})
    carried._later(project, True)
    assert not carried._tasks and not carried._open and carried._worker is None
    with pytest.raises(RuntimeError, match="thread unavailable"):
        carried.start_check(project)
    assert key not in carried._checking
    assert not carried.compare(project)
    assert key in carried._failed and key not in carried._checking and key not in carried._comparing


def test_no_inspection_worker_or_retry(no_thread, monkeypatch):
    from backend.api.v2 import inspection

    project, root = no_thread, store.v2_dir(no_thread)
    monkeypatch.setattr(inspection, "registered_job", lambda *_: dict(state="stopping"))
    with pytest.raises(RuntimeError, match="thread unavailable"):
        inspection.launch(None, project, root)
    assert root not in inspection._workers
    with pytest.raises(RuntimeError, match="thread unavailable"):
        inspection.launch_later(None, project, root, None)
    assert root not in inspection._later
    failed = []
    monkeypatch.setattr(inspection.unstarted, "failed", lambda directory, *_: failed.append(directory))
    inspection.resume_after(None, [(None, root, project)])
    assert failed == [root]


def test_no_pending_line_original(no_thread):
    from backend.api.v2 import line_originals

    writer = line_originals._Writer()
    writer.put(no_thread, dict(photoHash="a", decisionId="d"), b"photo", line_originals.REVIEW)
    assert not writer.jobs and not writer.waiting and writer.bytes == 0 and writer.thread is None
    assert next(iter(writer.failures.values()))[2] == "write_failed"


def test_no_pending_search_after_failed_resume(no_thread, monkeypatch):
    from types import SimpleNamespace
    from backend.api.v2 import search_jobs

    failed = []
    monkeypatch.setattr(store, "job_entry", lambda *_: {})
    monkeypatch.setattr(search_jobs, "resume_request", lambda *_: SimpleNamespace(state=SimpleNamespace()))
    monkeypatch.setattr(search_jobs, "abandon", lambda project, jid, why: failed.append(jid))
    search_jobs.resume(None, no_thread, "job", 0)
    assert failed == ["job"]
