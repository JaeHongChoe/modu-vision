"""R317, R318, R319: an inspection file that came back older makes no picture a pass that somebody had rejected.

The flows are the examiner's of the round on R277. The model passes every photo by itself, so whatever is no pass here is
held by what a person said, and a picture nobody rejected is a pass (``again``)."""
import hashlib
import json
import shutil
import sqlite3
import time
from contextlib import closing
from pathlib import Path

import pytest

from backend.api.v2 import carried, decision_records, inspection, store, unstarted
from backend.tests.test_carried_decisions import run_id
from backend.tests.test_copy_folders_follow_2026_12_23 import PASS, REVIEW
from backend.tests.test_crosscheck_paths import shade, until
from backend.tests.test_crosscheck_verdict import decide, stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_deleted_reject_2026_12_23 import deleted
from backend.tests.test_older_inspection_file_2026_12_25 import (  # noqa: F401  (older: fixture)
    BOXES, NAMES, REJECT, answer_region, both_ways, older, second, undone,
)
from backend.tests.test_one_project_stops_no_start_2026_12_23 import plant  # noqa: F401  (fixture)
from backend.tests.test_record_recovery_2026_12_23 import answer, damage_live
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

TWO, OTHER, THREE = 110, 33, 150   # the shade of photo 2 of the folder, of the picture that takes its place, of three.png


def again(older, value):  # noqa: F811
    """The same picture in a new inspection, under a name of its own: a name that waited once waits the next time too.
    ``(its verdict in the list, on the page)``, and its run."""
    older.model.at, boxes, older.model.boxes = None, older.model.boxes, []
    run = older.part.base + "/inspections/" + older.client.post(
        older.part.base + "/models/model/inspections/upload",
        files=[("files", (f"again-{len(older.model.judged)}.png", shade(value), "image/png"))]).raise_for_status().json()["id"]
    until(lambda: inspection.ledger().get(run_id(run)).state == "completed", 30)
    older.model.boxes = boxes
    return said_of(older, run), run


def said_of(older, run):  # noqa: F811
    def answered():
        """The answer, or None while the records are compared after a start: a request is told then to come back."""
        got = older.client.get(run + "/photos")
        assert got.status_code == 200 or (got.status_code, got.json()["code"]) == (503, carried.CHECK_RUNNING), got.text
        return got.json() if got.status_code == 200 else None

    told = []
    until(lambda: told.append(answered()) or told[-1], 30)
    page, = told[-1]["items"]
    said, = [item["verdict"] for item in older.client.get(older.part.base + "/decisions?limit=200").json()["items"]
             if item["decisionId"].startswith(run_id(run))]
    return said, page["decision"] or page["verdict"]


def passes(older, value):  # noqa: F811
    return again(older, value)[0] == (PASS, "OK")


def never_passes(older, value):  # noqa: F811
    """Neither now nor after a start, and what was inspected before the start is no pass after it either."""
    said, run = again(older, value)
    assert PASS not in said and "OK" not in said, said
    older.plant.restarted(lambda: None)
    assert carried.idle(30)
    assert said_of(older, run) == said and again(older, value)[0] == said
    return run


def notice(older):  # noqa: F811
    """What the operation page and the page of the inspection say of rejects whose photo number has another picture now."""
    told = older.client.get(older.part.base + "/operations-status").raise_for_status().json().get("displacedRejects")
    here = older.client.get(older.run).raise_for_status().json().get("displacedRejects") or []
    listed = [(item["run"], item["photoId"], item["name"]) for item in (told or dict(items=[]))["items"]]
    assert [(item["photoId"], item["name"]) for item in here] == [entry[1:] for entry in listed if entry[0] == older.name]
    return listed


def rejected(older, client=None):  # noqa: F811
    answer(client or older.client, older.run, "NG", 2).raise_for_status()
    assert carried.idle(30)


def another_picture(older):  # noqa: F811
    older.plant.restarted(lambda: (shutil.copy(older.older, older.file), (older.root / "2").write_bytes(shade(OTHER))))
    older.judged_again(len(NAMES), completed=True)


# ------------------------------------------------------------------ R317: the number of a rejected picture gets another one

def by_its_record(older):  # noqa: F811
    pass


def by_its_index_alone(older):  # noqa: F811
    damage_live(older.part.project, older.name + "-2")


def by_its_record_alone(older):  # noqa: F811
    older.ledger("delete from mes.photo_decisions where run=? and pid=2", older.name)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("known", (by_its_record, by_its_index_alone, by_its_record_alone))
