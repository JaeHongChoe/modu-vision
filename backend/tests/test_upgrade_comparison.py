"""The rules of the comparison before and after an upgrade, its approval, and the administrator's screen for it."""
from contextlib import closing
import hashlib
import json
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from backend import upgrade_comparison as comparison, upgrade_return
from backend.api.v2 import line_inference
from backend.tests.test_api_v2 import png
from backend.tests.test_api_v2_lifecycle import routes_project
from backend.tests.test_crosscheck_verdict import goodbad, model_pass, stand_in, terminal, upload
from backend.tests.test_team_server import PASSWORD, login, team  # noqa: F401  (fixture)

NEXT = "a" * 40


def answer(verdict="NG", **fields):
    return comparison.meaning(dict(verdict=verdict, score=.9, **fields))


HELD = answer("REVIEW", reason="automatic_pass_suspended", verdictAtThreshold="OK")
NONE = comparison.meaning(dict(processingError="processing_failed"))


@pytest.mark.parametrize("before,after,what", [
    (answer("NG"), answer("OK"), "new_pass"),
    (answer("REVIEW"), answer("OK"), "new_pass"),
    (answer("NG"), HELD, "new_pass"),                                       # only the missing evidence stops it now
    (answer("REVIEW", verdictAtThreshold="NG"), HELD, "new_pass"),
    (NONE, answer("OK"), "new_pass"),                                       # nothing says it used to pass
    (HELD, answer("OK"), "new_pass"),
    (answer("OK"), answer("NG"), "lost_pass"),
    (answer("OK"), answer("REVIEW", reason="low_confidence"), "lost_pass"),
    (answer("NG"), answer("REVIEW"), "changed"),
    (answer("NG"), answer("NG"), "same"),
    (answer("NG"), NONE, "not_compared"),
    (answer("NG"), comparison.meaning(dict(processingError="unreadable")), "not_compared"),
    (NONE, NONE, "both_none"),
    (answer("NG"), comparison.meaning(dict(prediction="scratch")), "not_compared"),
    (comparison.meaning(dict(prediction="a")), comparison.meaning(dict(prediction="b")), "changed"),
])
def test_only_the_direction_towards_a_pass_or_a_missing_answer_blocks(before, after, what):
    assert comparison.differs(before, after) == what


@pytest.mark.parametrize("reason", sorted(comparison.WATCH_HOLDS))
def test_a_hold_for_input_change_is_set_aside_on_both_sides(reason):
    held = comparison.meaning(dict(verdict="REVIEW", reason=reason, heldModelGood=True, score=.1))
    assert held["verdict"] == "OK"
    assert comparison.differs(held, answer("OK", heldModelGood=False)) == "same"
    # An installation that holds everything after an upgrade must not hide a photo that is let through now.
    assert comparison.differs(answer("NG"), held) == "new_pass"


def test_a_hold_the_tool_does_not_know_never_hides_a_pass_and_never_counts_as_one():
    """Later releases bring reasons this file does not list."""
    silent = answer("REVIEW", reason="a_reason_of_a_later_release")
    denied = answer("REVIEW", reason="a_reason_of_a_later_release", heldModelGood=False)
    for held in (silent, denied):       # what the model made of the photo is not told
        for before in (answer("NG"), answer("REVIEW", reason="low_confidence"), answer("OK")):
            assert comparison.differs(before, held) == "not_compared"
        assert comparison.differs(held, answer("OK")) == "new_pass"
    for told in (dict(heldModelGood=True), dict(verdictAtThreshold="OK")):
        held = answer("REVIEW", reason="a_reason_of_a_later_release", **told)
        assert held["verdict"] == "REVIEW"
        assert comparison.differs(answer("NG"), held) == "new_pass"
        assert comparison.differs(held, answer("OK")) == "new_pass"
    assert comparison.differs(answer("NG"), answer("REVIEW", reason="a_reason_of_a_later_release",
                                                   verdictAtThreshold="NG")) == "changed"


def rows(*verdicts):
    return [(["run", "r", str(i)], f"{i}.png", f"{i:064x}", dict(recordedVerdict=verdict)) for i, verdict in enumerate(verdicts)]


def test_the_default_set_adds_the_latest_rejects_beyond_the_recent_photos():
    judged = rows("OK", "OK", "OK", "NG", "OK", "REVIEW", "NG")
    chosen = comparison._take(judged, 2, 2)
    assert [row["name"] for row in chosen] == ["0.png", "1.png", "3.png", "5.png"]
    assert len(comparison._take([judged[0]] * 5, 3, 3)) == 1  # one photo judged often is one photo


def finding(name="1.png", photo="1" * 64, after="합격"):
    target = dict(project="p", name="프로젝트", model="m")
    return comparison.block("new_pass", target, dict(sha256=photo, name=name), "불합격", after)


def report(data, *blocks, following=NEXT):
    status = comparison.finish(data, following, dict(models=[], blocks=list(blocks), rows=[], rowsTotal=0))
    return status, comparison.recent(data)[0]


def test_an_approval_covers_the_same_findings_of_the_same_release_only(tmp_path):
    status, blocked = report(tmp_path, finding())
    assert status == comparison.BLOCKED and blocked["result"] == "blocked"
    with pytest.raises(ValueError):
        comparison.approve(tmp_path, blocked["id"], "admin", "짧은 사유")
    comparison.approve(tmp_path, blocked["id"], "admin", "사진을 직접 확인하고 승인합니다.")
    with pytest.raises(ValueError):
        comparison.approve(tmp_path, blocked["id"], "admin", "사진을 직접 확인하고 승인합니다.")
    status, passed = report(tmp_path, finding())
    assert status == 0 and passed["result"] == "overridden" and passed["approval"]["by"] == "admin"
    with pytest.raises(ValueError):
        comparison.approve(tmp_path, passed["id"], "admin", "사진을 직접 확인하고 승인합니다.")
    for blocks, following in (([finding(), finding("2.png", "2" * 64)], NEXT), ([finding()], "b" * 40),
                              ([finding(after="재검(모델은 합격 후보)")], NEXT)):
        assert report(tmp_path, *blocks, following=following)[0] == comparison.BLOCKED
    assert report(tmp_path)[0] == 0


def kept(data, checkout, **fields):
    (data / upgrade_return.KEPT).mkdir(parents=True)
    (checkout / upgrade_return.RUNTIMES).mkdir(parents=True)
    (data / "backups").mkdir()
    facts = dict(version=1, previous="b" * 40, next=NEXT, checkout=str(checkout), keptAt=comparison.now(),
                 phase="opened", openedAt=comparison.now(), **fields)
    upgrade_return.write_record(data, checkout, facts, tools={}, links=None)
    return facts


