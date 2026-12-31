"""After a restore nothing is raised to a pass before a person has decided it, whatever the clock says (rulings of 2026-12-24).

Every case is a real backup, restore and start. ``held_by_receiver`` says what the two kinds of receivers hold: one that
follows the highest ``noticeRevision``, and one that only drops the delivery numbers it knows."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tarfile
import threading
import time
from types import SimpleNamespace

from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
import pytest

from backend import team_restore
from backend.api.v2 import decision_records, inspection, notice_follow, restored_passes
from backend.api.v2.errors import ApiV2Error
from backend.team_server import make_app
from backend.tests import test_crosscheck_verdict as stand
from backend.tests.test_api_v2 import png
from backend.tests.test_carried_decisions import run_id
from backend.tests.test_crosscheck_paths import publish
from backend.tests.test_crosscheck_verdict import held_pass, model_pass, stand_in, stored_evaluation_pass, terminal  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401  (fixture)
from backend.tests.test_notice_follow_2026_12_23 import announced, drain, told
from backend.tests.test_one_verdict_at_every_exit import (
    PASS, REJECT, REVIEW, Case, answer_region, followed,
)
from backend.tests.test_record_recovery_2026_12_23 import spoil
from backend.tests.test_restore_followup import (  # noqa: F401  (fixtures)
    ROOT, held_by_receiver, isolated, receiver, restored_elsewhere, said_by_a_person, store_of, tried_again, two_projects,
    until, waiting_pass,
)
from backend.tests.test_review_verdict_fixes_2026_12_18 import other_photo
from backend.tests.test_team_restore_photos import replace_member
from backend.tests.test_team_server import ORIGIN, login, team  # noqa: F401  (fixture)
from backend.tests.test_waiting_pass_outputs_2026_12_22 import percent, second_person

SENTENCE = ("복원 전의 사진이나 복원 뒤 첫 검사 때 입력 폴더에 있던 사진 1건이 합격이나 분류 결과로 읽히지만 통보를 보류했습니다. "
            "백업 뒤에 원래 서버가 이 부품을 불합격이나 다른 종류로 통보했을 수 있습니다. 사진을 사람이 다시 판정하면 그 판정을 통보합니다.")


@pytest.fixture
def case(reviewers, monkeypatch, tmp_path_factory):  # noqa: F811
    monkeypatch.setattr(notice_follow, "ROLL_SECONDS", 0)   # what was told is compared at every step
    made = Case(reviewers, monkeypatch)
    made.folder = tmp_path_factory.mktemp("elsewhere")
    return made


def passed_by_a_person(case):
    case.record_id = case.by_person().id


def backed_up(case):
    team_restore.backup(Path(case.project["project_dir"]).parent.parent, case.folder / "backup.tar.gz")


def rejected_since(case):
    """The original server goes on: a person rejects the photo, and the receiver is told."""
    said_by_a_person(case, REJECT)
    tried_again(case)
    assert all(held_by_receiver(case, **kind) == REJECT for kind in KINDS)


KINDS = (dict(revisions=False), dict(numbers=False), dict())   # drops known numbers, follows the revision, does both


def restored(case):
    """The restored server, and both people of the project signed in there. From here on the case is there."""
    source, before = Path(case.project["project_dir"]).parent.parent, len(case.receiver.sent)
    restored_elsewhere(case, case.folder / "backup.tar.gz", case.folder / "restored")
    case.project = decision_records._manifest(case.receiver.directory)
    case.monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(case.folder / "restored/state"))   # as the service sets it
    app = make_app(case.folder / "restored", source / "dist", ORIGIN)
    case.api, case.other = TestClient(app, base_url=ORIGIN), TestClient(app, base_url=ORIGIN)
    for client, name in ((case.api, "admin"), (case.other, "member")):
        client.headers.update(login(client, name))
    tried_again(case)
    return before


def numbered(case):
    with decision_records.connection(case.receiver.directory) as db:
        assert not db.execute("select count(*) from mes.outbox").fetchone()[0]
        return decision_records._notice_revision(db, case.id)


def held(case):
    return case.api.get(case.base + "/operations-status").raise_for_status().json()["restoredPasses"]


def held_names(case):
    return sorted(item["name"] for item in held(case)["items"])


def is_held(case, name="part.png"):
    assert held(case) == dict(count=1, reason="restored_pass_held", message=SENTENCE,
                              items=[dict(decisionId=case.id, name=name, line=False, run=run_id(case.run), photoId=int(case.id.rsplit("-", 1)[1]))])


def since(case, before):
    return [n["verdict"] for n in case.receiver.sent[before:] if n.get("decisionId") == case.id]


# ------------------------------------------------------------------------------------------------ rule A

@pytest.mark.parametrize("arrived", (False, True), ids=("the re-check waits", "the re-check arrived"))
def test_a_re_check_of_the_backup_that_reads_as_a_pass_is_held(arrived, case):
    """The pass was held back for a second person and the receiver was told so. The check was switched off again just
    before the backup."""
    passed_by_a_person(case)
    case.receiver.status = 204
    drain(case)
    case.receiver.status = 204 if arrived else 503
    percent(case.api, case.base, 100)
    drain(case)
    assert told(case)[-1] == REVIEW
    percent(case.api, case.base, 0)
    backed_up(case)
    with tarfile.open(case.folder / "backup.tar.gz") as tar:
        (case.folder / "look").mkdir()
        name, = (item.name for item in tar if item.name.endswith("v2/" + decision_records.FILE))
        (case.folder / "look/ledger").write_bytes(tar.extractfile(name).read())
    with closing(sqlite3.connect(case.folder / "look/ledger")) as db:
        revision, = db.execute("select revision from decision_revisions where id=?", (case.id,)).fetchone()
        assert db.execute("select count(*) from outbox").fetchone()[0] == (0 if arrived else 1)
    rejected_since(case)

    before = restored(case)
    assert since(case, before) == []
    is_held(case)
    assert numbered(case) == revision, "it got a new revision"
    if not arrived:
        assert case.receiver.attempts()[-1][3] == restored_passes.HELD
    for blind in (False, True):   # neither a setting nor a start releases it
        percent(case.api, case.base, 0, secondCheckBlind=blind)
        _restart(case.project)
        drain(case)
    with decision_records.connection(case.receiver.directory) as db:   # nor the first start of a version that counts anew
        db.execute("delete from mes.notice_changes")
        db.execute("delete from mes.notice_change_items")
    notice_follow._seen.clear()
    _restart(case.project, upgrade=True)
    drain(case)
    with decision_records.connection(case.receiver.directory) as db:
        assert sorted(db.execute("select change,done,standing from mes.notice_changes")) == sorted(
            (name, 1, 0) for name in notice_follow.CHANGES)
    assert since(case, before) == [] and numbered(case) == revision
    is_held(case)
    assert all(held_by_receiver(case, **kind) == REJECT for kind in KINDS)


def test_a_told_pass_that_ends_and_stands_again_without_a_person_is_told_as_the_re_check_only(case):
    passed_by_a_person(case)
    announced(case)
    backed_up(case)
    rejected_since(case)
    between = max(n["noticeRevision"] for n in case.receiver.sent if n.get("decisionId") == case.id)
    before = restored(case)
    assert since(case, before) == [] and held(case) is None, "nothing changed: the receiver was told this pass"
    percent(case.api, case.base, 100)
    drain(case)
    assert since(case, before) == [REVIEW] and case.receiver.sent[-1]["noticeRevision"] > between
    assert held(case) is None
    percent(case.api, case.base, 0)
    drain(case)
    assert since(case, before) == [REVIEW]
    is_held(case)
    percent(case.api, case.base, 100)   # it reads no pass any more: off the list, and the receiver holds the re-check
    drain(case)
    assert since(case, before) == [REVIEW] and held(case) is None
    percent(case.api, case.base, 0)
    drain(case)
    assert since(case, before) == [REVIEW]
    is_held(case)
    assert all(held_by_receiver(case, **kind) == REVIEW for kind in KINDS)


@pytest.mark.parametrize("people", ("one person", "two people", "the second of two"))
def test_a_person_who_decides_a_held_record_ends_the_hold(people, case):
    passed_by_a_person(case)
    announced(case)
    backed_up(case)
    rejected_since(case)
    between = max(n["noticeRevision"] for n in case.receiver.sent if n.get("decisionId") == case.id)
    before = restored(case)
    percent(case.api, case.base, 100)
    drain(case)
    percent(case.api, case.base, 0)
    drain(case)
    is_held(case)
    if people != "one person":
        percent(case.api, case.base, 100)
        drain(case)
    if people != "the second of two":
        said_by_a_person(case, PASS)
        drain(case)
    if people != "one person":
        assert since(case, before)[-1] == REVIEW and PASS not in since(case, before)
        second_person(case.other, case.base, case.run)
        drain(case)
    assert since(case, before)[-1] == PASS and since(case, before).count(PASS) == 1
    assert held(case) is None
    assert case.receiver.sent[-1]["noticeRevision"] > between
    assert case.receiver.numbers[-1] not in case.receiver.numbers[:-1]
    assert all(held_by_receiver(case, **kind) == PASS for kind in KINDS)
    percent(case.api, case.base, 100)   # and from now on it is told like any other
    drain(case)
    percent(case.api, case.base, 0)
    drain(case)
    assert held(case) is None and since(case, before)[-1] == PASS


def test_taking_a_word_of_the_backup_back_is_no_decision(case):
    """The person takes back the pass, and then their taking back is all that was said here: a re-check. An undo alone
    lets no pass out."""
    passed_by_a_person(case)
    announced(case)
    backed_up(case)
    before = restored(case)
    photo, = case.api.get(case.run + "/photos").raise_for_status().json()["items"]
    from backend.tests.test_one_verdict_at_every_exit import _undo
    _undo(case.api, case, photo["decisionRevision"])
    drain(case)
    assert since(case, before) == [REVIEW]
    with decision_records.connection(case.receiver.directory) as db:
        body, = db.execute("select body from mes.decisions where id=?", (case.id,)).fetchone()
        assert restored_passes.waits(db, case.id, body)


def test_an_answer_to_a_region_does_not_release_a_pass_of_an_earlier_version(case):
    """An earlier version kept a decision with the photo only. The answer to the region gives it its first row, with the
    person and the time of then."""
    case.by_person_with_region()
    case.record_id = case.id
    with inspection.connection(case.root) as db:
        db.execute("delete from decisions")
        db.execute("delete from decision_actions")
        db.commit()
    case.record(lambda row: row.update(overrideHistory=[]))
    followed(case)
    drain(case)
    assert told(case)[-1:] == [REVIEW], "a pass without a history names nobody and waits for a person"
    backed_up(case)
    rejected_since(case)
    before = restored(case)
    assert since(case, before) == [REVIEW]
    answer_region(case, case.other, "dismiss")
    drain(case)
    with decision_records.connection(case.receiver.directory) as db:
        body, = db.execute("select body from mes.decisions where id=?", (case.id,)).fetchone()
        assert json.loads(body)["overrideHistory"][0]["act"]["unverified"], "it got its first row"
        assert restored_passes.waits(db, case.id, body)
    for value in (100, 0):   # it ends and stands again without a person
        percent(case.api, case.base, value)
        drain(case)
    assert PASS not in since(case, before)
    is_held(case)


def test_an_agreement_ends_the_hold_only_while_it_stands(case):
    """Two people passed the photo before the backup, or the second one agrees after the restore. ``announce`` without a
    word is what taking the agreement back calls."""
    passed_by_a_person(case)
    announced(case)
    backed_up(case)
    rejected_since(case)
    before = restored(case)
    percent(case.api, case.base, 100)
    drain(case)
    second_person(case.other, case.base, case.run)
    drain(case)
    assert since(case, before) == [REVIEW, PASS] and held(case) is None
    percent(case.api, case.base, 0)
    decision_records.announce(case.receiver.directory, case.id)
    drain(case)
    assert since(case, before) == [REVIEW, PASS]
    is_held(case)


def test_an_agreement_that_was_not_stored_releases_nothing(case, monkeypatch):
    """A step between the notice of the agreement and its commit fails (a full disk, an inspection that is compared)."""
    passed_by_a_person(case)
    announced(case)
    backed_up(case)
    rejected_since(case)
    before = restored(case)
    percent(case.api, case.base, 100)
    drain(case)

    def fails(*args, **kwargs):
        raise ApiV2Error(503, "not_now", "stopped")

    row, = case.other.get(case.run + "/photos").raise_for_status().json()["items"]
    summary = case.other.get(case.run).raise_for_status().json()
    with monkeypatch.context() as broken:
        broken.setattr(inspection, "answer_place", fails)
        answer = stand.decide(case.other, case.run, summary, 1, "OK", row["decisionRevision"], visibleMs=600,
                              override=row["verdict"] != "REVIEW")
    assert answer.status_code == 503, answer.text
    drain(case)
    assert PASS not in since(case, before)
    percent(case.api, case.base, 0)
    drain(case)
    assert PASS not in since(case, before)
    is_held(case)


@pytest.mark.parametrize("of_the_backup", (True, False), ids=("restored", "ordinary"))
def test_an_agreement_that_is_stored_is_told_once(of_the_backup, case):
    before = 0
    if of_the_backup:
        passed_by_a_person(case)
        announced(case)
        backed_up(case)
        before = restored(case)
        percent(case.api, case.base, 100)
    else:
        percent(case.api, case.base, 100)
        passed_by_a_person(case)
    drain(case)
    assert since(case, before) == [REVIEW]
    second_person(case.other, case.base, case.run)
    with decision_records.connection(case.receiver.directory) as db:
        queued, = db.execute("select count(*) from mes.outbox").fetchone()
    drain(case)
    assert since(case, before) == [REVIEW, PASS]
    assert of_the_backup or queued == 1, "an ordinary agreement queues no second notice"


def test_what_a_person_said_on_a_line_record_ends_the_hold_only_while_it_stands(case):
    passed_by_a_person(case)
    backed_up(case)
    restored(case)
    said = [dict(actor="one", at="2026-06-03T01:01:02+00:00", revision=1, decision="OK", previous=None, secondCheck="pending",
                 act=dict(kind="decide", verdict="OK", pending=True))]
    since_then = [dict(actor="two", at="2026-06-04T01:01:02+00:00", revision=2, decision="OK", previous="OK",
                       secondCheck="agreed", act=dict(kind="agree", target=1, verdict="OK")),
                  dict(actor="two", at="2026-06-05T01:01:02+00:00", revision=3, decision=None, previous="OK", event="undo",
                       act=dict(kind="undo", target=2))]
    decided = dict(actor="two", at="2026-06-06T01:01:02+00:00", revision=4, decision="OK", previous=None,
                   act=dict(kind="decide", verdict="OK"))
    with decision_records.connection(case.receiver.directory) as db:
        db.execute("insert into mes.restored_records(id,said) values('line',?)",
                   (json.dumps([[entry["actor"], entry["at"]] for entry in said]),))

        def waits(*more):
            return restored_passes.waits(db, "line", json.dumps(dict(source="api", overrideHistory=[*said, *more])))

        assert waits() and not waits(since_then[0]) and waits(*since_then) and not waits(*since_then, decided)


@pytest.mark.parametrize("source", ("run", "api"))
def test_only_a_decision_of_a_person_that_a_version_wrote_ends_the_hold(source, case):
    """Beside a person's decision: the reject that a start writes for nobody (``record_recovery``, and its older form on a
    line record), and entries that no version wrote (``history_entries``)."""
    passed_by_a_person(case)
    backed_up(case)
    restored(case)
    whole = dict(actor="two", at="2026-06-04T01:01:02+00:00", revision=1, decision="OK", previous=None,
                 act=dict(kind="decide", verdict="OK"), **(dict(event="decision", pid=7) if source == "run" else {}))
    reject = dict(whole, actor=None, decision="NG", act=dict(kind="decide", verdict="NG"))
    with decision_records.connection(case.receiver.directory) as db:
        db.execute("insert into mes.restored_records(id,said) values('other','[]')")

        def waits(entry):
            return restored_passes.waits(db, "other", json.dumps(dict(source=source, rowId=7, verdict="합격", overrideHistory=[entry])))

        assert not waits(whole)
        assert waits(reject) and waits(dict(reject, event="decision"))
        for odd in (dict(actor=" "), dict(actor=["two"]), dict(at="yesterday"), dict(revision=2), dict(revision="1"),
                    dict(event="unreadable"), dict(act=dict(kind="decide")), dict(act="decide")):
            assert waits(dict(whole, **odd)), odd


def test_a_restored_project_without_an_address_is_not_waited_for(case):
    """``unstarted`` keeps a project whose ledger is back from starting until the receivers got their corrections. A
    restored one has no address to send them to before a person enters it."""
    passed_by_a_person(case)
    announced(case)
    assert not notice_follow.corrected(case.receiver.directory)
    with decision_records.connection(case.receiver.directory) as db:
        db.execute("update mes.hook set url=null,secret=null")
    assert notice_follow.corrected(case.receiver.directory)


@pytest.mark.usefixtures("opened_release")
def test_an_inspection_made_after_the_restore_is_told_as_ever(case):
    passed_by_a_person(case)
    announced(case)
    of_the_backup = case.id
    backed_up(case)
    restored(case)
    stand._STORED_EVALUATION_PASSES["on"] = True
    stand_in(case.monkeypatch, model_pass)
    case.run = other_photo(case.api, case.base, 5)
    terminal(case.api, case.run)
    case.record_id = case.id
    drain(case)
    assert told(case) == [PASS], "the model's own"
    stand._STORED_EVALUATION_PASSES["on"] = False
    stand_in(case.monkeypatch, held_pass)
    case.run = other_photo(case.api, case.base, 6)
    terminal(case.api, case.run)
    case.record_id = case.id
    said_by_a_person(case, PASS)
    drain(case)
    first = len(told(case))
    for value in (100, 0):   # it ends and stands again without a person, like the one of the backup
        percent(case.api, case.base, value)
        drain(case)
    assert told(case)[-1:] + told(case)[first:] == [PASS, REVIEW, PASS]
    assert [item["decisionId"] for item in held(case)["items"]] == [of_the_backup]


def test_a_record_that_is_written_again_from_its_inspection_after_the_restore_is_held(case):
    passed_by_a_person(case)
    announced(case)
    spoil(case.project, case.id)
    backed_up(case)
    _restart(case.project)   # the original server writes it again, and goes on
    drain(case)
    rejected_since(case)
    before = restored(case)
    assert since(case, before) == []
    is_held(case)
    assert all(held_by_receiver(case, **kind) == REJECT for kind in KINDS)


class Live(Case):
    """A live inspection that finds good parts. ``number``: the photo of it that the case is about."""
    number = 1

    @property
    def id(self):
        return f"{run_id(self.run)}-{self.number}"

    @property
    def first(self):
        """The number of the first photo that arrives after the restore."""
        with decision_records.connection(self.receiver.directory) as db:
            return restored_passes.first_photo(db, run_id(self.run))

    def arrives(self, name, dot, number, judged=True):
        publish(self.inbox / name, png(dot=dot))
        self.number = self.record_id = None
        until(lambda: any(row["name"] == name for row in self.photos()))
        self.number = next(row["id"] for row in self.photos() if row["name"] == name)
        assert self.number == number
        self.record_id = self.id
        if judged:
            until(lambda: any(row["name"] == name and row["result"] for row in self.photos()))
            drain(self)

    def photos(self):
        folder = self.receiver.directory / "inspections" / run_id(self.run)
        with closing(sqlite3.connect(folder / "run.sqlite")) as db:
            return [dict(id=pid, name=name, result=result) for pid, name, result in db.execute("select id,name,result from photos")]

    def rejected_by_a_person(self):
        """The original server goes on: a person rejects this part, and the receiver is told."""
        photo, = [row for row in self.api.get(self.run + "/photos").raise_for_status().json()["items"] if row["id"] == self.number]
        stand.decide(self.api, self.run, self.api.get(self.run).json(), self.number, "NG", photo["decisionRevision"],
                     override=True).raise_for_status()
        drain(self)
        assert held_by_receiver(self) == REJECT

    def ends(self):
        self.api.post(self.run + "/cancel").raise_for_status()
        until(lambda: not inspection._workers)


@pytest.fixture
def live(reviewers, monkeypatch, tmp_path_factory):  # noqa: F811
    monkeypatch.setattr(notice_follow, "ROLL_SECONDS", 0)
    made = Live(reviewers, monkeypatch)
    made.folder, made.inbox = tmp_path_factory.mktemp("elsewhere"), tmp_path_factory.mktemp("inbox")
    made.other_inbox = tmp_path_factory.mktemp("other-inbox")
    config = made.folder / "folders.json"
    config.write_text(json.dumps({"input": {"cam": str(made.inbox), "cam2": str(made.other_inbox)}, "output": {}}), encoding="utf-8")
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(config))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", os.pathsep.join((str(made.inbox), str(made.other_inbox))))
    monkeypatch.setattr(inspection, "load_watch_model", lambda request, project, recipe: object())
    stand._STORED_EVALUATION_PASSES["on"] = True
    made.busy, made.free = threading.Event(), threading.Event()

    def judged(name):
        if name == "waits.png" and not made.free.is_set():   # the model is at work when the backup is made
            made.busy.set()
            made.free.wait(60)
        return model_pass(name)

    stand_in(monkeypatch, judged)
    started = made.api.post(made.base + "/models/model/inspections/watch",
                             json=dict(folder="cam", quietSeconds=.1, publication="rename"))
    assert started.status_code == 202, started.text
    made.run = f"{made.base}/inspections/{started.json()['id']}"
    yield made
    made.free.set()
    made.api.post(made.run + "/cancel")
    until(lambda: not inspection._workers)


def resumed(live):
    """The restored server, on which a person starts the inspection again."""
    before = restored(live)
    answer = live.api.post(live.run + "/watch/resume")
    assert answer.status_code == 200, answer.text

    def looked():
        with decision_records.connection(live.receiver.directory) as db:
            return db.execute("select 1 from mes.restored_folders").fetchone()

    until(looked)   # what arrives from now on is new
    return before


@pytest.mark.usefixtures("opened_release")
def test_a_photo_that_was_not_judged_yet_in_the_backup_is_held(live):
    live.arrives("first.png", 1, 1)
    assert told(live) == [PASS]
    live.arrives("waits.png", 2, 2, judged=False)
    assert live.busy.wait(20)
    backed_up(live)
    live.free.set()
    until(lambda: all(row["result"] for row in live.photos()))
    drain(live)
    assert told(live) == [PASS]
    live.rejected_by_a_person()
    live.ends()
    before = resumed(live)
    until(lambda: all(row["result"] for row in live.photos()))
    drain(live)
    assert since(live, before) == []
    is_held(live, "waits.png")
    assert all(held_by_receiver(live, **kind) == REJECT for kind in KINDS)


@pytest.mark.usefixtures("opened_release")
def test_a_photo_that_arrives_after_the_restore_gets_a_number_the_original_server_never_used(live):
    live.arrives("first.png", 1, 1)
    backed_up(live)
    live.arrives("second.png", 2, 2)
    live.rejected_by_a_person()
    live.ends()
    second = live.id
    (live.inbox / "second.png").unlink()   # the parts of the time in between are kept out (docs/deploy.md)
    before = resumed(live)
    live.arrives("other.png", 3, live.first)
    assert since(live, before) == [PASS] and held(live) is None
    live.arrives("next.png", 4, live.first + 1)
    assert since(live, before) == [PASS]
    assert second not in [notice.get("decisionId") for notice in live.receiver.sent[before:]]
    live.number = 2
    assert all(held_by_receiver(live, **kind) == REJECT for kind in KINDS)
    page = live.api.get(live.run + "/photos").raise_for_status().json()["items"]
    assert [row["id"] for row in page] == [1, live.first, live.first + 1]
    assert live.api.get(live.run).json()["processed"] == 3


@pytest.mark.usefixtures("opened_release")
def test_what_lies_in_the_folder_at_the_first_look_waits_for_a_person_and_what_arrives_later_does_not(live):
    """``second.png`` stayed in the folder, ``between.png`` came after the restore: the original server can have judged both.
    The folder is copied to the new machine before the first start, so every file there is newer than the restore."""
    live.arrives("first.png", 1, 1)
    backed_up(live)
    live.arrives("second.png", 2, 2)
    live.rejected_by_a_person()
    live.ends()
    before = restored(live)
    publish(live.inbox / "between.png", png(dot=3))
    kept = {path.name: path.read_bytes() for path in live.inbox.iterdir()}
    for name, data in kept.items():
        (live.inbox / name).unlink()
        publish(live.inbox / name, data)
    live.api.post(live.run + "/watch/resume").raise_for_status()
    until(lambda: {row["name"] for row in live.photos() if row["result"]} == {"first.png", "second.png", "between.png"})
    drain(live)
    ids = {row["name"]: row["id"] for row in live.photos()}
    assert min(ids["second.png"], ids["between.png"]) >= live.first > 10**12
    assert held_names(live) == ["between.png", "second.png"]
    assert not [n for n in live.receiver.sent[before:] if n.get("verdict") == PASS]
    live.arrives("other.png", 4, max(ids.values()) + 1)
    assert since(live, before) == [PASS], "a file that came after the first look"
    live.number = ids["second.png"]
    live.rejected_by_a_person()
    assert since(live, before) == [REJECT] and held_names(live) == ["between.png"]


@pytest.mark.usefixtures("opened_release")
def test_each_folder_is_held_once_and_in_every_later_inspection_of_it(live):
    """The second folder is looked into for the first time when the first one has been in use for long."""
    live.arrives("first.png", 1, 1)
    live.ends()
    backed_up(live)
    before = restored(live)

    def inspected(folder):
        started = live.api.post(live.base + "/models/model/inspections/folder", json=dict(folder=folder))
        assert started.status_code == 202, started.text
        live.run = f"{live.base}/inspections/{started.json()['id']}"
        terminal(live.api, live.run)
        drain(live)
        verdicts = {}
        for row in live.photos():
            live.number = row["id"]
            verdicts[row["name"]] = since(live, before)
        return verdicts

    assert inspected("cam") == {"first.png": []}
    publish(live.other_inbox / "lay.png", png(dot=5))
    assert inspected("cam2") == {"lay.png": []}
    assert held_names(live) == ["first.png", "lay.png"]
    publish(live.other_inbox / "new.png", png(dot=6))
    assert inspected("cam2") == {"lay.png": [], "new.png": [PASS]}
    publish(live.inbox / "later.png", png(dot=7))
    assert inspected("cam") == {"first.png": [], "later.png": [PASS]}


def test_the_first_look_asks_no_clock_and_another_folder_under_the_name_is_a_new_one(two_projects, tmp_path):  # noqa: F811
    source, pid, _, _ = two_projects
    folder = tmp_path / "input"
    folder.mkdir()
    (folder / "a.png").write_bytes(b"a")

    def lying(root):
        fd = os.open(folder, os.O_RDONLY)
        try:
            with decision_records.connection(store_of(root, pid)) as db:
                return restored_passes.lying(db, "cam", fd)
        finally:
            os.close(fd)

    assert lying(source) == 0, "a project that was never restored"
    team_restore.backup(source, tmp_path / "backup.tar.gz")
    team_restore.restore(tmp_path / "restored", tmp_path / "backup.tar.gz")
    first = lying(tmp_path / "restored")
    assert first == max((folder / "a.png").stat().st_ctime_ns, folder.stat().st_ctime_ns)
    time.sleep(.05)
    (folder / "b.png").write_bytes(b"b")
    assert lying(tmp_path / "restored") == first < (folder / "b.png").stat().st_ctime_ns
    folder.rename(tmp_path / "away")
    folder.mkdir()
    (folder / "c.png").write_bytes(b"c")
    assert lying(tmp_path / "restored") >= (folder / "c.png").stat().st_ctime_ns


def test_another_volume_mounted_at_the_same_place_is_a_new_folder(two_projects, tmp_path, monkeypatch):  # noqa: F811
    """The top folder of every volume has the same file number, so the folder here stays and only its file system changes."""
    source, pid, _, _ = two_projects
    folder = tmp_path / "input"
    folder.mkdir()
    (folder / "a.png").write_bytes(b"a")
    team_restore.backup(source, tmp_path / "backup.tar.gz")
    team_restore.restore(tmp_path / "restored", tmp_path / "backup.tar.gz")

    def lying(volume):
        fd = os.open(folder, os.O_RDONLY)
        try:
            with monkeypatch.context() as mounted, decision_records.connection(store_of(tmp_path / "restored", pid)) as db:
                mounted.setattr(restored_passes.os, "fstatvfs", lambda _: SimpleNamespace(f_fsid=volume))
                return restored_passes.lying(db, "cam", fd)
        finally:
            os.close(fd)

    first = lying(1)
    time.sleep(.05)
    (folder / "b.png").write_bytes(b"b")
    changed = (folder / "b.png").stat().st_ctime_ns
    assert lying(1) == first < changed, "the same volume: the stored answer"
    assert lying(2) >= changed, "another volume is looked at anew"
    assert lying(1) == first, "the first volume again"
    assert lying(0) >= changed and lying(0) == lying(0), "a file system without a number is one volume"


class Mounted:
    """The number of the file system of every folder (``f_fsid``), how often the first look walked through a folder, how
    many listings began, and how often a watch loaded its model."""

    def __init__(self, monkeypatch):
        self.volume, self.walks, self.rounds, self.loads = 1, 0, 0, 0
        walk, listing = os.fwalk, inspection.watch.scan

        def walked(*args, **kwargs):
            self.walks += "lying" in getattr(kwargs.get("onerror"), "__qualname__", "")
            return walk(*args, **kwargs)

        def listed(*args, **kwargs):
            self.rounds += 1
            return listing(*args, **kwargs)

        def loaded(request, project, recipe):
            self.loads += 1
            return object()

        monkeypatch.setattr(restored_passes.os, "fstatvfs", lambda _: SimpleNamespace(f_fsid=self.volume))
        monkeypatch.setattr(restored_passes.os, "fwalk", walked)
        monkeypatch.setattr(inspection.watch, "scan", listed)
        monkeypatch.setattr(inspection, "load_watch_model", loaded)

    def goes_on(self):
        """Three more rounds begin, so at least two are complete."""
        reached = self.rounds + 3
        until(lambda: self.rounds >= reached)


def running_after_the_restore(live):
    """A restored project whose watch runs on the first volume and has told the pass of a part that arrived there."""
    live.arrives("first.png", 1, 1)
    backed_up(live)
    live.ends()
    mounted = Mounted(live.monkeypatch)
    before = resumed(live)
    live.arrives("other.png", 2, live.first)
    assert since(live, before) == [PASS]
    return mounted, before


@pytest.mark.usefixtures("opened_release")
def test_a_volume_exchanged_under_a_running_watch_is_a_new_folder(live, caplog):
    """The rounds wait in a pause while the volume is exchanged, so none sees the file on the first volume."""
    mounted, before = running_after_the_restore(live)
    mounted.goes_on()
    assert mounted.walks == 1, "the folder is walked once, not in every round"
    live.api.post(live.run + "/watch/pause").raise_for_status()
    publish(live.inbox / "lay.png", png(dot=3))
    mounted.volume = 2
    live.api.post(live.run + "/watch/resume").raise_for_status()
    until(lambda: any(row["name"] == "lay.png" and row["result"] for row in live.photos()))
    drain(live)
    live.number = live.first + 1
    assert since(live, before) == [] and held_names(live) == ["lay.png"]
    live.arrives("new.png", 4, live.first + 2)
    assert since(live, before) == [PASS] and held_names(live) == ["lay.png"]
    mounted.goes_on()
    assert (mounted.walks, mounted.loads) == (2, 1), "one more walk, by the same worker"
    said = [record.getMessage() for record in caplog.records if "input folder" in record.getMessage()]
    assert len(said) == 1 and "The input folder cam is not" in said[0]
    assert str(live.inbox) not in said[0] and "/" not in said[0]


@pytest.mark.usefixtures("opened_release")
def test_a_volume_that_cannot_be_read_under_a_running_watch_is_asked_again_in_the_next_round(live):
    mounted, before = running_after_the_restore(live)
    looked, unreadable = restored_passes.lying, True
    live.monkeypatch.setattr(restored_passes, "lying", lambda *args: None if unreadable else looked(*args))
    live.arrives("unknown.png", 3, live.first + 1)
    assert since(live, before) == [] and held_names(live) == ["unknown.png"], "nobody knows whether it lay there"
    mounted.goes_on()
    unreadable = False
    mounted.goes_on()
    live.arrives("new.png", 4, live.first + 2)
    assert since(live, before) == [PASS] and held_names(live) == ["unknown.png"]


def test_a_watch_of_a_project_that_was_never_restored_does_not_ask_for_the_first_look(live):
    asked, listing = [], inspection.watch.scan
    live.monkeypatch.setattr(restored_passes.os, "fstatvfs", lambda _: asked.append("the file system") or SimpleNamespace(f_fsid=1))

    def listed(root, db, *args, **kwargs):
        asked.append("listing")
        db.set_trace_callback(asked.append)
        return listing(root, db, *args, **kwargs)

    live.monkeypatch.setattr(inspection.watch, "scan", listed)
    until(lambda: "listing" in asked)
    live.arrives("first.png", 1, 1)
    settled = len(asked)   # the notice of the photo asks for the lowest revision
    assert any("restored_runs" in entry for entry in asked)  # once a photo needs a number
    until(lambda: asked[settled:].count("listing") >= 3)
    assert not [entry for entry in asked[settled:] if "restored_folders" in entry or "restored_revision" in entry]
    assert "the file system" not in asked


def test_an_inspection_whose_file_is_damaged_halfway_keeps_what_was_read(tmp_path):
    path = tmp_path / "half" / "run.sqlite"
    path.parent.mkdir()
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("create table photos(id integer primary key,name text,result text,decision text,reviewer text,reviewedAt text)")
        db.executemany("insert into photos(name) values(?)", (("x" * 400,) for _ in range(500)))
        size, pages = db.execute("pragma page_size").fetchone()[0], db.execute("pragma page_count").fetchone()[0]
    with path.open("r+b") as stream:
        stream.seek(size * (pages // 2))
        stream.write(b"\xff" * size)
    with closing(sqlite3.connect(tmp_path / "ledger")) as db:
        db.execute("create table decisions(id text primary key,at text,body text)")
        restored_passes.mark(db, [path])
        marked = [int(row[0].removeprefix("half-")) for row in db.execute("select id from restored_records")]
        assert 0 < len(marked) < 500 and sorted(marked) == list(range(1, len(marked) + 1))
        (name, first), = db.execute("select id,first from restored_runs")
        assert name == "half" and first > max(time.time() * 1000, len(marked)) and first < 2**53


def test_a_second_restore_goes_on_above_the_numbers_of_the_first(live, tmp_path):
    live.arrives("first.png", 1, 1)
    backed_up(live)
    live.ends()
    resumed(live)
    first = live.first
    live.ends()
    team_restore.backup(live.folder / "restored", tmp_path / "again.tar.gz")
    team_restore.restore(tmp_path / "again", tmp_path / "again.tar.gz")
    directory = tmp_path / "again" / live.receiver.directory.relative_to(live.folder / "restored")
    with decision_records.connection(directory) as db:
        assert restored_passes.first_photo(db, run_id(live.run)) > first + 10_000_000
        assert restored_passes.first_photo(db, "an inspection made after the restore") == 1


def test_the_pass_that_waited_still_leaves_as_itself_and_is_not_on_the_list(case):
    passed_by_a_person(case)
    case.receiver.status = 503
    drain(case)
    (number,), (notice,) = case.receiver.numbers, case.receiver.sent
    backed_up(case)
    rejected_since(case)
    before = restored(case)
    assert since(case, before) == [PASS] and held(case) is None
    assert (case.receiver.numbers[-1], case.receiver.sent[-1]["noticeRevision"]) == (number, notice["noticeRevision"])
    assert all(held_by_receiver(case, **kind) == REJECT for kind in KINDS)


def sorted_photo(case):
    """An inspection that sorts: no class of the project is the good one."""
    from backend.tests.test_api_v2 import seen
    case.api.patch(case.base, headers=seen(case.api, case.base), json=dict(normalLabel=None)).raise_for_status()
    stand_in(case.monkeypatch, lambda name: dict(prediction="OK", confidence=.99, verdict=None))
    case.run = stand.upload(case.api, case.base, ["part.png"])
    assert terminal(case.api, case.run)["mode"] == "sorting"
    case.record_id = case.id


def sorted_by_a_person(case, name):
    if name == "NG":  # a sorting class, so it also needs the photo to have been shown
        stand.look(case.api, case.run, 1)
    photo, = case.api.get(case.run + "/photos").raise_for_status().json()["items"]
    stand.decide(case.api, case.run, case.api.get(case.run).json(), 1, name, photo["decisionRevision"], override=True,
                 visibleMs=700).raise_for_status()


FIRST_CLASS, OTHER_CLASS = "분류 · OK", "분류 · NG"


@pytest.mark.parametrize("tried", (False, True), ids=("never sent", "sent without an answer"))
def test_a_sorting_result_that_waited_leaves_as_itself_and_never_above_the_original(tried, case):
    sorted_photo(case)
    case.receiver.status = 503
    if tried:
        drain(case)
    with decision_records.connection(case.receiver.directory) as db:
        (number, revision), = db.execute("select id,revision from mes.outbox").fetchall()
    backed_up(case)
    sorted_by_a_person(case, "NG")
    tried_again(case)
    assert all(held_by_receiver(case, **kind) == OTHER_CLASS for kind in KINDS)
    before = restored(case)
    assert since(case, before) == [FIRST_CLASS] and held(case) is None
    assert (case.receiver.numbers[-1], case.receiver.sent[-1]["noticeRevision"]) == (str(number), revision)
    assert held_by_receiver(case, numbers=False) == OTHER_CLASS, "a receiver that follows the revision keeps the later class"


def test_a_sorting_result_that_waited_and_reads_as_another_class_waits_for_a_person(case):
    sorted_photo(case)
    case.receiver.status = 503
    with decision_records.connection(case.receiver.directory) as db:   # the notice was queued with another class
        db.execute("update mes.outbox set body=json_set(body,'$.verdict',?)", (OTHER_CLASS,))
    backed_up(case)
    before = restored(case)
    assert since(case, before) == []
    is_held(case)
    _restart(case.project)
    drain(case)
    assert since(case, before) == []
    sorted_by_a_person(case, "OK")
    drain(case)
    assert since(case, before) == [FIRST_CLASS] and held(case) is None
    assert case.receiver.sent[-1]["noticeRevision"] > (time.time() + 86400) * 1000, "it is told as new"


def test_the_list_names_twenty_oldest_and_counts_the_others_and_says_who_is_told(two_projects, tmp_path):  # noqa: F811
    source, pid, _, _ = two_projects
    team_restore.backup(source, tmp_path / "backup.tar.gz")
    team_restore.restore(tmp_path / "restored", tmp_path / "backup.tar.gz")
    with decision_records.connection(store_of(tmp_path / "restored", pid)) as db:
        for number in range(23):
            db.execute("insert into mes.restored_records(id,said) values(?,'[]')", (f"part-{number:02d}",))
            db.execute("insert into mes.decisions values(?,?,?)", (
                f"part-{number:02d}", f"2026-06-03T01:01:{number:02d}+09:00", json.dumps(dict(name=f"{number}.png"))))
            assert restored_passes.hold(db, f"part-{number:02d}")
        assert not restored_passes.hold(db, "made-later")
        shown = restored_passes.listed(db)
        assert shown["count"] == 23 and [item["name"] for item in shown["items"]] == [f"{n}.png" for n in range(20)]
        assert shown["message"] == restored_passes.MESSAGE.format(23)
        db.execute("delete from mes.hook")   # the notices of the project were ended: nobody is told, and the passes wait still
        assert restored_passes.listed(db) == dict(shown, message=restored_passes.WITHOUT_ADDRESS.format(23))


# ------------------------------------------------------------------------------------------------ rule B

def clock(monkeypatch, *modules, seconds):
    """These modules read a clock that is so many seconds off."""
    real = time.time
    for module in modules:
        monkeypatch.setattr(module, "time", SimpleNamespace(**{**vars(time), "time": lambda: real() + seconds}))


def test_new_numbers_stand_above_the_backup_whatever_the_clock_says(two_projects, tmp_path, monkeypatch):  # noqa: F811
    source, pid, _, _ = two_projects
    last = int(time.time()) + 50   # the original server was restored once itself
    with closing(sqlite3.connect(store_of(source, pid) / decision_records.FILE)) as db, db:
        db.execute("update sqlite_sequence set seq=? where name='outbox'", (last,))
    team_restore.backup(source, tmp_path / "backup.tar.gz")
    clock(monkeypatch, team_restore, team_restore.restore_notices, seconds=-86400 * 365)
    team_restore.restore(tmp_path / "restored", tmp_path / "backup.tar.gz", earlier_clock=True)
    with decision_records.connection(store_of(tmp_path / "restored", pid)) as db:
        number = decision_records.queue_notice(db, "new", json.dumps(dict(decisionId="new", verdict=REJECT)))
    assert number > last + 10_000_000


def test_a_reject_after_the_restore_stands_above_a_later_clock(case, monkeypatch):
    """The clock of the new server is one day behind the one of the original server."""
    passed_by_a_person(case)
    announced(case)
    backed_up(case)
    clock(monkeypatch, decision_records, seconds=86400)
    said_by_a_person(case, PASS)
    drain(case)
    between = max(n["noticeRevision"] for n in case.receiver.sent)
    assert held_by_receiver(case) == PASS and between > (time.time() + 86000) * 1000
    clock(monkeypatch, decision_records, seconds=0)
    before = restored(case)
    said_by_a_person(case, REJECT)
    drain(case)
    assert since(case, before)[-1] == REJECT and held_by_receiver(case, numbers=False) == REJECT
    first = case.receiver.sent[-1]["noticeRevision"]
    said_by_a_person(case, PASS)
    drain(case)
    assert case.receiver.sent[-1]["noticeRevision"] > first, "strictly rising for each decision"
    clock(monkeypatch, decision_records, seconds=86400 * 5)
    with decision_records.connection(case.receiver.directory) as db:
        assert abs(decision_records._new_revision(db, "later") / 1000 - time.time() - 86400 * 5) < 60, "the clock rules again"


@pytest.mark.parametrize("mark", (team_restore.INCOMPLETE, team_restore.AWAITING))
def test_a_folder_whose_restore_is_not_finished_is_not_backed_up_and_says_so(mark, two_projects, tmp_path):  # noqa: F811
    source, _, _, _ = two_projects
    (source / mark).write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="복원이 끝나지 않은 폴더입니다"):
        team_restore.backup(source, tmp_path / "backup.tar.gz")
    assert not (tmp_path / "backup.tar.gz").exists()


def test_a_clock_before_the_time_of_the_backup_stops_the_restore_before_it_begins(two_projects, tmp_path):  # noqa: F811
    source, _, _, _ = two_projects
    team_restore.backup(source, tmp_path / "now.tar.gz")
    taken = datetime.now(timezone.utc) + timedelta(days=40)

    def from_later(data):
        return json.dumps({**json.loads(data), "snapshot_at": taken.isoformat()}).encode()

    archive, place = tmp_path / "later.tar.gz", tmp_path / "place"
    replace_member(tmp_path / "now.tar.gz", archive, team_restore.MANIFEST, from_later)
    place.mkdir()

    def command(*options):
        return subprocess.run(["bash", str(ROOT / "deploy/restore"), *options, str(archive)], capture_output=True, text=True,
                              timeout=120, env={**os.environ, "MV_DATA": str(place / "data"), "MV_TIMEZONE": "Asia/Seoul",
                                                "MODU_SERVICE_ENV": "/dev/null", "VISION_AI_PYTHON": sys.executable})

    refused = command()
    assert refused.returncode == 1 and "복원 완료" not in refused.stdout
    line, = (line for line in refused.stderr.splitlines() if line.startswith("복원 실패"))
    assert taken.astimezone(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d %H:%M:%S (UTC%z)") in line
    assert datetime.now(ZoneInfo("Asia/Seoul")).strftime("이 서버의 시각 %Y-%m-%d") in line and "--ack-earlier-clock" in line
    assert not (place / "data").exists() and not [path for path in place.iterdir() if path.is_dir()]
    accepted = command("--ack-pretrained-removal", "--ack-earlier-clock")
    assert accepted.returncode == 0, accepted.stderr
    assert "복원 완료" in accepted.stdout and "이 서버의 시각은 " in accepted.stdout and (place / "data/projects").is_dir()


@pytest.mark.usefixtures("opened_release")
def test_a_line_pass_waiting_after_restore_is_listed_and_can_be_rejected(two_projects, tmp_path):  # noqa: F811
    from backend.tests.test_restore_followup import client, moved

    source, pid, _, _ = two_projects
    root = moved(source, tmp_path)
    with decision_records.connection(store_of(root, pid)) as db:
        item = dict(decisionId="part9", source="api", time="2026-06-04T01:01:02+00:00", name="part.png",
                    modelId="a", modelVerdict="OK", verdict="합격", initialVerdict="합격", reasons=[],
                    photoHash=None, modelVersion="1", policyVersion="1",
                    policy=dict(automaticPassSuspended=False), overrideHistory=[], regions=[], partId="9", project=pid)
        db.execute("insert into mes.decisions values(?,?,?)", ("part9", item["time"], json.dumps(item)))
        db.execute("insert into mes.restored_records(id,said,held) values('part9','[]',1)")
        assert restored_passes.listed(db)["items"] == [dict(decisionId="part9", name="part.png", line=True)]
    base = f"/api/v2/projects/{pid}"
    with client(root) as api:
        for query in ("", "?kind=line&summary=true&focus=line/part9"):
            rows = api.get(base + "/review" + query).raise_for_status().json()["items"]
            row, = [r for r in rows if r["id"] == "line/part9"]
            assert row["photoAvailable"] is False and row["reason"] == restored_passes.HELD
        path = base + "/line-decisions/part9/confirmation"
        assert api.put(path, json={"revision": 0, "verdict": "OK"}).status_code == 422
        api.put(path, json={"revision": 0, "verdict": "NG"}).raise_for_status()
        assert not api.get(base + "/review?kind=line").json()["items"]


def test_a_held_photo_needs_its_inspection_and_its_photo(case):
    passed_by_a_person(case)
    announced(case)
    backed_up(case)
    rejected_since(case)
    restored(case)
    percent(case.api, case.base, 100)
    drain(case)
    percent(case.api, case.base, 0)
    drain(case)
    is_held(case)
    run = run_id(case.run)
    item = {}
    targets = {run: {1: item, 2: {}}}
    restored_passes.link_photos(case.project, {run: {"deletedAt": "gone"}}, targets)
    assert not item
    restored_passes.link_photos(case.project, {}, targets)
    assert item == dict(run=run, photoId=1)
    assert not targets[run][2]
    (inspection.home(case.project) / run / "1").unlink()
    item.clear()
    restored_passes.link_photos(case.project, {}, targets)
    assert not item