def test_a_rejected_picture_is_no_pass_when_its_number_gets_another_one(older, known):  # noqa: F811
    older.folder()
    rejected(older)
    known(older)
    another_picture(older)
    assert older.passes_nowhere()["said"] in (REVIEW, REJECT)
    assert notice(older) == [(older.name, 2, "two.png")]
    never_passes(older, TWO)
    assert notice(older) == [(older.name, 2, "two.png")]
    assert passes(older, 77)   # a picture nobody said anything about


def test_the_page_waits_for_nobody_who_writes(older, tmp_path):  # noqa: F811
    """A ledger that is being made has no tables yet, and somebody writes in it for as long as that takes."""
    project = older.part.project
    file = store.v2_dir(project) / decision_records.FILE
    with closing(sqlite3.connect(file, timeout=30, isolation_level=None)) as holder:
        holder.execute("begin immediate")
        decision_records.forget(store.v2_dir(project))   # as before the first opening in this process
        started = time.monotonic()
        assert carried.displaced_rejects(project) is None and time.monotonic() - started < 5
        holder.execute("rollback")
    empty = dict(project, project_dir=str(tmp_path / "new"))
    made = store.v2_dir(empty) / decision_records.FILE
    made.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(made, isolation_level=None)) as holder:
        holder.execute("pragma user_version=1")
        holder.execute("begin immediate")
        assert carried.displaced_rejects(empty) is None
        holder.execute("rollback")
    with closing(sqlite3.connect(made)) as db:
        assert not db.execute("select 1 from sqlite_master").fetchone()


@pytest.mark.usefixtures("opened_release")
def test_its_author_ends_it_and_nobody_else(older):  # noqa: F811
    older.folder()
    rejected(older)
    another_picture(older)
    _, run = again(older, TWO)
    answer(second(older), run, "OK").raise_for_status()
    assert said_of(older, run)[0] == REVIEW and notice(older)
    answer(older.client, run, "OK").raise_for_status()
    assert said_of(older, run) == (PASS, "OK") and not notice(older)
    older.plant.restarted(lambda: None)
    assert carried.idle(30) and said_of(older, run) == (PASS, "OK") and passes(older, TWO)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("last", ("taken back", "called good", "rejected again"))
def test_the_word_that_stood_last_is_the_one_that_weighs(older, last):  # noqa: F811
    older.folder()
    rejected(older)
    if last == "called good":
        answer(older.client, older.run, "OK", 2).raise_for_status()
    else:
        undone(older.client, older)
    if last == "rejected again":
        rejected(older)
    another_picture(older)
    if last == "rejected again":
        assert notice(older)
        never_passes(older, TWO)
        return
    assert not notice(older) and passes(older, TWO)
    older.plant.restarted(lambda: None)
    assert carried.idle(30) and not notice(older) and passes(older, TWO)


def test_it_stands_after_its_inspection_was_deleted(older):  # noqa: F811
    older.folder()
    rejected(older)
    another_picture(older)
    deleted(older.client, older.run)
    assert not older.client.get(older.part.base + "/operations-status").json()["displacedRejects"]
    never_passes(older, TWO)


def whole_folder(older, then=lambda: None):  # noqa: F811
    """The whole older folder comes back, the inspection goes on with another picture under number 3, a person rejects that,
    and the newest folder is put back. ``then``: what else happens to the files before that."""
    older.live(admitted=False)
    keep, cam = older.plant.place / "keep", older.plant.place / "cam1"
    older.model.stand_at("three.png")
    older.drop("three.png", THREE)
    until(lambda: "three.png" in older.model.judged, 30)

    def first():
        shutil.copytree(older.root, keep)
        shutil.copy(older.older, older.file)
        for name in ("two.png", "three.png"):
            (cam / name).unlink()
        (older.root / "3").unlink()   # the older folder had no such picture
    older.plant.restarted(first)
    older.drop("other.png", 160)
    until(lambda: any(row[1] == "other.png" and row[2] for row in older.rows()), 40)
    number, = [row[0] for row in older.rows() if row[1] == "other.png"]
    assert number == 3
    answer(older.client, older.run, "NG", number).raise_for_status()
    assert carried.idle(30)

    def back():
        shutil.rmtree(older.root)
        shutil.copytree(keep, older.root)
        then()
    older.plant.restarted(back)


