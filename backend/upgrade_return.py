"""Keep the installed release and its data as they are, and put both back when an upgrade does not go through.

deploy/upgrade runs this file of the new release with the Python of the old one, so it uses the standard library only.

    room     DATA CHECKOUT                              before anything stops: can a copy be kept, and is there space
    keep     DATA CHECKOUT PREVIOUS NEXT ARCHIVE        after the backup, with the service stopped
    losses   DATA [--list FILE]                         what was recorded or changed since; prints a digest of that list
    put-back DATA CHECKOUT [--accept-loss DIGEST]       code, runtimes and data together
    verify   DATA CHECKOUT                              the kept tools and the record are the ones that were written
    starting DATA CHECKOUT                              the verdicts were compared: the new release may start
    started  DATA REVISION [--named]                    wait until the started service answers; --named: with REVISION
    opened   DATA CHECKOUT                              from now on only a person decides about a return
    discard  DATA CHECKOUT                              give up the way back, once the upgrade is through
    forget   DATA CHECKOUT                              the same after a return
    expire   DATA CHECKOUT                              discard a copy older than MV_KEEP_PREVIOUS_DAYS (14)

What is kept: every top-level entry of the data folder except LEFT, in DATA/.before-upgrade, and the installed runtimes
(.team-*) and the built web screens in CHECKOUT/.team-previous. Files that are only ever written once under their name
(photos, model weights, installed packages) are kept as hard links and take no space. Everything else, databases first
of all, is a real copy. Each link is compared with its recorded size and time before it is put back: a file the new
release wrote into after all is taken from the backup instead.

The server may write into the data folder, and the tool here runs as the account that installed it. So the tools of a
return are kept in the checkout, with the digests of the tools, of the record and of the list of links (SEAL). Nothing
is run, moved or deleted before they agree, and no path is taken from a file in the data folder.

Everything here can be cut at any point and run again: entries move by renaming, and an entry that is no longer in the
kept folder has already been put back. While the data is half exchanged it carries MARKER_FILE, the mark of an unfinished
restore: no release that knows the mark starts on it.

There is one way back. When the kept copy is gone, return_from_backup.py makes it again from the backup, and the return
is this one.
"""

import argparse
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import errno
import fcntl
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import ssl
import subprocess
import sys
import tarfile
import time

if __package__:
    from . import upgrade_changes
else:
    import upgrade_changes

KEPT = ".before-upgrade"       # in the data folder
RUNTIMES = ".team-previous"    # in the checkout
RECORD = "return.json"         # written last: a folder without it is an unfinished copy
LINKS = "links.jsonl"
RESTORED = "last-restore.json"  # team_restore.RESTORE_STATUS, of a copy made from a backup
TOOLS = "tools"                # in RUNTIMES, with SEAL: only the installing account writes there
SEAL = "seal.json"
AFTER = re.compile(r"\.after-upgrade-\d{8}T\d{6}Z")
MARKER_FILE = ".team-restore-incomplete"  # team_restore.INCOMPLETE
NOTES = ".upgrade-returns"     # in the checkout: what a return has undone, to be done again
# The backups stay, so do temporary files and caches: nothing in them decides a verdict or is a record. lost+found
# belongs to the file system: it is there when the data folder is a mount point, and only root may read or move it.
LEFT = {"backups", "tmp", "cache", "lost+found", KEPT, MARKER_FILE}
ONCE = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp",
        ".pt", ".pth", ".onnx", ".bin", ".safetensors", ".ckpt", ".npz"}
SPARE = 256 * 1024**2
HOLD_KEYS = ("driftHold", "driftHoldHistory")
MARKER = "@modu-vision-team:"


class Refused(Exception):
    """The message is for the administrator."""


class LossNotAccepted(Refused):
    """Records would be lost and nobody has accepted this list."""


def now():
    return datetime.now(timezone.utc).isoformat()


