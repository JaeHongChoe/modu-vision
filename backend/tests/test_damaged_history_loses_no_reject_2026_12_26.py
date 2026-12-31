"""R352, R361, R362: what the ledger knew against a picture stands when its record was damaged and the inspection file is an
older one as well. The forms of the damage and the flows are the examiner's of the round on 89a2dc50d.

The model passes every photo by itself, so what is no pass here is held by what a person said. One inspection has a photo
for every form, and a last one that nobody said anything about, which is a pass at every exit."""
import csv
import io
import json
import shutil
import time

import pytest

from backend.api.v2 import carried, decision_records, inspection, opinions, store
from backend.tests.test_carried_decisions import run_id
from backend.tests.test_copy_folders_follow_2026_12_23 import PASS, REVIEW
from backend.tests.test_crosscheck_paths import shade, until
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.drift_seed import WATCH_OFF
from backend.tests.test_older_file_loses_no_reject_2026_12_25 import (
    again, never_passes, newest_put_back, notice, said_of,
)
from backend.tests.test_older_inspection_file_2026_12_25 import (  # noqa: F401  (older: fixture)
    BOXES, NAMES, REJECT, answer_region, older, second,
)
from backend.tests.test_one_project_stops_no_start_2026_12_23 import plant  # noqa: F401  (fixture)
from backend.tests.test_record_recovery_2026_12_23 import answer
from backend.tests.test_team_server import team  # noqa: F401  (fixture)


def _set(record, value):
    record["overrideHistory"] = value


FORMS = {
    "emptied": lambda record: _set(record, []),
    "key gone": lambda record: record.pop("overrideHistory"),
    "null": lambda record: _set(record, None),
    "text": lambda record: _set(record, "x"),
    "object": lambda record: _set(record, {"a": 1}),
    "last gone": lambda record: record["overrideHistory"].pop(),
    "first gone": lambda record: record["overrideHistory"].pop(0),
    "last is null": lambda record: _set(record, [*record["overrideHistory"][:-1], None]),
    "word of the last": lambda record: record["overrideHistory"][-1].update(decision="NC"),
}
WORDS = {"reject": ("NG",), "good, reject": ("OK", "NG"), "reject, back, reject": ("NG", "back", "NG")}
CASES = [(word, form, knows) for word, steps in WORDS.items() for form in FORMS
         for knows in (("nothing", "all but the last") if len(steps) > 1 else ("nothing",))]