@pytest.mark.usefixtures("opened_release")
def test_a_reject_given_on_the_older_folder_stands_when_the_newest_is_put_back(older):  # noqa: F811
    whole_folder(older)
    until(lambda: len(older.rows()) == 4 and all(row[2] for row in older.rows()), 40)   # other.png is still in the camera's folder
    assert carried.idle(30)
    assert [row[1] for row in older.rows()] == ["first.png", "two.png", "three.png", "other.png"]
    said = {item["decisionId"]: item["verdict"] for item in older.client.get(older.part.base + "/decisions?limit=200").json()["items"]}
    page = {item["id"]: item["verdict"] for item in older.client.get(older.run + "/photos").json()["items"]}
    assert (said[older.name + "-3"], said[older.name + "-4"], page[3], page[4]) == (REVIEW, REVIEW, "REVIEW", "REVIEW")
    until(lambda: len(older.sorted()) == 4, 30)
    assert [name for name, folder in older.sorted() if folder == PASS] == ["first.png"]
    assert notice(older) == [(older.name, 3, "other.png")]
    never_passes(older, 160)


def newest_put_back(older, then=lambda: None):  # noqa: F811
    """The same with number 2, whose own photo the newest folder had judged. ``then``: what else happens before the start."""
    older.live(admitted=False)
    keep, cam = older.plant.place / "keep", older.plant.place / "cam1"

    def first():
        shutil.copytree(older.root, keep)
        shutil.copy(older.older, older.file)
        (cam / "two.png").unlink()
        (older.root / "2").unlink()
        with decision_records.connection(store.v2_dir(older.part.project)) as db:   # and the record of that time
            for table in ("decisions", "trend_facts"):
                db.execute(f"delete from mes.{table} where id=?", (older.name + "-2",))
    older.plant.restarted(first)
    older.drop("other.png", 160)
    until(lambda: any(row[1] == "other.png" and row[2] for row in older.rows()), 40)
    assert older.rows()[1][:2] == (2, "other.png")
    rejected(older)
    older.plant.restarted(lambda: (shutil.rmtree(older.root), shutil.copytree(keep, older.root), then()))


def test_it_stands_too_when_the_newest_folder_had_judged_its_own_photo(older):  # noqa: F811
    """No photo is judged again then: the comparison of the start writes over the row."""
    newest_put_back(older)
    assert carried.idle(30)
    assert older.rows()[1][:2] == (2, "two.png")
    assert notice(older) == [(older.name, 2, "other.png")]
    never_passes(older, 160)


# ------------------------------------------------------------------ the index says a person's reject and the file does not

def an_early_decision(older):  # noqa: F811
    """A reject without any history, in the index alone."""
    older.ledger("update mes.decisions set body=json_set(body,'$.overrideHistory',json('[]')) where id=?", older.name + "-2")
    older.ledger("update mes.photo_decisions set seq=0 where run=? and pid=2", older.name)


def a_damaged_record(older):  # noqa: F811
    damage_live(older.part.project, older.name + "-2")


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("when", ("the next person", "the start"))
@pytest.mark.parametrize("what", (an_early_decision, a_damaged_record))
def test_a_reject_that_only_the_index_holds_is_not_written_over(older, monkeypatch, what, when):  # noqa: F811
    older.folder(completed=True)
    older.keep()
    rejected(older, second(older))
    summary = older.client.get(older.run).json()
    if when == "the start":
        older.plant.restarted(lambda: (what(older), shutil.copy(older.older, older.file)))
        assert carried.idle(30)
    else:
        with monkeypatch.context() as quiet:
            quiet.setattr(carried, "RETRY_SECONDS", 600)
            time.sleep(1.5)   # the round that is under way
            assert carried.idle(30)
            what(older)
            for end in ("-wal", "-shm"):
                older.file.with_name("run.sqlite" + end).unlink(missing_ok=True)
            shutil.copy(older.older, older.file)
            refused = decide(older.client, older.run, summary, 2, "OK", 0, visibleMs=700)
            assert (refused.status_code, refused.json().get("code")) == (503, "records_differ"), refused.text
        older.plant.restarted(lambda: None)
        assert carried.idle(30)
    assert older.passes_nowhere()["said"] == REJECT
    never_passes(older, TWO)
    # The two agree now: the next person is asked once and no more, and their good ends nobody's reject.
    answer(older.client, older.run, "OK", 2).raise_for_status()
    assert older.passes_nowhere()["said"] == REVIEW
    never_passes(older, TWO)


