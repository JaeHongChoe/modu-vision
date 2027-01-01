"""Second look at the repaired acceptance rules. All answers and ledgers are synthetic."""
import hashlib
import io
import json
import sqlite3
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from backend.tests.test_api_v2 import server  # noqa: F401
from scripts.acceptance import customer_api as life

P = "/projects/p"
M = P + "/models/m"
R = P + "/inspections/r"
ADMIN = "/server/admin-summary"


class Silent(AssertionError):
    """Only a completed comparison that reported no error can demonstrate a gap."""


def gap(number):
    return pytest.mark.xfail(strict=True, raises=Silent, reason=number)


def reject(errors):
    if not errors:
        raise Silent("wrong answer accepted")


def blob(body):
    return body if isinstance(body, bytes) else json.dumps(body).encode()


@pytest.fixture
def check(tmp_path, monkeypatch):
    folder = tmp_path / "before"
    folder.mkdir()
    (folder / "sorted").write_text("{}")
    (folder / "events").write_text("[]")
    (tmp_path / "base").write_text(P)
    monkeypatch.setenv("MV_DATA", str(tmp_path))
    monkeypatch.setenv("MV_TIMEZONE", "UTC")
    monkeypatch.setattr(life, "clock", lambda: datetime.fromisoformat("2026-12-30T12:00:00+00:00"))
    monkeypatch.setattr(life, "root", tmp_path, raising=False)
    monkeypatch.setattr(life, "verify_passes", lambda copies: None)
    monkeypatch.setattr(life, "expected_copies", dict)

    def compare(path, old, new, *, step="compare", status=200, previous=200, running=None, extra=()):
        errors = []
        paths, replies = [], {}
        for i, (route, before, after) in enumerate([(path, old, new), *extra]):
            paths.append("/api/v2" + route)
            replies[paths[-1]] = after
            (folder / str(i)).write_bytes(blob(before))
            (folder / f"{i}.status").write_text(str(previous))
        (folder / "urls").write_bytes(blob(paths))

        def read(url, timeout):
            reply = replies[url]
            if isinstance(reply, Exception):
                raise reply
            return SimpleNamespace(status_code=status, content=blob(reply))

        api = SimpleNamespace(origin="", http=SimpleNamespace(get=read))
        monkeypatch.setattr(life, "api", api, raising=False)
        monkeypatch.setattr(life, "step", step, raising=False)
        monkeypatch.setattr(life, "get", {"/projects": dict(items=[])}.__getitem__)
        monkeypatch.setattr(life, "fail", errors.append)
        monkeypatch.setattr(life, "service", lambda: running)
        life.snapshot("before", False)
        return errors

    return compare


def queue(**values):
    return dict(last=1, waiting=[[1, "decision", 0, "a"]], attempts=[], failed=[], retried=[],
                address=True, bodies=[], covered=[], summaries=[]) | values


def tried(n=1, status=204):
    return [1, f"2026-12-30T01:00:0{n}Z", n, status, None if status else "timeout", "decision"]


def delivery(backup, now, events):
    return life.notices_follow(backup, now, events) | life.receipts_match(backup, now, events, 0)


def test_delivered_verdict():
    body = dict(decisionId="a", verdict="불합격")
    digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    backup = queue(bodies=[[1, digest]])
    now = queue(waiting=[], attempts=[tried()])
    assert not delivery(backup, now, [dict(body, delivery="1")])
    reject(delivery(backup, now, [dict(body, delivery="1", verdict="합격")]))


def test_old_attempt():
    first = tried(status=None)
    backup = queue(waiting=[[1, "decision", 1, "a"]], attempts=[first])
    now = queue(waiting=[], attempts=[tried(2), first])
    event = dict(decisionId="a", delivery="1")
    assert not delivery(backup, now, [event])
    reject(delivery(backup, now, [event, event]))


