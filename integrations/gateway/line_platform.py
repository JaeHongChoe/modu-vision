"""Operating-system boundaries shared by doctor and the Windows service entry point."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import time
import tomllib
from urllib.parse import urlsplit

WINDOWS = os.name == "nt"
# The size of the two blocks every PLC protocol carries (handshake.py), and the status before any part.
COMMAND_WORDS, STATUS_WORDS = 9, 18
IDLE_FRAME = [0, 0, 3, 0, 1] + [0] * 13
SERVICES = {"gateway": "ModuLine", "collector": "ModuCollector"}
ADMINISTRATORS = "S-1-5-32-544"
SYSTEM = "S-1-5-18"


def service_sid(name):
    # Windows service SIDs are the five little-endian words of the upper-case UTF-16 name hash.
    digest = hashlib.sha1(name.upper().encode("utf-16-le")).digest()
    return "S-1-5-80-" + "-".join(map(str, struct.unpack("<5I", digest)))


GATEWAY, COLLECTOR = (service_sid(name) for name in SERVICES.values())
TRUSTED = {ADMINISTRATORS, SYSTEM, GATEWAY, COLLECTOR}
# Program Files is normally owned by the Windows servicing component.
ANCESTORS = TRUSTED | {service_sid("TrustedInstaller")}
CREATOR_OWNER = "S-1-3-0"


def config_dir():
    if not WINDOWS:
        return Path.home() / ".config" / "modu-line"
    root = Path(os.environ["PROGRAMDATA"])
    if not root.is_absolute():
        raise ValueError("PROGRAMDATA must be an absolute path")
    return root / "modu-line"


def sharing_error(error):
    return getattr(error, "winerror", None) in (5, 32)


PRODUCTION = "production"   # the run of every photo that no commissioning run took
_RUN = re.compile(r"\.run-(production|[0-9a-f]{16})$")


def with_run(name, run):
    """The file name of a photo together with the run it was written in: one rename puts both in place, so neither is
    ever there without the other. ``run`` None: not known, the name then carries none."""
    path = Path(without_run(name))
    return f"{path.stem}.run-{run}{path.suffix}" if run else path.name


def run_of(name):
    """The run a photo waiting in the spool was written in, or None when its name does not say."""
    found = _RUN.search(Path(name).stem)
    return found and found.group(1)


def without_run(name):
    path = Path(name)
    return _RUN.sub("", path.stem) + path.suffix


LOCK_SECONDS = .1   # longest wait of the gateway for the spool lock, and for a spool file another program has open


def replace_file(source, target, until=None):
    """os.replace that waits for a reader. On Windows a file cannot be replaced or moved while another program has it
    open, and the collector reads armed.json in a loop: on a busy PC it can lose the processor with the file open.
    Tried again until ``until`` (monotonic, LOCK_SECONDS from now if not given), then the error is raised. Windows
    reports a refused access with the same code (5), so the error alone does not tell the two apart."""
    until = time.monotonic() + LOCK_SECONDS if until is None else until
    pause = .001
    while True:
        try:
            os.replace(source, target)
            return
        except PermissionError as error:
            left = until - time.monotonic()
            if not sharing_error(error) or left <= 0:
                raise
            time.sleep(min(pause, left))
            pause = min(2 * pause, .01)


SPOOL_LOCK = ".spool.lock"


def _open_lock(path):
    """The open lock file, or None while another program has it open and shares no writing (Windows)."""
    try:
        return os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o600)
    except PermissionError:
        if os.name != "nt" or not _in_use(path):
            raise
        return None


def _in_use(path):
    """Why Windows refused to open this file for writing: True when only another program is in the way. os.open gives
    the same error for that and for a missing right, without the Windows number. Asked directly, Windows says 32 for
    the first and 5 for the second, and it looks at the rights first. No error: that program has just let go."""
    import ctypes as ct

    kernel = ct.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = [ct.c_wchar_p, ct.c_uint32, ct.c_uint32, ct.c_void_p, ct.c_uint32, ct.c_uint32, ct.c_void_p]
    kernel.CreateFileW.restype = ct.c_void_p
    kernel.CloseHandle.argtypes = [ct.c_void_p]
    # Read and write, shared as os.open does it, only a file that exists.
    handle = kernel.CreateFileW(str(path), 0xC0000000, 3, None, 3, 0x80, None)
    if handle == ct.c_void_p(-1).value:
        return ct.get_last_error() == 32
    kernel.CloseHandle(handle)
    return True


@contextmanager
def spool_lock(folder, timeout):
    """Exclusive lock the gateway and the collectors of one spool folder share.

    A collector holds it from checking that a token is still armed until its file for that
    token is in place; the gateway holds it while it withdraws a token and confirms the part.
    Each side therefore sees either all of the other's step or none of it. Yields False when
    the lock was not obtained within `timeout` seconds; the caller then must not rely on it. That is
    also the answer while another program keeps the lock file open and shares no writing.
    The check uses the real platform: tests that pretend to be Windows still lock as Linux.
    """
    fd, held = None, False
    try:
        until = time.monotonic() + timeout
        while True:
            if fd is None:
                fd = _open_lock(Path(folder) / SPOOL_LOCK)
            try:
                if fd is None:
                    raise BlockingIOError
                if os.name == "nt":
                    import msvcrt
                    os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                held = True
                break
            except OSError:
                if time.monotonic() >= until:
                    break
                time.sleep(.001)
        yield held
    finally:
        if held:
            if os.name == "nt":
                import msvcrt
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_UN)
        if fd is not None:
            os.close(fd)


def _powershell(script, timeout=15, **variables):
    """``timeout`` must exceed every wait the script asks for (service control waits up to minutes)."""
    executable = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    # Only the modules Windows ships. PowerShell 7 hands its own module path to what it starts, and
    # Windows PowerShell 5.1 then cannot load Get-Acl.
    modules = str(executable.parent / "Modules")
    prefix = "$ErrorActionPreference='Stop'; [Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); "
    result = subprocess.run([str(executable), "-NoProfile", "-NonInteractive", "-Command", prefix + script],
                            env={**os.environ, **variables, "PSMODULEPATH": modules}, capture_output=True,
                            encoding="utf-8", timeout=timeout, check=True)
    return json.loads(result.stdout)


# Query the entire chain in one process. Do not follow redirections, even when a
# trusted owner created them: an unresolved target would need a second full walk.
_ACL = r"""
$path = $env:MODU_ACL_PATH
$items = @(while ($path) {
    $file = Get-Item -LiteralPath $path -Force
    if ($file.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'reparse point' }
    $acl = Get-Acl -LiteralPath $file.FullName
    $sd = [Security.AccessControl.RawSecurityDescriptor]::new($acl.GetSecurityDescriptorBinaryForm(), 0)
    if ($null -eq $sd.DiscretionaryAcl) { throw 'null DACL' }
    $entries = @(foreach ($ace in $sd.DiscretionaryAcl) {
        # Windows PowerShell 5.1 has no -band for two enums on a byte.
        if ([int]$ace.AceFlags -band [int][Security.AccessControl.AceFlags]::InheritOnly) { continue }
        @($ace.AceType.ToString(), $ace.SecurityIdentifier.Value, $ace.AccessMask) -join ','
    })
    @{owner=$sd.Owner.Value; entries=$entries}
    $path = [IO.Path]::GetDirectoryName($file.FullName)
})
ConvertTo-Json -InputObject $items -Depth 4 -Compress
"""

# DELETE, WRITE_DAC, WRITE_OWNER and FILE_DELETE_CHILD permit replacement.
REPLACE = 0xD0040
WRITE = REPLACE | 0x116
MODIFY = 0x301BF


def _rights(entries):
    rights = {}
    for entry in entries:
        kind, sid, value = entry.split(",")
        if kind != "AccessAllowed":
            raise ValueError("unsupported access control entry")
        mask = int(value) & 0xffffffff
        for generic, specific in ((0x80000000, 0x120089), (0x40000000, 0x120116),
                                  (0x20000000, 0x1200A0), (0x10000000, 0x1F01FF)):
            if mask & generic:
                mask |= specific
        rights[sid] = rights.get(sid, 0) | mask
    return rights


def _private_acl(entries, reader=GATEWAY):
    try:
        rights = _rights(entries)
        return rights.keys() <= {reader, SYSTEM, ADMINISTRATORS} and bool(rights.get(reader, 0) & 1)
    except ValueError:
        return False


def _safe(descriptor, *, ancestor=False, spool=False, reader=None, system_folder=False, installed=False):
    """The rule of Assert-LineItem in windows/install.ps1; test_windows_scripts.py compares the two.

    ``installed`` is the base Python that an all-users installer puts below Program Files. Windows hands
    its servicing account full control there, as it does on Program Files itself. Nothing the line
    installation creates gets that exception."""
    allowed = ANCESTORS if ancestor or system_folder or installed else TRUSTED
    if reader:
        allowed = {reader, ADMINISTRATORS, SYSTEM}
    if descriptor["owner"] not in allowed:
        return False
    entries = descriptor["entries"]
    if reader:
        return _private_acl(entries, reader)
    rights = _rights(entries)
    if not ancestor and not system_folder:
        # Inherit-only entries. CREATOR OWNER is whoever creates the child, and the entries checked
        # below let only allowed accounts create one here.
        inheritors = allowed | {CREATOR_OWNER} if installed else allowed
        children = _rights(descriptor.get("children", []))
        if any(mask & WRITE for sid, mask in children.items() if sid not in inheritors):
            return False
    if any(mask & (REPLACE if ancestor else WRITE) for sid, mask in rights.items() if sid not in allowed):
        return False
    return not spool or all(rights.get(sid, 0) & MODIFY == MODIFY for sid in (GATEWAY, COLLECTOR))


def local_path(value):
    path = Path(value)
    if not path.is_absolute() or ".." in path.parts or path.drive.startswith("\\\\") or ":" in str(path)[len(path.drive):]:
        raise ValueError("로컬 절대 경로를 지정하십시오.")
    return path


def protected(value, *, spool=False, reader=None, system_folder=False, installed=False):
    if not WINDOWS:
        return True
    try:
        path = local_path(value)
        chain = (_powershell(_ACL, MODU_ACL_PATH=str(path)) if reader else _path_chain(path))
        return (len(chain) == len(path.parents) + 1
                and _safe(chain[0], spool=spool, reader=reader, system_folder=system_folder, installed=installed)
                and all(_safe(item, ancestor=True) for item in chain[1:]))
    except (OSError, ValueError, TypeError, AttributeError, KeyError, subprocess.SubprocessError):
        return False


def private_file(path, reader=GATEWAY):
    if not WINDOWS:
        return not (path.stat().st_mode & 0o077)
    return protected(path, reader=reader)


def require(value, label, **options):
    """label: what the path is, for the person who reads the refusal. Every caller names it."""
    if not protected(value, **options):
        raise PermissionError(f"{label} 및 상위 폴더의 존재 여부, 소유자와 접근 권한을 확인하십시오. {_refused(value, **options)}")


def _refused(value, *, reader=None, **options):
    """Which path the rule refuses and why, as far as it can be told: the path itself or a folder above it."""
    try:
        path = local_path(value)
    except ValueError:
        return f"로컬 절대 경로가 아닙니다: {value}"
    places = [path, *path.parents]
    missing = next((place for place in reversed(places) if not os.path.lexists(place)), None)
    if missing:
        return f"없는 경로: {missing}"
    try:
        chain = _powershell(_ACL, MODU_ACL_PATH=str(path)) if reader else _path_chain(path)
        for place, item in zip(places, chain):
            if not (_safe(item, ancestor=True) if place != path else _safe(item, reader=reader, **options)):
                return f"소유자 또는 접근 권한이 맞지 않는 경로: {place}"
    except (OSError, ValueError, TypeError, AttributeError, KeyError, subprocess.SubprocessError):
        pass
    return f"권한을 읽지 못한 경로: {path}"


def require_python():
    """Check the running interpreter and, for a venv, its launcher and base installation."""
    base, prefix, executable = map(local_path, (sys.base_prefix, sys.prefix, sys.executable))
    require(base, "기본 Python 설치 폴더", installed=True)
    # A protected top-level folder can still contain independently writable
    # components retained by an earlier installation.
    for item in ("python.exe", "python313.dll", "Lib", "DLLs"):
        require(base / item, "기본 Python 실행 파일과 라이브러리", installed=True)
    # Without a virtual environment the running interpreter is the base installation itself.
    is_base = executable.parent == base
    require(executable, "Python 실행 파일", installed=is_base)
    require(executable.parent, "Python 실행 폴더", installed=is_base)
    cfg = prefix / "pyvenv.cfg"
    if prefix == base and not os.path.lexists(cfg):
        return
    require(prefix, "Python 가상 환경")
    require(cfg, "pyvenv.cfg")
    lines = cfg.read_text(encoding="utf-8-sig").splitlines()
    homes = [value.strip() for key, sep, value in (line.partition("=") for line in lines)
             if sep and key.strip().lower() == "home"]
    if len(homes) != 1 or not homes[0]:
        raise PermissionError("pyvenv.cfg의 home 경로를 확인하십시오.")
    home = local_path(homes[0])
    require(home, "pyvenv.cfg의 home 폴더", installed=True)
    if not home.is_dir():
        raise PermissionError("pyvenv.cfg의 home 폴더가 없습니다.")
    require(home / "python.exe", "pyvenv.cfg의 기본 실행 파일", installed=True)


def system_path():
    """Read the machine PATH, excluding additions from the user or the invoking shell."""
    import ctypes as ct

    api = ct.WinDLL("userenv", use_last_error=True)
    block = ct.c_void_p()
    # NULL token and no inheritance give an expanded, machine-only environment.
    if not api.CreateEnvironmentBlock(ct.byref(block), None, False):
        raise ct.WinError(ct.get_last_error())
    try:
        cursor = ct.cast(block, ct.POINTER(ct.c_wchar))
        start = 0
        while cursor[start] != "\0":
            end = start
            while cursor[end] != "\0":
                end += 1
            if end - start >= 5 and cursor[start:start + 5].lower() == "path=":
                return cursor[start + 5:end]
            start = end + 1
        raise ValueError("시스템 PATH가 없습니다.")
    finally:
        api.DestroyEnvironmentBlock(block)


def require_system_path():
    try:
        value = system_path()
    except (OSError, ValueError) as error:
        raise PermissionError("Windows 시스템 PATH를 읽을 수 없습니다.") from error
    for entry in value.rstrip(";").split(";"):
        folder = entry.strip()
        if folder.startswith('"') and folder.endswith('"'):
            folder = folder[1:-1]
        if (not folder or "%" in folder or '"' in folder or not protected(folder, system_folder=True)
                or not Path(folder).is_dir()):
            raise PermissionError(f"시스템 PATH 폴더의 소유자와 쓰기 권한을 확인하십시오. {folder}")


class EndpointError(ValueError):
    """Contains only fixed instructions that can safely be written to the service log."""


# A camera server can go on serving an earlier photo under the same number, so no platform takes one.
PHOTO_ADDRESS = ("HTTP·HTTPS 사진 주소(image)는 사용할 수 없습니다. 이전 사진을 구별할 수 없기 때문입니다. 카메라 수집기와 spool을 "
                 "사용하거나, 카메라 프로그램이 사진을 이 PC의 폴더에 저장하게 하고 image에 그 파일의 절대 경로를 지정하십시오.")


def require_photo_file(image):
    if image and urlsplit(str(image)).scheme.lower() in ("http", "https"):
        raise EndpointError(PHOTO_ADDRESS)


def require_endpoints(inference_url, image):
    require_photo_file(image)
    if not inference_url or urlsplit(inference_url).scheme != "https":
        raise EndpointError("Windows에서는 검사 서버 주소(inference_url)에 HTTPS를 사용하십시오.")


def require_collector_site(folder):
    # The collector normally reads only camera.toml. Verify the line endpoints
    # independently so starting it first cannot bypass the site's transport policy.
    site = folder / "site.toml"
    require_config(site)
    raw = tomllib.loads(site.read_text(encoding="utf-8-sig"))
    require_endpoints(raw.get("inference_url"), raw.get("image"))
    if "mqtt" in raw:
        from mqtt_output import validate
        validate(raw["mqtt"])


def require_config(path):
    label = f"설정 파일({Path(path).name})"
    require(path, label)
    require(Path(path).parent, f"{label}의 폴더")


def require_spool(folder):
    require(folder, "스풀 폴더", spool=True)
    folder = Path(folder)
    if not folder.is_dir():
        raise PermissionError("스풀 폴더가 없습니다.")
    for name in ("armed.json", ".armed.json.tmp", SPOOL_LOCK):
        if os.path.lexists(folder / name):
            require(folder / name, "스풀 요청 파일")
    for name in ("inspected", "discarded"):
        child = folder / name
        if os.path.lexists(child):
            require(child, f"스풀 폴더의 {name} 폴더", spool=True)


def require_output(path, label="상태 파일"):
    if path:
        require(local_path(path).parent, f"{label}의 폴더")
        if os.path.lexists(path):
            require(path, label)


def require_mqtt(settings):
    from mqtt_output import validate
    validate(settings)
    if settings.get("ca"):
        require(settings["ca"], "MQTT CA 파일")
    for suffix in ("", "-journal", "-wal", "-shm"):
        require_output(settings["outbox"] + suffix, "MQTT 대기열 파일")


def service_writable(value, sid=GATEWAY):
    """The service account itself may create, change and delete files here (MODIFY on the folder or
    file), whatever account runs this check. Groups are not counted: protected() allows write access
    only to the service SIDs, SYSTEM and Administrators, and the service runs as its virtual account."""
    if not WINDOWS:
        return True
    try:
        chain = _path_chain(local_path(value))
        return bool(chain) and _rights(chain[0]["entries"]).get(sid, 0) & MODIFY == MODIFY
    except (OSError, ValueError, TypeError, AttributeError, KeyError):
        return False


def require_service_outbox(settings):
    """The gateway service, not the administrator running the doctor, must be able to keep the outbox."""
    outbox = local_path(settings["outbox"])
    places = [outbox.parent] + [Path(str(outbox) + suffix) for suffix in ("", "-journal", "-wal", "-shm")
                                if os.path.lexists(str(outbox) + suffix)]
    if outbox.parent.is_dir():  # queues of later recipients (mqtt_output.OTHER_RECIPIENT)
        places += [path for path in outbox.parent.iterdir() if path.name.startswith(outbox.name + ".to-")]
    if not all(service_writable(place) for place in places):
        raise PermissionError("MQTT 대기열 폴더와 파일에 게이트웨이 서비스(NT SERVICE\\ModuLine)의 수정 권한을 주십시오.")


NO_PHOTO_FOLDER = "사진 폴더가 없습니다: "   # and the folder: the same sentence in every check that asks for it


def require_gateway(config):
    require_endpoints(config.inference_url, config.image)
    if config.mqtt is not None:
        require_mqtt(config.mqtt)
    if config.certificate:
        require(config.certificate, "CA 파일")
        if not Path(config.certificate).is_file():
            raise PermissionError("CA 파일이 없습니다.")
    if config.opcua_key:
        require(config.opcua_key, "OPC UA 개인 키", reader=GATEWAY)
        require(config.opcua_certificate, "OPC UA 인증서 파일")
        trust = config.opcua_trust
        if isinstance(trust, str):
            require(trust, "OPC UA 신뢰 폴더")
            trust = Path(trust).glob("*.pem")
        for file in trust:
            require(file, f"OPC UA 신뢰 인증서 파일({Path(file).name})")
    if config.spool:
        require_spool(config.spool)
    else:
        folder = local_path(config.image).parent
        if "{trigger}" in str(folder):
            raise PermissionError("부품 번호는 파일 이름에만 사용하십시오.")
        if not folder.is_dir():
            raise PermissionError(f"{NO_PHOTO_FOLDER}{folder}")
        require(folder, "사진 폴더")
        for child in ("inspected", "discarded"):
            if os.path.lexists(folder / child):
                require(folder / child, f"사진 폴더의 {child} 폴더")
    require_output(config.status_file)


def _require_camera_program(camera):
    program = camera.get("producer" if camera["kind"] == "genicam" else "ffmpeg")
    if not program:
        raise PermissionError("카메라 프로그램의 절대 경로를 지정하십시오.")
    if camera["kind"] != "genicam" and local_path(program).suffix.lower() != ".exe":
        raise PermissionError("FFmpeg 실행 파일(.exe)의 절대 경로를 지정하십시오.")
    label = "GenTL 생산자" if camera["kind"] == "genicam" else "ffmpeg 프로그램"
    require(program, label)
    require(Path(program).parent, f"{label}의 폴더")
    if not Path(program).is_file():
        raise PermissionError("카메라 프로그램 파일이 없습니다.")


def require_camera(raw):
    _require_camera_program(raw["camera"])
    if "code_camera" in raw:
        _require_camera_program(raw["code_camera"])
        if raw.get("status_file"):
            require_output(Path(raw["status_file"]).with_suffix(".code.json"), "코드 카메라 상태 파일")
    require_spool(raw["spool"])
    require_output(raw.get("status_file"))
    if raw.get("mirror_folder"):
        require(raw["mirror_folder"], "사진 사본 폴더(mirror_folder)")


def fast_startup():
    import winreg
    key = r"SYSTEM\CurrentControlSet\Control\Session Manager\Power"
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as handle:
        value, kind = winreg.QueryValueEx(handle, "HiberbootEnabled")
    return kind != winreg.REG_DWORD or value != 0


def require_cold_boot():
    if fast_startup():
        raise PermissionError("Windows 빠른 시작을 끄십시오.")


class PowerSession:
    """Detect wake-up even if the service control callback has yet to run."""
    def __init__(self, event):
        self.event = event
        self.bias = self.sleep_time()

    @staticmethod
    def sleep_time():
        import ctypes as ct

        # kernel32 does not export QueryInterruptTime; kernelbase has both clocks.
        clock = ct.WinDLL("kernelbase")
        before, after, awake = ct.c_ulonglong(), ct.c_ulonglong(), ct.c_ulonglong()
        # Both counters advance on the same tick. Retry if it changed mid-sample.
        for _ in range(8):
            clock.QueryInterruptTime(ct.byref(before))
            if not clock.QueryUnbiasedInterruptTime(ct.byref(awake)):
                break
            clock.QueryInterruptTime(ct.byref(after))
            if before.value == after.value:
                return before.value - awake.value
        raise OSError("절전 시간을 확인할 수 없습니다.")

    def is_set(self):
        try:
            if not self.event.is_set() and self.sleep_time() != self.bias:
                self.event.set()
        except OSError:
            self.event.set()
        return self.event.is_set()


def service_status(include_collector):
    names = list(SERVICES.values()) if include_collector else [SERVICES["gateway"]]
    states = _powershell("""
