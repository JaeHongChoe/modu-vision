"""The installer's first-day branches: download notice, another installation, the self-signed certificate.

Runs the real deploy scripts in a copy of the checkout whose package tools are stubs: nothing is downloaded, no
service is registered and no account setting changes. OpenSSL is the real one.
"""
import hashlib
import os
import pty
import select
import shutil
import socket
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux installer")

ROOT = Path(__file__).resolve().parents[2]
NOTICE = "처음 설치는 다음을 인터넷에서 내려받아 설치합니다"
STUB = "#!/bin/sh\nexit 0\n"
UV = """#!/bin/sh
echo "UV-CALLED $*"
echo "uv $*" >> "$UV_LOG"
[ -n "$UV_FAIL" ] && exit 1
if [ "$1" = venv ]; then
    for last; do :; done
    mkdir -p "$last/bin"
    cp "$STUB_PYTHON" "$last/bin/python"
    chmod +x "$last/bin/python"
fi
exit 0
"""


@pytest.fixture
def site(tmp_path):
    root = tmp_path / "checkout"
    deploy = root / "deploy"
    deploy.mkdir(parents=True)
    for name in ("require-data", "prepared.py", "uninstall", "install", "install-lock", "data-names", "install-service", "self-signed-cert", "check-other-installation", "run",
                 "modu-team.service", "modu-team-backup.service", "modu-team-backup.timer"):
        shutil.copy2(ROOT / "deploy" / name, deploy / name)
    for name in ("check-installation", "install-runtime", "install-optional", "teamctl"):
        (deploy / name).write_text(STUB)
        (deploy / name).chmod(0o755)
    (deploy / "engine-cpu.txt").write_text("")
    shutil.copy2(ROOT / "deploy" / "site-zone", deploy / "site-zone")
    (root / "build" / "ci").mkdir(parents=True)
    (root / "build" / "ci" / "requirements-ubuntu-py313-cpu.lock").write_text("")
    (root / "web").mkdir()
    tools = tmp_path / "bin"
    tools.mkdir()
    npm = '#!/bin/sh\n[ "$1" = run ] || exit 0\nmkdir -p .build/dist && echo page > .build/dist/index.html\n'
    for name, text in (("uv", UV), ("npm", npm), ("systemctl", "#!/bin/sh\nexit 1\n"),
                       ("nvidia-smi", "#!/bin/sh\nexit 1\n")):
        (tools / name).write_text(text)
        (tools / name).chmod(0o755)
    from backend.tests.prepared_installation import prepare
    account = prepare(tmp_path / "sample")
    stub = tools / "stub-python"
    stub.write_text("""#!/bin/sh
if [ "$2 $3" = "backend.team_server init" ]; then
    mkdir -p "$MV_DATA/accounts"
    test -e "$MV_DATA/accounts/accounts.sqlite" || cp "$ACCOUNT" "$MV_DATA/accounts/accounts.sqlite"
fi
""")
    home = tmp_path / "home"
    home.mkdir()
    env = {"PATH": f"{tools}{os.pathsep}/usr/bin{os.pathsep}/bin", "HOME": str(home), "LANG": "C.UTF-8",
           "MV_DATA": str(tmp_path / "data"), "XDG_CONFIG_HOME": str(tmp_path / "config"),
           "STUB_PYTHON": str(stub), "ACCOUNT": str(account),
           "UV_LOG": str(tmp_path / "uv.log"), "MV_TIMEZONE": "Asia/Seoul"}
    return root, env, tmp_path


def run(site, script, *args, extra=None, timeout=60, pass_fds=()):
    root, env, _ = site
    return subprocess.run(["bash", str(root / "deploy" / script), *args], cwd=root, capture_output=True, text=True,
                          env={**env, **(extra or {})}, timeout=timeout, stdin=subprocess.DEVNULL, pass_fds=pass_fds)


def free_port():
    # The development server is shared: never assume the default port 8443 is free.
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return str(probe.getsockname()[1])


def uv_called(site):
    return Path(site[1]["UV_LOG"]).exists()


