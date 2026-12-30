"""Seventh reading. Real pytest result files from tiny synthetic packages, plus a concurrent catalogue move."""
import hashlib
import os
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest
from PIL import Image

from backend.api.v2 import duplicate_labels, store
from backend.tests.label_save_sequences import Site
from scripts.ci import outcomes, related_checks, suite

FILE = "backend/tests/test_one.py"


class Unnoticed(AssertionError):
    """Limit expected failures to the final observation, after checking the setup."""


@pytest.fixture
def package(tmp_path, monkeypatch):
    root, results = tmp_path / "tree", tmp_path / "results"
    (root / FILE).parent.mkdir(parents=True)
    (root / "backend/pytest.ini").write_text("[pytest]\naddopts=--import-mode=importlib\n", encoding="utf-8")
    monkeypatch.setattr(outcomes, "LANES", {"backend": (1, 1)})
    return root, results


def run(package, source, *, more=(), expected=0):
    root, results = package
    (root / FILE).write_text("import pytest\n" + source, encoding="utf-8")
    result = results / "outcomes-backend/0.xml"
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTEST_", "MV_", "MODU_"))}
    job = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--junitprefix=backend",
                          f"--junitxml={result}", f"--basetemp={root / 'temp'}", "backend/tests", *more], cwd=root, env=env, capture_output=True)
    assert job.returncode == expected
    return result


def must_notice(package, listed=None):
    root, results = package
    lines, good = outcomes.report(results, root, listed or {})
    if good:
        raise Unnoticed(lines)


@pytest.mark.xfail(strict=True, raises=Unnoticed, reason="Q58 deselection removes one collected parameter from the proof")
def test_deselected_parameter(package):
    root, _ = package
    (root / "backend/tests/conftest.py").write_text(
        "def pytest_collection_modifyitems(config, items):\n"
        "    gone = [item for item in items if item.name.endswith('[second]')]\n"
        "    assert len(gone) == 1\n"
        "    config.hook.pytest_deselected(items=gone)\n"
        "    items[:] = [item for item in items if item not in gone]\n", encoding="utf-8")
    xml = run(package, "@pytest.mark.parametrize('part', ['first', 'second'])\n"
                       "def test_part(part): assert part == 'first'\n")
    assert list(outcomes.read([xml], root)) == [FILE + "::test_part[first]"]
    must_notice(package)


@pytest.mark.xfail(strict=True, raises=Unnoticed, reason="Q59 xfail during fixture setup counts as a run")
def test_setup_xfail(package):
    root, _ = package
    xml = run(package, "@pytest.fixture\ndef device(): pytest.xfail('not installed')\n"
                       "def test_use(device):\n    from pathlib import Path\n    Path('entered').touch()\n")
    assert not (root / "entered").exists()
    assert ET.parse(xml).find(".//skipped").get("type") == "pytest.xfail"
    must_notice(package)


@pytest.mark.xfail(strict=True, raises=Unnoticed, reason="Q60 a skip exception survives a different prerequisite")
def test_wrong_prerequisite(package):
    root, _ = package
    xml = run(package, "@pytest.mark.skip(reason='missing camera')\ndef test_use(): pass\n")
    name = FILE + "::test_use"
    assert outcomes.read([xml], root)[name] == [("skipped", "missing camera")]
    must_notice(package, {name: "needs a GPU"})


@pytest.mark.xfail(strict=True, raises=Unnoticed, reason="Q61 an existing but empty lane result counts")
def test_empty_lane_result(package, monkeypatch):
    root, results = package
    run(package, "def test_use(): pass\n")
    monkeypatch.setattr(outcomes, "LANES", {"backend": (1, 1), "engine": (1, 1)})
    must_notice(package)
    empty = results / "outcomes-engine/0.xml"
    empty.parent.mkdir()
    empty.write_text('<testsuites><testsuite tests="0"/></testsuites>', encoding="utf-8")
    assert not outcomes.read([empty], root)
    must_notice(package)


def test_names_and_parameters(package):
    root, results = package
    other = root / "backend/tests/group/test_one.py"
    other.parent.mkdir()
    other.write_text("def test_same(): pass\n", encoding="utf-8")
    run(package, "@pytest.mark.skip(reason='absent')\ndef test_same(): pass\n"
                 "@pytest.mark.parametrize('part', ['a.b', 'c::d'])\ndef test_part(part):\n"
                 "    if part == 'c::d': pytest.skip('absent')\n")
    closed = {FILE + "::test_same": "absent", FILE + "::test_part[c::d]": "absent"}
    assert outcomes.report(results, root, closed)[1]
    must_notice(package, {FILE + "::test_same": "absent"})
    must_notice(package, {**closed, FILE + "::old_name": "absent"})
    must_notice(package, {**closed, FILE + "::test_part[a.b]": "absent"})