def test_the_copy_expires_only_after_the_upgrade_went_through(tmp_path):
    data, checkout = tmp_path / "data", tmp_path / "checkout"
    kept(data, checkout)
    assert not upgrade_return.expire(data, checkout, 14)
    old = (datetime.now(timezone.utc) - timedelta(days=15)).isoformat()
    upgrade_return.mark(data, checkout, openedAt=old, phase="returning")
    assert not upgrade_return.expire(data, checkout, 14) and upgrade_return.record(data)
    upgrade_return.mark(data, checkout, phase="opened")
    assert upgrade_return.expire(data, checkout, 14)
    assert not (data / upgrade_return.KEPT).exists() and not (checkout / upgrade_return.RUNTIMES).exists()


def test_an_unfinished_upgrade_refuses_the_next_one(tmp_path):
    data, checkout = tmp_path / "data", tmp_path / "checkout"
    kept(data, checkout)
    upgrade_return.mark(data, checkout, phase="switching")
    with pytest.raises(upgrade_return.Refused, match="끝나지 않은 업그레이드"):
        upgrade_return.room(data, checkout)
    with pytest.raises(upgrade_return.Refused):
        upgrade_return.discard(data, checkout, opened_only=True)
    assert upgrade_return.record(data)


@pytest.fixture
def judged(team, monkeypatch):  # noqa: F811
    """A project with an operating model and one inspection: a pass candidate and a reject."""
    app, client = team[0].state.core, team[1]
    client.headers.update(login(client, "admin"))
    pid, base, project = goodbad(app, client, "업그레이드 대조")
    stand_in(monkeypatch, model_pass)
    run = upload(client, base, ["a.png", "ng.png"])
    terminal(client, run)
    return app, client, pid, base, run.rsplit("/", 1)[-1]


def data_of(app):
    return comparison.Path(app.state.project_dir).resolve().parent


def test_an_administrator_pins_an_inspection_and_the_comparison_uses_it(judged):
    app, client, pid, base, run = judged
    data = data_of(app)
    shown = client.get("/api/v2/server/upgrade-comparisons").json()
    assert shown["references"][0]["runId"] is None and shown["kept"] is None
    chosen, blocks = comparison.select(data)
    assert [(row["basis"], len(row["photos"])) for row in chosen] == [("recent", 2)] and not blocks

    changed = client.put(base + "/upgrade-reference", json={"runId": run})
    assert changed.status_code == 200, changed.text
    row, = changed.json()["references"]
    assert (row["runId"], row["photos"], row["pinnedBy"], row["readable"]) == (run, 2, "admin", True)
    chosen, blocks = comparison.select(data)
    assert [(row["basis"], len(row["photos"])) for row in chosen] == [("pinned", 2)] and not blocks
    assert client.put(base + "/upgrade-reference", json={"runId": "0" * 32}).status_code == 409

    # A reference that lost a photo does not quietly become the default set.
    photo, = data.glob(f"projects/*/v2/inspections/{run}/1")
    photo.unlink()
    assert client.get("/api/v2/server/upgrade-comparisons").json()["references"][0]["readable"] is False
    assert [item["kind"] for item in comparison.select(data)[1]] == ["reference_missing"]
    assert client.put(base + "/upgrade-reference", json={"runId": None}).json()["references"][0]["runId"] is None


def test_the_photo_of_a_line_record_is_found_with_its_bytes(judged):
    """Written by the product's own line record, wherever that keeps the photo."""
    app, _, pid, *_ = judged
    data, picture = data_of(app), png(41)
    digest = hashlib.sha256(picture).hexdigest()
    project = routes_project(next(app.state.project_dir.glob(f"*-{pid}")))
    line_inference.record_line(project, dict(
        decisionId="line-1", source="api", project=pid, time=comparison.now(), modelId="model", modelVersion=None,
        policyVersion=None, name="line.png", photoHash=digest, overrideHistory=[], policy={}, regions=[],
        reasons=["low_confidence"], verdict="재검", fieldScoreValid=True, modelVerdict="REVIEW"), data=picture,
        region_revision=None, wait_limit=None, deadline=None, answering=False)
    (chosen,), blocks = comparison.select(data)
    photo, = [row for row in chosen["photos"] if row["sha256"] == digest]
    assert not blocks and len(chosen["photos"]) == 3
    assert (photo["name"], photo["stored"]["recordedVerdict"]) == ("line.png", "REVIEW")
    assert comparison.photo_bytes(data / "projects" / chosen["folder"], photo["source"]) == picture


def tool(data, action, *rest):
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("sys.argv", ["upgrade_comparison.py", action, str(data), *map(str, rest)])
        patch.setattr(comparison.os, "umask", lambda _: None)
        return comparison.main()


def check(data, *options):
    """As deploy/upgrade asks before anything stops."""
    return tool(data, "check", NEXT, *options)


def ledger(data):
    path, = data.glob("projects/*/v2/line-decisions.sqlite")
    return closing(sqlite3.connect(path, isolation_level=None))


@pytest.mark.parametrize("body", ["{", b'{"modelId":"MODEL","name":"\xff"}', "[]", None,
                                  '{"modelId":"MODEL","photoHash":["a"],"runId":"b"}',
                                  '{"modelId":"MODEL","photoHash":"a","runId":"b"}'],
                         ids=["no json", "no text", "no record", "nothing", "a wrong hash", "no photo number"])
@pytest.mark.parametrize("pinned", [False, True], ids=["recent", "pinned"])
def test_a_damaged_record_is_named_and_the_other_photos_are_compared(judged, capsys, body, pinned):
    app, client, _, base, run = judged
    data = data_of(app)
    if pinned:
        assert client.put(base + "/upgrade-reference", json={"runId": run}).status_code == 200
    model = comparison.in_use(data)[0]["model"]
    if body:
        body = body.replace("MODEL", model) if isinstance(body, str) else body.replace(b"MODEL", model.encode())
    with ledger(data) as db:
        # The damage of a disk comes after the write. An index over the JSON would refuse it here.
        for name, in db.execute("select name from sqlite_master where type='index' and sql like '%json_%'").fetchall():
            db.execute(f'drop index "{name}"')
        db.execute("insert into decisions(id,at,body) values('damaged-1','9999',cast(? as text))", (body,))
    (chosen,), blocks = comparison.select(data)
    assert not blocks and {photo["name"] for photo in chosen["photos"]} == {"a.png", "ng.png"}
    assert chosen["unread"] == ["damaged-1"]
    assert check(data) == 0
    assert "읽을 수 없어 제외한 기록 1건(damaged-1)" in capsys.readouterr().out