def write_json(path, value):
    """The server can write in the data folder: never through a link it left there."""
    scratch = path.with_name(path.name + ".tmp")
    scratch.unlink(missing_ok=True)
    with os.fdopen(os.open(scratch, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(scratch, path)


def record(data):
    path = data / KEPT / RECORD
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _tools(folder):
    return {path.name: _digest(path) for path in sorted(folder.iterdir()) if path.is_file()} if folder.is_dir() else {}


def write_record(data, checkout, facts, **more):
    """The record, with its digest in the checkout. Between the two writes both versions of it count."""
    path, seal = data / KEPT / RECORD, checkout / RUNTIMES / SEAL
    try:
        known = json.loads(seal.read_text(encoding="utf-8"))
    except FileNotFoundError:
        known = {"record": []}
    known.update(more)
    text = json.dumps(facts, ensure_ascii=False)
    following = hashlib.sha256(text.encode()).hexdigest()
    write_json(seal, dict(known, record=[*known["record"][-1:], following]))
    write_json(path, facts)
    write_json(seal, dict(known, record=[following]))


def verify(data, checkout):
    """The record, once it and the tools are what was written at the time. None when nothing is kept."""
    try:
        text = (data / KEPT / RECORD).read_bytes()
    except FileNotFoundError:
        return None
    changed = Refused("되돌리기용 사본의 기록이나 도구가 만들 때와 달라 아무것도 실행하거나 지우지 않았습니다. 누가 바꾸었는지 "
                      "확인하십시오.")
    try:
        seal = json.loads((checkout / RUNTIMES / SEAL).read_text(encoding="utf-8"))
        links = data / KEPT / LINKS
        same = (hashlib.sha256(text).hexdigest() in seal["record"] and _tools(checkout / RUNTIMES / TOOLS) == seal["tools"]
                and (_digest(links) if links.is_file() else None) == seal["links"])
        facts = json.loads(text)
        names = [*facts.get("entries", []), *facts.get("runtimes", [])]
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise changed from exc
    outside = [name for name in names if not isinstance(name, str) or Path(name).name != name or name in {".", ".."}
               or _stays(name)]
    if not same or outside or facts.get("checkout") != str(checkout) or any(
            not name.startswith(".team-") or name == RUNTIMES for name in facts.get("runtimes", [])):
        raise changed
    return facts


def mark(data, checkout, **fields):
    kept = verify(data, checkout)
    if kept is None:
        raise Refused("되돌릴 사본이 없습니다.")
    write_record(data, checkout, dict(kept, **fields))


@contextmanager
def data_lock(data, wait=30.0):
    """The lock the server holds while it runs: nothing is copied or moved under a running server."""
    fd = os.open(data, os.O_RDONLY | os.O_DIRECTORY)
    try:
        until = time.monotonic() + wait
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= until:
                    raise Refused("데이터 폴더를 쓰는 서버나 백업이 아직 실행 중입니다. "
                                  "deploy/teamctl status로 서비스가 멈춘 것을 확인하십시오.") from None
                time.sleep(.25)
        yield
    finally:
        os.close(fd)


# ---------- keeping ----------

def written_once(path, runtime):
    if runtime:
        # Package installers replace a file, they never write into one: the installed files are links into their
        # cache already. The environment's own few files (settings, activation scripts, markers) are rewritten.
        inside = path.parts[path.parts.index("site-packages") + 1:] if "site-packages" in path.parts else ()
        return len(inside) > 1
    return path.suffix.lower() in ONCE or re.fullmatch(r"\d+|[0-9a-f]{64}", path.name) is not None


def _stays(name):
    """Entries at the top of the data folder that neither the copy nor the exchange touches."""
    return name in LEFT or name.startswith(".after-upgrade-")


def entries(data):
    return sorted(path.name for path in data.iterdir() if not _stays(path.name))


def mount_points():
    """Also a folder bound from the same file system, which os.path.ismount does not see."""
    try:
        lines = os.fsdecode(Path("/proc/self/mountinfo").read_bytes()).split("\n")
    except OSError:
        return set()
    return {re.sub(r"\\([0-7]{3})", lambda code: chr(int(code[1], 8)), line.split(" ")[4]) for line in lines if line}


def refuse_mounts(data):
    """A mount point cannot be renamed. What stays (backups on a volume of their own) may be one."""
    for point in sorted(mount_points()):
        if Path(point).is_relative_to(data) and point != str(data) and not _stays(Path(point).relative_to(data).parts[0]):
            raise Refused(f"데이터 폴더 안에 따로 마운트한 폴더가 있습니다: {point}. 데이터를 되돌릴 때 함께 옮길 수 없습니다. "
                          "서비스를 멈추고 이 폴더의 내용을 데이터 폴더와 같은 디스크에 둔 뒤 다시 실행하십시오.")


def runtimes(checkout):
    return sorted(path.name for path in checkout.glob(".team-*")
                  if path.name != RUNTIMES and path.is_dir() and not path.is_symlink())


def _scan(folder):
    """(path, stat) of every file below, never following a link to a folder."""
    def failed(error):
        raise error
    for here, _, files in os.walk(folder, onerror=failed):
        for name in files:
            path = Path(here) / name
            yield path, path.lstat()


def room(data, checkout):
    """Bytes a copy needs now, after checking that one can be kept and put back at all."""
    unfinished = verify(data, checkout)
    if unfinished and unfinished["phase"] != "opened":
        raise Refused("끝나지 않은 업그레이드가 있습니다. 먼저 이전 버전으로 되돌리십시오: "
                      f"{checkout / RUNTIMES / TOOLS / 'upgrade'} --return {checkout} {checkout / 'deploy' / 'teamctl'}")
    refuse_mounts(data)
    device = data.stat().st_dev
    need = photos = 0
    for name in entries(data):
        top = data / name
        if top.is_symlink():
            if top.is_dir():
                print(f"확인 필요 · {name}은(는) 바로 가기입니다. 데이터 폴더 밖에 있는 내용은 자동으로 되돌리지 않습니다.")
            continue
        for folder, dirs, _ in os.walk(top) if top.is_dir() else ():
            for path in [Path(folder)] + [Path(folder) / child for child in dirs]:
                if not path.is_symlink() and path.lstat().st_dev != device:
                    raise Refused(f"데이터 폴더 안의 {path.relative_to(data)}이(가) 다른 디스크에 있어 업그레이드가 실패했을 때 "
                                  "자동으로 되돌릴 수 없습니다. 데이터 폴더 전체를 한 디스크에 두고 다시 실행하십시오.")
        for path, info in _scan(top) if top.is_dir() else [(top, top.lstat())]:
            if written_once(path.relative_to(data), False):
                photos += info.st_size
            else:
                need += info.st_size
    small = 0
    for name in runtimes(checkout):
        for path, info in _scan(checkout / name):
            if not written_once(path.relative_to(checkout), True):
                small += info.st_size
    dist = checkout / "web" / "dist"
    small += sum(info.st_size for _, info in _scan(dist)) if dist.is_dir() else 0
    # The backup comes first and takes at least the photos and models: they do not get smaller in an archive.
    backups = data / "backups"
    if backups.is_dir() and backups.stat().st_dev != device:
        wanted = ((data, need), (checkout, small), (backups, photos))
    else:
        wanted = ((data, need + photos), (checkout, small))
    for folder, size in wanted:
        free = shutil.disk_usage(folder).free
        if free < size + SPARE:
            raise Refused("업그레이드 전 백업과 업그레이드가 실패했을 때 되돌릴 사본을 둘 공간이 부족합니다. "
                          f"{folder} · 필요 {size + SPARE:,} 바이트 · 여유 {free:,} 바이트")
    return need + small


def _keep_tree(source, target, base, links, *, runtime=False):
    if source.is_symlink():
        os.symlink(os.readlink(source), target)
        return
    if not source.is_dir():
        _keep_file(source, target, base, links, runtime)
        return
    target.mkdir(mode=0o700)
    with os.scandir(source) as found:
        for entry in sorted(found, key=lambda item: item.name):
            _keep_tree(Path(entry.path), target / entry.name, base, links, runtime=runtime)
    shutil.copystat(source, target)


def _keep_file(source, target, base, links, runtime):
    info = source.lstat()
    if not (info.st_mode & 0o170000) == 0o100000:
        return  # a socket or pipe of a stopped process
    relative = source.relative_to(base)
    if written_once(relative, runtime):
        try:
            os.link(source, target)
            links.write(json.dumps([relative.as_posix(), info.st_size, info.st_mtime_ns]) + "\n")
            return
        except OSError as exc:
            if exc.errno not in (errno.EXDEV, errno.EPERM, errno.EMLINK, errno.ENOTSUP):
                raise
    shutil.copy2(source, target)


def ledgers(folder):
    """{project folder name: path of its decision ledger}."""
    projects = folder / "projects"
    found = {}
    for project in sorted(projects.iterdir()) if projects.is_dir() else ():
        path = project / "v2" / "line-decisions.sqlite"
        if not project.is_symlink() and path.is_file() and not path.is_symlink():
            found[project.name] = path
    return found


def _open(path):
    return closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True))


