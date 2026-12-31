"""Read each value as a whole, without altering it or trusting the rest of a damaged pass."""
from contextlib import closing
import json
import sqlite3

import pytest

from backend.api.v2 import decision_records, report_cover, stored_values as sv
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401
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


@pytest.mark.usefixtures("opened_release")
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


def test_damaged_photos_and_records_between_readable_neighbours(inspected):
    """One read of each door for a whole table, including scalar roots of a photo."""
    import csv
    import io
    from backend.api.v2 import store

    api, project, base, run, _ = inspected
    counts = [dict(defects=30), dict(missed=0), *(dict(defects=30, missed=x) for x in BAD if type(x) is not int)]
    criteria = [dict(rule=x) for x in BAD] + [dict(rule="stored_evaluation", facts=x) for x in counts]
    policies = [dict(passCriterion=x) for x in criteria]
    policies += [dict(automaticPassSuspended=x) for x in BAD if x is not None and type(x) is not bool]
    policies += [dict(autoOkOverride=x) for x in BAD if x is not None]
    records = [dict(policy=x) for x in (*BAD, *policies)]
    records += [dict(verdict=x) for x in BAD]
    records += [dict(reasons=x) for x in BAD if x not in ("false", [])]
    with decision_records.connection(store.v2_dir(project)) as db:
        at, raw = db.execute("select at,body from mes.decisions order by id limit 1").fetchone()
        original = dict(json.loads(raw), verdict="합격", reasons=["OK"])
        for index, changes in enumerate(records):
            name = f"extra-{index}"
            body = dict(original, decisionId=name, name=name)
            body.update(changes)
            db.execute("insert into mes.decisions values(?,?,?)", (name, at, json.dumps(body)))
    page = base + "/decisions?limit=1000&format="
    items = api.get(page + "json").raise_for_status().json()["items"]
    lines = [json.loads(line) for line in api.get(page + "jsonl").raise_for_status().text.splitlines()]
    data = api.get(page + "csv").raise_for_status().content.decode("utf-8-sig")
    table = list(csv.DictReader(io.StringIO(data)))
    assert len(items) == len(lines) == len(table) == len(records) + 3
    for item in items + lines:
        if item["name"].startswith("extra-"):
            assert item["verdict"] == "재검" and sv.UNREADABLE in item["reasons"], item["name"]
    assert sum(sv.MESSAGE in row["사유"] for row in table) == len(records)

    photos = [*BAD, *(dict(PHOTO, verdict=x) for x in BAD), *(dict(PHOTO, passCriterion=x) for x in criteria)]
    photos += [dict(PHOTO, reason=x) for x in BAD if x is not None and x != "false"]
    with sqlite3.connect(_run_file(project)) as db:
        db.executemany("insert into photos(id,name,result) values(?,?,?)",
                       ((i, f"extra-{i}.png", json.dumps(p)) for i, p in enumerate(photos, 4)))
        # Stand in for the last writer before the one-time result check.
        db.execute("drop index unreadable_result_ids")
    total = len(photos) + 3
    for suffix in ("/photos", "/rows", "/photos?current=true&verdict=REVIEW"):
        rows = api.get(run + suffix).raise_for_status().json()["items"]
        assert len(rows) == total
        assert all(r["verdict"] == "REVIEW" and r["reasonMessage"] == sv.MESSAGE for r in rows[3:])
    summary = api.get(run).raise_for_status().json()
    assert summary["processed"] == total == summary["reviewCount"] == summary["counts"]["REVIEW"]
    assert sum(sv.MESSAGE in str(row) for row in _file(api, run).values()) == len(photos)
    state, page = _report(api, base, run)
    assert state == "completed" and page.count(sv.MESSAGE) >= len(photos)


def test_a_non_number_cannot_open_a_rule_or_supply_progress():
    from backend.api.v2 import designation

    state = dict(photoLabels=[], activeModelId="m")
    detection = dict(defectivePhotos=100, photosWithMatchedDefect=100)
    assert designation.summarize({"task": "detection"}, state, detection)["missed"] == 0
    for x in (*BAD, False):
        if type(x) is not int:
            raw = dict(detection, passEvidence=dict(falsePasses=x))
            assert designation.summarize({"task": "detection"}, state, raw) is None
        assert designation.pass_criterion(state, "m", dict(defects=100, missed=x))["rule"] == "held"


def compared(project):
    """The comparison that a reader or the follow-up loop asked for has ended."""
    from backend.api.v2 import carried
    from backend.tests.test_crosscheck_paths import until

    if not carried.ready(project):
        carried.compare(project)
        until(lambda: carried.ready(project), 60)
    assert carried.idle(60)


