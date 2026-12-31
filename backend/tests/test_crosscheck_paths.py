"""Paths the first cross-check only read, now driven through the real routes
(docs/rebuild/crosscheck-verdict-2026-12-17.md, section 4).

Folder watch and its live copies, the field-sampled automatic pass, the line after a person's reversal,
a second person's disagreement over a reject, and models other than classification. The question is the
same: can a defective part end as a pass. The tests of V-4 (live copies), V-5 (line resend) and V-6
(disagreement over a reject) reproduced those findings before they were fixed.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from PIL.PngImagePlugin import PngInfo

from backend.api.v2 import decision_records, field_evidence, inspection, line_answers, line_inference, live_copies, store
from backend.tests.line_photos import file_of
from backend.tests.photo_shown import look, look_line, settled_line
from backend.tests.test_api_v2 import create, png, server, wait  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_crosscheck_verdict import (
    DESIGNATED, allow_exception, decide, disagree, goodbad, held_pass, model_pass, passed, project_of, rows, stand_in,
    terminal, upload)
from backend.tests.test_getitune_journey import daemon, trained, unlearned_is_kept  # noqa: F401  (fixtures)
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)
from backend.tests.training_end import require_done

# The stops of a model's own pass and the pass path of the line are the subject; the product releases neither yet.
pytestmark = pytest.mark.usefixtures("line_passes", "opened_release")

# What a person states to pass a line record whose photo was not kept.
PART_CHECKED = dict(partChecked=True, note="부품을 꺼내 직접 확인했습니다.")

# ------------------------------------------------------------------ folder watch and its live copies

def until(predicate, seconds=20):
    deadline = time.monotonic() + seconds
    while not predicate():
        assert time.monotonic() < deadline
        time.sleep(.05)


def publish(path, data):
    """Puts a photo under its final name in one step, as a sender does for a watch with ``rename``: one without a completion
    signal gives no pass by itself."""
    (path.parent / "next.tmp").write_bytes(data)
    os.replace(path.parent / "next.tmp", path)


@pytest.fixture
def watching(tmp_path, monkeypatch):
    """A real server with one registered input folder and one output folder. Inference is a stand-in."""
    from backend.main import create_app
    inbox, out = tmp_path / "in", tmp_path / "out"
    inbox.mkdir()
    out.mkdir()
    config = tmp_path / "folders.json"
    config.write_text(json.dumps({"input": {"cam": str(inbox)}, "output": {"sorted": str(out)}}), encoding="utf-8")
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(config))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(inbox) + ":" + str(out))
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(tmp_path / "state"))
    stand_in(monkeypatch, model_pass)
    # A watch keeps its model loaded. The stand-in has no files to load.
    monkeypatch.setattr(inspection, "load_watch_model", lambda request, project, recipe: object())
    app = create_app(project_dir=str(tmp_path / "data" / "projects"))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        _, base, project = goodbad(app, api, "실시간 검사")

        def start(publication="rename"):
            """By default with a completion signal: a photo taken in without one never passes by itself."""
            started = api.post(base + "/models/model/inspections/watch",
                               json={"folder": "cam", "quietSeconds": .1, "copyTo": "sorted", "publication": publication})
            assert started.status_code == 202, started.text
            return base + "/inspections/" + started.json()["id"]

        def drop(name, value, note=None):
            publish(inbox / name, shade(value, note))

        def copies():
            # A copy is written under a hidden temporary name first; that is no copy yet.
            found = {folder.name: sorted(p.name.split("-", 2)[2] for p in folder.iterdir() if not p.name.startswith("."))
                     for folder in out.iterdir() if folder.is_dir()}
            return {name: files for name, files in found.items() if files}

        copies.folder = out

        yield api, base, project, start, drop, copies
        for run in api.get(base + "/inspections").json()["items"]:
            if run["state"] in ("running", "paused", "accepted"):
                api.post(f"{base}/inspections/{run['id']}/cancel")
        until(lambda: not inspection._workers, 30)


def test_watch_holds_a_model_pass_without_the_criterion_and_never_copies_it_as_a_pass(watching):
    api, base, _, start, drop, copies = watching
    run = start()
    drop("a.png", 200)
    drop("ng.png", 40)
    until(lambda: api.get(run).json()["processed"] == 2)
    assert rows(api, run) == {"a.png": ("REVIEW", "pass_candidate_held", None), "ng.png": ("NG", None, None)}
    until(lambda: sum(map(len, copies().values())) == 2)
    assert copies() == {"재검": ["a.png"], "불합격": ["ng.png"]}
    assert passed(api, run) == 0


def test_watch_passes_only_under_the_exception_and_stops_when_it_is_withdrawn(watching):
    api, base, project, start, drop, copies = watching
    assert allow_exception(api, base).status_code == 200
    run = start()
    drop("a.png", 200)
    until(lambda: api.get(run).json()["processed"] == 1)
    assert rows(api, run)["a.png"][0] == "OK"
    until(lambda: copies() == {"합격": ["a.png"]})
    # The manager withdraws the exception while the watch keeps running: the next photo waits for a person.
    assert allow_exception(api, base, False).status_code == 200
    drop("b.png", 210)
    until(lambda: api.get(run).json()["processed"] == 2)
    assert rows(api, run)["b.png"][0] == "REVIEW"
    until(lambda: sum(map(len, copies().values())) == 2)
    assert copies()["재검"][-1] == "b.png"
    # The pass of the first photo rested on the exception as well: its file leaves in the server's next round.
    from backend.api.v2 import live_copies
    live_copies._retry_at.clear()
    live_copies._compare_at.clear()
    live_copies.retry_waiting(project)
    assert copies() == {"재검": ["a.png", "b.png"]}


def shade(value, note=None):
    """A grey photo. ``note`` makes a different file with identical pixels (a watch admits one file content once)."""
    extra, out = PngInfo(), io.BytesIO()
    if note:
        extra.add_text("note", note)
    Image.new("RGB", (32, 32), (value, value, value)).save(out, "PNG", pnginfo=extra)
    return out.getvalue()


def decided_before(api, base, value):
    """An earlier folder inspection in which a person passed the photo the model could not pass by itself."""
    sent = api.post(base + "/models/model/inspections/upload", files=[("files", ("part.png", shade(value), "image/png"))])
    assert sent.status_code == 202, sent.text
    run = base + "/inspections/" + sent.json()["id"]
    summary = terminal(api, run)
    assert rows(api, run)["part.png"][:2] == ("REVIEW", "pass_candidate_held")
    assert decide(api, run, summary, 1, "OK", 0).status_code == 200
    return run, summary


def test_watch_repeats_a_persons_pass_and_takes_it_back_when_the_original_changes(watching):
    api, base, _, start, drop, copies = watching
    first, summary = decided_before(api, base, 200)
    run = start()
    # C1 (adjusted by the worker): no pass is carried. The same pixels arrive in the watch and wait for a person; the
    # copy goes to 재검. Before the cut the person's pass was repeated and copied as a pass.
    drop("a.png", 200, "a")
    until(lambda: api.get(run).json()["processed"] == 1)
    arrived = api.get(run + "/photos").json()["items"][0]
    assert arrived["decision"] is None and not arrived.get("decisionSourceRun")
    until(lambda: copies() == {"재검": ["a.png"]})
    assert passed(api, run) == 0
    # The inspector takes the first pass back; the photo in the watch was never a pass and stays as it was.
    assert decide(api, first, summary, 1, "NG", 1, override=True).status_code == 200
    arrived = api.get(run + "/photos").json()["items"][0]
    assert arrived["decision"] is None and passed(api, run) == 0
    # The next arrival of the same pixels repeats the reject, not the withdrawn pass.
    drop("b.png", 200, "b")
    until(lambda: api.get(run).json()["processed"] == 2)
    later = next(p for p in api.get(run + "/photos").json()["items"] if p["name"] == "b.png")
    assert later["decision"] == "NG" and passed(api, run) == 0
    until(lambda: copies().get("불합격") == ["b.png"])


def returns(project):
    with decision_records.connection(store.v2_dir(project)) as db:
        return [tuple(row) for row in db.execute(
            "select photo,folder,state,reason from mes.live_copy_returns order by run,pid")]


def stop(api, run):
    api.post(run + "/cancel")
    until(lambda: not inspection._workers, 30)


@pytest.mark.parametrize("case", ["automatic_pass_rejected", "repeated_pass_withdrawn"])
def test_live_copy_leaves_the_pass_folder_in_the_same_operation_as_the_pass(watching, case):
    api, base, project, start, drop, copies = watching
    if case == "automatic_pass_rejected":
        assert allow_exception(api, base).status_code == 200
        run = start()
        drop("a.png", 200)
        until(lambda: copies() == {"합격": ["a.png"]})
        summary = api.get(run).json()
        assert decide(api, run, summary, 1, "NG", 0, override=True).status_code == 200
        reason = "decision_changed"
    else:
        # C1 (adjusted by the worker): no pass is carried, so the repeat never reaches the pass folder: the photo is
        # copied to 재검 at once and the reject of its original has nothing to move.
        first, summary = decided_before(api, base, 200)
        run = start()
        drop("a.png", 200, "a")
        until(lambda: copies() == {"재검": ["a.png"]})
        assert decide(api, first, summary, 1, "NG", 1, override=True).status_code == 200
        assert copies() == {"재검": ["a.png"]} and passed(api, run) == 0
        assert returns(project) == []
        time.sleep(1)  # several copy passes of the watch change nothing
        assert copies() == {"재검": ["a.png"]}
        return
    # A pass rejected in its own inspection: the request that took it back also moved the copy. It does not wait longer
    # than REQUEST_SECONDS for a drive that takes its time over the flush, so neither does this test count on it.
    # (Adjusted: the folder follows the verdict, so a reject is in 불합격; it was 재검.)
    until(lambda: returns(project) == [("a.png", "sorted", "moved", reason)])
    assert copies() == {"불합격": ["a.png"]}
    assert passed(api, run) == 0
    assert api.get(base + "/operations-status").json()["passCopyIssues"] is None
    time.sleep(1)  # several copy passes of the watch change nothing
    assert copies() == {"불합격": ["a.png"]}


def test_a_pass_taken_back_while_its_copy_is_being_written_never_reaches_the_pass_folder(watching, monkeypatch):
    api, base, project, start, drop, copies = watching
    assert allow_exception(api, base).status_code == 200
    run = start()
    write, rejected = inspection.copy_file, []

    def reject_first(*args):
        # The photo is a pass and its bytes are being written. The verdict is read only after that, under the
        # locks of a decision, so none can be saved between the reading and the file being visible.
        write(*args)
        if not rejected:
            rejected.append(decide(api, run, api.get(run).json(), 1, "NG", 0, override=True).status_code)

    monkeypatch.setattr(inspection, "copy_file", reject_first)
    drop("a.png", 200)
    until(lambda: copies() == {"불합격": ["a.png"]})
    assert rejected == [200] and passed(api, run) == 0
    assert returns(project) == []   # nothing had to be taken back


def test_a_pass_taken_back_before_its_copy_is_published_never_reaches_the_pass_folder(watching, monkeypatch):
    api, base, project, start, drop, copies = watching
    assert allow_exception(api, base).status_code == 200
    run = start()
    name, rejected = inspection.copy_photo_name, []

    def reject_first(*args):
        # The folder has been chosen for a pass, and the file is about to be published there.
        if not rejected:
            rejected.append(decide(api, run, api.get(run).json(), 1, "NG", 0, override=True).status_code)
        return name(*args)

    published = []
    monkeypatch.setattr(inspection, "copy_photo_name", reject_first)
    monkeypatch.setattr(live_copies.StagedCopy, "confirm", published.append)  # only a published pass gets here
    drop("a.png", 200)
    until(lambda: copies() == {"불합격": ["a.png"]})
    assert rejected == [200] and passed(api, run) == 0
    assert not published and returns(project) == []  # nothing had to be taken back


def test_a_pass_taken_back_right_after_its_copy_is_published_leaves_the_pass_folder(watching, monkeypatch):
    api, base, project, start, drop, copies = watching
    assert allow_exception(api, base).status_code == 200
    run = start()
    confirm, seen = live_copies.StagedCopy.confirm, []

    def reject_first(staged):
        # The file is in the pass folder. The watch has not put its copy on record yet.
        seen.append(copies())
        seen.append(decide(api, run, api.get(run).json(), 1, "NG", 0, override=True).status_code)
        confirm(staged)

    monkeypatch.setattr(live_copies.StagedCopy, "confirm", reject_first)
    drop("a.png", 200)
    until(lambda: len(seen) == 2 and copies() == {"불합격": ["a.png"]})  # the file moves before the request answers
    assert seen == [{"합격": ["a.png"]}, 200] and passed(api, run) == 0
    # The server moves the file, makes that durable on the drive, and only then puts it on record.
    until(lambda: returns(project) == [("a.png", "sorted", "moved", "decision_changed")])


def test_a_photo_whose_original_was_gone_at_copy_time_raises_no_missing_copy_notice(watching, monkeypatch):
    api, base, project, start, drop, copies = watching
    assert allow_exception(api, base).status_code == 200
    run = start()
    root = inspection.home(project) / run.rsplit("/", 1)[1]
    copy = inspection.copy_watch_results

    def without_original(folder, db, fd, **options):
        for row in db.execute("""select pid from snapshots join photos on photos.id=pid
                                  where copied=0 and result is not null""").fetchall():
            (folder / str(row[0])).unlink(missing_ok=True)
        return copy(folder, db, fd, **options)

    monkeypatch.setattr(inspection, "copy_watch_results", without_original)
    drop("a.png", 200)
    until(lambda: api.get(run).json()["processed"] == 1)
    with inspection.connection(root) as db:
        until(lambda: db.execute("select copied from snapshots where pid=1").fetchone()[0] == 1)
    stop(api, run)
    assert copies() == {}
    assert decide(api, run, api.get(run).json(), 1, "NG", 0, override=True).status_code == 200
    # Nothing was ever put in the pass folder, so nothing is missing from it.
    assert returns(project) == [] and api.get(base + "/operations-status").json()["passCopyIssues"] is None


def test_a_copy_already_taken_from_the_pass_folder_is_recorded_shown_and_notified(watching):
    api, base, project, start, drop, copies = watching
    assert allow_exception(api, base).status_code == 200
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("insert into mes.hook values(1,'unused','test')")
        db.execute("insert into mes.mail_route values(1,'[\"qa@example.invalid\"]','admin','now')")
    run = start()
    drop("a.png", 200)
    until(lambda: copies() == {"합격": ["a.png"]})
    stop(api, run)
    # Something downstream took the file out of the pass folder: the part may have moved on.
    for taken in (copies.folder / "합격").iterdir():
        taken.unlink()
    summary = api.get(run).json()
    assert decide(api, run, summary, 1, "NG", 0, override=True).status_code == 200
    assert copies() == {} and returns(project) == [("a.png", "sorted", "missing", "decision_changed")]
    issues = api.get(base + "/operations-status").json()["passCopyIssues"]
    assert (issues["missing"], issues["waiting"], issues["moved"]) == (1, 0, 0)
    item, = issues["items"]
    assert {k: item[k] for k in ("run", "photoId", "name", "folder", "state")} == dict(
        run=run.rsplit("/", 1)[1], photoId=1, name="a.png", folder="sorted", state="missing")
    with decision_records.connection(store.v2_dir(project)) as db:
        sent = [json.loads(body) for body, in db.execute("select body from mes.outbox")]
        mailed = [json.loads(body) for body, in db.execute("select body from mes.mail_outbox")]
    for queue in (sent, mailed):
        notice, = [body for body in queue if body.get("type") == "pass_copy_missing"]
        assert notice["name"] == "a.png" and notice["runId"] == run.rsplit("/", 1)[1] and notice["photoId"] == 1
        assert "다음 공정" in notice["message"]
    # A later change of the same photo does not report it again.
    assert decide(api, run, summary, 1, "OK", 1, override=True).status_code == 200
    assert decide(api, run, summary, 1, "NG", 2, override=True).status_code == 200
    with decision_records.connection(store.v2_dir(project)) as db:
        again = [body for body, in db.execute("select body from mes.mail_outbox") if "pass_copy_missing" in body]
    assert len(again) == 1 and api.get(base + "/operations-status").json()["passCopyIssues"]["missing"] == 1


def test_a_copy_whose_folder_cannot_be_reached_waits_and_leaves_when_it_can(watching):
    api, base, project, start, drop, copies = watching
    assert allow_exception(api, base).status_code == 200
    run = start()
    drop("a.png", 200)
    until(lambda: copies() == {"합격": ["a.png"]})
    stop(api, run)
    away = copies.folder.with_name("unplugged")
    copies.folder.rename(away)  # the output drive is not there
    summary = api.get(run).json()
    assert decide(api, run, summary, 1, "NG", 0, override=True).status_code == 200  # the reject itself stands
    assert passed(api, run) == 0
    issues = api.get(base + "/operations-status").json()["passCopyIssues"]
    assert (issues["missing"], issues["waiting"]) == (0, 1) and issues["items"][0]["state"] == "waiting"
    away.rename(copies.folder)
    assert copies() == {"합격": ["a.png"]}
    # The server keeps trying by itself: nobody has to decide anything again or restart it.
    live_copies._retry_at.clear()
    until(lambda: copies() == {"불합격": ["a.png"]})   # adjusted: a reject is in 불합격
    # The move is made durable on the drive before it is on record: until then the copy is still shown as waiting.
    live_copies.settle(project, wait=None, join=True)
    until(lambda: api.get(base + "/operations-status").json()["passCopyIssues"] is None)
    assert returns(project) == [("a.png", "sorted", "moved", "decision_changed")]


@pytest.mark.parametrize("copied_as", ["pass", "review"])
def test_a_copy_made_by_an_earlier_version_is_found_by_its_name(watching, copied_as):
    api, base, project, start, drop, copies = watching
    if copied_as == "pass":
        assert allow_exception(api, base).status_code == 200
    run = start()
    drop("a.png", 200)
    until(lambda: copies() == {"합격" if copied_as == "pass" else "재검": ["a.png"]})
    stop(api, run)
    summary = api.get(run).json()
    revision = 0
    if copied_as == "review":
        # A person passes the held photo. The watch copied it once, as a review: the copy follows (adjusted: it did not
        # move before).
        assert decide(api, run, summary, 1, "OK", 0).status_code == 200
        assert copies() == {"합격": ["a.png"]}
        revision = 1
    # The earlier version did not record where a copy went.
    earlier_version(inspection.home(project) / run.rsplit("/", 1)[1])
    assert decide(api, run, summary, 1, "NG", revision, override=True).status_code == 200
    # Adjusted: a reject is in 불합격, whichever folder the copy was put in first.
    assert copies() == {"불합격": ["a.png"]}
    assert returns(project) == [("a.png", "sorted", "moved", "decision_changed")]
    assert api.get(base + "/operations-status").json()["passCopyIssues"] is None


# The follow-up to V-4: an upgrade that returns stored passes to review, a region decision, and the
# acknowledgement of a copy that was already gone.

def earlier_version(root):
    """Make a stopped watch look as an earlier version left it: where its copies went was not recorded, and there was
    no list of the copied files."""
    with inspection.connection(root) as db:
        db.execute("update snapshots set copiedLabel=null,copiedName=null")
    with decision_records.connection(root.parent.parent) as db:
        db.execute("delete from mes.copy_files where run=?", (root.name,))


def not_upgraded(root):
    """...and the per-inspection upgrade step has not looked at it yet."""
    with inspection.connection(root) as db:
        db.execute("drop index if exists invalidated_input_ids")
        db.execute("drop table if exists held_copies_checked")


def notices(project):
    with decision_records.connection(store.v2_dir(project)) as db:
        return [json.loads(body) for body, in db.execute("select body from mes.mail_outbox")
                if "pass_copy_missing" in body]


@pytest.mark.parametrize("copy", ["in_pass_folder", "taken"])
def test_upgrade_that_holds_a_stored_pass_takes_its_copy_out_of_the_pass_folder_once(watching, copy):
    from backend.tests.test_photo_input_safety import photo as unusable
    api, base, project, start, drop, copies = watching
    assert allow_exception(api, base).status_code == 200
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("insert into mes.mail_route values(1,'[\"qa@example.invalid\"]','admin','now')")
    run = start()
    drop("a.png", 200)
    drop("b.png", 210)
    until(lambda: copies() == {"합격": ["a.png", "b.png"]})
    stop(api, run)
    root = inspection.home(project) / run.rsplit("/", 1)[1]
    with inspection.connection(root) as db:
        held = db.execute("select id from photos where name='a.png'").fetchone()[0]
    # The earlier version accepted an original this version cannot rely on, and passed it.
    (root / str(held)).write_bytes(unusable("PNG", True))
    if copy == "taken":
        for taken in (copies.folder / "합격").iterdir():
            if taken.name.endswith("a.png"):
                taken.unlink()
    earlier_version(root)
    not_upgraded(root)
    # Opening the inspection runs its upgrade step: the pass is held and, in the same step, its copy leaves.
    assert passed(api, run) == 1 and rows(api, run)["a.png"][0] == "REVIEW"
    state = "moved" if copy == "in_pass_folder" else "missing"
    assert copies() == ({"합격": ["b.png"], "재검": ["a.png"]} if state == "moved" else {"합격": ["b.png"]})
    assert returns(project) == [("a.png", "sorted", state, "upgrade_input_unusable")]
    status = api.get(base + "/operations-status").json()
    counted = status["upgradedPassCopies"]
    assert (counted["moved"], counted["missing"], counted["waiting"]) == (int(state == "moved"), int(state == "missing"), 0)
    assert counted["at"]
    if state == "moved":
        assert status["passCopyIssues"] is None and notices(project) == []
    else:
        # The same record, notice and notification as for a pass a person took back.
        issues = status["passCopyIssues"]
        assert (issues["missing"], issues["waiting"]) == (1, 0) and issues["items"][0]["name"] == "a.png"
        notice, = notices(project)
        assert notice["name"] == "a.png" and notice["reason"] == "upgrade_input_unusable"
    # Running the step again changes nothing: no second move, record or notification.
    not_upgraded(root)
    assert passed(api, run) == 1
    assert returns(project) == [("a.png", "sorted", state, "upgrade_input_unusable")]
    assert copies() == ({"합격": ["b.png"], "재검": ["a.png"]} if state == "moved" else {"합격": ["b.png"]})
    again = api.get(base + "/operations-status").json()
    assert again["upgradedPassCopies"] == counted and len(notices(project)) == int(state == "missing")
    if state == "missing":
        # It stays in the operation status until someone answerable acknowledges it with a note.
        target = base + "/operations-status/pass-copies/acknowledge"
        item = dict(run=run.rsplit("/", 1)[1], photoId=held)
        assert api.post(target, json=dict(items=[item], note="  ")).status_code == 422
        assert api.get(base + "/operations-status").json()["passCopyIssues"]["missing"] == 1
        done = api.post(target, json=dict(items=[item], note="해당 부품을 출하 전 창고에서 회수해 재검으로 보냈습니다."))
        assert done.status_code == 200 and done.json()["acknowledged"] == 1, done.text
        after = api.get(base + "/operations-status").json()
        assert after["passCopyIssues"] is None and after["upgradedPassCopies"]["missing"] == 1


def test_upgrade_that_returns_a_stale_repeat_takes_its_copy_out_of_the_pass_folder_once(watching, monkeypatch):
    from backend.api.v2 import carried, copy_verdict, live_copies
    from backend.tests.test_carried_decisions import forget_index, legacy
    api, base, project, start, drop, copies = watching
    # An earlier version did not compare the copied files with their records while it ran, and the first start of this one
    # has to do it by itself: the loop of the test server takes no part.
    monkeypatch.setattr(live_copies, "retry_waiting", lambda project: 0)
    first, summary = decided_before(api, base, 200)
    # C1 (adjusted by the worker): an earlier version carried the person's pass into the watch and copied it as a
    # pass (simulated by letting a pass be carried and by asking no stop for its copy); this version ends that carry
    # at its first start, and puts no such copy into the pass folder in the first place.
    with monkeypatch.context() as earlier:
        earlier.setattr(carried, "carries_pass", lambda decision, sorting: False)
        earlier.setattr(copy_verdict, "copy_verdict", lambda label, item, facts, now: (label, None))
        earlier.setattr(live_copies, "take_back", lambda *args, **kwargs: False)   # it asked once, before the copy
        run = start()
        drop("a.png", 200, "a")
        until(lambda: copies() == {"합격": ["a.png"]})
        stop(api, run)
    earlier_version(inspection.home(project) / run.rsplit("/", 1)[1])
    # The earlier version changed the original without telling the inspection that repeated it, and moved nothing.
    with monkeypatch.context() as earlier:
        earlier.setattr(live_copies, "take_back", lambda *args, **kwargs: False)
        earlier.setattr(carried, "carries_pass", lambda decision, sorting: False)
        earlier.setattr(carried, "reindex", lambda *args, **kwargs: None)
        earlier.setattr(carried, "flush", lambda *args, **kwargs: 0)
        assert decide(api, first, summary, 1, "NG", 1, override=True).status_code == 200
    assert passed(api, run) == 1 and copies() == {"합격": ["a.png"]}
    legacy(project, first)
    forget_index(project)
    status = api.get(base + "/operations-status").json()
    assert status["returnedInheritedDecisions"]["count"] == 1
    counted = status["upgradedPassCopies"]
    assert (counted["moved"], counted["missing"], counted["waiting"]) == (1, 0, 0)
    assert copies() == {"재검": ["a.png"]} and passed(api, run) == 0
    # C1 (adjusted by the worker): the first start ends every carried pass before the changed original is read,
    # so the record names the ended carry rather than the changed source decision.
    assert returns(project) == [("a.png", "sorted", "moved", "carried_pass_ended")]
    assert status["passCopyIssues"] is None
    # The step is safe to run again: the index is read from the inspections once more.
    carried.forget(project)
    again = api.get(base + "/operations-status").json()
    assert again["returnedInheritedDecisions"]["count"] == 1 and again["upgradedPassCopies"] == counted
    assert copies() == {"재검": ["a.png"]}
    assert returns(project) == [("a.png", "sorted", "moved", "carried_pass_ended")]


def test_a_region_decision_takes_an_earlier_versions_copy_of_a_rejected_photo_out_of_the_pass_folder(watching, monkeypatch):
    api, base, project, start, drop, copies = watching
    # The minute loop of this version finds such a copy by itself and moves it, whenever its round comes. It takes no part:
    # the earlier version had none, and the request below has to move the copy without it.
    monkeypatch.setattr(live_copies, "retry_waiting", lambda project: 0)
    assert allow_exception(api, base).status_code == 200
    box = dict(label="NG", x=4, y=4, width=8, height=8, confidence=.4)
    stand_in(monkeypatch, lambda name: dict(model_pass(name), boxes=[box]))
    run = start()
    drop("a.png", 200)
    until(lambda: copies() == {"합격": ["a.png"]})
    stop(api, run)
    summary = api.get(run).json()
    # The earlier version: a person rejected the photo and its copy stayed in the pass folder.
    with monkeypatch.context() as earlier:
        earlier.setattr(live_copies, "take_back", lambda *args, **kwargs: False)
        assert decide(api, run, summary, 1, "NG", 0, override=True).status_code == 200
    earlier_version(inspection.home(project) / run.rsplit("/", 1)[1])
    assert copies() == {"합격": ["a.png"]} and returns(project) == []
    region = api.get(run + "/photos").json()["items"][0]["regionDecisions"][0]
    confirmed = api.put(f"{run}/photos/1/regions/0/decision",
                        json=dict(evidenceHash=region["evidenceHash"], decision="confirm"))
    assert confirmed.status_code == 200, confirmed.text
    # The request that recorded the region also moved the copy: nobody waits for a restart. (Adjusted: the photo is
    # rejected, so its copy is in 불합격.)
    assert copies() == {"불합격": ["a.png"]}
    assert returns(project) == [("a.png", "sorted", "moved", "region_decision_changed")]
    assert api.get(base + "/operations-status").json()["passCopyIssues"] is None


def test_only_a_manager_or_an_administrator_acknowledges_a_missing_copy_and_it_is_recorded(team):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "없어진 사본 확인")
    member = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    target = base + "/operations-status/pass-copies/acknowledge"
    with decision_records.connection(store.v2_dir(project)) as db:
        for pid, state in ((1, "missing"), (2, "missing"), (3, "failed")):
            db.execute("""insert into mes.live_copy_returns(run,pid,name,photo,folder,state,reason,actor,at)
                          values('run-a',?,?,?,'sorted',?,'decision_changed','admin',?)""",
                       (pid, f"run-a-{pid}-p.png", f"p{pid}.png", state, f"2026-12-17T00:00:0{pid}+00:00"))

    def shown():
        issues = api.get(base + "/operations-status").json()["passCopyIssues"]
        return (issues["missing"], issues["waiting"], issues["acknowledged"],
                sorted(item["photoId"] for item in issues["items"]))

    def acknowledge(*pids, note="부품을 찾아 재검 구역으로 옮겼습니다."):
        return api.post(target, json=dict(items=[dict(run="run-a", photoId=pid) for pid in pids], note=note))

    assert shown() == (2, 1, 0, [1, 2, 3])
    assert api.put(base + "/access/assignment", json={"userId": member, "role": "inspector"}).is_success
    # An inspector sees the notice and cannot clear it.
    api.headers.update(login(api, "member"))
    refused = acknowledge(1)
    assert refused.status_code == 403 and refused.json()["code"] == "forbidden", refused.text
    assert shown() == (2, 1, 0, [1, 2, 3])
    api.headers.update(login(api, "admin"))
    # A note is required, and a copy that still waits in the pass folder cannot be acknowledged away.
    assert acknowledge(1, note="   ").status_code == 422
    assert api.post(target, json=dict(items=[dict(run="run-a", photoId=1)])).status_code == 422
    waiting = acknowledge(1, 3)
    assert waiting.status_code == 409 and waiting.json()["code"] == "pass_copy_changed", waiting.text
    assert shown() == (2, 1, 0, [1, 2, 3])
    assert all(event["event"] != "pass_copy_acknowledged" for event in store.read_state(project)["accessHistory"])
    assert api.put(base + "/access/assignment", json={"userId": member, "role": "manager"}).is_success
    before = len(store.read_state(project)["accessHistory"])
    api.headers.update(login(api, "member"))
    done = acknowledge(1)
    assert done.status_code == 200 and done.json()["acknowledged"] == 1, done.text
    assert shown() == (1, 1, 1, [2, 3])
    # Who, when and why: in the project's audit record and on the copy's own record.
    history = store.read_state(project)["accessHistory"]
    assert len(history) == before + 1
    event = history[-1]
    assert (event["event"], event["actor"], event["note"]) == (
        "pass_copy_acknowledged", "member", "부품을 찾아 재검 구역으로 옮겼습니다.")
    assert event["items"] == [dict(run="run-a", photoId=1)] and event["at"]
    with decision_records.connection(store.v2_dir(project)) as db:
        kept = db.execute("select state,ackBy,ackAt,ackNote from mes.live_copy_returns where pid=1").fetchone()
    assert tuple(kept) == ("missing", "member", done.json()["at"], "부품을 찾아 재검 구역으로 옮겼습니다.")
    again = acknowledge(1)
    assert again.status_code == 200 and again.json() == done.json()
    assert store.read_state(project)["accessHistory"] == history
    assert acknowledge(1, note="다른 조치").status_code == 409
    api.headers.update(login(api, "admin"))
    assert acknowledge(1).status_code == 409
    assert acknowledge(2, note="출하 전 부품을 회수했습니다.").status_code == 200
    assert shown() == (0, 1, 2, [3])


# ------------------------------------------------------------------ field-sampled automatic pass

@pytest.fixture
def field(server, monkeypatch):  # noqa: F811
    """A detection project whose stand-in model has a frozen field configuration (as the product freezes it)."""
    from backend.tests.test_field_evidence import config, seed_catches
    from backend.tests.test_inspection_carry import held_worker, register_test_models
    from backend.tests.test_operating_model import mark_designated, stand_in_weights

    cfg = config("field")
    api, inspect, ledger_rows, directory, _ = held_worker(server, monkeypatch, cfg)
    base = "/api/v2/projects/" + directory.parent.name.rsplit("-", 1)[-1]
    register_test_models(server[0], base.rsplit("/", 1)[1], "field")
    stand_in_weights({"models_dir": directory.parent / "models"}, "field")  # a pass names the files that judged it
    mark_designated(server[0].state.project_dir, base.rsplit("/", 1)[1], "field")

    def open_stream():
        with decision_records.connection(directory) as db:
            seed_catches(db, cfg, 97)

    def unsampled():
        # No photo is drawn for the audit sample.
        monkeypatch.setattr(field_evidence, "DEFAULT_AUDIT_PERCENT", 0)

    def sampled():
        # Every photo is drawn for the audit sample.
        monkeypatch.setattr(field_evidence, "DEFAULT_AUDIT_PERCENT", 100)

    def run(photos):
        sent = api.post(base + "/models/field/inspections/upload", files=[("files", item) for item in photos])
        assert sent.status_code == 202, sent.text
        path = base + "/inspections/" + sent.json()["id"]
        status = terminal(api, path)
        assert status["state"] in ("completed", "needs_review"), status
        return path, status, {r["name"]: r for r in api.get(path + "/photos?limit=100").json()["items"]}

    return api, base, run, open_stream, unsampled, sampled


def test_field_pass_needs_the_evidence_and_an_audit_draw_always_goes_to_a_person(field):
    api, base, inspect, open_stream, unsampled, sampled = field
    # Too few confirmed catches: every pass candidate waits for a person.
    run, status, found = inspect([("early.png", png(10))])
    assert found["early.png"]["verdict"] == "REVIEW" and passed(api, run) == 0
    assert found["early.png"]["fieldAssignment"]["suspended"]
    open_stream()
    # The evidence is there, but this photo is drawn for the audit sample: a person looks at it.
    sampled()
    run, status, found = inspect([("audit.png", png(20))])
    row = found["audit.png"]
    assert row["verdict"] == "REVIEW" and row["fieldAssignment"]["stream"] == "audit" and passed(api, run) == 0
    assert not row["fieldAssignment"]["automaticPass"]
    unsampled()
    run, status, found = inspect([("pass.png", png(30))])
    row = found["pass.png"]
    assert row["verdict"] == "OK" and row["fieldAssignment"]["automaticPass"] and passed(api, run) == 1


def test_a_person_rejecting_a_field_pass_stops_the_automatic_pass_and_is_never_overruled_by_it(field):
    api, base, inspect, open_stream, unsampled, _ = field
    open_stream()
    unsampled()
    run, status, found = inspect([("part.png", png(40))])
    assert found["part.png"]["verdict"] == "OK" and passed(api, run) == 1
    # The same photo again while the stream is open: the model's own pass is not a person's decision.
    again, _, repeat = inspect([("part.png", png(40))])
    assert repeat["part.png"]["decision"] is None and not repeat["part.png"].get("decisionSourceRun")
    # A person finds the defect in the passed photo.
    assert decide(api, run, status, found["part.png"]["id"], "NG", 0, override=True).status_code == 200
    assert passed(api, run) == 0
    # The confirmed miss closes the stream: a new pass candidate waits for a person.
    later, _, new = inspect([("new.png", png(50))])
    assert new["new.png"]["verdict"] == "REVIEW" and passed(api, later) == 0
    assert new["new.png"]["fieldAssignment"]["suspended"]
    # The rejected photo itself comes back as the person's reject, never as the model's pass.
    third, _, same = inspect([("part.png", png(40))])
    assert same["part.png"]["decision"] == "NG" and passed(api, third) == 0


def photo_of(api, run, pid=1):
    return next(p for p in api.get(run + "/photos").json()["items"] if p["id"] == pid)


def in_review(api, run):
    """The photo waits for a person: no pass, no reject, and the screen says two people differed."""
    after, row = api.get(run).json(), photo_of(api, run)
    assert after["counts"] == {"REVIEW": 1} and after["reviewCount"] == 1, after
    assert row["decision"] is None and row["needsReview"] and row["returnedForDisagreement"] is True, row
    return row


def test_disagreement_with_a_reject_does_not_restore_the_models_automatic_pass(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, _ = goodbad(app, api, "불합격에 대한 다른 의견")
    stand_in(monkeypatch, model_pass)
    assert allow_exception(api, base).status_code == 200
    api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    assert rows(api, run)["part.png"][0] == "OK"  # the model's automatic pass under the exception
    with monkeypatch.context() as person:
        person.setattr(inspection, "actor", lambda request: "first")
        assert decide(api, run, summary, 1, "NG", 0, override=True).status_code == 200  # first person: defect
    assert passed(api, run) == 0
    disagree(api, base, vote="OK")  # second person: not a defect
    # Two people disagree about a part the first called defective: a person decides, not the model.
    row = in_review(api, run)
    # A manager settles it, with a reason (a person's pass over the reject would be one more disagreement).
    # The second person is a stand-in for no login here, which nobody can tell from the manager. Only when another
    # identified person says good too does the photo leave review; a plain undo of the settlement returns it there.
    with monkeypatch.context() as person:
        person.setattr(inspection, "actor", lambda request: "manager")
        look(api, run, 1)    # V12: who settles as good has opened the photo
        assert api.post(f"{run}/photos/1/settlement", json=dict(
            decision="OK", reason="부품을 다시 확인했습니다.", revision=row["decisionRevision"],
            policyRevision=summary["policyRevision"])).status_code == 200
        assert api.get(run).json()["counts"] == {"REVIEW": 1}
        person.setattr(inspection, "actor", lambda request: "third")
        assert decide(api, run, summary, 1, "OK", row["decisionRevision"] + 1).status_code == 200
    assert api.get(run).json()["counts"] == {"OK": 1}
    with monkeypatch.context() as person:
        person.setattr(inspection, "actor", lambda request: "manager")
        undone = api.delete(f"{run}/photos/1/decision", params=dict(
            revision=photo_of(api, run)["decisionRevision"], policyRevision=summary["policyRevision"]))
    assert undone.status_code == 200, undone.text
    assert api.get(run).json()["counts"] == {"REVIEW": 1}


def test_disagreement_with_a_pass_of_a_model_reject_does_not_restore_the_automatic_reject(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, _ = goodbad(app, api, "합격에 대한 다른 의견")
    stand_in(monkeypatch, model_pass)
    run = upload(api, base, ["ng.png"])
    summary = terminal(api, run)
    assert api.get(run).json()["counts"] == {"NG": 1}  # the model's own reject
    # Switched on only now: with it on, every reject of the model goes to a person first (``reject_samples``).
    api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    with monkeypatch.context() as person:
        person.setattr(inspection, "actor", lambda request: "first")
        assert decide(api, run, summary, 1, "OK", 0, override=True).status_code == 200  # first person: good
    assert passed(api, run) == 0   # the pass waits for its second person: not counted as a pass yet
    disagree(api, base, vote="NG")
    # Neither the first person's pass nor the model's reject stands by itself: a person settles it.
    row = in_review(api, run)
    assert decide(api, run, summary, 1, "NG", row["decisionRevision"]).status_code == 200
    assert api.get(run).json()["counts"] == {"NG": 1}


@pytest.mark.parametrize("first", ["OK", "NG"])
def test_disagreement_after_the_operating_model_changed_still_returns_the_photo_to_review(server, monkeypatch, first):  # noqa: F811
    app, api = server
    _, base, project = goodbad(app, api, "모델 변경 뒤의 다른 의견 " + first)
    stand_in(monkeypatch, model_pass if first == "NG" else held_pass)
    if first == "NG":
        assert allow_exception(api, base).status_code == 200
    api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    with monkeypatch.context() as person:
        person.setattr(inspection, "actor", lambda request: "first")
        assert decide(api, run, summary, 1, first, 0, override=first == "NG").status_code == 200
    # Another model becomes the operating model before the second person looks.
    with store.transaction(project) as state:
        store.add_job(state, "other", "training", last_state="done")
        state["activeModelId"] = "other"
        state["designationHistory"].append(dict(DESIGNATED, id="u", modelId="other"))
    disagree(api, base, vote="NG" if first == "OK" else "OK")
    in_review(api, run)


# ------------------------------------------------------------------ line: a resend after a person's reversal

def sent_by_the_only_line(project):
    """The line records written directly (``line_pass``) name the project's one line key as the input they came from, as
    every record of a request does: a record that names none cannot be handed out again."""
    from backend.api.v2 import line_keys

    with line_keys.connect(Path(project["project_dir"]).parent) as db:
        (key,), = db.execute("select id from keys where project=?", (project["id"],)).fetchall()
    with decision_records.connection(store.v2_dir(project)) as db:
        for table, column in (("decisions", "body"), ("line_requests", "decision")):
            db.execute(f"update mes.{table} set {column}=json_set({column},'$.lineKey',json_object('id',?,'name','')) "
                       f"where json_extract({column},'$.source')='api'", (key,))


def line_pass(project, monkeypatch, data, key):
    """One line request that the product answered with an automatic pass under open field evidence."""
    from backend.api.v2 import designation, model_binding, model_manifests
    from backend.tests.test_field_evidence import config, seed_catches
    from backend.tests.test_operating_model import judged_by

    cfg = config("model")
    monkeypatch.setattr(designation, "stored_pass_facts", lambda *_: {"split": "test", "defects": 30, "missed": 0})
    monkeypatch.setattr(model_manifests, "model_state", lambda *args: {"photos": {"t": {"sha256": "a" * 64}}})
    monkeypatch.setattr(field_evidence, "DEFAULT_AUDIT_PERCENT", 0)  # this photo is not drawn for the audit sample
    with decision_records.connection(store.v2_dir(project)) as db:
        seed_catches(db, cfg, 97)
    digest = hashlib.sha256(data).hexdigest()
    fingerprint = json.dumps(["operating", "part.png", digest, 5.0])
    taken = line_answers.take_request(project, key, fingerprint, None, owner="test", decision_id="line-pass", unproven=False,
                                      only_key=lambda: True)
    assert taken == (None, "line-pass", False)
    item = dict(decisionId="line-pass", source="api", project=project["id"], time="2026-12-10T00:00:00+00:00",
                modelId="model", modelVersion=None, policyVersion=None, name="part.png", photoHash=digest,
                overrideHistory=[], policy=dict(fieldConfig=cfg), regions=[], reasons=["OK"], verdict="합격",
                fieldScoreValid=True, wouldPass=True, modelVerdict="OK", score=.99, **judged_by(project, "model"))
    state = store.metadata(project)[0]
    # What judged it, as ``line_inference.evaluate`` writes it: a pass that does not say so is held at every exit.
    item.update(modelFingerprint=model_binding.load(project, "model").digest,
                designationRevision=len(designation.history(state)))
    line_inference.record_line(project, item, key, data=data, normal_revision=state.get("normalRevision", 0),
                               rule_revision=state.get("passRuleRevision", 0),
                               region_revision=line_inference._region_revision(state), wait_limit=None, deadline=None,
                               answering=False)
    return item


def test_line_resend_answers_the_current_decision_after_a_person_rejected_it(team, monkeypatch):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "라인 번복 뒤 재전송")
    stand_in(monkeypatch, model_pass)
    data = png(dot=0)
    first = line_pass(project, monkeypatch, data, "part-1")
    assert first["verdict"] == "합격" and first["fieldAssignment"]["automaticPass"], (first["verdict"], first["reasons"])
    key = api.post(base + "/inference-keys", json={"name": "검사 라인"}).json()["key"]
    sent_by_the_only_line(project)

    def resend():
        return api.post(base + "/models/operating/infer", files={"file": ("part.png", data, "image/png")},
                        headers={"Authorization": "Bearer " + key, "Idempotency-Key": "part-1"})

    replay = resend()
    assert replay.status_code == 200 and replay.json()["verdict"] == "합격", replay.text  # an honest resend
    assert replay.json()["changedAfterFirstReply"] is None
    # A person rejects that line decision in the review screen.
    changed = api.put(base + "/line-decisions/line-pass/confirmation", json={"revision": 0, "verdict": "NG"})
    assert changed.status_code == 200 and changed.json()["verdict"] == "불합격", changed.text
    again = resend()
    # Safety wins over idempotency: the same request key now gets the person's reject, and is told so.
    assert again.status_code == 200, again.text
    answer = again.json()
    assert answer["decisionId"] == "line-pass" and answer["verdict"] == "불합격"
    assert answer["reasons"] == ["operator_decision"]
    assert answer["changedAfterFirstReply"]["firstVerdict"] == "합격"
    assert answer["changedAfterFirstReply"]["firstReasons"] == ["OK"]
    # A line is told that the answer changed, and not when a person changed it (ruling R3 of 2026-12-23).
    assert changed.json()["overrideHistory"][-1]["at"] and answer["changedAfterFirstReply"]["changedAt"] is None
    # The person takes the reject back. A part that a person rejected does not return to the model's own
    # pass through an undo: the record waits for a person, and the resend says so.
    undone = api.put(base + "/line-decisions/line-pass/confirmation", json={"revision": 1, "verdict": None})
    assert undone.status_code == 200 and undone.json()["verdict"] == "재검", undone.text
    third = resend().json()
    assert third["verdict"] == "재검" and third["reasons"] == ["REVIEW"]
    assert third["changedAfterFirstReply"]["firstVerdict"] == "합격" and "overrideHistory" not in third
    # A person looks at the part and passes it: that decision is the answer.
    # No photo of it was kept, so the pass states that the part itself was checked.
    bare = api.put(base + "/line-decisions/line-pass/confirmation", json={"revision": 2, "verdict": "OK"})
    assert bare.status_code == 422 and bare.json()["code"] == "part_check_required", bare.text
    passed_by_hand = api.put(base + "/line-decisions/line-pass/confirmation",
                             json=dict(revision=2, verdict="OK", **PART_CHECKED))
    assert passed_by_hand.status_code == 200 and passed_by_hand.json()["verdict"] == "합격", passed_by_hand.text
    assert resend().json()["verdict"] == "합격"
    # A pass whose record is gone cannot be compared with anything: it is refused, not repeated.
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("delete from mes.decisions where id='line-pass'")
    lost = resend()
    assert lost.status_code == 409 and lost.json()["code"] == "decision_record_missing", lost.text


def test_line_resend_after_an_undone_reject_waits_for_a_person_once_someone_else_rejected_the_photo(team, monkeypatch):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "번복을 되돌린 뒤 재전송")
    stand_in(monkeypatch, held_pass)
    data = png(dot=0)
    line_pass(project, monkeypatch, data, "part-1")
    key = api.post(base + "/inference-keys", json={"name": "검사 라인"}).json()["key"]
    sent_by_the_only_line(project)
    confirmation = base + "/line-decisions/line-pass/confirmation"

    def resend():
        return api.post(base + "/models/operating/infer", files={"file": ("part.png", data, "image/png")},
                        headers={"Authorization": "Bearer " + key, "Idempotency-Key": "part-1"})

    assert api.put(confirmation, json={"revision": 0, "verdict": "NG"}).status_code == 200
    # Meanwhile someone rejects the same photo in a folder inspection.
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    assert decide(api, run, summary, 1, "NG", 0).status_code == 200
    # The first person takes their own line reject back. After a person acted the model's pass never answers
    # again (verdicts rule 4), and another person's reject of the same photo stands against it as well: the
    # record waits for a person.
    undone = api.put(confirmation, json={"revision": 1, "verdict": None})
    assert undone.status_code == 200 and undone.json()["verdict"] == "재검", undone.text
    held = resend()
    assert held.status_code == 200, held.text
    answer = held.json()
    # The line is not told to pass a part that another person's reject still stands against.
    assert answer["decisionId"] == "line-pass" and answer["verdict"] == "재검"
    assert answer["reasons"] == ["REVIEW"] and answer["reasonDetails"]
    assert answer["changedAfterFirstReply"]["firstVerdict"] == "합격" and "overrideHistory" not in answer

    def stored():
        with decision_records.connection(store.v2_dir(project)) as db:
            return json.loads(db.execute("select body from mes.decisions where id='line-pass'").fetchone()[0])

    # The record says what the line was told: it is no pass in any count, and it names why.
    record = stored()
    assert record["verdict"] == "재검" and record["humanVerdict"] is None and record["reasons"] == ["REVIEW"]
    # That reject is taken back too. The record does not return to a pass by itself: a person decides it.
    taken_back = api.delete(run + "/photos/1/decision", params=dict(revision=1, policyRevision=summary["policyRevision"]))
    assert taken_back.status_code == 200, taken_back.text
    assert resend().json()["verdict"] == "재검" and stored()["verdict"] == "재검"
    confirmed = api.put(confirmation, json=dict(revision=2, verdict="OK", **PART_CHECKED))
    assert confirmed.status_code == 200 and confirmed.json()["verdict"] == "합격", confirmed.text
    free = resend().json()
    assert free["verdict"] == "합격" and free["reasons"] == ["operator_decision"]
    assert free["changedAfterFirstReply"]["firstVerdict"] == "합격"


# ------------------------------------------------------------------ backup and restore

def test_restore_brings_back_decisions_with_their_repeats_and_the_index_keeps_working(tmp_path, monkeypatch):
    from backend import team_restore
    from backend.main import create_app

    def site(root):
        monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(root / "state"))
        app = create_app(project_dir=str(root / "projects"))
        return app, TestClient(app, headers={"X-Vision-Token": app.state.api_token})

    def photo(api, run):
        return api.get(run + "/photos").json()["items"][0]

    stand_in(monkeypatch, held_pass)
    root = tmp_path / "site"
    app, client = site(root)
    with client as api:
        _, base, _ = goodbad(app, api, "백업과 복원")
        first = upload(api, base, ["part.png"])
        summary = terminal(api, first)
        assert decide(api, first, summary, 1, "OK", 0).status_code == 200
        second = upload(api, base, ["part.png"])
        terminal(api, second)
        # C1 (adjusted by the worker): no pass is carried; the later inspection waits for a person.
        assert passed(api, second) == 0 and not photo(api, second).get("decisionSourceRun")
    until(lambda: not inspection._workers, 30)
    archive = tmp_path / "backup.tar.gz"
    team_restore.backup(root, archive)
    # After the backup the pass is taken back.
    app, client = site(root)
    with client as api:
        assert decide(api, first, summary, 1, "NG", 1, override=True).status_code == 200
        assert passed(api, second) == 0
    until(lambda: not inspection._workers, 30)
    # The archive is restored on another path: the state of the backup, exactly, and nothing counted as stale.
    restored = tmp_path / "restored"
    team_restore.restore(restored, archive)
    app, client = site(restored)
    with client as api:
        assert passed(api, first) == 1 and passed(api, second) == 0
        assert api.get(base + "/operations-status").json()["returnedInheritedDecisions"] is None
        third = upload(api, base, ["part.png"])
        terminal(api, third)
        assert passed(api, third) == 0  # the restored pass is not repeated (C1)
        summary = api.get(first).json()
        assert decide(api, first, summary, 1, "NG", 1, override=True).status_code == 200
        # The index keeps working after the restore: the reject is repeated in the next inspection.
        fourth = upload(api, base, ["part.png"])
        terminal(api, fourth)
        assert photo(api, fourth)["decision"] == "NG" and passed(api, fourth) == 0
        for run in (second, third):
            assert passed(api, run) == 0
    until(lambda: not inspection._workers, 30)


# ------------------------------------------------------------------ really trained models other than classification

def boxes(api, pid, base):
    files = []
    for i in range(12):
        out = io.BytesIO()
        Image.new("RGB", (241 + i, 121), (100 + i, 0, 130)).save(out, "PNG")
        files.append(("files", (f"{i}.png", out.getvalue(), "image/png")))
    api.post(base + "/labels", json={"name": "pit"}).raise_for_status()
    job = api.post(base + "/imports", files=files).json()
    assert wait(api, pid, job["id"])["state"] == "done"
    for i, p in enumerate(api.get(base + "/photos").json()["items"]):
        body = dict(revision=0, reviewed=True,
                    boxes=[dict(id="one", cls="pit", x=45, y=30, w=30, h=20)] if i % 4 else [])
        api.put(base + "/photos/" + p["id"] + "/annotation", json=body).raise_for_status()
    return [files[0][1], files[1][1]]


def masks(api, pid, base):
    from backend.tests.test_api_v2_segmentation import sample
    files = [item for i in range(20) for item in sample(i)]
    job = api.post(base + "/imports", files=files).json()
    assert wait(api, pid, job["id"])["state"] == "done"
    return [sample(0)[0][1], sample(1)[0][1]]


def good_only(api, pid, base):
    from backend.tests.test_api_v2_patchcore import upload as good
    files = good(api, pid, 6)
    return [files[0][1], files[1][1]]


@pytest.mark.parametrize("task,prepare", [("detection", boxes), ("segmentation", masks), ("anomaly", good_only)])
def test_real_model_passes_nothing_by_itself_and_repeats_only_a_standing_decision(
        unlearned_is_kept, daemon, task, prepare):  # noqa: F811
    if not Path(os.environ.get("MODU_GETITUNE_PYTHON", "")).is_file():
        pytest.skip("MODU_GETITUNE_PYTHON is not configured with the isolated engine interpreter")
    if task == "anomaly" and not (Path(os.environ.get("MODU_ANOMALY_PYTHON", "")).is_file()
                                  and Path(os.environ.get("MODU_ANOMALY_WEIGHTS", "")).is_file()):
        pytest.skip("Isolated anomaly interpreter and its pinned weights are required")
    api, _ = daemon()
    pid = create(api, "교차 점검 " + task, task)
    base = f"/api/v2/projects/{pid}"
    photos = prepare(api, pid, base)
    # A detection or segmentation model trained without an approved pretrained file is for trials only: the start asks
    # for that to be confirmed, as the screen does.
    confirmations = ["pretrained_required"] if task in ("detection", "segmentation") else []
    started = api.post(base + "/training", json={"speed": "fast", "confirmations": confirmations})
    assert started.status_code == 202, started.text
    done = trained(api, pid, started.json()["id"])
    require_done(done)
    model = done["modelId"]
    # The stored evaluation of this small model cannot open the automatic pass. Designation is tried so that
    # the inspection is a production one where the product allows it; otherwise it is a trial inspection.
    api.put(base + f"/models/{model}/active", json={"reason": "교차 점검"})

    def inspect():
        sent = api.post(base + f"/models/{model}/inspections/upload",
                        files=[("files", (name, data, "image/png")) for name, data, _ in photos])
        assert sent.status_code == 202, sent.text
        run = base + "/inspections/" + sent.json()["id"]
        deadline = time.monotonic() + 600
        while api.get(run).json()["state"] not in ("completed", "needs_review", "failed", "aborted"):
            assert time.monotonic() < deadline
            time.sleep(.5)
        status = api.get(run).json()
        assert status["state"] in ("completed", "needs_review"), status
        return run, status, {p["name"]: p for p in api.get(run + "/photos").json()["items"]}

    first, status, found = inspect()
    assert status["counts"].get("OK", 0) == 0, (status, found)
    assert all(p["verdict"] in ("REVIEW", "NG") for p in found.values()), found
    # A person passes one photo.
    chosen = next((p for p in found.values() if p["verdict"] == "REVIEW" and not p.get("processingError")),
                  None) or next(iter(found.values()))
    assert decide(api, first, status, chosen["id"], "OK", 0, override=chosen["verdict"] != "REVIEW").status_code == 200
    second, after, again = inspect()
    copy = again[chosen["name"]]
    others = [p for p in again.values() if p["name"] != chosen["name"]]
    assert all(p["decision"] is None and p["verdict"] in ("REVIEW", "NG") for p in others), others
    # No pass is carried (C1, ruling of 2026-12-23): on the same photo the next inspection says again exactly what the
    # model said the first time, for the same reason. The anomaly model leaves it to a person.
    assert (copy["verdict"], copy.get("reason")) == (chosen["verdict"], chosen.get("reason")), (chosen, copy)
    if task == "anomaly":
        assert copy["verdict"] == "REVIEW", copy
    assert copy["decision"] is None and copy["decisionSourceRun"] is None, copy
    assert after["counts"].get("OK", 0) == 0
    # The person rejects it after all: nothing becomes a pass, here or in the next inspection.
    assert decide(api, first, status, chosen["id"], "NG", 1, override=True).status_code == 200
    assert api.get(second).json()["counts"].get("OK", 0) == 0
    third, final, last = inspect()
    row = last[chosen["name"]]
    assert final["counts"].get("OK", 0) == 0 and row["decision"] in (None, "NG"), row
    if row["decision"] is None:
        # It waits for a person, and the screen names the reject that stands.
        assert row["needsReview"] and row["previousDecision"]["decision"] == "NG", row
        assert row["previousDecision"]["sourceRun"] == first.rsplit("/", 1)[1]


# ------------------------------------------------------------------ line: the answer names the part it is for

@pytest.mark.parametrize("task", ["classification", "detection", "anomaly"])
def test_a_line_answer_names_the_part_stored_for_the_request_key_in_every_kind_of_project(team, task, monkeypatch):  # noqa: F811
    """Also where there is no sampling policy and not even a model: the caller compares the part before it
    acts on a pass, so the answer always says which part the server stored for that request key."""
    app, api = team
    monkeypatch.setattr("backend.api.v2.task_availability.anomaly_installed", lambda: True)
    api.headers.update(login(api, "admin"))
    pid = api.post("/api/v2/projects", json={"name": "부품 번호 " + task, "task": task}).json()["id"]
    base = f"/api/v2/projects/{pid}"
    key = api.post(base + "/inference-keys", json={"name": "검사 라인"}).json()["key"]

    def send(request_key, part=None):
        return api.post(base + "/models/missing/infer", params={"partId": part} if part else None,
                        files={"file": ("part.png", png(dot=0), "image/png")},
                        headers={"Authorization": "Bearer " + key, "Idempotency-Key": request_key})

    first = send("k-1", "부품 7")
    assert first.status_code == 200, first.text
    answer = first.json()
    assert answer["partId"] == "부품 7" and answer["approximatePart"] is False
    assert answer["fieldAssignment"] is None and answer["verdict"] == "재검"
    assert send("k-1", "부품 7").json() == answer  # the resend says the same part
    # The part is part of what the key was reserved with: the same key never answers for another part.
    for other in ("부품 8", None):
        refused = send("k-1", other)
        assert refused.status_code == 409 and refused.json()["code"] == "idempotency_conflict", refused.text
    without = send("k-2").json()
    assert without["partId"] is None and without["approximatePart"] is True
    with decision_records.connection(store.v2_dir(project_of(app.state.core, pid))) as db:
        stored = {json.loads(body).get("partId") for body, in db.execute("select body from mes.decisions")}
    assert stored == {"부품 7", None}


def test_a_line_resend_names_the_part_after_a_persons_reject_and_after_its_undo(team, monkeypatch):  # noqa: F811
    """A classification model without a sampling policy: no field assignment, and still the part is named,
    in the first answer and in every answer to the same key after people changed the record."""
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "부품 번호와 재전송")
    stand_in(monkeypatch, model_pass)
    key = api.post(base + "/inference-keys", json={"name": "검사 라인"}).json()["key"]
    data = png(dot=0)

    def send(part="부품 7", request_key="k-1"):
        return api.post(base + "/models/operating/infer", params={"partId": part} if part else None,
                        files={"file": ("part.png", data, "image/png")},
                        headers={"Authorization": "Bearer " + key, "Idempotency-Key": request_key})

    first = send()
    assert first.status_code == 200, first.text
    answer = first.json()
    assert answer["partId"] == "부품 7" and answer["approximatePart"] is False and answer["fieldAssignment"] is None
    confirmation = f"{base}/line-decisions/{answer['decisionId']}/confirmation"
    rejected = api.put(confirmation, json={"revision": 0, "verdict": "NG"})
    assert rejected.status_code == 200 and rejected.json()["partId"] == "부품 7", rejected.text
    again = send().json()
    assert again["verdict"] == "불합격" and again["partId"] == "부품 7" and again["approximatePart"] is False
    assert again["changedAfterFirstReply"]["firstVerdict"] == answer["verdict"]
    undone = api.put(confirmation, json={"revision": 1, "verdict": None})
    assert undone.status_code == 200 and undone.json()["partId"] == "부품 7", undone.text
    third = send().json()
    assert third["verdict"] == "재검" and third["partId"] == "부품 7"
    look_line(api, base, answer["decisionId"])
    passed_by_hand = api.put(confirmation, json={"revision": 2, "verdict": "OK"})
    assert passed_by_hand.status_code == 200, passed_by_hand.text
    fourth = send().json()
    assert fourth["verdict"] == "합격" and fourth["partId"] == "부품 7" and fourth["decisionId"] == answer["decisionId"]
    # The same key is never answered for another part, whatever the record says now.
    assert send("부품 8").status_code == 409 and send(None).status_code == 409
    # A request without a part number says so in every answer.
    other = send(None, "k-2").json()
    assert other["partId"] is None and other["approximatePart"] is True
    assert send(None, "k-2").json()["partId"] is None


# ------------------------------------------------------------------ line: two-person confirmation

@pytest.fixture
def two_people(team, monkeypatch):  # noqa: F811
    """A project whose two-person confirmation selects every photo, an inspector besides the administrator,
    and a line whose photos the server holds for a person (the model's pass has no criterion yet)."""
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "라인 두 사람 확인")
    stand_in(monkeypatch, model_pass)
    member = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    assert api.put(base + "/access/assignment", json={"userId": member, "role": "inspector"}).is_success
    api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    key = api.post(base + "/inference-keys", json={"name": "검사 라인"}).json()["key"]

    def send(request_key, dot=0):
        sent = api.post(base + "/models/operating/infer", files={"file": ("part.png", png(dot=dot), "image/png")},
                        headers={"Authorization": "Bearer " + key, "Idempotency-Key": request_key})
        assert sent.status_code == 200, sent.text
        return sent.json()

    def by(name):
        api.headers.update(login(api, name))

    def confirm(decision, revision, verdict):
        if verdict == "OK":
            look_line(api, base, decision)
        return api.put(f"{base}/line-decisions/{decision}/confirmation",
                       json={"revision": revision, "verdict": verdict})

    def queued(decision):
        return [item for item in api.get(base + "/review").json()["items"] if item["id"] == "line/" + decision]

    def stored(decision):
        with decision_records.connection(store.v2_dir(project)) as db:
            return json.loads(db.execute("select body from mes.decisions where id=?", (decision,)).fetchone()[0])

    return api, base, project, send, by, confirm, queued, stored


