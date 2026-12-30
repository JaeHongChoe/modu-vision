"""The joined result of the full regression (``scripts/ci/outcomes.py``) tells every test that no lane ran, and the fast lane
starts nothing that it cannot finish (``docs/rebuild/late-requests-second-2026-12-30.md``, sixth reading)."""
import json
import os
from pathlib import Path
import subprocess
import sys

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

    def run(source, listed=(), engine=True):
        (root / FILE).write_text("import pytest\n" + source, encoding="utf-8")
        for lane, more in (("backend", {}), ("engine", {ENGINE: sys.executable})):
            if lane == "backend" or engine:
                subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", FILE, "--junitprefix=backend",
                                f"--junitxml={results / f'outcomes-{lane}' / '0.xml'}"], cwd=root, env=dict(env, **more), capture_output=True)
        lines, good = outcomes.report(results, root, dict.fromkeys(listed, "a reason"))
        return [line.split("    ")[0] for line in lines if line.startswith("backend/")], good, "\n".join(lines)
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
    ("@pytest.fixture\ndef broken(): assert False\ndef test_it(broken): pass\n", []),   # red in its own lane
], ids=["body", "bare mark", "module opens", "a tool", "a helper", "never started", "whole file", "engine", "fails there", "expected",
        "error"])
def test_a_test_that_every_lane_skipped_is_told(lanes, source, told):
    names = ["::".join(filter(None, [FILE, name])) for name in told]
    found, good, text = lanes(source)
    assert found == names and good is not bool(told), text
    assert ("NOT every test" in text) is bool(told)
    if told:
        assert lanes(source, names)[:2] == ([], True), "named on the list"


def test_the_list_cannot_name_what_runs_or_is_gone(lanes):
    found, good, text = lanes("def test_it(): pass\n", [FILE + "::test_it", FILE + "::test_gone"])
    assert found == [FILE + "::test_gone", FILE + "::test_it"] and not good
    assert "no lane collected it" in text and "a lane runs it" in text


def test_a_lane_without_results_and_a_file_without_tests_are_told(lanes):
    _, good, text = lanes("def test_it(): pass\n", engine=False)
    assert not good and "outcomes-engine: 0 of 1 result files" in text
    found, good, text = lanes("def helper(): pass\n")
    assert found == [FILE] and not good and "No lane collected anything" in text


@pytest.mark.parametrize("text", ["a.py::test_it\n", "[one]\na.py::test_it\n[two]\na.py::test_it\n"])
def test_every_line_of_the_list_has_one_reason(tmp_path, text):
    path = tmp_path / "list.txt"
    path.write_text(text)
    with pytest.raises(ValueError):
        outcomes.known(path)


def test_every_test_on_the_list_is_there_and_is_skipped(tmp_path):
    """On this machine, without an engine and without the weights that its home may hold. The joined result of the full regression says the same for all lanes."""
    listed = [test for test in outcomes.known() if test.startswith("backend/")]
    env = {key: value for key, value in os.environ.items()
           if not key.startswith(("MODU_", "MV_", "PYTEST_", "TORCH_HOME", "HF_", "XDG_CACHE", "VISION_QA_", "VISION_AI_STUDIO_REAL"))}
    (tmp_path / "home").mkdir()
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--basetemp={tmp_path / 't'}", *listed,
                           "--junitprefix=backend", f"--junitxml={tmp_path / '0.xml'}"], cwd=ROOT,
                          env=dict(env, CUDA_VISIBLE_DEVICES="", HOME=str(tmp_path / "home")),
                          capture_output=True, encoding="utf-8", errors="replace")
    assert done.returncode in (0, 5), done.stdout[-3000:] + done.stderr[-3000:]
    seen = outcomes.read([tmp_path / "0.xml"])
    assert {test for test, states in seen.items() if {state for state, _ in states} != {"skipped"}} == set()
    assert seen.keys() == set(listed)
    source = {test: test.split("::")[1].split("[")[0] for test in outcomes.known() if not test.startswith("backend/")}
    assert all(f"def {name}(" in (ROOT / test.split("::")[0]).read_text(encoding="utf-8") for test, name in source.items())


def test_every_lane_leaves_its_results_and_nothing_else():
    jobs, kept = workflow("ci.yml")["jobs"], {}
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