@pytest.mark.usefixtures("opened_release")
def test_a_settled_disagreement_is_no_reject_that_the_file_lacks(older):  # noqa: F811
    """The index has a reject for a pass that somebody took back and a manager settled to good, although nobody said reject.
    The file holds all of it, so nothing is refused, also where the record cannot be read, and the comparison makes no
    reject of it."""
    older.folder(completed=True)
    answer(older.client, older.run, "OK", 2).raise_for_status()
    undone(second(older), older)
    row = next(item for item in older.client.get(older.run + "/photos").json()["items"] if item["id"] == 2)
    older.client.post(older.run + "/photos/2/settlement", json=dict(
        decision="OK", reason="두 판정을 함께 보고 정리했습니다.", revision=row["decisionRevision"],
        policyRevision=older.client.get(older.run).json()["policyRevision"])).raise_for_status()
    assert carried.idle(30)
    with decision_records.connection(store.v2_dir(older.part.project)) as db:
        assert db.execute("select decision from mes.photo_decisions where run=? and pid=2", (older.name,)).fetchone()[0] == "NG"
    damage_live(older.part.project, older.name + "-2")
    older.plant.restarted(lambda: None)
    assert carried.idle(30) and older.passes_nowhere()["said"] == REVIEW
    damage_live(older.part.project, older.name + "-2")
    answer(older.client, older.run, "OK", 2).raise_for_status()
    assert older.passes_nowhere()["said"] == REVIEW


# ------------------------------------------------------------------ R318: an answer to a region that no version wrote

DAMAGED = {
    "one letter of the word": ("decision", "confirn"), "a number for the word": ("decision", 7),
    "word: list": ("decision", ["confirm"]), "word: object": ("decision", {"a": 1}),
    "name: list": ("actor", ["member"]), "name: object": ("actor", {"a": 1}), "name: half a surrogate": ("actor", "\ud800x"),
    "time: list": ("at", [1]), "time: object": ("at", {"a": 1}),
    "hash: list": ("evidenceHash", ["x"]), "hash: object": ("evidenceHash", {"a": 1}),
}


def answers_in(older):  # noqa: F811
    with closing(sqlite3.connect(older.file)) as db:
        return db.execute("select evidenceHash,decision,actor,at from region_decisions order by id").fetchall()


def confirmed(older):  # noqa: F811
    older.model.boxes = BOXES
    older.upload()
    until(lambda: older.state() == "completed", 30)
    assert carried.idle(30)
    answer_region(second(older), older, "confirm").raise_for_status()
    assert carried.idle(30)


def damage_answer(older, key, value, place=0):  # noqa: F811
    record = older.record()
    record["regionHistory"][place][key] = value
    older.ledger("update mes.decisions set body=? where id=?", json.dumps(record), older.name + "-2")


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("case", DAMAGED)
def test_a_damaged_answer_of_the_record_does_not_reach_the_file(older, case):  # noqa: F811
    confirmed(older)
    held, (key, value) = answers_in(older), DAMAGED[case]
    damage_answer(older, key, value)
    other = older.record()["regionDecisions"][1]["evidenceHash"]
    # Every next answer is taken: what is damaged refuses nothing, the first time and later.
    answer_region(older.client, older, "dismiss", 1, other).raise_for_status()
    damage_answer(older, key, value)
    answer(older.client, older.run, "OK", 2).raise_for_status()
    assert carried.idle(30)
    assert answers_in(older)[:1] == held and len(answers_in(older)) == 2
    assert [entry["decision"] for entry in older.record()["regionHistory"]] == ["confirm", "dismiss"]
    assert older.passes_nowhere()["said"] == REVIEW
    never_passes(older, TWO)


@pytest.mark.usefixtures("opened_release")
def test_a_damaged_answer_before_the_last_whole_one_does_not_follow_it(older):  # noqa: F811
    """The member had called the region good before they confirmed it, and one digit of the earlier time is damaged."""
    older.model.boxes = BOXES
    older.upload()
    until(lambda: older.state() == "completed", 30)
    member = second(older)
    answer_region(member, older, "dismiss").raise_for_status()
    answer_region(member, older, "confirm").raise_for_status()
    assert carried.idle(30)
    held, at = answers_in(older), older.record()["regionHistory"][0]["at"]
    damage_answer(older, "at", ("1" if at[0] != "1" else "2") + at[1:])
    for _ in range(2):   # a time some version can have written may refuse once
        if answer(older.client, older.run, "OK", 2).status_code == 200:
            break
        time.sleep(1.5)
        assert carried.idle(30)
    else:
        raise AssertionError("refused twice")
    assert answers_in(older) == held
    assert older.passes_nowhere()["said"] == REVIEW
    never_passes(older, TWO)


