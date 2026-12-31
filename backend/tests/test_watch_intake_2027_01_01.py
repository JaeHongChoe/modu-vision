"""What the repairs after the third reading of folder intake hold to, beside the reader's own cases. The two guards stand in
``test_one_hand_for_judged_photos_2027_01_01.py``."""
import ast
from contextlib import closing, nullcontext
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import time
from types import SimpleNamespace

import pytest

from backend.api.v2 import (
    carried, decision_records, image_cache, inspection, inspection_evidence, live_copies, pass_stops, photo_tiles, record_recovery, stored_values, watch, watch_journal,
)
from backend.api.v2.errors import ApiV2Error
from backend.engine import project_archive
from backend.tests.test_crosscheck_paths import watching  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_crosscheck_verdict import decide, terminal, upload
from backend.tests.test_crosscheck_watchintake_second_2026_12_31 import camera, digest, picture, refusal, site  # noqa: F401  (fixture)
from backend.tests.test_watch_intake_2026_12_30 import until
from backend.tests.test_published_receipts import FIRST, SECOND, writers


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
    # Whoever meets a result that cannot be read asks for a comparison, and that one writes: a copy made meanwhile is refused.
    api.get(run + "/photos").raise_for_status()
    until(lambda: api.get(run).raise_for_status().json()["needsReviewCount"] == 1)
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


def settings_written(revision):
    """The names that the inspection of a published version writes into its settings, by its source."""
    source = subprocess.run(["git", "show", f"{revision}:backend/api/v2/inspection.py"], capture_output=True,
                            cwd=Path(__file__).resolve().parents[2])
    if source.returncode:
        pytest.skip("This source snapshot does not include the published commits")
    names = set()
    for node in ast.walk(ast.parse(source.stdout)):
        if isinstance(node, ast.FunctionDef) and node.name == "freeze_policy":
            names |= {key.arg for made in ast.walk(node) if isinstance(made, ast.Return) and isinstance(made.value, ast.Call)
                      for key in made.value.keywords}
        elif isinstance(node, ast.Assign):
            names |= {to.slice.value for to in node.targets if isinstance(to, ast.Subscript) and isinstance(to.slice, ast.Constant)
                      and isinstance(to.value, ast.Name) and to.value.id == "spec"}
        elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "update"
              and isinstance(node.func.value, ast.Name) and node.func.value.id in ("spec", "next_recipe", "recipe")):
            names |= {key.arg for key in node.keywords}
    return names


@pytest.mark.parametrize("left", ["its record", "no record of it", "no ledger"])
@pytest.mark.parametrize("revision", [FIRST, SECOND], ids=["December 4", "December 17"])
def test_every_photo_of_a_published_version_is_shown_after_the_upgrade(watching, revision, left):  # noqa: F811
    """Neither published version wrote a digest into the result. Its own writer makes the record here."""
    written = settings_written(revision)
    assert {"modelId", "createdAt", "policyPending", "displayName"} <= written
    assert not written & {*photo_tiles._SINCE, photo_tiles.RECORDS}
    api, run, root, project = finished_upload(watching, ["a.png", "b.png"])
    directory = root.parent.parent
    with inspection.connection(root) as db:
        spec = json.loads(db.execute("select spec from run").fetchone()[0])
        spec = {name: value for name, value in spec.items() if name in written}
        if "designationRevision" in written:
            spec.setdefault("designationRevision", 0)
        db.execute("update run set spec=?", (json.dumps(spec),))
        db.execute("update photos set result=json_remove(result,'$.photoDigest')")
        db.commit()
        old = writers(revision, directory)
        old.attach(db, directory)
        record_recovery.as_text(db, directory)   # the tables of this version, if they are there by now, ask for its functions
        db.execute("delete from mes.decisions")
        if left == "its record":
            for pid in (1, 2):
                old.run_record(db, root, project["id"], spec, pid)
        db.commit()
        if left == "its record":
            assert db.execute("select count(*) from mes.decisions where json_extract(body,'$.photoHash') is not null").fetchone()[0] == 2
    if left == "no ledger":
        photo_tiles._records_file(root).rename(directory / "away.sqlite")
    for pid in (1, 2):
        assert image_cache.judged_bytes(root, pid) == (root / str(pid)).read_bytes()
    if left == "its record":   # what the record names is compared all the same
        (root / "1").write_bytes(b"other")
        assert refusal(lambda: image_cache.judged_bytes(root, 1)) == (409, "photo_changed")


