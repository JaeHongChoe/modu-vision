"""Two tabs of the same signed-in manager. Only a failed safety postcondition can xfail."""
import time

import pytest

from backend import upgrade_comparison
from backend.api.v2 import decision_records, inspection, inspection_folders, line_inference, line_keys, splits, store
from backend.tests.test_api_v2 import create, png
from backend.tests.test_crosscheck_verdict import goodbad, model_pass, stand_in, terminal, upload
from backend.tests.test_line_originals import line  # noqa: F401
from backend.tests.test_server_care_2026_12_22 import server, shown, units  # noqa: F401
from backend.tests.test_team_server import PASSWORD, login, team  # noqa: F401
from backend.tests.test_upgrade_comparison import data_of, finding, judged, report  # noqa: F401


class LostChange(AssertionError):
    pass


def require(condition, actual):
    if not condition:
        raise LostChange(actual)


def failed_write(send):
    try:
        return send().status_code
    except OSError as exc:
        assert exc.errno == 28
        return 500


@pytest.fixture
def manager(team):
    app, api = team
    api.headers.update(login(api, "admin"))
    return app.state.core, api


@pytest.fixture
def run(manager, monkeypatch):
    _, api = manager
    base = "/api/v2/projects/" + create(api, task="detection")
    monkeypatch.setattr(inspection, "Detector", lambda *args: object())
    monkeypatch.setattr(inspection, "run_policy", lambda *args: {"reviewThreshold": .5})
    monkeypatch.setattr(inspection.carry, "runtime_identity", lambda *args: "runtime")
    stand_in(monkeypatch, lambda name: dict(verdict="REVIEW", boxes=[dict(x=1, y=2, w=8, h=3, confidence=.5)]))
    path = upload(api, base, ["a.png"], model="job_bcad1234")
    assert terminal(api, path)["processed"] == 1
    return path


def test_unseen_defect_cannot_be_withdrawn(manager, run):
    _, api = manager
    url = run + "/photos/1/regions/0/decision"

    def region():
        return api.get(run + "/photos").json()["items"][0]["regionDecisions"][0]

    a, b = region(), region()
    assert a == b and a["decision"] is None
    api.put(url, json=dict(evidenceHash=a["evidenceHash"], decision="confirm")).raise_for_status()
    assert region()["decision"] == "confirm"
    late = api.put(url, json=dict(evidenceHash=b["evidenceHash"], decision="dismiss", expectedDecision=b["decision"]))
    saved = region()
    require(late.is_error and saved["decision"] == "confirm", (late.status_code, saved))


@pytest.mark.usefixtures("opened_release")
def test_resume_only_the_error_shown(line, monkeypatch):
    monkeypatch.setattr(line_inference, "prepare_line_model", lambda *args: None)
    folder = line.api.app.state.core.state.project_dir

    def stopped():
        keys = line.api.get(line.base + "/operations-status").json()["lineKeys"]
        return next(k for k in keys if k["id"] == line.key_id)["stopReason"] or ""

    line_keys.set_error(folder, line.key_id, time.time(), "처음 오류")
    assert "처음 오류" in stopped()
    path = f"{line.base}/inference-keys/{line.key_id}/resume"
    rows = line.api.get(line.base + "/operations-status").json()["lineKeys"]
    seen = next(k for k in rows if k["id"] == line.key_id)["stopNumber"]
    line.api.post(path, params={"expectedError": seen}).raise_for_status()
    assert not stopped()
    line_keys.set_error(folder, line.key_id, time.time(), "다음 오류")
    assert "다음 오류" in stopped()
    delayed = line.api.post(path, params={"expectedError": seen})
    assert delayed.status_code == 409 and "line_error_changed" in delayed.text
    current = stopped()
    require("다음 오류" in current, (delayed.status_code, current))
    line.api.post(path).raise_for_status()
    assert not stopped()


