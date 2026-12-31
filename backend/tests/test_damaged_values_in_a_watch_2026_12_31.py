"""R806: one damaged stored value ends no page, no look and no round. It proves no pass, and its neighbours go on."""
from contextlib import closing, nullcontext
import json
import shutil
import sqlite3
import time
from types import SimpleNamespace

import pytest

from backend.api.v2 import inspection, live_copies, pass_stops, photo_tiles, stored_values as sv, watch, watch_journal, watch_progress
from backend.tests.test_crosscheck_paths import watching  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import allow_exception, decide, stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_crosscheck_watchintake_second_2026_12_31 import camera, digest, picture  # noqa: F401  (fixture)
from backend.tests.test_reason_of_the_photo import _run_file, inspected, server  # noqa: F401  (fixtures)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)
from backend.tests.test_watch_intake_2026_12_30 import idle, live, ready, until  # noqa: F401  (fixture)

KINDS = dict(list=["NG"], number=7, null=None, word="no_such_word")
FIELDS = ("reason", "processingError", "verdict", "name", "photoDigest", "receivedAt")


def sound(field, kind):
    """What a release could have written beside a pass: the reading of the product takes it."""
    return kind == "null" and field not in ("verdict", "photoDigest") or kind == "word" and field == "name" or (
        field, kind) == ("receivedAt", "number")


CASES = [(field, kind) for field in FIELDS for kind in KINDS]


# ------------------------------------------------------------------ the result page

def test_the_result_page_tells_each_damaged_photo_between_its_neighbours(inspected):  # noqa: F811
    api, project, base, run, _ = inspected
    path = _run_file(project)
    with closing(sqlite3.connect(path)) as db, db:
        whole = dict(json.loads(db.execute("select result from photos where id=1").fetchone()[0]), prediction=None)
        stored = [dict(whole, verdict="REVIEW"), *(dict(whole, **{"verdict": "OK", field: KINDS[kind]}) for field, kind in CASES),
                  dict(whole, verdict="REVIEW")]
        for pid, result in enumerate(stored, 4):
            db.execute("insert into photos(id,name,result) values(?,?,?)", (pid, f"p{pid}.png", json.dumps(result)))
            shutil.copy(path.parent / "1", path.parent / str(pid))
        db.execute("drop index unreadable_result_ids")
    for _ in range(2):   # from the file, and from what the first page remembered
        for suffix in ("/photos", "/rows", "/results"):
            answer = api.get(run + suffix)
            if suffix == "/results" and answer.status_code == 404:
                continue
            items = {row["id"]: row for row in answer.raise_for_status().json()["items"]}
            assert len(items) == len(stored) + 3
            for pid, (field, kind) in enumerate(CASES, 5):
                assert sound(field, kind) or (items[pid]["verdict"], items[pid]["reasonMessage"]) == ("REVIEW", sv.MESSAGE), (field, kind)
            assert all(items[pid]["reasonMessage"] != sv.MESSAGE for pid in (1, 2, 3, 4, len(stored) + 3))
        for pid, case in enumerate(CASES, 5):
            assert api.get(f"{run}/photos/{pid}/view").status_code in (200, 409, 422), case
            assert api.get(f"{run}/photos/{pid}/image").status_code in (200, 409, 422), case
        assert api.get(f"{run}/photos/4/view").status_code == 200


@pytest.mark.parametrize("value", [["a"], {}, 7, 0, True, "", "x", "A" * 64])
def test_a_digest_that_is_none_names_no_file(camera, value):  # noqa: F811
    c = camera
    (c.root / "1").write_bytes(picture(1))
    c.db.execute("insert into photos values(1,'a.bmp',?)", (json.dumps(dict(verdict="OK", photoDigest=value)),))
    c.db.execute("insert into snapshots(pid,digest) values(1,?)", (digest(picture(1)),))
    c.db.commit()
    assert photo_tiles.recorded_digest(c.root, 1, c.db) == photo_tiles.NONE_MATCHES
    c.db.execute("update photos set result=json_remove(result,'$.photoDigest')")
    c.db.execute("update snapshots set digest='damaged'")
    c.db.commit()
    assert photo_tiles.recorded_digest(c.root, 1, c.db) == photo_tiles.NONE_MATCHES
    assert live_copies._digests(c.root, 1) == {digest(picture(1))}   # its copy is still found in a folder


