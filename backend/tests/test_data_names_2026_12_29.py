"""The tools beside the server and the names in the data folder (S4-2, S4-3, S4-4 and the class behind them).

The service can write in the data folder only; an upgrade, a return, a backup and the installation run outside that
isolation. TOOLS lists what such a tool writes, reads, locks or deletes there. For each name five things that a service
could have left are tried: a link to a file outside or to none, a link in place of the folder, a second name (hard link) of a file
outside, and a pipe. The file outside keeps its content, rights and time, and no tool waits for ever."""
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import signal
import sqlite3
import stat
import subprocess
import sys
import tarfile

import pytest

from backend import backup_rotation, backup_schedule, return_from_backup, team_restore, upgrade_changes
from backend import upgrade_comparison as comparison, upgrade_return as undo
from backend.tests.prepared_installation import prepare
from backend.tests.test_install_guards import linux, run, service, site  # noqa: F401 (fixtures)

REPO = Path(__file__).resolve().parents[2]
REPORT = "20261229T000000000000Z-" + "a" * 12
SCHEDULED = "20261229T000000000000000Z.tar.gz"
BESIDE = Path(undo.KEPT) / "data"
pytestmark = linux


def database(path, *statements):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        for statement in statements:
            db.execute(statement)


class Place:
    def __init__(self, tmp, *, prepared=False):
        self.data, self.checkout, self.outside = tmp / "data", tmp / "checkout", tmp / "account"
        for folder in ("backups/scheduled", "backups/upgrades/records", "server-settings", "projects/p/v2", BESIDE / "projects/p/v2"):
            (self.data / folder).mkdir(parents=True)
        (self.checkout / undo.RUNTIMES).mkdir(parents=True)
        self.outside.mkdir()
        for name in ("projects/p", BESIDE / "projects/p"):
            (self.data / name / "project.json").write_text('{"id": "p", "name": "p"}')
            database(self.data / name / "v2/line-decisions.sqlite", "create table decisions(id text primary key, at text, body text)")
        if prepared:
            prepare(self.data)
        else:
            database(self.data / "accounts/accounts.sqlite", "create table sessions(id text)", "insert into sessions values('one')")
        database(self.data / BESIDE / "inspection-copies.sqlite", "create table copies(output text, path text)")
        self.archive = self.data / "backups/before.tar.gz"
        (tmp / "original").write_bytes(b"bytes of the backup")
        with tarfile.open(self.archive, "w:gz") as tar:
            tar.add(tmp / "original", "projects/p/photo.png")
        with tarfile.open(self.data / "backups/scheduled" / SCHEDULED, "w:gz") as tar:
            tar.addfile(tarfile.TarInfo("snapshot"))
        (self.data / BESIDE / "projects/p/photo.png").write_bytes(b"written into since")
        block = comparison.block("new_pass", dict(project="p", name="p", model="m"), dict(sha256="1" * 64, name="1.png"), "불합격", "합격")
        (self.data / comparison.REPORTS / f"{REPORT}.json").write_text(json.dumps(dict(
            id=REPORT, next="a" * 40, result="blocked", blocks=[block], models=[], at="", approval=None)))
        self.facts = dict(phase="opened", checkout=str(self.checkout), previous="a" * 40, entries=[], decisions={})
        undo.write_record(self.data, self.checkout, self.facts, links=None, tools={})

    def note(self):
        subprocess.run([sys.executable, "-m", "backend.upgrade_comparison", "note", self.data, "a" * 40, "returned"],
                       cwd=REPO, capture_output=True, timeout=60)

    def scheduled(self):
        """The first step ends it, before anything touches a service: the count of the backups cannot be read."""
        done = subprocess.run([REPO / "deploy/backup-scheduled"], capture_output=True, encoding="utf-8", timeout=60,
                              env={**os.environ, "MV_DATA": str(self.data), "VISION_AI_PYTHON": sys.executable, "MV_BACKUP_KEEP": "many"})
        assert done.returncode, done.stderr
        raise ValueError(done.stderr)

    def list_of_losses(self):
        code = ("import sys, backend.upgrade_return as u; u.losses = lambda data: [dict(kind='verdict', id='1', projectName='p')]; "
                "u.after_start = lambda *_: []; u.main()")
        done = subprocess.run([sys.executable, "-c", code, "losses", self.data, "--list", self.data / LIST], cwd=REPO,
                              capture_output=True, encoding="utf-8", timeout=60)
        if done.returncode:
            raise ValueError(done.stderr)


