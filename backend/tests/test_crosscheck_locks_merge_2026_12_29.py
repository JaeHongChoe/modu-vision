"""Regression cases for the release locks. Open a lock only to prepare older data."""

import pytest
from fastapi.testclient import TestClient

from backend import release_gate, team_restore
from backend.api.v2 import decision_records, notice_follow
from backend.team_server import make_app
from backend.tests import test_notice_follow_2026_12_23 as notices
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.test_crosscheck_verdict import goodbad, stored_evaluation_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart
from backend.tests.test_release_lock_line import site  # noqa: F401
from backend.tests.test_restore_followup import isolated  # noqa: F401
from backend.tests.test_team_server import ORIGIN, login, team  # noqa: F401


def test_restore_does_not_say_a_closed_line_key_works(isolated, site, tmp_path, tmp_path_factory, capsys):  # noqa: F811
    _, _, base, keys = site
    folder = tmp_path_factory.mktemp("backup")
    archive, target = folder / "saved.tar.gz", folder / "restored"
    team_restore.backup(tmp_path, archive)
    capsys.readouterr()
    team_restore.restore(target, archive)
    message = capsys.readouterr().out
    api = TestClient(make_app(target, tmp_path / "dist", ORIGIN), base_url=ORIGIN)
    answer = api.post(base + "/models/operating/infer", headers={"Authorization": "Bearer " + keys[0]["key"]})
    if answer.status_code != 403 or "line_not_offered" not in answer.text:
        pytest.fail("the restored installation did not refuse the line request")
    assert "회수했던 라인 키로 다시 판정을 요청할 수 있고" not in message
    assert "사용할 수 있는 라인 키 · 검사 라인" not in message


@pytest.fixture
def inspection(team, monkeypatch, stored_evaluation_pass):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "출시 잠금 확인")
    return exits.Case((api, None, base, project), monkeypatch)


def test_a_model_pass_stored_as_ok_is_held(inspection, monkeypatch):
    with monkeypatch.context() as earlier:
        earlier.setattr(release_gate, "AUTOMATIC_PASS", True)
        inspection.automatic()
    if inspection.summary["counts"] != {"OK": 1}:
        pytest.fail("the earlier model did not pass the photo")
    # A spelling accepted by stored_values.record. No published writer of this spelling was found.
    inspection.record(lambda row: row.update(verdict="OK"))
    _restart(inspection.project)
    record, = inspection.api.get(inspection.base + "/decisions").raise_for_status().json()["items"]
    published = exits.notice(inspection)
    assert record["verdict"] in ("재검", "REVIEW")
    assert published in ("재검", "REVIEW")


def test_a_pass_before_webhook_registration_is_counted_once(inspection, monkeypatch):
    directory = inspection.receiver.directory
    with decision_records.connection(directory) as db:
        db.execute("delete from mes.hook")
    with monkeypatch.context() as earlier:
        earlier.setattr(release_gate, "AUTOMATIC_PASS", True)
        inspection.automatic()
        inspection.record_id = inspection.id
        notices.with_mail(inspection)
        notices.drain(inspection)
    with decision_records.connection(directory) as db:
        if inspection.summary["counts"] != {"OK": 1} or db.execute("select 1 from mes.notice_told").fetchone():
            pytest.fail("expected one pass with no previous delivery")
        db.execute("insert into mes.hook values(1,'','')")
        # Only the last change was absent in the earlier version.
        change = "models-own-pass-closed-2026-12"
        db.execute("delete from mes.notice_changes where change=?", (change,))
        db.execute("delete from mes.notice_change_items where change=?", (change,))
    notice_follow._seen.pop(str(directory), None)
    _restart(inspection.project, upgrade=True)
    notices.drain(inspection)
    notices.drain(inspection)
    with decision_records.connection(directory) as db:
        changed = [item["ended"] for item in notice_follow.changes(db) if item["kind"] == "upgrade"]
    mailed = [item["ended"] for item in notices.mails(inspection) if item["type"] == "passes_changed"]
    assert (changed, mailed) == ([1], [1])
