"""Independent comparisons of what recovery, the review list and the evidence counts say."""
import json
from copy import deepcopy

import pytest

from backend.api.v2 import calibration, carried, decision_records, field_evidence, history_entries
from backend.tests import test_history_entries_2026_12_24 as cases
from backend.tests import test_history_entries_line_2026_12_24 as lines
from backend.tests.photo_shown import keep_line_photo
from backend.tests.photo_shown import look_line_of
from backend.tests.test_api_v2 import create, png, server  # noqa: F401
from backend.tests.test_carried_decisions import ledger, trends
from backend.tests.test_crosscheck_join_recheck_4_2026_12_24 import write
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import finding, percent
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import check, line, reviewers  # noqa: F401
from backend.tests.test_day_one_calibration import _confirm_duplicate
from backend.tests.test_record_recovery_2026_12_23 import book, damage, key, stored
from backend.tests.test_settled_agreement_2026_12_23 import inspected, plant, says  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401


def held_line(plant, url):
    lines.tell(plant, url, 0, (("first", "OK"),))
    item = stored(plant.project, lines.LINE)
    item["overrideHistory"][0]["revision"] = -1
    lines.keep(plant.project, item)
    assert ledger(plant.manager, plant.base)[lines.LINE]["verdict"] == "재검"
    assert lines.asked_for(plant)


def queue_counts(plant):
    api, base = plant.manager, plant.base

    def waiting(summary):
        q = api.get(base + "/review", params=dict(summary=summary)).raise_for_status().json()
        return sum(q["counts"].get(k, 0) for k in ("line", "lineWithoutPhoto"))

    trends(api, base)
    data = api.get(base + "/operation-trends?days=2").raise_for_status().json()
    return waiting(False), waiting(True), data["openLineReviews"]


@pytest.mark.usefixtures("opened_release")
@finding("J6-2 라인 검토 목록 한 건이 지금 할 일에는 없습니다")
def test_the_number_of_lines_waiting_before_the_next_start(plant, line):
    from backend.api.v2 import operation_trends

    # The synthetic seed observations have no source, time or verdict for the trends page.
    with book(plant.project) as db:
        for ident, body in db.execute("select id,body from mes.decisions where id like '!%'").fetchall():
            seed = dict(json.loads(body), time="2026-12-01T00:00:00Z", source="run", verdict="불합격")
            db.execute("update mes.decisions set body=? where id=?", (json.dumps(seed), ident))
            operation_trends.record(db, seed)
    assert queue_counts(plant) == (0, 0, 0)
    held_line(plant, line[0])
    before = queue_counts(plant)
    _restart(plant.project, service=True)
    after = queue_counts(plant)
    check(before == after == (1, 1, 1), (before, after))


def answer(person, url, index, word):
    if word == "OK":
        look_line_of(person, url)
    said = dict(verdict=word, revision=index)
    answer = person.put(url, json=dict(said, **(dict(partChecked=True, note="checked") if word == "OK" else {})))
    if answer.status_code == 422 and answer.json()["code"] == "part_check_not_available":
        answer = person.put(url, json=said)   # there is a photo to decide on: no statement about the part is taken
    return answer.status_code


@pytest.mark.usefixtures("opened_release")
@finding("J6-3 재검으로 표시한 라인에서 새 합격과 철회를 모두 거절합니다")
def test_the_reviewer_asked_for_can_end_the_wait(plant, line):
    url, _ = line
    held_line(plant, url)
    outcomes = []
    for who in (plant.first, plant.second, plant.manager):
        listed = who.get(plant.base + "/review").raise_for_status().json()["items"]
        assert any(item["id"].endswith(lines.LINE) for item in listed)
        outcomes.append(answer(who, url, 1, "OK"))
        if outcomes[-1] == 200:
            check(not lines.asked_for(plant), outcomes)
            return
    outcomes.append(answer(plant.first, url, 1, None))
    print("responses", outcomes)
    if outcomes[-1] == 200:
        lines.act_on(plant.first, url, 2, "OK")
    if 200 not in outcomes:
        _restart(plant.project, service=True)
        later = answer(plant.first, url, 1, "OK")
        print("after restart", later)
        assert later == 200
    check(200 in outcomes and not lines.asked_for(plant), outcomes)


