"""Windows SCM adapter. Each service runs one existing entry point in its own process."""
import asyncio
import ctypes as ct
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import subprocess
import sys
import threading

HERE = Path(__file__).resolve().parent
# Installed with -I so the service never imports code from its working directory.
if __name__ == "__main__":
    sys.path[:0] = [str(HERE), str(HERE.parent / "collector")]

import line_platform as platform
from line_platform import SERVICES, config_dir, private_file


def install_commands(role, python, host):
    name = SERVICES[role]
    command = subprocess.list2cmdline([str(python), "-I", "-X", "utf8", str(host), role])
    return [
        ["sc.exe", "create", name, "binPath=", command, "start=", "auto", "obj=", rf"NT SERVICE\{name}"],
        ["sc.exe", "failure", name, "reset=", "86400", "actions=", "restart/2000/restart/5000/restart/30000"],
        ["sc.exe", "failureflag", name, "1"],
    ]


def configure_preshutdown(role):
    """Give running work more than the default 10 s during an OS shutdown."""
    api = ct.WinDLL("advapi32", use_last_error=True)
    handle, string, dword = ct.c_void_p, ct.c_wchar_p, ct.c_uint32
    api.OpenSCManagerW.argtypes = [string, string, dword]
    api.OpenSCManagerW.restype = handle
    api.OpenServiceW.argtypes = [handle, string, dword]
    api.OpenServiceW.restype = handle
    api.ChangeServiceConfig2W.argtypes = [handle, dword, ct.POINTER(dword)]
    api.CloseServiceHandle.argtypes = [handle]
    manager = api.OpenSCManagerW(None, None, 1)  # SC_MANAGER_CONNECT
    if not manager:
        raise ct.WinError(ct.get_last_error())
    try:
        service = api.OpenServiceW(manager, SERVICES[role], 2)  # SERVICE_CHANGE_CONFIG
        if not service:
            raise ct.WinError(ct.get_last_error())
        try:
            # SERVICE_CONFIG_PRESHUTDOWN_INFO is a single DWORD in milliseconds.
            timeout = dword(600_000 if role == "gateway" else 60_000)
            if not api.ChangeServiceConfig2W(service, 7, ct.byref(timeout)):
                raise ct.WinError(ct.get_last_error())
        finally:
            api.CloseServiceHandle(service)
    finally:
        api.CloseServiceHandle(manager)


def load_environment(role, folder, password_name="MODU_CAMERA_PASSWORD", code_name=None):
    from doctor import read_env_file
    path = folder / ("key.env" if role == "gateway" else "camera.env")
    if role == "collector":
        os.environ.pop("MODU_CAMERA_PASSWORD", None)
        os.environ.pop("MODU_CODE_CAMERA_PASSWORD", None)
        if not path.exists():
            return
    if not private_file(path, platform.GATEWAY if role == "gateway" else platform.COLLECTOR):
        raise PermissionError(path.name)
    values = read_env_file(path)
    if role == "gateway" and not values.get("MODU_LINE_KEY"):
        raise ValueError("MODU_LINE_KEY")
    if role == "collector":
        # A configurable key in camera.env must not override system variables.
        if password_name in values:
            os.environ["MODU_CAMERA_PASSWORD"] = values[password_name]
        if code_name in values:
            os.environ["MODU_CODE_CAMERA_PASSWORD"] = values[code_name]
        return
    for name in ("MODU_LINE_KEY", "MODU_LINE_PLC_PASSWORD", "MODU_LINE_MQTT_PASSWORD"):
        os.environ.pop(name, None)
        if name in values:
            os.environ[name] = values[name]


def start_arguments(argc, argv):
    """The commissioning run id from the service start arguments (``--commissioning <run>``), else None.

    Only a start request carries arguments; the recovery actions and an automatic start do not, so any
    restart of the service is back in production."""
    values = [argv[i] for i in range(1, argc)] if argv else []
    if values[:1] == ["--commissioning"] and len(values) == 2:
        return values[1]
    if values:
        raise ValueError("unknown service start arguments")
    return None


def run_program(role, ready, stop, commissioning=None):
    platform.require_cold_boot()
    platform.require_python()
    folder = config_dir()
    path = folder / ("site.toml" if role == "gateway" else "camera.toml")
    platform.require_config(path)
    log = folder / "state" / f"{role}.log"
    platform.require_output(log, "서비스 기록 파일")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[RotatingFileHandler(log, maxBytes=5_000_000, backupCount=4, encoding="utf-8")])
    if role == "gateway":
        import gateway
        gateway.configure_logging()
        config = gateway.load(path)
        platform.require_gateway(config)
        load_environment(role, folder)
        commissioning = gateway.commissioning_run(commissioning)
        ready.set()
        asyncio.run(gateway.run(config, stop, commissioning))
    else:
        platform.require_collector_site(folder)
        import collector
        raw = collector.load(path)
        platform.require_camera(raw)
        code_name = None
        if "code_camera" in raw:
            code_name = raw["code_camera"].get("password_env", "MODU_CODE_CAMERA_PASSWORD")
            raw["code_camera"]["password_env"] = "MODU_CODE_CAMERA_PASSWORD"
        load_environment(role, folder, raw["camera"].pop("password_env", "MODU_CAMERA_PASSWORD"), code_name)
        ready.set()
        collector.main(path, stop, raw)