class Many:
    """One inspection with a photo for each of ``cases`` and one that nobody says anything about."""

    def __init__(self, older, cases, first=0):  # noqa: F811
        self.o, self.cases, self.first, self.member = older, cases, first, second(older)
        self.model = older.model
        self.run = self.sent(f"photo{first}")
        older.run, older.name = self.run, run_id(self.run)
        older.root = inspection.home(older.part.project) / older.name
        older.file = older.root / "run.sqlite"

    def sent(self, name):
        run = self.o.part.base + "/inspections/" + self.o.client.post(
            self.o.part.base + "/models/model/inspections/upload",
            files=[("files", (f"{name}-{at}.png", shade(12 + 5 * (self.first + at)), "image/png")) for at in range(len(self.cases) + 1)],
        ).raise_for_status().json()["id"]
        until(lambda: inspection.ledger().get(run_id(run)).state == "completed", 60)
        assert carried.idle(30)
        return run

    def step(self, pid, step):
        if step == "back":
            row = self.photos(self.run)[pid - 1]
            self.member.delete(f"{self.run}/photos/{pid}/decision", params=dict(
                revision=row["decisionRevision"], policyRevision=self.o.client.get(self.run).json()["policyRevision"])).raise_for_status()
        else:
            answer(self.o.client if step == "OK" else self.member, self.run, step, pid).raise_for_status()

    def photos(self, run):
        items = self.o.client.get(run + "/photos?limit=200").json()["items"]
        return sorted(items, key=lambda item: item["id"])

    def said(self):
        """Everybody speaks; the file is kept before the last word, or before the first."""
        for pid, (word, _, knows) in enumerate(self.cases, 1):
            for step in WORDS[word][:-1] if knows != "nothing" else ():
                self.step(pid, step)
        assert carried.idle(30)
        self.o.keep()
        for pid, (word, _, knows) in enumerate(self.cases, 1):
            for step in WORDS[word][-1:] if knows != "nothing" else WORDS[word]:
                self.step(pid, step)
        assert carried.idle(30)

    def damage(self, pid):
        record = self.o.record(pid)
        FORMS[self.cases[pid - 1][1]](record)
        self.o.ledger("update mes.decisions set body=? where id=?", json.dumps(record), f"{self.o.name}-{pid}")

    def back(self):
        for end in ("-wal", "-shm"):
            self.o.file.with_name("run.sqlite" + end).unlink(missing_ok=True)
        shutil.copy(self.o.older, self.o.file)

    def passes(self, run):
        """The cases of which any exit says pass: the list of decisions, the page, the result file."""
        listed, cursor = {}, None
        while True:
            page = self.o.client.get(self.o.part.base + "/decisions?limit=200" + (f"&cursor={cursor}" if cursor else "")).json()
            listed.update({item["decisionId"]: item["verdict"] for item in page["items"]})
            if not (cursor := page.get("nextCursor")):
                break
        text = {row["번호"]: row["현재 판정"] for row in csv.DictReader(io.StringIO(
            self.o.client.get(run + "/results.csv").content.decode("utf-8-sig")))}
        said = {item["id"]: (listed[f"{run_id(run)}-{item['id']}"], item["decision"] or item["verdict"], text[str(item["id"])])
                for item in self.photos(run)}
        assert said.pop(len(self.cases) + 1) == (PASS, "OK", PASS)   # the photo nobody said anything about
        return [self.cases[pid - 1] for pid, word in said.items() if PASS in word or "OK" in word]

    def held(self):
        """No exit says pass: now, for the same pictures in a new inspection, and after a start."""
        assert not self.passes(self.run)
        again = self.sent(f"again{len(self.model.judged)}")
        assert not self.passes(again)
        self.o.plant.restarted(lambda: None)
        assert carried.idle(30)
        assert not self.passes(self.run) and not self.passes(again)

    def goods(self):
        """One other person calls every photo good, looking again as often as they are told to. Returns the cases of which no
        good can be stored: an undo or a disagreement whose decision is gone from the record names nothing that came before it,
        so nobody can read it (``photo_history.action``)."""
        refused = []
        for pid in range(1, len(self.cases) + 1):
            for _ in range(3):
                told = answer(self.o.client, self.run, "OK", pid)
                if told.is_success:
                    break
                if told.json()["code"] == "record_unmatched":
                    refused.append(self.cases[pid - 1])
                    break
                time.sleep(1.2)
                assert carried.idle(30)
            else:
                raise AssertionError(("refused three times", self.cases[pid - 1]))
        assert carried.idle(30)
        return refused


def no_index(many):
    with decision_records.connection(store.v2_dir(many.o.part.project)) as db:
        for table in ("photo_decisions", "photo_disputes"):
            db.execute(f"delete from mes.{table} where run=?", (many.o.name,))
        db.execute("update mes.carry_runs set mark=null where run=?", (many.o.name,))


NAMES_NOTHING = ("reject, back, reject", "first gone", "nothing")   # its undo is left, and what it took back is not


def at_the_start(older, index):  # noqa: F811
    # A damaged history loses no reject: the change watch's own timing (a look that is late or meets a locked ledger holds
    # every pass) is no part of that, so the watch only tells here.
    with store.transaction(older.part.project) as state:
        state.update(WATCH_OFF)
    many = Many(older, CASES)
    many.said()

    def between():
        for pid in range(1, len(CASES) + 1):
            many.damage(pid)
        many.back()
        if not index:
            no_index(many)
    older.plant.restarted(between)
    assert carried.idle(30)
    many.held()
    assert many.goods() == [NAMES_NOTHING]
    many.held()


