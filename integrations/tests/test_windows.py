"""Portable policy tests and native checks for the Windows line PC."""
import asyncio
import contextlib
import io
import logging
import os
from pathlib import Path, PureWindowsPath
import queue
import socket
import subprocess
import time
import threading
from types import SimpleNamespace

import pytest

import collector
import doctor
import gateway
import line_platform as platform
import sources
import windows_service as host
from linesim import HeldTrigger, shared_for_reading
from modu_line import Decision
from refusals import PHOTO, Refusals, send_again

native = pytest.mark.skipif(os.name != "nt", reason="requires Windows")


def fake_acl(*services):
    def query(script, MODU_ACL_PATH):
        desc = {"owner": platform.ADMINISTRATORS,
                "entries": [f"AccessAllowed,{sid},1245631" for sid in services]}
        return [desc] * (len(Path(MODU_ACL_PATH).parents) + 1)
    return query


def test_windows_drive_resolution(monkeypatch):
    monkeypatch.setattr(platform, "WINDOWS", True)
    monkeypatch.setattr(platform, "Path", PureWindowsPath)
    monkeypatch.setenv("PROGRAMDATA", r"D:\공용 폴더")
    assert platform.config_dir() == PureWindowsPath(r"D:\공용 폴더\modu-line")
    monkeypatch.setenv("PROGRAMDATA", r"D:relative")
    with pytest.raises(ValueError):
        platform.config_dir()


def test_configuration_and_utf8_paths(tmp_path, monkeypatch):
    folder = tmp_path / "한글 폴더"
    monkeypatch.setattr(platform, "WINDOWS", True)
    monkeypatch.setenv("PROGRAMDATA", str(folder))
    cfg = folder / "modu-line"
    cfg.mkdir(parents=True)
    ctx = doctor.Context(cfg / "site.toml")
    assert ctx.key_file == cfg / "key.env" and ctx.camera_env == cfg / "camera.env"
    assert doctor.Context(ctx.site_path, key_file=folder / "other").camera_env == folder / "camera.env"
    monkeypatch.setenv("PROGRAMDATA", "relative")
    with pytest.raises(ValueError):
        platform.config_dir()
    ctx.key_file.write_bytes("MODU_LINE_KEY=한글 시험\r\n".encode("utf-8"))
    monkeypatch.setattr(platform, "_powershell", fake_acl(platform.GATEWAY))
    assert doctor.key_file_check(ctx)[0] == "pass"
    assert ctx.key == "한글 시험"
    spool = cfg / "스풀 폴더"
    gateway.SpoolFrames(spool).startup()
    assert collector.Spool(spool).armed() is None


@pytest.mark.parametrize("entries, allowed", [
    ([f"AccessAllowed,{platform.GATEWAY},1", "AccessAllowed,S-1-5-32-544,2032127"], True),
    ([f"AccessAllowed,{platform.GATEWAY},1", "AccessAllowed,S-1-1-0,1"], False),
    ([f"AccessAllowed,{platform.GATEWAY},1", "AccessAllowedCallback,S-1-5-19,1"], False),
    (["AccessAllowed,S-1-5-32-544,1"], False),
    ([f"AccessAllowed,{platform.GATEWAY},2"], False),
    ([], False),
])
def test_dacl_allow_list(entries, allowed):
    assert platform._private_acl(entries) is allowed


def test_acl_error_blocks_both_readers(tmp_path, monkeypatch):
    monkeypatch.setattr(platform, "WINDOWS", True)

    def fail(*args, **kwargs):
        raise OSError()

    monkeypatch.setattr(platform, "_powershell", fail)
    monkeypatch.setattr(doctor, "read_env_file", lambda path: pytest.fail("read before ACL check"))
    for role, name in (("gateway", "key.env"), ("collector", "camera.env")):
        path = tmp_path / name
        path.touch()
        assert doctor._secret_file(path, name, "")[0]
        with pytest.raises(PermissionError):
            host.load_environment(role, tmp_path)


def test_request_publish_retries_only_sharing_errors(tmp_path, monkeypatch):
    monkeypatch.setattr(platform, "WINDOWS", True)
    calls = []

    def replace(source, target):
        calls.append(target)
        if len(calls) == 1:
            error = PermissionError()
            error.winerror = 32
            raise error

    monkeypatch.setattr(os, "replace", replace)
    platform.replace_file(tmp_path / "a", tmp_path / "b")
    assert calls == [tmp_path / "b"] * 2


@pytest.mark.parametrize("code, waits", [(5, True), (32, True), (19, False), (None, False)])
def test_a_file_in_use_is_waited_for_no_longer_than_the_spool_lock(tmp_path, monkeypatch, code, waits):
    """Windows error 19 is a write-protected disk; no Windows code at all is every refusal on Linux."""
    now, pauses, tries = [100.0], [], []

    def sleep(seconds):
        pauses.append(seconds)
        now[0] += seconds

    def replace(source, target):
        tries.append(now[0])
        error = PermissionError(13, "Access is denied", str(source), None, str(target))
        if code:
            error.winerror = code
        raise error

    monkeypatch.setattr(platform, "time", SimpleNamespace(monotonic=lambda: now[0], sleep=sleep))
    monkeypatch.setattr(os, "replace", replace)
    with pytest.raises(PermissionError):
        platform.replace_file(tmp_path / "a", tmp_path / "b")
    if waits:
        assert pauses[:5] == [.001, .002, .004, .008, .01] and max(pauses) == .01
        assert sum(pauses) == pytest.approx(platform.LOCK_SECONDS) == .1 and len(tries) == len(pauses) + 1
    else:
        assert pauses == [] and len(tries) == 1


