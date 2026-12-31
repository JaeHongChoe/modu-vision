"""The folder of a copied photo follows the current verdict of its record, in both directions (``live_copies``).

Real folders and real files: a watch that copies while it runs, and the per-verdict copy of a finished inspection. After
every step of every sequence the invariant is compared with what is on disk (``Floor.check``):

- the pass folder contains only files whose record is a pass now;
- a file whose record is a reject is in no other folder than the reject folder;
- every copied photo is in exactly one folder.

What the record says is read from the photo list and the decision list, the way a person sees it, not from the function
under test. ``Floor.check`` waits for moves that are under way and never asks for a retry: no test here passes because a
later start or the minute loop repaired something, unless it says so."""
import hashlib
import json
import sqlite3
import threading
import time
from contextlib import closing
from types import SimpleNamespace

import pytest

from backend.api.v2 import carried, decision_records, inspection, line_inference, live_copies, pass_stops, store
from backend.tests.test_carried_decisions import ledger, photo, run_id
from backend.tests.test_crosscheck_paths import publish, shade, until
from backend.tests.photo_shown import look
from backend.tests.test_crosscheck_verdict import (  # noqa: F401  (stored_evaluation_pass: autouse fixture)
    decide, goodbad, held_pass, model_pass, stand_in, stored_evaluation_pass, terminal,
)
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import percent
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart
from backend.tests.test_operating_model import stand_in_weights
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)
from backend.tests.test_verdict_enumeration import _copy, _people, _put_back

PASS, REJECT, REVIEW = "합격", "불합격", "재검"
WORDS = {"OK": PASS, "NG": REJECT, "REVIEW": REVIEW}
KINDS = ("watch", "sorted")


class Floor:
    """One project with an input and an output folder, an administrator (``api``) and an inspector (``other``)."""

    def __init__(self, api, other, base, project, inbox, out):
        self.api, self.other, self.base, self.project, self.inbox, self.out = api, other, base, project, inbox, out

    def copied(self, kind, name="a.png", value=200):
        """A photo the model could not pass by itself, copied while it waits for a person."""
        if kind == "watch":
            started = self.api.post(self.base + "/models/model/inspections/watch",
                                    json={"folder": "cam", "quietSeconds": .1, "publication": "rename", "copyTo": "sorted"})
            assert started.status_code == 202, started.text
            run = self.base + "/inspections/" + started.json()["id"]
            publish(self.inbox / name, shade(value))
            until(lambda: self.files(run))
            self.api.post(run + "/cancel")
            until(lambda: self.api.get(run).json()["state"] not in ("running", "accepted", "paused"), 30)
            until(lambda: not inspection._workers, 30)   # the input folder is free again
            (self.inbox / name).unlink()
            summary = self.api.get(run).json()
        else:
            run, summary = self.inspected(name, value)
            self.api.post(run + "/copy", json={"folder": "sorted"}).raise_for_status()
        return SimpleNamespace(run=run, id=run_id(run), summary=summary, pid=photo(self.api, run)["id"])

    def inspected(self, name="b.png", value=200):
        sent = self.api.post(self.base + "/models/model/inspections/upload",
                             files=[("files", (name, shade(value), "image/png"))]).raise_for_status()
        run = self.base + "/inspections/" + sent.json()["id"]
        return run, terminal(self.api, run)

    def files(self, run):
        """Every visible copy of an inspection's photos: ``[(photo, folder)]``."""
        run = run_id(run)
        with decision_records.connection(store.v2_dir(self.project)) as db:
            of = dict(db.execute("select distinct snapshot,run from mes.copy_files where snapshot!=''"))
        found = []
        for file in self.out.rglob("*"):
            if not file.is_file() or any(part.startswith(".") for part in file.relative_to(self.out).parts):
                continue
            if file.parent.parent == self.out:
                mine = file.name.startswith(run + "-")
                pid = file.name.split("-")[1] if mine else None
            else:
                mine, pid = of.get(file.parent.parent.name) == run, file.name.split("-")[0]
            if mine:
                found.append((int(pid), file.parent.name))
        return sorted(found)

    def on_its_way(self, part):
        """The copy is on its way into the pass folder, whose volume does not answer (R134, rule e): it left its public name
        to be compared, so it is in none of the three verdict folders. Exactly one file has a private name at the top of
        the output folder, and it has the bytes of the original."""
        held, = self.out.glob(".modu-expired-*")
        original = inspection.home(self.project) / run_id(part.run) / str(part.pid)
        return self.files(part.run) == [] and held.read_bytes() == original.read_bytes()

    def said(self, part):
        """The folder the lists of the product stand for now."""
        row = photo(self.api, part.run, part.pid)
        shown = WORDS[row["decision"] or row["verdict"]]
        record = ledger(self.api, self.base)[f"{part.id}-{part.pid}"]
        assert (record["verdict"] == PASS) == (shown == PASS), (record["verdict"], shown)
        return record["verdict"]

    def check(self, part, expected=None, copies=1):
        live_copies.settle(self.project, wait=None, join=True)
        said, where = self.said(part), self.files(part.run)
        assert where == [(part.pid, said)] * copies, (said, where)
        assert expected is None or said == expected, (said, expected)
        assert self.issues() is None

    def issues(self):
        found = self.api.get(self.base + "/operations-status").raise_for_status().json()["passCopyIssues"]
        return found and (found["missing"], found["waiting"],
                          [(item["state"], item.get("place"), item.get("target")) for item in found["items"]])

    def say(self, part, word, who=None, **more):
        """A person's verdict, or with ``None`` the undo of their own."""
        who = who or self.api
        row = photo(who, part.run, part.pid)   # with the number that this person is shown
        revision = row["decisionRevision"]
        if word is None:
            answer = who.delete(f"{part.run}/photos/{part.pid}/decision",
                                params=dict(revision=revision, policyRevision=part.summary["policyRevision"]))
        else:
            answer = decide(who, part.run, part.summary, part.pid, word, revision, **{"override": revision > 0, "visibleMs": 700, **more})
        assert answer.status_code == 200, answer.text

    def second(self, part, verdict):
        """The other person's answer. The photo is an ordinary re-check in their list (ADDITIONS, turn 12): they take it
        and decide it in the one-by-one review."""
        item, = [row["id"] for row in self.other.get(self.base + "/review").raise_for_status().json()["items"]
                 if row["kind"] == "inspection" and (row["run"], row["photoId"]) == (part.id, str(part.pid))]
        self.other.post(self.base + "/review/actions", json=dict(item=item, action="claim")).raise_for_status()
        self.say(part, verdict, self.other, override=False)

    def settle(self, part, word):
        revision = photo(self.api, part.run, part.pid)["decisionRevision"]
        if word == "OK":
            look(self.api, part.run, part.pid)   # who settles as good has opened the photo
        self.api.post(f"{part.run}/photos/{part.pid}/settlement", json=dict(
            decision=word, reason="부품 확인", revision=revision, policyRevision=part.summary["policyRevision"])).raise_for_status()

    def preview(self, value=100):
        return self.api.get(self.base + f"/review/settings/raise?percent={value}").raise_for_status().json()["passFolder"]


@pytest.fixture
def floor(team, tmp_path_factory, monkeypatch):  # noqa: F811
    app, api = team
    place = tmp_path_factory.mktemp("folders")   # the product refuses a folder inside its own data folder
    inbox, out = place / "in", place / "out"
    inbox.mkdir()
    out.mkdir()
    config = place / "folders.json"
    config.write_text(json.dumps({"input": {"cam": str(inbox)}, "output": {"sorted": str(out)}}), encoding="utf-8")
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(config))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", f"{inbox}:{out}")
    stand_in(monkeypatch, held_pass)
    monkeypatch.setattr(inspection, "load_watch_model", lambda request, project, recipe: object())
    with api:
        api.headers.update(login(api, "admin"))
        _, base, project = goodbad(app.state.core, api, "사본 폴더")
        other = _people(app, api, base, monkeypatch)["member"]
        # The server's own loop makes no round of its own between two steps of a test (``a_round_of_the_loop``).
        live_copies._retry_at[str(store.v2_dir(project))] = time.monotonic() + 3600
        yield Floor(api, other, base, project, inbox, out)
        for run in api.get(base + "/inspections").json()["items"]:
            if run["state"] in ("running", "paused", "accepted"):
                api.post(f"{base}/inspections/{run['id']}/cancel")
        until(lambda: not inspection._workers, 30)
        other.close()


