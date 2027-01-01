"""The current decision, the proof it rests on and what is counted after a repair."""
import json
from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest

from backend.api.v2 import carried, decision_records, field_evidence, inspection, store
from backend.tests.test_carried_decisions import ledger, photo, run_id, trends
from backend.tests.test_crosscheck_join_recheck_2_2026_12_23 import take
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import finding, percent
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart, later
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import check, reviewers  # noqa: F401
from backend.tests.test_deleted_reject_2026_12_23 import deleted, history_is
from backend.tests.test_one_project_stops_no_start_2026_12_23 import plant as site  # noqa: F401
from backend.tests.test_record_recovery_2026_12_23 import answer, book, key, pair
from backend.tests.test_settled_agreement_2026_12_23 import inspected, plant, says  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401
from backend.tests.test_unmatched_records_2026_12_23 import counted, day, entry, stored, unread, waits


def write(project, run, row):
    with book(project) as db:
        assert db.execute("update mes.decisions set body=? where id=?",
                          (json.dumps(row, ensure_ascii=False), key(run))).rowcount == 1


def day_of_the_work(plant):
    """``day``, for a test that takes minutes: the 24 hours from the first record of the project on. The day of the server
    can end while such a test runs, and the pass it asks for is then one of yesterday, correctly."""
    with book(plant.project) as db:
        first, = db.execute("select min(at) from mes.decisions").fetchone()
    first = datetime.fromisoformat(first)
    first = first if first.tzinfo else first.replace(tzinfo=timezone.utc)
    return plant.manager.get(plant.base + "/decision-summary", params=dict(
        start=first.isoformat(), end=(first + timedelta(hours=24)).isoformat())).raise_for_status().json()


def views(plant, run):
    api, base = plant.manager, plant.base
    row = stored(plant, run)
    with book(plant.project) as db:
        odd, assignment = db.execute(f"select {decision_records.ILLEGIBLE}, {field_evidence.ODD_ASSIGNMENT} "
                                     "from mes.decisions where id=?", (key(run),)).fetchone()
    shown = ledger(api, base)[key(run)]["verdict"]
    opened = api.get(run + "/photos?after=0&limit=1").raise_for_status().json()["items"][0]
    counts = api.get(run).raise_for_status().json()["counts"]
    filtered = [api.get(run + "/photos", params=dict(verdict=v, current=True)).raise_for_status().json()["total"]
                for v in ("OK", "REVIEW")]
    found = [len(api.get(base + "/decision-search", params=dict(verdict=v)).raise_for_status().json()["items"])
             for v in ("합격", "재검")]
    return (decision_records.legible(row), not odd, bool(assignment) == decision_records.sample_unreadable(row),
            shown, opened["decision"], counts.get("OK", 0), day_of_the_work(plant)["passed"], trends(api, base)["passed"],
            filtered, found)


HELD = (False, False, True, "재검", "REVIEW", 0, 0, 0, [0, 1], [0, 1])
PASS = (True, True, True, "합격", "OK", 1, 1, 1, [1, 0], [1, 0])


def agreed(plant):
    percent(plant.manager, plant.base, 100)
    run = inspected(plant, ("first", "OK"), ("second", "OK"))
    assert views(plant, run) == PASS
    return run


def both_settings(plant, run, change):
    original = stored(plant, run)
    rows = []
    for value in (100, 0):
        write(plant.project, run, original)
        percent(plant.manager, plant.base, value)
        row = deepcopy(original)
        change(row)
        write(plant.project, run, row)
        rows.append(views(plant, run))
    return rows


def test_a_marked_entry_beside_a_readable_decision(plant):
    run = agreed(plant)
    seen = both_settings(plant, run, lambda row: row["overrideHistory"].insert(0, {"event": "unreadable"}))
    check(seen == [HELD, HELD], seen)