def announce(data):
    """Stand in for a running server: the abstract socket backend/team_installation.py binds."""
    Path(data).mkdir(parents=True, exist_ok=True)
    identity = hashlib.sha256(os.fsencode(Path(data).resolve())).hexdigest()
    marker = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    marker.bind(f"\0modu-vision-team:{identity}:{os.getpid()}")
    marker.listen(1)
    return marker


@pytest.mark.parametrize("device,options,total", [
    ("cpu", {}, "4.4"),
    ("cuda", {"MV_ENABLE_ANOMALY": "1"}, "20.3"),
])
def test_the_first_installation_says_what_it_fetches_before_fetching(site, device, options, total):
    reply = run(site, "install", extra={"MV_DEVICE": device, "UV_FAIL": "1", **options})
    assert reply.returncode == 1  # the stubbed package tool stops the installation at its first download
    out = reply.stdout
    assert NOTICE in out and out.index(NOTICE) < out.index("UV-CALLED")
    assert f"합계 설치 크기 약 {total} GiB" in out
    assert "100 Mbps 회선에서 내려받기 약" in out and "PyPI" in out and "offline-delivery.md" in out
    assert ("이상 영역 찾기" in out) == bool(options)


def test_a_repeated_installation_does_not_announce_again(site):
    root, _, tmp = site
    first = run(site, "install")
    assert first.returncode == 0, first.stdout + first.stderr
    assert NOTICE in first.stdout and (root / ".team-backend" / "bin" / "python").exists()
    again = run(site, "install")
    assert again.returncode == 0 and NOTICE not in again.stdout


def test_at_a_terminal_the_administrator_can_stop_before_any_download(site):
    root, env, _ = site
    pid, fd = pty.fork()
    if pid == 0:
        os.chdir(root)
        os.execve("/bin/bash", ["bash", "deploy/install"], env)
    output = b""
    answered = False
    while True:
        ready, _, _ = select.select([fd], [], [], 30)
        if not ready:
            break
        try:
            chunk = os.read(fd, 4096)
        except OSError:
            break
        if not chunk:
            break
        output += chunk
        if not answered and "멈추려면 n".encode() in output:
            os.write(fd, b"n\n")
            answered = True
    _, status = os.waitpid(pid, 0)
    text = output.decode("utf-8", "replace")
    assert answered and NOTICE in text
    assert os.waitstatus_to_exitcode(status) == 1 and "아무것도 내려받지 않았습니다" in text
    assert not uv_called(site)


def test_a_server_running_on_the_same_data_folder_stops_the_installation(site):
    _, env, _ = site
    marker = announce(env["MV_DATA"])
    try:
        reply = run(site, "install")
    finally:
        marker.close()
    assert reply.returncode == 1
    assert "이 데이터 폴더를 쓰는 서버가 지금 실행 중입니다" in reply.stderr
    assert "systemctl --user stop modu-team" in reply.stderr and "MV_DATA" in reply.stderr
    assert NOTICE not in reply.stdout and not uv_called(site)


def test_another_running_installation_is_named_with_what_to_change(site):
    _, _, tmp = site
    marker = announce(tmp / "other-data")
    try:
        reply = run(site, "install")
    finally:
        marker.close()
    assert reply.returncode == 0, reply.stderr
    assert "[another_installation]" in reply.stderr
    for advice in ("데이터 폴더", "MV_DATA", "포트", "--port", "--origin", "서비스"):
        assert advice in reply.stderr


def test_a_service_of_another_checkout_is_not_overwritten_without_replace(site):
    root, env, tmp = site
    run(site, "install").check_returncode()
    units = Path(env["XDG_CONFIG_HOME"]) / "systemd" / "user"
    units.mkdir(parents=True)
    (units / "modu-team.service").write_text("[Service]\nWorkingDirectory=/elsewhere/modu-vision\n")
    noticed = run(site, "install")
    assert noticed.returncode == 0 and "다른 체크아웃의 서비스" in noticed.stderr
    port = free_port()
    refused = run(site, "install-service", "--port", port, "--self-signed", "--no-start")
    assert refused.returncode == 1 and "/elsewhere/modu-vision" in refused.stderr and "--replace" in refused.stderr
    assert "WorkingDirectory=/elsewhere" in (units / "modu-team.service").read_text()
    replaced = run(site, "install-service", "--port", port, "--self-signed", "--replace", "--no-start")
    assert replaced.returncode == 0, replaced.stderr
    assert f"WorkingDirectory={root}" in (units / "modu-team.service").read_text()


