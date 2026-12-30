"""The joined result of the full regression (``scripts/ci/outcomes.py``) tells every test that no lane ran, and the fast lane
starts nothing that it cannot finish (``docs/rebuild/late-requests-second-2026-12-30.md``, sixth and seventh reading)."""
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import xml.etree.ElementTree as ElementTree

import pytest
import yaml

from scripts.ci import outcomes, related_checks, suite

ROOT = Path(__file__).parents[2]
ENGINE = "MODU_" + "GETITUNE_PYTHON"
FILE = "backend/tests/test_use.py"
ONLY_THERE = f"import os\nif not os.getenv('{ENGINE}'): pytest.skip('no engine', allow_module_level=True)\n"


def workflow(name):
    return yaml.safe_load((ROOT / ".github/workflows" / name).read_text(encoding="utf-8"))


@pytest.fixture
def lanes(tmp_path, monkeypatch):
    """Run a small tree as the processor lane and the engine lane do, and join what they leave."""
    monkeypatch.setattr(outcomes, "LANES", dict(backend=(1, 1), engine=(1, 1)))
    root, results = tmp_path / "tree", tmp_path / "results"
    (root / "backend/tests").mkdir(parents=True)
    (root / "backend/pytest.ini").write_text("[pytest]\n")
    env = {key: value for key, value in os.environ.items() if not key.startswith(("MODU_", "MV_", "PYTEST_"))}

    def run(source, listed=None, engine=True):
        (root / FILE).write_text("import pytest\n" + source, encoding="utf-8")
        for lane, more in (("backend", {}), ("engine", {ENGINE: sys.executable})):
            if lane == "backend" or engine:
                subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", FILE, "-p", "scripts.ci.record",
                                "--record", str(results / f"outcomes-{lane}" / "0.xml")], cwd=root, capture_output=True,
                               env=dict(env, PYTHONPATH=str(ROOT), GITHUB_RUN_ATTEMPT=os.environ.get("GITHUB_RUN_ATTEMPT", "1"), **more))
        lines, good = outcomes.report(results, root, listed or {})
        return dict(line[:-1].split("    (") if "    (" in line else (line, "") for line in lines if line.startswith("backend/")), good, "\n".join(lines)
    return run


@pytest.mark.parametrize("source, told", [
    ("def test_it():\n    pytest.skip('waiting')\n    assert False\n", ["test_it"]),                                       # Q53
    ("@pytest.mark.skip\ndef test_it(): assert False\n", ["test_it"]),                                                     # Q54
    (ONLY_THERE + "def test_one(): pass\n@pytest.mark.skipif(True, reason='waiting')\ndef test_it(): pass\n", ["test_it"]),   # Q56
    ("import shutil\ndef test_it():\n    if not shutil.which('no-such-tool'): pytest.skip('no tool')\n", ["test_it"]),
    ("def later(): pytest.skip('no')\nclass TestThat:\n    @pytest.mark.parametrize('a', ['x.y', 'z::w'])\n    def test_it(self, a):\n"
     "        if a == 'x.y': later()\n", ["TestThat::test_it[x.y]"]),
    ("@pytest.mark.xfail(run=False)\ndef test_it(): assert False\n", ["test_it"]),
    ("pytest.skip('gone', allow_module_level=True)\n", [""]),
    (ONLY_THERE + "def test_it(): pass\n", []),
    (f"import os\ndef test_it():\n    if not os.getenv('{ENGINE}'): pytest.skip('no engine')\n    assert False\n", []),
    ("@pytest.mark.xfail(strict=True)\ndef test_it(): assert False\n", []),
    ("@pytest.fixture\ndef broken(): assert False\ndef test_it(broken): pass\n", ["test_it"]),
    ("import functools\ndef closed(test):\n    @functools.wraps(test)\n    def inner(): pass\n    return inner\n@closed\ndef test_it(): pass\n", ["test_it"]),
    ("import unittest\nfrom unittest import mock\nclass TestThat(unittest.TestCase):\n    @mock.patch('os.getcwd')\n    def test_it(self, _): pass\n"
     "class TestOther:\n    def test_it(self): pass\n", []),
], ids=["body", "bare mark", "module opens", "a tool", "a helper", "never started", "whole file", "engine", "fails there", "expected",
        "error", "never called", "decorated"])