def listed(api, base, decision):
    """The record as the decision list and its CSV show it: (verdict, second check, CSV verdict, CSV second check)."""
    record, = [row for row in api.get(base + "/decisions").json()["items"] if row["decisionId"] == decision]
    text = api.get(base + "/decisions?format=csv").content.decode("utf-8-sig")
    line, = [row for row in csv.DictReader(io.StringIO(text)) if row["판정 번호"] == decision]
    return record["verdict"], record.get("secondCheck"), line["판정"], line["두 사람 확인"]


def today(api, base):
    day = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    summary = api.get(base + "/decision-summary", params=dict(start=day.isoformat(), end=(day + timedelta(days=1)).isoformat()))
    assert summary.status_code == 200, summary.text
    return {name: summary.json()[name] for name in ("inspected", "passed", "failed", "waiting")}


def test_a_line_pass_the_setting_selects_waits_for_a_different_person(two_people):
    api, base, project, send, by, confirm, queued, stored = two_people
    first = send("k-1")
    decision = first["decisionId"]
    assert first["verdict"] == "재검"
    assert len(queued(decision)) == 1
    # One person passes it. The record stays a review, the line keeps being told so, and nothing counts it
    # as a pass.
    saved = confirm(decision, 0, "OK")
    assert saved.status_code == 200, saved.text
    assert saved.json()["verdict"] == "재검" and saved.json()["reasons"] == ["second_check_pending"]
    assert saved.json()["reasonDetails"][0]["message"].startswith("한 사람이 합격으로 판정했습니다.")
    assert saved.json()["overrideHistory"][-1]["secondCheck"] == "pending"
    again = send("k-1")
    assert again["decisionId"] == decision and again["verdict"] == "재검" and again["reasons"] == ["second_check_pending"]
    assert stored(decision)["humanVerdict"] is None
    assert listed(api, base, decision) == ("재검", "pending", "재검", "대기")
    assert today(api, base) == dict(inspected=1, passed=0, failed=0, waiting=1)
    # It is not theirs to confirm again: not in their queue, and refused when they try all the same.
    assert queued(decision) == []
    refused = confirm(decision, 1, "OK")
    assert refused.status_code == 409 and refused.json()["code"] == "second_check_same_person", refused.text
    assert send("k-1")["verdict"] == "재검" and len(stored(decision)["overrideHistory"]) == 1
    # A different person finds it in the queue as any other line photo: nothing says who decided what.
    by("member")
    item, = queued(decision)
    assert item["kind"] == "line" and item["revision"] == 1
    assert "admin" not in json.dumps(item, ensure_ascii=False) and not {"decision", "note", "firstReviewer"} & set(item)
    assert send("k-1")["verdict"] == "재검"
    agreed = confirm(decision, 1, "OK")
    assert agreed.status_code == 200 and agreed.json()["verdict"] == "합격", agreed.text
    assert agreed.json()["reasons"] == ["operator_decision"]
    event = agreed.json()["overrideHistory"][-1]
    assert event["secondCheck"] == "agreed" and event["firstReviewer"] != event["actor"]
    # From now on the same request key is answered with the pass, and it counts as one.
    after = send("k-1")
    assert after["verdict"] == "합격" and after["changedAfterFirstReply"]["firstVerdict"] == "재검"
    assert listed(api, base, decision) == ("합격", "agreed", "합격", "동의")
    assert today(api, base) == dict(inspected=1, passed=1, failed=0, waiting=0)
    assert queued(decision) == []
    by("admin")
    assert queued(decision) == []


