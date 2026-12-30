"""A reject that its author took back does not come back with an older inspection file. Nothing is damaged here: the ledger's
history can be read whole and says by itself why the photo waits. The histories are the examiner's of the round on fd37dfe72."""
import json
import shutil

import pytest
from fastapi.testclient import TestClient

from backend.api.v2 import carried, record_recovery
from backend.tests.test_copy_folders_follow_2026_12_23 import PASS, REVIEW
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_damaged_history_loses_no_reject_2026_12_26 import FORMS, Many, no_index
from backend.tests.test_earlier_records_2026_12_24 import FILES, corpus, is_line
from backend.tests.test_older_inspection_file_2026_12_25 import BOXES, REJECT, older, second  # noqa: F401  (older: fixture)
from backend.tests.test_one_project_stops_no_start_2026_12_23 import plant  # noqa: F401  (fixture)
from backend.tests.test_record_recovery_2026_12_23 import answer
from backend.tests.test_team_server import ORIGIN, PASSWORD, login, team  # noqa: F401  (team: fixture)

# Who does what, in the order: the member, the manager and a third inspector.
ENDED = {
    "taken back after a good": ("member NG", "manager OK", "member back"),
    "both take it back": ("member NG", "manager back", "member back"),
    "released after a good": ("member confirm", "manager OK", "member dismiss"),
    "two others say good": ("member NG", "manager OK", "third OK"),
    "good, then a reject taken back after a good": ("third OK", "member NG", "manager OK", "member back"),
}
STANDING = {
    "a reject": ("member NG",),
    "rejected again after it was taken back": ("member NG", "manager OK", "member back", "member NG"),
}


class People(Many):
    """One photo for each of these histories, and one that nobody says anything about."""

    def __init__(self, older, steps, first=0):  # noqa: F811
        older.model.boxes = BOXES
        older.plant.app.state.accounts.create_user("third", PASSWORD) if not first else None
        who = next(user["id"] for user in older.plant.app.state.accounts.users() if user["username"] == "third")
        older.client.put(older.part.base + "/access/assignment", json=dict(userId=who, role="inspector")).raise_for_status()
        third = TestClient(older.plant.app, base_url=ORIGIN)
        third.headers.update(login(third, "third"))
        super().__init__(older, list(steps), first)
        self.steps, self.people = steps, dict(member=self.member, manager=older.client, third=third)

    def say(self, pid, said):
        name, word = said.split()
        client, row = self.people[name], self.photos(self.run)[pid - 1]
        if word in ("NG", "OK"):
            answer(client, self.run, word, pid).raise_for_status()
        elif word == "back":
            client.delete(f"{self.run}/photos/{pid}/decision", params=dict(
                revision=row["decisionRevision"], policyRevision=self.o.client.get(self.run).json()["policyRevision"])).raise_for_status()
        else:
            client.put(f"{self.run}/photos/{pid}/regions/0/decision", json=dict(
                evidenceHash=row["regionDecisions"][0]["evidenceHash"], decision=word)).raise_for_status()

    def everybody(self):
        for pid, name in enumerate(self.cases, 1):
            for said in self.steps[name]:
                self.say(pid, said)
        assert carried.idle(30)

    def words(self, run=None):
        """``{case: (the list of decisions, the page, who the page says decided it)}``."""
        run = run or self.run
        listed = {item["decisionId"]: item["verdict"] for item in self.o.client.get(self.o.part.base + "/decisions?limit=200").json()["items"]}
        return {self.cases[item["id"] - 1]: (listed[f"{run.rsplit('/', 1)[1]}-{item['id']}"], item["decision"] or item["verdict"],
                                             item.get("reviewer")) for item in self.photos(run)[:len(self.cases)]}

    def authors(self, pid):
        return [entry["actor"] for entry in self.o.record(pid)["overrideHistory"]]