def test_a_copy_refused_whole_names_the_changed_and_the_unreadable_ones(watching):  # noqa: F811
    api, run, root, _ = finished_upload(watching, ["changed.png", "unreadable.png"])
    (root / "1").write_bytes(b"other")
    with inspection.connection(root) as db:
        db.execute("update photos set result=json_set(result,'$.photoDigest','no digest') where id=2")
        db.commit()
    refused = api.post(run + "/copy", json={"folder": "sorted"})
    assert (refused.status_code, refused.json()["code"]) == (409, "photo_changed")
    said = refused.json()["message"]
    assert inspection.COPY_CHANGED in said and stored_values.MESSAGE in said and "changed.png" in said and "unreadable.png" in said
    assert {row["name"]: row["message"] for row in refused.json()["details"]["notCopied"]} == {
        "changed.png": inspection.COPY_CHANGED, "unreadable.png": stored_values.MESSAGE}


def test_only_what_nobody_can_decide_is_left_out_of_a_copy(watching):  # noqa: F811
    """R830. Three records that cannot be read. The picture of one is there: a person decides it first. The file of the second is
    gone and the digest of the third names no file: neither can be shown to anybody, and the copy names both."""
    api, run, root, _ = finished_upload(watching, ["decide.png", "gone.png", "digest.png", "good.png"])
    with inspection.connection(root) as db:
        db.execute("update photos set result=json_set(result,'$.reason',json('[7]')) where id in (1,2)")
        db.execute("update photos set result=json_set(result,'$.photoDigest','no digest') where id=3")
        db.execute("drop index unreadable_result_ids")   # as at the first look of this version at an earlier file
        db.commit()

    def status():
        now = api.get(run).raise_for_status().json()
        return now["needsReviewCount"], now.get("undecidableReviewCount"), now["state"]

    assert status() == (3, 1, "needs_review")
    (root / "2").unlink()
    assert status() == (3, 2, "needs_review")   # the file of the inspection is the same, the picture is not
    refused = api.post(run + "/copy", json={"folder": "sorted"})
    assert (refused.status_code, refused.json()["code"]) == (409, "needs_review")
    photo = next(row for row in api.get(run + "/photos").raise_for_status().json()["items"] if row["id"] == 1)
    decide(api, run, api.get(run).json(), 1, "NG", photo["decisionRevision"]).raise_for_status()
    assert status() == (2, 2, "completed")
    answer = api.post(run + "/copy", json={"folder": "sorted"}).raise_for_status().json()
    assert {row["name"] for row in answer["notCopied"]} == {"gone.png", "digest.png"}
    assert (answer["copied"]["불합격"], sum(answer["copied"].values())) == (1, 2)


def test_a_re_check_whose_photo_is_not_there_holds_no_copy(watching, monkeypatch):  # noqa: F811
    """R830, widened. The records are sound. Nobody can look at the first photo, and the second is refused to whoever opens it.
    The third can be decided, and only that one holds the copy."""
    api, run, root, _ = finished_upload(watching, ["gone.png", "changed.png", "decide.png", "good.png"])
    with inspection.connection(root) as db:
        for pid in (1, 2, 3):
            details = inspection_evidence.read(db, pid) or dict(fingerprint=None, pixels=None, regions=[], sourceRun=None)
            inspection_evidence.write(db, pid, dict(details, needsReview=True, blockOnUndo=True))
        db.commit()

    def status():
        now = api.get(run).raise_for_status().json()
        return now["needsReviewCount"], now.get("undecidableReviewCount")

    assert status() == (3, None)
    (root / "1").unlink()
    (root / "2").write_bytes((root / "2").read_bytes() + b"later")
    assert status() == (3, 1)   # a file is not read for a count
    told = api.get(run + "/photos/1/view")
    assert (told.status_code, told.json()["message"]) == (422, image_cache.GONE)
    now = time.time_ns
    monkeypatch.setattr(image_cache, "time", SimpleNamespace(time_ns=lambda: now() + 10 ** 10))   # the file is not that young any more
    assert api.get(run + "/photos/2/view").status_code == 409
    assert status() == (3, 2)
    refused = api.post(run + "/copy", json={"folder": "sorted"})
    assert (refused.status_code, refused.json()["code"]) == (409, "needs_review")
    photo = next(row for row in api.get(run + "/photos").raise_for_status().json()["items"] if row["id"] == 3)
    decide(api, run, api.get(run).json(), 3, "NG", photo["decisionRevision"]).raise_for_status()
    image_cache._contents.clear()   # nobody opened the second one since the service started: the copy reads it
    assert status() == (2, 1)
    answer = api.post(run + "/copy", json={"folder": "sorted"}).raise_for_status().json()
    assert {row["name"]: row["message"] for row in answer["notCopied"]} == {
        "gone.png": inspection.COPY_MISSING, "changed.png": inspection.COPY_CHANGED}
    assert (answer["copied"]["불합격"], sum(answer["copied"].values())) == (1, 2)
    assert status()[0] == 2   # both stay re-checks


