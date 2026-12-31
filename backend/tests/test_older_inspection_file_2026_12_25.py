"""R277: what the project's record knows of a photo is never replaced by a record made from a file that knows less.

An older file of an inspection comes back in which photo 2 has no result yet, and a person had said something about photo 2
since. The worker judges the photo again. The flow is the examiner's: nothing is set by hand but the file, and the model
passes every photo by itself."""
import csv
import io
import json
import os
import shutil
import sqlite3
import threading
import time
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from backend import team_restore
from backend.api.v2 import carried, decision_records, inspection, record_recovery, store, unstarted
from backend.team_server import make_app
from backend.tests.test_carried_decisions import run_id
from backend.tests.test_copy_folders_follow_2026_12_23 import PASS, REVIEW
from backend.tests.test_crosscheck_paths import publish, shade, until
from backend.tests.test_crosscheck_verdict import (  # noqa: F401  (stored_evaluation_pass: autouse fixture)
    allow_exception, decide, stand_in, stored_evaluation_pass,
)
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import percent
from backend.tests.test_one_project_stops_no_start_2026_12_23 import plant  # noqa: F401  (fixture)
from backend.tests.test_record_recovery_2026_12_23 import answer, damage_live, lose
from backend.tests.test_team_server import ORIGIN, login, team  # noqa: F401  (fixture)
from backend.tests.test_unreadable_files_2026_12_24 import a_folder

NAMES = ("one.png", "two.png", "three.png", "four.png")
REJECT = "불합격"
both_ways = pytest.mark.parametrize("how", ("loop", "start"))


class Model:
    """Says pass of every photo (or ``verdict``), and stands still at one until it is let go or the service stops."""

    def __init__(self, plant, monkeypatch):  # noqa: F811
        self.judged, self.at, self.go, self.boxes, self.verdict = [], None, threading.Event(), [], "OK"

        def says(name):
            self.judged.append(name.rsplit("/", 1)[-1])
            if self.at and name.endswith(self.at):
                self.at, go = None, self.go
                while not go.wait(.05) and not plant.app.state.core.state.inspection_shutdown.is_set():
                    pass
            return dict(prediction="OK", confidence=.99, verdict=self.verdict, **(dict(boxes=self.boxes) if self.boxes else {}))
        stand_in(monkeypatch, says)

    def stand_at(self, name):
        self.go = threading.Event()
        self.at = name


