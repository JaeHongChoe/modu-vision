"""What the install scripts must never do to a factory's server (review of 2026-12-22, F-01, F-06, F-10, F-11, F-13, F-15).

Runs the real deploy scripts in a copy of the checkout. The package tools, systemctl and the account number are
stand-ins: nothing is downloaded and no service is touched.
"""
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DEPLOY = ROOT / "deploy"
linux = pytest.mark.skipif(sys.platform != "linux", reason="Linux installer")

# --- Every script under deploy/ ---------------------------------------------------------------------------------

EXCLUDED = ("ultralytics", "ultralytics-thop")
FILTER = "ultralytics|ultralytics-thop"


def scripts():
    for path in sorted(DEPLOY.rglob("*")):
        if path.is_file() and path.read_bytes()[:2] == b"#!" and b"bash" in path.read_bytes().split(b"\n", 1)[0]:
            yield path


def commands(text):
    """Logical lines (continuations joined, process substitutions kept whole) with the comment above each."""
    lines, comment, pending = [], [], ""
    for raw in text.splitlines():
        if not pending and raw.strip().startswith("#"):
            comment.append(raw.strip().lstrip("# "))
            continue
        pending += raw.rstrip("\\") + " " if raw.endswith("\\") else raw + "\n"
        if raw.endswith("\\") or pending.count("<(") and pending.count("(") > pending.count(")"):
            continue
        lines.append((pending.strip(), " ".join(comment)))
        pending, comment = "", []
    return lines


FETCH = re.compile(r"(?:\buv\b\"?|\$uv\"?|\bpip\b|\$\{pip\[@\]\}\"?) +(?:pip +)?(install|download|wheel)\b")


def test_no_install_command_skips_the_hash_check_without_a_written_reason():
    found, missing = 0, []
    for path in scripts():
        for command, comment in commands(path.read_text(encoding="utf-8")):
            if not FETCH.search(command):
                continue
            found += 1
            if "--require-hashes" not in command and "No hash check:" not in comment:
                missing.append(f"{path.relative_to(ROOT)}: {command[:120]}")
            assert "git+" not in command, f"{path.name} installs from a source address: {command[:200]}"
    assert found >= 15
    assert not missing, "\n".join(missing)


def test_no_environment_can_receive_the_two_excluded_distributions():
    holders = {path.relative_to(ROOT).as_posix() for folder in ("deploy", "build/ci", "backend/engine")
               for path in (ROOT / folder).rglob("*") if path.suffix in {".txt", ".lock"} and path.is_file()
               and re.search(r"(?m)^ultralytics", path.read_text(encoding="utf-8", errors="replace"))}
    assert "build/ci/requirements-ubuntu-py313-cpu.lock" in holders
    for path in scripts():
        for command, _ in commands(path.read_text(encoding="utf-8")):
            if FETCH.search(command) and any(holder in command for holder in holders):
                assert FILTER in command, f"{path.name} installs an unfiltered lock: {command[:200]}"
            for name in EXCLUDED:
                assert not re.search(rf"\binstall\b[^\n]*\b{name}\b", command.split("awk")[0]), command


def test_the_enhancement_packages_are_pinned_wheels():
    lock = (DEPLOY / "enhancement.txt").read_text(encoding="utf-8")
    pins = dict(re.findall(r"(?m)^([a-z-]+)==([\d.]+) --hash=sha256:[0-9a-f]{64}$", lock))
    assert set(pins) == {"kornia", "kornia-rs", "onnx", "safetensors"}
    assert len([line for line in lock.splitlines() if line and not line.startswith("#")]) == 4