@pytest.mark.parametrize("role,name", [("gateway", "ModuLine"), ("collector", "ModuCollector")])
def test_boot_and_recovery_commands(role, name):
    python, script = r"C:\설치 경로\python.exe", r"C:\설치 경로\windows_service.py"
    create, recovery, flag = host.install_commands(role, python, script)
    assert create == ["sc.exe", "create", name, "binPath=", f'"{python}" -I -X utf8 "{script}" {role}',
                      "start=", "auto", "obj=", rf"NT SERVICE\{name}"]
    assert recovery[2] == name and recovery[-1].startswith("restart/")
    assert flag == ["sc.exe", "failureflag", name, "1"]


def test_doctor_service_state(monkeypatch):
    states = {"ModuLine": "Running", "ModuCollector": "Stopped"}
    monkeypatch.setattr(platform, "_powershell", lambda *args, **kwargs: states)
    assert platform.service_status(False)[0] == "pass"
    assert platform.service_status(True)[0] == "fail"
    states["ModuCollector"] = "Running"
    assert doctor.services_check(SimpleNamespace(camera_path="camera.toml"))[0] == "pass"


def test_windows_doctor_clock_spool_and_port(monkeypatch, tmp_path):
    monkeypatch.setattr(platform, "WINDOWS", True)
    query = fake_acl(platform.GATEWAY, platform.COLLECTOR)
    monkeypatch.setattr(platform, "_path_chain", lambda path: query(None, path))
    monkeypatch.setattr(doctor.shutil, "which", lambda name: pytest.fail(name))
    ctx = SimpleNamespace(now=lambda: 2_000_000_000, server_date=(2_000_000_000, 2_000_000_061),
                          config=SimpleNamespace(spool=str(tmp_path), status_file=None), camera=None)
    assert doctor.clock_check(ctx)[0] == "fail"
    assert doctor.spool_check(ctx)[0] == "pass"
    assert not list(tmp_path.iterdir())

    def blocked(*args):
        raise OSError(10013, "reserved")

    with monkeypatch.context() as patch:
        patch.setattr(socket.socket, "bind", blocked)
        patch.setattr(socket.socket, "setsockopt", lambda *_: pytest.fail("unsafe port reuse"))
        reason = doctor._bind_problem("localhost", 502, socket.SOCK_STREAM)
    assert "예약" in reason and "1024" not in reason


def test_status_error_across_drives(tmp_path, monkeypatch, caplog):
    blocked = tmp_path / "file"
    blocked.touch()
    item = collector.Collector(None, collector.Spool(tmp_path), trigger="hardware",
                               status_file=blocked / "status.json", config_dir=tmp_path)

    def different_drive(*args):
        raise ValueError("different drives")

    with monkeypatch.context() as patch:
        patch.setattr(os.path, "relpath", different_drive)
        item.write_status(force=True)
    assert "status.json" in caplog.messages[-1] and str(tmp_path) not in caplog.messages[-1]


def test_service_stop_drains_in_flight_inspection(monkeypatch):
    stop, started, release, done = (threading.Event() for _ in range(4))
    link = HeldTrigger()

    def inspect(part):
        started.set()
        release.wait(5)
        done.set()

    async def main(config, power=None, commissioning=None):
        assert commissioning is None
        await gateway.serve(link, config, inspect)

    async def run():
        task = asyncio.create_task(gateway.run(SimpleNamespace(mode="test", poll=.01, watchdog=1, deadline=4), stop))
        try:
            assert await asyncio.to_thread(started.wait, 2)
            stop.set()
            async with asyncio.timeout(2):
                while link.frames[-1] != gateway.INITIAL:
                    await asyncio.sleep(.01)
            assert not done.is_set() and not task.done()
        finally:
            release.set()
            await asyncio.wait_for(task, 2)
        assert done.is_set() and link.frames[-1] == gateway.INITIAL

    monkeypatch.setattr(gateway, "main", main)
    asyncio.run(run())


def test_collector_service_stop_without_signal_registration(tmp_path, monkeypatch):
    stop = threading.Event()
    stop.set()
    closed = []
    monkeypatch.setattr(collector, "open_source", lambda _: SimpleNamespace(close=lambda: closed.append(True)))
    monkeypatch.setattr(collector, "load", lambda _: {"camera": {"kind": "rtsp", "settle_s": .5}, "spool": str(tmp_path)})
    collector.main(tmp_path / "camera.toml", stop)
    assert closed == [True]


def test_decoder_uses_two_standard_pipes_for_windows(monkeypatch):
    monkeypatch.setattr(collector, "WINDOWS", True)
    monkeypatch.setattr(sources, "WINDOWS", True)
    camera = {"kind": "uvc", "device": "검사 카메라", "ffmpeg": "영상 도구.exe", "input_format": "yuyv422"}
    src = collector.open_source(camera)

    def start(argv, **kwargs):
        assert "pass_fds" not in kwargs
        assert argv[0] == camera["ffmpeg"] and argv[-1] == "pipe:1"
        assert "dshow" in argv and "video=검사 카메라" in argv and "-pixel_format" in argv
        assert argv[argv.index("-stats_enc_post") + 1] == "pipe:2"
        return SimpleNamespace(stdout=io.BytesIO(b"\xff\xd8frame\xff\xd9"), stderr=io.BytesIO(b"0 5 1/2\r\n"))

    monkeypatch.setattr(subprocess, "Popen", start)
    src.open()
    assert src.next(2).device_seconds == 2.5
    src.reader.join(2)


def test_genicam_commands_and_eof():
    messages = queue.SimpleQueue()
    reader, writer = os.pipe()
    try:
        os.write(writer, b"trigger\ncheck\n")
        os.close(writer)
        sources._commands(reader, messages)
        assert [messages.get_nowait() for _ in range(3)] == [b"trigger", b"check", b"stop"]
    finally:
        os.close(reader)