def test_a_line_reject_takes_effect_at_once_and_a_disagreement_waits_for_a_person(two_people):
    api, base, project, send, by, confirm, queued, stored = two_people
    rejected = send("k-1", dot=1)["decisionId"]
    # A reject needs nobody else.
    saved = confirm(rejected, 0, "NG")
    assert saved.status_code == 200 and saved.json()["verdict"] == "불합격", saved.text
    assert send("k-1", dot=1)["verdict"] == "불합격" and "lineSecondCheck" not in stored(rejected)
    assert listed(api, base, rejected) == ("불합격", None, "불합격", "")
    by("member")
    assert queued(rejected) == []
    by("admin")
    # One person passes another part and a different person says it is a defect: neither decides it.
    decision = send("k-2", dot=2)["decisionId"]
    assert confirm(decision, 0, "OK").json()["reasons"] == ["second_check_pending"]
    by("member")
    differed = confirm(decision, 1, "NG")
    assert differed.status_code == 200, differed.text
    assert differed.json()["verdict"] == "재검" and differed.json()["reasons"] == ["conflicting_decisions"]
    event = differed.json()["overrideHistory"][-1]
    assert (event["event"], event["decision"], event["opinion"], event["secondCheck"]) == ("disagreement", None, "NG", "disagreed")
    assert send("k-2", dot=2)["verdict"] == "재검"
    assert listed(api, base, decision) == ("재검", "disagreed", "재검", "다른 의견")
    assert today(api, base) == dict(inspected=2, passed=0, failed=1, waiting=1)
    # Both see it again. No decision stands, so there is nothing an undo could return to: not anybody's pass.
    assert len(queued(decision)) == 1
    by("admin")
    assert len(queued(decision)) == 1
    undone = confirm(decision, 2, None)
    assert undone.status_code == 409 and undone.json()["code"] == "revision_conflict", undone.text
    assert send("k-2", dot=2)["verdict"] == "재검" and len(stored(decision)["overrideHistory"]) == 2
    # A person's pass over the other's word against it is one more disagreement; a manager settles it, with
    # a reason. Both good opinions are the same person's: the other's reject counts until its author takes it back.
    again = confirm(decision, 2, "OK")
    assert again.status_code == 200 and again.json()["reasons"] == ["conflicting_decisions"], again.text
    settled = settled_line(api, f"{base}/line-decisions/{decision}", 3)
    assert (settled.status_code, settled.json()["verdict"], settled.json()["reasons"]) == (200, "재검", ["settlement_open"])
    by("member")
    assert send("k-2", dot=2)["verdict"] == "재검"
    # No undo makes a pass (C2): with the reject withdrawn the photo waits until a person states a pass again.
    assert confirm(decision, 4, None).json()["verdict"] == "재검"
    assert send("k-2", dot=2)["verdict"] == "재검"
    assert confirm(decision, 5, "OK").json()["reasons"] == ["second_check_pending"]
    by("admin")
    assert confirm(decision, 6, "OK").json()["verdict"] == "합격"
    assert send("k-2", dot=2)["verdict"] == "합격"
    assert today(api, base) == dict(inspected=2, passed=1, failed=1, waiting=0)


