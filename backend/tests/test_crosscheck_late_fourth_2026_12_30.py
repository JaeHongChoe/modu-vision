"""Fourth reading of late requests. Only synthetic catalogues and synthetic test trees."""
import sqlite3
from contextlib import closing

import pytest

from backend.api.v2 import input_answers, model_manifests, photo_pages, store
from backend.tests.test_crosscheck_joins_second_2026_12_29 import GOOD, MODEL, _predict, _three_classes, site  # noqa: F401
from scripts.ci import related_checks, suite


class MissedChange(AssertionError):
    pass


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("damage", ["previous-photo", "sibling-base"])
@pytest.mark.xfail(strict=True, raises=MissedChange, reason="Q41 stale photo evidence with matching write counts")
def test_same_count_other_input(site, monkeypatch, damage):  # noqa: F811
    place = site(GOOD)
    _three_classes(place)
    state = place.state()
    digest = state["jobs"][MODEL]["manifestDigest"]
    pid, row = next((key, p) for key, p in state["photos"].items() if p["label"] == GOOD and p["split"] == "test")
    photo = store.photo_path(place.project, row).read_bytes()
    assert _predict(place, monkeypatch, photo) == "OK"
    other = place.scratches()[0]["id"]
    if damage == "previous-photo":
        # An outside correction, as in the author's lost-change case. Only the old image of the row is wrong.
        with photo_pages.connection(place.project) as db:
            db.execute("""UPDATE photos SET label=?,body=json_set(body,'$.label',?,'$.storageFolder',?) WHERE id=?""",
                       ("균열", "균열", GOOD, pid))
            assert db.execute("""UPDATE photo_changes SET body=(SELECT body FROM photos WHERE id=?) WHERE id=?""",
                              (pid, pid)).rowcount == 1
    else:
        # Two saves from one backup. Take just the genuine BASE row of the other history.
        with closing(sqlite3.connect(":memory:")) as backup:
            with photo_pages.connection(place.project) as db:
                db.backup(backup)
            with store.transaction(place.project, few=True) as changed:
                changed["photos"][other]["revision"] += 1
            with photo_pages.connection(place.project) as db:
                old, = db.execute("SELECT body FROM photo_answers WHERE name='base'").fetchone()
                backup.backup(db)
        with store.transaction(place.project, few=True) as changed:
            changed["photos"][pid].update(label="균열", storageFolder=GOOD, revision=row["revision"] + 1)
        assert _predict(place, monkeypatch, photo) == "REVIEW"
        with photo_pages.connection(place.project) as db:
            db.execute("UPDATE photo_answers SET body=? WHERE name='base'", (old,))
    with photo_pages.connection(place.project) as db:
        accepted = input_answers.kept(db)
    with store.transaction(place.project, few=True) as changed:
        changed["photos"][other]["revision"] += 1
    saved = place.state()
    full = dict(saved)
    with photo_pages.connection(place.project) as db:
        model_manifests.compare_inputs(place.project, full, db)
    assert full["evaluationInputs"][digest] == dict(change="labels", photos=1)
    verdict = _predict(place, monkeypatch, photo)
    print("Q41", damage, accepted, saved["evaluationInputs"][digest], verdict)
    if verdict == "OK":
        raise MissedChange(damage)
    assert verdict == "REVIEW"


@pytest.mark.xfail(strict=True, reason="Q42 an engine fixture from conftest is not followed")
def test_conftest_engine_fixture(tmp_path):
    folder = tmp_path / "backend/tests"
    folder.mkdir(parents=True)
    (folder / "conftest.py").write_text(
        "import pytest, os\n@pytest.fixture\ndef train():\n"
        "    if not os.getenv('MODU_" + "GETITUNE_PYTHON'): pytest.skip('engine')\n    return True\n")
    (folder / "sample_test.py").write_text("def test_it(train): assert train\n")
    selected = suite.discover("engine", tmp_path)
    print("Q42", selected)
    assert "backend/tests/sample_test.py" in selected


@pytest.mark.xfail(strict=True, reason="Q43 a changed helper imported relatively misses its caller")
def test_related_relative_helper(tmp_path):
    folder = tmp_path / "backend/tests"
    folder.mkdir(parents=True)
    (folder / "__init__.py").touch()
    (folder / "helper.py").write_text("VALUE = 1\n")
    (folder / "sample_test.py").write_text("from .helper import VALUE\ndef test_it(): assert VALUE\n")
    selected = related_checks.select_pytest(["backend/tests/helper.py"], tmp_path)
    print("Q43", selected)
    assert "backend/tests/sample_test.py" in selected


def test_discovery_and_shards(tmp_path):
    folder = tmp_path / "backend/tests/group"
    folder.mkdir(parents=True)
    for name in ("test_a.py", "b_test.py", "test_c_test.py"):
        (folder / name).write_text("def test_it(): pass\n")
    expected = sorted(path.relative_to(tmp_path).as_posix() for path in folder.iterdir())
    parts = suite.split(suite.discover("backend", tmp_path), 4, "backend", tmp_path)
    assert sorted(path for part in parts for path in part) == expected
    for path in expected:
        assert path in related_checks.select_pytest([path], tmp_path)