def ledger(path, body, *, counted=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    try:
        db.executescript("""
            create table hook(url);
            insert into hook values('registered');
            create table outbox(id integer primary key autoincrement, body, attempts);
            create table failed_alerts(id,type);
            create table alert_first_failure(id);
            create table delivery_attempts(id,outbox_id,at,attempt,http_status,error,kind);
        """)
        if counted:
            db.executescript("""
                create table notice_change_items(change,id,verdict);
                create table notice_told(id,counted);
                insert into notice_change_items values('c','a','재검');
                insert into notice_told values('a','c');
            """)
        db.execute("insert into outbox values(?,?,0)", (2 if counted else 1, json.dumps(body)))
        db.commit()
    finally:
        db.close()


@pytest.mark.parametrize("standing", [1, 10])
def test_summary_direction(tmp_path, standing):
    path = tmp_path / "queue.sqlite"
    ledger(path, dict(type="passes_changed", change="c", ended=0, standing=standing), counted=True)
    reject(delivery(queue(), life.queue_of(path), []))


def test_alert_replaces_decision():
    now = queue(last=2, waiting=[[2, "line_pass_withdrawn", 0, "a"]])
    reject(delivery(queue(), now, []))


def test_two_json_verdicts(check):
    path = P + "/decisions?format=jsonl"
    old = dict(verdict="불합격", reasons=["NG"])
    bad = '{"verdict":"합격","verdict":"불합격","reasons":["NG"]}\n'.encode()
    reject(check(path, old, bad))


def test_unknown_miss(check):
    old = dict(validationMissed=None, evaluation=dict(split="val", missed=1))
    reject(check(M + "/designation-preview", dict(candidateTraining=old),
                 dict(candidateTraining=dict(old, validationMissed=0))))


def test_blocked_pass(monkeypatch):
    run = dict(id="r", displayName="검사", processed=1, counts=dict(OK=1))
    photo = dict(id=1, name="a.png", verdict="OK", decision=None, decisionRevision=2)
    monkeypatch.setattr(life, "published", {P + "/inspections": dict(items=[run]), R + "/photos": dict(items=[photo])}.get)
    row = dict(id="blocked/r-1", kind="blocked", photoId="1", photoName="a.png", run="r",
               runDisplayName="검사", reason="legacy_history", decision="OK")
    old = dict(items=[], counts=dict(blocked=0))
    new = dict(items=[row], counts=dict(blocked=1))
    kept, wrong = life.closed_release(life.PROJECT + "/review", "/api/v2" + P + "/review", old, new)
    reject(wrong or list(life.changes(old, kept)))


@pytest.mark.parametrize("previous", [404, 422])
def test_wrong_map(check, previous):
    new = dict(available=True, mapUrl="/api/v2/home")
    reject(check(M + "/explanations/photos/1", dict(code="explanation_unavailable"), new, previous=previous))


def test_issues_total(check, tmp_path, monkeypatch):
    now = queue()
    (tmp_path / "before.notices").write_bytes(blob(now))
    monkeypatch.setattr(life, "notices_in", lambda source: now)
    alerts = dict(projectIdsByAlert={}, affectedProjects=[], projectsWithIssues=0)
    reject(check(ADMIN, dict(alerts=alerts), dict(alerts=dict(alerts, projectsWithIssues=9))))


def test_defect_passes_on_reread(tmp_path, monkeypatch):
    (tmp_path / "before").mkdir()
    (tmp_path / "before/urls").write_text("[]")
    (tmp_path / "copy").write_bytes(blob([R, "검사본"]))
    inputs = tmp_path / "line/in"
    inputs.mkdir(parents=True)
    rows, copies = [], {}
    for i in range(6):
        name = f"{i}.png"
        data = bytes([i])
        (inputs / name).write_bytes(data)
        copies[f"검사본/{'불합격' if i else '합격'}/{i}-{name}"] = hashlib.sha256(data).hexdigest()
        rows.append(dict(id=i, name=name, decision=None, verdict="NG" if i else "OK", decisionRevision=0, needsReview=False))
    current = [dict(rows[0], verdict="REVIEW"), dict(rows[1], verdict="OK"), *rows[2:]]
    issue = dict(state="unlisted", file="검사본/합격")
    answers = {R + "/photos": dict(items=current), P + "/operations-status": dict(passCopyIssues=dict(items=[issue]))}
    errors = []
    monkeypatch.setattr(life, "root", tmp_path, raising=False)
    monkeypatch.setattr(life, "step", "compare", raising=False)
    monkeypatch.setattr(life, "get", answers.__getitem__)
    monkeypatch.setattr(life, "published", lambda path: dict(items=rows))
    monkeypatch.setattr(life, "fail", errors.append)
    # G21 now refuses the original model pass before the move.
    answers[R + "/photos"]["items"] = rows
    life.verify_passes(copies)
    assert any("a pass that no person gave" in e for e in errors)
    errors.clear()
    answers[R + "/photos"]["items"] = current
    life.verify_passes(copies)
    reject(errors)


def test_prior_failures_have_specific_reasons(check):
    assert "names a column twice" in check(P + "/decisions?format=csv", b"x\n", b"x,x\n")[0]
    bad = dict(automaticPass=dict(offered=True), line=dict(offered=False))
    errors = check("/capabilities", {}, bad)
    assert any("opens what" in e and ".automaticPass.offered" in e for e in errors)
    assert any("has to say .automaticPass.offered" in e for e in errors)
    assert ".candidateTraining.validationMissed" in check(
        M + "/designation-preview", dict(candidateTraining=dict(validationMissed=1)),
        dict(candidateTraining=dict(validationMissed=0)))[0]
    assert "earlier facts removed" in check(M + "/designation-preview", dict(passCriterion=dict(facts=dict(missed=1))),
                                            dict(passCriterion=dict(rule="held", facts=None)))[0]
    assert "a waiting notice says something else" in life.notices_follow(
        queue(bodies=[[1, "old"]]), queue(bodies=[[1, "new"]]), [])
    assert "a notice arrived without an attempt of its own" in delivery(
        queue(), queue(waiting=[]), [dict(delivery="1", decisionId="a")])


def day(number, **values):
    return dict(day=f"2026-12-{number}", volume=0, verdictMix={}, reviewJudged=True, alerts=[]) | values


def test_drift_new_pass(check):
    old = day(30, volume=1, verdictMix={"불합격": 1})
    new = dict(old, verdictMix={"불합격": 1, "합격": 1})
    reject(check(P + "/drift", dict(days=[old]), dict(days=[new])))


def test_unreadable_moves_to_tomorrow(check, monkeypatch):
    path = P + "/drift"
    old = dict(days=[day(28), day(29)])
    update = dict(days=[day(28, unreadableRecords=1), day(29, unreadableRecords=0)])
    monkeypatch.setattr(life, "clock", lambda: datetime.fromisoformat("2026-12-29T12:00:00+00:00"))
    errors = check(path, old, update)
    monkeypatch.setattr(life, "clock", lambda: datetime.fromisoformat("2026-12-30T12:00:00+00:00"))
    restored = dict(days=[day(29, unreadableRecords=0), day(30, unreadableRecords=1)])
    reject(errors or check(path, old, restored, step="restore-1"))


def test_entire_sample(check):
    evaluation = dict(photos=2, passed=0, rejected=2, review=0, good=0, goodRejected=0, rejectSample=0,
                      toPerson=0, personShare=0., personShareLow=0., personShareHigh=life.interval95(0, 2)[1])
    old = dict(held=True, auditPercent=100, evaluation=evaluation,
               daily=dict(photos=100, toPerson=0, toPersonLow=0, toPersonHigh=84))
    low, high = life.interval95(1, 2)
    new = dict(old, notShown=life.NOT_SHOWN,
               evaluation=dict(evaluation, rejectSample=1, toPerson=1, personShare=.5, personShareLow=low, personShareHigh=high),
               daily=dict(photos=100, toPerson=50, toPersonLow=round(low*100), toPersonHigh=round(high*100)))
    reject(check(M + "/routing-forecast", old, new))


def test_delivery_during_restore(check, tmp_path, monkeypatch):
    frozen = queue(address=False)
    (tmp_path / "before.notices").write_bytes(blob(frozen))
    path = P + "/decision-webhook"
    before = dict(enabled=True, url="first", configuredBy="a", attempts=[], pendingCount=1)
    restored = dict(before, enabled=False, url=None, configuredBy=None, reentryRequired=True)
    monkeypatch.setattr(life, "notices_in", lambda source: queue())
    assert not check(path, before, dict(before, reentryRequired=False))
    monkeypatch.setattr(life, "notices_in", lambda source: frozen)
    assert not check(path, before, restored, step="restore-1")
    # The updated server has long since stopped. Neither restored server has a receiver.
    (tmp_path / "received").write_bytes(blob(dict(delivery="1", decisionId="a", verdict="합격")))
    reject(check(path, before, restored, step="restore-2"))


def test_midnight_and_verdict_controls(check):
    path = P + "/drift"
    retained = day(29, volume=1, verdictMix={"불합격": 1})
    old = dict(days=[day(28), retained])
    assert not check(path, old, dict(days=[retained, day(30)]))
    assert check(path, old, dict(days=[dict(retained, volume=0), day(30)]))
    assert check(path, old, old)
    old = dict(items=[dict(verdict="OK", decision=None, decisionRevision=0)])
    for wrong in ("NG", "OK"):
        new = dict(items=[dict(old["items"][0], verdict=wrong)])
        assert ".items[].verdict" in check(R + "/rows", old, new)[0]
    old = dict(items=[dict(verdict="NG", decision=None)])
    assert check(R + "/rows", old, dict(items=[dict(verdict="OK", decision=None)]))
    assert check(R + "/rows", old, dict(items=[]))


@pytest.mark.parametrize("suffix", ["/photos/1/preview", "/inspections/r/photos/1/image"])
def test_html_instead_of_picture(check, suffix):
    picture = io.BytesIO()
    Image.new("RGB", (2, 2)).save(picture, "JPEG")
    reject(check(P + suffix, picture.getvalue(), b"<html>error</html>"))


@pytest.mark.parametrize("path", [ADMIN, "/capabilities"])
def test_missing_required_answer(check, path):
    refused = dict(code="forbidden")
    running = dict(held=None, program=True, data=True)
    reject(check(path, refused, refused, previous=403, status=403, running=running))


def test_failures_are_not_empty_results(check):
    path = P + "/photos/1/original"
    assert "TimeoutError" in check(path, b"old", TimeoutError())[0]
    assert "HTTP 503" in check(path, b"old", b"busy", status=503)[0]
    assert "HTTP_200->403" in check(path, b"old", b"refused", status=403)[0]
    assert check(path, b"old", b"<html>error</html>")
    assert check(P + "/access", dict(users=[]), dict(users={}))
    assert check(P + "/access", dict(users=[]), {})


def test_api_failure_marker(tmp_path, monkeypatch):
    monkeypatch.setattr(life, "root", tmp_path, raising=False)
    monkeypatch.setattr(life, "step", "compare", raising=False)
    life.attempt("wrong shape", lambda: {}["items"])
    assert (tmp_path / "failed").exists()


SCRIPTS = Path(life.__file__).parent


def shell(tmp_path, code):
    done = subprocess.run(["bash", "-c", "set -euo pipefail\n" + code], cwd=tmp_path,
                          capture_output=True, text=True, timeout=10)
    assert not done.stderr
    return done


def test_noop_return(tmp_path):
    text = (SCRIPTS / "customer_life.sh").read_text()
    function = text[text.index("return_old() {"):text.index("\nrestore() {")]
    (tmp_path / "return-list.log").write_text("tool --accept-loss 0123456789abcdef now\n")
    # No installation or network. Only the loss-list call returns 3. The return reports success but leaves HEAD unchanged.
    done = shell(tmp_path, function + """
LIFE=$PWD src=$PWD old=old MV_RELEASE=new
systemctl() { :; }
git() { echo new; }
python3() { if [[ $2 == return-list ]]; then return 3; fi; }
ready() { :; }
api() { echo "api $*"; }
upgrade() { echo upgrade; }
fail() { echo FAILED; }
return_old
echo finished
""")
    assert "finished" in done.stdout or done.returncode
    reject(done.returncode or "FAILED" in done.stdout or "api compare before" in done.stdout)


def test_wrong_copy_survives(tmp_path):
    text = (SCRIPTS / "upgrade_comparison.sh").read_text()
    function = text[text.index("copies_follow() {"):text.index("\nrc=0; upgrade", text.index("copies_follow() {"))]
    for i in range(10):
        # Photo 0 is the original pass. Wrongly retain the newly overridden reject 1 instead.
        file = tmp_path / "out" / ("합격" if i == 1 else "불합격") / f"{i}.png"
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(bytes([i]))
    (tmp_path / "log").write_text("합격 폴더의 사본 1장을 뺐습니다\n")
    done = shell(tmp_path, function + '\nroot=$PWD\ncopies_follow log\necho finished')
    assert "finished" in done.stdout or done.returncode
    reject(done.returncode)


@pytest.mark.parametrize("failed", [True, False])
def test_outer_exit_marker(tmp_path, failed):
    text = (SCRIPTS / "customer_life.sh").read_text()
    functions = text[text.index("result() {"):text.index("\napi() {")]
    if failed:
        (tmp_path / "failed").touch()
    done = shell(tmp_path, 'LIFE=$PWD step=compare MV_DATA=$PWD\nsystemctl() { :; }\n' + functions + "\nexit 0")
    assert "RESULT compare: cleanup" in done.stdout
    assert done.returncode == int(failed)


def test_restriction_substring(monkeypatch):
    shown = "MainPID=42\nEnvironment=OTHER_MODU_SERVICE_WRITE_RESTRICTION=disabled\n"
    monkeypatch.setenv("MV_TEAM_UNIT", "test.service")
    monkeypatch.setenv("MV_DATA", "/data")
    monkeypatch.setattr(life.subprocess, "run", lambda *a, **kw: SimpleNamespace(stdout=shown))
    monkeypatch.setattr(Path, "read_text", lambda *a, **kw: "1 0 8:1 / / rw - ext4 root rw\n")
    running = life.service()
    reject(life.restriction_told(dict(writeRestriction="disabled"), running))


def test_registration_must_be_measured(check):
    running = dict(held=None, program=True, data=True)
    body = dict(writeRestriction="unknown", alerts={})
    assert not check(ADMIN, body, body, running=running)
    assert any("measured nothing" in e for e in check(ADMIN, body, body, step="reinstall", running=running))
    assert "says nothing" in check(ADMIN, {}, {}, running=running)[0]
    assert life.restriction_told(dict(writeRestriction="applied"), dict(held="applied", program=True, data=True))


def test_second_project(check, tmp_path, monkeypatch):
    monkeypatch.setattr(life, "step", "backup", raising=False)
    data = tmp_path / "projects"
    other = data / "second-q/v2/line-decisions.sqlite"
    ledger(data / "first-p/v2/line-decisions.sqlite", dict(decisionId="a", verdict="불합격"))
    ledger(other, dict(decisionId="b", verdict="불합격"))
    life.keep_notices("before", tmp_path)
    db = sqlite3.connect(other)
    try:
        db.execute("update outbox set body=?", (json.dumps(dict(decisionId="b", verdict="합격")),))
        db.commit()
    finally:
        db.close()
    hook = dict(enabled=True, attempts=[], pendingCount=1)
    reject(check("/projects/q/decision-webhook", hook, hook))


def test_repaired_page_rules(check, monkeypatch):
    # G2, G3: isolate each lock, with the other capability present and closed.
    for gate in ("line", "automaticPass"):
        answer = dict(line=dict(offered=False), automaticPass=dict(offered=False))
        answer[gate]["offered"] = True
        assert any(f"has to say .{gate}.offered" in e for e in check("/capabilities", {}, answer))
    old = dict(lineKeys=[], passCriterion=dict(rule="held", exceptionEnabled=False))
    new = dict(old, passCriterion=dict(rule="held", exceptionEnabled=True))
    assert "opens what" in check(P + "/operations-status", old, new)[0]

    # G5: the defect is present, only the point is missing.
    preview = dict(currentDefectThreshold=.6, currentThreshold=.6, normalLabels=["OK"],
                   photos=[dict(defective=True, predicted="OK", score=.9)], sweep=[])
    assert ".preview.sweep" in check(M + "/evaluation-charts", dict(preview=preview),
                                     dict(preview=dict(preview, notShown=life.NOT_SHOWN)))[0]
    # G6, G23: reject booleans and incorrect bounds independently of arithmetic.
    assert list(life.unequal(1., True))
    assert life.workload_says(dict(evaluation=dict(passed=1, rejected=1, review=0), stored=dict(missed=0)),
                              dict(evaluation=dict(rejectSample=True)), {}, {}) is None
    base = dict(photos=2, passed=0, rejected=2, review=0, good=0, goodRejected=0, rejectSample=0,
                toPerson=0, personShare=0., personShareLow=0., personShareHigh=.84)
    old = dict(held=True, auditPercent=5, evaluation=base, daily=dict(photos=100))
    new = dict(old, evaluation=dict(base, rejectSample=1, toPerson=1, personShare=.5, personShareLow=.4, personShareHigh=.6),
               daily=dict(photos=100, toPerson=50, toPersonLow=40, toPersonHigh=60))
    assert life.sampled_rejects(old, new) == new

    # G7: the engine exists but the recipe has no weights.
    model = dict(model="frozen_resnet18", engineAvailable=True, pretrainedAvailable=False, defaults={}, pretrainedChoices=[False])
    old = dict(default=model["model"], models=[model])
    new = dict(old, models=[dict(model, pretrainedChoices=[False, True])])
    assert ".models[].pretrainedChoices.length" in check(P + "/training/catalogue", old, new)[0]
    # G8: the flag alone is malformed.
    path = M + "/explanations/photos/1"
    assert "HTTP_422->200" in check(path, dict(code="explanation_unavailable"),
                                    dict(available="false", reasonCode="missing", mapUrl="/api/v2/x"), previous=422)[0]

    # G4, G20: a new pending item must satisfy both properties, and zero holds protect the entire histogram.
    run = dict(id="r", displayName="검사", processed=1, counts=dict(OK=1))
    row = dict(id=1, name="a.png", verdict="OK", decision=None, decisionRevision=0)
    monkeypatch.setattr(life, "published", {P + "/inspections": dict(items=[run]), R + "/photos": dict(items=[row])}.get)
    old = dict(items=[], counts=dict(inspection=0))
    entry = dict(id="inspection/r-1", kind="inspection", photoId="1", photoName="a.png", run="r",
                 runDisplayName="검사", decision=None, earlierPass=True)
    new = dict(items=[entry], counts=dict(inspection=1))
    assert not check(P + "/review", old, new)
    for change in (dict(decision="OK"), dict(earlierPass=False)):
        assert ".items" in check(P + "/review", old, dict(new, items=[entry | change]))[0]
    row.update(verdict="NG")
    run.update(counts=dict(NG=1), reviewCount=0, needsReviewCount=0, state="completed")
    assert ".counts.OK+" in check(R, run, dict(run, counts=dict(NG=1, OK=1)))[0]


def test_repaired_notices_and_restore(check, tmp_path, monkeypatch):
    # G10: no counted item and no logged retry.
    assert "a waiting notice is lost" in life.notices_follow(
        queue(), queue(last=2, waiting=[[2, "passes_changed", 0, None]], summaries=[dict(change="c", ended=0, standing=0)]), [])
    assert "a waiting notice counts an attempt that is not listed" in life.notices_follow(
        queue(), queue(waiting=[[1, "decision", 3, "a"]]), [])
    # G12: the ledger is frozen, the response alone names a receiver.
    (tmp_path / "before.notices").write_bytes(blob(queue(address=False)))
    monkeypatch.setattr(life, "notices_in", lambda source: queue())
    path = P + "/decision-webhook"
    old = dict(url="first", enabled=True, configuredBy="a", attempts=[], pendingCount=1)
    assert not check(path, old, dict(old, reentryRequired=False))
    monkeypatch.setattr(life, "notices_in", lambda source: queue(address=False))
    errors = check(path, old, dict(old, reentryRequired=True), step="restore-1")
    assert any("still names a receiver" in e for e in errors)
    # G13: both the count and the project are checked.
    frozen = queue(address=False, waiting=[[1, "drift_alert", 0, None]])
    errors = life.notices_told(life.NOTICES[2], dict(alerts=dict(heldAlerts=2, projectIdsByAlert={})), frozen, frozen)
    assert errors == {".alerts.heldAlerts", ".alerts.projectIdsByAlert.heldAlerts"}
    # G14–16: the configured zone, other models and retained names.
    assert not life.of_today(dict(timeZone="Asia/Seoul", days=[day(30)]))
    assert life.photos_of(day(28, otherModels=1))

    def summary(name):
        return blob(dict(alerts=dict(affectedProjects=[dict(id="p", name=name)], projectsWithIssues=1,
                                     projectIdsByAlert=dict(failedAlerts=["p"]))))

    assert ".alerts.affectedProjects[].name" in life.unlike_the_update(
        life.NOTICES[2], "/api/v2" + ADMIN, summary("검사"), summary("변경"))


def test_unread_or_writable_service(monkeypatch):
    monkeypatch.setenv("MV_TEAM_UNIT", "test.service")
    monkeypatch.setenv("MV_DATA", "/data")

    def refused(*args, **kwargs):
        raise PermissionError

    monkeypatch.setattr(life.subprocess, "run", refused)
    assert "could not be read" in next(iter(life.restriction_told(dict(writeRestriction="unknown"), life.service())))
    shown = "MainPID=42\nEnvironment=MODU_SERVICE_WRITE_RESTRICTION=applied\n"
    mounts = ("1 0 8:1 / / ro - ext4 root rw\n2 1 8:1 / /data rw - ext4 root rw\n"
              "3 1 8:1 / /app/backend rw - ext4 root rw\n")
    monkeypatch.setattr(life.subprocess, "run", lambda *a, **kw: SimpleNamespace(stdout=shown))
    monkeypatch.setattr(Path, "cwd", lambda: Path("/app"))
    monkeypatch.setattr(Path, "read_text", lambda *a, **kw: mounts)
    assert "the service sees the disk in another way" in life.restriction_told(dict(writeRestriction="applied"), life.service())


def preview_pair(monkeypatch, reason=None):
    # The published chart has no testPassCandidateDefects or noPassLine.
    path = M + "/evaluation-charts"
    points = [.8, .85, .86, 1.]
    photo = dict(defective=True, predicted="OK", score=.85)
    preview = dict(normalLabels=["OK"], photos=[photo], currentThreshold=1. if reason else .8,
                   currentDefectThreshold=.6, automaticPassHeld=True, zeroMissThreshold=.86,
                   sweep=[dict(threshold=t, opened=dict(missed=int(t <= .85))) for t in points])
    old = dict(preview=preview)
    policy = dict(reason=reason, effectiveThreshold=preview["currentThreshold"])
    monkeypatch.setattr(life, "published", {path: old, M + "/results": dict(validationPolicy=policy)}.get)
    new = dict(preview=dict(preview, noPassLine=False, notShown=life.NOT_SHOWN,
                            sweep=[dict(threshold=t, opened=None, passCandidateDefects=int(t <= .85)) for t in points]))
    return path, old, new


def test_real_line_misses_follow_threshold(check, monkeypatch):
    path, old, new = preview_pair(monkeypatch)
    assert not check(path, old, new)
    for point in new["preview"]["sweep"]:
        point["passCandidateDefects"] ^= 1
        assert ".preview.sweep[].passCandidateDefects" in check(path, old, new)[0]
        point["passCandidateDefects"] ^= 1
    new["preview"]["zeroMissThreshold"] = None
    assert ".preview.zeroMissThreshold" in check(path, old, new)[0]


def test_impossible_test_misses(check, monkeypatch):
    path, old, new = preview_pair(monkeypatch)
    for point in new["preview"]["sweep"]:
        point.update(testDefects=1, testPassCandidateDefects=2)
    reject(check(path, old, new))


def test_changed_good_class_has_no_valid_line(check, monkeypatch):
    # The previous normal class is no longer normal. The old 1 is only a placeholder for a gate without a usable line.
    path, old, new = preview_pair(monkeypatch, "normal_label_changed")
    reject(check(path, old, new))


# Second reading. A notice has to survive both boundaries, from snapshot into the
# archive, and from its outbox row into the body that reaches the receiver.
def test_lost_in_backup(check, tmp_path, monkeypatch):
    live = queue(last=2, waiting=[[2, "decision", 0, "a"]])
    archive = queue(waiting=[], address=False)
    (tmp_path / "before/notices").write_bytes(blob(live))
    monkeypatch.setattr(life, "step", "backup", raising=False)
    monkeypatch.setattr(life, "notices_in", lambda source: archive)
    errors = []
    monkeypatch.setattr(life, "fail", errors.append)
    life.keep_notices("before", tmp_path)
    path = P + "/decision-webhook"
    before = dict(enabled=True, url="first", configuredBy="a", attempts=[], pendingCount=1)
    monkeypatch.setattr(life, "notices_in", lambda source: live)
    errors += check(path, before, dict(before, reentryRequired=False))
    monkeypatch.setattr(life, "notices_in", lambda source: archive)
    restored = dict(enabled=False, url=None, configuredBy=None, attempts=[], pendingCount=0, reentryRequired=True)
    errors += check(path, before, restored, step="restore-1")
    reject(errors)


@pytest.mark.parametrize("field", ["photoHash", "value"])
def test_missing_notice_fact(field):
    body = (dict(decisionId="a", verdict="불합격", photoHash="a" * 64) if field == "photoHash"
            else dict(type="drift_alert", metric="volume", value=8, threshold=5))
    kind = body.get("type", "decision")
    backup = queue(waiting=[[1, kind, 0, body.get("decisionId")]], texts=[[1, body]], bodies=[[1, life.digest(body)]])
    now = queue(waiting=[], attempts=[[*tried()[:-1], kind]])
    receipt = dict(body, delivery="1")
    assert not delivery(backup, now, [receipt])
    del receipt[field]
    reject(delivery(backup, now, [receipt]))


def test_return_delivery(check, tmp_path, monkeypatch):
    body = dict(decisionId="a", verdict="불합격")
    saved = queue(texts=[[1, body]], bodies=[[1, life.digest(body)]])
    (tmp_path / "before.notices").write_bytes(blob(dict(saved, address=False)))
    (tmp_path / "before/notices").write_bytes(blob(saved))
    monkeypatch.setattr(life, "notices_in", lambda source: saved)
    path = P + "/decision-webhook"
    before = dict(enabled=True, attempts=[], pendingCount=1)
    assert not check(path, before, dict(before, reentryRequired=False))
    event = dict(delivery="1", decisionId="a", verdict="합격")
    (tmp_path / "received").write_bytes(blob(event))
    now = queue(waiting=[], attempts=[tried()])
    assert "a notice arrived that says something else than the one that waited" in delivery(saved, now, [event])
    monkeypatch.setattr(life, "notices_in", lambda source: now)
    attempt = dict(zip(("deliveryId", "attemptedAt", "attempt", "status", "error", "type"), tried()))
    reject(check(path, before, dict(before, attempts=[attempt], pendingCount=0), step="return"))


def test_impossible_retry(check, tmp_path, monkeypatch):
    earlier = queue(waiting=[])
    now = queue(waiting=[], last=2, attempts=[[2, *tried()[1:]]])
    (tmp_path / "before.notices").write_bytes(blob(dict(earlier, address=False)))
    (tmp_path / "received").write_bytes(blob(dict(delivery="2", decisionId="b", verdict="불합격")))
    monkeypatch.setattr(life, "notices_in", lambda source: now)
    old = dict(lineKeys=[], retryingAlerts=[])
    answer = dict(old, retryingAlerts=[dict(deliveryId=99, type="drift_alert", attempts=88)])
    reject(check(P + "/operations-status", old, answer))


def sample_pair(share):
    evaluation = dict(photos=2, passed=0, rejected=2, review=0, good=0, goodRejected=0, rejectSample=0,
                      toPerson=0, personShare=0., personShareLow=0., personShareHigh=life.interval95(0, 2)[1])
    old = dict(held=True, auditPercent=5, evaluation=evaluation, notShown=life.NOT_SHOWN,
               daily=dict(photos=5, toPerson=0, toPersonLow=0, toPersonHigh=round(5 * evaluation["personShareHigh"])))
    low, high = life.interval95(1, 2)
    return old, dict(old, evaluation=dict(evaluation, rejectSample=1, toPerson=1, personShare=share,
                                          personShareLow=low, personShareHigh=high),
                     daily=dict(photos=5, toPerson=round(share * 5), toPersonLow=round(low * 5), toPersonHigh=round(high * 5)))


def test_rounded_daily_load(check):
    old, new = sample_pair(.5000000001)
    del old["notShown"]
    assert new["daily"]["toPerson"] == 3 and round(5 * 1 / 2) == 2
    reject(check(M + "/routing-forecast", old, new))


def test_reinstall_sample(check):
    old, new = sample_pair(.5)
    reject(check(M + "/routing-forecast", old, new, step="reinstall"))


def test_first_verdict(check):
    record = dict(source="run", modelVerdict="NG", initialVerdict="불합격", verdict="불합격",
                  overrideHistory=[dict(revision=1, decision="NG")])
    old = dict(items=[record])
    new = dict(items=[dict(record, firstAnswer=dict(verdict="합격", reasonDetails=[]))])
    reject(check(P + "/decisions", old, new))


def test_test_misses(check, monkeypatch):
    item = dict(id="m", metrics=dict(test=dict(missed=1, defects=1)))
    results = dict(split="test", evaluationFacts=dict(split="test", missed=1, defects=1))
    monkeypatch.setattr(life, "published", {M + "/results": results}.get)
    use = dict(name="모델", sentence="판정", action="확인", code="usable", good=1, goodPassed=1, defects=1,
               missed=0, review=0, missUnits=0, total=2, noGoodPass=False, rangeOnly=False, noPassLine=False,
               wrongClasses=[], split="test", short=[])
    reject(check(P + "/models", dict(items=[item]), dict(items=[dict(item, modelUse=use)])))


def test_more_miscalls_than_defects(check):
    facts = dict(split="test", defects=1, missed=1)
    reject(check(M + "/results", dict(evaluationFacts=facts),
                 dict(evaluationFacts=dict(facts, misclassifiedDefects=2))))


def test_label_ending_in_plus(check):
    def answer(n):
        return dict(counts=dict(labels={"A+": n}))

    assert check(P + "/photos/counts", dict(counts=dict(labels={"A": 1})), dict(counts=dict(labels={"A": 0})))
    reject(check(P + "/photos/counts", answer(1), answer(0), step="return"))


def preview(speck):
    image = Image.new("RGB", (64, 64), "white")
    if speck:
        image.putpixel((20, 20), (0, 0, 0))
        image.putpixel((21, 20), (0, 0, 0))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=100, subsampling=0)
    return out.getvalue()


