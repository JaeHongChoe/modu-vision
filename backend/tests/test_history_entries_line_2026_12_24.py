"""The same for a record of a production line, whose history has a form of its own (``history_entries.of_line``): every key of
every entry with every odd value in turn. The list says what the answer to a request that is sent again rests on (``carried.derive_line``), and a pass
only where the one reader takes every entry and the people behind the pass are still there; the review list asks for a person
exactly where it is none."""
import json
import sqlite3
from contextlib import closing
from copy import deepcopy
from itertools import product

import httpx
import pytest

from backend.api.v2 import carried, decision_records, history_entries, store
from backend.tests.photo_shown import keep_line_photo, look_line, settled_line
from backend.tests.test_api_v2 import png
from backend.tests.test_carried_decisions import ledger
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import percent
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: F401
from backend.tests.test_history_entries_2026_12_24 import ABSENT, TEXTS, VALUES, put, same
from backend.tests.test_record_recovery_2026_12_23 import book, damage, stored
from backend.tests.test_settled_agreement_2026_12_23 import plant  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401

LINE = "line-pass"
ENTRY = ("revision", "event", "previous", "decision", "actor", "at", "act", "opinion", "secondCheck", "firstReviewer", "reason",
         "partChecked", "photoUnreadable", "note", "visibleMs", "seen", "restored", "firstOpinionHidden")
ACT = ("kind", "target", "verdict", "via", "pending", "confirms", "held", "sampleUnreadable")
KEYS = (*ENTRY, *(f"act.{name}" for name in ACT))
FEW = "only some entries have it, so there is nothing to miss"
NAMES = "a name of an account, though nobody of the project has it"
SHOWN = "it is shown, and no verdict rests on it"
# What is taken on purpose, with its reason.
TAKEN = {
    "event": {ABSENT: "a decision has none", "null": "a decision has none"},
    "previous": {"null": "nothing stood before"},
    "decision": {"null": "nothing stood after an undo"},
    "actor": dict.fromkeys(TEXTS, NAMES),
    "act": {ABSENT: "a version before 2026-12-19 wrote none: a decision is read as what it says"},
    "opinion": {ABSENT: FEW, "null": SHOWN},
    "secondCheck": {ABSENT: FEW},
    "firstReviewer": {ABSENT: FEW, **dict.fromkeys(("null", *TEXTS), SHOWN)},
    "reason": {ABSENT: FEW, **dict.fromkeys(("null", *TEXTS), SHOWN)},
    "partChecked": {ABSENT: FEW, "true": "a person checked the part"},
    "photoUnreadable": {ABSENT: FEW, "true": "a person knew that the photo could not be read"},
    "note": {ABSENT: FEW, **dict.fromkeys(("nothing", "a blank", *TEXTS), "a person's own words")},
    "visibleMs": {ABSENT: FEW, **dict.fromkeys(("0", "2^80"), "how long the photo was shown: no verdict rests on it")},
    "seen": {ABSENT: FEW, "{}": "what a browser measured: no verdict rests on its keys"},
    "restored": {ABSENT: FEW},
    "firstOpinionHidden": {ABSENT: FEW, **dict.fromkeys(("true", "false"), "it is shown, and no verdict rests on it")},
    "act.target": {ABSENT: "an undo that names nothing takes nothing back", "null": "the same"},
    "act.via": {ABSENT: FEW},
    "act.pending": {ABSENT: FEW, "true": "a decision that waits for a second person", "false": "one that does not"},
    "act.confirms": {ABSENT: FEW, "true": "it gives way to a reject of the same picture"},
    "act.held": {ABSENT: FEW, "null": "nothing stood against it", "{}": "the same"},
    "act.sampleUnreadable": {ABSENT: FEW, "true": "the person knew that the assignment says nothing"},
}


def with_photo(project):
    """The line kept the photo of the record: a second person can agree only on that."""
    keep_line_photo(project, LINE, png(dot=0))


def act_on(person, url, index, verdict):
    """As the screen: the photo is shown when one was kept, and the statement about the part is sent only when it is asked for."""
    def put(**stated):
        return person.put(url, json=dict(verdict=verdict, revision=index, visibleMs=700, seen=dict(scale=.5), **stated))

    if verdict == "OK":
        base, record = url.split("/line-decisions/")
        look_line(person, base, record.split("/")[0])
    said = put()
    if said.status_code == 422 and said.json()["code"] == "part_check_required":
        said = put(partChecked=True, note="checked")
    said.raise_for_status()