def test_a_test_that_no_lane_ran_is_told(lanes, source, told):
    names = ["::".join(filter(None, [FILE, name])) for name in told]
    found, good, text = lanes(source)
    assert list(found) == names and good is not bool(told), text
    assert ("NOT every test" in text) is bool(told)
    if told:
        assert lanes(source, found)[:2] == ({}, True), "named on the list with its reason"
        other, good, text = lanes(source, dict.fromkeys(names, "needs a GPU"))
        assert list(other) == names and not good and all(f'and what happens is "{found[name]}"' in text for name in names)


def test_the_list_cannot_name_what_runs_or_is_gone(lanes):
    found, good, text = lanes("def test_it(): pass\n", dict.fromkeys([FILE + "::test_it", FILE + "::test_gone"], "waiting"))
    assert list(found) == [FILE + "::test_gone", FILE + "::test_it"] and not good
    assert "no lane collected it" in text and "a lane runs it" in text


def test_a_lane_without_results_and_a_file_without_tests_are_told(lanes):
    _, good, text = lanes("def test_it(): pass\n", engine=False)
    assert not good and "outcomes-engine: 0 of 1 result files" in text
    found, good, text = lanes("def helper(): pass\n")
    assert list(found) == [FILE] and not good and "No lane collected anything" in text


@pytest.mark.parametrize("text", ["a.py::test_it\n", "[one]\na.py::test_it\n[two]\na.py::test_it\n"])
def test_every_line_of_the_list_has_one_reason(tmp_path, text):
    path = tmp_path / "list.txt"
    path.write_text(text)
    with pytest.raises(ValueError):
        outcomes.known(path)


def test_every_test_on_the_list_is_there_and_is_skipped(tmp_path):
    """On this machine, without an engine and without the weights that its home may hold. The joined result of the full regression says the same for all lanes."""
    listed = {test: why for test, why in outcomes.known().items() if test.startswith("backend/")}
    env = {key: value for key, value in os.environ.items()
           if not key.startswith(("MODU_", "MV_", "PYTEST_", "TORCH_HOME", "HF_", "XDG_CACHE", "VISION_QA_", "VISION_AI_STUDIO_REAL"))}
    (tmp_path / "home").mkdir()
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--basetemp={tmp_path / 't'}", *listed,
                           "-p", "scripts.ci.record", "--record", str(tmp_path / "0.xml")], cwd=ROOT,
                          env=dict(env, CUDA_VISIBLE_DEVICES="", HOME=str(tmp_path / "home")),
                          capture_output=True, encoding="utf-8", errors="replace")
    assert done.returncode in (0, 5), done.stdout[-3000:] + done.stderr[-3000:]
    seen = outcomes.read([tmp_path / "0.xml"])
    assert {test for test, states in seen.items() if {state for state, _ in states} != {"skipped"}} == set()
    assert seen.keys() == listed.keys()
    # The other lanes can stop at a second need. The line names both then.
    assert {test: why for test, ((_, why),) in seen.items() if f" / {why} / " not in f" / {listed[test]} / "} == {}
    source = {test: test.split("::")[1].split("[")[0] for test in outcomes.known() if not test.startswith("backend/")}
    assert all(f"def {name}(" in (ROOT / test.split("::")[0]).read_text(encoding="utf-8") for test, name in source.items())


def test_a_record_of_an_earlier_attempt_is_told(lanes, monkeypatch, tmp_path):
    """A job that ran again and left nothing, and a job that did not run again: what lies there is of the attempt before."""
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "1")
    assert lanes("def test_it(): pass\n")[:2] == ({}, True)
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "2")
    _, good, text = lanes("def test_it(): pass\n", engine=False)
    assert not good and "outcomes-engine: 0.xml is of attempt 1, and the newest is 2" in text and "outcomes-backend: 0.xml is" not in text
    monkeypatch.delenv("GITHUB_RUN_ATTEMPT")   # by hand, on files that were fetched
    assert not outcomes.report(tmp_path / "results", tmp_path / "tree", {})[1]
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "2")
    assert lanes("def test_it(): pass\n")[:2] == ({}, True)
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "3")
    assert not outcomes.report(tmp_path / "results", tmp_path / "tree", {})[1], "only the join ran again"