def test_result_fields(package):
    """Never print the file contents. The property, captured text and location are all synthetic."""
    root, _ = package
    xml = run(package, "def test_example(tmp_path, record_property):\n"
                       "    record_property('example', 'synthetic-attribute')\n"
                       "    print('synthetic-output')\n"
                       "    assert False, 'synthetic-value ' + str(tmp_path)\n", expected=1)
    tree = ET.parse(xml)
    assert tree.find(".//testsuite").get("hostname")
    assert tree.find(".//property").get("value") == "synthetic-attribute"
    failure = tree.find(".//failure")
    assert "synthetic-value" in failure.text and str(root.parent) in failure.text
    print("JUnit captured output in failure", "synthetic-output" in failure.text)


def test_real_fast_selection(tmp_path, monkeypatch):
    output, summary = tmp_path / "out", tmp_path / "summary"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    # Estimate the reviewed tree without counting this new file itself.
    chosen = [item for item in related_checks.select_pytest(["backend/api/v2/store.py"])
              if item != "backend/tests/test_crosscheck_late_seventh_2026_12_30.py"]
    assert not suite.plan(chosen, 4, 3)
    assert output.read_text(encoding="utf-8") == "fits=false\n"
    assert "None of them was started" in summary.read_text(encoding="utf-8")
    sha = "a" * 40
    assert not related_checks.gate_decision([], sha)[0]
    success = dict(head_sha=sha, status="completed", conclusion="success")
    assert related_checks.gate_decision([dict(success, conclusion="failure"), success], sha)[0]


@pytest.mark.xfail(strict=True, raises=Unnoticed, reason="Q62 orientation check trusts a different file under the old name")
def test_reused_name_at_orientation_check(tmp_path, monkeypatch):
    site = Site(tmp_path, "classification", 3)
    rows = sorted(site.rows().items(), key=lambda item: item[1]["added_at"])
    (turned, first), (plain, second) = rows[1:3]
    assert first["label"] != second["label"]
    # Site starts with legacy label folders. Use the folder a previous move would have chosen.
    store.photo_path(site.project, first).unlink()
    folder = store.class_folder(first["label"])
    old = store.photo_path(site.project, dict(first, storageFolder=folder))
    old.parent.mkdir(exist_ok=True)
    other = store.photo_path(site.project, second).with_name(old.name)
    store.photo_path(site.project, second).unlink()
    exif = Image.Exif()
    exif[274] = 6
    color = (11, 22, 33)
    original = Image.new("RGB", (32, 24), color)
    upright = Image.new("RGB", (24, 32), color)
    original.save(old, exif=exif)
    upright.save(other)
    digest = hashlib.sha256(old.read_bytes()).hexdigest()
    expected = duplicate_labels.pixel_digest(upright)
    with store.transaction(site.project) as state:
        state[duplicate_labels.UPRIGHT] = dict(checked=False, hashes={})
        state["photos"][turned].update(storageFolder=folder, sha256=digest,
                                       pixelSha256=duplicate_labels.pixel_digest(original))
        state["photos"][plain].update(sha256=hashlib.sha256(other.read_bytes()).hexdigest(),
                                      file=old.name, pixelSha256=expected)
    look = duplicate_labels._upright_hashes
    moved = []

    def before(*args):
        if not moved:
            for pid, row, label in [(turned, first, site.classes[2]), (plain, second, first["label"])]:
                site.api.post(site.base + "/photos/move", json=dict(
                    ids=[pid], label=label, revisions={pid: row["revision"]})).raise_for_status()
                moved.append(pid)
        return look(*args)

    monkeypatch.setattr(duplicate_labels, "_upright_hashes", before)
    duplicate_labels.fill_pixel_hashes(site.project)
    assert moved == [turned, plain]
    current = site.rows()
    assert current[turned]["label"] == site.classes[2] and current[plain]["label"] == first["label"]
    assert store.photo_path(site.project, current[plain]) == old
    with Image.open(store.photo_path(site.project, current[turned])) as image:
        assert duplicate_labels.pixel_digest(image) == expected
    duplicate_labels.fill_pixel_hashes(site.project)
    state = store.read_state(site.project)
    kept = state[duplicate_labels.UPRIGHT]
    if kept["checked"] and digest not in kept["hashes"]:
        assert not any({turned, plain} <= set(group) for group in duplicate_labels.same_pictures(state))
        raise Unnoticed("A second fill also skips the moved photo")
    assert kept["hashes"][digest] == expected


@pytest.mark.xfail(strict=True, raises=Unnoticed, reason="Q60 a test with devices hidden is listed as requiring a free GPU")
def test_hidden_devices_reason():
    name = "backend/tests/test_getitune_cuda.py::test_cuda_request_with_hidden_devices_fails_before_admission"
    reason = outcomes.known().get(name, "")
    if "needs a free GPU" in reason:
        raise Unnoticed(reason)