REASON = "읽지 못한 기록을 따로 확인했습니다."


def test_an_approval_names_the_records_nobody_could_read(judged, capsys):
    app, client, pid, *_ = judged
    data = data_of(app)
    ids = [f"damaged-{number}" for number in range(5)]
    with ledger(data) as db:
        for name, in db.execute("select name from sqlite_master where type='index' and sql like '%json_%'").fetchall():
            db.execute(f'drop index "{name}"')
        db.executemany("insert into decisions(id,at,body) values(?,'9999','{')", [(name,) for name in ids])

    # Before anything stops: the report of a check that blocks has no table of projects.
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(comparison, "_take", lambda rows, *_: list(rows) and [])  # no photo of them can be judged
        assert check(data) == comparison.BLOCKED
    told = capsys.readouterr().out
    assert "읽을 수 없어 제외한 기록 5건" in told and "승인해도 확인한 것이 아닙니다" in told
    shown, = client.get("/api/v2/server/upgrade-comparisons").json()["reports"]
    assert (shown["models"], shown["withoutComparison"]) == ([], False)
    assert [(row["projectId"], row["total"], row["records"]) for row in shown["unreadRecords"]] == [(pid, 5, ids)]

    # After the comparison: the same, beside the row of the project.
    (chosen,), _ = comparison.select(data)
    target = dict(chosen, photos=[], criterion=None, modelSha256="", passes=None)
    before = dict(models=[target], blocks=[finding()], capturedAt=comparison.now(), device="cpu")
    assert comparison.finish(data, NEXT, comparison.compare(data, before)) == comparison.BLOCKED
    shown = client.get("/api/v2/server/upgrade-comparisons").json()["reports"][0]
    assert [row["projectId"] for row in shown["models"]] == [pid]
    assert [(row["projectId"], row["total"], row["records"]) for row in shown["unreadRecords"]] == [(pid, 5, ids)]
    path = f"/api/v2/server/upgrade-comparisons/{shown['id']}/approval"
    assert client.post(path, json={"reason": REASON, "password": PASSWORD}).status_code == 200
    found = comparison.approval(data, shown["id"])
    assert [(row["project"], row["records"]) for row in found["unread"]] == [(pid, ids)]
    assert found["withoutComparison"] == []
    with app.state.team_accounts._db() as db:
        (details,), = db.execute("select details from audit where action='upgrade.comparison.override'").fetchall()
    assert (json.loads(details)["unreadRecords"], json.loads(details)["withoutComparison"]) == (5, False)


@pytest.mark.parametrize("kind", comparison.WITHOUT)
def test_an_approval_without_any_comparison_says_so_and_why(judged, tmp_path, capsys, kind):
    app, client, *_ = judged
    data, cause = data_of(app), tmp_path / "cause"
    for name in ("line-b-0badc0de", "line-c-0badc0df"):
        (data / "projects" / name / "v2").mkdir(parents=True)
        manifest = dict(id=name.rsplit("-", 1)[1], name="B")
        (data / "projects" / name / "project.json").write_text(json.dumps(manifest), encoding="utf-8")
        (data / "projects" / name / "v2" / "state.json").write_text("{")
    before = tmp_path / "before.json"
    before.write_text(json.dumps(dict(models=[], blocks=[], next=NEXT, capturedAt=comparison.now(), device=None)))
    failed = check(data, "--cause", cause) if kind == "capture_failed" else tool(data, "compare", before, "--cause", cause)
    assert failed == 1 and not (data / comparison.REPORTS).exists()
    assert tool(data, "missing", NEXT, kind, "--cause", cause) == comparison.BLOCKED
    told = capsys.readouterr().out
    assert "원인: 프로젝트 폴더 line-b-0badc0de, line-c-0badc0df의 설정을 읽지 못했습니다" in told
    assert comparison.WITHOUT_TEXT in told

    shown, = client.get("/api/v2/server/upgrade-comparisons").json()["reports"]
    assert shown["withoutComparison"] is True and "line-b-0badc0de" in shown["findings"][0]["cause"]
    path = f"/api/v2/server/upgrade-comparisons/{shown['id']}/approval"
    assert client.post(path, json={"reason": REASON, "password": PASSWORD}).status_code == 200
    held, = comparison.approval(data, shown["id"])["withoutComparison"]
    assert held["kind"] == kind and "line-c-0badc0df" in held["cause"]
    with app.state.team_accounts._db() as db:
        (details,), = db.execute("select details from audit where action='upgrade.comparison.override'").fetchall()
    assert json.loads(details)["withoutComparison"] is True

    # The run that goes on with it says that nothing was compared.
    assert tool(data, "missing", NEXT, kind, "--cause", cause) == 0
    assert "어느 프로젝트의 판정도 대조하지 않았습니다" in capsys.readouterr().out


def test_a_comparison_that_was_ended_from_outside_has_a_cause_too(tmp_path):
    assert tool(tmp_path, "missing", NEXT, "comparison_failed", "--cause", tmp_path / "cause") == comparison.BLOCKED
    assert "이유를 남기지 않고 끝났습니다" in comparison.recent(tmp_path)[0]["blocks"][0]["cause"]


def test_a_report_of_an_earlier_release_is_still_shown_and_approved(judged):
    """Written before the report named a cause and unread records."""
    app, client, *_ = judged
    data = data_of(app)
    _, blocked = report(data, dict(kind="capture_failed", project=None, projectName="전체 프로젝트", model=None))
    shown, = client.get("/api/v2/server/upgrade-comparisons").json()["reports"]
    assert (shown["withoutComparison"], shown["unreadRecords"], shown["findings"][0]["cause"]) == (True, [], None)
    assert comparison.approve(data, blocked["id"], "admin", REASON)["withoutComparison"] == [
        dict(kind="capture_failed", cause=None)]


def test_a_project_that_cannot_be_read_is_named_and_the_page_still_answers(judged, capsys):
    app, client, pid, base, _ = judged
    data = data_of(app)
    broken = data / "projects" / "line-b-0badc0de"
    (broken / "v2").mkdir(parents=True)
    (broken / "project.json").write_text('{"id":"0badc0de","name":"B"}')
    (broken / "v2" / "state.json").write_text("{")
    shown = client.get("/api/v2/server/upgrade-comparisons")
    assert shown.status_code == 200, shown.text
    assert shown.json()["unreadableProjects"] == ["line-b-0badc0de"]
    assert [row["projectId"] for row in shown.json()["references"]] == [pid]
    assert client.put(base + "/upgrade-reference", json={"runId": None}).status_code == 200
    # The comparison itself stops: it must not go on without a model that may be in use.
    assert check(data) == 1
    assert "line-b-0badc0de" in capsys.readouterr().err