@pytest.mark.parametrize("field", sorted(field_evidence._COUNTED))
def test_missing_value_used_by_the_sample(plant, field):
    run = agreed(plant)
    seen = both_settings(plant, run, lambda row: row["fieldAssignment"].pop(field))
    row = stored(plant, run)
    assert not field_evidence.countable(row["fieldAssignment"])
    with book(plant.project) as db:
        assert not list(field_evidence.assignments(db, row["fieldAssignment"]["key"]))
    check(seen == [HELD, HELD], seen)


def test_deleted_reject_and_a_later_good_without_a_revision(reviewers):
    api, other, base, project = reviewers
    first, second = pair(reviewers)
    deleted(api, first)
    third = later(api, base)
    answer(api, third, "OK").raise_for_status()
    assert ledger(api, base)[key(third)]["verdict"] == "재검"
    answer(other, second, "OK").raise_for_status()
    assert ledger(api, base)[key(third)]["verdict"] == "합격"
    history_is(project, second, lambda events: [*events[:-1], dict(events[-1], revision=-1)])
    found = ledger(api, base)
    assert found[key(first)]["verdict"] == "불합격"
    assert found[key(second)]["verdict"] == "재검"
    seen = found[key(third)]["verdict"], photo(api, third)["decision"]
    check(seen == ("재검", "REVIEW"), seen)


@pytest.mark.parametrize("how", ["empty", "wrong kind"])
@finding("J4-7, R91: 삭제된 검사 색인이 사라진 뒤 대조 전까지 불합격을 놓칩니다")
def test_deleted_word_before_and_after_a_comparison(reviewers, how):
    api, _, base, project = reviewers
    first, second = pair(reviewers)
    deleted(api, first)
    _restart(project)
    with book(project) as db:
        change = "delete from mes.deleted_words" if how == "empty" else "update mes.deleted_words set opinion=7"
        assert db.execute(change + " where run=?", (run_id(first),)).rowcount == 1
    answer(api, second, "OK").raise_for_status()
    during = ledger(api, base)[key(second)]["verdict"]
    _restart(project)
    after = ledger(api, base)[key(second)]["verdict"]
    assert after == "재검"
    check(during == "재검", (during, after))


def test_config_holds_a_model_but_no_key_in_it_names_one(plant):
    run = agreed(plant)
    seen = both_settings(plant, run, lambda row: row["fieldAssignment"].update(key='[""]'))
    check(seen == [HELD, HELD], seen)


def test_bad_time_with_no_clock_value(plant):
    run = agreed(plant)
    seen = both_settings(plant, run, lambda row: row["overrideHistory"][-1].update(at="not a time"))
    check(seen == [HELD, HELD], seen)


def test_white_space_and_revision(plant):
    api, base = plant.manager, plant.base
    run = agreed(plant)
    original = stored(plant, run)
    different = []
    for setting in (100, 0):
        write(plant.project, run, original)
        percent(api, base, setting)
        for field, values in (("actor", ["\t", "\xa0", "\u3000", "\n", "\u200b"]),
                              ("revision", ["1", "01", 1.0, True, 0, -1, 2 ** 80, None])):
            for value in values:
                row = deepcopy(original)
                row["overrideHistory"][-1][field] = value
                write(plant.project, run, row)
                seen = views(plant, run)
                if value == "\u200b":
                    # Not whitespace by str.strip. A different first word may lack agreement.
                    if not (seen[0] == seen[1] and seen[3:] == HELD[3:]):   # R239: with the check off as with it on
                        different.append((setting, field, repr(value), seen))
                elif seen != HELD:
                    different.append((setting, field, repr(value), seen))
    check(not different, different)


def test_good_counted_in_a_settlement_has_a_negative_revision(plant):
    from backend.tests.test_settled_agreement_2026_12_23 import TWO_GOODS

    run = inspected(plant, *TWO_GOODS)
    percent(plant.manager, plant.base, 100)
    row = stored(plant, run)
    assert ledger(plant.manager, plant.base)[key(run)]["verdict"] == "합격"
    good, = [e for e in row["overrideHistory"] if e.get("act", {}).get("opinion") == "OK"]
    assert good["revision"] > 0
    good["revision"] = -1
    write(plant.project, run, row)
    seen = views(plant, run)
    check(seen[3:] == HELD[3:], seen)