def test_missing_speck(check):
    original, blank = preview(True), preview(False)
    assert life.picture(original).getpixel((20, 20))[0] < 5
    assert check(P + "/photos/1/original", original, blank)
    reject(check(P + "/photos/1/preview", original, blank))


def test_explanation_disappears(check):
    heatmap = io.BytesIO()
    life.picture(preview(True)).save(heatmap, "PNG")
    reject(check(M + "/explanations/photos/1", heatmap.getvalue(), dict(available=False, reasonCode="anything")))


def test_restriction_inside_value(monkeypatch):
    shown = 'MainPID=42\nEnvironment="NOTE=state MODU_SERVICE_WRITE_RESTRICTION=disabled"\n'
    monkeypatch.setenv("MV_TEAM_UNIT", "test.service")
    monkeypatch.setenv("MV_DATA", "/data")
    monkeypatch.setattr(life.subprocess, "run", lambda *a, **kw: SimpleNamespace(stdout=shown))
    monkeypatch.setattr(Path, "read_text", lambda *a, **kw: "1 0 8:1 / / rw - ext4 root rw\n")
    reject(life.restriction_told(dict(writeRestriction="disabled"), life.service()))



def test_ambiguous_refusal(check):
    path = P + "/ocr/region-draft"
    earlier = dict(code="not_found")
    ambiguous = b'{"code":"forbidden","code":"not_found"}'
    assert check(path, earlier, dict(code="forbidden"), previous=404, status=404)
    reject(check(path, earlier, ambiguous, previous=404, status=404))


def inspect_copies(tmp_path, monkeypatch, step):
    (tmp_path / "before").mkdir()
    (tmp_path / "before/urls").write_text("[]")
    (tmp_path / "copy").write_bytes(blob([R, "사본"]))
    inputs = tmp_path / "line/in"
    inputs.mkdir(parents=True)
    original, copies = [], {}
    for i in range(6):
        name = f"{i}.png"
        (inputs / name).write_bytes(bytes([i]))
        folder = "불합격" if i else "재검" if step == "return" else "합격"
        copies[f"사본/{folder}/{i}-{name}"] = hashlib.sha256(bytes([i])).hexdigest()
        original.append(dict(id=i, name=name, decision=None, verdict="NG" if i else "OK",
                             decisionRevision=0, needsReview=False))
    rows = [dict(row) for row in original]
    if step == "return":
        (tmp_path / "operator-move").touch()
        monkeypatch.setattr(life, "expected_copies", lambda: copies)
    else:
        rows[0]["verdict"] = "REVIEW"
    issues = [] if step == "return" else [dict(state="unlisted", file="사본/합격")]
    answers = {R + "/photos": dict(items=rows), P + "/operations-status": dict(passCopyIssues=dict(items=issues))}
    errors, log = [], []
    monkeypatch.setattr(life, "root", tmp_path, raising=False)
    monkeypatch.setattr(life, "step", step, raising=False)
    monkeypatch.setattr(life, "get", answers.__getitem__)
    monkeypatch.setattr(life, "published", lambda path: dict(items=original))
    monkeypatch.setattr(life, "fail", errors.append)
    monkeypatch.setattr(life, "result", log.append)
    life.verify_passes(copies)
    assert not errors
    return copies, rows, errors, log


def test_defect_passes_after_return(tmp_path, monkeypatch):
    copies, rows, errors, _ = inspect_copies(tmp_path, monkeypatch, "return")
    rows[1]["verdict"] = "OK"
    life.verify_passes(copies)
    reject(errors)


def test_held_count(tmp_path, monkeypatch):
    _, _, _, log = inspect_copies(tmp_path, monkeypatch, "compare")
    assert "copies=6 passes=1" in log[-1]
    reject("held since the update=1" in log[-1])


def test_marked_photo_called_empty(check):
    def exported(**extra):
        record = dict(id=1, photoId="1", file_name="images/1-a.png", originalName="a.png",
                      reviewed=True, width=64, height=64, **extra)
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            archive.writestr("photos.json", blob([record]))
            archive.writestr("labels/1-a.txt", "0 0.5 0.5 0.3 0.3")
        return data.getvalue()

    reject(check(P + "/label-exports/yolo", exported(), exported(confirmedEmpty=True)))


def test_class_order(check):
    path = P + "/photos/counts"
    old = dict(counts=dict(labels={"불량": 1, "양품": 1}))
    for order in (["불량", "양품"], ["양품", "불량"]):
        errors = check(path, old, dict(counts=dict(old["counts"], labelOrder=order)))
        if order[0] == "불량":
            assert not errors
        else:
            reject(errors)


def test_departing_day_with_unreadable_record(monkeypatch):
    monkeypatch.setenv("MV_TIMEZONE", "UTC")
    monkeypatch.setattr(life, "clock", lambda: datetime.fromisoformat("2026-12-30T12:00:00+00:00"))
    group = life.PROJECT + "/drift"
    for count in (0, 1):
        earlier = dict(days=[day(28, unreadableRecords=count), day(29)])
        shifted = dict(days=[day(29), day(30, unreadableRecords=count)])
        assert life.over_midnight(group, earlier, shifted) == (earlier if count else shifted)


def test_test_sweep_with_known_defect(check, monkeypatch):
    path, old, new = preview_pair(monkeypatch)
    results = dict(split="test", confusion=dict(labels=["OK", "NG"], cells=[[0, 0], [1, 0]]),
                   mistakes=[dict(truth="NG", prediction="OK", confidence=.85)])
    monkeypatch.setattr(life, "published", {path: old, M + "/results": results}.get)
    for point in new["preview"]["sweep"]:
        point.update(testDefects=1, testPassCandidateDefects=int(point["threshold"] <= .85))
    assert not check(path, old, new)
    new["preview"]["sweep"][0]["testPassCandidateDefects"] = 0
    assert any(".preview.sweep[].testPassCandidateDefects" in e for e in check(path, old, new))


def test_changed_class_with_ordinary_point(check, monkeypatch):
    reason = "normal_label_changed"
    path, old, new = preview_pair(monkeypatch, reason)
    old["preview"]["sweep"].insert(0, dict(threshold=.6, opened=dict(missed=1)))
    preview = new["preview"]
    preview.update(noPassLine=True, fixedReason=reason, currentThreshold=.6, zeroMissThreshold=None)
    preview["sweep"].insert(0, dict(threshold=.6, opened=None))
    for point in preview["sweep"]:
        point["passCandidateDefects"] = 1
    assert not check(path, old, new)
    preview["sweep"][-1]["passCandidateDefects"] = 0
    assert any(".preview.sweep[].passCandidateDefects" in e for e in check(path, old, new))



# Third reading. Keep the type-only exception as small as the published change.
def catalogue(shares, **other):
    defaults = {} if shares is None else dict(splitRatios=shares)
    return dict(models=[dict(model="efficientnet_b0", engineAvailable=False, defaults=defaults, **other)])


@pytest.mark.parametrize("value", [1e-13, -1e-13])
def test_nonzero_share(check, value):
    reject(check(P + "/training/catalogue", catalogue([.75, .25, 0]), catalogue([.75, .25, value])))


def test_zero_exception_scope(check):
    path = P + "/training/catalogue"
    old, new = catalogue([.75, .25, 0]), catalogue([.75, .25, 0.])
    assert not check(path, old, new)
    assert not check(path, old, new, step="restore-1")
    for step in ("return", "reinstall"):
        assert check(path, old, new, step=step)
    for other in ([.75, .25, False], [.75, .25, None], [.75, .25], [.75, .25, 0., 0.], [.75, .2500000000001, 0.]):
        assert check(path, old, catalogue(other))
    assert check(path, catalogue([1, 0, 0]), catalogue([1., 0., 0.]))
    assert check(path, catalogue(None, ranges=dict(splitRatios=[0, 1])), catalogue(None, ranges=dict(splitRatios=[0., 1])))
    assert check(P + "/access", old, new)


@pytest.mark.parametrize("change", [dict(initialVerdict="합격"), dict(modelVerdict="OK"), dict(humanVerdict=None)])
def test_changed_notice_fact(change):
    body = dict(decisionId="a", verdict="불합격", initialVerdict="불합격", modelVerdict="NG", humanVerdict="NG")
    saved = queue(texts=[[1, body]], bodies=[[1, life.digest(body)]])
    now = queue(waiting=[], attempts=[tried()])
    assert not delivery(saved, now, [dict(body, delivery="1")])
    reject(delivery(saved, now, [dict(body, delivery="1", **change)]))


def test_other_project_receipt(check, tmp_path, monkeypatch):
    other = queue(address=False, waiting=[])
    saved = queue(address=False, waiting=[], others={"q": other})
    (tmp_path / "before.notices").write_bytes(blob(saved))
    monkeypatch.setattr(life, "notices_in", lambda source: dict(saved, address=True))
    path = "/projects/q/decisions"
    records = dict(items=[dict(decisionId="a", verdict="불합격", reasons=["NG"])])
    (tmp_path / "received").write_bytes(blob(dict(project="q", decisionId="a", verdict="합격", delivery="2")))
    reject(check(path, records, records, step="return"))


def test_stale_receipt_before_removal(tmp_path, monkeypatch):
    # The restored queue reused a number of the earlier installation. Only its unsuccessful
    # attempt followed this backup. There was no new receipt, but the pending row vanished.
    body = dict(decisionId="a", verdict="불합격")
    backup = queue(address=False, texts=[[1, body]], bodies=[[1, life.digest(body)]])
    now = queue(waiting=[], attempts=[tried(status=None)])
    errors = []
    monkeypatch.setattr(life, "root", tmp_path, raising=False)
    monkeypatch.setattr(life, "fail", errors.append)
    (tmp_path / "base").write_text(P)
    (tmp_path / "received").write_bytes(blob(dict(body, delivery="1")))
    (tmp_path / "url").write_text("registered")
    monkeypatch.setenv("MV_DATA", str(tmp_path))
    queues = iter([backup, now])
    monkeypatch.setattr(life, "step", "remove", raising=False)
    monkeypatch.setattr(life, "notices_in", lambda source: next(queues))
    monkeypatch.setattr(life, "routes", lambda: [])
    monkeypatch.setattr(life, "service", lambda: None)
    monkeypatch.setattr(life, "get", lambda path: dict(items=[]))
    monkeypatch.setattr(life, "verify_passes", lambda copies: None)
    assert "a waiting notice is lost" in life.notices_follow(backup, now, [])
    life.keep_notices("retained", tmp_path)
    life.snapshot("retained", True)
    reject(errors)


def test_unattempted_retry(check, tmp_path, monkeypatch):
    saved = queue(waiting=[[1, "drift_alert", 0, None]], attempts=[], retried=[])
    (tmp_path / "before.notices").write_bytes(blob(dict(saved, address=False)))
    monkeypatch.setattr(life, "notices_in", lambda source: saved)
    old = dict(lineKeys=[], retryingAlerts=[])
    answer = dict(old, retryingAlerts=[dict(deliveryId=1, type="drift_alert", attempts=0)])
    reject(check(P + "/operations-status", old, answer))


@pytest.mark.parametrize("split, missed, code", [(None, 0, "usable"), ("test", 2, "misses")])
def test_model_use_bounds(check, monkeypatch, split, missed, code):
    facts = dict(split="test", missed=1, defects=1)
    monkeypatch.setattr(life, "published", {M + "/results": dict(split="test", evaluationFacts=facts)}.get)
    model = dict(id="m", metrics=dict(test=facts))
    use = dict(name="모델", sentence="판정", action="확인", code=code, good=1, goodPassed=1, defects=1,
               missed=missed, review=0, missUnits=1, total=2, noGoodPass=False, rangeOnly=False, noPassLine=False,
               wrongClasses=[], split=split, short=[])
    reject(check(P + "/models", dict(items=[model]), dict(items=[dict(model, modelUse=use)])))


@pytest.mark.parametrize("step", ["compare", "return"])
def test_implicit_class_order(check, step):
    # Both versions walk the labels object when labelOrder is missing.
    old = dict(counts=dict(labels={"불량": 1, "양품": 1}))
    new = dict(counts=dict(labels={"양품": 1, "불량": 1}))
    reject(check(P + "/photos/counts", old, new, step=step))


def test_lost_rejection_on_reread(tmp_path, monkeypatch):
    copies, rows, errors, _ = inspect_copies(tmp_path, monkeypatch, "compare")
    rows[1]["verdict"] = "REVIEW"
    life.verify_passes(copies)
    reject(errors)


def test_boolean_workload(check):
    old, new = sample_pair(.5)
    del old["notShown"]
    new["evaluation"]["toPerson"] = True
    reject(check(M + "/routing-forecast", old, new))


@pytest.mark.parametrize("extra", [dict(fieldAssignment=dict(automaticPass=True)), dict(at="2025-01-01")])
def test_no_proof_of_initial_pass(check, extra):
    from backend.api.v2.operation_trends import initial_verdict

    entry = dict(revision=1, decision="NG", at=extra.get("at", "2026-12-30T03:00:00Z"))
    record = dict(source="run", time="2026-12-30T02:00:00Z", initialVerdict="재검", verdict="불합격",
                  modelVerdict="OK", overrideHistory=[entry], fieldAssignment=extra.get("fieldAssignment"))
    assert initial_verdict(record) == "재검"
    changed = dict(record, firstAnswer=dict(verdict="합격", reasonDetails=[]))
    reject(check(P + "/decisions", dict(items=[record]), dict(items=[changed])))


@pytest.mark.parametrize("shares", [[], [1., 1., 1.]])
def test_new_split_defaults(check, shares):
    reject(check(P + "/training/catalogue", catalogue(None), catalogue(shares)))



@pytest.mark.parametrize("order", ["added", "name"])
def test_catalogue_upgrade_between_photo_requests(server, order):  # noqa: F811
    from backend.tests.test_api_v2 import create, imported, photos

    app, api = server
    project = create(api, "사진 순서 확인")
    imported(api, project, labels=("10", "2", "02"), per_label=3)
    base = f"/api/v2/projects/{project}"
    path = next(Path(app.state.project_dir).glob(f"*-{project}/v2/catalog.sqlite"))

    def read(cursor=None):
        return photos(api, project, limit=4, order=order, **({"cursor": cursor} if cursor else {}))

    def board():
        response = api.get(base + "/photos/counts")
        assert response.status_code == 200
        return response.json()["counts"]["labelOrder"]

    all_rows = photos(api, project, limit=20, order=order)["items"]
    first = read()
    # The published catalogue has no stored order. Reopen it while a page cursor is outstanding.
    db = sqlite3.connect(path)
    try:
        db.execute("DROP TABLE label_order")
        db.commit()
    finally:
        db.close()
    second = read(first["nextCursor"])
    assert board() == ["2", "10", "02"]
    assert read() == first and read(first["nextCursor"]) == second
    last = read(second["nextCursor"])
    assert first["items"] + second["items"] + last["items"] == all_rows
    assert len({row["id"] for row in all_rows}) == len(all_rows) == 9
    assert last["nextCursor"] is None
    imported(api, project, labels=("1", "20"), per_label=2, offset=30)
    assert board() == ["2", "10", "02", "1", "20"]
    reply = api.patch(base + "/labels", params={"label": "1"}, json={"name": "3"})
    assert reply.status_code == 200
    assert board() == ["2", "10", "02", "3", "20"] == board()



