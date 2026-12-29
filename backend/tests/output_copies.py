"""An installation with one registered output folder, for tests that move or remove real copies of inspected photos.

The cross-reader's file keeps a copy of these helpers. The two become one when the withheld list is emptied."""
from concurrent.futures import ThreadPoolExecutor
import sys

import pytest

from backend.api.v2 import copy_records, inspection, live_copies as live
from backend.tests.test_copy_retention_2026_12_22 import Installation, opened

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux installation")   # for the files that import it
NAME = "a" * 32 + "-1-image.jpg"
WRITTEN = 1_800_000_000


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.delenv("MODU_INSPECTION_FOLDERS", raising=False)
    out = tmp_path / "output"
    out.mkdir()
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(out))
    project = tmp_path / "data" / "projects" / "sample"
    project.mkdir(parents=True)
    server = Installation(project.parent)
    server.register("보관함", output=out)
    server.out = out
    server.project = dict(project_dir=str(project))
    with ThreadPoolExecutor(1) as recorder:
        monkeypatch.setattr(live, "_recorder", recorder)
        yield server


def publish(site, folder=live.REVIEW, name=NAME):
    """A copy that the program wrote and has on record."""
    category = site.out / folder
    category.mkdir(exist_ok=True)
    source = site.data / "source"
    source.write_bytes(b"original")
    with opened(site.out) as root, opened(category) as dest:
        item = inspection.copy_file(source, dest, name)
        assert item is not None
        site.records("보관함", root).wrote([(f"{folder}/{name}", item)])
    with copy_records.connection(site.data) as db, db:
        assert db.execute("update copies set written_at=? where path=?", (WRITTEN, f"{folder}/{name}")).rowcount == 1
    return category / name


def drain():
    """Wait until the new places of moved copies are on record. Two threads write them: one after a move that was looked
    at (``live_copies._recorder``), one in the order of the renames (``copy_records._writer``)."""
    live._recorder.submit(lambda: None).result(timeout=30)
    copy_records._writer.submit(lambda: None).result(timeout=30)