def test_a_record_holds_four_fields_and_nothing_else(tmp_path):
    """The record of a hosted run is public. Every value below is made up."""
    (tmp_path / "test_use.py").write_text(f"""import platform, pytest, sys
def test_fails(record_property, tmp_path):
    record_property('private-property', 'private-value')
    print('private-output'); print('private-error', file=sys.stderr)
    assert False, f'private-text {{tmp_path}}'
@pytest.fixture
def late():
    yield
    raise RuntimeError('private-teardown')
def test_ends(late): pass
@pytest.mark.xfail(reason='private-expected')
def test_expected(): raise ValueError('private-cause')
@pytest.mark.parametrize('part', ['one', 'two'])
def test_skips(part, tmp_path):
    pytest.skip({{'one': f'no tool in {{tmp_path}}/private-folder', 'two': f'not on {{platform.node()}}\\nprivate-line'}}[part])
def test_windows(): pytest.skip(r'no C:\\Users\\private name\\tool')
""", encoding="utf-8")
    (tmp_path / "test_closed.py").write_text("import pytest\npytest.skip('no engine', allow_module_level=True)\n")
    (tmp_path / "test_wrong.py").write_text("raise RuntimeError('private-import')\n")
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--continue-on-collection-errors", "-p", "scripts.ci.record",
                           "--record", "out/0.xml", "."], cwd=tmp_path, env=dict(os.environ, PYTHONPATH=str(ROOT), GITHUB_RUN_ATTEMPT="7"), capture_output=True)
    assert done.returncode == 1, done.stdout
    text = (tmp_path / "out/0.xml").read_text(encoding="utf-8")
    assert "private" not in text and str(tmp_path) not in text and platform.node() not in text
    tree = ElementTree.fromstring(text)
    assert tree.tag == "outcomes" and tree.attrib == {"attempt": "7"} and {row.tag for row in tree} == {"test"}
    assert not any(row.text or row.tail or len(row) or row.attrib.keys() - {"name", "outcome", "entered", "why"} for row in tree)
    assert {row.get("name"): (row.get("outcome"), row.get("entered"), row.get("why")) for row in tree} == {
        "test_closed.py": ("skipped", "no", "no engine"), "test_wrong.py": ("failed", "no", None),
        "test_use.py::test_ends": ("failed", "yes", None), "test_use.py::test_expected": ("expected failure", "yes", None),
        "test_use.py::test_fails": ("failed", "yes", None), "test_use.py::test_skips[one]": ("skipped", "yes", "no tool in <path>"),
        "test_use.py::test_skips[two]": ("skipped", "yes", "not on <host>"), "test_use.py::test_windows": ("skipped", "yes", "no <path>")}


def test_every_lane_leaves_its_results_and_nothing_else():
    jobs, kept = workflow("ci.yml")["jobs"], {}
    # Only the plugin writes there: no lane makes the full result files of pytest.
    assert "junit" not in str(jobs) and "junit" not in (ROOT / "scripts/ci/suite.py").read_text(encoding="utf-8")
    assert str(jobs).count("-p scripts.ci.record --record") == 3
    for name, job in jobs.items():
        for step in job["steps"]:
            if "upload-artifact" in step.get("uses", ""):
                assert step["if"] == "${{ !cancelled() }}" and step["with"].pop("path") == "${{ runner.temp }}/outcomes/*.xml"
                (axis, parts), = job.get("strategy", {}).get("matrix", {"": [""]}).items()
                kept |= {step["with"]["name"].replace("${{ matrix." + axis + " }}", str(part)):
                         str(job["steps"]).count("outcomes/0.xml") + str(job["steps"]).count("outcomes\\\\0.xml")
                         + str(job["steps"]).count("outcomes\\\\1.xml")
                         or (3 if "--processes 3" in str(job["steps"]) else 1) for part in parts}
                assert step["with"] == {"name": step["with"]["name"], "retention-days": 7, "if-no-files-found": "error", "overwrite": True}
    assert kept == outcomes.expected()
    last = jobs["outcomes"]
    assert set(last["needs"]) == set(outcomes.LANES) and last["if"] == "${{ !cancelled() }}"
    assert last["permissions"] == {"contents": "read", "actions": "read"}
    assert "continue-on-error" not in str(jobs)


# ---------------------------------------------------------------- a selection that the fast lane cannot finish

SHA = "a" * 40


@pytest.fixture
def github(tmp_path, monkeypatch):
    """What GitHub answers for the runs of a workflow. Every question is kept."""
    runs, asked = {}, []

    def answer(command, **_):
        path = command[2]
        asked.append(path)
        found = next((value for key, value in runs.items() if key in path), [])
        return subprocess.CompletedProcess(command, 0, json.dumps(found))
    monkeypatch.setattr(related_checks.subprocess, "run", answer)
    return runs, asked