$result = @{}
foreach ($name in $env:MODU_SERVICES.Split(',')) {
    $service = Get-Service -Name $name -ErrorAction SilentlyContinue
    $result[$name] = if ($service) { $service.Status.ToString() } else { 'Missing' }
}
$result | ConvertTo-Json -Compress
""", MODU_SERVICES=",".join(names))
    ok = all(states[name] == "Running" for name in names)
    return ("pass" if ok else "fail"), ", ".join(f"{name}={states[name]}" for name in names)


def service_runs(service):
    """Does the ``gateway`` or the ``collector`` run, as the system's service manager says? None: it cannot be asked."""
    try:
        if WINDOWS:
            return service_status(service == "collector")[1].rpartition("=")[2] not in ("Stopped", "Missing")
        unit = {"gateway": "modu-line.service", "collector": "modu-collector.service"}[service]
        state = subprocess.run(["systemctl", "--user", "show", unit, "--property=ActiveState", "--value"],
                               capture_output=True, encoding="utf-8", timeout=15, check=True).stdout.strip()
        return state not in ("inactive", "failed") if state else None
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        return None


def _path_chain(path):
    # The doctor needs current (<5 s) heartbeats even when checking a dozen paths.
    # Inspect directories root first, in process, before following any component.
    chain = []
    for item in reversed((path, *path.parents)):
        with _open_checked(item) as (handle, kernel):
            chain.append(_descriptor(handle, kernel))
    return chain[::-1]


