"""The one reader of an entry (``history_entries``) and of a sample assignment (``field_evidence.complete``), asked of every
key of every entry the product writes and of every key every version wrote into an assignment, with every odd value in
turn. Whoever shows, counts, filters or sends the verdict has to say what the one reader says of the record, and a value
that is taken on purpose stands here by name with its reason (``TAKEN``, ``SUPPORTS``, ``SAMPLE``). The good of a record that
waits is no evidence for the sample either. What the lists here have to hold is compared with what the paths that write
really wrote (``listed``)."""
import json
from copy import deepcopy

import pytest

from backend.api.v2 import carried, field_evidence, history_entries
from backend.tests.test_carried_decisions import ledger, photo
from backend.tests.test_crosscheck_join_recheck_2_2026_12_23 import take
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
          "{}": {}, "2^80": 2 ** 80, "a text": "no time", "false": False, "no offset": "2026-12-24T09:00:00"}
TEXTS = ("'1'", "a text", "no offset")   # each could be a name, or what a person wrote
ENTRY = ("pid", "revision", "event", "previous", "decision", "actor", "at", "act", "closureReason", "visibleMs", "stands", "reason",
         "partChecked", "note", "seen")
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
    "actor": {"null": NOT_KNOWN, **dict.fromkeys(TEXTS, NAMES)},
    "at": {"null": NOT_KNOWN},
    "act": {ABSENT: "a version before 2026-12-19 wrote none: the row is read as what it says"},
    "closureReason": {ABSENT: ABSENT_BEFORE},
    "visibleMs": {ABSENT: ABSENT_BEFORE, "0": "how long the photo was shown: only a report of hasty decisions reads it",
                  "2^80": "the same: any length of time from 0 on"},
    "seen": {ABSENT: ABSENT_BEFORE, "{}": "what a browser measured: no verdict rests on its keys"},
    "stands": {ABSENT: ABSENT_BEFORE},
    "reason": {ABSENT: ABSENT_BEFORE, "null": "an entry without a settlement has null there",
               **dict.fromkeys(TEXTS, "a person's own words")},
    "partChecked": {ABSENT: ABSENT_BEFORE, "true": "a pass that was given on the part itself"},
    "note": {ABSENT: ABSENT_BEFORE, **dict.fromkeys(("nothing", "a blank", *TEXTS), "a person's own words")},
    "act.target": {ABSENT: "an undo that names nothing takes nothing back, and a disagreement holds without it"},
    "act.verdict": {ABSENT: ABSENT_BEFORE},
    "act.via": {ABSENT: "a disagreement whose way is not known is read as one against the pass"},
    "act.opinion": {ABSENT: "a disagreement without words of its own says good of nothing"},
    "act.sorting": {ABSENT: ABSENT_BEFORE},
    "act.unverified": {ABSENT: ABSENT_BEFORE, "true": "a decision of an earlier version, whose good is none of the two behind a settled pass"},
    "act.repeatEnded": {ABSENT: ABSENT_BEFORE, "true": "the author of a repeated reject had taken it back"},
    "act.sampleUnreadable": {ABSENT: ABSENT_BEFORE, "true": "the person knew that the assignment says nothing"},
    "act.reason": {ABSENT: ABSENT_BEFORE, **dict.fromkeys(TEXTS, "a word nobody asks for outside a return")},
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
        found.update(dict.fromkeys(TEXTS, "a photo that is closed is a reject"))
    if name == "act.verdict" and act["kind"] in ("decide", "disagree", "settle") or name == "act.reason" and act["kind"] == "return":
        found.pop(ABSENT)
    if (entry["event"], act.get("kind")) == UNDO_OF_ANOTHER:
        # The one form of an undo that is a disagreement: it is known by its way and by what it says was decided.
        found.pop({"previous": "null", "act.via": ABSENT}.get(name), None)
    return set(found)


