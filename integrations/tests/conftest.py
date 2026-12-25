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


def pytest_terminal_summary(terminalreporter):
    if os.name == "nt":
        terminalreporter.line("NOT COLLECTED " + ", ".join(collect_ignore) + ": they run the inspection server, "
                              "whose packages a Windows line PC does not carry")
    again = [w for w in terminalreporter.stats.get("warnings", ()) if "attempt made again" in str(w.message)]
    terminalreporter.line(f"FAULT MATRIX ATTEMPTS MADE AGAIN: {len(again)} (each with its seconds in the warnings above)")
    again = [str(w.message) for w in terminalreporter.stats.get("warnings", ()) if "commissioning made again: " in str(w.message)]
    terminalreporter.line(f"COMMISSIONING RUNS MADE AGAIN: {len(again)}")
    for text in again:
        terminalreporter.line("  " + text.split("commissioning made again: ")[1].splitlines()[0])
