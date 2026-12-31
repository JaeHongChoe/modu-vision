"""Eighth reading. Exercise the hosted recorder with small, real pytest runs."""
import os
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

from scripts.ci import outcomes, related_checks

FILE = "backend/tests/test_sample.py"


class Unnoticed(AssertionError):
    """Only the observation, never a failed setup, is an expected failure."""


@pytest.fixture
def package(tmp_path, monkeypatch):
    root, results = tmp_path / "tree", tmp_path / "results"
    (root / FILE).parent.mkdir(parents=True)
    (root / "backend/pytest.ini").write_text("[pytest]\naddopts=--import-mode=importlib\n", encoding="utf-8")
    monkeypatch.setattr(outcomes, "LANES", {"backend": (1, 1)})
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "1")
    return root, results


def record(package, source, *, lane="backend", attempt=1, expected=0):
    root, results = package
    (root / FILE).write_text("import pytest\nfrom pathlib import Path\n" + source, encoding="utf-8")
    xml = results / f"outcomes-{lane}/0.xml"
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTEST_", "MV_", "MODU_"))}
    env.update(PYTHONPATH=str(related_checks.ROOT), GITHUB_RUN_ATTEMPT=str(attempt))
    # The next lane can rewrite this fresh package with the same size and timestamp.
    # Keep the node ID stable without leaving bytecode for that lane to reuse.
    job = subprocess.run(
        [sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "scripts.ci.record",
         f"--record={xml}", f"--basetemp={root / 'temp'}", "backend/tests"],
        cwd=root, env=env, capture_output=True,
    )
    assert job.returncode == expected
    assert ET.parse(xml).getroot().get("attempt") == str(attempt)
    return xml


def report(package, listed=None):
    root, results = package
    return outcomes.report(results, root, listed or {})


def test_two_combinations_one_name(package):
    root, _ = package
    xml = record(package, """
@pytest.fixture(autouse=True)
def available(camera, mode):
    if (camera, mode) == ('a-b', 'c'):
        Path('skipped').touch()
        pytest.skip('no camera')
@pytest.mark.parametrize('mode', ['c', 'b-c'])
@pytest.mark.parametrize('camera', ['a-b', 'a'])
def test_pair(camera, mode):
    Path(camera + '_' + mode).touch()
""")
    assert (root / "skipped").exists() and not (root / "a-b_c").exists()
    assert all((root / pair).exists() for pair in ("a-b_b-c", "a_c", "a_b-c"))
    lines, good = report(package)
    if good:
        raise Unnoticed(len(ET.parse(xml).findall("test")), lines)


def test_decorator_without_wrapped(package):
    root, _ = package
    xml = record(package, """
def with_camera(fn):
    def check():
        if Path('camera').exists():
            return fn()
    return check
@with_camera
def test_image():
    Path('entered').touch()
""")
    assert not (root / "entered").exists()
    lines, good = report(package)
    if good:
        raise Unnoticed(ET.parse(xml).find("test").attrib, lines)


def test_spaces_in_skip_path(package):
    xml = record(package, """
def test_source():
    pytest.skip('missing /Synthetic Folder/drawing.bin')
""")
    row = ET.parse(xml).find("test")
    assert row.get("outcome") == "skipped" and row.get("entered") == "yes"
    lines, good = report(package)
    assert not good
    if "drawing.bin" in row.get("why", "") or "drawing.bin" in "\n".join(lines):
        raise Unnoticed("The synthetic file name survived into the public record or summary")


def decision(latest, previous=False):
    old = dict(head_sha="x", status="completed", conclusion="success", run_started_at="2026-12-30T00:00:00Z")
    new = dict(old, status="in_progress" if latest is None else "completed", conclusion=latest, run_started_at="2026-12-31T00:00:00Z")
    return related_checks.gate_decision([old, new] if previous else [new], "x")[0]


def test_latest_red_and_no_completed_run():
    assert not decision("failure", previous=True)
    assert not decision(None) and not decision("cancelled")
    assert not related_checks.gate_decision([], "x")[0]
    assert decision("success")


@pytest.mark.parametrize("latest", [None, "cancelled"])
def test_latest_start_after_success(latest):
    if decision(latest, previous=True):
        raise Unnoticed(latest)


def test_skip_words(package, monkeypatch):
    monkeypatch.setattr(outcomes, "LANES", {"backend": (1, 1), "engine": (1, 1)})
    for lane, why in (("backend", "camera"), ("engine", "driver")):
        record(package, f"def test_pair(): pytest.skip({why!r})\n", lane=lane)
    listed = {FILE + "::test_pair": "camera / driver"}
    assert report(package, listed)[1]
    assert not report(package, {FILE + "::test_pair": "lens"})[1]
    for lane in ("backend", "engine"):
        xml = record(package, "def test_pair(): pytest.skip('camera / driver')\n", lane=lane)
        assert ET.parse(xml).find("test").get("why") == "camera / driver"
    if report(package, listed)[1]:
        raise Unnoticed("The two original reasons have both changed")


def test_partial_retry_and_full_retry(package, monkeypatch):
    monkeypatch.setattr(outcomes, "LANES", {"backend": (1, 1), "engine": (1, 1)})
    source = """
def test_probe():
    import os
    assert os.environ['GITHUB_RUN_ATTEMPT'] == '2' or Path('available').exists()
"""
    root, _ = package
    first = record(package, source, expected=1)
    row = ET.parse(first).find("test")
    assert row.get("outcome") == "failed" and row.get("entered") == "yes"
    (root / "available").touch()
    record(package, source, lane="engine")
    assert report(package)[1]  # Execution, not success. The producer itself failed.
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "2")
    record(package, source, attempt=2)
    lines, good = report(package)
    assert not good and "Run all jobs again" in "\n".join(lines)
    record(package, source, lane="engine", attempt=2)
    assert report(package)[1]
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "3")
    assert not report(package)[1]


def test_setup_and_inside_body(package):
    xml = record(package, """
@pytest.fixture
def needs_camera():
    pytest.xfail("camera")
def test_first(needs_camera):
    pass
def test_second():
    pytest.xfail("camera")
def test_third():
    pytest.skip("driver")
""")
    assert [(r.get("outcome"), r.get("entered")) for r in ET.parse(xml).findall("test")] == [
        ("expected failure", "no"), ("expected failure", "yes"), ("skipped", "yes"),
    ]
    assert not report(package, {FILE + "::test_third": "driver"})[1]