SETTLE = ("settlement", "settle")
SAID, UNDONE, AGREED, OBJECTED = (None, "decide"), ("undo", "undo"), (None, "agree"), ("disagreement", "disagree")
STORIES = {   # the setting; who says what (the last one leaves a pass); and the entries that leaves: (event, kind)
    "said again": (0, (("first", "OK"), ("first", None), ("first", "OK")), [SAID, UNDONE, SAID]),
    "agreed": (100, (("first", "OK"), ("first", None), ("first", "OK"), ("second", "OK")), [SAID, UNDONE, SAID, AGREED]),
    "taken back": (0, (("second", "NG"), ("second", None), ("first", "OK")), [SAID, UNDONE, SAID]),
    "settled": (0, (("second", "NG"), ("first", "OK"), ("manager", "settle")), [SAID, OBJECTED, SETTLE]),
    "contradicted": (100, (("first", "OK"), ("first", None), ("first", "OK"), ("second", "NG"), ("first", "OK"), ("manager", "settle")),
                     [SAID, UNDONE, SAID, OBJECTED, OBJECTED, SETTLE]),
    # The other person steps aside, and the author of the reject changes it.
    "stood aside": (0, (("second", "NG"), ("first", "OK"), ("first", None), ("second", "OK")), [SAID, OBJECTED, UNDONE, SAID]),
    # Undo on what somebody else decided, as the versions of 2026-12-19 called it; the author of the reject changes it.
    "undone by another": (0, (("second", "NG"), ("first", None), ("start", "called undo"), ("second", "OK")),
                          [SAID, ("undo", "disagree"), SAID]),
    # The record is lost and a start knows that it was a reject, of nobody who is named: in the form of a line entry, and in
    # the one that a start of 2026-12-23 wrote.
    "recovered": (0, (("second", "NG"), ("start", "damaged"), ("first", "OK"), ("manager", "settle")), [SAID, OBJECTED, SETTLE]),
    "recovered before": (0, (("second", "NG"), ("start", "damaged before"), ("first", "OK"), ("manager", "settle")),
                         [("decision", "decide"), OBJECTED, SETTLE]),
}


def keep(project, row):
    with book(project) as db:
        db.execute("update mes.decisions set body=? where id=?", (json.dumps(row, ensure_ascii=False), LINE))


def tell(plant, url, setting, steps, each=lambda: None):  # noqa: F811
    from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart

    percent(plant.manager, plant.base, setting)
    if setting:   # the second person agrees on the photo only (``shown.require``)
        keep_line_photo(plant.project, LINE, png(dot=0))
    for who, said in steps:
        index = len(stored(plant.project, LINE)["overrideHistory"])
        if said == "settle":
            settled_line(plant.manager, url, index).raise_for_status()
        elif said == "called undo":
            record = stored(plant.project, LINE)
            assert record["overrideHistory"][-1]["event"] == "disagreement"
            record["overrideHistory"][-1]["event"] = "undo"
            keep(plant.project, record)
        elif who == "start":
            damage(plant.project, LINE)
            _restart(plant.project, service=True)
            record = stored(plant.project, LINE)
            entry, = record["overrideHistory"]
            assert entry["actor"] is None and record["verdict"] == "불합격", record
            if said == "damaged before":
                entry.update(event="decision", reason=None)
                keep(plant.project, record)
        else:
            act_on(getattr(plant, who), url, index, said)
        each()


# The pass waits all the same: ``{(place in the story, key, value)}``.
# The entry of the other person who says good behind a settlement (two people outweigh the reject): it has to be read, to say
# good, and to have its act.
BEHIND = {"settled": 1, "recovered": 1, "recovered before": 1, "contradicted": 4}
SILENT = {("opinion", ABSENT), ("opinion", "null"), ("act", ABSENT)}
PENDING = {(2, "act.pending", "true")}
NOT_TAKEN_BACK = {*((place, "actor", said) for place in (0, 1) for said in VALUES),   # only the author of a reject takes it back
                  (1, "act.target", ABSENT), (1, "act.target", "null")}               # and the undo has to name it
WAITS = {"said again": PENDING, "taken back": PENDING | NOT_TAKEN_BACK,
         # The author of the reject says good, and nobody else can say it for them.
         **{story: {(last, "act.pending", "true"), *((0, "actor", said) for said in VALUES), *((last, "actor", said) for said in TEXTS)}
            for story, last in (("undone by another", 2), ("stood aside", 3))}}