def test_the_notice_names_every_host_the_installer_contacts():
    install = (DEPLOY / "install").read_text(encoding="utf-8")
    notice = install[install.index("notice() {"):install.index("\n}\n")]
    hosts = {"pypi.org", "files.pythonhosted.org", "registry.npmjs.org"}
    hosts |= set(re.findall(r"https://([^/\s]+)", (DEPLOY / "optional-weights.tsv").read_text(encoding="utf-8")))
    for name in ("install", "install-optional"):
        text = (DEPLOY / name).read_text(encoding="utf-8")
        hosts |= {host for command, _ in commands(text) if FETCH.search(command) or "curl" in command
                  for host in re.findall(r"https://([^/\"$\s]+)", command)}
    # A pinned file can name its own address: the installer goes there, not to the index.
    for lock in [ROOT / "build/ci/requirements-ubuntu-py313-cpu.lock", ROOT / "backend/engine/anomalib-linux-cu130.lock",
                 *DEPLOY.glob("*.lock"), *DEPLOY.glob("*.txt")]:
        hosts |= set(re.findall(r"(?m)^[^#\n]*https://([^/\s]+)", lock.read_text(encoding="utf-8")))
    hosts |= set(re.findall(r'"resolved": "https://([^/]+)', (ROOT / "web/package-lock.json").read_text(encoding="utf-8")))
    assert {"huggingface.co", "download.pytorch.org", "download-r2.pytorch.org"} <= hosts
    assert not [host for host in sorted(hosts) if host not in notice]


# --- Root ---------------------------------------------------------------------------------------------------------

GUARDED = ("install", "install-optional", "install-runtime", "backup", "restore", "uninstall")
# Being reworked on other branches; they receive the same line when those are merged.
WAITING = ("upgrade", "rollback", "backup-scheduled", "install-service")


@pytest.mark.parametrize("name", GUARDED)
def test_a_script_refuses_the_root_account_before_doing_anything(tmp_path, name):
    checkout = tmp_path / "checkout"
    (checkout / "deploy").mkdir(parents=True)
    shutil.copy2(DEPLOY / name, checkout / "deploy" / name)
    tools = tmp_path / "bin"
    tools.mkdir()
    (tools / "id").write_text("#!/bin/sh\necho 0\n")
    (tools / "id").chmod(0o755)
    before = sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*"))
    reply = subprocess.run(["bash", str(checkout / "deploy" / name), str(tmp_path / "archive.tar.gz")],
                           capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=30,
                           env={"PATH": f"{tools}:{os.defpath}", "HOME": str(tmp_path / "home"),
                                "MV_DATA": str(tmp_path / "data")})
    assert reply.returncode == 1, reply.stderr
    assert reply.stderr == "root 계정으로는 실행할 수 없습니다. 검사 서버를 운영하는 일반 계정으로 다시 실행하십시오.\n"
    assert not reply.stdout and sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*")) == before


def test_the_scripts_still_waiting_for_the_root_line_are_named():
    line = "root 계정으로는 실행할 수 없습니다"
    for name in WAITING:
        path = DEPLOY / name
        if path.exists() and line in path.read_text(encoding="utf-8"):
            pytest.fail(f"{name} has the line now: move it from WAITING to GUARDED")


# --- A checkout with stand-in tools --------------------------------------------------------------------------------

UV = """#!/bin/bash
echo "uv $*" >> "$UV_LOG"
case " $* " in
    *" venv "*) for last; do :; done; mkdir -p "$last/bin"; printf '#!/bin/sh\\nexit 0\\n' > "$last/bin/python"
        chmod +x "$last/bin/python"; exit 0;;
    *" pip show "*) for last; do :; done; [ -e "$UV_ENV/$last" ];  exit;;
    *" pip uninstall "*) for word; do case $word in onnxruntime*|nvidia-cudnn-*) rm -f "$UV_ENV/$word";; esac; done; exit 0;;
    *" pip install "*)
        [ -z "$UV_WAIT" ] || { touch "$UV_WAIT.reached"; while [ -e "$UV_WAIT" ]; do sleep .05; done; }
        for word; do [ "$previous" != -r ] || requirements=$word; previous=$word; done
        name=$(grep -o -m1 '^onnxruntime[a-z-]*' "$requirements" 2>/dev/null)
        [ -n "$name" ] || exit 0
        [ -z "$UV_OFFLINE_NOW" ] || { echo "network is unreachable" >&2; exit 1; }
        case " $* " in *" --target "*) exit 0;; esac
        touch "$UV_ENV/$name";;
esac
exit 0
"""
NPM = """#!/bin/bash
echo "npm $*" >> "$UV_LOG"
[ "$1" = run ] || exit 0
out=dist
while [ $# -gt 0 ]; do [ "$1" != --outDir ] || out=$2; shift; done
rm -rf "$out"; mkdir -p "$out"; echo half > "$out/asset.js"
[ -z "$NPM_FAIL" ] || exit 1
echo new > "$out/index.html"
"""
STUB = "#!/bin/sh\nexit 0\n"