# ---------------------------------------------------------------- one person

@pytest.mark.parametrize("kind", KINDS)
def test_the_file_goes_where_a_person_sends_the_photo_and_back(floor, kind):
    part = floor.copied(kind)
    floor.check(part, REVIEW)
    for word, expected in (("OK", PASS), (None, REVIEW), ("OK", PASS), ("NG", REJECT), (None, REVIEW), ("NG", REJECT),
                           ("OK", PASS), ("NG", REJECT), ("OK", PASS), (None, REVIEW)):
        floor.say(part, word)
        floor.check(part, expected)


@pytest.mark.parametrize("word,expected", [("OK", PASS), ("NG", REJECT)])
def test_the_file_moves_in_the_request_that_changes_the_verdict(floor, word, expected):
    """Nothing else runs: no start, no minute loop, no second request."""
    part = floor.copied("watch")
    floor.say(part, word)
    until(lambda: floor.files(part.run) == [(part.pid, expected)], 5)


def test_both_kinds_of_copy_of_one_photo_follow_together(floor):
    part = floor.copied("watch")
    floor.api.post(part.run + "/copy", json={"folder": "sorted"}).raise_for_status()
    floor.check(part, REVIEW, copies=2)
    for word, expected in (("OK", PASS), ("NG", REJECT), (None, REVIEW)):
        floor.say(part, word)
        floor.check(part, expected, copies=2)


def test_the_other_photos_of_the_inspection_stay_where_they_are(floor):
    sent = floor.api.post(floor.base + "/models/model/inspections/upload", files=[
        ("files", (f"{value}.png", shade(value), "image/png")) for value in (100, 150, 200)]).raise_for_status()
    run = floor.base + "/inspections/" + sent.json()["id"]
    summary = terminal(floor.api, run)
    floor.api.post(run + "/copy", json={"folder": "sorted"}).raise_for_status()
    part = SimpleNamespace(run=run, id=run_id(run), summary=summary, pid=2)
    floor.say(part, "OK")
    live_copies.settle(floor.project, wait=None, join=True)
    assert floor.files(run) == [(1, REVIEW), (2, PASS), (3, REVIEW)]
    floor.say(SimpleNamespace(**{**vars(part), "pid": 3}), "NG")
    live_copies.settle(floor.project, wait=None, join=True)
    assert floor.files(run) == [(1, REVIEW), (2, PASS), (3, REJECT)]


# ---------------------------------------------------------------- two people, and the setting

@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("end", ["agrees", "disagrees, settled as a reject", "disagrees, settled as good"])
def test_with_the_second_check_on_a_pass_is_in_the_pass_folder_after_its_second_person(floor, kind, end):
    percent(floor.api, floor.base, 100)
    part = floor.copied(kind)
    floor.say(part, "OK")
    floor.check(part, REVIEW)
    floor.second(part, "OK" if end == "agrees" else "NG")
    floor.check(part, PASS if end == "agrees" else REVIEW)
    if end != "agrees":
        floor.settle(part, "NG" if "reject" in end else "OK")
        floor.check(part, REJECT if "reject" in end else None)
    floor.say(part, "NG")
    floor.check(part)
    floor.say(part, None)
    floor.check(part)


def test_a_reject_needs_no_second_person(floor):
    percent(floor.api, floor.base, 100)
    part = floor.copied("watch")
    floor.say(part, "NG")
    floor.check(part, REJECT)


@pytest.mark.parametrize("kind", KINDS)
def test_the_setting_moves_the_passes_of_one_person_both_ways(floor, kind):
    part, confirmed = floor.copied(kind), floor.copied(kind, "c.png", 90)
    rejected = floor.copied(kind, "n.png", 60)
    floor.say(part, "OK")
    floor.say(rejected, "NG")
    percent(floor.api, floor.base, 100)
    floor.say(confirmed, "OK")
    floor.second(confirmed, "OK")
    for value, expected in ((100, REVIEW), (0, PASS), (100, REVIEW), (0, PASS)):
        percent(floor.api, floor.base, value)
        floor.check(part, expected)
        floor.check(confirmed, PASS)
        floor.check(rejected, REJECT)


@pytest.mark.parametrize("kind", KINDS)
def test_the_previewed_number_is_the_number_of_files_that_leave_the_pass_folder_and_come_back(floor, kind):
    first, second = floor.copied(kind), floor.copied(kind, "c.png", 90)

    def in_pass():
        live_copies.settle(floor.project, wait=None, join=True)
        return sum(folder == PASS for part in (first, second) for _, folder in floor.files(part.run))

    def raised(expected):
        """Preview, raise, count what left; then off again, which brings them back."""
        told, before = floor.preview(), in_pass()
        percent(floor.api, floor.base, 100)
        assert told == before - (left := in_pass()) == expected
        told = floor.preview(0)
        percent(floor.api, floor.base, 0)
        assert in_pass() == before and told == before - left

    raised(0)                      # both files wait in the review folder
    floor.say(first, "OK")         # a confirmed pass moved a file into the pass folder
    raised(1)
    raised(1)                      # the normal order: off moved it back
    floor.say(second, "OK")
    raised(2)
    floor.say(first, "NG")         # one moved out again
    raised(1)
    floor.say(second, None)
    raised(0)


def test_the_dialog_does_not_know_the_number_while_the_folder_is_away(floor):
    part = floor.copied("watch")
    floor.say(part, "OK")
    floor.check(part, PASS)
    away = floor.out.with_name("away")
    floor.out.rename(away)
    assert floor.preview() is None
    away.rename(floor.out)
    assert floor.preview() == 1
    percent(floor.api, floor.base, 100)
    floor.check(part, REVIEW)
    floor.out.rename(away)
    assert floor.preview(0) is None
    away.rename(floor.out)
    assert floor.preview(0) == 1


# ---------------------------------------------------------------- the same photo in another inspection

@pytest.mark.parametrize("kind", KINDS)
def test_a_reject_of_the_same_photo_elsewhere_takes_the_file_out(floor, kind):
    part = floor.copied(kind)
    floor.say(part, "OK")
    floor.check(part, PASS)
    run, summary = floor.inspected("again.png")
    again = SimpleNamespace(run=run, id=run_id(run), summary=summary, pid=1)
    floor.say(again, "NG", floor.other)
    assert carried.idle(30)
    floor.check(part, REVIEW)
    floor.say(again, None, floor.other)
    assert carried.idle(30)
    floor.check(part)
    floor.say(part, "OK")
    floor.check(part)


def test_the_file_of_a_deleted_inspection_still_leaves_the_pass_folder(floor):
    part = floor.copied("sorted")
    floor.say(part, "OK")
    floor.check(part, PASS)
    floor.api.post(part.run + "/archive", json={}).raise_for_status()
    floor.api.delete(part.run).raise_for_status()
    percent(floor.api, floor.base, 100)
    live_copies.settle(floor.project, wait=None, join=True)
    assert floor.files(part.run) == [(1, REVIEW)]
    percent(floor.api, floor.base, 0)
    live_copies.settle(floor.project, wait=None, join=True)
    assert floor.files(part.run) == [(1, WORDS["OK"] if ledger(floor.api, floor.base)[f"{part.id}-1"]["verdict"] == PASS else REVIEW)]


# ---------------------------------------------------------------- a stop between every two steps

class Stopped(Exception):
    """The server ends here: nothing after this line of the move runs, and nothing tries it again before the next start."""


STEPS = {   # the function of the move at which the server ends, and whether its work was still done
    "the verdict is saved, the move did not begin": ("_settle_file", False),
    "before the file is looked for": ("_move", False),
    "before the rename": ("_into", False),
    "the file is renamed, nothing is recorded": ("_into", True),
    "before the result is recorded": ("_record", False),
}
CHANGES = {"into the pass folder": ((), "OK", PASS), "pass to reject": (("OK",), "NG", REJECT),
           "pass taken back": (("OK",), None, REVIEW), "review to reject": ((), "NG", REJECT),
           "reject to pass": (("NG",), "OK", PASS), "reject taken back": (("NG",), None, REVIEW)}


def ends_at(patch, step):
    name, done = STEPS[step]
    real = getattr(live_copies, name)

    def stop(*args, **kwargs):
        if done:
            real(*args, **kwargs)
        raise Stopped()
    patch.setattr(live_copies, name, stop)