def server(place, command):
    done = subprocess.run([sys.executable, "-m", "backend.team_server", command, "--data", place.data], cwd=REPO, capture_output=True,
                          encoding="utf-8", timeout=60, stdin=subprocess.DEVNULL)
    if done.returncode:
        raise ValueError(done.stderr)


def locked(place):
    with undo._between_upgrades(place.data):
        pass


def success(place):
    team_restore.record_backup(place.data, dict(result="succeeded", kind="scheduled", archive="a.tar.gz", sizeBytes=1))


def rotated(place):
    backup_rotation.rotate(place.data, 1, SCHEDULED)


def follows(place):
    database(place.data / "inspection-copies.sqlite", "create table copies(output text, path text)",
             "insert into copies values('/out','합격/a')")
    database(place.data / upgrade_changes.FOLDERS, "create table folders(name text, output text)", "insert into folders values('o','/out')")
    undo._records_follow(place.data, place.data / BESIDE, [("o", "합격/b", "합격/a")])


LIST = "backups/upgrades/records/list.json"
# name of the tool: (what it does, the names in the data folder it does it to)
TOOLS = {
    "repair": (lambda p: undo._repair(p.data / BESIDE, ["projects/p/photo.png"], p.archive),
               [BESIDE / "projects/p/photo.png", BESIDE / "projects/p/photo.png.from-backup"]),
    "record": (lambda p: undo.write_record(p.data, p.checkout, p.facts), [Path(undo.KEPT) / undo.RECORD, ".before-upgrade/return.json.tmp"]),
    "verify": (lambda p: undo.verify(p.data, p.checkout), [Path(undo.KEPT) / undo.RECORD]),
    "discard": (lambda p: undo.discard(p.data, p.checkout), [Path(undo.KEPT) / undo.RECORD]),
    "expire": (locked, ["backups/upgrade.lock"]),
    "copy period": (lambda p: undo._ask_for_the_copy_period(p.data),
                    ["server-settings/copy-retention-confirm.json", "server-settings/copy-retention-confirm.json.tmp"]),
    "sessions": (lambda p: undo._end_sessions(p.data), ["accounts/accounts.sqlite"]),
    "moved copies": (follows, [BESIDE / "inspection-copies.sqlite"]),
    "list of losses": (Place.list_of_losses, [LIST, LIST + ".tmp"]),
    "comparison report": (Place.note, [comparison.REPORTS / f"{REPORT}.json", comparison.REPORTS / f"{REPORT}.json.tmp"]),
    "approval": (lambda p: comparison.approval_for(p.data, "a" * 40, [{}]), [comparison.REPORTS / f"{REPORT}.approval.json"]),
    "references": (lambda p: comparison.references(p.data), [comparison.REFERENCES]),
    "backup record": (success, ["backups/history.json"]),
    "rotation": (rotated, [f"backups/scheduled/{name}" for name in ("order.json", "successes.json", "damaged.json")]),
    "first count": (lambda p: backup_schedule.begin_count(p.data), ["backups/schedule-started"]),
    "scheduled backup": (Place.scheduled, ["backups/last-scheduled-failure"]),
    "first account": (lambda p: server(p, "init"), ["accounts/accounts.sqlite", "accounts/accounts.sqlite-journal"]),
    "before an upgrade": (lambda p: undo.room(p.data, p.checkout),
                          ["projects/p/v2/line-decisions.sqlite", "projects/p/v2/line-decisions.sqlite-wal", "accounts/accounts.sqlite",
                           "projects/p/v2/line-decisions.sqlite.new-journal", "inspection-folders.sqlite"]),
    "before a return": (lambda p: undo._ask_first(p.data, p.checkout, p.facts),
                        [BESIDE / "projects/p/v2/line-decisions.sqlite", BESIDE / "accounts/accounts.sqlite"]),
}
CASES = [pytest.param(tool, str(name), kind, id=f"{tool}-{Path(name).name}-{kind}")
         for tool, (_, names) in TOOLS.items() for name in names for kind in ("link", "empty link", "folder", "second name", "pipe")
         if kind != "folder" or Path(name).parent != Path()]   # the data folder itself may be a link