@pytest.mark.usefixtures("opened_release")
def test_a_reviewer_can_still_reject(plant, line):
    url, _ = line
    held_line(plant, url)
    assert answer(plant.second, url, 1, "NG") == 200
    assert ledger(plant.manager, plant.base)[lines.LINE]["verdict"] == "불합격"


def test_the_rule_of_a_photo_that_no_longer_names_its_sample(plant):
    cases.counts_as_evidence(plant)
    percent(plant.manager, plant.base, 0)
    run = inspected(plant, ("first", "OK"))
    row = stored(plant.project, key(run))
    rule = row["fieldAssignment"].pop("key")
    with book(plant.project) as db:
        assert field_evidence.read(db, rule)["confirmedGood"] == 1
    write(plant.project, run, row)
    _restart(plant.project, service=True)
    word = ledger(plant.manager, plant.base)[key(run)]["verdict"]
    with book(plant.project) as db:
        named = field_evidence.read(db, rule)["confirmedGood"]
        recounted = field_evidence._recount(db, rule, None)["confirmedGood"]
    print("missing key", word, named, recounted)
    check(named == recounted == int(word == "합격"), (word, named, recounted))


def test_an_optional_key_does_not_erase_a_known_miss(plant):
    cases.counts_as_evidence(plant)
    percent(plant.manager, plant.base, 0)
    run = inspected(plant, ("first", "NG"))
    row = stored(plant.project, key(run))
    rule = cases.sample_of(row)

    def count():
        with book(plant.project) as db:
            sample = field_evidence._recount(db, rule, None)
            return sample["caught"], sample["missed"]

    # Only the optional reason changes between the two counts.
    row["fieldAssignment"]["wouldPass"] = True
    write(plant.project, run, row)
    assert count() == (0, 1)
    row["fieldAssignment"]["reason"] = ""
    write(plant.project, run, row)
    assert ledger(plant.manager, plant.base)[key(run)]["verdict"] == "불합격"
    check(count() == (0, 1), count())


def test_a_good_without_a_time_beside_a_dated_reject(tmp_path):
    with decision_records.connection(tmp_path) as db:
        _confirm_duplicate(db, "a", "NG", "2026-01-01T00:01:00Z", "2026-01-01T00:04:00Z")
        _confirm_duplicate(db, "b", "OK", "2026-01-01T00:02:00Z", None)
        conflicts, pending = set(), set()
        rows, _ = calibration.confirmed_rows(db, "model", {"good"}, {}, conflicts=conflicts, unverified=pending)
    assert not rows and conflicts == pending == {"duplicate"}, (rows, conflicts, pending)


def test_a_recovered_photo_over_two_comparisons(plant):
    percent(plant.manager, plant.base, 0)
    run = inspected(plant, ("first", "OK"))

    def rejected():
        says(plant.second, run, "NG", override=True).raise_for_status()
        damage(plant.project, key(run))

    cases.older(plant, run, rejected)
    for step in (False, True):
        _restart(plant.project, upgrade=step, service=True)
        assert ledger(plant.manager, plant.base)[key(run)]["verdict"] == "불합격"
    says(plant.first, run, "OK", override=True).raise_for_status()
    _restart(plant.project, upgrade=True, service=True)
    word = ledger(plant.manager, plant.base)[key(run)]["verdict"]
    check(word != "합격", word)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("form", ["original", "damaged", "damaged before"])
def test_the_later_recovery_preserves_a_known_line_reject(plant, line, form):
    url, send = line
    middle = [] if form == "original" else [("start", form)]
    lines.tell(plant, url, 0, [("second", "NG"), *middle, ("first", "OK")])
    assert send().raise_for_status().json()["verdict"] == "재검"
    with book(plant.project) as db:
        first, = db.execute("select word from mes.line_words where id=?", (lines.LINE,)).fetchone()
    damage(plant.project, lines.LINE)
    _restart(plant.project, service=True)
    row = stored(plant.project, lines.LINE)
    result = answer(plant.first, url, len(row["overrideHistory"]), "OK")
    # The ledger is asked too, and first: that is where the reject is lost. The request sent again is held for another cause on
    # the branch of the line (the recovered record does not say what was read when its photo arrived), and writes that down.
    shown = ledger(plant.manager, plant.base)[lines.LINE]["verdict"]
    later = send().raise_for_status().json()["verdict"]
    print("line twice", first, row["verdict"], result, later, shown)
    check("합격" not in (later, shown), (first, row["verdict"], result, later, shown))


