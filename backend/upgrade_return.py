"""Keep the installed release and its data as they are, and put both back when an upgrade does not go through.

deploy/upgrade runs this file of the new release with the Python of the old one, so it uses the standard library only.

    room     DATA CHECKOUT                              before anything stops: can a copy be kept, and is there space
    keep     DATA CHECKOUT PREVIOUS NEXT ARCHIVE        after the backup, with the service stopped
    losses   DATA [--list FILE]                         what was recorded or changed since; prints a digest of that list
    put-back DATA CHECKOUT [--accept-loss DIGEST]       code, runtimes and data together
    verify   DATA CHECKOUT                              the kept tools and the record are the ones that were written
    end      DATA CHECKOUT                              an upgrade cut short before the switch: only its record is ended (4: it was switched)
    installing DATA CHECKOUT                            the code was switched: from here on the runtimes and the data may change
    starting DATA CHECKOUT                              the verdicts were compared: the new release may start
    started  DATA REVISION [--named]                    wait until the started service answers; --named: with REVISION
    projects DATA REVISION                             report project starts after confirming the revision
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
import shlex
import shutil
import sqlite3
import ssl
import subprocess
import sys
import tarfile
import time
import zlib

if __package__:
    from . import data_names, restore_notices, site_time, upgrade_changes
else:
    import data_names, restore_notices, site_time, upgrade_changes

KEPT = ".before-upgrade"       # in the data folder
RUNTIMES = ".team-previous"    # in the checkout
RECORD = "return.json"         # written last: a folder without it is an unfinished copy
LINKS = "links.jsonl"
RESTORED = "last-restore.json"  # team_restore.RESTORE_STATUS, of a copy made from a backup
TOOLS = "tools"                # in RUNTIMES, with SEAL: only the installing account writes there
SEAL = "seal.json"
AFTER = re.compile(r"\.after-upgrade-\d{8}T\d{6}Z(-\d+)?")
MARKER_FILE = ".team-restore-incomplete"  # team_restore.INCOMPLETE
NOTES = ".upgrade-returns"     # in the checkout: what a return has undone, to be done again
KEEP_ASIDE = "keep-aside"      # to deploy/upgrade: the data that was set aside may hold the only ledger that can be read
UNSTARTED = "unstarted"        # to deploy/upgrade: that data is not called the new release's, which was never started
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


class Unreadable(Refused):
    """A file of the kept data that a return by a person needs cannot be read."""


class LossNotAccepted(Refused):
    """Records would be lost and nobody has accepted this list."""


def now():
    return datetime.now(timezone.utc).isoformat()


BY_HAND = "확인할 수 없는 되돌리기용 사본"   # the section of docs/deploy.md


def write_json(path, value, data=None):
    """``data``: the data folder above ``path``, where the server can write. No folder below it is followed as a link."""
    data_names.write_json(data or path.parent, path.relative_to(data or path.parent), value, make=data is not None)


def record(data):
    try:
        return json.loads(data_names.read(data, Path(KEPT) / RECORD))
    except FileNotFoundError:
        return None


def _digest(path):
    with data_names.opened(path.parent, path.name) as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _tools(folder):
    return {path.name: _digest(path) for path in sorted(folder.iterdir()) if path.is_file()} if folder.is_dir() else {}


def write_record(data, checkout, facts, **more):
    """The record, with its digest in the checkout. Between the two writes both versions of it count."""
    seal = checkout / RUNTIMES / SEAL
    try:
        known = json.loads(seal.read_text(encoding="utf-8"))
    except FileNotFoundError:
        known = {"record": []}
    known.update(more)
    text = json.dumps(facts, ensure_ascii=False)
    following = hashlib.sha256(text.encode()).hexdigest()
    write_json(seal, dict(known, record=[*known["record"][-1:], following]))
    data_names.write(data, Path(KEPT) / RECORD, text.encode())
    write_json(seal, dict(known, record=[following]))


def _unsealed(data, checkout):
    """What is known of a copy that an unpublished earlier tool made without a seal, or whose seal is gone (K125)."""
    pid = _server(data.resolve())
    answer = _health(pid) if pid is not None else None
    try:
        installed = _git(checkout, "rev-parse", "HEAD")
    except (OSError, subprocess.CalledProcessError):
        installed = "확인하지 못했습니다"
    if answer is not None and answer.get("revision"):
        runs = f"지금 실행 중인 버전: {answer['revision']}"
    elif answer is not None:
        runs = f"서비스가 응답하지만 버전을 알리지 않습니다. 설치 폴더의 버전: {installed}"
    else:
        runs = f"응답하는 서비스를 찾지 못했습니다. 설치 폴더의 버전: {installed}"
    return (f"되돌리기용 사본이 있지만 이 도구로는 확인할 수 없습니다: {data / KEPT}\n"
            f"  사본을 만들 때 적는 확인 정보가 없습니다({checkout / RUNTIMES / SEAL}). 앞선 버전의 도구가 만든 사본일 수 있습니다.\n"
            f"  {runs}\n"
            "  이 사본의 도구는 실행하지 않았고 아무것도 바꾸지 않았습니다. 사본과 데이터 폴더를 지우지 마십시오.\n"
            f"  지금까지의 기록을 지키면서 직접 복구하는 순서는 업그레이드하려는 버전의 docs/deploy.md에서 ‘{BY_HAND}’ 절을 보십시오.")


def verify(data, checkout):
    """The record, once it and the tools are what was written at the time. None when nothing is kept."""
    try:
        text = data_names.read(data, Path(KEPT) / RECORD)
    except FileNotFoundError:
        return None
    if not os.path.lexists(checkout / RUNTIMES / SEAL):
        raise Refused(_unsealed(data, checkout))
    changed = Refused("되돌리기용 사본의 기록이나 도구가 만들 때와 달라 아무것도 실행하거나 지우지 않았습니다. 누가 바꾸었는지 "
                      "확인하십시오.")
    try:
        seal = json.loads((checkout / RUNTIMES / SEAL).read_text(encoding="utf-8"))
        links = data / KEPT / LINKS
        same = (hashlib.sha256(text).hexdigest() in seal["record"] and _tools(checkout / RUNTIMES / TOOLS) == seal["tools"]
                and (_digest(links) if os.path.lexists(links) else None) == seal["links"])
        facts = json.loads(text)
        names = [*facts.get("entries", []), *facts.get("runtimes", [])]
    except data_names.Foreign:
        raise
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


def refuse_foreign(data, kept=None):
    """The service may have left links, second names or pipes in the data. Asked before anything is changed. ``kept``: the
    data that a return puts back; its links are those of the live data and may lead there."""
    for name in ("backups", "backups/upgrades", "backups/upgrades/records", "server-settings", KEPT, f"{KEPT}/data"):
        try:
            with data_names.folder(data, name):
                pass
        except FileNotFoundError:
            pass
    if kept:
        data_names.look_over(kept, also=[data])
        list(restore_notices._decision_stores(kept))   # no project may be a link there, inside the data either
    else:
        data_names.look_over(data, leave={name.name for name in data.iterdir() if _stays(name.name)})


def runtimes(checkout):
    return sorted(path.name for path in checkout.glob(".team-*")
                  if path.name != RUNTIMES and path.is_dir() and not path.is_symlink())


def _scan(folder, running=False):
    """(path, stat) of every file below, never following a link to a folder. ``running``: the service works on them meanwhile, and
    a file of the moment (the journal of a database) can be gone before it is looked at. After the stop nothing may be missing."""
    def failed(error):
        if not (running and isinstance(error, FileNotFoundError)):
            raise error
    for here, _, files in os.walk(folder, onerror=failed):
        for name in files:
            path = Path(here) / name
            try:
                info = path.lstat()
            except FileNotFoundError as error:
                failed(error)
            else:
                yield path, info


BEGUN_EARLIER = ("이 업그레이드나 되돌리기는 앞선 버전의 도구로 시작했습니다. 설치 폴더에 보관된 그 도구는 그 뒤에 남은 기록을 보여 주지 않고 되돌리므로 "
                 "실행하지 마십시오.")


def begun_earlier(facts):
    """Was this unfinished upgrade, or its return, begun by a release whose tool puts the copy back without showing what was recorded
    since? deploy/upgrade and deploy/prepared.py ask the same. An upgrade of theirs does not have the word ``installing``; one that
    was opened is finished, and every tool asks before it takes that back. A return of theirs does not say what a person was asked,
    whatever else is on record (K124): there every record is new. An empty list says it."""
    if facts.get("phase") == "returning" and "asked" not in facts:
        return True
    return "installing" not in facts and not facts.get("openedAt")


def _return_command(data, checkout, facts):
    """What to do about an unfinished upgrade, whole, as it is typed: with the tools that were kept, or with the tool that runs
    now where the kept ones are of an earlier form (``begun_earlier``). deploy/upgrade says which one it is."""
    controller = os.environ.get("MV_RETURN_CONTROLLER") or str(checkout / "deploy" / "teamctl")
    tool = [str(checkout / RUNTIMES / TOOLS / "upgrade")]
    if begun_earlier(facts):
        running = os.environ.get("MV_RETURN_TOOL")
        if not running:   # an earlier deploy/upgrade started this file: it does not say where it is, and it would not ask either
            return (f"{BEGUN_EARLIER} 업그레이드하려는 버전의 deploy/upgrade를 내보내 다음 인수로 실행하십시오.\n"
                    f"  {shlex.join(['--return', str(checkout), controller])}")
        tool = [running] if os.access(running, os.X_OK) else ["bash", running]
    said = f"{BEGUN_EARLIER} 지금 실행한 도구로 되돌리는 다음 명령을 쓰십시오. 사라질 기록이 있으면 먼저 보여 줍니다.\n" if begun_earlier(facts) else ""
    return f"{said}  MV_DATA={shlex.quote(str(data))} {shlex.join([*tool, '--return', str(checkout), controller])}"


def room(data, checkout):
    """Bytes a copy needs now, after checking that one can be kept and put back at all."""
    unfinished = verify(data, checkout)
    if unfinished and never_switched(unfinished, checkout):
        raise Refused(f"이전 업그레이드가 끝나지 않았습니다. {BEFORE_SWITCH} 다음 명령으로 멈춘 업그레이드의 기록을 정리한 뒤 업그레이드를 다시 "
                      f"실행하십시오.\n{_return_command(data, checkout, unfinished)}")
    if unfinished and unfinished["phase"] != "opened":
        raise Refused(f"끝나지 않은 업그레이드가 있습니다. 먼저 이전 버전으로 되돌리십시오.\n{_return_command(data, checkout, unfinished)}")
    refuse_mounts(data)
    refuse_foreign(data)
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
        for path, info in _scan(top, running=True) if top.is_dir() else [(top, top.lstat())]:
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


def decision_counts(folder, leave=()):
    counts = {}
    for name, path in ledgers(folder).items():
        if name in leave:
            continue
        with _open(path) as db:
            counts[name] = db.execute("select count(*) from decisions").fetchone()[0] if "decisions" in _tables(db) else 0
    return counts


def _git(checkout, *args):
    return subprocess.run(["git", *args], cwd=checkout, capture_output=True, encoding="utf-8", check=True).stdout.strip()


def _branch(checkout, facts):
    """Why the installation cannot stand on its branch again, with the command for it, or None. No reason against a return:
    the previous commit is what is installed."""
    branch, previous = facts["branch"], facts["previous"]
    if not branch:
        return None
    git, name = f"git -C {shlex.quote(str(checkout))}", shlex.quote(branch)
    try:
        at = _git(checkout, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}^{{commit}}")
        used = [block.splitlines()[0].partition(" ")[2] for block in _git(checkout, "worktree", "list", "--porcelain").split("\n\n")
                if f"branch refs/heads/{branch}" in block.splitlines()]
        other = next((place for place in used if Path(place).resolve() != checkout.resolve()), None)
        if at != previous:
            why, what = f"다른 커밋 {at[:12]}(으)로 옮겨져", f"더해진 커밋 확인: {git} log --oneline {previous[:12]}..{name}"
        elif other:
            why, what = f"다른 작업 폴더 {other}에서 쓰이고 있어", f"그 폴더에서 브랜치를 놓은 뒤 실행할 명령: {git} checkout {name}"
        else:
            return None
    except subprocess.CalledProcessError:
        why, what = "없어", f"다시 만드는 명령: {git} checkout -b {name} {previous}"
    return (f"확인 필요 · 이전에 쓰던 브랜치 {branch}이(가) {why} 되돌린 설치 폴더를 이전 커밋 {previous[:12]}에 그대로 둡니다. 서비스에는 "
            f"영향이 없습니다. 되돌린 뒤 {what}")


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
        refuse_foreign(data)   # once more: the service ran since ``room``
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
            keptAt=now(), phase="switching", installing=False, openedAt=None, entries=names, runtimes=installed, web=dist.is_dir(),
            decisions=decision_counts(kept / "data")), tools=_tools(code / TOOLS), links=_digest(kept / LINKS))


BEFORE_SWITCH = "업그레이드가 버전을 바꾸기 전에 멈췄으므로 설치된 버전과 데이터는 바뀌지 않았습니다."


def never_switched(facts, checkout):
    """Was the upgrade cut short between ``keep`` and the switch of the code? Then the live data is the earlier release's own.

    The installed commit alone does not say it: git names the new one only after it has written the files, and somebody can
    check the earlier one out by hand after the new release was installed. So the folder has to be as clean as the upgrade found
    it, and the record has to say that no step after the switch began (``installing``). A record without that word proves nothing."""
    if facts["phase"] != "switching" or facts.get("installing") is not False:
        return False
    try:
        return (_git(checkout, "rev-parse", "HEAD") == facts["previous"]
                and not _git(checkout, "status", "--porcelain", "--untracked-files=normal"))
    except (OSError, subprocess.CalledProcessError):
        return False


def _git_lock(checkout):
    """What a git that was killed leaves behind: every later change of the installed version ends at it."""
    path = Path(_git(checkout, "rev-parse", "--git-path", "index.lock"))
    path = path if path.is_absolute() else checkout / path
    return path if path.is_file() else None


def end_unswitched(data, checkout):
    """End the record of such an upgrade and remove its copy. Nothing is put back: what was recorded meanwhile stays where it
    is. Returns what the person reads, or None when the code was switched. The service may run."""
    facts = verify(data, checkout)
    if facts is None or not never_switched(facts, checkout):
        return None
    said = [BEFORE_SWITCH + " 되돌릴 것이 없어 데이터를 그대로 두었습니다."]
    try:
        more = sum(decision_counts(data).values()) - sum(facts["decisions"].values())
    except (sqlite3.Error, OSError):
        more = 0   # nothing is taken away, so nothing has to be counted
    if more > 0:
        said.append(f"업그레이드가 멈춘 뒤에 남은 판정 {more:,}건도 그대로 있습니다.")
    lock = _git_lock(checkout)
    discard(data, checkout)
    said.append("되돌리기용 사본을 지우고 멈춘 업그레이드의 기록을 정리했습니다. 업그레이드를 다시 실행할 수 있습니다.")
    if lock:
        said.append(f"확인 필요 · 중단된 git의 잠금 파일이 남아 있습니다. 다른 git 작업이 없는지 확인하고 업그레이드 전에 지우십시오: {lock}")
    return said


def discard(data, checkout, *, opened_only=False):
    kept = verify(data, checkout)
    if opened_only and kept and kept["phase"] != "opened":
        raise Refused("끝나지 않은 업그레이드의 사본은 지우지 않습니다. 먼저 이전 버전으로 되돌리십시오.")
    for folder in (data / KEPT, checkout / RUNTIMES):
        if folder.is_symlink():
            raise Refused(f"{folder}은(는) 바로 가기입니다. 확인한 뒤 직접 지우십시오.")
    data_names.remove(data, Path(KEPT) / RECORD)  # from here on it is an unfinished copy to everybody
    for folder in (data / KEPT, checkout / RUNTIMES):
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
    with data_names.lock(data, Path("backups") / "upgrade.lock") as lock:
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
        data_names.remove(data, Path(KEPT) / RECORD)
        _remove(data / KEPT)
    return True


def _remove(folder):
    """Folders without the right to change them included. The service may run meanwhile: rights are changed through the
    folder that is held open, never by a name that can have become a link."""
    def open_up(place):
        for name in os.listdir(place):
            try:
                held = os.open(name, os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=place)
            except OSError as exc:
                if exc.errno in (errno.ENOTDIR, errno.ELOOP, errno.ENOENT):
                    continue
                raise
            try:
                os.chmod(f"/proc/self/fd/{held}", 0o700)
                inside = os.open(".", os.O_RDONLY | os.O_DIRECTORY, dir_fd=held)
            finally:
                os.close(held)
            try:
                open_up(inside)
            finally:
                os.close(inside)
    with data_names.folder(folder.parent, folder.name) as top:
        if hasattr(os, "O_PATH"):
            open_up(top)
    shutil.rmtree(folder)


# ---------- what a return would lose ----------

def _reading(path):
    """Read only, and a text that is damaged is still a text: one such record must not end the whole reading."""
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    db.text_factory = lambda content: content.decode("utf-8", "replace")
    return closing(db)


def _catalogue(project, table, query):
    path = project / "v2" / "catalog.sqlite"
    if not path.is_file():
        return []
    with _reading(path) as db:
        return db.execute(query).fetchall() if table in _tables(db) else []


def _settings(project):
    rows = _catalogue(project, "meta", "select body from meta where id=1")
    found = json.loads(rows[0][0]) if rows and rows[0][0] else {}
    if not isinstance(found, dict):
        raise ValueError("no record")
    return found


def _settings_gone(project, ledger):
    """Are there no settings although the ledger holds a pass on which a person has a word? Every release with a ledger
    writes the settings when it opens the project, so their absence does not say that the two-person check was off."""
    if ledger is None or not ledger.is_file() or _catalogue(project, "meta", "select 1 from meta where id=1 and body is not null"):
        return False
    with _reading(ledger) as db:
        return "decisions" in _tables(db) and db.execute("""select 1 from decisions where case when json_valid(body)
            then json_extract(body,'$.verdict') in ('합격','OK') and (json_extract(body,'$.humanVerdict') is not null
            or json_array_length(body,'$.overrideHistory')>0) end limit 1""").fetchone() is not None


def _photos(project):
    """Keep one digest per annotation, never a project's masks or drawings in memory."""
    path = project / "v2" / "catalog.sqlite"
    if not path.is_file():
        return {}
    good = "body is null or json_valid(body)"
    query = f"""select id, label,
        case when {good} then json_array(json_extract(body,'$.reviewedAt'), json_extract(body,'$.reviewed'),
            json_extract(body,'$.boxes'), json_extract(body,'$.maskClasses'), json_extract(body,'$.maskPng'),
            json_extract(body,'$.labelmeShapes')) end,
        case when {good} then json_extract(body,'$.groupKey') end,
        case when {good} then coalesce(json_extract(body,'$.name'),json_extract(body,'$.file')) end,
        case when {good} then null else cast(body as blob) end from photos"""
    found = {}
    with _reading(path) as db:
        if "photos" in _tables(db):
            for pid, label, marks, part, name, damaged in db.execute(query):
                found[pid] = (label, hashlib.sha256(marks.encode()).digest() if marks else None, part, name,
                              hashlib.sha256(damaged).digest() if damaged is not None else None)
    return found