# An undo after which the reject stands says so (``decision``). When it no longer says that it is an undo, it reads as a reject
# of whoever pressed it.
WAITS["stood aside"] |= {(2, "event", ABSENT), (2, "event", "null")}
# Every good that a settlement counts says who gave it and when, an earlier one of the same person too (and the first one here is
# taken back only by its own author).
WAITS["contradicted"] = {(2, "at", "null"), (2, "actor", "null"), (0, "actor", "null")}


RESTS = {"agreed": (2, 3)}   # the entries that the pass rests on: elsewhere it is the last one


def unsigned(story, history, place, name, said):
    """Another entry that names nobody, or no time: the reader takes it, and it is nobody's word."""
    return said == "null" and name in ("actor", "at") and place not in RESTS.get(story, (len(history) - 1,))


def taken(entry, name, said):
    if name == "decision" and entry["act"]["kind"] in ("decide", "agree", "settle"):
        return False   # it says the same as its act
    if name == "event" and entry.get("event") or name == "act" and entry.get("event") == "settlement":
        return False   # what is no decision always said so, and a settlement always had its act
    return said in TAKEN.get(name, {})


def asked_for(plant):  # noqa: F811
    """Does the review list ask for a person for this record?"""
    return any(item["id"].endswith(LINE) for item in plant.manager.get(plant.base + "/review").raise_for_status().json()["items"])


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("story", STORIES)
def test_every_value_in_every_entry_of_a_line_record(plant, line, story):  # noqa: F811
    project = plant.project
    setting, steps, kinds = STORIES[story]
    tell(plant, line[0], setting, steps)
    record = stored(project, LINE)
    history = record["overrideHistory"]
    assert [(entry.get("event"), entry["act"]["kind"]) for entry in history] == kinds

    def answered(db, row):
        return carried.derive_line(db, deepcopy(row))[0]["verdict"]

    def seen(row):
        keep(project, row)
        with book(project) as db:
            sent = answered(db, row)
        return ledger(plant.manager, plant.base)[LINE]["verdict"], sent

    assert seen(record) == ("합격", "합격") and not asked_for(plant), record
    # A line record has no inspection to be written again from. An entry nobody can read could have been a reject, so no
    # person's good ends its wait: a settlement does, with two people's good behind it.
    settled = len(kinds) - 1 if kinds[-1] == SETTLE else 0
    different, listed = [], set()
    for place, entry in enumerate(history):
        for name in KEYS:
            for said, value in VALUES.items():
                row = deepcopy(record)
                put(row["overrideHistory"][place], name, value)
                stands = same(row, record) or (place, name, said) not in WAITS.get(story, ()) and (
                    taken(entry, name, said) and not (place == BEHIND.get(story) and (name, said) in SILENT)
                    or not settled and unsigned(story, history, place, name, said)
                    or place < settled and place != BEHIND.get(story))
                if (now := seen(row)) != (("합격",) * 2 if stands else ("재검",) * 2):
                    different.append((place, name, said, "stands" if stands else "waits", now))
                # The review list, once for each key with a value that is refused, and once with one that is taken.
                if (place, name, stands) not in listed and not same(row, record):
                    listed.add((place, name, stands))
                    if asked_for(plant) == stands:
                        different.append((place, name, said, "is not asked for" if not stands else "is asked for"))
    assert not different, "\n".join(map(str, (len(different), *different)))
    if kinds[-1] == SETTLE:
        # Before the manager settled it, no value of any key makes a pass of it.
        before, passes = dict(record, overrideHistory=history[:-1], humanVerdict=None, verdict="재검"), []
        with book(project) as db:
            for place, name, said in product(range(len(history) - 1), KEYS, VALUES):
                row = deepcopy(before)
                put(row["overrideHistory"][place], name, VALUES[said])
                if answered(db, row) == "합격":
                    passes.append((place, name, said))
        assert not passes, "\n".join(map(str, (len(passes), *passes)))
    assert seen(record) == ("합격", "합격")