def test_an_action_with_a_damaged_name_refuses_nothing_either(older):  # noqa: F811
    older.folder(completed=True)
    rejected(older, second(older))
    for name in ("\ud800x", ["member"], {"a": 1}):
        record = older.record()
        record["overrideHistory"][0]["actor"] = name
        older.ledger("update mes.decisions set body=? where id=?", json.dumps(record), older.name + "-2")
        answer(older.client, older.run, "NG", 2).raise_for_status()
        assert older.history()[0][2] == "member"


# ------------------------------------------------------------------ R319: the number of a photo that still waits

@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("between", (False, True), ids=("", "a person rejects the other picture"))
def test_a_photo_that_waits_keeps_its_number_and_its_picture(older, between):  # noqa: F811
    older.live(admitted=False)
    keep, cam = older.plant.place / "keep.sqlite", older.plant.place / "cam1"
    older.model.stand_at("three.png")
    older.drop("three.png", THREE)
    until(lambda: "three.png" in older.model.judged, 30)

    def first():
        shutil.copy(older.file, keep)
        shutil.copy(older.older, older.file)
        for name in ("two.png", "three.png"):
            (cam / name).unlink()
    older.plant.restarted(first)
    waits = (older.root / "3").read_bytes()
    older.drop("other.png", 160)
    until(lambda: any(row[1] == "other.png" and row[2] for row in older.rows()), 40)
    number, = [row[0] for row in older.rows() if row[1] == "other.png"]
    assert number == 4 and (older.root / "3").read_bytes() == waits
    if between:
        answer(older.client, older.run, "NG", number).raise_for_status()
        assert carried.idle(30)
    judged = len(older.model.judged)
    older.plant.restarted(lambda: shutil.copy(keep, older.file))
    until(lambda: all(row[2] for row in older.rows()), 40)
    assert carried.idle(30)
    assert older.rows()[2] == (3, "three.png", "OK", None) and older.model.judged[judged:].count("three.png") == 1
    assert (older.root / "3").read_bytes() == waits and older.record(3)["name"] == "three.png"
    assert older.record(3)["photoHash"] == hashlib.sha256(waits).hexdigest()
    if between:
        never_passes(older, 160)


def fails_once(monkeypatch, older, after=0):  # noqa: F811
    """The next write of a picture into the folder of the inspection stops after ``after`` bytes: the disk is full."""
    real, failed = Path.write_bytes, []

    def write(self, data):
        if self.parent == older.root and self.name.isdecimal() and not failed:
            failed.append(self.name)
            real(self, data[:after])
            raise OSError(28, "No space left on device")
        return real(self, data)

    monkeypatch.setattr(Path, "write_bytes", write)
    return failed


def test_the_rest_of_a_failed_write_frees_its_number(older, monkeypatch):  # noqa: F811
    older.live(admitted=False)
    failed = fails_once(monkeypatch, older, 10)
    older.drop("three.png", THREE)
    until(lambda: failed, 30)
    until(lambda: older.root not in inspection._workers or len(older.rows()) == 3, 30)
    if len(older.rows()) == 2:
        assert not (older.root / "3").exists()
        older.client.post(older.run + "/watch/resume").raise_for_status()
    until(lambda: len(older.rows()) == 3 and older.rows()[2][2], 30)
    assert older.rows()[2][:2] == (3, "three.png") and (older.root / "3").read_bytes() == shade(THREE)


@pytest.mark.usefixtures("opened_release")
def test_a_picture_no_row_names_is_not_written_over(older):  # noqa: F811
    """The service stopped between the picture and its row, or the file is one that knows less: nobody can tell which."""
    older.live(admitted=False)
    older.plant.restarted(lambda: (older.root / "3").write_bytes(b"half a pict"))
    older.drop("three.png", THREE)
    until(lambda: len(older.rows()) == 3 and older.rows()[2][2], 30)
    assert older.rows()[2][:2] == (4, "three.png") and older.told(4)["said"] == PASS
    assert (older.root / "3").read_bytes() == b"half a pict" and (older.root / "4").read_bytes() == shade(THREE)


# ------------------------------------------------------------------ an older live file that knows fewer skipped photos