@pytest.mark.parametrize("step", STEPS)
@pytest.mark.parametrize("change", CHANGES)
def test_a_stop_at_any_step_of_a_move_ends_in_the_right_folder(floor, monkeypatch, step, change):
    before, word, expected = CHANGES[change]
    part = floor.copied("watch" if len(change) % 2 else "sorted")
    for earlier in before:
        floor.say(part, earlier)
    floor.check(part)
    with monkeypatch.context() as patch:
        ends_at(patch, step)
        floor.say(part, word)
        live_copies.settle(floor.project, wait=None, join=True)
    assert len(floor.files(part.run)) == 1
    _restart(floor.project)
    floor.check(part, expected)


@pytest.mark.parametrize("step", STEPS)
def test_a_verdict_changed_again_after_the_stop_wins(floor, monkeypatch, step):
    """The queue names a file, not a folder: what was under way when the server ended is not carried out blindly."""
    part = floor.copied("watch")
    with monkeypatch.context() as patch:
        ends_at(patch, step)
        floor.say(part, "OK")
        live_copies.settle(floor.project, wait=None, join=True)
        floor.say(part, "NG")
        live_copies.settle(floor.project, wait=None, join=True)
    _restart(floor.project)
    floor.check(part, REJECT)


@pytest.mark.parametrize("value", [100, 0])
def test_a_stop_after_the_setting_is_saved(floor, monkeypatch, value):
    from backend.api.v2 import second_check_raise

    part = floor.copied("sorted")
    percent(floor.api, floor.base, 100 - value)
    floor.say(part, "OK")
    floor.check(part, PASS if value else REVIEW)
    with monkeypatch.context() as patch:
        patch.setattr(second_check_raise, "follow", lambda *args, **kwargs: 0)
        percent(floor.api, floor.base, value)
    _restart(floor.project)
    floor.check(part, REVIEW if value else PASS)


def test_an_agreement_that_was_not_saved_leaves_the_file_in_the_review_folder(floor, monkeypatch):
    """The file is queued before the answer is committed; the server ends in between."""
    percent(floor.api, floor.base, 100)
    part = floor.copied("watch")
    floor.say(part, "OK")
    real = live_copies.take_back

    def stop(*args, **kwargs):
        real(*args, **kwargs)
        raise RuntimeError("stopped before the commit")
    with monkeypatch.context() as patch:
        patch.setattr(live_copies, "take_back", stop)
        with pytest.raises(Exception):
            floor.second(part, "OK")
    _restart(floor.project)
    floor.check(part, REVIEW)
    floor.say(part, "OK", floor.other, override=False)
    floor.check(part, PASS)


def a_stopped_copy(floor, monkeypatch, run, visible):
    """The server ends at the rename that makes a per-verdict copy visible, before it or after it."""
    rename = inspection.os.rename

    def stopped(*args, **kwargs):
        if visible:
            rename(*args, **kwargs)
        raise OSError("stopped")
    with monkeypatch.context() as patch:
        patch.setattr(inspection.os, "rename", stopped)
        patch.setattr(inspection, "_publication_stopped", lambda *args: None)
        patch.setattr(live_copies, "not_published", lambda *args, **kwargs: None)   # a stop leaves the staged folder as well
        try:
            floor.api.post(run + "/copy", json={"folder": "sorted"})
        except OSError:
            pass


@pytest.mark.parametrize("word,expected", [("NG", REJECT), ("OK", PASS), (None, REVIEW)])
@pytest.mark.parametrize("visible", [False, True], ids=["before the rename", "after the rename"])
def test_a_stop_during_the_publication_of_a_copy(floor, monkeypatch, visible, word, expected):
    """The per-verdict copy: what the server left is compared with the records of the next start."""
    run, summary = floor.inspected("a.png")
    part = SimpleNamespace(run=run, id=run_id(run), summary=summary, pid=1)
    floor.say(part, "OK")
    a_stopped_copy(floor, monkeypatch, run, visible)
    assert floor.files(run) == ([(1, PASS)] if visible else [])
    if word != "OK":
        floor.say(part, word)
    _restart(floor.project)
    if visible:
        floor.check(part, expected)
    else:
        assert floor.files(run) == [] and floor.issues() is None
        floor.api.post(run + "/copy", json={"folder": "sorted"}).raise_for_status()
        floor.check(part, expected)


# ---------------------------------------------------------------- nobody can change the verdict while a file goes in

def test_a_reject_waits_for_a_file_on_its_way_into_the_pass_folder(floor, monkeypatch):
    """Rule C5: the verdict is read and the file renamed in one step. A reject that arrives in between is saved after it
    and moves the file on."""
    part, real, rejected = floor.copied("watch"), live_copies._into, []
    other = threading.Thread(target=lambda: (floor.say(part, "NG", floor.other), rejected.append(True)))

    def slow(parent, name, places, target):
        if target == PASS:
            other.start()
            time.sleep(.6)
            assert not rejected, "the reject was saved while the file was on its way into the pass folder"
        return real(parent, name, places, target)
    monkeypatch.setattr(live_copies, "_into", slow)
    floor.say(part, "OK")
    other.join(30)
    assert rejected
    floor.check(part)
    assert floor.files(part.run) != [(part.pid, PASS)]


@pytest.mark.parametrize("word,expected", [("NG", REJECT), (None, REVIEW), ("OK", PASS)])
@pytest.mark.parametrize("slow", ["the folder", "the rename"])
def test_a_rename_into_the_pass_folder_that_takes_too_long_asks_again(floor, monkeypatch, slow, word, expected):
    """JR12. The locks are free again and a person changes the verdict. The file waits, and the status says so; when the
    folder answers it goes where the record belongs, without the minute loop."""
    part, answers, entered, replace_file = floor.copied("watch"), threading.Event(), threading.Event(), live_copies._rename
    monkeypatch.setattr(live_copies, "LOCKED_SECONDS", .3)
    monkeypatch.setattr(live_copies, "retry_waiting", lambda project: 0)
    opened = live_copies._output

    def waits():
        if threading.current_thread().name == "PassCopyMove" and not entered.is_set():
            entered.set()
            assert answers.wait(30)

    def output(project, folder):
        lock = store.project_lock(project)
        if lock.acquire(timeout=0):
            lock.release()
        else:
            waits()   # another thread holds the project: this is the rename under the locks
        return opened(project, folder)

    def renamed(*args):
        if threading.current_thread().name == "PassCopyMove":
            waits()
        return replace_file(*args)

    if slow == "the folder":
        monkeypatch.setattr(live_copies, "_output", output)
    else:
        monkeypatch.setattr(live_copies, "_rename", renamed)
    try:
        floor.say(part, "OK")
        assert entered.wait(10)
        until(lambda: floor.issues() is not None and live_copies._stuck, 10)
        if word != "OK":
            floor.say(part, word)
        live_copies.settle(floor.project, wait=5)
        assert floor.on_its_way(part)
        if expected != REVIEW:
            # On withdrawal the review receipt cannot rule out a file already in pass.
            place = None if expected == REJECT else REVIEW
            assert floor.issues() == (0, 1, [("waiting", place, expected)])
            if expected == REJECT:
                assert floor.api.get(part.run).raise_for_status().json()["passCopyWarning"] == live_copies.WITHDRAW_WARNING
    finally:
        answers.set()
    until(lambda: floor.files(part.run) == [(part.pid, expected)] and floor.issues() is None, 20)
    floor.check(part, expected)


# ---------------------------------------------------------------- a folder that cannot be written

def blocked(floor, kind, folder):
    """A file stands where the verdict folder belongs: nothing can be moved there."""
    where = floor.out if kind == "watch" else next(path for path in floor.out.iterdir() if path.is_dir())
    path = where / folder
    if path.is_dir():
        path.rmdir()
    path.write_bytes(b"")
    return path


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("before,word,folder,place", [
    ((), "OK", PASS, REVIEW), ((), "NG", REJECT, REVIEW), (("OK",), "NG", REJECT, REVIEW), (("OK",), None, REVIEW, PASS)])