def executable(path, text):
    path.write_text(text)
    path.chmod(0o755)


@pytest.fixture
def site(tmp_path):
    root = tmp_path / "vision[1]"
    shutil.copytree(DEPLOY, root / "deploy")
    for name in ("check-installation", "install-optional", "check-other-installation"):
        executable(root / "deploy" / name, STUB)
    (root / "build/ci").mkdir(parents=True)
    (root / "build/ci/requirements-ubuntu-py313-cpu.lock").write_text("onnxruntime==1.26.0 \\\n    --hash=sha256:00\n")
    (root / "web").mkdir()
    tools = tmp_path / "bin"
    tools.mkdir()
    for name, text in (("uv", UV), ("npm", NPM), ("systemctl", "#!/bin/sh\nexit 1\n"), ("nvidia-smi", "#!/bin/sh\nexit 1\n")):
        executable(tools / name, text)
    for name in ("home", "installed"):
        (tmp_path / name).mkdir()
    env = {"PATH": f"{tools}:/usr/bin:/bin", "HOME": str(tmp_path / "home"), "LANG": "C.UTF-8",
           "MV_DATA": str(tmp_path / "data"), "XDG_CONFIG_HOME": str(tmp_path / "config"),
           "UV_LOG": str(tmp_path / "uv.log"), "UV_ENV": str(tmp_path / "installed")}
    return root, env, tmp_path


def run(site, name, *args, **extra):
    root, env, _ = site
    return subprocess.run(["bash", str(root / "deploy" / name), *args], cwd=root, capture_output=True, text=True,
                          env={**env, **extra}, timeout=60, stdin=subprocess.DEVNULL)


# --- F-13: whose service is it ---------------------------------------------------------------------------------------

def register(site, directory):
    units = Path(site[1]["XDG_CONFIG_HOME"]) / "systemd/user"
    units.mkdir(parents=True, exist_ok=True)
    for name in ("modu-team.service", "modu-team-backup.service"):
        (units / name).write_text(f"[Service]\nWorkingDirectory={directory}\nExecStart={directory}/deploy/run\n")
    (units / "modu-team-backup.timer").write_text("[Timer]\n")
    return units


@linux
def test_uninstall_finds_its_own_service_when_the_path_has_brackets(site):
    units = register(site, site[0])
    reply = run(site, "uninstall")
    assert reply.returncode == 0, reply.stderr
    assert not list(units.iterdir()), reply.stdout


@linux
def test_uninstall_leaves_the_service_of_a_checkout_whose_path_contains_its_own(site):
    # /srv/vision is a suffix of /backup/srv/vision, and "vision.1" as a pattern also matches "visionX1".
    root, env, tmp = site
    plain = tmp / "vision.1"
    root.rename(plain)
    for other in (f"/backup{plain}", str(tmp / "visionX1")):
        units = register((plain, env, tmp), other)
        reply = run((plain, env, tmp), "uninstall")
        assert reply.returncode == 0, reply.stderr
        assert len(list(units.iterdir())) == 3, reply.stdout
        assert reply.stdout.count("다른 체크아웃의 서비스입니다") == 3