def test_a_confirmed_pass_requires_both_originals(reviewers, monkeypatch):
    from backend.api.v2 import carried
    from backend.tests.test_one_verdict_at_every_exit import Case

    case = Case(reviewers, monkeypatch).by_person()

    def ledger():
        return case.api.get(case.base + "/decisions").raise_for_status().json()["items"][0]

    from backend.tests.test_crosscheck_paths import today

    def counts():
        daily = today(case.api, case.base)
        trends = case.api.get(case.base + "/operation-trends").raise_for_status().json()["totals"]
        selected = case.api.get(case.base + "/decision-search", params={"verdict": "합격"}).raise_for_status().json()
        status = case.api.get(case.run).raise_for_status().json()
        return daily["passed"], trends["passed"], len(selected["items"]), status["counts"].get("OK", 0)

    assert ledger()["verdict"] == "합격"
    assert counts() == (1, 1, 1, 1)
    with sqlite3.connect(case.root / "run.sqlite") as db:
        original, = db.execute("select result from photos where id=1").fetchone()
        raw = json.dumps(dict(json.loads(original), reason={"name": "OK"}))
        db.execute("update photos set result=? where id=1", (raw,))
    # R796, by the coordinator's ruling of 2026-12-31. Until then the four counts stayed (1, 1, 1, 1) after the list had met the
    # damaged result, and the search kept its hit. Each handout, including the body of a search hit, reads the original at once;
    # the sums follow once the comparison that the first of them began has ended.
    hit = case.api.get(case.base + "/decision-search", params={"verdict": "합격"}).raise_for_status().json()
    assert hit["items"][0]["verdict"] == "재검"
    assert ledger()["verdict"] == "재검"
    compared(case.project)
    assert counts() == (0, 0, 0, 0)
    with sqlite3.connect(case.root / "run.sqlite") as db:
        assert db.execute("select result from photos where id=1").fetchone()[0] == raw
        db.execute("update photos set result=? where id=1", (original,))
    carried.look_at_inspections(case.project)
    compared(case.project)
    assert counts() == (1, 1, 1, 1)
    with sqlite3.connect(case.root / "run.sqlite") as db:
        spec, = db.execute("select spec from run").fetchone()
        db.execute("update run set spec=json_set(spec,'$.policyState.labels',7)")
    assert counts() == (1, 1, 1, 0)
    assert ledger()["verdict"] == "재검"
    carried.look_at_inspections(case.project)
    compared(case.project)
    assert counts() == (0, 0, 0, 0)   # R796 again: the settings are damaged instead of the result
    for word, number in (("OK", 0), ("REVIEW", 1)):
        rows = case.api.get(case.run + "/photos", params=dict(current=True, verdict=word)).raise_for_status().json()
        assert rows["total"] == len(rows["items"]) == number
    with sqlite3.connect(case.root / "run.sqlite") as db:
        db.execute("update run set spec=?", (spec,))
    carried.look_at_inspections(case.project)   # the settings can be read again: the pass comes back with the next comparison
    compared(case.project)
    case.record(lambda r: r.update(reasons=["OK", False]))
    _older_fill(case.root.parent.parent)
    assert counts() == (0, 0, 0, 1)
    assert ledger()["verdict"] == "재검"
    assert case.api.get(case.run + "/photos").raise_for_status().json()["items"][0]["verdict"] == "REVIEW"


def _older_fill(directory):
    from backend.api.v2 import operation_trends
    with decision_records.connection(directory) as db:
        db.execute("delete from mes.trend_ready")
        db.execute("insert into mes.trend_ready values(7, 999, 1)")
        db.commit()
        assert operation_trends.prepare(db, directory=directory) is None


@pytest.mark.usefixtures("opened_release")
def test_search_and_trends_replace_an_earlier_fill(server):
    from backend.tests.test_v2_operation_trends import decided, line, seed

    app, api = server
    pid, _, directory, ledger = seed(app, api)
    base = f"/api/v2/projects/{pid}"
    with ledger.connection(directory) as db:
        for name in ("reject", "hold", "sound"):
            ledger.save(db, decided(line(name, "합격", human="OK")))
    assert api.get(base + "/operation-trends").json()["totals"]["passed"] == 3
    with ledger.connection(directory) as db:
        for name, reasons in (("reject", [[], "NG"]), ("hold", [True])):
            db.execute("update mes.decisions set body=json_set(body,'$.reasons',json(?)) where id=?",
                       (json.dumps(reasons), name))
    _older_fill(directory)
    counts = api.get(base + "/operation-trends").raise_for_status().json()["totals"]
    assert counts["passed"] == counts["pending"] == counts["failed"] == 1
    for word, name in (("합격", "sound"), ("재검", "hold"), ("불합격", "reject")):
        got = api.get(base + "/decision-search", params={"verdict": word}).raise_for_status().json()
        assert [(row["decisionId"], row["verdict"]) for row in got["items"]] == [(name, word)]