@pytest.mark.parametrize("history", ["archived", "deleted", "restored"])
def test_the_inspection_alone_kept_the_history(plant, history):
    from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import receipt
    from backend.tests.test_verdict_enumeration import _copy, _put_back

    api, base = plant.manager, plant.base
    run = agreed(plant)
    previous = _copy(receipt(plant.project, run))
    try:
        if history == "restored":
            answer(api, run, "NG").raise_for_status()
            assert ledger(api, base)[key(run)]["verdict"] != "합격"
            _put_back(previous, receipt(plant.project, run))
        elif history == "archived":
            api.post(run + "/archive").raise_for_status()
        else:
            deleted(api, run)
    finally:
        previous.close()
    row = stored(plant, run)
    row["overrideHistory"] = []
    write(plant.project, run, row)
    _restart(plant.project, upgrade=True, service=True)
    seen = ledger(api, base)[key(run)]["verdict"], day(api, base)["passed"]
    check(seen == ("합격", 1) if history == "archived" else seen[0] != "합격" and seen[1] == 0, seen)


@pytest.mark.parametrize("cause", [
    "empty", "list", "number", "null", "expired",
    "last instant",
])
def test_a_different_person_takes_a_released_claim(plant, cause):
    api, base = plant.manager, plant.base
    percent(api, base, 100)
    run = inspected(plant, ("first", "OK"))
    item = f"second/inspection/{key(run)}/1"
    action = dict(item=item, action="claim")
    theirs = dict(action, item=f"inspection/{key(run)}")   # the number that an inspector's list gives
    previous = plant.second.post(base + "/review/actions", json=theirs).raise_for_status().json()["claimedBy"]
    with store.transaction(plant.project) as state:
        claim = state["reviewClaims"][item]
        if cause == "empty":
            claim.clear()
        elif cause == "expired":
            claim["at"] = "2001-01-01T00:00:00+00:00"
        elif cause == "last instant":
            claim["at"] = datetime.max.replace(tzinfo=timezone.utc).isoformat()
        else:
            claim["owner"] = {"list": [1], "number": 9, "null": None}[cause]
    seen = []
    for method, path, args in ((api.get, "/review", dict(params={"includeClaimed": True})),
                               (api.get, "/review?summary=true", {}),
                               (api.post, "/review/actions", dict(json=action))):
        try:
            seen.append(method(base + path, **args).status_code)
        except OverflowError:
            seen.append("OverflowError")
    owner = store.read_state(plant.project)["reviewClaims"][item].get("owner")
    check(seen == [200, 200, 200] and owner and owner != previous, (seen, owner == previous))


@pytest.mark.usefixtures("opened_release")
def test_what_the_ledger_holds_when_the_file_is_closed(reviewers, monkeypatch):
    from backend.tests.test_crosscheck_verdict import allow_exception, model_pass, stand_in
    from backend.tests.test_unreadable_evidence_2026_12_23 import PART, SAME_NAME, OTHER, inspect, words
    from backend.tests.test_unreadable_files_2026_12_24 import a_folder

    api, _, base, project = reviewers
    run, _ = inspect(api, base, PART)
    answer(api, run, "OK").raise_for_status()
    history_is(project, run, lambda history: [dict(history[-1], actor="")])
    assert words(api, base, run) == ["재검"]
    stand_in(monkeypatch, model_pass)
    allow_exception(api, base).raise_for_status()
    back = a_folder(inspection.home(project) / run_id(run) / "run.sqlite")
    try:
        current, _ = inspect(api, base, ("again.png", PART[1]), SAME_NAME, OTHER)
        result = words(api, base, current)
        assert ledger(api, base)[key(run)]["verdict"] == "재검"
    finally:
        back()
    check(result == ["재검", "재검", "합격"], result)


