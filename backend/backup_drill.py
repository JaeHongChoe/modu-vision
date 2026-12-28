"""Restore the newest backup into a scratch folder, compare it with what the backup claims, and clean up.

The restore itself is ``backend.team_restore.restore``, the code ``deploy/restore`` runs. It runs in a child process
that knows nothing of the live installation but the archive it reads: the environment names only the scratch folder,
which lies in ``<data>/tmp`` (never part of a backup) and is private to the attempt. The server keeps serving. It
watches the free space and ends the child before the space the server needs is used up.

What the drill does not show: the secrets left out of every backup, folders outside the data folder, and whether the
restored server starts. The screen says so.
"""
import ctypes
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import signal
import stat
import subprocess
import sys
import tarfile
import threading
import time
import uuid

from backend import team_restore
from backend.engine.process_isolation import session_isolation

RECORD = "last-drill.json"
FOLDER = "backup-drill"
COUNTS = ("projects", "photos", "models", "decisions")
REPOSITORY = Path(__file__).resolve().parent.parent


class DrillRefused(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def scratch_folder(root):
    return root / "tmp" / FOLDER


def newest_archive(root):
    """(path, record or None, is it the last success). Only the installation's own backup folder is searched."""
    folder = root / "backups"
    if folder.is_symlink() or (folder / "scheduled").is_symlink():
        raise DrillRefused("backup_folder", "백업 폴더가 바로 가기입니다. 원래 폴더를 확인하십시오.")
    succeeded = [row for row in team_restore.backup_history(root) if row.get("result") == "succeeded"]
    for index, row in enumerate(succeeded):
        name = row.get("archive")
        if not isinstance(name, str) or Path(name).name != name:
            continue
        # deploy/upgrade publishes its backup under another name once it is verified.
        places = [folder / "scheduled" / name, folder / name]
        if row.get("kind") == "upgrade":
            places += sorted(folder.glob("*.tar.gz"))
        for path in places:
            if path.is_file() and not path.is_symlink() and path.stat().st_size == row.get("sizeBytes"):
                return path, row, index == 0
    found = [path for path in (*folder.glob("scheduled/*.tar.gz"), *folder.glob("*.tar.gz"))
             if path.is_file() and not path.is_symlink()]
    if not found:
        raise DrillRefused("no_backup", "서버의 백업 폴더에 복원해 볼 백업 파일이 없습니다. 먼저 백업하십시오.")
    return max(found, key=lambda path: path.stat().st_mtime), None, False


def read_record(root):
    try:
        row = team_restore.read_backup_metadata(root, RECORD)
    except (OSError, ValueError, RecursionError):
        return None
    return row if isinstance(row, dict) else None


def _write_record(root, row):
    team_restore.write_json(team_restore._backup_folder(root) / RECORD, row, durable=True)


def _now():
    return datetime.now(timezone.utc).isoformat()


def remove_tree(folder):
    """A restored folder may be read-only. Links are removed, never followed."""
    if folder.is_symlink():
        folder.unlink()
        return

    def writable(function, path, error):
        if isinstance(error, FileNotFoundError):
            return
        os.chmod(os.path.dirname(path), 0o700)
        if stat.S_ISDIR(os.lstat(path).st_mode):
            os.chmod(path, 0o700)
        function(path)

    if folder.exists():
        shutil.rmtree(folder, onexc=writable)


class Drill:
    """One per server. The installation lock already allows only one server on a data folder."""

    def __init__(self, root, capacity, stop=None):
        self.root, self.capacity = Path(root), capacity
        self.stop = stop or threading.Event()  # the server shuts down
        self.cancelled = threading.Event()
        self.lock = threading.Lock()
        self.thread = None
        self.current = None

    def running(self):
        return self.thread is not None and self.thread.is_alive()

    def record(self):
        return dict(self.current) if self.current else read_record(self.root)

    def recover(self):
        """At server start nothing of an earlier drill can still run: note the cut attempt, remove what it left."""
        row = read_record(self.root)
        if row and row.get("state") == "running":
            _write_record(self.root, dict(row, state="interrupted", finishedAt=_now()))
        folder = scratch_folder(self.root)
        if folder.parent.is_symlink():
            return None
        leftovers = sorted(folder.parent.glob(f"{FOLDER}-removed-*"))
        if folder.exists() or folder.is_symlink():
            # Another name first: a drill started meanwhile gets a folder of its own.
            retired = folder.with_name(f"{FOLDER}-removed-{uuid.uuid4().hex}")
            folder.rename(retired)
            leftovers.append(retired)
        if not leftovers:
            return None
        thread = threading.Thread(target=self._clean, args=(leftovers,), name="BackupDrillCleanup", daemon=True)
        thread.start()
        return thread

    @staticmethod
    def _clean(folders):
        for folder in folders:
            try:
                remove_tree(folder)
            except OSError:
                pass  # the next start tries again

    def start(self, by):
        with self.lock:
            if self.running():
                raise DrillRefused("drill_running", "복원 점검이 이미 진행 중입니다.")
            archive, claimed, latest = newest_archive(self.root)
            size = archive.stat().st_size
            content = (claimed or {}).get("contentBytes")
            content = content if type(content) is int and content > 0 else None
            _, free, minimum = self.capacity(self.root)
            # Restoring rewrites the stores it moves; one tenth covers the largest ones being copied.
            needed = (content or size) + (content or size) // 10
            if free - needed < minimum:
                raise DrillRefused("disk_nearly_full", "복원 점검에 필요한 여유 공간이 부족합니다. 필요한 공간 약 "
                                   f"{team_restore.human_size(needed)}, 여유 공간 {team_restore.human_size(free)}이며 "
                                   f"서버가 {team_restore.human_size(minimum)}를 항상 남겨 둡니다.")
            identifier = uuid.uuid4().hex
            row = dict(id=identifier, state="running", startedAt=_now(), by=by, archive=archive.name,
                       archiveBytes=size, latest=latest, backupAt=(claimed or {}).get("finishedAt"))
            _write_record(self.root, row)
            self.cancelled.clear()
            self.current = row
            self.thread = threading.Thread(target=self._run, args=(row, archive, claimed, content, minimum),
                                           name="BackupDrill", daemon=True)
            self.thread.start()
            return dict(row), self.thread

    def cancel(self):
        if not self.running():
            raise DrillRefused("not_running", "진행 중인 복원 점검이 없습니다.")
        self.cancelled.set()

    def _run(self, row, archive, claimed, content, minimum):
        clock = time.monotonic()
        scratch = scratch_folder(self.root) / row["id"]
        try:
            result = self._attempt(scratch, archive, claimed, content, minimum)
        except (OSError, ValueError) as exc:
            result = dict(state="failed", error=str(exc)[:500])
        # The service stops at once. The next start removes the folder, however large it is.
        if not self.stop.is_set():
            try:
                remove_tree(scratch)
                scratch.parent.rmdir()
            except OSError as exc:
                result["leftover"] = str(exc)[:300]
        done = dict(row, **result, finishedAt=_now(), durationSeconds=round(time.monotonic() - clock, 1))
        try:
            _write_record(self.root, done)
        except OSError:
            pass  # this server still tells the result; the next one marks the attempt as interrupted
        self.current = done  # only now: a result is told once its record stands

    def _attempt(self, scratch, archive, claimed, content, minimum):
        if (self.root / "tmp").is_symlink() or scratch.parent.is_symlink():
            raise ValueError("임시 폴더가 바로 가기입니다. 원래 폴더를 확인하십시오.")
        for folder in (scratch, scratch / "home", scratch / "tmp"):
            folder.mkdir(mode=0o700, parents=True)
        command = [sys.executable, "-m", "backend.backup_drill", str(archive), str(scratch), str(content or 0), str(minimum),
                   str((claimed or {}).get("archiveSha256") or "")]
        for tool, options in (("ionice", ["-c", "3"]), ("nice", ["-n", "19"])):
            if found := shutil.which(tool):
                command = [found, *options, *command]
        with (scratch / "output.log").open("wb") as log:
            child = subprocess.Popen(command, cwd=REPOSITORY, env=environment(scratch), stdin=subprocess.DEVNULL,
                                     stdout=log, stderr=log, **session_isolation())
            ended = None
            while child.poll() is None:
                if self.stop.wait(0.1):
                    ended = dict(state="interrupted")
                elif self.cancelled.is_set():
                    ended = dict(state="cancelled")
                elif self.capacity(self.root)[1] < minimum:
                    ended = dict(state="failed", error="디스크 여유 공간이 서버에 필요한 최소량보다 줄어 복원 점검을 중단했습니다.")
                if ended:
                    child.kill()
                    child.wait()
                    return ended
        try:
            result = json.loads((scratch / "result.json").read_bytes())
        except (OSError, ValueError):
            tail = (scratch / "output.log").read_text(encoding="utf-8", errors="replace").strip().splitlines()
            return dict(state="failed", error=(tail[-1] if tail else f"종료 코드 {child.returncode}")[:500])
        return compare(result, claimed)


def compare(result, claimed):
    """The restore already compared the files with the list inside the archive. Compare the record on the screen too."""
    if result["state"] == "failed":
        return result
    if claimed is not None:
        wrong = [name for name in COUNTS if type(claimed.get(name)) is int and claimed[name] != result[name]]
        if wrong:
            labels = dict(projects="프로젝트", photos="사진", models="모델", decisions="판정")
            pairs = ", ".join(f"{labels[name]} 기록 {claimed[name]:,}, 복원 {result[name]:,}" for name in wrong)
            return dict(result, state="failed", error=f"백업 기록과 복원한 수량이 다릅니다. {pairs}")
    return dict(result, recordCompared=claimed is not None)


def environment(scratch):
    """Nothing of the server's own environment: it names the live folders, and secrets the drill has no use for."""
    data = scratch / "data"
    return {
        "PATH": os.environ.get("PATH", os.defpath), "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUTF8": "1", "HOME": str(scratch / "home"), "TMPDIR": str(scratch / "tmp"),
        "XDG_CACHE_HOME": str(scratch / "home" / "cache"), "XDG_CONFIG_HOME": str(scratch / "home" / "config"),
        "VISION_AI_STUDIO_USER_DATA_DIR": str(data / "state"), "MODU_FLOW_TEMPLATE_DIR": str(data / "flows"),
        "MODU_SPLIT_MANIFEST_DIR": str(data / "splits"), "MODU_THUMBNAIL_CACHE_DIR": str(data / "thumbs"),
        "CUDA_VISIBLE_DEVICES": "",
    }


def child(archive, scratch, content, minimum, sha256):
    # Ends with the server, also when the server is killed.
    ctypes.CDLL(None).prctl(1, signal.SIGKILL)
    os.umask(0o077)
    root = scratch / "data"
    try:
        if not content:
            # A backup made before its content was recorded: read it through once.
            with tarfile.open(archive) as tar:
                content = sum(member.size for member in tar if member.isfile())
        free = shutil.disk_usage(scratch).free
        if free - content - content // 10 < minimum:
            raise ValueError(f"복원 점검에 필요한 여유 공간이 부족합니다. 백업을 풀면 약 {team_restore.human_size(content)}입니다.")
        team_restore.restore(root, archive, sha256 or None)
        receipt = json.loads((root / "backups" / team_restore.RESTORE_STATUS).read_bytes())
        verified = receipt["verified"] and receipt.get("photosVerified") is not False and receipt["storesVerified"]
        decided = receipt.get("decisionFilesVerified") or not receipt["decisions"]
        result = dict(state="succeeded" if verified and decided else "unverified",
                      **{name: receipt[name] for name in COUNTS},
                      **{name: receipt.get(name) for name in ("modelFiles", "photosVerified", "decisionFilesVerified",
                                                             "storesVerified", "snapshotAt")}, contentBytes=content)
    except Exception as exc:
        result = dict(state="failed", error=re.sub(re.escape(str(scratch)), "", str(exc))[:500] or type(exc).__name__)
    team_restore.write_json(scratch / "result.json", result)


if __name__ == "__main__":
    child(Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), sys.argv[5])