@pytest.mark.parametrize("index", (True, False), ids=("index", "no index"))
def test_a_reject_that_was_taken_back_stays_so(older, index):  # noqa: F811
    many = People(older, ENDED | STANDING)
    older.keep()
    many.everybody()
    said, pictures = many.words(), many.words(many.sent("before"))
    assert {said[name][0] for name in ENDED} == {REVIEW} and {said[name][0] for name in STANDING} == {REJECT}
    authors = [many.authors(pid) for pid in range(1, len(many.cases) + 1)]
    older.plant.restarted(lambda: (many.back(), None if index else no_index(many)))
    assert carried.idle(30)
    assert many.words() == said and many.words(many.sent("after")) == pictures
    assert [many.authors(pid) for pid in range(1, len(many.cases) + 1)] == authors   # no entry of nobody
    # Whoever spoke against the photo and took it back can call it good, and that ends it.
    many.say(1, "member OK")
    assert carried.idle(30) and many.words()["taken back after a good"][:2] == (PASS, "OK")


@pytest.mark.parametrize("name", ("taken back after a good", "released after a good"))
def test_nor_when_a_person_meets_the_older_file_first(older, monkeypatch, name):  # noqa: F811
    many = People(older, {name: ENDED[name]})
    older.keep()
    many.everybody()
    monkeypatch.setattr(carried, "RETRY_SECONDS", 600)
    many.back()
    assert not many.goods()   # the manager looks again: no word stands against the photo any more, so this good ends the wait
    assert many.words()[name][:2] == (PASS, "OK") and None not in many.authors(1)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("index", (True, False), ids=("index", "no index"))
def test_a_damaged_history_of_one_explains_nothing(older, index):  # noqa: F811
    """The other direction: what cannot be read whole could have been the reject of anybody. (An undo whose word is damaged is
    an undo all the same, so that form is not among them.)"""
    cases = {form: ENDED["taken back after a good"] for form in ("emptied", "key gone", "null", "text", "object", "last is null",
                                                                 "first gone")}
    many = People(older, cases)
    older.keep()
    many.everybody()

    def between():
        for pid, form in enumerate(cases, 1):
            record = older.record(pid)
            FORMS[form](record)
            older.ledger("update mes.decisions set body=? where id=?", json.dumps(record), f"{older.name}-{pid}")
        many.back()
        if not index:
            no_index(many)
    older.plant.restarted(between)
    assert carried.idle(30)
    assert many.goods() == ["first gone"]   # what is left names a reject that is gone: only another reject can be stored
    many.held()
    answer(older.client, many.run, "NG", list(cases).index("first gone") + 1).raise_for_status()
    assert carried.idle(30) and many.words()["first gone"][:2] == (REJECT, "NG")