@pytest.mark.usefixtures("opened_release")
def test_a_reject_that_a_start_wrote_is_a_reject_of_nobody_in_both_forms(plant, line):  # noqa: F811
    """A line record nobody could read, of which the start knows that it was a reject (J5-1): the pass of one person is a
    different opinion, the same picture stays held, and only a manager's settlement ends it. So also after a comparison that
    derives every line record again, which asks for no person at all."""
    from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart

    url, send = line
    original = stored(plant.project, LINE)

    def words():
        with book(plant.project) as db:
            return [word for word, in db.execute("select word from mes.line_words where id=?", (LINE,))]

    for form in ("damaged", "damaged before"):
        keep(plant.project, original)
        tell(plant, url, 0, (("second", "NG"), ("start", form)))
        entry, = stored(plant.project, LINE)["overrideHistory"]
        assert history_entries.of_line(entry, 1), entry
        for again in (dict(service=True), dict(upgrade=True, service=True)):   # each start, and the comparison of every record
            assert ledger(plant.manager, plant.base)[LINE]["verdict"] == "불합격", (form, again)
            assert send().raise_for_status().json()["verdict"] == "불합격", (form, again)
            assert words() == ["reject"], (form, again)
            _restart(plant.project, **again)
        act_on(plant.first, url, 1, "OK")
        for again in (dict(service=True), dict(upgrade=True, service=True)):
            record = stored(plant.project, LINE)
            assert (record["verdict"], record["humanVerdict"]) == ("재검", None), (form, record)
            assert send().raise_for_status().json()["verdict"] == "재검" and asked_for(plant)
            assert words() == ["disputed"], (form, words())   # the picture is held for every other part
            assert send("another").raise_for_status().json()["verdict"] != "합격"
            _restart(plant.project, **again)
        act_on(plant.second, url, 2, "OK")
        assert ledger(plant.manager, plant.base)[LINE]["verdict"] == "재검"   # no number of people ends it
        tell(plant, url, 0, (("manager", "settle"),))
        assert ledger(plant.manager, plant.base)[LINE]["verdict"] == "합격"


@pytest.mark.usefixtures("opened_release")
def test_a_pass_an_earlier_head_gave_over_such_a_reject_waits_from_the_next_start_on(plant, line):  # noqa: F811
    from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart

    tell(plant, line[0], 0, (("second", "NG"), ("start", "damaged before"), ("first", "OK")))
    record = stored(plant.project, LINE)
    # As it was stored: the entry of the reject was one nobody could read, so the pass was a decision and stood.
    record["overrideHistory"][1] = {key: value for key, value in record["overrideHistory"][1].items() if key not in ("event", "opinion")} | dict(
        decision="OK", act=dict(kind="decide", verdict="OK", pending=False))
    keep(plant.project, dict(record, verdict="합격", humanVerdict="OK", reasons=["operator_decision"]))
    assert ledger(plant.manager, plant.base)[LINE]["verdict"] != "합격"
    _restart(plant.project, service=True)
    assert stored(plant.project, LINE)["verdict"] != "합격"
    assert line[1]().raise_for_status().json()["verdict"] != "합격"


@pytest.mark.usefixtures("opened_release")
def test_an_undo_of_another_person_in_its_old_form_takes_nothing_back(plant, line):  # noqa: F811
    """``event`` undo and ``act.kind`` disagree (until 2026-12-22): the pass of the author of the reject stands, also after
    the record is derived again, and a pass of the person who pressed undo does not."""
    from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart

    original = stored(plant.project, LINE)
    for person, verdict in (("second", "합격"), ("first", "재검")):
        keep(plant.project, original)
        tell(plant, line[0], 0, (("second", "NG"), ("first", None), ("start", "called undo"), (person, "OK")))
        for _ in range(2):
            assert ledger(plant.manager, plant.base)[LINE]["verdict"] == verdict, person
            _restart(plant.project, upgrade=True, service=True)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("ending", ["a reject", "a start"])
def test_what_ends_the_wait_of_a_good_whose_history_cannot_be_read(plant, line, ending):  # noqa: F811
    """The record is stored as a pass, so an OK of anybody is the word it already has (row R81), and an undo finds nothing it
    could take back. After a reject or a start an OK is taken, and is a different opinion: nobody can say that the entry was
    no reject, so a manager settles it."""
    from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart

    url, _ = line
    tell(plant, url, 0, (("first", "OK"),))
    record = stored(plant.project, LINE)
    record["overrideHistory"][-1]["revision"] = -1
    keep(plant.project, record)
    for person, said in product((plant.first, plant.second), ("OK", None)):
        assert ledger(plant.manager, plant.base)[LINE]["verdict"] == "재검" and asked_for(plant)
        with pytest.raises(httpx.HTTPStatusError) as refused:
            act_on(person, url, 1, said)
        assert refused.value.response.status_code == 409
    if ending == "a start":
        _restart(plant.project, service=True)
        assert ledger(plant.manager, plant.base)[LINE]["verdict"] == "재검" and asked_for(plant)
    else:
        act_on(plant.first, url, 1, "NG")
        assert ledger(plant.manager, plant.base)[LINE]["verdict"] == "불합격"
    act_on(plant.first, url, len(stored(plant.project, LINE)["overrideHistory"]), "OK")
    assert stored(plant.project, LINE)["overrideHistory"][-1]["event"] == "disagreement"
    assert ledger(plant.manager, plant.base)[LINE]["verdict"] == "재검" and asked_for(plant)
    tell(plant, url, 0, (("manager", "settle"),))
    assert ledger(plant.manager, plant.base)[LINE]["verdict"] == "합격" and not asked_for(plant)


