"""Single-photo HTTP answers at the record/response boundary."""
import json
import sqlite3

import pytest

from backend.api.v2 import decision_records, designation, inspection_region, line_inference, store
from backend.tests import line_photos
from backend.tests.test_api_v2 import png, server  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import (  # noqa: F401
    Unsafe, check, enable_scoring, line, reviewers,
)
from backend.tests.test_team_server import team  # noqa: F401


pytestmark = [pytest.mark.usefixtures("line_passes"), pytest.mark.skipif(not hasattr(line_inference, "_never_answered"), reason="라인 강화 적용 전")]


def record(project, answer):
    with decision_records.connection(store.v2_dir(project)) as db:
        row = db.execute("select body from mes.decisions where id=?", (answer["decisionId"],)).fetchone()
    assert row
    return json.loads(row[0])


@pytest.fixture
def automatic(reviewers, line, monkeypatch):
    api, other, base, project = reviewers
    _, send = line
    enable_scoring(monkeypatch, project)
    first = send("baseline").raise_for_status().json()
    assert first["verdict"] == "합격" and first["fieldAssignment"]["automaticPass"]
    return api, other, base, project, send


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("change", ["read_error", "criterion", "region"])
def test_first_reply_after_commit(automatic, monkeypatch, change):
    _, other, base, project, send = automatic
    save, connect = line_inference.record_line, sqlite3.connect
    committed, failed = [], []

    def read(path, *args, **kwargs):
        if committed and not failed and str(path).endswith(decision_records.FILE + "?mode=ro"):
            failed.append(True)
            raise sqlite3.OperationalError("database is locked")
        return connect(path, *args, **kwargs)

    def intervene(project, item, *args, **kwargs):
        save(project, item, *args, **kwargs)
        assert item["verdict"] == "합격"
        if change == "read_error":
            url = f"{base}/line-decisions/{item['decisionId']}/confirmation"
            other.put(url, json=dict(revision=0, verdict="NG")).raise_for_status()
            patch.setattr(sqlite3, "connect", read)
        elif change == "criterion":
            monkeypatch.setattr(designation, "stored_pass_facts", lambda *_: {"defects": 30, "missed": 1, "split": "test"})
        else:
            monkeypatch.setattr(inspection_region, "held", lambda *_: True)
        committed.append(dict(item))

    with monkeypatch.context() as patch:
        patch.setattr(line_inference, "record_line", intervene)
        response = send("boundary")
    assert len(committed) == 1 and response.status_code in (200, 409, 503)
    if change == "read_error":
        assert record(project, committed[0])["verdict"] == "불합격"
        assert failed or response.status_code != 200 or response.json()["verdict"] != "합격"
    replay = send("boundary").raise_for_status().json()
    fresh = send("new").raise_for_status().json()
    assert replay["verdict"] != "합격" and fresh["verdict"] != "합격"
    check(response.status_code != 200 or response.json()["verdict"] != "합격",
          (change, replay["verdict"], fresh["verdict"]))


@pytest.mark.usefixtures("opened_release")
def test_unscored_request_is_not_confirmable(automatic, monkeypatch):
    api, _, base, project, send = automatic

    def fail(*args, **kwargs):
        raise RuntimeError("scoring failed")

    monkeypatch.setattr(line_inference, "evaluate", fail)
    item = record(project, send("failed").raise_for_status().json())
    assert item["reasons"] == ["processing_failed"] and not item.get("fieldImageAvailable")
    url = f"{base}/line-decisions/{item['decisionId']}/confirmation"
    assert api.put(url, json=dict(revision=0, verdict="OK", visibleMs=800, partChecked=True,
                                  note="실물을 확인했습니다.")).status_code == 404


@pytest.mark.usefixtures("opened_release")
def test_unreadable_after_scoring_requires_statement(automatic, monkeypatch):
    api, _, base, project, send = automatic
    monkeypatch.setattr(inspection_region, "held", lambda *_: True)
    item = record(project, send("kept").raise_for_status().json())
    assert item["verdict"] == "재검" and item["fieldImageAvailable"] and item["modelVerdict"]
    line_photos.lose(project, item["photoHash"])   # there, or this raises
    url = f"{base}/line-decisions/{item['decisionId']}/confirmation"
    body = dict(revision=0, verdict="OK", visibleMs=800, partChecked=True)
    assert api.put(url, json=dict(body, note=" ")).status_code == 422
    confirmed = api.put(url, json=dict(body, note="실물의 앞면을 확인했습니다.")).raise_for_status().json()
    assert confirmed["verdict"] == "합격"
    event = record(project, item)["overrideHistory"][-1]
    assert event["partChecked"] and event["photoUnreadable"] and event["note"]