@contextmanager
def _open_checked(path, *, reading=False):
    import ctypes as ct

    kernel = ct.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [ct.c_wchar_p, ct.c_uint32, ct.c_uint32, ct.c_void_p, ct.c_uint32, ct.c_uint32, ct.c_void_p]
    create.restype = ct.c_void_p
    # OPEN_REPARSE_POINT, BACKUP_SEMANTICS for directories. Frame handles deny
    # concurrent writes and renames. Metadata handles request READ_CONTROL + attributes.
    raw = create(str(path), 0x80000000 if reading else 0x20080, 1 if reading else 7,
                 None, 3, 0x00200000 if reading else 0x02200000, None)
    if raw == ct.c_void_p(-1).value:
        raise ct.WinError(ct.get_last_error())
    handle = ct.c_void_p(raw)
    try:
        info = (ct.c_uint32 * 2)()  # FILE_ATTRIBUTE_TAG_INFO
        if not kernel.GetFileInformationByHandleEx(handle, 9, ct.byref(info), ct.sizeof(info)):
            raise ct.WinError(ct.get_last_error())
        if info[0] & 0x400:
            raise PermissionError("연결 지점은 사용할 수 없습니다.")
        yield handle, kernel
    finally:
        kernel.CloseHandle(handle)


def read_frame(path):
    if not WINDOWS:
        return path.read_bytes()
    import ctypes as ct

    # Check the same open object we read. A moved file can retain a foreign ACL.
    with _open_checked(path, reading=True) as (handle, kernel):
        if not _safe(_descriptor(handle, kernel)):
            raise PermissionError("사진 파일의 소유자 또는 접근 권한이 올바르지 않습니다.")
        block, count = ct.create_string_buffer(65536), ct.c_uint32()
        data = bytearray()
        while kernel.ReadFile(handle, block, len(block), ct.byref(count), None):
            if count.value == 0:
                return bytes(data)
            data.extend(block[:count.value])
        raise ct.WinError(ct.get_last_error())


