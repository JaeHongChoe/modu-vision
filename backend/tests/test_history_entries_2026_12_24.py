"""The one reader of an entry (``history_entries``) and of a sample assignment (``field_evidence.complete``), asked of every
key of every entry the product writes and of every key every version wrote into an assignment, with every odd value in
turn. Whoever shows, counts, filters or sends the verdict has to say what the one reader says of the record, and a value
that is taken on purpose stands here by name with its reason (``TAKEN``, ``SUPPORTS``, ``SAMPLE``)."""
import json
from copy import deepcopy

import pytest

from backend.api.v2 import carried, field_evidence, history_entries
from backend.tests.test_carried_decisions import ledger, photo
from backend.tests.test_crosscheck_join_recheck_4_2026_12_24 import views, write
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import percent
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: F401
from backend.tests.test_deleted_reject_2026_12_23 import deleted
from backend.tests.test_record_recovery_2026_12_23 import book, key, stored
from backend.tests.test_settled_agreement_2026_12_23 import inspected, plant, says  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401

ABSENT = "absent"
VALUES = {ABSENT: ABSENT, "null": None, "nothing": "", "a blank": " ", "0": 0, "-1": -1, "1.0": 1.0, "true": True, "'1'": "1", "[]": [],
          "{}": {}, "2^80": 2 ** 80, "a text": "no time"}
ENTRY = ("pid", "revision", "event", "previous", "decision", "actor", "at", "act", "closureReason", "visibleMs", "stands", "reason")
ACT = ("kind", "target", "verdict", "via", "opinion", "sorting", "unverified", "repeatEnded", "sampleUnreadable", "reason")
KEYS = (*ENTRY, *(f"act.{name}" for name in ACT))

# ---------------------------------------------------------------- what is taken on purpose, and why

ABSENT_BEFORE = "most entries have none of it, so there is nothing to miss"
NAMES = "a name of an account, though nobody of the project has it"
NOT_KNOWN = "how a start writes down who or when nobody could read (``record_recovery``): a word of nobody's"
# {key: {value: why}} for an entry that no good rests on. The good that stands is asked for more (``RESTING``).
TAKEN = {
    "previous": {"null": "nothing stood before the first decision; it is shown, and no verdict rests on it"},
    "decision": {"null": "nothing stood after an action that left the photo waiting; the act says what was said"},
    "actor": {"null": NOT_KNOWN, "'1'": NAMES, "a text": NAMES},
    "at": {"null": NOT_KNOWN},
    "act": {ABSENT: "a version before 2026-12-19 wrote none: the row is read as what it says"},
    "closureReason": {ABSENT: ABSENT_BEFORE},
    "visibleMs": {ABSENT: ABSENT_BEFORE, "0": "how long the photo was shown: only a report of hasty decisions reads it",
                  "2^80": "the same: any length of time from 0 on"},
    "stands": {ABSENT: ABSENT_BEFORE},
    "reason": {ABSENT: ABSENT_BEFORE, "null": "an entry without a settlement has null there", "'1'": "a person's own words",
               "a text": "a person's own words"},
    "act.target": {ABSENT: "an undo that names nothing takes nothing back, and a disagreement holds without it"},
    "act.verdict": {ABSENT: ABSENT_BEFORE},
    "act.via": {ABSENT: "a disagreement whose way is not known is read as one against the pass"},
    "act.opinion": {ABSENT: "a disagreement without words of its own says good of nothing"},
    "act.sorting": {ABSENT: ABSENT_BEFORE},
    "act.unverified": {ABSENT: ABSENT_BEFORE, "true": "a decision of an earlier version, whose good is none of the two behind a settled pass"},
    "act.repeatEnded": {ABSENT: ABSENT_BEFORE, "true": "the author of a repeated reject had taken it back"},
    "act.sampleUnreadable": {ABSENT: ABSENT_BEFORE, "true": "the person knew that the assignment says nothing"},
    "act.reason": {ABSENT: ABSENT_BEFORE, "'1'": "a word nobody asks for outside a return", "a text": "a word nobody asks for outside a return"},
}
RESTING = ("decision", "actor", "at")   # what may be null elsewhere is needed where the good stands
WAITED = ("decision", "settlement")   # nothing stood after a settlement that a defect opinion held at first; its act says what it was
MARK = {"true": "it is asked for after an undo alone, and there is no second one"}