ACCOUNT = b'{"next": "", "covers": [], "references": {}}'


def facts(path):
    if not os.path.lexists(path):
        return None
    info = path.lstat()
    return path.read_bytes(), stat.S_IMODE(info.st_mode), info.st_mtime_ns


def plant(place, name, kind):
    """What the service left. Returns the file outside that it leads to."""
    path = place.data / name
    outside = place.outside / path.name
    if kind == "folder":   # the whole folder went outside, and what the tool wants lies there
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(path.parent, place.outside / "folder")
        path.parent.symlink_to(place.outside / "folder")
        outside = place.outside / "folder" / path.name
        if not outside.exists():
            outside.write_bytes(ACCOUNT)
    else:
        if path.is_file():   # a tool that follows would find what it expects
            shutil.copyfile(path, outside)
        else:
            outside.write_bytes(ACCOUNT)
        path.unlink(missing_ok=True)
        path.parent.mkdir(parents=True, exist_ok=True)
        {"link": lambda: path.symlink_to(outside), "empty link": lambda: path.symlink_to(outside), "second name": lambda: os.link(outside, path),
         "pipe": lambda: os.mkfifo(path)}[kind]()
    if kind == "empty link":
        outside.unlink()
        return outside
    outside.chmod(0o640)
    os.utime(outside, (1_700_000_000, 1_700_000_000))
    return outside


@pytest.mark.parametrize("tool, name, kind", CASES)
def test_no_tool_leaves_the_data_folder_or_waits_for_ever(tmp_path, monkeypatch, tool, name, kind):
    monkeypatch.delenv("MODU_BACKUP_MAX_AGE_SECONDS", raising=False)
    monkeypatch.setattr(undo, "_git", lambda *_: "")   # the kept release is on record
    place = Place(tmp_path, prepared=tool == "scheduled backup")
    outside = plant(place, name, kind)
    before, there = facts(outside), sorted(path.name for path in outside.parent.iterdir())

    def waits(*_):
        pytest.fail(f"{tool} waits for ever at {name}")
    signal.signal(signal.SIGALRM, waits)
    signal.alarm(60)
    try:
        TOOLS[tool][0](place)
        said = None
    except (undo.Refused, OSError, ValueError, sqlite3.Error) as exc:
        said = str(exc)
    except subprocess.TimeoutExpired:
        pytest.fail(f"{tool} waits for ever at {name}")
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, signal.SIG_DFL)
    assert facts(outside) == before
    assert sorted(path.name for path in outside.parent.iterdir()) == there, "nothing was put beside it either"
    if tool.startswith("before "):   # asked before anything is changed: it has to say so
        assert said and "데이터 폴더 안의 항목이" in said, said
    if said is not None and "MV_BACKUP_KEEP" not in said:   # refused: in Korean, and it says where
        assert re.search("바로 가기|하드 링크|일반 파일|데이터 폴더 밖|만들 때와 달라|백업에", said), said


def test_a_refusal_names_the_item_and_what_to_do(tmp_path):
    place = Place(tmp_path)
    ledger = place.data / "projects/p/v2/line-decisions.sqlite"
    for kind, word in (("link", "바로 가기를 지운 뒤"), ("second name", "하드 링크"), ("pipe", "일반 파일이 아니라서")):
        kept = ledger.read_bytes()
        plant(place, "projects/p/v2/line-decisions.sqlite", kind)
        with pytest.raises(OSError) as refused:
            undo.room(place.data, place.checkout)
        assert str(ledger) in str(refused.value) and word in str(refused.value) and "다시 실행하십시오" in str(refused.value)
        ledger.unlink()
        ledger.write_bytes(kept)
    undo.room(place.data, place.checkout)