def test_the_whole_package_is_not_started_and_cannot_be_merged_without_the_full_regression(tmp_path, monkeypatch, capsys, github):
    runs, asked = github
    files, output, summary = tmp_path / "files", tmp_path / "output", tmp_path / "summary"
    files.write_text("\n".join(suite.discover("backend")))
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.setattr(suite, "run", lambda *_: pytest.fail("a part of it was started"))
    monkeypatch.setattr(sys, "argv", ["suite", "backend", "--plan", "--selection", str(files), "--part", "1/4", "--processes", "3"])
    assert suite.main() == 0
    assert output.read_text() == "fits=false\n" and "full regression on this exact head decides" in summary.read_text().replace("\n", " ")

    # The fast lane of this head is green now. The gate asks for the full regression only, and for this commit only.
    gate = ["full-regression", "--repo", "o/r", "--sha", SHA]
    done = dict(head_sha=SHA, status="completed", conclusion="success")
    runs["ci-fast.yml"] = [done]
    for full, passes in (([], False), ([dict(done, head_sha="b" * 40)], False), ([dict(done, status="in_progress", conclusion=None)], False),
                         ([dict(done, conclusion="failure")], False), ([dict(done, conclusion="cancelled")], False),
                         ([dict(done, conclusion="skipped")], False), ([done], True)):
        runs["workflows/ci.yml/"] = full
        assert related_checks.main(gate) == (0 if passes else 1), full
    assert set(asked) == {f"repos/o/r/actions/workflows/ci.yml/runs?head_sha={SHA}&per_page=50"}


@pytest.mark.parametrize("runs, passes", [
    ("failure 2, success 1", False), ("success 1, failure 2", False), ("success 2, failure 1", True), ("timed_out 2, success 1", False),
    ("cancelled 2, success 1", True), ("cancelled 3, failure 2, success 1", False), ("cancelled 1", False),
    ("None 2, success 1", True), ("None 3, failure 2, success 1", False)])
def test_the_newest_completed_full_regression_decides(runs, passes):
    """The number is the hour at which it was started, or started again. ``None`` still runs. A cancelled one says nothing."""
    listed = []
    for run in runs.split(", "):
        told, hour = run.split()
        listed.append(dict(head_sha=SHA, status="in_progress" if told == "None" else "completed", conclusion=None if told == "None" else told,
                           run_started_at=f"2026-12-30T0{hour}:00:00Z"))
    assert related_checks.gate_decision(listed, SHA)[0] is passes


def test_the_gate_runs_for_every_pull_request_on_its_own_head():
    flow = workflow("ci-merge-gate.yml")
    (name, job), = flow["jobs"].items()
    assert "pull_request" in flow["on"] and name == "full-regression" and not {"if", "continue-on-error", "needs"} & job.keys()
    step = job["steps"][-1]
    assert step["run"] == 'python scripts/ci/related_checks.py full-regression --repo "$REPO" --sha "$SHA"'
    assert step["env"]["SHA"] == "${{ github.event.pull_request.head.sha || github.sha }}" and not {"if", "continue-on-error"} & step.keys()
    # A job that waits for the others and is skipped would not make the run red.
    assert all(job.get("if", "") in ("", "${{ !cancelled() }}") for job in workflow("ci.yml")["jobs"].values())


def test_the_limit_is_measured_by_the_longest_process_of_a_part(monkeypatch, capsys):
    monkeypatch.setattr(suite, "SECONDS", {name: {"backend": suite.FAST_MINUTES * 60 + more} for name, more in (("a", 0), ("b", 1))})
    assert suite.plan(["test_a.py"], 4, 3) and not suite.plan(["test_a.py", "test_b.py"], 4, 3)
    assert suite.minutes(["test_a.py"] * 1, 4, 3) == suite.FAST_MINUTES
    steps = {step.get("id") or step.get("name"): step for step in workflow("ci-fast.yml")["jobs"]["backend"]["steps"]}
    assert "--plan" in steps["select"]["run"] and steps[related_checks.FAST_STEP]["if"] == "steps.select.outputs.fits != 'false'"
    assert suite.FAST_MINUTES < workflow("ci-fast.yml")["jobs"]["backend"]["timeout-minutes"]


def test_a_fast_run_that_started_nothing_does_not_count_as_checked(github):
    runs, _ = github
    runs["ci-fast.yml/runs"] = [[1, "a"], [2, "b"], [3, "c"]]
    runs["runs/1/jobs"], runs["runs/2/jobs"], runs["runs/3/jobs"] = ["skipped"] * 4, ["success"] * 4, ["success", "skipped"]
    assert related_checks.passed_fast_heads("o/r", "branch") == ["b"]
