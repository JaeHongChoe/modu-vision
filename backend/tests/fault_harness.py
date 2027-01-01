"""Power-cut harness for the acceptance fault tests (not a test module).

A test runs ``python -m backend.tests.fault_harness <module>:<scenario> <workdir> <points> <seed>`` in a
fresh interpreter, which imports the product once and then forks:

* one child builds the starting data in ``<workdir>/data`` through the team listener and hands back a context;
  the folder is copied aside as the template;
* for every kill point the template is copied back, a child starts the team listener on it (a restart) and runs
  the scenario's operations, acknowledging each one the moment its response arrives; the harness kills the
  child's whole process tree with SIGKILL after a seeded random delay (a power cut), including any worker the
  product launched in its own session;
* a second child starts the listener again on what was left and compares every stored record with the last
  acknowledged state.

The data folder keeps the same absolute path through every round, because projects record it. The parent never
runs product code, so it stays single-threaded and forking is safe. Every delay comes from ``random.Random(seed)``
and the seed is part of the summary, so a failing round can be replayed. A product process started in a test run
inherits ``MV_FAULT_TAG``; the harness finds those processes through ``/proc`` and kills them as well, so nothing a
killed round started keeps writing into the next one.
"""
from __future__ import annotations

import errno
import importlib
import json
import os
import random
import shutil
import signal
import sys
import threading
import time
import uuid
from pathlib import Path

ORIGIN = "https://team.test"
PASSWORD = "fixture-password-123"


def fast_openapi():
    """Build the core's OpenAPI schema once per harness process instead of once per listener start.

    Starting the team listener spends about two seconds building the same schema for the assistant's tool
    catalogue. The schema depends only on the mounted routes, which every start mounts identically, so the
    harness keeps one copy. No data path reads it.
    """
    import fastapi.applications as applications
    import fastapi.openapi.utils as utils

    if getattr(applications.get_openapi, "cached_by_harness", False):
        return
    real, cache = utils.get_openapi, {}

    def cached(**kwargs):
        key = tuple(sorted((getattr(r, "path", ""), tuple(sorted(getattr(r, "methods", None) or ())),
                            getattr(r, "name", "")) for r in kwargs["routes"]))
        if key not in cache:
            cache[key] = real(**kwargs)
        return cache[key]

    cached.cached_by_harness = True
    applications.get_openapi = cached


def warm(workdir: Path):
    """Start one throwaway listener in the parent so every forked child reuses the cached schema.

    Building the listener starts no thread, and the parent serves no request, so it stays single-threaded.
    """
    fast_openapi()
    from backend.team_server import make_app

    scratch = workdir / "warm"
    (scratch / "dist" / "assets").mkdir(parents=True, exist_ok=True)
    (scratch / "data").mkdir(exist_ok=True)
    make_app(scratch / "data", scratch / "dist", ORIGIN)
    shutil.rmtree(scratch, ignore_errors=True)
    assert threading.active_count() == 1


WATCHED = {"os.rename", "os.remove", "os.rmdir", "os.mkdir", "os.link", "os.symlink", "os.truncate",
           "shutil.rmtree", "shutil.copyfile", "shutil.move", "mv.fault"}
WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
BOUNDARIES = {"count": 0, "kill_at": 0, "seen": []}


def _writing(args):
    mode, flags = (args[1], args[2]) if len(args) >= 3 else (None, 0)
    if isinstance(mode, str) and any(c in mode for c in "wax+"):
        return True
    return isinstance(flags, int) and bool(flags & WRITE_FLAGS)


def _boundary_hook(event, args):
    if event in WATCHED or (event == "open" and _writing(args)):
        BOUNDARIES["count"] += 1
        if BOUNDARIES["count"] == BOUNDARIES["kill_at"]:
            os.killpg(0, signal.SIGKILL)


def arm_boundaries(kill_at=0):
    """Count write boundaries from now on and SIGKILL the process group right before boundary ``kill_at``.

    A boundary is a file opened for writing, a rename or replace, a removal, a directory change, or a SQLite
    commit or data-changing statement. The kill runs before the call it interrupts, so every boundary number
    stands for one point between two writes of the run.
    """
    import sqlite3

    class Counting(sqlite3.Connection):
        def commit(self):
            sys.audit("mv.fault", "commit")
            return super().commit()

        def __exit__(self, kind, value, trace):
            if kind is None and self.in_transaction:
                sys.audit("mv.fault", "commit")
            return super().__exit__(kind, value, trace)

        def execute(self, sql, *args, **kwargs):
            if _mutating(sql):
                sys.audit("mv.fault", "execute")
            return super().execute(sql, *args, **kwargs)

        def executemany(self, sql, *args, **kwargs):
            if _mutating(sql):
                sys.audit("mv.fault", "execute")
            return super().executemany(sql, *args, **kwargs)

        def executescript(self, sql):
            sys.audit("mv.fault", "execute")
            return super().executescript(sql)

    real = sqlite3.connect

    def connect(*args, **kwargs):
        kwargs.setdefault("factory", Counting)
        return real(*args, **kwargs)

    sqlite3.connect = connect
    BOUNDARIES.update(count=0, kill_at=kill_at)
    sys.addaudithook(_boundary_hook)


def _mutating(sql):
    head = str(sql).lstrip().split(None, 1)[0].lower() if str(sql).strip() else ""
    return head in {"insert", "update", "delete", "replace", "commit", "end", "begin", "create", "drop",
                    "alter", "vacuum", "with", "release", "rollback"}


EVERY_BOUNDARY = 1200
FILE_LIMITS = [int(4096 * 1.3 ** k) for k in range(40)]  # RLIMIT_FSIZE choices: 4 KiB to about 110 MiB
STORES = (('VISION_AI_STUDIO_USER_DATA_DIR', 'state'), ('MODU_FLOW_TEMPLATE_DIR', 'flows'),
          ('MODU_SPLIT_MANIFEST_DIR', 'splits'), ('MODU_THUMBNAIL_CACHE_DIR', 'thumbs'))


