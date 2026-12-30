"""Third reading of the repaired open marks. OM numbers: docs/rebuild/crosscheck-openmarks-2026-12-30.md."""
import json
import re
import shutil
import sqlite3
import subprocess
import threading
import time
from types import SimpleNamespace

import pytest

from backend import inspection_device, team_restore, upgrade_comparison as comparison
from backend.api.v2 import carried, decision_records as ledger, field_evidence as evidence, field_tally, store, upgrade_comparisons
from backend.tests.test_a_project_is_repaired_before_its_first_request_2026_12_26 import place, site  # noqa: F401
from backend.tests.test_crosscheck_openmarks_2026_12_30 import prepared, server, tree  # noqa: F401
from backend.tests.test_crosscheck_openmarks_second_2026_12_31 import BEFORE, held_recount, om, returning, told  # noqa: F401
from backend.tests.test_crosscheck_upgrade_merge_2026_12_28 import _comparison_project, _fake_answers
from backend.tests.test_crosscheck_paths import until
from backend.tests.test_field_evidence import config, confirm, inspect
from backend.tests.test_held_score_recount import previous, project

# ---------------------------------------------------------------- a server brought back at night

STATES = """#!/bin/bash
# A stand-in for systemd: one state in a file, which a stop changes. Without the file there is no session bus.
echo "$*" >> "$SYSTEMCTL_LOG"
[[ -f $UNIT_FILE ]] || { echo 'Failed to connect to bus: No medium found' >&2; exit 1; }
case "$*" in
    *ActiveState*) cat "$UNIT_FILE";;
    *Result*) echo success;;
    *" stop "*) echo inactive > "$UNIT_FILE";;
esac
"""


@pytest.fixture
def night(prepared):  # noqa: F811
    """The disk died after a backup. Its new, empty place has blanks and Korean letters in its path."""
    here = prepared
    (here.data / "projects").mkdir(exist_ok=True)
    moved = here.volume / "현장 자료/검사 데이터"
    moved.parent.mkdir()
    here.data.rename(moved)
    here.data = moved
    here.env["MV_DATA"] = str(moved)
    settings = here.tmp / "home/.config/modu-team/env"
    settings.write_text(f"MV_DATA={moved}\nMV_DEVICE=cpu\nMV_TIMEZONE=Asia/Seoul\n")
    (here.install / ".team-backend/.installed-data").write_text(f"{moved}\n")
    (here.data / ".team-data-root.json").unlink(missing_ok=True)
    here.archive = here.tmp / "저장한 백업.tar.gz"
    made = here.call("deploy/backup", here.archive)
    assert made.returncode == 0, made.stderr
    here.data.rename(here.tmp / "disk-that-died")
    here.unit = here.tmp / "unit-state"
    here.env["UNIT_FILE"] = str(here.unit)
    (here.tmp / "bin/systemctl").write_text(STATES)
    here.restore = lambda *options: here.call("deploy/restore", *options, here.archive)
    here.paste = lambda line, **more: here.call("bash", "-c", line, **more)
    return here


@pytest.mark.parametrize("folder", ["missing", "empty"])
@pytest.mark.parametrize("state", ["active", "activating", "deactivating", "reloading", ""])
def test_a_restore_beside_a_running_service_writes_nothing_and_goes_on_after_the_printed_command(night, state, folder):
    night.unit.write_text(state + "\n")
    if folder == "empty":
        night.data.mkdir()
    before = tree(night.volume)
    for options in ([], ["--new-installation"]):
        refused = night.restore(*options)
        assert refused.returncode == 78 and "deploy/teamctl stop" in refused.stderr, refused.stderr
        assert tree(night.volume) == before
    assert night.paste("deploy/teamctl stop").returncode == 0
    if folder == "empty":
        night.data.rmdir()   # an ordinary folder that exists is refused by the restore itself, a mounted one is filled
    done = night.restore("--new-installation")
    assert done.returncode == 0 and (night.data / "accounts/accounts.sqlite").is_file(), done.stderr


@pytest.mark.parametrize("state", ["inactive", "failed"])
def test_a_stopped_or_failed_service_is_no_obstacle(night, state):
    night.unit.write_text(state + "\n")
    before = tree(night.volume)
    asked = night.restore()   # the registered path asks for the option first
    assert asked.returncode == 78 and "--new-installation" in asked.stderr and tree(night.volume) == before
    assert night.restore("--new-installation").returncode == 0
    assert "start" not in (night.tmp / "systemctl.log").read_text()