def test_a_pinned_inspection_with_a_damaged_ledger_is_a_missing_reference(judged):
    app, client, _, base, run = judged
    data = data_of(app)
    assert client.put(base + "/upgrade-reference", json={"runId": run}).status_code == 200
    path, = data.glob(f"projects/*/v2/inspections/{run}/run.sqlite")
    for rest in path.parent.glob("run.sqlite-*"):
        rest.unlink()
    path.write_bytes(b"no database at all" * 100)
    row, = client.get("/api/v2/server/upgrade-comparisons").json()["references"]
    assert row["readable"] is False
    assert [item["kind"] for item in comparison.select(data)[1]] == ["reference_missing"]


def test_a_damaged_pin_is_named_and_the_page_still_answers(judged):
    app, client, pid, *_ = judged
    data = data_of(app)
    comparison.write_json(data / comparison.REFERENCES, dict(version=1, references={pid: {"runId": "a" * 32}}))
    shown = client.get("/api/v2/server/upgrade-comparisons")
    assert shown.status_code == 200 and shown.json()["references"] == []
    assert [name.rsplit("-", 1)[-1] for name in shown.json()["unreadableProjects"]] == [pid]


def test_the_override_needs_the_password_and_a_reason_and_is_recorded(judged):
    app, client, *_ = judged
    data = data_of(app)
    _, blocked = report(data, finding())
    path = f"/api/v2/server/upgrade-comparisons/{blocked['id']}/approval"
    reason = "사진 한 장을 직접 확인했습니다."
    assert client.post(path, json={"reason": reason}).json()["code"] == "reauthentication_required"
    assert client.post(path, json={"reason": reason, "password": "wrong"}).json()["code"] == "reauthentication_failed"
    assert client.post(path, json={"reason": "짧음", "password": PASSWORD}).status_code == 422
    assert comparison.approval(data, blocked["id"]) is None
    done = client.post(path, json={"reason": reason, "password": PASSWORD})
    assert done.status_code == 200, done.text
    shown = done.json()["reports"][0]
    assert shown["approval"]["by"] == "admin" and shown["approval"]["reason"] == reason
    assert shown["findings"][0]["photoName"] == "1.png"
    with app.state.team_accounts._db() as db:
        (details,), = db.execute("select details from audit where action='upgrade.comparison.override'").fetchall()
    assert json.loads(details)["reason"] == reason and PASSWORD not in details
    assert client.post(path, json={"reason": reason, "password": PASSWORD}).status_code == 409


def test_the_kept_copy_is_shown_with_its_command_and_damaged_reports_are_counted(judged, tmp_path):
    app, client, *_ = judged
    data = data_of(app)
    kept(data, tmp_path / "check out")
    (data / comparison.REPORTS).mkdir(parents=True)
    (data / comparison.REPORTS / "20261222T000000000000Z-aaaaaaaaaaaa.json").write_text("{")
    shown = client.get("/api/v2/server/upgrade-comparisons").json()
    assert shown["unreadable"] == 1 and shown["reports"] == []
    assert "--return" in shown["kept"]["command"] and "'" in shown["kept"]["command"]
    assert shown["kept"]["expiresAt"] > shown["kept"]["openedAt"]


def test_only_administrators_reach_the_comparison(judged):
    _, client, _, base, run = judged
    headers = login(client, "member")
    assert client.get("/api/v2/server/upgrade-comparisons", headers=headers).status_code == 403
    assert client.put(base + "/upgrade-reference", json={"runId": run}, headers=headers).status_code == 403


def test_the_copy_expires_without_a_scheduled_backup(tmp_path):
    """The server removes the part with the photos by itself; the runtimes go with the next backup or upgrade."""
    data, checkout = tmp_path / "data", tmp_path / "checkout"
    kept(data, checkout)
    (data / upgrade_return.KEPT / "data").mkdir()
    (data / upgrade_return.KEPT / "data" / "deleted photo.png").write_bytes(b"photo")
    assert not upgrade_return.expire_data(data, 14)
    old = (datetime.now(timezone.utc) - timedelta(days=15)).isoformat()
    upgrade_return.mark(data, checkout, openedAt=old, phase="starting")
    assert not upgrade_return.expire_data(data, 14)
    upgrade_return.mark(data, checkout, phase="opened")
    with (data / "backups" / "upgrade.lock").open("ab") as lock:
        upgrade_return.fcntl.flock(lock, upgrade_return.fcntl.LOCK_EX)
        assert not upgrade_return.expire_data(data, 14)
    assert upgrade_return.expire_data(data, 14)
    assert not (data / upgrade_return.KEPT).exists() and (checkout / upgrade_return.RUNTIMES).exists()
    assert upgrade_return.expire(data, checkout, 14) and not (checkout / upgrade_return.RUNTIMES).exists()


def test_a_training_being_published_does_not_replace_the_operating_model(judged, monkeypatch):
    """The worker still has to enter done. The comparison uses the operating model throughout."""
    from backend import upgrade_changes

    app, _, pid, *_ = judged
    data = data_of(app)
    project, = comparison.in_use(data)
    model = project["model"]
    catalogue = project["folder"] / "v2" / "catalog.sqlite"
    with closing(sqlite3.connect(catalogue, isolation_level=None)) as db:
        db.execute("insert into jobs(id, active, pending, body) values('candidate', 1, 0, ?)",
                   (json.dumps(dict(kind="training", last_state="running")),))
        # The same training is already in the catalogue in the kept copy, even though it has no result yet.
        kept = data / "before"
        (kept / "v2").mkdir(parents=True)
        with closing(sqlite3.connect(kept / "v2" / "catalog.sqlite")) as saved:
            db.backup(saved)

        class Reader:
            device = "cpu"

            def prepare(self, chosen):
                assert chosen == model

            def passes(self, project, chosen):
                assert (project, chosen) == (pid, model)
                return True

            def photo(self, project, chosen, name, image):
                assert (project, chosen) == (pid, model)
                return answer("NG")

        monkeypatch.setattr(comparison, "Answers", lambda _: Reader())
        before = comparison.capture(data, NEXT)
        for stage in ("running", "done"):
            db.execute("update jobs set active=?, body=json_set(body,'$.last_state',?) where id='candidate'",
                       (int(stage == "running"), stage))
            assert not upgrade_changes._missing_ids(project["folder"], kept)
            report = comparison.compare(data, before)
            result, = report["models"]
            assert not report["blocks"] and not report["rows"]
            assert result["unchanged"] == 2 and not result["notCompared"] and not result["undesignated"]
        db.execute("delete from jobs where id='candidate'")
        assert upgrade_changes._missing_ids(project["folder"], kept) == {"작업": 1}