@pytest.mark.parametrize("how", ["an empty object", "neither key nor settings"])
def test_one_decision_then_a_rewrite_of_the_history(plant, how):
    api, base = plant.manager, plant.base
    run = agreed(plant)
    unread(plant, run, how, both=True)
    seen = []
    for expected in ("재검", "합격"):
        row = stored(plant, run)
        assert ledger(api, base)[key(run)]["verdict"] == expected
        row["overrideHistory"].pop()
        write(plant.project, run, row)
        _restart(plant.project, upgrade=True, service=True)
        seen.append((ledger(api, base)[key(run)]["verdict"], counted(plant)[0], waits(plant, run)))
        if expected == "재검":
            assert entry(plant.second, base, run)
            says(plant.first, run, "OK").raise_for_status()
            seen.append((ledger(api, base)[key(run)]["verdict"], counted(plant)[0], entry(api, base, run)["kind"]))
            assert entry(plant.second, base, run)["kind"] == "inspection"   # the inspector is not told that a pass waits
            says(plant.second, run, "OK").raise_for_status()
    check(seen == [("재검", 0, True), ("재검", 1, "second"), ("합격", 0, False)], seen)


def test_first_person_renews_before_a_second_person_agrees(plant):
    api, base = plant.manager, plant.base
    percent(api, base, 100)
    run = inspected(plant, ("first", "OK"))
    unread(plant, run, "an empty object", both=True)
    before = ledger(api, base)[key(run)]["verdict"], counted(plant)[0], entry(plant.second, base, run)["kind"]
    says(plant.first, run, "NG").raise_for_status()
    second = counted(plant)[0], entry(plant.second, base, run)["kind"]
    says(plant.second, run, "NG").raise_for_status()
    result = ledger(api, base)[key(run)]["verdict"], counted(plant)[0], waits(plant, run)
    check((before, second, result) == (("재검", 0, "inspection"), (1, "second"), ("불합격", 0, False)),
          (before, second, result))


def test_type_error_in_one_inspection_summary(site, monkeypatch):
    from backend.api.v2 import unstarted

    actual = inspection.status
    part = site.odd
    with monkeypatch.context() as patch:
        def fails(root, *args, **kwargs):
            if root.name == run_id(part.run) and "check_state" in kwargs:
                raise TypeError("summary failed")
            return actual(root, *args, **kwargs)

        patch.setattr(inspection, "status", fails)
        patch.setattr(unstarted, "inspections_again", lambda *args: None)
        home = site.client.get("/api/v2/home").raise_for_status().json()
    notices = [(n["reason"], "복원" in n["message"]) for n in home["stoppedProjects"]]
    assert site.other.project["id"] in {item["projectId"] for item in home["items"]}
    assert site.client.get(part.run).status_code == 200
    check(notices == [(unstarted.SUMMARY, False)], notices)