def test_unpin_only_the_inspection_shown(judged):
    _, api, _, base, first = judged
    second = upload(api, base, ["new.png"])
    assert terminal(api, second)["processed"] == 1
    other = second.rsplit("/", 1)[1]
    path = base + "/upgrade-reference"

    def pin(value):
        response = api.put(path, json={"runId": value})
        response.raise_for_status()
        assert response.json()["references"][0]["runId"] == value

    pin(first)
    api.put(path, json=dict(runId=None, expectedRunId=first)).raise_for_status()
    pin(other)
    delayed = api.put(path, json=dict(runId=None, expectedRunId=first))
    assert delayed.status_code == 409 and "upgrade_reference_changed" in delayed.text
    current = api.get("/api/v2/server/upgrade-comparisons").json()["references"][0]["runId"]
    require(current == other, (delayed.status_code, current))


def test_backup_count_retry_preserves_new_count(server, units):
    _, api, data = server
    units.text = shown(data, keep="MV_BACKUP_KEEP=5")
    base = "/api/v2/server/backups/"
    assert api.get(base + "controls").json()["keep"]["count"] == 5
    old = dict(password=PASSWORD, count=3, expectedCount=5, expectedCountSource="environment")
    assert api.put(base + "keep", json=old).json()["keep"]["count"] == 3
    assert api.put(base + "keep", json=dict(password=PASSWORD, count=14)).json()["keep"]["count"] == 14
    delayed = api.put(base + "keep", json=old)
    assert delayed.status_code == 409 and "backup_keep_changed" in delayed.text
    count = api.get(base + "controls").json()["keep"]["count"]
    require(count == 14, (delayed.status_code, count))


def test_copy_retention_retry_preserves_stop(server, monkeypatch):
    _, api, _ = server
    monkeypatch.setenv("MODU_INSPECTION_COPY_RETENTION_DAYS", "30")
    path = "/api/v2/server/copy-retention"
    assert api.get(path).json()["days"] == 30
    old = dict(password=PASSWORD, days=7, includeEarlier=False, expectedDays=30, expectedDaysSource="environment")
    assert api.put(path, json=old).json()["days"] == 7
    assert api.put(path, json=dict(password=PASSWORD, days=0, includeEarlier=False)).json()["days"] == 0
    delayed = api.put(path, json=old)
    assert delayed.status_code == 409 and "copy_retention_changed" in delayed.text
    days = api.get(path).json()["days"]
    require(days == 0, (delayed.status_code, days))


def test_rename_retry_preserves_correction(manager):
    _, api = manager
    path = "/api/session/users"

    def target():
        return next(u for u in api.get(path).json()["users"] if not u["administrator"])

    url = path + "/" + target()["id"]
    old = dict(display_name="검사 담당", expected_display_name=target()["display_name"])
    api.patch(url, json=old).raise_for_status()
    assert target()["display_name"] == "검사 담당"
    api.patch(url, json=dict(display_name="검사 책임")).raise_for_status()
    assert target()["display_name"] == "검사 책임"
    delayed = api.patch(url, json=old)
    assert delayed.status_code == 409 and delayed.json()["details"]["display_name"] == "검사 책임"
    current = target()["display_name"]
    require(current == "검사 책임", (delayed.status_code, current))


@pytest.mark.usefixtures("opened_release")
def test_retry_keeps_part_group_after_import(line, monkeypatch):
    item = line.confirmed(png(50), "NG", partId="part-1")
    body = dict(decisionId=item["decisionId"], decisionRevision=1)
    original = store.write_state
    interrupted = []

    def full(project, state):
        if state.get("fieldCandidates") and not interrupted:
            interrupted.append(True)
            raise OSError(28, "No space left on device")
        return original(project, state)

    with monkeypatch.context() as patch:
        patch.setattr(store, "write_state", full)
        first = failed_write(lambda: line.field("candidates", **body))
    assert interrupted and first >= 400
    photo, = store.read_state(line.project)["photos"].values()
    assert photo["groupKey"] == "part-1"
    retry = line.field("candidates", **body)
    retry.raise_for_status()
    other = line.confirmed(png(51), "NG", partId="part-1")
    line.field("candidates", decisionId=other["decisionId"], decisionRevision=1).raise_for_status()
    state = store.read_state(line.project)
    photos = state["photos"]
    assert len(photos) == 2
    groups = splits.part_groups(photos, state)
    require(len(groups) == 1, (first, retry.status_code, len(groups), [p.get("groupKey") for p in photos.values()]))