def taken(entry, place, name):
    """The values the one reader takes for this key of this entry, as this test says them (not as the program does).
    ``place``: ``rests`` where the good of the pass rests on this entry."""
    act = entry.get("act") or {}
    found = dict(TAKEN.get(name, {}))
    if name in RESTING and place == "rests" and (name, entry["event"]) != WAITED:
        found.pop("null")
    if name == "stands" and entry["event"] in ("decision", "settlement"):
        found.update(MARK)
    if name == "closureReason" and entry["decision"] == "NG":
        found.update({"'1'": "a photo that is closed is a reject", "a text": "a photo that is closed is a reject"})
    if name == "act.verdict" and act["kind"] in ("decide", "disagree", "settle") or name == "act.reason" and act["kind"] == "return":
        found.pop(ABSENT)
    return set(found)


# The record can be read, and the pass waits all the same, since somebody is missing behind it. ``{(place, key, value)}``
ANOTHER = {("rests", "actor", "'1'"), ("rests", "actor", "a text")}   # the second person agreed with somebody else
SUPPORTS = {   # with the check on
    "changed": ANOTHER, "returned": ANOTHER,
    "settled": {("supports", "actor", "null"), ("supports", "at", "null"), ("supports", "act", ABSENT), ("supports", "act.opinion", ABSENT),
                ("rests", "act.unverified", "true")},   # two people stand behind a settled pass
    # Whatever the check says: only the author of the reject takes it back.
    "another record": {*ANOTHER, ("rests", "act", ABSENT), ("rests", "act.unverified", "true")},   # a first row can be a repeat (its author never said it)
}


def put(entry, name, value):
    where, name = (entry["act"], name[4:]) if name.startswith("act.") else (entry, name)
    if value is ABSENT:
        where.pop(name, None)
    else:
        where[name] = value


def same(row, record):
    return json.dumps(row) == json.dumps(record)   # 1.0 is not true there


def undone(person, run):
    row, summary = photo(person, run), person.get(run).raise_for_status().json()
    person.delete(run + "/photos/1/decision", params=dict(revision=row["decisionRevision"],
                                                          policyRevision=summary["policyRevision"])).raise_for_status()


def settled(plant):
    """A reject, a pass that disagrees with it, and the settlement of a manager, as a pass."""
    return [inspected(plant, ("first", "NG"), ("second", "OK"), ("manager", "settle"))], ["other", "supports", "rests"]


def agreed_again(plant, run):
    percent(plant.manager, plant.base, 100)
    says(plant.first, run, "OK").raise_for_status()
    says(plant.second, run, "OK").raise_for_status()


def changed(plant):
    """A reject that its author changed, taken back, and said again; the second person agrees."""
    percent(plant.manager, plant.base, 0)
    run = inspected(plant, ("first", "NG"), ("first", "OK"))
    undone(plant.first, run)
    agreed_again(plant, run)
    return [run], ["other", "other", "other", "rests"]


def same_picture(plant):
    """The next inspections are of the picture of the last one."""
    here = next(plant.dots) - 1
    plant.dots = iter([here, here, *range(here + 1, here + 40)])


def returned(plant):
    """A repeated reject that the server took back when its original ended, and a decision of the photo's own."""
    percent(plant.manager, plant.base, 0)
    original = inspected(plant, ("first", "NG"))
    same_picture(plant)
    run = inspected(plant)
    assert ledger(plant.manager, plant.base)[key(run)]["decisionSourceRun"]
    undone(plant.first, original)
    carried.flush(plant.project, force=True)
    agreed_again(plant, run)
    return [run], ["other", "other", "rests"]


def another_record(plant):
    """The author of a reject says good of the same picture later, after the inspection of the reject was deleted: a pass of
    somebody else in a third inspection stands on that."""
    percent(plant.manager, plant.base, 0)
    first = inspected(plant, ("first", "NG"))
    deleted(plant.manager, first)
    same_picture(plant)
    later_one, third = inspected(plant), inspected(plant)
    percent(plant.manager, plant.base, 100)
    for run, people in ((later_one, (plant.first, plant.second)), (third, (plant.second, plant.manager))):
        for person in people:
            says(person, run, "OK").raise_for_status()
    return [third, later_one], ["rests"]