@native
def test_sharing_violation_keeps_previous_request(tmp_path):
    target, source = tmp_path / "armed.json", tmp_path / "temporary"
    target.write_bytes(b"old")
    source.write_bytes(b"new")
    with target.open("rb") as reader, pytest.raises(PermissionError):
        platform.replace_file(source, target)
    assert reader.closed and target.read_bytes() == b"old"
    platform.replace_file(source, target)
    assert target.read_bytes() == b"new"


@native
def test_a_refusal_that_is_no_collision_fails_at_once(tmp_path):
    begun = time.monotonic()
    with pytest.raises(FileNotFoundError):
        platform.replace_file(tmp_path / "missing", tmp_path / "armed.json")
    assert time.monotonic() - begun < platform.LOCK_SECONDS


def test_a_lock_file_that_cannot_be_opened_for_another_reason_is_an_error(tmp_path):
    with pytest.raises(FileNotFoundError), platform.spool_lock(tmp_path / "missing", .1):
        pass


@native
def test_a_lock_file_without_the_right_to_write_is_an_error_at_once(tmp_path):
    lock = tmp_path / platform.SPOOL_LOCK
    lock.touch()
    lock.chmod(0o400)   # write-protected: Windows error 5, where a file in use is 32
    try:
        begun = time.monotonic()
        with pytest.raises(PermissionError) as refused, platform.spool_lock(tmp_path, 5):
            pass
        assert time.monotonic() - begun < 2 and not platform.sharing_error(refused.value)
        with shared_for_reading(lock), pytest.raises(PermissionError), platform.spool_lock(tmp_path, 5):
            pass   # in use as well: the missing right comes first
    finally:
        lock.chmod(0o600)


@native
def test_a_lock_file_in_use_is_a_lock_not_obtained(tmp_path):
    lock = tmp_path / platform.SPOOL_LOCK
    lock.touch()
    with shared_for_reading(lock):
        begun = time.monotonic()
        with platform.spool_lock(tmp_path, .1) as held:
            assert not held
        assert .1 <= time.monotonic() - begun
    reader = shared_for_reading(lock)
    reader.__enter__()
    threading.Timer(.03, reader.__exit__, (None, None, None)).start()
    with platform.spool_lock(tmp_path, 5) as held:
        assert held
    with lock.open("rb"), platform.spool_lock(tmp_path, .1) as held:   # a reader that shares writing does no harm
        assert held


@native
def test_native_acl_and_service_query(tmp_path):
    from test_doctor import secret_permissions
    path = tmp_path / "시험 폴더.env"
    path.touch()
    secret_permissions(path, 0o600)
    assert platform.private_file(path)
    secret_permissions(path, 0o644)
    assert not platform.private_file(path)
    assert "ModuCollector=" in platform.service_status(True)[1]


@native
def test_windows_powershell_accepts_service_scripts():
    for path in (Path(__file__).resolve().parents[1] / "windows").glob("*.ps1"):
        subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                        "$ErrorActionPreference='Stop'; [void][scriptblock]::Create([IO.File]::ReadAllText($env:SCRIPT))"],
                       env={**os.environ, "SCRIPT": str(path)}, check=True)


@pytest.mark.parametrize("control,event", [(1, 0), (5, 0), (15, 0), (None, 0), (13, 4), (13, 6), (13, 7), (13, 18)])
def test_service_dispatcher_reports_shutdown_or_start_failure(control, event, monkeypatch):
    """Drive the Python callbacks, without claiming to exercise the Windows ABI."""
    states = []
    result = []
    callbacks = []
    lines, written = [], []

    class Slow(logging.Handler):
        def emit(self, record):
            time.sleep(.002)
            if record.name == "test":
                lines.append(record.getMessage())
    monkeypatch.setattr(logging.getLogger(), "handlers", [gateway.LogQueue([Slow()])])

    def register(name, handler, context):
        callbacks.append(handler)
        return 1

    def report(handle, pointer):
        status = pointer._obj
        states.append((status.state, status.error))
        if status.state == 1:
            written.extend(lines)
        if status.state == 4:
            assert callbacks[0](control, event, None, None) == 0
        return 1

    def dispatch(entries):
        entries[0].main(0, None)
        return 1

    def run(role, ready, stop, commissioning=None):
        assert commissioning is None  # no start arguments: production
        for number in range(100):
            logging.getLogger("test").warning("%d", number)
        if control is None:
            raise PermissionError()
        ready.set()
        if stop.wait(3):
            result.append((role, stop.power.is_set()))

    api = SimpleNamespace(RegisterServiceCtrlHandlerExW=register, SetServiceStatus=report,
                          StartServiceCtrlDispatcherW=dispatch)
    monkeypatch.setattr(host.ct, "WinDLL", lambda *a, **kw: api, raising=False)
    monkeypatch.setattr(host.ct, "WINFUNCTYPE", host.ct.CFUNCTYPE, raising=False)
    monkeypatch.setattr(host, "run_program", run)
    host.dispatch("gateway")
    assert states[0] == (2, 0)
    assert written == [str(number) for number in range(100)]   # the log is whole before the service says it stopped
    if control is None:
        assert (4, 0) not in states and states[-1] == (1, 1067)
    else:
        assert result == [("gateway", control == 13)]
        assert (4, 0) in states and states[-1] == (1, 1067 if control == 13 else 0)