def certificate_text(path):
    return subprocess.run(["openssl", "x509", "-in", str(path), "-noout", "-text"], capture_output=True,
                          text=True, check=True).stdout


def test_the_installer_creates_a_self_signed_certificate_when_asked(site):
    _, env, _ = site
    reply = run(site, "install", extra={"MV_TLS": "self-signed", "MV_TLS_NAME": "vision.test"})
    assert reply.returncode == 0, reply.stderr
    tls = Path(env["MV_DATA"]) / "tls"
    assert (tls / "server.key").stat().st_mode & 0o777 == 0o600
    assert "DNS:vision.test" in certificate_text(tls / "server.crt")
    for text in ("자체 서명 인증서를 만들었습니다", "경고", "안전하지 않음", "바꾸는 법", "SHA-256 지문",
                 "systemctl --user restart modu-team"):
        assert text in reply.stdout


def test_without_the_option_the_installer_says_how_to_get_a_certificate(site):
    _, env, _ = site
    reply = run(site, "install")
    assert reply.returncode == 0
    assert "HTTPS 인증서가 아직 없습니다" in reply.stdout and "deploy/self-signed-cert" in reply.stdout
    assert not (Path(env["MV_DATA"]) / "tls").exists()
    assert run(site, "install", extra={"MV_TLS": "yes"}).returncode == 2


def test_an_existing_certificate_is_never_replaced(site):
    _, env, _ = site
    tls = Path(env["MV_DATA"]) / "tls"
    tls.mkdir(parents=True)
    (tls / "server.crt").write_text("issued")
    reply = run(site, "install", extra={"MV_TLS": "self-signed"})
    assert reply.returncode == 0 and (tls / "server.crt").read_text() == "issued"
    direct = run(site, "self-signed-cert")
    assert direct.returncode == 1 and "새로 만들지 않았습니다" in direct.stderr
    assert (tls / "server.crt").read_text() == "issued"


def test_the_service_installer_creates_the_certificate_for_the_origin_name(site):
    _, env, _ = site
    run(site, "install").check_returncode()
    port = free_port()
    missing = run(site, "install-service", "--port", port, "--no-start")
    assert missing.returncode == 1 and "--self-signed" in missing.stderr
    both = run(site, "install-service", "--port", port, "--self-signed", "--cert", "/x.crt", "--key", "/x.key",
               "--no-start")
    assert both.returncode == 2
    made = run(site, "install-service", "--origin", f"https://vision.test:{port}", "--port", port,
               "--self-signed", "--no-start")
    assert made.returncode == 0, made.stderr
    tls = Path(env["MV_DATA"]) / "tls"
    assert "DNS:vision.test" in certificate_text(tls / "server.crt")
    unit = (Path(env["XDG_CONFIG_HOME"]) / "systemd" / "user" / "modu-team.service").read_text()
    assert f"--cert {tls / 'server.crt'}" in unit and f"--port {port}" in unit


def test_a_taken_port_is_refused_with_what_to_change(site):
    _, env, _ = site
    run(site, "install").check_returncode()
    # The stubbed installer does not run the real account bootstrap.
    (Path(env["MV_DATA"]) / "accounts").mkdir(exist_ok=True)
    from backend.tests.prepared_installation import prepare
    prepare(env["MV_DATA"])
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        port = str(listener.getsockname()[1])
        service = run(site, "install-service", "--port", port, "--self-signed", "--no-start")
        start = run(site, "run", "--port", port)
    for reply in (service, start):
        assert reply.returncode == 1
        assert f"포트 {port}을(를)" in reply.stderr and "--origin" in reply.stderr
    assert not (Path(env["XDG_CONFIG_HOME"]) / "systemd" / "user" / "modu-team.service").exists()
    assert not (Path(env["MV_DATA"]) / "tls").exists()