@pytest.mark.parametrize("settings,reply,expected", [
    ({}, "cuda:0", "cuda:0"),
    ({"MODU_PATCH_ORT_DEVICE": "cuda:1"}, "cuda:1", "cuda:1"),
    ({"MV_INSPECTION_DEVICE": "cpu"}, "cpu", "cpu"),
    ({"MODU_PATCH_ORT_DEVICE": "cuda:1"}, "unusable", "cpu"),
])
def test_comparison_probes_service_settings_without_writing_live_record(tmp_path, monkeypatch, settings, reply, expected):
    import sys
    from types import SimpleNamespace

    checkout = tmp_path / "checkout"
    (checkout / "backend").mkdir(parents=True)
    live = tmp_path / "state/inspection-device.json"
    live.parent.mkdir()
    live.write_text("service")
    for key in ("MODU_PATCH_ORT_DEVICE", "MV_INSPECTION_DEVICE"):
        monkeypatch.delenv(key, raising=False)

    def service_settings(root, names):
        return {key: value for key, value in settings.items() if key in names}

    seen = []

    def probe(cmd, *, env, **kwargs):
        seen.append({k: env[k] for k in ("MODU_PATCH_ORT_DEVICE", "MV_INSPECTION_DEVICE") if k in env})
        assert cmd[-2:] == ["probe-read-only", "--print-device"]
        assert "--data" not in cmd and "MV_DATA" not in env
        return SimpleNamespace(returncode=0, stdout=reply + "\n")

    monkeypatch.setitem(sys.modules, "service_environment", SimpleNamespace(service_settings=service_settings))
    monkeypatch.setattr(comparison.subprocess, "run", probe)
    monkeypatch.setattr(comparison.tempfile, "TemporaryDirectory", lambda: pytest.fail("unexpected scratch folder"))
    found = comparison.environment(tmp_path, checkout)
    assert seen == [settings]
    assert found["MODU_PATCH_ORT_DEVICE"] == expected
    assert live.read_text() == "service"


def test_older_comparison_probe_writes_only_in_a_scratch_folder(tmp_path, monkeypatch):
    import sys
    from types import SimpleNamespace
    from pathlib import Path

    checkout = tmp_path / "checkout"
    (checkout / "backend").mkdir(parents=True)
    (checkout / "backend/__init__.py").touch()
    # Exercise the previous argument parser, including its exact response to a command it does not know.
    (checkout / "backend/inspection_device.py").write_text("""
import argparse, os
from pathlib import Path
parser = argparse.ArgumentParser()
parser.add_argument("command", choices=["probe", "show"])
parser.add_argument("--data", required=True)
parser.add_argument("--print-device", action="store_true")
args = parser.parse_args()
assert args.command == "probe" and args.data == os.environ["MV_DATA"]
out = Path(args.data)
assert not list(out.iterdir())
(out / "state").mkdir()
(out / "state/inspection-device.json").write_text("comparison")
print("cuda:1")
""")
    live = tmp_path / "state/inspection-device.json"
    live.parent.mkdir()
    live.write_text("service")
    monkeypatch.setitem(sys.modules, "service_environment", SimpleNamespace(service_settings=lambda *_: {}))
    monkeypatch.setenv("MV_DATA", str(tmp_path))
    calls, run = [], comparison.subprocess.run

    def probe(cmd, **kwargs):
        calls.append(cmd)
        if "--data" in cmd:
            assert Path(cmd[cmd.index("--data") + 1]) != tmp_path
        return run(cmd, **kwargs)

    monkeypatch.setattr(comparison.subprocess, "run", probe)
    assert comparison.environment(tmp_path, checkout)["MODU_PATCH_ORT_DEVICE"] == "cuda:1"
    first, second = calls
    assert first[-2:] == ["probe-read-only", "--print-device"]
    assert second[-4:-2] == ["probe", "--data"]
    assert not Path(second[-2]).exists() and live.read_text() == "service"


@pytest.mark.parametrize("failure", ["timeout", "launch", "exit", "bad-arguments", "no-answer", "bad-device"])
def test_failed_read_only_probe_never_tries_a_writing_probe(tmp_path, monkeypatch, failure):
    import sys
    from types import SimpleNamespace

    def probe(cmd, **kwargs):
        assert cmd[-2:] == ["probe-read-only", "--print-device"]
        if failure == "timeout":
            raise comparison.subprocess.TimeoutExpired(cmd, 135)
        if failure == "launch":
            raise OSError("cannot start")
        code = {"exit": 78, "bad-arguments": 2}.get(failure, 0)
        out = {"bad-device": "cuda:-1", "no-answer": "", "bad-arguments": ""}.get(failure, "cuda:1")
        return SimpleNamespace(returncode=code, stdout=out, stderr="argument --data: invalid choice")

    monkeypatch.setitem(sys.modules, "service_environment", SimpleNamespace(service_settings=lambda *_: {}))
    monkeypatch.setattr(comparison.subprocess, "run", probe)
    monkeypatch.setattr(comparison.tempfile, "TemporaryDirectory", lambda: pytest.fail("unexpected scratch folder"))
    assert comparison.environment(tmp_path, tmp_path)["MODU_PATCH_ORT_DEVICE"] == "cpu"


def comparison_run(data, *, blocks=(), unread=(), judged=8, photos=10):
    from backend.tests.test_release_lock_upgrade import model

    facts = dict(models=[model(photos=photos, judged=judged, unread=list(unread), notCompared=photos - judged,
                              modelName="첫 번째 분류")],
                 blocks=list(blocks), rows=[], rowsTotal=0)
    status = comparison.finish(data, NEXT, facts)
    return status, comparison.recent(data)[0]


@pytest.mark.parametrize("difference, expected", [
    (dict(), None),
    (dict(blocks=[]), None),
    (dict(blocks=[finding(), finding("2.png", "2" * 64)]), "전환 차단 항목이 1건"),
    (dict(unread=["r1"]), None),
    (dict(unread=["r1", "r3"]), "읽지 못한 기록이 1건 있습니다(r3)"),
    (dict(judged=9), None),
    (dict(judged=7), "8장에서 7장으로 줄었습니다"),
], ids=["equal", "fewer findings", "new finding", "fewer unread", "different unread", "more photos", "fewer photos"])
def test_an_approval_bounds_each_part_of_the_next_comparison(tmp_path, difference, expected):
    initial = dict(blocks=[finding()], unread=["r1", "r2"], judged=8)
    status, first = comparison_run(tmp_path, **initial)
    assert status == comparison.BLOCKED
    comparison.approve(tmp_path, first["id"], "admin", REASON)
    # Even after the original report expires, the approval still has to stand on its own.
    (tmp_path / comparison.REPORTS / (first["id"] + ".json")).unlink()
    status, later = comparison_run(tmp_path, **(initial | difference))
    if expected:
        assert status == comparison.BLOCKED and later["result"] == "blocked"
        assert expected in "\n".join(later["notices"])
        assert expected in "\n".join(comparison.summary(later))
    else:
        assert status == 0 and later["result"] == "overridden"