def test_what_an_administrator_arranged_goes_on_working(tmp_path):
    """The data folder is a link, weights lie on another disk, a folder was moved within the data, and an output folder is
    registered through a link."""
    place = Place(tmp_path)
    (tmp_path / "name").symlink_to(place.data)
    data = tmp_path / "name"
    (tmp_path / "disk").mkdir()
    (place.data / "weights").symlink_to(tmp_path / "disk")
    (place.data / "store").mkdir()
    shutil.move(place.data / "accounts/accounts.sqlite", place.data / "store/accounts.sqlite")
    (place.data / "accounts/accounts.sqlite").symlink_to("../store/accounts.sqlite")
    (tmp_path / "out").symlink_to(tmp_path / "disk")
    database(place.data / upgrade_changes.FOLDERS, "create table folders(name text, output text)",
             f"insert into folders values('o','{tmp_path / 'out'}')")
    undo.room(data, place.checkout)
    undo._ask_for_the_copy_period(data)
    undo._end_sessions(data)
    assert undo._outputs(data) == {"o": str(tmp_path / "out")}
    with closing(sqlite3.connect(place.data / "store/accounts.sqlite")) as db:
        assert db.execute("select count(*) from sessions").fetchone() == (0,)
    assert json.loads((place.data / "server-settings/copy-retention-confirm.json").read_text())["value"] == 1


def test_a_link_in_the_kept_copy_is_not_followed_when_it_is_removed(tmp_path):
    place = Place(tmp_path)
    (place.outside / "keep").write_text("keep")
    place.outside.chmod(0o500)
    (place.data / undo.KEPT / "elsewhere").symlink_to(place.outside)
    closed = place.data / BESIDE / "closed"
    (closed / "inside").mkdir(parents=True)
    (closed / "inside").chmod(0)
    closed.chmod(0)
    undo.discard(place.data, place.checkout)
    assert not (place.data / undo.KEPT).exists()
    assert (place.outside / "keep").read_text() == "keep" and stat.S_IMODE(place.outside.stat().st_mode) == 0o500
    place.outside.chmod(0o700)


def test_a_backup_is_not_turned_into_a_copy_over_foreign_names(tmp_path, monkeypatch):
    place = Place(tmp_path)
    undo.discard(place.data, place.checkout)
    plant(place, "projects/p/v2/line-decisions.sqlite", "second name")
    monkeypatch.setattr(return_from_backup, "read_archive", lambda _: pytest.fail("went on"))
    with pytest.raises(OSError, match="하드 링크"):
        return_from_backup.prepare(place.data, place.checkout, "before.tar.gz", tmp_path)
    assert not (place.data / undo.KEPT).exists()


# ---------- the scripts ----------

def test_the_scripts_share_one_function():
    """deploy/upgrade runs from a temporary file and cannot read a file beside it."""
    def of(name):
        text = (REPO / "deploy" / name).read_text(encoding="utf-8")
        return text[text.index("refuse_foreign() {"):].partition("\n}\n")[0]
    assert of("upgrade") == of("data-names")


@pytest.mark.parametrize("kind", ["link", "folder", "pipe"])
@pytest.mark.parametrize("tool", ["backup", "resume-after-backup", "upgrade"])
def test_a_script_does_not_open_a_foreign_lock(service, tmp_path, tool, kind):  # noqa: F811
    root, env, tmp = service
    place = Place(tmp_path / "of", prepared=True)
    shutil.rmtree(tmp / "data")
    place.data.rename(tmp / "data")
    place.data = tmp / "data"
    outside = plant(place, "backups/upgrade.lock", kind)
    before = facts(outside)
    if tool == "resume-after-backup":
        (tmp / "state").write_text("inactive\n")
        (root / ".team-service-stopped.log").write_text(f"{tmp / 'data'}\n")
        assert run(service, tool).returncode == 0
        assert (tmp / "state").read_text() == "active\n", "a foreign lock is no reason to leave the service down"
    else:
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        arguments = [str(root), "/bin/true", "a" * 40] if tool == "upgrade" else ["--stop-service", str(tmp / "b.tar.gz")]
        reply = run(service, tool, *arguments, VISION_AI_PYTHON="/bin/true")
        assert reply.returncode == 1 and "데이터 폴더 안의 항목이" in reply.stderr and "backups" in reply.stderr, reply.stderr
        assert (tmp / "state").read_text() == "active\n"
    assert facts(outside) == before