# What a job says about its end. A job that was running ends with every stop of the service, and nothing is lost by that.
ENDED, DONE = {"failed", "stopped", "aborted", "interrupted"}, {"done", "completed", "succeeded"}
JOB_END = {"last_state", "state", "error", "finished_at", "stage", "message"}


def _job_losses(project, earlier, add):
    now, old = ({row[0]: row[1] for row in _catalogue(folder, "jobs", "select id,body from jobs")}
                for folder in (project, earlier))
    for identifier, text in sorted(now.items()):
        if identifier not in old:
            try:
                job = json.loads(text)
                trained = job.get("kind") == "training" and job.get("last_state") in DONE
            except upgrade_changes.READING:
                trained = False
            add("model" if trained else "job", identifier)
        elif text != old[identifier]:
            try:
                after, before = json.loads(text), json.loads(old[identifier])
                differing = {key for key in {**after, **before} if after.get(key) != before.get(key)}
                state, was = (side.get("last_state") or side.get("state") for side in (after, before))
            except upgrade_changes.READING:
                add.unread("작업", "기록을 읽을 수 없음", identifier)
                continue
            if "evaluatedFiles" in differing and "evaluatedFiles" not in before and isinstance(
                    after.get("evaluatedFiles"), dict) and after["evaluatedFiles"].get("origin") == "upgrade":
                differing.remove("evaluatedFiles")  # The first startup inventories the files. Nobody changed the model.
            if "evaluations" in differing:
                try:
                    known = {entry["id"] for entry in before.get("evaluations") or []}
                    for entry in after.get("evaluations") or []:
                        if entry["id"] not in known:
                            add("reevaluation", entry["id"], time=entry.get("evaluatedAt"))
                except upgrade_changes.READING:
                    add.unread("다시 평가한 기록", "기록을 읽을 수 없음", identifier)
            if differing and not (state in ENDED and was not in ENDED | DONE and differing <= JOB_END):
                # The start of the new release writes here too. Only a new result stops a return that asks nobody.
                result = state in DONE and was not in DONE
                add("job_changed", identifier, state=state, was=was, **({} if result else {"told": True}))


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


def _decided_since(body, since):
    """Has a person done something on this record after ``since``? Yes also where a time is missing: nobody can tell."""
    for row in [*(body.get("overrideHistory") or []), *(body.get("regionHistory") or [])]:
        act = row.get("act") if isinstance(row, dict) else None
        if isinstance(row, dict) and (row.get("actor") == "server" or isinstance(act, dict) and act.get("kind") in (
                "return", "carried")):
            continue
        try:
            if datetime.fromisoformat(row["at"]) >= since:
                return True
        except (KeyError, TypeError, ValueError):   # also a time without a zone
            return True
    return False


def _changed_decisions(before, after, earlier_project, unread, since=None):
    """(entry as it was or None, entry now) of each decision that is new or that a person has changed since. One that
    cannot be read is named by ``unread``, and the ones after it are still read. When only the earlier text cannot be read,
    the first start of the new release wrote the record again from its inspection: without a decision after ``since``,
    when the copy was made, nothing is lost by that."""
    with _reading(after) as db:
        if "decisions" not in _tables(db):
            return
        old = False
        if before is not None:
            db.execute("attach database ? as old", (before.resolve().as_uri() + "?mode=ro",))
            old = db.execute("select 1 from old.sqlite_master where type='table' and name='decisions'").fetchone()
        rows = db.execute("select id,null,body from decisions order by at,id" if not old else
                          """select main.decisions.id, old.decisions.body, main.decisions.body from main.decisions
                             left join old.decisions on old.decisions.id=main.decisions.id
                             where old.decisions.body is null or old.decisions.body is not main.decisions.body
                             order by main.decisions.at, main.decisions.id""")
        for identifier, earlier, body in rows:
            try:
                body = json.loads(body)
                try:
                    earlier = json.loads(earlier) if earlier else None
                except ValueError:
                    again = since is not None and not _decided_since(body, since)
                    unread("판정", "이전 기록을 읽을 수 없어 검사 기록에서 다시 만듦" if again else "이전 기록을 읽을 수 없음",
                           identifier, **({"told": True} if again else {}))
                    continue
                # The first start alone brings the records up to date, and ends every carried pass with a row of its own
                # in the history. Only what a person did counts as a change.
                if earlier is not None:
                    known = _answers(earlier, earlier_project if body.get("regionHistory") else None)
                    if not any(not own and what not in known for what, own in _answers(body).items()):
                        continue
                _would_pass(body), _says_defect(body)
            except upgrade_changes.READING as exc:
                unread("판정", f"기록을 읽을 수 없음({type(exc).__name__})", identifier)
                continue
            yield earlier, body


def _would_pass(body):
    return bool(body.get("modelVerdict") == "OK" or body.get("modelWouldPass")
                or (body.get("fieldAssignment") or {}).get("wouldPass"))


# The rule about people's opinions is the product's (backend/api/v2/opinions.py), read from the installed release this
# tool runs in. The packages are entered by path: importing them whole starts the server's modules and takes seconds.
PACKAGES = """
import json, sys, types
for name in ("backend", "backend.api", "backend.api.v2"):
    sys.modules[name] = types.ModuleType(name)
    sys.modules[name].__path__ = [name.replace(".", "/")]
"""
ASK_OPINIONS = PACKAGES + """
from backend.api.v2.return_opinions import stands, withdrawal
asked = json.load(sys.stdin)
states = [dict(reviewResults=answers, secondCheckPercent=asked.get("check", 0)) for answers in asked["results"]]
read = withdrawal if "check" in asked else stands
print(json.dumps([read(record, states[index], *photo) for record, index, *photo in asked["records"]]))
"""


def _ask(code, asked, *arguments):
    """The answer of the installed release, whose folder the return is started in."""
    python = Path(".team-backend/bin/python").absolute()
    return subprocess.run([python if os.access(python, os.X_OK) else sys.executable, "-B", "-c", code, *arguments],
                          input=json.dumps(asked), capture_output=True, encoding="utf-8", errors="replace")


def _defects(asked, photos=None, *, check=0):
    """For each (record, answers of the second check): does a person's defect opinion about the part count? None for one
    that cannot be read, and None for all of them when the product cannot be asked. With photos, ask for the
    reason to withdraw each copy instead (None for one that stays)."""
    if not asked:
        return []
    results = {id(answers): answers for _, answers in asked}   # one for all the records of a project, and sent once
    place = {key: number for number, key in enumerate(results)}
    try:
        records = [(record, place[id(answers)], *([photos[i]] if photos is not None else []))
                   for i, (record, answers) in enumerate(asked)]
        request = dict(results=list(results.values()), records=records)
        if photos is not None:
            request["check"] = check
        done = _ask(ASK_OPINIONS, request)
        found = json.loads(done.stdout) if done.returncode == 0 else None
    except (OSError, ValueError):
        found = None
    if not isinstance(found, list) or len(found) != len(asked):
        return None
    if photos is not None:
        return [reason if reason in (None, "alone", "defect", "unclear") else "unclear" for reason in found]
    return [value if type(value) is bool else None for value in found]


def _reviews(state):
    found = state.get("reviewResults")
    return found if isinstance(found, dict) else {}


def _review_losses(state, old_state, add):
    """What people answered in the review queue: a second person's agreement is kept nowhere else."""
    for key, value in sorted(_reviews(state).items()):
        if value != _reviews(old_state).get(key):
            value = value if isinstance(value, dict) else {}
            add("review", key, state=json.dumps(value, sort_keys=True), time=value.get("at"), name=value.get("name"), partId=value.get("partId"),
                **({"reject": True} if value.get("verdict") == "NG" else {}))


def _reject_stops(path):
    if path is None or not path.is_file():
        return {}
    with _reading(path) as db:
        return dict(db.execute("select model,body from reject_safety")) if "reject_safety" in _tables(db) else {}


def _says_defect(body):
    """Has a person answered this record with a defect? Whether that opinion still counts is asked of the product."""
    return (body.get("humanVerdict") == "NG" or bool(body.get("regionHistory"))
            or any(isinstance(row, dict) and row.get("decision") == "NG" for row in body.get("overrideHistory") or []))


OPINIONS = "놓침으로 확인한 불량"


def _verdict_losses(ledger, ledger_before, earlier, states, add):
    asked = []
    for old, body in _changed_decisions(ledger_before, ledger, earlier, add.unread, add.since):
        facts = dict(time=body.get("time"), name=body.get("name"), partId=body.get("partId"),
                     recordedVerdict=body.get("verdict"), reasons=body.get("reasons") or [])
        row = add("verdict" if old is None else "decision", body.get("decisionId"),
                  state=[body.get("humanVerdict"), sorted(_answers(body))], **facts)
        if _would_pass(body) or _says_defect(body):
            asked.append((body, old, facts, row))
    if not asked:
        return
    state, old_state = states
    now, before = _reviews(state or {}), _reviews(old_state or {})
    defects = None if state is None or old_state is None else _defects(
        [(body, now) for body, *_ in asked] + [(old, before) for _, old, *_ in asked if old])
    if defects is None or None in defects:
        add.unread(OPINIONS, "사람의 의견을 읽지 못함")
        for body, old, _, row in asked:  # by the record alone, so that a reject is not missing at the top of the list
            if body.get("humanVerdict") == "NG" and (old or {}).get("humanVerdict") != "NG":
                row["reject"] = True
        return
    before = iter(defects[len(asked):])
    for (body, old, facts, row), now in zip(asked, defects):
        known = next(before) if old else False
        if now and not known:
            row["reject"] = True
            if _would_pass(body):
                add("miss", body.get("decisionId"), **facts)


def _hold_losses(state, old_state, add):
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