def test_a_folder_that_cannot_be_written_is_told_until_the_file_is_there(floor, kind, before, word, folder, place):
    """The verdict stands at once. The status says where the file lies and where it belongs, and the minute loop
    (``live_copies.retry_waiting``) moves it when the folder can be written again."""
    part = floor.copied(kind)
    for earlier in before:
        floor.say(part, earlier)
    floor.check(part)
    path = blocked(floor, kind, folder)
    floor.say(part, word)
    live_copies.settle(floor.project, wait=None, join=True)
    assert floor.said(part) == folder
    assert floor.files(part.run) == [(part.pid, place)]
    assert floor.issues() == (0, 1, [("waiting", place, folder)])
    live_copies._retry_at.clear()
    finish_retry(floor.project)
    assert floor.issues() == (0, 1, [("waiting", place, folder)])   # tried again, not reported twice
    path.unlink()
    live_copies._retry_at.clear()
    finish_retry(floor.project)
    floor.check(part, folder)


@pytest.mark.parametrize("kind", KINDS)
def test_a_file_leaves_the_pass_folder_while_the_reject_folder_cannot_be_read(floor, kind):
    """The folder in the way is not the one the file goes to."""
    part = floor.copied(kind)
    floor.say(part, "OK")
    floor.check(part, PASS)
    blocked(floor, kind, REJECT)
    floor.say(part, None)
    live_copies.settle(floor.project, wait=None, join=True)
    assert floor.files(part.run) == [(part.pid, REVIEW)]
    assert floor.issues() is None


def test_an_output_folder_that_is_away_is_told_and_the_file_moves_when_it_is_back(floor):
    part = floor.copied("watch")
    floor.say(part, "OK")
    floor.check(part, PASS)
    away = floor.out.with_name("away")
    floor.out.rename(away)
    floor.say(part, "NG")
    live_copies.settle(floor.project, wait=None, join=True)
    assert floor.issues() == (0, 1, [("waiting", PASS, REJECT)])
    away.rename(floor.out)
    _restart(floor.project)
    floor.check(part, REJECT)


def test_a_waiting_move_keeps_who_asked_for_it_and_why_and_when(floor):
    """The comparison of the loop finds the same file again in every round. It is not the one who asked."""
    part = floor.copied("watch")
    floor.say(part, "OK")
    floor.check(part, PASS)
    with decision_records.connection(store.v2_dir(floor.project)) as db:
        db.execute("insert into mes.hook(id,url) values(1,'http://127.0.0.1:9/')")
    away = floor.out.with_name("away")
    floor.out.rename(away)
    floor.say(part, "NG")
    live_copies.settle(floor.project, wait=None, join=True)

    def waiting(columns="reason,actor,at,target"):
        with decision_records.connection(store.v2_dir(floor.project)) as db:
            return db.execute(f"select {columns} from mes.live_copy_returns where run=?", (part.id,)).fetchone()
    asked = waiting()
    assert asked[1] not in (None, "server") and asked[3] == REJECT
    for _ in range(3):
        a_round_of_the_loop(floor.project)
        live_copies.settle(floor.project, wait=None, join=True)
    assert waiting() == asked and floor.issues() == (0, 1, [("waiting", PASS, REJECT)])
    shown, = floor.api.get(floor.base + "/operations-status").json()["passCopyIssues"]["items"]
    for file in away.rglob("*.png"):
        file.unlink()   # the next process took it in the meantime
    away.rename(floor.out)
    a_round_of_the_loop(floor.project)
    live_copies.settle(floor.project, wait=None, join=True)
    assert floor.issues() == (1, 0, [("missing", None, None)]) and waiting("reason,actor,at") == asked[:3]
    with decision_records.connection(store.v2_dir(floor.project)) as db:
        told, = [json.loads(body) for body, in db.execute("select body from mes.outbox") if "pass_copy_missing" in body]
    assert told["reason"] == asked[0] and shown["at"] == asked[2]


# ---------------------------------------------------------------- a file that is no longer there

def test_a_pass_that_was_taken_from_the_pass_folder_and_rejected_later_is_reported(floor):
    part = floor.copied("watch")
    floor.say(part, "OK")
    floor.check(part, PASS)
    file, = [path for path in floor.out.rglob("*.png")]
    file.unlink()   # the next process took it, as it may
    percent(floor.api, floor.base, 0)
    assert floor.issues() is None
    floor.say(part, "NG")
    live_copies.settle(floor.project, wait=None, join=True)
    assert floor.issues() == (1, 0, [("missing", None, None)])


def another_operating_model(floor):
    stand_in_weights(floor.project, "second")
    with store.transaction(floor.project) as state:
        store.add_job(state, "second", "training", last_state="done")
    floor.api.put(floor.base + "/models/second/active", json=dict(reason="모델 교체")).raise_for_status()


def a_drift_hold(floor):
    from backend.tests.test_drift_hold_paths import hold

    hold(floor.project)


def rejects_the_photo(floor, part):
    floor.say(part, "NG")


def rejects_the_picture_elsewhere(floor, part):
    run, summary = floor.inspected("again.png")
    floor.say(SimpleNamespace(run=run, id=run_id(run), summary=summary, pid=1), "NG", floor.other, override=True)
    assert carried.idle(30)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("held_by", [another_operating_model, a_drift_hold])
@pytest.mark.parametrize("person", [rejects_the_photo, rejects_the_picture_elsewhere])
def test_a_pass_file_that_was_taken_before_a_hold_is_reported_at_a_later_reject(floor, monkeypatch, kind, held_by, person):
    """The hold is the project's: the file that was taken as a pass is no missing part because of it, and is not looked
    for in every round. A person's reject afterwards is about the part."""
    from backend.tests.test_crosscheck_paths import allow_exception

    stand_in(monkeypatch, model_pass)
    assert allow_exception(floor.api, floor.base).status_code == 200
    with decision_records.connection(store.v2_dir(floor.project)) as db:
        db.execute("insert into mes.mail_route values(1,'[\"qa@example.invalid\"]','admin','now')")
    part = floor.copied(kind)
    assert floor.files(part.run) == [(part.pid, PASS)]
    next(floor.out.rglob("*.png")).unlink()   # the next process took it, as it may
    held_by(floor)
    for _ in range(2):
        a_round_of_the_loop(floor.project)
        assert floor.said(part) == REVIEW and floor.issues() is None
    looked = []
    with monkeypatch.context() as patch:
        patch.setattr(live_copies, "_move", lambda *args: looked.append(args))
        a_round_of_the_loop(floor.project)
    assert not looked
    person(floor, part)
    live_copies.settle(floor.project, wait=None, join=True)
    assert floor.issues() == (1, 0, [("missing", None, None)])
    item, = floor.api.get(floor.base + "/operations-status").json()["passCopyIssues"]["items"]
    assert (item["run"], item["photoId"], item["name"], item["folder"]) == (part.id, part.pid, "a.png", "sorted")
    with decision_records.connection(store.v2_dir(floor.project)) as db:
        told, = [body for body in map(json.loads, (row[0] for row in db.execute("select body from mes.mail_outbox")))
                 if body["type"] == live_copies.ALERT]
    assert (told["runId"], told["name"], told["folder"]) == (part.id, "a.png", "sorted") and PASS in told["message"]


def test_a_file_that_was_removed_from_another_folder_is_no_missing_part(floor):
    part = floor.copied("watch")
    file, = [path for path in floor.out.rglob("*.png")]
    file.unlink()
    for word in ("OK", "NG", None):
        floor.say(part, word)
        live_copies.settle(floor.project, wait=None, join=True)
        assert floor.issues() is None and floor.files(part.run) == []


# ---------------------------------------------------------------- copies of an earlier version

@pytest.mark.parametrize("kind", KINDS)
def test_an_upgrade_moves_no_earlier_copy_until_its_verdict_changes(floor, kind):
    """The earlier version left a reject in the review folder and kept no list."""
    part = floor.copied(kind)
    with pytest.MonkeyPatch.context() as earlier:
        earlier.setattr(live_copies, "take_back", lambda *args, **kwargs: False)
        floor.say(part, "NG")
    with decision_records.connection(store.v2_dir(floor.project)) as db:
        db.execute("delete from mes.copy_files")
    _restart(floor.project, upgrade=True)
    live_copies.settle(floor.project, retry=True, wait=None)
    assert floor.files(part.run) == ([(part.pid, REVIEW)] if kind == "watch" else [])  # ``files`` reads the list for the rest
    assert len([path for path in floor.out.glob("**/재검/*.png")]) == 1
    if kind == "watch":
        floor.say(part, "OK")
        floor.check(part, PASS)


# ---------------------------------------------------------------- the model's own pass