def test_two_told_passes_when_the_first_comparison_never_finishes_successfully(site, monkeypatch):
    from backend.api.v2 import unstarted
    from backend.tests.test_crosscheck_paths import until
    from backend.tests.test_unreadable_files_2026_12_24 import stopped_now
    from backend.tests.test_waiting_pass_outputs_2026_12_22 import Receiver

    part, api = site.odd, site.client
    receiver = Receiver(monkeypatch, part.project)
    extra = later(api, part.base)
    for run in (part.run, extra):
        answer(api, run, "NG").raise_for_status()
        answer(api, run, "OK").raise_for_status()
        until(lambda: receiver.verdicts(run)[-1:] == ["합격"], 30)
    lengths = [len(receiver.verdicts(run)) for run in (part.run, extra)]
    real, attempts = carried.rebuild, []

    def fail(project, **kwargs):
        if project["id"] == part.project["id"]:
            attempts.append(True)
            raise RuntimeError("comparison failed")
        return real(project, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(carried, "rebuild", fail)
        site.restarted(lambda: None)
        until(lambda: len(attempts) >= 3, 50)
        until(lambda: site.folder(part) == "재검", 30)
        assert stopped_now(site, part)["reason"] == unstarted.START
        for path in ("/api/v2/home", "/api/v2/projects", site.other.base + "/operations-status"):
            assert api.get(path).status_code == 200
        # The second notice came 4.1 to 4.3 s after the folder in 3 of 25 runs held here (R804).
        until(lambda: all(len(receiver.verdicts(run)) > n for run, n in zip((part.run, extra), lengths)), 30)
        heard = [receiver.verdicts(run)[n:] for run, n in zip((part.run, extra), lengths)]
    until(lambda: stopped_now(site, part) is None and site.folder(part) == "합격", 45)
    check(heard == [["재검"], ["재검"]], heard)


@pytest.mark.parametrize("how", ["missing author", "entry in the middle", "empty history"])
def test_report_and_search_when_the_history_is_not_whole(plant, how):
    from backend.tests.test_check_and_publication_2026_12_23 import current, finished

    api, base = plant.manager, plant.base
    run = agreed(plant)
    original = stored(plant, run)
    seen = []
    for setting in (100, 0):
        write(plant.project, run, original)
        percent(api, base, setting)
        row = deepcopy(original)
        history = row["overrideHistory"]
        if how == "missing author":
            del history[-1]["actor"]
        elif how == "entry in the middle":
            history[:0] = [dict(history[0], revision=1), 7]
        else:
            row["overrideHistory"] = []
        write(plant.project, run, row)
        job = finished(api, base, api.post(run + "/reports").raise_for_status().json())
        assert job["state"] == "completed"
        seen.append((views(plant, run), current(api, job)))
    check(seen == [(HELD, "재검")] * 2, seen)


def test_an_absent_inspection_is_not_named(reviewers):
    from backend.api.v2 import inspection_evidence, unstarted

    api, _, base, project = reviewers
    first = later(api, base)
    home = inspection.home(project)
    path = home / run_id(first) / "run.sqlite"
    kept = path.with_name("saved.sqlite")
    path.rename(kept)
    try:
        found = inspection_evidence.history(home / "next", datetime.now(timezone.utc).isoformat())
        named = unstarted.unreadable_inspections(project)
        waiting = unstarted.waited_for(project, run_id(first))
    finally:
        kept.rename(path)
    check(not found and not named and not waiting, (len(found), len(named), waiting))


@pytest.mark.parametrize("shape", ["list", "number", "null", "text"])
def test_settings_of_a_sample_in_both_stores(plant, shape):
    import sqlite3

    api, base = plant.manager, plant.base
    run = agreed(plant)
    original = stored(plant, run)
    current = original["fieldAssignment"]
    current["config"] = {"list": [], "number": 7, "null": None, "text": "{"}[shape]
    write(plant.project, run, original)
    with sqlite3.connect(plant.directory / "inspections" / run_id(run) / "run.sqlite") as db:
        db.execute("update photos set result=json_set(result,'$.fieldAssignment',json(?)) where id=1",
                   (json.dumps(current),))
    seen = []
    for setting in (0, 100):
        percent(api, base, setting)
        with book(plant.project) as db:
            samples = list(field_evidence.assignments(db, current["key"]))
        seen.append((views(plant, run), len(samples), entry(plant.second, base, run)["kind"]))
    says(plant.first, run, "OK").raise_for_status()
    assert counted(plant)[0] == 1
    says(plant.second, run, "OK").raise_for_status()
    _restart(plant.project, upgrade=True, service=True)
    check(seen == [(HELD, 0, "inspection")] * 2 and views(plant, run) == PASS, seen)


def test_rewrite_from_a_photo_when_the_ledger_row_is_cut_short(plant):
    from backend.tests.test_record_recovery_2026_12_23 import damage

    api, base = plant.manager, plant.base
    run = agreed(plant)
    unread(plant, run, "an empty object", both=True)
    seen = []
    for step in range(2):
        damage(plant.project, key(run))
        _restart(plant.project, service=True)
        seen.append((ledger(api, base)[key(run)]["verdict"], waits(plant, run)))
        if not step:
            says(plant.first, run, "OK").raise_for_status()
            assert counted(plant)[0] == 1
            says(plant.second, run, "OK").raise_for_status()
            assert ledger(api, base)[key(run)]["verdict"] == "합격"
    check(seen == [("재검", True), ("합격", False)], seen)


def test_queue_when_the_directory_is_closed(site, monkeypatch):
    from backend.api.v2 import unstarted
    from backend.tests.test_unreadable_evidence_2026_12_23 import inspect
    from backend.tests.test_unreadable_files_2026_12_24 import closed_place

    part, api = site.odd, site.client
    again, _ = inspect(api, part.base, ("new.png", 201))
    root = inspection.home(part.project) / run_id(part.run)
    with monkeypatch.context() as patch:
        patch.setattr(unstarted, "inspections_again", lambda *args: None)
        back = closed_place(root / "run.sqlite")
        try:
            if store.run_file(root):
                pytest.skip("Directory permissions do not prevent this read")
            answer(api, again, "NG").raise_for_status()
            assert carried.idle(30)
            with book(part.project) as db:
                queue = [tuple(row) for row in db.execute("select run,pid from mes.carry_pending")]
        finally:
            back()
        api.delete(again + "/photos/1/decision", params=dict(
            revision=photo(api, again)["decisionRevision"],
            policyRevision=api.get(again).json()["policyRevision"])).raise_for_status()
        carried.flush(part.project, force=True)
        result = photo(api, part.run)["decision"]
    check(queue == [(run_id(part.run), 1)] and result in (None, "REVIEW"), (queue, result))


def test_decision_whose_event_is_missing(plant):
    run = agreed(plant)

    def without_event(row):
        last = row["overrideHistory"][-1]
        assert last.pop("event") == "decision"
        last["revision"] = -1

    seen = both_settings(plant, run, without_event)
    check(seen == [HELD, HELD], seen)


@finding("J4-7, R91: 세 차례 처리한 뒤에도 원장에 남은 불합격과 다른 합격이 통지됩니다")
def test_deleted_reject_after_three_live_rounds(site, monkeypatch):
    from backend.api.v2 import unstarted
    from backend.tests.test_crosscheck_paths import until
    from backend.tests.test_join_fixes_2026_12_23 import third_manager
    from backend.tests.test_unreadable_evidence_2026_12_23 import inspect
    from backend.tests.test_waiting_pass_outputs_2026_12_22 import Receiver

    part, api = site.odd, site.client
    first, _ = inspect(api, part.base, ("part.png", 152))
    second, _ = inspect(api, part.base, ("same.png", 152))
    reviewer = third_manager(site.app, api, part.base)
    try:
        answer(reviewer, first, "NG").raise_for_status()
    finally:
        reviewer.close()
    deleted(api, first)
    receiver = Receiver(monkeypatch, part.project)
    with book(part.project) as db:
        assert db.execute("delete from mes.deleted_words where run=? and opinion='NG'", (run_id(first),)).rowcount == 1
    answer(api, second, "OK").raise_for_status()
    rounds, again = [], unstarted.inspections_again

    def one(app, project):
        again(app, project)
        if project["id"] == part.project["id"]:
            rounds.append(True)

    monkeypatch.setattr(unstarted, "inspections_again", one)
    until(lambda: len(rounds) >= 3 and receiver.verdicts(second), 30)
    current, told = ledger(api, part.base)[key(second)]["verdict"], list(receiver.verdicts(second))
    assert ledger(api, part.base)[key(first)]["verdict"] == "불합격"
    site.restarted(lambda: None)
    until(lambda: receiver.verdicts(second)[-1:] == ["재검"], 30)
    assert ledger(api, part.base)[key(second)]["verdict"] == "재검"
    check(current == "재검" and "합격" not in told, (current, told, receiver.verdicts(second)))