# --- F-15: one installer at a time -------------------------------------------------------------------------------------

@linux
def test_a_second_install_run_says_who_is_installing_and_ends(site):
    root, env, tmp = site
    from backend.tests.prepared_installation import prepare
    prepare(tmp / "data")
    gate = tmp / "gate"
    gate.touch()
    first = subprocess.Popen(["bash", str(root / "deploy/install")], cwd=root, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env={**env, "UV_WAIT": str(gate)})
    try:
        deadline = time.monotonic() + 30
        while not (tmp / "gate.reached").exists():
            assert time.monotonic() < deadline and first.poll() is None
            time.sleep(.05)
        for name in ("install", "install-runtime", "uninstall"):
            calls = (tmp / "uv.log").read_text()
            second = run(site, name, *(["cpu"] if name == "install-runtime" else []))
            assert second.returncode == 1, name
            assert "deploy/install" in second.stderr and str(first.pid) in second.stderr
            assert "설치 작업이 진행 중입니다" in second.stderr
            assert (tmp / "uv.log").read_text() == calls and (root / ".team-backend").is_dir()
    finally:
        gate.unlink()
        first.wait(timeout=60)
    assert first.returncode == 0
    # The scripts deploy/install calls share its lock, and a finished run leaves nothing held.
    assert run(site, "install").returncode == 0


# --- F-01 part 5: the replacement is there before anything goes away ---------------------------------------------------

def installed(site):
    return {path.name for path in (site[2] / "installed").iterdir()}


@linux
@pytest.mark.parametrize("has,command", [
    ("onnxruntime-gpu", ("cpu",)),
    ("onnxruntime", ("gpu",)),
    ("onnxruntime", ("openvino",)),
    ("onnxruntime-openvino", ("remove", "openvino")),
])
def test_a_runtime_that_cannot_be_fetched_leaves_the_one_in_use(site, has, command):
    root, _, tmp = site
    from backend.tests.prepared_installation import prepare
    prepare(tmp / "data")
    (root / ".team-backend/bin").mkdir(parents=True)
    executable(root / ".team-backend/bin/python", STUB)
    (tmp / "installed" / has).touch()
    reply = run(site, "install-runtime", *command, UV_OFFLINE_NOW="1")
    assert reply.returncode != 0
    assert installed(site) == {has}, "the server would not start"
    assert "그대로 두었습니다" in reply.stderr
    done = run(site, "install-runtime", *command)
    assert done.returncode == 0, done.stderr
    wanted = {"cpu": "onnxruntime", "gpu": "onnxruntime-gpu", "openvino": "onnxruntime-openvino",
              "remove": "onnxruntime"}[command[0]]
    assert installed(site) == {wanted}


@linux
def test_a_failed_web_build_keeps_the_screens_in_use(site):
    root, _, tmp = site
    from backend.tests.prepared_installation import prepare
    prepare(tmp / "data")
    dist = root / "web/dist"
    dist.mkdir()
    (dist / "index.html").write_text("old\n")
    failed = run(site, "install", NPM_FAIL="1")
    assert failed.returncode != 0
    assert (dist / "index.html").read_text() == "old\n" and not (dist / "asset.js").exists()
    assert run(site, "install").returncode == 0
    assert (dist / "index.html").read_text() == "new\n" and (dist / "asset.js").exists()
    assert not (root / "web/.build").exists()
    # The stage must not make deploy/upgrade refuse the checkout for local changes.
    subprocess.run(["git", "init", "-q", str(tmp / "ignored")], check=True)
    shutil.copy2(ROOT / ".gitignore", tmp / "ignored")
    for name in ("web/.build/dist/index.html", "web/.build/old/dist/index.html", ".team-install-lock.log",
                 ".team-service-stopped.log"):
        assert not subprocess.run(["git", "-C", str(tmp / "ignored"), "check-ignore", "-q", name]).returncode, name