# The record can be read, and the pass waits all the same, since somebody is missing behind it. ``{(place, key, value)}``
# These wait with the check on and off. The second person's kept answer names the first person of the decision it agrees with,
# and the entry names somebody else now: nobody can say which decision that answer is about (R239, since 2026-12-25).
ANOTHER = {
    ("rests", "actor", "'1'"): "a name that is a number is an account too, and the answer agrees with another one",
    ("rests", "actor", "a text"): "a name that no account of the project has, and the answer agrees with one that it has",
    ("rests", "actor", "no offset"): "a time where the name was: read as a name, and it is not the one the answer agrees with",
}
SUPPORTS = {   # with the check on (``ANOTHER``: always)
    "changed": {*ANOTHER}, "returned": {*ANOTHER}, "undone by another": {*ANOTHER},
    "settled": {("supports", "actor", "null"), ("supports", "at", "null"), ("supports", "act", ABSENT), ("supports", "act.opinion", ABSENT),
                ("rests", "act.unverified", "true")},   # two people stand behind a settled pass
    # Whatever the check says: only the author of the reject takes it back.
    "another record": {*ANOTHER, ("rests", "act", ABSENT), ("rests", "act.unverified", "true")},   # a first row can be a repeat (its author never said it)
}
# The pass stands with the check off, and its good is no evidence for the model: the reject of the first person still counts as
# a miss (``opinions.defect_opinion_stands``), since its author did not take it back in their own name, and it is not two
# people with a name who said good in so many words after it.
STILL_A_MISS = {
    "settled": SUPPORTS["settled"] - {("supports", "at", "null")},   # who said it is known, only not when
    "undone by another": ANOTHER,
}


def put(entry, name, value):
    inside, _, name = name.rpartition(".")
    where = entry[inside] if inside else entry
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


def older(plant, run, change):
    """The inspection goes back to how it was before ``change``, which the ledger knows of, and the server starts."""
    from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart, receipt
    from backend.tests.test_verdict_enumeration import _copy, _put_back

    backup = _copy(receipt(plant.project, run))
    change()
    _put_back(backup, receipt(plant.project, run))
    backup.close()
    _restart(plant.project)


def recovered(plant):
    """A start knows from its index that somebody rejected the photo, and neither the inspection nor the ledger says who. A
    pass over that reject is another opinion, and the manager settles it."""
    from backend.tests.test_record_recovery_2026_12_23 import damage

    percent(plant.manager, plant.base, 0)
    run = inspected(plant, ("first", "OK"))

    def rejected():
        says(plant.second, run, "NG", override=True).raise_for_status()
        damage(plant.project, key(run))

    older(plant, run, rejected)
    assert ledger(plant.manager, plant.base)[key(run)]["verdict"] == "불합격"
    says(plant.first, run, "OK", override=True).raise_for_status()
    settles(plant, run)
    return [run], ["other", "other", "supports", "rests"]


def behind(plant):
    """A start knows from its index that the inspection does not hold the last word, a good, and takes the photo back."""
    from backend.tests.test_record_recovery_2026_12_23 import damage

    percent(plant.manager, plant.base, 0)
    run = inspected(plant, ("first", "OK"))

    def said_again():
        undone(plant.first, run)
        says(plant.first, run, "OK").raise_for_status()
        damage(plant.project, key(run))

    older(plant, run, said_again)
    agreed_again(plant, run)
    return [run], ["other", "other", "rests"]


def beyond(plant):
    """An inspection that is older than the ledger gets the ledger's entries, one nobody can read among them. No two people
    end that one, also behind the undo that the start writes (R267): they disagree with it, and the manager settles it."""
    percent(plant.manager, plant.base, 0)
    run = inspected(plant, ("first", "OK"))

    def went_on():
        says(plant.first, run, "NG", override=True).raise_for_status()
        undone(plant.first, run)
        record = stored(plant.project, key(run))
        write(plant.project, run, dict(record, overrideHistory=[*record["overrideHistory"], 7]))

    older(plant, run, went_on)
    agreed_again(plant, run)
    assert photo(plant.manager, run)["verdict"] == "REVIEW"
    settles(plant, run)
    return [run], ["other", "other", "other", "other", "supports", "supports", "rests"]


def contradicted(plant):
    """The second person says otherwise in the second check, the first one stays with the pass, and the manager settles it."""
    percent(plant.manager, plant.base, 100)
    run = inspected(plant, ("first", "OK"))
    second_says(plant, run, "NG")
    says(plant.first, run, "OK").raise_for_status()
    settles(plant, run)
    return [run], ["other", "other", "supports", "rests"]