@pytest.mark.usefixtures("opened_release")
def test_a_damaged_history_loses_no_reject_that_the_index_holds(older):  # noqa: F811
    at_the_start(older, True)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("word", WORDS)
def test_nor_when_the_next_person_is_the_first_to_meet_the_older_file(older, monkeypatch, word):  # noqa: F811
    """No start and no round came before: each case is an inspection of its own, since one refusal compares all of it."""
    o = older
    monkeypatch.setattr(carried, "RETRY_SECONDS", 600)   # after the round that is under way
    time.sleep(1.5)
    for at, case in enumerate([case for case in CASES if case[0] == word]):
        many = Many(o, [case], at)   # another picture each time
        many.said()
        many.damage(1)
        many.back()
        assert many.goods() == ([case] if case == NAMES_NOTHING else [])
        assert not many.passes(many.run) and not many.passes(many.sent(f"again{at}")), case


# ------------------------------------------------------------------ R352: and the index has no row for the photo

@pytest.mark.usefixtures("opened_release")
def test_a_damaged_history_loses_no_reject_at_the_update(older):  # noqa: F811
    """The index is built at the first start of the new version. No person is needed for a pass: the start alone made it."""
    at_the_start(older, False)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("index", (True, False), ids=("index", "no index"))
@pytest.mark.parametrize("judged", (True, False), ids=("judged", "not judged"))
@pytest.mark.parametrize("picture", ("same", "other"))
def test_a_reject_without_any_history(older, index, judged, picture):  # noqa: F811
    """The examiner's 31st form: a damaged record, since every published version writes the history with the decision."""
    older.folder(completed=judged)
    if judged:
        older.keep()
    answer(older.client, older.run, "NG", 2).raise_for_status()
    assert carried.idle(30)

    def between():
        with decision_records.connection(store.v2_dir(older.part.project)) as db:
            db.execute("update mes.decisions set body=json_set(body,'$.overrideHistory',json('[]')) where id=?", (older.name + "-2",))
            if index:
                db.execute("update mes.photo_decisions set seq=0 where run=? and pid=2", (older.name,))
            else:
                db.execute("delete from mes.photo_decisions where run=? and pid=2", (older.name,))
            db.execute("update mes.carry_runs set mark=null where run=?", (older.name,))
        shutil.copy(older.older, older.file)
        if picture == "other":
            (older.root / "2").write_bytes(shade(33))
    older.plant.restarted(between)
    until(lambda: older.state() == "completed", 60)
    assert carried.idle(30)
    told = older.passes_nowhere()["said"]
    assert told in (REVIEW, REJECT) and (picture == "other" or told == REJECT)
    never_passes(older, 110)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("form", ("emptied", "key gone", "null", "text", "object"))
def test_nor_what_people_differed_about(older, form):  # noqa: F811
    """One rejects, another calls it good: the record is a re-check, and nothing but its reason says why."""
    older.folder(completed=True)
    older.keep()
    answer(second(older), older.run, "NG", 2).raise_for_status()
    answer(older.client, older.run, "OK", 2).raise_for_status()
    assert carried.idle(30) and older.record()["verdict"] == REVIEW

    def between():
        record = older.record()
        FORMS[form](record)
        older.ledger("update mes.decisions set body=? where id=?", json.dumps(record), older.name + "-2")
        older.ledger("delete from mes.photo_decisions where run=? and pid=2", older.name)
        with decision_records.connection(store.v2_dir(older.part.project)) as db:
            db.execute("update mes.carry_runs set mark=null where run=?", (older.name,))
        shutil.copy(older.older, older.file)
    older.plant.restarted(between)
    assert carried.idle(30)
    assert older.passes_nowhere()["said"] in (REVIEW, REJECT)
    answer(older.client, older.run, "OK", 2).raise_for_status()
    assert older.passes_nowhere()["said"] == REVIEW
    never_passes(older, 110)