def _tables(db):
    return {name for name, in db.execute("select name from sqlite_master where type='table'")}


def decision_counts(folder):
    counts = {}
    for name, path in ledgers(folder).items():
        with _open(path) as db:
            counts[name] = db.execute("select count(*) from decisions").fetchone()[0] if "decisions" in _tables(db) else 0
    return counts


def _git(checkout, *args):
    return subprocess.run(["git", *args], cwd=checkout, capture_output=True, encoding="utf-8", check=True).stdout.strip()


def _hide(checkout):
    """The previous release does not know the kept folder's name. Git must not call it a local change."""
    path = Path(_git(checkout, "rev-parse", "--git-path", "info/exclude"))
    path = path if path.is_absolute() else checkout / path
    path.parent.mkdir(parents=True, exist_ok=True)
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    if missing := [f"/{name}/" for name in (RUNTIMES, NOTES) if f"/{name}/" not in text.splitlines()]:
        path.write_text(text + ("" if not text or text.endswith("\n") else "\n") + "\n".join(missing) + "\n",
                        encoding="utf-8")


def keep(data, checkout, previous, following, archive, tools=None):
    discard(data, checkout, opened_only=True)
    kept, code = data / KEPT, checkout / RUNTIMES
    with data_lock(data):
        kept.mkdir(mode=0o700)
        _hide(checkout)
        code.mkdir(mode=0o700)
        names, installed = entries(data), runtimes(checkout)
        with (kept / LINKS).open("w", encoding="utf-8") as links:
            (kept / "data").mkdir(mode=0o700)
            for name in names:
                _keep_tree(data / name, kept / "data" / name, data, links)
        with (code / LINKS).open("w", encoding="utf-8") as links:
            for name in installed:
                _keep_tree(checkout / name, code / name, checkout, links, runtime=True)
        dist = checkout / "web" / "dist"
        if dist.is_dir():
            shutil.copytree(dist, code / "web-dist", symlinks=True)
        if tools:
            shutil.copytree(tools, code / TOOLS, ignore=shutil.ignore_patterns("__pycache__"))
        os.sync()
        branch = subprocess.run(["git", "symbolic-ref", "-q", "--short", "HEAD"], cwd=checkout,
                                capture_output=True, encoding="utf-8").stdout.strip()
        write_record(data, checkout, dict(
            version=1, previous=previous, branch=branch or None, next=following, checkout=str(checkout), archive=str(archive),
            keptAt=now(), phase="switching", openedAt=None, entries=names, runtimes=installed, web=dist.is_dir(),
            decisions=decision_counts(kept / "data")), tools=_tools(code / TOOLS), links=_digest(kept / LINKS))


def discard(data, checkout, *, opened_only=False):
    kept = verify(data, checkout)
    if opened_only and kept and kept["phase"] != "opened":
        raise Refused("끝나지 않은 업그레이드의 사본은 지우지 않습니다. 먼저 이전 버전으로 되돌리십시오.")
    (data / KEPT / RECORD).unlink(missing_ok=True)  # from here on it is an unfinished copy to everybody
    for folder in (data / KEPT, checkout / RUNTIMES):
        if folder.is_symlink():
            raise Refused(f"{folder}은(는) 바로 가기입니다. 확인한 뒤 직접 지우십시오.")
        if folder.exists():
            _remove(folder)


