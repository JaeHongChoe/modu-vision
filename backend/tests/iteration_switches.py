"""Two switches that make a run for a change under work faster. Both are off unless their variable is 1.

MV_TEST_NO_FSYNC=1             the operating system is not asked to confirm writes to the disk (Linux only)
MV_TEST_ONE_API_DESCRIPTION=1  the assistant's start reuses one stored API description per process

backend/conftest.py loads this module only when a variable is set. The run then says so at its end: it is not a
qualification run, which has to run with both off.
"""
import copy
import ctypes
import os
import re
import subprocess
import sys

import pytest

NO_FSYNC, ONE_DESCRIPTION = "MV_TEST_NO_FSYNC", "MV_TEST_ONE_API_DESCRIPTION"


def on(name):
    value = os.environ.get(name, "")
    if value not in ("", "0", "1"):
        raise pytest.UsageError(f"{name} is 1 (on), or 0 or unset (off), not {value!r}")
    return value == "1"


# ---- writes without confirmation

# Preloaded, because SQLite calls the C library directly. A child process that inherits the environment inherits the
# switch. A closed or foreign file handle is still an error.
LIBRARY = r"""
#define _GNU_SOURCE
#include <fcntl.h>
#include <stdlib.h>
#include <string.h>
#include <sys/syscall.h>
#include <unistd.h>
static int skip; static long skipped;
__attribute__((constructor)) static void start(void) { const char *v = getenv("MV_TEST_NO_FSYNC"); skip = v && !strcmp(v, "1"); }
int mv_fsync_skip(int value) { int was = skip; if (value >= 0) skip = value; return was; }
long mv_fsync_skipped(void) { return skipped; }
static int confirm(long call, int fd) {
    if (!skip) return (int)syscall(call, fd);
    __atomic_add_fetch(&skipped, 1, __ATOMIC_RELAXED);
    return fcntl(fd, F_GETFD) < 0 ? -1 : 0;
}
int fsync(int fd) { return confirm(SYS_fsync, fd); }
int fdatasync(int fd) { return confirm(SYS_fdatasync, fd); }
"""
CONFIRMATION = re.compile(r"fsync|fdatasync|pragma\s+synchronous", re.I)


def build_library(folder):
    target = os.path.join(folder, "no_fsync.so")
    subprocess.run(["cc", "-shared", "-fPIC", "-O2", "-x", "c", "-", "-o", target], input=LIBRARY, text=True, check=True)
    return target


def library():
    """The preloaded library, or None when this process runs without it."""
    loaded = ctypes.CDLL(None)
    return loaded if hasattr(loaded, "mv_fsync_skip") else None


def looks_at_confirmation(path):
    """A test file that names the write confirmation itself always runs with the real one."""
    with open(path, encoding="utf-8") as source:
        return bool(CONFIRMATION.search(source.read()))


def start_again_with_library(config):
    if not sys.platform.startswith("linux"):
        raise pytest.UsageError(f"{NO_FSYNC} works on Linux only")
    if "no_fsync.so" in os.environ.get("LD_PRELOAD", ""):
        raise pytest.UsageError(f"{NO_FSYNC}: the library was not loaded")
    target = build_library(os.environ["MODU_TEST_DATA_DIR"])
    os.environ["LD_PRELOAD"] = " ".join(filter(None, [target, os.environ.get("LD_PRELOAD")]))
    capture = config.pluginmanager.getplugin("capturemanager")
    if capture is not None:
        capture.stop_global_capturing()
    sys.stdout.flush()
    sys.stderr.flush()
    os.execv(sys.executable, [sys.executable, *sys.orig_argv[1:]])


# ---- one API description per process

ADDRESS = re.compile(r" at 0x[0-9a-f]+")
DESCRIPTIONS = dict(built=0, reused=0)


USED = ("path_format", "name", "dependant", "body_field", "response_field", "response_fields", "stream_item_type",
        "is_sse_stream", "is_json_stream", "summary", "description", "response_description", "tags", "responses",
        "status_code", "deprecated", "operation_id", "unique_id", "include_in_schema", "openapi_extra",
        "response_class", "callbacks")


def route_facts(route):
    """What a route's description is made from. Endpoints are new functions in every application, with the same code."""
    values = [getattr(route, name, None) for name in USED]
    return (type(route.original_route).__name__, tuple(sorted(route.methods or ())),
            getattr(route.endpoint, "__code__", None), getattr(route.endpoint, "__doc__", None),
            ADDRESS.sub("", repr([getattr(value, "value", value) for value in values])))


def keep_one_description():
    """Give the assistant's runtime a copy of the stored description of an application with the same routes.

    Only that caller: a test that asks an application for its description gets one built from this application.
    """
    from fastapi import FastAPI, routing

    real, stored = FastAPI.openapi, {}

    def openapi(app):
        caller = sys._getframe(1)
        if app.openapi_schema or caller.f_globals.get("__name__") != "backend.assistant.runtime":
            return real(app)
        described = (app.title, app.version, app.openapi_version, app.summary, app.description, app.terms_of_service,
                     app.contact, app.license_info, app.openapi_tags, app.servers, app.separate_input_output_schemas,
                     app.openapi_external_docs)
        key = (repr(described), *(tuple(map(route_facts, routing.iter_route_contexts(routes)))
                                  for routes in (app.routes, app.webhooks.routes)))
        if key not in stored:
            stored[key] = real(app)
            app.openapi_schema = None
            DESCRIPTIONS["built"] += 1
        else:
            DESCRIPTIONS["reused"] += 1
        return copy.deepcopy(stored[key])

    FastAPI.openapi = openapi
    return stored


# ---- pytest hooks (registered by backend/conftest.py)

@pytest.hookimpl(tryfirst=True)
def pytest_configure(config):
    if on(NO_FSYNC) and library() is None:
        start_again_with_library(config)
    if on(ONE_DESCRIPTION):
        keep_one_description()


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item):
    if library() is not None:
        skip = not looks_at_confirmation(item.path)
        library().mv_fsync_skip(int(skip))
        os.environ[NO_FSYNC] = str(int(skip))  # for the processes this test starts


def pytest_runtest_logfinish():
    if library() is not None:
        library().mv_fsync_skip(1)
        os.environ[NO_FSYNC] = "1"


def pytest_terminal_summary(terminalreporter):
    said = []
    if library() is not None:
        said.append(f"{library().mv_fsync_skipped()} write confirmations skipped")
    if on(ONE_DESCRIPTION):
        said.append("API description built {built} times and reused {reused} times".format(**DESCRIPTIONS))
    if said:
        terminalreporter.write_line("iteration run, not a qualification run: " + ", ".join(said))
