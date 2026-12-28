"""Evidence for an engine exit. SIGKILL by itself says nothing about memory."""
from pathlib import Path
import re
import time


KILLED = (-9, 137)
LOG = "자세한 내용은 학습 작업 폴더의 local_worker.log에 있습니다."
ENGINE_OOM = re.compile(
    r"out of memory|\bOutOfMemoryError\b|\bMemoryError\b|(?:cannot|can't) allocate memory|not enough memory|"
    r"\b(?:CUBLAS|CUDNN)_STATUS_ALLOC_FAILED\b|메모리가 부족했습니다", re.I)
EXIT_CODE = re.compile(r"종료 코드 (-9|137)\b")


def _counter(path, key):
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            name, _, value = line.partition(" ")
            if name == key:
                return int(value.split()[0])
    except (OSError, ValueError, IndexError):
        pass
    return None


def oom_kills():
    """Read only our own cgroup v2, including a container with its own namespace root."""
    try:
        for line in Path("/proc/self/cgroup").read_text(encoding="utf-8").splitlines():
            if line.startswith("0::/"):
                group = Path(line[4:])
                if ".." not in group.parts and not group.is_absolute():
                    return _counter(Path("/sys/fs/cgroup") / group / "memory.events", "oom_kill")
    except (OSError, ValueError):
        pass
    return None


def killed_message(code, evidence=None):
    reason = f"메모리가 부족했을 수 있습니다. {evidence}" if evidence else "원인을 알 수 없습니다."
    return f"학습 엔진이 서버에서 강제 종료되었습니다 (종료 코드 {code}). {reason} {LOG}"


def explain_exit(text):
    """Do not carry the old unconditional memory guess into history or a candidate's failure."""
    match = EXIT_CODE.search(text)
    if not match or ENGINE_OOM.search(text) or "메모리가 부족했을 수 있습니다." in text:
        return text
    return killed_message(int(match[1]))


def missing_package(line):
    match = re.match(r"ModuleNotFoundError: No module named ['\"]([\w.]+)['\"]", line)
    if match:
        return f"학습 환경에서 필요한 모듈을 찾을 수 없습니다. 누락된 모듈: {match[1]}"


def missing_from_log(log):
    """Only the final exception, never the arguments or paths in the traceback."""
    log.seek(max(0, log.seek(0, 2) - 8192))
    lines = log.read().decode("utf-8", errors="replace").rstrip().splitlines()
    return missing_package(lines[-1]) if lines else None


class MemoryEvidence:
    def __init__(self):
        self.before = oom_kills()
        self.engine_oom = False
        self.missing_module = None
        self.low_at = None
        self.next_sample = 0
        self.sample()

    def read(self, line):
        if line.startswith("ModuleNotFoundError:"):
            self.missing_module = missing_package(line)
        if ENGINE_OOM.search(line):
            self.engine_oom = True

    def sample(self):
        now = time.monotonic()
        if now >= self.next_sample:
            self.next_sample = now + 1
            available = _counter(Path("/proc/meminfo"), "MemAvailable:")
            if available is not None and available < 1024**2:  # kB in procfs
                self.low_at = now

    def failure(self, code):
        if self.engine_oom:
            return f"학습 엔진이 메모리를 할당하지 못했습니다. 메모리가 부족했습니다 (종료 코드 {code}). {LOG}"
        if code == 1 and self.missing_module:
            return self.missing_module
        if code not in KILLED:
            return None
        after = oom_kills()
        reason = None
        if self.before is not None and after is not None and after > self.before:
            reason = "학습 중 서비스의 메모리 부족 종료 횟수(oom_kill)가 늘었습니다."
        elif self.low_at is not None and time.monotonic() - self.low_at <= 5:
            reason = "종료 전 5초 이내에 서버의 가용 메모리가 1 GiB 미만이었습니다."
        return killed_message(code, reason)