def keep_days():
    try:
        return max(0, int(os.environ.get("MV_KEEP_PREVIOUS_DAYS") or 14))
    except ValueError:
        return 14


def _over(kept, days):
    if not kept or kept["phase"] != "opened":
        return False
    return (datetime.now(timezone.utc) - datetime.fromisoformat(kept["openedAt"])).total_seconds() >= days * 86400


@contextmanager
def _between_upgrades(data):
    """Whether no upgrade and no return is under way, and none can begin meanwhile."""
    (data / "backups").mkdir(exist_ok=True)
    with (data / "backups" / "upgrade.lock").open("ab") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            yield True


def expire(data, checkout, days):
    """Deleted photos stay on the disk as long as the copy names them, so it does not stay for good."""
    if not (checkout / RUNTIMES).exists():
        return False
    with _between_upgrades(data) as free:
        kept = verify(data, checkout) if free else None
        # The server removed its part already (expire_data): the runtimes are left, which it may not touch.
        if not free or kept and not _over(kept, days):
            return False
        discard(data, checkout, opened_only=True)
    return True


def expire_data(data, days):
    """The part in the data folder, photos included. The server does this itself: not every site has a timer."""
    if not _over(record(data), days):
        return False
    with _between_upgrades(data) as free:
        if not free or not _over(record(data), days) or (data / KEPT).is_symlink():
            return False
        (data / KEPT / RECORD).unlink()
        _remove(data / KEPT)
    return True


def _remove(folder):
    for here, dirs, _ in os.walk(folder):
        for name in dirs:
            path = Path(here) / name
            if not path.is_symlink():
                path.chmod(0o700)
    shutil.rmtree(folder)


# ---------- what a return would lose ----------

def _state(project):
    """(project settings, {photo: its label and when it was confirmed}, job numbers)."""
    path = project / "v2" / "catalog.sqlite"
    if not path.is_file():
        return {}, {}, set()
    with _open(path) as db:
        tables = _tables(db)
        row = db.execute("select body from meta where id=1").fetchone() if "meta" in tables else None
        photos = {row[0]: row[1:] for row in db.execute("select id,label,json_extract(body,'$.reviewedAt') from photos")
                  } if "photos" in tables else {}
        jobs = {row[0] for row in db.execute("select id from jobs")} if "jobs" in tables else set()
    return (json.loads(row[0]) if row and row[0] else {}), photos, jobs


def _answers(body, project=None):
    """{what was done on this record: whether it is one of the server's own rows}: the actions, and the answers to the
    regions of an inspected photo. A record of an earlier release has no region history: with ``project`` it is read
    from the inspection itself."""
    done = {}
    for row in body.get("overrideHistory") or []:
        known = isinstance(row, dict)
        act = row["act"] if known and isinstance(row.get("act"), dict) else {}
        # A return is written in the name of whoever changed the first decision, a repeat in the name of its author,
        # and a decision of a release that kept no history (``unverified``) in the name of its reviewer.
        done[json.dumps([row.get("actor"), row.get("at")] if known else row, sort_keys=True)] = bool(
            known and (row.get("actor") == "server" or act.get("kind") in ("return", "carried") or act.get("unverified")))
    regions = body.get("regionHistory")
    if not isinstance(regions, list):
        regions = []
    if project and not regions:
        run, _, photo = str(body.get("decisionId") or "").rpartition("-")
        path = project / "v2" / "inspections" / run / "run.sqlite"
        if run and path.is_file() and not path.is_symlink():
            with _open(path) as db:
                if "region_decisions" in _tables(db):
                    regions = [dict(id=row[0]) for row in
                               db.execute("select id from region_decisions where pid=?", (photo,))]
    done.update({f"region {row.get('id')}": False for row in regions})
    return done


def _changed_decisions(before, after, earlier_project):
    """(entry as it was or None, entry now) of each decision that is new or that a person has changed since."""
    with _open(after) as db:
        if "decisions" not in _tables(db):
            return
        old = False
        if before is not None:
            db.execute("attach database ? as old", (before.resolve().as_uri() + "?mode=ro",))
            old = db.execute("select 1 from old.sqlite_master where type='table' and name='decisions'").fetchone()
        rows = db.execute("select null,body from decisions order by at,id" if not old else
                          """select old.decisions.body, main.decisions.body from main.decisions
                             left join old.decisions on old.decisions.id=main.decisions.id
                             where old.decisions.body is null or old.decisions.body is not main.decisions.body
                             order by main.decisions.at, main.decisions.id""")
        for earlier, body in rows:
            earlier, body = json.loads(earlier) if earlier else None, json.loads(body)
            # The first start alone brings the records up to date, and ends every carried pass with a row of its own in
            # the history. Only what a person did counts as a change.
            if earlier is None:
                yield earlier, body
            else:
                known = _answers(earlier, earlier_project if body.get("regionHistory") else None)
                if any(not own and what not in known for what, own in _answers(body).items()):
                    yield earlier, body


def _would_pass(body):
    return bool(body.get("modelVerdict") == "OK" or body.get("modelWouldPass")
                or (body.get("fieldAssignment") or {}).get("wouldPass"))


