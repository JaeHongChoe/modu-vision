"""The installation knows the time zone of its site: the installer asks for it, an upgrade completes an empty value, the
container requires it, and the daily backup runs at 03:00 of that zone.

Most rented and virtual servers have a clock in UTC. An installation that took it cut its days at 09:00 in Korea and
stopped for its backup at noon. The scripts are the real ones; the package tools and systemd are stand-ins.
"""
import os
from pathlib import Path
import pty
import select
import shutil
import subprocess
import sys

import pytest

from backend.api.v2.operation_time import _zone, zone_name
from backend.tests.test_acceptance_rollback_2026_12_22 import site as installation, upgrade  # noqa: F401
from backend.tests.test_installer_first_day import free_port, run, site  # noqa: F401

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux installer")

REPO = Path(__file__).resolve().parents[2]
QUESTION = "현장 시간대를 입력하십시오. 화면, 보고서와 날짜별 집계가 이 시간대를 따릅니다. [{}]"
LEFT_EMPTY = ("현장 시간대가 정해지지 않아 서버 시계의 시간대(UTC)로 표시하고 있습니다. "
              "서비스 환경 파일에 MV_TIMEZONE을 적고 서비스를 다시 시작하십시오.")


def script(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


def at_terminal(command, cwd, env, answers, timeout=240):
    """Run a command at a terminal and type one answer at each question. Returns (exit status, everything shown)."""
    pid, terminal = pty.fork()
    if pid == 0:
        os.chdir(cwd)
        os.execve(command[0], command, env)
    shown, answered, answers = b"", 0, list(answers)
    while select.select([terminal], [], [], timeout)[0]:
        try:
            chunk = os.read(terminal, 4096)
        except OSError:
            break
        if not chunk:
            break
        shown += chunk
        if answers and shown.count("현장 시간대를 입력하십시오".encode()) > answered and shown.endswith(b"] "):
            os.write(terminal, answers.pop(0).encode() + b"\n")
            answered += 1
    _, status = os.waitpid(pid, 0)
    return os.waitstatus_to_exitcode(status), shown.decode("utf-8", "replace").replace("\r\n", "\n")


# ---------- deploy/install-service ----------

class Installed(tuple):
    """The three values of the shared fixture, and ``files``: the two files the installer writes."""


@pytest.fixture
def new(site):  # noqa: F811
    """An installed checkout with a Python that knows the zones; nothing is said about the zone yet."""
    made = Installed(site)
    root, env, _ = made
    del env["MV_TIMEZONE"]
    script(root / ".team-backend/bin/python", f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
    config = Path(env["XDG_CONFIG_HOME"])
    made.files = config / "modu-team/env", config / "systemd/user/modu-team-backup.timer"
    return made


def register(new, **extra):
    return run(new, "install-service", "--port", free_port(), "--self-signed", "--no-start", extra=extra)


def register_at_terminal(new, answers, **extra):
    root, env, _ = new
    return at_terminal(["/bin/bash", "deploy/install-service", "--port", free_port(), "--self-signed", "--no-start"],
                       root, {**env, **extra}, answers)


def zone_of(environment):
    found = [line for line in environment.read_text(encoding="utf-8").splitlines() if line.startswith("MV_TIMEZONE=")]
    assert len(found) == 1, found
    return found[0].partition("=")[2]


def calendar(timer):
    found, = [line for line in timer.read_text(encoding="utf-8").splitlines() if line.startswith("OnCalendar=")]
    return found.partition("=")[2]


@pytest.mark.parametrize("clock", ["UTC", "Etc/UTC", "GMT0", ""])
def test_a_clock_in_utc_without_a_zone_and_without_a_terminal_stops_before_anything_is_written(new, clock):
    reply = register(new, TZ=clock)
    assert reply.returncode == 2, reply.stdout
    assert "MV_TIMEZONE=Asia/Seoul" in reply.stderr and "MV_TIMEZONE=UTC" in reply.stderr
    assert not any(path.exists() for path in new.files) and not (Path(new[1]["MV_DATA"]) / "tls").exists()


@pytest.mark.parametrize("extra,zone", [
    ({"TZ": "Asia/Seoul"}, "Asia/Seoul"), ({"TZ": ":Europe/Berlin"}, "Europe/Berlin"),
    ({"TZ": "UTC", "MV_TIMEZONE": "UTC"}, "UTC"), ({"TZ": "Asia/Seoul", "MV_TIMEZONE": "UTC"}, "UTC"),
    ({"TZ": "UTC", "MV_TIMEZONE": "Asia/Seoul"}, "Asia/Seoul"),
], ids=["machine", "machine with a colon", "UTC on purpose", "UTC on purpose elsewhere", "given"])
def test_the_zone_is_written_and_the_backup_runs_at_three_of_it(new, extra, zone):
    environment, timer = new.files
    reply = register(new, **extra)
    assert reply.returncode == 0, reply.stderr
    assert zone_of(environment) == zone and calendar(timer) == f"*-*-* 03:00:00 {zone}"
    assert f"현장 시간대({zone})" in reply.stdout
    if shutil.which("systemd-analyze"):
        subprocess.run(["systemd-analyze", "calendar", calendar(timer)], check=True, capture_output=True, timeout=30)


def test_an_unknown_name_is_refused(new):
    reply = register(new, TZ="Asia/Seoul", MV_TIMEZONE="Asia/Seoull")
    assert reply.returncode == 2 and "알 수 없는 시간대 이름입니다: Asia/Seoull" in reply.stderr
    assert not any(path.exists() for path in new.files)


@pytest.mark.parametrize("clock,offered,answers,zone", [
    ("UTC", "Asia/Seoul", [""], "Asia/Seoul"), ("Europe/Berlin", "Europe/Berlin", [""], "Europe/Berlin"),
    ("UTC", "Asia/Seoul", ["Seoul", "Asia/Tokyo"], "Asia/Tokyo"), ("Asia/Seoul", "Asia/Seoul", ["UTC"], "UTC"),
], ids=["UTC offers Seoul", "the machine's zone is offered", "an unknown name is asked again", "UTC typed"])
def test_at_a_terminal_the_installer_asks(new, clock, offered, answers, zone):
    status, shown = register_at_terminal(new, answers, TZ=clock)
    assert status == 0, shown
    assert shown.count(QUESTION.format(offered)) == len(answers)
    assert ("알 수 없는 시간대 이름입니다: Seoul (예: Asia/Seoul)" in shown) == (len(answers) == 2)
    assert zone_of(new.files[0]) == zone and calendar(new.files[1]) == f"*-*-* 03:00:00 {zone}"


@pytest.mark.parametrize("empty", ["MV_TIMEZONE=\n", "", None], ids=["empty", "no line", "no end of the last line"])
def test_a_second_run_completes_an_empty_value(new, empty):
    environment, timer = new.files
    data = new[1]["MV_DATA"]
    environment.parent.mkdir(parents=True)
    kept = f"MV_DATA={data}\nMODU_SMTP_HOST=relay.test\n"
    before = kept + empty if empty is not None else kept.rstrip("\n")
    environment.write_text(before, encoding="utf-8")
    refused = register(new, TZ="UTC")
    assert refused.returncode == 2 and "MV_TIMEZONE" in refused.stderr
    assert environment.read_text(encoding="utf-8") == before and not timer.exists()

    status, shown = register_at_terminal(new, [""], TZ="UTC")
    assert status == 0 and "비어 있던 현장 시간대를 적었습니다: MV_TIMEZONE=Asia/Seoul" in shown, shown
    assert environment.read_text(encoding="utf-8") == kept + "MV_TIMEZONE=Asia/Seoul\n"
    assert environment.stat().st_mode & 0o777 == 0o600 and calendar(timer) == "*-*-* 03:00:00 Asia/Seoul"


def test_a_value_somebody_wrote_stays_and_nobody_is_asked(new):
    environment, timer = new.files
    register(new, MV_TIMEZONE="Europe/Berlin").check_returncode()
    before = environment.read_bytes()
    status, shown = register_at_terminal(new, [], TZ="UTC", MV_TIMEZONE="Asia/Seoul")
    assert status == 0 and "입력하십시오" not in shown, shown
    assert environment.read_bytes() == before and calendar(timer) == "*-*-* 03:00:00 Europe/Berlin"
    environment.write_bytes(before.replace(b"Europe/Berlin", b"Europe/Berlim"))
    refused = register(new, TZ="Asia/Seoul")
    assert refused.returncode == 2 and "Europe/Berlim" in refused.stderr and str(environment) in refused.stderr


def test_the_installer_and_the_server_read_the_same_clock(new):
    root, env, _ = new
    said = subprocess.run(["bash", "deploy/site-zone", "--machine"], cwd=root, env=env, capture_output=True, text=True)
    clock = zone_name(_zone(None))
    if clock.startswith("UTC") and clock != "UTC":
        pytest.skip("the clock of this machine has no zone name")
    assert said.returncode == 0 and said.stdout.strip() == clock


# ---------- deploy/upgrade ----------

@pytest.fixture
def old(installation):  # noqa: F811
    """An installation that never learned its zone, with the timer an earlier release wrote, and the next release."""
    home = Path(installation.env["HOME"])
    installation.environment = home / ".config/modu-team/env"
    installation.timer = home / ".config/systemd/user/modu-team-backup.timer"
    installation.timer.parent.mkdir(parents=True)
    shutil.copy2(REPO / "deploy/modu-team-backup.timer", installation.timer)
    installation.env.update(TZ="UTC", MV_UPGRADE_START_WAIT="0")
    installation.next = installation.release("deploy/install", "#!/bin/sh\nexit 0 # new\n")
    return installation


def test_an_upgrade_without_a_terminal_leaves_an_empty_value_and_says_so_at_its_end(old):
    before = old.environment.read_bytes()
    done = upgrade(old, old.next, check=False)
    assert done.returncode == 0, done.stderr
    assert old.head() == old.next and done.stdout.splitlines()[-1] == LEFT_EMPTY
    assert old.environment.read_bytes() == before and calendar(old.timer) == "*-*-* 03:00:00"


def test_an_upgrade_at_a_terminal_asks_before_the_service_stops(old):
    old.environment.write_text(old.environment.read_text(encoding="utf-8") + "MV_TIMEZONE=\n", encoding="utf-8")
    command = ["/bin/bash", str(REPO / "deploy/upgrade"), str(old.checkout), str(old.checkout / "deploy/teamctl"), old.next]
    status, shown = at_terminal(command, old.checkout, old.env, ["Asia/Seul", ""])
    assert status == 0, shown
    assert shown.count(QUESTION.format("Asia/Seoul")) == 2 and shown.index("입력하십시오") < shown.index("Stopping team service")
    assert zone_of(old.environment) == "Asia/Seoul" and calendar(old.timer) == "*-*-* 03:00:00 Asia/Seoul"
    assert "현장 시간대(Asia/Seoul) 03시" in shown and "정해지지 않아" not in shown


@pytest.mark.parametrize("written,after", [
    ("*-*-* 03:00:00", "*-*-* 03:00:00 Asia/Seoul"), ("*-*-* 22:30:00", "*-*-* 22:30:00"),
], ids=["the installer's time", "a time somebody chose"])
def test_an_upgrade_moves_the_installed_backup_time_to_the_zone_of_the_site(old, written, after):
    old.environment.write_text(old.environment.read_text(encoding="utf-8") + "MV_TIMEZONE=Asia/Seoul\n", encoding="utf-8")
    before = old.environment.read_bytes()
    old.timer.write_text(old.timer.read_text(encoding="utf-8").replace("*-*-* 03:00:00", written), encoding="utf-8")
    done = upgrade(old, old.next, check=False)
    assert done.returncode == 0, done.stderr
    assert calendar(old.timer) == after and ("03시에 실행합니다" in done.stdout) == (written != after)
    assert old.environment.read_bytes() == before and "정해지지 않아" not in done.stdout


# ---------- the container and the offline bundle ----------

@pytest.fixture
def bundle(tmp_path):
    root = tmp_path / "installed"
    for name in ("offline/start", "site-zone"):
        (root / "deploy" / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / "deploy" / name, root / "deploy" / name)
    script(root / "deploy/run", '#!/bin/sh\necho "serving in $MV_TIMEZONE"\n')
    script(root / ".team-backend/bin/python", f'#!/bin/sh\n[ "$1" = -m ] && exit 0\nexec "{sys.executable}" "$@"\n')
    (root / ".offline-device").write_text("cpu\n")
    (root / ".offline-weights").mkdir()
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "LANG": "C.UTF-8", "MV_DATA": str(tmp_path / "data")}

    def start(*arguments, **extra):
        return subprocess.run(["bash", "deploy/offline/start", *arguments], cwd=root, env={**env, **extra}, text=True,
                              capture_output=True, stdin=subprocess.DEVNULL, timeout=60)

    start.root, start.env = root, env
    return start


def test_the_container_does_not_start_without_a_zone(bundle):
    refused = bundle(TZ="UTC")
    assert refused.returncode == 2 and "MV_TIMEZONE=Asia/Seoul" in refused.stderr and "serving" not in refused.stdout
    assert bundle("--init-only", TZ="UTC").returncode == 0, "the first account needs no zone"
    assert bundle(TZ="UTC", MV_TIMEZONE="Asia/Seoul").stdout == "serving in Asia/Seoul\n"
    assert bundle(MV_TIMEZONE="Asia/Seoull").returncode == 2
    assert bundle(TZ="Asia/Seoul").stdout.endswith("serving in Asia/Seoul\n")


def test_the_offline_start_asks_at_a_terminal(bundle):
    status, shown = at_terminal(["/bin/bash", "deploy/offline/start"], bundle.root, {**bundle.env, "TZ": "UTC"}, [""])
    assert status == 0 and QUESTION.format("Asia/Seoul") in shown and "serving in Asia/Seoul" in shown, shown


def test_compose_requires_the_zone_and_passes_it(tmp_path):
    if not shutil.which("docker") or subprocess.run(["docker", "compose", "version"], capture_output=True).returncode:
        pytest.skip("needs docker compose")
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "LANG": "C.UTF-8"}

    def config(**extra):
        return subprocess.run(["docker", "compose", "-f", str(REPO / "deploy/offline/compose.yaml"), "--profile", "cpu",
                               "config"], cwd=tmp_path, env={**env, **extra}, capture_output=True, text=True, timeout=60)

    refused = config()
    assert refused.returncode != 0 and "현장 시간대를 지정하십시오" in refused.stderr
    passed = config(MV_TIMEZONE="Asia/Seoul")
    assert passed.returncode == 0 and "MV_TIMEZONE: Asia/Seoul" in passed.stdout, passed.stderr
