"""No report for whoever may be the second person while a photo in it is still open for them, with one and the same answer
whether nobody or somebody else has decided that photo (R195, R308)."""
import re
import sqlite3
import time

import pytest

from backend.api.v2 import decision_records, operation_trends, reports, store
from backend.tests.photo_shown import look
from backend.tests.test_api_v2 import server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_review_guard_2026_12_20 import assign
from backend.tests.test_crosscheck_verdict import (  # noqa: F401  (a fixture)
    _STORED_EVALUATION_PASSES, decide, goodbad, held_pass, project_of, stand_in, stored_evaluation_pass, terminal, upload,
)
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)

OPEN = "report_photos_open"
SENTENCE = "아직 판정하지 않은 사진이 있어 보고서를 만들 수 없습니다. 남은 사진을 모두 판정한 뒤 만들거나 관리자에게 요청하십시오."
REFUSED = 403, dict(code=OPEN, message=SENTENCE)


def begun(app, api, monkeypatch, name, photos=("a.png",)):
    api.headers.update(login(api, "admin"))
    stand_in(monkeypatch, held_pass)
    _, base, _ = goodbad(app.state.core, api, name)
    assign(app, api, base)
    api.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    run = upload(api, base, list(photos))
    return base, run, terminal(api, run)


def says(answer):
    if answer.status_code < 300:
        return answer.status_code, None
    return answer.status_code, {key: answer.json()[key] for key in ("code", "message")}


def finished(api, base, answer):
    job = answer.raise_for_status().json()
    until = time.monotonic() + 60
    while job["state"] in ("accepted", "running"):
        assert time.monotonic() < until
        time.sleep(.05)
        job = api.get(f"{base}/report-jobs/{job['id']}").raise_for_status().json()
    return job


def gives(api, person, run, summary, pid, verdict, number):
    api.headers.update(login(api, person))
    look(api, run, pid)
    return decide(api, run, summary, pid, verdict, number, visibleMs=900).raise_for_status()


@pytest.mark.parametrize("first", [None, "OK", "NG"])
def test_every_report_door_says_the_same_sentence(team, monkeypatch, first):
    app, api = team
    base, run, summary = begun(app, api, monkeypatch, "보고서")
    if first:
        gives(api, "admin", run, summary, 1, first, 0)
    doors = [run + "/reports", base + "/models/model/reports"]
    jobs = [finished(api, base, api.post(door)) for door in doors[:1]]   # whoever manages gets it
    assert jobs[0]["state"] == "completed", jobs
    api.headers.update(login(api, "member"))
    answers = [api.post(door) for door in doors for _ in range(2)]
    answers += [api.get(f"{base}/report-jobs/{job['id']}{rest}") for job in jobs for rest in ("", "/html", "/xlsx")]
    assert [says(answer) for answer in answers] == [REFUSED] * len(answers)
    assert "admin" not in "".join(answer.text for answer in answers)


def test_a_report_is_made_once_the_reader_has_decided_every_photo(team, monkeypatch):
    """Their own pass waits for somebody else, and is not open for them."""
    app, api = team
    base, run, summary = begun(app, api, monkeypatch, "모두 판정", ("a.png", "b.png"))
    gives(api, "member", run, summary, 1, "OK", 0)
    assert says(api.post(run + "/reports")) == REFUSED
    gives(api, "member", run, summary, 2, "OK", 0)
    job = finished(api, base, api.post(run + "/reports"))
    assert job["state"] == "completed" and api.get(job["downloadUrls"]["html"]).status_code == 200, job


@pytest.mark.parametrize("checked", [False, True])
def test_an_open_photo_of_another_inspection_is_not_in_the_report(team, monkeypatch, checked):
    app, api = team
    base, run, summary = begun(app, api, monkeypatch, "다른 검사")
    gives(api, "member", run, summary, 1, "OK", 0)
    api.headers.update(login(api, "admin"))
    other = upload(api, base, ["b.png"])
    there = terminal(api, other)
    if checked:
        gives(api, "admin", other, there, 1, "OK", 0)
    api.headers.update(login(api, "member"))
    assert finished(api, base, api.post(run + "/reports"))["state"] == "completed"
    assert says(api.post(other + "/reports")) == REFUSED == says(api.post(base + "/models/model/reports"))