def test_a_path_no_service_is_registered_for_needs_no_state(night):
    """The stand-in has no session bus here."""
    fresh = night.volume / "새 디스크/검사 자료"
    fresh.parent.mkdir()
    done = night.call("deploy/restore", night.archive, MV_DATA=str(fresh))
    assert done.returncode == 0 and (fresh / "accounts/accounts.sqlite").is_file(), done.stderr


def test_nothing_is_written_where_the_state_cannot_be_read(night):
    before = tree(night.volume)
    for options in ([], ["--new-installation"]):
        assert night.restore(*options).returncode == 78
        assert tree(night.volume) == before


@om(18, "a state that cannot be read is told as a service to stop, with a command that fails for the same reason")
def test_a_state_that_cannot_be_read_is_told_as_such(night):
    """`su` to the service account or a shell without a user session: systemctl --user has no bus. The service may be stopped."""
    refused = night.restore("--new-installation")
    assert night.paste("deploy/teamctl stop").returncode   # the one command that is named leads nowhere
    assert night.restore("--new-installation").stderr == refused.stderr
    assert re.search("상태를 (확인|읽)[^.]*(못|없)", refused.stderr), refused.stderr


def test_an_interrupted_restore_goes_on_with_the_same_command(night):
    night.unit.write_text("inactive\n")
    team_restore.begin_restore(night.data)
    (night.data / "accounts").mkdir()
    before = tree(night.volume)
    for command in (["deploy/backup", night.tmp / "x.tar.gz"], ["deploy/run", "--behind-proxy"], ["deploy/install"]):
        refused = night.call(*command)
        assert refused.returncode == 78 and "복원을 다시 실행" in refused.stderr and "--return" not in refused.stderr
        assert tree(night.volume) == before
    done = night.restore()
    assert done.returncode == 0 and (night.data / "accounts/accounts.sqlite").is_file(), done.stderr
    assert not (night.data / ".team-restore-incomplete").exists()


@om(19, "after a restore a person is told to withdraw keys and accounts before the service starts, which only its pages can do")
def test_what_is_asked_after_a_restore_can_be_done(night):
    night.unit.write_text("inactive\n")
    said = night.restore("--new-installation").stdout
    asked = said[said.rindex("서비스를 시작하기 전에"):]
    assert "회수" in asked
    assert re.search("--host 127.0.0.1|관리 →|라인 (입력|연결)을 (막|끊)", asked), asked


# ---------------------------------------------------------------- the printed command of an interrupted return

@pytest.mark.parametrize("entry", [["deploy/run", "--behind-proxy"], ["deploy/backup", "x.tar.gz"], ["deploy/install"],
                                   ["deploy/restore", "x.tar.gz"]], ids=lambda row: row[0])