# ------------------------------------------------------------------ the look and the round of a watch

BAD_COLUMNS = [(name, value) for name in ("due", "seen", "unread") for value in ('["NG"]', "no_such_word", None, -7, 1e300)] + [
    ("signature", value) for value in ("no_such_word", "7", '["NG"]', '["a","b","c","d","e"]', "{}", None)] + [
    ("attempts", value) for value in ("no_such_word", None, -1)] + [
    ("keeping", value) for value in ("no_such_word", "7", "[]", "[1,2,3]")] + [
    ("done", value) for value in ("no_such_word", 7, None)] + [("ticket", "text"), ("key", "text")]


@pytest.mark.parametrize("mode", ["settled", "rename"])
@pytest.mark.parametrize("finished", [False, True], ids=["waiting", "finished"])
@pytest.mark.parametrize("name, value", BAD_COLUMNS)
def test_a_damaged_row_of_the_intake_ends_no_look(camera, mode, finished, name, value):  # noqa: F811
    c = camera
    c.mode = mode

    def take():
        return watch.admit_portion(c.root, c.db, c.j, 10**6, None, lambda *a: None, 8, None)

    c.path.write_bytes(picture(1))
    c.scan()
    if finished:
        c.scan(6)
        assert take() == 1
    c.j.execute(f"update arrivals set {name}=?", (value,))
    c.j.commit()
    assert c.progress()["seen"] == 1   # a page reads it before the next start
    c.reopen()
    c.path.with_name("b.bmp").write_bytes(picture(2))
    for _ in range(3):
        c.scan(6)
        take()
    judged = [row[0] for row in c.db.execute("select digest from snapshots where digest is not null order by digest")]
    assert judged == sorted([digest(picture(1)), digest(picture(2))])
    told = c.progress()
    assert (told["unsecured"], told["unjudged"], told["lost"]) == (0, 2, 0), told


def test_damaged_times_are_left_out_of_the_age_and_not_of_the_counts(camera):  # noqa: F811
    c = camera
    for number in (1, 2):
        c.path.with_name(f"{number}.bmp").write_bytes(picture(number))
    c.scan()
    c.scan(6)
    assert c.take() == 2
    c.path.write_bytes(picture(3))
    c.scan()
    since = c.now
    for value in ('["NG"]', "no_such_word", None, 1e300):
        c.db.execute("update snapshots set receivedAt=?", (value,))
        c.db.commit()
        told = c.progress()
        assert (told["seen"], told["unjudged"], told["unsecured"]) == (3, 2, 1)
        assert told["oldestWaitingAt"] and watch.waiting_counts(c.db, watch_journal.snapshot(c.root))["oldest"] == since
    c.j.execute("update intake set given='no_such_word'")
    c.j.commit()
    assert c.progress()["seen"] is None
    c.reopen()
    assert c.progress()["seen"] == 3


@pytest.mark.parametrize("since, seconds", [("x", 400.), (100., "x"), (None, None), (1e300, 400.)])
def test_a_damaged_wait_is_no_news_and_gives_way_to_the_next_one(camera, since, seconds):  # noqa: F811
    c = camera
    watch_progress.finished(c.db, 100., 200.)
    c.db.execute("update watch_waits set since=?,seconds=?", (since, seconds))
    c.db.commit()
    c.progress()
    watch_progress.finished(c.db, "x", 900.)
    watch_progress.finished(c.db, 100., 900.)
    assert watch_progress.longest(c.db, c.root) == (100., 800.)