def undone_by_another(plant):
    """Somebody pressed undo on the reject of another person in a version that called the entry ``undo``
    (``history_entries._undo_of_another``), whose ledger rows had no ``act``; the author of the reject changes their mind.
    The ledger row is then what this version derives from that inspection."""
    import sqlite3

    from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart, receipt

    percent(plant.manager, plant.base, 0)
    run = inspected(plant, ("first", "NG"))
    undone(plant.second, run)
    with sqlite3.connect(receipt(plant.project, run)) as db:
        assert db.execute("update decisions set event='undo' where event='disagreement'").rowcount == 1
    db.close()
    record = stored(plant.project, key(run))
    record["overrideHistory"][1]["event"] = "undo"
    for entry in record["overrideHistory"]:
        del entry["act"]
    write(plant.project, run, record)
    _restart(plant.project, upgrade=True)
    agreed_again(plant, run)
    return [run], ["other", "other", "rests"]


def second_says(plant, run, verdict):
    """The photo is an ordinary re-check for an inspector, and what they decide on it is stored as the second opinion."""
    says(plant.second, run, verdict).raise_for_status()


def settles(plant, run):
    from backend.tests.test_verdict_settlement_2026_12_20 import settle

    row, summary = photo(plant.manager, run), plant.manager.get(run).json()
    settle(plant.manager, run, summary, "OK", row["decisionRevision"]).raise_for_status()


UNDO_OF_ANOTHER = ("undo", "disagree")
STORIES = {   # what happens, and the entries it leaves: (event, kind)
    "settled": (settled, [("decision", "decide"), ("disagreement", "disagree"), ("settlement", "settle")]),
    "changed": (changed, [("decision", "decide"), ("decision", "decide"), ("undo", "undo"), ("decision", "decide")]),
    "returned": (returned, [("decision", "carried"), ("undo", "return"), ("decision", "decide")]),
    "another record": (another_record, [("decision", "decide")]),
    "recovered": (recovered, [("decision", "decide"), ("decision", "decide"), ("disagreement", "disagree"), ("settlement", "settle")]),
    "behind": (behind, [("decision", "decide"), ("undo", "return"), ("decision", "decide")]),
    "beyond": (beyond, [("decision", "decide"), ("decision", "decide"), ("undo", "undo"), ("undo", "legacy"),
                        ("disagreement", "disagree"), ("disagreement", "disagree"), ("settlement", "settle")]),
    "contradicted": (contradicted, [("decision", "decide"), ("decision", "disagree"), ("disagreement", "disagree"), ("settlement", "settle")]),
    "undone by another": (undone_by_another, [("decision", "decide"), UNDO_OF_ANOTHER, ("decision", "decide")]),
}


def seen(plant, run):
    odd = views(plant, run)
    assert odd[0] == odd[1] and odd[2], odd   # Python and SQL read the record alike
    return odd


# What the pages say, by hand: the photo in the ledger and in its inspection, the passes of its inspection, of the day and of
# the trends, what the inspection finds as (pass, re-check), and what the search of the whole project finds as the same.
ALONE = (("합격", "OK", 1, 1, 1, [1, 0], [1, 0]), ("재검", "REVIEW", 0, 0, 0, [0, 1], [0, 1]))
PAGES = dict.fromkeys(STORIES, ALONE) | {
    # The photo whose reject was repeated is a re-check beside it: its author took the reject back.
    "returned": (("합격", "OK", 1, 1, 1, [1, 0], [1, 1]), ("재검", "REVIEW", 0, 0, 0, [0, 1], [0, 2])),
    # Two inspections pass. When nobody can read the second one, the pass of the third, which rested on it, waits as well.
    "another record": (("합격", "OK", 1, 2, 2, [1, 0], [2, 0]), ("재검", "REVIEW", 0, 0, 0, [0, 1], [0, 2])),
}


def pages(plant, run, change, record, expected):
    """The pages of the pass, and those of a pass that is held: ``change`` is the record as it is, and then with an entry
    nobody can read. Both are what ``PAGES`` says, for the inspection and for the project."""
    write(plant.project, change, record)
    passes = seen(plant, run)
    row = deepcopy(record)
    row["overrideHistory"].append(7)
    write(plant.project, change, row)
    held = seen(plant, run)
    assert (passes[3:], held[3:]) == expected, (passes, held)
    return expected