def _descriptor(handle, kernel):
    """Read owner + raw DACL without launching PowerShell in the capture cycle."""
    import ctypes as ct

    api = ct.WinDLL("advapi32", use_last_error=True)

    def sid_string(ptr):
        value = ct.c_wchar_p()
        if not api.ConvertSidToStringSidW(ptr, ct.byref(value)):
            raise ct.WinError(ct.get_last_error())
        try:
            return value.value
        finally:
            kernel.LocalFree(value)

    owner, acl, sd = ct.c_void_p(), ct.c_void_p(), ct.c_void_p()
    rc = api.GetSecurityInfo(handle, 1, 5, ct.byref(owner), None, ct.byref(acl), None, ct.byref(sd))
    if rc:
        raise ct.WinError(rc)
    try:
        if not owner or not acl or not api.IsValidAcl(acl):
            raise PermissionError("사진 파일의 접근 권한을 확인할 수 없습니다.")
        entries, children = [], []
        count = ct.c_ushort.from_address(acl.value + 4).value  # ACL.AceCount
        for index in range(count):
            ace = ct.c_void_p()
            if not api.GetAce(acl, index, ct.byref(ace)):
                raise ct.WinError(ct.get_last_error())
            kind, flags, size, mask = struct.unpack("<BBHI", ct.string_at(ace, 8))
            if kind != 0 or size < 16:  # only ACCESS_ALLOWED_ACE has the layout below
                raise PermissionError("지원하지 않는 사진 파일 접근 권한입니다.")
            sid = sid_string(ct.c_void_p(ace.value + 8))
            target = children if flags & 8 else entries  # INHERIT_ONLY_ACE
            target.append(f"AccessAllowed,{sid},{mask}")
        return {"owner": sid_string(owner), "entries": entries, "children": children}
    finally:
        kernel.LocalFree(sd)