STORIES = {"settled": settled, "changed": changed, "returned": returned, "another record": another_record}


def seen(plant, run):
    odd = views(plant, run)
    assert odd[0] == odd[1] and odd[2], odd   # Python and SQL read the record alike
    return odd


def pages(plant, run, change, record):
    """The pages of the pass, and those of a pass that is held: ``change`` is the record as it is, and then with an entry
    nobody can read."""
    write(plant.project, change, record)
    passes = seen(plant, run)
    row = deepcopy(record)
    row["overrideHistory"].append(7)
    write(plant.project, change, row)
    held = seen(plant, run)
    assert passes[3:5] == ("합격", "OK") and held[3:5] == ("재검", "REVIEW") and passes[3:] != held[3:], (passes, held)
    return passes[3:], held[3:]


CASES = [(story, index, setting) for story, entries in (("settled", 3), ("changed", 4), ("returned", 3), ("another record", 1))
         for index in range(entries) for setting in (100, 0)]


def every_value(plant, story, index, setting):
    """One entry of one history: every key with every value (``CASES``, which three files share out among them)."""
    runs, places = STORIES[story](plant)
    change = runs[-1]   # the record that is damaged; the pages are those of ``runs[0]``
    record = stored(plant.project, key(change))
    history, place = record["overrideHistory"], places[index]
    assert len(history) == len(places) == 1 + max(one for name, one, _ in CASES if name == story), history
    percent(plant.manager, plant.base, setting)
    known, different, beside = pages(plant, runs[0], change, record), [], {}
    for name in KEYS:
        for said, value in VALUES.items():
            row = deepcopy(record)
            put(row["overrideHistory"][index], name, value)
            reads = said in taken(history[index], place, name) or same(row, record)
            write(plant.project, change, row)
            stands = reads and not ((place, name, said) in SUPPORTS.get(story, ()) and (setting or story == "another record"))
            now = seen(plant, runs[0])
            if reads and not stands and change is not runs[0]:
                # The pass that rested on this record waits. The record itself waits too (its second person agreed with
                # somebody else), or it is a pass, and the pages of the project say one more. They say it alike each time.
                expected = known[1] if now[3:5] != known[1][:2] or now[3:] == known[1] else beside.setdefault("pages", now[3:])
            else:
                expected = known[0 if stands else 1]
            if (now[3:] != expected or history_entries.legible(row) != reads
                    or change is runs[0] and now[0] != reads):
                different.append((history[index]["event"], name, said, "stands" if stands else "waits", now))
    assert not different, (len(different), different[:12])


@pytest.mark.parametrize("story, index, setting", CASES[:8])
def test_every_value_in_every_entry_reads_the_same_everywhere(plant, story, index, setting):  # noqa: F811
    every_value(plant, story, index, setting)


# ---------------------------------------------------------------- the assignment

FIRST = ("key", "config", "bundle", "group", "scope", "visual", "seed", "draw", "stream", "excluded", "wouldPass", "suspended",
         "percent")   # what the first version wrote (2026-12-03) and every one since
SINCE = ("linkedBundles", "assignedAt", "receivedAt", "auditDeadline")   # counted, and written by later versions
DRAWN = "how the photo was drawn: read again only for the next photo of its unit, which asks for a whole draw (``_linkable``)"
NUMBERS = {"0": "a time as a number", "-1": "a time as a number", "1.0": "a time as a number", "2^80": "a time as a number"}
SAMPLE = {
    "group": {"null": "a photo without a unit of its own", **dict.fromkeys(("nothing", "a blank", "'1'", "a text"), "the unit as the operator named it")},
    "bundle": {"'1'": "a name", "a text": "a name"},
    "linkedBundles": {ABSENT: "a version before 2026-12-04 wrote none", "[]": "a unit linked to no other"},
    "assignedAt": {ABSENT: "a version before 2026-12-04 wrote none", **NUMBERS},
    "receivedAt": {ABSENT: "a version before 2026-12-09 wrote none", **NUMBERS},
    "auditDeadline": {ABSENT: "a version before 2026-12-04 wrote none", "null": "a photo that is no audit sample", **NUMBERS},
    **{name: dict.fromkeys(VALUES, DRAWN) for name in ("scope", "visual", "seed", "draw", "suspended", "percent")},
}