def test_an_undo_never_turns_a_waiting_line_pass_into_a_pass(two_people):
    api, base, project, send, by, confirm, queued, stored = two_people
    decision = send("k-1")["decisionId"]
    first = send("k-1")
    # The person takes their own waiting pass back: the record is as the line was first answered.
    assert confirm(decision, 0, "OK").json()["reasons"] == ["second_check_pending"]
    undone = confirm(decision, 1, None)
    assert undone.status_code == 200, undone.text
    assert (undone.json()["verdict"], undone.json()["reasons"]) == (first["verdict"], first["reasons"])
    assert "lineSecondCheck" not in stored(decision) and len(queued(decision)) == 1
    # They pass it again, change their mind to a reject (at once), and take the reject back: they have no statement on
    # the photo any more (ruling of 2026-12-23; before, their own unconfirmed pass waited again), and pass it again.
    assert confirm(decision, 2, "OK").json()["reasons"] == ["second_check_pending"]
    assert confirm(decision, 3, "NG").json()["verdict"] == "불합격"
    assert send("k-1")["verdict"] == "불합격"
    back = confirm(decision, 4, None)
    assert back.status_code == 200, back.text
    assert back.json()["verdict"] == "재검" and back.json()["reasons"] == ["REVIEW"]
    assert send("k-1")["verdict"] == "재검" and len(queued(decision)) == 1
    assert confirm(decision, 5, "OK").json()["reasons"] == ["second_check_pending"]
    assert confirm(decision, 6, "OK").json()["code"] == "second_check_same_person"
    # The setting is switched off afterwards. What was selected when the decision was made stays selected.
    api.put(base + "/review/settings", json={"secondCheckPercent": 0}).raise_for_status()
    assert send("k-1")["verdict"] == "재검"
    assert confirm(decision, 6, "OK").json()["code"] == "second_check_same_person"
    by("member")
    assert confirm(decision, 6, "OK").json()["verdict"] == "합격"
    # A different person's undo of the confirmed pass does not leave the model's or one person's pass either.
    by("admin")
    taken = confirm(decision, 7, None)
    assert taken.status_code == 200 and taken.json()["verdict"] == "재검", taken.text
    assert send("k-1")["verdict"] == "재검"


