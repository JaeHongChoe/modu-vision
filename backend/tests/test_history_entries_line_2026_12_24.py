"""The same for a record of a production line, whose history has a form of its own (``history_entries.of_line``): every key of
every entry with every odd value in turn. The list says what the answer to a request that is sent again rests on (``carried.derive_line``), and a pass
only where the one reader takes every entry and the people behind the pass are still there."""
import json
from copy import deepcopy

import pytest

from backend.api.v2 import carried
from backend.tests.test_carried_decisions import ledger
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import percent
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: F401
from backend.tests.test_history_entries_2026_12_24 import ABSENT, VALUES, put, same
from backend.tests.test_record_recovery_2026_12_23 import book, stored
from backend.tests.test_team_server import team  # noqa: F401

LINE = "line-pass"
ENTRY = ("revision", "event", "previous", "decision", "actor", "at", "act", "opinion", "secondCheck", "firstReviewer", "reason",
         "partChecked", "photoUnreadable", "note")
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
    "actor": {"'1'": NAMES, "a text": NAMES},
    "act": {ABSENT: "a version before 2026-12-19 wrote none: a decision is read as what it says"},
    "opinion": {ABSENT: FEW, "null": SHOWN},
    "secondCheck": {ABSENT: FEW},
    "firstReviewer": {ABSENT: FEW, "null": SHOWN, "'1'": SHOWN, "a text": SHOWN},
    "reason": {ABSENT: FEW, "null": SHOWN, "'1'": SHOWN, "a text": SHOWN},
    "partChecked": {ABSENT: FEW, "true": "a person checked the part"},
    "photoUnreadable": {ABSENT: FEW, "true": "a person knew that the photo could not be read"},
    "note": {ABSENT: FEW, **dict.fromkeys(("nothing", "a blank", "'1'", "a text"), "a person's own words")},
    "act.target": {ABSENT: "an undo that names nothing takes nothing back", "null": "the same"},
    "act.via": {ABSENT: FEW},
    "act.pending": {ABSENT: FEW, "true": "a decision that waits for a second person"},
    "act.confirms": {ABSENT: FEW, "true": "it gives way to a reject of the same picture"},
    "act.held": {ABSENT: FEW, "null": "nothing stood against it", "{}": "the same"},
    "act.sampleUnreadable": {ABSENT: FEW, "true": "the person knew that the assignment says nothing"},
}


def act_on(person, url, index, verdict):
    stated = dict(partChecked=True, note="checked") if verdict == "OK" else {}
    person.put(url, json=dict(verdict=verdict, revision=index, **stated)).raise_for_status()


STORIES = {   # who says what; the last one leaves a pass
    "said again": (0, (("first", "OK"), ("first", None), ("first", "OK"))),
    "agreed": (100, (("first", "OK"), ("first", None), ("first", "OK"), ("second", "OK"))),
    "taken back": (0, (("second", "NG"), ("second", None), ("first", "OK"))),
}
# The pass waits all the same: ``{(place in the story, key, value)}``.
NOT_TAKEN_BACK = {*((place, "actor", said) for place in (0, 1) for said in VALUES),   # only the author of a reject takes it back
                  (1, "act.target", ABSENT), (1, "act.target", "null")}               # and the undo has to name it
WAITS = {"said again": {(2, "act.pending", "true")}, "agreed": set(), "taken back": {(2, "act.pending", "true"), *NOT_TAKEN_BACK}}


def taken(entry, name, said):
    if name == "decision" and entry["act"]["kind"] in ("decide", "agree"):
        return False   # it says the same as its act
    return said in TAKEN.get(name, {})


@pytest.mark.parametrize("story", STORIES)
def test_every_value_in_every_entry_of_a_line_record(reviewers, line, story):  # noqa: F811
    api, other, base, project = reviewers
    url, _ = line
    asked, steps = STORIES[story]
    percent(api, base, asked)
    for index, (who, verdict) in enumerate(steps):
        act_on(dict(first=api, second=other)[who], url, index, verdict)
    record = stored(project, LINE)

    def seen(row):
        with book(project) as db:
            db.execute("update mes.decisions set body=? where id=?", (json.dumps(row, ensure_ascii=False), LINE))
            answered = carried.derive_line(db, deepcopy(row))[0]["verdict"]
        return ledger(api, base)[LINE]["verdict"], answered

    assert seen(record) == ("합격", "합격"), record
    # A line record has no inspection to be written again from, so a decision after an odd entry ends the wait. It is safe to:
    # the decision was written over the whole history of its day, and says itself when somebody's reject stood against it.
    last = max(index for index, entry in enumerate(record["overrideHistory"]) if entry["act"]["kind"] == "decide")
    different = []
    for place, entry in enumerate(record["overrideHistory"]):
        for name in KEYS:
            if name.startswith("act.") and not isinstance(entry.get("act"), dict):
                continue
            for said, value in VALUES.items():
                row = deepcopy(record)
                put(row["overrideHistory"][place], name, value)
                stands = same(row, record) or (place, name, said) not in WAITS[story] and (
                    taken(entry, name, said) or place < last)
                if (now := seen(row)) != (("합격",) * 2 if stands else ("재검",) * 2):
                    different.append((place, name, said, "stands" if stands else "waits", now))
    assert not different, (len(different), different)
    assert seen(record) == ("합격", "합격")