@pytest.mark.usefixtures("opened_release")
def test_start_plans_and_an_unchanged_line(plant, line):
    lines.tell(plant, line[0], 0, (("second", "NG"), ("start", "damaged before")))
    _restart(plant.project, upgrade=True, service=True)
    with book(plant.project) as db:
        body = db.execute("select body from mes.decisions where id=?", (lines.LINE,)).fetchone()
        statements = []
        db.set_trace_callback(statements.append)
        field_evidence.recount_unsupported(db)
        db.set_trace_callback(None)
        query = next(s for s in statements if "indexed by field_records" in s.lower()
                     and "limit 1" in s.lower() and "order by" in s.lower())
        assert any("field_records" in step[-1] for step in db.execute("explain query plan " + query))
        plans = [f"select id,body from mes.decisions where {w}" for w in (
            carried.LINE_RESTATE, carried.LINE_REJECTED, carried.LINE_RECOVERED,
            f"{carried.LINE_GOOD} and {history_entries.UNSUPPORTED_GOOD}")]
        for statement in [*plans, query]:
            print("plan", [step[-1] for step in db.execute("explain query plan " + statement)])
        db.execute("create table mes.writes(id text)")
        db.execute("create trigger mes.changed after update on decisions begin insert into writes values(new.id); end")
        db.execute("create trigger mes.added after insert on decisions begin insert into writes values(new.id); end")
    _restart(plant.project, service=True)
    _restart(plant.project, service=True)
    with book(plant.project) as db:
        changed = db.execute("select count(*) from mes.writes where id=?", (lines.LINE,)).fetchone()[0]
        print("unchanged line writes", changed)
        assert body == db.execute("select body from mes.decisions where id=?", (lines.LINE,)).fetchone()


def test_optional_types_in_both_readers(plant):
    row = stored(plant.project, key(inspected(plant, ("first", "OK"))))
    sample = row["fieldAssignment"]
    assert field_evidence.complete(sample)
    with book(plant.project) as db:
        wrong = []
        for name in (*field_evidence._FLAGS, "auditDeadline", "photoScore", "reason", "passAuthority", "reentryEvidence"):
            for value in (None, False, True, 0, -1, 1.0, 2**80, "1", "", " ", "no time", [], {}, "\u3000", "\u200b"):
                variant = deepcopy(sample)
                where, _, field = name.rpartition(".")
                (variant[where] if where else variant)[field] = value
                bad, = db.execute(f"select {field_evidence.ODD_ASSIGNMENT} from (select ? as body)",
                                  (json.dumps(dict(fieldAssignment=variant)),)).fetchone()
                if bool(bad) == field_evidence.complete(variant):
                    wrong.append((name, value))
    check(not wrong, wrong)


def test_changed_keys_in_sample_settings_are_seen(plant):
    item = stored(plant.project, key(inspected(plant, ("first", "OK"))))
    before = cases.keys_of(item)
    item["fieldAssignment"]["config"]["anotherSetting"] = True
    changed = cases.keys_of(item)
    try:
        cases.listed(changed, "sample")
    except AssertionError:
        return
    check(False, sorted(changed - before))


def test_recovery_accepts_only_the_form_written_by_the_older_start():
    entry = dict(actor=None, at="2026-12-23T00:00:00+00:00", revision=1, event="decision",
                 decision="NG", previous=None, reason=None, act=dict(kind="decide", verdict="NG"))
    assert history_entries.of_line(entry, 1)
    assert not history_entries.of_line(dict(entry, decision="OK", act=dict(kind="decide", verdict="OK")), 1)
    assert not history_entries.of_line(dict(entry, actor="1"), 1)
    assert not history_entries.of_line(dict(entry, revision=2), 2)
    extra = [name for name, changed in (("at", dict(at=None)), ("reason", dict(reason="1")),
              ("secondCheck", dict(secondCheck="agreed"))) if history_entries.of_line(dict(entry, **changed), 1)]
    check(not extra, extra)