# The rule about people's opinions is the product's (backend/api/v2/opinions.py), read from the installed release this
# tool runs in. The packages are entered by path: importing them whole starts the server's modules and takes seconds.
ASK_OPINIONS = """
import json, sys, types
for name in ("backend", "backend.api", "backend.api.v2"):
    sys.modules[name] = types.ModuleType(name)
    sys.modules[name].__path__ = [name.replace(".", "/")]
from backend.api.v2 import opinions
print(json.dumps([opinions.defect_opinion_stands(record, dict(reviewResults=results))
                  for record, results in json.load(sys.stdin)]))
"""


def _defects(asked):
    """For each (record, answers of the second check): does a person's defect opinion about the part count?"""
    if not asked:
        return []
    python = Path(".team-backend/bin/python").absolute()
    done = subprocess.run([python if os.access(python, os.X_OK) else sys.executable, "-B", "-c", ASK_OPINIONS],
                          input=json.dumps(asked), capture_output=True, encoding="utf-8", errors="replace")
    try:
        found = json.loads(done.stdout) if done.returncode == 0 else None
    except ValueError:
        found = None
    return found if isinstance(found, list) and len(found) == len(asked) else None


def _reviews(state):
    found = state.get("reviewResults")
    return found if isinstance(found, dict) else {}


def _review_losses(state, old_state, add):
    """What people answered in the review queue: a second person's agreement is kept nowhere else."""
    for key, value in sorted(_reviews(state).items()):
        if value != _reviews(old_state).get(key):
            value = value if isinstance(value, dict) else {}
            add("review", key, time=value.get("at"), name=value.get("name"), partId=value.get("partId"))


def _reject_stops(path):
    if path is None:
        return {}
    with _open(path) as db:
        return dict(db.execute("select model,body from reject_safety")) if "reject_safety" in _tables(db) else {}


def _project_losses(project, earlier, ledger_before, add, unread):
    """The records of one project that the kept copy does not have."""
    if not earlier.is_dir():
        add("project", project.name)
    state, photos, jobs = _state(project)
    old_state, old_photos, old_jobs = _state(earlier) if earlier.is_dir() else ({}, {}, set())
    ledger = project / "v2" / "line-decisions.sqlite"
    if ledger.is_file():
        would_pass = []
        for old, body in _changed_decisions(ledger_before, ledger, earlier):
            facts = dict(time=body.get("time"), name=body.get("name"), partId=body.get("partId"),
                         recordedVerdict=body.get("verdict"), reasons=body.get("reasons") or [])
            add("verdict" if old is None else "decision", body.get("decisionId"), **facts)
            if _would_pass(body):
                would_pass.append((body, old, facts))
        defects = _defects([(body, _reviews(state)) for body, _, _ in would_pass]
                           + [(old, _reviews(old_state)) for _, old, _ in would_pass if old])
        if defects is None:
            unread("놓침으로 확인한 불량", "사람의 의견을 읽지 못함")
        else:
            before = iter(defects[len(would_pass):])
            for (body, old, facts), now in zip(would_pass, defects):
                known = next(before) if old else False
                if now and not known:
                    add("miss", body.get("decisionId"), **facts)
    _review_losses(state, old_state, add)
    for key in HOLD_KEYS:
        if state.get(key) and state.get(key) != old_state.get(key):
            values = state[key] if isinstance(state[key], list) else [state[key]]
            known = old_state.get(key) or []
            known = known if isinstance(known, list) else [known]
            for value in values:
                if value not in known:
                    value = value if isinstance(value, dict) else {"value": value}
                    add("hold", key, time=value.get("at") or value.get("since"),
                        details=json.dumps(value, ensure_ascii=False, sort_keys=True)[:500])
    stops = _reject_stops(ledger_before) if earlier.is_dir() else {}
    for model, body in _reject_stops(ledger if ledger.is_file() else None).items():
        if stops.get(model) != body and json.loads(body).get("suspended"):
            add("hold", f"reject_safety:{model}", time=json.loads(body).get("suspendedAt"), details=body[:500])
    for identifier, facts in sorted(photos.items()):
        if identifier not in old_photos:
            add("photo", identifier)
        elif facts != old_photos[identifier]:
            add("label", identifier)
    for identifier in sorted(jobs - old_jobs):
        add("job", identifier)


def losses(data):
    """What a return would undo: every record since, oldest first within a project, then every difference in what grants
    something or decides a verdict (upgrade_changes.ENTRIES). What cannot be read is a row too, never a silence."""
    kept = data / KEPT / "data"
    if record(data) is None:
        raise Refused("되돌릴 사본이 없습니다.")
    before, rows = ledgers(kept), []
    projects = data / "projects"
    for project in sorted(projects.iterdir()) if projects.is_dir() else ():
        if project.is_symlink() or not (project / "project.json").is_file():
            continue
        title = upgrade_changes._title(project)

        def add(kind, identifier, _of=dict(project=project.name, projectName=title), **details):
            rows.append(dict(kind=kind, id=identifier, **_of, **details))

        try:
            _project_losses(project, kept / "projects" / project.name, before.get(project.name), add,
                            lambda label, why: rows.append(upgrade_changes.unread(label, why, project=title)))
        except upgrade_changes.READING as exc:
            rows.append(upgrade_changes.unread("새 기록", f"읽을 수 없음({type(exc).__name__})", project=title))
    return rows + upgrade_changes.compare(data, kept)


def loss_digest(rows):
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]