def test_delete_with_a_new_open_review(manager, run):
    _, api = manager
    url = run + "/photos/1/decision"
    policy = api.get(run).json()["policyRevision"]
    answer = api.post(url, json=dict(decision="NG", revision=0, policyRevision=policy))
    answer.raise_for_status()
    api.post(run + "/archive").raise_for_status()
    assert api.get(run).json()["reviewCount"] == 0
    api.delete(url, params=dict(revision=answer.json()["decisionRevision"],
                                policyRevision=policy, records="undo")).raise_for_status()
    assert api.get(run).json()["reviewCount"] == 1
    late = api.delete(run, params=dict(expectedReviewCount=0))
    assert late.status_code == 409 and late.json()["details"]["reviewCount"] == 1
    deleted = api.get(run + "/archive").json()["deletedAt"]
    require(late.is_error and not deleted, (late.status_code, deleted))


FOLDERS = "/api/v2/server/inspection-folders"


@pytest.fixture
def share(tmp_path_factory, monkeypatch):
    root = tmp_path_factory.mktemp("share")
    (root / "in").mkdir()
    (root / "out").mkdir()
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(root))
    return root


def register(api, share):
    return api.post(FOLDERS, json=dict(name="검사", input=str(share / "in"), output=str(share / "out")))


def test_resume_only_the_pause_shown(share, manager, monkeypatch):
    app, api = manager
    register(api, share).raise_for_status()
    stand_in(monkeypatch, model_pass)
    monkeypatch.setattr(inspection, "load_watch_model", lambda *args: object())
    _, base, _ = goodbad(app, api, "실시간 검사")
    started = api.post(base + "/models/model/inspections/watch", json=dict(folder="검사", quietSeconds=.1))
    started.raise_for_status()
    path = base + "/inspections/" + started.json()["id"]
    try:
        deadline = time.monotonic() + 20
        while api.get(path).json()["state"] != "running":
            assert time.monotonic() < deadline
            time.sleep(.05)
        for action in ("pause", "resume", "pause"):
            if action == "resume":
                seen = api.get(path).json()["stopNumber"]
                assert api.get(base + "/operations-status").json()["watches"][0]["stopNumber"] == seen
            params = {"expectedStop": seen} if action == "resume" else {}
            api.post(path + "/watch/" + action, params=params).raise_for_status()
            assert (api.get(path).json()["state"] == "paused") == (action == "pause")
        late = api.post(path + "/watch/resume", params={"expectedStop": seen})
        assert late.status_code == 409 and "stop_changed" in late.text
        assert late.json()["details"] == dict(stopNumber=seen + 1, stopReason="일시 정지", paused=True)
        state = api.get(path).json()["state"]
        require(state == "paused", (late.status_code, state))
        api.post(path + "/watch/resume").raise_for_status()
    finally:
        api.post(path + "/cancel").raise_for_status()
        terminal(api, path)


def test_registration_preserves_unrelated_text(share, manager):
    _, api = manager
    target = share / "out" / inspection_folders.MARK
    original = "작업자가 작성한 인수인계 기록".encode()
    target.write_bytes(original)
    reply = register(api, share)
    assert reply.status_code == 409 and "folder_mark_taken" in reply.text
    assert not api.get(FOLDERS).json()["items"]
    require(target.is_file() and target.read_bytes() == original, (reply.status_code, "original removed"))


