"""The closed release at the boundary between a saved inspection and today's answer."""
import json
import re
from xml.etree import ElementTree

import pytest

from backend import release_gate
from backend.api.v2 import decision_records, inspection, operation_trends, store
from backend.assistant import runtime
from backend.tests import test_crosscheck_verdict as stand
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests import test_release_lock_answers as answers
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_queue_scale_2026_12_29 import plant  # noqa: F401
from backend.tests.test_api_v2_reports import files
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_earlier_records_2026_12_24 import corpus
from backend.tests.test_release_lock_exits import earlier  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401


@pytest.fixture(autouse=True)
def shipped(earlier):  # noqa: F811
    assert not release_gate.automatic_pass() and not release_gate.line()


def deleted(case):
    case.api.post(case.run + "/archive", json={}).raise_for_status()
    case.api.delete(case.run).raise_for_status()


def saved(case):
    listing = case.api.get(case.base + "/inspections?archive=deleted").raise_for_status().json()
    row, = listing["items"]
    assert row["deletedAt"] and row["id"] == exits.run_id(case.run)
    return row


def test_deleted_run_pass_in_current_column(reviewers, monkeypatch, earlier):  # noqa: F811
    case = earlier(exits.Case.automatic, exits.Case(reviewers, monkeypatch))
    assert case.summary["counts"] == {"OK": 1}
    earlier(deleted, case)
    row = saved(case)
    told = object.__new__(runtime.Runtime).compact(dict(labels={}), row)
    assert row["counts"] == told["counts"] == {"REVIEW": 1} and row["reviewCount"] == 1


@pytest.mark.parametrize("kind, counts", [("by_person", {"OK": 1}), ("automatic", {"REVIEW": 1})])
def test_deleted_run_counts_are_taken_off_once(reviewers, monkeypatch, earlier, kind, counts):  # noqa: F811
    """A person's pass stays one, and a deletion under this release has counted the model's pass as waiting already."""
    case = earlier(getattr(exits.Case, kind), exits.Case(reviewers, monkeypatch))
    deleted(case)
    row = saved(case)
    assert row["counts"] == counts and row["reviewCount"] == counts.get("REVIEW", 0)


def test_deleted_run_policy_has_the_same_limit(reviewers, monkeypatch, earlier):  # noqa: F811
    case = earlier(exits.Case.automatic, exits.Case(reviewers, monkeypatch))
    earlier(deleted, case)
    # The published deletion saved the inspection policy verbatim. Only its saved evidence is relevant here.
    with store.transaction(case.project) as state:
        summary = state["archivedInspections"][exits.run_id(case.run)]["summary"]
        summary["policy"]["reentryEvidence"] = answers.REENTRY.copy()
    evidence = saved(case)["policy"]["reentryEvidence"]
    assert evidence["caught"] == answers.REENTRY["caught"]
    assert evidence["additionalZeroMissDefectsNeeded"] is None
    assert evidence["notShown"] == release_gate.AUTOMATIC_PASS_CODE


def published(case):
    """Use the photo result and decision from the released server corpus, retaining this run's links and time."""
    old = corpus("2026-12-17-released")[0]
    assert old["shown"]["list"] == "합격" and old["ledger"]["humanVerdict"] is None
    with inspection.connection(case.root) as db:
        db.execute("update photos set result=? where id=1", (json.dumps(old["inspection"]["photos"][0]["result"]),))
        db.commit()
    with decision_records.connection(store.v2_dir(case.project)) as db:
        made = json.loads(db.execute("select body from mes.decisions where id=?", (case.id,)).fetchone()[0])
        row = dict(old["ledger"], **{k: made[k] for k in ("decisionId", "runId", "project", "time", "photoHash", "name")})
        db.execute("update mes.decisions set body=? where id=?", (json.dumps(row), case.id))
        operation_trends.record(db, row)