def test_the_printed_return_arrives_as_it_was_meant(returning, entry):  # noqa: F811
    """Run as printed, from another folder, with blanks and Korean letters in both paths."""
    here = returning
    data, install = here.volume / "현장 자료/검사 데이터", here.tmp / "설치 폴더"
    data.parent.mkdir()
    here.data.rename(data)
    here.install.rename(install)
    record = dict(here.record, checkout=str(install))
    here.data, here.install = data, install
    raw = json.dumps(record).encode()
    (data / ".before-upgrade/return.json").write_bytes(raw)
    import hashlib

    way = install / ".team-previous"
    (way / "seal.json").write_text(json.dumps(dict(record=[hashlib.sha256(raw).hexdigest()], tools={})))
    (way / "tools").mkdir()
    (way / "tools/upgrade").write_text('#!/bin/bash\nprintf "%s\\n" "$MV_DATA" "$@"\n')
    (way / "tools/upgrade").chmod(0o755)
    env = dict(here.env, MV_DATA=str(data))
    before = tree(here.volume)
    refused = subprocess.run(entry, cwd=install, env=env, capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
    assert refused.returncode and tree(here.volume) == before, refused.stderr
    line, = [row for row in refused.stderr.splitlines() if row.startswith("  MV_DATA=")]
    ran = subprocess.run(["bash", "-c", line], cwd="/", env={**env, "MV_DATA": "/elsewhere"}, capture_output=True, text=True, timeout=60)
    assert ran.stdout.splitlines() == [str(data), "--return", str(install), str(install / "deploy/teamctl")], ran.stderr


@pytest.mark.parametrize("entry", ["backup", "restore"])
def test_a_return_whose_record_was_altered_loses_nothing(returning, entry):  # noqa: F811
    returning.seal(sealed="0" * 64)
    before = tree(returning.volume)
    result = returning.call(f"deploy/{entry}", returning.tmp / "x.tar.gz")
    assert result.returncode and tree(returning.volume) == before


# ---------------------------------------------------------------- the recount

def ticks(monkeypatch, directory):
    """What every page of the project is told while the start counts again."""
    seen, real = [], evidence.together

    def together(*, progress=None):
        def told_too(done, total):
            progress(done, total)
            with carried._guard:
                seen.extend(dict(row) for row in carried._checking.values())
        return real(progress=told_too if progress else None)

    monkeypatch.setattr(evidence, "together", together)
    monkeypatch.setattr(field_tally, "PROGRESS_EVERY", 1)
    return seen


def opened(directory):
    return dict(id=directory.parent.name, name="p1", project_dir=str(directory.parent))


@om(20, "the pages call the number of rules, or of units, a number of inspection records")
def test_the_progress_counts_what_its_sentence_says(tmp_path, monkeypatch):
    directory = project(tmp_path, "p1")
    previous(directory, monkeypatch)
    with sqlite3.connect(directory / ledger.FILE) as db:
        records = db.execute("select count(*) from decisions").fetchone()[0]
    seen = ticks(monkeypatch, directory)
    ledger._sure.clear()
    carried.start_check(opened(directory), wait=60)
    assert "검사 기록 {done}/{total}건" in carried.CHECK_MESSAGE
    totals = {row["total"] for row in seen if row["total"]}
    assert totals == {records}, (records, seen)


def test_a_stop_in_the_middle_leaves_nothing_half_and_the_next_start_counts_once(tmp_path, monkeypatch):
    directory = project(tmp_path, "p1")
    cfg, needed = previous(directory, monkeypatch)
    monkeypatch.setattr(field_tally, "PROGRESS_EVERY", 1)
    before = (directory / ledger.FILE).read_bytes()
    here = opened(directory)
    asked = []

    def stop():
        asked.append(1)
        return len(asked) > 3

    with pytest.raises(carried.Stopped):
        carried.ensure(here, stop=stop)
    assert len(asked) == 4
    with sqlite3.connect(directory / ledger.FILE) as db:
        assert not db.execute("select 1 from field_repairs where name=?", (evidence.RECOUNT_REASON,)).fetchone()
        assert json.loads(db.execute("select body from field_summary").fetchone()[0])["caught"] == needed
    assert not carried.ready(here)   # nobody is answered with the old figure
    assert before[:16] == b"SQLite format 3\0"
    ledger._sure.clear()
    carried.ensure(here)
    with ledger.connection(directory) as db:
        assert evidence.removed_credits(db) == (1, needed)
        assert evidence.read(db, cfg["key"])["caught"] == evidence.read(db, cfg["key"])["confirmedGood"] == 0
        assert db.execute("select count(*) from mes.field_recounts").fetchone() == (1,)


def test_new_credit_between_the_recount_and_the_report_is_not_counted_as_removed(tmp_path, monkeypatch):
    """A service that started first has recounted already. The next update still tells it, once, with the figures of then."""
    directory = project(tmp_path, "기록")
    cfg, needed = previous(directory, monkeypatch)
    with ledger.connection(directory) as db:
        assert evidence.removed_credits(db) == (1, needed)
    with ledger.connection(directory) as db:
        confirm(db, inspect(db, dict(config(), target=.5), "later", group="later", passed=True, score=.1), "OK")
    said = [[line for line in told(tmp_path) if "현장 근거에서 제외했습니다" in line] for _ in range(3)]
    assert len(said[0]) == 1 and f"양품 1개와 검출한 불량 {needed}개" in said[0][0] and said[1:] == [[], []], said


def test_an_update_that_was_put_back_tells_it_again(tmp_path, monkeypatch):
    """A blocked comparison returns the copy of the data by itself: the removal is undone with it, and so is the mark."""
    directory = project(tmp_path, "기록")
    previous(directory, monkeypatch)
    kept = (directory / ledger.FILE).read_bytes()
    said = []
    for _ in range(2):
        for side in directory.glob(ledger.FILE + "-*"):
            side.unlink()
        (directory / ledger.FILE).write_bytes(kept)
        said.append([line for line in told(tmp_path) if "현장 근거에서 제외했습니다" in line])
    assert len(said[0]) == 1 and said[0] == said[1]


def test_one_of_two_projects_that_cannot_be_marked_does_not_silence_the_other(tmp_path, monkeypatch):
    for name in ("가", "나"):
        previous(project(tmp_path, name), monkeypatch)
    facts = comparison.compare(tmp_path, BEFORE)
    lock = sqlite3.connect(tmp_path / "projects/나/v2" / ledger.FILE, isolation_level=None)
    lock.execute("begin immediate")
    real = sqlite3.connect
    with monkeypatch.context() as patch:
        patch.setattr(comparison.sqlite3, "connect", lambda *a, **k: real(*a, **dict(k, timeout=.1)))
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            comparison.finish(tmp_path, "a" * 40, facts)
    lock.execute("rollback")
    lock.close()
    saved = "\n".join(comparison.recent(tmp_path)[0]["notices"])
    assert "가 · 점수" in saved and "나 · 점수" in saved   # the report was there before the mark
    again = "\n".join(told(tmp_path))
    assert "가 · 점수" not in again and "나 · 점수" in again


# ---------------------------------------------------------------- half a copy

def test_a_decision_written_into_half_a_copy_is_overwritten_when_the_copy_goes_on(tmp_path, monkeypatch):
    """Observed, no wish: why the service has to stand still from before the first file until after the last one."""
    whole = project(tmp_path / "from", "p1")
    with ledger.connection(whole) as db:
        inspect(db, config(), "earlier", group="earlier", passed=False, score=.9)
    half = project(tmp_path / "to", "p1")   # project.json is there, the ledger is not yet
    with ledger.connection(half) as db:
        confirm(db, inspect(db, config(), "tonight", group="tonight", passed=False, score=.9), "NG")
        assert db.execute("select count(*) from mes.decisions where id='tonight'").fetchone() == (1,)
    for side in half.glob(ledger.FILE + "-*"):
        side.unlink()
    shutil.copy2(whole / ledger.FILE, half / ledger.FILE)
    ledger._sure.clear()
    with ledger.connection(half) as db:
        assert [row[0] for row in db.execute("select id from mes.decisions")] == ["earlier"]


# ---------------------------------------------------------------- the device line on the page

@pytest.mark.parametrize("service, lines", [("cuda:0", 1), ("cpu", 0)])
def test_the_device_line_reaches_the_notices_of_the_page(tmp_path, monkeypatch, service, lines):
    data, photos = _comparison_project(tmp_path)
    monkeypatch.setattr("deploy.prepared.require_prepared", lambda *_, **__: None)
    inspection_device.write(data, dict(device=service, message="판정 장치", reason="ready", checkedAt="2026-12-31T00:00:00+00:00"))
    monkeypatch.setenv("MODU_PATCH_ORT_DEVICE", "cpu")
    _fake_answers(monkeypatch, {photo["name"]: comparison.meaning(dict(verdict="OK", confidence=.95)) for photo in photos})

    def no_answer(command, **_):
        raise subprocess.TimeoutExpired(command, 135)

    monkeypatch.setattr(comparison.subprocess, "run", no_answer)
    before = comparison.capture(data, "b" * 40)
    assert comparison.finish(data, before["next"], comparison.compare(data, before)) == 0
    shown = upgrade_comparisons._report(data, comparison.recent(data)[0]).notices
    assert len([line for line in shown if line.startswith("확인 필요 · 서비스의 판정 장치") and service in line]) == lines, shown


# ---------------------------------------------------------------- a writable folder that is not there

TRIAL = 'echo data; echo asked'   # the real answer of a machine that applies the restriction


@pytest.mark.parametrize("there", [True, pytest.param(False, marks=om(
    21, "the installer says that the service can write to the inspection folder it leaves out"))])
def test_the_installer_names_an_inspection_folder_that_is_left_out(tmp_path, monkeypatch, there):
    """systemd leaves a missing path with a dash out. A folder made later stays read-only until the service starts again."""
    from backend.tests.test_acceptance_service_sandbox import install

    monkeypatch.setenv("MV_TIMEZONE", "Asia/Seoul")
    folder = tmp_path / "판정별 복사"
    if there:
        folder.mkdir()
    done, unit, _ = install(tmp_path, systemd_run=TRIAL, roots=str(folder))
    assert done.returncode == 0 and f'"-{folder}"' in unit.read_text(encoding="utf-8"), done.stderr
    assert "지정한 검사 폴더에만 쓸 수 있습니다" in done.stdout
    named = [line for line in (done.stdout + done.stderr).splitlines() if str(folder) in line]
    assert there or named, done.stdout + done.stderr


def test_a_folder_the_service_can_only_read_is_shown_as_such(tmp_path):
    from backend.api.v2 import inspection_folders

    folder = tmp_path / "판정별 복사"
    folder.mkdir()
    own = SimpleNamespace(holds=lambda fd: False, above=())
    assert inspection_folders._root_state(folder, own) == dict(writable=True, issue=None)
    folder.chmod(0o500)
    try:
        assert inspection_folders._root_state(folder, own) == dict(writable=False, issue=None)
    finally:
        folder.chmod(0o700)
    folder.rmdir()
    gone = inspection_folders._root_state(folder, own)
    assert not gone["writable"] and gone["issue"]


# ---------------------------------------------------------------- what an approval of a report covers (R787)

NG, OK, NONE = (dict(verdict="NG", confidence=.95), dict(verdict="OK", confidence=.95), dict(processingError="unreadable"))


@pytest.fixture
def upgrade(tmp_path, monkeypatch):
    """One run of the comparison after the other: ``new`` names the photos whose new answer is another than the old one."""
    from backend.tests.prepared_installation import prepare

    data, photos = _comparison_project(tmp_path)
    prepare(data)
    names = [photo["name"] for photo in photos]

    def compared(following="b" * 40, *, new=None, none=0, unread=()):
        old = {name: NONE if index >= len(names) - none else NG for index, name in enumerate(names)}
        later = {**old, **{names[index]: OK for index in new or ()}}
        _fake_answers(monkeypatch, {name: comparison.meaning(answer) for name, answer in old.items()})
        before = comparison.capture(data, following)
        before["models"][0]["unread"] = list(unread)
        _fake_answers(monkeypatch, {name: comparison.meaning(answer) for name, answer in later.items()})
        status = comparison.finish(data, following, comparison.compare(data, before))
        return status, comparison.recent(data)[0]

    compared.approve = lambda report: comparison.approve(data, report["id"], "admin", "사진을 직접 확인하고 승인합니다.")
    return compared


def test_an_approval_lets_the_same_run_go_on(upgrade):
    status, report = upgrade(new=[0], unread=["r1"])
    assert status == comparison.BLOCKED
    upgrade.approve(report)
    assert upgrade(new=[0], unread=["r1"])[0] == 0
    assert upgrade(new=[], unread=["r1"])[0] == 0


def test_an_approval_is_of_one_release_and_of_no_photo_it_did_not_hold(upgrade):
    _, first = upgrade(new=[0])
    status, second = upgrade(new=[0, 1])
    assert status == comparison.BLOCKED and second["id"] > first["id"]
    upgrade.approve(first)   # the newer report is there already
    assert upgrade(new=[0, 1])[0] == comparison.BLOCKED
    assert upgrade("c" * 40, new=[0])[0] == comparison.BLOCKED
    assert upgrade(new=[0])[0] == 0


@om(22, "an approval lets a run go on that could not read records the approved report did not name")
def test_an_approval_does_not_cover_records_it_did_not_name(upgrade):
    _, report = upgrade(new=[0], unread=["r1"])
    assert upgrade.approve(report)["unread"][0]["records"] == ["r1"]
    status, later = upgrade(new=[0], unread=["r1", "r2", "r3"])
    assert status == comparison.BLOCKED, later["result"]


@om(22, "an approval of too few compared photos lets a run go on that compared none")
def test_an_approval_of_eight_compared_photos_does_not_cover_none(upgrade):
    status, report = upgrade(none=2)
    assert status == comparison.BLOCKED and [row["kind"] for row in report["blocks"]] == ["too_few"]
    assert report["models"][0]["judged"] == 8
    upgrade.approve(report)
    status, later = upgrade(none=10)
    assert later["models"][0]["judged"] == 0
    assert status == comparison.BLOCKED, later["result"]


def test_records_nobody_could_read_block_no_run_by_themselves(upgrade):
    """Observed, for the weight of OM22: without another finding the same run passes and asks nobody."""
    status, report = upgrade(new=[], unread=["r1", "r2", "r3"])
    assert status == 0 and report["result"] == "passed"
    assert "읽을 수 없어 제외한 기록 3건" in "\n".join(comparison.summary(report))


# ---------------------------------------------------------------- the pages during a recount (OM10)

def in_time(call, limit=30):
    """(status, seconds, answer), and where every other thread stood after five seconds."""
    import sys
    import traceback

    found, where = [], []

    def ask():
        start = time.monotonic()
        reply = call()
        found.append((reply.status_code, round(time.monotonic() - start, 2), reply.json()))

    job = threading.Thread(target=ask, daemon=True)
    job.start()
    job.join(5)
    if job.is_alive():
        where = ["".join(traceback.format_stack(frame)[-9:]) for frame in sys._current_frames().values()]
        job.join(limit - 5)
    return (found or [None])[0], where


def test_the_list_and_the_storage_page_during_a_recount_say_what_is_so(held_recount):  # noqa: F811
    here = held_recount
    threading.Thread(target=lambda: here.api.get(here.base + "/photos"), daemon=True).start()
    assert here.began.wait(20)
    rows, _ = in_time(lambda: here.api.get("/api/v2/projects"))
    assert rows[0] == 200 and rows[1] < 5, rows
    row, = [row for row in rows[2]["items"] if row["id"] == here.base.rsplit("/", 1)[1]]
    assert row["photoCount"] and row["name"], row
    during, _ = in_time(lambda: here.api.get("/api/v2/server/disk-usage"))
    assert during[0] == 200 and during[1] < 5, during
    here.go.set()
    assert carried.idle(60)
    after = here.api.get("/api/v2/server/disk-usage").json()
    assert after["bytes"]["photos"] == during[2]["bytes"]["photos"] > 0
    assert {name: abs(after["bytes"][name] - size) < 2_000_000 for name, size in during[2]["bytes"].items()} == dict.fromkeys(
        after["bytes"], True), (during[2]["bytes"], after["bytes"])
    new, = [new for new in here.api.get("/api/v2/projects").json()["items"] if new["id"] == row["id"]]
    assert (new["name"], new["photoCount"]) == (row["name"], row["photoCount"])


@pytest.fixture
def locked_recount(opened_release, place, monkeypatch):  # noqa: F811
    """As ``held_recount``, but whoever else opens the ledger waits for its lock as in the product."""
    api, base, project = place.api, place.base, place.project
    api.get(base + "/photos").raise_for_status()
    assert carried.idle(30)
    with ledger.connection(store.v2_dir(project)) as db:
        db.execute("delete from mes.field_repairs where name=?", (evidence.RECOUNT_REASON,))
        db.execute("drop table mes.field_credit_recounts")
    go, count, who = threading.Event(), evidence._recount_stored_evidence, []

    def slow(db):
        if not db.execute("select 1 from mes.field_repairs where name=?", (evidence.RECOUNT_REASON,)).fetchone():
            db.execute("insert or ignore into mes.field_repairs values('a page of the recount')")
            who.append(threading.current_thread().name)
            go.wait(60)
        count(db)

    monkeypatch.setattr(evidence, "_recount_stored_evidence", slow)
    ledger._sure.clear()
    with carried._guard:
        carried._built.discard(carried._key(project))
    yield SimpleNamespace(api=api, base=base, project=project, who=who)
    go.set()
    assert carried.idle(60)


@pytest.mark.parametrize("first", ["the start check", "a loop of the service"])
def test_the_first_page_of_a_project_hears_of_the_recount_in_seconds(locked_recount, first, monkeypatch):
    """backend/conftest.py gives every test 15 seconds here. The product waits 1.5: that is all a person waits."""
    here = locked_recount
    monkeypatch.setattr(carried, "START_WAIT_SECONDS", 1.5)
    if first == "a loop of the service":
        def loop():
            with ledger.connection(store.v2_dir(here.project)):
                pass
        threading.Thread(target=loop, name="Loop", daemon=True).start()
        until(lambda: here.who, 20)
    answer, where = in_time(lambda: here.api.get(here.base + "/photos"))
    assert answer and answer[0] == 503 and answer[2]["code"] == "upgrade_check_running", (answer, here.who)
    later, _ = in_time(lambda: here.api.get(here.base + "/photos"))
    assert later[0] == 503 and later[1] < 3, later
    assert answer[1] < 4.5, (answer[1], here.who, "\n----\n".join(where))