@pytest.mark.usefixtures("opened_release")
def test_a_pass_of_the_model_follows_the_hold_and_its_release(floor, monkeypatch):
    """No person says anything: what stops the pass at every exit takes its file out in the minute loop."""
    from backend.tests.test_crosscheck_paths import allow_exception
    from backend.tests.test_drift_hold_paths import hold

    stand_in(monkeypatch, model_pass)
    assert allow_exception(floor.api, floor.base).status_code == 200
    part = floor.copied("watch")
    assert floor.files(part.run) == [(part.pid, PASS)]
    hold(floor.project)
    live_copies._retry_at.clear()
    live_copies._compare_at.clear()
    finish_retry(floor.project)
    assert floor.files(part.run) == [(part.pid, REVIEW)]
    assert floor.issues() is None
    floor.say(part, "OK")
    floor.check(part, PASS)


# ---------------------------------------------------------------- a person's pass that something outside its record ends

def finish_retry(project):
    # The service moves on to another project after ROUND_SECONDS. The assertions need this pass's result.
    live_copies.retry_waiting(project)
    live_copies.settle(project, wait=None, join=True)


def a_round_of_the_loop(project):
    """What the server does by itself about once a minute (``carried.follow_up``), with its own choice of files."""
    key = str(store.v2_dir(project))
    live_copies._retry_at.pop(key, None)
    live_copies._compare_at.pop(key, None)
    finish_retry(project)
    live_copies._retry_at[key] = time.monotonic() + 3600


def a_reject_nobody_can_link(floor, part):
    """The picture of another photo is lost while the server runs, and then a person rejects that photo."""
    run, summary = floor.inspected("other.png", 90)
    root = inspection.home(floor.project) / run_id(run)
    with inspection.connection(root) as db:
        db.execute("update evidence set details=json_remove(details,'$.pixels')")
        db.commit()
    (root / "1").rename(root / "1.saved")
    with decision_records.connection(store.v2_dir(floor.project)) as db:
        db.execute("update mes.decisions set body=json_remove(body,'$.pixels') where id=?", (f"{run_id(run)}-1",))
    decide(floor.other, run, summary, 1, "NG", 0, visibleMs=700).raise_for_status()
    assert carried.unlinked_rejects(floor.project)


def the_inspection_file_is_lost(floor, part):
    path = inspection.home(floor.project) / part.id / "run.sqlite"
    path.rename(path.with_name("saved.sqlite"))


def a_line_reject_after_the_inspection_was_deleted(floor, part):
    floor.api.post(part.run + "/archive", json={}).raise_for_status()
    floor.api.delete(part.run).raise_for_status()
    data = shade(200)
    line_inference.record_line(floor.project, dict(
        decisionId="line-1", source="api", project=floor.project["id"], time="2026-12-23T00:00:00+00:00", modelId="model",
        modelVersion=None, policyVersion=None, name="line.png", photoHash=hashlib.sha256(data).hexdigest(),
        overrideHistory=[], policy={}, regions=[], reasons=["low_confidence"], verdict=REVIEW, fieldScoreValid=True,
        modelVerdict="REVIEW"), data=data, region_revision=None, wait_limit=None, deadline=None, answering=False)
    floor.other.put(floor.base + "/line-decisions/line-1/confirmation", json=dict(revision=0, verdict="NG")).raise_for_status()


OUTSIDE = {"unlinked_reject": a_reject_nobody_can_link, "inspection_unavailable": the_inspection_file_is_lost,
           "conflicting_decisions": a_line_reject_after_the_inspection_was_deleted}


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("reason", OUTSIDE)
def test_the_loop_takes_a_persons_pass_out_when_something_else_ends_it(floor, kind, reason):
    """No action of a person on this photo announces it, and the server is not started again."""
    part = floor.copied(kind)
    floor.say(part, "OK")
    floor.check(part, PASS)
    a_round_of_the_loop(floor.project)
    assert floor.files(part.run) == [(part.pid, PASS)]
    OUTSIDE[reason](floor, part)
    assert carried.idle(30)
    a_round_of_the_loop(floor.project)
    assert floor.files(part.run) == [(part.pid, REVIEW)]
    with decision_records.connection(store.v2_dir(floor.project)) as db:
        record = json.loads(db.execute("select body from mes.decisions where id=?", (f"{part.id}-{part.pid}",)).fetchone()[0])
        assert record["verdict"] == PASS   # the record itself was not changed: only the question outside it
        now = live_copies.verdict_now(floor.project, db, store.metadata(floor.project)[0], part.id, part.pid)
        assert (now.label, now.why) == (REVIEW, reason)
    assert floor.issues() is None


@pytest.mark.parametrize("visible", [False, True], ids=["before the rename", "after the rename"])
def test_an_inspection_that_cannot_be_read_stops_no_other(floor, monkeypatch, visible):
    """A stop during its copy, and then its file is damaged. The files of the others move in the loop's round. The file of
    this one that is already in the pass folder leaves it, since nothing can say that the pass stands; what was never
    visible is told as waiting."""
    held, failed = floor.copied("sorted", "held.png", 120), floor.copied("sorted", "failed.png", 150)
    floor.say(held, "OK")
    floor.check(held, PASS)
    where, = [file.parent.parent for file in floor.out.rglob("*failed.png")]
    (where / REJECT).write_bytes(b"")   # nothing can be moved there
    floor.say(failed, "NG")
    live_copies.settle(floor.project, wait=None, join=True)
    assert floor.files(failed.run) == [(failed.pid, REVIEW)]
    run, summary = floor.inspected("damaged.png")
    floor.say(SimpleNamespace(run=run, id=run_id(run), summary=summary, pid=1), "OK")
    a_stopped_copy(floor, monkeypatch, run, visible)
    a_reject_nobody_can_link(floor, held)
    root = inspection.home(floor.project) / run_id(run)
    kept = {path: path.read_bytes() for path in root.glob("run.sqlite*")}
    for path in kept:
        path.write_bytes(b"damaged" * 1000)
    with decision_records.connection(store.v2_dir(floor.project)) as db:
        db.execute("update mes.copy_files set at='2026-12-23T00:00:00+00:00' where published=0")
    (where / REJECT).unlink()
    for _ in range(2):
        a_round_of_the_loop(floor.project)
        assert floor.files(failed.run) == [(failed.pid, REJECT)] and floor.files(held.run) == [(held.pid, REVIEW)]
        assert floor.files(run) == ([(1, REVIEW)] if visible else [])
        assert floor.issues() == (None if visible else (0, 1, [("waiting", PASS, REVIEW)]))
    for path, body in kept.items():
        path.write_bytes(body)   # what follows the test reads every inspection


def breaks(*args, **kwargs):
    raise sqlite3.OperationalError("database is locked")


@pytest.mark.parametrize("start", [(), (pass_stops, "settings_read", lambda project: False), (live_copies, "_compare", breaks)],
                         ids=["at the start", "the settings cannot be read at the start", "the comparison of the start breaks"])
def test_the_copies_of_an_earlier_version_are_compared_like_the_others_after_the_first_start(floor, monkeypatch, start):
    """It did not mark the file of a person's pass as one to compare again."""
    part = floor.copied("sorted")
    floor.say(part, "OK")
    floor.check(part, PASS)
    ledger_of = store.v2_dir(floor.project)
    with decision_records.connection(ledger_of) as db:
        db.execute("update mes.copy_files set depends=0")
    with monkeypatch.context() as patch:
        if start:
            patch.setattr(*start)
        _restart(floor.project)
        live_copies.settle(floor.project, wait=None, join=True)
        # The file of a start that cannot read the settings is no pass that stands (``settings_lost``).
        assert floor.files(part.run) == [(part.pid, REVIEW if start[1:2] == ("settings_read",) else PASS)]
    if start:
        a_round_of_the_loop(floor.project)
    with decision_records.connection(ledger_of) as db:
        assert db.execute("select label,depends from mes.copy_files").fetchall() == [(PASS, 1)]
    the_inspection_file_is_lost(floor, part)
    a_round_of_the_loop(floor.project)
    assert floor.files(part.run) == [(part.pid, REVIEW)]


# ---------------------------------------------------------------- the settings of the project cannot be read

def unreadable(patch):
    patch.setattr(pass_stops, "settings_read", lambda project: False)