def test_a_new_installation_warns_about_overdue_backups_and_an_existing_one_keeps_its_setting(site, monkeypatch):
    """The alert is on from the start, and counts from the installation until the first backup succeeds."""
    from backend.api.v2 import lifecycle, operations_status

    _, env, _ = site
    data, config = Path(env["MV_DATA"]), Path(env["XDG_CONFIG_HOME"]) / "modu-team" / "env"
    options = ("--port", free_port(), "--self-signed", "--no-start")
    assert run(site, "install").returncode == 0
    first = run(site, "install-service", *options)
    assert first.returncode == 0, first.stderr
    settings = dict(line.split("=", 1) for line in config.read_text().splitlines())
    assert settings["MODU_BACKUP_MAX_AGE_SECONDS"] == "93600" and "26시간" in first.stdout
    monkeypatch.setenv("MODU_BACKUP_MAX_AGE_SECONDS", settings["MODU_BACKUP_MAX_AGE_SECONDS"])
    monkeypatch.setattr(lifecycle, "capacity", lambda path: (1000, 1000, 10))
    installed = (data / "backups" / "schedule-started").stat().st_mtime
    assert operations_status.storage_issues(data, installed + 60) == []
    assert operations_status.storage_issues(data, installed + 93600) == ["backup_overdue"]

    config.write_text("".join(f"{name}={value}\n" for name, value in settings.items()
                              if name != "MODU_BACKUP_MAX_AGE_SECONDS"))
    before = config.read_bytes()
    (data / "backups" / "schedule-started").unlink()
    again = run(site, "install-service", *options)
    assert again.returncode == 0, again.stderr
    assert config.read_bytes() == before and not (data / "backups" / "schedule-started").exists()
    # An installation that set the alert itself, with no backup at all, is told at once as before.
    assert operations_status.storage_issues(data, installed + 60) == ["backup_overdue"]


def test_the_service_follows_the_data_folder_when_it_is_registered_again(site):
    """The manual's move to another data folder: change the environment file, then register again."""
    _, env, tmp = site
    config = Path(env["XDG_CONFIG_HOME"])
    options = ("--port", free_port(), "--self-signed", "--no-start")
    assert run(site, "install").returncode == 0
    assert run(site, "install-service", *options).returncode == 0
    moved = tmp / "moved data"
    Path(env["MV_DATA"]).rename(moved)
    refused = run(site, "install-service", *options, extra={"MV_DATA": str(moved)})
    assert refused.returncode == 1 and "MV_DATA와 다릅니다" in refused.stderr
    settings = config / "modu-team" / "env"
    settings.write_text(settings.read_text().replace(env["MV_DATA"], str(moved)))
    done = run(site, "install-service", *options, extra={"MV_DATA": str(moved)})
    assert done.returncode == 0, done.stderr
    unit = (config / "systemd" / "user" / "modu-team.service").read_text()
    assert env["MV_DATA"] + "/" not in unit and f'"-{moved}"' in unit and f"{moved}/tls/server.key" in unit

# --- The GPU list of the service ----------------------------------------------------------------------------------

CARDS = ("GPU-01234567-89ab-cdef-0123-456789abcdef", "GPU-fedcba98-7654-3210-fedc-ba9876543210")
BROKEN = "Failed to initialize NVML: Driver/library version mismatch"


def stand_in(site, name, text):
    tool = site[2] / "bin" / name
    tool.write_text(f"#!/bin/sh\n{text}\n")
    tool.chmod(0o755)


def register(site, **extra):
    return run(site, "install-service", "--port", free_port(), "--self-signed", "--no-start", extra=extra)


def service_files(site):
    config = Path(site[1]["XDG_CONFIG_HOME"])
    return config / "modu-team" / "env", config / "systemd" / "user" / "modu-team.service"


def settings(path):
    return dict(line.split("=", 1) for line in path.read_text(encoding="utf-8").splitlines() if "=" in line)