class Older:
    """One inspection of the first project, the file it had before photo 2 was judged, and what everybody is told."""

    def __init__(self, plant, monkeypatch):  # noqa: F811
        self.plant, self.client, self.part, self.model = plant, plant.client, plant.odd, Model(plant, monkeypatch)
        self.older = plant.place / "older.sqlite"
        allow_exception(self.client, self.part.base)

    def _of(self, answered):
        self.run = f"{self.part.base}/inspections/{answered.raise_for_status().json()['id']}"
        self.name = run_id(self.run)
        self.root = inspection.home(self.part.project) / self.name
        self.file = self.root / "run.sqlite"

    def keep(self):
        for file in ("run.sqlite", "intake.sqlite"):
            if (self.root / file).is_file():
                with (closing(sqlite3.connect(self.root / file)) as now,
                      closing(sqlite3.connect(self.older.with_name(f"older-{file}"))) as kept):
                    now.backup(kept)
        shutil.copy(self.older.with_name("older-run.sqlite"), self.older)

    def whole_older_folder(self):
        """Both files of a live inspection as they were kept. With the older inspection file alone, the intake still knows the
        photos that came since: they are judged again or told as lost, and keep numbers of their own."""
        shutil.copy(self.older, self.file)
        self.older_intake()

    def older_intake(self):
        for rest in ("-wal", "-shm"):
            (self.root / f"intake.sqlite{rest}").unlink(missing_ok=True)
        shutil.copy(self.older.with_name("older-intake.sqlite"), self.root / "intake.sqlite")

    def upload(self):
        self._of(self.client.post(self.part.base + "/models/model/inspections/upload", files=[
            ("files", (name, shade(100 + 10 * at), "image/png")) for at, name in enumerate(NAMES)]))

    def folder(self, *, completed=False):
        """A folder inspection. Kept while the model looks at photo 2; it goes on to photo 3, or to its end."""
        self.model.stand_at("two.png")
        self.upload()
        until(lambda: "two.png" in self.model.judged, 30)
        self.keep()
        first = self.model.go
        if not completed:
            self.model.stand_at("three.png")
        first.set()
        until((lambda: self.state() == "completed") if completed else (lambda: "three.png" in self.model.judged), 30)
        return self

    def live(self, *, admitted):
        """A live inspection that sorts its photos into folders. ``admitted``: the kept file has photo 2, not judged yet."""
        self.client.post(self.part.watch + "/cancel").raise_for_status()
        until(lambda: inspection.ledger().get(run_id(self.part.watch)).state == "aborted", 30)
        self._of(self.client.post(self.part.base + "/models/model/inspections/watch",
                                  json=dict(folder="cam1", quietSeconds=.1, publication="rename", copyTo="sorted")))
        until(lambda: self.rows() and self.rows()[0][2], 30)   # the photo that was in the folder already
        assert len(self.rows()) == 1 and carried.idle(30)
        if admitted:
            self.model.stand_at("two.png")
        else:
            self.keep()
        self.drop("two.png", 120)
        until(lambda: "two.png" in self.model.judged, 30)
        if admitted:
            self.keep()
            self.model.go.set()
        until(lambda: len(self.rows()) == 2 and self.rows()[1][2], 30)
        until(lambda: self.sorted() and "two.png" in dict(self.sorted()), 30)
        return self

    def drop(self, name, value):
        publish(self.plant.place / "cam1" / name, shade(value))

    def state(self):
        return inspection.ledger().get(self.name).state

    def rows(self):
        with closing(sqlite3.connect(self.file)) as db:
            return [(pid, name, (json.loads(result) if result else {}).get("verdict"), decision) for pid, name, result, decision in
                    db.execute("select id,name,result,decision from photos order by id")]

    def record(self, pid=2):
        with decision_records.connection(store.v2_dir(self.part.project)) as db:
            row = db.execute("select body from mes.decisions where id=?", (f"{self.name}-{pid}",)).fetchone()
        return json.loads(row[0]) if row else None

    def history(self, pid=2):
        return [(entry["event"], entry["decision"], entry["actor"], entry["at"]) for entry in self.record(pid)["overrideHistory"]]

    def ledger(self, change, *values):
        with decision_records.connection(store.v2_dir(self.part.project)) as db:
            assert db.execute(change, values).rowcount == 1

    def sorted(self):
        """``(photo, folder)`` of every copy the live inspection made."""
        return sorted((path.name.split("-", 2)[2], path.parent.name) for path in (self.plant.place / "out").glob("*/*.png")
                      if path.name.startswith(self.name) and not path.name.startswith("."))

    def comes_back(self, how, *, whole=False):
        """The older file, for the running loop or at a start of the service. ``whole``: with its intake (``whole_older_folder``),
        which is put back while the service stands still."""
        assert carried.idle(30)
        self.before = len(self.model.judged)
        if how == "loop":
            back = []
            self.plant.restarted(lambda: (whole and self.older_intake(), back.append(a_folder(self.file))))
            until(lambda: self.name in unstarted.unreadable_inspections(self.part.project), 60)
            back[0]()
            shutil.copy(self.older, self.file)
        else:
            self.plant.restarted(lambda: self.whole_older_folder() if whole else shutil.copy(self.older, self.file))

    def judged_again(self, count, *, completed=False):
        until(lambda: self.name not in unstarted.unreadable_inspections(self.part.project), 60)
        until(lambda: len(self.rows()) == count and all(row[2] for row in self.rows()), 60)
        if completed:
            until(lambda: self.state() == "completed", 30)
        assert carried.idle(30)

    def told(self, pid=2):
        """The verdict of a photo at every exit: the list of decisions, the page of the inspection with who decided it, its
        counts, the result file, and the folder its copy lies in."""
        client, name = self.client, f"{self.name}-{pid}"
        said, = [item["verdict"] for item in client.get(self.part.base + "/decisions?limit=200").json()["items"]
                 if item["decisionId"] == name]
        page = next(item for item in client.get(self.run + "/photos?limit=100").json()["items"] if item["id"] == pid)
        text = list(csv.DictReader(io.StringIO(client.get(self.run + "/results.csv").content.decode("utf-8-sig"))))
        line, = [(row["현재 판정"], row["검토자"]) for row in text if row["번호"] == str(pid)]
        return dict(said=said, page=page["decision"] or page["verdict"], by=page.get("reviewer"), at=page.get("reviewedAt"),
                    counts=client.get(self.run).json()["counts"], line=line, copy=self.copied(page["name"]))

    def copied(self, name):
        """The folder the copy of this photo lies in. A folder inspection is copied now, when it has ended. None: it has no copy,
        as a photo whose stored file is not the one that was judged."""
        if self.state() == "running" and not self.sorted():
            return None
        if self.sorted():
            until(lambda: name in dict(self.sorted()), 30)
            return dict(self.sorted())[name]
        out = self.plant.place / "out"
        known = set(out.iterdir())
        sent = self.client.post(self.run + "/copy", json={"folder": "sorted"})
        if sent.status_code == 409 and sent.json()["code"] == "needs_review":
            return None   # not while a photo waits for a person
        left = [row["name"] for row in sent.raise_for_status().json()["notCopied"]]

        def new():
            made = [folder for folder in set(out.iterdir()) - known if not folder.name.startswith(".")]
            return [path for folder in made for path in folder.rglob("*.png")]
        until(lambda: len(new()) == len(self.rows()) - len(left), 30)
        if name in left:
            assert not [path for path in new() if path.name.endswith(name)]
            return None
        copy, = [path.parent.name for path in new() if path.name.endswith(name)]
        return copy

    def passes_nowhere(self, pid=2):
        told = self.told(pid)
        assert PASS not in (told["said"], told["line"][0], told["copy"]) and told["page"] != "OK", told
        assert told["counts"].get("OK", 0) == len(self.rows()) - 1, told
        assert all(folder != PASS for name, folder in self.sorted() if name == self.rows()[pid - 1][1]), self.sorted()
        return told

    def once_more(self):
        """One more start changes nothing."""
        kept = self.record(), self.rows()
        self.plant.restarted(lambda: None)
        self.judged_again(len(kept[1]))
        assert (self.record(), self.rows()) == kept