def test_nothing_the_model_passed_goes_into_the_pass_folder_while_the_settings_cannot_be_read(floor, monkeypatch):
    """By a watch and by a copy made for a download. When they are read again the files follow their records."""
    from backend.tests.test_crosscheck_paths import allow_exception

    stand_in(monkeypatch, model_pass)
    assert allow_exception(floor.api, floor.base).status_code == 200
    run, summary = floor.inspected()
    sorted_copy = SimpleNamespace(run=run, id=run_id(run), summary=summary, pid=1)
    with monkeypatch.context() as patch:
        unreadable(patch)
        watched = floor.copied("watch", value=120)
        floor.api.post(run + "/copy", json={"folder": "sorted"}).raise_for_status()
        for part in (watched, sorted_copy):
            assert floor.files(part.run) == [(part.pid, REVIEW)]
    a_round_of_the_loop(floor.project)
    for part in (watched, sorted_copy):
        floor.check(part)


@pytest.mark.parametrize("kind", KINDS)
def test_a_persons_pass_waits_and_their_reject_is_moved_while_the_settings_cannot_be_read(floor, monkeypatch, kind):
    part, other = floor.copied(kind), floor.copied(kind, "other.png", 120)
    floor.say(other, "OK")
    floor.check(other, PASS)
    with monkeypatch.context() as patch:
        unreadable(patch)
        floor.say(part, "OK")
        floor.say(other, "NG")
        live_copies.settle(floor.project, wait=None, join=True)
        assert floor.files(part.run) == [(part.pid, REVIEW)]
        assert floor.files(other.run) == [(other.pid, REJECT)]
    a_round_of_the_loop(floor.project)
    floor.check(part, PASS)
    floor.check(other, REJECT)


def told_unread(floor):
    found = floor.api.get(floor.base + "/operations-status").raise_for_status().json()["passCopyIssues"]
    return found and (found["settingsUnreadSince"], found["missing"], found["waiting"], found["items"])


@pytest.mark.parametrize("kind", KINDS)
def test_the_pass_files_are_in_the_review_folder_from_the_second_round_without_settings(floor, monkeypatch, kind):
    """One failed reading moves nothing. A file that was taken before is not reported for it, and a pass that something
    else holds meanwhile does not come back when the settings do."""
    parts = part, held, taken = [floor.copied(kind, f"{name}.png", value) for name, value in (("a", 90), ("b", 120), ("c", 150))]
    for one in parts:
        floor.say(one, "OK")
        floor.check(one, PASS)
    next(floor.out.rglob("*c.png")).unlink()
    with monkeypatch.context() as patch:
        unreadable(patch)
        a_round_of_the_loop(floor.project)
        assert told_unread(floor) is None
        assert [floor.files(one.run) for one in (part, held)] == [[(1, PASS)], [(1, PASS)]]
        a_round_of_the_loop(floor.project)
        since = told_unread(floor)
        assert since[0] and since[1:] == (0, 0, []), since
        the_inspection_file_is_lost(floor, held)
        for _ in range(2):
            a_round_of_the_loop(floor.project)
            assert told_unread(floor) == since
            assert [floor.files(one.run) for one in parts] == [[(1, REVIEW)], [(1, REVIEW)], []]
    a_round_of_the_loop(floor.project)
    assert told_unread(floor) is None
    assert [floor.files(one.run) for one in parts] == [[(1, PASS)], [(1, REVIEW)], []]


@pytest.mark.parametrize("kind", KINDS)
def test_a_start_without_settings_takes_the_passes_out_at_once_and_compares_when_they_are_read(floor, monkeypatch, kind):
    part, key = floor.copied(kind), str(store.v2_dir(floor.project))
    floor.say(part, "OK")
    floor.check(part, PASS)
    with monkeypatch.context() as patch:
        unreadable(patch)
        _restart(floor.project)
        live_copies.settle(floor.project, wait=None, join=True)
        assert floor.files(part.run) == [(1, REVIEW)] and told_unread(floor)[0]
        a_round_of_the_loop(floor.project)
        assert key in live_copies._starting   # the comparison of the start is still to be made
    a_round_of_the_loop(floor.project)
    assert key not in live_copies._starting and told_unread(floor) is None
    floor.check(part, PASS)


@pytest.mark.parametrize("kind", KINDS)
def test_a_start_with_damaged_settings_takes_the_passes_out_at_once(floor, kind):
    """The comparison of the start is made without them, and again when they can be read: it did not know then which
    inspections had been deleted."""
    from backend.tests.test_notice_follow_2026_12_23 import damaged_settings

    part, deleted = floor.copied(kind), floor.copied(kind, "c.png", 90)
    for one in (part, deleted):
        floor.say(one, "OK")
        floor.check(one, PASS)
    floor.api.post(deleted.run + "/archive", json={}).raise_for_status()
    floor.api.delete(deleted.run).raise_for_status()
    said = lambda: [ledger(floor.api, floor.base)[f"{one.id}-1"]["verdict"] for one in (part, deleted)]  # noqa: E731
    before = said()
    assert [floor.files(one.run) for one in (part, deleted)] == [[(1, word)] for word in before]
    with damaged_settings(floor.project):
        _restart(floor.project)
        live_copies.settle(floor.project, wait=None, join=True)
        assert carried.ready(floor.project) and folders(floor) == [REVIEW, REVIEW]
    carried.settings_back(floor.project)
    a_round_of_the_loop(floor.project)
    assert said() == before
    assert [floor.files(one.run) for one in (part, deleted)] == [[(1, word)] for word in before]


@pytest.mark.parametrize("value", [float("nan"), float("inf")], ids=str)
def test_settings_that_hold_a_number_sqlite_refuses_are_read(floor, value):
    """Python writes such a number and reads it again; the settings are not lost by it."""
    part = floor.copied("sorted")
    floor.say(part, "OK")
    with store.transaction(floor.project) as state:
        state["figureOfATraining"] = value
    assert pass_stops.settings_kept(floor.project)
    for _ in range(2):
        a_round_of_the_loop(floor.project)
    floor.check(part, PASS)


def test_the_status_can_be_read_when_the_settings_are_really_lost(floor):
    """The catalogue holds nothing, as after the first reading of a project whose file was lost."""
    part = floor.copied("sorted")
    floor.say(part, "OK")
    floor.check(part, PASS)
    catalogue = store.v2_dir(floor.project) / "catalog.sqlite"
    with closing(sqlite3.connect(catalogue)) as db:
        db.execute("create table kept as select * from jobs")
        db.execute("delete from jobs")
        db.commit()
    for _ in range(2):
        a_round_of_the_loop(floor.project)
    assert told_unread(floor)[0] and floor.files(part.run) == [(part.pid, REVIEW)]
    with closing(sqlite3.connect(catalogue)) as db:
        db.execute("insert into jobs select * from kept")
        db.execute("drop table kept")
        db.commit()
    a_round_of_the_loop(floor.project)
    assert told_unread(floor) is None and floor.files(part.run) == [(part.pid, PASS)]


# ---------------------------------------------------------------- the ledger was lost, or an older one was put back

LEDGERS = {"lost": True, "an older one is put back": False}


def loops_end(floor):
    """The sender, the mail and the follow-up of this server make no more rounds. Where one of them writes while the file of
    a ledger is taken away, the old file and the new one share the name of their journal: whoever ends first deletes the
    journal of the other, which then ends with a disk I/O error."""
    server = floor.api.app.state.core.state
    server.inspection_shutdown.set()
    for thread in server.inspection_threads:
        thread.join(60)
        assert not thread.is_alive(), thread.name
    server.inspection_shutdown.clear()   # the rest of the server goes on


def ledger_goes(floor, older, lost):
    assert carried.idle(30)   # nothing of the last decision is still being written while its file goes
    path = store.v2_dir(floor.project) / decision_records.FILE
    if lost:
        loops_end(floor)
        for file in path.parent.glob(path.name + "*"):
            file.unlink()
    else:
        _put_back(older, path)
    _restart(floor.project)


def folders(floor):
    """Every visible copy in the output folder, whoever knows of it."""
    return sorted(path.parent.name for path in floor.out.rglob("*.png")
                  if not any(part.startswith(".") for part in path.relative_to(floor.out).parts))