@pytest.mark.parametrize("role,timeout", [("gateway", 600000), ("collector", 60000)])
def test_preshutdown_timeout_and_handle_cleanup(monkeypatch, role, timeout):
    from unittest.mock import Mock

    api = Mock()
    api.OpenSCManagerW.return_value = 10
    api.OpenServiceW.return_value = 20
    monkeypatch.setattr(host.ct, "WinDLL", lambda *a, **kw: api, raising=False)
    host.configure_preshutdown(role)
    service, level, info = api.ChangeServiceConfig2W.call_args.args
    assert service == 20 and level == 7 and info._obj.value == timeout
    assert [call.args[0] for call in api.CloseServiceHandle.call_args_list] == [20, 10]


def test_service_identities_are_distinct_and_not_interchangeable():
    assert platform.service_sid("TrustedInstaller") == (
        "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464")
    assert platform.GATEWAY != platform.COLLECTOR
    for sid in (platform.COLLECTOR, "S-1-5-19"):
        assert not platform._private_acl([f"AccessAllowed,{sid},2147483648"])
    assert platform._private_acl([f"AccessAllowed,{platform.GATEWAY},-2147483648"])
    assert platform._private_acl([f"AccessAllowed,{platform.GATEWAY},268435456"])


@pytest.mark.parametrize("level", [0, 1, -1])
def test_foreign_owner_blocks_secret_and_program_even_with_safe_dacl(tmp_path, monkeypatch, level):
    monkeypatch.setattr(platform, "WINDOWS", True)
    path = tmp_path / "key.env"
    chain = fake_acl(platform.GATEWAY)(None, path)
    chain[level] = {**chain[level], "owner": "S-1-5-11"}
    monkeypatch.setattr(platform, "_powershell", lambda *a, **kw: chain)
    monkeypatch.setattr(platform, "_path_chain", lambda _: chain)
    assert not platform.private_file(path)
    assert not platform.protected(path)


@pytest.mark.parametrize("mask, safe", [(4, True), (2, True), (64, False), (65536, False),
                                         (262144, False), (524288, False), (268435456, False)])
def test_programdata_allows_siblings_but_not_replacement(mask, safe):
    item = {"owner": platform.SYSTEM, "entries": [f"AccessAllowed,S-1-5-32-545,{mask}"]}
    assert platform._safe(item, ancestor=True) is safe
    assert not platform._safe(item)


@pytest.mark.parametrize("unsafe", ["producer.cti", "ffmpeg.exe", "camera", "spool", "inspected"])
def test_service_refuses_untrusted_input_before_ready(tmp_path, monkeypatch, unsafe):
    monkeypatch.setattr(platform, "WINDOWS", True)
    monkeypatch.setattr(platform, "fast_startup", lambda: False)
    monkeypatch.setattr(host, "config_dir", lambda: tmp_path)
    monkeypatch.setattr(host, "load_environment", lambda *a: pytest.fail("read secrets"))
    monkeypatch.setattr(host, "RotatingFileHandler", lambda *a, **kw: None)
    monkeypatch.setattr(host.logging, "basicConfig", lambda **kw: None)
    (tmp_path / "state").mkdir()
    spool = tmp_path / "spool"
    (spool / "inspected").mkdir(parents=True)
    kind = "genicam" if unsafe == "producer.cti" else "rtsp"
    name, field = ("producer.cti", "producer") if kind == "genicam" else ("ffmpeg.exe", "ffmpeg")
    program = tmp_path / "camera" / name
    program.parent.mkdir()
    program.touch()
    (tmp_path / "site.toml").write_text("inference_url='https://localhost/infer'", encoding="utf-8")
    (tmp_path / "camera.toml").write_text(
        f"spool='{spool}'\n[camera]\nkind='{kind}'\n{field}='{program}'\n"
        + ("settle_s=0.5\n" if kind == "rtsp" else ""), encoding="utf-8-sig")
    assert collector.load(tmp_path / "camera.toml")["camera"]["kind"] == kind

    def query(path):
        chain = fake_acl(platform.GATEWAY, platform.COLLECTOR)(None, path)
        if path.name == unsafe:
            chain[0] = {**chain[0], "entries": chain[0]["entries"] + ["AccessAllowed,S-1-5-11,2"]}
        return chain

    monkeypatch.setattr(platform, "_path_chain", query)
    ready = threading.Event()
    with pytest.raises(PermissionError):
        host.run_program("collector", ready, threading.Event())
    assert not ready.is_set()


def test_gateway_bom_and_cold_boot_preflight(tmp_path, monkeypatch, capsys):
    site = tmp_path / "site.toml"
    site.write_text(f"mode='modbus-server'\nhost='localhost'\nport=1502\n"
                    f"inference_url='https://localhost/infer'\nspool='{tmp_path}'", encoding="utf-8-sig")
    assert gateway.load(site).spool == str(tmp_path)
    monkeypatch.setattr(platform, "WINDOWS", True)
    monkeypatch.setattr(platform, "fast_startup", lambda: True)
    monkeypatch.setattr(doctor, "run", lambda *a, **kw: pytest.fail("probed before boot check"))
    assert doctor.main([str(site), "--before-start"]) == 1
    assert "빠른 시작" in capsys.readouterr().out
    with pytest.raises(PermissionError, match="빠른 시작"):
        host.run_program("gateway", threading.Event(), threading.Event())


def test_power_transition_invalidates_pending_verdict_and_restarts_not_ready(monkeypatch, tmp_path):
    from contextlib import asynccontextmanager
    power = threading.Event()
    writes = []

    class Link:
        async def read(self):
            assert writes == [gateway.INITIAL]
            power.set()
            return 7, 9, 1, 1, 1, 3, 3

        async def write(self, words):
            writes.append(words)

    @asynccontextmanager
    async def opened(config):
        yield Link()

    async def run():
        config = gateway.Config("modbus-server", "localhost", 1502, "https://localhost/infer", spool=str(tmp_path))
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(gateway.main(config, power), 2)
        with pytest.raises(asyncio.CancelledError):
            await gateway.PowerGuard(Link(), power).write([7, 0, 1])
        assert writes == [gateway.INITIAL, gateway.INITIAL]

    monkeypatch.setattr(gateway, "WINDOWS", True)
    monkeypatch.setattr(gateway, "open_link", opened)
    monkeypatch.setenv("MODU_LINE_KEY", "fixture")
    asyncio.run(run())