def dispatch(role):
    """SCM callbacks only relay control requests. Report STOPPED after the drain finishes."""
    api = ct.WinDLL("advapi32", use_last_error=True)
    DWORD, PTR, STRING = ct.c_uint32, ct.c_void_p, ct.c_wchar_p
    main_type = ct.WINFUNCTYPE(None, DWORD, ct.POINTER(STRING))
    control_type = ct.WINFUNCTYPE(DWORD, DWORD, DWORD, PTR, PTR)

    class Entry(ct.Structure):
        _fields_ = [("name", STRING), ("main", main_type)]

    class Status(ct.Structure):
        _fields_ = [(field, DWORD) for field in ("type", "state", "accepted", "error", "specific", "checkpoint", "hint")]

    api.RegisterServiceCtrlHandlerExW.argtypes = [STRING, control_type, PTR]
    api.RegisterServiceCtrlHandlerExW.restype = PTR
    api.SetServiceStatus.argtypes = [PTR, ct.POINTER(Status)]
    api.StartServiceCtrlDispatcherW.argtypes = [ct.POINTER(Entry)]
    name = SERVICES[role]
    ready, stop, finished = threading.Event(), threading.Event(), threading.Event()
    stop.power = threading.Event()
    stopped, starting, stopping, running = 1, 2, 3, 4
    accept_stop_shutdown = 1 | 4 | 64 | 256  # STOP, SHUTDOWN, POWEREVENT, PRESHUTDOWN

    @control_type
    def control(code, event_type, data, context):
        if code in (1, 5, 15):
            stop.set()
        elif code == 13:  # SERVICE_CONTROL_POWEREVENT
            if event_type in (4, 6, 7, 18):  # suspend or resume, including automatic resume
                stop.power.set()
                stop.set()  # retire this session and let SCM recovery start a fresh process
        elif code != 4:  # INTERROGATE
            return 120  # ERROR_CALL_NOT_IMPLEMENTED
        return 0

    arguments = {}

    def worker():
        try:
            run_program(role, ready, stop, arguments.get("commissioning"))
        except platform.EndpointError as error:
            logging.error("%s", error)
        except BaseException as error:
            # Never include environment values or exception arguments in the log.
            logging.error("Service exited (%s)", type(error).__name__)
        finally:
            for handler in logging.getLogger().handlers:
                handler.flush()   # the lines the gateway handed over (gateway.LogQueue), before the service is stopped
            finished.set()

    @main_type
    def service_main(argc, argv):
        handle = api.RegisterServiceCtrlHandlerExW(name, control, None)
        if not handle:
            return
        try:
            arguments["commissioning"] = start_arguments(argc, argv) if role == "gateway" else None
        except ValueError:
            arguments["commissioning"] = "invalid"  # refused by run_program: the service stops

        def report(state, checkpoint=0, error=0):
            status = Status(16, state, accept_stop_shutdown if state == running else 0,
                            error, 0, checkpoint, 10000 if state in (starting, stopping) else 0)
            if not api.SetServiceStatus(handle, ct.byref(status)):
                raise ct.WinError(ct.get_last_error())

        thread = threading.Thread(target=worker)
        report(starting, 1)
        thread.start()
        checkpoint = 1
        while not finished.is_set() and not ready.wait(1):
            checkpoint += 1
            report(starting, checkpoint)
        if ready.is_set() and not finished.is_set():
            report(running)
            while not finished.wait(.2) and not stop.is_set():
                pass
        checkpoint = 0
        while not finished.is_set():
            checkpoint += 1
            report(stopping, checkpoint)
            finished.wait(2)
        thread.join()
        report(stopped, error=0 if stop.is_set() and not stop.power.is_set() else 1067)

    entries = (Entry * 2)(Entry(name, service_main), Entry())
    if not api.StartServiceCtrlDispatcherW(entries):
        raise ct.WinError(ct.get_last_error())


if __name__ == "__main__":
    if sys.argv[1:] == ["--install"]:
        platform.require_python()
        for service in SERVICES:
            for args in install_commands(service, sys.executable, Path(__file__).resolve()):
                subprocess.run(args, check=True)
            configure_preshutdown(service)
    else:
        dispatch(sys.argv[1])