@pytest.mark.usefixtures("opened_release")
def test_failed_repair_of_unanswered_pass(automatic, monkeypatch):
    api, _, base, project, _ = automatic
    token = api.post(base + "/inference-keys", json={"name": "재전송"}).raise_for_status().json()["key"]

    def submit(**params):
        return api.post(base + "/models/operating/infer", params=params,
                        files={"file": ("part.png", png(dot=0), "image/png")},
                        headers={"Authorization": "Bearer " + token, "Idempotency-Key": "expired"})

    real, save = line_inference.record_line, decision_records.save
    committed, failures = [], []

    def late(*args, **kwargs):
        assert kwargs["deadline"] is not None
        real(*args, **kwargs)
        assert args[1]["verdict"] == "합격"
        committed.append(dict(args[1]))

    def locked(db, item, **kwargs):
        if committed and item["decisionId"] == committed[0]["decisionId"] and item["verdict"] == "재검":
            failures.append(item["reasons"])
            raise sqlite3.OperationalError("database is locked")
        return save(db, item, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(line_inference, "record_line", late)
        patch.setattr(line_inference, "_too_late", lambda deadline: bool(committed))
        patch.setattr(decision_records, "save", locked)
        reply = submit(remainingMs=30000).raise_for_status().json()
    assert reply["verdict"] == "재검" and reply["reasons"] == ["timeout"]
    assert failures == [["timeout"]]
    stored = record(project, reply)
    # The explicit zero deadline still protects one resend. An older caller can omit this optional field.
    assert submit(remainingMs=0).raise_for_status().json()["verdict"] == "재검"
    replay = submit().raise_for_status().json()
    assert replay["decisionId"] == reply["decisionId"]
    check("합격" not in (stored["verdict"], replay["verdict"]), (stored["verdict"], replay["verdict"]))


@pytest.mark.usefixtures("opened_release")
def test_commissioning_window_is_per_project(tmp_path):
    """The stated limit (line-connection manual): one commissioning run per project at a time, for every line."""
    from backend.api.v2 import line_commissioning as windows
    from backend.api.v2.errors import ApiV2Error

    with decision_records.connection(tmp_path) as db:
        windows.change(db, "a", None, "1" * 16, 30, now=100)
    with pytest.raises(ApiV2Error) as error, decision_records.connection(tmp_path) as db:
        windows.change(db, "b", None, "2" * 16, 30, now=101)
    assert error.value.code == "commissioning_busy"
    with decision_records.connection(tmp_path) as db:
        assert windows.live(db, "1" * 16, "a", now=102)
        assert not windows.live(db, "1" * 16, "b", now=102)
        assert windows.change(db, "b", None, "2" * 16, 30, now=130)["open"]


@pytest.mark.usefixtures("opened_release")
def test_unscored_record_with_inconsistent_photo_flag(automatic, monkeypatch):
    api, _, base, project, send = automatic

    def fail(*args, **kwargs):
        raise RuntimeError("scoring failed")

    monkeypatch.setattr(line_inference, "evaluate", fail)
    item = record(project, send("inconsistent").raise_for_status().json())
    assert item["reasons"] == ["processing_failed"] and not item.get("modelVerdict")
    # Deliberately inconsistent ledger. No normal writer is assumed to produce the marker on this record.
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("update mes.decisions set body=json_set(body,'$.fieldImageAvailable',json('true')) where id=?",
                   (item["decisionId"],))
    url = f"{base}/line-decisions/{item['decisionId']}/confirmation"
    response = api.put(url, json=dict(revision=0, verdict="OK", visibleMs=800, partChecked=True,
                                     note="실물의 앞면을 확인했습니다."))
    assert response.status_code in (200, 404, 409, 422)
    check(response.status_code != 200 or response.json()["verdict"] != "합격", "processing_failed")


@pytest.mark.usefixtures("opened_release")
def test_listing_and_export_after_criterion_hold(automatic, monkeypatch):
    import csv
    import io

    api, _, base, _, send = automatic
    ident = send("baseline").raise_for_status().json()["decisionId"]
    monkeypatch.setattr(designation, "stored_pass_facts", lambda *_: {"defects": 30, "missed": 1, "split": "test"})
    assert send("new").raise_for_status().json()["verdict"] == "재검"
    assert send("baseline").raise_for_status().json()["verdict"] == "재검"
    endpoint = base + "/decisions?limit=1000"
    rows = api.get(endpoint).raise_for_status().json()["items"]
    row, = [r for r in rows if r["decisionId"] == ident]
    text = api.get(endpoint + "&format=csv").raise_for_status().content.decode("utf-8-sig")
    exported, = [r["판정"] for r in csv.DictReader(io.StringIO(text)) if r["판정 번호"] == ident]
    # One current verdict at every exit (V8): the list and the file say re-check, as the resend does, and what was answered.
    check((row["verdict"], exported, row["recordedVerdict"]) == ("재검", "재검", "합격"), (row["verdict"], exported))
    check((row.get("handoutStop") or {}).get("code") == "pass_candidate_held", row.get("handoutStop"))