def every_sample(plant, setting):
    percent(plant.manager, plant.base, 100)
    run = inspected(plant, ("first", "OK"), ("second", "OK"))
    percent(plant.manager, plant.base, setting)
    record = stored(plant.project, key(run))
    assert set(FIRST) <= record["fieldAssignment"].keys()
    known, different = pages(plant, run, run, record), []
    for name in (*FIRST, *SINCE):
        for said, value in VALUES.items():
            row = deepcopy(record)
            put(row["fieldAssignment"], name, value)
            write(plant.project, run, row)
            stands = said in SAMPLE.get(name, ()) or same(row, record)
            now = seen(plant, run)
            with book(plant.project) as db:
                counted = len(list(field_evidence.assignments(db, record["fieldAssignment"]["key"])))
            if now[3:] != known[0 if stands else 1] or now[0] != stands or counted != stands:
                different.append((name, said, "stands" if stands else "waits", counted, now))
    assert not different, (len(different), different[:12])


# ---------------------------------------------------------------- the number of an entry is its place

def numbered(project, run, *, only=False):
    """Every entry of every history that the project keeps now, in the ledger and in each inspection, has the number of its
    place, and the one reader takes it. Returns the kinds of entry of ``run`` (with their acts). ``only``: the fixture writes other records by hand."""
    import sqlite3

    from backend.api.v2 import inspection

    with book(project) as db:
        records = [json.loads(body) for name, body in db.execute("select id,body from mes.decisions") if not only or name == run]
    for record in records:
        history = record["overrideHistory"]
        assert [entry.get("revision") for entry in history] == list(range(1, len(history) + 1)), (record["decisionId"], history)
        assert all(type(entry["revision"]) is int for entry in history)
        assert record["source"] == "api" or history_entries.whole(record, words=True), history
    for path in inspection.home(project).glob("[!.]*/run.sqlite"):
        with sqlite3.connect(path) as db:
            if db.execute("select 1 from sqlite_master where name='decisions'").fetchone():
                for pid, last, count in db.execute("select pid,max(revision),count(*) from decisions group by pid"):
                    assert last == count, (path.parent.name, pid)
    return [(entry.get("event"), (entry.get("act") or {}).get("kind")) for entry in stored(project, run)["overrideHistory"]]