def test_failed_close_counts_one_recheck_only():
    health = gateway.Health(None, "test")
    link = HeldTrigger()

    class Inspect:
        def __call__(self, part):
            return Decision("합격", [], [], "a" * 32)

        def close(self, part):
            error = PermissionError()
            error.winerror = 32
            raise error

    config = SimpleNamespace(mode="test", poll=.01, watchdog=1, deadline=4)

    async def run():
        with pytest.raises(PermissionError):
            await asyncio.wait_for(gateway.serve(link, config, Inspect(), health=health), 2)

    asyncio.run(run())
    assert link.frames[-1] == gateway.INITIAL
    assert [health.data[key] for key in ("parts", "passes", "rechecks")] == [1, 0, 1]


@pytest.mark.parametrize("kind", ["rtsp", "onvif"])
def test_decoder_private_input_and_diagnostics(kind, monkeypatch):
    monkeypatch.setattr(sources, "WINDOWS", True)
    monkeypatch.setenv("MODU_CAMERA_PASSWORD", "p@ss")
    monkeypatch.setenv("FFREPORT", "file=log")
    url = "rtsp://localhost/camera?session=private"
    monkeypatch.setattr(collector, "onvif_stream_uri", lambda *a: url)
    source = collector.open_source(dict(kind=kind, url=url, host="localhost", user="fixture"))
    payloads = []

    class Pipe(io.BytesIO):
        def close(self):
            payloads.append(self.getvalue())
            super().close()

    def start(argv, **kwargs):
        assert argv[argv.index("-loglevel") + 1] == "error"
        assert argv[argv.index("-i") + 1] == "pipe:0"
        assert not any(text in str(argv) for text in ("private", "p@ss", "p%40ss", "rtsp://"))
        assert kwargs["stdin"] is subprocess.PIPE
        assert "FFREPORT" not in kwargs["env"] and "MODU_CAMERA_PASSWORD" not in kwargs["env"]
        errors = b"0 5 1/2\r\nrefused rtsp://fixture:p%40ss@localhost/camera?session=private p@ss"
        return SimpleNamespace(stdin=Pipe(), stdout=io.BytesIO(b"\xff\xd8data\xff\xd9"), stderr=io.BytesIO(errors))

    monkeypatch.setattr(subprocess, "Popen", start)
    source.open()
    assert source.next(2).device_seconds == 2.5
    with pytest.raises(sources.CameraLost, match="refused") as error:
        source.next(2)
    assert not any(text in str(error.value) for text in ("p@ss", "p%40ss", "private"))
    assert b"file 'rtsp://fixture:p%40ss@localhost/camera?session=private'" in payloads[0]
    assert b"option rtsp_transport tcp" in payloads[0]
    with pytest.raises(ValueError):
        sources.with_credentials("http://localhost", "fixture", "p@ss")


@native
def test_native_frame_acl_checked_at_read_time(tmp_path):
    from test_doctor import secret_permissions
    path = tmp_path / "사진.jpg"
    path.write_bytes(b"frame")
    secret_permissions(path, 0o600)
    assert platform.read_frame(path) == b"frame"
    subprocess.run(["icacls", str(path), "/grant", "*S-1-5-11:M"], check=True)
    with pytest.raises(PermissionError):
        platform.read_frame(path)


@native
def test_native_junction_cannot_redirect_a_spool(tmp_path):
    target = tmp_path / "real"
    target.mkdir()
    junction = tmp_path / "redirected"
    subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(junction), str(target)], check=True)
    try:
        assert platform.protected(target)
        assert not platform.protected(junction)
    finally:
        junction.rmdir()



def test_delayed_power_notification_still_invalidates_the_session(monkeypatch):
    samples = iter((500, 500, 501))
    monkeypatch.setattr(platform.PowerSession, "sleep_time", lambda self: next(samples))
    event = threading.Event()
    session = platform.PowerSession(event)
    assert not session.is_set()
    assert session.is_set() and event.is_set()
    assert session.is_set()


@native
def test_native_power_clock_stable_when_awake():
    session = platform.PowerSession(threading.Event())
    assert not any(session.is_set() for _ in range(100))


def test_inherit_only_ace_cannot_grant_spool_access_to_another_account(tmp_path):
    desc = fake_acl(platform.GATEWAY, platform.COLLECTOR)(None, tmp_path)[0]
    desc["children"] = ["AccessAllowed,S-1-5-11,2"]
    assert platform._safe(desc, ancestor=True)
    assert not platform._safe(desc, spool=True)


@pytest.mark.parametrize("owner,access", [("S-1-5-11", 0), (platform.COLLECTOR, 2)])
def test_untrusted_armed_frame_never_reaches_inspection(tmp_path, monkeypatch, owner, access):
    from contextlib import nullcontext
    import time
    monkeypatch.setattr(platform, "WINDOWS", True)
    monkeypatch.setattr(platform, "_open_checked", lambda *a, **kw: nullcontext((None, None)))
    monkeypatch.setattr(platform, "_descriptor", lambda *a: {
        "owner": owner, "entries": [f"AccessAllowed,S-1-5-11,{access}"]})
    client = SimpleNamespace(inspect_bytes=lambda *a, **kw: pytest.fail("sent untrusted frame"))
    inspect = gateway.Inspector(client, gateway.SpoolFrames(tmp_path))
    part = gateway.Part(7, "fixture", time.monotonic() + 2)
    inspect.arm(part)
    (tmp_path / "fixture.jpg").write_bytes(b"frame")
    with pytest.raises(PermissionError):
        inspect(part)
    inspect.close(part)