def test_notice_created_between_backup_and_removal(check, tmp_path, monkeypatch):
    # customer_life.sh takes the removal backup first. An operating alert joins
    # before the retained snapshot, then vanishes at reinstall without an attempt.
    before = queue(waiting=[], address=False)
    body = dict(type="low_disk_space", project="p")
    live = queue(last=2, waiting=[[2, "low_disk_space", 0, None]], texts=[[2, body]], bodies=[[2, life.digest(body)]])
    after = queue(last=2, waiting=[])
    queues = iter([before, live, after])
    errors = []
    (tmp_path / "url").write_text("registered")
    monkeypatch.setattr(life, "notices_in", lambda source: next(queues))
    monkeypatch.setattr(life, "step", "remove", raising=False)
    monkeypatch.setattr(life, "fail", errors.append)
    monkeypatch.setattr(life, "get", lambda path: dict(items=[]))
    monkeypatch.setattr(life, "service", lambda: None)
    monkeypatch.setattr(life, "routes", lambda: ["/api/v2" + P + "/decision-webhook"])

    def read(url, timeout):
        reply = dict(enabled=True, attempts=[], pendingCount=int(life.step == "remove"))
        return SimpleNamespace(status_code=200, content=blob(reply))

    monkeypatch.setattr(life, "api", SimpleNamespace(origin="", http=SimpleNamespace(get=read)), raising=False)
    life.keep_notices("retained", tmp_path)
    life.snapshot("retained", True)
    assert json.loads((tmp_path / "retained/notices").read_text())["waiting"] == live["waiting"]
    monkeypatch.setattr(life, "step", "reinstall")
    life.snapshot("retained", False)
    reject(errors)



# Fourth reading. A self-consistent table is not evidence of which photos were evaluated.
def clean_card(split):
    from backend.api.v2 import model_use

    return model_use.answer(dict(total=20, good=10, defects=10, missed=0, review=0, rejected=0, reviewGood=0),
                            split=split)


def test_substituted_cohort(check, monkeypatch):
    from backend.api.v2 import model_use

    facts = dict(split="test", defects=10, missed=1)
    result = dict(split="test", evaluationFacts=facts)
    assert model_use.from_evaluation(dict(task="classification"), result, {}, [], False)["missed"] == 1
    monkeypatch.setattr(life, "published", {M + "/results": result}.get)
    model = dict(id="m", metrics=dict(test=facts))
    old = dict(items=[model])
    assert check(P + "/models", old, dict(items=[dict(model, modelUse=clean_card("test"))]))
    reject(check(P + "/models", old, dict(items=[dict(model, modelUse=clean_card("val"))])))


def test_incomplete_cohort(check, monkeypatch):
    from backend.api.v2 import model_use

    result = dict(split="test", countsComplete=False, evaluationFacts={})
    shown = model_use.from_evaluation(dict(task="classification"), result, {}, [], False)
    assert shown["missed"] is None and shown["code"] == "too_few"
    monkeypatch.setattr(life, "published", {M + "/results": result}.get)
    model = dict(id="m", metrics={})
    reject(check(P + "/models", dict(items=[model]), dict(items=[dict(model, modelUse=clean_card("test"))])))


def queued_body(body, **values):
    return queue(waiting=[[1, body.get("type", "decision"), 0, body.get("decisionId")]],
                 texts=[[1, body]], bodies=[[1, life.digest(body)]], **values)


def test_old_number_after_reinstall(check, tmp_path, monkeypatch):
    # The removal snapshot and the reinstall are both on the closed release.
    body = dict(decisionId="a", verdict="합격", humanVerdict=None, modelVerdict="OK", reasons=["OK"])
    saved = queued_body(body, at=1.)
    (tmp_path / "before.notices").write_bytes(blob(dict(saved, address=False)))
    (tmp_path / "before/notices").write_bytes(blob(dict(saved, at=2.)))
    (tmp_path / "received").write_bytes(blob(dict(body, delivery="1", arrivedAt=3.)))
    monkeypatch.setattr(life, "notices_in", lambda _: queue(waiting=[], attempts=[tried()]))
    reject(check(P + "/access", {}, {}, step="reinstall"))


def test_uncounted_summary_member():
    # A corrupted membership cannot make a second pass disappear into a count of one.
    earlier = queued_body(dict(decisionId="a", verdict="합격"))
    body = dict(type="passes_changed", change="c", ended=1, standing=0)
    after = queue(last=2, waiting=[[2, "passes_changed", 0, None]], texts=[[2, body]],
                  bodies=[[2, life.digest(body)]], summaries=[body], covered=[["c", "b", "재검"]])
    assert "a waiting notice is lost" in delivery(earlier, after, [])
    after["covered"].append(["c", "a", "불합격"])
    reject(delivery(earlier, after, []))


def test_existing_number_does_not_replace_a_lost_one():
    body = dict(decisionId="a", verdict="불합격")
    second = [2, "decision", 0, "a"]
    first = queued_body(body, last=2)
    first["waiting"].append(second)
    first["texts"].append([2, body])
    first["bodies"].append([2, life.digest(body)])
    # No superseded attempt, no replacement, no delivery. Number 2 was already waiting.
    after = queue(last=2, waiting=[second], texts=[[2, body]], bodies=[[2, life.digest(body)]])
    reject(delivery(first, after, []))


@pytest.mark.parametrize("key, fact", [
    ("rejectSample", dict(percent=5, receivedAt=1, assignedAt=2)),
    ("sourceDecisionChanged", dict(reason="withdrawn", at=2)),
])
def test_missing_known_fact(key, fact):
    body = dict(decisionId="a", verdict="불합격", **{key: fact})
    sent = dict(body, delivery="1", **{key: None})
    reject(delivery(queued_body(body), queue(waiting=[], attempts=[tried()]), [sent]))


def test_hold_still_says_ok():
    body = dict(decisionId="a", verdict="합격", humanVerdict=None,
                reasons=["OK"], reasonDetails=[dict(code="OK", message="모델이 합격으로 판정했습니다.")])
    sent = dict(body, verdict="재검", delivery="1")
    reject(delivery(queued_body(body), queue(waiting=[], attempts=[tried()]), [sent]))


def test_hidden_field_in_reason():
    from backend.api.v2 import notice_body

    body = dict(decisionId="a", verdict="불합격", reasons=["NG"], reasonDetails=[dict(code="NG", message="불합격")])
    sent = dict(body, reasonDetails=[dict(code="NG", message="불합격", internal=True)])
    assert notice_body.decision(sent) == body
    reject(delivery(queued_body(body), queue(waiting=[], attempts=[tried()]), [dict(sent, delivery="1")]))


def test_gate_forgets_a_miss():
    from backend.api.v2 import field_evidence

    body = dict(type="field_pass_miss", gate=dict(reviewAllNormal=True, independentMisses=1))
    assert field_evidence.notice_now(body)["gate"]["independentMisses"] == 1
    sent = dict(body, gate=dict(reviewAllNormal=True, independentMisses=0), delivery="1")
    attempt = [*tried()[:-1], body["type"]]
    reject(delivery(queued_body(body), queue(waiting=[], attempts=[attempt]), [sent]))


@pytest.mark.parametrize("step", ["compare", "continue"])
def test_reread_keeps_old_pass_reason(tmp_path, monkeypatch, step):
    copies, rows, errors, _ = inspect_copies(tmp_path, monkeypatch, step)
    old = life.published(R + "/photos")["items"][0]
    old.update(reasonCode="OK", reasonMessage="모델이 합격으로 판정했습니다.")
    rows[0].update(recordedVerdict="OK", handoutStop=life.STOP,
                   reasonCode=old["reasonCode"], reasonMessage=old["reasonMessage"])
    life.verify_passes(copies)
    reject(errors)


@pytest.mark.parametrize("form", ["refusal", "mixed", "save"])
def test_open_sentence_outside_plain_success(check, monkeypatch, form):
    words = life.OPENED[1]
    if form == "refusal":
        body = dict(code="invalid_request", message=words)
        reject(check(P + "/review/label-check", body, body, status=422, previous=422))
    elif form == "mixed":
        body = blob(dict(message=words)).replace(json.dumps(words[0])[1:-1].encode(), words[0].encode())
        assert json.loads(body)["message"] == words
        reject(check(P + "/access", dict(message=words), body))
    else:
        # Save the removal snapshot of the new version. Only this step is under test.
        assert not check(P + "/access", {}, {})
        errors = []
        monkeypatch.setattr(life, "fail", errors.append)
        monkeypatch.setattr(life, "routes", lambda: ["/api/v2" + P + "/access"])
        monkeypatch.setattr(life, "step", "remove")
        monkeypatch.setattr(life, "notices_in", lambda _: None)
        monkeypatch.setattr(life.api.http, "get", lambda *a, **kw: SimpleNamespace(status_code=200, content=blob(dict(message=words))))
        life.snapshot("retained", True)
        reject(errors)


def test_open_sentence_in_report(check, monkeypatch):
    from backend import release_gate
    from backend.api.v2 import field_evidence, report_cover

    closed = report_cover.held_reason(field_evidence.REENTRY_REASON, None)
    with monkeypatch.context() as opened:
        opened.setattr(release_gate, "AUTOMATIC_PASS", True)
        words = report_cover.held_reason(field_evidence.REENTRY_REASON, None)
    assert words and closed != words
    html = f"<html><body>{words}</body></html>".encode()
    reject(check(P + "/report-jobs/r/html", html, html))


def test_open_fragment_before_training(monkeypatch):
    import ast
    from backend import release_gate
    from backend.api.v2 import pass_line, training_options
    from backend.tests.test_split_record_2026_12_22 import project_state

    monkeypatch.setattr(training_options, "frozen_available", lambda: True)
    state = project_state("classification", 3, 3, labels=["good", "defect"], normal_label="good", explicit_roles=True)
    for gate in (False, True):
        monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", gate)
        words = pass_line.before_training(state, "efficientnet_b0")
        assert (life.OPENED[3] in words) is gate
    # The other fragment in the same literal would satisfy the source scan by itself.
    suite = Path(__file__).with_name("test_life_sentences_2026_12_30.py")
    tree = ast.parse(suite.read_text(encoding="utf-8"))
    reject(any(isinstance(call, ast.Call) and getattr(call.func, "attr", "") in ("before_training", "before_default")
               for call in ast.walk(tree)))


def test_receipt_before_live_queue_read(tmp_path, monkeypatch):
    # The first POST is received but its acknowledgement is lost. The row still waits
    # when this project's ledger is read. No new receipt follows the live boundary.
    (tmp_path / "base").write_text(P)
    ledger = tmp_path / "projects/demo-p/v2" / life.LEDGER
    ledger.parent.mkdir(parents=True)
    ledger.touch()
    received, errors = [], []
    body = dict(decisionId="a", verdict="불합격")
    clock = [1.]

    def read(_):
        received.append(dict(body, delivery="1", arrivedAt=2.))
        clock[0] = 3.
        return dict(queued_body(body), waiting=[[1, "decision", 1, "a"]], attempts=[tried(status=None)])

    monkeypatch.setattr(life, "root", tmp_path, raising=False)
    monkeypatch.setattr(life, "fail", errors.append)
    monkeypatch.setattr(life, "time", SimpleNamespace(time=lambda: clock[0]))
    monkeypatch.setattr(life, "queue_of", read)
    earlier = life.notices_in(tmp_path)
    later = dict(earlier, waiting=[], texts=[], bodies=[], at=4.)
    assert "a waiting notice is lost" in life.notices_follow(earlier, later, [])
    life.kept_whole(earlier, later, received)
    reject(errors)


def test_catalogue_addition_cannot_delete_a_recipe(check):
    reject(check("/server/pretrained", dict(items=[dict(model="frozen_resnet18")]), dict(items=[])))


@pytest.mark.parametrize("change", [dict(modelDisplayName="수정한 이름"), dict(regions=[dict(label="균열")])])
def test_unmasked_list_facts(tmp_path, monkeypatch, change):
    from backend.api.v2 import decision_records, display_names, notice_body

    (tmp_path / "before").mkdir()
    (tmp_path / "before/urls").write_text("[]")
    monkeypatch.setattr(life, "root", tmp_path, raising=False)
    row = dict(decisionId="a", verdict="불합격", humanVerdict="NG", modelDisplayName="직접 붙인 이름",
               fieldAssignment=dict(stream="audit", sampled=True, wouldPass=True), regions=[])
    assert not decision_records.undecided_sample(row)
    assert display_names.saved_model_name(row["modelDisplayName"], "2026-12-30T01:00:00Z", "UTC") == row["modelDisplayName"]
    monkeypatch.setattr(life, "published", lambda path: dict(items=[row]))
    sent = notice_body.decision(row)
    assert not life.against_the_record("p", [sent])
    reject(life.against_the_record("p", [dict(sent, **change)]))


# Fifth reading. The receipt clock belongs to the listener, not the outgoing record.
def life_history(revision, decision):
    return dict(revision=revision, event="decision" if decision else "undo",
                decision=decision, at=f"2026-12-30T01:00:0{revision}Z")


def life_record(*history):
    last = history[-1]["decision"] if history else None
    return dict(decisionId="r-1", name="a.png", source="run", rowId=1, project="p",
                modelVerdict="REVIEW", initialVerdict="재검", humanVerdict=last,
                verdict={"OK": "합격", "NG": "불합격", None: "재검"}[last], overrideHistory=list(history))


def life_receipt(record, second, revision):
    stamp = datetime.fromisoformat("2026-12-30T01:00:00+00:00").timestamp()
    return dict(record, delivery=str(revision + 5), arrivedAt=stamp + second, noticeRevision=revision)


@pytest.fixture
def life_journal(tmp_path, monkeypatch):
    import os

    errors, events, records = [], [], []
    (tmp_path / "before").mkdir()
    (tmp_path / "before/urls").write_text("[]")
    (tmp_path / "base").write_text(P)
    (tmp_path / "url").write_text("registered")
    (tmp_path / "copy").write_bytes(blob([R, "copy"]))
    (tmp_path / "rejected").write_bytes(blob([P + "/inspections/new", 1, "a.png"]))
    stamp = life_receipt({}, 10, 1)["arrivedAt"]
    os.utime(tmp_path / "rejected", (stamp, stamp))
    monkeypatch.setattr(life, "root", tmp_path, raising=False)
    monkeypatch.setattr(life, "step", "continue", raising=False)
    monkeypatch.setattr(life, "fail", errors.append)
    monkeypatch.setattr(life, "notices", lambda: events)
    monkeypatch.setattr(life, "published", lambda path: dict(items=records))
    monkeypatch.setattr(life, "time", SimpleNamespace(sleep=lambda _: None))
    return records, events, errors


@pytest.mark.parametrize("second", [0, 4])
def test_pass_outside_approval_interval(life_journal, second):
    records, events, _ = life_journal
    ok, undo = life_history(1, "OK"), life_history(2, None)
    records.append(life_record(ok, undo))
    assert not life.against_the_record("p", [life_receipt(life_record(ok), 1.5, 1)])
    events.append(life_receipt(life_record(ok), second, 1))
    reject(life.against_the_record("p", events))


def test_pass_for_the_new_rejected_photo(life_journal):
    records, events, _ = life_journal
    records.append(life_record(life_history(1, "OK")))
    # The journey itself rejected new-1 at second 10. The backup predates this inspection.
    event = dict(life_record(life_history(1, "OK")), decisionId="new-1", runId="new")
    events.append(life_receipt(event, 12, 1))
    reject(life.against_the_record("p", events))


def continued_story(journal, corrected_at=12):
    records, events, errors = journal
    ok = life_history(1, "OK")
    records.append(life_record(ok))
    correction = dict(life_history(2, None), at="2026-12-30T01:00:10Z")
    events.extend([life_receipt(life_record(), 0, 0), life_receipt(records[0], 2, 1),
                   life_receipt(dict(life_record(ok, correction), reasons=["changed_evidence", "conflicting_decisions"]),
                                corrected_at, 2)])
    return events, errors


def test_pass_interval_control(life_journal):
    events, errors = continued_story(life_journal)
    life.taken_back_told(P)
    assert not errors and not life.against_the_record("p", events)


def test_correction_before_rejection(life_journal):
    events, errors = continued_story(life_journal, corrected_at=3)
    # No event after the rejection. Even the claimed correction time is in the future at receipt.
    life.taken_back_told(P)
    reject(errors or life.against_the_record("p", events))


def test_pass_repeated_after_correction(life_journal, monkeypatch):
    events, errors = continued_story(life_journal)
    life.taken_back_told(P)
    assert not errors
    events.append(life_receipt(life_journal[0][0], 13, 3))
    monkeypatch.setattr(life, "step", "return")
    reject(life.against_the_record("p", events))