def test_an_index_without_the_row_makes_no_reject_of_a_word_that_was_taken_back(older):  # noqa: F811
    """The inspection is the newer one here: its photo was rejected, and the reject was taken back and called good since."""
    older.folder(completed=True)
    answer(older.client, older.run, "NG", 2).raise_for_status()
    assert carried.idle(30)
    kept = older.record()
    answer(older.client, older.run, "OK", 2).raise_for_status()
    assert carried.idle(30)

    def between():
        older.ledger("update mes.decisions set body=? where id=?", json.dumps(kept), older.name + "-2")
        with decision_records.connection(store.v2_dir(older.part.project)) as db:
            db.execute("delete from mes.photo_decisions where run=?", (older.name,))
            db.execute("update mes.carry_runs set mark=null where run=?", (older.name,))
    older.plant.restarted(between)
    assert carried.idle(30)
    assert older.told()["said"] == PASS and older.told()["page"] == "OK"


# ------------------------------------------------------------------ R362: a release whose place is damaged

@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("lacks", ("both", "confirmation"))
@pytest.mark.parametrize("damaged", ("release later", "release without a place", "confirmation earlier", "nothing"))
def test_no_release_comes_behind_the_confirmation_that_follows_it(older, damaged, lacks):  # noqa: F811
    """A region is released and then confirmed as a defect by one person, and another calls the photo good after that."""
    older.model.boxes = BOXES
    older.upload()
    until(lambda: older.state() == "completed", 30)
    assert carried.idle(30)
    member = second(older)
    older.keep()
    answer_region(member, older, "dismiss").raise_for_status()
    assert carried.idle(30)
    if lacks == "confirmation":
        older.keep()
    answer_region(member, older, "confirm").raise_for_status()
    answer(older.client, older.run, "OK", 2).raise_for_status()
    assert carried.idle(30) and older.record()["verdict"] == REVIEW

    def between():
        record = older.record()
        release, confirmation = record["regionHistory"]
        assert (release["decision"], confirmation["decision"]) == ("dismiss", "confirm")
        if damaged == "release later":
            release["after"] = 1
        elif damaged == "release without a place":
            del release["after"]
        elif damaged == "confirmation earlier":
            release["after"], confirmation["after"] = 1, 0
        if lacks == "confirmation":   # the file has the release, but not as the record tells it
            release["at"] = "2027" + release["at"][4:]
        older.ledger("update mes.decisions set body=? where id=?", json.dumps(record), older.name + "-2")
        for end in ("-wal", "-shm"):
            older.file.with_name("run.sqlite" + end).unlink(missing_ok=True)
        shutil.copy(older.older, older.file)
    older.plant.restarted(between)
    assert carried.idle(30)
    assert older.passes_nowhere()["said"] == REVIEW
    answer(older.client, older.run, "OK", 2).raise_for_status()   # another person's good releases nobody's region
    assert carried.idle(30)
    assert older.passes_nowhere()["said"] == REVIEW
    older.model.boxes = []
    never_passes(older, 110)


def test_the_order_of_the_answers_to_a_region():
    """The reading alone: only a place that contradicts the order of the history is corrected."""
    def events(*afters):
        actions = [dict(rev=rev, kind=opinions.DECIDE, actor="b", verdict="OK") for rev in (1, 2)]
        answers = [dict(id=at, evidenceHash=region, decision=word, actor="a", after=after)
                   for at, (word, region, after) in enumerate(afters, 1)]
        return [event["rev"] for event in opinions.with_regions(actions, answers)]
    assert events(("dismiss", "x", 1), ("confirm", "x", 0)) == ["region@1", "region@2", 1, 2]
    assert events(("dismiss", "x", None), ("confirm", "x", 1)) == [1, "region@1", "region@2", 2]
    assert events(("dismiss", "x", None), ("confirm", "x", None)) == [1, 2, "region@1", "region@2"]
    assert events(("dismiss", "x", 2), ("confirm", "y", 0)) == ["region@2", 1, 2, "region@1"]   # another region
    assert events(("confirm", "x", 0), ("dismiss", "x", 2)) == ["region@1", 1, 2, "region@2"]   # a release that came later
    assert events(("dismiss", "x", 0), ("confirm", "x", 1), ("dismiss", "x", 2)) == ["region@1", 1, "region@2", 2, "region@3"]