def _stop_losses(ledger, ledger_before, add):
    stops = _reject_stops(ledger_before)
    for model, body in _reject_stops(ledger).items():
        if stops.get(model) != body and json.loads(body).get("suspended"):
            add("hold", f"reject_safety:{model}", time=json.loads(body).get("suspendedAt"), details=body[:500])


# Stored work, separate from the settings in upgrade_changes. Do not list
# caches, counters, delivery queues or audit rows. Compare work by identity:
# the same number of records can hide a replacement or an edited request.
WORK = {
    "reevaluation": "다시 평가한 기록", "prelabel_batches": "모델 제안과 확인", "prelabel_calibrations": "모델 제안 기준",
    "evaluationSheets": "평가표", "fieldComparisons": "현장 비교", "fieldCandidates": "학습 후보",
    "fieldHoldout": "현장 평가용 사진", "expertFlags": "전문가 확인 요청", "labelAgreements": "이름표 합의",
    "labelRejections": "이름표 반려", "archivedInspections": "보관한 검사",
    "snapshots": "저장한 사진 목록", "photo_assign": "작업자 배정", "photo_tags": "사진 태그",
    "photo_info": "사진 정보", "excluded_photos": "제외한 사진", "label_requests": "이름표 확인 요청",
    "comparison": "미사용 사진 비교", "draft": "이름표 초안", "region": "검사 영역 초안", "report": "보고서",
}
# Tables in the catalogue and separate per-project stores. The first column is the identity.
WORK_TABLES = {
    **{name: ("catalog.sqlite", name, "id") for name in (
        "snapshots", "photo_assign", "photo_tags", "photo_info", "excluded_photos", "label_requests")},
    "prelabel_batches": ("catalog.sqlite", "prelabel_batches", "photo"),
    "prelabel_calibrations": ("catalog.sqlite", "prelabel_calibrations", "model"),
    "comparison": ("unseen-comparisons.sqlite", "reports", "pair"),
    "draft": ("label-drafts.sqlite", "drafts", "id"),
    "region": ("reading-drafts.sqlite", "drafts", "user_id"),
}


def _work_table(project, kind):
    file, table, key = WORK_TABLES[kind]
    path = project / "v2" / file
    if not path.is_file():
        return {}
    with _reading(path) as db:
        if table not in _tables(db):
            return {}
        # Multiple tags on one photograph count as one photo.
        found = {}
        for identifier, *row in db.execute(f"select {key}, * from {table} order by rowid"):
            # A draft can hold a mask. Keep only its identity and a comparison digest.
            digest = hashlib.sha256(json.dumps(row, ensure_ascii=False).encode()).digest()
            found.setdefault(identifier, []).append(digest)
        return found


def _work_losses(project, earlier, states, kind, add):
    def read(folder, state):
        if kind == "report":
            return {p.name: True for p in (folder / "v2/reports").glob("[!.]*") if p.is_dir()}
        if kind in WORK_TABLES:
            table = _work_table(folder, kind)
            if kind == "label_requests" and state:
                # One open request can be in both the index and the table of original labels.
                for identifier, summary in (state.get("labelRequests") or {}).items():
                    table.setdefault(identifier, []).append(summary)
            return table
        if kind == "expertFlags":
            # Each question has its own answer, even when they concern the same photo.
            return {qid: question for pid, saved in (state.get(kind) or {}).items()
                    for qid, question in saved.get("requests", {pid: saved}).items()}
        records = state.get(kind, {})
        if isinstance(records, list):
            return {r["id"] if isinstance(r, dict) else r: r for r in records}
        if not isinstance(records, dict):
            raise ValueError(kind)
        return records

    now, old = read(project, states[0]), read(earlier, states[1])
    for key in dict.fromkeys([*now, *old]):
        if now.get(key) == old.get(key):
            continue
        row = now.get(key, old.get(key))
        details = {}
        if kind == "evaluationSheets":
            details.update(name=row["number"], time=row["createdAt"])
        elif kind == "region":
            # The key identifies a person, not a document.
            details.update(name=WORK[kind])
        add(kind, key, state=now.get(key), **details)


def _photo_losses(project, earlier, add):
    photos, old_photos = _photos(project), _photos(earlier)
    for identifier, facts in sorted(photos.items()):
        if identifier not in old_photos:
            add("photo", identifier, name=facts[-2])
            continue
        *facts, name, damaged = facts
        *old, _, old_damaged = old_photos[identifier]
        if (damaged, old_damaged) != (None, None):
            if (damaged, facts) != (old_damaged, old):
                add.unread("사진", "기록을 읽을 수 없음", identifier)
        else:
            if facts[:2] != old[:2]:
                add("label", identifier, state=facts[:2], name=name)
            if (facts[2] or None) != (old[2] or None):
                add("part_key", identifier, state=facts[2], name=name)


# ---------- the copies in the output folders ----------

COPY = "pass_copy"
PASS, REJECT, REVIEW = "합격", "불합격", "재검"  # live_copies.FOLDERS
COPIES = "inspection-copies.sqlite"  # copy_records.FILE
ASK_COPIES = PACKAGES + """
from backend.api.v2 import return_copies
return_copies.main()
"""
# Why a copy stays (live_copies, ApiV2Error).
STAYS = {
    "copy_not_on_record": "서버가 만든 사본인지 확인하지 못함",
    "folder_changed_name_taken": "같은 이름의 다른 파일이 있고 사본을 저장한 출력 폴더는 연결되어 있지 않음",
    "folder_changed": "사본을 저장한 출력 폴더가 연결되어 있지 않음",
    "folder_missing": "출력 폴더가 없음",
    "folder_unavailable": "출력 폴더를 열 수 없음",
    "folder_permission": "출력 폴더의 권한이 없음",
    "timeout": "출력 폴더가 응답하지 않음",
    "copy_replaced": "옮기는 동안 같은 이름의 다른 파일이 저장되어 그 파일을 그대로 둠",
    "copy_replaced_moved": "사본과 이름이 같고 내용이 다른 파일을 옮김",
}
# Why the kept data gives the photo no pass (``_unfinished``, then ``_disputed``). None: its verdict there is another one,
# or none is there.
NO_PASS = {
    None: "되돌린 데이터에서는 합격이 아닌 사진입니다.",
    "alone": "되돌린 데이터에 한 사람의 합격만 있고 두 번째 사람의 확인이 없는 사진입니다.",
    "differs": "되돌린 데이터에서 두 번째 사람이 첫 번째 사람의 판정에 동의하지 않은 사진입니다.",
    "repeats": "다른 검사의 합격을 이어받았을 뿐 이 검사에서 사람이 판정하지 않은 사진입니다.",
    "defect": "되돌린 데이터에서 불량이라는 사람의 의견이 유효한 사진입니다.",
    "unclear": "되돌린 판정 기록만으로는 합격을 확인할 수 없는 사진입니다.",
    "damaged": "되돌릴 판정 기록 파일이 손상되어 합격인지 확인할 수 없는 사진입니다.",
    # A pass there, but no version looks at a file again that the kept data does not know, also not at a later reject.
    "since": "이전 데이터에도 합격인 사진이지만, 업그레이드 이후에 만들어져 이전 버전의 기록에 없는 사본입니다.",
    # The same for one that it had taken out, or never put in: a version does not look there for a copy to take out.
    "elsewhere": f"이전 데이터에도 합격인 사진이지만, 이전 버전의 기록으로는 {PASS} 폴더에 둘 사본이 아닙니다.",
}
# The versions up to 2026-12-21 show a pass that waits for its second person as a pass. This name in this file tells them
# from the later ones.
HOLDS = "unconfirmed_passes", "backend/api/v2/review_claims.py"
# The same for a pass on which a person's defect opinion stands. A later version still shows some of them as a pass (those
# that a manager settled under an earlier one), so it "can" show it.
WEIGHS = "defects_that_count", "backend/api/v2/verdicts.py"
# A version with this name compares every copy on its list with its record after a start (2026-12-23).
COMPARES = "_compare_due", "backend/api/v2/live_copies.py"
# Minutes for 1,000 copies, measured on the development server (docs/deploy.md): the moves of a return, and those of a
# version that compares its copies after its start.
MOVES, COMPARED = 2, 4


def _outputs(data):
    """{name of a registered output folder: its path}."""
    path = data / upgrade_changes.FOLDERS
    if not path.is_file():
        return {}
    with _reading(path) as db:
        return dict(db.execute("select name,output from folders where output is not null")) if "folders" in _tables(db) else {}


def _registered(data):
    """(``_outputs``, None), or ({}, why the list of the registered folders cannot be read)."""
    if not (data / upgrade_changes.FOLDERS).is_file():
        return {}, "파일이 없음"
    try:
        with _reading(data / upgrade_changes.FOLDERS) as db:
            if "folders" not in _tables(db):
                return {}, "폴더 목록이 없음"
        return _outputs(data), None
    except (sqlite3.Error, OSError) as exc:
        return {}, f"읽을 수 없음({type(exc).__name__})"


COPY_TABLES = "copy_files", "live_copy_returns", "copy_findings"


def _salvaged(db, table):
    """(column names, the rows that can be read, how many cannot or None: not known). From both ends of the table: a
    damaged page hides what lies behind it. A row whose text is no text does not say which file it means."""
    unread = object()

    def text(raw):
        try:
            return raw.decode()
        except UnicodeDecodeError:
            return unread
    columns = [row[1] for row in db.execute(f"pragma table_info({table})")]
    db.text_factory, found, whole = text, {}, True
    try:
        for order in ("asc", "desc"):
            whole, stop = True, f"where rowid>{max(found)}" if found else ""
            try:
                for row in db.execute(f"select rowid,* from {table} {stop} order by rowid {order}"):
                    found[row[0]] = row[1:]
            except sqlite3.DatabaseError:
                whole = False
            if whole:
                break
        try:
            total = len(found) if whole else db.execute(f"select count(*) from {table}").fetchone()[0]
        except sqlite3.DatabaseError:
            total = None
    finally:
        db.text_factory = str
    known = {name: columns.index(name) for name in ("run", "pid", "folder", "name") if name in columns}
    rows = [row for row in found.values() if unread not in row and all(
        isinstance(row[at], int if name == "pid" else str) for name, at in known.items())]
    return columns, rows, None if total is None or total < len(found) else total - len(rows)


def _copies_now(ledger, ledger_before):
    """(``_listed_passes`` of the new data, what of that list cannot be read or None: {why, count, read}). A list that is
    damaged in part is judged by the rows that can be read. ``count`` None: how many are missing is not known."""
    before = set()
    try:
        if ledger_before is not None and ledger_before.is_file():
            with _reading(ledger_before) as db:
                before = _tables(db).intersection(COPY_TABLES)
    except (sqlite3.Error, OSError):
        pass   # the kept ledger is damaged as well: a row of its own says so (``_broken``)
    if ledger is None:   # a project without a ledger never copied anything, unless it had one
        return [], dict(why="파일이 없음", count=None, read=0) if ledger_before is not None else None
    try:
        with closing(sqlite3.connect(":memory:")) as copy, _reading(ledger) as db:
            there, lost, read = _tables(db), {}, 0
            for table in COPY_TABLES:
                if table not in there:
                    if table in before:
                        lost[table] = None
                    continue
                columns, rows, missing = _salvaged(db, table)
                copy.execute(f"create table {table}({','.join(columns)})")
                copy.executemany(f"insert into {table} values({','.join('?' * len(columns))})", rows)
                read += len(rows)
                if missing != 0:
                    lost[table] = missing
            copies = _passes_in(copy)
    except (sqlite3.Error, OSError) as exc:
        return [], dict(why=f"파일을 열 수 없음({type(exc).__name__})", count=None, read=0)
    if not lost:
        return copies, None
    count = None if None in lost.values() else sum(lost.values())
    return copies, dict(why="사본 목록이 손상됨", count=count, read=read)


def _listed_passes(ledger):
    """[{run, pid, snapshot, folder, name, photo, sure}]: the files that lie in a pass folder by the list of this ledger
    (``live_copies``). ``sure`` False: the list has another folder, and a move into the pass folder had not ended. None: the
    list names no folder, because the version that made the copy kept none (per-verdict copies up to 2026-12-23, those of a
    watch up to 2026-12-16). Only the output folder says where such a file lies."""
    if ledger is None or not ledger.is_file():
        return []
    with _reading(ledger) as db:
        return _passes_in(db)


def _passes_in(db):
    columns = [row[1] for row in db.execute("pragma table_info(copy_files)")]
    findings = _open_pass_files(db)
    if not {"folder", "name", "label"} <= set(columns):
        return findings
    shown = [column for column in ("run", "pid", "snapshot", "folder", "name", "photo") if column in columns]
    found = [dict(zip(shown, row), sure=True) for row in db.execute(
        f"select {','.join(shown)} from copy_files where label=? order by {','.join(shown)}", (PASS,))]
    found += [dict(zip(shown, row), sure=None) for row in db.execute(
        f"select {','.join(shown)} from copy_files where label is null order by {','.join(shown)}")]
    if "entering" in columns:
        found += [dict(zip(shown, row), sure=False) for row in db.execute(
            f"select {','.join(shown)} from copy_files where entering and label!=? order by folder,name", (PASS,))]
    waiting = {row[1] for row in db.execute("pragma table_info(live_copy_returns)")}
    if {"run", "pid", "publication", "state", "target"} <= waiting and {"run", "pid", "snapshot"} <= set(columns):
        # One that waits for this reason was not let into the pass folder (live_copies: no proof, or its name is taken).
        never = ("and coalesce(q.detail,'') not in ('copy_not_on_record','copy_name_taken')"
                 if "detail" in waiting else "")
        found += [dict(zip(shown, row), sure=False) for row in db.execute(
            f"""select {','.join('c.' + column for column in shown)} from copy_files c join live_copy_returns q
                on q.run=c.run and q.pid=c.pid and q.publication=c.snapshot
                where q.state in ('pending','failed') and q.target=?1 and c.label!=?1 {never}
                order by c.folder, c.name""", (PASS,))]
    # The interrupted rename, queue and a later look can name the same physical file.
    by_path = {}
    for row in [*found, *findings]:
        key = row["folder"], row.get("snapshot") or "", row["name"]
        current = by_path.setdefault(key, row)
        if row.get("withdraw"):
            current["withdraw"] = True
    return list(by_path.values())