@pytest.fixture
def older(plant, monkeypatch):  # noqa: F811
    return Older(plant, monkeypatch)


# ------------------------------------------------------------------ a person's reject

@pytest.mark.usefixtures("opened_release")
@both_ways
@pytest.mark.parametrize("completed", (False, True), ids=("running", "completed"))
def test_a_folder_inspection_keeps_the_reject(older, completed, how):
    older.folder(completed=completed)
    answer(older.client, older.run, "NG", 2).raise_for_status()
    history, before = older.history(), older.told()
    older.comes_back(how)
    if completed:   # nothing is judged again, and the record says what it said
        until(lambda: older.name not in unstarted.unreadable_inspections(older.part.project), 60)
        assert carried.idle(30) and older.record()["verdict"] == REJECT and older.history() == history
        return
    older.judged_again(len(NAMES), completed=True)
    assert older.model.judged[older.before:][:1] == ["two.png"]
    assert older.passes_nowhere() == dict(before, counts={"OK": 3, "NG": 1}, copy=REJECT)
    assert before["by"] and older.history() == history
    older.once_more()


@pytest.mark.usefixtures("opened_release")
@both_ways
def test_a_live_inspection_keeps_the_reject_of_a_photo_it_judges_again(older, how):
    older.live(admitted=True)
    answer(older.client, older.run, "NG", 2).raise_for_status()
    until(lambda: dict(older.sorted())["two.png"] == REJECT, 30)
    history, before = older.history(), older.told()
    older.comes_back(how)
    older.judged_again(2)
    assert "two.png" in older.model.judged[older.before:]
    assert older.passes_nowhere() == before and before["by"]
    assert older.history() == history and dict(older.sorted())["two.png"] == REJECT
    older.once_more()


# ------------------------------------------------------------------ the number of a new photo