def test_unread_alone_and_a_count_without_names(tmp_path):
    status, first = comparison_run(tmp_path, unread=["r1", "r2"], judged=10)
    assert status == comparison.BLOCKED and not first["blocks"]
    assert "기록 2건을 읽을 수 없어 판정이 바뀌었는지 알 수 없습니다" in "\n".join(comparison.summary(first))
    approved = comparison.approve(tmp_path, first["id"], "admin", REASON)
    assert comparison_run(tmp_path, unread=["r1", "r2"], judged=10)[0] == 0
    row, = approved["unread"]
    row["total"] = len(row.pop("records"))
    for records, allowed in [(["a"], True), (["a", "b"], True), (["a", "b", "c"], False)]:
        facts = dict(models=[], unread=[dict(project="p", name="부품", records=records)], blocks=[])
        assert bool(list(comparison._differences(approved, [], facts))) is not allowed


def test_older_approval_holds_only_for_a_run_without_gaps(tmp_path):
    _, first = comparison_run(tmp_path, blocks=[finding()], unread=["r1"])
    approved = comparison.approve(tmp_path, first["id"], "admin", REASON)
    approved["covers"] = [comparison.key(finding())]
    path = tmp_path / comparison.REPORTS / (first["id"] + ".approval.json")
    comparison.write_json(path, approved, tmp_path)
    assert comparison_run(tmp_path, blocks=[finding()], unread=["r1"], judged=10)[0] == comparison.BLOCKED
    status, latest = comparison_run(tmp_path, blocks=[finding()], judged=9)
    assert status == comparison.BLOCKED
    notice = "\n".join(latest["notices"])
    assert "이전 버전의 관리 화면" in notice and "대조한 사진 수" in notice
    assert f'--approve-comparison "$PWD" {latest["id"]}' in notice
    assert comparison_run(tmp_path, blocks=[finding()], judged=10)[0] == 0


def test_terminal_names_a_newer_report_before_accepting_an_earlier_one(tmp_path, monkeypatch, capsys):
    from backend.engine.shared_accounts import AccountStore

    AccountStore(tmp_path / "accounts/accounts.sqlite").bootstrap("admin", PASSWORD)
    _, earlier = report(tmp_path, finding())
    _, latest = report(tmp_path, finding(), finding("2.png", "2" * 64))
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("getpass.getpass", lambda prompt: PASSWORD)
    capsys.readouterr()
    for selected, warning in ((earlier, True), (latest, False)):
        def answer_prompt(prompt):
            if "아이디" in prompt:
                assert (comparison.NEWER_REPORT in capsys.readouterr().out) is warning
                return "admin"
            return REASON

        monkeypatch.setattr("builtins.input", answer_prompt)
        comparison.approve_in_terminal(tmp_path, selected["id"])
        assert comparison.approval(tmp_path, selected["id"])["report"] == selected["id"]


@pytest.mark.parametrize("judged, photos, allowed", [(98, 100, True), (8, 100, False), (9, 12, False), (7, 9, False)])
def test_both_the_compared_and_the_uncompared_photos_must_fit_one_approval(tmp_path, judged, photos, allowed):
    _, first = comparison_run(tmp_path, blocks=[finding()])
    comparison.approve(tmp_path, first["id"], "admin", REASON)
    status, later = comparison_run(tmp_path, judged=judged, photos=photos)
    assert status == (0 if allowed else comparison.BLOCKED)
    if not allowed:
        notice = "\n".join(later["notices"])
        assert "부품 · 첫 번째 분류" in notice
        assert ("줄었습니다" if judged < 8 else "늘었습니다") in notice


def test_a_disappeared_project_keeps_both_names_in_the_warning(tmp_path):
    _, first = comparison_run(tmp_path, blocks=[finding()])
    comparison.approve(tmp_path, first["id"], "admin", REASON)
    status = comparison.finish(tmp_path, NEXT, dict(models=[], blocks=[], rows=[], rowsTotal=0, deviceBefore="cpu"))
    assert status == comparison.BLOCKED
    assert "부품 · 첫 번째 분류에서 대조한 사진이 승인 당시 8장에서 0장으로 줄었습니다." in comparison.recent(tmp_path)[0]["notices"]


def test_more_unnumbered_records_than_approved_stop_the_switch(tmp_path):
    _, first = comparison_run(tmp_path, unread=["번호 없음"] * 2)
    comparison.approve(tmp_path, first["id"], "admin", REASON)
    for count in (1, 2, 3):
        status, later = comparison_run(tmp_path, unread=["번호 없음"] * count)
        assert status == (0 if count <= 2 else comparison.BLOCKED)
        if count > 2:
            assert "읽지 못한 기록이 1건" in "\n".join(later["notices"])


@pytest.mark.parametrize("count", [-1, True, 1.5, "8", [], None])
def test_unknown_counts_are_never_applied_and_the_file_is_named(tmp_path, count):
    _, first = comparison_run(tmp_path, blocks=[finding()])
    approved = comparison.approve(tmp_path, first["id"], "admin", REASON)
    path = tmp_path / comparison.REPORTS / (first["id"] + ".approval.json")
    approved["covers"][-1] = json.dumps(["judged", [["p", "m", count]]])
    comparison.write_json(path, approved, tmp_path)
    assert comparison.approval(tmp_path, first["id"]) is None
    for blocks, expected in [([finding()], comparison.BLOCKED), ([], 0)]:
        status, later = comparison_run(tmp_path, blocks=blocks, judged=10)
        assert status == expected
        assert path.name in "\n".join(comparison.summary(later))
    _, other = comparison_run(tmp_path, blocks=[finding()])
    comparison.approve(tmp_path, other["id"], "admin", REASON)
    status, later = comparison_run(tmp_path, blocks=[finding()])
    assert status == 0 and later["approval"]["report"] == other["id"]
    assert path.name in "\n".join(later["notices"])