def _open_pass_files(db):
    """An unfinished withdrawal can be the only record of a file in the pass folder.
    An unlisted directory and a foreign file are not identifications of a product copy."""
    if "copy_findings" not in _tables(db):
        return []
    return [dict(run=run, pid=pid, snapshot=snapshot, folder=folder, name=name, photo=photo,
                 sure=False, withdraw=True)
            for run, pid, snapshot, folder, name, photo in db.execute(
                """select run,pid,publication,folder,name,photo from copy_findings
                   where kind='found' and settledAt is null and ackAt is null and movedAt is null
                     and (went is null or went=?) order by id""", (PASS,))]


def _receipts(project, run):
    """{(folder of a per-verdict copy or "", photo): the folder an inspection says it put the copy in, or None: it does not
    say which}. A release without the list, or a copy older than the list, is known only from there."""
    path, found = project / "v2" / "inspections" / str(run) / "run.sqlite", {}
    if not path.is_file() or path.is_symlink():
        return found
    try:
        with _reading(path) as db:
            columns = {table: {row[1] for row in db.execute(f"pragma table_info({table})")}
                       for table in ("snapshots", "export_copies")}
            if {"pid", "copied"} <= columns["snapshots"]:
                label = "copiedLabel" if "copiedLabel" in columns["snapshots"] else "null"   # up to 2026-12-16
                found = {("", pid): label for pid, label in db.execute(f"select pid,{label} from snapshots where copied=1")}
            if {"snapshot", "pid"} <= columns["export_copies"]:  # the first releases kept only passes, without the word
                label = "label" if "label" in columns["export_copies"] else "null"
                found |= {(snapshot, pid): label or PASS
                          for snapshot, pid, label in db.execute(f"select snapshot,pid,{label} from export_copies")}
    except sqlite3.Error:
        pass  # it does not say so: the file is named
    return found


def _kept_folders(ledger, run):
    """{(photo, folder of a per-verdict copy or ""): the folder the copy belongs in} by the list and the queue of the kept
    ledger. One that still waited to be moved belongs where it was to go, or in the review folder when that is not on record.
    "": the list has the copy and does not say where. Where the list does not name a folder, one that was moved lies where it
    went. The first queues (2026-12-17 to 12-23) name no target: they moved into the review folder only, and never again a
    copy that they had moved or had not found."""
    found = {}
    if ledger is None or not ledger.is_file():
        return found
    with _reading(ledger) as db:
        columns = {table: {row[1] for row in db.execute(f"pragma table_info({table})")}
                   for table in ("copy_files", "live_copy_returns", "export_copy_returns")}
        if {"run", "pid", "snapshot", "label"} <= columns["copy_files"]:
            found = {(pid, snapshot or ""): label or "" for pid, snapshot, label in db.execute(
                "select pid,snapshot,label from copy_files where run=?", (run,))}
        for table, name in (("live_copy_returns", "publication"), ("export_copy_returns", "snapshot")):
            if not {"run", "pid", "state"} <= columns[table]:
                continue
            first = "target" not in columns[table]
            for pid, snapshot, state, target in db.execute(
                    f"""select pid,{name if name in columns[table] else "''"},state,{"null" if first else "target"}
                        from {table} where run=?""", (run,)):
                key = pid, snapshot or ""
                waits = state in ("pending", "failed") and (target or found.get(key) == PASS)
                if waits or not found.get(key) and (first or state == "moved"):
                    found[key] = target or REVIEW
        # Even a pending entry in the pass folder cannot settle an outstanding withdrawal.
        for finding in _open_pass_files(db):
            key = finding["pid"], finding["snapshot"]
            if finding["run"] == run and found.get(key) not in (REJECT, REVIEW):
                found[key] = REVIEW
    return found


def _unfinished(body, run, photo, state):
    """Why this kept pass is none (a key of ``NO_PASS``), or None: it stands. One rule for every version, from the kept
    data alone (R179): with the two-person check on, a person's pass needs an agreement with the decision that stands. A
    manager's settlement is an end of that. A pass that repeats the decision of another record has no word of its own.
    Whether a person's defect opinion stands on a pass that is left is another question (``_disputed``).
    The installed reader also checks the ledger for a photo with its inspection, and unmatched earlier answers."""
    if body.get("decisionSourceRun") or body.get("carriedDecision"):
        return "repeats"
    history, answers = body.get("overrideHistory"), (state or {}).get("reviewResults")
    whole = (state is not None and isinstance(history, list) and all(isinstance(entry, dict) for entry in history)
             and isinstance(answers, (dict, type(None))))

    def answer(entry):
        found = (answers or {}).get(f"second/inspection/{run}-{photo}/{entry['revision']}")
        return found.get("action") if isinstance(found, dict) else None
    verdict = body.get("humanVerdict")
    if verdict is None:
        if not history:
            return None   # the model's, and nobody has said anything
        if not whole:
            return "unclear"
        # Up to 2026-12-17 a second person's disagreement took the decision back, an OK and an NG alike. The record stands
        # on the model's pass again then, and says nothing of it: only the answer does, to the decision or to its undo.
        place = next((place for place in reversed(range(len(history))) if history[place].get("decision") in ("OK", "NG")
                      and history[place].get("event") in ("decision", "settlement")), 0)
        since = history[place:]
        if len(since) > 1 or since[0].get("decision") != "OK":
            if not all(entry.get("revision") for entry in since):
                return "unclear"
            return "differs" if any(answer(entry) == "disagree" for entry in since) else None
        verdict = "OK"   # the first ledgers did not repeat it beside the history
    if verdict != "OK" or state is None:
        return "unclear"
    percent = state.get("secondCheckPercent", 0)
    if type(percent) is int and percent == 0:   # review_claims.percent
        return None
    if not whole or not history:
        return "unclear"
    last = stands = history[-1]
    if last.get("event") in ("undo", "disagreement"):   # history_entries.checked_entry
        stands = next((entry for entry in reversed(history) if entry.get("stands")), last)
    if stands.get("decision") != "OK" or not stands.get("revision"):
        return "unclear"
    if stands.get("event") == "settlement":
        return None
    if stands.get("event") not in ("decision", "undo"):
        return "unclear"
    action = answer(stands)
    if action == "agree":
        return None
    # A disagreement with a decision that stands again was withdrawn.
    return "differs" if action == "disagree" and stands is last else "alone"


def _ask_about_pass(why, body, run, photo, state):
    # A previous answer can still bar a pass that waits for a new answer. Name the outstanding defect or
    # unreadable answer in that case, even after switching the check on. Answers to other photos do not matter.
    if not why:
        return True
    if why != "alone":
        return False
    answers = _reviews(state or {})
    return any(f"second/inspection/{run}-{photo}/{entry.get('revision')}" in answers for entry in body["overrideHistory"])


def _kept_verdicts(ledger, run, state, passes=None):
    """{photo: (the folder of its verdict, why a pass is none)} of the kept ledger. A person's defect counts whatever the
    record was given. ``passes`` gets the records that say pass until here: {(run, photo): record}."""
    found = {}
    if ledger is None or not ledger.is_file():
        return found
    with _reading(ledger) as db:
        if "decisions" not in _tables(db):
            return found
        for identifier, body in db.execute("select id,body from decisions where id>=? and id<?", (f"{run}-", f"{run}.")):
            try:
                photo = int(identifier.rpartition("-")[2])
                if identifier != f"{run}-{photo}":
                    continue  # of a skipped frame (decision_records.skipped_frame), or of a run whose name begins like this one
                body = json.loads(body)
                verdict = REJECT if body.get("humanVerdict") == "NG" else body.get("verdict")
                folder = {PASS: PASS, "OK": PASS, REJECT: REJECT, "NG": REJECT}.get(verdict, REVIEW)
                why = _unfinished(body, run, photo, state) if folder == PASS else None
                found[photo] = (REVIEW if why else folder, why)
                if folder == PASS and passes is not None and _ask_about_pass(why, body, run, photo, state):
                    # A bare model result in an early ledger has no source field. The exact key looked up
                    # for this copy identifies its photo, even if no inspection receipt survives. Supply that
                    # identity to the common reader so an unmatched answer about this very photo still holds it.
                    histories = ("overrideHistory", "regionHistory", "regionDecisions")
                    if ("source" not in body and body.get("decisionId", identifier) == identifier
                            and body.get("runId", run) == run and body.get("rowId", photo) == photo
                            and body.get("humanVerdict") is None and all(body.get(key) in (None, []) for key in histories)):
                        body = dict(body, source="run", decisionId=identifier, runId=run, rowId=photo)
                    passes[run, photo] = body
            except upgrade_changes.READING:
                continue  # unknown
    return found


def _disputed(passes, state, project=None):
    """Reasons the installed reader withholds these copies, keyed by run and photo.
    One that cannot be asked about is no pass when a person has a word on it; without one it is the model's."""
    asked, results = list(passes.items()), _reviews(state or {})

    def source(run, pid):
        if project is None or not isinstance(run, str) or not run or Path(run).name != run or run in (".", ".."):
            return None
        root = project / "v2" / "inspections"
        path = root / run / "run.sqlite"
        if path.is_file() and path.resolve().is_relative_to(root.resolve()) and not path.is_symlink():
            return str(path), run, pid
        return None  # the inspection is gone, or the earlier release kept only its ledger

    photos = [source(*key) for key, _ in asked]
    found = _defects([(body, results) for _, body in asked], photos, check=(state or {}).get("secondCheckPercent", 0))
    if found is None:
        # An unavailable reader cannot confirm a person's word. A model pass with no inspection or human action
        # still has its own record, as in releases which did not keep the inspection.
        answered = {name.rpartition("/")[0] for name in results if isinstance(name, str)}
        return {key: "unclear" for (key, body), photo in zip(asked, photos)
                if photo or "source" not in body or f"second/inspection/{key[0]}-{key[1]}" in answered
                or any(body.get(k) for k in ("humanVerdict", "overrideHistory", "regionHistory", "regionDecisions"))}
    return {key: reason for (key, _), reason in zip(asked, found) if reason is not None}


def _sound(path):
    """Can every page be read? An error of SQLite says no as well."""
    with _reading(path) as db:
        return db.execute("pragma quick_check(1)").fetchone()[0] == "ok"


LEDGER_LABEL = "이전 데이터의 판정 기록"


def _ledger_name(project):
    if project == restore_notices.TOP:
        return "line-decisions.sqlite"
    return f"projects/{project}/v2/line-decisions.sqlite"


def _broken(kept, counts):
    """{project folder: {refuse, why}} of the kept ledgers that prove no pass. One page that cannot be read is enough: which
    records it had is not known. ``counts``: how many verdicts each had when it was kept. ``refuse``: it does not open, or
    has fewer, and nobody returns to it by hand."""
    found, paths = {}, ledgers(kept)
    for name in sorted({*paths, *counts}):
        kept_then = counts.get(name, 0)
        if name not in paths:
            if kept_then:
                found[name] = dict(refuse=True, why="파일이 없음")
            continue
        try:
            with _reading(paths[name]) as db:
                _tables(db)
        except (sqlite3.Error, OSError) as exc:
            found[name] = dict(refuse=True, why=f"파일을 열 수 없음({type(exc).__name__})")
            continue
        try:
            sound = _sound(paths[name])
            with _reading(paths[name]) as db:
                there = db.execute("select count(*) from decisions").fetchone()[0] if "decisions" in _tables(db) else 0
        except (sqlite3.Error, OSError):
            sound = False
        if not sound:
            found[name] = dict(refuse=False, why="파일이 손상됨")
        elif there < kept_then:
            found[name] = dict(refuse=True, why=f"판정 기록 {kept_then:,}건 중 {there:,}건만 있음")
    # The ledger that only an early version left directly in the data folder. No project reads it, so nobody is refused over
    # it; a return that takes it along says that it is damaged, and writes nothing into it (``restore_notices``).
    top = kept / _ledger_name(restore_notices.TOP)
    if top.is_file() and not top.is_symlink():
        try:
            sound = _sound(top)
        except (sqlite3.Error, OSError):
            sound = False
        if not sound:
            found[restore_notices.TOP] = dict(refuse=False, why="파일이 손상됨")
    return found


def _copy_losses(ledger, ledger_before, earlier, state, outputs, add, broken=None):
    """The files in a pass folder whose photo is no pass by the kept data, each with the folder it belongs in then
    (``target``). The verdict decides, not only the place on record: a rejection can still have waited for its folder. Where
    the kept data has a ledger, only a verdict in it that can be read keeps a copy in the pass folder: a receipt proves that
    the program put the file there, and not that the part passes. (Every release with a ledger writes the verdict with the
    result of the photo, and so before any copy.) ``state``: the kept settings, or None when they cannot be read.
    ``broken``: what ``_broken`` says of the kept ledger. It is not trusted in part, neither for a pass nor for a reject:
    every copy goes to the review folder. So does a pass whose copy the kept data does not know, neither by its list nor by
    a receipt: whatever is decided about the photo later, no version would move that file. For the same reason a copy that
    the kept data has in another folder, by its list, its queue or a receipt, goes there."""
    def place(row):
        return row["folder"], row.get("snapshot") or "", row["name"]
    def damaged(why):
        add.unread(LEDGER_LABEL, why, _ledger_name(earlier.name))
    if broken:
        damaged(broken["why"])   # said also when the list of the copies cannot be read
    (copies, lost), listed, known = _copies_now(ledger, ledger_before), set(), {}
    if lost:
        try:
            _listed_passes(ledger)
            told = dict(told=True)
        except (sqlite3.Error, OSError):
            told = {}   # a start that nobody confirmed is not taken back over a ledger that does not open
        add(PASS_FOLDERS, earlier.name, **told, **lost)
    judged, passes, disputed = ledger_before is not None and ledger_before.is_file(), {}, {}
    if not broken:
        try:
            listed = {place(row) for row in _listed_passes(ledger_before) if row["sure"]}
            known = {run: (_kept_folders(ledger_before, run), _kept_verdicts(ledger_before, run, state, passes),
                           _receipts(earlier, run) if run else {}) for run in {row.get("run") for row in copies}}
        except (sqlite3.Error, OSError):
            broken = True
            damaged("파일이 손상됨")
        else:
            there = {(row.get("run"), row.get("pid")) for row in copies}
            disputed = _disputed({key: body for key, body in passes.items() if key in there}, state, earlier)
    for row in copies:
        run, photo, snapshot = row.get("run"), row.get("pid"), row.get("snapshot") or ""
        folders, verdicts, receipts = known.get(run, ({}, {}, {}))
        receipt = receipts.get((snapshot, photo))
        folder = folders.get((photo, snapshot)) or (PASS if receipt == PASS or place(row) in listed else
                                                    receipt if receipt in (REJECT, REVIEW) else None)
        unknown = not folder and (photo, snapshot) not in folders and (snapshot, photo) not in receipts
        verdict, why = verdicts.get(photo, (None, None))
        if (run, photo) in disputed:
            verdict, why = REVIEW, disputed[run, photo]
        if folder in (None, PASS):
            folder = verdict or (REVIEW if judged else folder) or REVIEW
        elif verdict == PASS:
            why = "elsewhere"
        if folder == PASS and row.get("withdraw"):
            folder, why = REVIEW, "elsewhere"
        if folder == PASS and unknown:
            folder, why = REVIEW, "since"
        if broken:
            folder, why = REVIEW, "damaged"
        if folder == PASS:
            continue
        output = outputs.get(row["folder"])
        path = "/".join(filter(None, (output or f"출력 폴더 ‘{row['folder']}’", snapshot, PASS, row["name"])))
        # Told, and no reason against a return by itself: that one must not leave the line without a server.
        add(COPY, path, output=row["folder"], name=row.get("photo"), sure=row["sure"], told=True, run=run, pid=photo,
            snapshot=snapshot, file=row["name"], target=folder if folder in (REJECT, REVIEW) else REVIEW,
            **({"noPass": why} if why and (folder != REJECT or why == "elsewhere") else {}))


