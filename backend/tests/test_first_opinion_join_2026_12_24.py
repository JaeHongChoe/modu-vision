"""Where the rules of the hidden first opinion meet the one reader of an entry (``history_entries``), the damaged sample
assignment (J3-12, J3-14) and the inspection that does not open (J4-W)."""
from copy import deepcopy
import csv
import io
import json

import pytest

from backend.api.v2 import decision_records, history_entries, inspection, store
from backend.tests.photo_shown import look_line
from backend.tests.test_carried_decisions import ledger, photo, run_id
from backend.tests.test_crosscheck_verdict import project_of
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import percent
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_record_recovery_2026_12_23 import book, key, stored
from backend.tests.test_review_claude_guard_2026_12_22 import line_records  # noqa: F401  (fixture)
from backend.tests.test_settled_agreement_2026_12_23 import inspected, plant, says  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401
from backend.tests.test_unmatched_records_2026_12_23 import unread
from backend.tests.test_unreadable_files_2026_12_24 import a_folder


def seconds(plant, run):  # noqa: F811
    """The second opinions that the project keeps on this photo."""
    results = store.metadata(plant.project)[0].get("reviewResults") or {}
    return [value for name, value in results.items() if name.startswith(f"second/inspection/{key(run)}/")]


@pytest.mark.parametrize("both", [False, True], ids=["in the ledger", "in the inspection too"])
def test_a_pass_with_a_damaged_assignment_waits_for_a_decision_and_for_nobodys_second_word(plant, both):  # noqa: F811
    """While the first opinion is hidden, an inspector is told nothing of a pass that waits for its second person. A pass whose
    sample assignment cannot be read waits for a new decision of anybody instead: every page says that it is a re-check, what
    the inspector decides is their own decision, and a second person confirms that one."""
    percent(plant.manager, plant.base, 100)
    run = inspected(plant, ("first", "OK"))
    assert photo(plant.second, run)["reviewer"] is None and not ledger(plant.second, plant.base)[key(run)]["overrideHistory"]
    unread(plant, run, "no key", both=both)
    row, record = photo(plant.second, run), ledger(plant.second, plant.base)[key(run)]
    assert row["verdict"] == "REVIEW" and record["verdict"] == "재검"
    # Whose pass it was stays withheld from the inspector, as while it waited; the manager reads it.
    assert row["reviewer"] is None and not record["overrideHistory"]
    told = photo(plant.manager, run)["reviewer"], ledger(plant.manager, plant.base)[key(run)]["overrideHistory"][0]["actor"]
    assert set(told) == {stored(plant.project, key(run))["overrideHistory"][0]["actor"]}
    listed = [item["id"] for item in plant.second.get(plant.base + "/review").raise_for_status().json()["items"]]
    assert f"inspection/{key(run)}" in listed and not [item for item in listed if item.startswith("second/")], listed
    says(plant.second, run, "OK").raise_for_status()
    first, second = stored(plant.project, key(run))["overrideHistory"]
    # The entry says what stood before it, also where the photo was a re-check, and that the person knew of the assignment.
    assert (second["event"], second["previous"], second["decision"]) == ("decision", "OK", "OK") and first["actor"] != second["actor"]
    assert bool(second["act"].get("sampleUnreadable")) is both
    assert history_entries.legible(stored(plant.project, key(run))) and seconds(plant, run) == []
    assert ledger(plant.manager, plant.base)[key(run)]["secondCheck"] == "pending"
    says(plant.first, run, "OK").raise_for_status()
    assert ledger(plant.manager, plant.base)[key(run)]["verdict"] == "합격"
    # The first person had spoken on the photo before, so nothing is claimed of what was displayed to them.
    assert [opinion["firstOpinionHidden"] for opinion in seconds(plant, run)] == [False]


def test_a_number_of_the_own_list_is_taken_while_another_inspection_does_not_open(plant):  # noqa: F811
    """``require_listed`` reads the whole list. An inspection that does not open is left out of it and stops nothing else; its
    own number is an unknown item until it opens."""
    percent(plant.manager, plant.base, 100)
    here, closed = inspected(plant, ("first", "NG")), inspected(plant, ("first", "NG"))

    def claim(run):
        answer = plant.second.post(plant.base + "/review/actions", json=dict(item=f"second/inspection/{key(run)}/1", action="claim"))
        return answer.status_code, answer.json().get("code")

    back = a_folder(inspection.home(plant.project) / run_id(closed) / "run.sqlite")
    try:
        assert claim(closed) == (404, "not_found")
        assert claim(here) == (200, None)
    finally:
        back()
    plant.second.post(plant.base + "/review/actions", json=dict(item=f"second/inspection/{key(here)}/1", action="release")).raise_for_status()
    assert claim(closed) == (200, None)


