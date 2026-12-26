"""One value of one entry of the ledger's history is wrong and still a valid one: the name of somebody else, a good where a
reject stood. Each entry can be read, and another one contradicts it (``history_entries.coherent``). Such a history explains
no reject away (``record_recovery._explains``), whatever the inspection file knows. No undamaged history contradicts itself."""
import itertools
import json
import shutil

import pytest

from backend.api.v2 import carried, decision_records, history_entries, inspection, opinions, record_recovery, verdicts
from backend.tests.test_copy_folders_follow_2026_12_23 import REVIEW
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_damaged_history_loses_no_reject_2026_12_26 import no_index
from backend.tests.test_earlier_records_2026_12_24 import FILES, corpus, is_line
from backend.tests.test_older_inspection_file_2026_12_25 import REJECT, older  # noqa: F401  (fixture)
from backend.tests.test_one_project_stops_no_start_2026_12_23 import plant  # noqa: F401  (fixture)
from backend.tests.test_reject_taken_back_stays_so_2026_12_26 import People
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

# Two people and a manager, who settles too (``s``); the server's return and the reject of nobody that a start writes.
WORDS = [who + word for who in "abm" for word in ("NG", "OK", "back")] + ["sOK", "sNG", "return", "nobody"]
REGIONS = ["aconfirm", "adismiss", "bconfirm"]


def at(second):
    return f"2026-12-26T00:00:{second:02d}+00:00"


class Photo:
    """One inspected photo, and what this version writes for each thing that is done on it (``inspection.decide``,
    ``record_recovery.catch_up``, ``decision_records.derive``)."""

    def __init__(self, model="OK", repeat=None):
        self.base = dict(kind="base", known=True, verdict=model, decision=repeat, reviewer=repeat and "c", reviewedAt=repeat and at(0),
                         source=dict(sourceRun="other", sourceSorting=False) if repeat else None, sorting=False, needsReview=False,
                         blockOnUndo=False, previousDecision=None, returnedFor=None)
        self.events, self.rows, self.answers = [], [], []
        if repeat:
            self.add("decision", "c", dict(kind="carried"), None, verdict=repeat)

    def actions(self):
        return opinions.with_regions(self.events, self.answers) if self.answers else self.events

    def out(self):
        return verdicts.photo(self.base, self.actions(), {})

    def add(self, event, actor, meta, before, **more):
        place = len(self.rows) + 1
        said = dict(rev=place, actor=actor, at=at(place + len(self.answers)))
        self.events = self.events + [dict(said, **meta, **more)]
        act = {key: meta[key] for key in (*decision_records.ACT_FIELDS, *(("reason",) if meta["kind"] == "return" else ())) if meta.get(key)}
        self.rows = self.rows + [dict(pid=2, revision=place, event=event, previous=before, decision=self.out()["decision"], actor=actor,
                                      at=said["at"], act=act, **({"reason": "seen"} if event == "settlement" else {}))]

    def step(self, said):
        """Whether it can be done at all."""
        before, standing, who, word = self.out(), verdicts.fold(self.actions()), said[0], said[1:]
        if word in ("confirm", "dismiss"):
            if word == (self.answers[-1]["decision"] if self.answers else "dismiss"):
                return False
            self.answers = self.answers + [dict(id=len(self.answers) + 1, evidenceHash="x", decision=word, actor=who,
                                                at=at(len(self.rows) + len(self.answers) + 1), after=len(self.rows))]
        elif said == "return":
            self.add("undo", "server", dict(kind="return", reason=record_recovery.BEHIND), before["decision"])
        elif said == "nobody":
            self.add("decision", None, dict(kind="decide", verdict="NG"), before["decision"])
        elif who == "s":
            if not verdicts.unsettled(standing):
                return False
            self.add("settlement", "m", dict(kind="settle", verdict=word, reason="seen"), before["decision"])
        elif word == "back":
            found = inspection.undo_target(standing, self.base, who, before["decision"])
            if found is None:
                return False
            disputes = found[0] == verdicts.DISAGREE
            self.add("disagreement" if disputes else "undo", who, dict(kind=found[0], target=found[1], **(
                dict(verdict=found[2], via="undo") if disputes else {})), before["decision"])
        else:
            kind, target, disputed = verdicts.decide_action(standing, who, word)
            if kind == verdicts.DECIDE and (before["decision"], before["reviewer"]) == (word, who):
                return False
            if kind == verdicts.DISAGREE:
                self.add("disagreement", who, dict(kind=kind, target=target, verdict=disputed, via="decide", opinion=word), before["decision"])
            else:
                self.add("decision", who, dict(kind=kind, verdict=word), before["decision"])
        return True

    def record(self):
        out, last = self.out(), {answer["evidenceHash"]: answer for answer in self.answers}
        word = "REVIEW" if out["needsReview"] else out["decision"] or self.base["verdict"]
        return dict(runId="run", rowId=2, name="n", source="run", modelVerdict=self.base["verdict"], humanVerdict=out["decision"],
                    verdict=verdicts.LABEL[word], overrideHistory=self.rows, regionHistory=self.answers or None,
                    reasons=["changed_evidence"] + ([out["returnedFor"]] if out["returnedFor"] else []) if out["needsReview"] else ["x"],
                    regionDecisions=[dict(evidenceHash="x", decision=answer["decision"], reviewer=answer["actor"], reviewedAt=answer["at"],
                                          sourceRun=None) for answer in last.values()])