def test_service_camera_file_maps_only_selected_password(monkeypatch, tmp_path):
    monkeypatch.setattr(host, "private_file", lambda path, reader: reader == platform.COLLECTOR)
    monkeypatch.setenv("MODU_CAMERA_PASSWORD", "old")
    monkeypatch.delenv("UNRELATED", raising=False)
    (tmp_path / "camera.env").write_text("CAMERA_FIELD=fixture\nUNRELATED=unused\n", encoding="utf-8-sig")
    host.load_environment("collector", tmp_path, "CAMERA_FIELD")
    assert os.environ["MODU_CAMERA_PASSWORD"] == "fixture"
    assert "UNRELATED" not in os.environ


@pytest.mark.parametrize("unsafe", ["site.toml", "ca.pem", "spool"])
def test_gateway_refuses_untrusted_path_before_loading_key(tmp_path, monkeypatch, unsafe):
    monkeypatch.setattr(platform, "WINDOWS", True)
    monkeypatch.setattr(platform, "fast_startup", lambda: False)
    monkeypatch.setattr(host, "config_dir", lambda: tmp_path)
    monkeypatch.setattr(host, "load_environment", lambda *a: pytest.fail("read secrets"))
    monkeypatch.setattr(host, "RotatingFileHandler", lambda *a, **kw: None)
    monkeypatch.setattr(host.logging, "basicConfig", lambda **kw: None)
    monkeypatch.setattr(gateway, "configure_logging", lambda: None)
    (tmp_path / "ca.pem").touch()
    (tmp_path / "spool").mkdir()
    (tmp_path / "site.toml").write_text(
        f"mode='modbus-server'\nhost='localhost'\nport=1502\ninference_url='https://localhost/infer'\n"
        f"certificate='{tmp_path / 'ca.pem'}'\nspool='{tmp_path / 'spool'}'", encoding="utf-8-sig")

    def query(path):
        chain = fake_acl(platform.GATEWAY, platform.COLLECTOR)(None, path)
        if path.name == unsafe:
            chain[0] = {**chain[0], "owner": "S-1-5-11"}
        return chain

    monkeypatch.setattr(platform, "_path_chain", query)
    ready = threading.Event()
    with pytest.raises(PermissionError):
        host.run_program("gateway", ready, threading.Event())
    assert not ready.is_set()


@pytest.mark.parametrize("obstacle", ["the folder", pytest.param("a file in use", marks=native)])
def test_a_refusal_that_could_not_be_stored_reaches_the_check_command_later(tmp_path, obstacle):
    known, folder = Refusals(tmp_path), tmp_path / "refused"
    if obstacle == "the folder":
        folder.write_bytes(b"")   # a file where the folder belongs: nothing can be stored
        held = contextlib.nullcontext()
    else:
        folder.mkdir()
        (folder / "1.json").write_text("{}", encoding="utf-8")
        held = shared_for_reading(folder / "1.json")
    with held:
        known.add(PHOTO, "a.jpg", "1", "http_422")
        known.look()
        assert "1" in known and not known.known["1"].get("stored")
    if obstacle == "the folder":
        assert doctor._refused(tmp_path) == (None, 0)
        folder.unlink()
    known.look()
    text, photos = doctor._refused(tmp_path)
    assert photos == 1 and "http_422" in text
    assert send_again(tmp_path) == 1
    known.look()
    assert "1" not in known


REFUSED = {   # the path the rule refuses, below the test's folder -> the name a person reads
    "line/site.toml": "설정 파일(site.toml)", "line/camera.toml": "설정 파일(camera.toml)", "line": "설정 파일(site.toml)의 폴더",
    "opcua/own.pem": "OPC UA 인증서 파일", "trust/plc.pem": "OPC UA 신뢰 인증서 파일(plc.pem)",
    "spool/inspected": "스풀 폴더의 inspected 폴더", "spool/discarded": "스풀 폴더의 discarded 폴더",
    "photos/inspected": "사진 폴더의 inspected 폴더", "photos/discarded": "사진 폴더의 discarded 폴더",
    "state/status.json": "상태 파일", "state": "상태 파일의 폴더",
    "queue/out.db": "MQTT 대기열 파일", "queue": "MQTT 대기열 파일의 폴더",
    "camera/ffmpeg.exe": "ffmpeg 프로그램", "camera": "ffmpeg 프로그램의 폴더",
    "camera-state/camera.code.json": "코드 카메라 상태 파일", "copies": "사진 사본 폴더(mirror_folder)"}