def confirmed(plant, run):
    """Does the good of this record count for its sample (``field_evidence.summarize``), as after a start?"""
    from backend.api.v2 import field_reviews, store

    with book(plant.project) as db:
        field_reviews.sync(db, store.metadata(plant.project)[0], verify=True)
        record = json.loads(db.execute("select body from mes.decisions where id=?", (key(run),)).fetchone()[0])
        rows = [row for row in field_evidence.assignments(db, sample_of(record)) if row["decisionId"] == key(run)]
        return field_evidence.summarize(rows)["confirmedGood"]


def sample_of(record):
    found = record.get("fieldAssignment")
    return found.get("key") if isinstance(found, dict) and isinstance(found.get("key"), str) else ""


def counts_as_evidence(plant):
    """Nothing of what these tests inspect was used for training: a good can be counted."""
    plant.monkeypatch.setattr(field_evidence, "excluded_inputs", lambda *args: (set(), set(), True))


# Which entries are changed: each of the first four stories, and of the others those that no other story has.
CHANGED = dict(settled=(0, 1, 2), changed=(0, 1, 2, 3), returned=(0, 1, 2)) | {
    "another record": (0,), "recovered": (1,), "behind": (1,), "beyond": (3,), "contradicted": (1,), "undone by another": (0, 1, 2)}
CASES = [(story, index, setting) for story, entries in CHANGED.items() for index in entries for setting in (100, 0)]


def every_value(plant, story, index, setting):
    """One entry of one history: every key with every value (``CASES``, which four files share out among them)."""
    counts_as_evidence(plant)
    tell, kinds = STORIES[story]
    runs, places = tell(plant)
    change = runs[-1]   # the record that is damaged; the pages are those of ``runs[0]``
    record = stored(plant.project, key(change))
    history, place = record["overrideHistory"], places[index]
    assert [(entry["event"], entry["act"]["kind"]) for entry in history] == kinds and len(kinds) == len(places), history
    percent(plant.manager, plant.base, setting)
    (passes, held), different = pages(plant, runs[0], change, record, PAGES[story]), []
    write(plant.project, change, record)
    assert confirmed(plant, change) == 1
    for name in KEYS:
        for said, value in VALUES.items():
            row = deepcopy(record)
            put(row["overrideHistory"][index], name, value)
            reads = said in taken(history[index], place, name) or same(row, record)
            write(plant.project, change, row)
            asked = setting or story == "another record" or (place, name, said) in ANOTHER
            stands = reads and not ((place, name, said) in SUPPORTS.get(story, ()) and asked)
            now = seen(plant, runs[0])
            # The second person of the changed record agreed with somebody else, so that one waits too.
            own = stands if change is runs[0] else reads and (place, name, said) not in ANOTHER
            counts = own and (place, name, said) not in STILL_A_MISS.get(story, ())
            expected = passes if stands else held
            if (now[3:] != expected or history_entries.legible(row) != reads or change is runs[0] and now[0] != reads
                    or confirmed(plant, change) != counts):
                different.append((history[index]["event"], name, said, "stands" if stands else "waits", now, confirmed(plant, change)))
    assert not different, "\n".join(map(str, (len(different), *different[:60])))


@pytest.mark.parametrize("story, index, setting", CASES[:8])
def test_every_value_in_every_entry_reads_the_same_everywhere(plant, story, index, setting):  # noqa: F811
    every_value(plant, story, index, setting)


# ---------------------------------------------------------------- the assignment

FIRST = ("key", "config", "bundle", "group", "scope", "visual", "seed", "draw", "stream", "excluded", "wouldPass", "suspended",
         "percent")   # what the first version wrote (2026-12-03) and every one since
SINCE = ("linkedBundles", "assignedAt", "receivedAt", "auditDeadline", "approximate", "automaticPass", "filesUnproven", "newBundle", "passAuthority",
         "passWithheld", "photoScore", "reason", "reentryEvidence", "rejected", "sampled", "withdrawn",
         "bundleGroup", "linkedBundleCount")   # written by later versions