def test_published_actor_in_a_prefix(life_journal):
    records, events, _ = life_journal
    ok = dict(life_history(1, "OK"), actor="one")
    records.append(life_record(ok, life_history(2, None)))
    events.append(life_receipt(life_record(dict(ok, actor="two")), 1.5, 1))
    reject(life.against_the_record("p", events))


def test_unproved_old_sender(monkeypatch):
    monkeypatch.setattr(life, "step", "compare", raising=False)
    body = dict(decisionId="a", verdict="합격", humanVerdict=None, modelVerdict="OK")
    earlier = queued_body(body)
    now = queue(waiting=[], attempts=[tried()], opened=None)
    receipt = dict(body, delivery="1", arrivedAt=life_receipt({}, 1, 1)["arrivedAt"])
    assert life.receipts_match(earlier, dict(now, opened="2026-12-30T00:30:00+00:00"), [receipt], 0)
    reject(delivery(earlier, now, [receipt]))


@pytest.mark.parametrize("extra", [dict(policy=dict(threshold=.7, internal="old")),
                                  dict(overrideHistory=[dict(life_history(1, "OK"), actor="one")])])
def test_continued_receipt_with_old_inner_fields(check, tmp_path, monkeypatch, extra):
    # Only return and restore will inspect the listener output produced during continue.
    record = dict(life_record(life_history(1, "OK")), **extra)
    idle = queue(waiting=[], address=False, at=life_receipt({}, 2, 1)["arrivedAt"])
    (tmp_path / "before.notices").write_bytes(blob(idle))
    (tmp_path / "compare").mkdir()
    (tmp_path / "compare/events").write_text("[]")
    (tmp_path / "received").write_bytes(blob(life_receipt(record, 8, 1)))
    monkeypatch.setattr(life, "notices_in", lambda _: dict(idle, address=True))
    assert life.named_body(record) != record
    answer = dict(items=[record])
    reject(check(P + "/decisions", answer, answer, step="return"))


def test_split_name_without_counts(check, monkeypatch):
    from backend.api.v2 import model_use

    result = dict(split="test", evaluationFacts={})
    actual = model_use.from_evaluation(dict(task="classification"), result, {}, [], False)
    assert actual["missed"] is None and actual["code"] == "too_few"
    monkeypatch.setattr(life, "published", {M + "/results": result}.get)
    model = dict(id="m", metrics={})
    reject(check(P + "/models", dict(items=[model]), dict(items=[dict(model, modelUse=clean_card("test"))])))


@pytest.mark.parametrize("key", ["basis", "estimatedSeconds"])
def test_only_half_the_estimate_disappears(check, key):
    old = dict(basis=dict(samples=[dict(seconds=12)]), estimatedSeconds=12)
    path = P + "/training/estimate"
    assert not check(path, old, dict(basis=None, estimatedSeconds=None))
    reject(check(path, old, dict(old, **{key: None})))


def test_restore_invents_backup_time(check):
    path = "/server/disk-usage"
    old = dict(backup=dict(finishedAt="2026-12-29T01:00:00Z"))
    assert not check(path, old, old)
    assert not check(path, old, dict(backup=dict(finishedAt=None)), step="restore-1")
    reject(check(path, old, dict(backup=dict(finishedAt="not a time")), step="restore-1"))


def test_new_recipe_with_no_registration_facts(check):
    recipe = next(iter(life.product("server_setup").registry.RECIPES))
    reject(check("/server/pretrained", dict(items=[]), dict(items=[dict(recipe=recipe, invented=True)])))


def test_summary_already_waited_before_the_new_pass():
    summary = dict(type="passes_changed", change="c", ended=1, standing=0)
    before = queued_body(summary, last=2, summaries=[summary], covered=[["c", "a", "재검"]])
    after = json.loads(json.dumps(before))
    body = dict(decisionId="a", verdict="합격", humanVerdict="OK")
    before["waiting"].append([2, "decision", 0, "a"])
    before["texts"].append([2, body])
    before["bodies"].append([2, life.digest(body)])
    reject(delivery(before, after, []))


def test_open_gate_from_known_closed_sender(monkeypatch):
    monkeypatch.setattr(life, "step", "compare", raising=False)
    body = dict(type="field_gate_opened", gate=dict(reviewAllNormal=False, verified=True), message="이전 기준")
    waited = queued_body(body)
    assert life.as_it_leaves(body)["gate"]["reviewAllNormal"] is True
    after = queue(waiting=[], attempts=[[*tried()[:-1], body["type"]]], opened="2026-12-30T00:30:00+00:00")
    receipt = dict(body, delivery="1", arrivedAt=life_receipt({}, 1, 1)["arrivedAt"])
    assert life.by_this_release(receipt, after)
    reject(delivery(waited, after, [receipt]))


def test_no_initial_receipt_before_the_pass(life_journal):
    events, errors = continued_story(life_journal)
    del events[0]
    life.taken_back_told(P)
    reject(errors or life.against_the_record("p", events))


@pytest.mark.parametrize("change", ["alert", "wrong history"])
def test_no_decision_correction(life_journal, change):
    events, errors = continued_story(life_journal)
    if change == "alert":
        # An alert referencing a decision is not a decision that replaces its pass.
        events[-1]["type"] = "field_pass_miss"
    else:
        # Only the conflict code survived. The history still records a person's pass.
        events[-1]["overrideHistory"][-1].update(decision="OK", event="decision")
        events[-1]["reasons"] = ["conflicting_decisions"]
    life.taken_back_told(P)
    reject(errors or life.against_the_record("p", events))


# Sixth reading. The receiver and the marks below describe two one-photo inspections.
@pytest.fixture
def sixth(life_journal, tmp_path, monkeypatch):
    records, events, errors = life_journal
    continued_story(life_journal)
    correction = events.pop()
    for event in events:
        event.pop("noticeRevision")  # published
    policy = dict(reviewThreshold=.8, defectThreshold=.6)
    records[0]["overrideHistory"][0].update(actor="one", pid=1)
    for body in [*events, records[0], correction]:
        body.update(policy=policy)
    initial = dict(life_record(), decisionId="new-1", runId="new", policy=policy)
    refused = dict(initial, verdict="불합격", humanVerdict="NG",
                   overrideHistory=[dict(life_history(1, "NG"), at="2026-12-30T01:00:10Z", actor="one")])
    events.extend([life_receipt(life.named_body(initial), 8, 3),
                   life_receipt(life.named_body(refused), 11, 4), correction])
    listed = [{k: v for k, v in correction.items() if k not in (*life.LISTENER, "noticeRevision")}, refused]
    events[-1] = life.named_body(correction) | {k: correction[k] for k in ("delivery", "arrivedAt")}
    for place, event in enumerate(events):
        event.update(place=place, delivery=str(place + 1))
    stamp = life_receipt({}, 0, 1)["arrivedAt"]

    def act(kind, start, stop, place, **facts):
        with (tmp_path / "acts").open("a") as stream:
            for phase, second in (("start", start), ("end", stop)):
                print(json.dumps(dict(act=kind, at=stamp + second, phase=phase, place=place, **facts)), file=stream)

    act("serving", -2, -1, 0, release=life.PUBLISHED)
    act("decide", .9, 1.1, 1, decision="r-1", verdict="OK")
    act("serving", 4, 5, 2, release=life.RELEASED)
    act("decide", 9.9, 10.1, 3, decision="new-1", verdict="NG")
    log = queue(last=5, waiting=[], attempts=[
        [i, datetime.fromtimestamp(event["arrivedAt"]).isoformat(), 1, 204, None, "decision"]
        for i, event in reversed(list(enumerate(events, 1)))])
    monkeypatch.setenv("MV_DATA", str(tmp_path))
    monkeypatch.setattr(life, "notices_in", lambda source: log)
    monkeypatch.setattr(life, "get", lambda path: dict(items=listed if path.endswith("/decisions") else [dict(id=1)]))

    def compare():
        errors.clear()
        life.taken_back_told(P)
        life.reconcile(P)
        return [*errors, *life.the_order_holds(events, False), *life.last_word(events)]

    def later(after_hook=None):
        # Run the actual queue and receiver checks on return, both restores, removal and reinstall.
        # Only two decisions. All GET comparisons and copy checks are outside this example.
        errors.clear()
        before = tmp_path / "before"
        original = queue(last=2, waiting=[], attempts=log["attempts"][-2:], at=stamp + 3)
        for name, value in dict(sorted={}, events=events[:2], notices=original, copies={}, arrived=2).items():
            (before / name).write_bytes(blob(value))
        (tmp_path / "before.notices").write_bytes(blob(dict(original, address=False)))
        monkeypatch.setattr(life, "get", lambda path: dict(items=[]))
        monkeypatch.setattr(life, "routes", list)
        monkeypatch.setattr(life, "service", lambda: None)
        monkeypatch.setattr(life, "verify_passes", lambda copies: None)
        monkeypatch.setattr(life, "notices_in", lambda source: dict(original, address=not life.step.startswith("restore")))
        act("serving", 14, 15, len(events), release=life.PUBLISHED)
        for stage in ("return", "restore-1", "restore-2", "remove", "reinstall"):
            monkeypatch.setattr(life, "step", stage)
            if stage == "restore-1":
                act("serving", 16, 17, len(events), release=life.RELEASED)
                act("serving", 18, 19, len(events), release=life.NOBODY)
            if stage == "remove":
                act("serving", 20, 21, len(events), release=life.RELEASED)
                if after_hook:
                    after_hook(original)
                (tmp_path / "retained.notices").write_bytes(blob(dict(original, address=False, at=stamp + 24)))
            life.snapshot("retained" if stage in ("remove", "reinstall") else "before", stage == "remove")
        return errors

    assert not compare()
    return SimpleNamespace(compare=compare, later=later, events=events, listed=listed, log=log, initial=initial)


def test_continued_notices_across_the_return(sixth):
    assert not sixth.later()


def test_new_review_lost_without_supersession(sixth):
    # Delivery 3 has a successful attempt, no receipt, and no supersession.
    sixth.events.pop(2)
    for n, event in enumerate(sixth.events):
        event["place"] = n
    marks = [json.loads(line) for line in (life.root / "acts").read_text().splitlines()]
    (life.root / "acts").write_text("".join(json.dumps(dict(m, place=min(m["place"], 2))) + "\n" for m in marks))
    reject(sixth.compare() or sixth.later())


def test_new_rejection_missing_in_both_list_and_listener(sixth):
    # The marked NG succeeded. The list and the last receipt are both still the initial review.
    sixth.listed[1] = sixth.initial
    sixth.events.pop(3)
    sixth.events[-1]["place"] = 3
    sixth.log["attempts"].pop(1)
    reject(sixth.compare() or sixth.later())


def test_correction_reuses_a_delivery_already_consumed(sixth):
    # These two bodies arrived after the compare snapshot, before the return.
    sixth.events[-1]["delivery"] = sixth.events[-2]["delivery"]
    reject(sixth.compare() or sixth.later())


STAGES = ("compare", "continue", "return", "restore-1", "restore-2", "reinstall")


@pytest.mark.parametrize("stage", STAGES)
@pytest.mark.parametrize("field", ["policy", "overrideHistory"])
def test_sender_projection_by_stage(sixth, monkeypatch, stage, field):
    monkeypatch.setattr(life, "step", stage)
    event = sixth.events[3]
    assert life.sender(event) == life.RELEASED
    assert not life.against_the_record("p", [event])
    changed = dict(event, **{field: sixth.listed[1][field]})  # includes defectThreshold or actor
    assert any(field in error for error in life.against_the_record("p", [changed]))
    altered = dict(event, **{field: dict(reviewThreshold=.1) if field == "policy"
                             else [dict(event[field][0], revision=8)]})
    assert any(field in error for error in life.against_the_record("p", [altered]))
    # A receipt from the published server still has its complete history at reinstall.
    old = sixth.events[1]
    assert life.sender(old) == life.PUBLISHED
    assert old[field] != life.named_body(old)[field]
    assert not life.against_the_record("p", [old])
    forged = dict(old, **{field: dict(old[field], defectThreshold=.2) if field == "policy"
                          else [dict(old[field][0], actor="two")]})
    assert any(field in error for error in life.against_the_record("p", [forged]))


@pytest.mark.parametrize("field", ["policy", "verdict"])
def test_missing_whole_notice_field(sixth, field):
    # Initial review of the newly inspected photo, followed by the recorded reject.
    del sixth.events[2][field]
    reject(sixth.compare() or sixth.later())


@pytest.fixture
def due_status(check, tmp_path, monkeypatch):
    status = P + "/operations-status"
    old = dict(lineKeys=[])
    row = dict(life_record(), id=1, needsReview=True, decision=None)
    (tmp_path / "copy").write_bytes(blob([R, "copy"]))
    monkeypatch.setattr(life, "published", {P + "/decisions": dict(items=[row]), R + "/photos": dict(items=[row])}.get)

    def read(due, **fields):
        monkeypatch.setattr(life, "notices", lambda: [dict(row, verdict="합격", delivery="1")] if due else [])
        file = tmp_path / "line/out/copy/합격/1-a.png"
        file.parent.mkdir(parents=True, exist_ok=True)
        if due:
            file.write_bytes(b"x")
        else:
            file.unlink(missing_ok=True)
        monkeypatch.setattr(life, "expected_copies", lambda: {"copy/합격/1-a.png": hashlib.sha256(b"x").hexdigest()} if due else {})
        return check(status, old, dict(old, **fields))
    return read


@pytest.mark.parametrize("field", ["correctionWarning", "passCopyWarning"])
@pytest.mark.parametrize("due", [True, False])
def test_due_and_spurious_status_warnings(due_status, field, due):
    right = {k: life.warning(k) if due else None for k in life.WARNINGS}
    assert not due_status(due, **right)
    right[field] = None if due else life.warning(field)
    assert any(field in error for error in due_status(due, **right))


@pytest.mark.parametrize("field", ["correctionWarning", "passCopyWarning"])
def test_due_status_warning_key_lost(due_status, field):
    reject(due_status(True, **{k: life.warning(k) for k in life.WARNINGS if k != field}))


def test_defect_count_replaces_measured_cohort(check, monkeypatch):
    # One real defect in the test set, ten in a conflicting summary. No new exposure was measured.
    photos = [dict(split="test", label="양품")] * 10 + [dict(split="test", label="불량")]
    saved = {M + "/results": dict(split="test", evaluationFacts=dict(defects=10, missed=0)),
             P + "/photos": dict(items=photos), M + "/evaluation-charts": dict(preview=dict(normalLabels=["양품"]))}
    monkeypatch.setattr(life, "published", saved.get)
    model = dict(id="m", metrics={})
    assert life.cohort("p", "test", ["양품"])["defects"] == 1
    assert clean_card("test")["code"] == "usable"
    reject(check(P + "/models", dict(items=[model]), dict(items=[dict(model, modelUse=clean_card("test"))])))


@pytest.mark.parametrize("revision", [None, 2, 3])
def test_reject_loses_to_earlier_review(sixth, revision):
    # The documented receiver keeps the highest revision. Initial review has 3.
    if revision is None:
        del sixth.events[3]["noticeRevision"]
    else:
        sixth.events[3]["noticeRevision"] = revision
    reject(sixth.compare() or sixth.later())


def test_receipt_inside_request_but_before_decision(sixth):
    # The listener records receipt a second before the approval on the same clock.
    marks = [json.loads(line) for line in (life.root / "acts").read_text().splitlines()]
    before = sixth.events[0]["arrivedAt"]
    for mark in marks:
        if mark.get("decision") == "r-1":
            mark.update(at=before + (.1 if mark["phase"] == "start" else 3.5),
                        place=1 if mark["phase"] == "start" else 2)
    (life.root / "acts").write_text("".join(json.dumps(m) + "\n" for m in marks))
    life.published(P + "/decisions")["items"][0]["overrideHistory"][0]["at"] = "2026-12-30T01:00:03Z"
    sixth.listed[0]["overrideHistory"][0]["at"] = "2026-12-30T01:00:03Z"
    sixth.events[-1]["overrideHistory"][0]["at"] = "2026-12-30T01:00:03Z"
    assert sixth.events[1]["overrideHistory"][0]["at"] == "2026-12-30T01:00:03Z"
    assert sixth.events[1]["arrivedAt"] == before + 2
    assert not list(life.every_state_told(queue(waiting=[]), sixth.events))
    reject(sixth.compare() or sixth.later())