def _ask_copies(data, rows, note=None):
    """What becomes of each of these copies when the data goes back: {id: answer of backend/api/v2/return_copies.py}. With
    ``note`` they are moved, and the file of that name has the answers, those of an attempt that was cut short as well."""
    def read(text):
        found = {}
        for line in text.splitlines():
            try:
                found[json.loads(line)["id"]] = json.loads(line)
            except (ValueError, KeyError, TypeError):
                pass  # cut while it was written
        return found
    done = read(note.read_text(encoding="utf-8")) if note and note.exists() else {}
    rows = [row for row in rows if row["id"] not in done]
    if not rows:
        return done
    if note:
        # On the error output: deploy/upgrade keeps the other one until everything is put back.
        print(f"{PASS} 폴더에서 뺄 사본 {len(rows):,}장을 옮깁니다. 서비스는 멈춰 있으며 1,000장에 약 {MOVES}분이 걸립니다. 끝날 때까지 "
              "기다리십시오.", file=sys.stderr, flush=True)
        if note.exists():
            with note.open("a", encoding="utf-8") as stream:
                stream.write("\n")
    answer = _ask(ASK_COPIES, dict(rows=rows, outputs=_registered(data)[0]), str(data), "move" if note else "look", str(note or ""))
    if note:
        return read(note.read_text(encoding="utf-8")) if note.exists() else done
    return read(getattr(answer, "stdout", None) or "")


def _without(facts, mark):
    """Does the code of the version that comes back lack this name? None: not known."""
    try:
        return {0: False, 1: True}.get(subprocess.run(["git", "grep", "-q", mark[0], facts["previous"], "--", mark[1]],
                                                      cwd=facts["checkout"], capture_output=True).returncode)
    except (OSError, KeyError):
        return None


def _say_what_is_shown(facts, rows):
    """``shown`` of each copy that leaves although its kept record says pass: does the version that comes back show the
    photo as a pass? True, False, or None: not known. A repeated pass was one in every version that kept it."""
    known = {}
    for row in rows:
        why = row.get("noPass")
        if why in (None, "damaged", "since", "elsewhere"):   # the last two: nothing is held against the photo itself
            continue
        if why not in known:
            known[why] = why == "repeats" or (_without(facts, WEIGHS) or None if why == "defect" else _without(facts, HOLDS))
        row["shown"] = known[why]


def _queued(ledger):
    """How many moves the kept queue still has. The version that comes back goes through them one after the other, in the
    order they were asked for and so before what it finds itself, also where the return has moved the file already."""
    try:
        with _reading(ledger) as db:
            tables = _tables(db)
            return sum(db.execute(f"select count(*) from {table} where state in ('pending','failed')").fetchone()[0]
                       for table in ("live_copy_returns", "export_copy_returns") if table in tables)
    except (sqlite3.Error, OSError):
        return 0   # no queue, or a row of ``losses`` says so


def _without_folder(data, rows, listed):
    """How many of the listed copies whose folder is not on record lie in a pass folder and stay there: [(project, copy)].
    One that was taken, or that lies in another verdict folder, does not count; one that cannot be looked at now does."""
    leave = {(row["project"], row["run"], row["pid"], row["snapshot"]) for row in rows if row["kind"] == COPY}
    asked = [dict(id=str(number), project=project, run=copy.get("run"), pid=copy.get("pid"), snapshot=copy.get("snapshot") or "",
                  output=copy["folder"], file=copy["name"], target=REVIEW) for number, (project, copy) in enumerate(listed)
             if (project, copy.get("run"), copy.get("pid"), copy.get("snapshot") or "") not in leave]
    try:
        answers = _ask_copies(data, asked)
    except (sqlite3.Error, OSError):
        answers = {}
    found = [answers.get(row["id"], {}) for row in asked]
    return sum(answer.get("state") != "gone" and answer.get("place", PASS) == PASS for answer in found)


def after_start(data, rows):
    """What the version that comes back does about the copies that a return leaves in the pass folders, in one line each. It
    can hold a pass for a reason that is in no record (a stopped model, a reject of the same picture elsewhere), and only
    its own comparison takes such a copy out."""
    stay, nowhere = -sum(row["kind"] == COPY and row["sure"] is True for row in rows), []
    for project, ledger in ledgers(data).items():
        try:
            listed = _listed_passes(ledger)
        except (sqlite3.Error, OSError):
            continue   # a row of ``losses`` says so
        stay += sum(copy["sure"] is True for copy in listed)
        nowhere += [(project, copy) for copy in listed if copy["sure"] is None]
    stay += _without_folder(data, rows, nowhere)
    if stay <= 0:
        return []
    waits = sum(map(_queued, ledgers(data / KEPT / "data").values()))
    first = f"이전 버전이 옮기려던 사본 {waits:,}장을 먼저 처리하므로 " if waits else ""
    never = _without(record(data), COMPARES)
    shown = f"화면에 {REVIEW}으로 표시된 사진의 사본이 {PASS} 폴더에"
    return [*(["되돌린 버전이 사본을 다시 확인하는 버전인지 알 수 없으므로 다음 두 가지를 모두 적습니다."] if never is None else []),
            *([] if never else [
                f"되돌린 버전은 시작한 뒤 {PASS} 폴더의 사본 {stay:,}장을 다시 확인해 화면에 {REVIEW}으로 표시된 사진의 사본을 뺍니다. 뺄 사본 "
                f"1,000장에 약 {COMPARED}분이 걸리며, {first}{stay:,}장을 모두 빼더라도 최대 약 "
                f"{-(-(stay + waits) * COMPARED // 1000):,}분입니다. "
                f"확인이 끝날 때까지는 {shown} 남아 있을 수 있으므로, 그동안 {PASS} 폴더만 보고 부품을 넘기지 마십시오."]),
            *([f"되돌린 버전은 {PASS} 폴더의 사본을 다시 확인하지 않습니다. {shown} 있으면 직접 빼십시오. 파일 이름을 화면의 사진과 대조하는 "
               f"일을 마칠 때까지는 프로젝트의 {PASS} 폴더 전체를 {REVIEW}으로 취급하십시오."] if never is not False else [])]


def _look_at_copies(data, rows):
    """Say of each copy whether it can be moved, and leave out those that are found where they belong or were never let
    into the pass folder."""
    copies = [row for row in rows if row["kind"] == COPY]
    answers = _ask_copies(data, copies) if copies else {}
    for row in copies:
        answer = answers.get(row["id"], {})
        row["stays"] = _state(answer)
    return [row for row in rows if row["kind"] != COPY or row["stays"] not in (None, "gone")
            or (row["sure"] if row["stays"] else answers[row["id"]]["place"] == PASS)]


PASS_FOLDERS = "pass_folders"   # a row for each project whose new list of copies cannot be read, or not all of it


def _name_folders(data, rows):
    """The registered output folders, on each of those rows. Nothing says which of them a project used since, so all are
    named, with those that only the kept data has: a copy stays where it is when the folder is taken off the list."""
    asked = [row for row in rows if row["kind"] == PASS_FOLDERS]
    if asked:
        outputs, why = _registered(data)
        earlier, _ = _registered(data / KEPT / "data")
        folders = sorted({(path, name) for found in (earlier, outputs) for name, path in found.items()})
        for row in asked:
            row.update(folders=[dict(path=path, name=name) for path, name in folders], listUnread=why)


def _folder_text(rows):
    """What nobody could compare, where it can lie and what a person does. The same before the consent and after it."""
    rows = [row for row in rows if row["kind"] == PASS_FOLDERS]
    if not rows:
        return []
    def much(row):
        if not row["read"] and row["count"] is None:
            return row["why"]
        return (f"{row['why']} · 읽지 못한 행 {'수를 알 수 없음' if row['count'] is None else format(row['count'], ',') + '개'} · "
                f"읽은 행 {row['read']:,}개로만 비교함")
    folders, why = rows[0]["folders"], rows[0]["listUnread"]
    lines = [f"새 버전의 판정 기록을 읽을 수 없어 {PASS} 폴더의 사본을 이전 데이터와 비교하지 못한 프로젝트가 {len(rows):,}개 있습니다. 이전 데이터에 "
             f"합격으로 남지 않는 사본이 {PASS} 폴더에 있을 수 있으며, 서버는 그 사본을 찾지도 옮기지도 못합니다.",
             *(f"- {upgrade_changes.plain(row['projectName'])} · {_ledger_name(row['id'])} · {much(row)}" for row in rows)]
    if why:
        lines.append(f"등록한 출력 폴더의 목록({upgrade_changes.FOLDERS})도 읽을 수 없어({why}) 어느 폴더인지 모두 적지 못합니다. 관리자가 관리 → "
                     "서버 폴더에서 출력 폴더의 경로를 확인하십시오. 되돌린 뒤 이 화면에는 업그레이드 전에 등록한 폴더만 있으므로, 그 뒤에 등록한 "
                     "폴더는 라인 PC와 공유 폴더의 설정에서 찾으십시오.")
    if folders:
        projects = ", ".join(upgrade_changes.plain(row["projectName"]) for row in rows)
        lines.append("업그레이드 전에 등록한 출력 폴더는 다음과 같습니다." if why else
                     "어느 프로젝트가 어느 폴더에 복사했는지 알 수 없으므로 등록한 출력 폴더를 모두 적습니다. 판정별로 복사한 폴더에서는 그 안에 "
                     f"있는 날짜별 폴더의 {PASS} 폴더도 해당합니다.")
        lines += [f"- {upgrade_changes.plain(row['path'], 4096)}/{PASS} · {upgrade_changes.plain(row['name'])} · 프로젝트 {projects}"
                  for row in folders]
    elif not why:
        lines.append("등록한 출력 폴더가 없습니다. 등록을 해제한 출력 폴더가 있으면 그 폴더가 해당합니다.")
    lines.append(f"이 {PASS} 폴더의 부품을 더 넘기지 마십시오. 모든 파일을 화면의 사진과 하나씩 대조할 때까지 {PASS} 폴더 전체를 {REVIEW}으로 "
                 "취급하십시오.")
    return lines


def _state(answer):
    """None: moved, or it can be. "gone": no such file is there. Otherwise why the copy stays."""
    return {"out": None, "gone": "gone"}.get(answer.get("state"), answer.get("why") or "unknown")


class Row(dict):
    """One record. A second change of it can leave the row as it was, and is another record to a person who accepts the list."""
    state = None


class _Losses:
    """Collects the rows of one project. What cannot be read is a row too, and the parts after it are still read."""

    def __init__(self, rows, project, title, since=None):
        self.rows, self.of, self.since = rows, dict(project=project, projectName=title), since

    def __call__(self, kind, identifier, state=None, **details):
        """``state``: what the record says now, where the row does not show all of it (``Row``)."""
        row = Row(kind=kind, id=identifier, **self.of, **details)
        if state is not None:
            row.state = hashlib.sha256(repr(state).encode()).hexdigest()[:16]
        self.rows.append(row)
        return row

    def unread(self, label, why, identifier=None, **more):
        self.rows.append(upgrade_changes.unread(label, why, project=self.of["projectName"], identifier=identifier) | more)

    def part(self, label, work, *given):
        try:
            return work(*given)
        except upgrade_changes.READING as exc:
            self.unread(label, f"읽을 수 없음({type(exc).__name__})")
            return None


def _more_verdicts(ledger, then, add):
    """A kept ledger that is damaged cannot be compared record by record. How many it had is known."""
    with _reading(ledger) as db:
        now = db.execute("select count(*) from decisions").fetchone()[0] if "decisions" in _tables(db) else 0
    if now > then:
        add.unread("판정", f"사본을 만든 뒤에 판정 {now - then:,}건이 늘었으나 사본이 손상되어 하나씩 견줄 수 없음", recorded=True)


def _project_losses(project, earlier, ledger_before, outputs, add, broken=None, kept_then=None):
    """The records of one project that the kept copy does not have."""
    ledger = project / "v2" / "line-decisions.sqlite"
    ledger = ledger if ledger.is_file() else None
    if not earlier.is_dir():
        add("project", project.name)
    states = add.part("재검 목록과 자동 판정 보류", _settings, project), add.part("이전 데이터의 설정 기록", _settings, earlier)
    if states[1] is not None and not broken and add.part("이전 데이터의 판정 기록", _settings_gone, earlier, ledger_before):
        add.unread("이전 데이터의 설정 기록", "두 사람 확인을 켰는지 알 수 없음(설정 기록이 없음)")
        states = states[0], None
    if ledger:
        add.part("새 기록", _verdict_losses, ledger, ledger_before, earlier, states, add)
        if broken and kept_then is not None:
            add.part("판정 기록의 수", _more_verdicts, ledger, kept_then, add)
    if None not in states:
        add.part("재검 목록에서 남긴 확인", _review_losses, *states, add)
        add.part("자동 판정 보류", _hold_losses, *states, add)
    add.part("자동 불합격 중지", _stop_losses, ledger, ledger_before, add)
    add.part("사진", _photo_losses, project, earlier, add)
    add.part("작업", _job_losses, project, earlier, add)
    for kind, label in WORK.items():
        if kind != "reevaluation" and (None not in states or kind in WORK_TABLES or kind == "report"):
            add.part(label, _work_losses, project, earlier, states, kind, add)
    add.part("`합격` 폴더의 사본", _copy_losses, ledger, ledger_before, earlier, states[1], outputs, add, broken)