SETTINGS = ("config.dense", "config.driftHeld", "config.goodOnly",   # what the count reads of the settings
            "config.watchHeld")   # why the drift watch did not vouch for the input: written with the settings, by hand here
# The rest of the settings, which no case here changes: ``complete`` asks only whether the settings are there.
UNTESTED = {f"config.{name}": why for why, names in {
    "names the rule, as ``key`` beside it does, which is tested": ("key", "version", "cutoff", "ruleRevision"),
    "the stored evaluation, which the gate of the rule reads from its own policy": (
        "validationDefects", "validationMisses", "baseReason", "storedPassFacts", "storedPassHeld", "inputsKnown"),
    "a setting of the project, read again from the project for every question (``field_evidence.current_controls``)": (
        "reentryAt", "designationMismatch", "pendingHours", "target", "mode", "percent"),
}.items() for name in names}
DRAWN = "how the photo was drawn: read again only for the next photo of its unit, which asks for a whole draw (``_linkable``)"
NUMBERS = dict.fromkeys(("0", "-1", "1.0", "2^80"), "a number")
LATER = "an earlier version did not write it"
EITHER = {ABSENT: LATER, "true": "one of the two", "false": "one of the two"}
SAMPLE = {
    "group": {"null": "a photo without a unit of its own", **dict.fromkeys(("nothing", "a blank", *TEXTS), "the unit as the operator named it")},
    "bundle": dict.fromkeys(TEXTS, "a name"),
    "excluded": {"true": "a photo the model was trained on", "false": "none"},
    "wouldPass": {"true": "the model says good", "false": "it does not"},
    "linkedBundles": {ABSENT: LATER, "[]": "a unit linked to no other"},
    "bundleGroup": {ABSENT: LATER, "null": "the bundle stands for its group itself", **dict.fromkeys(TEXTS, "a name")},
    "linkedBundleCount": {ABSENT: LATER, **NUMBERS},
    "assignedAt": {ABSENT: LATER, **NUMBERS},
    "receivedAt": {ABSENT: LATER, **NUMBERS},
    "auditDeadline": {ABSENT: LATER, "null": "a photo that is no audit sample", **NUMBERS},
    "photoScore": {ABSENT: LATER, "null": "a photo without a score, or one whose input was taken back", **NUMBERS},
    **{name: EITHER for name in ("approximate", "automaticPass", "filesUnproven", "newBundle", "passWithheld", "rejected", "sampled", "withdrawn",
                                 *SETTINGS[:3])},
    **{name: {ABSENT: LATER, "null": "nothing to say", **dict.fromkeys(TEXTS, "a word that is shown")} for name in ("reason", "passAuthority", SETTINGS[3])},
    "reentryEvidence": {ABSENT: LATER, "null": "no model came back", "{}": "it is shown, and asked for only at the draw"},
    **{name: dict.fromkeys(VALUES, DRAWN) for name in ("scope", "visual", "seed", "draw", "suspended", "percent")},
}


def is_evidence(assignment):
    """Does a good with this assignment count? Not of a photo the model knew, not while the drift watch held the model,
    not of a dense model without its score, and not of files that nothing proves to be the ones that judged."""
    settings = assignment["config"]
    return not (assignment["excluded"] or settings.get("driftHeld") or assignment.get("filesUnproven") or settings.get("dense") and assignment.get("photoScore") is None)


def every_sample(plant, setting):
    counts_as_evidence(plant)
    percent(plant.manager, plant.base, 100)
    run = inspected(plant, ("first", "OK"), ("second", "OK"))
    percent(plant.manager, plant.base, setting)
    record = stored(plant.project, key(run))
    assert set(FIRST) <= record["fieldAssignment"].keys()
    (passes, held), different = pages(plant, run, run, record, ALONE), []
    for name in (*FIRST, *SINCE, *SETTINGS):
        for said, value in VALUES.items():
            row = deepcopy(record)
            put(row["fieldAssignment"], name, value)
            write(plant.project, run, row)
            stands = said in SAMPLE.get(name, ()) or same(row, record)
            now, counted = seen(plant, run), confirmed(plant, run)
            if now[3:] != (passes if stands else held) or now[0] != stands or counted != (stands and is_evidence(row["fieldAssignment"])):
                different.append((name, said, "stands" if stands else "waits", counted, now))
    assert not different, "\n".join(map(str, (len(different), *different[:60])))


