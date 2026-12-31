"""Reproductions for the independent review of the Windows line PC branch (2026-12-18).

W1 now exercises owner rejection. All other assertions and controls are retained. The SID and owner fixture changes are
listed in docs/rebuild/line-windows.md.

Windows is simulated on Linux the same way test_windows.py does it: line_platform.WINDOWS is switched
on and the PowerShell query is replaced by a fake that answers with the access-control entries a real
descriptor would hold. Nothing here proves Windows behaviour; it proves what the Python code does with
those answers.
"""
import asyncio
import os
from pathlib import Path
import re
import sys
import time
from types import SimpleNamespace

import pytest

import doctor
import gateway
import line_platform as platform
import windows_service as host
from linesim import HeldTrigger
from modu_line import Decision
from test_doctor import line_pc, pki, servers  # noqa: F401  (fixtures)

INTEGRATIONS = Path(__file__).resolve().parents[1]

ADMIN_FULL = "AccessAllowed,S-1-5-32-544,2032127"      # Administrators: full control
SERVICE_READ = f"AccessAllowed,{platform.GATEWAY},1179817"
PROTECTED = [ADMIN_FULL, SERVICE_READ, f"AccessAllowed,{platform.COLLECTOR},1179817"]
SPOOL = [ADMIN_FULL, f"AccessAllowed,{platform.GATEWAY},1245631",
         f"AccessAllowed,{platform.COLLECTOR},1245631"]


def healthy(path):
    if Path(path).name == "key.env":
        return [ADMIN_FULL, SERVICE_READ]
    return SPOOL if Path(path).name == "spool" else PROTECTED


# What C:\ hands down to a folder an administrator creates at the root of the system drive
# (C:\ffmpeg, C:\certs, C:\cameras): Authenticated Users may modify every file in it.
DRIVE_ROOT_FOLDER = [ADMIN_FULL, "AccessAllowed,S-1-5-18,2032127", "AccessAllowed,S-1-5-11,1245631",
                     "AccessAllowed,S-1-5-32-545,1179817"]


def sharing_violation():
    error = PermissionError(13, "The process cannot access the file because it is being used by another process")
    error.winerror = 32
    return error


# --------------------------------------------------------------------------- W1 owner

def test_the_secret_file_check_also_looks_at_the_owner(tmp_path, monkeypatch):
    # A non-administrator can create C:\ProgramData\modu-line\key.env before the installation
    # (ProgramData lets Users create files). install.ps1 keeps an existing key.env, the new folder
    # DACL replaces its inherited entries, and the check passes, but the user still owns the file.
    # The owner always holds READ_CONTROL and WRITE_DAC, so they can grant themselves read, copy the
    # key the administrator writes into it, and remove the grant again.
    path = tmp_path / "key.env"
    path.touch()
    _windows_doctor(monkeypatch, healthy)
    query = platform._powershell
    assert platform.private_file(path)

    def foreign_owner(script, **variables):
        chain = query(script, **variables)
        chain[0]["owner"] = "S-1-5-11"
        return chain

    monkeypatch.setattr(platform, "_powershell", foreign_owner)
    assert not platform.private_file(path)


# --------------------------------------------------------------------------- W2 files the services trust

def _windows_doctor(monkeypatch, answer):
    asked = []

    def powershell(script, **variables):
        if names := variables.get("MODU_SERVICES"):   # the doctor asks before it opens the PLC or the camera
            return dict.fromkeys(names.split(","), "Stopped")
        path = variables.get("MODU_ACL_PATH")
        asked.append(path)
        return [{"owner": platform.ADMINISTRATORS, "entries": answer(str(item))}
                for item in (Path(path), *Path(path).parents)]

    monkeypatch.setattr(platform, "WINDOWS", True)
    monkeypatch.setattr(platform, "system_path", lambda: sys.base_prefix)
    monkeypatch.setattr(platform, "_powershell", powershell)
    monkeypatch.setattr(platform, "_path_chain", lambda path: powershell(None, MODU_ACL_PATH=str(path)))
    return asked