@pytest.mark.parametrize("source", ["published", "today", "human"])
def test_three_inspection_outputs(reviewers, monkeypatch, earlier, source):  # noqa: F811
    case = exits.Case(reviewers, monkeypatch)
    if source == "published":
        earlier(exits.Case.automatic, case)
        published(case)
    elif source == "today":
        case.automatic()
    else:
        case.by_person()
    expected = "합격" if source == "human" else "재검"
    assert exits.summary_count(case) == exits.pass_filter(case) == exits.removal_count(case) == expected
    assert exits._csv(case, case.run + "/results.csv", ("번호", "1"))["현재 판정"] == expected
    row, = case.api.get(case.base + "/decisions").raise_for_status().json()["items"]
    assert row["verdict"] == expected
    html, _, sheets = files(case.api, case.api.post(case.run + "/reports"))
    table = html.split("<h2>사진별 판정</h2>", 1)[1].split("</table>", 1)[0]
    headings = re.findall(r'<th scope="col">([^<]*)</th>', table)
    assert re.findall(r"<td[^>]*>(.*?)</td>", table, re.S)[headings.index("현재 판정")] == expected
    words = []
    for sheet in re.findall(r"<worksheet\b.*?</worksheet>", sheets, re.S):
        rows = ElementTree.fromstring(sheet).findall(".//{*}row")
        columns = ["".join(c.itertext()) for c in rows[0]]
        if "현재 판정" in columns and "번호" in columns:
            words.extend("".join(row[columns.index("현재 판정")].itertext()) for row in rows[1:])
    assert words == [expected]


def test_reject_reason_survives_grouping(reviewers, monkeypatch, earlier):  # noqa: F811
    from backend.api.v2 import held_now, verdicts

    case = earlier(exits.Case.automatic, exits.Case(reviewers, monkeypatch))
    exits.rejected_elsewhere(case)
    held = held_now.read(case.project, store.metadata(case.project)[0])
    assert list(held_now.waiting_models(case.project, held)) == [(case.id, verdicts.CONFLICT, 1)]
    grouped, = held_now.waiting_models(case.project, held, grouped=True)
    assert grouped[0] == case.id and grouped[2] == 1
    page = case.api.get(case.base + "/review?summary=true").raise_for_status().json()
    shown, = [item for item in page["items"] if item["id"].endswith(case.id)]
    assert shown.get("reason") == grouped[1]
    assert grouped[1] == verdicts.CONFLICT


def test_candidate_remains_after_removal_and_the_suspicious_photo_is_first(reviewers, monkeypatch):  # noqa: F811
    case = exits.Case(reviewers, monkeypatch)
    stand.stand_in(monkeypatch, lambda name: stand.held_pass(name) if name.startswith("a") else
                   dict(prediction="NG", confidence=.8, verdict="REVIEW", reason="low_confidence"))
    run = stand.upload(case.api, case.base, ["a.png", "b.png"])
    assert stand.terminal(case.api, run)["reviewCount"] == 2
    for change in ("as inspected", "designation taken back", "model deleted"):
        if change == "designation taken back":
            case.settings(activeModelId=None)
        if change == "model deleted":
            with store.transaction(case.project) as state:
                state["jobs"]["model"]["deletedAt"] = "2026-12-30T00:00:00Z"
        rows = case.api.get(run + "/photos?current=true&verdict=REVIEW&order=defect").raise_for_status().json()
        assert [row["name"] for row in rows["items"]] == ["b.png", "a.png"], change
        queue = case.api.get(case.base + "/review").raise_for_status().json()["items"]
        assert sorted(item["id"] for item in queue) == [f"inspection/{exits.run_id(run)}-{n}" for n in (1, 2)], change


