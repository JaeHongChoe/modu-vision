"""Fifth reading. Count actual catalogue passes, without timing assumptions."""
import pytest

from backend.api.v2 import duplicate_labels, input_answers, store
from backend.tests.label_save_sequences import Site
from scripts.ci import related_checks, suite


def count_scans(monkeypatch):
    scans = []
    original = input_answers._photos_digests

    def scan(db):
        scans.append(db.execute("SELECT COUNT(*) FROM photos").fetchone()[0])
        return original(db)

    monkeypatch.setattr(input_answers, "_photos_digests", scan)
    return scans


@pytest.mark.parametrize("task", ["classification", "anomaly"])
def test_move_many_is_one_save(tmp_path, monkeypatch, task):
    site = Site(tmp_path, task, 3)
    selected = list(site.rows().items())[:20]
    scans = count_scans(monkeypatch)
    response = site.api.post(site.base + "/photos/move", json=dict(
        ids=[pid for pid, _ in selected], label=site.classes[1],
        revisions={pid: photo["revision"] for pid, photo in selected}))
    response.raise_for_status()
    assert len(response.json()["items"]) == len(selected)
    print("batch", task, scans)
    assert 1 <= len(scans) <= 4


@pytest.mark.xfail(strict=True, reason="Q50 autouse fixture imported by conftest is absent from engine discovery")
def test_imported_autouse(tmp_path):
    folder = tmp_path / "backend/tests"
    folder.mkdir(parents=True)
    (folder / "__init__.py").touch()
    (folder / "support.py").write_text(
        "import os, pytest\n@pytest.fixture(autouse=True)\ndef engine():\n"
        "    if not os.getenv('MODU_" + "GETITUNE_PYTHON'): pytest.skip('engine')\n", encoding="utf-8")
    (folder / "conftest.py").write_text("from .support import engine\n", encoding="utf-8")
    (folder / "test_use.py").write_text("def test_body(): pass\n", encoding="utf-8")
    assert suite.discover("backend", tmp_path) == ["backend/tests/test_use.py"]
    assert suite.discover("engine", tmp_path) == ["backend/tests/test_use.py"]


@pytest.mark.xfail(strict=True, reason="Q51 the fixture used by the test depends on a relatively imported helper")
@pytest.mark.parametrize("changed", ["support", "conftest"])
def test_changed_fixture(tmp_path, changed):
    folder = tmp_path / "backend/tests"
    folder.mkdir(parents=True)
    (folder / "__init__.py").touch()
    (folder / "support.py").write_text("VALUE = 2\n", encoding="utf-8")
    (folder / "conftest.py").write_text(
        "import pytest\nfrom .support import VALUE\n@pytest.fixture\ndef size(): return VALUE\n", encoding="utf-8")
    (folder / "test_use.py").write_text("def test_body(size): assert size == 2\n", encoding="utf-8")
    selected = related_checks.select_pytest([f"backend/tests/{changed}.py"], tmp_path)
    assert "backend/tests/test_use.py" in selected


class RepeatedScan(AssertionError):
    pass


@pytest.mark.xfail(strict=True, raises=RepeatedScan, reason="Q52 full photo scan for each chunk of 100 at startup")
def test_historical_photos_are_not_all_read_per_chunk(tmp_path, monkeypatch):
    site = Site(tmp_path, "classification", 3, count=301)
    with store.transaction(site.project) as state:
        for photo in state["photos"].values():
            photo.pop("pixelSha256", None)
        state[duplicate_labels.UPRIGHT] = dict(checked=True, hashes={})
    scans = count_scans(monkeypatch)
    assert duplicate_labels.fill_pixel_hashes(site.project) == 301
    print("Q52", scans)
    assert scans and set(scans) == {301}
    if len(scans) >= 4:
        raise RepeatedScan(scans)
