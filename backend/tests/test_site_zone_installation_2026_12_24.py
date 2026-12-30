"""The installation knows the time zone of its site: the installer asks for it, an upgrade completes an empty value, the
container requires it, and the daily backup runs at 03:00 of that zone.

Most rented and virtual servers have a clock in UTC. An installation that took it cut its days at 09:00 in Korea and
stopped for its backup at noon. The scripts are the real ones; the package tools and systemd are stand-ins.
"""
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import pty
import re
import select
import shutil
import signal
import subprocess
import sys
import time

import pytest

from backend.site_time import _host, zone_name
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
    """Run a command at a terminal and type one answer at each question. Returns (exit status, everything shown).

    It cannot wait for ever: a question nobody has an answer for, or ``timeout`` seconds in all, end the child and fail."""
    pid, terminal = pty.fork()
    if pid == 0:
        os.chdir(cwd)
        os.execve(command[0], command, env)
    shown, asked, answers, wrong, status = b"", 0, list(answers), None, None
    end = time.monotonic() + timeout
    try:
        while True:
            remaining = end - time.monotonic()
            if remaining <= 0 or not select.select([terminal], [], [], remaining)[0]:
                wrong = f"not finished after {timeout} seconds"
                break
            try:
                chunk = os.read(terminal, 4096)
            except OSError:  # Linux: the child closed the terminal
                break
            if not chunk:
                break
            shown += chunk
            if shown.count("현장 시간대를 입력하십시오".encode()) > asked and shown.endswith(b"] "):
                if not answers:
                    wrong = "one question more than there are answers"
                    break
                os.write(terminal, answers.pop(0).encode() + b"\n")
                asked += 1
        status = ended(pid, 0 if wrong else min(10, max(0, end - time.monotonic())))
        if status is None:
            wrong = wrong or "closed its terminal and did not end"
    finally:
        os.close(terminal)
        if status is None and ended(pid, 0) is None:
            os.kill(pid, signal.SIGKILL)  # not reaped yet, so the number is still this child's
            os.waitpid(pid, 0)
    shown = shown.decode("utf-8", "replace").replace("\r\n", "\n")
    if wrong:
        pytest.fail(f"{command}: {wrong}. Shown:\n{shown}")
    return os.waitstatus_to_exitcode(status), shown


def ended(pid, seconds):
    """The wait status of a child, or None when it still runs after so many seconds."""
    end = time.monotonic() + seconds
    while True:
        done, status = os.waitpid(pid, os.WNOHANG)
        if done:
            return status
        if time.monotonic() >= end:
            return None
        time.sleep(.05)