def losses(data, broken=None):
    """What a return would undo: every record since, those that a person rejected first (``reject``) and otherwise oldest
    first within a project, then every difference in what grants something or decides a verdict (upgrade_changes.ENTRIES).
    What cannot be read is a row too, never a silence. The copies in the pass folders whose photo is no pass by the kept
    data are rows as well (COPY): the return moves them, and ``stays`` says why it cannot.
    ``told``: such a row is named and asked about when a person returns, and does not keep a start that nobody confirmed
    from being taken back.
    Asked in every phase: also an upgrade that never started the new service can have left the earlier one to record."""
    kept = data / KEPT / "data"
    facts = record(data)
    if facts is None:
        raise Refused("되돌릴 사본이 없습니다.")
    back = _back(data, facts)
    before, rows, told = ledgers(kept), [], set()
    if facts["phase"] == "returning":
        broken = {} if "projects" in back else facts.get("damaged") or {}
    broken = _broken(kept, facts.get("decisions") or {}) if broken is None else broken
    # A copy made from a backup (``install``) was made just now, and says nothing about when the new release started.
    since = datetime.fromisoformat(facts["keptAt"]) if facts.get("keptAt") and not facts.get("install") else None
    try:
        outputs = _outputs(data)
    except sqlite3.Error:
        outputs = {}  # told by upgrade_changes.compare; the copies are named with their registered folder
    projects = data / "projects"
    for project in sorted(projects.iterdir()) if projects.is_dir() and "projects" not in back else ():
        if project.is_symlink() or not ((project / "project.json").is_file() or (project / "v2").is_dir()):
            continue
        earlier = kept / "projects" / project.name
        title = upgrade_changes._title(project if (project / "project.json").is_file() else earlier)
        _project_losses(project, earlier, before.get(project.name), outputs,
                        _Losses(rows, project.name, title, since), broken.get(project.name),
                        (facts.get("decisions") or {}).get(project.name))
        told.add(project.name)
    for name in sorted(broken.keys() - told):   # deleted since, so nothing else names it
        _Losses(rows, name, name and upgrade_changes._title(kept / "projects" / name)).unread(
            LEDGER_LABEL, broken[name]["why"], _ledger_name(name))
    rows = _look_at_copies(data, rows)
    _name_folders(data, rows)
    _say_what_is_shown(facts, rows)
    return sorted(rows, key=lambda row: not row.get("reject")) + upgrade_changes.compare(data, kept, back)