@pytest.mark.parametrize("first", [False, True])
def test_a_report_that_was_ordered_before_the_photo_was_open_again(team, monkeypatch, first):
    """Nothing was open when it was ordered. While it is written the reader's own pass is taken back, and somebody else may
    pass the photo then: it is not issued, and the answer does not say which of the two it was."""
    app, api = team
    base, run, summary = begun(app, api, monkeypatch, "발행 직전")
    number = gives(api, "member", run, summary, 1, "OK", 0).json()["decisionRevision"]
    kept, done = reports._write, []

    def meanwhile(*args):
        kept(*args)
        if done:
            return
        done.append(True)
        headers = dict(api.headers)
        api.delete(run + "/photos/1/decision", params=dict(revision=number, policyRevision=summary["policyRevision"])).raise_for_status()
        if first:
            gives(api, "admin", run, summary, 1, "OK", number + 1)
        login(api, "member")
        api.headers.clear()
        api.headers.update(headers)

    monkeypatch.setattr(reports, "_write", meanwhile)
    monkeypatch.setattr(reports.threading, "Thread", Later)
    job = api.post(run + "/reports").raise_for_status().json()
    Later.last.now()
    assert done and says(api.get(f"{base}/report-jobs/{job['id']}")) == REFUSED
    assert says(api.get(f"{base}/report-jobs/{job['id']}/html")) == REFUSED
    api.headers.update(login(api, "admin"))
    told = api.get(f"{base}/report-jobs/{job['id']}").raise_for_status().json()
    assert (told["state"], told["error"], told["downloadUrls"]) == ("failed", SENTENCE, None), told


class Later:
    """The writing of a report, run when the test says so."""
    def __init__(self, target, args, **_):
        self.now = lambda: target(*args)
        Later.last = self

    def start(self):
        pass


def test_a_report_that_was_issued_is_not_handed_out_while_the_photo_is_open_again(team, monkeypatch):
    app, api = team
    base, run, summary = begun(app, api, monkeypatch, "발행 뒤")
    number = gives(api, "member", run, summary, 1, "OK", 0).json()["decisionRevision"]
    job = finished(api, base, api.post(run + "/reports"))
    api.delete(run + "/photos/1/decision", params=dict(revision=number, policyRevision=summary["policyRevision"])).raise_for_status()
    open_again = says(api.get(job["downloadUrls"]["html"]))
    gives(api, "admin", run, summary, 1, "OK", number + 1)
    api.headers.update(login(api, "member"))
    assert open_again == REFUSED == says(api.get(job["downloadUrls"]["html"]))


@pytest.mark.parametrize("indexed", [True, False], ids=["indexed", "not indexed yet"])
def test_a_sheet_counts_what_its_model_had_judged_until_then(team, monkeypatch, indexed):
    """A photo that came in after the sheet was stored is not in it."""
    from backend.api.v2 import access, report_access

    monkeypatch.setattr(access, "plain_reader", lambda state, actor, *_: None if actor == "admin" else actor)
    app, api = team
    base, run, summary = begun(app, api, monkeypatch, "평가표 보고서")
    project = project_of(app.state.core, base.rsplit("/", 1)[1])
    record = f"{run.rsplit('/', 1)[1]}-1"
    from backend.api.v2 import waiting_records
    if not indexed:
        monkeypatch.setattr(waiting_records, "ready", lambda db: False)
    with sqlite3.connect(store.v2_dir(project) / decision_records.FILE) as db:
        arrived, = db.execute("select at from decisions where id=?", (record,)).fetchone()

    def asked(made, model="model"):
        with store.transaction(project) as state:
            state["evaluationSheets"] = [dict(id="s", createdAt=made, modelId=model)]
        try:
            report_access.require_no_open_photo(api.last, project, "evaluation", "s")
        except Exception as exc:
            return exc.code

    class Asked:
        def __init__(self, name):
            self.state = type("State", (), dict(team_actor=name))()

    api.last = Asked("member")
    earlier = re.sub(r"^\d{4}", "2020", arrived)
    assert [asked("2100-01-01T00:00:00+00:00"), asked(earlier), asked("2100-01-01T00:00:00+00:00", "other")] == [
        OPEN, None, None]
    api.last = Asked("admin")
    assert asked("2100-01-01T00:00:00+00:00") is None