def test_a_reject_whose_entry_is_gone_is_not_explained_by_the_one_before_it():
    """The reading alone. The history that is left can be read whole and says less than the record or its index row."""
    def entry(place, event, decision, previous, actor, **act):
        return dict(revision=place, pid=2, event=event, decision=decision, previous=previous, actor=actor,
                    at=f"2026-12-26T00:00:0{place}+00:00", act=act)
    taken = [entry(1, "decision", "NG", None, "a", kind="decide", verdict="NG"),
             entry(2, "disagreement", None, "NG", "b", kind="disagree", verdict="NG", via="decide", opinion="OK", target=1),
             entry(3, "undo", None, None, "a", kind="undo", target=1)]
    region = dict(id=1, evidenceHash="x", decision="confirm", reviewer="c", reviewedAt="2026-12-26T00:00:09+00:00")

    class Photo:
        base = dict(kind="base", known=True, verdict="OK", decision=None, source=None)

    class Held:   # by the model, or by a release that gives no pass by itself
        base = dict(Photo.base, verdict="REVIEW")

    def told(indexed, photo=Photo, **changed):
        record = dict(rowId=2, verdict=REVIEW, reasons=["changed_evidence"], overrideHistory=taken)
        return record_recovery._explains(dict(record, **changed), photo, indexed=indexed)
    for indexed in (True, False):
        assert told(indexed)
        assert not told(indexed, overrideHistory=[]) and not told(indexed, overrideHistory=taken[1:])
        assert not told(indexed, verdict=REJECT)                                       # a reject followed
        assert not told(indexed, reasons=["changed_evidence", "region_defect"])        # a region was confirmed after it
        assert not told(indexed, regionDecisions=[region])                             # ... in a version that named no reason
        assert not told(indexed, overrideHistory=[entry(1, "decision", "OK", None, "a", kind="decide", verdict="OK")])
    returned = [entry(1, "decision", "OK", None, "a", kind="carried"), entry(2, "undo", None, "OK", "server", kind="return")]
    assert told(False, overrideHistory=returned)
    assert not told(False, overrideHistory=[returned[0], dict(returned[1], decision="NG")])
    undone = [taken[0], entry(2, "undo", None, "NG", "a", kind="undo", target=1)]
    assert told(False, overrideHistory=undone) and not told(True, overrideHistory=undone)   # its row is no reject
    assert told(False, Held, overrideHistory=undone) and not told(True, Held, overrideHistory=undone)
    for left in ([], taken[:1], taken[1:], [entry(1, "decision", "OK", None, "a", kind="decide", verdict="OK")]):
        assert not told(False, Held, overrideHistory=left)
    assert not told(False, Held, overrideHistory=undone, verdict=REJECT)


def of_earlier_versions():
    """The records of earlier versions that wait for a person, one of each shape."""
    seen = {}
    for name in FILES:
        for number, kept in enumerate(corpus(name)):
            record = kept["ledger"]
            if (is_line(kept) or not kept.get("inspection", {}).get("photos") or record["verdict"] != REVIEW or record.get("trial")
                    or any(record.get(key) for key in ("decisionSourceRun", "sorting", "regionHistory", "regionDecisions"))
                    or not record.get("overrideHistory")):
                continue
            shape = record.get("modelVerdict"), "pixels" in record, tuple(
                (entry["event"], entry["decision"], entry["actor"], json.dumps(entry.get("act"))) for entry in record["overrideHistory"])
            seen.setdefault(shape, (f"{name} {number}", record))
    return dict(seen.values())


def test_no_record_of_an_earlier_version_becomes_a_reject(older):  # noqa: F811
    """They are met at the update, before there is an index, and the inspection file is an older one."""
    records = of_earlier_versions()
    named = {"2026-12-19-acts": (10, 18), "2026-12-22-photo-acts": (10, 18, 213, 243, 366, 370, 381, 386, 495, 707, 710, 713),
             "2026-12-22-settlement": (347, 357, 361, 670, 672, 674)}
    for name, numbers in named.items():   # the examiner's twenty, whichever stands for a shape here
        records |= {f"{name} {number}": corpus(name)[number]["ledger"] for number in numbers}
    many = Many(older, list(records))
    older.keep()

    def between():
        for pid, kept in enumerate(records.values(), 1):
            now, record = older.record(pid), json.loads(json.dumps(kept))
            record.update({key: now[key] for key in ("decisionId", "project", "modelId", "photoHash", "name")})
            record.update({key: now[key] for key in ("runId", "rowId", "pixels") if key in record})
            for entry in record["overrideHistory"]:
                entry["pid"] = pid
            older.ledger("update mes.decisions set body=? where id=?", json.dumps(record), f"{older.name}-{pid}")
        no_index(many)
        shutil.copy(older.older, older.file)
    older.plant.restarted(between)
    assert carried.idle(90)
    told = {name: (older.record(pid)["verdict"], older.record(pid).get("humanVerdict")) for pid, name in enumerate(records, 1)}
    wrong = {name: said for name, said in told.items() if said != (REVIEW, None)}
    assert not wrong, wrong
    # (Among so many photos some have the same picture, so the last one is held by what was said about another.)
    assert {row["decision"] or row["verdict"] for row in many.photos(many.run)[:len(records)]} == {"REVIEW"}