KINDS = {"verdict": "새 판정", "decision": "기존 판정에 사람이 남긴 확인", "review": "재검 목록에서 남긴 확인",
         "miss": "놓침으로 확인한 불량", "hold": "자동 판정 보류",
         "photo": "추가한 사진", "label": "이름표를 바꾼 사진", "job": "학습·가져오기 작업", "project": "새 프로젝트"}


def loss_text(rows):
    if not rows:
        return ["업그레이드 뒤에 새로 남은 기록이 없고, 권한과 판정 설정도 이전과 같습니다."]
    counts = {kind: sum(row["kind"] == kind for row in rows) for kind in KINDS}
    lines = []
    if any(counts.values()):
        lines.append("되돌리면 다음 기록이 이전 버전의 데이터에 없습니다.")
        lines += [f"- {label} {counts[kind]:,}건" for kind, label in KINDS.items() if counts[kind]]
    if counts["miss"] or counts["hold"]:
        lines.append("  놓침과 보류의 기록이 빠지면 자동 합격의 근거가 실제보다 좋게 계산됩니다. 되돌린 뒤 같은 놓침을 다시 "
                     "기록하고, 보류했던 모델은 자동 합격을 다시 멈추십시오.")
    for kind, title in ((upgrade_changes.CHANGED, "되돌리면 권한과 판정 설정의 다음 변경이 취소됩니다."),
                        (upgrade_changes.UNREAD, "다음 항목은 비교하지 못했습니다. 바뀐 내용이 있는지 화면에서 확인하십시오.")):
        said = [f"- {upgrade_changes.sentence(row)}" for row in rows if row["kind"] == kind]
        lines += [title, *said] if said else []
    lines.append("  감사 기록과 도우미 대화의 변경은 세지 않았습니다. 이 변경도 이전 버전에는 없습니다.")
    return lines


def again_text(rows):
    """The same rows after the return, as what is to be done again."""
    lines = ["되돌리면서 취소된 내용입니다. 필요한 것을 이전 버전에서 다시 하십시오.", ""]
    for row in rows:
        if row["kind"] in KINDS:
            facts = [row["projectName"], row.get("name") or row["id"], row.get("time"),
                     row.get("recordedVerdict") and f"당시 판정 {row['recordedVerdict']}"]
            lines.append(f"- 없어진 기록 · {KINDS[row['kind']]} · "
                         + " · ".join(upgrade_changes.plain(fact) for fact in facts if fact))
        else:
            lines.append(f"- {upgrade_changes.sentence(row)}")
    return "\n".join(lines) + "\n"


# ---------- putting back ----------

def _unchanged(path, size, modified):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    return info.st_size == size and info.st_mtime_ns == modified


def _altered(folder, links):
    """Kept links whose file was written into since. Entries already put back are gone from here and are skipped."""
    with links.open(encoding="utf-8") as rows:
        return [name for name, size, modified in map(json.loads, rows)
                if _unchanged(folder / name, size, modified) is False]


def _repair(kept, names, archive):
    """Take the files from the backup. Unlink first: the kept name still shares its content with the live file."""
    # The names come from the data folder: none may lead out of the copy.
    if archive.parent != kept.parent.parent / "backups" or any(
            Path(name).is_absolute() or ".." in Path(name).parts or
            not (kept / name).parent.resolve().is_relative_to(kept.resolve()) for name in names):
        raise Refused("사본의 기록에 데이터 폴더 밖의 경로가 있어 되돌리지 않았습니다.")
    wanted = set(names)
    with tarfile.open(archive) as tar:
        for item in tar:
            name = item.name.removeprefix("./")
            if name in wanted and item.isfile():
                target = kept / name
                scratch = target.with_name(target.name + ".from-backup")
                with tar.extractfile(item) as source, scratch.open("wb") as stream:
                    shutil.copyfileobj(source, stream)
                scratch.chmod(item.mode & 0o777)
                os.utime(scratch, (item.mtime, item.mtime))
                os.replace(scratch, target)
                wanted.discard(name)
    if wanted:
        raise Refused("이전 파일을 백업에서 찾지 못했습니다: " + ", ".join(sorted(wanted)[:5]))


def _exchange(kept, live, aside, names, current):
    aside.mkdir(mode=0o700, exist_ok=True)
    for name in current:
        if name not in names:
            os.rename(live / name, aside / name)
    for name in names:
        source = kept / name
        if not os.path.lexists(source):
            continue  # an earlier attempt has put it back
        if os.path.lexists(live / name):
            os.rename(live / name, aside / name)
        os.rename(source, live / name)


def _new_aside(data):
    """Where the data of the new release goes. Entries only move within one disk: beside the data folder, or in its
    backups folder when it is a mount point, or in it when the backups have a volume of their own as well."""
    name, points = f".after-upgrade-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}", mount_points()

    def same_disk(folder):
        return folder.stat().st_dev == data.stat().st_dev
    if same_disk(data.parent) and str(data) not in points and os.access(data.parent, os.W_OK):
        return data.with_name(data.name + name)
    backups = data / "backups"
    backups.mkdir(exist_ok=True)
    return (backups if same_disk(backups) and str(backups) not in points else data) / name


def _aside(data, checkout):
    """The name chosen by _new_aside. It is in the checkout."""
    aside = Path(json.loads((checkout / RUNTIMES / SEAL).read_text(encoding="utf-8"))["aside"])
    prefix = {data.parent: data.name, data / "backups": "", data: ""}.get(aside.parent)
    if prefix is None or not aside.name.startswith(prefix) or not AFTER.fullmatch(aside.name[len(prefix):]):
        raise Refused("새 버전의 데이터를 둘 위치가 올바르지 않아 되돌리지 않았습니다.")
    return aside