@both_ways
def test_a_skipped_photo_gets_no_number_that_the_record_knows(older, how):  # noqa: F811
    older.live(admitted=False)
    assert carried.idle(30)
    older.keep()

    def skipped():
        with decision_records.connection(store.v2_dir(older.part.project)) as db:
            return [(identifier.rsplit("-", 1)[1].lstrip("0"), json.loads(body)["name"]) for identifier, body in db.execute(
                "select id,body from mes.decisions where id like ? order by id", (older.name + "-skip-%",))]
    older.drop("same.png", 120)
    until(lambda: len(skipped()) == 1, 40)
    older.drop("same2.png", 120)
    until(lambda: len(skipped()) == 2, 40)
    (older.plant.place / "cam1" / "same2.png").unlink()
    older.comes_back(how)
    until(lambda: len(skipped()) == 3, 40)
    assert skipped() == [("1", "same.png"), ("2", "same2.png"), ("3", "same.png")]
    older.drop("three.png", THREE)
    until(lambda: any(row[1] == "three.png" and row[2] for row in older.rows()), 40)
    assert older.client.get(older.run).json()["state"] == "running" and older.root in inspection._workers
    assert older.client.get(older.run).json()["duplicateFrames"]["skipped"] == 3


# ------------------------------------------------------------------ R364: a pass that somebody else gives leaves nobody without the question

def at_home(older, client):  # noqa: F811
    project, = [item for item in client.get("/api/v2/home").raise_for_status().json()["items"]
                if older.part.base.endswith("/" + item["projectId"])]
    return project["reviewCount"]


def asked(older, client, run):  # noqa: F811
    """What a person is told of an inspection: its summary on its page, in the list and on the first page, whether the photo is
    in the list of what waits and in that of the passes, whether the page offers it to them, and whether it is in their list."""
    base = older.part.base
    page = client.get(run).raise_for_status().json()
    listed, = [item for item in client.get(base + "/inspections").json()["items"] if item["id"] == run_id(run)]
    assert {key: page.get(key) for key in ("counts", "reviewCount", "othersRejectCount")} == {
        key: listed.get(key) for key in ("counts", "reviewCount", "othersRejectCount")}
    waits, passed = (client.get(run + "/photos", params=dict(verdict=word, current=True)).json() for word in ("REVIEW", "OK"))
    assert (waits["total"], passed["total"]) == (len(waits["items"]), len(passed["items"]))
    row, = client.get(run + "/photos").json()["items"]
    today = [item for item in client.get(base + "/review").raise_for_status().json()["items"] if item.get("run") == run_id(run)]
    return dict(counts=page["counts"], waiting=page["reviewCount"], others=page.get("othersRejectCount"), home=at_home(older, client),
                lists=(len(waits["items"]), len(passed["items"])), own=row.get("rejectIsOwn", False), today=len(today))


@pytest.mark.parametrize("how", ("another picture", "deleted"))
def test_a_held_pass_waits_for_the_author_of_the_reject(older, how):  # noqa: F811
    member = second(older)
    older.folder(completed=how == "deleted")
    rejected(older, member)
    if how == "deleted":
        deleted(older.client, older.run)
        assert carried.idle(30)
    else:
        another_picture(older)
    before = at_home(older, older.client)
    _, run = again(older, TWO)
    answer(older.client, run, "OK").raise_for_status()
    assert carried.idle(30) and said_of(older, run) == (REVIEW, "REVIEW")
    manager, author = asked(older, older.client, run), asked(older, member, run)
    for told in (manager, author):   # a re-check for everybody, and nobody reads a pass anywhere
        assert (told["counts"], told["waiting"], told["lists"]) == ({"REVIEW": 1}, 1, (1, 0)), told
    assert (manager["others"], manager["own"], manager["today"]) == (1, False, 0)
    assert (author["others"], author["own"], author["today"]) == (None, True, 1)
    row, = older.client.get(run + "/photos").json()["items"]
    assert "불합격을 판정한 사람" in row["handoutStop"]["message"]   # by the role, and by no name
    assert "member" not in row["handoutStop"]["message"]
    assert manager["home"] == before + 1
    answer(member, run, "OK").raise_for_status()
    assert carried.idle(30) and said_of(older, run) == (PASS, "OK")
    for client in (older.client, member):
        told = asked(older, client, run)
        assert (told["counts"], told["waiting"], told["others"], told["lists"], told["own"], told["today"]) == (
            {"OK": 1}, 0, None, (0, 1), False, 0), told