def test_a_watch_goes_on_beside_damaged_records(live):  # noqa: F811
    live.start(publication="rename")
    ready(live)
    for number, _ in enumerate(CASES):
        live.publish(f"{number:02}.bmp", number)
    until(lambda: live.shown()[0]["processed"] == len(CASES))
    live.app.state.inspection_shutdown.set()
    until(lambda: live.root not in inspection._workers)
    with closing(sqlite3.connect(live.root / "run.sqlite", timeout=30)) as db, db:
        for number, (field, kind) in enumerate(CASES):
            row = db.execute("select id,result from photos where name=?", (f"{number:02}.bmp",)).fetchone()
            db.execute("update photos set result=? where id=?", (json.dumps(dict(json.loads(row[1]), **{field: KINDS[kind]})), row[0]))
    live.app.state.inspection_shutdown.clear()
    live.api.get(live.run).raise_for_status()
    again = live.publish("later.bmp", 500)
    until(lambda: again in live.judged)
    idle(live)
    assert live.shown()[0]["processed"] == len(CASES) + 1 and live.shown()[0]["state"] == "running"
    assert live.api.get(live.run + "/photos").status_code == 200


# ------------------------------------------------------------------ the copy round

@pytest.mark.usefixtures("line_passes", "opened_release")
def test_the_copy_round_takes_no_damaged_record_for_a_pass_and_copies_its_neighbours(watching, monkeypatch):  # noqa: F811
    api, base, project, start, drop, copies = watching
    assert allow_exception(api, base).status_code == 200
    copy, left = inspection.copy_watch_results, {f"{field}-{kind}.png": (field, KINDS[kind]) for field, kind in CASES}

    names = ["first.png", *left, "last.png"]

    def damaged_first(root, db, *args, **kwargs):
        # All at once, before the first copy: each change that the product did not make asks for one comparison of the records.
        judged = db.execute("select id,name,result from photos where result is not null").fetchall()
        if left and len(judged) < len(names):
            return None
        for row in judged:
            if row["name"] in left:
                field, value = left.pop(row["name"])
                db.execute("update photos set result=? where id=?", (json.dumps(dict(json.loads(row["result"]), **{field: value})), row["id"]))
        db.commit()
        return copy(root, db, *args, **kwargs)

    monkeypatch.setattr(inspection, "copy_watch_results", damaged_first)
    run = start()
    for number, name in enumerate(names):
        drop(name, 200, str(number))   # one shade, so one verdict, and other bytes
    until(lambda: api.get(run).raise_for_status().json()["processed"] == len(names))
    until(lambda: not left and {"first.png", "last.png"} <= set(copies().get("합격", ())))
    passed = set(copies()["합격"])
    for field, kind in CASES:
        name = f"{field}-{kind}.png"
        assert sound(field, kind) or name not in passed, name
        if field == "photoDigest" and kind != "null":
            assert not any(name in files for files in copies().values())   # nobody knows which bytes were judged
    assert api.get(run).raise_for_status().json()["state"] == "running"
    # The person at the folder is told: which photos are in none of them, and where each one is found (Z62).
    without = {f"photoDigest-{kind}.png" for kind in KINDS if kind != "null"}
    def told():
        own = api.get(run).raise_for_status().json()["watchProgress"].get("uncopied")   # absent while there is none
        return own if own and own["count"] == len(without) else None
    missing = until(told)
    assert {row["name"] for row in missing["recent"]} == without
    ids = {row["name"]: row["id"] for row in api.get(run + "/photos").raise_for_status().json()["items"]}
    assert all(ids[row["name"]] == row["id"] for row in missing["recent"])
    watch_row, = api.get(base + "/operations-status").raise_for_status().json()["watches"]
    assert watch_row["watchProgress"]["uncopied"] == missing
    api.post(run + "/cancel").raise_for_status()   # a copy into one folder is made of an inspection that ended
    until(lambda: api.get(run).raise_for_status().json()["state"] in ("aborted", "completed"))
    # R830. The comparison has made each of them a re-check. It keeps the copy back while a person can decide it.
    limit = time.monotonic() + 30
    held = {f"{field}-{kind}.png" for field, kind in CASES if not sound(field, kind)}
    waits = lambda: {row["name"] for row in api.get(run + "/photos").raise_for_status().json()["items"] if row["needsReview"]}  # noqa: E731
    until(lambda: api.get(run).raise_for_status().json()["needsReviewCount"] == len(held) or time.monotonic() > limit)
    status = api.get(run).raise_for_status().json()
    assert waits() == held and status["needsReviewCount"] == len(held)
    assert (status["undecidableReviewCount"], status["state"]) == (len(without), "aborted")
    listed = {row["name"]: row for row in api.get(run + "/photos", params=dict(verdict="REVIEW")).raise_for_status().json()["items"]}
    assert held == {name for name, row in listed.items() if row["needsReview"]}   # each one is on the page
    can_be_seen = {name for name in held if api.get(f"{run}/photos/{listed[name]['id']}/view").status_code == 200}
    assert can_be_seen == held - without   # the first sort of the table, and the second
    refused = api.post(run + "/copy", json={"folder": "sorted"})
    assert (refused.status_code, refused.json()["code"]) == (409, "needs_review")
    waits = sorted(can_be_seen)
    for name in waits:
        # A pass cannot rest on such a record: the part is inspected again. A person's reject is a verdict.
        row = listed[name]
        good = decide(api, run, status, row["id"], "OK", row["decisionRevision"], visibleMs=900)
        assert (good.status_code, good.json()["code"]) == (409, sv.UNREADABLE), name
        if name == waits[-1]:   # one left is enough
            assert api.post(run + "/copy", json={"folder": "sorted"}).status_code == 409
        decide(api, run, status, row["id"], "NG", row["decisionRevision"]).raise_for_status()
    status = until(lambda: (now := api.get(run).raise_for_status().json())["needsReviewCount"] == len(without) and now)
    assert status["undecidableReviewCount"] == len(without)
    answer = api.post(run + "/copy", json={"folder": "sorted"}).raise_for_status().json()
    told = {row["name"]: row["message"] for row in answer["notCopied"]}
    assert told == {name: sv.MESSAGE for name in without}
    assert "읽을 수 없음 3장" in answer["snapshot"] and "바뀜" not in answer["snapshot"]
    assert answer["copied"]["불합격"] == len(waits)
    rejected = {path.name.split("-", 1)[1] for path in (copies.folder / answer["snapshot"] / "불합격").iterdir()}
    assert rejected == set(waits)


@pytest.mark.parametrize("value", [["rename"], 7, None, "no_such_word", "settled", {}, True])
def test_a_way_of_intake_that_cannot_be_read_gives_no_sign_that_a_file_was_complete(value, tmp_path):
    recipe = dict(watch=dict(publication=value))
    assert watch.without_signal(recipe)
    assert not watch.without_signal(dict(watch=dict(publication="rename"))) and not watch.without_signal({})
    assert watch.without_signal(sv.recipe(dict(recipe, watch=value))) is True   # only a watch writes the name (Z66)
    # What the record of a pass says is taken when it is an answer. Any other value, or none, asks the watch of its inspection.
    asked = SimpleNamespace(project=dict(project_dir=str(tmp_path)), once=lambda key, ask: ask(), originals=nullcontext,
                            _original=lambda run, pid: (None, recipe, None))
    for judged in (None, {}, dict(withoutSignal=value)):
        assert pass_stops._signal(asked, SimpleNamespace(judged=judged, photo=("run", 1), intake=None, watched=False)) == watch.NO_SIGNAL
    assert pass_stops._signal(None, SimpleNamespace(judged=dict(withoutSignal=False))) is None