def _mark(data):
    """No server starts on data that is half exchanged. The server can write here: never through a link."""
    path = data / MARKER_FILE
    path.unlink(missing_ok=True)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as stream:
        stream.write("set aside in progress\n")
        stream.flush()
        os.fsync(stream.fileno())


def _write_again(checkout, rows):
    folder = checkout / NOTES
    folder.mkdir(mode=0o700, exist_ok=True)
    path = folder / f"{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.txt"
    path.touch(mode=0o600)
    path.write_text(again_text(rows), encoding="utf-8")
    return path


def _ask_for_the_copy_period(data):
    """The period of the copies goes back as well, whatever was decided since: inspection_retention.CONFIRM."""
    folder = data / "server-settings"
    if folder.is_symlink():
        return  # such a folder is not read either, and nothing is deleted
    folder.mkdir(mode=0o700, exist_ok=True)
    write_json(folder / "copy-retention-confirm.json", dict(value=1, at=datetime.now(timezone.utc).isoformat(), by=""))


def _end_sessions(data):
    """A log-in that ended since would be good again. After a return by a person everybody logs in anew."""
    path = data / "accounts" / "accounts.sqlite"
    if path.is_file():
        with closing(sqlite3.connect(path)) as db, db:
            if "sessions" in _tables(db):
                db.execute("delete from sessions")


def put_back(data, checkout, accepted=None):
    """The previous code, runtimes and data together. Returns (folder with the data of the new release, notes)."""
    kept, code = data / KEPT, checkout / RUNTIMES
    facts = verify(data, checkout)
    if facts is None:
        raise Refused("되돌릴 사본이 없습니다.")
    notes = []
    with data_lock(data):
        refuse_mounts(data)
        if facts["phase"] != "returning":
            # Until the new service was started nobody could record or withdraw anything: the line stood still.
            rows = [] if facts["phase"] == "switching" else losses(data)
            if rows and loss_digest(rows) != accepted:
                raise LossNotAccepted("업그레이드 뒤에 새로 남은 기록이 있어 되돌리지 않았습니다.")
            aside = _new_aside(data)
            opened = facts["phase"] == "opened"
            facts.update(phase="returning", ended=opened)
            write_record(data, checkout, facts, aside=str(aside),
                         again=str(_write_again(checkout, rows)) if rows else None)
        aside = _aside(data, checkout)
        _mark(data)
        altered = _altered(kept / "data", kept / LINKS)
        if altered:
            _repair(kept / "data", altered, Path(facts["archive"]))
            notes.append(f"새 버전이 고쳐 쓴 파일 {len(altered)}개를 업그레이드 전 백업에서 가져왔습니다.")
        # The tool found no local change before it started, so whatever differs now is the upgrade's own.
        # What counts is what lies there afterwards. Git ends badly over a file it could not replace even when that file
        # never changed, and ends well over one that did.
        done = subprocess.run(["git", "checkout", "-q", "-f", "--detach", facts["previous"]], cwd=checkout,
                              capture_output=True, encoding="utf-8")
        if (_git(checkout, "rev-parse", "HEAD") != facts["previous"]
                or _git(checkout, "status", "--porcelain", "--untracked-files=no")):
            raise Refused(f"이전 버전의 파일을 모두 되돌리지 못했습니다. 설치 폴더의 권한을 확인하십시오. {done.stderr.strip()[:500]}")
        if facts["branch"] and _git(checkout, "rev-parse", facts["branch"]) == facts["previous"]:
            _git(checkout, "checkout", "-q", facts["branch"])
        reinstall = facts.get("install", False)  # a copy made from a backup holds no runtimes: deploy/install makes them
        if reinstall:
            pass
        elif code.is_dir():
            reinstall = bool(_altered(code, code / LINKS))
            scrap = code / "new"
            _exchange(code, checkout, scrap, facts["runtimes"], runtimes(checkout))
            if facts["web"] and (code / "web-dist").is_dir():
                shutil.rmtree(checkout / "web" / "dist", ignore_errors=True)
                os.rename(code / "web-dist", checkout / "web" / "dist")
        elif any(not (checkout / name).is_dir() for name in facts["runtimes"]):
            reinstall = True
        _exchange(kept / "data", data, aside, facts["entries"], entries(data))
        if facts["ended"]:
            _end_sessions(data)
            _ask_for_the_copy_period(data)
            notes.append("검사 출력 사본은 관리 → 저장 공간에서 보관 기한을 다시 저장할 때까지 자동으로 지우지 않습니다.")
        os.sync()
        found = decision_counts(data)
        # Run again after a start, the old service may have added its own since. None may be missing.
        if any(found.get(name, 0) < count for name, count in facts["decisions"].items()):
            raise Refused("되돌린 데이터의 판정 기록 수가 업그레이드 전과 다릅니다. 서비스를 시작하지 마십시오.")
        receipt = kept / "data" / "backups" / RESTORED
        if receipt.is_file() and not receipt.is_symlink():
            # Written there, not moved: the backups can lie on a volume of their own.
            write_json(data / "backups" / RESTORED, json.loads(receipt.read_bytes()))
            receipt.unlink()
        (data / MARKER_FILE).unlink()
        notes += facts.get("told", ())
        notes.append(f"이전 커밋 {facts['previous'][:12]} · 판정 기록 {sum(found.values()):,}건 확인")
        if again := json.loads((code / SEAL).read_text(encoding="utf-8")).get("again"):
            notes.append(f"again {again}")
        if reinstall:
            notes.append("reinstall")
    return aside, notes