# ---------------------------------------------------------------- the lists hold what is written

def keys_of(record):
    """Every key and every kind in the history and in the assignment of this record, as the lists of these tests name them."""
    side = "line" if record["source"] == "api" else "photo"
    found = {("sample", name) for name in sample_keys(record.get("fieldAssignment") or {})}
    for entry in record["overrideHistory"]:
        act = entry.get("act") or {}
        found |= {(side, name) for name in entry} | {(side, "act." + name) for name in act}
        found.add((side, (entry.get("event"), act.get("kind"))))
    return found


def sample_keys(assignment):
    """The keys of an assignment and of the settings in it (J6-7)."""
    return {*assignment, *(f"config.{name}" for name in assignment.get("config") or ())}


def listed(written, side):
    """Fails for a key or a kind that the program wrote and that the generated cases do not have, so that nobody adds one
    without them."""
    from backend.tests import test_history_entries_line_2026_12_24 as lines

    photos = {name for story, places in CHANGED.items() for name in (STORIES[story][1][index] for index in places)}
    known = dict(photo={*KEYS, *photos}, line={*lines.KEYS, *(kind for _, _, kinds in lines.STORIES.values() for kind in kinds)},
                 sample={*FIRST, *SINCE, *SETTINGS})
    unknown = {(one, name) for one, name in written if name not in known[one] and name not in UNTESTED}
    assert not unknown, sorted(map(str, unknown))
    return {str(name) for name in known[side]} - {str(name) for one, name in written if one == side}


# ---------------------------------------------------------------- the number of an entry is its place

def numbered(project, run, *, only=False, written=None):
    """Every entry of every history that the project keeps now, in the ledger and in each inspection, has the number of its
    place, and the one reader takes it. Returns the kinds of entry of ``run`` (with their acts). ``only``: the fixture writes
    other records by hand. ``written`` gets what the records hold (``keys_of``)."""
    import sqlite3

    from backend.api.v2 import inspection

    with book(project) as db:
        records = [json.loads(body) for name, body in db.execute("select id,body from mes.decisions") if not only or name == run]
    for record in records:
        history = record["overrideHistory"]
        assert [entry.get("revision") for entry in history] == list(range(1, len(history) + 1)), (record["decisionId"], history)
        assert all(type(entry["revision"]) is int for entry in history)
        assert (all(history_entries.of_line(entry, place) for place, entry in enumerate(history, 1)) if record["source"] == "api"
                else history_entries.whole(record, words=True)), history
        if written is not None:
            written |= keys_of(record)
    for path in inspection.home(project).glob("[!.]*/run.sqlite"):
        with sqlite3.connect(path) as db:
            if db.execute("select 1 from sqlite_master where name='decisions'").fetchone():
                for pid, last, count in db.execute("select pid,max(revision),count(*) from decisions group by pid"):
                    assert last == count, (path.parent.name, pid)
    return [(entry.get("event"), (entry.get("act") or {}).get("kind")) for entry in stored(project, run)["overrideHistory"]]