def test_twenty_thousand_wait_once(plant):  # noqa: F811
    """A ledger and placeholder files, no engine or real photographs. Read the API and the underlying list."""
    from backend.tests import test_queue_scale_2026_12_29 as scale

    numbers = range(1, 20_001)
    scale.files(plant, *numbers)
    scale.write(plant, (scale.photo(n, "재검", modelVerdict="REVIEW", reasons=["pass_candidate_held"],
                                    modelWouldPass=True, defectScore=.01) for n in numbers))
    page = plant.api.get(plant.base + "/review?summary=true").raise_for_status().json()
    assert page["counts"]["inspection"] == 20_000
    found = [item["id"] for item in scale.listed(plant) if item["kind"] == "inspection"]
    assert len(found) == 20_000 and set(found) == {f"inspection/{scale.RUN}-{n}" for n in numbers}


def test_approval_card_count_includes_previous_pass(reviewers, monkeypatch, earlier):  # noqa: F811
    from backend.assistant.operation_preview import operation_preview

    case = earlier(exits.Case.automatic, exits.Case(reviewers, monkeypatch))
    assert case.api.get(case.run).raise_for_status().json()["reviewCount"] == 1
    app = case.api.app
    user = next(user for user in app.state.accounts.users() if user["username"] == "admin")
    target = dict(project_id=case.base.rsplit("/", 1)[1], jid=exits.run_id(case.run))
    card = operation_preview(app.state.core, user, "archive_inspection", target)["inspection"]
    assert card["processed"] == 1
    assert card["reviewCount"] == 1


def queued_opening(case, earlier):  # noqa: F811
    """The same transition an earlier rule made when the evidence reached its target."""
    from backend.api.v2 import field_evidence
    from backend.tests.test_field_evidence import config

    rule = dict(config("model"), watchHeld=None, driftHeld=False)
    before = field_evidence.empty()
    after = dict(before, caught=500)
    notice = dict(type="field_gate_opened", time="2026-12-15T00:00:00Z", modelId="model",
                  decisionId="r-1", runId="r", rowId="1", gate=earlier(field_evidence.permission, rule, after),
                  previousGate=earlier(field_evidence.permission, rule, before))
    assert notice["gate"]["verified"] and notice["previousGate"]["additionalZeroMissDefectsNeeded"] > 0
    with decision_records.connection(case.receiver.directory) as db:
        field_evidence._queue_field_notice(db, rule["key"], notice)
    return rule


def test_in_flight_gate_notice_under_the_lock(reviewers, monkeypatch, earlier):  # noqa: F811
    case = exits.Case(reviewers, monkeypatch)
    queued_opening(case, earlier)
    assert case.receiver.queued()[0]["type"] == "field_gate_opened"
    case.receiver.deliver(due=True)
    event, = [event for event in case.receiver.sent if event["type"] == "field_gate_opened"]
    assert event["history"] is True and event["message"] == release_gate.AUTOMATIC_PASS_MESSAGE
    assert event["time"] == "2026-12-15T00:00:00Z"
    assert event["gate"]["reviewAllNormal"] and event["gate"]["reason"] == release_gate.AUTOMATIC_PASS_CODE
    assert not event["gate"]["verified"]
    for gate in (event["gate"], event["previousGate"]):
        assert gate["additionalZeroMissDefectsNeeded"] is None and gate["notShown"] == release_gate.AUTOMATIC_PASS_CODE