def test_an_unread_number_must_match_the_bytes_even_at_the_same_count(tmp_path, monkeypatch):
    from backend.api.v2 import upgrade_comparisons
    from backend.tests.test_crosscheck_upgrade_merge_2026_12_28 import _comparison_project, _fake_answers

    data, photos = _comparison_project(tmp_path, count=1)
    _fake_answers(monkeypatch, {photos[0]["name"]: answer("NG")})

    def run(*numbers):
        with closing(sqlite3.connect(data / "projects/p1/v2/catalog.sqlite")) as db, db:
            db.execute("delete from photos where body='{'")
            db.executemany("insert into photos values(cast(? as text),99,'{')", [(n,) for n in numbers])
        facts = comparison.compare(data, comparison.capture(data, NEXT))
        status = comparison.finish(data, NEXT, facts)
        return status, comparison.recent(data)[0]

    status, first = run(b"\xff1")
    assert status == comparison.BLOCKED
    comparison.approve(data, first["id"], "admin", REASON)
    assert run(b"\xff1")[0] == 0
    for other in (b"\xfe1", "바이트[ff 31]", "\ufffd1"):
        assert run(other)[0] == comparison.BLOCKED
    status, pair = run(b"\xff1", b"\xfe1")
    assert status == comparison.BLOCKED
    assert "읽을 수 없어 제외한 기록 2건(바이트[fe 31], 바이트[ff 31])" in "\n".join(comparison.summary(pair))
    status, later = run(b"\xff1", b"\xfe1", "바이트[ff 31]", "\ufffd1", "번호 없음", None)
    assert "읽을 수 없어 제외한 기록 6건" in "\n".join(comparison.summary(later))
    assert status == comparison.BLOCKED
    group, = upgrade_comparisons._report(data, later).unreadRecords
    assert group.total == len(set(group.records)) == 6
    assert {"바이트[ff 31]", "바이트[fe 31]", "번호 없음"} <= set(group.records)
    assert comparison.approve(data, later["id"], "admin", REASON)["unread"][0]["records"] == group.records


@pytest.mark.parametrize("body", ['{"displayName":[1]}', '{"created_at":1e100}', 'null', '{"displayName":"\\ud800"}'])
def test_a_bad_display_name_neither_ends_the_check_nor_excuses_a_missing_model(tmp_path, monkeypatch, body):
    from backend.tests.test_crosscheck_upgrade_merge_2026_12_28 import _comparison_project, _fake_answers

    data, photos = _comparison_project(tmp_path, count=1)
    with closing(sqlite3.connect(data / "projects/p1/v2/catalog.sqlite")) as db, db:
        db.execute("create table jobs(id text primary key,body text)")
        db.execute("insert into jobs values('m1',?)", (body,))
    name = photos[0]["name"]
    _fake_answers(monkeypatch, {name: answer("NG")})
    before = comparison.capture(data, NEXT)
    checked = comparison.compare(data, before)
    assert checked["models"][0]["modelName"] == "표시 이름을 읽을 수 없는 운영 모델"
    assert checked["models"][0]["judged"] == 1 and not checked["blocks"]
    assert "운영 모델의 표시 이름을 읽을 수 없습니다" in "\n".join(checked["notices"])
    _fake_answers(monkeypatch, {name: dict(kind="none", reason="model_missing")}, passes_value=None)
    assert comparison.finish(data, NEXT, comparison.compare(data, before)) == comparison.BLOCKED
    stopped = comparison.recent(data)[0]
    assert {"not_compared", "pass_unknown"} <= {row["kind"] for row in stopped["blocks"]}
    assert stopped["rows"][0]["after"]["reason"] == "model_missing"


def test_unread_rows_count_once_per_table_even_when_ledger_is_scanned_twice(tmp_path):
    from backend.api.v2 import upgrade_comparisons
    from backend.tests.test_crosscheck_upgrade_merge_2026_12_28 import _comparison_project

    data, _ = _comparison_project(tmp_path, count=0)
    with closing(sqlite3.connect(data / "projects/p1/v2/catalog.sqlite")) as db, db:
        db.execute("insert into photos values('r1',99,'{')")
    with closing(sqlite3.connect(data / "projects/p1/v2/line-decisions.sqlite")) as db, db:
        db.execute("create table decisions(id text primary key, at text, body text)")
        db.execute("insert into decisions values('r1','9999','{')")
    assert check(data) == comparison.BLOCKED
    report = comparison.recent(data)[0]
    assert report["unread"][0]["records"] == ["r1", "r1"]
    group, = upgrade_comparisons._report(data, report).unreadRecords
    assert group.total == 2 and group.records == ["r1", "r1"]
    assert "읽을 수 없어 제외한 기록 2건(r1, r1)" in "\n".join(comparison.summary(report))


def test_project_name_warning_and_model_name_in_the_report(tmp_path, monkeypatch):
    from backend.api.v2 import upgrade_comparisons
    from backend.tests.test_crosscheck_upgrade_merge_2026_12_28 import _comparison_project, _fake_answers

    data, photos = _comparison_project(tmp_path, count=1)
    _fake_answers(monkeypatch, {photos[0]["name"]: answer("NG")})
    folder = data / "projects/p1"
    manifest = folder / "project.json"
    manifest.write_text(json.dumps(dict(id="p1", name=7, task="classification")), encoding="utf-8")
    with closing(sqlite3.connect(folder / "v2/catalog.sqlite")) as db, db:
        db.execute("create table jobs(id text primary key, body text)")
        db.execute("insert into jobs values('m1',?)", (json.dumps(dict(displayName="라인　1")),))
    assert comparison.finish(data, NEXT, comparison.compare(data, comparison.capture(data, NEXT))) == 0
    report = comparison.recent(data)[0]
    assert report["models"][0]["modelName"] == "라인　1"
    card = upgrade_comparisons._report(data, report)
    assert card.models[0].projectName == "p1" and card.models[0].judged == 1
    assert any("‘p1’" in line and "프로젝트 이름을 읽을 수 없습니다" in line for line in card.notices)


def test_even_an_inactive_copy_stops_capture_compare_and_a_missing_comparison(tmp_path, monkeypatch):
    from backend.tests.test_crosscheck_upgrade_merge_2026_12_28 import _comparison_project

    data, _ = _comparison_project(tmp_path, count=0)
    monkeypatch.setenv("MODU_UPGRADE_COMPARISON", "1")
    before = tmp_path / "before.json"
    assert tool(data, "capture", NEXT, before) == 0
    copy = data / "projects/spare"
    copy.mkdir()
    (copy / "project.json").write_text('{"id":"p1","name":"사본"}', encoding="utf-8")
    for command in (("capture", NEXT, tmp_path / "later"), ("compare", before), ("missing", NEXT, "capture_failed")):
        assert tool(data, *command) == 5
        report = comparison.recent(data)[0]
        assert report["duplicateProjects"] == ["p1", "spare"] and report["result"] == "blocked"
    assert not (tmp_path / "later").exists()