def test_confirm_only_the_directory_checked(share, manager):
    _, api = manager
    register(api, share).raise_for_status()
    out = share / "out"
    (out / inspection_folders.MARK).unlink()
    row, = api.get(FOLDERS).json()["items"]
    assert row["outputMark"] == "missing" and row["revision"]
    out.rename(share / "before")
    out.mkdir()
    late = api.post(f"{FOLDERS}/{row['id']}/confirm-output",
                    headers={"X-Modu-Folder-Revision": row["revision"]},
                    params={"expectedDirectory": row["outputDirectory"]})
    assert late.status_code == 409 and "folder_changed" in late.text
    require(late.is_error and not (out / inspection_folders.MARK).exists(),
            (late.status_code, (out / inspection_folders.MARK).exists()))


def test_acknowledgement_survives_project_write_failure(manager, monkeypatch):
    app, api = manager
    _, base, project = goodbad(app, api, "사본 조치")
    path = base + "/operations-status/pass-copies/acknowledge"
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("""insert into mes.live_copy_returns(run,pid,name,photo,folder,state,reason,actor,at)
                      values('run-a',1,'run-a-1-p.png','p.png','sorted','missing','decision_changed',
                             'admin','2026-12-17T00:00:01+00:00')""")
    assert api.get(base + "/operations-status").json()["passCopyIssues"]["missing"] == 1
    body = dict(items=[dict(run="run-a", photoId=1)], note="부품 재검 완료")
    write = store.write_state
    interrupted = []

    def full(target, state):
        if any(e["event"] == "pass_copy_acknowledged" for e in state.get("accessHistory", [])):
            interrupted.append(True)
            raise OSError(28, "No space left on device")
        return write(target, state)

    with monkeypatch.context() as patch:
        patch.setattr(store, "write_state", full)
        first = failed_write(lambda: api.post(path, json=body))
    assert interrupted
    issues = api.get(base + "/operations-status").json()["passCopyIssues"]
    missing = issues["missing"] if issues else 0
    again = api.post(path, json=body)
    again.raise_for_status()
    assert api.post(path, json=body).json() == again.json()
    assert api.post(path, json=dict(body, note="다른 내용")).status_code == 409
    with decision_records.connection(store.v2_dir(project)) as db:
        note, = db.execute("select ackNote from mes.live_copy_returns where run='run-a'").fetchone()
    audit = [e for e in store.read_state(project).get("accessHistory", []) if e["event"] == "pass_copy_acknowledged"]
    require(note == body["note"] and len(audit) == 1, (first, missing, again.status_code, note, len(audit)))


def test_approval_does_not_escape_a_failed_audit(judged, monkeypatch):
    app, api, *_ = judged
    root = data_of(app)
    _, blocked = report(root, finding())
    path = f"/api/v2/server/upgrade-comparisons/{blocked['id']}/approval"
    body = dict(password=PASSWORD, reason="변경된 사진을 직접 확인했습니다.")
    interrupted = []

    def full(*args, **kwargs):
        interrupted.append(True)
        raise OSError(28, "No space left on device")

    with monkeypatch.context() as patch:
        patch.setattr(upgrade_comparison, "audit", full)
        first = failed_write(lambda: api.post(path, json=body))
    assert interrupted
    effective = upgrade_comparison.approval_for(root, blocked["next"], blocked["blocks"])
    retry = api.post(path, json=body)
    with app.state.team_accounts._db() as db:
        count, = db.execute("select count(*) from audit where action='upgrade.comparison.override'").fetchone()
    assert first >= 400 and retry.status_code == 200
    require(not effective and count == 1, (first, bool(effective), retry.status_code, count))