@pytest.mark.parametrize("answer,shown", [
    (f"echo '{BROKEN}'; exit 18", BROKEN),
    (f"echo '{BROKEN}'", BROKEN),
    (f"echo {CARDS[0]}; echo '{BROKEN}'", BROKEN),
    ("exit 0", "응답 없음"),
], ids=("fails", "error on standard output", "one id and an error", "nothing"))
def test_a_gpu_service_is_not_registered_without_a_list_of_gpus(site, answer, shown):
    run(site, "install").check_returncode()
    stand_in(site, "nvidia-smi", answer)
    reply = register(site, MV_DEVICE="cuda")
    assert reply.returncode == 1, reply.stdout
    assert shown in reply.stderr and "MV_DEVICE=cpu" in reply.stderr and "GPU 전체를 적었습니다" not in reply.stdout
    environment, unit = service_files(site)
    assert not environment.exists() and not unit.exists() and not (Path(site[1]["MV_DATA"]) / "tls").exists()
    # The driver is repaired: the same command writes the list.
    stand_in(site, "nvidia-smi", "\n".join(f"echo {card}" for card in CARDS))
    reply = register(site, MV_DEVICE="cuda")
    assert reply.returncode == 0, reply.stderr
    assert settings(environment)["CUDA_VISIBLE_DEVICES"] == ",".join(CARDS) and unit.exists()


@pytest.mark.skipif(shutil.which("nvidia-smi", path="/usr/bin:/bin") is not None, reason="this machine has the command")
def test_a_gpu_service_is_not_registered_without_the_command(site):
    run(site, "install").check_returncode()
    (site[2] / "bin" / "nvidia-smi").unlink()
    reply = register(site, MV_DEVICE="cuda")
    assert reply.returncode == 1 and "명령이 없습니다" in reply.stderr
    assert not service_files(site)[0].exists()


def test_a_cpu_service_asks_for_no_gpu(site):
    run(site, "install").check_returncode()
    stand_in(site, "nvidia-smi", f"echo '{BROKEN}'")
    reply = register(site)
    assert reply.returncode == 0, reply.stderr
    assert settings(service_files(site)[0])["CUDA_VISIBLE_DEVICES"] == ""


@pytest.mark.parametrize("value,accepted", [
    (BROKEN, False), ("", False), (",".join(CARDS), True), ("0,1", True), (f'"{CARDS[0]}"', True), (None, True),
], ids=("error text", "empty", "ids", "numbers", "quoted", "not set"))
def test_a_kept_environment_file_with_no_list_of_gpus_is_named(site, value, accepted):
    """An earlier version wrote the error text there, and an existing file is never written again."""
    run(site, "install").check_returncode()
    register(site).check_returncode()
    environment, unit = service_files(site)
    kept = settings(environment) | {"MV_DEVICE": "cuda", "CUDA_VISIBLE_DEVICES": value}
    environment.write_text("".join(f"{key}={text}\n" for key, text in kept.items() if text is not None), encoding="utf-8")
    before = environment.read_bytes()
    unit.unlink()
    reply = register(site)
    assert (reply.returncode == 0) is accepted is unit.exists(), reply.stderr
    assert accepted or "CUDA_VISIBLE_DEVICES" in reply.stderr and str(environment) in reply.stderr
    assert environment.read_bytes() == before


def test_the_check_before_the_installation_says_that_training_does_not_start(site):
    root, _, _ = site
    shutil.copy2(ROOT / "deploy" / "check-prerequisites", root / "deploy" / "check-prerequisites")
    stand_in(site, "curl", "exit 1")
    stand_in(site, "nvidia-smi", f"echo '{BROKEN}'; exit 18")
    line, = [line for line in run(site, "check-prerequisites").stdout.splitlines() if "nvidia-smi" in line]
    assert "검사 판정은 CPU로 실행" in line and "학습을 시작하지 않습니다" in line and "학습과 검사 판정" not in line


@pytest.mark.parametrize("printed,device", [("cuda:1", "cuda:1"), ("cpu", "cpu"), ("a warning of a library", "cpu"), ("", "cpu")])
def test_the_start_takes_only_a_device_as_the_inspection_device(site, printed, device):
    root, env, _ = site
    (Path(env["MV_DATA"]) / "accounts").mkdir(parents=True)
    from backend.tests.prepared_installation import prepare
    prepare(env["MV_DATA"])
    python = root / ".team-backend" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text(f"""#!/bin/sh
case "$*" in
    *print-device*) echo '{printed}';;
    *) echo "device=$MODU_PATCH_ORT_DEVICE";;
esac
""")
    python.chmod(0o755)
    reply = run(site, "run")
    assert f"device={device}" in reply.stdout.splitlines(), reply.stderr
    assert ("검사 장치를 확인하지 못해" in reply.stderr) is (printed not in ("cuda:1", "cpu"))