@pytest.mark.parametrize("kind", ["link", "empty link", "folder", "second name", "pipe"])
def test_the_installation_starts_the_count_inside_the_data_folder(tmp_path, kind):
    place = Place(tmp_path)
    outside = plant(place, "backups/schedule-started", kind)
    before = facts(outside)
    script = (REPO / "deploy/install-service").read_text(encoding="utf-8")
    line = next(line.strip() for line in script.splitlines() if "schedule-started" in line)
    done = subprocess.run(["bash", "-c", f'set -e; data=$1; [[ ! -f deploy/data-names ]] || . deploy/data-names; {line}', "-", place.data],
                          cwd=REPO, capture_output=True, encoding="utf-8", timeout=20)
    assert facts(outside) == before
    assert done.returncode == (kind == "folder")
    if kind != "folder":
        made = place.data / "backups/schedule-started"
        assert stat.S_ISREG(made.lstat().st_mode) and abs(made.stat().st_mtime - datetime.now(timezone.utc).timestamp()) < 60


def test_a_folder_that_another_run_makes_at_the_same_moment_is_used(tmp_path):
    """Two scheduled backups on a new installation: both find no folder, and one is first."""
    done = subprocess.run(["bash", "-c", '. deploy/data-names; mkdir() { command mkdir "$@"; command mkdir "$@"; }; '
                           'in_data "$1" backups/scheduled pwd', "-", tmp_path], cwd=REPO, capture_output=True, encoding="utf-8", timeout=20)
    assert (done.returncode, done.stdout, done.stderr) == (0, f"{tmp_path.resolve()}/backups/scheduled\n", "")


@pytest.mark.parametrize("there", ["file", "nothing", "link", "second name"])
def test_a_full_disk_still_leaves_the_time_of_the_failure(tmp_path, there):
    place = Place(tmp_path)
    marker = place.data / "backups/last-scheduled-failure"
    outside = place.outside / "file"
    outside.write_text("of the account")
    if there == "file":
        marker.write_text("an earlier reason")
        os.utime(marker, (1, 1))
    elif there == "link":
        marker.symlink_to(outside)
    elif there == "second name":
        os.link(outside, marker)
    os.utime(outside, (1, 1))
    before = facts(outside)
    # Nothing can be written: a limit of the process stands for the full disk.
    subprocess.run(["bash", "-c", '. deploy/data-names; trap "" XFSZ; ulimit -f 0; in_data "$1" backups write_line last-scheduled-failure why',
                    "-", place.data], cwd=REPO, capture_output=True, timeout=20)
    assert facts(outside) == before
    at, reason = backup_schedule.failure(place.data)
    assert at and at > 1_700_000_000 and reason != "of the account"


def test_removing_the_data_folder_reaches_no_file_outside(site):  # noqa: F811
    root, env, tmp = site
    outside = tmp / "outside"
    outside.write_text("keep")
    real = tmp / "disk/data"
    (real / "closed").mkdir(parents=True)
    os.link(outside, real / "second")
    outside.chmod(0o400)
    (real / "closed").chmod(0)
    (tmp / "data").symlink_to(real)
    before = facts(outside)
    done = subprocess.run(["bash", str(root / "deploy/uninstall"), "--purge-data"], cwd=root, env=env, text=True,
                          capture_output=True, input=f"{tmp / 'data'}\n", timeout=60)
    assert done.returncode == 0, done.stderr
    assert facts(outside) == before
    assert not real.exists() and not os.path.lexists(tmp / "data"), "what was agreed to is gone, not only the link to it"
