"""Ninth reading. Synthetic collections, actual pytest records, and the full regression decision."""
import os
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

from scripts.ci import outcomes, record, related_checks

FILE = "backend/tests/test_sample.py"
OTHER = "backend/tests/test_other.py"
PAIR = """
import pytest
@pytest.mark.parametrize('mode', ['c', 'b-c'])
@pytest.mark.parametrize('camera', ['a-b', 'a'])
def test_pair(camera, mode):
    pass
"""
PLAIN = "def test_plain(): pass\n"


class Unnoticed(AssertionError):
    """Scope a strict mark to the observation, never an error in the setup."""


@pytest.fixture
def package(tmp_path, monkeypatch):
    root = tmp_path / "tree"
    (root / FILE).parent.mkdir(parents=True)
    (root / "backend/pytest.ini").write_text("[pytest]\naddopts=--import-mode=importlib\n", encoding="utf-8")
    monkeypatch.setattr(outcomes, "LANES", {"backend": (1, 1)})
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "1")
    return root


def collect(root, *args, lane="backend", expected=0, guard=True, upload=True):
    target = root / "results" / f"outcomes-{lane}/0.xml"
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTEST_", "MV_", "MODU_"))}
    env.update(PYTHONPATH=str(related_checks.ROOT), SAMPLE_LANE=lane)
    command = [sys.executable, "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider"]
    if guard:
        command.extend(["-p", "backend.conftest"])
    if upload:
        command.extend(["-p", "scripts.ci.record", "--record", str(target)])
    job = subprocess.run([*command, *args], cwd=root, env=env, capture_output=True, encoding="utf-8")
    assert job.returncode == expected
    return (ET.parse(target).findall("test") if upload else []), job.stdout + job.stderr


def report(root):
    return outcomes.report(root / "results", root, {})


@pytest.mark.parametrize("variant", ["local", "inherited", "imported"])
def test_duplicate_collected_twice(package, variant):
    source = PAIR
    if variant == "inherited":
        source = "import pytest\nclass Base:\n" + "".join(
            "    " + line for line in PAIR.replace("pair(camera", "pair(self, camera").splitlines(True)
        ) + "\nclass TestHere(Base): pass\n"
    if variant == "imported":
        (package / "examples.py").write_text(PAIR, encoding="utf-8")
        source = "from examples import test_pair\n"
    (package / FILE).write_text(source, encoding="utf-8")
    rows, text = collect(package, FILE, expected=4)
    assert "two collected tests have one name" in text and "test_pair[a-b-c]" in text
    assert "('a-b', 'c')" in text and "('a', 'b-c')" in text
    assert [row.get("outcome") for row in rows if row.get("outcome")] == ["doubled"]
    assert not report(package)[1]


@pytest.mark.parametrize("args, refused", [
    (("backend/tests", "-k", "plain"), True),
    (("backend/tests", "-k", "pair"), True),
    ((OTHER,), False),
    ((FILE,), True),
    ((FILE + "::test_plain",), False),
    ((FILE + "::test_pair[a-b-c]",), True),
    ((FILE + "::test_pair[a-c]",), False),
])
def test_developer_selection(package, args, refused):
    (package / FILE).write_text(PAIR + PLAIN, encoding="utf-8")
    (package / OTHER).write_text(PLAIN, encoding="utf-8")
    _, text = collect(package, *args, expected=4 if refused else 0, upload=False)
    assert ("two collected tests have one name" in text) is refused
    assert ("1 passed" in text) is not refused


def test_repeated_function_name_different_modules_and_redefinition(package):
    (package / FILE).write_text("def test_plain(): assert False\n" + PLAIN, encoding="utf-8")
    (package / OTHER).write_text(PLAIN, encoding="utf-8")
    rows, _ = collect(package, FILE, OTHER)
    assert {row.get("name") for row in rows} == {path + "::test_plain" for path in (FILE, OTHER)}
    assert report(package)[1]  # Python already replaced the first definition before collection.