def boundary_points(total, points, seed, every=EVERY_BOUNDARY):
    """Every write boundary of the run (up to ``every`` of them, else a seeded sample of that many), then random
    times: at least a quarter of ``points`` and enough to reach ``points`` in all."""
    every = int(os.environ.get("MV_FAULT_EVERY") or every)  # a smaller sample for a short check run
    rng = random.Random(seed ^ 0x5EED)
    chosen = list(range(1, total + 1)) if total <= every else sorted(rng.sample(range(1, total + 1), every))
    return chosen, max(points - len(chosen), points // 4)


def renew_identities():
    """A forked child is a new server process: give it the per-process identities a fresh start would."""
    for module, name in (("backend.api.v2.import_files", "_INSTANCE"),
                         ("backend.api.v2.training_preparation", "INSTANCE"),
                         ("backend.api.v2.line_inference", "_PROCESS_INSTANCE"),
                         ("backend.api.v2.label_drafts", "BOOT"),
                         ("backend.api.routes_inspections", "PROCESS_INSTANCE"),
                         ("backend.api.routes_automated_training", "_PROCESS_INSTANCE"),
                         ("backend.engine.comparison_jobs", "_BOOT")):
        loaded = sys.modules.get(module)
        if loaded is not None and hasattr(loaded, name):
            setattr(loaded, name, uuid.uuid4().hex)
    # The training manager is built when the product is imported (in the harness, before any fork): its device
    # reservations carry the process's pid and a random token. Inherited, a restarted listener would take the
    # killed round's reservation for its own and hold it as uncertain, which a real restart never does.
    training = sys.modules.get("backend.api.routes_training")
    leases = getattr(getattr(training, "training_job_manager", None), "_leases", None)
    if leases is not None:
        leases.owner = f"{os.getpid()}:{uuid.uuid4().hex}"


def listener(root: Path, scenario):
    """Start the team listener on ``root`` the way a service start does, and a browser client for it.

    The start runs the listener's startup (the recovery of interrupted trainings, imports and inspections a service
    start runs); a test client alone does not. Its shutdown never runs: every listener here ends with its process,
    by a power cut or by the process's own exit."""
    from fastapi.testclient import TestClient

    from backend.team_server import make_app

    app = make_app(root / "data", root / "dist", ORIGIN)
    app.state.core.state.v2_training_profile = "smoke"
    getattr(scenario, "configure", lambda app: None)(app)
    client = TestClient(app, base_url=ORIGIN, raise_server_exceptions=False)
    client.__enter__()
    return app, client


def signed_in(client, ctx):
    client.cookies.update(ctx["cookies"])
    return {"Origin": ORIGIN, "X-CSRF-Token": ctx["csrf"]}


def sweep_tagged(tag: str):
    """SIGKILL every process that carries this round's tag, whatever session it moved to."""
    needle = f"MV_FAULT_TAG={tag}".encode()
    for _ in range(3):
        found = False
        for entry in Path("/proc").iterdir():
            if not entry.name.isdigit() or int(entry.name) == os.getpid():
                continue
            try:
                if needle in (entry / "environ").read_bytes().split(b"\0"):
                    os.kill(int(entry.name), signal.SIGKILL)
                    found = True
            except (OSError, ValueError):
                continue
        if not found:
            return
        time.sleep(0.05)


def _write(fd, value):
    data = (json.dumps(value, ensure_ascii=False) + "\n").encode()
    view = memoryview(data)
    while view:
        view = view[os.write(fd, view):]


def _read_raw(fd):
    chunks = []
    while True:
        try:
            chunk = os.read(fd, 1 << 16)
        except InterruptedError:
            continue
        if not chunk:
            break
        chunks.append(chunk)
    os.close(fd)
    return b"".join(chunks)


def _read_lines(fd, prefix=b""):
    return _parse(prefix + _read_raw(fd))


def _parse(raw):
    lines = raw.decode(errors="replace").splitlines()
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except ValueError:
            out.append({"garbled": line[:200]})
    return out


CHILD = {"pipe": None}  # the pipe to the parent, in a child ``_fork`` started


def _fork(body, tag):
    """Run ``body(write)`` in a child of its own process group; returns (pid, read end of its pipe)."""
    assert threading.active_count() == 1, "the harness must stay single-threaded before fork"
    read, write = os.pipe()
    pid = os.fork()
    if pid == 0:
        os.close(read)
        code = 0
        try:
            os.setpgid(0, 0)
            os.environ["MV_FAULT_TAG"] = tag
            CHILD["pipe"] = write
            renew_identities()
            body(lambda value: _write(write, value))
        except BaseException as exc:  # reported to the parent, which decides
            import traceback
            try:
                _write(write, {"error": repr(exc), "trace": traceback.format_exc()[-2000:]})
            except OSError:
                pass
            code = 1
        finally:
            os._exit(code)
    os.close(write)
    return pid, read


def _reap(pid, tag):
    try:
        os.killpg(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    _, status = os.waitpid(pid, 0)
    sweep_tagged(tag)
    return status


def run_child(body, tag, timeout):
    import select

    pid, read = _fork(body, tag)
    deadline = time.monotonic() + timeout
    chunks = []
    while time.monotonic() < deadline:
        ready, _, _ = select.select([read], [], [], 0.2)
        if ready:
            chunk = os.read(read, 1 << 16)
            if not chunk:
                break
            chunks.append(chunk)
    else:
        _reap(pid, tag)
        os.close(read)
        return _parse(b"".join(chunks)) + [{"error": f"timeout after {timeout}s"}], -1
    os.close(read)
    _, status = os.waitpid(pid, 0)
    sweep_tagged(tag)
    return _parse(b"".join(chunks)), status


def _identity(path: Path):
    info = path.lstat()
    return info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def identities(root: Path) -> dict:
    """Inode, size and times of every regular file under ``root``, by relative path."""
    found = {}
    for directory, _names, files in os.walk(root):
        for name in files:
            path = Path(directory, name)
            if not path.is_symlink():
                found[str(path.relative_to(root))] = _identity(path)
    return found


def _same_bytes(one: Path, other: Path) -> bool:
    with one.open("rb") as left, other.open("rb") as right:
        while True:
            block = left.read(1 << 20)
            if block != right.read(1 << 20):
                return False
            if not block:
                return True


def _sync(source: Path, target: Path, keep):
    """Make ``target`` hold what ``source`` holds. A file of ``target`` for which ``keep(relative, path)`` is true
    stays where it is (same inode, same change time); every other file, link and folder is removed or copied."""
    for directory, names, files in os.walk(target, topdown=False):
        folder = Path(directory)
        for name in files:
            path = folder / name
            if path.is_symlink() or not keep(str(path.relative_to(target)), path):
                path.unlink()
        for name in names:
            path = folder / name
            if path.is_symlink():
                path.unlink()
            elif not (source / path.relative_to(target)).is_dir():
                shutil.rmtree(path)
    shutil.copytree(source, target, symlinks=True, dirs_exist_ok=True,
                    copy_function=lambda one, other: os.path.lexists(other) or shutil.copy2(one, other))


def restore(template: Path, work: Path, kept=None):
    """Put ``work`` back to ``template``.

    With ``kept`` (``identities(work)`` taken when the template was copied from it) a file no round has touched is
    left as it is, with its inode and change time, the way a power cut leaves the files it did not write; everything
    else is removed or copied again. A copy would not do for all of them: the product fingerprints the photos a
    model was trained on with their change times, and on a fresh copy every model reads as unfinished."""
    if kept is None or not work.is_dir():
        shutil.rmtree(work, ignore_errors=True)
        shutil.copytree(template, work, symlinks=True)
        return
    _sync(template, work, lambda relative, path: kept.get(relative) == _identity(path))


def adopt(source: Path, target: Path):
    """Make ``target`` hold what ``source`` (a copy) holds, keeping each file of ``target`` whose bytes and
    modification time are unchanged, so files the round did not write keep their identity (see ``restore``)."""
    def unchanged(relative, path):
        other = source / relative
        if not other.is_file() or other.is_symlink():
            return False
        mine, theirs = path.stat(), other.stat()
        return (mine.st_size, mine.st_mtime_ns) == (theirs.st_size, theirs.st_mtime_ns) and _same_bytes(path, other)

    _sync(source, target, unchanged)


def _bind(source: Path, target: Path):
    import ctypes

    libc = ctypes.CDLL(None, use_errno=True)
    if libc.mount(str(source).encode(), str(target).encode(), None, 4096 | 16384, None) != 0:  # MS_BIND | MS_REC
        raise OSError(ctypes.get_errno(), f"bind {source}")


def tmpfs_jail(work: Path, size: int, held=()):
    """Mount a tmpfs of ``size`` bytes over ``work`` in a private user and mount namespace (no root needed).

    Writes past the size fail the way a full disk fails (ENOSPC), for SQLite and plain files alike. Only this
    child sees the mount; the test's folder underneath is untouched. Each of ``held`` (folders relative to
    ``work``) is first mounted aside, so ``hold_back`` can put the real folder back over its copy on the tmpfs.
    """
    import ctypes

    uid, gid = os.getuid(), os.getgid()
    for attempt in range(100):
        try:
            os.unshare(os.CLONE_NEWUSER | os.CLONE_NEWNS)
            break
        except OSError as exc:
            # EINVAL while another process holds this one's memory map for a moment (reading its /proc environ,
            # as a parallel sweep's ``sweep_tagged`` does): the kernel then counts it as shared. Try again.
            if exc.errno != errno.EINVAL or attempt == 99:
                raise
            time.sleep(0.01)
    Path("/proc/self/setgroups").write_text("deny")
    Path("/proc/self/uid_map").write_text(f"{uid} {uid} 1")
    Path("/proc/self/gid_map").write_text(f"{gid} {gid} 1")
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.mount(None, b"/", None, 16384 | (1 << 18), None) != 0:  # MS_REC | MS_PRIVATE
        raise OSError(ctypes.get_errno(), "mount private")
    for index, folder in enumerate(held):
        aside = work.parent / "held" / str(index)
        aside.mkdir(parents=True, exist_ok=True)
        _bind(work / folder, aside)
    if libc.mount(b"tmpfs", str(work).encode(), b"tmpfs", 0, f"size={size},mode=0700".encode()) != 0:
        raise OSError(ctypes.get_errno(), "mount tmpfs")


def hold_back(work: Path, held):
    """Mount the real folders ``tmpfs_jail`` set aside over their copies on the tmpfs, so files a scenario only
    reads keep their identity (see ``restore``). Writes into them are not limited by the tmpfs."""
    for index, folder in enumerate(held):
        _bind(work.parent / "held" / str(index), work / folder)


def tmpfs_resize(work: Path, size: int):
    """Change the size of the tmpfs ``tmpfs_jail`` mounted (same namespace). A size under what the files already
    take is refused by the kernel; the caller measures first."""
    import ctypes

    libc = ctypes.CDLL(None, use_errno=True)
    if libc.mount(b"tmpfs", str(work).encode(), b"tmpfs", 32, f"size={size},mode=0700".encode()) != 0:  # MS_REMOUNT
        raise OSError(ctypes.get_errno(), "remount tmpfs")


def needed_room(finishes):
    """The smallest headroom (to an eighth) with which the operations still finish: ``finishes(extra)`` runs one
    round with ``extra`` bytes to spare. SQLite journals and temporary files take space only for a moment, so what
    the folder grows by understates what a run needs."""
    low, high = 0, 4096
    while not finishes(high):
        low, high = high, high * 2
        if high > ROOMY:
            raise RuntimeError("the operations do not finish even on a roomy volume")
    for _ in range(3):
        middle = (low + high) // 2
        if finishes(middle):
            high = middle
        else:
            low = middle
    return high


def fill_after(work: Path, extra):
    """Let the tmpfs over ``work`` take ``extra`` more bytes than it holds now (None: leave it large). Returns
    the bytes in use when the limit was set. Background writers may add a little between the two steps."""
    for _ in range(20):
        used = used_bytes(work)
        if extra is None:
            return used
        try:
            tmpfs_resize(work, used + max(int(extra), 0) + 4096)
            return used
        except OSError:
            time.sleep(0.01)
    raise RuntimeError("could not set the tmpfs size")


ROOMY = 1 << 31  # a tmpfs only takes memory for what is written to it


def no_reserve():
    """Report a zero free-space reserve to the product's admission checks (``lifecycle.capacity``, and ``disk_space.capacity`` for a backup).

    The product refuses a write while the volume has less than its reserve (256 MiB to 5 GiB) free, so a volume that
    fills a few kilobytes later would only ever meet that check (507 disk_nearly_full, nothing written). With no
    reserve the space runs out after the check passed, as when another program fills the disk meanwhile, and the
    writes themselves fail part-way."""
    from backend import disk_space
    from backend.api.v2 import lifecycle

    real = lifecycle.capacity
    lifecycle.capacity = disk_space.capacity = lambda path: (*real(path)[:2], 0)


def used_bytes(path: Path) -> int:
    stats = os.statvfs(path)
    return (stats.f_blocks - stats.f_bfree) * stats.f_frsize


def main_plain(scenario, workdir, points, seed, mode="kill"):
    """Fault sweep for an operation that is a plain function (a command-line tool), not a listener request.

    ``scenario.prepare(work)`` builds the starting folder and returns a context; ``scenario.run(work, ctx)`` is
    the operation; ``scenario.check(work, ctx, finished)`` returns the problems found afterwards. ``mode`` is
    ``kill`` (SIGKILL at write boundaries and random times), ``full`` (the work folder on a tmpfs that fills after a
    random number of bytes) or ``fsize`` (RLIMIT_FSIZE, so a write past a random file size fails).
    """
    import select
    import tempfile

    for name in getattr(scenario, "imports", ()):
        importlib.import_module(name)
    work, template, post = workdir / "run", workdir / "template", workdir / "post"
    shutil.rmtree(workdir, ignore_errors=True)
    if getattr(scenario, "listener", False):
        warm(workdir)
    work.mkdir(parents=True)
    tag, timeout = uuid.uuid4().hex, getattr(scenario, "timeout", 120)
    lines, status = run_child(lambda write: write({"ctx": scenario.prepare(work)}), tag, 600)
    ctx = next((line["ctx"] for line in lines if "ctx" in line), None)
    if ctx is None:
        print(json.dumps({"fatal": "prepare failed", "lines": lines[-3:], "status": status}))
        return
    shutil.copytree(work, template, symlinks=True)

    guard_timers = mode == "kill" and getattr(scenario, "guard_timers", False)

    def operate(write, kill_at=None, limit=None, stop_at=None):
        full = bool(limit and limit[0] == "full")
        if full:
            tmpfs_jail(work, ROOMY)
        try:
            if full:
                shutil.copytree(template, work, symlinks=True, dirs_exist_ok=True)
                (work / ".tmp").mkdir()
                tempfile.tempdir = str(work / ".tmp")
                os.environ["TMPDIR"] = tempfile.tempdir
                no_reserve()
                used = fill_after(work, limit[1])  # ``limit[1]``: the bytes the operation may still add
            if limit and limit[0] == "fsize":
                import resource
                signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
                resource.setrlimit(resource.RLIMIT_FSIZE, (limit[1], resource.RLIM_INFINITY))
            if not guard_timers:
                write({"ready": time.monotonic(), "used": used if full else None})
            if kill_at is not None:
                arm_boundaries(kill_at)
            accesses = 0
            if guard_timers and kill_at == 0:  # calibration and timed cuts use the same instrumentation
                def progress(event, args):
                    nonlocal accesses
                    # Reads and directory walks also mark progress between writes to a buffered archive.
                    if event in ("open", "os.scandir"):
                        accesses += 1
                        if accesses == stop_at:
                            os.killpg(0, signal.SIGKILL)

                sys.addaudithook(progress)
            if guard_timers:
                # Start the clock after installing the hooks, just as the operation begins.
                write({"ready": time.monotonic()})
            try:
                scenario.run(work, ctx)
                write({"done": time.monotonic(), "boundaries": BOUNDARIES["count"], "accesses": accesses,
                       "used": used_bytes(work) if full else None})
            except BaseException as exc:
                if not limit:
                    raise
                write({"refused": repr(exc)[:300]})
            if limit and limit[0] == "fsize":
                import resource
                resource.setrlimit(resource.RLIMIT_FSIZE, (resource.RLIM_INFINITY, resource.RLIM_INFINITY))
        finally:
            if full:
                # What the full volume holds now is what the next start would find: hand it to the verifier.
                tmpfs_resize(work, ROOMY)
                shutil.copytree(work, post, symlinks=True, ignore=lambda folder, names:
                                [".tmp"] if Path(folder) == work else [])

    def verify(finished, source=None):
        def body(write):
            if source is not None:
                if not source.is_dir():
                    write({"violations": ["harness: the round handed over no folder to check"]})
                    return
                shutil.rmtree(work, ignore_errors=True)
                shutil.copytree(source, work, symlinks=True)
            write({"violations": scenario.check(work, ctx, finished)})
        lines, status = run_child(body, tag, timeout)
        found = next((line["violations"] for line in lines if "violations" in line), None)
        return found if found is not None else [f"verifier did not finish: status {status} {lines[-2:]}"]

    restore(template, work)
    started = time.monotonic()
    lines, status = run_child(lambda write: operate(write, 0), tag, timeout)
    ready = next((line["ready"] for line in lines if "ready" in line), None)
    done = next((line for line in lines if "done" in line), None)
    if ready is None or done is None or any("error" in line for line in lines):
        print(json.dumps({"fatal": "calibration failed", "lines": lines[-4:], "status": status}))
        return
    duration, total = done["done"] - ready, done["boundaries"]
    clean = verify(True)
    rng = random.Random(seed)
    if mode == "kill":
        at_boundaries, timed = boundary_points(total, points, seed, getattr(scenario, "every_boundary", EVERY_BOUNDARY))
        plan = [("boundary", k) for k in at_boundaries]
        for _ in range(timed):
            # Race the asynchronous timer (which can interrupt a write) against the same fraction
            # of file accesses in the child. A late parent then still cuts across the whole backup.
            fraction = rng.random()
            stop = 1 + int(fraction * done["accesses"]) if guard_timers else None
            plan.append(("time", (fraction * (duration * 1.1), stop)))
    elif mode == "full":
        restore(template, work)
        shutil.rmtree(post, ignore_errors=True)
        lines, status = run_child(lambda write: operate(write, limit=("full", None)), tag, timeout)
        base = next((line["used"] for line in lines if "ready" in line), None)
        grown = next((line["used"] for line in lines if "done" in line), None)
        if base is None or grown is None:
            print(json.dumps({"fatal": "full-disk calibration failed", "lines": lines[-4:]}))
            return

        def finishes(extra):
            restore(template, work)
            shutil.rmtree(post, ignore_errors=True)
            found, _ = run_child(lambda write: operate(write, limit=("full", extra)), tag, timeout)
            return any("done" in line for line in found)

        span = needed_room(finishes)
        plan = [("full", rng.randint(0, int(span * 1.25))) for _ in range(points)]
    else:
        limits = getattr(scenario, "file_limits", None) or FILE_LIMITS
        plan = [("fsize", rng.choice(limits)) for _ in range(points)]
    finished_rounds, violations, kinds, outcomes, refusals = 0, [], {}, {}, {}
    for index, (kind, point) in enumerate(plan):
        restore(template, work)
        shutil.rmtree(post, ignore_errors=True)  # a round that hands over nothing must not be checked on old data
        if kind == "boundary":
            lines, status = run_child(lambda write: operate(write, point), tag, timeout)
        elif kind == "time":
            point, stop_at = point
            if guard_timers:
                pid, read = _fork(lambda write: operate(write, 0, stop_at=stop_at), tag)
            else:
                pid, read = _fork(operate, tag)
            buffer = b""
            while b'"ready"' not in buffer:
                chunk = os.read(read, 4096)
                if not chunk:
                    break
                buffer += chunk
            if guard_timers:
                select.select([read], [], [], point)  # wake early on the child's cut (EOF)
            else:
                time.sleep(point)
            status = _reap(pid, tag)
            lines = _read_lines(read, buffer)
        else:
            lines, _ = run_child(lambda write: operate(write, limit=(kind, point)), tag, timeout)
        finished = any("done" in line for line in lines)
        if guard_timers and not finished and (status == -1 or os.waitstatus_to_exitcode(status) != -signal.SIGKILL):
            lines.append({"error": f"expected SIGKILL, got wait status {status}"})
        finished_rounds += finished
        refused = next((line["refused"] for line in lines if "refused" in line), None)
        if refused:
            refusals[refused[:120]] = refusals.get(refused[:120], 0) + 1
        outcome = getattr(scenario, "outcome", lambda work: None)(post if kind == "full" else work)
        outcomes[str(outcome)] = outcomes.get(str(outcome), 0) + 1
        found = verify(finished, post if kind == "full" else None)
        errors = [line for line in lines if "error" in line]
        if errors:
            found = found + [f"crash: {errors[0].get('error')} {errors[0].get('trace', '')[-600:]}"]
        for item in found:
            kinds[item.split(":")[0]] = kinds.get(item.split(":")[0], 0) + 1
        if found:
            violations.append({"round": index, "point": round(point, 4), "found": found[:4]})
        with open(workdir / "progress.log", "a", encoding="utf-8") as stream:
            entry = [index, round(point, 4), finished, found[:2]]
            if guard_timers and kind == "time":
                entry.append(stop_at)
            stream.write(json.dumps(entry, ensure_ascii=False) + "\n")
        if found and os.environ.get("MV_FAULT_STOP_FIRST"):  # a check run only needs to see one
            break
    print(json.dumps({
        "mode": mode, "seed": seed, "points": len(plan), "duration": round(duration, 3), "boundaries": total,
        **({"boundary_points": len(at_boundaries), "time_points": timed} if mode == "kill" else {}),
        **({"accesses": done["accesses"]} if guard_timers else {}),
        **({"span": span, "base": base} if mode == "full" else {}),
        "killed": len(plan) - finished_rounds, "completed": finished_rounds, "calibration": clean,
        "violations": violations[:20], "violation_rounds": len(violations), "kinds": kinds, "outcomes": outcomes,
        "refusals": refusals, "acks": [], "elapsed": round(time.monotonic() - started, 1),
    }, ensure_ascii=False))


def main():
    target, workdir, points, seed = sys.argv[1], Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
    mode = sys.argv[5] if len(sys.argv) > 5 else "kill"
    if mode != "full":  # The full-disk sweep needs its actual tmpfs and its own zero reserve.
        from backend.tests.steady_disk.sitecustomize import install
        install()
    module_name, _, attr = target.partition(":")
    scenario = getattr(importlib.import_module(module_name), attr)
    if getattr(scenario, "plain", False):
        return main_plain(scenario, workdir, points, seed, mode)
    # The stores the team server keeps under its data folder (job ledger, local job journals, reservations, splits,
    # thumbnails) go under this round's data folder, as ``team_server.main`` puts them: each round restores them with
    # the rest of the template, and nothing is written outside the work folder.
    # Some stores create their tables when the product is imported: clear the work folder before that.
    shutil.rmtree(workdir, ignore_errors=True)
    for name, folder in STORES:
        os.environ[name] = str(workdir / "run" / "data" / folder)
    os.environ.pop("VISION_RESOURCE_LEASE_DB", None)
    fast_openapi()
    import tempfile
    import backend.team_server  # noqa: F401  (imports the product once, before any fork)
    import backend.main  # noqa: F401
    from backend.api.v2 import import_files, label_drafts, line_inference, training_preparation  # noqa: F401
    from fastapi.testclient import TestClient  # noqa: F401
    work, template, post = workdir / "run", workdir / "template", workdir / "post"
    warm(workdir)
    (work / "dist" / "assets").mkdir(parents=True, exist_ok=True)
    (work / "dist" / "index.html").write_text("frontend", encoding="utf-8")
    (work / "data").mkdir(exist_ok=True)
    timeout = getattr(scenario, "timeout", 120)
    tag = uuid.uuid4().hex

    def prepare(write):
        app, client = listener(work, scenario)
        app.state.accounts.bootstrap("admin", PASSWORD)
        response = client.post("/api/session/login", headers={"Origin": ORIGIN},
                               json={"username": "admin", "password": PASSWORD})
        assert response.status_code == 200, response.text
        ctx = {"cookies": dict(client.cookies), "csrf": response.json()["csrf_token"]}
        ctx.update(scenario.prepare(client, signed_in(client, ctx), work) or {})
        write({"ctx": ctx})

    lines, status = run_child(prepare, tag, getattr(scenario, "prepare_timeout", 600))
    ctx = next((line["ctx"] for line in lines if "ctx" in line), None)
    if ctx is None:
        print(json.dumps({"fatal": "prepare failed", "lines": lines[-3:], "status": status}))
        return
    shutil.copytree(work, template, symlinks=True)
    kept = identities(work)

    def operate(write, limit=None, kill_at=None, check_here=False):
        """Restart the listener on ``work`` and run the operations. ``limit`` = (kind, bytes) for a full disk;
        ``kill_at`` = the write boundary to cut the power at (0 counts them). ``check_here`` (full disk) ends the
        round with the restart and the scenario's check on the volume itself (see ``check_here``)."""
        full = bool(limit and limit[0] == "full")
        acks = []
        if full:
            held = getattr(scenario, "read_only", lambda ctx, work: [])(ctx, work)
            tmpfs_jail(work, ROOMY, held)
        try:
            if full:
                shutil.copytree(template, work, symlinks=True, dirs_exist_ok=True)
                hold_back(work, held)
                (work / "tmp").mkdir()
                tempfile.tempdir = str(work / "tmp")
                os.environ["TMPDIR"] = tempfile.tempdir
            app, client = listener(work, scenario)
            headers = signed_in(client, ctx)
            if full:
                # The listener has started on a roomy volume; from here the operations may add ``limit[1]`` bytes.
                no_reserve()
                used = fill_after(work, limit[1])
            if limit and limit[0] == "fsize":
                import resource
                signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
                resource.setrlimit(resource.RLIMIT_FSIZE, (limit[1], resource.RLIM_INFINITY))
            write({"ready": time.monotonic(), "used": used if full else None})
            if kill_at is not None:
                arm_boundaries(kill_at)
            try:
                scenario.operate(client, headers, ctx, lambda value: (acks.append(value), write({"ack": value})))
                write({"done": time.monotonic(), "used": used_bytes(work) if full else None,
                       "boundaries": BOUNDARIES["count"]})
            except BaseException as exc:
                if not limit:
                    raise
                write({"refused": repr(exc)[:300]})
            if limit:
                # Space is back: the same process must keep serving reads (no restart).
                if limit[0] == "fsize":
                    resource.setrlimit(resource.RLIMIT_FSIZE, (resource.RLIM_INFINITY, resource.RLIM_INFINITY))
                else:
                    tmpfs_resize(work, ROOMY)
                write({"after": getattr(scenario, "after_full", lambda c, hd, x: None)(client, headers, ctx)})
            if full and check_here:
                # Cut the power on what the round started, then a fresh interpreter in this mount namespace.
                tmpfs_resize(work, ROOMY)
                sweep_tagged(tag)
                (workdir / "handover.json").write_text(json.dumps({"ctx": ctx, "acks": acks}), encoding="utf-8")
                os.set_inheritable(CHILD["pipe"], True)
                os.execv(sys.executable, [sys.executable, "-m", "backend.tests.fault_harness", "--check-here", target,
                                          str(workdir), str(CHILD["pipe"])])
        finally:
            if full:
                tmpfs_resize(work, ROOMY)
                shutil.copytree(work / "data", post, symlinks=True)

    def cut_after_completion(write):
        # The final acknowledgement can follow the last write boundary. A fixed
        # delay based on calibration can expire before it on a busy machine.
        # Kill this round's private process group before any graceful shutdown.
        operate(write)
        os.killpg(0, signal.SIGKILL)

    def verify(acks, source=None):
        def body(write):
            if source is not None:
                if not source.is_dir():
                    write({"violations": ["harness: the round handed over no data folder to check"]})
                    return
                adopt(source, work / "data")
            app, client = listener(work, scenario)
            write({"violations": scenario.check(client, signed_in(client, ctx), ctx, acks, work)})
        lines, status = run_child(body, tag, timeout)
        found = next((line["violations"] for line in lines if "violations" in line), None)
        if found is None:
            return [f"verifier did not finish: status {status} {lines[-2:]}"]
        return found

    def log(entry):
        with open(workdir / "progress.log", "a", encoding="utf-8") as stream:
            stream.write(json.dumps(entry, ensure_ascii=False) + "\n")

    # Calibration: one uninterrupted run measures the operation and must itself pass the check.
    restore(template, work, kept)
    started = time.monotonic()
    lines, status = run_child(lambda write: operate(write, kill_at=0), tag, timeout)
    errors = [line for line in lines if "error" in line]
    ready = next((line["ready"] for line in lines if "ready" in line), None)
    done = next((line for line in lines if "done" in line), None)
    if errors or ready is None or done is None:
        print(json.dumps({"fatal": "calibration failed", "lines": lines[-4:], "status": status}))
        return
    duration, total = done["done"] - ready, done["boundaries"]
    clean = verify([line["ack"] for line in lines if "ack" in line])
    rng = random.Random(seed)
    rounds, finished_rounds, violations, kinds, refusals, afters = [], 0, [], {}, {}, {}
    if mode == "full":
        # Measure how much the data folder takes on a tmpfs and how much the operations add to it.
        restore(template, work, kept)
        shutil.rmtree(post, ignore_errors=True)
        lines, status = run_child(lambda write: operate(write, ("full", None)), tag, timeout)
        base = next((line["used"] for line in lines if "ready" in line), None)
        grown = next((line["used"] for line in lines if "done" in line), None)
        if base is None or grown is None:
            print(json.dumps({"fatal": "full-disk calibration failed", "lines": lines[-4:]}))
            return

        def finishes(extra):
            restore(template, work, kept)
            shutil.rmtree(post, ignore_errors=True)
            found, _ = run_child(lambda write: operate(write, ("full", extra)), tag, timeout)
            return any("done" in line for line in found)

        span = needed_room(finishes)
    plan = [None] * points
    if mode == "kill":
        at_boundaries, timed = boundary_points(total, points, seed, getattr(scenario, "every_boundary", EVERY_BOUNDARY))
        plan = [("boundary", k) for k in at_boundaries] + [("time", None) for _ in range(timed)]
        if getattr(scenario, "cut_after_completion", False):
            plan.append(("complete", None))
    for index, step in enumerate(plan):
        restore(template, work, kept)
        shutil.rmtree(post, ignore_errors=True)  # a round that hands over nothing must not be checked on old data
        limit, delay = None, None
        if step and step[0] == "boundary":
            delay = f"b{step[1]}"
            lines, status = run_child(lambda write: operate(write, kill_at=step[1]), tag, timeout)
        elif step and step[0] == "complete":
            delay = "complete"
            lines, status = run_child(cut_after_completion, tag, timeout)
            if status == -1 or os.waitstatus_to_exitcode(status) != -signal.SIGKILL:
                lines.append({"error": "completion cut did not terminate the listener with SIGKILL"})
        elif mode == "kill":
            delay = rng.uniform(0, duration * getattr(scenario, "overshoot", 1.1))
            pid, read = _fork(operate, tag)
            # Wait for the restarted listener to say it is serving, then cut the power after the delay.
            buffer, ready_seen = b"", False
            stop = time.monotonic() + timeout
            while not ready_seen and time.monotonic() < stop:
                chunk = os.read(read, 4096)
                if not chunk:
                    break
                buffer += chunk
                ready_seen = b'"ready"' in buffer
            if ready_seen:
                time.sleep(delay)
            _reap(pid, tag)
            lines = _read_lines(read, buffer)
        else:
            if mode == "full":
                limit = ("full", rng.randint(0, int(span * 1.25)))  # bytes the operations may still add
            else:
                limit = ("fsize", rng.choice(getattr(scenario, "file_limits", None) or FILE_LIMITS))
            lines, status = run_child(lambda write: operate(write, limit, check_here=mode == "full"), tag, timeout)
        acks = [line["ack"] for line in lines if "ack" in line]
        finished = any("done" in line for line in lines)
        errors = [line for line in lines if "error" in line]
        refused = next((line["refused"] for line in lines if "refused" in line), None)
        after = next((line["after"] for line in lines if "after" in line), None)
        finished_rounds += finished
        if mode == "full":  # checked in the round's own namespace, on the volume itself
            found = next((line["violations"] for line in lines if "violations" in line), None)
            if found is None:
                found = [f"verifier did not finish: status {status} {lines[-2:]}"]
        else:
            found = verify(acks)
        if found and len(violations) < 3:  # keep what the check saw, for diagnosis (the next round restores)
            shutil.copytree(post if mode == "full" else work / "data", workdir / "kept" / f"round-{index}",
                            symlinks=True, dirs_exist_ok=True)
        if errors:
            found = found + [f"crash: {errors[0].get('error')} {errors[0].get('trace', '')[-600:]}"]
        if refused:
            refusals[refused[:120]] = refusals.get(refused[:120], 0) + 1
        if after:
            afters[str(after)[:160]] = afters.get(str(after)[:160], 0) + 1
            if isinstance(after, list) and after:
                found = found + [f"after: {item}" for item in after]
        for item in found:
            kinds[item.split(":")[0]] = kinds.get(item.split(":")[0], 0) + 1
        point = delay if mode == "kill" else limit[1]
        delay = delay if isinstance(delay, (int, float)) else 0
        if found:
            violations.append({"round": index, "point": point, "acks": len(acks), "found": found[:4]})
        rounds.append([point, len(acks), finished])
        log([index, point, len(acks), finished, found[:2], round(time.monotonic() - started, 1)])
        if found and os.environ.get("MV_FAULT_STOP_FIRST"):  # a check run only needs to see one
            break
    print(json.dumps({
        "mode": mode, "seed": seed, "points": len(plan), "duration": round(duration, 3), "boundaries": total,
        **({"boundary_points": len(at_boundaries), "time_points": timed} if mode == "kill" else {}),
        "completion_cut_acks": [n for point, n, finished in rounds if point == "complete" and finished],
        "killed": len(plan) - finished_rounds, "completed": finished_rounds,
        "calibration": clean, "violations": violations[:20], "violation_rounds": len(violations), "kinds": kinds,
        "refusals": refusals, "acks": sorted({r[1] for r in rounds}), "elapsed": round(time.monotonic() - started, 1),
        **({"span": span, "base": base} if mode == "full" else {}),
    }, ensure_ascii=False))


def sweep(tmp_path, target, points=200, seed=20261214, timeout=3600, mode="kill", short=None):
    """Run one scenario's sweep in a fresh interpreter and return its summary (called from tests).

    ``mode`` is ``kill`` (SIGKILL at random times), ``full`` (a tmpfs that fills after a random number of
    bytes) or ``fsize`` (RLIMIT_FSIZE, so a write past a random file size fails). ``short`` = (points, boundaries)
    is the sample the regular suite takes of a sweep whose every round trains a model (hours at full size); with
    ``MV_FAULT_FULL=1`` the sweep runs at the size the acceptance ledger records.
    """
    import subprocess

    repo = Path(__file__).resolve().parents[2]
    if target.startswith("tests."):  # pytest imports the suite as "tests.*" from backend/
        target = "backend." + target
    env = dict(os.environ, PYTHONPATH=str(repo), CUDA_VISIBLE_DEVICES="", PYTHONHASHSEED="0")
    if short and not os.environ.get("MV_FAULT_FULL"):
        points, env["MV_FAULT_EVERY"] = short[0], str(short[1])
    done = subprocess.run([sys.executable, "-m", "backend.tests.fault_harness", target, str(tmp_path / f"sweep-{mode}"),
                           str(points), str(seed), mode], cwd=repo, env=env, capture_output=True, text=True,
                          timeout=timeout)
    lines = [line for line in done.stdout.splitlines() if line.startswith("{")]
    assert lines, f"harness printed no summary: {done.returncode} {done.stderr[-3000:]}"
    summary = json.loads(lines[-1])
    assert "fatal" not in summary, summary
    print(json.dumps(summary, ensure_ascii=False))
    return summary


def replay(ops, initial, upto):
    """The state a sequence of planned operations leaves after the first ``upto`` of them."""
    state = {key: dict(value) for key, value in initial.items()}
    for op in ops[:upto]:
        for pid, change in op["changes"].items():
            if change is None:
                state.pop(pid, None)  # deleted
            else:
                state[pid].update(change)
    return state


def create_project(client, headers, name, task="classification", **extra):
    response = client.post("/api/v2/projects", headers=headers,
                           json={"name": name, "task": task, "teamDefaultRole": "team", **extra})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def wait_job(client, headers, project, job, timeout=300, until=("done", "failed", "stopped")):
    deadline = time.monotonic() + timeout
    while True:
        view = client.get(f"/api/v2/projects/{project}/jobs/{job}", headers=headers).json()
        if view.get("state") in until:
            return view
        # On a full disk the status read itself answers 507: the operation cannot be followed any further.
        assert view.get("code") != "disk_nearly_full" and time.monotonic() < deadline, view
        time.sleep(0.05)


def import_photos(client, headers, project, labelled, offset=0):
    """Upload ``{label: count}`` generated photos through the import route and wait for the job."""
    from backend.tests.test_api_v2 import png

    files, paths, index = [], [], offset
    for label, count in labelled.items():
        for i in range(count):
            name = f"{label}-{index}.png"
            files.append(("files", (name, png(dot=index * 7 + 3), "image/png")))
            paths.append(f"{label}/{name}")
            index += 1
    response = client.post(f"/api/v2/projects/{project}/imports", headers=headers, files=files,
                           data={"relativePaths": paths})
    assert response.status_code == 202, response.text
    view = wait_job(client, headers, project, response.json()["id"])
    assert view["state"] == "done", view
    return view


def photo_rows(client, headers, project):
    response = client.get(f"/api/v2/projects/{project}/photos", headers=headers, params={"limit": 500})
    assert response.status_code == 200, response.text
    return {row["id"]: row for row in response.json()["items"]}


def original_digest(client, headers, project, pid):
    import hashlib

    response = client.get(f"/api/v2/projects/{project}/photos/{pid}/original", headers=headers)
    if response.status_code != 200:
        return f"status {response.status_code}"
    return hashlib.sha256(response.content).hexdigest()


def catalogue_files(work, project):
    """The project's v2 folder and, per photo, its catalogue record and the file the record names (relative)."""
    import sqlite3

    (v2,) = list((work / "data" / "projects").glob(f"*{project}/v2"))
    db = sqlite3.connect(f"file:{v2 / 'catalog.sqlite'}?mode=ro", uri=True)
    try:
        rows = db.execute("SELECT id, body FROM photos").fetchall()
    finally:
        db.close()
    named = {}
    for pid, body in rows:
        photo = json.loads(body)
        folder = f"photos/{photo.get('storageFolder') or photo['label']}" if photo.get("label") else "unlabeled"
        named[pid] = (photo, f"{folder}/{photo['file']}")
    return v2, named


def file_digest(path):
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else "missing"


def stored_files(work, project):
    """Photo files under the project's label folders, relative to its v2 folder (hidden staging excluded)."""
    found = []
    for v2 in (work / "data" / "projects").glob(f"*{project}/v2"):
        for folder in ("photos", "unlabeled"):
            base = v2 / folder
            if base.is_dir():
                found += [str(p.relative_to(v2)) for p in base.rglob("*")
                          if p.is_file() and not any(part.startswith(".") for part in p.relative_to(v2).parts)]
    return sorted(found)


def check_here(target, workdir: Path, pipe: int):
    """The end of a full-disk round, exec'd by the round itself in its mount namespace once the operations ended and
    what they started was stopped: restart the listener on what the volume holds and run the scenario's check.

    The check cannot run on a copy: the product recognises a finished model by a fingerprint of its training photos
    that includes their change times, and a model trained during the round was trained on the volume's files."""
    import traceback

    fast_openapi()
    module_name, _, attr = target.partition(":")
    scenario = getattr(importlib.import_module(module_name), attr)
    work = workdir / "run"
    try:
        handover = json.loads((workdir / "handover.json").read_text(encoding="utf-8"))
        app, client = listener(work, scenario)
        ctx = handover["ctx"]
        _write(pipe, {"violations": scenario.check(client, signed_in(client, ctx), ctx, handover["acks"], work)})
    except BaseException as exc:
        _write(pipe, {"error": repr(exc), "trace": traceback.format_exc()[-2000:]})
    finally:
        shutil.rmtree(workdir / "post", ignore_errors=True)
        shutil.copytree(work / "data", workdir / "post", symlinks=True)  # what the check saw, for diagnosis
        os._exit(0)


if __name__ == "__main__":
    if sys.argv[1] == "--check-here":
        check_here(sys.argv[2], Path(sys.argv[3]), int(sys.argv[4]))
    else:
        main()