# ------------------------------------------------------------------ R353: nothing has the identity of the rejected picture

def nameless(older, pid=2):  # noqa: F811
    """A record of an earlier version, and its index row."""
    older.ledger("update mes.decisions set body=json_remove(body,'$.pixels') where id=?", f"{older.name}-{pid}")
    older.ledger("update mes.photo_decisions set pixels=null where run=? and pid=?", older.name, pid)


def unlinked(older):  # noqa: F811
    told = older.client.get(older.part.base + "/operations-status").raise_for_status().json().get("unlinkedRejects")
    return [(item["run"], item["photoId"], item["name"], item["why"]) for item in (told or dict(items=[]))["items"]]


def linked_when_met_again(older, value, entry):  # noqa: F811
    """No pass of any picture leaves the project until the bytes are met again; from then on the reject is this picture's."""
    assert unlinked(older) == [(older.name, *entry, "moved")] and not notice(older)
    assert again(older, 77)[0] == (REVIEW, "REVIEW")
    never_passes(older, value)
    assert not unlinked(older) and notice(older) == [(older.name, *entry)]
    assert again(older, 78)[0] == (PASS, "OK")
    run = again(older, value)[1]
    answer(second(older), run, "OK", 1).raise_for_status()   # not their reject
    assert carried.idle(30) and said_of(older, run) == (REVIEW, "REVIEW")
    answer(older.client, run, "OK", 1).raise_for_status()
    assert carried.idle(30) and not notice(older) and said_of(older, run) == (PASS, "OK")


@pytest.mark.usefixtures("opened_release")
def test_a_reject_known_by_the_bytes_of_its_picture_alone(older):  # noqa: F811
    """The number is judged again after the start, with another picture in its file."""
    older.folder()
    answer(older.client, older.run, "NG", 2).raise_for_status()
    assert carried.idle(30)

    def between():
        nameless(older)
        shutil.copy(older.older, older.file)
        (older.root / "2").write_bytes(shade(33))
    older.plant.restarted(between)
    older.judged_again(len(NAMES), completed=True)
    linked_when_met_again(older, 110, (2, "two.png"))


@pytest.mark.usefixtures("opened_release")
def test_nor_when_the_other_picture_was_judged_before(older):  # noqa: F811
    """Nothing is judged again: the comparison of the start alone meets the record. (The rejected picture does not lie in the
    camera's folder any more: the live inspection would take it up again, and the reject would be linked at once.)"""
    newest_put_back(older, lambda: (nameless(older), (older.plant.place / "cam1" / "other.png").unlink()))
    assert carried.idle(30) and older.rows()[1][:2] == (2, "two.png")
    linked_when_met_again(older, 160, (2, "other.png"))


@pytest.mark.usefixtures("opened_release")
def test_a_picture_file_that_was_exchanged_afterwards_says_nothing(older):  # noqa: F811
    """The photo that was judged is the rejected one: its reject stands where it is, and nothing is unlinked."""
    older.folder(completed=True)
    answer(older.client, older.run, "NG", 2).raise_for_status()
    assert carried.idle(30)

    def between():
        nameless(older)
        (older.root / "2").write_bytes(shade(33))
        older.ledger("update mes.carry_runs set mark=null where run=?", older.name)
    older.plant.restarted(between)
    assert carried.idle(30)
    told = older.told()
    assert not unlinked(older) and not notice(older) and told["said"] == REJECT and told["copy"] is None   # not the judged photo
    assert again(older, 77)[0] == (PASS, "OK")
    never_passes(older, 110)