def test_no_path_that_writes_a_history_leaves_a_gap_in_its_numbers(plant):  # noqa: F811
    """The product cannot write a number above the length of the history: that is why the reader takes none. And every key and
    kind that these paths write is in the lists of the generated cases."""
    from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart, receipt
    from backend.tests.test_record_recovery_2026_12_23 import damage
    from backend.tests.test_verdict_enumeration import _copy, _put_back
    from backend.tests.test_verdict_settlement_2026_12_20 import settle

    api, project, written = plant.manager, plant.project, set()
    percent(api, plant.base, 0)
    # A decision, an undo, a pass over somebody's reject, a settlement, and an undo of what somebody else decided.
    run = inspected(plant, ("first", "OK"))
    assert numbered(project, key(run), written=written) == [("decision", "decide")]
    undone(plant.first, run)
    record = photo(plant.second, run)   # (``says`` keeps ``seen`` to itself)
    plant.second.post(run + "/photos/1/decision", json=dict(
        decision="NG", revision=record["decisionRevision"], visibleMs=700, seen=dict(scale=.5),
        policyRevision=plant.second.get(run).json()["policyRevision"])).raise_for_status()
    says(plant.first, run, "OK", override=True).raise_for_status()
    settle(api, run, api.get(run).json(), "OK", photo(api, run)["decisionRevision"]).raise_for_status()
    undone(plant.second, run)
    assert numbered(project, key(run), written=written) == [("decision", "decide"), ("undo", "undo"), ("decision", "decide"), ("disagreement", "disagree"),
                                           ("settlement", "settle"), ("disagreement", "disagree")]
    # A second person's other opinion.
    percent(api, plant.base, 100)
    other = inspected(plant, ("first", "OK"))
    second_says(plant, other, "NG")
    assert numbered(project, key(other), written=written)[-1][1] == "disagree"
    # A repeat, taken back by the server, and decided again; and one that a person contradicts.
    percent(api, plant.base, 0)
    original = inspected(plant, ("first", "NG"))
    same_picture(plant)
    repeat, contradicted = inspected(plant), inspected(plant)
    says(plant.second, contradicted, "OK", override=True).raise_for_status()
    undone(plant.first, original)
    carried.flush(project, force=True)
    says(plant.first, repeat, "OK").raise_for_status()
    assert numbered(project, key(repeat), written=written) == [("decision", "carried"), ("undo", "return"), ("decision", "decide")]
    assert numbered(project, key(contradicted), written=written)[0] == ("decision", "carried")
    # The record is written again from its inspection.
    kinds = numbered(project, key(run), written=written)
    damage(project, key(run))
    _restart(project)
    assert numbered(project, key(run), written=written) == kinds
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
            numbered(project, key(old), written=written)
        assert ledger(api, plant.base)[key(old)]["verdict"] != "합격"
        says(plant.first, old, "OK", override=True).raise_for_status()
        numbered(project, key(old), written=written)
    apart = inspected(plant, ("first", "OK"))
    before = stored(project, key(apart))
    backup = _copy(receipt(project, apart))
    says(plant.first, apart, "NG", override=True).raise_for_status()
    ahead = stored(project, key(apart))
    _put_back(backup, receipt(project, apart))
    backup.close()
    write(project, apart, before)
    _restart(project)
    numbered(project, key(apart), written=written)
    says(plant.second, apart, "OK", override=True).raise_for_status()
    write(project, apart, ahead)
    _restart(project, upgrade=True)
    numbered(project, key(apart), written=written)
    assert ledger(api, plant.base)[key(apart)]["verdict"] != "합격"
    # A history that was cut short in the ledger.
    record = stored(project, key(run))
    write(project, run, dict(record, overrideHistory=record["overrideHistory"][:2]))
    _restart(project, upgrade=True)
    assert numbered(project, key(run), written=written) == kinds
    # What only a start writes, and a pass that is given on a photo whose assignment says nothing.
    for tell in (recovered, behind, beyond, undone_by_another):
        numbered(project, key(tell(plant)[0][0]), written=written)
    # The other person steps aside, and the reject stands again.
    percent(api, plant.base, 0)
    aside = inspected(plant, ("first", "NG"), ("second", "OK"))
    undone(plant.second, aside)
    numbered(project, key(aside), written=written)
    left = listed(written, "photo")
    assert left == NOT_WALKED.keys(), left


# In the lists, and not written by the paths above: each has a test of its own, or only an earlier version wrote it.
NOT_WALKED = {
    "act.sorting": "an inspection that sorts into categories, whose photos are neither good nor defect",
    "act.sampleUnreadable": "test_unmatched_records, test_a_pass_whose_assignment_cannot_be_read_ends_with_a_new_decision",
    "closureReason": "test_inspection_runs, a photo that could not be processed and is closed as a reject",
    **dict.fromkeys(("partChecked", "note"), "no request can write it any more: test_shown_photo, "
                    "test_a_statement_stored_before_is_still_shown_as_that")}