def test_a_damaged_result_of_a_sorting_inspection_holds_no_copy(watching):  # noqa: F811
    """R830, widened. A sorting inspection has no reject, and a class on a result that cannot be read is refused: nobody can end
    this re-check although the picture is there."""
    api, run, root, _ = finished_upload(watching, ["damaged.png", "good.png"])
    with inspection.connection(root) as db:
        db.execute("update run set spec=json_set(spec,'$.mode','sorting')")
        db.execute("update photos set result=json_remove(result,'$.verdict')")
        db.execute("update photos set result=json_set(result,'$.reason',json('[7]')) where id=1")
        db.execute("drop index unreadable_result_ids")   # as at the first look of this version at an earlier file
        db.commit()
    now = api.get(run).raise_for_status().json()
    assert (now["needsReviewCount"], now["undecidableReviewCount"]) == (1, 1)
    assert api.get(run + "/photos/1/view").status_code == 200
    photo = next(row for row in api.get(run + "/photos").raise_for_status().json()["items"] if row["id"] == 1)
    for word in now["classes"]:
        refused = decide(api, run, now, 1, word, photo["decisionRevision"], visibleMs=900)
        assert (refused.status_code, refused.json()["code"]) == (409, stored_values.UNREADABLE), word
    answer = api.post(run + "/copy", json={"folder": "sorted"}).raise_for_status().json()
    assert {row["name"]: row["message"] for row in answer["notCopied"]} == {"damaged.png": stored_values.MESSAGE}
    assert sum(answer["copied"].values()) == 1


@pytest.mark.parametrize("mode", ["upload", "watch"])
def test_a_result_that_is_no_json_ends_no_picture(site, mode):  # noqa: F811
    """Z75. No statement can store such a text (every index over the results reads it), but one lost byte in the file leaves it.
    These are the requests that reach ``photo_tiles.display_item``."""
    url, file, _ = site.start(mode)
    if mode == "watch":
        site.api.post(url + "/cancel").raise_for_status()
        until(lambda: site.api.get(url).raise_for_status().json()["state"] == "aborted")
    path = file.parent / "run.sqlite"
    with inspection.connection(file.parent) as db:
        text = db.execute("select result from photos where id=1").fetchone()[0].encode()[:60]
    with sqlite3.connect(path) as db:
        db.execute("pragma wal_checkpoint(truncate)")
    db.close()
    data = path.read_bytes()
    assert text in data
    path.write_bytes(data.replace(text, b"X" + text[1:]))
    with inspection.connection(file.parent) as db:
        assert db.execute("select json_valid(result) from photos where id=1").fetchone()[0] == 0
    answers = {part: site.api.get(f"{url}/photos/1/{part}").status_code for part in ("view", "image", "tiles/0/0/0")}
    assert set(answers.values()) <= {200, 404, 409, 422}, answers