def test_unrelated_alert_hides_missing_published_state(sixth, monkeypatch):
    # A second published photo is missing its review, with neither attempt nor pending decision for it.
    ng = dict(life_history(1, "NG"), at="2026-12-30T01:00:03Z")
    lost = dict(life_record(ng), decisionId="r-2", rowId=2, name="b.png")
    with (life.root / "acts").open("a") as stream:
        for phase in ("start", "end"):
            print(json.dumps(dict(act="decide", at=sixth.events[0]["arrivedAt"] + 3, place=2, phase=phase,
                                  decision="r-2", verdict="NG")), file=stream)
    life.published(P + "/decisions")["items"].append(lost)
    alert = dict(type="drift_alert", project="p")
    saved = queue(last=4, waiting=[[4, "drift_alert", 0, None]], address=False,
                  texts=[[4, alert]], bodies=[[4, life.digest(alert)]],
                  attempts=[[3, tried(3)[1], 1, 204, None, "decision"], *sixth.log["attempts"][-2:]])
    monkeypatch.setattr(life, "step", "compare")
    old = [*sixth.events[:2], dict(lost, delivery="3", place=2, arrivedAt=sixth.events[1]["arrivedAt"] + 1)]
    assert list(life.every_state_told(dict(saved, waiting=[]), old))
    assert not list(life.the_order_holds(old, False))
    live = dict(saved, address=True)
    reject([*life.every_state_told(saved, old), *life.against_the_record("p", old, live),
            *life.notices_follow(saved, live, []), *life.receipts_match(saved, live, old, len(old))])


def test_after_registration_replays_discarded_inspection(sixth):
    # After the test delivery, before the removal backup. The restored database never had new-1.
    def stale(log):
        sixth.events.append(dict(type="test", project="p", delivery="99", place=len(sixth.events),
                                 arrivedAt=life_receipt({}, 22, 1)["arrivedAt"]))
        log["attempts"].insert(0, [99, "2026-12-30T01:00:22", 1, 204, None, "test"])
        event = dict(life_receipt(life.named_body(sixth.initial), 23, 99), delivery="100", place=len(sixth.events))
        sixth.events.append(event)
        log.update(last=100)
        log["attempts"].insert(0, [100, "2026-12-30T01:00:23", 1, 204, None, "decision"])
        assert life.sender(event) == life.RELEASED
        assert event["verdict"] != sixth.listed[1]["verdict"]

    reject(sixth.later(stale))


# Seventh reading. Keep the independent answers that reconcile reads, including the run and its photos.
@pytest.mark.parametrize("fault", [None, pytest.param("weak"), pytest.param("pass")])
def test_continued_run_and_its_ledger(sixth, monkeypatch, fault):
    run = P + "/inspections/new"
    # The other photo was never decided by a person. The ledger and receiver both say review.
    second = dict(sixth.initial, decisionId="new-2", rowId=2, name="b.png")
    sixth.listed.append(second)
    sixth.events.append(dict(life_receipt(life.named_body(second), 13, 6), place=5, delivery="6"))
    sixth.log["last"] = 6
    sixth.log["attempts"].insert(0, [6, "2026-12-30T01:00:13Z", 1, 204, None, "decision"])
    photos = [dict(id=1, name="a.png", decision="NG", verdict="REVIEW", decisionRevision=1, needsReview=False),
              dict(id=2, name="b.png", decision=None, verdict="NG" if fault == "weak" else "REVIEW",
                   decisionRevision=0, needsReview=fault != "weak")]
    counts = {"weak": dict(NG=2), "pass": dict(NG=1, OK=1), None: dict(NG=1, REVIEW=1)}[fault]
    answers = {P + "/decisions": dict(items=sixth.listed), run + "/photos": dict(items=photos),
               run: dict(id="new", total=2, processed=2, counts=counts, reviewCount=counts.get("REVIEW", 0))}
    read = []

    def get(path):
        read.append(path)
        return answers.get(path, dict(items=[]))

    monkeypatch.setattr(life, "get", get)
    errors = sixth.compare()
    assert run in read and run + "/photos" in read
    if fault is None:
        assert not errors
    else:
        reject(errors or sixth.later())


def compare_use(check, monkeypatch, result, chart, metrics, card, photos=()):
    saved = {M + "/results": result, M + "/evaluation-charts": dict(preview=chart),
             P + "/photos": dict(items=photos)}
    monkeypatch.setattr(life, "published", saved.get)
    model = dict(id="m", metrics={result["split"]: metrics})
    assert card["code"] == "usable" and card["split"] == result["split"]
    return check(P + "/models", dict(items=[model]), dict(items=[dict(model, modelUse=card)]))


@pytest.mark.parametrize("fault", [None, pytest.param("total"), pytest.param("overcalls")])
def test_one_test_evaluation_in_the_model_list(check, monkeypatch, fault):
    # Same model, same split and threshold. One good photo called defective with full confidence is a rejection.
    wrong = int(fault == "overcalls")
    facts = dict(split="test", total=20, defects=10, missed=0, overcalls=wrong)
    matrix = dict(labels=["불량", "양품"], cells=[[10, 0], [wrong, 10 - wrong]])
    result = dict(split="test", total=20, evaluationFacts=facts, confusion=matrix,
                  mistakes=[dict(truth="양품", prediction="불량", confidence=1.)] * wrong)
    metrics = dict(total=21 if fault == "total" else 20, missed=0, wrong=wrong)
    card = clean_card("test")
    assert card["total"] == 20 and card["cells"]["goodRejected"] == 0
    errors = compare_use(check, monkeypatch, result, dict(normalLabels=["양품"]), metrics, card)
    if fault is None:
        assert not errors
    else:
        reject(errors)


@pytest.mark.parametrize("fault", [None, "extra", pytest.param("chart")])
def test_validation_recount_against_the_same_split(check, monkeypatch, fault):
    from backend.api.v2 import verdict

    labels = ["양품", "불량"] * 10
    chart = dict(normalLabels=["양품"], currentDefectThreshold=.6, photos=[
        dict(defective=name == "불량", predicted=name, score=.9) for name in labels])
    counts = verdict.validation_counts([(name, name, .9) for name in labels], ["양품"], .6, .6)
    policy = dict(reason=None, effectiveThreshold=.6, counts=counts)
    # All sources except the validation chart and its policy agree about the class of the last good photo.
    defects = 11 if fault == "chart" else 10
    result = dict(split="val", total=20, validationPolicy=policy,
                  confusion=dict(labels=["불량", "양품"], cells=[[defects, 0], [0, 20 - defects]]),
                  evaluationFacts=dict(split="val", total=20, defects=defects, missed=0))
    photos = [dict(split="val", label=name) for name in ["불량"] * defects + ["양품"] * (20 - defects)]
    if fault == "extra":
        photos.append(dict(split="val", label="불량"))
    errors = compare_use(check, monkeypatch, result, chart, dict(total=20, missed=0), clean_card("val"), photos)
    if fault:
        reject(errors)
    else:
        assert not errors


@gap("K98")
def test_reject_before_its_request(sixth):
    # The stored second is inside decisions_kept's tolerance. The listener had the NG before the request started.
    marks = [json.loads(line) for line in (life.root / "acts").read_text().splitlines()]
    for mark in marks:
        if mark.get("decision") == "new-1":
            mark.update(place=4, at=sixth.events[0]["arrivedAt"] + (10.4 if mark["phase"] == "start" else 10.5))
    (life.root / "acts").write_text("".join(json.dumps(mark) + "\n" for mark in marks))
    sixth.events[3]["arrivedAt"] = sixth.events[0]["arrivedAt"] + 10.2
    sixth.log["attempts"][1][1] = "2026-12-30T01:00:10.2Z"
    assert life.earlier(sixth.events[3], life.acts("decide")[-1][1])
    reject(sixth.compare() or sixth.later())


@gap("K99")
def test_withdrawal_uses_smaller_unused_number(sixth):
    # Unique, but lower than the pass. The guide's receiver still takes the withdrawal.
    for event, number in zip(sixth.events, (1, 3, 4, 5, 2)):
        event["delivery"] = str(number)
        sixth.log["attempts"][-1 - event["place"]][0] = number
    reject(sixth.compare() or sixth.later())


@gap("K100")
def test_success_before_first_receipt(sixth):
    # Scope: only the delivery-number accounting in every_state_told. receipts_match can see this at compare.
    for event in sixth.events:
        event["delivery"] = str(int(event["delivery"]) + 1)
    for attempt in sixth.log["attempts"]:
        attempt[0] += 1
    sixth.log["attempts"].append([1, "2026-12-30T00:59:59Z", 1, 204, None, "decision"])
    sixth.log["last"] = 6
    assert life.receipts_match(queue(last=0, waiting=[]), sixth.log, sixth.events, 0)
    reject(list(life.every_state_told(sixth.log, sixth.events, sixth.listed)))


@pytest.mark.parametrize("late", [False, pytest.param(True)])
def test_last_batch_receipt_between_two_reads(life_journal, monkeypatch, late):
    last_batch(life_journal, monkeypatch, late)


def last_batch(life_journal, monkeypatch, late=False, restored=None):
    # The listener keeps running while reconcile reads status and photos after it has sampled receipts.
    records, events, errors = life_journal
    (life.root / "line").mkdir()
    stamp = life_receipt({}, 0, 0)["arrivedAt"]
    clock = [stamp]
    monkeypatch.setattr(life.time, "time", lambda: clock[0], raising=False)
    monkeypatch.setattr(life, "step", "inspect-last")
    monkeypatch.setenv("MV_DATA", str(life.root))
    monkeypatch.setattr(life, "notices", lambda: list(events))
    for release in (life.PUBLISHED, life.RELEASED, life.NOBODY, life.RELEASED):
        with life.acting("serving", release=release):
            clock[0] += 1
        if restored and release == life.PUBLISHED:
            records.append(dict(life_record(), runId="r"))
            events.append(dict(records[0], place=0, arrivedAt=clock[0], delivery="1"))
            clock[0] += 1
    initial = [dict(life_record(), decisionId=f"z-{n}", runId="z", rowId=n, name=f"last-{n - 1}.png",
                    reasons=["low_confidence"]) for n in (1, 2)]
    rows, attempts = list(initial), []

    def tell(row, number, answered=True):
        events.append(dict(life.named_body(row), place=len(events), delivery=str(number), answered=answered,
                           noticeRevision=number, arrivedAt=clock[0]))
        attempts.insert(0, [number, datetime.fromtimestamp(clock[0], timezone.utc).isoformat(),
                            1 + sum(one[0] == number for one in attempts), 204 if answered else None,
                            None if answered else "timeout", "decision"])
        clock[0] += 1

    def v2(method, path, json=None):
        if path.endswith("/folder"):
            tell(rows[0], 101)
            tell(rows[1], 102)
            return dict(id="z")
        if path.endswith("/decision"):
            n = int(path.split("/")[-2])
            decision = json["decision"]
            history = dict(life_history(1, decision), at=datetime.fromtimestamp(clock[0], timezone.utc).isoformat())
            rows[n - 1] = dict(initial[n - 1], overrideHistory=[history], humanVerdict=decision,
                             verdict="합격" if n == 1 else "불합격", reasons=["operator_decision"])
            if n == 2:
                (life.root / "silent").unlink()
                tell(rows[1], 104, False)
            tell(rows[n - 1], 102 + n)
            return dict(decision=decision)
        return {}

    def get(path):
        if path.endswith("/models"):
            return dict(activeModelId="m")
        if path.endswith("/photos"):
            return dict(items=[dict(id=n, decisionRevision=len(row["overrideHistory"]), decision=row["humanVerdict"],
                                    verdict="REVIEW") for n, row in enumerate(rows, 1)])
        if path.endswith("/decisions"):
            if restored:
                old = dict(records[0], verdict=restored, initialVerdict=restored, modelVerdict=life.SHORT[restored])
                return dict(items=[old, *rows])
            return dict(items=rows)
        if path.endswith("/inspections/z"):
            return dict(total=2, processed=2, counts=dict(OK=1, NG=1), reviewCount=0)
        if late and path.endswith("/operations-status"):
            tell(initial[1], 105)
        return {}

    def ledger(source):
        return queue(last=attempts[0][0] if attempts else 100, waiting=[], attempts=list(attempts))

    monkeypatch.setattr(life, "api", SimpleNamespace(v2=v2, wait=lambda *a, **kw: dict(policyRevision=1)), raising=False)
    monkeypatch.setattr(life, "get", get)
    monkeypatch.setattr(life, "photo", lambda *args: (b"x",), raising=False)
    monkeypatch.setattr(life, "notices_in", ledger)
    life.inspect_last()
    if restored:
        life.every_photo("last")
        assert life.receiver(events)[0]["r-1"]["verdict"] == "재검"
        if restored == "불합격":
            reject(errors)
            return
    if late:
        assert life.receiver(events)[0]["z-2"]["verdict"] == "재검" and rows[1]["verdict"] == "불합격"
        assert life.last_word(events)
        reject(errors)
    else:
        assert not errors


# Eighth reading. The receiver still holds its copy from before the restore.
@pytest.mark.parametrize("word", ["재검", pytest.param("불합격", marks=gap("K107"))], ids=["review", "reject"])
def test_eighth_restored_word(life_journal, monkeypatch, word):
    last_batch(life_journal, monkeypatch, restored=word)


@pytest.mark.parametrize("word", ["재검", pytest.param("불합격", marks=gap("K108")), pytest.param("합격", marks=gap("K109"))],
                         ids=["review", "reject", "pass"])
def test_eighth_final_pages(sixth, life_journal, monkeypatch, word):
    run = P + "/inspections/new"
    second = dict(sixth.initial, decisionId="new-2", rowId=2, name="b.png")
    sixth.listed.append(second)
    sixth.events.append(dict(life_receipt(life.named_body(second), 13, 6), place=5, delivery="6"))
    sixth.log["last"] = 6
    sixth.log["attempts"].insert(0, [6, "2026-12-30T01:00:13Z", 1, 204, None, "decision"])
    first = dict(id=1, name="a.png", decision="NG", verdict="REVIEW", decisionRevision=1, needsReview=False)
    pages = {R: dict(total=1, processed=1, counts=dict(REVIEW=1), reviewCount=1),
             R + "/photos": dict(items=[dict(first, decision=None, decisionRevision=2, needsReview=True)])}

    def report(verdict):
        shown = life.SHORT[verdict]
        # The last complete read can change without any change to the receipts or human decisions.
        pages[P + "/decisions"] = dict(items=[*sixth.listed[:-1], dict(second, verdict=verdict)])
        pages[run + "/photos"] = dict(items=[first, dict(id=2, name="b.png", decision=None, verdict=shown,
                                                       decisionRevision=0, needsReview=shown == "REVIEW")])
        counts = dict(NG=2) if shown == "NG" else {"NG": 1, shown: 1}
        pages[run] = dict(total=2, processed=2, counts=counts, reviewCount=counts.get("REVIEW", 0))

    monkeypatch.setattr(life, "get", lambda path: pages.get(path, dict(items=[])))
    report("재검")
    assert not sixth.compare()
    report(word)
    life.every_photo("copy", "rejected")
    errors = list(life_journal[2])
    assert life.receiver(sixth.events)[0]["new-2"]["verdict"] == "재검"
    assert not second["overrideHistory"] and second["modelVerdict"] == "REVIEW"
    if word == "재검":
        assert not errors and not sixth.later()
    else:
        reject(errors or sixth.later())


@pytest.mark.parametrize("key", ["counts", "reviewCount"])
def test_eighth_one_count_alone(key):
    view = dict(total=1, processed=1, counts=dict(REVIEW=1), reviewCount=1)
    photo = dict(id=1, verdict="REVIEW", decision=None, needsReview=True)
    view[key] = dict(OK=1) if key == "counts" else 0
    errors = life.verdicts_agree(R, view, [photo], [life_record()], whole=True)
    assert len(errors) == 1 and f"the {key} of the inspection" in errors.pop()


@pytest.mark.parametrize("split,wrong", [("val", 0), ("test", 0),
                                         pytest.param("val", 1, marks=gap("K110")),
                                         pytest.param("test", 1, marks=gap("K111"))])
