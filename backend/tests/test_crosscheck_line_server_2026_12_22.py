"""Server-side evidence for the line PC cross-check. No network receiver or real model."""
import json
import sqlite3
import threading
import time

import pytest

from backend.api.v2 import decision_records, designation, line_inference, store
from backend.tests.test_api_v2 import png, server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import goodbad
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: F401  (fixtures)
from backend.tests.test_line_answers_2026_12_22 import outputs, sender  # noqa: F401  (fixture)
from backend.tests.test_line_prerequisites_2026_12_22 import own_pass  # noqa: F401  (fixture)
from backend.tests.test_operating_model import named_files
from backend.tests.test_team_server import login, team  # noqa: F401

pytestmark = pytest.mark.usefixtures("line_passes")  # the pass path, which the product does not release yet


class Finding(AssertionError):
    pass


def finding(reason):
    return pytest.mark.xfail(strict=True, raises=Finding, reason=reason)


def require(condition, evidence):
    if not condition:
        raise Finding(str(evidence))


@pytest.fixture
def line_site(team, monkeypatch):
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "라인 판정 확인")
    keys = [api.post(base + "/inference-keys", json={"name": title}).raise_for_status().json()
            for title in ("첫 번째", "두 번째")]
    api.cookies.clear()
    monkeypatch.setattr(designation, "stored_pass_facts", lambda *_: {"defects": 100, "missed": 0, "split": "test"})

    def send(request, *, part="P", image=0, key=0, **params):
        return api.post(base + "/models/operating/infer",
                        headers={"Authorization": "Bearer " + keys[key]["key"], "Idempotency-Key": request},
                        files={"file": ("part.png", png(dot=image), "image/png")}, params=dict(partId=part, **params))

    return send, project, keys


def good(request, project, model_id, *args):
    return dict(verdict="합격", modelVerdict="OK", reasons=["OK"], **named_files(project, model_id))


def bad(*args):
    return dict(verdict="불합격", modelVerdict="NG", reasons=["NG"])


def ledger(project):
    with decision_records.connection(store.v2_dir(project)) as db:
        return [json.loads(row[0]) for row in db.execute("select body from mes.decisions")]


@pytest.mark.usefixtures("opened_release")
def test_expired_before_commit(line_site, monkeypatch):
    send, project, _ = line_site

    def slow(*args):
        time.sleep(.05)
        return good(*args)

    monkeypatch.setattr(line_inference, "evaluate", slow)
    answer = send("expired", remainingMs=1).raise_for_status().json()
    item, = ledger(project)
    assert answer["decisionId"] == item["decisionId"]
    require("합격" not in (item["verdict"], answer["verdict"]), (item["verdict"], answer["verdict"]))


@pytest.mark.usefixtures("opened_release")
def test_line_key_change_does_not_replay_previous_pass(line_site, monkeypatch):
    send, project, keys = line_site
    monkeypatch.setattr(line_inference, "evaluate", good)
    first = send("same-1-1").raise_for_status().json()
    assert first["verdict"] == "합격"
    monkeypatch.setattr(line_inference, "_PROCESS_INSTANCE", "after-restart")
    monkeypatch.setattr(line_inference, "evaluate", bad)
    assert send("same-1-1", part="Q", key=1).status_code == 409
    assert send("same-1-1", image=1, key=1).status_code == 409
    other = send("same-1-1", key=1)
    if other.status_code == 409:
        require(other.json()["code"] == "idempotency_conflict", other.text)
        return
    reply = other.raise_for_status().json()
    require(reply["verdict"] != "합격" or reply["decisionId"] != first["decisionId"],
            (keys[0]["id"] != keys[1]["id"], len(ledger(project))))


@pytest.mark.usefixtures("opened_release")
@finding("X19, not in this round: a new request for the same physical code can pass over an unresolved reject. It needs the "
         "origin of the number, which comes with the part identity work after the line branches are merged")
def test_new_exposure_same_code(line_site, monkeypatch):
    send, project, _ = line_site
    monkeypatch.setattr(line_inference, "evaluate", bad)
    first = send("first").raise_for_status().json()
    assert first["verdict"] == "불합격" and first["partId"] == "P"
    monkeypatch.setattr(line_inference, "evaluate", good)
    again = send("second", image=1).raise_for_status().json()
    assert again["partId"] == first["partId"] and again["photoHash"] != first["photoHash"]
    require(again["verdict"] != "합격", [m["verdict"] for m in ledger(project)])


@pytest.mark.usefixtures("opened_release")
def test_restart_after_detecting_reject(line_site, monkeypatch):
    send, project, _ = line_site
    seen = []

    def interrupted(project, item, *args, **kwargs):
        seen.append(item["verdict"])
        raise OSError("storage interrupted")

    with monkeypatch.context() as fail:
        fail.setattr(line_inference, "evaluate", bad)
        fail.setattr(line_inference, "record_line", interrupted)
        try:
            response = send("interrupted")
        except OSError:
            pass
        else:
            assert response.status_code >= 500
    assert seen == ["불합격"]
    monkeypatch.setattr(line_inference, "_PROCESS_INSTANCE", "after-restart")
    monkeypatch.setattr(line_inference, "evaluate", good)
    reply = send("interrupted").raise_for_status().json()
    require(reply["verdict"] != "합격" and any(m.get("modelVerdict") == "NG" for m in ledger(project)),
            (reply["verdict"], [m["verdict"] for m in ledger(project)]))