def test_sorting_a_new_picture_after_closing_one_that_did_not_open(server, monkeypatch):
    from backend.api.v2 import inspection
    from backend.tests.test_inspection_runs import terminal

    _, api = server
    base = "/api/v2/projects/" + create(api)
    api.post(base + "/labels", json={"name": "갑"}).raise_for_status()
    monkeypatch.setattr(inspection.routes, "_model", lambda *args, **kwargs: None)
    projects = []

    def predict(request, project, model, data, name, **kwargs):
        projects.append(project)
        if name == "unknown.png":
            raise ValueError("unreadable")
        return dict(prediction="갑", confidence=1.0, verdict=None)

    def upload(name, data):
        sent = api.post(base + "/models/test/inspections/upload", files={"files": (name, data, "image/png")})
        run = base + "/inspections/" + sent.raise_for_status().json()["id"]
        return run, terminal(api, run)

    monkeypatch.setattr(inspection.routes, "_predict", predict)
    run, status = upload("unknown.png", b"invalid")
    assert status["mode"] == "sorting"
    api.post(run + "/photos/1/decision", json=dict(revision=0, policyRevision=status["policyRevision"],
             decision="NG", closureReason="다시 촬영합니다.")).raise_for_status()
    for index in range(2):
        after, summary = upload(f"fresh{index}.png", png(dot=index + 1))
        shown = ledger(api, base)[key(after)]["verdict"]
        check(summary["counts"] == {"갑": 1} and shown == "분류 · 갑", (summary["counts"], shown))
        if index == 0:
            _restart(projects[-1], upgrade=True, service=True)


@pytest.mark.usefixtures("opened_release")
def test_one_line_without_a_list_leaves_the_review_page_available(plant, line):
    import sqlite3

    lines.tell(plant, line[0], 0, (("first", "OK"),))
    row = stored(plant.project, lines.LINE)
    row["overrideHistory"] = 7
    lines.keep(plant.project, row)
    try:
        answer = plant.manager.get(plant.base + "/review")
        result = answer.status_code, any(i["id"].endswith(lines.LINE) for i in answer.json().get("items", []))
    except (sqlite3.OperationalError, TypeError) as exc:
        result = str(exc)
    check(result == (200, True), result)


@pytest.mark.usefixtures("opened_release")
@finding("J6-9 하루 집계가 재검 라인을 합격과 사람 확인으로 셉니다")
def test_a_day_with_one_line_whose_history_no_longer_supports_its_good(plant, line):
    held_line(plant, line[0])
    row = stored(plant.project, lines.LINE)
    date = row["time"][:10]
    result = plant.manager.get(plant.base + "/decision-summary", params={
        "start": date + "T00:00:00Z", "end": date + "T23:59:59Z"}).raise_for_status().json()
    assert result["inspected"] == 1, result
    seen = result["passed"], result["confirmed"], result["waiting"]
    check(seen == (0, 0, 1), seen)


@pytest.mark.usefixtures("opened_release")
def test_a_restored_line_agreement_needs_both_signatures(plant, line):
    setting, steps, _ = lines.STORIES["settled"]
    lines.tell(plant, line[0], setting, steps)
    before = stored(plant.project, lines.LINE)
    assert history_entries.supports_good(before)
    for place in (1, 2):
        for name in ("actor", "at"):
            row = deepcopy(before)
            row["overrideHistory"][place][name] = None
            assert not history_entries.supports_good(row)
            lines.keep(plant.project, row)
            assert ledger(plant.manager, plant.base)[lines.LINE]["verdict"] == "재검"
            assert lines.asked_for(plant)