@pytest.mark.xfail(strict=True, raises=Unnoticed, reason="Q68 Different pairs in different lanes share a test name")
def test_distinct_pairs_in_separate_collections(package, monkeypatch):
    monkeypatch.setattr(outcomes, "LANES", {"backend": (1, 1), "engine": (1, 1)})
    (package / FILE).write_text("""
import os, pytest
from pathlib import Path
first = os.environ["SAMPLE_LANE"] == "backend"
@pytest.mark.parametrize("mode", ["c" if first else "b-c"])
@pytest.mark.parametrize("camera", ["a-b" if first else "a"])
def test_pair(camera, mode):
    if (camera, mode) == ("a-b", "c"):
        pytest.skip("camera unavailable")
    Path(camera + "_" + mode).touch()
""", encoding="utf-8")
    for lane, status in (("backend", "skipped"), ("engine", "passed")):
        (row,), _ = collect(package, FILE, lane=lane)
        assert row.get("name") == FILE + "::test_pair[a-b-c]" and row.get("outcome") == status
    assert (package / "a_b-c").exists() and not (package / "a-b_c").exists()
    if report(package)[1]:
        raise Unnoticed("A different parameter pair in the second lane covered the skipped pair")


def test_two_decorators_and_inherited_method(package):
    (package / FILE).write_text("""
from functools import wraps
def linked(fn):
    @wraps(fn)
    def call(*args):
        return fn(*args)
    return call
def opaque(fn):
    def stop(*args):
        pass
    return stop
class Base:
    @linked
    @linked
    def test_runs(self): pass
    @opaque
    @linked
    def test_outer(self): assert False
    @linked
    @opaque
    def test_inner(self): assert False
class TestChild(Base): pass
""", encoding="utf-8")
    rows, _ = collect(package, FILE)
    assert {row.get("name").split("::")[-1]: row.get("entered") for row in rows} == {
        "test_runs": "yes", "test_outer": "unknown", "test_inner": "unknown",
    }
    lines, good = report(package)
    assert not good and "its own function cannot be identified" in "\n".join(lines)


@pytest.mark.xfail(strict=True, raises=Unnoticed, reason="Q69 A different module with the same basename can supply the body")
def test_decorator_uses_standin_from_another_directory(package):
    helper = package / "examples"
    helper.mkdir()
    (helper / "__init__.py").write_text("", encoding="utf-8")
    (helper / "test_sample.py").write_text(
        "from pathlib import Path\ndef test_image(): Path('standin').touch()\n", encoding="utf-8")
    (package / FILE).write_text("""
from pathlib import Path
from examples.test_sample import test_image as standin
def requires_camera(fn):
    return fn if Path("camera").exists() else standin
@requires_camera
def test_image():
    Path("image").touch()
""", encoding="utf-8")
    (row,), _ = collect(package, FILE)
    assert (package / "standin").exists() and not (package / "image").exists()
    if row.get("entered") == "yes" and report(package)[1]:
        raise Unnoticed("The basename and qualified name match, the module does not")


@pytest.fixture
def machine(monkeypatch):
    roles = {"/lab/work": "work", "/lab/home": "home", "/lab/temps": "tmp", "/lab/runtime": "python"}
    monkeypatch.setattr(record, "_known", lambda: roles)
    monkeypatch.setattr(record.platform, "node", lambda: "synthetic-node")
    monkeypatch.setattr(record.getpass, "getuser", lambda: "synthetic-user")


def test_run_folders_and_other_folders(machine):
    assert record.public("synthetic-node /lab/work/a == /lab/temps/b") == "<host> <work>/a == <tmp>/b"
    assert record.public("/lab/home/a != /lab/runtime/tool") == "<home>/a != <python>/tool"
    assert record.public("look /Else Where/file.txt and more") == "look <path>"
    assert record.public("look /lab/work/../outside/x") == "look <path>"
    assert record.public(r"look C:\ProgramData\sample\case") == "look <path>"
    assert record.public("/api/items/4") == "/api/items/4"