@pytest.mark.usefixtures("opened_release")
def test_queue_checks_only_indexed_candidates_before_the_fill_ends(server, monkeypatch):
    from backend.api.v2 import waiting_records
    from backend.tests.test_v2_operation_trends import line, seed

    _, _, directory, ledger = seed(*server)
    seen = set()
    original = sv.bad_record

    def ask(body):
        seen.add(json.loads(body)["decisionId"])
        return original(body)

    monkeypatch.setattr(sv, "bad_record", ask)
    with ledger.connection(directory) as db:
        for i in range(100):
            ledger.save(db, line(str(i), "합격", answerState="unconfirmed", reasons=[False] if i == 1 else ["OK"]))
        db.commit()
        assert [row[0] for row in waiting_records.lines(db)] == ["1"]
    assert seen == {"1"}


def test_one_open_for_an_answer_including_older_bases(reviewers, monkeypatch):
    from backend.api.v2 import pass_stops, store
    from backend.tests.test_one_verdict_at_every_exit import Case

    case = Case(reviewers, monkeypatch).automatic()
    opens = []
    connect = sqlite3.connect

    def counted(path, *args, **kwargs):
        result = connect(path, *args, **kwargs)
        if "run.sqlite" in str(path):
            opens.append(result)
        return result

    state = store.read_state(case.project)
    with decision_records.connection(case.root.parent.parent) as db:
        item = json.loads(db.execute("select body from mes.decisions where id=?", (case.id,)).fetchone()[0])
        item.pop("passBasis", None)
        stops = pass_stops.Stops(case.project, state, db)
        monkeypatch.setattr(sqlite3, "connect", counted)
        with stops.originals():
            for _ in range(3):
                assert stops._given(item).judged is not None
                assert stops._original_stop(item) is None
        assert len(opens) == 1
        with pytest.raises(sqlite3.ProgrammingError):
            opens[0].execute("select 1")


def test_an_answer_over_many_inspections_keeps_few_of_them_open(tmp_path, monkeypatch):
    from backend.api.v2 import pass_stops, store

    project = dict(id="p", project_dir=str(tmp_path))
    for number in range(5):
        root = store.v2_dir(project) / "inspections" / f"run{number}"
        root.mkdir(parents=True)
        with closing(sqlite3.connect(root / "run.sqlite")) as db, db:
            db.execute("create table run(spec text)")
            db.execute("insert into run values(?)", (json.dumps(dict(mode="inspection", modelId="m")),))
            db.execute("create table photos(id integer primary key, result text)")
            db.execute("insert into photos values(1,?)", (json.dumps(dict(verdict="OK")),))
    opens, connect = [], sqlite3.connect
    monkeypatch.setattr(sqlite3, "connect", lambda *args, **kwargs: opens.append(connect(*args, **kwargs)) or opens[-1])
    monkeypatch.setattr(pass_stops, "OPEN_ORIGINALS", 2)

    def still_open():
        found = 0
        for db in opens:
            try:
                db.execute("select 1")
                found += 1
            except sqlite3.ProgrammingError:
                pass
        return found

    stops = pass_stops.Stops(project, {}, None)
    with stops.originals():
        for number in (0, 1, 2, 3, 4, 4, 0):
            assert stops._original(f"run{number}", 1)[2]["verdict"] == "OK"
            assert still_open() <= 2
        assert len(opens) == 6   # the first one was closed for the others and is opened once more
    assert still_open() == 0


def test_a_human_pass_with_the_original_empty_policy_is_readable():
    from backend.api.v2.inspection_evidence import digest

    original = dict(RECORD, source="run", policy={}, policyVersion=digest({}), humanVerdict="OK", trial=True)
    assert not sv.record(original).bad
    for change in (dict(policyVersion=digest(POLICY)), dict(policy=None), dict(humanVerdict=None), dict(source="api")):
        read = sv.record(dict(original, **change))
        assert read.bad == {"policy"} and read["verdict"] == "재검"