def test_a_comparison_that_became_due_again_is_not_told_as_a_failed_one(watching, monkeypatch):  # noqa: F811
    """Z64. The comparison a request waited for ended well, and another change asked for the next one."""
    api, base, project, *_ = watching
    api.get(base).raise_for_status()
    with monkeypatch.context() as patch:
        patch.setattr(carried, "compare", lambda *args, **kwargs: None)
        carried.ask_again(carried._key(project), "again")
        with pytest.raises(ApiV2Error) as answer:
            carried.require_ready(project, named=True)
        # One that did fail is told as failed.
        patch.setitem(carried._failed, carried._key(project), (0., OSError("disk")))
        with pytest.raises(ApiV2Error) as failed:
            carried.require_ready(project)
    refused = answer.value
    assert (refused.status, refused.code, refused.message) == (503, carried.CHECK_RUNNING, carried.DUE_MESSAGE)
    assert refused.details == dict(done=0, total=0, project=project["id"])
    assert (failed.value.code, failed.value.message) == (carried.CHECK_FAILED, carried.CHECK_FAILED_MESSAGE)
    deadline = time.monotonic() + 30
    while api.get(base).status_code == 503:   # the comparison that was due is made
        assert time.monotonic() < deadline
        time.sleep(.05)


def test_an_intake_that_is_made_is_read_only_when_it_was_counted(camera, monkeypatch):  # noqa: F811
    """What waits is repaired before it is counted (Z74). Until the count is stored nobody reads the new file: it says 0 photos seen."""
    camera.j.close()
    (camera.root / watch_journal.FILE).unlink()
    agree, before = watch_journal._agree, []

    def agreed(root, *rest):
        before.append(watch_journal.snapshot(root))
        return agree(root, *rest)

    monkeypatch.setattr(watch_journal, "_agree", agreed)
    camera.j = watch_journal.open_for(camera.root, camera.db)
    assert before == [None] and watch_journal.snapshot(camera.root)["seen"] == 0


def test_only_judged_photos_without_a_copy_are_named_and_never_a_lost_one(camera):  # noqa: F811
    """Z62. A photo that was lost before it was judged has an empty folder name on record as well; it is told as lost."""
    db = camera.db
    assert camera.progress().get("uncopied") is None
    live_copies.run_columns(db)
    results = dict(copied=dict(verdict="OK"), missing=dict(verdict="REVIEW"), broken=None, lost=dict(verdict="REVIEW", reason=watch.REPLACED),
                   stopped=dict(verdict="REVIEW", reason=watch.STOPPED_WITHOUT_COPY), waiting=dict(verdict="OK"))
    for pid, (name, result) in enumerate(results.items(), 1):
        db.execute("insert into photos values(?,?,?)", (pid, name, json.dumps(result) if result else "{damaged"))
        db.execute("insert into snapshots(pid,copied,copiedLabel) values(?,?,?)",
                   (pid, name != "waiting", None if name == "waiting" else "합격" if name == "copied" else ""))
        if name == "lost":
            watch.give_up(db, pid, name, 1., 2.)
    db.commit()
    assert camera.progress()["uncopied"] == dict(count=2, recent=[
        dict(id=3, name="broken", message=stored_values.MESSAGE), dict(id=2, name="missing", message=inspection.COPY_MISSING)])


@pytest.mark.parametrize("kept", ["digest", "no digest", ["a", "list"]])
def test_a_copy_of_a_photo_whose_stored_digest_is_none_does_not_move_into_the_pass_folder(camera, tmp_path, monkeypatch, kept):  # noqa: F811
    """Reading passes over a stored value that is no digest and knows the photo by its present file (``live_copies._digests``).
    A person's pass does not carry that file into the pass folder: nobody can say that it is the judged one (``_unproven``)."""
    admitted(camera)
    data = (camera.root / "1").read_bytes()
    camera.db.execute("update photos set result=?", (json.dumps(dict(verdict="REVIEW", photoDigest=digest(data) if kept == "digest" else kept)),))
    camera.db.commit()
    (tmp_path / "review").mkdir()
    (tmp_path / "review" / "copy.bmp").write_bytes(data)
    monkeypatch.setattr(inspection, "home", lambda _: camera.root.parent)
    fd = os.open(tmp_path, os.O_DIRECTORY)
    try:
        refused = live_copies._unfit({}, dict(run=camera.root.name, pid=1), fd, "review", "copy.bmp")
    finally:
        os.close(fd)
    assert (refused is None) is (kept == "digest")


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
    given = SimpleNamespace(judged={}, photo=("run", 1), intake=intake, watched=False)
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