def test_mark_without_links_and_damaged_confirmation(share, manager, monkeypatch):
    _, api = manager
    target = share / "out" / inspection_folders.MARK
    os = inspection_folders.os
    sync = os.fsync

    def unavailable(*args, **kwargs):
        raise OSError("unsupported")

    with monkeypatch.context() as patch:
        patch.setattr(os, "link", unavailable)
        with os.scandir(target.parent) as entries:
            assert not list(entries)
        fd = os.open(target.parent, os.O_RDONLY)
        try:
            def fail_final(file):
                if target.exists():
                    raise OSError("full")
                sync(file)

            patch.setattr(os, "fsync", fail_final)
            with pytest.raises(OSError, match="full"):
                inspection_folders.write_mark(fd)
            assert not list(target.parent.iterdir())
            patch.setattr(os, "fsync", sync)
            row = register(api, share).json()
            assert inspection_folders.read_mark(fd)
        finally:
            os.close(fd)
    target.write_bytes(b"id: damaged")
    response = api.post(f"{FOLDERS}/{row['id']}/confirm-output")
    assert response.status_code == 409 and "folder_mark_taken" in response.text
    assert target.read_bytes() == b"id: damaged"


@pytest.mark.parametrize("legacy", [False, True])
def test_confirm_current_directory(share, manager, legacy):
    _, api = manager
    register(api, share).raise_for_status()
    out = share / "out"
    (out / inspection_folders.MARK).unlink()
    row, = api.get(FOLDERS).json()["items"]
    (out / "new").touch()
    response = api.post(f"{FOLDERS}/{row['id']}/confirm-output",
                        params={} if legacy else {"expectedDirectory": row["outputDirectory"]})
    assert response.json()["outputMark"] == "confirmed"


def test_old_watch_keeps_pause_while_adding_stop_number():
    import sqlite3
    from contextlib import closing
    from backend.api.v2 import watch

    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("create table watch_state(paused integer)")
        db.execute("insert into watch_state values(1)")
        db.execute("create table snapshots(id integer)")
        db.commit()
        db.execute("begin immediate")
        watch.ensure_activity(db)
        db.rollback()
        assert not db.execute("select 1 from sqlite_master where name='input_activity'").fetchone()
        assert watch.stop_number(db) == 0
        watch.record_stop(db)
        watch.record_stop(db)
        assert watch.stop_number(db) == 2
        assert db.execute("select * from watch_state").fetchone() == (1,)


def test_same_value_different_source_and_saved_off(server, units, monkeypatch):
    _, api, data = server
    units.text = shown(data, keep="MV_BACKUP_KEEP=5")
    keep = "/api/v2/server/backups/keep"
    api.put(keep, json=dict(password=PASSWORD, count=5)).raise_for_status()
    stale = dict(password=PASSWORD, count=3, expectedCount=5, expectedCountSource="environment")
    assert api.put(keep, json=stale).status_code == 409
    api.put(keep, json=dict(stale, expectedCountSource="saved")).raise_for_status()
    monkeypatch.setenv("MODU_INSPECTION_COPY_RETENTION_DAYS", "0")
    copies = "/api/v2/server/copy-retention"
    api.put(copies, json=dict(password=PASSWORD, days=0)).raise_for_status()
    body = dict(password=PASSWORD, days=1, expectedDays=0, expectedDaysSource="saved", includeEarlier=False)
    assert api.put(copies, json=dict(body, expectedDays=None)).status_code == 409
    api.put(copies, json=body).raise_for_status()


def test_pin_expects_no_reference(judged):
    _, api, _, base, first = judged
    path = base + "/upgrade-reference"
    body = dict(runId=first, expectedRunId=None)
    api.put(path, json=body).raise_for_status()
    assert api.put(path, json=body).status_code == 409
    api.put(path, json=dict(runId=None)).raise_for_status()