STORIES_KEPT = {   # a line record that waits, and whether a reject of a person is still in it
    "a different opinion": ((("second", "NG"), ("first", "OK")), True),
    "a second person's reject, contradicted": ((("first", "OK"), ("second", "NG"), ("first", "OK")), True),
    "settled as good with one good": ((("second", "NG"), ("first", None), ("manager", "settle")), True),
    "a pass that waits for its second person": ((("first", "OK"), ("first", None), ("first", "OK")), False),
    "a reject its author took back": ((("second", "NG"), ("second", None)), False),
}


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("lost", ["the record", "the record and its word on the picture"])
@pytest.mark.parametrize("story", STORIES_KEPT)
def test_a_reject_nobody_settled_survives_the_recovery_of_its_record(plant, line, story, lost):  # noqa: F811
    """J6-1. The record waits, and its row is lost. The start writes the reject back as the one of nobody while a word
    against passing stands, by the index or, without it, by the trends: then each person's good is a different opinion and a manager settles
    it. Where nothing of a reject is left a person's good is enough."""
    from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart

    url, send = line
    steps, kept = STORIES_KEPT[story]
    tell(plant, url, 100 if "second person" in story else 0, steps)
    assert ledger(plant.manager, plant.base)[LINE]["verdict"] == "재검"
    for again in (1, 2):   # also the reject of nobody, disputed and lost once more
        damage(plant.project, LINE)
        with closing(sqlite3.connect(store.v2_dir(plant.project) / decision_records.FILE)) as db, db:   # the row cannot be read
            if again == 1 or lost == "the record":   # a word that was lost is written again only with the line's own picture
                assert db.execute("select word from line_words where id=?", (LINE,)).fetchone() == ("disputed" if kept else "review",)
            if lost != "the record":
                db.execute("delete from line_words where id=?", (LINE,))
        _restart(plant.project, service=True)
        history = stored(plant.project, LINE)["overrideHistory"]
        assert [(entry["actor"], entry["decision"]) for entry in history] == ([(None, "NG")] if kept else [])
        if not kept:
            break
        percent(plant.manager, plant.base, 0)
        for person in (plant.first, plant.second, plant.manager):
            act_on(person, url, len(stored(plant.project, LINE)["overrideHistory"]), "OK")
            assert ledger(plant.manager, plant.base)[LINE]["verdict"] == "재검" and asked_for(plant)
        assert send().raise_for_status().json()["verdict"] == "재검"
    percent(plant.manager, plant.base, 0)
    tell(plant, url, 0, (("manager", "settle"),) if kept else (("first", "OK"),))
    assert ledger(plant.manager, plant.base)[LINE]["verdict"] == "합격" and not asked_for(plant)


@pytest.mark.parametrize("lost", ["the record", "the record and the index"])
def test_a_reject_beside_a_good_survives_the_recovery_of_a_photo(plant, lost):  # noqa: F811
    """The same question to an inspected photo, whose inspection keeps the whole history."""
    from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart
    from backend.tests.test_record_recovery_2026_12_23 import key
    from backend.tests.test_settled_agreement_2026_12_23 import inspected, says

    run = inspected(plant, ("second", "NG"), ("first", "OK"))
    damage(plant.project, key(run), index=lost != "the record")
    _restart(plant.project, service=True)
    with book(plant.project) as db:
        assert db.execute("select decision from mes.photo_decisions where run=?", (key(run).rpartition("-")[0],)).fetchall() == [("NG",)]
        assert db.execute("select count(*) from mes.photo_disputes where run=?", (key(run).rpartition("-")[0],)).fetchone()[0] == 1
    for person in (plant.first, plant.manager):
        says(person, run, "OK", override=True).raise_for_status()
        assert ledger(plant.manager, plant.base)[key(run)]["verdict"] == "재검"