@pytest.mark.usefixtures("opened_release")
@both_ways
@pytest.mark.parametrize("same", (True, False), ids=("its picture still lies in the folder", "another picture comes"))
def test_a_new_photo_gets_no_number_that_the_record_knows(older, same, how):
    older.live(admitted=False)
    answer(older.client, older.run, "NG", 2).raise_for_status()
    record, picture = older.record(), (older.root / "2").read_bytes()
    if not same:
        (older.plant.place / "cam1" / "two.png").unlink()
    older.comes_back(how, whole=not same)
    if not same:
        older.drop("other.png", 160)
    older.judged_again(2)
    assert [row[:2] for row in older.rows()] == [(1, "first.png"), (3, "two.png" if same else "other.png")]
    assert older.record() == record and (older.root / "2").read_bytes() == picture
    # The rejected picture itself, under its new number, is not passed by the model's word.
    assert (older.record(3)["verdict"] == PASS) is not same
    assert older.told(3)["said"] == (REVIEW if same else PASS)
    told = older.told(3)
    older.once_more()
    # The index entry of the rejected picture reaches no other one, whatever number that one has.
    assert older.told(3) == told and older.record() == record
    assert older.record(3)["name"] == ("two.png" if same else "other.png")


# ------------------------------------------------------------------ the record knows the photo as waiting, or nobody's reject

def second(older):
    client = TestClient(older.plant.app, base_url=ORIGIN)
    client.headers.update(login(client, "member"))
    return client


def undone(client, older):
    summary = client.get(older.run).json()
    row = next(item for item in client.get(older.run + "/photos").json()["items"] if item["id"] == 2)
    client.delete(f"{older.run}/photos/2/decision", params=dict(
        revision=row["decisionRevision"], policyRevision=summary["policyRevision"])).raise_for_status()


def an_undo(older):
    answer(older.client, older.run, "NG", 2).raise_for_status()
    undone(older.client, older)


def a_dispute(older):
    answer(older.client, older.run, "NG", 2).raise_for_status()
    undone(second(older), older)   # of somebody else's reject: they disagree with it


def a_pass_that_waits(older):
    percent(older.client, older.part.base, 100)
    answer(older.client, older.run, "OK", 2).raise_for_status()


def a_reject_without_its_history(older):
    """As an early version kept it."""
    answer(older.client, older.run, "NG", 2).raise_for_status()
    older.ledger("update mes.decisions set body=json_set(body,'$.overrideHistory',json('[]')) where id=?", older.name + "-2")
    older.ledger("update mes.photo_decisions set seq=0 where run=? and pid=2", older.name)


def a_record_that_cannot_be_read(older):
    answer(older.client, older.run, "NG", 2).raise_for_status()
    damage_live(older.part.project, older.name + "-2")


def a_record_that_is_gone(older):
    answer(older.client, older.run, "NG", 2).raise_for_status()
    lose(older.part.project, older.name + "-2")


@pytest.mark.usefixtures("opened_release")
@both_ways
@pytest.mark.parametrize("word, after", (
    (an_undo, REVIEW), (a_dispute, REVIEW), (a_pass_that_waits, REVIEW), (a_reject_without_its_history, REJECT),
    (a_record_that_cannot_be_read, REJECT), (a_record_that_is_gone, REJECT)))
def test_what_the_record_knows_is_not_passed_by_the_word_of_the_model(older, word, after, how):
    older.folder()
    word(older)
    said = (older.record() or {}).get("overrideHistory") if after == REVIEW else None
    older.comes_back(how)
    older.judged_again(len(NAMES), completed=True)
    assert older.passes_nowhere()["said"] == after
    if said:   # whoever said something is still named, with the time
        assert [(entry["actor"], entry["at"]) for entry in older.record()["overrideHistory"]][:len(said)] == [
            (entry["actor"], entry["at"]) for entry in said]
    older.once_more()