@pytest.mark.parametrize("refused", REFUSED)
def test_a_refusal_of_the_path_rule_names_the_path(tmp_path, monkeypatch, refused):
    for name in REFUSED:
        path = tmp_path / name
        (path.parent if path.suffix else path).mkdir(parents=True, exist_ok=True)
        if path.suffix:
            path.touch()
    monkeypatch.setattr(platform, "WINDOWS", True)
    monkeypatch.setattr(platform, "protected", lambda path, **kw: Path(path) != tmp_path / refused)
    line = {"mode": "modbus-server", "host": "localhost", "port": 1502, "inference_url": "https://localhost/infer",
            "opcua_key": str(tmp_path / "opcua" / "own.key"), "opcua_certificate": str(tmp_path / "opcua" / "own.pem"),
            "opcua_trust": str(tmp_path / "trust"), "status_file": str(tmp_path / "state" / "status.json")}
    queue = {"host": "localhost", "username": "line", "topic": "line", "outbox": str(tmp_path / "queue" / "out.db")}
    program = {"kind": "uvc", "ffmpeg": str(tmp_path / "camera" / "ffmpeg.exe")}

    def check():
        platform.require_config(tmp_path / "line" / "site.toml")
        platform.require_config(tmp_path / "line" / "camera.toml")
        for photos in (dict(spool=str(tmp_path / "spool")), dict(spool=None, image=str(tmp_path / "photos" / "{trigger}.jpg"))):
            platform.require_gateway(SimpleNamespace(**{"mqtt": queue, "certificate": None, "image": None, **line, **photos}))
        platform.require_camera({"camera": program, "code_camera": program, "spool": str(tmp_path / "spool"),
                                 "status_file": str(tmp_path / "camera-state" / "camera.json"),
                                 "mirror_folder": str(tmp_path / "copies")})

    with pytest.raises(PermissionError) as error:
        check()
    assert str(error.value).startswith(f"{REFUSED[refused]} 및 상위 폴더의")
    refused = "nothing"
    check()


def test_a_refusal_says_which_folder_and_what_is_wrong_with_it(tmp_path, monkeypatch):
    monkeypatch.setattr(platform, "WINDOWS", True)
    photos = tmp_path / "line" / "photos"
    photos.mkdir(parents=True)
    unsafe = [None]

    def query(path):
        chain = fake_acl(platform.GATEWAY, platform.COLLECTOR)(None, path)
        for place, item in zip([path, *path.parents], range(len(chain))):
            if place == unsafe[0]:
                chain[item] = {**chain[item], "owner": "S-1-5-11"}
        return chain
    monkeypatch.setattr(platform, "_path_chain", query)
    platform.require(photos, "사진 폴더")
    for unsafe[0] in (photos, photos.parent):
        with pytest.raises(PermissionError, match="^사진 폴더 및 상위 폴더의") as error:
            platform.require(photos, "사진 폴더")
        assert str(error.value).endswith(f"소유자 또는 접근 권한이 맞지 않는 경로: {unsafe[0]}")
    with monkeypatch.context() as patch, pytest.raises(PermissionError) as error:
        patch.setattr(platform, "protected", lambda *args, **kw: False)
        platform.require(photos / "none" / "deeper", "사진 폴더")
    assert str(error.value).endswith(f"없는 경로: {photos / 'none'}")


def test_the_doctor_names_the_configuration_file_the_path_rule_refuses(tmp_path, monkeypatch):
    monkeypatch.setattr(platform, "WINDOWS", True)
    for name in ("require_cold_boot", "require_python", "require_system_path"):
        monkeypatch.setattr(platform, name, lambda: None)
    monkeypatch.setattr(platform, "protected", lambda path, **kw: Path(path).name != "camera.toml")
    (tmp_path / "site.toml").touch()
    status, reason = doctor.config_check(SimpleNamespace(site_path=tmp_path / "site.toml",
                                                         camera_path=tmp_path / "camera.toml"))
    assert status == "fail" and reason.startswith("설정 파일(camera.toml) 및 상위 폴더의")


def test_connection_loss_during_inspection_still_sends_initial_when_final_close_raises():
    closed = []
    release = threading.Event()

    class Link(HeldTrigger):
        async def read(self):
            if self.ready:
                raise ConnectionError("link lost with active part")
            return await super().read()

        async def write(self, words):
            await super().write(words)
            if words == gateway.INITIAL:
                release.set()

    class Inspect:
        def __call__(self, part):
            release.wait(2)

        def close(self, part):
            closed.append(part.seq)
            error = PermissionError()
            error.winerror = 32
            raise error

    config = SimpleNamespace(mode="test", poll=.01, watchdog=1, deadline=4)
    link = Link()
    with pytest.raises(ConnectionError, match="link lost with active part"):
        asyncio.run(gateway.serve(link, config, Inspect()))
    assert closed == [1]
    assert link.frames[-2][1] == 1 and link.frames[-1] == gateway.INITIAL


def test_short_acl_response_cannot_omit_the_root(tmp_path, monkeypatch):
    monkeypatch.setattr(platform, "WINDOWS", True)
    query = fake_acl(platform.GATEWAY)
    monkeypatch.setattr(platform, "_path_chain", lambda path: query(None, path)[:-1])
    assert not platform.protected(tmp_path)


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    base, venv, home = (tmp_path / name for name in ("base", "venv", "기본 설치"))
    exe = venv / "Scripts" / "python.exe"
    cfg = venv / "pyvenv.cfg"
    exe.parent.mkdir(parents=True)
    exe.touch()
    base.mkdir()
    home.mkdir()
    cfg.write_text(f"home = {home}\n", encoding="utf-8")
    monkeypatch.setattr(platform, "WINDOWS", True)
    monkeypatch.setattr(platform, "sys", SimpleNamespace(base_prefix=str(base), executable=str(exe), prefix=str(venv)))
    monkeypatch.setattr(platform, "fast_startup", lambda: False)
    monkeypatch.setattr(platform, "system_path", lambda: str(base))
    permissions = {}

    def query(path):
        return [permissions.get(item, {"owner": platform.ADMINISTRATORS, "entries": []})
                for item in (path, *path.parents)]

    monkeypatch.setattr(platform, "_path_chain", query)
    return SimpleNamespace(base=base, venv=venv, home=home, exe=exe, cfg=cfg, permissions=permissions)