@pytest.mark.parametrize("word", ["NG", None], ids=["rejected", "taken back"])
@pytest.mark.parametrize("ledger_is", LEDGERS)
def test_a_copy_made_for_a_download_is_found_by_its_receipt(floor, ledger_is, word):
    """The inspection alone says where its file was put."""
    run, summary = floor.inspected()
    part = SimpleNamespace(run=run, id=run_id(run), summary=summary, pid=1)
    floor.say(part, "OK")
    older = _copy(store.v2_dir(floor.project) / decision_records.FILE)
    floor.api.post(run + "/copy", json={"folder": "sorted"}).raise_for_status()
    assert folders(floor) == [PASS]
    ledger_goes(floor, older, LEDGERS[ledger_is])
    with decision_records.connection(store.v2_dir(floor.project)) as db:
        db.execute("delete from mes.copy_files")   # the start listed it: here somebody decides before that
    floor.say(part, word)
    live_copies.settle(floor.project, wait=None, join=True)
    assert folders(floor) == [REJECT if word else REVIEW] and floor.said(part) == folders(floor)[0]
    assert floor.issues() is None


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("ledger_is", LEDGERS)
def test_a_file_that_was_moved_into_the_pass_folder_is_found_there(floor, ledger_is, kind):
    """It was put into the review folder, and the older ledger still says so."""
    part = floor.copied(kind)
    older = _copy(store.v2_dir(floor.project) / decision_records.FILE)
    floor.say(part, "OK")
    floor.check(part, PASS)
    ledger_goes(floor, older, LEDGERS[ledger_is])
    floor.say(part, "NG")
    live_copies.settle(floor.project, wait=None, join=True)
    assert folders(floor) == [REJECT] and floor.said(part) == REJECT
    assert floor.issues() is None


def test_a_file_that_was_taken_from_the_pass_folder_is_told_after_the_ledger_was_lost(floor):
    run, summary = floor.inspected()
    part = SimpleNamespace(run=run, id=run_id(run), summary=summary, pid=1)
    floor.say(part, "OK")
    floor.api.post(run + "/copy", json={"folder": "sorted"}).raise_for_status()
    ledger_goes(floor, None, True)
    next(floor.out.rglob("*.png")).unlink()
    floor.say(part, "NG")
    live_copies.settle(floor.project, wait=None, join=True)
    assert floor.issues()[:2] == (1, 0)


def test_a_publication_the_server_did_not_finish_gets_its_receipt_at_the_start(floor, monkeypatch):
    run, summary = floor.inspected()
    part = SimpleNamespace(run=run, id=run_id(run), summary=summary, pid=1)
    floor.say(part, "OK")
    rename = inspection.os.rename

    def stopped(source, target, **kwargs):
        rename(source, target, **kwargs)
        raise OSError("stopped")

    with monkeypatch.context() as patch:
        patch.setattr(inspection.os, "rename", stopped)
        patch.setattr(inspection, "_publication_stopped", lambda *args: None)
        with pytest.raises(OSError, match="stopped"):
            floor.api.post(run + "/copy", json={"folder": "sorted"})
    assert folders(floor) == [PASS]
    _restart(floor.project)
    ledger_goes(floor, None, True)
    floor.say(part, "NG")
    live_copies.settle(floor.project, wait=None, join=True)
    assert folders(floor) == [REJECT]


def forgotten(floor, how):
    """The list of the copied files is gone: an earlier version kept none, or the ledger was lost."""
    if how == "an upgrade":
        with decision_records.connection(store.v2_dir(floor.project)) as db:
            db.execute("delete from mes.copy_files")
        _restart(floor.project, upgrade=True)
    else:
        ledger_goes(floor, None, True)
    live_copies.settle(floor.project, wait=None, join=True)


FORGOTTEN = ("an upgrade", "a lost ledger")


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("how", FORGOTTEN)
def test_the_loop_takes_out_a_persons_pass_that_only_its_receipt_knew(floor, how, kind):
    part = floor.copied(kind)
    floor.say(part, "OK")
    floor.check(part, PASS)
    forgotten(floor, how)
    assert folders(floor) == [PASS] and floor.said(part) == PASS
    the_inspection_file_is_lost(floor, part)
    a_round_of_the_loop(floor.project)
    assert folders(floor) == [REVIEW] and floor.issues() is None


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("how", FORGOTTEN)
@pytest.mark.parametrize("ends", [a_drift_hold, lambda floor: rejects_the_picture_elsewhere(floor, None)],
                         ids=["a hold of the model", "the picture is rejected elsewhere"])
def test_the_loop_takes_out_a_pass_of_the_model_that_only_its_receipt_knew(floor, monkeypatch, ends, how, kind):
    from backend.tests.test_crosscheck_paths import allow_exception

    stand_in(monkeypatch, model_pass)
    assert allow_exception(floor.api, floor.base).status_code == 200
    part = floor.copied(kind)
    assert folders(floor) == [PASS]
    forgotten(floor, how)
    assert folders(floor) == [PASS] and floor.said(part) == PASS
    ends(floor)
    a_round_of_the_loop(floor.project)
    assert floor.said(part) == REVIEW and folders(floor) == [REVIEW] and floor.issues() is None


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("how", FORGOTTEN)
def test_a_reject_that_had_not_moved_its_file_takes_it_out_at_the_start(floor, how, kind):
    part = floor.copied(kind)
    floor.say(part, "OK")
    floor.check(part, PASS)
    with pytest.MonkeyPatch.context() as earlier:
        earlier.setattr(live_copies, "take_back", lambda *args, **kwargs: False)
        floor.say(part, "NG")
    forgotten(floor, how)
    assert folders(floor) == [REJECT] and floor.said(part) == REJECT and floor.issues() is None


@pytest.mark.usefixtures("opened_release")
def test_the_first_start_takes_out_a_pass_of_the_earlier_version_that_is_none_now(floor, monkeypatch):
    """Its automatic pass reads as a re-check in this version, and a copy made for a download holds it as a pass."""
    from backend.tests.test_crosscheck_paths import allow_exception

    stand_in(monkeypatch, model_pass)
    assert allow_exception(floor.api, floor.base).status_code == 200
    part = floor.copied("sorted")
    a_drift_hold(floor)
    assert floor.said(part) == REVIEW and folders(floor) == [PASS]
    forgotten(floor, "an upgrade")
    assert folders(floor) == [REVIEW] and floor.issues() is None


@pytest.mark.parametrize("receipt", ["names the folder", "names no folder", "of a copy for a download",
                                     "of a copy for a download names no folder"])
@pytest.mark.parametrize("word", ["OK", "NG"])
def test_a_file_an_earlier_version_left_in_another_folder_stays_until_somebody_decides(floor, word, receipt):
    """The record is a pass or a reject by now, and the earlier version did not move the file. Nobody decides anything in a
    start or in a round, whatever holds the pass meanwhile; a decision in this version moves it in either direction."""
    part = floor.copied("sorted" if "download" in receipt else "watch")
    with pytest.MonkeyPatch.context() as earlier:
        earlier.setattr(live_copies, "take_back", lambda *args, **kwargs: False)
        floor.say(part, word)
    if receipt.endswith("names no folder"):
        with inspection.connection(inspection.home(floor.project) / part.id) as db:
            db.execute("update export_copies set label=null" if "download" in receipt else
                       "update snapshots set copiedLabel=null,copiedName=null")
            db.commit()
    forgotten(floor, "an upgrade")
    a_round_of_the_loop(floor.project)
    assert floor.said(part) == WORDS[word] and folders(floor) == [REVIEW]
    percent(floor.api, floor.base, 100)
    for _ in range(2):
        a_round_of_the_loop(floor.project)
        _restart(floor.project)
        live_copies.settle(floor.project, wait=None, join=True)
        assert folders(floor) == [REVIEW]
    percent(floor.api, floor.base, 0)
    for said in ("NG", "OK", "NG"):
        floor.say(part, said)
        live_copies.settle(floor.project, wait=None, join=True)
        assert folders(floor) == [WORDS[said]] and floor.said(part) == WORDS[said]


@pytest.mark.parametrize("kind", KINDS)
def test_a_first_start_that_cannot_read_the_settings_yet_moves_no_pass(floor, monkeypatch, kind):
    """They are being converted: the receipts are listed when they were read, and not before."""
    part = floor.copied(kind)
    floor.say(part, "OK")
    floor.check(part, PASS)
    with monkeypatch.context() as patch:
        unreadable(patch)
        forgotten(floor, "an upgrade")
        a_round_of_the_loop(floor.project)
        assert folders(floor) == [PASS]
    a_round_of_the_loop(floor.project)
    assert folders(floor) == [PASS]
    with decision_records.connection(store.v2_dir(floor.project)) as db:
        assert db.execute("select label,depends from mes.copy_files").fetchall() == [(PASS, 1)]
        assert not db.execute("select 1 from mes.live_copy_returns where state!='moved'").fetchone()