def test_the_original_undated_good_still_stops_the_calibration(server, monkeypatch, tmp_path):
    from backend.tests.test_day_one_calibration import _approval, _classifier_project, _seed_confirmed

    _, api, pid, project = _classifier_project(server, monkeypatch, tmp_path)
    url = f"/api/v2/projects/{pid}/models/model/calibration"
    _seed_confirmed(project, "model")
    initial = api.get(url).raise_for_status().json()
    first = "2026-01-01T00:01:00Z"
    with book(project) as db:
        _confirm_duplicate(db, "a", "NG", first, "2026-01-01T00:04:00Z")
        _confirm_duplicate(db, "b", "OK", "2026-01-01T00:02:00Z", None)
    blocked = api.get(url).raise_for_status().json()
    assert blocked["available"] and not blocked["ready"] and not blocked["canApply"]
    assert blocked["passReason"] == "conflicting_confirmations" and not blocked.get("proposed")
    assert blocked["conflictPhotos"] == 1 and not blocked["conflictDetails"]
    assert api.post(url, json=_approval(initial, "확인 순서 불명")).status_code == 409
    assert not api.get(url).json()["history"]
    with book(project) as db:
        _confirm_duplicate(db, "b", "NG", first, "2026-01-01T00:07:00Z", 3)
    after = api.get(url).raise_for_status().json()
    assert after["ready"] and after["confirmedDefects"] == initial["confirmedDefects"] + 1
    assert after["proposed"]["passCutoff"] == .9991 and not after["conflictPhotos"]


@pytest.mark.parametrize("setting", [0, 100])
def test_the_third_inspection_counts_what_its_photo_says(plant, setting):
    # J6-10, repaired with R187 (a): whoever finds an action that nobody can read has the photo written as a re-check, and
    # every sum and search follows its record.
    cases.counts_as_evidence(plant)
    (third, later), _ = cases.another_record(plant)
    percent(plant.manager, plant.base, setting)
    row = stored(plant.project, key(later))
    assert cases.seen(plant, third)[3:] == ("합격", "OK", 1, 2, 2, [1, 0], [2, 0])
    row["overrideHistory"].append(7)
    write(plant.project, later, row)
    now = cases.seen(plant, third)[3:]
    check(now == ("재검", "REVIEW", 0, 0, 0, [0, 1], [0, 2]), now)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("setting", [0, 100])
def test_who_stands_behind_the_new_good_after_a_start(plant, line, setting):
    url = line[0]
    held_line(plant, url)
    if setting:
        lines.with_photo(plant.project)
    percent(plant.manager, plant.base, setting)
    _restart(plant.project, service=True)

    def word():
        return ledger(plant.manager, plant.base)[lines.LINE]["verdict"]

    assert word() == "재검"
    lines.act_on(plant.first, url, 1, "OK")
    first, fresh = stored(plant.project, lines.LINE)["overrideHistory"]
    assert fresh["actor"] == first["actor"] and fresh["revision"] == 2
    assert not history_entries.of_line(first, 1) and history_entries.of_line(fresh, 2)
    # Changed as ruled on 2026-12-24 (round 3c): on a line record a person's good does not end the wait for an entry nobody can
    # read; a manager's settlement does, as for the reject of nobody.
    assert word() == "재검" and fresh["event"] == "disagreement"
    # The same person's good once more was refused (409) while it could have stood for the second person's. Now it is an entry like
    # their first one, and the wait goes on. The second person's entry names what it is about: not the first person's good (2),
    # but the entry nobody can read (1).
    assert answer(plant.first, url, 2, "OK") == 200 and word() == "재검"
    keep_line_photo(plant.project, lines.LINE, png(dot=0))   # the second person agrees on the photo only (``shown.require``)
    lines.act_on(plant.second, url, 3, "OK")
    last = stored(plant.project, lines.LINE)["overrideHistory"][-1]
    assert last["actor"] != fresh["actor"] and last["act"]["target"] == fresh["act"]["target"] == 1
    assert word() == "재검" and lines.asked_for(plant)
    lines.tell(plant, url, setting, (("manager", "settle"),))
    assert word() == "합격" and not lines.asked_for(plant)


@pytest.mark.parametrize("setting", [0, 100])
def test_which_word_the_second_person_agreed_with(plant, setting):
    cases.counts_as_evidence(plant)
    (run,), _ = cases.undone_by_another(plant)
    percent(plant.manager, plant.base, setting)
    row = stored(plant.project, key(run))
    assert cases.seen(plant, run)[3] == "합격"
    for name in cases.TEXTS:
        other = deepcopy(row)
        other["overrideHistory"][-1]["actor"] = cases.VALUES[name]
        assert history_entries.legible(other)
        write(plant.project, run, other)
        state = cases.seen(plant, run)[3:]
        assert state == cases.ALONE[1], state   # R239: with the check off as with it on
        # Not the author of the reject says good here: it is still a miss, and the good no evidence (``STILL_A_MISS``).
        assert cases.confirmed(plant, run) == 0