@linux
def test_an_exchange_cut_halfway_is_put_back(site):
    root, _, _ = site
    from backend.tests.prepared_installation import prepare
    prepare(site[2] / "data")
    old = root / "web/.build/old/dist"
    old.mkdir(parents=True)
    (old / "index.html").write_text("old\n")
    assert run(site, "install", NPM_FAIL="1").returncode != 0
    assert (root / "web/dist/index.html").read_text() == "old\n"


# --- F-06: a backup that stopped the service ---------------------------------------------------------------------------

SYSTEMCTL = """#!/bin/bash
state="$SERVICE_STATE"
case "$2" in
    show) case "$*" in *ActiveState*) cat "$state";; *) echo success;; esac;;
    stop) echo inactive > "$state";;
    start) echo active > "$state";;
esac
"""


@pytest.fixture
def service(site):
    root, env, tmp = site
    executable(tmp / "bin/systemctl", SYSTEMCTL)
    executable(tmp / "bin/slow-python", '#!/bin/bash\ntouch "$REACHED"\nexec sleep 60\n')
    (tmp / "state").write_text("active\n")
    from backend.tests.prepared_installation import prepare
    prepare(tmp / "data")
    (tmp / "data/backups").mkdir(parents=True)
    env.update(SERVICE_STATE=str(tmp / "state"), REACHED=str(tmp / "reached"), VISION_AI_PYTHON=str(tmp / "bin/slow-python"))
    return site


def interrupted_backup(site, sent, *, group):
    root, env, tmp = site
    process = subprocess.Popen(["bash", str(root / "deploy/backup"), "--stop-service", str(tmp / "a.tar.gz")], cwd=root,
                               env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               start_new_session=True,
                               # A test run started with "&" ignores SIGINT, and a shell cannot trap what it inherits ignored.
                               preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))
    deadline = time.monotonic() + 30
    while not (tmp / "reached").exists():
        assert time.monotonic() < deadline and process.poll() is None
        time.sleep(.05)
    assert (tmp / "state").read_text() == "inactive\n"
    (os.killpg if group else os.kill)(process.pid, sent)
    process.wait(timeout=30)
    if not group:
        # The unit's own stop ends whatever the script left behind (KillMode=control-group).
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    return (tmp / "state").read_text().strip()


@linux
@pytest.mark.parametrize("sent", [signal.SIGINT, signal.SIGTERM])
def test_an_interrupted_backup_starts_the_service_again(service, sent):
    # Holds before this change, too: bash runs an EXIT trap on both signals.
    assert interrupted_backup(service, sent, group=True) == "active"


@linux
def test_a_killed_scheduled_backup_leaves_the_service_to_its_unit(service):
    root, env, tmp = service
    assert interrupted_backup(service, signal.SIGKILL, group=True) == "inactive"
    unit = (DEPLOY / "modu-team-backup.service").read_text(encoding="utf-8")
    after = re.findall(r"(?m)^ExecStopPost=%h/modu-vision/deploy/(\S+)$", unit)
    assert after, "nothing starts the service after a killed backup"
    reply = run(service, after[0])
    assert reply.returncode == 0, reply.stderr
    assert (tmp / "state").read_text() == "active\n"
    # Only a service this backup stopped: an administrator's own stop stays.
    (tmp / "state").write_text("inactive\n")
    assert run(service, after[0]).returncode == 0
    assert (tmp / "state").read_text() == "inactive\n"


@linux
def test_a_finished_backup_leaves_nothing_for_the_unit_to_do(service):
    root, env, tmp = service
    quick = run(service, "backup", "--stop-service", str(tmp / "b.tar.gz"), VISION_AI_PYTHON="/bin/true")
    assert quick.returncode == 0, quick.stderr
    assert (tmp / "state").read_text() == "active\n"
    assert sorted(p.name for p in (tmp / "data/backups").iterdir()) == ["upgrade.lock"]
    assert not (root / ".team-service-stopped.log").exists()


