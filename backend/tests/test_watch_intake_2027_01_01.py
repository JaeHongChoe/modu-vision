"""What the repairs after the third reading of folder intake hold to, beside the reader's own cases. The two guards stand in
``test_one_hand_for_judged_photos_2027_01_01.py``."""
from contextlib import closing, nullcontext
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace

import pytest

from backend.api.v2 import decision_records, image_cache, inspection, pass_stops, photo_tiles, watch, watch_journal
from backend.api.v2.errors import ApiV2Error
from backend.engine import project_archive
from backend.tests.test_crosscheck_paths import watching  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_crosscheck_verdict import terminal, upload
from backend.tests.test_crosscheck_watchintake_second_2026_12_31 import camera, digest, picture, refusal  # noqa: F401  (fixture)


def admitted(c, number=1):
    c.path.write_bytes(picture(number))
    c.scan()
    c.scan(6)
    assert c.take() == 1


# ------------------------------------------------------------------ A: the reason of a photo that is not copied

def finished_upload(watching, names):  # noqa: F811
    api, base, project, *_ = watching
    run = upload(api, base, names)
    terminal(api, run)
    return api, run, inspection.home(project) / run.rsplit("/", 1)[1], project


def test_a_copy_tells_each_photo_its_own_reason_and_nothing_that_is_not_true(watching):  # noqa: F811
    names = ["gone.png", "changed.png", "unknown.png", "good.png"]
    api, run, root, project = finished_upload(watching, names)
    (root / "1").unlink()
    (root / "2").write_bytes((root / "2").read_bytes() + b"later")
    with inspection.connection(root) as db:
        db.execute("update photos set result=json_remove(result,'$.photoDigest') where id=3")
        db.commit()
    answer = api.post(run + "/copy", json={"folder": "sorted"}).raise_for_status().json()
    assert {row["name"]: row["message"] for row in answer["notCopied"]} == {
        "gone.png": inspection.COPY_MISSING, "changed.png": inspection.COPY_CHANGED, "unknown.png": inspection.COPY_UNPROVEN}
    assert sum(answer["copied"].values()) == 1


def test_a_copy_that_is_refused_whole_still_names_every_photo(watching):  # noqa: F811
    names = [f"{number}.png" for number in range(5)]
    api, run, root, _ = finished_upload(watching, names)
    for number in range(1, 6):
        (root / str(number)).write_bytes(b"other")
    refused = api.post(run + "/copy", json={"folder": "sorted"})
    assert (refused.status_code, refused.json()["code"]) == (409, "photo_changed")
    assert [row["name"] for row in refused.json()["details"]["notCopied"]] == names


def test_the_decision_record_alone_names_the_bytes_of_a_photo_of_an_earlier_release(watching):  # noqa: F811
    """No digest in the result and no mark in the inspection: the record of every release has one, and it is compared."""
    _, _, root, project = finished_upload(watching, ["a.png"])
    data = (root / "1").read_bytes()
    with inspection.connection(root) as db:
        db.execute("update photos set result=json_remove(result,'$.photoDigest')")
        db.execute("update run set spec=json_remove(spec,'$.recordsPhotoDigests')")
        db.commit()
    assert image_cache.judged_bytes(root, 1) == data
    (root / "1").write_bytes(b"other")
    with pytest.raises(ApiV2Error) as answer:
        image_cache.judged_bytes(root, 1)
    assert answer.value.message == image_cache.NOT_JUDGED


@pytest.mark.parametrize("older", [True, False])
def test_a_photo_without_any_digest_is_shown_only_where_the_inspection_is_known_to_be_older(watching, older):  # noqa: F811
    _, _, root, project = finished_upload(watching, ["a.png"])
    with inspection.connection(root) as db:
        db.execute("update photos set result=json_remove(result,'$.photoDigest')")
        db.execute("update run set spec=json_remove(spec,'$.recordsPhotoDigests')")
        if older:
            for name in photo_tiles._SINCE:
                db.execute(f"update run set spec=json_remove(spec,'$.{name}')")
        db.commit()
    with decision_records.connection(root.parent.parent) as db:
        db.execute("update mes.decisions set body=json_remove(body,'$.photoHash')")
        db.commit()
    assert refusal(lambda: image_cache.judged_bytes(root, 1)) == ((200, None) if older else (409, "photo_changed"))


# ------------------------------------------------------------------ B: the way of intake is asked, not a new field

@pytest.mark.parametrize(("recipe", "intake", "held"), [
    (dict(watch=dict(publication="settled")), None, True), (dict(watch=dict(publication="rename")), None, False),
    ({}, None, False), (None, dict(input="run"), None), (None, None, True), (None, "damaged", True)])
def test_a_pass_of_an_earlier_version_is_asked_for_the_watch_of_its_inspection(recipe, intake, held, tmp_path):
    if held is None:   # the inspection is gone, and its record says that a run of the watch took the photo in
        intake, held = dict(input=pass_stops.drift_watch.RUN), False
    project = dict(project_dir=str(tmp_path))
    if recipe is not None:
        root = pass_stops.store.v2_dir(project) / "inspections" / "run"
        root.mkdir(parents=True)
        (root / "run.sqlite").touch()   # it is there; what it says comes from ``_original`` below
    stops = SimpleNamespace(project=project, once=lambda key, ask: ask(), originals=nullcontext, _original=lambda run, pid: (None, recipe, None))
    given = SimpleNamespace(judged={}, photo=("run", 1), intake=intake)
    assert pass_stops._signal(stops, given) == (watch.NO_SIGNAL if held else None)


