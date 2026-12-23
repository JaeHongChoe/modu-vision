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
import time
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from backend import team_restore
from backend.api.v2 import decision_records, notice_follow, restored_passes
from backend.team_server import make_app
from backend.tests import test_crosscheck_verdict as stand
from backend.tests.test_crosscheck_verdict import held_pass, model_pass, stand_in, stored_evaluation_pass, terminal  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401  (fixture)
from backend.tests.test_notice_follow_2026_12_23 import announced, drain, told
from backend.tests.test_one_verdict_at_every_exit import PASS, REJECT, REVIEW, Case
from backend.tests.test_record_recovery_2026_12_23 import spoil
from backend.tests.test_restore_followup import (  # noqa: F401  (fixtures)
    ROOT, held_by_receiver, isolated, receiver, restored_elsewhere, said_by_a_person, store_of, tried_again, two_projects,
    waiting_pass,
)
from backend.tests.test_review_verdict_fixes_2026_12_18 import other_photo
from backend.tests.test_team_restore_photos import replace_member
from backend.tests.test_team_server import ORIGIN, login, team  # noqa: F401  (fixture)
from backend.tests.test_waiting_pass_outputs_2026_12_22 import percent, second_person

SENTENCE = ("복원한 백업에 있던 판정 1건이 지금은 합격으로 읽히지만 합격 통보를 보류했습니다. 백업 뒤에 원래 서버가 이 부품을 불합격으로 "
            "통보했을 수 있습니다. 사진을 사람이 다시 판정하면 그 판정을 통보합니다.")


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


def is_held(case, name="part.png"):
    assert held(case) == dict(count=1, reason="restored_pass_held", message=SENTENCE,
                              items=[dict(decisionId=case.id, name=name)])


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
        assert db.execute("select done,standing from mes.notice_changes").fetchall() == [(1, 0)]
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
        assert restored_passes.marked(db, case.id)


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


def test_the_list_names_twenty_and_counts_the_others_and_ends_with_the_notices(two_projects, tmp_path):  # noqa: F811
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
        assert shown["count"] == 23 and [item["name"] for item in shown["items"]] == [f"{n}.png" for n in range(22, 2, -1)]
        db.execute("delete from mes.hook")   # the notices of the project were ended
        assert restored_passes.listed(db) is None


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
    clock(monkeypatch, team_restore, restored_passes, seconds=-86400 * 365)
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
                              timeout=120, env={**os.environ, "MV_DATA": str(place / "data"), "VISION_AI_PYTHON": sys.executable})

    refused = command()
    assert refused.returncode == 1 and "복원 완료" not in refused.stdout
    line, = (line for line in refused.stderr.splitlines() if line.startswith("복원 실패"))
    assert taken.astimezone().strftime("%Y-%m-%d %H:%M:%S (UTC%z)") in line
    assert datetime.now().astimezone().strftime("이 서버의 시각 %Y-%m-%d") in line and "--ack-earlier-clock" in line
    assert not (place / "data").exists() and not [path for path in place.iterdir() if path.is_dir()]
    accepted = command("--ack-pretrained-removal", "--ack-earlier-clock")
    assert accepted.returncode == 0, accepted.stderr
    assert "복원 완료" in accepted.stdout and "이 서버의 시각은 " in accepted.stdout and (place / "data/projects").is_dir()