@pytest.mark.parametrize("name", ["base", "venv", "home", "exe", "cfg", "parent"])
def test_both_services_and_doctor_refuse_untrusted_python(runtime, monkeypatch, name, tmp_path):
    platform.require_python()
    target = tmp_path if name == "parent" else getattr(runtime, name)
    runtime.permissions[target] = {"owner": platform.SYSTEM, "entries": ["AccessAllowed,S-1-5-11,1245631"]}
    monkeypatch.setattr(host, "config_dir", lambda: pytest.fail("opened configuration before Python check"))
    for role in ("gateway", "collector"):
        with pytest.raises(PermissionError):
            host.run_program(role, threading.Event(), threading.Event())
    monkeypatch.setattr(platform, "require_config", lambda path: pytest.fail("read site before Python check"))
    status, reason = doctor.config_check(SimpleNamespace(site_path=tmp_path))
    assert status == "fail" and ("Python" in reason or "pyvenv.cfg" in reason)


@pytest.mark.parametrize("content", [None, "", "home = relative", "home = x\nhome = y"])
def test_venv_requires_a_single_absolute_home(runtime, content):
    if content is None:
        runtime.cfg.unlink()
    else:
        runtime.cfg.write_text(content, encoding="utf-8")
    with pytest.raises((OSError, ValueError)):
        platform.require_python()


def test_doctor_checks_the_machine_path_including_later_folders(runtime, monkeypatch, tmp_path):
    tools = tmp_path / "별도 도구"
    tools.mkdir()
    monkeypatch.setenv("PATH", str(runtime.base))
    monkeypatch.setattr(platform, "system_path", lambda: f'{runtime.base};"{tools}";')
    runtime.permissions[tools] = {"owner": platform.service_sid("TrustedInstaller"),
                                         "entries": ["AccessAllowed,S-1-5-32-545,1179817"]}
    platform.require_system_path()
    runtime.permissions[tools]["entries"].append("AccessAllowed,S-1-5-32-545,2")
    monkeypatch.setattr(platform, "require_config", lambda path: pytest.fail("read site before PATH check"))
    status, reason = doctor.config_check(SimpleNamespace(site_path=runtime.cfg))
    assert status == "fail" and "PATH" in reason and str(tools) in reason


def test_machine_environment_is_not_derived_from_shell_path(monkeypatch):
    import ctypes as ct

    block = ct.create_unicode_buffer("TEMP=ignored\0Path=machine;기본 설치\0\0")
    freed = []

    class Api:
        def CreateEnvironmentBlock(self, out, token, inherit):
            assert token is None and not inherit
            out._obj.value = ct.addressof(block)
            return True

        def DestroyEnvironmentBlock(self, ptr):
            freed.append(ptr.value)

    monkeypatch.setattr(ct, "WinDLL", lambda *a, **kw: Api(), raising=False)
    monkeypatch.setenv("PATH", "shell")
    assert platform.system_path() == "machine;기본 설치"
    assert freed == [ct.addressof(block)]


@native
def test_native_machine_environment_does_not_inherit_the_shell(monkeypatch):
    monkeypatch.setenv("PATH", "shell-only")
    assert platform.system_path() not in ("", "shell-only")


@pytest.mark.parametrize("target", ["image", "inference_url"])
def test_plain_http_stops_both_services_and_doctor_before_secrets(runtime, tmp_path, monkeypatch, target):
    monkeypatch.setattr(host, "config_dir", lambda: tmp_path)
    monkeypatch.setattr(host, "load_environment", lambda *a: pytest.fail("read secret"))
    monkeypatch.setattr(host, "RotatingFileHandler", lambda *a, **kw: None)
    monkeypatch.setattr(host.logging, "basicConfig", lambda **kw: None)
    monkeypatch.setattr(gateway, "configure_logging", lambda: None)
    photo = "HTTP://localhost/{trigger}.jpg" if target == "image" else f"{tmp_path}/{{trigger}}.jpg"
    scheme = "https" if target == "image" else "http"
    site = tmp_path / "site.toml"
    site.write_text(f"mode='modbus-server'\nhost='localhost'\nport=1502\nimage='{photo}'\n"
                    f"inference_url='{scheme}://localhost/infer'", encoding="utf-8")
    (tmp_path / "camera.toml").touch()
    ctx = doctor.Context(site, key_file=tmp_path / "key.env")
    rows, failed = doctor.run(ctx)
    assert failed and rows[0][:2] == ("config", "fail") and "HTTPS" in rows[0][2]
    assert rows[1][1] == "skip"
    for role in ("collector", "gateway"):
        ready = threading.Event()
        with pytest.raises(platform.EndpointError) as error:
            host.run_program(role, ready, threading.Event())
        assert not ready.is_set() and str(error.value) == rows[0][2]


@pytest.mark.parametrize("url", ["http://localhost", "HTTP://localhost.", "https://localhost", "http://camera.invalid"])
def test_no_platform_takes_a_photo_address(monkeypatch, tmp_path, url):
    monkeypatch.setattr(platform, "WINDOWS", False)
    site = tmp_path / "site.toml"
    site.write_text(f"mode='modbus-server'\nhost='localhost'\nport=1502\nimage='{url}/{{trigger}}.jpg'\n"
                    "inference_url='https://localhost/infer'", encoding="utf-8")
    with pytest.raises(ValueError, match="spool"):
        gateway.load(site)
    state, detail = doctor.config_check(doctor.Context(site, key_file=tmp_path / "key.env"))
    assert state == "fail" and "HTTP·HTTPS 사진 주소" in detail and "spool" in detail and "절대 경로" in detail


def test_inference_simulator_accepts_verified_tls(tmp_path):
    from linesim import InferenceStub
    stub = InferenceStub(tls_dir=tmp_path).start()
    try:
        client = gateway.Client(stub.url, "fixture", stub.ca, timeout=3)
        result = client.inspect_bytes(b"modu-test part=7 token=fixture want=pass", "7.jpg",
                                      request_id="fixture", part_id="7")
        assert result.verdict == "합격"
    finally:
        stub.stop()