# ------------------------------------------------------------------ C: a copy goes with a proof

def test_a_copy_goes_only_when_its_present_bytes_stand_elsewhere(camera):  # noqa: F811
    c = camera
    folder = c.root / watch.SPOOL
    folder.mkdir(exist_ok=True)
    source = c.path.parent / "source"
    source.write_bytes(picture(1) + b"and more")

    def proof(name):
        return watch._proven(c.root, name, "folder", lambda: source.open("rb"))

    (folder / "part").write_bytes(picture(1))    # the beginning of the file: a copy that was cut
    (folder / "same size").write_bytes(picture(2) + b"and more")
    assert proof("part").digest == digest(picture(1)) and proof("same size") is None and proof("missing") is None
    watch._let_go(c.root, c.j, "part", proof("part"))
    watch._let_go(c.root, c.j, "same size", proof("same size"))
    watch._let_go(c.root, c.j, "missing")   # no copy there: nothing to tell
    assert not (folder / "part").exists() and (folder / "same size").exists()
    assert [name for name, in c.j.execute("select name from watch_kept")] == ["same size"]


def test_two_whole_photos_of_one_file_are_two_entries_and_a_retouched_one_is_none(camera):  # noqa: F811
    c = camera
    c.path.write_bytes(picture(1))
    c.scan()
    c.path.write_bytes(picture(1))   # the same bytes again
    c.scan(1)
    assert c.progress()["seen"] == 1
    c.path.write_bytes(picture(2))
    c.scan(1)
    c.scan(6)
    c.take()
    state = c.progress()
    assert (state["seen"], state["lost"], state["lostUnknown"]) == (2, 1, 0)


# ------------------------------------------------------------------ D: one moment in the archive, tickets both ways

def test_an_archive_beside_a_working_watch_has_the_bytes_of_every_photo_it_knows(camera, tmp_path, monkeypatch):  # noqa: F811
    """One photo waits in the queue, one is handed over and one arrives while the files are copied."""
    c, took = camera, project_archive._sqlite_snapshot
    project = dict(id="p", name="검사", project_dir=str(c.root))
    (c.root / "project.json").write_text(json.dumps(project))
    admitted(c, 1)
    c.path.write_bytes(picture(2))
    c.scan()
    c.scan(6)   # in the queue, with its copy

    def between(path, directory):
        result = took(path, directory)
        if Path(path).name == watch_journal.FILE:
            c.take()
            c.path.with_name("b.bmp").write_bytes(picture(3))
            c.scan()
            c.scan(6)
            c.take()
        return result

    monkeypatch.setattr(project_archive, "_sqlite_snapshot", between)
    made = project_archive._create_archive(project, tmp_path / "backups")
    root = project_archive.restore_archive(Path(made["archive_path"]), tmp_path / "restored")
    with closing(sqlite3.connect(root / "run.sqlite")) as db:
        db.row_factory = sqlite3.Row
        with closing(watch_journal.open_for(root, db)) as intake:
            watch.clean_spool(root, db, intake)
            while watch.admit_portion(root, db, intake, 10**6, None, None, 8, None):
                pass
            known = {row["id"]: row["digest"] for row in db.execute("select id,digest from photos join snapshots on pid=id")}
            assert set(known.values()) == {digest(picture(number)) for number in (1, 2, 3)}
            assert {number: digest((root / str(number)).read_bytes()) for number in known} == known
            assert watch_journal.snapshot(root)["seen"] == 3


def test_a_photo_that_came_back_without_its_bytes_is_named_as_not_inspected(camera):  # noqa: F811
    c = camera
    admitted(c)
    (c.root / "1").unlink()
    c.reopen()
    with pytest.raises(watch.CopyChanged):
        watch.secured_bytes(c.root, 1, digest(picture(1)))
    watch.give_up(c.db, 1, "a.bmp", 10000., c.now)
    c.db.execute("update photos set result=?", (json.dumps(dict(verdict="REVIEW", processingError=watch.CHANGED)),))
    c.db.commit()
    assert [(row["name"], row["received"]) for row in c.db.execute("select * from watch_replaced")] == [("a.bmp", 10000.)]
    assert c.progress()["lost"] == 1


# ------------------------------------------------------------------ E: a wait keeps its length

def test_a_file_written_again_for_longer_than_the_limit_is_one_photo_that_is_late(camera):  # noqa: F811
    c = camera
    for size in range(60, 60 + 80):
        c.path.write_bytes(picture(1)[:size] if size % 3 else b"")
        c.scan(4)
    state = c.progress()
    assert (state["seen"], state["lost"], state["behind"]) == (1, 0, True)
    c.path.unlink()
    c.scan(6)
    c.take()
    assert (c.progress()["seen"], c.progress()["lost"]) == (1, 1)