@pytest.mark.xfail(strict=True, raises=Unnoticed, reason="Q70 A user name remains in a role suffix and plain environment text")
@pytest.mark.parametrize("line", ["cache /lab/temps/jobs/synthetic-user/x", "USER=synthetic-user"], ids=["cache", "plain"])
def test_user_in_output(machine, line):
    if "synthetic-user" in record.public(line) or "synthetic-user" in record.reason(line):
        raise Unnoticed("The machine user is still visible")


@pytest.mark.xfail(strict=True, raises=Unnoticed, reason="Q71 A dynamic parameter carries a machine path into public output")
def test_runtime_parameter_in_record_and_summary(package, monkeypatch):
    monkeypatch.setenv("SAMPLE_SOURCE", "/Synthetic Mount/worker/sample.bin")
    (package / FILE).write_text("""
import os, pytest
@pytest.mark.parametrize("source", [os.environ["SAMPLE_SOURCE"]])
def test_load(source):
    pytest.skip("no reader")
""", encoding="utf-8")
    (row,), text = collect(package, FILE, "-v", "-v")
    assert row.get("outcome") == "skipped"
    lines, good = report(package)
    assert not good
    leaked = [part for part, output in (("record", row.get("name")), ("join", "\n".join(lines)), ("pytest", text))
              if "Synthetic Mount" in output]
    if leaked:
        raise Unnoticed(", ".join(leaked))


@pytest.mark.xfail(strict=True, raises=Unnoticed, reason="Q72 A space conceals traversal out of a run folder")
def test_space_before_parent_segments(machine):
    line = record.public("missing /lab/work/test files/../../other-mount/data")
    if "other-mount" in line:
        raise Unnoticed(line)


def run_info(number, hour, state, attempt=1):
    waiting = state in ("queued", "in_progress")
    stamp = f"2026-12-30T0{hour}:00:00Z"
    return dict(head_sha="s", id=number, run_attempt=attempt, run_started_at=stamp, created_at=stamp,
                status=state if waiting else "completed", conclusion=None if waiting else state)


@pytest.mark.parametrize("state, word", [
    ("queued", "Waiting"), ("in_progress", "Waiting"), ("cancelled", "Refused"),
    ("failure", "Refused"), ("timed_out", "Refused"), ("success", "Passed"),
])
def test_later_attempt_and_equal_start_times(state, word):
    previous = run_info(2, 2, "success")
    later = run_info(1, 3, state, attempt=2)
    later["created_at"] = run_info(1, 1, state)["created_at"]
    tied = run_info(3, 2, state)
    for history, latest in (([previous, later], later), ([tied, previous], tied)):
        passed, line = related_checks.gate_decision(history, "s")
        assert passed is (word == "Passed")
        assert line.startswith(f"{word}: run {latest['id']}, attempt {latest['run_attempt']}, started {latest['run_started_at']}")
    assert related_checks.gate_decision([previous, tied], "s")[0]  # First returned wins the tie.


@pytest.mark.xfail(strict=True, raises=Unnoticed, reason="Q73 Creation time is described as a start even when no start is known")
def test_unstarted_queue_entry():
    queued = run_info(2, 2, "queued")
    queued["run_started_at"] = None
    green, line = related_checks.gate_decision([queued, run_info(1, 1, "success")], "s")
    assert not green and line.startswith("Waiting:") and "(queued)" in line
    if f"started {queued['created_at']}" in line:
        raise Unnoticed(line)


def test_one_bracket_is_one_reason(tmp_path):
    name = FILE + "::test_probe"
    path = tmp_path / "reasons.txt"
    path.write_text(f"[camera / driver]\n{name}\n", encoding="utf-8")
    listed = outcomes.known(path)
    assert outcomes.join([{name: [("skipped", "camera / driver")]}], listed) == ([], [])
    two = [{name: [("skipped", why)]} for why in ("camera", "driver")]
    assert outcomes.join(two, listed)[1]
    path.write_text(f"[camera]\n[driver]\n{name}\n", encoding="utf-8")
    assert outcomes.join(two, outcomes.known(path)) == ([], [])