def loss_digest(rows):
    states = [state for row in rows if (state := getattr(row, "state", None))]
    return hashlib.sha256(json.dumps([rows, states] if states else rows, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]


def _known_as(row):
    """What a return that is continued knows a row by. A copy is its file: that it was moved, or cannot be looked at now, is no
    new record. The same holds for what the installed release says about a row, which can be half exchanged by then."""
    if row["kind"] == COPY:
        facts = [COPY, *(row.get(key) for key in ("project", "run", "pid", "snapshot", "output", "file"))]
    else:
        facts = [{key: value for key, value in row.items() if key != "reject"}, getattr(row, "state", None)]
    return hashlib.sha256(json.dumps(facts, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]


def _back(data, facts):
    """The names that a return which was cut short has exchanged already, or is about to put into an empty place."""
    if facts["phase"] != "returning":
        return set()
    return {name for name in facts["entries"] if not (os.path.lexists(data / KEPT / "data" / name) and os.path.lexists(data / name))}


def unasked(data, facts):
    """Of a return that was cut short: the records that it would still set aside and that were in no list a person accepted (P1).
    The record of an earlier release does not say what was asked, so there everything is asked."""
    if facts.get("finished"):
        return []
    asked = set(facts.get("asked") or ())
    return [row for row in losses(data) if _known_as(row) not in asked and (not asked or not (
        row["kind"] == PASS_FOLDERS or row["kind"] == "miss" or row.get("entry") is None and row.get("label") == OPINIONS))]


def to_accept(data):
    """The rows a person is asked about before a return: all of them, and those that are new since when it goes on."""
    facts = record(data)
    return unasked(data, facts) if facts and facts["phase"] == "returning" else losses(data)


KINDS = {"verdict": "새 판정", "decision": "기존 판정에 사람이 남긴 확인", "review": "재검 목록에서 남긴 확인",
         "miss": "놓침으로 확인한 불량", "hold": "자동 판정 보류",
         "photo": "추가한 사진", "label": "이름표를 바꾼 사진", "part_key": "부품 키를 바꾼 사진",
         "model": "학습한 모델", **WORK, "job": "학습·가져오기 작업",
         "job_changed": "상태나 결과가 바뀐 학습·가져오기 작업", "project": "새 프로젝트"}
COPIES_SHOWN = 50


def _facts(row):
    return " · ".join(upgrade_changes.plain(fact) for fact in (
        row["projectName"], row.get("name") or row["id"], row.get("partId"), row.get("time"),
        row.get("recordedVerdict") and f"당시 판정 {row['recordedVerdict']}") if fact)


def _reject_text(rows, most=None):
    """What a person rejected since. The kept data can hold a pass for the same part, so these come before the counts."""
    rejects = [row for row in rows if row.get("reject")]
    if not rejects:
        return []
    lines = [f"되돌리면 사람이 불합격으로 판정한 기록 {len(rejects):,}건이 사라집니다. 이전 데이터에는 같은 부품이 합격으로 남아 있을 수 "
             "있으므로 라인 입력을 열기 전에 다시 불합격으로 판정하십시오."]
    lines += [f"- {_facts(row)}" for row in rejects[:most]]
    if most is not None and len(rejects) > most:
        lines.append(f"  … 나머지 {len(rejects) - most:,}건은 전체 목록에 있습니다.")
    return lines


def _why(code):
    return STAYS.get(code, "옮길 수 있는지 확인하지 못함" if code == "unknown" else f"옮기지 못함({code})")


def _by_place(copies):
    """(those that stay in the pass folder, those that are not there, those that are moved). Where another file was moved
    instead of the copy, neither of them is there."""
    away = "gone", "copy_replaced_moved"
    return ([row for row in copies if row["stays"] not in (None, *away)], [row for row in copies if row["stays"] in away],
            [row for row in copies if row["stays"] is None])


def _copy_text(rows, most=None, done=False):
    """The copies in the pass folders that are no pass by the kept data. A site may ship from there, so the files are named
    and not only counted: first those that stay, and each reason with a count of its own. ``done``: after the return."""
    copies, lines = [row for row in rows if row["kind"] == COPY], []

    def named(found, title, more):
        for why, reason in NO_PASS.items():
            group = [row for row in found if row.get("noPass") == why]
            if group:
                lines.append(title.format(len(group), reason))
                lines.extend(f"- {upgrade_changes.plain(row['id'], 4096)}{more(row)}" for row in group[:most])
                if most is not None and len(group) > most:
                    lines.append(f"  … 나머지 {len(group) - most:,}장은 전체 목록에 있습니다.")
    stays, gone, moves = _by_place(copies)
    named(stays, f"{'출력' if done else '되돌려도 출력'} 폴더의 {PASS} 폴더에 사본 {{:,}}장이 그대로 남습니다. {{}} 서버가 옮기지 못하므로 "
          "라인 입력을 열기 전에 빼십시오.",
          lambda row: {True: "", False: " (옮기던 중이어서 다른 판정 폴더에 있을 수 있음)", None:
                       " (폴더가 기록되지 않아 다른 판정 폴더에 있을 수 있음)"}[row["sure"]] + f" · {_why(row['stays'])}")
    named(gone, f"목록에 있는 사본 {{:,}}장이 {PASS} 폴더에 없습니다. {{}} 이미 가져갔을 수 있으므로 해당 부품을 찾아 확인하십시오.",
          lambda row: "" if row["stays"] == "gone" else f" · {_why(row['stays'])}" + (
              f": {upgrade_changes.plain(row['other'], 4096)}" if row.get("other") else ""))
    named(moves, f"{'되돌리면서' if done else '되돌리면'} {PASS} 폴더의 사본 {{:,}}장을 {'뺐습니다' if done else '뺍니다'}. {{}}",
          lambda row: f" → {upgrade_changes.plain(row.get('put') or row['target'], 4096)}")
    shown = [row for row in moves if row.get("shown", False) is not False]
    if shown:
        reasons = {row["noPass"] if row["noPass"] in ("repeats", "defect") else "alone" for row in shown}
        kinds = [text for reason, text in (("alone", "두 번째 사람이 확인하지 않은 합격"), ("repeats", "이어받은 합격"),
                                           ("defect", "불량이라는 의견이 있는 합격")) if reason in reasons]
        ends = "할 수 있습니다" if any(row["shown"] is None for row in shown) else "합니다"
        lines.append(f"이전 버전은 {'과 '.join(kinds)}도 합격으로 보므로, 파일을 {REVIEW} 폴더로 옮겨도 그 사진 {len(shown):,}장을 "
                     f"합격으로 표시{ends}.")
    return lines


def _left_to_do(rows, damaged=(), unread=()):
    """What a person has to do about the copies after a return, in one line: the lists are long, and the line that asks for
    it stands above them (``deploy/upgrade`` prints this one last)."""
    stays, gone, _ = map(len, _by_place(rows))
    damaged = [name for name in damaged if name != restore_notices.TOP]   # that one no line waits for (``_damaged_text``)
    asked = [*([f"{PASS} 폴더에 그대로 남은 사본 {stays:,}장을 빼십시오."] if stays else []),
             *([f"{PASS} 폴더에 없는 사본 {gone:,}장의 부품을 찾아 확인하십시오."] if gone else []),
             *([f"판정 기록을 읽지 못한 프로젝트 {len(unread):,}개의 {PASS} 폴더 전체를 {REVIEW}으로 취급하고 모든 파일을 화면의 사진과 "
                "대조하십시오."] if unread else []),
             *([f"손상된 판정 기록 파일 {len(damaged):,}개를 복원하십시오."] if damaged else [])]
    return " ".join(["라인 입력을 열기 전에 할 일이 있습니다.", *asked, "파일의 경로는 위 목록에 있습니다."]) if asked else None


def _new_copies(rows, again):
    """The copies that the kept data does not know, after the return: their names in a file of their own beside the record
    of the return, to find the parts, and what a person has to do about them in one line. None: there was none."""
    copies = [row for row in rows if row.get("noPass") == "since" and row["stays"] is None]
    if not copies:
        return None
    path, counts = again.with_name(f"{again.stem}-copies.txt"), {}
    for row in copies:
        counts[row["projectName"]] = counts.get(row["projectName"], 0) + 1
    path.touch(mode=0o600)
    path.write_text("".join(f"{upgrade_changes.plain(row['projectName'])}\t{upgrade_changes.plain(row['id'], 4096)}"
                            f"\t{upgrade_changes.plain(row['put'], 4096)}\n"
                            for row in copies), encoding="utf-8")
    named = ", ".join(f"{upgrade_changes.plain(name)} {count:,}장" for name, count in counts.items())
    return (f"업그레이드 이후에 만들어진 사본 {len(copies):,}장은 이전 버전의 기록에 없어 {REVIEW} 폴더로 옮겼습니다({named}). "
            f"목록: {path}. 해당 부품은 다시 검사하십시오. 다른 판정 폴더의 사본은 기록에 없어도 그대로 두었습니다.")


def loss_text(rows, unstarted=False):
    """``unstarted``: the new version never ran, so the data that would leave is not the new version's."""
    if not rows:
        return [("되돌리기용 사본을 만든" if unstarted else "업그레이드") + " 뒤에 새로 남은 기록이 없고, 권한과 판정 설정도 이전과 같습니다."]
    counts = {kind: sum(row["kind"] == kind for row in rows) for kind in KINDS}
    lines = _folder_text(rows) + _copy_text(rows, COPIES_SHOWN) + _reject_text(rows, COPIES_SHOWN)
    if any(counts.values()):
        lines.append("새 버전은 시작하지 않았으나 되돌리기용 사본을 만든 뒤에 기록이 남았습니다. 되돌리면 다음 기록이 운영 데이터에서 빠집니다."
                     if unstarted else "되돌리면 다음 기록이 이전 버전의 데이터에 없습니다.")
        for kind, label in KINDS.items():
            if not counts[kind]:
                continue
            lines.append(f"- {label} {counts[kind]:,}건")
            if kind in WORK or kind in ("photo", "label", "part_key", "model", "job", "job_changed", "project"):
                examples = [row for row in rows if row["kind"] == kind][:5]
                lines.extend(f"  - {_facts(row)}" for row in examples)
                if counts[kind] > 5:
                    lines.append(f"  외 {counts[kind] - 5:,}건")
    if counts["miss"] or counts["hold"]:
        lines.append("  놓침과 보류의 기록이 빠지면 자동 합격의 근거가 실제보다 좋게 계산됩니다. 되돌린 뒤 같은 놓침을 다시 "
                     "기록하고, 보류했던 모델은 자동 합격을 다시 멈추십시오.")
    if counts["part_key"]:
        lines.append("  부품 키가 빠지면 같은 부품의 사진을 서로 다른 부품으로 셉니다. 되돌린 뒤 같은 부품 키를 다시 입력하십시오.")
    if counts["job"]:   # each import is a job, and its number is stored in the same commit
        lines.append("  가져오기 번호가 빠지면 이미 끝난 가져오기가 같은 번호로 다시 실행될 수 있습니다. 되돌린 뒤 같은 요청을 다시 "
                     "보내기 전에 사진 목록을 확인하십시오.")
    for kind, title in ((upgrade_changes.CHANGED, "되돌리면 권한과 판정 설정의 다음 변경이 취소됩니다."),
                        (upgrade_changes.UNREAD, "다음 항목은 비교하지 못했습니다. 바뀐 내용이 있는지 화면에서 확인하십시오.")):
        said = [f"- {upgrade_changes.sentence(row)}" for row in rows if row["kind"] == kind]
        lines += [title, *said] if said else []
    lines.append("  감사 기록과 도우미 대화의 변경은 세지 않았습니다. 이 변경도 이전 버전에는 없습니다.")
    return lines


def again_text(rows):
    """The same rows after the return, as what is to be done again. What became of the copies is written when they have
    been moved (``_take_out``)."""
    lines = _folder_text(rows) + _copy_text(rows) + _reject_text(rows)
    rest = [row for row in rows if row["kind"] not in (COPY, PASS_FOLDERS) and not row.get("reject")]
    if rest:
        lines += [*([""] if lines else []), "되돌리면서 취소된 내용입니다. 필요한 것을 이전 버전에서 다시 하십시오.", ""]
    for row in rest:
        if row["kind"] in KINDS:
            lines.append(f"- 없어진 기록 · {KINDS[row['kind']]} · {_facts(row)}")
        else:
            lines.append(f"- {upgrade_changes.sentence(row)}")
    return "\n".join(lines) + "\n"


# ---------- putting back ----------

NOTHING_DONE = "되돌리지 않았습니다. 아무것도 바꾸지 않았습니다."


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


def _repair(kept, names, archive, look=False):
    """Take the files from the backup. Unlink first: the kept name still shares its content with the live file. ``look``:
    only ask whether it has them."""
    # The names come from the data folder: none may lead out of the copy.
    if archive.parent != kept.parent.parent / "backups" or any(
            Path(name).is_absolute() or ".." in Path(name).parts or
            not (kept / name).parent.resolve().is_relative_to(kept.resolve()) for name in names):
        raise Refused("사본의 기록에 데이터 폴더 밖의 경로가 있어 되돌리지 않았습니다.")
    wanted, needed = set(names), f"새 버전이 고쳐 쓴 파일 {len(names)}개를 업그레이드 전 백업에서 가져와야 합니다."
    try:
        with tarfile.open(archive) as tar:
            for item in tar:
                name = item.name.removeprefix("./")
                if name in wanted and item.isfile():
                    wanted.discard(name)
                    if look:
                        continue
                    with tar.extractfile(item) as source:
                        data_names.write(kept, name, source, mode=item.mode & 0o777, times=(item.mtime, item.mtime))
    except data_names.Foreign:
        raise
    except (OSError, EOFError, zlib.error, tarfile.TarError) as exc:
        why = "파일이 없음" if not archive.is_file() else f"{type(exc).__name__}: {exc}"
        raise Refused(f"{needed} 백업에서 가져올 수 없어 {NOTHING_DONE} 백업 파일을 확인하거나 제자리에 둔 뒤 같은 명령을 다시 "
                      f"실행하십시오: {archive} ({why})") from exc
    if wanted:
        raise Refused(f"{needed} 다음 파일이 백업에 없어 {NOTHING_DONE} {', '.join(sorted(wanted)[:5])} · 백업: {archive}")


def _numbers(folder, names):
    return {name: os.lstat(folder / name).st_ino for name in names if os.path.lexists(folder / name)}


def _not_put_back(kept, live, names, newer):
    """Of ``names``, those that are in neither place as the kept one: not in the copy, and what lies in the live folder
    is missing or is still the entry of the new release (``newer``, its file numbers before the first exchange)."""
    here = _numbers(live, names)
    return [name for name in names if not os.path.lexists(kept / name)
            and (name not in here or here[name] == newer.get(name))]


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
        first = data.with_name(data.name + name)
    else:
        backups = data / "backups"
        with data_names.folder(data, "backups", make=True):
            pass
        first = (backups if same_disk(backups) and str(backups) not in points else data) / name
    # A clock that was set back names the same second twice. What an earlier return put there stays as it is.
    found, number = first, 1
    while os.path.lexists(found):
        number += 1
        found = first.with_name(f"{first.name}-{number}")
    return found


def _aside(data, checkout):
    """The name chosen by _new_aside. It is in the checkout."""
    aside = Path(json.loads((checkout / RUNTIMES / SEAL).read_text(encoding="utf-8"))["aside"])
    prefix = {data.parent: data.name, data / "backups": "", data: ""}.get(aside.parent)
    if prefix is None or not aside.name.startswith(prefix) or not AFTER.fullmatch(aside.name[len(prefix):]):
        raise Refused("새 버전의 데이터를 둘 위치가 올바르지 않아 되돌리지 않았습니다.")
    return aside


def _make_aside(data, checkout, facts):
    """That folder, made by this return and nobody else. A run that goes on with an interrupted one uses it again."""
    aside = _aside(data, checkout)
    if not facts.get("asideMade"):
        try:
            aside.mkdir(mode=0o700)
        except FileExistsError:
            if aside.is_symlink() or not aside.is_dir() or any(aside.iterdir()):  # empty: cut before it was on record
                aside = _new_aside(data)
                aside.mkdir(mode=0o700)
        facts.update(asideMade=True)
        write_record(data, checkout, facts, aside=str(aside))
    return aside


def _mark(data):
    """No server starts on data that is half exchanged. The server can write here: never through a link. The mark of an
    attempt that was cut short stays until the new one is complete: a full disk must not take it away."""
    path = data / MARKER_FILE
    scratch = path.with_name(path.name + ".tmp")
    scratch.unlink(missing_ok=True)
    with os.fdopen(os.open(scratch, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as stream:
        stream.write("set aside in progress\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(scratch, path)


def _write_again(checkout, rows):
    folder = checkout / NOTES
    folder.mkdir(mode=0o700, exist_ok=True)
    path = folder / f"{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.txt"
    path.touch(mode=0o600)
    path.write_text(again_text(rows), encoding="utf-8")
    return path


def _take_out(data, kept, code, copies):
    """Move the copies out of the pass folders, while the new release and its data are in place. Returns the rows as they
    ended. Nothing here stops the return: what stays is named."""
    try:
        answers = _ask_copies(data, copies, code / "copies.jsonl")
    except (OSError, ValueError, sqlite3.Error, subprocess.SubprocessError):
        answers = {}
    moved = []
    for row in copies:
        answer = answers.get(row["id"], {})
        row["stays"], row["other"] = _state(answer), answer.get("other")
        if row["stays"] is None:
            row["put"] = f"{answer['place']}/{answer['name']}"
            before = [row["snapshot"]] if row["snapshot"] else []
            moved.append((row["output"], "/".join([*before, PASS, row["file"]]), "/".join([*before, row["put"]])))
    try:
        _records_follow(data, kept, moved)
    except (OSError, sqlite3.Error) as exc:
        print(f"확인 필요 · 옮긴 사본의 새 위치를 되돌릴 데이터에 적지 못했습니다({type(exc).__name__}). 이 사본은 보관 기한이 지나도 "
              "자동으로 지우지 않습니다.")
    return copies


def _records_follow(data, kept, moved):
    """The clean-up of the kept data finds a copy at its new place, or it would never remove it (copy_records). A release
    without that record is left as it is."""
    old, new, outputs = kept / COPIES, data / COPIES, _outputs(data)
    if not moved or not old.is_file() or old.is_symlink() or not new.is_file():
        return
    with closing(sqlite3.connect(new.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        rows = [(output, before, row) for output, before, after in moved for row in db.execute(
            "select * from copies where output=? and path=?", (outputs.get(output), after))]
    with closing(sqlite3.connect(data_names.own_store(data, (kept / COPIES).relative_to(data)))) as db, db:
        columns = [row[1] for row in db.execute("pragma table_info(copies)")]
        for output, before, row in rows if columns else ():
            shared = [name for name in columns if name in row.keys()]
            db.execute("delete from copies where output=? and path in (?,?)", (outputs[output], before, row["path"]))
            db.execute(f"insert into copies({','.join(shared)}) values({','.join('?' * len(shared))})",
                       [row[name] for name in shared])


def _ask_for_the_copy_period(data):
    """The period of the copies goes back as well, whatever was decided since: inspection_retention.CONFIRM."""
    folder = data / "server-settings"
    if folder.is_symlink():
        return  # such a folder is not read either, and nothing is deleted
    write_json(folder / "copy-retention-confirm.json",
               dict(value=1, at=datetime.now(timezone.utc).isoformat(), by=""), data)


def _end_sessions(data):
    """A log-in that ended since would be good again. After a return by a person everybody logs in anew."""
    path = data / "accounts" / "accounts.sqlite"
    if path.is_file():
        with closing(sqlite3.connect(data_names.own_store(data, "accounts/accounts.sqlite"))) as db, db:
            if "sessions" in _tables(db):
                db.execute("delete from sessions")


def _damaged_text(damaged, archive):
    if not damaged:
        return []
    def files(names):
        return [f"- {_ledger_name(name)} · {damaged[name]['why']}" for name in names]
    projects = [name for name in damaged if name != restore_notices.TOP]
    lines = ["되돌린 판정 기록 파일이 손상되어 있습니다. 이 프로젝트의 합격은 확인할 수 없으므로, 라인 입력을 열기 전에 파일을 "
             f"복원하십시오. 업그레이드 전 백업에 온전한 파일이 있는지 확인하십시오: {archive}", *files(projects)] if projects else []
    if restore_notices.TOP in damaged:
        lines += ["초기 버전이 데이터 폴더에 바로 남긴 판정 기록 파일이 손상되어 있습니다. 어느 프로젝트의 판정에도 쓰지 않는 파일이어서 "
                  f"되돌리기는 끝났습니다. 온전한 파일이 필요하면 업그레이드 전 백업을 확인하십시오: {archive}",
                  *files([restore_notices.TOP])]
    return lines


def _by_backup(data, checkout, archive):
    """How to return from the backup when the kept copy cannot be used: both commands whole, as they are typed."""
    if not Path(archive).is_file():
        return f"업그레이드 전 백업 파일도 없으므로 되돌리기용 사본을 지우지 마십시오: {archive}"
    place, name = shlex.quote(str(checkout)), shlex.quote(Path(archive).name)
    controller = shlex.quote(os.environ.get("MV_RETURN_CONTROLLER") or str(checkout / "deploy" / "teamctl"))
    tool = f"  MV_DATA={shlex.quote(str(data))} {shlex.quote(str(checkout / 'deploy' / 'upgrade'))}"
    return ("업그레이드 전 백업으로 되돌리려면 다음 두 명령을 차례로 실행하십시오. 첫째 명령은 쓸 수 없는 되돌리기용 사본을 지우고, "
            "둘째 명령은 백업에서 사본을 다시 만들어 사라질 내용을 보여 줍니다.\n"
            f"{tool} --discard-previous {place}\n{tool} --return --from-backup {name} {place} {controller}")


def _ask_first(data, checkout, facts):
    """Every question that can end a return, before anything is exchanged. Returns what ``_broken`` found. A return by a
    person is refused over a ledger that does not open: there is a backup to return from. The one that takes back an
    unfinished upgrade is not: no version could run then."""
    kept, archive = data / KEPT / "data", facts.get("archive") or ""
    instead = f"업그레이드 전 백업으로 되돌리십시오: {archive}"
    if facts["phase"] != "switching":   # the copy of an unfinished upgrade is not given up (discard)
        instead = _by_backup(data, checkout, archive)
    refuse_foreign(data, kept)
    if missing := [name for name in facts["entries"] if not os.path.lexists(kept / name)]:
        raise Refused(f"되돌리기용 사본에 {', '.join(missing[:5])} 항목이 없어 {NOTHING_DONE} {instead}")
    try:
        _git(checkout, "rev-parse", "--verify", "--quiet", f"{facts['previous']}^{{commit}}")
    except subprocess.CalledProcessError:
        raise Refused(f"이전 버전 {facts['previous'][:12]}의 코드가 설치 폴더의 git에 없어 {NOTHING_DONE} git fetch로 받은 뒤 다시 "
                      "실행하십시오.") from None
    if lock := _git_lock(checkout):
        raise Refused(f"중단된 git의 잠금 파일이 있어 {NOTHING_DONE} 다른 git 작업이 없는지 확인하고 이 파일을 지운 뒤 같은 명령을 다시 "
                      f"실행하십시오: {lock}")
    broken = _broken(kept, facts["decisions"])
    if facts["phase"] == "switching":
        return broken
    closed = [f"{kept / _ledger_name(name)}({row['why']})" for name, row in broken.items() if row["refuse"]]
    accounts = kept / upgrade_changes.ACCOUNTS
    if facts["phase"] == "opened" and accounts.is_file():   # the log-ins end in it (_end_sessions)
        try:
            sound = _sound(accounts)
        except (sqlite3.Error, OSError):
            sound = False
        if not sound:
            closed.append(f"{accounts}(파일이 손상됨)")
    if closed:
        raise Unreadable(f"되돌릴 데이터의 파일을 읽을 수 없어 {NOTHING_DONE} {', '.join(closed)}. {instead}")
    return broken


def ready(data, checkout):
    """Asked before the service is stopped for a return by a person."""
    facts = verify(data, checkout)
    if facts is None or facts["phase"] == "returning" or never_switched(facts, checkout):
        return
    refuse_mounts(data)
    kept = data / KEPT
    try:
        _ask_first(data, checkout, facts)
        if altered := _altered(kept / "data", kept / LINKS):
            _repair(kept / "data", altered, Path(facts["archive"]), look=True)
            print(f"새 버전이 고쳐 쓴 파일 {len(altered)}개는 되돌릴 때 업그레이드 전 백업에서 가져옵니다. 백업에 모두 있습니다.")
    except (Refused, data_names.Foreign):
        if facts["phase"] == "starting":   # cut short there: only an opened upgrade lets go of its copy (discard)
            mark(data, checkout, phase="opened", openedAt=now())
        raise
    if note := _branch(checkout, facts):
        print(note)


def _asked(rows, phase, unattended, broken=()):
    """The rows that a person has to accept. When the upgrade itself takes back what it did not finish (``unattended``), a
    difference in the settings can be its own half-done migration and is only told; a record can not. A start that nobody
    confirmed is taken back without a person as well: what is only told does not stop that. ``broken``: beside a ledger that
    cannot be read every verdict looks new, and there the number decides (``_more_verdicts``)."""
    if phase == "starting":
        return [row for row in rows if not row.get("told")]
    if phase == "switching" and unattended:
        return [row for row in rows if (row["kind"] in KINDS or row.get("recorded")) and not row.get("told")
                and not (row["kind"] in ("verdict", "miss") and row.get("project") in broken)]
    return rows


def _accepted_since(data, checkout, facts, rows):
    """A person accepted these as well while the return was cut short: they are on record before anything goes on, their copies leave
    the pass folders with the others, and they are named in the file of what is to be done again."""
    seal = json.loads((checkout / RUNTIMES / SEAL).read_text(encoding="utf-8"))
    copies, folders = ([row for row in rows if row["kind"] == kind] for kind in (COPY, PASS_FOLDERS))
    all_copies = [*facts.get("taken", ()), *(facts.get("copies") or ()), *(row for since in facts.get("copiesSince", ()) for row in since), *copies]
    facts.update(asked=[*facts.get("asked", ()), *map(_known_as, rows)], copiesSince=[*facts.get("copiesSince", ()), *([copies] if copies else [])],
                 passFolders=[*(facts.get("passFolders") or ()), *folders],
                 unsure=facts.get("unsure") or any(row["kind"] == upgrade_changes.UNREAD and row.get("entry") is None for row in rows))
    if "projects" not in _back(data, facts):
        facts.update(afterStart=after_start(data, [*rows, *(row for row in all_copies if row not in copies)]))
    again = Path(seal["again"]) if seal.get("again") else None
    if again and again.is_file():
        with again.open("a", encoding="utf-8") as stream:
            stream.write("\n" + again_text(rows))
    else:
        again = _write_again(checkout, rows)
    write_record(data, checkout, facts, again=str(again), **({} if seal.get("aside") else {"aside": str(_new_aside(data))}))


def _through_the_cut_checkout(checkout, facts):
    """A checkout that was cut short leaves files of the new commit that the earlier one does not know, and the next upgrade
    would take them for somebody's own. Finished first, git takes them away itself on the way back."""
    if facts.get("installing") is False and facts.get("next") and _git(checkout, "rev-parse", "HEAD") == facts["previous"] and _git(
            checkout, "status", "--porcelain", "--untracked-files=normal"):
        subprocess.run(["git", "checkout", "-q", "-f", "--detach", facts["next"]], cwd=checkout, capture_output=True)


def put_back(data, checkout, accepted=None, unattended=False):
    """The previous code, runtimes and data together. Returns (folder with the data that was set aside, notes). An upgrade that
    never switched the code has nothing to put back: (None, notes)."""
    if (said := end_unswitched(data, checkout)) is not None:
        return None, said
    kept, code = data / KEPT, checkout / RUNTIMES
    facts = verify(data, checkout)
    if facts is None:
        raise Refused("되돌릴 사본이 없습니다.")
    notes = []
    with data_lock(data):
        refuse_mounts(data)
        first, finished = facts["phase"] != "returning", facts.get("finished", False)
        if first:
            opened, switching = facts["phase"] == "opened", facts["phase"] == "switching"
            try:
                broken = _ask_first(data, checkout, facts)
            except Unreadable as exc:
                if opened:
                    raise
                raise LossNotAccepted("이전 데이터의 판정 기록을 읽을 수 없어 되돌리지 않았습니다.") from exc   # the new version stays
            rows = losses(data, broken)
            asked = _asked(rows, facts["phase"], unattended, broken)
            if asked and loss_digest(rows) != accepted:
                raise LossNotAccepted(("되돌리기용 사본을 만든" if switching else "업그레이드") + " 뒤에 새로 남은 기록이 있거나 이전 데이터의 판정 기록을 읽을 수 없어 되돌리지 "
                                      "않았습니다.")
        elif rows := unasked(data, facts):
            if loss_digest(rows) != accepted:
                raise LossNotAccepted("되돌리기를 시작할 때 확인한 목록에 없는 기록이 운영 데이터에 있어 이어서 하지 않았습니다.")
            _accepted_since(data, checkout, facts, rows)
        altered = _altered(kept / "data", kept / LINKS)
        if altered:   # only the copy is written to, and the backup may not have them
            _repair(kept / "data", altered, Path(facts["archive"]))
            notes.append(f"새 버전이 고쳐 쓴 파일 {len(altered)}개를 업그레이드 전 백업에서 가져왔습니다.")
        if first:
            aside = _new_aside(data)
            facts.update(phase="returning", ended=opened, damaged=broken, copies=[row for row in rows if row["kind"] == COPY],
                         passFolders=[row for row in rows if row["kind"] == PASS_FOLDERS],
                         # A record that could not be compared may stand in the data alone. A setting is named, and that is enough.
                         unsure=any(row["kind"] == upgrade_changes.UNREAD and row.get("entry") is None for row in rows),
                         afterStart=[] if switching and not asked else after_start(data, rows), unstarted=switching,
                         asked=[_known_as(row) for row in rows], finished=False,
                         newer=dict(
                data=_numbers(data, facts["entries"]), runtimes=_numbers(checkout, facts["runtimes"])))
            write_record(data, checkout, facts, aside=str(aside),
                         again=str(_write_again(checkout, rows)) if rows else None)
        newer = facts.get("newer") or {}
        _mark(data)
        if lost := _not_put_back(kept / "data", data, facts["entries"], newer.get("data", {})):
            raise Refused(f"{', '.join(lost[:5])} 항목이 되돌리기용 사본에도 없고 되돌린 자리에도 없습니다. 서비스를 시작하지 마십시오. "
                          f"업그레이드 전 백업에서 복원하십시오: {facts.get('archive', '')}")
        damaged = facts.get("damaged") or {}
        if waiting := [copies for copies in (facts.get("copies"), *facts.get("copiesSince", ())) if copies]:
            again = Path(json.loads((code / SEAL).read_text(encoding="utf-8"))["again"])
            for copies in waiting:   # each list as it stands in the file of what is to be done again
                planned = "\n".join(_copy_text(copies))
                _take_out(data, kept / "data", code, copies)
                text = again.read_text(encoding="utf-8")
                again.write_text(text.replace(planned, "\n".join(_copy_text(copies, done=True)), 1), encoding="utf-8")
            taken = [*facts.get("taken", ()), *(row for copies in waiting for row in copies)]
            facts.update(copies=[], copiesSince=[], taken=taken, copiesTold=_copy_text(taken, COPIES_SHOWN, done=True),
                         newCopies=_new_copies(taken, again),
                         leftToDo=_left_to_do(taken, damaged, facts.get("passFolders") or ()))
            write_record(data, checkout, facts)
        # The tool found no local change before it started, so whatever differs now is the upgrade's own.
        # What counts is what lies there afterwards. Git ends badly over a file it could not replace even when that file
        # never changed, and ends well over one that did.
        _through_the_cut_checkout(checkout, facts)
        done = subprocess.run(["git", "checkout", "-q", "-f", "--detach", facts["previous"]], cwd=checkout,
                              capture_output=True, encoding="utf-8")
        if (_git(checkout, "rev-parse", "HEAD") != facts["previous"]
                or _git(checkout, "status", "--porcelain", "--untracked-files=no")):
            raise Refused(f"이전 버전의 파일을 모두 되돌리지 못했습니다. 설치 폴더의 권한을 확인하십시오. {done.stderr.strip()[:500]}")
        left = _branch(checkout, facts)
        if facts["branch"] and not left:
            try:
                _git(checkout, "checkout", "-q", facts["branch"])
            except subprocess.CalledProcessError as exc:
                left = (f"확인 필요 · 이전에 쓰던 브랜치 {facts['branch']}(으)로 바꾸지 못해 설치 폴더를 이전 커밋에 그대로 둡니다. "
                        f"다시 실행할 명령: git -C {shlex.quote(str(checkout))} checkout {shlex.quote(facts['branch'])} · "
                        f"{exc.stderr.strip()[:300]}")
        notes += [left] if left else []
        reinstall = facts.get("install", False)  # a copy made from a backup holds no runtimes: deploy/install makes them
        if reinstall:
            pass
        elif code.is_dir():
            reinstall = bool(_altered(code, code / LINKS)
                             or _not_put_back(code, checkout, facts["runtimes"], newer.get("runtimes", {})))
            scrap = code / "new"
            _exchange(code, checkout, scrap, facts["runtimes"], runtimes(checkout))
            if facts["web"] and (code / "web-dist").is_dir():
                shutil.rmtree(checkout / "web" / "dist", ignore_errors=True)
                os.rename(code / "web-dist", checkout / "web" / "dist")
        elif any(not (checkout / name).is_dir() for name in facts["runtimes"]):
            reinstall = True
        aside = _make_aside(data, checkout, facts)
        # After the end the previous version may have run. What it made since is its own, and nothing leaves any more.
        _exchange(kept / "data", data, aside, facts["entries"], [] if finished else entries(data))
        # A prepared backup and a kept copy get the very same exchange clock. A cut here leaves the
        # unfinished marker in place. Repeating the step can only move the numbers farther ahead.
        exchanged = datetime.now(timezone.utc)
        restore_notices.apply(data, damaged)
        if facts.get("ended", True):   # not on record: rather once too often
            _end_sessions(data)
            _ask_for_the_copy_period(data)
            notes.append("검사 출력 사본은 관리 → 저장 공간에서 보관 기한을 다시 저장할 때까지 자동으로 지우지 않습니다.")
        os.sync()
        try:
            found = decision_counts(data, damaged)
        except (sqlite3.Error, OSError) as exc:
            raise Refused(f"되돌린 데이터의 판정 기록을 읽지 못했습니다({type(exc).__name__}). 서비스를 시작하지 마십시오. 업그레이드 전 "
                          f"백업에서 복원하십시오: {facts.get('archive', '')}") from exc
        # Run again after a start, the old service may have added its own since. None may be missing.
        if any(found.get(name, 0) < count for name, count in facts["decisions"].items() if name not in damaged):
            raise Refused("되돌린 데이터의 판정 기록 수가 업그레이드 전과 다릅니다. 서비스를 시작하지 마십시오.")
        receipt = kept / "data" / "backups" / RESTORED
        if receipt.is_file() and not receipt.is_symlink():
            # Written there, not moved: the backups can lie on a volume of their own.
            try:
                restored = json.loads(data_names.read(kept, Path("data") / "backups" / RESTORED))
                restored["finishedAt"] = exchanged.isoformat()
                write_json(data / "backups" / RESTORED, restored, data)
                notes.append(restore_notices.clock_notice(site_time.text(exchanged, seconds=True, offset=True)))
                receipt.unlink()
            except (ValueError, data_names.Foreign):
                notes.append("마지막 복원의 기록을 읽을 수 없어 되돌리지 않았습니다. 지금의 기록을 그대로 둡니다.")
        if not finished:   # first this, then the mark: a start is refused as long as either says that the return is under way
            facts.update(finished=True)
            write_record(data, checkout, facts)
        (data / MARKER_FILE).unlink()
        unread = facts.get("passFolders") or []
        notes += [*_damaged_text(damaged, facts.get("archive", "")), *_folder_text(unread), *facts.get("copiesTold", ()),
                  *facts.get("told", ())]
        notes.append(f"이전 커밋 {facts['previous'][:12]} · 판정 기록 {sum(found.values()):,}건 확인")
        if again := json.loads((code / SEAL).read_text(encoding="utf-8")).get("again"):
            notes.append(f"again {again}")
        notes += [f"last {line}" for line in (facts.get("newCopies"), *facts.get("afterStart", ())) if line]
        if left := facts.get("leftToDo") or _left_to_do([], damaged, unread):
            # The data of the attempt can hold the only ledger that can be read, and nothing else says where it is at the end.
            notes.append(f"last {left}" + (f" {'되돌리기 전' if facts.get('unstarted') else '새 버전'}의 데이터는 {aside}에 있습니다."
                                          if damaged else ""))
        if damaged or facts.get("unstarted") and facts.get("unsure"):
            notes.append(KEEP_ASIDE)
        if facts.get("unstarted"):
            notes.append(UNSTARTED)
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


def projects(data, revision, longest=1800.0):
    """Informational only. The version has already been confirmed and must never be rolled back here."""
    data = data.resolve()
    report = time.monotonic()
    until = report + longest
    while True:
        pid = _server(data)
        answer = _health(pid) if pid is not None else None
        if not isinstance(answer, dict) or (answer.get("revision") and answer["revision"] != revision):
            print("버전 확인 후 서비스 응답을 확인하지 못했습니다. 라인 입력을 열기 전에 서비스 상태와 로그를 확인하십시오.")
            return
        if "projectsTotal" not in answer:  # an earlier release
            return
        total, opening, failed = (answer[name] for name in ("projectsTotal", "projectsOpening", "projectsFailed"))
        now = time.monotonic()
        if not opening or now >= until:
            if opening:
                print(f"서비스가 실행 중입니다. 확인 중인 프로젝트 {opening}개는 확인이 끝나면 자동으로 열립니다.")
            if failed:
                print(f"프로젝트 {failed}개를 열지 못했습니다. 운영 현황과 서비스 로그에서 원인을 확인하십시오.")
            return
        if now >= report:
            print(f"프로젝트 {total}개 중 {total - opening - failed}개가 열렸습니다.", flush=True)
            report = now + 60
        time.sleep(min(2, until - now))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["room", "keep", "losses", "put-back", "verify", "ready", "starting", "started", "projects", "opened",
                                           "installing", "end", "discard", "forget", "expire"])
    parser.add_argument("data", type=Path)
    parser.add_argument("rest", nargs="*")
    parser.add_argument("--accept-loss")
    parser.add_argument("--list", type=Path)
    parser.add_argument("--tools", type=Path)
    parser.add_argument("--named", action="store_true")
    parser.add_argument("--unattended", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    data, rest = args.data.resolve(), args.rest
    if rest and args.action not in ("started", "projects"):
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
        elif args.action == "ready":
            ready(data, rest[0])
        elif args.action == "installing":
            mark(data, rest[0], installing=True)
        elif args.action == "end":
            if (said := end_unswitched(data, rest[0])) is None:
                sys.exit(4)
            print("\n".join([*said, *(["running"] if _server(data) is not None else [])]))
        elif args.action == "starting":
            mark(data, rest[0], phase="starting")
        elif args.action == "projects":
            projects(data, rest[0])
        elif args.action == "started":
            if not started(data, rest[0], float(os.environ.get("MV_UPGRADE_START_WAIT") or 300), named=args.named):
                print("서비스가 응답합니다. 이 버전은 버전 번호를 알리지 않아 번호는 대조하지 못했습니다.")
        elif args.action == "losses":
            facts = record(data)
            going, rows = facts is not None and facts["phase"] == "returning", to_accept(data)
            unstarted = facts["phase"] == "switching" or going and bool(facts.get("unstarted"))
            if going and not rows:
                print("되돌리기를 시작할 때 확인한 기록 말고 새로 남은 기록이 없습니다. 이어서 되돌립니다.")
            else:
                print("\n".join([*(["되돌리기를 시작할 때 확인한 목록에 없는 기록입니다."] if going else []), *loss_text(rows, unstarted),
                                 *(after_start(data, rows) if not going and (rows or not unstarted) else [])]))
            if args.list and rows:
                write_json(args.list, dict(at=now(), records=rows), data if args.list.is_relative_to(data) else None)
            if rows:
                print(f"digest {loss_digest(rows)}")
        else:
            aside, notes = put_back(data, rest[0], args.accept_loss, args.unattended)
            print("\n".join(note for note in notes if note != "reinstall"))
            if aside:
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