def test_no_path_that_writes_a_history_leaves_a_gap_in_its_numbers(plant):  # noqa: F811
    """The product cannot write a number above the length of the history: that is why the reader takes none."""
    from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart, receipt
    from backend.tests.test_record_recovery_2026_12_23 import damage
    from backend.tests.test_verdict_enumeration import _copy, _put_back
    from backend.tests.test_verdict_settlement_2026_12_20 import settle

    api, project = plant.manager, plant.project
    percent(api, plant.base, 0)
    # A decision, an undo, a pass over somebody's reject, a settlement, and an undo of what somebody else decided.
    run = inspected(plant, ("first", "OK"))
    assert numbered(project, key(run)) == [("decision", "decide")]
    undone(plant.first, run)
    says(plant.second, run, "NG").raise_for_status()
    says(plant.first, run, "OK", override=True).raise_for_status()
    settle(api, run, api.get(run).json(), "OK", photo(api, run)["decisionRevision"]).raise_for_status()
    undone(plant.second, run)
    assert numbered(project, key(run)) == [("decision", "decide"), ("undo", "undo"), ("decision", "decide"), ("disagreement", "disagree"),
                                           ("settlement", "settle"), ("disagreement", "disagree")]
    # A second person's other opinion.
    percent(api, plant.base, 100)
    other = inspected(plant, ("first", "OK"))
    item, = [row["id"] for row in plant.second.get(plant.base + "/review").json()["items"] if row["id"].startswith(f"second/inspection/{key(other)}/")]
    for step in (dict(action="claim"), dict(action="decide", verdict="NG", visibleMs=500, note="scratch")):
        plant.second.post(plant.base + "/review/actions", json=dict(step, item=item)).raise_for_status()
    assert numbered(project, key(other))[-1][1] == "disagree"
    # A repeat, taken back by the server, and decided again; and one that a person contradicts.
    percent(api, plant.base, 0)
    original = inspected(plant, ("first", "NG"))
    same_picture(plant)
    repeat, contradicted = inspected(plant), inspected(plant)
    says(plant.second, contradicted, "OK", override=True).raise_for_status()
    undone(plant.first, original)
    carried.flush(project, force=True)
    says(plant.first, repeat, "OK").raise_for_status()
    assert numbered(project, key(repeat)) == [("decision", "carried"), ("undo", "return"), ("decision", "decide")]
    assert numbered(project, key(contradicted))[0] == ("decision", "carried")
    # The record is written again from its inspection.
    kinds = numbered(project, key(run))
    damage(project, key(run))
    _restart(project)
    assert numbered(project, key(run)) == kinds
    # The inspection is older than the ledger, whose entries it gets back: as they were, odd ones among them, and after the
    # two histories went on apart.
    for change in (lambda entries: entries, lambda entries: [*entries[:-1], 7, dict(entries[-1], revision=2 ** 80)],
                   lambda entries: [*entries[:-1], dict(entries[-1], actor=" ", at="no time", event="?")]):
        old = inspected(plant, ("first", "OK"))
        backup = _copy(receipt(project, old))
        says(plant.first, old, "NG", override=True).raise_for_status()
        undone(plant.first, old)
        says(plant.first, old, "NG", override=True).raise_for_status()
        record = stored(project, key(old))
        write(project, old, dict(record, overrideHistory=change(record["overrideHistory"])))
        _put_back(backup, receipt(project, old))
        backup.close()
        _restart(project)
        # (The start leaves a ledger record with as many entries and the same word as it is. Where nobody can read it, it
        # waits until a person decides, and that writes it again.)
        if history_entries.legible(stored(project, key(old))):
            numbered(project, key(old))
        assert ledger(api, plant.base)[key(old)]["verdict"] != "합격"
        says(plant.first, old, "OK", override=True).raise_for_status()
        numbered(project, key(old))
    apart = inspected(plant, ("first", "OK"))
    before = stored(project, key(apart))
    backup = _copy(receipt(project, apart))
    says(plant.first, apart, "NG", override=True).raise_for_status()
    ahead = stored(project, key(apart))
    _put_back(backup, receipt(project, apart))
    backup.close()
    write(project, apart, before)
    _restart(project)
    numbered(project, key(apart))
    says(plant.second, apart, "OK", override=True).raise_for_status()
    write(project, apart, ahead)
    _restart(project, upgrade=True)
    numbered(project, key(apart))
    assert ledger(api, plant.base)[key(apart)]["verdict"] != "합격"
    # A history that was cut short in the ledger.
    record = stored(project, key(run))
    write(project, run, dict(record, overrideHistory=record["overrideHistory"][:2]))
    _restart(project, upgrade=True)
    assert numbered(project, key(run)) == kinds


def test_no_path_of_a_line_record_leaves_a_gap_in_its_numbers(reviewers, line):  # noqa: F811
    from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart

    api, other, base, project = reviewers
    url, _ = line
    percent(api, base, 0)
    settlement = url.rsplit("/", 1)[0] + "/settlement"
    for index, (who, address, said) in enumerate((
            (api, url, dict(verdict="OK")), (api, url, dict(verdict=None)), (other, url, dict(verdict="NG")),
            (api, url, dict(verdict="OK", partChecked=True, note="checked")), (api, settlement, dict(verdict="OK", reason="checked again")),
            (other, url, dict(verdict=None)))):
        who.put(address, json=dict(said, revision=index)).raise_for_status()
        numbered(project, "line-pass", only=True)
    _restart(project, upgrade=True, service=True)
    assert numbered(project, "line-pass", only=True) == [
        (None, "decide"), ("undo", "undo"), (None, "decide"), ("disagreement", "disagree"), ("settlement", "settle"), ("undo", "undo")]