# ---------- did the service start ----------

def _server(data):
    """Process number of the server that announces this data folder, or None."""
    mark = MARKER + hashlib.sha256(os.fsencode(data)).hexdigest() + ":"
    try:
        with open("/proc/net/unix", encoding="utf-8", errors="replace") as table:
            for line in table:
                name = line.split(maxsplit=7)[-1].strip()
                if name.startswith(mark) and name[len(mark):].isdigit():
                    return int(name[len(mark):])
    except OSError:
        pass
    return None


def _health(pid):
    """The server's own answer on its own port. None while it does not listen yet."""
    try:
        words = Path(f"/proc/{pid}/cmdline").read_bytes().decode(errors="replace").split("\0")
    except OSError:
        return None
    options = {"--port": "8443", "--host": "127.0.0.1"}
    for index, word in enumerate(words):
        name, equals, value = word.partition("=")
        if name in options:
            options[name] = value if equals else words[index + 1] if index + 1 < len(words) else ""
    host = options["--host"] if options["--host"] not in ("0.0.0.0", "::", "") else "127.0.0.1"
    try:
        if "--behind-proxy" in words:
            link = http.client.HTTPConnection(host, int(options["--port"]), timeout=5)
        else:
            context = ssl.create_default_context()
            context.check_hostname, context.verify_mode = False, ssl.CERT_NONE  # this machine asks its own server
            link = http.client.HTTPSConnection(host, int(options["--port"]), timeout=5, context=context)
        with closing(link):
            link.request("GET", "/health")
            answer = link.getresponse()
            body = json.loads(answer.read(65536))
            return body if answer.status == 200 else None
    except (OSError, ValueError, http.client.HTTPException):
        return None


def started(data, revision, wait=300.0, longest=1800.0, named=False):
    """Wait for /health. A server that stays up may take long over its first start; one that keeps dying may not.

    True when the answer names this revision. The first releases do not name theirs: False, or refused with named."""
    data = data.resolve()
    begin = time.monotonic()
    seen, last = [], None
    while time.monotonic() - begin < longest:
        pid = _server(data)
        if pid is not None:
            if pid != last:
                seen.append(pid)
                last = pid
            answer = _health(pid)
            if answer is not None:
                said = answer.get("revision")
                if said == revision:
                    return True
                if said or named:
                    raise Refused(f"시작한 버전이 아닌 서버가 응답합니다: {said or '버전을 알리지 않음'}")
                return False
        elif time.monotonic() - begin > wait:
            break
        if len(seen) > 3:
            break
        time.sleep(.5)
    raise Refused("서비스가 시작되지 않았습니다. 서비스 로그를 확인하십시오.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["room", "keep", "losses", "put-back", "verify", "starting", "started", "opened",
                                           "discard", "forget", "expire"])
    parser.add_argument("data", type=Path)
    parser.add_argument("rest", nargs="*")
    parser.add_argument("--accept-loss")
    parser.add_argument("--list", type=Path)
    parser.add_argument("--tools", type=Path)
    parser.add_argument("--named", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    data, rest = args.data.resolve(), args.rest
    if rest and args.action != "started":
        rest[0] = Path(rest[0]).resolve()
    try:
        if args.action == "room":
            room(data, rest[0])
        elif args.action == "keep":
            keep(data, rest[0], *rest[1:4], tools=args.tools)
        elif args.action == "opened":
            mark(data, rest[0], phase="opened", openedAt=now())
        elif args.action in ("discard", "forget"):
            discard(data, rest[0], opened_only=args.action == "discard")
        elif args.action == "expire":
            if expire(data, rest[0], keep_days()):
                print("업그레이드 전 버전으로 되돌리기 위한 사본의 보관 기간이 지나 지웠습니다.")
        elif args.action == "verify":
            verify(data, rest[0])
        elif args.action == "starting":
            mark(data, rest[0], phase="starting")
        elif args.action == "started":
            if not started(data, rest[0], float(os.environ.get("MV_UPGRADE_START_WAIT") or 300), named=args.named):
                print("서비스가 응답합니다. 이 버전은 버전 번호를 알리지 않아 번호는 대조하지 못했습니다.")
        elif args.action == "losses":
            rows = losses(data)
            print("\n".join(loss_text(rows)))
            if args.list:
                write_json(args.list, dict(at=now(), records=rows))
            if rows:
                print(f"digest {loss_digest(rows)}")
        else:
            aside, notes = put_back(data, rest[0], args.accept_loss)
            print("\n".join(note for note in notes if note != "reinstall"))
            print(f"aside {aside}")
            if "reinstall" in notes:
                print("reinstall")
    except LossNotAccepted as exc:
        print(exc, file=sys.stderr)
        sys.exit(3)
    except (Refused, OSError, sqlite3.Error, subprocess.CalledProcessError, tarfile.TarError, ValueError) as exc:
        detail = (exc.stderr or "").strip() if isinstance(exc, subprocess.CalledProcessError) else ""
        print(f"{exc} {detail}".strip(), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
