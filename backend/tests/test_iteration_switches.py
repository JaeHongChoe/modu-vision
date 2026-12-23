"""The two switches for iteration runs: off by default, visible in the run's last lines, and without another result."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI

from backend.tests import iteration_switches as switches

ROOT = Path(__file__).resolve().parents[2]
linux = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the library is preloaded on Linux only")


@pytest.fixture
def one_description(monkeypatch):
    monkeypatch.setattr(FastAPI, "openapi", FastAPI.openapi)
    monkeypatch.setattr(switches, "DESCRIPTIONS", dict(built=0, reused=0))
    return switches.keep_one_description()


def test_the_stored_description_is_character_for_character_the_one_built_afresh(one_description, tmp_path, monkeypatch):
    from backend.assistant import runtime
    from backend.team_server import make_app

    given, catalogue = [], runtime.catalogue
    monkeypatch.setattr(runtime, "catalogue", lambda spec: given.append(json.dumps(spec)) or catalogue(spec))
    (tmp_path / "dist" / "assets").mkdir(parents=True)
    for name in ("first", "second"):
        (tmp_path / name).mkdir()
        core = make_app(tmp_path / name, tmp_path / "dist", "https://team.test").state.core
    assert switches.DESCRIPTIONS == dict(built=1, reused=1)
    # A test that asks the application itself gets a description built from that application.
    fresh = json.dumps(core.openapi())
    assert switches.DESCRIPTIONS == dict(built=1, reused=1)
    assert len(fresh) > 500_000 and given == [fresh, fresh]


def test_another_set_of_routes_gets_another_description(one_description):
    def described(limit, path="/items"):
        app = FastAPI()

        @app.get(path)
        def items(count: int = limit):
            return count

        call = eval("lambda app: app.openapi()", {"__name__": "backend.assistant.runtime"})
        given = call(app)
        assert json.dumps(given) == json.dumps(app.openapi())
        given["paths"].clear()  # what a caller changes stays its own
        return switches.DESCRIPTIONS["built"]

    assert [described(5), described(5), described(6), described(5, "/others"), described(6)] == [1, 1, 2, 3, 3]


def run(files, **variables):
    env = {name: value for name, value in os.environ.items()
           if name not in (switches.NO_FSYNC, switches.ONE_DESCRIPTION, "LD_PRELOAD", "MODU_TEST_DATA_DIR")}
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *files], cwd=ROOT,
                          env=dict(env, **variables), capture_output=True, text=True, timeout=300)
    return done.returncode, done.stdout + done.stderr


# This file names the write confirmation and so never gets the switch; the other one does.
WRITES = "backend/tests/test_photo_catalogue_creation.py::test_completing_a_catalogue_keeps_the_photos_it_already_holds"


def test_both_switches_are_off_unless_their_variable_is_one():
    for value in ({}, {switches.NO_FSYNC: "0", switches.ONE_DESCRIPTION: ""}):
        code, said = run([WRITES], **value)
        assert code == 0 and "1 passed" in said and "iteration run" not in said, said
    code, said = run([WRITES], **{switches.ONE_DESCRIPTION: "yes"})
    assert code != 0 and "is 1 (on)" in said, said
    code, said = run([WRITES], **{switches.ONE_DESCRIPTION: "1"})
    assert code == 0 and "iteration run, not a qualification run: API description built 0 times" in said, said


def start_the_whole_run(folder, *options, **variables):
    """Start the gate's script with an interpreter that only writes down that it was called."""
    called = folder / "called"
    interpreter = folder / "python"
    interpreter.write_text(f'#!/bin/sh\necho call >> "{called}"\nexit 1\n')
    interpreter.chmod(0o755)
    env = {name: value for name, value in os.environ.items() if name not in (switches.NO_FSYNC, switches.ONE_DESCRIPTION)}
    env.update(variables, TMPDIR=str(folder), VISION_AI_PYTHON=str(interpreter))
    done = subprocess.run(["bash", "scripts/rebuild/run_backend_tests.sh", *options], cwd=ROOT, env=env, capture_output=True,
                          text=True, timeout=60)
    return done.returncode, done.stderr, called.exists()


@pytest.mark.parametrize("name", [switches.NO_FSYNC, switches.ONE_DESCRIPTION])
@pytest.mark.parametrize("value", ["1", "yes"])
@pytest.mark.parametrize("options", [(), ("--shipped-release",)], ids=("opened by name", "shipped"))
def test_the_qualification_run_stops_before_its_first_test_when_a_switch_is_set(tmp_path, name, value, options):
    code, said, started = start_the_whole_run(tmp_path, *options, **{name: value})
    assert code == 64 and not started
    assert said.startswith(f"{name} is set: ") and said.count("\n") == 1, said


@linux  # the script needs setsid
def test_the_qualification_run_starts_when_both_switches_are_off(tmp_path):
    for off in ({}, {switches.NO_FSYNC: "0", switches.ONE_DESCRIPTION: ""}):
        code, said, started = start_the_whole_run(tmp_path, **off)
        assert started and " is set: " not in said, said
        (tmp_path / "called").unlink()


@linux
def test_one_variable_skips_the_confirmations_of_a_run_except_where_a_test_looks_at_them():
    code, said = run([WRITES], **{switches.NO_FSYNC: "1"})
    skipped = re.search(r"iteration run, not a qualification run: (\d+) write confirmations skipped", said)
    assert code == 0 and "1 passed" in said and int(skipped[1]) > 0, said
    code, said = run([f"{__file__}::test_this_file_confirms_its_writes"], **{switches.NO_FSYNC: "1"})
    assert code == 0 and "1 passed" in said, said


def test_this_file_confirms_its_writes(tmp_path):
    library = switches.library() if sys.platform.startswith("linux") else None
    before = library and library.mv_fsync_skipped()
    with open(tmp_path / "a", "w") as file:
        os.fsync(file.fileno())
    assert before == (library and library.mv_fsync_skipped())
    assert os.environ.get(switches.NO_FSYNC) != "1"


@linux
def test_the_library_skips_only_the_waiting(tmp_path):
    code = """if True:
        import ctypes, os, sqlite3
        library = ctypes.CDLL(None)
        with sqlite3.connect("a.sqlite") as db: db.execute("create table t(a)")
        first = library.mv_fsync_skipped()
        library.mv_fsync_skip(0)
        with sqlite3.connect("a.sqlite") as db: db.execute("insert into t values(1)")
        assert library.mv_fsync_skipped() == first > 0
        for skip in (0, 1):
            library.mv_fsync_skip(skip)
            try: os.fsync(999)
            except OSError as error: assert error.errno == 9
            else: raise AssertionError("a closed handle was confirmed")
    """
    subprocess.run([sys.executable, "-c", code], cwd=tmp_path, check=True, timeout=60,
                   env=dict(os.environ, LD_PRELOAD=switches.build_library(str(tmp_path)), **{switches.NO_FSYNC: "1"}))


def test_the_files_that_look_at_the_confirmation_are_recognised():
    tests = ROOT / "backend/tests"
    for name in ("test_service_s1_08.py", "test_annotation_save_transactions.py", "test_crosscheck_perf_2026_12_20.py"):
        assert switches.looks_at_confirmation(tests / name)
    for name in ("test_acceptance_kill_exclude.py", "test_acceptance_disk_faults.py", "test_team_server.py"):
        assert not switches.looks_at_confirmation(tests / name)