@pytest.fixture
def agreed(line_records):  # noqa: F811
    """One person passes a line record in re-check, and an inspector agrees on its photo. ``change`` alters the record in
    between. Returns the record as it is kept, and how to keep and to show another one."""
    app, api, by, put, first_pass, confirm = line_records
    base, decision = put(True)
    project = project_of(app.state.core, base.rsplit("/", 1)[1])

    def write(row):
        with book(project) as db:
            db.execute("update mes.decisions set body=? where id=?", (json.dumps(row, ensure_ascii=False), decision))

    def second(change=lambda row: None):
        first_pass(base, decision, True)
        change(row := stored(project, decision))
        write(row)
        by("member")
        look_line(api, base, decision)
        confirm(base, decision, revision=len(row["overrideHistory"]), verdict="OK").raise_for_status()
        by("admin")
        return stored(project, decision)
    return second, write, lambda: ledger(api, base)[decision]


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("damaged", [False, True], ids=["every entry can be read", "an entry nobody can read"])
def test_a_second_opinion_on_a_line_record_claims_nothing_beside_an_entry_nobody_can_read(agreed, damaged):
    """``firstOpinionHidden``: an entry nobody can read could have been a word of this person, or have told them the first."""
    second, _, shown = agreed

    def odd(row):
        entry, = row["overrideHistory"]
        row["overrideHistory"] = [7, dict(entry, revision=2)]

    record = second(odd) if damaged else second()
    entry = record["overrideHistory"][-1]
    if damaged:
        # Changed as ruled on 2026-12-24 (round 3c, J6-6): the entry nobody can read is a word of nobody against passing, so
        # the first person's good waits for nobody's second opinion any more. The good given now is a disagreement with
        # that word, which only a manager settles. It is no second opinion and says nothing of the first one.
        assert (entry["event"], entry["act"]["target"], entry["opinion"], entry["decision"]) == ("disagreement", 1, "OK", None), entry
        assert "secondCheck" not in entry and "firstOpinionHidden" not in entry, entry
        assert (record["verdict"], record["humanVerdict"]) == ("재검", None)
        assert shown()["verdict"] == "재검" and not shown().get("secondOpinionBasis")
        return
    assert entry["secondCheck"] == "agreed" and entry["firstOpinionHidden"] is not damaged, entry
    assert shown()["secondOpinionBasis"] == ("readable" if damaged else "hidden")


def behind_an_earlier_undo(agreed, damaged):  # noqa: F811
    """An undo in the form of an earlier version stands as that version stored it, and nothing before it is opened again
    (``verdicts.LEGACY``), except a word of nobody (R267). The earlier words are the second person's own, so only that entry
    decides what can be said of the first opinion."""
    second, _, shown = agreed
    own = dict(actor="member", at="2026-12-01T00:00:00+00:00")

    def odd(row):
        entry, = row["overrideHistory"]
        row["overrideHistory"] = [7 if damaged else dict(own, revision=1, previous=None, decision="OK"),
                                  dict(own, revision=2, event="undo", previous="OK", decision=None), dict(entry, revision=3)]
        row["legacyState"] = dict(revision=2, state=dict(verdict="재검", reasons=["held"], humanVerdict=None, lineSecondCheck=None))

    return second(odd)["overrideHistory"][-1], shown()


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("damaged", [False, True], ids=["every entry can be read", "an entry nobody can read"])
def test_the_same_where_a_second_opinion_is_still_asked_for_behind_such_an_entry(agreed, damaged):
    entry, shown = behind_an_earlier_undo(agreed, damaged)
    if damaged:
        # Changed with R267: a word of nobody stays behind that undo, so the good given now is a disagreement with it, as
        # it is without the undo (above). Nobody's second opinion is asked for.
        assert (entry["event"], entry["act"]["target"], entry["opinion"], entry["decision"]) == ("disagreement", 1, "OK", None), entry
        assert "secondCheck" not in entry and not shown.get("secondOpinionBasis"), (entry, shown)
        return
    assert entry["secondCheck"] == "agreed" and entry["firstOpinionHidden"] is True, entry
    assert shown["secondOpinionBasis"] == "hidden"


@pytest.mark.usefixtures("opened_release")
def test_an_entry_nobody_can_read_waits_for_a_manager_also_before_an_earlier_undo(agreed):
    assert behind_an_earlier_undo(agreed, True)[1]["verdict"] == "재검"