def test_line_photos_are_selected_by_the_same_sampling_as_other_photos_when_the_decision_is_made(two_people, monkeypatch):
    from backend.api.v2 import review_claims

    api, base, project, send, by, confirm, queued, stored = two_people
    # C3 (adjusted by the worker): the check is off or every pass, so the mix a 50% draw gave is made by deciding
    # every other record with the check on and the rest with it off.
    drawn = {}
    for number in range(12):
        api.put(base + "/review/settings", json={"secondCheckPercent": 0 if number % 2 else 100}).raise_for_status()
        decision = send(f"k-{number}", dot=number)["decisionId"]
        answer = confirm(decision, 0, "OK").json()
        drawn[number] = selected = not number % 2
        assert (answer["verdict"], answer["reasons"]) == (
            ("재검", ["second_check_pending"]) if selected else ("합격", ["operator_decision"])), decision
        # The draw is stored with the decision.
        assert (stored(decision).get("lineSecondCheck") or {}).get("state") == ("pending" if selected else None)
    assert set(drawn.values()) == {True, False}
    # A later change of the setting does not move it, in either direction.
    for percent in (100, 0):
        api.put(base + "/review/settings", json={"secondCheckPercent": percent}).raise_for_status()
        for number, selected in drawn.items():
            assert send(f"k-{number}", dot=number)["verdict"] == ("재검" if selected else "합격")
    # A record that was drawn stays drawn. Its inspector takes the pass back and passes it again, and no
    # later draw lets it through, whatever that draw would have said.
    api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    draw = review_claims.second_key
    monkeypatch.setattr(review_claims, "second_key",
                        lambda kind, identifier, revision, percent: None if kind == "line" else draw(kind, identifier, revision, percent))
    for number, selected in drawn.items():
        decision = send(f"k-{number}", dot=number)["decisionId"]
        if selected:
            assert confirm(decision, 1, None).status_code == 200
            again = confirm(decision, 2, "OK")
            assert again.status_code == 200 and again.json()["reasons"] == ["second_check_pending"], again.text
            assert send(f"k-{number}", dot=number)["verdict"] == "재검"