@pytest.mark.usefixtures("opened_release")
def test_a_record_of_another_picture_gives_nothing_and_the_photo_waits(older):
    older.folder()
    answer(older.client, older.run, "NG", 2).raise_for_status()
    record = older.record()
    older.plant.restarted(lambda: (shutil.copy(older.older, older.file), (older.root / "2").write_bytes(shade(33))))
    older.judged_again(len(NAMES), completed=True)
    assert older.passes_nowhere()["said"] == REVIEW
    assert older.record()["photoHash"] != record["photoHash"]
    assert all(entry["decision"] != "NG" for entry in older.record()["overrideHistory"])
    with decision_records.connection(store.v2_dir(older.part.project)) as db:
        kept, = db.execute("select body from mes.damaged_decisions where id=?", (older.name + "-2",)).fetchone()
    assert json.loads(kept) == record
    older.once_more()


# ------------------------------------------------------------------ the stop of a live inspection

@pytest.mark.usefixtures("opened_release")
@both_ways
def test_the_stop_keeps_the_reject_of_a_photo_that_was_not_judged(older, how):
    older.live(admitted=True)
    answer(older.client, older.run, "NG", 2).raise_for_status()
    history = older.history()
    with closing(sqlite3.connect(older.older)) as db, db:
        db.execute("update watch_state set paused=1")   # nothing is judged before the stop
    older.comes_back(how)
    until(lambda: older.name not in unstarted.unreadable_inspections(older.part.project), 60)
    older.client.post(older.run + "/cancel").raise_for_status()
    until(lambda: older.state() == "aborted", 30)
    assert "two.png" not in older.model.judged[older.before:]
    assert older.record()["verdict"] == REJECT and older.history() == history
    assert older.passes_nowhere()["page"] == "NG"


# ------------------------------------------------------------------ an action on a photo of an older file, before any comparison

BOXES = [dict(x=0, y=0, w=2, h=3, confidence=.4), dict(x=4, y=4, w=3, h=2, confidence=.4)]


def answer_region(client, older, decision, index=0, evidence=None):
    if evidence is None:
        page = next(item for item in client.get(older.run + "/photos").json()["items"] if item["id"] == 2)
        evidence = page["regionDecisions"][index]["evidenceHash"]
    return client.put(f"{older.run}/photos/2/regions/{index}/decision", json=dict(evidenceHash=evidence, decision=decision))


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("then", ("OK", "NG", "the other region"))
def test_a_confirmed_defect_is_not_lost_when_the_next_person_acts_on_the_older_file(older, monkeypatch, then):
    """The answer is the first thing that meets the older file: no round of the loop and no look at a page came before."""
    older.model.boxes = BOXES
    older.upload()
    until(lambda: older.state() == "completed", 30)
    assert carried.idle(30)
    older.keep()
    other = second(older)
    evidence = [region["evidenceHash"] for region in older.record()["regionDecisions"]]
    answer_region(other, older, "confirm").raise_for_status()
    record, summary = older.record(), older.client.get(older.run).json()
    told, = record["regionHistory"]
    assert (told["decision"], told["actor"]) == ("confirm", "member") and told["at"]
    with monkeypatch.context() as quiet:
        quiet.setattr(carried, "RETRY_SECONDS", 600)
        time.sleep(1.5)   # the round that is under way
        assert carried.idle(30)
        for end in ("-wal", "-shm"):
            older.file.with_name("run.sqlite" + end).unlink(missing_ok=True)
        shutil.copy(older.older, older.file)

        def act():
            if then == "the other region":
                return answer_region(older.client, older, "dismiss", 1, evidence[1])
            return decide(older.client, older.run, summary, 2, then, 0, **(dict(visibleMs=700) if then == "OK" else dict(override=True)))
        refused = act()
        assert (refused.status_code, refused.json().get("code")) == (503, "records_differ"), refused.text
        assert older.record() == record
        assert older.passes_nowhere()["said"] == REVIEW
        older.once_more()
        assert older.record()["regionHistory"] == [told]
        # Now that the two agree the same action is taken, and the first person's answer stays beside it.
        if then == "the other region":
            act().raise_for_status()
        else:
            answer(older.client, older.run, then, 2).raise_for_status()
        assert older.passes_nowhere()["said"] == (REJECT if then == "NG" else REVIEW)
        said = older.record()["regionHistory"]
        assert said[0] == told and [entry["actor"] for entry in said[1:]] == (["admin"] if then == "the other region" else [])
    older.once_more()