# OM37: observations outside the upgrade, after a copy and the listener's first index of its projects.
def copy_beside_project(app, pid):
    import shutil

    folder, = app.state.project_dir.glob(f"*-{pid}")
    copy = folder.with_name(folder.name + "-copy")
    shutil.copytree(folder, copy)
    app.state.context_registry._v2_directories_indexed = False
    return folder, copy


def test_project_list_after_a_folder_was_copied(judged):
    app, client, pid, *_ = judged
    copy_beside_project(app, pid)
    entries = client.get("/api/v2/projects").raise_for_status().json()["items"]
    assert [item["id"] for item in entries] == [pid, pid]


def test_shipped_line_after_a_folder_was_copied(judged):
    app, client, pid, base, _ = judged
    copy_beside_project(app, pid)
    client.get("/api/v2/projects").raise_for_status()
    client.cookies.clear()
    response = client.post(base + "/models/operating/infer", files={"file": ("part.png", png(41), "image/png")})
    assert response.status_code == 403 and response.json()["code"] == "line_not_offered"


@pytest.mark.usefixtures("opened_release")
def test_line_after_a_folder_was_copied(judged):
    app, client, pid, base, _ = judged
    key = client.post(base + "/inference-keys", json={"name": "검사 라인"}).raise_for_status().json()["key"]
    copy_beside_project(app, pid)
    client.get("/api/v2/projects").raise_for_status()
    client.cookies.clear()
    response = client.post(base + "/models/operating/infer", files={"file": ("part.png", png(41), "image/png")},
                           headers={"Authorization": "Bearer " + key})
    assert response.status_code == 503 and response.json()["code"] == "project_file_unavailable", response.text


def test_watch_resume_after_a_folder_was_copied(judged, monkeypatch):
    from backend.api.v2 import inspection, watch

    app, _, pid, _, run = judged
    folder, = app.state.project_dir.glob(f"*-{pid}")
    # Give the existing registered inspection the watch tables consulted on restart.
    with closing(sqlite3.connect(folder / "v2/inspections" / run / "run.sqlite")) as db, db:
        watch.initialize(db)
    folder, copy = copy_beside_project(app, pid)
    launched = []
    monkeypatch.setattr(inspection, "launch", lambda request, project, root: launched.append(root))
    monkeypatch.setattr(app.state, "unlinked_inspections", {}, raising=False)
    for path in (folder, copy):
        project = routes_project(path)
        inspection.resume_inspections(app, inspection.project_request(app, project), project)
    assert launched == [folder / "v2/inspections" / run]
    assert app.state.unlinked_inspections == {str(copy): {run}}


def test_storage_total_after_a_folder_was_copied(judged):
    app, client, pid, *_ = judged

    def models():
        return client.get("/api/v2/server/disk-usage").raise_for_status().json()["bytes"]["models"]

    before = models()
    copy_beside_project(app, pid)
    assert before > 0 and models() == 2 * before


def test_project_conflict_is_not_an_approvable_settings_error(judged, tmp_path):
    app, client, pid, *_ = judged
    data = data_of(app)
    original, copy = copy_beside_project(app, pid)

    def card():
        return client.get("/api/v2/server/upgrade-comparisons").raise_for_status().json()

    active = card()
    assert not active["unreadableProjects"] and not active["references"]
    assert all(name in active["projectConflict"] for name in (original.name, copy.name))
    assert check(data) == 5
    blocked = card()["reports"][0]
    assert blocked["approvalUnavailable"] and active["projectConflict"] in blocked["notices"]
    copy.rename(tmp_path / "removed")
    resolved = card()
    assert not resolved["projectConflict"] and resolved["reports"][0]["approvalUnavailable"]
    assert [target["projectId"] for target in resolved["references"]] == [pid]


def test_every_upgrade_ending_names_its_outcome_on_its_own_report(tmp_path):
    from backend.api.v2.upgrade_comparisons import _report

    receipt = tmp_path / "report-id"
    args = ("--report-id", receipt)
    for end in ("stopped", "returned", "opened", "kept", "return_failed", "returned_by_person"):
        assert tool(tmp_path, "missing", NEXT, "capture_failed", *args) == comparison.BLOCKED
        identifier = receipt.read_text()
        if end not in ("stopped", "returned_by_person"):
            # Another report of the same release must not take this outcome.
            _, other = report(tmp_path, finding())
            assert tool(tmp_path, "note", NEXT, end, *args) == 0
            assert comparison.load(tmp_path, other["id"]) == other
        elif end == "returned_by_person":
            assert tool(tmp_path, "note", NEXT, end) == 0
        recorded = comparison.load(tmp_path, identifier)
        assert recorded["outcome"] == _report(tmp_path, recorded).outcome == end


def test_names_on_one_line_do_not_change_the_project_or_the_model(tmp_path, monkeypatch, capsys):
    from backend.api.v2 import upgrade_comparisons
    from backend.tests.test_crosscheck_upgrade_merge_2026_12_28 import _comparison_project, _fake_answers

    data, photos = _comparison_project(tmp_path, count=1)
    _fake_answers(monkeypatch, {photos[0]["name"]: answer("NG")})
    folder = data / "projects/p1"
    manifest = folder / "project.json"
    raw = "가\r\n\x1b\t\x85\u2028\u2029나"
    visible = "가" + "�" * 7 + "나"
    manifest.write_text(json.dumps(dict(id="p1", name=raw, task="classification")), encoding="utf-8")
    with closing(sqlite3.connect(folder / "v2/catalog.sqlite")) as db, db:
        db.execute("create table jobs(id text primary key, body text)")
        db.execute("insert into jobs values('m1',?)", (json.dumps(dict(displayName=raw)),))
        db.commit()
        assert comparison.finish(data, NEXT, comparison.compare(data, comparison.capture(data, NEXT))) == 0
        assert json.loads(db.execute("select body from jobs").fetchone()[0])["displayName"] == raw
    facts = comparison.recent(data)[0]
    assert facts["models"][0]["name"] == facts["models"][0]["modelName"] == visible
    assert upgrade_comparisons._report(data, facts).models[0].projectName == visible
    assert visible in capsys.readouterr().out and json.loads(manifest.read_text(encoding="utf-8"))["name"] == raw
    copy = folder.with_name("사본" + raw)
    copy.mkdir()
    (copy / "project.json").write_bytes(manifest.read_bytes())
    assert check(data) == comparison.NOT_APPROVABLE
    assert "사본" + visible in capsys.readouterr().out and "사본" + visible in comparison.recent(data)[0]["duplicateProjects"]
