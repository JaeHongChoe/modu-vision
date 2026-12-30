"""Sixth reading. Exercise the lane guard on small real pytest trees, and the two halves of a move."""
import hashlib
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

import pytest
from PIL import Image, PngImagePlugin

from backend.api.v2 import duplicate_labels, store
from backend.tests.label_save_sequences import Site
from scripts.ci import nowhere, suite


class UnseenSkip(AssertionError):
    pass


def check_guard(root, source):
    path = "backend/tests/test_use.py"
    folder = (root / path).parent
    folder.mkdir(parents=True)
    (root / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (folder / "__init__.py").touch()
    (root / path).write_text("import pytest\n" + source, encoding="utf-8")
    assert suite.discover("backend", root) == [path]
    assert all(not suite.discover(lane, root) for lane in suite.MARKERS)
    if "@pytest.mark.skip" in source:
        assert nowhere._collect(root, [path], {})[0][0][:2] == (path, "test_use")
    if not nowhere.nowhere(root, processes=1):
        raise UnseenSkip(source)


@pytest.mark.xfail(strict=True, raises=UnseenSkip, reason="Q53 unconditional skip inside the body")
def test_body_that_always_skips(tmp_path):
    check_guard(tmp_path, "def test_use():\n    pytest.skip('waiting')\n    assert False\n")


@pytest.mark.xfail(strict=True, raises=UnseenSkip, reason="Q54 the skip decorator needs no parentheses")
def test_plain_skip_mark(tmp_path):
    check_guard(tmp_path, "@pytest.mark.skip\ndef test_use(): assert False\n")


class MissingHash(AssertionError):
    pass


@pytest.mark.xfail(strict=True, raises=MissingHash, reason="Q55 the path lookup precedes the catalogue commit")
def test_fill_during_rename(tmp_path, monkeypatch):
    site = Site(tmp_path, "classification", 3)
    photos = sorted(site.rows().items(), key=lambda item: item[1]["added_at"])
    pid, row = photos[6]
    old = store.photo_path(site.project, row)
    peer, other = photos[2]
    copy = store.photo_path(site.project, other)
    info = PngImagePlugin.PngInfo()
    info.add_text("note", "copy")
    with Image.open(old) as image:
        pixel = duplicate_labels.pixel_digest(image)
        image.save(copy, pnginfo=info)
    digest = hashlib.sha256(copy.read_bytes()).hexdigest()
    assert digest != row["sha256"] and row["label"] == other["label"]
    label = next(name for name in site.classes if name != row["label"])
    with store.transaction(site.project) as state:
        state[duplicate_labels.UPRIGHT] = dict(checked=True, hashes={})
        state["photos"][peer].update(sha256=digest, pixelSha256=pixel)
    listed, moved, retried = Event(), Event(), Event()
    read, replace = Path.read_bytes, os.replace

    def read_bytes(path):
        if path == old:
            if not listed.is_set():
                listed.set()
                assert moved.wait(15)
            else:
                retried.set()
        return read(path)

    def rename(src, dst, *args, **kwargs):
        result = replace(src, dst, *args, **kwargs)
        if src == old:
            moved.set()
            # A locked second lookup can proceed after the move commits.
            retried.wait(2)
        return result

    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    monkeypatch.setattr(os, "replace", rename)
    with ThreadPoolExecutor(1) as pool:
        filling = pool.submit(duplicate_labels.fill_pixel_hashes, site.project)
        assert listed.wait(15)
        site.api.post(site.base + "/photos/move", json=dict(
            ids=[pid], label=label, revisions={pid: row["revision"]})).raise_for_status()
        filling.result()
    current = site.rows()[pid]
    assert moved.is_set() and current["label"] == label and current["sha256"] == row["sha256"]
    assert current["revision"] > row["revision"] and store.photo_path(site.project, current).is_file()
    if not current.get("pixelSha256"):
        assert retried.is_set()
        def conflict():
            return any(current["name"] in group["photos"] for group in duplicate_labels.groups(store.read_state(site.project)))

        assert not conflict()
        assert duplicate_labels.fill_pixel_hashes(site.project) == 1
        assert conflict()
        assert site.rows()[pid]["pixelSha256"]
        raise MissingHash("Only a later fill sees the new path")


@pytest.mark.xfail(strict=True, raises=UnseenSkip, reason="Q56 a skipped module hides individual skips in the engine collection")
def test_module_opens_but_test_stays_closed(tmp_path):
    path = "backend/tests/test_use.py"
    file = tmp_path / path
    file.parent.mkdir(parents=True)
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    engine = "MODU_" + "GETITUNE_PYTHON"
    file.write_text(
        f"import os, pytest\nif not os.getenv('{engine}'):\n"
        "    pytest.skip('no engine', allow_module_level=True)\n"
        "def test_available(): pass\n"
        "@pytest.mark.skipif(True, reason='waiting')\ndef test_never(): assert False\n",
        encoding="utf-8")
    assert suite.discover("engine", tmp_path) == [path]
    assert nowhere._collect(tmp_path, [path], {})[0] == [(path, "", "no engine")]
    assert nowhere._collect(tmp_path, [path], {engine: "present"})[0] == [(path, "test_never", "waiting")]
    if not nowhere.nowhere(tmp_path, processes=1):
        raise UnseenSkip("test_never")


@pytest.mark.parametrize("fixture, source, chosen", [
    ("(autouse=True)", "def test_it(): pass\n", True),
    ("(name='engine')", "def test_it(engine): pass\n", True),
    ("", "import pytest\n@pytest.fixture\ndef model(train): pass\ndef test_it(model): pass\n", True),
    ("(autouse=False)", "def test_it(): pass\n", False),
    ("", "import pytest\n@pytest.fixture\ndef train(): pass\ndef test_it(train): pass\n", False),
], ids=["auto", "named", "nested", "manual", "shadowed"])
def test_five_omitted_combinations(tmp_path, fixture, source, chosen):
    """The five through-another combinations, including the cases where the fixture is not used."""
    folder = tmp_path / "backend/tests"
    folder.mkdir(parents=True)
    (folder / "conftest.py").write_text(
        f"import os, pytest\n@pytest.fixture{fixture}\ndef engine():\n"
        "    if not os.getenv('MODU_" + "GETITUNE_PYTHON'): pytest.skip('')\n"
        "@pytest.fixture\ndef train(engine): pass\n", encoding="utf-8")
    (folder / "test_sample.py").write_text(source, encoding="utf-8")
    assert ("backend/tests/test_sample.py" in suite.discover("engine", tmp_path)) is chosen