def test_the_list_of_one_persons_line_passes_follows_the_present_setting(two_people):
    """V10, whose scenario C3 removed: no pass is drawn, and no earlier setting is remembered. While the check is off one
    person's pass is final and nothing is listed; while it is on, every such pass is listed by both readers, also one
    that was given before it was turned on."""
    from backend import team_upgrade_precheck
    from backend.api.v2 import carried

    api, base, project, send, by, confirm, queued, stored = two_people
    share = lambda percent: api.put(base + "/review/settings", json={"secondCheckPercent": percent}).raise_for_status()  # noqa: E731

    def listed_after_a_start():
        with decision_records.connection(store.v2_dir(project)) as db:
            db.execute("delete from mes.line_single_checked")
            db.execute("delete from mes.line_single_passes")
        before = team_upgrade_precheck.single_person_line_passes(Path(project["project_dir"]))
        carried._built.clear()
        carried.ensure(project)
        found = api.get(base + "/operations-status").json()["singlePersonLinePasses"]
        return before, sorted(item["decisionId"] for item in found["items"]) if found else []

    decisions = [send(f"k-{number}", dot=number)["decisionId"] for number in range(2)]
    share(0)
    assert confirm(decisions[0], 0, "OK").json()["verdict"] == "합격"
    share(100)
    share(0)
    assert confirm(decisions[1], 0, "OK").json()["verdict"] == "합격"
    assert listed_after_a_start() == (0, [])
    share(100)
    assert listed_after_a_start() == (2, sorted(decisions))