@pytest.mark.xfail(strict=True, raises=Unnoticed, reason="Q70 Captured output of a failure can publish the user")
def test_failure_printing_environment(package, monkeypatch):
    monkeypatch.setenv("SAMPLE_ACCOUNT", "synthetic-user")
    monkeypatch.setenv("SAMPLE_NODE", "synthetic-node")
    (package / FILE).write_text("""
import os, platform, getpass
platform.node = lambda: os.environ['SAMPLE_NODE']
getpass.getuser = lambda: os.environ['SAMPLE_ACCOUNT']
def test_state():
    print("identity", platform.node(), getpass.getuser())
    print("setting", os.environ["SAMPLE_ACCOUNT"])
    assert False
""", encoding="utf-8")
    (row,), text = collect(package, FILE, expected=1)
    assert row.get("outcome") == "failed" and row.get("entered") == "yes"
    assert "synthetic-user" not in ET.tostring(row, encoding="unicode")
    assert "identity <host>" in text and "setting " in text
    if "synthetic-user" in text:
        raise Unnoticed("Only the host was removed from captured output")


@pytest.mark.xfail(strict=True, raises=Unnoticed, reason="Q71 A host used at runtime becomes a protected parameter ID")
def test_dynamic_host_in_id(package, monkeypatch):
    monkeypatch.setenv("SAMPLE_NODE", "synthetic-node")
    (package / FILE).write_text("""
import os, platform, pytest
platform.node = lambda: os.environ["SAMPLE_NODE"]
@pytest.mark.parametrize("node", [platform.node()])
def test_node(node):
    pytest.skip("no reader")
""", encoding="utf-8")
    (row,), text = collect(package, FILE, "-v", "-v")
    lines, good = report(package)
    assert not good and row.get("outcome") == "skipped"
    if any("synthetic-node" in part for part in (text, row.get("name"), "\n".join(lines))):
        raise Unnoticed("A runtime host was preserved as if written literally in the source")


@pytest.mark.xfail(strict=True, raises=Unnoticed, reason="Q74 A later retry outside the first page is never considered")
def test_later_retry_on_an_older_page(monkeypatch):
    import json
    from types import SimpleNamespace

    runs = [run_info(number, 2, "success") for number in range(51, 1, -1)]
    retry = run_info(1, 3, "failure", attempt=2)
    retry["created_at"] = run_info(1, 1, "failure")["created_at"]
    runs.append(retry)
    assert not related_checks.gate_decision(runs, "s")[0]

    def page(command, **opts):
        assert command[:2] == ["gh", "api"]
        # A list ordered by original creation. A retry changes start time, not creation time.
        query = command[2]
        rows = runs[50:] if "page=2" in query else runs[:50] if "per_page=50" in query and "--paginate" not in command else runs
        return SimpleNamespace(stdout=json.dumps(rows))

    monkeypatch.setattr(related_checks.subprocess, "run", page)
    history = related_checks.full_regression_runs("sample", "s")
    if related_checks.gate_decision(history, "s")[0]:
        raise Unnoticed("The newest start is absent from the single page")


@pytest.mark.xfail(strict=True, raises=Unnoticed, reason="Q75 A change of role mapping in the test splits its own record")
def test_identity_across_changes_of_roles(package):
    (package / FILE).write_text("""
from pathlib import Path
import pytest
from scripts.ci import record
@pytest.mark.parametrize("sample", ["/lab/work/probe"])
def test_role(sample, monkeypatch):
    monkeypatch.setattr(record, "_known", lambda: {"/lab/work": "work"})
    assert record.public(sample) == "<work>/probe"
    Path("called").touch()
""", encoding="utf-8")
    rows, _ = collect(package, FILE)
    assert (package / "called").exists()
    if not report(package)[1] or [(r.get("outcome"), r.get("entered")) for r in rows] != [("passed", "yes")]:
        raise Unnoticed("The same test changed its recorded name between collection and reporting")