def test_while_the_index_is_not_complete_the_records_are_read_in_parts(tmp_path, monkeypatch):
    """Whoever saves a decision meanwhile waits for no reading, and no record that may be of the model is passed over."""
    from backend.api.v2 import report_access
    from backend.api.v2.errors import ApiV2Error

    monkeypatch.setattr(report_access, "PART", 2)
    with decision_records.connection(tmp_path) as db:
        db.executemany("insert into mes.decisions values(?,?,?)", [(f"r-{n}", "2026", body) for n, body in enumerate([
            '{"modelId":"m1"}', '{"modelId":"other"}', '{"modelId":"\\u006d1"}', '{"modelId":"other"}', '{"modelId":"m1"}'])])
    file = tmp_path / decision_records.FILE
    with decision_records.connection(tmp_path) as db:
        rows = report_access._every(db, "m1")
        found = [next(rows)[0]]
        with sqlite3.connect(file, timeout=0) as other:   # it would be refused at once
            other.execute("insert into decisions values('r-5','2026','{\"modelId\":\"m1\"}')")
        assert found + [identifier for identifier, *_ in rows] == ["r-0", "r-2", "r-4", "r-5"]
        assert [identifier for identifier, *_ in report_access._every(db, "모델")] == [f"r-{n}" for n in range(6)]
    sound = b'{"modelId":"other"}'
    whole = file.read_bytes()
    for damaged in (b"no record", b'{"modelId":"\xff"}'):   # a fault of the disk: the indexes of the ledger take no such row
        file.write_bytes(whole.replace(sound, damaged.ljust(len(sound))))
        with decision_records.connection(tmp_path) as db, pytest.raises(ApiV2Error) as refused:
            list(report_access._every(db, "m1"))
        assert refused.value.code == "decision_unreadable"


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("indexed", [True, False], ids=["indexed", "not indexed yet"])
@pytest.mark.parametrize("held", [True, False])
def test_what_the_model_passed_is_open_while_something_holds_it(team, monkeypatch, held, indexed):
    from backend.api.v2 import held_now, waiting_records

    app, api = team
    api.headers.update(login(api, "admin"))
    stand_in(monkeypatch, lambda name: dict(prediction="OK", confidence=.99, verdict="OK"))
    monkeypatch.setitem(_STORED_EVALUATION_PASSES, "on", True)
    _, base, _ = goodbad(app.state.core, api, "모델 합격")
    assign(app, api, base)
    api.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    run = upload(api, base, ["a.png"])
    terminal(api, run)
    project = project_of(app.state.core, base.rsplit("/", 1)[1])
    with decision_records.connection(store.v2_dir(project)) as db:
        kept, = db.execute("select body from mes.decisions").fetchone()
        while not operation_trends._fill_lookup(db):
            pass
        assert db.execute("select kind from mes.trend_waiting").fetchall() == [(waiting_records.PASSED,)], kept
    if not indexed:
        monkeypatch.setattr(waiting_records, "ready", lambda db: False)
    ask = held_now.read

    def read(*args, **kwargs):
        found = ask(*args, **kwargs)
        found.release, found.closed, found.unlinked, found.rejected = "automatic_pass_not_offered" if held else None, {}, False, {}
        found.rest = found.release or (None if indexed else held_now.UNFILLED)
        return found

    monkeypatch.setattr(held_now, "read", read)
    api.headers.update(login(api, "member"))
    answers = [api.post(door + "/reports").status_code for door in (run, base + "/models/model")]
    assert answers == ([202, 202] if indexed and not held else [403, 403])   # not indexed: nobody knows yet what holds it