def test_eighth_two_pages_one_evaluation(check, monkeypatch, split, wrong):
    from backend.api.v2 import verdict

    names = ["불량", "양품"] * 10
    chart = dict(normalLabels=["양품"], currentDefectThreshold=.6, photos=[
        dict(defective=name == "불량", predicted=name, score=.9) for name in names])
    counts = verdict.validation_counts([(name, name, .9) for name in names], ["양품"], .6, .6)
    policy = dict(reason=None, effectiveThreshold=.6, effectiveDefectThreshold=.6, counts=counts)
    current = dict(policy, additionalZeroMissDefectsNeeded=None, notShown=life.NOT_SHOWN, heldCounts=counts)
    if split == "test":
        current.update(testCounts=counts)
    # In validation the matrix proves a rejection despite a perfect chart. In test the matrix
    # proves zero errors despite the model list. In both cases the results and card have all six cells.
    rejected = wrong if split == "val" else 0
    facts = dict(split=split, total=20, defects=10, missed=0, overcalls=rejected)
    result = dict(split=split, total=20, evaluationFacts=facts, validationPolicy=policy,
                  confusion=dict(labels=["불량", "양품"], cells=[[10, 0], [rejected, 10 - rejected]]),
                  mistakes=[dict(truth="양품", prediction="불량", confidence=1.)] * rejected)
    saved = {M + "/results": result, M + "/evaluation-charts": dict(preview=chart)}
    monkeypatch.setattr(life, "published", saved.get)
    metrics = dict(total=20, missed=0)
    model = dict(id="m", metrics={split: metrics})
    card = clean_card(split)
    assert card["code"] == "usable" and card["cells"]["goodPassed"] == 10
    new = dict(model, modelUse=card, metrics={split: dict(metrics, wrong=wrong)})
    errors = check(P + "/models", dict(items=[model]), dict(items=[new]),
                   extra=[(M + "/results", result, dict(result, validationPolicy=current))])
    if wrong:
        reject(errors)
    else:
        assert not errors


@gap("K112")
def test_eighth_answer_during_last_journal_read(tmp_path):
    script = Path(life.__file__).with_name("customer_life.sh").read_text()
    recovery = script[script.index("RECOVERY_WAIT="):script.index("\nlistener() {")]
    done = subprocess.run(["bash", "-c", "set -euo pipefail\n" + recovery + """
LIFE=$PWD
unset SECONDS; SECONDS=0
sleep() { SECONDS=$((SECONDS+$1)); }
result() { echo "RESULT $*"; }
fail() { echo "FAILED $*"; }
health() { [[ -e up ]] && echo live; }
journalctl() { if ((SECONDS >= 4)); then touch up; fi; echo 'tools/upgrade --return'; }
recovery @7
"""], cwd=tmp_path, capture_output=True, text=True, check=True, timeout=10)
    assert "after interruption revision=live" in done.stdout
    reject("FAILED" in done.stdout)


@pytest.mark.parametrize("threshold", [.6, .7, pytest.param(None, marks=gap("K113"))])
def test_eighth_current_threshold(check, monkeypatch, threshold):
    from backend.api.v2 import verdict

    rows = [(name, name, .9) for name in ("양품", "불량")]
    chart = dict(normalLabels=["양품"], currentDefectThreshold=.6, photos=[
        dict(defective=name == "불량", predicted=name, score=score) for name, _, score in rows])
    held = verdict.validation_counts(rows, ["양품"], .6, .6, True)
    counts = verdict.called_good_counts(rows, ["양품"], .6, .6)
    policy = dict(reason="no_training_pass_cutoff", effectiveThreshold=.6, counts=held)
    old = dict(split="val", validationPolicy=policy)
    saved = {M + "/results": old, M + "/evaluation-charts": dict(preview=chart)}
    monkeypatch.setattr(life, "published", saved.get)
    new = dict(old, validationPolicy=dict(policy, counts=counts, heldCounts=held, noPassLine=True,
                                          independentMisses=None, missRateUpper95=None,
                                          additionalZeroMissDefectsNeeded=None, notShown=life.NOT_SHOWN))
    if threshold is not None:
        new.update(settingsForecast=dict(settingsRevision='"' + "a" * 64 + '"', ordinaryThreshold=threshold,
                                         counts=counts, testCounts=None))
    errors = check(M + "/results", old, new)
    if threshold == .6:
        assert not errors
    else:
        reject(errors)


def test_eighth_sorting_repeat(life_journal, monkeypatch):
    from backend.api.v2 import decision_records

    before = life.named_body(dict(life_record(), sorting=True, verdict="분류 · 종류", modelDisplayName="처음",
                                  modelVerdict=None, prediction="종류", reasons=["sorted_by_model"]))
    after = dict(before, modelDisplayName="나중")
    (life.root / "before.notices").write_bytes(blob(queue(waiting=[[1, "decision", 0, "r-1"]], texts=[[1, before]])))
    monkeypatch.setattr(life, "acts", lambda name: [(dict(release=life.NOBODY), dict(place=1), None)])
    events = [dict(body, place=i, delivery="1", noticeRevision=1) for i, body in enumerate((before, after))]
    assert decision_records._waited_pass(decision_records.RESTORED, json.dumps(before), after)
    assert not life.receiver(events)[1]
    events[1]["verdict"] = "분류 · 다름"
    assert life.receiver(events)[1]


