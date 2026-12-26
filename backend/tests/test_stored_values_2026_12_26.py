"""Read each value as a whole, without altering it or trusting the rest of a damaged pass."""
import json
import sqlite3

import pytest

from backend.api.v2 import decision_records, report_cover, stored_values as sv
from backend.tests.test_reason_of_the_photo import (
    _decisions, _edit_record, _file, _report, _run_file, inspected, server,  # noqa: F401
)

BAD = (7, "false", True, None, [], [["NG"]], {}, "x" * 10000)
CRITERION = dict(rule="stored_evaluation", facts=dict(defects=5, missed=0))
POLICY = dict(passCriterion=CRITERION, automaticPassSuspended=False, verified=True, fieldReason="held")
RECORD = dict(source="api", verdict="합격", reasons=["OK"], policy=POLICY, policyVersion="one")
RECIPE = dict(modelId="m", mode="inspection", policy=POLICY, policyState={"labels": ["good"]})
PHOTO = dict(verdict="OK", reason="OK", passCriterion=CRITERION)


@pytest.mark.parametrize("read,base,fields", [
    (sv.record, RECORD, "policy verdict modelVerdict initialVerdict reasons initialReasons policy.verified policy.fieldReason"),
    (sv.recipe, RECIPE, "policy policyState policyState.labels policy.automaticPassSuspended policy.autoOkOverride"),
    (sv.photo, PHOTO, "verdict verdictAtThreshold reason heldModelGood passCriterion passCriterion.rule"),
    (sv.evaluation, CRITERION["facts"], "defects missed misclassifiedDefects missedLocations"),
    (sv.record, RECORD, "policy.passCriterion policy.passCriterion.rule policy.passCriterion.facts policy.passCriterion.facts.missed"),
])
def test_forms(read, base, fields):
    assert not sv.marks(read(base))
    for path in fields.split():
        field = path.split(".")[-1]
        for bad in BAD:
            if field in ("verified", "heldModelGood", "automaticPassSuspended") and bad is True:
                continue
            if field in ("reasons", "initialReasons", "reason", "fieldReason") and bad in ("false", []):
                continue
            if field in ("labels",) and bad == []:
                continue
            if field == "policyState" and bad == {}:
                continue
            if field in ("misclassifiedDefects", "missedLocations", "autoOkOverride", "fieldReason",
                         "modelVerdict", "initialVerdict", "heldModelGood", "verdictAtThreshold", "reason",
                         "policy", "passCriterion", "facts", "verified", "automaticPassSuspended") and bad is None:
                continue
            if field in ("defects", "misclassifiedDefects", "missedLocations") and bad == 7:
                continue
            value = json.loads(json.dumps(base))
            parent = value
            for key in path.split(".")[:-1]:
                parent = parent[key]
            parent[field] = bad
            before = json.dumps(value)
            got = read(value)
            assert any(key == path or key.startswith(path + ".") for key in sv.marks(got)), (path, str(bad)[:30], sv.marks(got))
            assert json.dumps(value) == before
            if read is sv.record:
                assert got["verdict"] == "재검"
            if read is sv.photo:
                assert got["verdict"] == "REVIEW"
    for bad in BAD:
        read(bad)


def test_unknown_is_never_zero():
    for facts in (dict(defects=5), dict(defects=5, missed=False), dict(missed=0)):
        criterion = sv.pass_criterion(dict(passCriterion=dict(CRITERION, facts=facts, minimumDefects=5)))
        assert "기록 없음" in report_cover.stored_line(criterion)
        assert report_cover.stored_bar(criterion).text == "기록 없음"
    assert sv.record(dict(RECORD, reasons=[["?"], "NG"]))["verdict"] == "불합격"
    assert sv.photo(dict(PHOTO, verdict="NG", reason={}))["verdict"] == "NG"
    assert sv.record(dict(RECORD, reasons="model_not_ready"))["verdict"] == "재검"


def test_every_copy_keeps_the_row(inspected):
    api, project, base, run, _ = inspected
    _edit_record(project, "10.png", lambda r: dict(r, verdict="합격", reasons=["OK", {}]))
    items, rows = _decisions(api, base)
    assert items["10.png"]["verdict"] == "재검"
    assert "읽을 수 없" in rows["10.png"]["사유"]
    with sqlite3.connect(_run_file(project)) as db:
        raw = json.dumps(dict(PHOTO, reason=True))
        db.execute("update photos set result=? where id=1", (raw,))
    for suffix in ("/photos", "/rows"):
        photos = api.get(run + suffix).raise_for_status().json()["items"]
        assert len(photos) == 3 and photos[0]["verdict"] == "REVIEW"
        assert "읽을 수 없" in photos[0]["reasonMessage"]
    table = _file(api, run)
    assert len(table) == 3 and "읽을 수 없" in str(table["10.png"])
    state, page = _report(api, base, run)
    assert state == "completed" and "읽을 수 없" in page
    with sqlite3.connect(_run_file(project)) as db:
        assert db.execute("select result from photos where id=1").fetchone()[0] == raw


def test_earlier_writers():
    from backend.tests.test_earlier_records_2026_12_24 import FILES, corpus
    from collections import Counter
    found = Counter()
    total = 0
    for name in FILES:
        for kept in corpus(name):
            values = [sv.record(kept["ledger"])]
            if run := kept.get("inspection"):
                values.append(sv.recipe(run["run"]))
                values.extend(sv.photo(r["result"]) for r in run["photos"] if r["result"] is not None)
            total += len(values)
            for value in values:
                found.update(sv.marks(value))
    print(total, found)
    assert not found


def test_a_ledger_row_without_a_model_or_time_never_disappears(server, monkeypatch, tmp_path):
    from backend.api.v2 import evaluation_records, evaluation_sheets, store
    from backend.tests.test_evaluation_sheets import Item, ready

    item = Item(server, monkeypatch, tmp_path)
    ready(item)
    before = item.preview()
    assert before["conclusion"] == "expandable"
    damaged = item.add("NG", count=7, candidate=True)
    state = store.read_state(item.project)
    with decision_records.connection(store.v2_dir(item.project)) as db:
        for i, row in enumerate(damaged):
            if i == 0:
                db.execute("update mes.decisions set at=null where id=?", (row["decisionId"],))
                continue
            if i == 1:
                del row["modelId"]
            else:
                row["modelId"] = [[], {}, 1, None, ""][i - 2]
            db.execute("update mes.decisions set body=? where id=?", (json.dumps(row), row["decisionId"]))
        unread, links = [], []
        monkeypatch.setattr(evaluation_records, "PAGE", 4)
        counted = evaluation_records.read_records(db, item.project, state, "model", links, unread)
        assert len(counted) == 117 and not links
        assert {r["name"] for r in unread} == {r["name"] for r in damaged}
    with evaluation_sheets._guard:
        evaluation_sheets._shared.clear()
    after = item.preview()
    assert after["conclusion"] == "hold"
    assert after["holds"] == [dict(code="unreadable_records", count=len(damaged))]
    assert after["misses"] == before["misses"]


def test_reason_queries_read_codes_not_substrings():
    first = sv.reason_sql()
    has = sv.reason_sql(contains="'NG'")
    with sqlite3.connect(":memory:") as db:
        for reasons in (*BAD, "NG", "NG-extra", ["OK", "NG"], ["NG"], [42, "NG"], {"a": "NG"}):
            codes = sv.reason_codes(reasons)
            row = db.execute(f"select {first}, {has} from (select ? as body)", (json.dumps(dict(reasons=reasons)),)).fetchone()
            assert row == (next(iter(codes), None), "NG" in codes)