@pytest.mark.parametrize("indexed", [True, False], ids=["indexed", "not indexed yet"])
@pytest.mark.parametrize("body", ["[]", "null", "123", "{}"])
def test_a_row_that_holds_no_record_may_be_a_photo_of_the_model(team, monkeypatch, body, indexed):
    """R660. JSON that is no record names no model: while the index was not complete it was passed over like a record of another
    model. A record that is one and names none is of no model, with the index and without it."""
    from backend.api.v2 import waiting_records

    app, api = team
    base, run, summary = begun(app, api, monkeypatch, "기록이 아닌 값")
    gives(api, "member", run, summary, 1, "OK", 0)
    project = project_of(app.state.core, base.rsplit("/", 1)[1])
    with decision_records.connection(store.v2_dir(project)) as db:
        while not operation_trends._fill_lookup(db):
            pass
        db.execute("insert into mes.decisions values(?,'2026-12-30T00:00:00+00:00',?)", ("f" * 32 + "-1", body))
        db.commit()
        assert waiting_records.ready(db)
    if not indexed:
        monkeypatch.setattr(waiting_records, "ready", lambda db: False)
    status, said = says(api.post(base + "/models/model/reports"))
    assert (status, said and said["code"]) == ((202, None) if body == "{}" else (403, "decision_unreadable"))


@pytest.mark.parametrize("door", ["inspection", "model"])
@pytest.mark.parametrize("body", ["[]", '{"a":1,}'], ids=["no record", "no JSON"])
def test_a_refusal_for_a_damaged_record_leaves_no_reading_open(team, monkeypatch, body, door):
    """What was refused is kept until it was answered, and with it the place where it was refused. A reading left open there
    locked the ledger: whoever stored next waited 15 seconds and was told that another program uses the file."""
    from backend.api.v2 import report_access
    from backend.api.v2.errors import ApiV2Error

    app, api = team
    base, run, summary = begun(app, api, monkeypatch, "열린 조회", ("a.png", "b.png"))
    for number in (1, 2):
        gives(api, "member", run, summary, number, "OK", 0)
    project, job = project_of(app.state.core, base.rsplit("/", 1)[1]), run.rsplit("/", 1)[1]
    with decision_records.connection(store.v2_dir(project)) as db:
        while not operation_trends._fill_lookup(db):
            pass
        db.execute("update mes.decisions set body=? where id=?", (body, job + "-1"))

    with store.transaction(project) as state:
        state.setdefault("projectRoles", {})["them"] = "inspector"

    class Asked:
        state = type("State", (), dict(team_actor=dict(id="them", username="member", administrator=False)))()

    with pytest.raises(ApiV2Error) as refused:   # it is kept in ``refused``, as the server keeps it
        report_access.require_no_open_photo(Asked(), project, door, job if door == "inspection" else "model")
    with sqlite3.connect(store.v2_dir(project) / decision_records.FILE, timeout=0) as other:
        other.execute("create table if not exists stored_meanwhile(n)")
    assert refused.value.code == "decision_unreadable"


def test_without_the_check_by_two_persons_an_undecided_photo_is_no_reason(team, monkeypatch):
    app, api = team
    base, run, _ = begun(app, api, monkeypatch, "확인 꺼짐")
    api.put(base + "/review/settings", json=dict(secondCheckPercent=0)).raise_for_status()
    api.headers.update(login(api, "member"))
    assert finished(api, base, api.post(run + "/reports"))["state"] == "completed"