def test_rename_empty_expectation_is_checked(manager):
    _, api = manager
    path = "/api/session/users"
    target = next(u for u in api.get(path).json()["users"] if not u["administrator"])
    url = path + "/" + target["id"]
    body = dict(display_name="검사 담당", expected_display_name=None)
    assert api.patch(url, json=body).status_code == 409
    api.patch(url, json=dict(display_name="검사 담당")).raise_for_status()
    api.patch(url, json=dict(body, expected_display_name="검사 담당")).raise_for_status()


@pytest.mark.parametrize("seen", [None, 1, 2])
def test_delete_archived_with_no_increase(manager, run, seen):
    _, api = manager
    api.post(run + "/archive").raise_for_status()
    assert api.get(run).json()["reviewCount"] == 1
    api.delete(run, params={} if seen is None else {"expectedReviewCount": seen}).raise_for_status()
    assert api.get(run + "/archive").json()["deletedAt"]


@pytest.mark.usefixtures("opened_release")
def test_candidate_keeps_an_imported_key(line):
    from backend.tests.test_api_v2 import wait

    data = png(54)
    job = line.api.post(line.base + "/imports", files={"files": ("saved.png", data, "image/png")})
    assert wait(line.api, line.project["id"], job.json()["id"])["state"] == "done"
    with store.transaction(line.project) as state:
        photo, = state["photos"].values()
        photo["groupKey"] = "saved"
    item = line.confirmed(data, "NG", partId="field")
    line.field("candidates", decisionId=item["decisionId"], decisionRevision=1).raise_for_status()
    photo, = store.read_state(line.project)["photos"].values()
    assert photo["groupKey"] == "saved"


def test_failed_approval_publication_is_audited_and_retryable(judged, monkeypatch):
    app, api, *_ = judged
    root = data_of(app)
    _, blocked = report(root, finding())
    path = f"/api/v2/server/upgrade-comparisons/{blocked['id']}/approval"
    body = dict(password=PASSWORD, reason="변경된 판정을 직접 확인했습니다.")

    def full(*args):
        raise OSError(28, "No space left on device")

    with monkeypatch.context() as patch:
        patch.setattr(upgrade_comparison, "write_json", full)
        assert failed_write(lambda: api.post(path, json=body)) >= 400
    assert not upgrade_comparison.approval(root, blocked["id"])
    with app.state.team_accounts._db() as db:
        rows = db.execute("select decision from permission_audit where action='upgrade.comparison.override' order by seq")
        assert [r[0] for r in rows] == ["allowed", "failed"]
    api.post(path, json=body).raise_for_status()
    assert upgrade_comparison.approval(root, blocked["id"])["reason"] == body["reason"]


@pytest.mark.usefixtures("opened_release")
def test_line_repeats_are_one_stop_until_the_message_changes(line, monkeypatch):
    folder = line.api.app.state.core.state.project_dir
    path = f"{line.base}/inference-keys/{line.key_id}/resume"
    monkeypatch.setattr(line_inference, "prepare_line_model", lambda *args: None)

    def error(text):
        line_keys.set_error(folder, line.key_id, time.time(), text)

    def number():
        rows = line.api.get(line.base + "/operations-status").json()["lineKeys"]
        return next(k for k in rows if k["id"] == line.key_id)["stopNumber"]

    error("처음 오류")
    seen = number()
    with line_keys.connect(folder) as db:
        db.execute("update key_errors set first_number=null where id=?", (line.key_id,))
    for _ in range(3):
        error("처음 오류")
    assert number() == seen + 3
    line.api.post(path, params={"expectedError": seen}).raise_for_status()
    error("처음 오류")
    assert line.api.post(path, params={"expectedError": seen}).status_code == 409
    again = number()
    error("다른 오류")
    assert line.api.post(path, params={"expectedError": again}).status_code == 409
    error("처음 오류")
    assert line.api.post(path, params={"expectedError": again}).status_code == 409
    monkeypatch.setattr(line_inference, "prepare_line_model", lambda *args: error("처음 오류"))
    assert line.api.post(path).json()["code"] == "inference_busy"