@pytest.mark.parametrize("missed", [False, True])
def test_home_gate_notice_under_the_lock(reviewers, monkeypatch, earlier, missed):  # noqa: F811
    """The opening of an earlier version is not told beside the hold; a miss is, and it does not call the gate open."""
    from backend.api.v2 import field_evidence

    case = exits.Case(reviewers, monkeypatch)
    rule = queued_opening(case, earlier)
    if missed:
        count = dict(field_evidence.empty(), caught=500, missed=1)
        gate = earlier(field_evidence.permission, rule, count)
        assert not gate["reviewAllNormal"]
        with decision_records.connection(case.receiver.directory) as db:
            field_evidence._queue_field_notice(db, rule["key"], dict(
                type="field_pass_miss", time="2026-12-16T00:00:00Z", modelId="model", decisionId="r-1", runId="r", rowId="1",
                gate=gate, previousGate=gate))
    monkeypatch.setattr(inspection, "run_policy", lambda *_: dict(
        normalLabel="OK", automaticPassSuspended=True, fieldConfig=rule, fieldReason=release_gate.AUTOMATIC_PASS_CODE))
    home, = [item for item in case.api.get("/api/v2/home").raise_for_status().json()["items"]
             if item["projectId"] == case.project["id"]]
    assert home["automaticPassHeld"] is True
    notice = home["latestFieldNotice"] or {}
    assert notice.get("type") != "field_gate_opened"
    if missed:
        assert notice["type"] == "field_pass_miss"
        assert notice["gate"]["reviewAllNormal"] and notice["previousGate"]["reviewAllNormal"]


def test_candidates_on_both_sides_of_one_failed_photo(reviewers, monkeypatch):  # noqa: F811
    case = exits.Case(reviewers, monkeypatch)

    def answer(name):
        if name == "middle.png":
            raise RuntimeError("inference failed")
        return stand.held_pass(name)

    stand.stand_in(monkeypatch, answer)
    run = stand.upload(case.api, case.base, ["first.png", "middle.png", "third.png"])
    summary = stand.terminal(case.api, run)
    assert summary["counts"] == {"REVIEW": 3}
    assert stand.rows(case.api, run)["middle.png"][1] == "processing_failed"
    queue = case.api.get(case.base + "/review").raise_for_status().json()["items"]
    ids = [row["id"] for row in queue]
    for n in (1, 3):
        assert ids.count(f"inspection/{exits.run_id(run)}-{n}") == 1


class MissingKeyButton(Exception):
    pass


@pytest.mark.xfail(strict=True, raises=MissingKeyButton,
                   reason="관리자 설명서대로 장비를 연결하려 해도 안내한 키 발급 버튼이 없습니다.")
def test_administrator_is_not_sent_to_a_missing_button():
    from pathlib import Path

    manual = (Path(__file__).resolve().parents[2] / "docs/manual/administrator.md").read_text(encoding="utf-8")
    section = manual.split("## 4. 라인 키와 장비 연결", 1)[1].split("\n## ", 1)[0]
    assert release_gate.LINE_MESSAGE in section
    if "해당 서버의 프로젝트에서 키를 발급하십시오." in section and "`키 발급`을 누릅니다" in section:
        raise MissingKeyButton("키 발급")


def test_miss_of_an_already_released_part_is_still_announced(tmp_path, monkeypatch, earlier):  # noqa: F811
    from backend.tests import test_release_lock_pass as field

    def unsampled(ledger):
        ledger.seed(field.NEEDED)
        with decision_records.connection(ledger.directory) as db:
            for i in range(40):
                item = field.inspect(db, ledger.config, f"p{i:03}", group=f"new-{i}", passed=True, score=.1)
                if item["fieldAssignment"]["stream"] == "unsampled":
                    assert item["fieldAssignment"]["automaticPass"]
                    return item
        pytest.fail("no unsampled photo")

    def reject(ledger, item):
        with decision_records.connection(ledger.directory) as db:
            field.confirm(db, item, "NG")
        saved = ledger.kept()
        assert saved.field["observedPassMiss"] and saved.field["missed"] == 1
        assert saved.gate["reason"] == "unmeasured_pass_miss"
        return [json.loads(body)["type"] for body, in saved.queue if json.loads(body).get("decisionId") == item["decisionId"]]

    for locked in (False, True):
        with monkeypatch.context() as one:
            ledger = field.Ledger(tmp_path / str(locked), one, None)
            ledger.config["percent"] = 5
            item = earlier(unsampled, ledger)
            events = reject(ledger, item) if locked else earlier(reject, ledger, item)
            assert "field_pass_miss" in events