@linux
@pytest.mark.parametrize("old", [False, True])
def test_gpu_install_keeps_only_the_cudnn_required_by_training(site, old):
    root, _, tmp = site
    from backend.tests.prepared_installation import prepare
    prepare(tmp / "data")
    (root / ".team-backend/bin").mkdir(parents=True)
    executable(root / ".team-backend/bin/python", STUB)
    (tmp / "installed/nvidia-cudnn-cu13").touch()
    if old:
        (tmp / "installed/nvidia-cudnn-cu12").touch()
    done = run(site, "install-runtime", "gpu")
    assert done.returncode == 0, done.stderr
    lock = (root / ".team-backend/.onnxruntime-gpu.txt").read_text()
    assert re.findall(r"(?m)^nvidia-cudnn-cu(\d+)==", lock) == ["13"]
    assert "nvidia-cublas-cu12==" in lock and "onnxruntime-gpu==" in lock
    assert installed(site) == {"onnxruntime-gpu", "nvidia-cudnn-cu13"}
    assert ("--reinstall-package nvidia-cudnn-cu13" in (tmp / "uv.log").read_text()) == old


def test_the_installer_checks_the_loaded_cudnn_not_just_the_package(monkeypatch):
    import ctypes
    from importlib import metadata
    from types import SimpleNamespace

    from backend import inspection_device as device

    monkeypatch.setattr(device, "preload", lambda: None)
    monkeypatch.setattr(metadata, "version", lambda name: "9.13.0.50")
    library = SimpleNamespace(cudnnGetVersion=lambda: 92900)
    monkeypatch.setattr(ctypes, "CDLL", lambda name: library)
    with pytest.raises(SystemExit, match="92900"):
        device.check_cudnn("nvidia-cudnn-cu13==9.13.0.50")
    library.cudnnGetVersion = lambda: 91300
    device.check_cudnn("nvidia-cudnn-cu13==9.13.0.50")


@linux
def test_manual_stop_waits_for_the_scheduled_backup_to_restart_the_service(service):
    root, env, tmp = service
    executable(tmp / "bin/hold", """#!/bin/bash
touch "$REACHED"
for attempt in {1..300}; do
    [[ ! -e $REACHED ]] && exit 0
    sleep .1
done
exit 1
""")
    with subprocess.Popen(["bash", "deploy/backup", "--stop-service", str(tmp / "a.tar.gz")], cwd=root,
                          env={**env, "VISION_AI_PYTHON": str(tmp / "bin/hold"), "MV_BACKUP_KIND": "scheduled"}) as backup:
        try:
            deadline = time.monotonic() + 30
            while not (tmp / "reached").exists():
                assert backup.poll() is None and time.monotonic() < deadline
                time.sleep(.05)
            assert (tmp / "state").read_text() == "inactive\n"
            for _ in range(2):
                refused = run(service, "teamctl", "stop")
                assert refused.returncode != 0
                assert all(text in refused.stderr for text in
                           ("백업이 진행", "다시 시작", "systemctl --user status modu-team-backup.service",
                            "deploy/backup --stop-service", "실행한 터미널", "deploy/teamctl stop"))
                assert refused.stderr.strip() in (ROOT / "docs/deploy.md").read_text(encoding="utf-8")
        finally:
            (tmp / "reached").unlink(missing_ok=True)
        assert backup.wait(timeout=30) == 0
    assert (tmp / "state").read_text() == "active\n"
    assert run(service, "teamctl", "stop").returncode == 0
    assert (tmp / "state").read_text() == "inactive\n"


@linux
def test_manual_stop_cancels_the_pending_restart_of_a_killed_backup(service):
    root, _, tmp = service
    assert interrupted_backup(service, signal.SIGKILL, group=True) == "inactive"
    assert (root / ".team-service-stopped.log").exists()
    assert run(service, "teamctl", "stop").returncode == 0
    assert run(service, "resume-after-backup").returncode == 0
    assert (tmp / "state").read_text() == "inactive\n"