# R808. The upgrade keeps the target release's own return program. Exercise the two
# commands against the same generations of genuine tools, in independent installations.
@pytest.mark.parametrize("command", ["printed", "changed"])
def test_r808_earlier_copy(tmp_path, monkeypatch, command):
    import os
    import shutil
    import socket
    import sys
    import threading
    import time
    from contextlib import closing
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from tempfile import TemporaryDirectory

    from backend.tests import test_acceptance_rollback_2026_12_22 as roll
    from backend.tests import test_upgrade_return_2026_12_22 as upgrades

    installed, first, current = "d7cd1b7ff6", "2ab0b5103d", "HEAD"
    if sys.platform != "linux" or not shutil.which("ss"):
        pytest.skip("The installation fixture runs on Linux with ss")
    for commit in (installed, first, current):
        if subprocess.run(["git", "cat-file", "-e", commit + "^{commit}"], cwd=roll.REPO, capture_output=True).returncode:
            pytest.skip("The three historical releases are needed")
    notices = []

    class Listener(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            notices.append(dict(body, delivery=self.headers["X-Modu-Delivery-Id"], place=len(notices)))
            self.send_response(204)
            self.end_headers()

        def log_message(self, *args):
            pass

    def port():
        with socket.socket() as sock:
            sock.bind(("localhost", 0))
            number = sock.getsockname()[1]
        assert not subprocess.check_output(["ss", "-Hltn", "sport", "=", str(number)])
        return number

    with TemporaryDirectory(dir=tmp_path) as scratch, HTTPServer(("localhost", port()), Listener) as listener:
        root = Path(scratch)
        site = upgrades.Installation.__new__(upgrades.Installation)
        site.checkout, site.data = root / "checkout", root / "data"
        site.pid, site.log, site.port = root / "pid", root / "log", port()
        tools, home = root / "bin", root / "home"
        for name in ("npm", "uv", "systemctl", "node"):
            roll.script(tools / name, "#!/bin/sh\necho 24\n" if name == "node" else "#!/bin/sh\nexit 0\n")
        site.env = dict(PATH=os.pathsep.join([str(tools), os.defpath]), HOME=str(home), LANG="C.UTF-8",
                        MV_DATA=str(site.data), MV_DEVICE="cpu", CUDA_VISIBLE_DEVICES="", MV_UPGRADE_START_WAIT="90",
                        GIT_CONFIG_GLOBAL=os.devnull, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
                        SERVICE_LOG=str(site.log), SERVICE_PID=str(site.pid), SERVICE_PORT=str(site.port),
                        TEST_PORT=str(listener.server_port), TMPDIR=str(root))
        for key in ("VISION_AI_STUDIO_USER_DATA_DIR", "MODU_FLOW_TEMPLATE_DIR", "MODU_SPLIT_MANIFEST_DIR", "MODU_THUMBNAIL_CACHE_DIR"):
            site.env[key] = str(root / key)
        if "LD_LIBRARY_PATH" in os.environ:
            site.env["LD_LIBRARY_PATH"] = os.environ["LD_LIBRARY_PATH"]
        subprocess.run(["git", "clone", "-q", "--shared", "--no-checkout", str(roll.REPO), str(site.checkout)],
                       env=site.env, check=True)
        site.run("git", "checkout", "-q", "--detach", installed)
        assert site.head().startswith(installed)
        current = subprocess.check_output(["git", "rev-parse", current], cwd=roll.REPO, text=True).strip()
        # As in the installation tests, use the existing interpreter, a service controller
        # and a synthetic model. Substitute only the network leg of the notice with local HTTP.
        python = site.checkout / ".team-backend/bin/python"
        controller = root / "control"
        entry = root / "serve.py"
        entry.write_text("""
import http.client, os
from backend import team_server, webhook_transport
def local(url, data, headers):
    c = http.client.HTTPConnection("localhost", int(os.environ["TEST_PORT"]), timeout=5)
    try:
        c.request("POST", "/", body=data, headers=headers)
        return c.getresponse().status
    finally:
        c.close()
webhook_transport.post = local
team_server.main()
""")
        roll.script(python, f"""#!/bin/sh
if [ "$1 $2 $3" = "-m backend.team_server serve" ]; then
    shift 2
    PYTHONPATH="$PWD" exec "{sys.executable}" "{entry}" "$@"
fi
exec "{sys.executable}" "$@"
""")
        roll.script(controller, roll.TEAMCTL.replace(".team-backend/bin/python -m backend.team_server serve", "deploy/run"))
        (site.checkout / "web/dist/assets").mkdir(parents=True, exist_ok=True)
        (site.checkout / "web/dist/index.html").write_text("frontend")
        site.data.mkdir()
        site.run(python, "-m", "backend.team_server", "init", "--data", site.data, "--admin", "admin",
                 input=roll.PASSWORD + "\n")
        (site.data / "projects").mkdir(exist_ok=True)
        site.run("deploy/self-signed-cert", "--name", "localhost")
        site.certificate = (site.data / "tls/server.crt").read_bytes()
        settings = home / ".config/modu-team/env"
        settings.parent.mkdir(parents=True, exist_ok=True)
        settings.write_text(f"MV_DATA={site.data}\n")
        seed = site.run(python, "backend/tests/upgrade_site.py", site.data, PYTHONPATH=str(site.checkout))
        seeded = json.loads(seed.stdout.splitlines()[-1])
        run = f"/api/v2/projects/{seeded['project']}/inspections/{seeded['run']}"
        ledger, = site.data.glob("projects/*/v2/line-decisions.sqlite")
        with closing(sqlite3.connect(ledger)) as db, db:
            db.execute("insert or replace into hook(id,url,secret) values(1,?,?)",
                       (f"https://localhost:{listener.server_port}/", "synthetic"))
        previous, today = root / "first", root / "today"
        for dest, rev in ((previous, first), (today, current)):
            roll.script(dest, site.run("git", "show", rev + ":deploy/upgrade").stdout)

        def screen(what, result):
            print(what, result.returncode, (result.stdout + result.stderr).replace(str(root), "SCRATCH"), flush=True)

        def state(ledger, key):
            with closing(sqlite3.connect(ledger)) as db:
                return json.loads(db.execute("select body from decisions where id=?", (key,)).fetchone()[0])

        thread = threading.Thread(target=listener.serve_forever)
        thread.start()
        try:
            site.run(controller, "start")
            assert site.health() == 200
            # Intercept the first checkout before git runs. Kill only the upgrade PID we spawned.
            roll.script(tools / "git", """#!/bin/sh
if [ "$1 $2" = "checkout --detach" ] && [ -n "$CUT_PID" ]; then
    [ "$PPID" = "$UPGRADE_PID" ] || exit 2
    echo "$PPID" > "$CUT_PID"
    kill -KILL "$PPID"
    exit 1
fi
exec /usr/bin/git "$@"
""")
            cut = root / "cut"
            with subprocess.Popen(["bash", "-c", 'export UPGRADE_PID=$$; exec "$@"', "upgrade",
                                   previous, site.checkout, controller, first], cwd=site.checkout,
                                  env=dict(site.env, CUT_PID=str(cut)), stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, text=True) as proc:
                out, err = proc.communicate(timeout=240)
                screen("first", subprocess.CompletedProcess([], proc.returncode, out, err))
                assert proc.returncode == -9 and int(cut.read_text()) == proc.pid
            facts = json.loads((site.data / ".before-upgrade/return.json").read_text())
            assert facts["phase"] == "switching" and "installing" not in facts and site.head().startswith(installed)
            kept = site.checkout / ".team-previous/tools/upgrade_return.py"
            assert kept.read_text() == site.run("git", "show", first + ":backend/upgrade_return.py").stdout
            site.run(controller, "start")
            assert site.health() == 200
            monkeypatch.setattr(life, "root", root, raising=False)
            monkeypatch.setattr(life, "step", "continue", raising=False)
            (root / "base").write_text(f"/projects/{seeded['project']}")

            def reject_photo():
                with site.browser() as client:
                    rows = client.get(run + "/photos").raise_for_status().json()["items"]
                    row = next(r for r in rows if not r["decision"] and r["verdict"] != "NG")
                    key = f"{seeded['run']}-{row['id']}"
                    before = state(ledger, key)
                    policy = client.get(run).raise_for_status().json()["policyRevision"]
                    decision = client.post(run + f"/photos/{row['id']}/decision", json=dict(
                        decision="NG", override=True, revision=row["decisionRevision"], policyRevision=policy))
                    assert decision.status_code == 200, decision.text
                    assert decision.json()["decision"] == "NG"
                for _ in range(200):
                    if any(e.get("decisionId") == key and e.get("verdict") == "불합격" for e in notices):
                        break
                    time.sleep(.1)
                assert life.receiver(notices)[0][key]["verdict"] == "불합격"
                assert state(ledger, key)["humanVerdict"] == "NG"
                print("after restart", before["verdict"], "->", state(ledger, key)["verdict"], flush=True)
                return row, before, key

            row, before, key = reject_photo()
            refused = site.run(today, site.checkout, controller, current, check=False)
            screen("second", refused)
            assert refused.returncode == 1 and "끝나지 않은 업그레이드" in refused.stderr
            printed, = [line.strip() for line in refused.stderr.splitlines() if line.startswith("  MV_DATA=")]
            assert " --return " in printed and str(site.checkout) in printed
            preview = site.run(today, "--return", site.checkout, controller, check=False)
            screen("same record, current preview", preview)
            assert preview.returncode == 3 and "사람이 불합격으로 판정한 기록 1건" in preview.stdout
            assert "전체 목록:" in preview.stdout and "--accept-loss" in preview.stdout
            assert json.loads((site.data / ".before-upgrade/return.json").read_text()) == facts
            assert site.head().startswith(installed) and state(ledger, key)["humanVerdict"] == "NG"
            assert site.health() == 200 and life.receiver(notices)[0][key]["verdict"] == "불합격"
            if command == "changed":
                # Consent names the list for one photo. A second rejection came in meanwhile.
                printed, = [line.strip() for line in preview.stdout.splitlines() if line.startswith("  MV_DATA=")]
                assert "--accept-loss" in printed
                first_key = key
                summary, = (site.data / "backups/upgrades/records").glob("*.json")
                consent = json.loads(summary.read_text())["records"]
                listed_ids = {item.get("id") for item in consent if item["kind"] == "decision"}
                row, before, key = reject_photo()
                assert first_key in listed_ids and key not in listed_ids
                print("second rejection outside the consent list", flush=True)
            back = site.run("env", "-u", "MV_DATA", "bash", "-c", printed, check=False)
            screen(command, back)
            listed = "전체 목록:" in back.stdout + back.stderr and "--accept-loss" in back.stdout + back.stderr
            assert back.returncode in (0, 3)
            if listed and back.returncode == 3:
                assert state(ledger, key)["humanVerdict"] == "NG"
                return
            assert site.health() == 200
            with site.browser() as client:
                rows = client.get(run + "/photos").raise_for_status().json()["items"]
            after = next(r for r in rows if r["id"] == row["id"])
            held = life.receiver(notices)[0][key]["verdict"]
            aside = list(root.glob("data.after-upgrade-*/projects/*/v2/line-decisions.sqlite"))
            print("list", listed, "live", state(ledger, key)["verdict"], "human", after["decision"], "receiver", held,
                  "aside", [state(path, key)["verdict"] for path in aside], flush=True)
            if not listed and after["decision"] is None and state(ledger, key)["verdict"] == before["verdict"]:
                assert held == "불합격"
                assert len(aside) == 1 and state(aside[0], key)["humanVerdict"] == "NG"
                raise Silent("the rejection left live data without a list")
            assert listed or after["decision"] == "NG"
        finally:
            site.run(controller, "stop", check=False)
            listener.shutdown()
            thread.join()


def test_r808_return_record_before_startup_marker(tmp_path, monkeypatch):
    """A service can start between publishing the return record and publishing the startup barrier."""
    from backend import upgrade_return as undo
    from backend.tests import test_return_before_switch_2026_12_31 as window
    from backend.tests.prepared_installation import prepare
    from deploy import prepared

    checkout, data = tmp_path / "checkout", tmp_path / "data"
    checkout.mkdir()
    data.mkdir()
    prepare(data)
    window.copies.ledger(data, {1: (window.live.REVIEW, None)})
    monkeypatch.chdir(checkout)
    monkeypatch.setattr(undo.os, "sync", lambda: None)
    for role in ("AUTHOR", "COMMITTER"):
        for field in ("NAME", "EMAIL"):
            monkeypatch.setenv(f"GIT_{role}_{field}", "test")

    def git(*args):
        return undo._git(checkout, *args)

    git("init", "-q")
    git("commit", "--allow-empty", "-qm", "previous")
    old = git("rev-parse", "HEAD")
    git("commit", "--allow-empty", "-qm", "installed")
    current = git("rev-parse", "HEAD")
    git("checkout", "-q", "--detach", old)
    undo.keep(data, checkout, old, current, tmp_path / "archive")
    git("checkout", "-q", "--detach", current)
    undo.mark(data, checkout, installing=True, phase="opened", openedAt=undo.now())
    assert not undo.losses(data)

    class Cut(Exception):
        pass

    def interrupt(_):
        raise Cut

    with monkeypatch.context() as m:
        m.setattr(undo, "_mark", interrupt)
        with pytest.raises(Cut):
            undo.put_back(data, checkout)

    if undo.verify(data, checkout)["phase"] != "returning":
        return  # no sealed instruction to skip a fresh comparison
    assert git("rev-parse", "HEAD") == current
    try:
        prepared.require_prepared(data, starting=True, remember=True)
    except ValueError:
        return  # the startup barrier covers the cut
    assert not (data / undo.MARKER_FILE).exists()
    print("returning, no marker, start allowed")
    relative = window.copies.LEDGER.format("sample")
    new = f"{window.copies.RUN}-2"
    window.record(data / relative, new, window.live.REJECT)
    assert new in window.recorded(data / relative)
    assert any(row.get("id") == new and row["kind"] == "verdict" for row in undo.losses(data))
    print("new rejection in live ledger and visible to a fresh comparison")
    undo.ready(data, checkout)
    try:
        aside, notes = undo.put_back(data, checkout)
    except undo.LossNotAccepted:
        return
    assert git("rev-parse", "HEAD") == old
    if new not in window.recorded(data / relative):
        assert new in window.recorded(aside / relative)
        assert not any(line.startswith("again ") for line in notes)
        print("resumed without consent, rejection only in aside")
        raise Silent("resumed return moved a new rejection out of live data")


def test_r808_meanwhile_rechecks_the_record(tmp_path, monkeypatch):
    """The decision call answers NG but the following photo page and CSV are still at review."""
    errors, posts = [], []
    (tmp_path / "base").write_text(P)
    (tmp_path / "copy").write_bytes(blob([R, "copy"]))
    monkeypatch.setattr(life, "root", tmp_path, raising=False)
    monkeypatch.setattr(life, "step", "before-switch", raising=False)
    monkeypatch.setattr(life, "fail", errors.append)
    pages = {"/projects": dict(items=[dict(id="p", name="sample")]), P + "/models": dict(activeModelId="m"),
             R: dict(policyRevision=1), R + "/results.csv": b"REVIEW",
             R + "/photos": dict(items=[dict(id=1, decision=None, decisionRevision=0, verdict="REVIEW")])}
    monkeypatch.setattr(life, "get", pages.__getitem__)

    def reply(method, path, json):
        posts.append((method, path, json["decision"]))
        return dict(decision="NG", decisionRevision=1)

    monkeypatch.setattr(life, "api", SimpleNamespace(v2=reply), raising=False)
    life.records(True)
    life.attempt("meanwhile", life.decide_meanwhile)
    assert posts == [("POST", R + "/photos/1/decision", "NG")]
    life.attempt("records", lambda: life.records(False))
    reject(errors)


# Ninth reading. Use the installed release's real start check and the writer's
# own Python and shell. The current comparison runs against this earlier pair.
@pytest.fixture
def ninth_installation(tmp_path):
    from backend.tests import test_upgrade_return_2026_12_22 as upgrades

    site = upgrades.Installation(tmp_path)
    try:
        # No outgoing hook is needed for the two ledgers here.
        site.run("deploy/teamctl", "start")
        assert site.health() == 200
        # Only the process started by this controller may listen on the port that answered.
        port = site.address.rsplit(":", 1)[1]
        pid = int(site.pid.read_text())
        listeners = subprocess.check_output(["ss", "-Hltnp", "sport", "=", port], text=True).splitlines()
        assert len(listeners) == 1 and f"pid={pid}," in listeners[0]
        site.before = site.records()
        yield site
    finally:
        site.run("deploy/teamctl", "stop", check=False)


@gap("K124")
@pytest.mark.skipif(sys.platform != "linux", reason="Linux deploy scripts")
@pytest.mark.parametrize("writer", ["2ab0b5103d", "16984d9803"])
@pytest.mark.parametrize("command", ["printed", "current"])
def test_ninth_returning_without_a_recheck(ninth_installation, writer, command):
    """The first return stops inside _mark. Both shells must ask about a later rejection."""
    import shutil
    from backend import upgrade_return as undo
    from backend.tests import test_return_before_switch_2026_12_31 as old
    from backend.tests import test_return_goes_on_2026_12_31 as resume

    site = ninth_installation
    checkout, data, root = site.checkout, site.data, site.checkout.parent
    controller = checkout / "deploy/teamctl"
    current = old.upgrades.REPO / "deploy/upgrade"
    late = writer != old.WRITER
    today = site.release("deploy/added", "#!/bin/sh\n")
    tools = old.earlier_tools(old.WRITER, root / "earlier")
    shell = tools / "deploy/upgrade"
    module = tools / "backend/upgrade_return.py"

    def show(path):
        return subprocess.run(["git", "show", f"{writer}:{path}"], cwd=old.upgrades.REPO, capture_output=True)

    def screen(name, done):
        text = done.stdout + done.stderr
        print(writer, command, name, done.returncode, text.replace(str(root), "SCRATCH"), flush=True)
        return text

    # Only these two tools changed between the two generations. The test
    # archive stops at the first. A snapshot can still test both record shapes.
    prepared = checkout / "deploy/prepared.py"
    original = show("deploy/prepared.py")
    if original.returncode == 0:
        prepared.write_bytes(original.stdout)
        if late:
            for path, dest in (("deploy/upgrade", shell), ("backend/upgrade_return.py", module)):
                raw = show(path)
                assert raw.returncode == 0
                dest.write_bytes(raw.stdout)
    else:
        text = prepared.read_text()
        assert text.count(resume.GUARD) == 1
        prepared.write_text(text.replace(resume.GUARD, 'marker and phase == "returning" and starting'))
    for file in (tools / "backend").iterdir():
        shutil.copyfile(file, checkout / "backend" / file.name)
    shutil.copyfile(shell, checkout / "deploy/upgrade")
    # Trace only the module identity, never inputs or environment values.
    site.env["TRACE_FILE"] = str(root / "modules")
    old.rollback.script(checkout / ".team-backend/bin/python", f"""#!/bin/sh
case "$1" in
    */upgrade_return.py) echo "$2 $(sha256sum < "$1")" >> "$TRACE_FILE";;
esac
exec "{sys.executable}" "$@"
""")
    # A directory at the temporary marker path makes the real _mark fail
    # before it publishes the startup marker. Remove it only after the cut.
    obstruction = data / (undo.MARKER_FILE + ".tmp")
    install = '#!/bin/sh\nmkdir "$MV_DATA/.team-restore-incomplete.tmp"\nexit 7\n' if late else old.INSTALLS
    target = site.release("deploy/install", install)
    upgrade = site.run(shell, checkout, controller, target, check=False)
    screen("upgrade", upgrade)
    assert site.head() == target
    if late:
        assert upgrade.returncode == 7
    else:
        assert upgrade.returncode == 0 and undo.record(data)["phase"] == "opened"
        obstruction.mkdir()
        cut = site.run(shell, "--return", checkout, controller, check=False)
        text = screen("first return", cut)
        if cut.returncode == 3:
            assert not old.rejects(site.ledger)
            cut = old.by_hand(site, old.printed(text))
            screen("first consent", cut)
        assert cut.returncode == 1
    obstruction.rmdir()
    if late and original.returncode:
        undo.mark(data, checkout, installing=True)
    facts = undo.verify(data, checkout)
    assert facts["phase"] == "returning" and not (data / undo.MARKER_FILE).exists()
    assert "asked" not in facts and "finished" not in facts
    assert (facts.get("installing") is True and not facts.get("openedAt")) if late else (
        "installing" not in facts and facts["openedAt"])
    assert not old.rejects(site.ledger)
    site.run(controller, "start")
    assert site.health() == 200
    key = old.rejected_by_a_person(site, 0)
    assert old.rejects(site.ledger) == {key}
    assert any(row.get("id") == key for row in undo.to_accept(data))
    refused = site.upgrade(today)
    said = screen("room", refused)
    assert refused.returncode == 1 and "끝나지 않은 업그레이드" in said
    assert old.rejects(site.ledger) == {key} and site.health() == 200
    trace = root / "modules"
    trace.write_text("")
    if command == "printed":
        back = old.by_hand(site, old.printed(said))
    else:
        back = site.run(current, "--return", checkout, controller, check=False)
    text = screen("resume", back)
    if back.returncode == 3:
        assert "--accept-loss" in text and "전체 목록:" in text and key in old.rejects(site.ledger)
        return
    assert back.returncode == 0 and site.head() == site.previous and site.health() == 200
    actions = trace.read_text().splitlines()
    used = hashlib.sha256(module.read_bytes()).hexdigest()
    assert any(line.startswith("put-back " + used) for line in actions)
    if key not in old.rejects(site.ledger) and "--accept-loss" not in text and "전체 목록:" not in text:
        aside, = site.kept_aside()
        ledger, = aside.glob("projects/*/v2/line-decisions.sqlite")
        assert key in old.rejects(ledger) and str(aside) in text
        print(writer, command, "writer module confirmed, rejection only in named aside", flush=True)
        raise Silent("a pre-P1 return resumed without asking about the new rejection")
    assert key in old.rejects(site.ledger)


@gap("K125")
@pytest.mark.skipif(sys.platform != "linux", reason="Linux deploy scripts")
def test_ninth_unsealed_next_step(ninth_installation):
    """The earlier installation is still up. Can an administrator identify the unsealed copy and preserve its newer work?"""
    from backend.tests import test_return_before_switch_2026_12_31 as old

    site = ninth_installation
    prepared = site.checkout / "deploy/prepared.py"
    text = prepared.read_text()
    assert text.count(old.GUARD) == 1
    prepared.write_text(text.replace(old.GUARD, "if"))
    site.previous = site.commit()
    target = old.begun_by(site, "d7cd1b7ff6", stand_in=False)
    key = old.rejected_by_a_person(site, 0)
    assert (site.data / ".before-upgrade/tools/upgrade").is_file()
    assert not (site.checkout / ".team-previous/seal.json").exists()
    calls = site.calls()
    screens = []
    for done in (site.upgrade(target), site.run(old.upgrades.REPO / "deploy/upgrade", "--return",
                                               site.checkout, site.checkout / "deploy/teamctl", check=False)):
        screens.append(done.stdout + done.stderr)
        print("unsealed", done.returncode, screens[-1].replace(str(site.checkout.parent), "SCRATCH"), flush=True)
        assert done.returncode == 1 and site.head() == site.previous and site.health() == 200
        assert site.calls() == calls and old.rejects(site.ledger) == {key}
    if not any(".before-upgrade" in text or "docs/deploy.md" in text for text in screens):
        raise Silent("neither refusal identifies the preserved return directory or points to manual recovery")


@gap("K126")
def test_ninth_offline_checkout_omits_earlier_tools():
    """Use the same Git export rules as the full checkout step of deploy/offline/build."""
    import tarfile

    repo = Path(__file__).resolve().parents[2]
    fixture = "backend/tests/fixtures/earlier_upgrade_tools.tar.xz"
    archive = subprocess.check_output(["git", "archive", "HEAD", "backend/tests/fixtures"], cwd=repo)
    with tarfile.open(fileobj=io.BytesIO(archive)) as bundle:
        if fixture in bundle.getnames():
            raise Silent("the checkout sent to the offline installer contains earlier upgrade tools")


@pytest.mark.parametrize("compressed", [False, pytest.param(True, marks=gap("K127"))])
def test_ninth_comparison_client(compressed):
    """Can the upgrade still see a change of verdict if the answer has a content encoding?"""
    import gzip

    from fastapi import FastAPI, Header, Response, UploadFile
    from fastapi.testclient import TestClient
    from backend import upgrade_comparison as compare

    app, requests = FastAPI(), []
    headers = {"X-Vision-Token": "synthetic"}

    @app.post("/api/v2/projects/p/models/m/predict")
    def predict(file: UploadFile, x_vision_token: str = Header()):
        requests.append((file.filename, file.file.read(), x_vision_token))
        raw = b'{"verdict":"NG","confidence":0.8}'
        if compressed:
            return Response(gzip.compress(raw), media_type="application/json", headers={"Content-Encoding": "gzip"})
        return Response(raw, media_type="application/json")

    @app.get("/api/v2/projects/p/models/m/designation-preview")
    def preview(x_vision_token: str = Header()):
        requests.append(x_vision_token)
        return {"passCriterion": {"rule": "held"}}

    answers = compare.Answers.__new__(compare.Answers)
    answers.client = TestClient(app, headers=headers, raise_server_exceptions=False)
    prior = answers.photo("p", "m", "part.png", b"abc")
    assert prior["verdict"] == "NG" and answers.passes("p", "m") is False
    answers.client = compare.in_process(app, **headers)
    assert answers.passes("p", "m") is False
    try:
        now = answers.photo("p", "m", "part.png", b"abc")
    except Exception as exc:
        if not compressed or type(exc).__name__ != "DecodingError":
            raise
        assert requests[0] == requests[-1] == ("part.png", b"abc", "synthetic")
        raise Silent("the old client read the rejection and the new client tried to decode the same gzip body twice") from exc
    assert requests == [("part.png", b"abc", "synthetic"), "synthetic", "synthetic", ("part.png", b"abc", "synthetic")]
    assert prior == now


@pytest.mark.parametrize("page,csv_word", [("NG", "불합격"), (None, "불합격"), ("NG", "재검")])
def test_ninth_meanwhile_needs_both_readings(tmp_path, monkeypatch, page, csv_word):
    pages = {"/projects": dict(items=[dict(id="p", name="sample")]), P + "/models": dict(activeModelId="m"),
             R: dict(policyRevision=1), R + "/results.csv": "번호,현재 판정\n1,재검\n".encode(),
             R + "/photos": dict(items=[dict(id=1, decision=None, decisionRevision=0, verdict="REVIEW")])}
    errors = []
    (tmp_path / "base").write_text(P)
    (tmp_path / "copy").write_bytes(blob([R, "copy"]))
    monkeypatch.setattr(life, "root", tmp_path, raising=False)
    monkeypatch.setattr(life, "step", "before-switch", raising=False)
    monkeypatch.setattr(life, "fail", errors.append)
    monkeypatch.setattr(life, "get", pages.__getitem__)

    def reply(method, path, json):
        assert (method, path, json["decision"]) == ("POST", R + "/photos/1/decision", "NG")
        pages[R + "/photos"]["items"][0].update(decision=page)
        pages[R + "/results.csv"] = f"번호,현재 판정\n1,{csv_word}\n".encode()
        return dict(decision="NG", decisionRevision=1)

    monkeypatch.setattr(life, "api", SimpleNamespace(v2=reply), raising=False)
    life.records(True)
    life.decide_meanwhile()
    if page == "NG" and csv_word == "불합격":
        assert not errors
    else:
        assert len(errors) == 1 and "the reject of photo 1" in errors[0]


@gap("K128")
@pytest.mark.skipif(sys.platform != "linux", reason="Linux deploy scripts")
def test_ninth_resume_preview_checks_which_service_runs(ninth_installation, monkeypatch):
    """The author's earlier-start fixture asks for a line saying no version runs. Check actual health too."""
    from backend.tests import test_return_goes_on_2026_12_31 as resume

    site = ninth_installation
    path = site.checkout / "deploy/prepared.py"
    text = path.read_text()
    assert text.count(resume.GUARD) == 1
    path.write_text(text.replace(resume.GUARD, 'marker and phase == "returning" and (starting or _returning(root))'))
    site.previous = site.commit()
    resume.under_way(site, monkeypatch, "before the mark")
    site.run("deploy/teamctl", "start")
    assert site.health() == 200
    key = resume.rejected_by_a_person(site, 0)
    calls = site.calls()
    asked = resume.go_on(site)
    assert asked.returncode == 3 and "--accept-loss" in asked.stdout
    assert key in resume.earlier.rejects(site.ledger)
    if resume.upgrades.NONE_RUNS in asked.stdout and site.calls() == calls and site.health() == 200:
        with site.browser() as client:
            assert client.get(site.project + "/models").status_code == 200
        raise Silent("the preview says no version is running while the service still answers")
