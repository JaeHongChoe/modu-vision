import os

import pytest

if os.environ.get("MODU_TEST_ROUNDS"):   # TEMPORARY
    def pytest_generate_tests(metafunc):
        metafunc.fixturenames.append("_round")
        metafunc.parametrize("_round", range(int(os.environ["MODU_TEST_ROUNDS"])))

if os.name == "nt":
    import subprocess

    @pytest.fixture(scope="session", autouse=True)
    def inherited_access(tmp_path_factory):
        """pytest creates its folders with mode 0o700. Python 3.13 turns that into an access list of their own, with
        full control for OWNER RIGHTS (S-1-3-4) and nothing from the folder above. The files of a line PC inherit
        the access of the state folder, where the workflow puts these folders: let them do the same."""
        def inherit(folder):
            subprocess.run(["icacls", str(folder), "/reset"], check=True, capture_output=True)
            return folder

        inherit(tmp_path_factory.getbasetemp())
        make = tmp_path_factory.mktemp
        tmp_path_factory.mktemp = lambda *args, **options: inherit(make(*args, **options))

    # The inspection server and its fixtures run on Linux.
    collect_ignore = ["test_replay.py", "test_soak.py"]

else:
    from backend.conftest import *  # isolate backend stores for the HTTP integration test


WATCHED = ("test_commission_with_broker", "test_commission_each_family", "test_two_frames_for_one_part_is_recheck",
           "test_server_slow_past_deadline_never_turns_into_pass", "test_server_unavailable_503_is_recheck",
           "test_a_photo_another_program_holds_costs_that_part_only")   # TEMPORARY


@pytest.fixture(autouse=True)
def store_times(request, tmp_path_factory):
    """TEMPORARY. For each part of a watched case: result, error, seconds, and the seconds of its two stores."""
    if request.node.originalname not in WATCHED:
        yield
        return
    import logging
    import re
    said, own = [], logging.getLogger("modu.gateway")

    class Said(logging.Handler):
        def emit(self, record):
            said.append(record.getMessage())
    handler, level = Said(), own.level
    own.addHandler(handler)
    own.setLevel(logging.INFO)
    folder = request.getfixturevalue("tmp_path")
    yield
    own.removeHandler(handler)
    own.setLevel(level)
    for path in sorted(folder.rglob("*.log")):
        said += path.read_text(encoding="utf-8", errors="replace").splitlines()
    parts = [re.search(r"part=(\d+) token=\S+ result=(\d) error=(\d) seconds=([\d.]+) .*stores=([\d.]+)\+([\d.]+)", line)
             for line in said]
    request.node.user_properties.append(("stores", f"STORES {request.node.name}: " + "; ".join(
        f"part {m[1]} result {m[2]} error {m[3]} in {m[4]} s, stores {m[5]}+{m[6]}" for m in parts if m)))


def pytest_terminal_summary(terminalreporter):
    for report in (one for some in terminalreporter.stats.values() for one in some if getattr(one, "when", "") == "teardown"):
        for name, line in report.user_properties:
            if name == "stores":
                terminalreporter.line(line)
    if os.name == "nt":
        terminalreporter.line("NOT COLLECTED " + ", ".join(collect_ignore) + ": they run the inspection server, "
                              "whose packages a Windows line PC does not carry")
    again = [w for w in terminalreporter.stats.get("warnings", ()) if "attempt made again" in str(w.message)]
    terminalreporter.line(f"FAULT MATRIX ATTEMPTS MADE AGAIN: {len(again)} (each with its seconds in the warnings above)")
    again = [str(w.message) for w in terminalreporter.stats.get("warnings", ()) if "commissioning made again: " in str(w.message)]
    terminalreporter.line(f"COMMISSIONING RUNS MADE AGAIN: {len(again)}")
    for text in again:
        terminalreporter.line("  " + text.split("commissioning made again: ")[1].splitlines()[0])