def test_pass_files_that_were_taken_long_ago_are_told_in_the_status_and_not_one_by_one(floor):
    parts = [floor.copied("sorted", f"{value}.png", value) for value in (90, 120)]
    for part in parts:
        floor.say(part, "OK")
        floor.check(part, PASS)
    with pytest.MonkeyPatch.context() as earlier:
        earlier.setattr(live_copies, "take_back", lambda *args, **kwargs: False)
        for part in parts:
            floor.say(part, "NG")
    for file in floor.out.rglob("*.png"):
        file.unlink()
    with decision_records.connection(store.v2_dir(floor.project)) as db:
        db.execute("insert into mes.mail_route values(1,'[\"qa@example.invalid\"]','admin','now')")
    forgotten(floor, "an upgrade")
    assert floor.issues()[:2] == (2, 0)
    with decision_records.connection(store.v2_dir(floor.project)) as db:
        assert not db.execute("select 1 from mes.mail_outbox where body like '%pass_copy_missing%'").fetchone()


# ---------------------------------------------------------------- the ledger goes while the server runs

def exchanged(floor, older):
    path = store.v2_dir(floor.project) / decision_records.FILE
    if older:
        _put_back(older, path)
    else:
        for file in path.parent.glob(path.name + "*"):
            file.unlink()


def answers(floor):
    """A request can be told to wait while the records are compared again."""
    return floor.api.get(floor.base + "/decisions?limit=1").status_code == 200


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("ledger_is", LEDGERS)
def test_a_picture_rejected_before_the_ledger_went_is_no_new_pass(floor, ledger_is, kind):
    """The new inspection follows the new ledger from its first write; only the comparison finds the reject in the other."""
    run, summary = floor.inspected("first.png")
    older = _copy(store.v2_dir(floor.project) / decision_records.FILE)
    floor.say(SimpleNamespace(run=run, id=run_id(run), summary=summary, pid=1), "NG", floor.other)
    exchanged(floor, None if LEDGERS[ledger_is] else older)
    until(lambda: answers(floor), 20)
    part = floor.copied(kind)
    assert floor.said(part) != PASS
    floor.say(part, "OK")
    floor.check(part, REVIEW)
    assert ledger(floor.api, floor.base)[f"{run_id(run)}-1"]["verdict"] == REJECT


@pytest.mark.parametrize("ledger_is", LEDGERS)
def test_a_watch_that_runs_while_the_ledger_goes_passes_no_rejected_picture(floor, monkeypatch, ledger_is):
    """Nobody asks for a page of the project meanwhile: the watch itself finds the other ledger."""
    from backend.tests.test_crosscheck_paths import allow_exception

    stand_in(monkeypatch, model_pass)
    assert allow_exception(floor.api, floor.base).status_code == 200
    run, summary = floor.inspected("first.png")
    older = _copy(store.v2_dir(floor.project) / decision_records.FILE)
    floor.say(SimpleNamespace(run=run, id=run_id(run), summary=summary, pid=1), "NG", floor.other, override=True)
    started = floor.api.post(floor.base + "/models/model/inspections/watch",
                             json={"folder": "cam", "quietSeconds": .1, "publication": "rename", "copyTo": "sorted"}).raise_for_status()
    exchanged(floor, None if LEDGERS[ledger_is] else older)
    publish(floor.inbox / "again.png", shade(200))
    until(lambda: folders(floor), 30)
    assert folders(floor) in ([REVIEW], [REJECT])   # the person's reject answers for the picture as soon as it is found
    until(lambda: answers(floor), 20)
    live_copies.settle(floor.project, wait=None, join=True)
    assert folders(floor) in ([REVIEW], [REJECT])
    floor.api.post(f"{floor.base}/inspections/{started.json()['id']}/cancel")


def test_a_move_into_the_pass_folder_waits_for_the_comparison_with_the_new_ledger(floor, monkeypatch):
    part = floor.copied("sorted")
    with monkeypatch.context() as patch:
        patch.setattr(live_copies, "_carry_out", lambda project, retry: 0)
        floor.say(part, "OK")
    path = store.v2_dir(floor.project) / decision_records.FILE
    same = _copy(path)
    _put_back(same, path)
    with monkeypatch.context() as patch:
        patch.setattr(carried, "compare", lambda project: False)
        live_copies.settle(floor.project, retry=True, wait=None)
        assert not carried.ready(floor.project) and folders(floor) == [REVIEW]
    until(lambda: answers(floor), 20)
    floor.check(part, PASS)


# ---------------------------------------------------------------- the comparison and the people who decide meanwhile

def test_a_decision_is_stored_while_the_files_are_compared(floor, monkeypatch):
    for value in (90, 120, 150):   # a reading of one row is over before its verdict is asked
        part = floor.copied("sorted", f"{value}.png", value)
        floor.say(part, "OK")
        floor.check(part, PASS)
    real, stored = live_copies.verdict_now, []

    def asked(*args, **kwargs):
        with closing(sqlite3.connect(store.v2_dir(floor.project) / decision_records.FILE, timeout=1)) as other, other:
            stored.append(other.execute("update decisions set at=at").rowcount)
        return real(*args, **kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(live_copies, "verdict_now", asked)
        live_copies.compare(floor.project)
    assert stored == [3, 3, 3]


def test_what_follows_an_approved_change_of_the_check_is_carried_out_in_its_request(floor, monkeypatch, caplog):
    """An approval compares every write of its request with what was approved. The change is stored by then, and what
    follows from it would find the settings changed."""
    from backend.api.v2 import second_check_raise

    part, real = floor.copied("sorted"), second_check_raise.follow
    floor.say(part, "OK")
    floor.check(part, PASS)

    def refuses(project, state):
        raise RuntimeError("the settings are not the approved ones any more")

    def approved(*args, **kwargs):
        token = store.check_before_update.set(refuses)
        try:
            return real(*args, **kwargs)
        finally:
            store.check_before_update.reset(token)
    monkeypatch.setattr(second_check_raise, "follow", approved)
    caplog.clear()
    for value, expected in ((100, REVIEW), (0, PASS)):
        percent(floor.api, floor.base, value)
        until(lambda: folders(floor) == [expected], 5)   # no round and no start runs here
        assert second_check_raise.FOLLOW not in store.metadata(floor.project)[0]
    assert not [record.getMessage() for record in caplog.records if record.levelname == "ERROR"]


def test_a_store_with_two_queues_keeps_every_row_in_one(tmp_path):
    """An earlier version kept one row per photo, and the files of per-verdict copies in a table of their own."""
    with decision_records.connection(tmp_path) as db:
        db.execute("drop table mes.live_copy_returns")
        db.execute("""create table mes.live_copy_returns(run text not null, pid integer not null, name text not null,
            photo text, folder text not null, state text not null, reason text, actor text, at text not null,
            settledAt text, detail text, upgrade integer not null default 0, ackBy text, ackAt text, ackNote text,
            primary key(run, pid))""")
        db.execute("""create table mes.export_copy_returns(run text not null, pid integer not null, snapshot text not null,
            name text not null, photo text, folder text not null, state text not null, reason text, actor text,
            at text not null, settledAt text, detail text, ackBy text, ackAt text, ackNote text,
            primary key(run, pid, snapshot))""")
        db.execute("""insert into mes.live_copy_returns(run,pid,name,folder,state,at,upgrade,ackBy)
                      values('r',1,'a','out','missing','t',1,'someone')""")
        db.executemany("insert into mes.export_copy_returns(run,pid,snapshot,name,folder,state,at) values('r',1,?,'a','out',?,'t')",
                       [("first", "moved"), ("second", "failed")])
    for _ in range(2):   # and once more: nothing is left to do
        with decision_records.connection(tmp_path) as db:
            assert db.execute("""select publication,snapshot,state,upgrade,ackBy from mes.live_copy_returns
                                 order by publication""").fetchall() == [
                ("", None, "missing", 1, "someone"), ("first", "first", "moved", 0, None), ("second", "second", "failed", 0, None)]
            assert not db.execute("select 1 from mes.sqlite_master where name like 'export_copy_returns%' "
                                  "or name like '%_by_photo'").fetchall()