def test_every_answer_of_an_inspection_in_step_goes_through(older):
    older.model.boxes = BOXES
    older.upload()
    until(lambda: older.state() == "completed", 30)
    assert carried.idle(30)
    first, other = older.client, second(older)
    for client, decision, index in ((other, "confirm", 0), (other, "dismiss", 0), (first, "confirm", 1), (first, "confirm", 0),
                                    (first, "dismiss", 1), (other, "dismiss", 1), (other, "dismiss", 0)):
        answer_region(client, older, decision, index).raise_for_status()
        answer(client, older.run, "NG", 2).raise_for_status()
        undone(client, older)
    assert len(older.record()["regionHistory"]) == 7 and len(older.record()["overrideHistory"]) == 14


# ------------------------------------------------------------------ the restore command

@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("rejected", (True, False), ids=("reject before the backup", "reject after the backup"))
def test_a_restored_backup_says_what_it_held(older, monkeypatch, tmp_path_factory, rejected):
    """The backup holds the file and the record of one moment, so neither knows more than the other."""
    older.folder()
    data = store.v2_dir(older.part.project).parent.parent.parent
    archive, target = tmp_path_factory.mktemp("archive") / "kept.tar.gz", tmp_path_factory.mktemp("restored") / "data"

    def reject():
        answer(older.client, older.run, "NG", 2).raise_for_status()
        assert carried.idle(30)

    def kept():   # an installation keeps the job records inside its data folder, this fixture beside it
        shutil.copytree(os.environ["VISION_AI_STUDIO_USER_DATA_DIR"], data / "state", dirs_exist_ok=True)
        team_restore.backup(data, archive)

    if rejected:
        reject()
    older.plant.restarted(kept)
    older.judged_again(len(NAMES), completed=True)
    if not rejected:
        reject()
    older.client.__exit__(None, None, None)
    try:
        until(lambda: not inspection._workers, 30)
        team_restore.restore(target, archive)
        with monkeypatch.context() as moved:
            moved.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(target / "state"))
            dist = data / "dist" if (data / "dist").is_dir() else data.parent / "dist"
            with TestClient(make_app(target, dist, ORIGIN), base_url=ORIGIN) as client:
                client.headers.update(login(client, "admin"))
                until(lambda: client.get(older.run).status_code == 200, 30)
                assert carried.idle(30)
                said, = [item["verdict"] for item in client.get(older.part.base + "/decisions?limit=200").json()["items"]
                         if item["decisionId"] == older.name + "-2"]
                page = next(item for item in client.get(older.run + "/photos").json()["items"] if item["id"] == 2)
                counts = client.get(older.run).json()["counts"]
                assert (said, page["decision"] or page["verdict"], counts.get("NG", 0)) == (
                    (REJECT, "NG", 1) if rejected else (PASS, "OK", 0)), (said, page, counts)
    finally:
        older.client.__enter__()


# ------------------------------------------------------------------ an inspection in step

@pytest.mark.usefixtures("opened_release")
def test_an_inspection_in_step_is_what_it_was(older, monkeypatch):
    """Nothing is asked of the record beyond one look per photo, and the numbers follow one another."""
    looked, caught = [], []
    knows, catch_up = record_recovery.knows, record_recovery.catch_up
    monkeypatch.setattr(record_recovery, "knows", lambda db, run, pid: looked.append(pid) or knows(db, run, pid))
    monkeypatch.setattr(record_recovery, "catch_up", lambda *args, **kwargs: caught.append(kwargs) or catch_up(*args, **kwargs))
    older.folder(completed=True)
    assert looked == [1, 2, 3, 4] and not caught
    assert [row[:3] for row in older.rows()] == [(at + 1, name, "OK") for at, name in enumerate(NAMES)]
    assert [older.record(pid)["verdict"] for pid in (1, 2, 3, 4)] == [PASS] * 4 and older.history() == []
    assert older.client.get(older.run).json()["counts"] == {"OK": 4}
    older.live(admitted=False)
    older.drop("three.png", 150)
    until(lambda: len(older.rows()) == 3 and older.rows()[2][2], 30)
    assert [row[0] for row in older.rows()] == [1, 2, 3] and not caught