def histories(words, most, **photo):
    for size in range(1, most + 1):
        for steps in itertools.product(words, repeat=size):
            one = Photo(**photo)
            if all(one.step(said) for said in steps):
                yield " ".join(steps), one


def together(record):
    return history_entries.coherent(record["overrideHistory"], regions=bool(record.get("regionHistory")))


@pytest.mark.parametrize("photo", (dict(model="OK"), dict(model="NG"), dict(model="REVIEW"), dict(repeat="NG"), dict(repeat="OK")), ids=str)
def test_no_history_of_this_version_contradicts_itself(photo):
    asked = explained = 0
    for name, one in histories(WORDS + REGIONS, 3, **photo):
        record = one.record()
        asked += 1
        assert opinions.whole(record) and together(record), (name, record["overrideHistory"])
        if record["verdict"] == REVIEW and not held(one):   # nobody's word stands: it says by itself why it waits
            for state in kept(one, record):
                explained += 1
                assert record_recovery._explains(record, one, indexed=state == "index"), (name, state, record)
    assert asked > 1000 and explained > 10, (asked, explained)


def shapes():
    """The histories of the photos of the earlier versions, one of each form."""
    seen = {}
    for name in FILES:
        for number, kept in enumerate(corpus(name)):
            record = kept["ledger"]
            if not is_line(kept) and record.get("overrideHistory"):
                form = json.dumps([[{key: value for key, value in entry.items() if key not in ("at", "pid", "visibleMs")}
                                    for entry in record["overrideHistory"]], bool(record.get("regionHistory"))], sort_keys=True)
                seen.setdefault(form, (f"{name} {number}", record))
    return list(seen.values())


def test_no_history_of_an_earlier_version_contradicts_itself():
    found = shapes()
    wrong = {name: [(entry["event"], entry["previous"], entry["decision"], entry["actor"], entry.get("act")) for entry in record["overrideHistory"]]
             for name, record in found if not together(record)}
    assert len(found) > 300 and not wrong, wrong


# ------------------------------------------------------------------ what is wrong in one entry

def changed(entry):
    """The entry with one other value, or with one other word in both its places."""
    act = entry["act"]
    for key, others in dict(actor=("a", "b", "m", "z", None), decision=("OK", "NG", None), previous=("OK", "NG", None),
                            event=("decision", "undo", "disagreement", "settlement")).items():
        yield from ((f"{key} is {other}", dict(entry, **{key: other})) for other in others if other != entry[key])
    for key, others in dict(verdict=("OK", "NG"), target=(1, 2, 3), via=("second", "undo", "decide"), opinion=("OK", "NG"),
                            kind=(verdicts.DECIDE, verdicts.DISAGREE, verdicts.UNDO, verdicts.RETURN, verdicts.SETTLE, verdicts.LEGACY,
                                  verdicts.CARRIED)).items():
        yield from ((f"act.{key} is {other}", dict(entry, act=dict(act, **{key: other}))) for other in others if other != act.get(key, other))
    if act.get("verdict") == entry["decision"] is not None:
        other = dict(OK="NG", NG="OK")[entry["decision"]]
        yield f"the word is {other}", dict(entry, decision=other, act=dict(act, verdict=other))


def kept(one, record):
    """In which states of the index does a start ask the ledger's record whether it explains a reject in dispute?"""
    own, disputes, _ = carried.index_rows("run", 2, None, None, one.out(), False)
    if record_recovery._supported_by(record):
        return []
    return [*(["index"] if disputes and (own[0][4], own[0][7]) == ("NG", 0) else []),
            *(["no index"] if not record_recovery._rejects(record) and record_recovery._disputed(record) else [])]


def passes_after_a_good(one, damaged):
    """The inspection file is an older one that knows nothing of the photo. Is the reject explained away, and does ONE good
    then make it a pass? With the index row of the undamaged record, and without one."""
    states = [state for state in kept(one, damaged) if record_recovery._explains(damaged, one, indexed=state == "index")]
    if not states:
        return []
    events = opinions.with_regions(opinions._photo_events(damaged), damaged["regionHistory"] or [])
    for who in "abmz":
        kind, target, disputed = verdicts.decide_action(verdicts.fold(events), who, "OK")
        meta = dict(via="decide", opinion="OK", verdict=disputed) if kind == verdicts.DISAGREE else dict(verdict="OK")
        out = verdicts.photo(one.base, events + [dict(rev=99, actor=who, at=at(59), kind=kind, target=target, **meta)], {})
        if out["decision"] == "OK" and not out["needsReview"] and who not in held(one):
            return states
    return []


def held(one):
    """Whose word against the photo stands in truth."""
    return [word.person for word in opinions.read(one.actions()).counting]