def test_upgrade_lists_line_passes_one_person_made_under_the_setting_and_leaves_them(two_people):
    from backend import team_upgrade_precheck
    from backend.api.v2 import carried

    api, base, project, send, by, confirm, queued, stored = two_people
    decisions = [send(f"k-{number}", dot=number)["decisionId"] for number in range(3)]
    # An earlier version: one person's pass stood at once, also where the setting selected the photo.
    api.put(base + "/review/settings", json={"secondCheckPercent": 0}).raise_for_status()
    for decision in decisions[:2]:
        assert confirm(decision, 0, "OK").json()["verdict"] == "합격"
    assert confirm(decisions[2], 0, "NG").json()["verdict"] == "불합격"
    api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("delete from mes.line_single_checked")
        db.execute("delete from mes.line_single_passes")
    assert api.get(base + "/operations-status").json()["singlePersonLinePasses"] is None
    folder = Path(project["project_dir"])
    assert team_upgrade_precheck.single_person_line_passes(folder) == 2
    before = {decision: stored(decision) for decision in decisions}
    for _ in range(2):  # the upgraded service starts, and starts again
        carried._built.clear()
        carried.ensure(project)
        found = api.get(base + "/operations-status").json()["singlePersonLinePasses"]
        assert found["count"] == 2 and found["at"]
        assert sorted(item["decisionId"] for item in found["items"]) == sorted(decisions[:2])
        assert {item["reviewer"] for item in found["items"]} == {before[decisions[0]]["overrideHistory"][-1]["actor"]}
        assert {item["name"] for item in found["items"]} == {"part.png"}
    # They are listed, not rewritten: the line is still answered with the pass.
    assert {decision: stored(decision) for decision in decisions} == before
    assert send("k-0", dot=0)["verdict"] == "합격"
    assert team_upgrade_precheck.single_person_line_passes(folder) == 0  # listed already
    # A pass made from now on waits for a different person and is no part of that list.
    later = send("k-9", dot=9)["decisionId"]
    assert confirm(later, 0, "OK").json()["reasons"] == ["second_check_pending"]
    carried._built.clear()
    carried.ensure(project)
    assert api.get(base + "/operations-status").json()["singlePersonLinePasses"]["count"] == 2


# ------------------------------------------------------------------ line: one rule for who may decide a record