def _ffmpeg_site(site, tmp_path):
    ffmpeg = tmp_path / "ffmpeg" / "bin" / "ffmpeg.exe"
    ffmpeg.parent.mkdir(parents=True)
    ffmpeg.write_bytes(b"MZ")
    site.camera["camera"]["ffmpeg"] = str(ffmpeg)
    return ffmpeg


def test_control_a_protected_windows_site_passes_every_local_check(line_pc, monkeypatch, tmp_path):
    site = line_pc.site
    _ffmpeg_site(site, tmp_path)
    _windows_doctor(monkeypatch, healthy)
    rows, failed = site.check(monkeypatch)
    assert not failed, rows


def test_the_doctor_refuses_trust_files_and_programs_that_other_accounts_can_replace(line_pc, monkeypatch, tmp_path):
    # The CA file decides which server may answer 합격 for this line; ffmpeg.exe and the GenTL
    # producer run as the service account, which can read key.env. A copy under C:\ffmpeg or C:\certs
    # inherits "Authenticated Users: modify" from the drive root.
    site = line_pc.site
    ffmpeg = _ffmpeg_site(site, tmp_path)
    ca = Path(site.settings["certificate"]).absolute()
    vulnerable = {ca, ca.parent, ffmpeg, ffmpeg.parent, ffmpeg.parent.parent}
    asked = _windows_doctor(monkeypatch, lambda path: DRIVE_ROOT_FOLDER if Path(path) in vulnerable else healthy(path))
    rows, failed = site.check(monkeypatch)
    trusted = {str(Path(site.settings["certificate"]).absolute()), str(ffmpeg.absolute())}
    assert trusted & set(asked), f"no access check for {sorted(trusted)}; asked {asked}"
    assert failed, rows


def test_the_windows_spool_check_refuses_a_folder_other_accounts_can_write(tmp_path, monkeypatch):
    # Whoever can write the spool can read the armed token from armed.json and put the photo of a good
    # part there as <token>.jpg before the camera does; the gateway judges that photo for this part.
    # A spool such as C:\line\spool inherits "Authenticated Users: modify" from the drive root.
    _windows_doctor(monkeypatch, lambda path: SPOOL + DRIVE_ROOT_FOLDER if Path(path) == tmp_path else PROTECTED)
    ctx = SimpleNamespace(config=SimpleNamespace(spool=str(tmp_path)), camera=None)
    assert doctor.spool_check(ctx)[0] == "fail"