def waiting(words, most):
    for name, one in histories(words, most):
        record = one.record()
        if record["verdict"] == REVIEW and held(one):
            yield name, one, record, record["overrideHistory"]


def test_no_reject_goes_for_one_wrong_value():
    asked, wrong = 0, []
    for name, one, record, rows in waiting(WORDS, 3):
        for place, entry in enumerate(rows):
            for what, other in changed(entry):
                asked += 1
                states = passes_after_a_good(one, dict(record, overrideHistory=rows[:place] + [other] + rows[place + 1:]))
                if states:
                    wrong.append((name, f"entry {place + 1}: {what}", states))
    assert asked > 10_000 and not wrong, (len(wrong), sorted(wrong, key=lambda one: len(one[0]))[:20])


def test_no_reject_goes_where_the_last_entries_are_gone():
    """The return of a start that is left says why it was, and the record waits for something else. One thing stays open: two
    entries or more are gone, there is no index either, and what is left ends in an undo. The records of the versions until
    2026-12-22 did not name an undo as the reason, so nothing says that this one waits for something else."""
    asked, wrong, undone = 0, [], 0
    for name, one, record, rows in waiting(["aNG", "aOK", "aback", "bNG", "bOK", "bback", "sOK", "return"], 4):
        for gone in range(1, len(rows)):
            asked += 1
            states = passes_after_a_good(one, dict(record, overrideHistory=rows[:-gone]))
            if states == ["no index"] and gone > 1 and rows[-gone - 1]["event"] == "undo" and rows[-gone - 1]["actor"] != "server":
                undone += 1
            elif states:
                wrong.append((name, f"last {gone} gone", states))
    assert asked > 500 and undone and not wrong, (undone, len(wrong), sorted(wrong, key=lambda one: len(one[0]))[:20])


# ------------------------------------------------------------------ the same through a start

def names_the_other(record):
    first, second = record["overrideHistory"]
    first["actor"] = second["actor"]


def says_good(record):
    first = record["overrideHistory"][0]
    first["decision"] = "OK"
    if first.get("act"):
        first["act"]["verdict"] = "OK"


def without_the_last(record):
    record["overrideHistory"].pop()


WRONG = {"nothing": None, "the last entry is gone": without_the_last, "entry 1 names the other person": names_the_other,
         "entry 1 says good": says_good}
SAID = ("member NG", "manager OK")   # a reject, and the good of somebody else: the photo waits


def after_the_start(many, count):
    assert carried.idle(60)
    now = [many.words()[name][0] for name in list(many.cases)[:count]]
    for pid in range(1, count + 1):
        many.say(pid, "manager OK")   # ONE good of the other person
    assert carried.idle(60)
    return now, {name: (said[0], again[0]) for (name, said), again in zip(many.words().items(), many.words(many.sent("after")).values())}


@pytest.mark.parametrize("index", (True, False), ids=("index", "no index"))
def test_a_reject_is_held_where_its_entry_is_wrong(older, index):  # noqa: F811
    many = People(older, dict.fromkeys(WRONG, SAID))
    older.keep()
    many.everybody()
    assert {said[0] for said in many.words().values()} == {REVIEW}

    def between():
        for pid, wrong in enumerate(WRONG.values(), 1):
            if wrong:
                record = older.record(pid)
                wrong(record)
                older.ledger("update mes.decisions set body=? where id=?", json.dumps(record), f"{older.name}-{pid}")
        many.back()
        if not index:
            no_index(many)
    older.plant.restarted(between)
    now, end = after_the_start(many, len(WRONG))
    assert now == [REVIEW] + [REJECT] * 3   # as with an entry that is gone: a reject of nobody, or its author's
    assert end == dict.fromkeys(WRONG, (REVIEW, REVIEW))


EARLIER = {"2026-12-19-acts": 23, "2026-12-21-time-on-screen": 22, "2026-12-22-settlement": 21}


def test_a_reject_of_an_earlier_version_is_held_where_its_entry_is_wrong(older):  # noqa: F811
    """At the update there is no index yet."""
    records = {f"{name}, {what}": (corpus(name)[number]["ledger"], wrong)
               for name, number in EARLIER.items() for what, wrong in (("as it was", None), ("entry 1 says good", says_good))}
    many = People(older, dict.fromkeys(records, ()))
    older.keep()

    def between():
        for pid, (kept, wrong) in enumerate(records.values(), 1):
            now, record = older.record(pid), json.loads(json.dumps(kept))
            record.update({key: now[key] for key in ("decisionId", "project", "modelId", "photoHash", "name", "runId", "rowId", "pixels")
                           if key in now})
            for entry in record["overrideHistory"]:
                entry["pid"] = pid
            if wrong:
                wrong(record)
            older.ledger("update mes.decisions set body=? where id=?", json.dumps(record), f"{older.name}-{pid}")
        no_index(many)
        shutil.copy(older.older, older.file)
    older.plant.restarted(between)
    now, end = after_the_start(many, len(records))
    assert now == [REVIEW, REJECT] * 3 and end == dict.fromkeys(records, (REVIEW, REVIEW))