def test_the_route_the_queue_and_the_assistant_agree_on_every_kind_of_line_record(team, monkeypatch):  # noqa: F811
    """Which line records a person can decide is one rule (line_inference.confirmation_basis). The same
    records are walked through the confirmation route, the review queue and the assistant's approval, and
    the three answer alike. The one stated limit: the assistant never offers a pass on a record whose photo
    was not kept; that pass is given on the review screen with the statement that the part was checked.
    The queue's answer is what the review screen can decide: the record is listed and, when it has a kept
    photo, that photo opens. A record whose kept photo can no longer be read is no dead end: all three treat
    it exactly like a record whose photo was not kept, and the list says that the photo cannot be read."""
    from fastapi import HTTPException

    from backend.assistant import decision_preview
    from backend.assistant.runtime import approval_target

    app, api = team
    api.headers.update(login(api, "admin"))
    pid, base, project = goodbad(app.state.core, api, "라인 판정 대상의 한 규칙")
    stand_in(monkeypatch, model_pass)
    key = api.post(base + "/inference-keys", json={"name": "검사 라인"}).json()["key"]
    data = png(dot=0)
    sent = api.post(base + "/models/operating/infer", files={"file": ("part.png", data, "image/png")},
                    params={"partId": "부품 7"}, headers={"Authorization": "Bearer " + key, "Idempotency-Key": "k-1"})
    assert sent.status_code == 200 and sent.json()["verdict"] == "재검", sent.text
    line_pass(project, monkeypatch, png(dot=1), "part-1")  # an automatic pass with its field assignment, no photo

    def stored(decision):
        with decision_records.connection(store.v2_dir(project)) as db:
            return json.loads(db.execute("select body from mes.decisions where id=?", (decision,)).fetchone()[0])

    # The walked case: the photo was kept, there is no field assignment, nobody has decided it.
    photo = stored(sent.json()["decisionId"])
    assert photo["fieldImageAvailable"] is True and not photo.get("fieldAssignment") and photo["overrideHistory"] == []
    automatic = stored("line-pass")
    assert automatic["fieldAssignment"] and not automatic.get("fieldImageAvailable") and automatic["verdict"] == "합격"
    bare = {k: v for k, v in photo.items() if k != "fieldImageAvailable"}
    other = png(dot=5)
    # A kept photo whose stored bytes are not the photo that was judged.
    file_of(project, hashlib.sha256(other).hexdigest()).write_bytes(png(dot=6))
    kinds = {
        "photo kept, no field assignment": photo,
        "photo kept, field sample": dict(photo, fieldAssignment=dict(automatic["fieldAssignment"], automaticPass=False)),
        "automatic pass, no photo": automatic,
        "automatic answer back in review, no photo": dict(
            automatic, verdict="재검", reasons=["REVIEW"],
            fieldAssignment=dict(automatic["fieldAssignment"], automaticPass=False)),
        "withdrawn pass, no photo": dict(bare, reasons=["source_decision_changed"], sourceDecisionChanged=dict(
            reason="source_decision_changed", at=photo["time"])),
        "never scored": dict(bare, reasons=["timeout"]),
        "kept photo is gone": dict(photo, photoHash=hashlib.sha256(b"gone").hexdigest()),
        "kept photo is another photo": dict(photo, photoHash=hashlib.sha256(other).hexdigest()),
    }
    admin = next(user for user in app.state.accounts.users() if user["username"] == "admin")
    admin = dict(admin, administrator=True)
    ids = {}
    with decision_records.connection(store.v2_dir(project)) as db:
        at = db.execute("select at from mes.decisions where id=?", (photo["decisionId"],)).fetchone()[0]
        for number, (name, body) in enumerate(kinds.items()):
            for verdict in ("NG", "OK"):
                ids[name, verdict] = decision = hashlib.md5(f"{name}/{verdict}".encode()).hexdigest()
                db.execute("insert into mes.decisions(id,at,body) values(?,?,?)",
                           (decision, at, json.dumps(dict(body, decisionId=decision, name=f"{number}-{verdict}.png"))))
        # The rule over the stored records (the queue's) is the rule over a record (the route's, the assistant's).
        for decision, body, basis in db.execute(f"select id,body,{line_inference.BASIS_SQL} from mes.decisions").fetchall():
            assert basis == line_inference.confirmation_basis(json.loads(body)), decision
    assert line_inference.confirmation_basis(dict(photo, source="run")) is None

    queue = api.get(base + "/review", params=dict(kind="line", limit=100)).json()
    listed = {item["id"].split("/", 1)[1]: item for item in queue["items"]}
    # The review screen decides a record with a photo only once the photo has opened.
    screen = {decision: "originalUrl" not in item or api.get(item["originalUrl"]).status_code == 200
              for decision, item in listed.items()}
    # Today's summary: two groups under their own counts, the photos first.
    summary = api.get(base + "/review", params=dict(kind="line", summary=True)).json()
    assert summary["counts"] == {"line": 5, "lineWithoutPhoto": 8}
    assert [(group.get("photoAvailable"), group["group"]["total"]) for group in summary["items"]] == [(None, 5), (False, 8)]
    damaged = [ids[name, verdict] for name in ("kept photo is gone", "kept photo is another photo") for verdict in ("NG", "OK")]
    # The photo of a record whose kept photo cannot be read is refused, whoever asks for it.
    assert {api.get(f"{base}/line-decisions/{decision}/photo").status_code for decision in damaged} == {404, 409}

    def card(decision, verdict, **body):
        try:
            target = approval_target("confirm_line", {"project_id": pid, "decision_id": decision,
                                                      "body": dict(revision=0, verdict=verdict, **body)})
            return bool(decision_preview.decision_preview(app.state.core, admin, "confirm_line", target))
        except HTTPException:
            return False

    # R148: the assistant offers no pass. It names the record, says what is checked there and where.
    for name, seen in (("kept photo is another photo", "부품을"), ("kept photo is gone", "부품을"),
                       ("withdrawn pass, no photo", "부품을"), ("photo kept, field sample", "사진을")):
        with pytest.raises(HTTPException) as refusal:
            decision_preview.decision_preview(app.state.core, admin, "confirm_line", approval_target(
                "confirm_line", {"project_id": pid, "decision_id": ids[name, "OK"], "body": dict(revision=0, verdict="OK")}))
        assert f"라인 재검 화면에서 {seen} 확인한 뒤" in refusal.value.detail, name
        assert refusal.value.place == dict(screen="line", decision=ids[name, "OK"]), name
    from backend.tests.test_carried_decisions import ledger

    statement = dict(partChecked=True, note="부품을 꺼내 표면을 직접 확인했습니다.")
    answers = {}
    for (name, verdict), decision in ids.items():
        record = stored(decision)
        unreadable = decision in damaged
        part = line_inference.confirmation_basis(record) == "part" or unreadable
        with decision_records.connection(store.v2_dir(project)) as db:
            assert line_inference.decision_basis(db, record) == (
                "part" if part else line_inference.confirmation_basis(record), unreadable), name
        offered = card(decision, verdict)
        # The statement cannot be made through the assistant at all.
        assert not card(decision, verdict, **statement)
        url = f"{base}/line-decisions/{decision}/confirmation"
        # A stored pass that is held for every reader is none that a good only confirms (R15).
        held = record["verdict"] != "합격" or api.get(f"{base}/line-decisions/{decision}/pass-basis").json().get("statement", False)
        assert record["verdict"] != "합격" or held == (ledger(api, base)[decision]["verdict"] != "합격"), name
        needed = part and verdict == "OK" and held
        if needed:
            # Turning a record without a photo into a pass needs the statement and the note, both.
            for missing in (dict(), dict(partChecked=True), dict(partChecked=True, note="  "), dict(note="확인함")):
                refused = api.put(url, json=dict(revision=0, verdict="OK", **missing))
                assert refused.status_code == 422 and refused.json()["code"] == "part_check_required", refused.text
                assert refused.json()["message"] == (
                    line_inference.PART_CHECK_UNREADABLE if unreadable else line_inference.PART_CHECK)
        look_line(api, base, decision)
        accepted = api.put(url, json=dict(revision=0, verdict=verdict, **(statement if needed else {})))
        assert accepted.status_code in (200, 404, 409), accepted.text
        answers[name, verdict] = (accepted.status_code == 200,
                                  screen.get(decision, False) if record["verdict"] == "재검" else None, offered)
    yes, no = (True, True, True), (False, False, False)
    assert answers == {
        # The one limit: no pass through the assistant (R148).
        ("photo kept, no field assignment", "NG"): yes, ("photo kept, no field assignment", "OK"): (True, True, False),
        ("photo kept, field sample", "NG"): yes, ("photo kept, field sample", "OK"): (True, True, False),
        # Not in review, so the queue has nothing to say.
        ("automatic pass, no photo", "NG"): (True, None, True), ("automatic pass, no photo", "OK"): (True, None, False),
        ("automatic answer back in review, no photo", "NG"): yes,
        ("automatic answer back in review, no photo", "OK"): (True, True, False),
        ("withdrawn pass, no photo", "NG"): yes, ("withdrawn pass, no photo", "OK"): (True, True, False),
        ("never scored", "NG"): no, ("never scored", "OK"): no,
        # Exactly like the records without a photo: a reject in one action anywhere, a pass on the review
        # screen only, with the statement.
        ("kept photo is gone", "NG"): yes, ("kept photo is gone", "OK"): (True, True, False),
        ("kept photo is another photo", "NG"): yes, ("kept photo is another photo", "OK"): (True, True, False),
    }, answers
    # In the queue: the records with a photo first, then the ones without, marked, with what a person needs
    # to find the part and why it is in review. They are counted under their own name.
    order = [bool(item.get("photoAvailable") is False) for item in queue["items"]]
    assert order == sorted(order) and order.count(True) == 8 and order.count(False) == 5
    assert queue["counts"] == {"line": 5, "lineWithoutPhoto": 8}
    # The four whose kept photo cannot be read are in the list with the records without a photo, and the
    # list says so. The others without a photo do not carry that mark.
    assert all(listed[decision].get("photoAvailable") is False and listed[decision]["photoUnreadable"] is True
               and "originalUrl" not in listed[decision] and listed[decision]["automaticResult"] for decision in damaged)
    assert sorted(decision for decision, item in listed.items() if item.get("photoUnreadable")) == sorted(damaged)
    marked = listed[ids["withdrawn pass, no photo", "OK"]]
    assert marked["kind"] == "line" and "originalUrl" not in marked and marked["partId"] == "부품 7"
    # Which line sent the record: the key's number and its equipment name then. A record from before that
    # was stored (here the one written without a line request) has none.
    sender = api.get(base + "/inference-keys").json()["items"][0]["id"]
    assert marked["lineSender"] == {"id": sender, "name": "검사 라인"} and "photoUnreadable" not in marked
    assert listed[damaged[0]]["lineSender"] == {"id": sender, "name": "검사 라인"}
    assert "lineSender" not in listed[ids["automatic answer back in review, no photo", "OK"]]
    assert (marked["automaticResult"], marked["reason"]) == ("합격", "source_decision_changed")
    assert marked["reasonText"].startswith("이어받은 판정을 내린 원래 검사에서") and marked["at"]
    kept = listed[ids["photo kept, no field assignment", "OK"]]
    assert kept["originalUrl"].endswith("/photo") and "photoAvailable" not in kept and "automaticResult" not in kept
    # Every record that can be decided has been decided by now. What is left is the photo they were made from.
    left = api.get(base + "/review", params=dict(kind="line", limit=100)).json()
    assert left["counts"] == {"line": 1}
    assert {item["id"] for item in left["items"]} == {"line/" + photo["decisionId"]}
    # A decision made without the photo because it could not be read says so, pass or reject.
    for verdict in ("NG", "OK"):
        made = stored(ids["kept photo is gone", verdict])["overrideHistory"][-1]
        assert made["photoUnreadable"] is True and bool(made.get("partChecked")) == (verdict == "OK"), made
    assert "photoUnreadable" not in stored(ids["withdrawn pass, no photo", "OK"])["overrideHistory"][-1]
    # The statement is kept with the decision and shown where decisions are read.
    passed_by_part = ids["withdrawn pass, no photo", "OK"]
    event = stored(passed_by_part)["overrideHistory"][-1]
    assert (event["partChecked"], event["note"]) == (True, statement["note"])
    assert "partChecked" not in stored(ids["withdrawn pass, no photo", "NG"])["overrideHistory"][-1]
    page = api.get(base + "/decisions", params=dict(limit=1000)).json()
    assert page["nextCursor"] is None, len(page["items"])
    shown = [row for row in page["items"] if row["decisionId"] == passed_by_part]
    assert len(shown) == 1, (len(page["items"]), sorted(row["decisionId"] for row in page["items"]), passed_by_part)
    shown, = shown
    assert shown["verdict"] == "합격" and shown["partCheck"]["note"] == statement["note"]
    assert shown["partCheck"]["by"] == event["actor"]
    text = api.get(base + "/decisions?format=csv&limit=1000").content.decode("utf-8-sig")
    line, = [row for row in csv.DictReader(io.StringIO(text)) if row["판정 번호"] == passed_by_part]
    assert line["부품 직접 확인"].startswith(statement["note"]) and line["판정"] == "합격"


def test_an_assistant_approval_is_that_persons_decision_and_never_the_second_persons(two_people, team):  # noqa: F811
    """The assistant's approval card is the decision of the person who approves it. It never passes a line record, with a
    photo or without (R148), and says so in the same words to everybody, whether or not somebody's pass waits. The second
    confirmation is made on the review screen, by a different person looking at the photo."""
    from fastapi import HTTPException

    from backend.assistant import decision_preview, own_page
    from backend.assistant.runtime import approval_target

    api, base, project, send, by, confirm, queued, stored = two_people
    app, _ = team
    pid = project["id"]
    people = {user["username"]: dict(user, administrator=user["username"] == "admin")
              for user in app.state.accounts.users()}

    def card(name, decision, revision, verdict):
        target = approval_target("confirm_line", {"project_id": pid, "decision_id": decision,
                                                  "body": dict(revision=revision, verdict=verdict)})
        try:
            return decision_preview.decision_preview(app.state.core, people[name], "confirm_line", target)["review"]
        except HTTPException as refused:
            return refused.detail

    decision = send("k-1")["decisionId"]
    # The card of a reject is offered to the manager, and approving it runs the route as that person. An inspector, who
    # must not learn a first pass, gets one refusal for every line photo in re-check, whether or not a pass is waiting.
    no_pass = own_page.line_pass(decision, stored(decision)["name"], True).detail
    assert card("admin", decision, 0, "NG")["mode"] == "line"
    assert card("admin", decision, 0, "OK") == card("member", decision, 0, "OK") == no_pass
    for verdict in ("NG", None):
        assert card("member", decision, 0, verdict) == decision_preview.RECHECK
    saved = confirm(decision, 0, "OK")
    assert saved.json()["verdict"] == "재검" and saved.json()["reasons"] == ["second_check_pending"]
    assert stored(decision)["lineSecondCheck"]["first"] == "admin"
    # Now it waits. The same person cannot pass it again, and no one can give the second confirmation here.
    assert card("admin", decision, 1, "OK") == card("member", decision, 1, "OK") == no_pass
    for verdict in ("NG", None):
        assert card("member", decision, 1, verdict) == decision_preview.RECHECK
    # Its author may still reject it or take it back through the assistant, as on the screen.
    assert card("admin", decision, 1, "NG")["previous"] == "OK"
    assert card("admin", decision, 1, None)["initial"] == "REVIEW"
    assert stored(decision)["verdict"] == "재검" and send("k-1")["verdict"] == "재검"
    # The second confirmation is a different person's, on the review screen.
    by("member")
    assert len(queued(decision)) == 1
    assert confirm(decision, 1, "OK").json()["verdict"] == "합격"

    # A record without a kept photo: a first person may state that the part was checked. Nobody can be shown the
    # photo a second time, so no statement confirms it: a second person can only reject it.
    by("admin")
    other = send("k-2", dot=1)["decisionId"]
    with decision_records.connection(store.v2_dir(project)) as db:
        body = {key: value for key, value in stored(other).items() if key != "fieldImageAvailable"}
        body.update(reasons=["source_decision_changed"],
                    sourceDecisionChanged=dict(reason="source_decision_changed", at=body["time"]))
        db.execute("update mes.decisions set body=? where id=?", (json.dumps(body, ensure_ascii=False), other))
        db.commit()
    assert card("admin", other, 0, "OK") == own_page.line_pass(other, stored(other)["name"], False).detail
    assert card("admin", other, 0, "NG")["mode"] == "line"
    statement = dict(partChecked=True, note="보관함의 부품을 꺼내 직접 확인했습니다.")
    path = f"{base}/line-decisions/{other}/confirmation"
    first = api.put(path, json=dict(revision=0, verdict="OK", **statement))
    assert first.status_code == 200 and first.json()["reasons"] == ["second_check_pending"], first.text
    assert api.put(path, json=dict(revision=1, verdict="OK", **statement)).json()["code"] == "second_check_same_person"
    by("member")
    waiting, = queued(other)
    assert waiting["photoAvailable"] is False and waiting["reason"] == "source_decision_changed"
    for stated in (dict(), statement):
        second = api.put(path, json=dict(revision=1, verdict="OK", **stated))
        assert second.status_code == 422, second.text
        # Without a statement the refusal is the one every record without a photo gets: it tells nothing.
        assert second.json()["code"] == ("photo_not_shown" if stated else "part_check_required"), second.text
    assert [event.get("partChecked") for event in stored(other)["overrideHistory"]] == [True]
    assert stored(other)["lineSecondCheck"]["state"] == "pending" and stored(other)["verdict"] == "재검"
    rejected = api.put(path, json=dict(revision=1, verdict="NG"))
    assert rejected.status_code == 200 and rejected.json()["verdict"] != "합격", rejected.text
