"""Second look at the repaired acceptance rules. All answers and ledgers are synthetic."""
import hashlib
import io
import json
import sqlite3
import subprocess
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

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

    def compare(path, old, new, *, step="compare", status=200, previous=200, running=None):
        errors = []
        paths = ["/api/v2" + path]
        (folder / "urls").write_bytes(blob(paths))
        (folder / "0").write_bytes(blob(old))
        (folder / "0.status").write_text(str(previous))

        def read(url, timeout):
            assert url == paths[0]
            if isinstance(new, Exception):
                raise new
            return SimpleNamespace(status_code=status, content=blob(new))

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


@gap("K1")
def test_delivered_verdict():
    body = dict(decisionId="a", verdict="불합격")
    digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    backup = queue(bodies=[[1, digest]])
    now = queue(waiting=[], attempts=[tried()])
    assert not delivery(backup, now, [dict(body, delivery="1")])
    reject(delivery(backup, now, [dict(body, delivery="1", verdict="합격")]))


@gap("K2")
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


@gap("K3")
@pytest.mark.parametrize("standing", [1, 10])
def test_summary_direction(tmp_path, standing):
    path = tmp_path / "queue.sqlite"
    ledger(path, dict(type="passes_changed", change="c", ended=0, standing=standing), counted=True)
    reject(delivery(queue(), life.queue_of(path), []))


@gap("K4")
def test_alert_replaces_decision():
    now = queue(last=2, waiting=[[2, "line_pass_withdrawn", 0, "a"]])
    reject(delivery(queue(), now, []))


@gap("K5")
def test_two_json_verdicts(check):
    path = P + "/decisions?format=jsonl"
    old = dict(verdict="불합격", reasons=["NG"])
    bad = '{"verdict":"합격","verdict":"불합격","reasons":["NG"]}\n'.encode()
    reject(check(path, old, bad))


@gap("K6")
def test_unknown_miss(check):
    old = dict(validationMissed=None, evaluation=dict(split="val", missed=1))
    reject(check(M + "/designation-preview", dict(candidateTraining=old),
                 dict(candidateTraining=dict(old, validationMissed=0))))


@gap("K7")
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


@gap("K8")
@pytest.mark.parametrize("previous", [404, 422])
def test_wrong_map(check, previous):
    new = dict(available=True, mapUrl="/api/v2/home")
    reject(check(M + "/explanations/photos/1", dict(code="explanation_unavailable"), new, previous=previous))


@gap("K9")
def test_issues_total(check, tmp_path, monkeypatch):
    now = queue()
    (tmp_path / "before.notices").write_bytes(blob(now))
    monkeypatch.setattr(life, "notices_in", lambda source: now)
    alerts = dict(projectIdsByAlert={}, affectedProjects=[], projectsWithIssues=0)
    reject(check(ADMIN, dict(alerts=alerts), dict(alerts=dict(alerts, projectsWithIssues=9))))


@gap("K10")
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


@gap("K11")
def test_drift_new_pass(check):
    old = day(30, volume=1, verdictMix={"불합격": 1})
    new = dict(old, verdictMix={"불합격": 1, "합격": 1})
    reject(check(P + "/drift", dict(days=[old]), dict(days=[new])))


@gap("K12")
def test_unreadable_moves_to_tomorrow(check, monkeypatch):
    path = P + "/drift"
    old = dict(days=[day(28), day(29)])
    update = dict(days=[day(28, unreadableRecords=1), day(29, unreadableRecords=0)])
    monkeypatch.setattr(life, "clock", lambda: datetime.fromisoformat("2026-12-29T12:00:00+00:00"))
    errors = check(path, old, update)
    monkeypatch.setattr(life, "clock", lambda: datetime.fromisoformat("2026-12-30T12:00:00+00:00"))
    restored = dict(days=[day(29, unreadableRecords=0), day(30, unreadableRecords=1)])
    reject(errors or check(path, old, restored, step="restore-1"))


@gap("K13")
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


@gap("K14")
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


@gap("K15")
@pytest.mark.parametrize("suffix", ["/photos/1/preview", "/inspections/r/photos/1/image"])
def test_html_instead_of_picture(check, suffix):
    picture = io.BytesIO()
    Image.new("RGB", (2, 2)).save(picture, "JPEG")
    reject(check(P + suffix, picture.getvalue(), b"<html>error</html>"))


@gap("K16")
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


@gap("K17")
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


@gap("K18")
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


@gap("K19")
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


@gap("K20")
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


@gap("K21")
def test_impossible_test_misses(check, monkeypatch):
    path, old, new = preview_pair(monkeypatch)
    for point in new["preview"]["sweep"]:
        point.update(testDefects=1, testPassCandidateDefects=2)
    reject(check(path, old, new))


@gap("K22")
def test_changed_good_class_has_no_valid_line(check, monkeypatch):
    # The previous normal class is no longer normal. The old 1 is only a placeholder for a gate without a usable line.
    path, old, new = preview_pair(monkeypatch, "normal_label_changed")
    reject(check(path, old, new))