@pytest.mark.usefixtures("opened_release")
def test_what_an_entry_says_of_the_first_opinion_counts_only_where_the_entry_is_taken(agreed):
    second, write, shown = agreed
    record = second()
    assert (shown()["verdict"], shown()["secondOpinionBasis"]) == ("합격", "hidden")
    for name, value in (("revision", "2"), ("firstOpinionHidden", []), ("firstOpinionHidden", 1), ("at", "no time")):
        row = deepcopy(record)
        row["overrideHistory"][1][name] = value
        write(row)
        assert (shown()["verdict"], shown()["secondOpinionBasis"]) == ("재검", "unknown"), (name, value)


@pytest.mark.usefixtures("opened_release")
def test_a_damaged_entry_of_one_line_record_takes_the_list_from_nobody(agreed):
    """What an undo says of the decision that stands again is read only where ``history_entries`` takes the entry."""
    second, write, shown = agreed
    record = second()
    row = record["overrideHistory"][0]
    for restored in ("a text", 7, [], {}, dict(actor=[], at={}), dict(actor=row["actor"], at=row["at"])):
        undo = dict(actor="member", at=row["at"], revision=3, event="undo", previous="OK", decision=None,
                    act=dict(kind="undo", target=2), restored=restored)
        write(dict(record, overrideHistory=[*record["overrideHistory"], undo]))
        assert shown()["overrideHistory"][2]["restored"] == restored


def test_a_damaged_part_check_of_one_photo_takes_no_list_from_the_others(plant):  # noqa: F811
    """The record of a photo keeps who checked the part itself (written before ``shown.refuse_part``). What cannot be read
    there is left out, in the list and in both files."""
    base = plant.base
    first, second = (inspected(plant, ("first", "OK")) for _ in range(2))
    row = stored(plant.project, key(first))
    assert "partCheck" not in row

    def answers(value):
        with book(plant.project) as db:
            db.execute("update mes.decisions set body=? where id=?", (json.dumps(dict(row, partCheck=value)), key(first)))
        given = {name: plant.manager.get(base + "/decisions", params=dict(limit=1000, format=name)) for name in ("json", "jsonl", "csv")}
        assert {name: answer.status_code for name, answer in given.items()} == dict.fromkeys(given, 200), value
        table = csv.DictReader(io.StringIO(given["csv"].content.decode("utf-8-sig")))
        return ({item["decisionId"]: item for item in given["json"].json()["items"]},
                {item["decisionId"]: item for item in map(json.loads, given["jsonl"].text.splitlines())},
                {item["판정 번호"]: item for item in table})

    whole = dict(by="first", at="2026-12-20T00:00:00+00:00", note="checked")
    before = answers(whole)
    assert all({key(first), key(second)} <= rows.keys() for rows in before)
    assert [rows[key(first)].get("partCheck") for rows in before[:2]] == [whole, whole]
    assert before[2][key(first)]["부품 직접 확인"].startswith("checked (first · 2026-12-20 ")
    for value, taken, cell in (
            *((value, None, "") for value in (None, "x", 7, True, [], ["x"], {}, dict(note=7), dict(whole, note=None))),
            (dict(whole, by=7), dict(whole, by=None), "checked ( · 2026-12-20 "),
            (dict(whole, at=7), dict(whole, at=None), "checked (first · "), (dict(whole, at=[]), dict(whole, at=None), "checked (first · ")):
        now = answers(value)
        for rows, was in zip(now, before):
            shown, kept = rows.pop(key(first)), dict(was)
            whole_row = dict(kept.pop(key(first)))
            assert rows == kept, value   # the others are whole
            for name in ("partCheck", "부품 직접 확인"):
                whole_row.pop(name, None)
            found = shown.pop("partCheck", None), shown.pop("부품 직접 확인", cell)
            assert found[0] == (None if rows is now[2] else taken) and (found[1].startswith(cell) if cell else not found[1]), value
            assert shown == whole_row, value


def test_the_basis_of_an_opinion_on_a_photo_is_found_by_the_place_of_its_entry():
    """An entry whose number is damaged stands at its place all the same; what was stored of the opinion is in the catalogue."""
    entry = dict(revision="1", event="decision", decision="OK", previous=None, actor="first", at="2026-12-24T00:00:00+00:00", pid=1)
    row = dict(source="run", decisionId="run-1", runId="run", rowId=1, overrideHistory=[entry, dict(event="unreadable")])
    for hidden, basis in ((True, "hidden"), (False, "readable"), (None, "unknown")):
        kept = {"second/inspection/run-1/1": {} if hidden is None else dict(firstOpinionHidden=hidden)}
        assert decision_records.opinion_basis(row, dict(reviewResults=kept)) == basis
    assert decision_records.opinion_basis(row, json.loads("{}")) is None