@pytest.mark.parametrize("example", ["gateway/example.toml", "collector/example.toml"])
def test_the_windows_configuration_written_by_the_installer_has_no_posix_root_paths(example):
    # Left as written, /etc/modu/site-ca.pem and /opt/aravis/... resolve to C:\etc and C:\opt on the
    # service's drive: folders any local user may create, so the first one to create them chooses the
    # CA the gateway trusts and the producer DLL the collector loads.
    script = (INTEGRATIONS / "windows" / "install.ps1").read_text(encoding="utf-8-sig")
    folders = {"state": "C:/ProgramData/modu-line/state", "cfg": "C:/ProgramData/modu-line"}
    text = (INTEGRATIONS / example).read_text(encoding="utf-8")
    for old, variable in re.findall(r"\.Replace\('([^']+)',\s*\$(\w+)\.Replace", script):
        text = text.replace(old, folders[variable])
    active = [line for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    posix = [line for line in active if re.search(r"=\s*\"/", line)]
    assert not posix, posix


# --------------------------------------------------------------------------- W3 spool check account

def test_the_windows_spool_check_asks_whether_the_service_account_may_write(tmp_path, monkeypatch):
    # The manual runs the doctor in an elevated PowerShell. A spool outside the state folder that
    # LocalService may only read passes the check, and the gateway then fails at start-up.
    _windows_doctor(monkeypatch, lambda path: PROTECTED)
    ctx = SimpleNamespace(config=SimpleNamespace(spool=str(tmp_path)), camera=None)
    assert doctor.spool_check(ctx)[0] == "fail"


# --------------------------------------------------------------------------- W4 shared account

def test_each_line_service_runs_under_its_own_identity():
    accounts = set()
    for role in ("gateway", "collector"):
        create = host.install_commands(role, r"C:\Program Files\Modu Line\venv\Scripts\python.exe",
                                       r"C:\Program Files\Modu Line\gateway\windows_service.py")[0]
        accounts.add(create[create.index("obj=") + 1].upper())
    assert not accounts & {r"NT AUTHORITY\LOCALSERVICE", r"NT AUTHORITY\LOCAL SERVICE"}, accounts


# --------------------------------------------------------------------------- W5 sharing violations

def _armed_spool(tmp_path):
    frames = gateway.SpoolFrames(tmp_path)
    frames.startup()
    part = gateway.Part(7, "run-1-7", time.monotonic() + 5)
    frames.arm(part)
    return frames, part


def _locked(monkeypatch, name, times=None):
    real = os.replace
    left = [times]

    def replace(source, target):
        if Path(source).name == name and (left[0] is None or left[0] > 0):
            if left[0] is not None:
                left[0] -= 1
            raise sharing_violation()
        return real(source, target)

    monkeypatch.setattr(os, "replace", replace)


def test_a_stray_frame_held_open_by_another_program_does_not_break_closing_a_part(tmp_path, monkeypatch):
    # On Windows a virus scanner or the search indexer briefly holds new files open; a rename then
    # fails with a sharing violation. close() runs after a pass has been decided.
    frames, part = _armed_spool(tmp_path)
    (tmp_path / "run-0-6.jpg").write_bytes(b"late frame of the previous part")
    _locked(monkeypatch, "run-0-6.jpg")
    frames.close(part)


def test_the_part_frame_is_taken_after_a_short_sharing_violation(tmp_path, monkeypatch):
    frames, part = _armed_spool(tmp_path)
    (tmp_path / f"{part.token}.jpg").write_bytes(b"frame")
    _locked(monkeypatch, f"{part.token}.jpg", times=1)
    assert frames.take(part)[0] == b"frame"


def test_the_not_ready_frame_is_written_even_when_closing_a_part_fails():
    closed = []

    class Link(HeldTrigger):
        async def read(self):
            if self.beat > 60:
                raise ConnectionError("PLC gone")
            return await super().read()

    class Inspector:
        def __call__(self, part):
            return Decision("합격", [], [], "0123456789abcdef0123456789abcdef")

        def close(self, part):
            closed.append(part.seq)
            raise sharing_violation()

    link = Link()
    config = SimpleNamespace(mode="test", poll=.01, watchdog=1, deadline=4)
    try:
        asyncio.run(gateway.serve(link, config, Inspector()))
    except Exception:
        pass
    writes = link.frames
    assert closed == [1]
    assert all(words[2] != 1 for words in writes), "a pass reached the PLC"  # the safe part, holds today
    assert writes[-1] == gateway.INITIAL, writes[-1]


# --------------------------------------------------------------------------- W6 byte order mark

def test_a_key_file_saved_with_a_byte_order_mark_still_names_the_key(tmp_path):
    # Windows PowerShell 5.1 'Set-Content -Encoding UTF8' and Notepad's 'UTF-8 with BOM' write one.
    path = tmp_path / "key.env"
    path.write_bytes("MODU_LINE_KEY=line-key-7f3a\r\n".encode("utf-8-sig"))
    assert doctor.read_env_file(path).get("MODU_LINE_KEY") == "line-key-7f3a"


# --------------------------------------------------------------------------- W7 generic rights

def test_a_generic_read_grant_to_the_service_counts_as_read_access():
    # 'icacls key.env /grant *S-1-5-19:(GR)' stores GENERIC_READ (0x80000000) in the explicit entry.
    assert platform._private_acl([ADMIN_FULL, f"AccessAllowed,{platform.GATEWAY},2147483648"])


# --------------------------------------------------------------------------- second pass (after 1d6542bbf)

def test_the_doctor_refuses_a_python_installation_other_accounts_can_replace(line_pc, monkeypatch, tmp_path):
    # venv\Scripts\python.exe only starts the base interpreter named in pyvenv.cfg; python313.dll and
    # the standard library are loaded from that installation, under the service account that reads
    # key.env and decides what the PLC is told. An all-users CPython installed to C:\Python313
    # inherits "Authenticated Users: modify" from the drive root, so any local account could replace
    # them. install.ps1 checks the installation folder and the configuration folder but not $Python.
    site = line_pc.site
    _ffmpeg_site(site, tmp_path)
    home = Path(os.path.realpath(sys.base_prefix))
    asked = _windows_doctor(
        monkeypatch, lambda path: DRIVE_ROOT_FOLDER if Path(path) == home or home in Path(path).parents else healthy(path))
    # Keep the system PATH check (N2) away from the interpreter so only the W12 check can fail here.
    path_folder = tmp_path / "system-path"
    path_folder.mkdir()
    monkeypatch.setattr(platform, "system_path", lambda: str(path_folder))
    rows, failed = site.check(monkeypatch)
    under = [path for path in asked if path and (Path(path) == home or home in Path(path).parents)]
    assert under, f"no access check under {home}; asked {asked}"
    assert failed, rows


# --------------------------------------------------------------------------- third pass (after 49e6fc432)

def test_a_stop_during_a_pending_modbus_client_request_stops_the_gateway(tmp_path, monkeypatch):
    # pymodbus 3.11 turns the cancellation of a pending client request into ModbusIOException.
    # serve() then ends like a lost link, main() reconnects, and run() never sees the
    # cancellation: systemd waits for its stop timeout and kills the process, and the Windows
    # service, which cancels once, keeps inspecting. A PLC that answers in 0.3 s makes the
    # request pending when the stop arrives; on a real line that is a share of every stop.
    import threading
    from pymodbus.datastore import ModbusDeviceContext, ModbusSequentialDataBlock, ModbusServerContext
    from pymodbus.server import ModbusTcpServer

    stop, started, plc = threading.Event(), threading.Event(), {}

    class SlowPlc(ModbusSequentialDataBlock):
        calls = 0

        def getValues(self, address, count=1):
            SlowPlc.calls += 1
            if SlowPlc.calls == 3:
                stop.set()  # the gateway's read is now pending
            time.sleep(.3)  # blocks only the PLC thread's loop
            return super().getValues(address, count)

    def serve_plc():
        async def go():
            context = ModbusServerContext(devices={1: ModbusDeviceContext(hr=SlowPlc(0, [0] * 32))}, single=False)
            server = ModbusTcpServer(context, address=("127.0.0.1", 0))
            await server.serve_forever(background=True)
            plc.update(port=server.transport.sockets[0].getsockname()[1], server=server,
                       loop=asyncio.get_running_loop(), done=asyncio.Event())
            started.set()
            await plc["done"].wait()
            await server.shutdown()
        asyncio.run(go())

    thread = threading.Thread(target=serve_plc, daemon=True)
    thread.start()
    assert started.wait(5)
    monkeypatch.setenv("MODU_LINE_KEY", "review-key")
    config = gateway.Config(mode="modbus-client", host="127.0.0.1", port=plc["port"],
                            inference_url="https://127.0.0.1:9/infer", spool=str(tmp_path), poll=.05)

    async def bounded():
        task = asyncio.create_task(gateway.run(config, stop))
        while not stop.is_set():
            await asyncio.sleep(.01)
        stopped_at = time.monotonic()
        done, _ = await asyncio.wait({task}, timeout=3)
        # Clean up either way: keep cancelling until a cancellation lands outside a request.
        for _ in range(100):
            if task.done():
                break
            task.cancel()
            await asyncio.sleep(.1)
        return bool(done), time.monotonic() - stopped_at

    try:
        finished, seconds = asyncio.run(bounded())
    finally:
        plc["loop"].call_soon_threadsafe(plc["done"].set)
        thread.join(5)
    assert finished, f"gateway still running {seconds:.1f} s after the stop request"