# --- Registered is not started -------------------------------------------------------------------------------------

MANAGER = """case "$*" in
    *enable*) {started} ;;
    *ActiveState*) echo {state};;
    *NRestarts*) n=$(cat "$HOME/restarts" 2>/dev/null || echo 0); echo "$n"; echo $((n + {step})) > "$HOME/restarts";;
esac
exit 0"""


def test_a_service_that_ends_at_once_is_no_success(site):
    """``enable --now`` succeeds for it: systemd starts it again every five seconds, for ever."""
    run(site, "install").check_returncode()
    stand_in(site, "systemctl", MANAGER.format(started="true", state="activating", step=1))
    stand_in(site, "journalctl", "echo \"[Errno 30] Read-only file system: 'annotations'\"")
    reply = run(site, "install-service", "--port", free_port(), "--self-signed")
    assert reply.returncode == 1, reply.stdout
    assert "서비스가 시작하지 못했습니다." in reply.stderr and "journalctl --user -u modu-team" in reply.stderr
    assert "| [Errno 30] Read-only file system: 'annotations'" in reply.stderr   # the service's own last words
    assert "접속 주소: https://" not in reply.stdout


# The installer first refuses any existing listener. Bind now and make that very
# socket listen only on enable. The parent's descriptor keeps it open for /dev/tcp.
LISTEN = f"""'{sys.executable}' -c 'import os, socket
socket.socket(fileno=int(os.environ["SERVICE_FD"])).listen()'"""


def install_answering_service(site, manager, **extra):
    stand_in(site, "systemctl", manager)
    with socket.socket() as service:
        service.bind(("127.0.0.1", 0))
        port = str(service.getsockname()[1])
        done = run(site, "install-service", "--port", port, "--self-signed", pass_fds=(service.fileno(),),
                   extra={**extra, "SERVICE_FD": str(service.fileno())})
    return port, done


def test_a_service_that_answers_is_a_success(site):
    run(site, "install").check_returncode()
    port, reply = install_answering_service(site, MANAGER.format(started=LISTEN, state="active", step=0))
    assert reply.returncode == 0, reply.stderr
    assert "서버가 응답합니다." in reply.stdout and f"접속 주소: https://localhost:{port}" in reply.stdout


@pytest.mark.parametrize("empty", [True, False])
def test_installer_remembers_the_disk_until_uninstalled(site, empty):
    root, env, tmp = site
    data = Path(env["MV_DATA"])
    receipt = root / ".team-backend/.installed-data"
    assert run(site, "install").returncode == 0
    assert receipt.read_text() == f"{data}\n"
    receipt.unlink()  # an older installation with no registered service
    assert run(site, "install").returncode == 0
    assert receipt.read_text() == f"{data}\n"
    data.rename(tmp / "elsewhere")
    if empty:
        data.mkdir()
    from backend.tests.test_team_data_start import tree
    before = tree(tmp)
    for _ in range(2):
        result = run(site, "install", extra={"MV_ENABLE_OCR": "1"})
        assert result.returncode == 78 and "--new-installation" in result.stderr
        assert tree(tmp) == before
    assert run(site, "install", "--new-installation").returncode == 0
    assert (data / "accounts/accounts.sqlite").is_file()
    assert run(site, "uninstall").returncode == 0
    assert not receipt.exists() and data.is_dir()


def test_first_installation_can_start_with_only_a_password_file(site):
    data = Path(site[1]["MV_DATA"])
    data.mkdir()
    (data / "admin-password").touch()
    done = run(site, "install", extra={"MV_TLS": "self-signed"})
    assert done.returncode == 0 and (data / "accounts/accounts.sqlite").is_file(), done.stderr
    assert (data / "tls/server.crt").is_file()