@pytest.mark.usefixtures("opened_release")
def test_timeout_keeps_late_reject_evidence(line_site, monkeypatch):
    send, project, _ = line_site
    release, completed = threading.Event(), threading.Event()

    def slow(*args):
        assert release.wait(5)
        completed.set()
        return bad()

    monkeypatch.setattr(line_inference, "evaluate", slow)
    try:
        # Allow admission to finish. The release event keeps scoring open until the request times out.
        answer = send("late", timeoutSeconds=1).raise_for_status().json()
        assert answer["verdict"] == "재검" and answer["reasons"] == ["timeout"]
    finally:
        release.set()
        assert line_inference._slot.acquire(timeout=5)
        line_inference._slot.release()
    assert completed.is_set()
    require(any(m.get("modelVerdict") == "NG" for m in ledger(project)),
            [(m["verdict"], m.get("modelVerdict")) for m in ledger(project)])


@pytest.mark.usefixtures("opened_release")
def test_a_pass_the_ledger_holds_never_leaves_also_as_the_first_answer(line_site, monkeypatch):
    """R85: a reject that nobody can link to its photo holds every pass of the project. The line hears the same word."""
    send, project, _ = line_site
    monkeypatch.setattr(line_inference, "evaluate", good)
    assert send("before").raise_for_status().json()["verdict"] == "합격"
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("insert into mes.unlinked_words values(?,?,1,'other.png','picture','2026-12-23T00:00:00+00:00')",
                   ("f" * 32 + "-1", "f" * 32))
    first = send("after", part="Q", image=1).raise_for_status().json()
    assert (first["verdict"], first["reasons"]) == ("재검", ["unlinked_reject"]) and first["changedAfterFirstReply"] is None
    # The line was told of the first pass. Of the second it was told a re-check from the start, so nothing changed after it.
    for request, part, image, told in (("before", "P", 0, "합격"), ("after", "Q", 1, None)):
        again = send(request, part=part, image=image).raise_for_status().json()
        assert (again["verdict"], again["reasons"], again["partId"]) == ("재검", ["unlinked_reject"], part)
        assert (again["changedAfterFirstReply"] or {}).get("firstVerdict") == told
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("delete from mes.unlinked_words")
    # The line was told a re-check for this part, and hears no pass for it again without a person (``keep_refusal``), also when
    # the reason has gone. The ledger keeps what was answered first.
    third = send("before").raise_for_status().json()
    assert (third["verdict"], third["reasons"]) == ("재검", ["unlinked_reject"])
    kept, = [row for row in ledger(project) if row["decisionId"] == third["decisionId"]]
    assert (kept["verdict"], kept["passStopped"]["reason"]) == ("합격", "unlinked_reject")


@pytest.mark.usefixtures("opened_release")
@finding("R211, open: every exit says re-check for a pass that the line was refused later, and the work list reads the stored word, "
         "so nobody is asked to end it")
def test_a_pass_the_line_was_refused_later_is_in_somebodys_work_list(sender):  # noqa: F811
    api, base, project, infer, _ = sender

    def asked(answer):
        rows = api.get(base + "/review?limit=500").raise_for_status().json()["items"]
        return any(row["id"].endswith(answer["decisionId"]) for row in rows)

    assert asked(infer("held", capture="unproven").raise_for_status().json())   # a stored re-check of the same line is
    first = infer("part").raise_for_status().json()
    assert first["verdict"] == "합격" and not asked(first)
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("insert into mes.unlinked_words values(?,?,1,'other.png','picture','2026-12-23T00:00:00+00:00')",
                   ("f" * 32 + "-1", "f" * 32))
    assert infer("part").raise_for_status().json()["verdict"] == "재검"
    assert outputs(api, base, first["decisionId"]) == ("재검", "재검")
    require(asked(first), "in nobody's list")


def test_webhook_retry_after_reject(tmp_path, monkeypatch):
    from backend.tests.test_waiting_pass_outputs_2026_12_22 import around, inspected_photo

    tmp_path = around(tmp_path)   # no pass is sent for a ledger without its project
    sent = []

    def receiver(url, data, headers):
        sent.append(json.loads(data)["verdict"])
        return 503 if len(sent) == 1 else 200

    monkeypatch.setattr(decision_records.webhook_transport, "post", receiver)
    said = dict(pid=1, revision=1, event="decision", previous=None, decision="OK", actor="first", at="2026-01-01T00:00:00+00:00")
    item = dict(decisionId="one-1", runId="one", rowId=1, source="run", time="2026-01-01T00:00:00+00:00", verdict="합격",
                humanVerdict="OK", pixels="p", overrideHistory=[said])   # a person's pass is only sent with who gave it
    inspected_photo(tmp_path, "one")   # a pass is only sent while its photo can be read
    with decision_records.connection(tmp_path) as db:
        db.execute("insert into mes.hook values(1,'https://localhost','fixture')")
        decision_records.save(db, item)
    decision_records.deliver(tmp_path)
    with decision_records.connection(tmp_path) as db:
        decision_records.save(db, dict(item, verdict="불합격", humanVerdict="NG",
                                       overrideHistory=[said, dict(said, revision=2, previous="OK", decision="NG")]))
        db.execute("update mes.outbox set due=? where attempts=1", (time.time() + 30,))
    decision_records.deliver(tmp_path)
    with decision_records.connection(tmp_path) as db:
        db.execute("update mes.outbox set due=0")
    decision_records.deliver(tmp_path)
    assert sent[:2] == ["합격", "불합격"]
    require("합격" not in sent[2:], sent)