def test_the_list_of_the_assignment_holds_what_is_written(plant, tmp_path):  # noqa: F811
    """A photo that passes, one that is a reject while the pass is held and one whose model files changed meanwhile, by the
    function that draws them, an input that is taken back, a pass that a line was not given, and photos that all look alike:
    the later ones name their group, and how many bundles they matched when those are more than a record names."""
    from backend.api.v2 import decision_records, line_answers
    from backend.tests import test_field_evidence as alike

    counts_as_evidence(plant)
    record = stored(plant.project, key(inspected(plant, ("first", "OK"))))
    written = keys_of(record)
    config = record["fieldAssignment"]["config"]
    with book(plant.project) as db:
        for index, (rejected, unproven) in enumerate(((False, True), (False, False), (True, False))):
            found = field_evidence.assign(db, config, f"{index}" * 64, None, "run", None, False, not rejected, photo_score=.9,
                                          rejected=rejected, unproven=unproven)
            assert field_evidence.complete(found), found
            written |= {("sample", name) for name in sample_keys(found)}
    taken_back = decision_records._withdrawn_assignment(record, dict(inputIssue="unreadable"))
    assert field_evidence.complete(taken_back), taken_back
    written |= {("sample", name) for name in sample_keys(taken_back)}
    withheld = line_answers.not_passed(dict(modelVerdict="OK", verdict="합격", fieldAssignment=dict(found, automaticPass=True)), "timeout")
    assert field_evidence.complete(withheld["fieldAssignment"]), withheld
    written |= {("sample", name) for name in sample_keys(withheld["fieldAssignment"])}
    with decision_records.connection(tmp_path) as db:
        same = alike.config()
        for number in range(31):   # five photos fill a bundle: the last one matches six
            found = alike.inspect(db, same, f"p{number:02}", visual="0000")["fieldAssignment"]
            assert field_evidence.complete(found), found
            written |= {("sample", name) for name in sample_keys(found)}
    assert found["linkedBundleCount"] == 6 and len(found["linkedBundles"]) == 4 and found["bundleGroup"] != found["bundle"]
    assert listed(written, "sample") == set()


def test_a_return_of_the_afternoon_that_did_not_keep_its_reason(plant):  # noqa: F811
    """Between ed5946357 and c227d0cf3 (2026-12-22) the ledger kept a return without its reason. Nobody can tell from such a
    row whether the repeated reject had ended, so the photo waits, also after a start (which leaves a row with as many entries
    and the same word as it is). The next decision writes the row again from the inspection, which always had the reason."""
    from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart

    (run,), _ = returned(plant)
    record = stored(plant.project, key(run))
    assert record["overrideHistory"][1]["act"].pop("reason")
    write(plant.project, run, record)
    for again in (False, True):
        assert ledger(plant.manager, plant.base)[key(run)]["verdict"] == "재검"
        _restart(plant.project, upgrade=again)
    assert ledger(plant.manager, plant.base)[key(run)]["verdict"] == "재검"
    undone(plant.first, run)
    agreed_again(plant, run)
    assert stored(plant.project, key(run))["overrideHistory"][1]["act"]["reason"]
    assert ledger(plant.manager, plant.base)[key(run)]["verdict"] == "합격"


@pytest.mark.usefixtures("opened_release")
def test_no_path_of_a_line_record_leaves_a_gap_in_its_numbers(plant, line):  # noqa: F811
    """The same for the record of a line, its recovery among the paths."""
    from backend.tests import test_history_entries_line_2026_12_24 as lines

    project, written = plant.project, set()
    original = stored(project, lines.LINE)
    for name, (setting, steps, kinds) in lines.STORIES.items():
        with book(project) as db:
            db.execute("update mes.decisions set body=? where id=?", (json.dumps(original), lines.LINE))
        lines.tell(plant, line[0], setting, steps, each=lambda: numbered(project, lines.LINE, only=True, written=written))
        assert numbered(project, lines.LINE, only=True, written=written) == kinds, name
    left = listed(written, "line")
    assert left == LINE_NOT_WALKED.keys(), left


LINE_NOT_WALKED = {
    "act.held": "only a version before 2026-12-19 wrote it with an undo (rule 6)",
    "act.sampleUnreadable": "test_unmatched_records, test_a_damaged_assignment_of_a_line_record_goes_with_a_persons_decision_only",
    "photoUnreadable": "test_crosscheck_followup, a kept photo that cannot be read any more"}