def gone(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


def test_a_question_without_an_answer_fails_at_once_and_leaves_no_process(bundle):
    script(bundle.root / "ask", '#!/bin/bash\necho "pid $$"\nexec bash deploy/offline/start\n')
    began = time.monotonic()
    with pytest.raises(pytest.fail.Exception, match="one question more") as failed:
        at_terminal(["/bin/bash", "ask"], bundle.root, {**bundle.env, "TZ": "UTC"}, ["Seoul"])
    assert time.monotonic() - began < 60
    shown = str(failed.value)
    assert shown.count(QUESTION.format("Asia/Seoul")) == 2 and "serving" not in shown
    assert gone(int(re.search(r"pid (\d+)", shown)[1]))


def test_a_command_that_never_ends_is_ended(tmp_path):
    with pytest.raises(pytest.fail.Exception, match="not finished after 2 seconds") as failed:
        at_terminal(["/bin/bash", "-c", "echo pid $$; exec sleep 600"], tmp_path, {"PATH": "/usr/bin:/bin"}, [], timeout=2)
    assert gone(int(re.search(r"pid (\d+)", str(failed.value).split("Shown:")[1])[1]))


def test_a_child_with_a_readable_terminal_cannot_outlive_the_deadline(tmp_path, monkeypatch):
    # Always ready, including at the deadline. An extra select at zero would keep an endless writer alive.
    def ready(read, write, errors, delay):
        assert delay > 0
        return read, [], []

    monkeypatch.setattr(select, "select", ready)
    with pytest.raises(pytest.fail.Exception, match="not finished after") as failed:
        at_terminal(["/bin/bash", "-c", "echo pid $$; while true; do echo x; sleep 0.01; done"],
                    tmp_path, {"PATH": "/usr/bin:/bin"}, [], timeout=1)
    assert gone(int(re.search(r"pid (\d+)", str(failed.value).split("Shown:")[1])[1]))


def test_a_failed_answer_reaps_the_child(tmp_path, monkeypatch):
    def broken(*args):
        raise OSError("terminal closed")

    monkeypatch.setattr(os, "write", broken)
    with pytest.raises(OSError, match="terminal closed"):
        at_terminal(["/bin/bash", "-c", 'echo $$ > pid; printf "현장 시간대를 입력하십시오 [] "; read answer'],
                    tmp_path, {"PATH": "/usr/bin:/bin"}, ["UTC"], timeout=3)
    assert gone(int((tmp_path / "pid").read_text()))


# ---------- deploy/install-service ----------

class Installed(tuple):
    """The three values of the shared fixture, and ``files``: the two files the installer writes."""


@pytest.fixture
def new(site):  # noqa: F811
    """An installed checkout with a Python that knows the zones; nothing is said about the zone yet."""
    made = Installed(site)
    root, env, _ = made
    from backend.tests.prepared_installation import prepare
    prepare(env["MV_DATA"])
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


def test_a_zone_that_is_given_and_not_taken_is_said(new):
    environment, timer = new.files
    assert "주의: 지금 지정한 시간대" not in register(new, MV_TIMEZONE="Europe/Berlin").stderr
    assert "주의: 지금 지정한 시간대" not in register(new, MV_TIMEZONE="Europe/Berlin").stderr
    reply = register(new, MV_TIMEZONE="Asia/Seoul")
    assert reply.returncode == 0, reply.stderr
    line, = [line for line in reply.stderr.splitlines() if "지금 지정한 시간대" in line]
    assert "MV_TIMEZONE=Asia/Seoul" in line and "설치된 Europe/Berlin 시간대를 그대로 둡니다" in line and str(environment) in line
    assert zone_of(environment) == "Europe/Berlin" and calendar(timer) == "*-*-* 03:00:00 Europe/Berlin"


def test_the_installation_says_where_the_zone_is_given_until_a_service_is_registered(new):
    told = "deploy/run으로만 시작한다면 MV_TIMEZONE=Asia/Seoul처럼 지정하십시오"
    first = run(new, "install")
    assert first.returncode == 0, first.stderr
    zone, end = first.stdout.splitlines()[-2:]
    assert told in zone and end.startswith("설치를 마쳤습니다.")
    script(new[0] / ".team-backend/bin/python", f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
    register(new, MV_TIMEZONE="Asia/Seoul").check_returncode()
    script(new[0] / ".team-backend/bin/python", "#!/bin/sh\nexit 0\n")
    again = run(new, "install")
    assert again.returncode == 0 and told not in again.stdout, again.stderr


@pytest.mark.parametrize("written", [" MV_TIMEZONE=Europe/Berlin", "\tMV_TIMEZONE = Europe/Berlin", 'MV_TIMEZONE="Europe/Berlin"'],
                         ids=["a blank before", "blanks around", "quoted"])
def test_a_value_is_read_as_systemd_reads_it_and_never_replaced(new, written):
    environment, timer = new.files
    environment.parent.mkdir(parents=True)
    environment.write_text(f"MV_DATA={new[1]['MV_DATA']}\n{written}\n", encoding="utf-8")
    before = environment.read_bytes()
    reply = register(new, TZ="UTC", MV_TIMEZONE="Asia/Seoul")
    assert reply.returncode == 0, reply.stderr
    assert environment.read_bytes() == before and calendar(timer) == "*-*-* 03:00:00 Europe/Berlin"

    environment.write_text(f"MV_DATA={new[1]['MV_DATA']}\n MV_TIMEZONE =\n", encoding="utf-8")
    register(new, TZ="UTC", MV_TIMEZONE="Asia/Seoul").check_returncode()
    assert environment.read_text(encoding="utf-8") == f"MV_DATA={new[1]['MV_DATA']}\nMV_TIMEZONE=Asia/Seoul\n"


@pytest.mark.parametrize("value", ["Asia/ Seoul", '"Asia/ Seoul"', "Asia/\tSeoul"])
def test_a_space_inside_a_name_is_not_removed(new, value):
    register(new, MV_TIMEZONE="Asia/Seoul").check_returncode()
    environment, timer = new.files
    environment.write_text(f"MV_DATA={new[1]['MV_DATA']}\nMV_TIMEZONE={value}\n", encoding="utf-8")
    before = environment.read_bytes(), timer.read_bytes()
    reply = register(new, MV_TIMEZONE="Asia/Seoul")
    assert reply.returncode == 2 and "알 수 없는 시간대 이름" in reply.stderr
    assert (environment.read_bytes(), timer.read_bytes()) == before


def test_a_machine_without_zone_data_is_told_so_and_no_name_is_called_unknown(new, tmp_path):
    (tmp_path / "bare").mkdir()
    (tmp_path / "bare/sitecustomize.py").write_text("import sys\nsys.modules['tzdata'] = None\n", encoding="utf-8")
    script(new[0] / ".team-backend/bin/python",
           f'#!/bin/sh\nPYTHONTZPATH= PYTHONPATH="{tmp_path}/bare" exec "{sys.executable}" "$@"\n')
    given = register(new, MV_TIMEZONE="Asia/Seoul")
    status, shown = register_at_terminal(new, [], TZ="UTC")
    for code, said in ((given.returncode, given.stderr), (status, shown)):
        assert code == 2 and "시간대 자료(tzdata)가 없어" in said and "알 수 없는" not in said and "입력하십시오" not in said
    assert not any(path.exists() for path in new.files)


def test_the_install_lock_and_renewed_certificate_use_the_service_zone(new):
    root, env, _ = new
    (root / "backend").mkdir()
    shutil.copy2(REPO / "backend/site_time.py", root / "backend/site_time.py")
    register(new, MV_TIMEZONE="Asia/Seoul").check_returncode()
    env.update(TZ="UTC", MV_TIMEZONE="America/New_York")
    seoul = timezone(timedelta(hours=9))
    before = datetime.now(seoul).replace(microsecond=0)
    subprocess.run(["bash", "-c", ". deploy/install-lock"], cwd=root, env=env, timeout=10, check=True)
    run(new, "self-signed-cert", "--renew").check_returncode()
    after = datetime.now(seoul)
    held = (root / ".team-install-lock.log").read_text().strip().partition("시작 ")[2]
    old, = (Path(env["MV_DATA"]) / "tls").glob("server.crt.*")
    assert before <= datetime.strptime(held, "%Y-%m-%d %H:%M:%S").replace(tzinfo=seoul) <= after
    assert before <= datetime.strptime(old.suffix, ".%Y%m%d-%H%M%S").replace(tzinfo=seoul) <= after


def test_the_installer_and_the_server_read_the_same_clock(new):
    root, env, _ = new
    said = subprocess.run(["bash", "deploy/site-zone", "--machine"], cwd=root, env=env, capture_output=True, text=True)
    clock = zone_name(_host(env.get("TZ")))
    if clock.startswith("UTC") and clock != "UTC":
        pytest.skip("the clock of this machine has no zone name")
    assert said.returncode == 0 and said.stdout.strip() == clock


# ---------- what is said about the backup ----------

# Stands in for the user service manager: it loads the timer file when it is told to, and answers from what it loaded.
MANAGER = """#!/bin/sh
unit="$HOME/.config/systemd/user/modu-team-backup.timer"
[ -e "$HOME/loaded" ] || cp "$unit" "$HOME/loaded" 2>/dev/null
case "$*" in
    *"enable --now modu-team.service"*)
        .team-backend/bin/python -c 'import os, socket
with socket.create_server(("127.0.0.1", int(os.environ["TEST_PORT"]))) as listener:
    listener.settimeout(10)
    listener.accept()[0].close()' </dev/null >/dev/null 2>&1 & ;;
    *"show modu-team.service -p ActiveState"*) echo active;;
    *daemon-reload*) [ -e "$HOME/reload-fails" ] && exit 1; cp "$unit" "$HOME/loaded";;
    *"show modu-team-backup.timer"*)
        if [ -e "$HOME/answer" ]; then cat "$HOME/answer"; exit 0; fi
        at=$(sed -n 's/^OnCalendar=//p' "$HOME/loaded")
        echo "NextElapseUSecRealtime=Fri 2026-12-25 03:00:00 KST"
        echo "TimersCalendar={ OnCalendar=$at ; next_elapse=Fri 2026-12-25 03:00:00 KST }"
        echo LoadState=loaded
        echo ActiveState=active;;
esac
exit 0
"""
AT_THREE = "매일 예약 백업을 현장 시간대(Asia/Seoul) 03시에 실행합니다. 다음 실행: 2026-12-25 03:00."
SERVER_CLOCK = "매일 예약 백업은 현장 시간대가 아니라 서버 시계의 03시에 실행합니다."
ENABLE = "systemctl --user enable --now modu-team-backup.timer"


def answer(load="loaded", active="active", next_run="Fri 2026-12-25 03:00:00 KST", at="*-*-* 03:00:00 Asia/Seoul"):
    calendars = f"TimersCalendar={{ OnCalendar={at} ; next_elapse={next_run} }}\n" if at else ""
    return f"NextElapseUSecRealtime={next_run}\n{calendars}LoadState={load}\nActiveState={active}\n"


# ---------- deploy/upgrade ----------

@pytest.fixture
def old(installation):  # noqa: F811
    """An installation that never learned its zone, with the timer an earlier release wrote, and the next release."""
    home = Path(installation.env["HOME"])
    installation.environment = home / ".config/modu-team/env"
    installation.timer = home / ".config/systemd/user/modu-team-backup.timer"
    installation.timer.parent.mkdir(parents=True)
    shutil.copy2(REPO / "deploy/modu-team-backup.timer", installation.timer)
    script(Path(installation.env["PATH"].partition(":")[0]) / "systemctl", MANAGER)
    installation.env.update(TZ="UTC", MV_UPGRADE_START_WAIT="0")
    installation.next = installation.release("deploy/install", "#!/bin/sh\nexit 0 # new\n")
    return installation


def test_an_upgrade_without_a_terminal_leaves_an_empty_value_and_says_so_at_its_end(old):
    before = old.environment.read_bytes()
    done = upgrade(old, old.next, check=False)
    assert done.returncode == 0, done.stderr
    said = done.stdout.splitlines()
    assert old.head() == old.next and LEFT_EMPTY in said and "실행합니다" not in "".join(said[:said.index(LEFT_EMPTY)])
    after = said[said.index(LEFT_EMPTY) + 1:]
    assert after[0].startswith(SERVER_CLOCK) and "deploy/install-service를 다시 실행" in after[1] and len(after) == 2
    assert old.environment.read_bytes() == before and calendar(old.timer) == "*-*-* 03:00:00"


def test_backup_choices_show_the_site_time_and_keep_the_utc_archive_name(old):
    old.environment.write_text(old.environment.read_text(encoding="utf-8") + "MV_TIMEZONE=Asia/Seoul\n", encoding="utf-8")
    folder = old.data / "backups"
    folder.mkdir(exist_ok=True)
    archive = "20261223T210800Z-123456789abc-abcdef01.tar.gz"
    (folder / archive).touch()
    done = old.run("deploy/upgrade", "--return", old.checkout, old.checkout / "deploy/teamctl", check=False)
    assert done.returncode == 1
    assert "2026-12-24 06:08:00 (UTC+0900) · 이전 버전 123456789abc" in done.stderr
    assert f"--from-backup {archive} " in done.stderr


def test_upgrade_names_a_misspelled_zone_instead_of_prescribing_tzdata(old):
    old.environment.write_text(old.environment.read_text(encoding="utf-8") + "MV_TIMEZONE=Asia/Seoull\n", encoding="utf-8")
    before = old.environment.read_bytes()
    done = upgrade(old, old.next, check=False)
    assert done.returncode == 0, done.stderr
    assert "알 수 없는 시간대 이름입니다: Asia/Seoull" in done.stderr
    assert "서비스 환경 파일의 MV_TIMEZONE을 고친 뒤" in done.stderr
    assert "tzdata 패키지를 설치" not in done.stdout + done.stderr
    assert SERVER_CLOCK in done.stdout and old.environment.read_bytes() == before
    assert calendar(old.timer) == "*-*-* 03:00:00"


def test_an_upgrade_at_a_terminal_asks_before_the_service_stops(old):
    old.environment.write_text(old.environment.read_text(encoding="utf-8") + "MV_TIMEZONE=\n", encoding="utf-8")
    command = ["/bin/bash", str(REPO / "deploy/upgrade"), str(old.checkout), str(old.checkout / "deploy/teamctl"), old.next]
    status, shown = at_terminal(command, old.checkout, old.env, ["Asia/Seul", ""])
    assert status == 0, shown
    assert shown.count(QUESTION.format("Asia/Seoul")) == 2 and shown.index("입력하십시오") < shown.index("Stopping team service")
    assert zone_of(old.environment) == "Asia/Seoul" and calendar(old.timer) == "*-*-* 03:00:00 Asia/Seoul"
    assert AT_THREE in shown and "정해지지 않아" not in shown


@pytest.mark.parametrize("written,after", [
    ("*-*-* 03:00:00", "*-*-* 03:00:00 Asia/Seoul"), ("*-*-* 22:30:00", "*-*-* 22:30:00"),
], ids=["the installer's time", "a time somebody chose"])
def test_an_upgrade_moves_the_installed_backup_time_to_the_zone_of_the_site(old, written, after):
    old.environment.write_text(old.environment.read_text(encoding="utf-8") + "MV_TIMEZONE=Asia/Seoul\n", encoding="utf-8")
    before = old.environment.read_bytes()
    old.timer.write_text(old.timer.read_text(encoding="utf-8").replace("*-*-* 03:00:00", written), encoding="utf-8")
    done = upgrade(old, old.next, check=False)
    assert done.returncode == 0, done.stderr
    assert calendar(old.timer) == after and (AT_THREE in done.stdout) == (written != after)
    assert ("따로 정한 일정(*-*-* 22:30:00)" in done.stdout) == (written == after)
    assert old.environment.read_bytes() == before and "정해지지 않아" not in done.stdout


@pytest.mark.parametrize("shown,said,warned", [
    (answer(at="*-*-* 04:30:00 Asia/Seoul", next_run="Fri 2026-12-25 04:30:00 KST"),
     "따로 정한 일정(*-*-* 04:30:00 Asia/Seoul)을 따릅니다. 다음 실행: 2026-12-25 04:30(Asia/Seoul)", ""),
    (answer(active="inactive", next_run=""), "", "타이머가 꺼져 있어 매일 백업이 실행되지 않습니다"),
    (answer(load="bad-setting", active="inactive", next_run="", at=""), "", "타이머를 불러오지 못해 매일 백업이 실행되지 않습니다"),
], ids=["a drop-in with another time", "a stopped timer", "a refused unit"])
def test_an_upgrade_says_of_the_backup_only_what_the_service_manager_answers(old, shown, said, warned):
    old.environment.write_text(old.environment.read_text(encoding="utf-8") + "MV_TIMEZONE=Asia/Seoul\n", encoding="utf-8")
    (Path(old.env["HOME"]) / "answer").write_text(shown, encoding="utf-8")
    done = upgrade(old, old.next, check=False)
    assert done.returncode == 0, done.stderr
    assert calendar(old.timer) == "*-*-* 03:00:00 Asia/Seoul" and "03시에 실행합니다" not in done.stdout
    assert said in done.stdout and warned in done.stderr
    assert (ENABLE in done.stderr) == bool(warned) == ("다음 실행" not in done.stdout)


def test_a_reload_that_fails_is_said_and_the_backup_is_not_promised_at_the_new_time(old):
    old.environment.write_text(old.environment.read_text(encoding="utf-8") + "MV_TIMEZONE=Asia/Seoul\n", encoding="utf-8")
    (Path(old.env["HOME"]) / "reload-fails").touch()
    done = upgrade(old, old.next, check=False)
    assert done.returncode == 0, done.stderr
    assert calendar(old.timer) == "*-*-* 03:00:00 Asia/Seoul"
    assert "다시 읽지 못했습니다. 다음 명령을 실행하십시오: systemctl --user daemon-reload" in done.stderr
    assert AT_THREE not in done.stdout and SERVER_CLOCK in done.stdout


@pytest.mark.parametrize("shown,said", [
    (None, AT_THREE), (answer(active="inactive", next_run=""), ENABLE), (answer(next_run=""), "restart modu-team-backup.timer"),
    (answer(load="not-found", active="inactive", next_run="", at=""), ENABLE), ("", "상태를 확인하지 못했습니다"),
    (answer(at="*-*-* 03:00:00"), SERVER_CLOCK),
], ids=["as installed", "stopped", "no next run", "not there", "no answer", "without a zone"])
def test_the_installer_says_of_the_backup_only_what_the_service_manager_answers(new, shown, said):
    root, env, tmp = new
    script(tmp / "bin/systemctl", MANAGER.replace("$HOME/.config", "$XDG_CONFIG_HOME"))
    if shown is not None:
        (Path(env["HOME"]) / "answer").write_text(shown, encoding="utf-8")
    port = free_port()
    reply = run(new, "install-service", "--port", port, "--self-signed",
                extra={"MV_TIMEZONE": "Asia/Seoul", "TEST_PORT": port})
    assert reply.returncode == 0, reply.stderr
    assert "서버가 응답합니다." in reply.stdout
    assert said in reply.stdout + reply.stderr
    assert (AT_THREE in reply.stdout) == (shown is None)


# ---------- the container and the offline bundle ----------

@pytest.fixture
def bundle(tmp_path):
    root = tmp_path / "installed"
    for name in ("offline/start", "site-zone", "require-data", "prepared.py"):
        (root / "deploy" / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / "deploy" / name, root / "deploy" / name)
    script(root / "deploy/run", '#!/bin/sh\necho "serving in $MV_TIMEZONE"\n')
    script(root / ".team-backend/bin/python", f'#!/bin/sh\n[ "$1" = -m ] && exit 0\nexec "{sys.executable}" "$@"\n')
    (root / ".offline-device").write_text("cpu\n")
    (root / ".offline-weights").mkdir()
    (tmp_path / "data/accounts").mkdir(parents=True)
    from backend.tests.prepared_installation import prepare
    prepare(tmp_path / "data")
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
    assert ".env 파일에 MV_TIMEZONE=Asia/Seoul처럼" in refused.stderr and "모든 docker compose 명령" in refused.stderr
    passed = config(MV_TIMEZONE="Asia/Seoul")
    assert passed.returncode == 0 and "MV_TIMEZONE: Asia/Seoul" in passed.stdout, passed.stderr


BESIDE_THE_BUNDLE = """
FROM {base}
COPY --from=ghcr.io/astral-sh/uv:{uv} /uv /usr/local/bin/uv
COPY . /opt/modu
WORKDIR /opt/modu
RUN UV_PYTHON_INSTALL_DIR=/opt/python uv venv --python {python} .team-backend
RUN install -d -o 10001 -g 10001 /data/accounts && install -o 10001 -g 10001 -m 600 fixture/accounts/accounts.sqlite /data/accounts/
USER 10001:10001
ENTRYPOINT ["deploy/offline/start"]
"""


@pytest.mark.skipif(not os.environ.get("GITHUB_ACTIONS"), reason="builds an image from the network: hosted machines only")
def test_the_image_knows_the_zone_and_starts_only_with_one(tmp_path):
    """The system part of the real Dockerfile, the kind of Python the bundle carries, and the real start script. The
    packages of the product and its server are not in it: that needs the bundle."""
    build = (REPO / "deploy/offline/build").read_text(encoding="utf-8")
    versions = {name: re.search(rf"(?m)^{name}_version=(\S+)$", build)[1] for name in ("uv", "python")}
    context, tag = tmp_path / "context", f"mv-test-{os.getpid()}"
    for name in ("offline/start", "site-zone", "require-data", "prepared.py"):
        (context / "deploy" / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / "deploy" / name, context / "deploy" / name)
    script(context / "deploy/run", '#!/bin/sh\nexec .team-backend/bin/python -c "import datetime, os, zoneinfo\n'
           "print(datetime.datetime(2026, 12, 24, 3, tzinfo=zoneinfo.ZoneInfo(os.environ['MV_TIMEZONE'])).isoformat())\"\n")
    from backend.tests.prepared_installation import prepare
    prepare(context / "fixture")
    (context / ".offline-device").write_text("cpu\n")
    (context / ".offline-weights").mkdir()
    (context / ".offline-weights/.keep").touch()
    system = (REPO / "deploy/offline/Dockerfile").read_text(encoding="utf-8").partition("\nARG DEVICE")[0]

    def docker(*arguments, **options):
        return subprocess.run(["docker", *arguments], capture_output=True, text=True, timeout=600, **options)

    try:
        for name, text in (("system", system), ("probe", BESIDE_THE_BUNDLE.format(base=f"{tag}-system", **versions))):
            built = docker("build", "-t", f"{tag}-{name}", "-f", "-", str(context), input=text)
            assert built.returncode == 0, built.stderr[-3000:]
        shown = docker("run", "--rm", "-e", "MV_TIMEZONE=Asia/Seoul", f"{tag}-probe")
        assert shown.returncode == 0 and shown.stdout.splitlines()[-1] == "2026-12-24T03:00:00+09:00", shown.stderr
        refused = docker("run", "--rm", f"{tag}-probe")
        assert refused.returncode == 2 and "MV_TIMEZONE=Asia/Seoul" in refused.stderr, refused.stderr
    finally:
        docker("image", "rm", "-f", f"{tag}-probe", f"{tag}-system")
