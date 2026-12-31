"""The table: for each state of a record, every way out of the product says the same verdict.

Rows (``STATES``) are what can happen to a pass that was given. Columns are the exits, of two kinds:

- ``HANDING_OUT``: the pass is given to somebody now (a notice, a copy).
- ``SHOWN``: the current verdict is read (lists, search, photos, files, a new report).

All of them say the same: a pass that may not leave now is re-check, with the reason of the condition. What was said at
the time stands in one place only, ``recordedVerdict`` (``당시 판정``). ``COUNTS`` and the filters say it as well of what a
person has to see to (``COUNTED``); the rows of the other stops are strict and open.

A branch that adds a condition adds a named entry to ``pass_stops.CONDITIONS`` and a row to ``STATES``, and to
``NOT_ASKED`` the reason for each kind of pass it leaves out; one that adds an exit adds a function to its table and to ``WAYS_OUT``. The
expected values are ``(shown, handed out, stop)``. A record that is no pass because of something about the part
(a missing second person) carries no stop; its own reason says it."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import shutil
import sqlite3
import time
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode

import pytest

from backend.assistant import own_page
from backend.api.v2 import (
    carried, decision_records, drift_watch, evaluation_orientation, field_evidence, inspection, inspection_region, live_copies, model_binding,
    opinions, pass_stops, project_removal, store, verdicts,
)
from backend.api.v2.decision_reasons import reason_message
from backend.api.v2.errors import ApiV2Error
from backend.engine import finished_model
from backend.tests import test_crosscheck_verdict as stand
from backend.tests.photo_shown import settled_line
from backend.tests.evaluation_record import with_measured_files
from backend.tests.test_api_v2 import png
from backend.tests.test_carried_decisions import run_id, trends
from backend.tests.test_copy_retention_2026_12_22 import Installation, opened
from backend.tests.test_crosscheck_paths import today
from backend.tests.test_crosscheck_verdict import goodbad, held_pass, model_pass, stand_in, stored_evaluation_pass, terminal, upload  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import enable_scoring, reviewers  # noqa: F401
from backend.tests.test_drift_hold_paths import hold
from backend.tests.test_field_evidence import config as field_config
from backend.tests.test_team_server import team  # noqa: F401  (fixture)
from backend.tests.test_waiting_pass_outputs_2026_12_22 import (  # noqa: F401  (fixtures)
    STATED, Receiver, line, percent, second_person,
)
from backend.tests.whole_records import drawn

# The stops of a model's own pass are the subject: with the value closed they would hold for the lock alone.
pytestmark = pytest.mark.usefixtures("opened_release")

PASS, REVIEW, REJECT = "합격", "재검", "불합격"
DEFECT, GOOD = dict(verdict="NG"), dict(verdict="OK", visibleMs=600, **STATED)
TAKEN_BACK = dict(verdict=None)


class Case:
    """One inspected photo with a pass, and the project around it."""

    def __init__(self, reviewers, monkeypatch):
        self.api, self.other, self.base, self.project = reviewers
        self.monkeypatch = monkeypatch
        self.receiver = Receiver(monkeypatch, self.project)
        self.state = self.happened = None
        self.original_passes = self.line_waits = 0

    def automatic(self, answer=model_pass):
        stand._STORED_EVALUATION_PASSES["on"] = True
        stand_in(self.monkeypatch, answer)
        self.run = upload(self.api, self.base, ["part.png"])
        self.summary = terminal(self.api, self.run)
        return self

    def automatic_with_region(self):
        """The model found a place on the photo and still calls it good."""
        found = lambda name: dict(model_pass(name), boxes=[dict(x=0, y=0, w=2, h=3, confidence=.4)])  # noqa: E731
        self.automatic(found)
        return self

    def by_person_with_region(self):
        found = lambda name: dict(held_pass(name), boxes=[dict(x=0, y=0, w=2, h=3, confidence=.4)])  # noqa: E731
        stand_in(self.monkeypatch, found)
        return self.by_person()

    def by_person(self):
        self.run = upload(self.api, self.base, ["part.png"])
        self.summary = terminal(self.api, self.run)
        stand.decide(self.api, self.run, self.summary, 1, "OK", 0, visibleMs=600).raise_for_status()
        return self

    def repeated(self):
        """As an earlier version left it: the photo took over the pass a person gave to it in another inspection."""
        self.by_person()
        self.original_passes = 1   # the other inspection keeps the pass that was given there
        with self.monkeypatch.context() as earlier:
            earlier.setattr(carried, "carries_pass", lambda decision, sorting: False)
            self.run = upload(self.api, self.base, ["part.png"])
            self.summary = terminal(self.api, self.run)
            row, = self.api.get(self.run + "/photos").raise_for_status().json()["items"]
        assert row["decisionSourceRun"], row
        return self

    @property
    def id(self):
        return run_id(self.run) + "-1"

    @property
    def root(self):
        return store.v2_dir(self.project) / "inspections" / run_id(self.run)

    def settings(self, **changes):
        with store.transaction(self.project) as state:
            state.update(changes)
        return self

    def record(self, change):
        with decision_records.connection(store.v2_dir(self.project)) as db:
            row = json.loads(db.execute("select body from mes.decisions where id=?", (self.id,)).fetchone()[0])
            change(row)
            db.execute("update mes.decisions set body=? where id=?", (json.dumps(row), self.id))
        return self


# ---------------------------------------------------------------- the states: name -> (how it comes about, expected)

def released_hold(case):
    """Held and released since the photo arrived: nothing holds now, but the photo came in before it."""
    hold(case.project)
    watch = case.base + "/drift/watch"
    held = case.api.get(watch).raise_for_status().json()["hold"]
    case.api.post(watch + "/release", json=dict(note="카메라와 조명을 점검했습니다.", holdId=held["holdId"])).raise_for_status()
    assert not drift_watch.held(store.metadata(case.project)[0], "model")


def no_reference(case):
    """The watch has nothing to compare new photos of the operating model with."""
    case.settings(**{drift_watch.REFERENCE: None})


def without_arrival(case):
    """A record of an earlier version does not say what the watch said when its photo came in."""
    case.record(lambda row: row.pop("intake"))
    with inspection.connection(case.root) as db:
        db.execute("update photos set result=json_remove(result,'$.driftSeen')")
        db.commit()
    followed(case)


def rejected_elsewhere(case):
    stand._STORED_EVALUATION_PASSES["on"] = False
    stand_in(case.monkeypatch, held_pass)
    again = upload(case.api, case.base, ["copy.png"])   # the same picture under another name
    summary = terminal(case.api, again)
    revision = case.api.get(again + "/photos").raise_for_status().json()["items"][0]["decisionRevision"]   # it may repeat the pass
    stand.decide(case.other, again, summary, 1, "NG", revision, override=True).raise_for_status()
    assert carried.idle(30)
    stand._STORED_EVALUATION_PASSES["on"] = True


def passed_again(case):
    """The person was asked again after the reject, looked at the photo and gives the pass knowing of it."""
    rejected_elsewhere(case)
    revision = case.api.get(case.run + "/photos").raise_for_status().json()["items"][0]["decisionRevision"]
    stand.decide(case.api, case.run, case.api.get(case.run).json(), 1, "OK", revision, override=True,
                 visibleMs=600).raise_for_status()


def on_the_line(*story):
    """People act on a line record of the same picture, after the pass."""
    def happen(case):
        from backend.tests.test_line_dispute_2026_12_24 import Line

        Line(SimpleNamespace(manager=case.api, first=case.api, second=case.other, base=case.base, project=case.project,
                             monkeypatch=case.monkeypatch)).tell(*story)
        case.line_waits = 1
    return happen


def passed_again_after_the_line(case):
    on_the_line(("first", "OK"), ("second", None))(case)
    revision = case.api.get(case.run + "/photos").raise_for_status().json()["items"][0]["decisionRevision"]
    stand.decide(case.api, case.run, case.api.get(case.run).json(), 1, "OK", revision, override=True,
                 visibleMs=600).raise_for_status()


def followed(case):
    """The inspection file was changed by hand to make the state: the ledger follows it as it is now. Otherwise the
    difference itself would hold the pass (``carried.follows``)."""
    with inspection.connection(case.root) as db:
        mark, = db.execute("select mark from change_mark").fetchone()
    with decision_records.connection(store.v2_dir(case.project)) as db:
        db.execute("update mes.carry_runs set mark=? where run=?", (mark, run_id(case.run)))


def rejected_without_identity(case):
    """The inspection of an earlier version kept no identity of its pictures: it is read from the photo itself."""
    with inspection.connection(case.root) as db:
        db.execute("update evidence set details=json_set(details,'$.pixels',null)")
        db.commit()
    with decision_records.connection(store.v2_dir(case.project)) as db:
        db.execute("update mes.photo_decisions set pixels=null where run=?", (run_id(case.run),))
    case.record(lambda row: row.pop("pixels", None))
    followed(case)
    rejected_elsewhere(case)


def without_basis(case):
    """A photo judged by a version that did not keep when it arrived."""
    case.record(lambda row: [row.pop(key, None) for key in ("passBasis", "receivedAt", "pixels")])
    with inspection.connection(case.root) as db:
        db.execute("update photos set result=json_remove(result,'$.receivedAt')")
        db.commit()
    followed(case)


MASKED = dict(revision=1, include=[], exclude=[dict(kind="rect", points=[[0, 0], [.5, .5]], handling="mask", reason="지그")])


def judged_masked(case):
    """The region did not change: the same place was hidden when the model passed the photo."""
    case.settings(**{inspection_region.KEY: MASKED})
    region = inspection_region.receipt({inspection_region.KEY: MASKED})
    case.record(lambda row: row["passBasis"].update(region=region["digest"]))
    with inspection.connection(case.root) as db:
        db.execute("update run set spec=json_set(spec,'$.policyState.inspectionRegion',json(?))", (json.dumps(MASKED),))
        db.commit()
    followed(case)


def unreadable(case):
    def broken(*args):
        raise OSError("the store of the hold cannot be read")
    case.monkeypatch.setattr(drift_watch, "closed_since_intake", broken)


def another_model(case):
    entry = dict(stand.DESIGNATED, id="t2", modelId="other", at=datetime.now(timezone.utc).isoformat())
    case.settings(activeModelId="other", designationHistory=[dict(stand.DESIGNATED), entry])


def waiting(case):
    percent(case.api, case.base, 100)


def agreed(case):
    percent(case.api, case.base, 100)
    second_person(case.other, case.base, case.run)


def answer_region(case, person, decision):
    """``person`` answers the first region of the photo; the copy a watch made of its pass is on record."""
    with inspection.connection(case.root) as db:
        db.execute("create table if not exists snapshots(pid integer primary key, copied integer, copiedLabel text, copiedName text)")
        db.commit()
    row, = person.get(case.run + "/photos").raise_for_status().json()["items"]
    answer = person.put(case.run + "/photos/1/regions/0/decision",
                        json=dict(evidenceHash=row["regionDecisions"][0]["evidenceHash"], decision=decision))
    assert answer.status_code == 200, answer.text
    return answer.json()


def region_confirmed(case):
    answer_region(case, case.other, "confirm")


def region_dismissed_by_another(case):
    region_confirmed(case)
    row = answer_region(case, case.api, "dismiss")
    region, = row["regionDecisions"]
    assert (region["decision"], region["defectStands"], region["ownDefect"]) == ("dismiss", True, False)


def region_taken_back(case):
    region_confirmed(case)
    row = answer_region(case, case.other, "dismiss")
    assert not row["regionDecisions"][0]["defectStands"]


def switched_on_and_off(case):
    waiting(case)
    percent(case.api, case.base, 0)


def undone(case):
    """The person changed their pass to a reject and takes that back: no pass comes back with it (C2)."""
    stand.decide(case.api, case.run, case.summary, 1, "NG", 1, override=True).raise_for_status()
    _undo(case.api, case, 2)


def compared_again(case):
    """The first start of this version compares every record again."""
    carried._built.clear()
    with decision_records.connection(store.v2_dir(case.project)) as db:
        db.execute("update mes.carry_index set version=4")
    case.api.get(case.base + "/operations-status").raise_for_status()
    assert carried.idle(30)


def word_taken_back_elsewhere(case):
    """A person passed the same picture in another inspection, rejected it and took the reject back: it is to be
    decided again, and weighs on every pass of the picture until it is."""
    stand._STORED_EVALUATION_PASSES["on"] = False
    stand_in(case.monkeypatch, held_pass)
    again = upload(case.api, case.base, ["copy.png"])
    summary = terminal(case.api, again)
    stand.decide(case.other, again, summary, 1, "OK", 0, visibleMs=600).raise_for_status()
    stand.decide(case.other, again, summary, 1, "NG", 1, override=True).raise_for_status()
    case.other.delete(again + "/photos/1/decision",
                      params=dict(revision=2, policyRevision=summary["policyRevision"])).raise_for_status()
    assert carried.idle(30)
    stand._STORED_EVALUATION_PASSES["on"] = True


def inspection_unread(case):
    """The last comparison could not read the inspection of the photo."""
    with decision_records.connection(store.v2_dir(case.project)) as db:
        db.execute("insert into mes.unread_runs values(?,?)", (run_id(case.run), datetime.now(timezone.utc).isoformat()))


def unlinked_reject(case):
    """Another inspection holds a reject of which nobody can say the photo."""
    with decision_records.connection(store.v2_dir(case.project)) as db:
        db.execute("insert into mes.unlinked_words values(?,?,?,?,?,?)",
                   ("f" * 32 + "-1", "f" * 32, 1, "other.png", "picture", datetime.now(timezone.utc).isoformat()))


def not_evaluated(case):
    stand._STORED_EVALUATION_PASSES["on"] = False


def other_model_files(case):
    (model_binding.folder(case.project, "model") / "weights.bin").write_bytes(b"other files")


def never_checked(case):
    """The end of the training could not check whether the model tells a defect from a good part (AJ1)."""
    (model_binding.folder(case.project, "model") / finished_model.CHECK_FAILED).touch()


def model_change_recorded(case):
    """Another photo found other files; the old ones are back by now."""
    with store.transaction(case.project) as state:
        state[model_binding.KEY]["changedAt"] = datetime.now(timezone.utc).isoformat()


def without_model_files(case):
    """A photo whose record does not say which files judged it."""
    case.record(lambda row: row["passBasis"].pop("modelFingerprint"))
    with inspection.connection(case.root) as db:
        db.execute("update photos set result=json_remove(result,'$.modelFingerprint')")
        db.commit()
    followed(case)


STATES = {
    "the model's pass": (Case.automatic, None, (PASS, PASS, None)),
    "a model whose learning was never checked": (Case.automatic, never_checked, (REVIEW, REVIEW, pass_stops.LEARNING_UNCHECKED)),
    "a person's pass on a photo of such a model": (Case.by_person, never_checked, (PASS, PASS, None)),
    "held by the drift watch": (Case.automatic, lambda case: hold(case.project), (REVIEW, REVIEW, "drift_hold")),
    "held and released since it arrived": (Case.automatic, released_hold, (REVIEW, REVIEW, "drift_hold")),
    "the drift watch has no reference": (Case.automatic, no_reference, (REVIEW, REVIEW, "drift_no_reference")),
    "no arrival kept": (Case.automatic, without_arrival, (REVIEW, REVIEW, pass_stops.BASIS_UNKNOWN)),
    "a person's pass, held and released since it arrived": (Case.by_person, released_hold, (PASS, PASS, None)),
    "another operating model": (Case.automatic, another_model, (REVIEW, REVIEW, "model_not_designated")),
    "another pass criterion": (Case.automatic, lambda case: case.settings(passRuleRevision=7), (REVIEW, REVIEW, "pass_rule_changed")),
    "another good label": (Case.automatic, lambda case: case.settings(normalRevision=99), (REVIEW, REVIEW, "normal_label_changed")),
    "no good label": (Case.automatic, lambda case: case.settings(normalLabelRequired=True), (REVIEW, REVIEW, "normal_label_required")),
    "another inspection region": (Case.automatic, lambda case: case.settings(**{inspection_region.KEY: dict(
        revision=1, include=[dict(kind="rect", points=[[0, 0], [.5, .5]])], exclude=[])}), (REVIEW, REVIEW, inspection_region.CHANGED_REASON)),
    "something is hidden from the model now": (Case.automatic, lambda case: case.settings(**{inspection_region.KEY: MASKED}),
                                               (REVIEW, REVIEW, inspection_region.HIDDEN_REASON)),
    "judged with the same place hidden, by an earlier version": (
        Case.automatic, judged_masked, (REVIEW, REVIEW, inspection_region.HIDDEN_REASON)),
    "other model files": (Case.automatic, other_model_files, (REVIEW, REVIEW, model_binding.REASON)),
    "a change of the model files on record": (Case.automatic, model_change_recorded, (REVIEW, REVIEW, model_binding.REASON)),
    "no model files kept": (Case.automatic, without_model_files, (REVIEW, REVIEW, model_binding.UNCONFIRMED)),
    "no model files kept, and never checked": (
        Case.automatic, lambda case: (without_model_files(case), never_checked(case)), (REVIEW, REVIEW, model_binding.UNCONFIRMED)),
    "a person's pass, other model files": (Case.by_person, other_model_files, (PASS, PASS, None)),
    "the evaluation no longer allows it": (Case.automatic, not_evaluated, (REVIEW, REVIEW, "pass_candidate_held")),
    "no basis kept": (Case.automatic, without_basis, (REVIEW, REVIEW, pass_stops.BASIS_UNKNOWN)),
    "the hold cannot be read": (Case.automatic, unreadable, (REVIEW, None, pass_stops.UNREADABLE)),
    "the same picture rejected in another inspection": (Case.automatic, rejected_elsewhere, (REVIEW, REVIEW, "conflicting_decisions")),
    "the inspection could not be read at the last comparison": (
        Case.automatic, inspection_unread, (REVIEW, REVIEW, "inspection_unavailable")),
    "a reject nobody can link to its photo": (Case.automatic, unlinked_reject, (REVIEW, REVIEW, "unlinked_reject")),
    "a person's pass, a reject nobody can link to its photo": (
        Case.by_person, unlinked_reject, (REVIEW, REVIEW, "unlinked_reject")),
    "a person's pass": (Case.by_person, None, (PASS, PASS, None)),
    "a person's pass while the model is held": (Case.by_person, lambda case: hold(case.project), (PASS, PASS, None)),
    "a person's pass, another operating model": (Case.by_person, another_model, (PASS, PASS, None)),
    "a person's pass, then the same picture rejected in another inspection": (
        Case.by_person, rejected_elsewhere, (REVIEW, REVIEW, None)),
    "a person's pass given after that reject": (Case.by_person, passed_again, (REVIEW, REVIEW, "conflicting_decisions")),
    # A line record of the same picture (C3): a dispute there sends the photo back like a reject, a wait without one does not.
    "a person's pass, then the same picture disputed on the line": (
        Case.by_person, on_the_line(("first", "OK"), ("second", None)), (REVIEW, REVIEW, None)),
    "a person's pass given after that dispute": (Case.by_person, passed_again_after_the_line, (REVIEW, REVIEW, "conflicting_decisions")),
    "a person's pass, then a line record of the same picture waits": (
        Case.by_person, on_the_line(("first", "OK"), ("first", None)), (REVIEW, REVIEW, "conflicting_decisions")),
    "a person's pass, no identity of the picture, then rejected": (
        Case.by_person, rejected_without_identity, (REVIEW, REVIEW, "conflicting_decisions")),
    "waits for its second person": (Case.by_person, waiting, (REVIEW, REVIEW, None)),
    "both people agreed": (Case.by_person, agreed, (PASS, PASS, None)),
    # A region confirmed as a defect is a defect opinion on the photo (V4).
    "the model's pass, a region confirmed as a defect": (Case.automatic_with_region, region_confirmed, (REVIEW, REVIEW, None)),
    "the model's pass, the confirmed region answered as good by another": (
        Case.automatic_with_region, region_dismissed_by_another, (REVIEW, REVIEW, None)),
    "the model's pass, the confirmed region taken back": (Case.automatic_with_region, region_taken_back, (REVIEW, REVIEW, None)),
    "a person's pass, a region confirmed as a defect by another": (
        Case.by_person_with_region, region_confirmed, (REVIEW, REVIEW, None)),
    "a person's pass, the confirmed region answered as good by another": (
        Case.by_person_with_region, region_dismissed_by_another, (REVIEW, REVIEW, None)),
    "a person's pass, the confirmed region taken back": (Case.by_person_with_region, region_taken_back, (REVIEW, REVIEW, None)),
    # No pass is taken over from another record (C1), none comes back with an undo (C2), and the second check is read
    # from the present setting (C3).
    "a pass taken over by an earlier version": (Case.repeated, None, (REVIEW, REVIEW, "carried_pass_ended")),
    "a pass taken over by an earlier version, compared again": (Case.repeated, compared_again, (REVIEW, REVIEW, None)),
    "a person's pass, a reject after it taken back": (Case.by_person, undone, (REVIEW, REVIEW, None)),
    "the second check turned on and off again": (Case.by_person, switched_on_and_off, (PASS, PASS, None)),
    "the model's pass, a person's word on the same picture taken back": (
        Case.automatic, word_taken_back_elsewhere, (REVIEW, REVIEW, "conflicting_decisions")),
}


# ---------------------------------------------------------------- the exits: case -> verdict, or (verdict, stop code)

def notice(case):
    """The verdict that leaves; None: the notice waits in the queue."""
    case.receiver.sent.clear()
    with decision_records.connection(case.receiver.directory) as db:
        db.execute("delete from mes.outbox")
    decision_records.announce(case.receiver.directory, case.id)
    case.receiver.deliver()
    left = [n for n in case.receiver.sent if n.get("decisionId") == case.id]
    assert bool(left) != any(n.get("decisionId") == case.id for n in case.receiver.queued())
    assert not left or not {"passBasis", "pixels"} & set(left[-1])
    return left[-1]["verdict"] if left else None


def sorted_folder(case):
    import os

    target = store.v2_dir(case.project).parent / "copies"
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir()
    descriptor = os.open(target, os.O_RDONLY)
    try:
        made = inspection.sorted_copy(case.root, str(target), descriptor, project_name="검사", unprocessed=0,
                                      project=case.project, opened=None)
    except ApiV2Error as refused:
        assert not list(target.rglob("*part.png"))
        if refused.code != "needs_review":
            raise
        return REVIEW   # a photo was sent back to a person: nothing is copied until they have answered
    finally:
        os.close(descriptor)
    (label, count), = made["copied"].items()
    assert count == 1 and [p.parent.name for p in target.rglob("*part.png")] == [label]
    return label


def live_folder(case):
    with inspection.connection(case.root) as db:
        spec = json.loads(db.execute("select spec from run").fetchone()[0])
        decision_records.begin_run_write(db, case.root)
        label = inspection.watch_copy_label(case.root, db, 1, -1, recipe=spec, project=case.project)
        db.rollback()
    return label


def followed_copy(case):
    """A copied file that is there already: the folder it lies in after the server's round over the copies. One starts in
    the pass folder and one in the review folder, and both end in the same."""
    import os
    from contextlib import contextmanager
    from unittest import mock

    target = store.v2_dir(case.project).parent / "followed"
    shutil.rmtree(target, ignore_errors=True)

    @contextmanager
    def output(project, folder):
        descriptor = os.open(folder, os.O_RDONLY)
        try:
            yield folder, descriptor
        finally:
            os.close(descriptor)

    starts, run = (PASS, REVIEW), case.root.name
    original = case.root / "1"   # only the photo that was judged goes into the pass folder
    photo = original.read_bytes() if original.is_file() else b"photo"
    # As ``sorted_copy`` publishes a copy: written by the product, and on record in the registered folder.
    site = Installation(Path(case.project["project_dir"]).resolve().parent)
    if "followed" not in {row["name"] for row in site.folders()}:
        site.register("followed", output=target)
    with mock.patch.object(live_copies, "_output", output):
        for start in starts:
            (target / f"from-{start}" / start).mkdir(parents=True)
            with opened(target) as top, opened(target / f"from-{start}" / start) as folder:
                site.records("followed", top).wrote([(
                    f"from-{start}/{start}/1-followed.png", inspection.copy_file(original, folder, "1-followed.png"))])
            with decision_records.connection(store.v2_dir(case.project)) as db:
                db.execute("begin immediate")
                # As every publication writes it: a file goes into the pass folder only of the folder it was put in.
                place = target.stat()
                live_copies.plan(db, run, str(target), [(1, "1-followed.png", "part.png", start)], snapshot=f"from-{start}",
                                 output=f"{place.st_dev}:{place.st_ino}")
                live_copies.published(db, run, f"from-{start}")
        with decision_records.connection(store.v2_dir(case.project)) as db:
            said, = db.execute("select json_extract(body,'$.verdict') from mes.decisions where id=?", (case.id,)).fetchone()
        if said == PASS:
            # What ends or holds this pass is not in the record: the server finds it in its own round, by its own choice.
            for kept in (live_copies._retry_at, live_copies._compare_at, live_copies._starting):
                kept.clear()
            live_copies.retry_waiting(case.project)
        else:   # the record was changed before these files were there, as in a publication
            live_copies.compare(case.project, "c.snapshot like 'from-%'")
            live_copies.settle(case.project, wait=None)
    with decision_records.connection(store.v2_dir(case.project)) as db:
        for table in ("copy_files", "live_copy_returns"):
            db.execute(f"delete from mes.{table} where snapshot like 'from-%'")
    found = {start: [p.parent.name for p in (target / f"from-{start}").rglob("*.png")] for start in starts}
    (label,), other = found.values()
    assert other == [label], found
    return label


def _stop(row):
    return (row.get("handoutStop") or {}).get("code")


def _then(case, state=None):
    """What a row has to say in the place of the history: the pass, when it is none now and the record still says it."""
    listed, _, reason = case.expected
    return PASS if listed == REVIEW and (reason or state in ITS_OWN_REASON) else None


# The record itself says re-check in these states, with a reason of its own: no stop is asked. The reason and what had
# been said are at every exit all the same. The states of a record that never was a pass, or whose two opinions are both
# shown (a dispute), are not here.
ITS_OWN_REASON = {
    "waits for its second person": pass_stops.SECOND_PERSON,
    "a pass taken over by an earlier version, compared again": pass_stops.NOT_CARRIED,
    "a person's pass, a reject after it taken back": verdicts.UNDONE,
    "a person's pass, the confirmed region taken back": verdicts.UNDONE,
    "the model's pass, the confirmed region taken back": verdicts.UNDONE,
    "the model's pass, a region confirmed as a defect": verdicts.REGION_DEFECT,
    "the model's pass, the confirmed region answered as good by another": verdicts.REGION_DEFECT,
    "a person's pass, then the same picture rejected in another inspection": verdicts.CONFLICT,
    "a person's pass, then the same picture disputed on the line": verdicts.CONFLICT,
}


def _own(case):
    """The sentence of a reason that the record itself gives."""
    code = ITS_OWN_REASON.get(case.state)
    return code and reason_message(code)


# A person's answer took the pass back in the record itself. The photo keeps the model's own word beside it.
WORDS = {"OK": PASS, "NG": "불합격", "REVIEW": REVIEW, None: None}


def _one_word(row, stop, said, own=None):
    """A photo in JSON: no field says pass while the current verdict is none."""
    now = REVIEW if row["needsReview"] or row.get("secondCheck") in ("pending", "unmatched") and row["decision"] != "NG" else WORDS.get(
        row["decision"] or row["verdict"], REVIEW)
    if now != PASS:
        assert "OK" not in (row["verdict"], row["decision"]), row
    if stop:
        assert row["reasonCode"] == stop and row["reasonMessage"] == row["handoutStop"]["message"]
    elif own:
        assert row["reasonMessage"] == own, row
    assert (said or None) == (WORDS[row.get("recordedVerdict")] if stop or said else None), row
    return now


def decision_list(case):
    row, = [r for r in case.api.get(case.base + "/decisions?newestFirst=true").raise_for_status().json()["items"]
            if r["decisionId"] == case.id]
    return _ledger_row(case, row)


def _ledger_row(case, row):
    if stop := _stop(row):
        assert row["reasons"] == [stop] and [detail["code"] for detail in row["reasonDetails"]] == [stop]
    elif own := _own(case):
        assert [detail["message"] for detail in row["reasonDetails"]] == [own], row
    assert row.get("recordedVerdict") == _then(case, case.state), row
    return row["verdict"], _stop(row)


def exported(case):
    text = case.api.get(case.base + "/decisions?format=jsonl").raise_for_status().text
    row, = [r for r in map(json.loads, text.splitlines()) if r["decisionId"] == case.id]
    return _ledger_row(case, row)


def search(case):
    found = {}
    for verdict in (PASS, REVIEW, "불합격"):
        page = case.api.get(case.base + "/decision-search", params=dict(verdict=verdict)).raise_for_status().json()
        found.update({verdict: _ledger_row(case, r) for r in page["items"] if r["decisionId"] == case.id})
    (case.found_under, row), = found.items()
    return row


def search_filter(case):
    """The verdict under which the search finds it."""
    search(case)
    return case.found_under


def _csv(case, url, number):
    text = case.api.get(url).raise_for_status().content.decode("utf-8-sig")
    row, = [r for r in csv.DictReader(io.StringIO(text)) if r[number[0]] == number[1]]
    return row


def _named(case, message):
    """A file names the stop in words; read back which it is."""
    if not message:
        return None
    code = case.expected[2]
    return code if message == pass_stops.shown(code)["message"] else message


def decision_file(case):
    row = _csv(case, case.base + "/decisions?format=csv", ("판정 번호", case.id))
    stop = _named(case, row[pass_stops.HEADING])
    assert row[pass_stops.RECORDED_HEADING] == (_then(case, case.state) or ""), row
    assert not stop or row["사유"] == row[pass_stops.HEADING]
    assert row["사유"] == (_own(case) or row["사유"]), row
    return row["판정"], stop


def photo_list(case):
    row, = case.api.get(case.run + "/photos").raise_for_status().json()["items"]
    return _one_word(row, _stop(row), _then(case, case.state), _own(case)), _stop(row)


def photo_rows(case):
    row, = case.api.get(case.run + "/rows").raise_for_status().json()["items"]
    return _one_word(row, _stop(row), _then(case, case.state), _own(case)), _stop(row)


def inspection_file(case):
    row = _csv(case, case.run + "/results.csv", ("번호", "1"))
    stop = _named(case, row[pass_stops.HEADING])
    if row["현재 판정"] != PASS:
        assert PASS not in (row["자동 판정"], row["수정 판정"]) and row["재검토 사유"], row
    if said := _then(case, case.state):
        assert row[pass_stops.RECORDED_HEADING] == said, row
    assert not stop or row["재검토 사유"] == row[pass_stops.HEADING]
    assert row["재검토 사유"] == (_own(case) or row["재검토 사유"]), row
    return row["현재 판정"], stop


def report(case):
    from types import SimpleNamespace
    from backend.api.v2 import report_tables

    request = SimpleNamespace(state=SimpleNamespace(), headers={}, app=None, query_params={})
    case.monkeypatch.setattr(report_tables, "report_person", lambda request: lambda value: value)
    case.monkeypatch.setattr(report_tables, "display_zone", lambda request: timezone.utc)
    tables = report_tables.make_inspection(request, case.project, case.root, datetime.now(timezone.utc))
    table, = [t for t in tables if t.name == "사진별 판정"]
    row = dict(zip(table.columns, table.rows[0]))
    if row["처리 상태"] == "재검토 필요":   # sent back to a person: the record's own reason
        assert row[pass_stops.HEADING] and row[pass_stops.HEADING] == (_own(case) or row[pass_stops.HEADING]), row
        stop = None
    else:
        stop = _named(case, row.get(pass_stops.HEADING))
    if row["현재 판정"] != PASS:
        assert PASS not in (row["자동 판정"], row["수정 판정"]) and row["처리 상태"] != "처리 완료", row
    if said := _then(case, case.state):
        assert row[pass_stops.RECORDED_HEADING] == said, row
    facts = dict(next(t for t in tables if t.name == "보고서 정보").rows)
    assert (facts["확인 대기"], row["처리 상태"] == "합격 보류 · 재검 필요") == (int(row["현재 판정"] == REVIEW), bool(stop)), facts
    return row["현재 판정"], stop


def evaluation_sheet(case):
    """The record as the evaluation sheet counts it: never a confirmed good part while its pass is none now, and among
    those that wait exactly when every list says re-check. The stored rows name the stop in the words of the lists."""
    from backend.api.v2 import evaluation_records, evaluation_sheets

    state = store.read_state(case.project)
    with decision_records.connection(store.v2_dir(case.project)) as db:
        records = evaluation_records.read_records(db, case.project, state, "model")
    record, = [r for r in records if r["decisionId"] == case.id]
    assert record["now"] == PASS or record["state"] != "OK", record
    chosen = [dict(r, trial=None) for r in records]
    with case.monkeypatch.context() as counted:
        counted.setattr(evaluation_sheets, "read_records", lambda *_: chosen)
        counted.setattr(evaluation_sheets, "current_basis", lambda *_: ("model", evaluation_records.criterion_of(
            dict(reviewThreshold=.5, defectThreshold=.5, normalLabel="good"))))
        # Every record is one of the selection, whatever a case did to the criterion after it was inspected.
        start = min(r["arrived"] for r in chosen) - timedelta(seconds=1)
        counted.setattr(evaluation_sheets, "fixed_at", lambda *_: (start, "designation", True))
        figures, rows, _ = evaluation_sheets.figures(case.project, state)
    assert (figures.load.records, figures.load.waiting) == (len(chosen), sum(r["now"] == REVIEW for r in chosen))
    assert {row["held"] for row in rows} <= {r["held"] for r in chosen}
    return record["now"], record["held"]


def _for_the_assistant(answer):
    """The page as the assistant's model gets it: known fields only (``Runtime.compact``)."""
    from backend.assistant import runtime

    known = object.__new__(runtime.Runtime).compact(dict(labels={}), answer)
    if "decisionId" not in answer["items"][0]:
        runtime.standing_verdicts(known["items"], answer["items"])
    return known["items"]


def _told(case, row, reason):
    listed, _, stop = case.expected
    assert WORDS[row.get("recordedVerdict")] == _then(case, case.state) or not stop and case.state not in ITS_OWN_REASON, row
    return WORDS[row["verdict"]], stop if stop and reason == stop else None


def assistant_photos(case):
    row, = _for_the_assistant(case.api.get(case.run + "/photos").raise_for_status().json())
    return _told(case, row, row.get("reasonCode"))


def assistant_records(case):
    row, = [row for row in _for_the_assistant(case.api.get(case.base + "/decisions?newestFirst=true").raise_for_status().json())
            if row["decisionId"] == case.id]
    return _told(case, row, next(iter(row["reasons"]), None))


def _count(passed, waits):
    assert passed + waits == 1, (passed, waits)
    return PASS if passed else REVIEW


def summary_count(case):
    counts = case.api.get(case.run).raise_for_status().json()["counts"]
    return _count(counts.get("OK", 0), counts.get("REVIEW", 0))


HANDING_OUT = (notice, sorted_folder, live_folder, followed_copy)
SHOWN = (decision_list, search, exported, decision_file, photo_list, photo_rows, inspection_file, report, assistant_photos,
         assistant_records, evaluation_sheet)


def day_count(case):
    day = trends(case.api, case.base)
    others = int(case.happened in (rejected_elsewhere, passed_again, rejected_without_identity))
    assert day["failed"] == others, day
    # The photo of the other inspection whose word was taken back waits as well (``removal_count``).
    return _count(day["passed"] - case.original_passes,
                  day["pending"] - case.line_waits - int(case.happened is word_taken_back_elsewhere))


def pass_filter(case):
    """The photos of the run that its filter gives for a pass and for a re-check."""
    found = [verdict for verdict in ("OK", "REVIEW") if case.api.get(
        case.run + "/photos", params=dict(verdict=verdict, current=True)).raise_for_status().json()["items"]]
    word, = found
    return WORDS[word]


def to_confirm(case):
    """Is the photo in the list of what a person has to confirm? A second check is in the list of the other person."""
    answers = [reader.get(case.base + "/review").raise_for_status().json() for reader in (case.api, case.other)]
    # A single-photo case with one remedy for the whole model is counted there.
    reason = getattr(case, "expected", (None, None, None))[2]
    if reason and any(stop["projectId"] == case.project["id"] and stop["reason"] == reason and stop["count"] == 1
                      for answer in answers for stop in answer.get("modelStops", ())):
        return REVIEW
    items = [item for answer in answers for item in answer["items"]]
    return REVIEW if any(str(item["id"]).endswith(case.id) or item["kind"] == "second" and item["run"] == run_id(case.run)
                         for item in items) else PASS


def removal_count(case):
    """The re-checks nobody has decided, or the decisions that wait for a second person, that go with the project."""
    counts = project_removal.preview(case.project).counts()
    # The photo of the other inspection, and the line record of the same picture (``on_the_line``).
    others = int(case.happened is word_taken_back_elsewhere) + case.line_waits
    waits = counts["undecided"] + counts["secondChecks"] - others
    return _count(int(waits == 0), waits)


COUNTS = (summary_count, day_count, search_filter, pass_filter, to_confirm)
OPEN = "open: a stop that ends the passes of a whole period is in no count, filter or list (``held_now``)"
# What the counts, the filters and the work list say as well (``held_now``), but for a picture whose identity nobody kept.
COUNTED = (*field_evidence.DRIFT_REASONS, pass_stops.BASIS_UNKNOWN, pass_stops.UNREADABLE, "unlinked_reject", verdicts.CONFLICT)
UNNAMED = "a person's pass, no identity of the picture, then rejected"


@pytest.mark.parametrize("state", STATES)
def test_every_exit_says_the_same(state, reviewers, monkeypatch):
    make, happen, expected = STATES[state]
    case = make(Case(reviewers, monkeypatch))
    case.expected, case.state = expected, state
    if happen is not None:
        happen(case)
    listed, handed, reason = expected
    said = {exit.__name__: exit(case) for exit in (*SHOWN, *HANDING_OUT)}
    wanted = {**{exit.__name__: (listed, reason) for exit in SHOWN}, **{exit.__name__: handed for exit in HANDING_OUT}}
    if handed is None:   # it cannot be told: a notice waits, a copy goes to the re-check folder
        wanted.update({exit.__name__: REVIEW for exit in HANDING_OUT if exit is not notice})
    assert said == wanted


@pytest.mark.parametrize("state", STATES)
def test_a_project_deletion_counts_what_every_list_says(state, reviewers, monkeypatch):
    _counted(state, (removal_count,), reviewers, monkeypatch)


def test_a_project_deletion_reads_a_share_of_an_earlier_version_as_every_pass(reviewers, monkeypatch):
    """C3: 1 to 99 is read as every pass. The count asks the present setting where every other place asks it."""
    case = Case(reviewers, monkeypatch).by_person().settings(secondCheckPercent=1)
    counts = project_removal.preview(case.project).counts()
    assert (counts["secondChecks"], counts["undecided"]) == (1, 0)


@pytest.mark.parametrize("state", STATES)
def test_a_label_is_proposed_from_a_pass_only_while_it_is_one(state, reviewers, monkeypatch):
    _counted(state, (photo_example,), reviewers, monkeypatch)


@pytest.mark.parametrize("state", [state for state, (make, _, _) in STATES.items()
                                   if make in (Case.by_person, Case.by_person_with_region, Case.repeated)])
def test_a_pass_is_frozen_as_a_truth_only_while_it_is_one(state, reviewers, monkeypatch):
    _counted(state, (photo_truth,), reviewers, monkeypatch)


def as_on_screen(api, case, verdict):
    """A person's decision on the first photo with what the review screen sends (``useDecisions.ts``): one that stands is
    taken back first, and ``override`` goes along only where the model's verdict stands and nobody decided."""
    def shown():
        return api.get(case.run + "/photos").raise_for_status().json()["items"][0]

    row = shown()
    if row["decision"] is not None:
        _undo(api, case, row["decisionRevision"])
        row = shown()
    override = row["decision"] is None and row["verdict"] in ("OK", "NG") and not row.get("needsReview")
    stand.decide(api, case.run, case.summary, 1, verdict, row["decisionRevision"], **(dict(override=True) if override else {}),
                 **(dict(visibleMs=600) if verdict == "OK" else {})).raise_for_status()


def rejected(case):
    """The person who passed the photo finds the defect."""
    as_on_screen(case.api, case, "NG")


def rejected_directly(case):
    """The same in one request, over the pass that stands. No screen sends it; the server takes it from any other client."""
    stand.decide(case.api, case.run, case.summary, 1, "NG", 1, override=True).raise_for_status()


FROZEN = {**{state: row for state, row in STATES.items() if row[0] in (Case.by_person, Case.by_person_with_region)},
          "rejected after the freeze": (Case.by_person, rejected, (REJECT, REJECT, None)),
          "rejected directly after the freeze": (Case.by_person, rejected_directly, (REJECT, REJECT, None))}


@pytest.mark.parametrize("state", FROZEN)
def test_a_frozen_pass_is_worth_what_its_record_reads_now(state, reviewers, monkeypatch):
    make, happen, expected = FROZEN[state]
    case = make(Case(reviewers, monkeypatch))
    assert (photo_truth(case), kept_truth(case)) == (PASS, PASS)
    if happen is not None:
        happen(case)
    assert kept_truth(case) == expected[0]


@pytest.mark.parametrize("state", FROZEN)
def test_a_proposed_good_label_is_offered_only_while_its_record_reads_pass(state, reviewers, monkeypatch):
    make, happen, expected = FROZEN[state]
    case = make(Case(reviewers, monkeypatch))
    assert (photo_example(case), proposed_label(case)) == (PASS, PASS)
    if happen is not None:
        happen(case)
    assert proposed_label(case) == (PASS if expected[0] == PASS else REVIEW)


@pytest.mark.parametrize("settled", (lambda case: second_person(case.other, case.base, case.run),
                                     lambda case: percent(case.api, case.base, 0)),
                         ids=("the second person agrees", "the second check is turned off"))
def test_a_proposed_good_label_comes_back_with_the_pass(settled, reviewers, monkeypatch):
    case = Case(reviewers, monkeypatch).by_person()
    assert photo_example(case) == PASS
    waiting(case)
    assert proposed_label(case) == REVIEW
    settled(case)
    assert proposed_label(case) == PASS


def test_a_proposed_good_label_comes_back_when_a_later_condition_ends(reviewers, monkeypatch, later_condition):
    case = Case(reviewers, monkeypatch).by_person()
    assert photo_example(case) == PASS
    before = pass_stops.CONDITIONS
    asked = later_condition()
    assert proposed_label(case) == REVIEW and ("photo", "person") in asked
    monkeypatch.setattr(pass_stops, "CONDITIONS", before)
    assert proposed_label(case) == PASS


STILL_OPEN = pytest.mark.xfail(strict=True, raises=AssertionError, reason=OPEN)


def _counted(state, counts, reviewers, monkeypatch):
    make, happen, expected = STATES[state]
    case = make(Case(reviewers, monkeypatch))
    case.expected, case.state, case.happened = expected, state, happen
    if happen is not None:
        happen(case)
    assert {count.__name__: count(case) for count in counts} == {count.__name__: expected[0] for count in counts}


@pytest.mark.parametrize("state", [pytest.param(state, marks=STILL_OPEN if expected[2] and (expected[2] not in COUNTED or state == UNNAMED) else ())
                                   for state, (_, _, expected) in STATES.items()])
def test_every_count_and_filter_says_the_same(state, reviewers, monkeypatch):
    _counted(state, COUNTS, reviewers, monkeypatch)


SAMPLES = {
    "a reject that a person checks": lambda name: dict(
        prediction="NG", confidence=.99, verdict="REVIEW", reason="reject_sample", heldModelGood=False, sampleOf="NG",
        rejectSample=dict(percent=5, receivedAt=1., assignedAt=1.)),
    "a photo of the blind sample": lambda name: dict(
        prediction="OK", confidence=.99, verdict="REVIEW", reason="audit_sample", heldModelGood=True, fieldAssignment=dict(
            key=field_config("model")["key"], config=field_config("model"), bundle="b", group=None, stream="audit", excluded=False,
            wouldPass=True, photoScore=.98, rejected=False, reason="audit_sample"))}


@pytest.mark.parametrize("first", ("nobody", "one of two"))
@pytest.mark.parametrize("sample", SAMPLES)
def test_every_count_and_filter_says_the_same_of_a_sample(sample, first, reviewers, monkeypatch):
    """Drawn for a person, and no verdict of its own until the last one asked has answered."""
    case = Case(reviewers, monkeypatch).automatic(SAMPLES[sample])
    case.expected = REVIEW, REVIEW, None
    if first != "nobody":
        case.state = "waits for its second person"
        percent(case.api, case.base, 100)
        stand.decide(case.api, case.run, case.summary, 1, "OK", 0, visibleMs=600).raise_for_status()
    assert {count.__name__: count(case) for count in COUNTS} == {count.__name__: REVIEW for count in COUNTS}


@pytest.mark.parametrize("count", COUNTS)
def test_each_count_and_filter_follows_a_stop(count, reviewers, monkeypatch):
    """One by one, so that none is forgotten when the others agree."""
    _counted("held by the drift watch", (count,), reviewers, monkeypatch)


def test_the_cards_the_tabs_and_the_files_of_one_inspection_add_up(reviewers, monkeypatch):
    """Six photos, the second check on: three wait for a person, one was rejected, two were passed by one person and
    wait for their second. A waiting pass is a re-check: the cards sum to the total, a tab's number is its rows, and
    the page, the report and the file say the same number."""
    from backend.api.v2 import report_tables

    api, _, base, project = reviewers
    stand_in(monkeypatch, held_pass)
    percent(api, base, 100)
    run = upload(api, base, [f"part-{index}.png" for index in range(6)])
    summary = terminal(api, run)
    for pid, verdict in ((1, "NG"), (2, "OK"), (3, "OK")):
        stand.decide(api, run, summary, pid, verdict, 0, override=True, visibleMs=600).raise_for_status()
    cards = api.get(run).raise_for_status().json()
    tabs = {verdict: len(api.get(run + "/photos", params=dict(verdict=verdict, current=True)).raise_for_status().json()["items"])
            for verdict in ("OK", "NG", "REVIEW")}
    shown = [row["decision"] or row["verdict"] for row in api.get(run + "/photos").raise_for_status().json()["items"]]
    text = api.get(run + "/results.csv").raise_for_status().content.decode("utf-8-sig")
    filed = [row["현재 판정"] for row in csv.DictReader(io.StringIO(text))]
    request = SimpleNamespace(state=SimpleNamespace(), headers={}, app=None, query_params={})
    monkeypatch.setattr(report_tables, "report_person", lambda request: lambda value: value)
    monkeypatch.setattr(report_tables, "display_zone", lambda request: timezone.utc)
    tables = report_tables.make_inspection(request, project, store.v2_dir(project) / "inspections" / run_id(run), datetime.now(timezone.utc))
    printed = dict(next(t for t in tables if t.name == "보고서 정보").rows)["확인 대기"]
    assert (shown.count("REVIEW"), filed.count(REVIEW), printed) == (5, 5, 5)
    counts = {verdict: cards["counts"].get(verdict, 0) for verdict in ("OK", "NG", "REVIEW")}
    assert counts == tabs == dict(OK=0, NG=1, REVIEW=5) and cards["reviewCount"] == 5


# ---------------------------------------------------------------- the reader: who asks changes no verdict and no number

READERS = ("manager", "decides second", "viewer")
SAID_FIRST = {"reviewer", "reviewedAt", "previousDecision", "humanVerdict", "recordedVerdict"}   # what the first person said


def _person(case, name, role):
    from fastapi.testclient import TestClient

    from backend.tests.test_team_server import ORIGIN, PASSWORD, login

    app = case.api.app
    app.state.accounts.create_user(name, PASSWORD)
    user = next(user["id"] for user in app.state.accounts.users() if user["username"] == name)
    case.api.put(case.base + "/access/assignment", json=dict(userId=user, role=role)).raise_for_status()
    client = TestClient(app, base_url=ORIGIN)
    client.headers.update(login(client, name))
    return client


def _readers(case):
    """The project's manager, the inspector who did not decide, and a person who may only look."""
    return dict(zip(READERS, (case.api, case.other, _person(case, "looker", "viewer"))))


def _photos(api, run, **params):
    return api.get(run + "/photos", params=dict(params, limit=100)).raise_for_status().json()


def _files(api, case):
    """The rows of the result file of the inspection and of the project's decision records."""
    read = lambda url: list(csv.DictReader(io.StringIO(  # noqa: E731
        api.get(url).raise_for_status().content.decode("utf-8-sig"))))
    return read(case.run + "/results.csv"), read(case.base + "/decisions?format=csv")


def _said_by(api, case):
    """Every verdict and every number a reader is given."""
    from collections import Counter

    inspected, recorded = _files(api, case)
    words = {}
    for verdict in ("OK", "NG", "REVIEW"):
        page = _photos(api, case.run, verdict=verdict, current=True)
        words[WORDS[verdict]] = (page["total"], len(page["items"]))
    heading = api.get(case.run).raise_for_status().json()
    listed, = [run for run in api.get(case.base + "/inspections").raise_for_status().json()["items"] if run["id"] == run_id(case.run)]
    summed = trends(api, case.base)   # first: the change watch adds these totals, and names none while they are being made
    drift = api.get(case.base + "/drift").raise_for_status().json()
    [drift.pop(key, None) for key in ("generatedAt", "checkedAt")]
    return {
        "photo list": Counter(WORDS[row["decision"] or row["verdict"]] for row in _photos(api, case.run)["items"]),
        "filters of the list": words,
        "heading": (heading["counts"], heading["reviewCount"], heading["needsReviewCount"]),
        "list of inspections": (listed["counts"], listed["reviewCount"], listed["needsReviewCount"]),
        "result file": Counter(row["현재 판정"] for row in inspected),
        "record file": Counter(row["판정"] for row in recorded),
        "records": Counter(row["verdict"] for row in api.get(
            case.base + "/decisions?newestFirst=true").raise_for_status().json()["items"]),
        "search": {verdict: len(api.get(case.base + "/decision-search", params=dict(verdict=verdict)).raise_for_status().json()["items"])
                   for verdict in (PASS, REJECT, REVIEW)},
        "trends": summed,
        "today": today(api, case.base),
        "change watch": drift,
        **{f"assistant, {name}": Counter(row.get("decision") or row["verdict"] for row in _for_the_assistant(
            api.get(url).raise_for_status().json())) for name, url in (
                ("photos", case.run + "/photos?limit=100"), ("records", case.base + "/decisions?newestFirst=true"))},
    }


# What the screens of the operation read. "불러오지 못했습니다" beside "다시 시도" is what a person sees of a refusal.
# (The percentage of the second check is read by the manager's own screen only.)
OPERATION = ("", "/inspections", "/operations-status", "/operation-day", "/operation-trends?days=2", "/drift", "/review",
             "/review/field-settings", "/decision-search?verdict=합격")


@pytest.mark.parametrize("reader", ("manager", "decides second", "viewer"))
def test_no_reader_is_refused_what_the_operation_shows(reader, twelve):
    case, readers = twelve
    refused = {path: answer.status_code for path in OPERATION
               if not (answer := readers[reader].get(case.base + path)).is_success}
    assert refused == {}


@pytest.fixture
def twelve(reviewers, monkeypatch):
    """Twelve photos the first person decided, the second check on: two rejects, ten passes."""
    case = Case(reviewers, monkeypatch)
    percent(case.api, case.base, 100)
    stand_in(monkeypatch, held_pass)
    case.run = upload(case.api, case.base, [f"part-{index}.png" for index in range(12)])
    summary = terminal(case.api, case.run)
    for pid in range(1, 13):
        stand.decide(case.api, case.run, summary, pid, "NG" if pid <= 2 else "OK", 0, override=True, visibleMs=600).raise_for_status()
    return case, _readers(case)


@pytest.mark.parametrize("reader", READERS)
def test_a_reject_is_a_reject_and_a_waiting_pass_a_re_check_for_every_reader(reader, twelve):
    case, readers = twelve
    said = _said_by(readers[reader], case)
    assert said.pop("filters of the list") == {PASS: (0, 0), REJECT: (2, 2), REVIEW: (10, 10)}
    assert said.pop("search") == {PASS: 0, REJECT: 2, REVIEW: 10}
    for place in ("heading", "list of inspections"):
        counts, waiting, returned = said.pop(place)
        assert ({key: n for key, n in counts.items() if n}, waiting, returned) == (dict(NG=2, REVIEW=10), 10, 0), place
    day, summary = said.pop("trends"), said.pop("today")
    assert (day["passed"], day["failed"], day["pending"]) == (0, 2, 10), day
    assert (summary["passed"], summary["failed"], summary["waiting"]) == (0, 2, 10), summary
    assert (said.pop("assistant, photos"), said.pop("assistant, records")) == (dict(NG=2, REVIEW=10), dict(NG=2, REVIEW=10))
    said.pop("change watch")   # the same for every reader: ``test_who_asks_changes_no_verdict_and_no_number``
    assert said == dict.fromkeys(("photo list", "result file", "record file", "records"), {REJECT: 2, REVIEW: 10})


@pytest.mark.parametrize("state", STATES)
def test_who_asks_changes_no_verdict_and_no_number(state, reviewers, monkeypatch):
    make, happen, expected = STATES[state]
    case = make(Case(reviewers, monkeypatch))
    if happen is not None:
        happen(case)
    readers = _readers(case)
    said = {reader: _said_by(api, case) for reader, api in readers.items()}
    assert said["decides second"] == said["manager"] and said["viewer"] == said["manager"]


def test_that_a_first_opinion_waits_is_told_to_everyone_but_the_person_who_can_give_the_second(twelve):
    """Only a pass waits, so the sign says what the first person said. For the person who can still decide second the
    photo is a re-check like any other."""
    from backend.api.v2 import review_claims

    case, readers = twelve
    told, sign = {}, reason_message(pass_stops.SECOND_PERSON)
    for reader, api in readers.items():
        rows = _photos(api, case.run)["items"]
        records = api.get(case.base + "/decisions?newestFirst=true").raise_for_status().json()["items"]
        inspected, recorded = _files(api, case)
        waiting = [row for row in rows if (row["decision"] or row["verdict"]) == "REVIEW"]
        assert len(waiting) == 10
        # Nor does the number say it to the person who can still decide second: a photo that nobody decided has 0 (R195).
        assert all(row["decisionRevision"] == (0 if reader == "decides second" and row in waiting else 1) for row in rows), reader
        found = {
            "photo": [any(row.get("secondCheck") or row.get("reasonMessage") == sign for row in rows)],
            "record": [any(row.get("secondCheck") or pass_stops.SECOND_PERSON in row["reasons"] for row in records)],
            "result file": [any(sign in row.values() or row["두 사람 확인"] for row in inspected)],
            "record file": [any(sign in row.values() or row["두 사람 확인"] for row in recorded)],
            "heading": ["unconfirmedPassCount" in api.get(case.run).json()],
            "said, photo": [any(row.get(key) for key in SAID_FIRST) for row in rows],
            "said, record": [any(row.get(key) for key in SAID_FIRST) or any(set(entry) - {"revision"} for entry in row["overrideHistory"])
                             for row in records],
            "said, result file": [any(value for column, value in row.items() if column == "검토자" or column.startswith("검토 시각"))
                                  for row in inspected],
            "said, record file": [bool(row[pass_stops.RECORDED_HEADING]) for row in recorded if row["판정"] == REVIEW],
        }
        assert all(len(set(answers)) == 1 for answers in found.values()), (reader, found)
        told[reader] = {place: answers[0] for place, answers in found.items()}
        assert not (reader == "decides second" and review_claims.CHECK_LABELS["pending"] in json.dumps((rows, records), ensure_ascii=False))
    assert told == {reader: dict.fromkeys(told["manager"], reader != "decides second") for reader in READERS}


@pytest.fixture
def shift(reviewers, monkeypatch):
    """Seventeen photos of one inspection wait: eight nobody decided, nine the first inspector passed (the check is on)."""
    case = Case(reviewers, monkeypatch)
    percent(case.api, case.base, 100)
    stand_in(monkeypatch, held_pass)
    first = _person(case, "firsthand", "inspector")
    case.run = upload(case.api, case.base, [f"part-{index}.png" for index in range(17)])
    summary = terminal(case.api, case.run)
    for pid in range(9, 18):
        stand.decide(first, case.run, summary, pid, "OK", 0, visibleMs=600).raise_for_status()
    return case, {"manager": case.api, "first inspector": first, "second inspector": case.other,
                  "viewer": _person(case, "looker", "viewer")}


def test_every_page_says_one_re_check_number_and_the_parts_only_to_who_does_not_decide(shift):
    """The number under 재검 is the photos whose current verdict is a re-check, whoever asks and wherever. How many of
    them only wait for a second person is told to managers and viewers, and to an inspector nowhere."""
    case, people = shift
    project, homes = case.base.rsplit("/", 1)[1], {}
    for name, api in people.items():
        run = api.get(case.run).raise_for_status().json()
        listed, = api.get(case.base + "/inspections").raise_for_status().json()["items"]   # what the overview adds up
        homes[name], = [item for item in api.get("/api/v2/home?limit=100").raise_for_status().json()["items"]
                        if item["projectId"] == project]
        home = homes[name]
        found = len(api.get(case.base + "/decision-search", params=dict(verdict=REVIEW, limit=200)).raise_for_status().json()["items"])
        assert (run["reviewCount"], run["counts"], listed["reviewCount"], found) == (17, dict(REVIEW=17), 17, 17), name
        assert (home["awaitingReviewCount"], home["reviewCount"], home["reviewRun"]["reviewCount"],
                home["latestRun"]["reviewCount"]) == (17, 17, 17, 17), name
        for summary in (run, listed):
            parts = (summary.get("unconfirmedPassCount"), (summary.get("secondChecks") or {}).get("pending"))
            assert parts == ((None, None) if "inspector" in name else (9, 9)), (name, parts)
    for home in homes.values():
        home.pop("access")   # what this person may do
    assert homes["manager"] == homes["viewer"]


def _today(api, base):
    """The person's own list: how many photos of each kind they can decide."""
    answer = api.get(base + "/review?summary=true&includeOtherProjects=true").raise_for_status().json()
    return {item["kind"]: item["group"]["total"] for item in answer["items"]}, answer["items"]


def test_today_holds_what_the_person_can_decide(shift):
    case, people = shift
    assert _today(people["manager"], case.base)[0] == dict(inspection=8, second=9)
    assert _today(people["first inspector"], case.base)[0] == dict(inspection=8)   # not their own waiting passes
    counts, items = _today(people["second inspector"], case.base)
    assert counts == dict(inspection=17)   # one list; which of them a colleague passed is not told
    said = json.dumps(items, ensure_ascii=False)
    assert "firsthand" not in said and "second" not in said and all(not item.get("decision") and not item.get("at") for item in items)


def test_a_photo_taken_from_today_is_taken_once_and_decided_as_the_second_opinion(shift):
    case, people = shift
    second, act = people["second inspector"], case.base + "/review/actions"
    item = f"inspection/{run_id(case.run)}-9"
    taken = second.post(act, json=dict(item=item, action="claim")).raise_for_status().json()
    assert (taken["item"], taken["claimedBy"]) == (item, "member")
    assert second.get(case.run).raise_for_status().json()["reviewClaims"] == {"9": "mine"}
    theirs = people["manager"].post(act, json=dict(item=f"second/inspection/{run_id(case.run)}-9/1", action="claim"))
    assert (theirs.status_code, theirs.json()["code"]) == (409, "claimed")
    second.post(act, json=dict(item=item, action="release")).raise_for_status()
    people["manager"].post(act, json=dict(item=f"second/inspection/{run_id(case.run)}-9/1", action="claim")).raise_for_status()
    assert second.post(act, json=dict(item=item, action="claim")).status_code == 409
    assert second.get(case.run).raise_for_status().json()["reviewClaims"] == {"9": "other"}
    item = f"inspection/{run_id(case.run)}-10"
    second.post(act, json=dict(item=item, action="claim")).raise_for_status()
    policy = second.get(case.run).json()["policyRevision"]
    stand.look(second, case.run, 10)
    shown = _photos(second, case.run)["items"][9]
    assert (shown["id"], shown["decisionRevision"]) == (10, 0), shown   # the number does not tell of the first pass
    answer = second.post(case.run + "/photos/10/decision", json=dict(
        decision="OK", revision=shown["decisionRevision"], policyRevision=policy, visibleMs=700))
    assert answer.raise_for_status().json()["secondCheck"] == "agreed"
    assert second.get(case.run).json()["reviewClaims"] == {"9": "other"}
    assert _today(second, case.base)[0] == dict(inspection=15)   # one agreed, one taken by the manager


def _change(api, run, pid, decision=None, *, reason=None):
    """What the buttons of the one-by-one review send: a decision, a settlement (``reason``), or the undo button. A pass
    is given on the photo that is open."""
    if decision == "OK":
        stand.look(api, run, pid)
    row, policy = _photos(api, run)["items"][pid - 1], api.get(run).json()["policyRevision"]
    revision, stands = row["decisionRevision"], row["decision"] in ("OK", "NG") and not row["needsReview"]
    url = f"{run}/photos/{pid}/"
    if reason:
        return api.post(url + "settlement", json=dict(decision=decision, reason=reason, revision=revision, policyRevision=policy))
    if decision is None:
        return api.delete(url + "decision", params=dict(revision=revision, policyRevision=policy))
    return api.post(url + "decision", json=dict(decision=decision, revision=revision, policyRevision=policy, visibleMs=700,
                                                **(dict(override=True) if stands else {})))


def test_a_reject_to_confirm_is_a_list_of_its_own_and_no_re_check(shift):
    """One person's reject is a reject for everybody. Whoever may confirm it finds it under its own name."""
    case, people = shift
    _change(people["first inspector"], case.run, 1, "NG").raise_for_status()
    for name, kinds in (("manager", dict(inspection=7, second=9)), ("second inspector", dict(inspection=16)),
                        ("first inspector", dict(inspection=7))):
        items = _today(people[name], case.base)[1]
        rejects = [item for item in items if item.get("confirmsReject")]
        assert {i["kind"]: i["group"]["total"] for i in items if i not in rejects} == kinds, name
        assert [(i["kind"], i["photoId"], i["group"]["total"]) for i in rejects] == (
            [] if name == "first inspector" else [("second", "1", 1)]), name
        assert people[name].get(case.run).json()["reviewCount"] == 16, name
        if name == "second inspector":   # that it is a reject everybody sees; not who said so, and when
            assert "firsthand" not in json.dumps(items) and not any(item.get("decision") or item.get("at") for item in items)


def test_every_photo_on_which_opinions_differ_is_in_the_list(shift):
    case, people = shift
    manager, first, second = people["manager"], people["first inspector"], people["second inspector"]
    listed = lambda: [(i["photoId"], i["firstReviewer"], i["who"]) for i in  # noqa: E731
                      manager.get(case.base + "/review/disagreements").raise_for_status().json()["items"]]
    assert listed() == []
    _change(second, case.run, 9, "NG").raise_for_status()   # as the second person of a pass that waits
    assert listed() == [("9", "firsthand", "member")]
    _change(first, case.run, 1, "NG").raise_for_status()
    assert listed() == [("9", "firsthand", "member")]   # nobody spoke against it yet
    _change(second, case.run, 1).raise_for_status()   # the button "다른 의견으로 기록"
    assert listed() == [("9", "firsthand", "member"), ("1", "firsthand", "member")]
    _change(second, case.run, 1, "OK").raise_for_status()
    assert listed() == [("9", "firsthand", "member"), ("1", "firsthand", "member")]
    _change(manager, case.run, 1, "NG", reason="긁힘이 맞습니다.").raise_for_status()
    assert listed() == [("9", "firsthand", "member")]


def test_what_was_said_in_the_second_check_leaves_the_list_of_differences_like_all_others(shift):
    """The answers of the queue of second checks (``reviewResults``) follow the same rules: a settled photo leaves, a
    deleted inspection leaves, and the order is that of the time somebody differed."""
    case, people = shift
    manager, first, second = people["manager"], people["first inspector"], people["second inspector"]

    def listed():
        items = manager.get(case.base + "/review/disagreements").raise_for_status().json()["items"]
        assert [i["at"] for i in items] == sorted(i["at"] for i in items)
        return [(i["photoId"], i["kind"]) for i in items]
    _change(first, case.run, 1, "NG").raise_for_status()
    _change(second, case.run, 1).raise_for_status()   # in the ordinary review
    # A waiting pass is an ordinary re-check in every list of an inspector (ADDITIONS, turn 12): taken and answered there.
    item = next(i["id"] for i in second.get(case.base + "/review").raise_for_status().json()["items"]
                if i["kind"] == "inspection" and i["photoId"] == "9")
    second.post(case.base + "/review/actions", json=dict(item=item, action="claim")).raise_for_status()
    _change(second, case.run, 9, "NG").raise_for_status()
    assert listed() == [("1", "difference"), ("9", "second")]   # not the answers of the queue first
    _change(manager, case.run, 9, "NG", reason="긁힘이 맞습니다.").raise_for_status()
    assert listed() == [("1", "difference")]
    _change(manager, case.run, 1, "NG", reason="긁힘이 맞습니다.").raise_for_status()
    assert listed() == []


def test_a_difference_of_a_deleted_inspection_leaves_the_list(reviewers, monkeypatch):
    case = Case(reviewers, monkeypatch)
    api, other, base = case.api, case.other, case.base
    percent(api, base, 100)
    case.by_person()
    waiting, = [row["id"] for row in api.get(case.run + "/photos").raise_for_status().json()["items"]
                if row.get("secondCheck") == "pending"]
    item, = [i["id"] for i in other.get(base + "/review").raise_for_status().json()["items"]
             if i["kind"] == "inspection" and (i["run"], i["photoId"]) == (run_id(case.run), str(waiting))]
    other.post(base + "/review/actions", json=dict(item=item, action="claim")).raise_for_status()
    _change(other, case.run, waiting, "NG").raise_for_status()
    listed = lambda: len(api.get(base + "/review/disagreements").raise_for_status().json()["items"])  # noqa: E731
    assert listed() == 1
    api.post(case.run + "/archive", json={}).raise_for_status()
    api.delete(case.run).raise_for_status()
    assert listed() == 0


def test_a_claim_ends_when_the_decision_it_was_taken_for_is_stored(shift):
    case, people = shift
    manager, first, second = people["manager"], people["first inspector"], people["second inspector"]
    claims = lambda api: api.get(case.run).raise_for_status().json()["reviewClaims"]  # noqa: E731
    act = case.base + "/review/actions"
    _change(first, case.run, 1, "NG").raise_for_status()
    _change(second, case.run, 1).raise_for_status()
    item = next(i["id"] for i in _today(manager, case.base)[1] if i["photoId"] == "1")
    manager.post(act, json=dict(item=item, action="claim")).raise_for_status()
    assert claims(second) == {"1": "other"} and _change(second, case.run, 1, "OK").status_code == 409
    _change(manager, case.run, 1, "NG", reason="긁힘이 맞습니다.").raise_for_status()
    assert claims(second) == claims(manager) == {}
    _change(second, case.run, 1).raise_for_status()   # and the photo can be disputed again at once
    second.post(act, json=dict(item=f"inspection/{run_id(case.run)}-2", action="claim")).raise_for_status()
    assert claims(first) == {"2": "other"}
    _change(second, case.run, 2, "OK").raise_for_status()
    assert claims(first) == {}


def test_the_second_opinion_ends_the_hiding(twelve):
    case, readers = twelve
    _change(readers["decides second"], case.run, 3, "OK").raise_for_status()   # an ordinary re-check to this person
    done = [row for row in _photos(readers["decides second"], case.run)["items"] if row.get("secondCheck")]
    assert [(row["secondCheck"], bool(row["reviewer"])) for row in done] == [("agreed", True)], done


@pytest.mark.parametrize("damage", ("no project file", "broken project file", "no settings", "both"))
def test_a_notice_waits_while_its_pass_cannot_be_compared_with_the_project(damage, reviewers, monkeypatch):
    """The ledger was put back without the project's settings, or the project file is broken: "cannot tell" is not
    "nothing in the way". The notice is held, neither sent nor rewritten, asked again at the rhythm of a failed
    delivery, and the administrator is told. A page that is opened meanwhile leaves empty settings behind: they are
    no answer either."""
    case = Case(reviewers, monkeypatch).automatic()
    directory = store.v2_dir(case.project)
    manifest = directory.parent / "project.json"
    lost = [manifest] if damage != "no settings" else []
    if damage in ("no settings", "both"):
        with sqlite3.connect(directory / "catalog.sqlite") as db:
            db.execute("pragma wal_checkpoint(truncate)")
        lost.append(directory / "catalog.sqlite")
    kept = {path: path.read_bytes() for path in lost}
    for path in lost:
        path.unlink()
    if damage == "broken project file":
        manifest.write_text("{", encoding="utf-8")
    assert notice(case) is None

    def waiting():
        with decision_records.connection(directory) as db:
            return db.execute("select id,body,held,due from mes.outbox").fetchall(), decision_records.held_notices(db)
    ((number, body, held, due),), count = waiting()
    assert (held, count) == (1, 1) and 0 < due - time.time() <= decision_records.retry_delay(1)
    told = case.api.get("/api/v2/server/admin-summary").raise_for_status().json()["alerts"]
    assert told["heldNotices"] == 1
    if damage == "no settings":
        status = case.api.get(case.base + "/operations-status").raise_for_status().json()["heldNotices"]
        assert status == dict(count=1, reason="project_unreadable", message=decision_records.NOTICES_HELD)
        assert (directory / "catalog.sqlite").is_file()   # what the page left behind
    for again in (2, 3):
        case.receiver.deliver(due=True)
        assert case.receiver.sent == []
        ((same, unchanged, held, due),), _ = waiting()
        wait = decision_records.retry_delay(again)
        assert (same, unchanged, held) == (number, body, again) and wait - 2 < due - time.time() <= wait
    for path, data in kept.items():
        for extra in ("-wal", "-shm"):
            path.with_name(path.name + extra).unlink(missing_ok=True)
        path.write_bytes(data)
    case.receiver.deliver(due=True)
    sent, = [n for n in case.receiver.sent if n["decisionId"] == case.id]
    assert sent["verdict"] == PASS and sent["time"] == json.loads(body)["time"]   # the time of the verdict, not of the wait
    with decision_records.connection(directory) as db:
        assert decision_records.held_notices(db) == 0
    assert case.api.get(case.base + "/operations-status").raise_for_status().json()["heldNotices"] is None


@pytest.mark.parametrize("make", (Case.automatic, Case.by_person), ids=("the model's pass", "a person's pass"))
def test_a_file_made_without_the_settings_says_that_no_pass_in_it_is_handed_out(make, reviewers, monkeypatch):
    """The settings are lost and a page left empty ones behind. No pass is shown as one, and the heading of a file says
    why; a copy goes to the re-check folder, also of a person's pass: the share of passes that need a second person is
    one of the lost settings."""
    case = make(Case(reviewers, monkeypatch))
    case.expected = (REVIEW, REVIEW, pass_stops.UNREADABLE)
    urls = (case.base + "/decisions?format=csv", case.run + "/results.csv")
    names = lambda url: next(csv.reader(io.StringIO(case.api.get(url).raise_for_status().content.decode("utf-8-sig"))))  # noqa: E731
    assert all(pass_stops.HEADING in names(url) for url in urls)
    with sqlite3.connect(store.v2_dir(case.project) / "catalog.sqlite") as db:
        db.execute("delete from jobs")
    monkeypatch.setattr(pass_stops, "HEADING", pass_stops.HEADING_UNREAD)
    assert all(pass_stops.HEADING_UNREAD in names(url) for url in urls)
    assert decision_list(case) == exported(case) == decision_file(case) == (REVIEW, pass_stops.UNREADABLE)
    assert photo_list(case) == inspection_file(case) == report(case) == (REVIEW, pass_stops.UNREADABLE)
    assert live_folder(case) == REVIEW and sorted_folder(case) == REVIEW


def test_a_line_pass_that_is_not_released_is_a_re_check_at_every_exit(reviewers, line, monkeypatch):
    """What the line route keeps of a pass candidate it does not release: a re-check with the one reason, and the
    model's own verdict beside it. No exit and no count makes an automatic pass of it."""
    api, _, base, project = reviewers
    receiver, now = Receiver(monkeypatch, project), datetime.now(timezone.utc).isoformat()
    with decision_records.connection(receiver.directory) as db:
        row = json.loads(db.execute("select body from mes.decisions where id='line-pass'").fetchone()[0])
        row.update(time=now, verdict=REVIEW, reasons=["line_pass_not_released"], modelVerdict="OK")
        db.execute("delete from mes.outbox")
        decision_records.save(db, row)
    listed, = [r for r in api.get(base + "/decisions").raise_for_status().json()["items"] if r["decisionId"] == "line-pass"]
    assert (listed["verdict"], listed["reasons"], listed["modelVerdict"]) == (REVIEW, ["line_pass_not_released"], "OK")
    for verdict in (PASS, REVIEW):
        page = api.get(base + "/decision-search", params=dict(verdict=verdict)).raise_for_status().json()["items"]
        assert any(r["decisionId"] == "line-pass" for r in page) == (verdict == REVIEW)
    assert _csv(SimpleNamespace(api=api), base + "/decisions?format=csv", ("판정 번호", "line-pass"))["판정"] == REVIEW
    receiver.deliver(due=True)
    sent, = [n for n in receiver.sent if n.get("decisionId") == "line-pass"]
    assert (sent["verdict"], sent["reasons"]) == (REVIEW, ["line_pass_not_released"])
    day, counted = trends(api, base), today(api, base)
    assert (day["passed"], day["pending"]) == (0, 1) and (counted["passed"], counted["waiting"]) == (0, 1)


def test_settings_from_before_the_pass_do_not_let_it_out(reviewers, monkeypatch):
    """The ledger is newer than the settings: the designation the pass was judged under is not known to them."""
    case = Case(reviewers, monkeypatch).automatic()
    case.expected = (REVIEW, REVIEW, "model_not_designated")
    case.settings(activeModelId=None, designationHistory=[])
    assert notice(case) == REVIEW and sorted_folder(case) == REVIEW
    assert decision_list(case) == (REVIEW, "model_not_designated")


@pytest.mark.parametrize("change", (rejected_elsewhere, other_model_files))
def test_a_pass_stopped_while_the_copy_is_made_does_not_reach_the_pass_folder(change, reviewers, monkeypatch):
    """A reject of the same picture in another inspection changes neither this inspection nor the settings, and other
    model files change nothing that is recorded before the next photo."""

    case = Case(reviewers, monkeypatch).automatic()
    real, done = inspection.copy_file, []

    def during(*args):
        real(*args)
        if not done:
            done.append(True)
            change(case)

    monkeypatch.setattr(inspection, "copy_file", during)
    with pytest.raises(ApiV2Error) as refused:
        sorted_folder(case)
    assert refused.value.code == "copy_results_changed"
    monkeypatch.setattr(inspection, "copy_file", real)
    assert sorted_folder(case) == REVIEW


def test_the_servers_own_round_finds_the_model_files_by_the_folder_of_the_project(reviewers, monkeypatch):
    """The follow-up loop (``carried.follow_up``) knows a project by its number, its task and its folder. The files of a
    pass that stands stay in the pass folder then, and those of a pass that other model files stop leave it."""
    case = Case(reviewers, monkeypatch).automatic()
    seen = SimpleNamespace(id=case.id, root=case.root,
                           project={key: case.project[key] for key in ("id", "task", "project_dir")})
    assert followed_copy(seen) == PASS
    other_model_files(case)
    assert followed_copy(seen) == REVIEW


def test_the_servers_own_round_finds_the_evaluation_and_the_training_photos_by_the_folder(reviewers, monkeypatch):
    """The same for the two other conditions that read the model's folder, as they are and with nothing standing in for
    them: the stored evaluation of the model, and which photos it was trained with (without them no evidence from the
    field counts). The pass stands with both; with either of them gone it does not, so both were asked."""
    from backend.tests.model_fixture import write_model

    case, model = Case(reviewers, monkeypatch), "job_known_by_folder"
    directory, folder = store.v2_dir(case.project), model_binding.folder(case.project, model)

    def evaluated(missed):
        with store.transaction(case.project) as state:
            state["jobs"][model]["frozenResults"] = dict(
                {evaluation_orientation.READ: True}, split="test", usedForSelection=False,
                confusion=dict(labels=["NG", "OK"], cells=[[30 - missed, missed], [0, 30]]))

    photos = json.dumps([dict(file="good/a.png", split="train", label="good", sha256="a" * 64)]).encode()
    frozen = directory / "family-inputs" / ("anomaly-v2-" + hashlib.sha256(photos).hexdigest())
    frozen.mkdir(parents=True)
    (frozen / "photos.json").write_bytes(photos)
    write_model(folder, "anomaly", paths=[str(frozen.resolve() / "good/a.png")])
    with store.transaction(case.project) as state:
        store.add_job(state, model, "training", last_state="done")
        state.update(activeModelId=model, designationHistory=[dict(stand.DESIGNATED, modelId=model)])
    with_measured_files(case.project, model)
    evaluated(missed=0)
    stand_in(monkeypatch, model_pass)
    case.run = upload(case.api, case.base, ["part.png"], model=model)
    terminal(case.api, case.run)
    rule = field_evidence.configuration(model, dict(
        independentDefects=30, independentMisses=0, missRateUpper95=None, threshold=.8, reason="miss_bound_exceeded"),
        store.metadata(case.project)[0])
    case.record(lambda row: row.update(
        fieldAssignment=drawn(key=rule["key"], config=rule, wouldPass=True, automaticPass=True)))
    with decision_records.connection(directory) as db:
        db.execute("insert or replace into mes.field_summary(key,body) values(?,?)", (rule["key"], json.dumps(
            dict(field_evidence.empty(), caught=field_evidence.needed(0, 0, rule["target"])))))
    seen = SimpleNamespace(id=case.id, root=case.root,
                           project=dict(id=case.project["id"], task="anomaly", project_dir=case.project["project_dir"]))
    assert followed_copy(seen) == PASS
    evaluated(missed=1)
    assert followed_copy(seen) == REVIEW
    evaluated(missed=0)
    assert followed_copy(seen) == PASS
    (frozen / "photos.json").write_bytes(b"[]")
    assert followed_copy(seen) == REVIEW


def test_a_stored_evaluation_without_the_record_of_upright_reading_lets_nothing_pass(reviewers, monkeypatch):
    """The same evaluation of a whole-photo classification model, with and without the record that it read the photos
    upright, as inspection does (``evaluation_orientation``). Without it nothing says that it measured the pictures that
    inspection judges, so the pass stands only while the record is there."""
    from backend.tests.test_operating_model import stand_in_weights

    case, model = Case(reviewers, monkeypatch), "job_read_upright"

    def evaluated(**record):
        with store.transaction(case.project) as state:
            state["jobs"][model]["frozenResults"] = dict(
                record, split="test", usedForSelection=False, confusion=dict(labels=["NG", "OK"], cells=[[30, 0], [0, 30]]))

    stand_in_weights(case.project, model)
    with store.transaction(case.project) as state:
        store.add_job(state, model, "training", last_state="done", inputPixels="upright")
        state.update(activeModelId=model, designationHistory=[dict(stand.DESIGNATED, modelId=model)])
    with_measured_files(case.project, model)
    evaluated(**{evaluation_orientation.READ: True})
    stand_in(monkeypatch, model_pass)
    case.run = upload(case.api, case.base, ["part.png"], model=model)
    terminal(case.api, case.run)
    assert case.project["task"] == "classification"
    assert followed_copy(case) == PASS
    evaluated()
    assert followed_copy(case) == REVIEW
    evaluated(**{evaluation_orientation.READ: True})
    assert followed_copy(case) == PASS
    with store.transaction(case.project) as state:
        del state["jobs"][model]["inputPixels"]
    assert followed_copy(case) == REVIEW


@pytest.mark.parametrize("word,shown", [("OK", REVIEW), ("NG", "불합격")])
def test_a_line_photo_not_proven_to_show_its_part_is_a_pass_nowhere(word, shown, reviewers, line, monkeypatch):
    """The device could not prove the capture. A person cannot tell from the photo either: their pass stays their
    opinion in the history, and every exit says re-check. Their reject is a reject everywhere."""
    api, _, base, project = reviewers
    confirm, _ = line
    receiver = Receiver(monkeypatch, project)
    with decision_records.connection(receiver.directory) as db:
        now = datetime.now(timezone.utc).isoformat()
        db.execute("""update mes.decisions set at=?,body=json_set(body,'$.capture','unproven','$.verdict','재검',
                      '$.reasons',json_array('capture_unproven'),'$.time',?) where id='line-pass'""", (now, now))
        db.execute("delete from mes.outbox")
    api.put(confirm, json=dict(verdict=word, revision=0, visibleMs=600, **(STATED if word == "OK" else {}))).raise_for_status()
    with decision_records.connection(receiver.directory) as db:
        kept = json.loads(db.execute("select body from mes.decisions where id='line-pass'").fetchone()[0])
    assert kept["humanVerdict"] == word and kept["overrideHistory"][-1]["decision"] == word
    reason = ["capture_unproven"] if word == "OK" else kept["reasons"]
    row, = [r for r in api.get(base + "/decisions").raise_for_status().json()["items"] if r["decisionId"] == "line-pass"]
    assert (row["verdict"], row["reasons"], row.get("handoutStop")) == (shown, reason, None)
    for verdict in (PASS, REVIEW, "불합격"):
        page = api.get(base + "/decision-search", params=dict(verdict=verdict)).raise_for_status().json()["items"]
        assert any(r["decisionId"] == "line-pass" for r in page) == (verdict == shown)
    case = SimpleNamespace(api=api)
    assert _csv(case, base + "/decisions?format=csv", ("판정 번호", "line-pass"))["판정"] == shown
    while receiver.queued():
        receiver.deliver(due=True)
    assert {n["verdict"] for n in receiver.sent if n.get("decisionId") == "line-pass" and "verdict" in n} == {shown}
    day = trends(api, base)
    assert day["passed"] == 0
    assert (day["pending"], day["failed"]) == ((1, 0) if word == "OK" else (0, 1))
    counted = today(api, base)
    assert (counted["passed"], counted["waiting"], counted["failed"]) == ((0, 1, 0) if word == "OK" else (0, 0, 1))


def _good_on_an_unproven_photo(reviewers, line, monkeypatch, **more):
    """The line record, as ``verdicts.capture_unproven`` finds it, after a person said good on it."""
    api, _, base, project = reviewers
    receiver = Receiver(monkeypatch, project)
    with decision_records.connection(receiver.directory) as db:
        row = json.loads(db.execute("select body from mes.decisions where id='line-pass'").fetchone()[0])
        row.update(verdict=REVIEW, reasons=["capture_unproven"], time=datetime.now(timezone.utc).isoformat(),
                   **{verdicts.CAPTURE_FIELD: "unproven"}, **more)
        assert verdicts.capture_unproven(row)
        for key in ("initialVerdict", "initialReasons"):
            row.pop(key, None)
        db.execute("delete from mes.outbox")
        decision_records.save(db, row)
    api.put(line[0], json=GOOD | dict(revision=0)).raise_for_status()
    return SimpleNamespace(api=api, base=base, project=project, receiver=receiver, directory=receiver.directory, send=line[1])


def _entries(rows):
    """The history entries of the record in what left the server, and every word in them that says pass."""
    history = [entry for row in rows for entry in row.get("overrideHistory") or []]
    assert history
    return [entry for entry in history if entry.get("decision") == "OK" or (entry.get("act") or {}).get("verdict") == "OK"]


def _of_record(rows):
    return [row for row in rows if row.get("decisionId") == "line-pass"]


def _list_rows(case):
    return _of_record(case.api.get(case.base + "/decisions").raise_for_status().json()["items"])


def _search_rows(case):
    return _of_record(case.api.get(case.base + "/decision-search", params=dict(verdict=REVIEW)).raise_for_status().json()["items"])


def _exported_rows(case):
    text = case.api.get(case.base + "/decisions?format=jsonl").raise_for_status().text
    return _of_record([json.loads(row) for row in text.splitlines()])


def _file_rows(case):
    row = _csv(case, case.base + "/decisions?format=csv", ("판정 번호", "line-pass"))
    return [dict(humanVerdict=None, verdict=row["판정"], overrideHistory=json.loads(row["판정 변경 이력"]))]


def _notice_rows(case):
    """Every decision notice is made by ``_published``; that of a line record says nothing about people, not even an opinion
    (``decision_records.for_line``)."""
    while case.receiver.queued():
        case.receiver.deliver(due=True)
    return [n for n in _of_record(case.receiver.sent) if "verdict" in n]


@pytest.mark.parametrize("rows", (_list_rows, _search_rows, _exported_rows, _file_rows, _notice_rows))
def test_a_good_on_a_photo_not_proven_to_show_its_part_leaves_as_an_opinion(rows, reviewers, line, monkeypatch):
    """No verdict of a person, no history entry that says pass; the entry says ``opinion: "OK"``. The ledger keeps the
    act as it was given."""
    case = _good_on_an_unproven_photo(reviewers, line, monkeypatch)
    left = rows(case)
    assert left and all(row["verdict"] == REVIEW and row.get("humanVerdict") is None for row in left)
    if rows is _notice_rows:
        assert not any({"overrideHistory", "humanVerdict"} & set(row) for row in left)
    else:
        assert _entries(left[-1:]) == [] and left[-1]["overrideHistory"][-1]["opinion"] == "OK"
    with decision_records.connection(case.directory) as db:
        kept = json.loads(db.execute("select body from mes.decisions where id='line-pass'").fetchone()[0])
    assert kept["humanVerdict"] == "OK" and kept["overrideHistory"][-1]["decision"] == "OK"
    assert kept["overrideHistory"][-1]["act"]["verdict"] == "OK"


def test_a_good_on_a_photo_not_proven_to_show_its_part_is_the_lines_answer_nowhere(reviewers, line, monkeypatch):
    case = _good_on_an_unproven_photo(reviewers, line, monkeypatch)
    answer = case.send().raise_for_status().json()
    assert answer["verdict"] == REVIEW and answer.get("humanVerdict") is None


def _confirmed_today(case):
    day = datetime.now(timezone.utc)
    span = dict(start=(day - timedelta(hours=1)).isoformat(), end=(day + timedelta(hours=1)).isoformat())
    counts = case.api.get(case.base + "/decision-summary", params=span).raise_for_status().json()
    assert counts["inspected"] == 1
    return counts["confirmed"]


def _trend_counts(case):
    case.api.get(case.base + "/operation-trends?days=7").raise_for_status()
    with decision_records.connection(case.directory) as db:
        return db.execute("select coalesce(sum(held_ok),0)+coalesce(sum(pass),0) from mes.trend_totals").fetchone()[0]


def _change_watch_counts(case):
    case.settings(activeModelId="model")
    days = case.api.get(case.base + "/drift?days=1").raise_for_status().json()["days"]
    assert days[-1]["volume"] == 1
    return days[-1]["failToPass"] + days[-1]["passReviewed"] + days[-1]["verdictMix"].get(PASS, 0)


def _evidence_counts(case):
    with decision_records.connection(case.directory) as db:
        key, = db.execute("select json_extract(body,'$.fieldAssignment.config.key') from mes.decisions where id='line-pass'").fetchone()
        rows = [row for row in field_evidence.assignments(db, key) if row.get("decisionId") == "line-pass"]
    assert rows
    found = field_evidence.summarize(rows)
    return found["confirmedGood"] + found["auditGood"] + found["unsampledGood"]


@pytest.mark.parametrize("count", (
    lambda case: today(case.api, case.base)["passed"], _confirmed_today, _trend_counts,
    _change_watch_counts, _evidence_counts,
), ids=("today", "confirmed today", "trends", "change watch", "field evidence"))
def test_a_good_on_a_photo_not_proven_to_show_its_part_is_counted_nowhere(count, reviewers, line, monkeypatch):
    case = _good_on_an_unproven_photo(reviewers, line, monkeypatch, modelVerdict="NG")
    case.settings = lambda **changes: Case.settings(case, **changes)
    assert count(case) == 0


def test_an_answer_on_a_record_first_answered_with_a_reject_opens_no_automatic_pass(reviewers, line, monkeypatch):
    """In this release it is a found defect or an over-detection opinion, and adds nothing to the evidence that opens
    the automatic pass."""
    api, _, _, project = reviewers
    with decision_records.connection(store.v2_dir(project)) as db:
        row = json.loads(db.execute("select body from mes.decisions where id='line-pass'").fetchone()[0])
        row.update(verdict=REJECT, initialVerdict=REJECT, reasons=["defect_found"], modelVerdict="NG")
        row["fieldAssignment"].update(stream=field_evidence.REJECTED_STREAM, wouldPass=False, automaticPass=False)
        decision_records.save(db, row)
    api.put(line[0], json=dict(revision=0, verdict="NG")).raise_for_status()
    with decision_records.connection(store.v2_dir(project)) as db:
        rows = [r for r in field_evidence.assignments(db, row["fieldAssignment"]["config"]["key"]) if r.get("decisionId") == "line-pass"]
    assert rows and field_evidence.summarize(rows)["caught"] == 0


def _stored(directory, change):
    """The ledger was put back: the record as it was, and nothing about it in memory."""
    with decision_records.connection(directory) as db:
        row = json.loads(db.execute("select body from mes.decisions where id='line-pass'").fetchone()[0])
        change(row)
        decision_records.save(db, row)
    _restart_nothing_read()


def _restart_nothing_read():
    for name in ("_dirty", "_built", "_checking", "_stale", "_open"):
        getattr(carried, name).clear()


def _old_recheck(row):
    """First answered with a reject, found defective, taken back: an earlier version stored a re-check."""
    now = datetime.now(timezone.utc).isoformat()
    row.update(time=now, verdict=REVIEW, reasons=["REVIEW"], humanVerdict=None, initialVerdict=REJECT,
               initialReasons=["defect_found"], modelVerdict="NG", overrideHistory=[
                   dict(revision=1, actor="first", decision="NG", previous=None, at=now, act=dict(kind="decide", verdict="NG")),
                   dict(revision=2, actor="first", decision=None, previous="NG", at=now, act=dict(kind="undo", target=1))])


def _read(api, base, send):
    """What every reader of the stored verdict says of the one line record of today."""
    counted, day = today(api, base), trends(api, base)
    found = [verdict for verdict in (PASS, REVIEW, REJECT) if _of_record(api.get(
        base + "/decision-search", params=dict(verdict=verdict)).raise_for_status().json()["items"])]
    return dict(today=(counted["passed"], counted["waiting"], counted["failed"]),
                trends=(day["passed"], day["pending"], day["failed"]), search=found, line=send().json()["verdict"],
                list=_of_record(api.get(base + "/decisions").raise_for_status().json()["items"])[0]["verdict"])


REJECTED = dict(today=(0, 0, 1), trends=(0, 0, 1), search=[REJECT], line=REJECT, list=REJECT)


@pytest.mark.parametrize("start", ("restored at the same version", "no inspections", "the check was interrupted", "the check failed"))
def test_nothing_reads_a_line_record_before_it_is_compared(start, reviewers, line, monkeypatch):
    api, _, base, project = reviewers
    if start == "no inspections" and inspection.home(project).exists():
        shutil.rmtree(inspection.home(project))
    _stored(store.v2_dir(project), _old_recheck)
    if start == "the check was interrupted":
        with decision_records.connection(store.v2_dir(project)) as db:
            db.execute("update mes.carry_index set version=?", (carried.VERSION - 1,))
        carried.start_check(project, stop=lambda: True, wait=30)
    elif start == "the check failed":
        rebuild = carried.rebuild
        monkeypatch.setattr(carried, "rebuild", lambda *a, **k: (_ for _ in ()).throw(sqlite3.OperationalError("busy")))
        with pytest.raises(sqlite3.OperationalError):   # the start of the project is told
            carried.start_check(project, wait=30)
        day = datetime.now(timezone.utc)
        for path in ("/decisions", "/decision-search", "/operation-trends", "/decision-summary?" + urlencode(
                dict(start=(day - timedelta(hours=1)).isoformat(), end=(day + timedelta(hours=1)).isoformat()))):
            refused = api.get(base + path)
            assert (refused.status_code, refused.json()["code"]) == (503, "record_file_in_use"), refused.text
        assert line[1]().status_code == 503
        monkeypatch.setattr(carried, "rebuild", rebuild)
        time.sleep(max(0, carried._failed[carried._key(project)][0] - time.monotonic()))   # when it is tried again
    assert _read(api, base, line[1]) == REJECTED


@pytest.mark.parametrize("first,verdict", ((REJECT, REJECT), (REVIEW, PASS), (None, REVIEW)), ids=("reject", "re-check", "unknown"))
def test_a_record_without_its_first_answer_is_compared_with_the_answer_kept_for_the_request(first, verdict, reviewers, line):
    """An earlier person's good left it a pass, and the record does not say what the line had been told. The answer kept
    for the request does; without it the record is no pass and no favourable evidence, and it is marked."""
    api, _, base, project = reviewers

    def forgotten(row):
        now = datetime.now(timezone.utc).isoformat()
        row.update(time=now, verdict=PASS, reasons=["operator_decision"], humanVerdict="OK", modelVerdict="NG",
                   overrideHistory=[dict(revision=1, actor="first", decision="OK", previous=None, at=now)])
        for key in ("initialVerdict", "initialReasons", "initialCarriedDecision", "legacyState"):
            row.pop(key, None)

    directory = store.v2_dir(project)
    with decision_records.connection(directory) as db:
        key, raw = db.execute("select key,decision from mes.line_requests where json_extract(decision,'$.decisionId')='line-pass'").fetchone()
        if first is None:
            db.execute("delete from mes.line_requests where key=?", (key,))
        else:
            db.execute("update mes.line_requests set decision=? where key=?",
                       (json.dumps(dict(json.loads(raw), verdict=first, reasons=["REVIEW" if first == REVIEW else "defect_found"])), key))
    _stored(directory, forgotten)
    row, = _of_record(api.get(base + "/decisions").raise_for_status().json()["items"])
    assert row["verdict"] == verdict
    counted = today(api, base)
    assert (counted["passed"], counted["waiting"], counted["failed"]) == (int(verdict == PASS), int(verdict == REVIEW), int(verdict == REJECT))
    with decision_records.connection(directory) as db:
        kept = json.loads(db.execute("select body from mes.decisions where id='line-pass'").fetchone()[0])
        marked = db.execute("select count(*) from mes.legacy_held where id='line-pass'").fetchone()[0]
    assert marked == int(first is None) and bool(kept.get("firstAnswerUnknown")) == (first is None)
    if first is None:
        assert row["reasons"] == ["first_answer_unknown"] and "처음 답한 판정" in row["reasonDetails"][0]["message"]
        assert kept["fieldAssignment"]["excluded"] is True
        # A person's later good does not make it a pass either, and the mark stays over another start.
        api.put(line[0], json=GOOD | dict(revision=1)).raise_for_status()
        _restart_nothing_read()
        again, = _of_record(api.get(base + "/decisions").raise_for_status().json()["items"])
        assert again["verdict"] == REVIEW
    else:
        assert kept["initialVerdict"] == first


def test_a_person_rejecting_the_same_picture_on_the_line_takes_a_persons_pass_back(reviewers, line, monkeypatch):
    """The sequence of the review: a person passes the photo of a folder inspection; the line shows the same picture and
    answers reject; one finds the defect, another disputes it, and a manager settles it as a defect and changes their
    own answer to good. The defect opinion still counts: the photo waits for a person and is copied as a re-check."""
    api, other, base, project = reviewers
    case = Case(reviewers, monkeypatch).by_person()
    with decision_records.connection(store.v2_dir(project)) as db:
        pixels, = db.execute("select pixels from mes.photo_decisions where run=?", (run_id(case.run),)).fetchone()
        row = json.loads(db.execute("select body from mes.decisions where id='line-pass'").fetchone()[0])
        row.update(verdict=REJECT, reasons=["defect_found"], modelVerdict="NG", initialVerdict=REJECT, initialReasons=["defect_found"])
        db.execute("update mes.line_words set pixels=? where id='line-pass'", (pixels,))
        decision_records.save(db, row)
    settlement = line[0].replace("/confirmation", "/settlement")
    other.put(line[0], json=dict(revision=0, verdict="NG")).raise_for_status()
    assert carried.idle(30)
    api.put(line[0], json=dict(revision=1, verdict=None)).raise_for_status()
    api.put(settlement, json=dict(revision=2, verdict="NG", reason="불량 확인")).raise_for_status()
    api.put(line[0], json=GOOD | dict(revision=3)).raise_for_status()
    assert carried.idle(30)
    with decision_records.connection(store.v2_dir(project)) as db:
        kept = json.loads(db.execute("select body from mes.decisions where id='line-pass'").fetchone()[0])
        word, = db.execute("select word from mes.line_words where id='line-pass'").fetchone()
    assert opinions.defect_opinion_stands(kept, {}) and word == "reject"
    photo, = api.get(case.run + "/photos").raise_for_status().json()["items"]
    assert photo["decision"] is None and photo["needsReview"] and photo["returnedFor"] == "conflicting_decisions"
    assert sorted_folder(case) == REVIEW and live_folder(case) == REVIEW


# What people did with a line record whose first answer was a reject, as ``(who, what)``; and what it then says about
# the same picture elsewhere (``carried.line_word``).
REJECTED_FIRST = {
    "nobody answered": ([], None),
    "defect": ([("first", DEFECT)], "reject"),
    "good": ([("first", GOOD)], None),
    "defect and good": ([("first", DEFECT), ("second", GOOD)], "reject"),
    "good and defect": ([("first", GOOD), ("second", DEFECT)], "reject"),
    "defect, taken back by its author": ([("first", DEFECT), ("first", TAKEN_BACK)], "review"),
    # Taking back a good is another event than taking back a defect: it leaves no question about the picture.
    "good, taken back by its author": ([("first", GOOD), ("first", TAKEN_BACK)], None),
    "defect and good, the good taken back": ([("first", DEFECT), ("second", GOOD), ("second", TAKEN_BACK)], "reject"),
    "good and defect, the defect taken back": ([("first", GOOD), ("second", DEFECT), ("second", TAKEN_BACK)], "review"),
    "defect, settled as good": ([("second", DEFECT), ("first", TAKEN_BACK), ("settle", "OK")], "reject"),
    "defect, settled as good by its author": ([("first", DEFECT), ("second", TAKEN_BACK), ("settle", "OK")], None),
}


@pytest.mark.parametrize("state", REJECTED_FIRST)
def test_a_line_record_first_answered_with_a_reject_is_a_reject_at_every_exit(state, reviewers, line, monkeypatch):
    """The part went to the reject side with the first answer. A good opinion, two of them, a settlement or an undo
    change what people say, never the verdict: a resend that answered anything else would let a rejected part go."""
    api, other, base, project = reviewers
    confirm, send = line
    receiver, case = Receiver(monkeypatch, project), SimpleNamespace(api=api)
    with decision_records.connection(receiver.directory) as db:
        now = datetime.now(timezone.utc).isoformat()
        row = json.loads(db.execute("select body from mes.decisions where id='line-pass'").fetchone()[0])
        row.update(time=now, verdict=REJECT, reasons=["defect_found"], modelVerdict="NG")
        row.pop("initialVerdict", None), row.pop("initialReasons", None)
        db.execute("delete from mes.outbox")
        decision_records.save(db, row)
    acts, word = REJECTED_FIRST[state]
    for revision, (who, what) in enumerate(acts):
        if who == "settle":
            answer = settled_line(api, confirm, revision, what)
        else:
            answer = dict(first=api, second=other)[who].put(confirm, json=dict(revision=revision, **what))
        assert answer.status_code == 200, answer.text
        assert answer.json()["verdict"] == REJECT
    resent = send().raise_for_status().json()
    assert resent["verdict"] == REJECT
    listed, = [r for r in api.get(base + "/decisions").raise_for_status().json()["items"] if r["decisionId"] == "line-pass"]
    assert listed["verdict"] == REJECT and listed.get("handoutStop") is None and listed["humanVerdict"] in (None, "NG")
    assert not {"second_check_pending", "disputed", "undone", "settlement_open"} & set(listed["reasons"])
    for verdict in (PASS, REVIEW, REJECT):
        page = api.get(base + "/decision-search", params=dict(verdict=verdict)).raise_for_status().json()["items"]
        assert any(r["decisionId"] == "line-pass" for r in page) == (verdict == REJECT)
    assert _csv(case, base + "/decisions?format=csv", ("판정 번호", "line-pass"))["판정"] == REJECT
    while receiver.queued():
        receiver.deliver(due=True)
    assert {n["verdict"] for n in receiver.sent if n.get("decisionId") == "line-pass" and "verdict" in n} == {REJECT}
    day, counted = trends(api, base), today(api, base)
    assert (day["passed"], day["pending"], day["failed"]) == (0, 0, 1)
    assert (counted["inspected"], counted["passed"], counted["waiting"], counted["failed"]) == (1, 0, 0, 1)
    with decision_records.connection(receiver.directory) as db:
        kept = json.loads(db.execute("select body from mes.decisions where id='line-pass'").fetchone()[0])
        found = db.execute("select word from mes.line_words where id='line-pass'").fetchone()
    assert len(kept["overrideHistory"]) == len(acts) and kept["initialVerdict" if acts else "verdict"] == REJECT
    assert (found[0] if found else None) == word


def test_the_hold_the_defects_and_the_dispute_are_three_answers(reviewers, monkeypatch):
    """V5. A finds a defect, B says good, the manager settles as good: nothing holds the pass at an exit and no defect
    opinion counts, but the disagreement stays on record. Nobody is asked to settle the same thing again."""
    case = Case(reviewers, monkeypatch)
    case.expected = (PASS, PASS, None)
    case.run = upload(case.api, case.base, ["part.png"])
    case.summary = terminal(case.api, case.run)
    stand.decide(case.other, case.run, case.summary, 1, "NG", 0, override=True).raise_for_status()
    with monkeypatch.context() as person:
        person.setattr(inspection, "actor", lambda request: "third")
        disputed = stand.decide(case.api, case.run, case.summary, 1, "OK", 1, override=True, visibleMs=600).raise_for_status().json()
    assert disputed["settlement"] == dict(canSettle=True, toSettle=True, rejects=1, last=None)
    settle = lambda revision, verdict="OK": case.api.post(case.run + "/photos/1/settlement", json=dict(  # noqa: E731
        decision=verdict, reason="규격 안의 흠집", revision=revision, policyRevision=case.summary["policyRevision"]))
    assert settle(2).json()["code"] == "photo_not_shown"   # V12: who settles as good has opened the photo
    stand.look(case.api, case.run, 1)
    settled = settle(2).raise_for_status().json()
    assert settled["decision"] == "OK" and not settled["needsReview"]
    assert {exit.__name__: exit(case) for exit in HANDING_OUT} == {exit.__name__: PASS for exit in HANDING_OUT}   # the hold
    with decision_records.connection(store.v2_dir(case.project)) as db:
        record = json.loads(db.execute("select body from mes.decisions where id=?", (case.id,)).fetchone()[0])
    said = opinions.reading(record, store.metadata(case.project)[0])
    assert not said.defect_counts and [o.opinion for o in said.opinions] == ["NG", "OK", "OK"]                    # the defects
    last = dict(decision="OK", reason="규격 안의 흠집", by="admin", at=settled["reviewedAt"], disputedSince=False,
                canUndo=True)
    row, = case.api.get(case.run + "/photos").raise_for_status().json()["items"]
    assert row["settlement"] == dict(canSettle=True, toSettle=False, rejects=1, last=last)                                 # the dispute
    # Only a manager is told. The first person says defect again: asked again, with the last settlement beside it.
    member, = case.other.get(case.run + "/photos").raise_for_status().json()["items"]
    assert member["settlement"] is None
    stand.decide(case.other, case.run, case.summary, 1, "NG", 3, override=True).raise_for_status()
    row, = case.api.get(case.run + "/photos").raise_for_status().json()["items"]
    assert row["decision"] == "NG" and row["settlement"] == dict(
        canSettle=True, toSettle=True, rejects=1, last=dict(last, disputedSince=True, canUndo=False))


def test_a_reject_over_a_pass_can_be_settled_like_a_pass_over_a_reject(reviewers, monkeypatch):
    """V3. The order of the two opinions does not decide whether a manager may settle them."""
    case = Case(reviewers, monkeypatch).by_person()
    settle = lambda revision: case.api.post(case.run + "/photos/1/settlement", json=dict(  # noqa: E731
        decision="NG", reason="찍힘 확인", revision=revision, policyRevision=case.summary["policyRevision"]))
    assert settle(1).json()["code"] == "nothing_to_settle"
    stand.decide(case.other, case.run, case.summary, 1, "NG", 1, override=True).raise_for_status()
    row = settle(2).raise_for_status().json()
    assert row["decision"] == "NG" and row["settlement"]["last"]["decision"] == "NG" and not row["settlement"]["toSettle"]


@pytest.mark.parametrize("first", ("the model's pass", "a person's pass"))
def test_a_region_confirmed_as_a_defect_takes_the_copy_back_and_is_one_found_defect(first, reviewers, monkeypatch):
    """V4. The copy a watch made leaves the pass folder, the same picture is held elsewhere, and the record has one
    found defect, that is no evidence in favour of the model."""
    made = Case(reviewers, monkeypatch)
    case = made.automatic_with_region() if first == "the model's pass" else made.by_person_with_region()
    taken = []
    monkeypatch.setattr(carried.live_copies, "take_back", lambda *args, **kwargs: taken.append(args[3:5]) or False)
    row = answer_region(case, case.other, "confirm")
    assert row["needsReview"] and row["decision"] is None and row["returnedFor"] == "region_defect"
    assert (1, "region_decision_changed") in taken
    answer_region(case, case.other, "confirm")   # said twice
    answer_region(case, case.api, "dismiss")     # by somebody else

    def state():
        with decision_records.connection(store.v2_dir(case.project)) as db:
            record = json.loads(db.execute("select body from mes.decisions where id=?", (case.id,)).fetchone()[0])
            index = db.execute("""select d.decision, (select 1 from mes.photo_disputes x where x.run=d.run and x.pid=d.pid)
                                  from mes.photo_decisions d where d.run=?""", (run_id(case.run),)).fetchall()
        return opinions.reading(record, store.metadata(case.project)[0]), [tuple(entry) for entry in index], record

    said, index, record = state()
    assert [(o.person, o.act) for o in said.counting] == [("member", "region")] and not said.undisputed_defect
    assert index == [("NG", 1)] and record["verdict"] == REVIEW
    # A restart that reads everything again says the same, also from the file of an earlier version.
    with inspection.connection(case.root) as db:
        db.execute("alter table region_decisions drop column place")
        db.commit()
    with decision_records.connection(store.v2_dir(case.project)) as db:
        body = json.loads(db.execute("select body from mes.decisions where id=?", (case.id,)).fetchone()[0])
        body.pop("regionHistory")
        db.execute("update mes.decisions set body=? where id=?", (json.dumps(body), case.id))
        db.execute("delete from mes.carry_index")
    carried._built.discard(carried._key(case.project))
    carried.ensure(case.project)
    said, index, record = state()
    assert [(o.person, o.act) for o in said.counting] == [("member", "region")] and index == [("NG", 1)]
    assert record["verdict"] == REVIEW and len(record["regionHistory"]) == 3
    # Only its author takes it back. No pass stands again with that, the model's or a person's (C2).
    row = answer_region(case, case.other, "dismiss")
    assert (row["decision"], row["needsReview"], row["returnedFor"]) == (None, True, "decision_undone")
    assert not state()[0].defect_counts


@pytest.mark.parametrize("answer", ("confirm", "dismiss"))
@pytest.mark.parametrize("state", ("model pass", "own pass", "pass held", "reject", "re-check"))
def test_the_card_of_a_region_says_whether_the_answer_ends_the_pass(state, answer, reviewers, monkeypatch):
    """Rule 13. A region confirmed as a defect ends a pass; any other region answer leaves the verdict as it is."""
    made = Case(reviewers, monkeypatch)
    case = made.automatic_with_region() if state in ("model pass", "pass held") else made.by_person_with_region()
    if state == "pass held":
        hold(case.project)
    elif state == "reject":
        stand.decide(case.api, case.run, case.summary, 1, "NG", 1, override=True).raise_for_status()
    elif state == "re-check":
        _undo(case.api, case, 1)

    def shown():
        row, = case.api.get(case.run + "/photos").raise_for_status().json()["items"]
        return row, "REVIEW" if row["needsReview"] else row["decision"] or row["verdict"]

    row, before = shown()
    assert before == {"model pass": "OK", "own pass": "OK", "reject": "NG"}.get(state, "REVIEW"), row
    card = approval_card(case, "review_region", None, index=0, decision=answer,
                         evidenceHash=row["regionDecisions"][0]["evidenceHash"])
    answer_region(case, case.api, answer)
    after = shown()[1]
    assert card["region"]["endsPass"] == (before == "OK" and after != "OK") == (answer == "confirm" and before == "OK")
    assert card["region"]["endsPass"] or after == before


def test_a_region_taken_back_does_not_bring_a_pass_over_a_reject_of_the_same_picture(reviewers, monkeypatch):
    """Rule 6 for a region answer: it brings no pass back, whatever was said since."""
    case = Case(reviewers, monkeypatch).by_person_with_region()
    answer_region(case, case.other, "confirm")
    rejected_elsewhere(case)
    row = answer_region(case, case.other, "dismiss")
    assert row["needsReview"] and row["decision"] is None and row["returnedFor"] == "decision_undone"


def test_a_queued_notice_tells_its_number_and_waits_as_long_as_it_is_told(reviewers, monkeypatch):
    """What the acknowledgement of a line answer builds on: the number of the notice and its delay, in one write."""
    directory = store.v2_dir(reviewers[3])
    with decision_records.connection(directory) as db:
        assert decision_records.queue_notice(db, "one", "{}") is None   # nobody receives
    Receiver(monkeypatch, reviewers[3])
    with decision_records.connection(directory) as db:
        db.execute("delete from mes.outbox")
        first = decision_records.queue_notice(db, "one", "{}")
        second = decision_records.queue_notice(db, "one", "{}", after=60)
        rows = {row[0]: row[1:] for row in db.execute("select id,due,revision from mes.outbox")}
    assert set(rows) == {first, second} and rows[first][0] == 0 and 50 < rows[second][0] - time.time() <= 60
    assert rows[first][1] < rows[second][1]


# ---------------------------------------------------------------- V8: one place asks whether a stored pass may leave

LATER = "pass_rule_changed"   # what the condition of a later branch answers here


def line_notice(case):
    """The notice of a line's own pass."""
    case.receiver.sent.clear()
    with decision_records.connection(case.receiver.directory) as db:
        db.execute("delete from mes.outbox")
    decision_records.announce(case.receiver.directory, "line-pass")
    case.receiver.deliver()
    sent, = _of_record(case.receiver.sent)
    return sent["verdict"]


def line_list(case):
    row, = _list_rows(case)
    return row["verdict"], _stop(row)


def line_card(case):
    """The card the assistant shows before a reject of the record: the verdict that is to change, as it is now."""
    from backend.assistant.decision_preview import decision_preview

    app = case.api.app
    user = next(user for user in app.state.accounts.users() if user["username"] == "admin")
    card = decision_preview(app.state.core, user, "confirm_line", dict(
        project_id=case.base.rsplit("/", 1)[1], decision_id="line-pass", revision=0, verdict="NG"))["review"]
    assert (card["outcome"], card.get("recordedVerdict")) == (dict(verdict="NG", secondCheck=None),
                                                              "OK" if card["standing"] == "REVIEW" else None), card
    return {"OK": PASS, "NG": REJECT, "REVIEW": REVIEW}[card["standing"]]


def line_answer(case):
    """A new request that the model passes by itself."""
    return case.new_answer()


def _row(answer):
    row = answer.raise_for_status().json()
    if stop := _stop(row):
        assert row["reasons"] == [stop] and [detail["code"] for detail in row["reasonDetails"]] == [stop], row
    return row["verdict"], _stop(row), row.get("recordedVerdict")


def line_decision(case):
    """A person confirms the pass: the answer they read is the row of the list."""
    row, = _list_rows(case)
    revision = len(row["overrideHistory"])
    if row["humanVerdict"] == "OK" and _stop(row) != "drift_hold":   # said once; what was refused can be said again
        case.api.put(case.confirm, json=DEFECT | dict(revision=revision)).raise_for_status()
        revision += 1
    answer = case.api.put(case.confirm, json=GOOD | dict(revision=revision))
    assert _row(answer)[:2] == line_list(case)
    return _row(answer)[0]


def line_resend(case):
    answer = case.send()
    return answer.json()["verdict"] if answer.is_success else REVIEW   # refused: no pass left


def omitted_from_backup(case):
    """Only a still-valid automatic pass may be omitted from a backup."""
    from backend.api.v2 import line_originals

    return case.digest in line_originals.left_out(store.v2_dir(case.project))


def line_example(case):
    """A line photo a person passed, as an example of a good part: ``PASS`` while it can be proposed as a label."""
    answer = case.api.post(case.base + "/field/candidates", json=dict(decisionId=case.id, decisionRevision=1, flagged=True))
    if answer.status_code == 409 and answer.json()["code"] == "line_not_confirmed":
        return REVIEW
    assert answer.raise_for_status().json()["proposedLabel"] == "OK"
    return PASS


def _ask_field(case, path, codes, body):
    """What field learning answers for the photo of the case: the answer, or None when it is refused as no pass now."""
    answer = case.api.post(case.base + "/field/" + path, json=body)
    if answer.status_code == 409:
        assert answer.json()["code"] in codes, answer.text
        assert answer.json()["code"] != "pass_stopped" or answer.json()["details"] == {"staleDecisionId": case.id}
        return None
    return answer.raise_for_status().json()


def _revision(case):
    row, = case.api.get(case.run + "/photos").raise_for_status().json()["items"]
    return row["decisionRevision"]


def photo_example(case):
    """An inspected photo as an example to learn from: the label that is proposed for it."""
    sent = _ask_field(case, "candidates", {"pass_stopped", "second_check_pending"},
                      dict(decisionId=case.id, decisionRevision=_revision(case), flagged=True))
    return WORDS[sent["proposedLabel"]] if sent else REVIEW


def photo_truth(case):
    """An inspected photo that a person passed, as a truth of the frozen evaluation. A photo that was sent back has no
    decision of a person any more (``invalid_holdout``)."""
    frozen = _ask_field(case, "holdout", {"pass_stopped", "second_check_pending", "invalid_holdout"},
                        dict(decisionIds=[case.id], decisionRevisions={case.id: _revision(case)}))
    assert frozen in (None, {"count": 1})
    return PASS if frozen else REVIEW


def kept_truth(case):
    """What the photo that was frozen as a pass counts as now."""
    kept = case.api.get(case.base + "/field").raise_for_status().json()["holdout"]
    found = kept["count"], kept["byDecision"], kept["unverified"], kept["changedSinceFreeze"]
    words = {PASS: (1, {"OK": 1}, 0, 0), REVIEW: (1, {}, 1, 0), REJECT: (1, {"NG": 1}, 0, 1)}
    assert found in words.values(), found
    return next(word for word, counts in words.items() if counts == found)


def proposed_label(case):
    """The good label that was proposed for the photo while its pass stood: every page offers it and the totals count it, or
    neither does. A proposal is a good or nothing, so a reject given since reads like a wait here."""
    shown = [photo for photo in case.api.get(case.base + "/photos").raise_for_status().json()["items"]
             if photo.get("labelSource") == "field"]
    listed = case.api.get(case.base + "/photos?fieldPending=true").raise_for_status().json()["items"]
    totals = case.api.get(case.base + "/field").raise_for_status().json()
    assert len(shown) == 1, shown   # the photo stays in the project whatever its proposal is worth
    found = shown[0]["pendingLabel"] is not None, len(listed), sum(totals["byDecision"].values())
    words = {PASS: (True, 1, 1), REVIEW: (False, 0, 0)}
    assert found in words.values(), found
    assert [photo["pendingLabel"] for photo in listed] == [shown[0]["pendingLabel"]] * len(listed)
    return PASS if found == words[PASS] else REVIEW


def change_answer(case, row):
    """The answer to a decision, an undo or a region answer is the row of the list."""
    listed, = case.api.get(case.run + "/photos").raise_for_status().json()["items"]
    words = ("verdict", "decision", "recordedVerdict", "handoutStop", "needsReview")
    assert {key: row.get(key) for key in words} == {key: listed.get(key) for key in words}
    return _one_word(row, _stop(row), _then(case, case.state), _own(case)), _stop(row)


def approval_card(case, tool, revision, *, who="admin", **more):
    """What the assistant shows a person before they approve a change."""
    from backend.assistant.decision_preview import decision_preview

    app = case.api.app
    user = next(user for user in app.state.accounts.users() if user["username"] == who)
    target = dict(project_id=case.base.rsplit("/", 1)[1], jid=run_id(case.run), pid=1, revision=revision,
                  policyRevision=case.api.get(case.run).json()["policyRevision"], **more)
    return decision_preview(app.state.core, user, tool, target)["review"]


ON_PHOTOS, ON_THE_LINE = (notice, sorted_folder, live_folder, followed_copy), (line_notice, line_answer, line_resend, line_decision)
# Every function of the product through which a stored pass leaves or is shown, and the exits above that go through it.
# ``test_every_way_out_has_a_row`` finds them in the code: a new one without a row here fails.
WAYS_OUT = {
    "decision_records._published": (notice, line_notice),
    "decision_records._deliver_one": (notice, line_notice),
    "decision_records._still_newest": (notice, line_notice),
    # The last corrections owed at project removal still go through the normal sender (test_notices_third_2026_12_30).
    "decision_records._corrections": (notice, line_notice),
    # What the receiver holds against the verdict of now, and how many notices a change would send: they queue or count,
    # the notice itself goes the way above (``test_notice_follow_2026_12_23.py`` has the table over the conditions).
    "notice_follow._differing": (notice, line_notice),
    "notice_follow.expected": (notice, line_notice),
    "copy_verdict.moment": (sorted_folder, live_folder),
    "inspection.watch_copy_label": (live_folder,),
    "live_copies.verdict_now": (followed_copy,),
    "live_copies._compare": (followed_copy,),
    "live_copies._asked_again": (followed_copy,),   # moves nothing: the comparison queues by it what changed since it was read
    "live_copies._correct": (followed_copy,),   # moves nothing: the list says where a file lies, and the comparison follows
    "live_copies._record": (followed_copy,),
    "live_copies._ended_together": (followed_copy,),   # moves nothing: what it answers has the files compared
    "live_copies._still_ended": (followed_copy,),   # takes files out of the pass folder only
    "live_copies._standing": (followed_copy,),
    "inspection.copy_watch_results": (live_folder,),
    "inspection._copy_label_now": (sorted_folder,),
    "inspection.sorted_copy": (sorted_folder,),
    "decision_records._stops": (decision_list, search, exported, decision_file, line_list),
    "decision_records.decision_response": (decision_list, search, exported, decision_file, line_list),
    "inspection.stopped_passes": (photo_list, photo_rows, change_answer),
    "inspection.current_verdicts": (photo_list, photo_rows, change_answer),
    "inspection.inspection_results": (photo_list, photo_rows),
    "inspection.shown_photo": (change_answer,),
    "inspection.change_decision": (change_answer,),
    "inspection._answered_region": (change_answer,),
    "inspection.csv_chunks": (inspection_file,),
    "report_tables._standing": (report,),
    # A file is compared once more when it is complete: it asks the same conditions again and gives no verdict itself.
    "leaving.Moment": (inspection_file, exported, decision_file),
    "evaluation_records.read_records": (evaluation_sheet,),
    "sheet_changes.Snapshot": (evaluation_sheet,),  # the same holds again at the count and at the save
    "runtime.Runtime": (assistant_photos, assistant_records),
    # Every sum, filter and list of photos: the same question once for all the photos that came in alike.
    "held_now._Watch": (search,),
    "held_now.model_stops": (to_confirm,),
    "held_now.files_unconfirmed": (to_confirm,),   # a warning above that list: it takes no photo out of it
    "decision_preview._from_inspection": (approval_card,),
    "decision_preview._from_line": (line_card,),
    # It hands nothing out: would a change of the settings bring a pass of the line back? The assistant asks before a card.
    "pass_stops.line_passes_return": (line_list,),
    # Nor does this: what would count as passed after an act (test_pass_releases_2026_12_25.py).
    "pass_releases.released": (photo_list, line_list),
    "line_inference.infer": (line_answer, line_resend),
    # What is lost with a project, and what a line photo is used for: a proposed label, the frozen evaluation.
    "project_removal._open_work": (removal_count,),
    "line_originals.left_out": (omitted_from_backup,),
    "field_learning._require_pass": (line_example, photo_example, photo_truth),
    "field_learning._present_truths": (kept_truth,),
    # The labels whose pass is none any more are offered to nobody (also ``test_field_label_in_force_2026_12_29.py``).
    "field_learning.out_of_force": (proposed_label,),
    "line_inference.automatic_pass_stop": (line_answer, line_resend),
    # The one step that both answers to a person take: the record as it now stands.
    "decision_records.stands_now": (line_decision,),
    # Gives no verdict: whether a good only confirms that pass (``line_inference.needs_statement``).
    "decision_records.passes_for_everybody": (line_decision,),
    "line_inference.confirm_line": (line_decision,),
    "line_inference.settle_line": (line_decision,),
}


def test_every_way_out_has_a_row():
    """Whatever sends to the receiver, writes a copy, answers a line, or asks ``pass_stops`` itself."""
    import ast
    from pathlib import Path

    backend = Path(pass_stops.__file__).parents[2]
    found = set()
    for file in [path for folder in (backend, backend / "assistant", backend / "api" / "v2") for path in folder.glob("*.py")]:
        for part in ast.parse(file.read_text(encoding="utf-8")).body:
            if not isinstance(part, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            called = {(getattr(call.func, "attr", None) or getattr(call.func, "id", None),
                       getattr(getattr(call.func, "value", None), "id", None))
                      for call in ast.walk(part) if isinstance(call, ast.Call)}
            answers = [*getattr(part, "decorator_list", ()), *filter(None, [getattr(part, "returns", None)])]
            if ({"Stops", "handout_stops", "stopped_passes", "current_verdicts", "standing_verdicts", "copy_verdict", "copy_file"}
                    & {name for name, _ in called}
                    or ("post", "webhook_transport") in called
                    or any(isinstance(node, ast.Name) and node.id in ("LineAnswer", "LineDecision", "LineConfirmed")
                           for answer in answers for node in ast.walk(answer))):
                found.add(f"{file.stem}.{part.name}")
    assert found == set(WAYS_OUT)
    named = {exit for exits in WAYS_OUT.values() for exit in exits}
    assert named == {*HANDING_OUT, *SHOWN, *ON_THE_LINE, line_list, line_card, change_answer, approval_card,
                     removal_count, line_example, photo_example, photo_truth, kept_truth, proposed_label,
                     omitted_from_backup, to_confirm} and set(HANDING_OUT) == set(ON_PHOTOS)


@pytest.fixture
def later_condition(monkeypatch):
    """The condition of a later branch: one more named entry, and nothing else."""
    asked, everything = [], frozenset((source, by) for source in (pass_stops.LINE, pass_stops.PHOTO)
                                      for by in (pass_stops.OWN, pass_stops.REPEATED, pass_stops.PERSON))

    def objects(stops, given):
        asked.append((given.source, given.by))
        return LATER

    def add():
        monkeypatch.setattr(pass_stops, "CONDITIONS", (
            *pass_stops.CONDITIONS, pass_stops.Condition("of a later branch", everything, objects)))
        return asked
    return add


@pytest.mark.parametrize("given", ("own", "person"))
def test_a_named_condition_reaches_every_exit_of_an_inspected_photo(given, reviewers, monkeypatch, later_condition):
    """One entry in the list, no change at any caller: no copy and no notice says pass, every list names the reason.
    (A pass taken over from another record is stopped by the first entry already: ``STATES``.)"""
    case = Case(reviewers, monkeypatch)
    case.automatic() if given == "own" else case.by_person()
    case.expected = (REVIEW, REVIEW, LATER)
    before = {exit.__name__: exit(case) for exit in HANDING_OUT}
    assert set(before.values()) == {PASS}, before
    asked = later_condition()
    assert {exit.__name__: exit(case) for exit in HANDING_OUT} == {exit.__name__: REVIEW for exit in HANDING_OUT}
    assert {exit.__name__: exit(case) for exit in SHOWN} == {exit.__name__: (REVIEW, LATER) for exit in SHOWN}
    assert ("photo", given) in asked


# An undo is a way out too. It brings no pass back (C2), whatever changed since; the card before it and the answer to it
# say so at once.
SINCE_THE_PASS = {
    "nothing": None,
    "a hold": lambda case: hold(case.project),
    "a hold that is released": released_hold,
    "another operating model": another_model,
    "another pass criterion": lambda case: case.settings(passRuleRevision=7),
    "another good label": lambda case: case.settings(normalRevision=99),
    "no good label": lambda case: case.settings(normalLabelRequired=True),
    "another inspection region": lambda case: case.settings(**{inspection_region.KEY: dict(
        revision=1, include=[dict(kind="rect", points=[[0, 0], [.5, .5]])], exclude=[])}),
}


def _undo(api, case, revision):
    answer = api.delete(case.run + "/photos/1/decision",
                        params=dict(revision=revision, policyRevision=api.get(case.run).json()["policyRevision"]))
    assert answer.status_code == 200, answer.text
    assert carried.idle(30)
    return answer.json()


@pytest.mark.parametrize("since", SINCE_THE_PASS)
def test_an_undo_brings_no_pass_back(since, reviewers, monkeypatch):
    """A person passes the photo, rejects it, the project changes, and the person takes the reject back."""
    case = Case(reviewers, monkeypatch).by_person()
    stand.decide(case.api, case.run, case.summary, 1, "NG", 1, override=True).raise_for_status()
    if change := SINCE_THE_PASS[since]:
        change(case)
    case.state, case.expected = "a person's pass, a reject after it taken back", (REVIEW, REVIEW, None)
    card = approval_card(case, "undo_inspection", 2)
    assert card["reviewAfterUndo"] and card["previous"] == "NG", card
    back = _undo(case.api, case, 2)
    assert back["decision"] is None and back["returnedFor"] == verdicts.UNDONE, back
    assert change_answer(case, back) == (REVIEW, None)
    assert {exit.__name__: exit(case) for exit in HANDING_OUT} == {exit.__name__: REVIEW for exit in HANDING_OUT}
    assert {exit.__name__: exit(case) for exit in SHOWN} == {exit.__name__: (REVIEW, None) for exit in SHOWN}


def test_a_pass_that_is_a_re_check_now_is_confirmed_like_any_other_photo(reviewers, monkeypatch):
    """The model's pass under a hold is a photo a person has to confirm: no override is asked for, the card of a
    reject says so, a pass is given on the review screen (R148), and a person's pass stands."""
    case = Case(reviewers, monkeypatch).automatic()
    refused = stand.decide(case.api, case.run, case.summary, 1, "OK", 0, visibleMs=600)
    assert (refused.status_code, refused.json()["code"]) == (409, "already_decided")
    hold(case.project)
    with pytest.raises(own_page.OwnPage):
        approval_card(case, "review_inspection", 0, decision="OK", override=False, closureReason=None)
    card = approval_card(case, "review_inspection", 0, decision="NG", override=False, closureReason=None)
    assert (card["previous"], card["initial"], card["recordedVerdict"]) == (None, "REVIEW", "OK"), card
    answer = stand.decide(case.api, case.run, case.summary, 1, "OK", 0, visibleMs=600)
    assert answer.status_code == 200, answer.text
    case.expected = (PASS, PASS, None)
    assert change_answer(case, answer.json()) == (PASS, None)
    assert {exit.__name__: exit(case) for exit in SHOWN} == {exit.__name__: (PASS, None) for exit in SHOWN}


def test_an_issued_report_stays_the_record_of_its_day(reviewers, monkeypatch):
    """It is not written again when a pass in it is none any more, and it says when it was issued."""
    case = Case(reviewers, monkeypatch).automatic()

    def issue():
        job = case.api.post(case.run + "/reports").raise_for_status().json()
        for _ in range(600):
            job = case.api.get(f"{case.base}/report-jobs/{job['id']}").raise_for_status().json()
            if job["state"] not in ("accepted", "running"):
                break
            time.sleep(.05)
        assert job["state"] == "completed", job
        return job

    def file(job):
        return case.api.get(job["downloadUrls"]["html"]).raise_for_status()

    first = issue()
    given = file(first)
    assert "합격 보류 · 재검 필요" not in given.text and "이 보고서를 만든 시각의 판정" in given.text
    hold(case.project)
    again = file(first)
    assert again.content == given.content
    assert again.headers["x-issued-at"] == first["issuedAt"] and "report-issued-" in again.headers["content-disposition"]
    assert case.api.get(f"{case.base}/report-jobs/{first['id']}").json() == first
    new = file(issue()).text
    assert all(words in new for words in ("합격 보류 · 재검 필요", pass_stops.RECORDED_HEADING, pass_stops.SINCE["drift_hold"]))


def test_the_undo_of_a_settlement_brings_back_the_reject_never_a_pass(reviewers, monkeypatch):
    case = Case(reviewers, monkeypatch).by_person()
    stand.decide(case.other, case.run, case.summary, 1, "NG", 1, override=True).raise_for_status()
    # Another manager settles it as good; with the author's own good that is two people, and the reject is overruled.
    settled = case.api.post(case.run + "/photos/1/settlement", json=dict(
        decision="OK", reason="부품 확인", revision=2, policyRevision=case.summary["policyRevision"]))
    assert settled.status_code == 200, settled.text
    case.expected = ("불합격", "불합격", None)
    _undo(case.api, case, 3)
    assert {exit.__name__: exit(case) for exit in HANDING_OUT} == {exit.__name__: "불합격" for exit in HANDING_OUT}
    row, = case.api.get(case.run + "/photos").raise_for_status().json()["items"]
    assert row["decision"] == "NG" and _stop(row) is None, row


def test_an_undo_brings_no_pass_of_a_line_record_back(reviewers, line, monkeypatch):
    """The same on the line: the list, a resend and the notice say re-check; what the person had said is history."""
    api, _, base, project = reviewers
    confirm, send = line
    case = SimpleNamespace(api=api, base=base, receiver=Receiver(monkeypatch, project))
    for revision, act in enumerate((GOOD, DEFECT, TAKEN_BACK)):
        answer = api.put(confirm, json=dict(revision=revision, **act))
        assert answer.status_code == 200, answer.text
    assert answer.json()["verdict"] == REVIEW and send().raise_for_status().json()["verdict"] == REVIEW
    assert line_notice(case) == REVIEW and line_list(case) == (REVIEW, None)
    row, = _list_rows(case)
    assert row["recordedVerdict"] == PASS and row["humanVerdict"] is None, row


def test_a_line_pass_taken_over_by_an_earlier_version_says_why_it_is_none(reviewers, line_passes, monkeypatch):
    """Before the comparison of the first start the entry ``not_repeated`` stops it, after it the record says so itself."""
    from backend.tests.test_review_verdict_third_2026_12_19 import carried_line_pass

    case = Case(reviewers, monkeypatch).by_person()
    with monkeypatch.context() as earlier:
        earlier.setattr(carried, "carries_pass", lambda decision, sorting: False)
        item = carried_line_pass(case.project, monkeypatch, case.run, png(dot=0), "line-pass")
    assert item["verdict"] == PASS and item["carriedDecision"], item
    for stop, happen in ((pass_stops.NOT_CARRIED, None), (None, compared_again)):
        if happen:
            happen(case)
            assert line_notice(case) == REVIEW
        assert line_list(case) == (REVIEW, stop)   # no notice leaves before the comparison
        row, = _list_rows(case)
        assert (row["reasons"], row["recordedVerdict"]) == ([pass_stops.NOT_CARRIED], PASS), row


# Every condition of ``pass_stops.CONDITIONS`` against every kind of pass: it is asked, or the reason why not stands here.
# A new condition that leaves a kind out fails until its row says why. The exits need no row of their own: each asks the
# whole list (the tests above and below), whatever is in it.
LOOKED = "a person looked at the part and decided; a change of the model or the settings says nothing about that"
IN_THE_RECORD = "the record itself says re-check then (``verdicts.line``), in every list as well"
ASKED_BY_THE_LINE = "the entry ``line_basis`` asks it, from the numbers kept with the answer"
BY_A_NEW_REQUEST = "the entry ``line`` asks it: could a new request with this photo pass by itself"
WHEN_THE_LINE_ASKS = LOOKED + "; the line that sent the photo is refused all the same (``Condition.to_line``)"
OF_THE_LINE = "the question of a line answer; the entries of an inspected photo ask the same one by one"
BEFORE_ITS_COPY = "nobody waits for it: its copy and its notice are made under the locks the writer of the stop takes"
NOTHING_NAMED = "an inspected photo names no part and is the answer to no request"
NOT_REPEATED = "no pass is taken over from another record (C1): the entry ``not_repeated`` stands first and stops each"
THE_ONLY_COPY = "a line answer has no inspection: the record of the ledger is the only copy, and none is a pass without it"
OF_ITS_OWN = "it rests on no other record"
line_own, line_repeated, line_person = ((pass_stops.LINE, by) for by in (pass_stops.OWN, pass_stops.REPEATED, pass_stops.PERSON))
photo_own, photo_repeated, photo_person = ((pass_stops.PHOTO, by) for by in (pass_stops.OWN, pass_stops.REPEATED, pass_stops.PERSON))
KINDS = {line_own, line_repeated, line_person, photo_own, photo_repeated, photo_person}
REPEATS = {line_repeated: NOT_REPEATED, photo_repeated: NOT_REPEATED}
JUDGED_BY = {**REPEATS, line_own: ASKED_BY_THE_LINE, line_person: LOOKED, photo_person: LOOKED}
NOT_ASKED = {
    "not_repeated": dict.fromkeys((line_own, line_person, photo_own, photo_person), OF_ITS_OWN),
    "second_person": {**REPEATS, line_own: IN_THE_RECORD, line_person: IN_THE_RECORD,
                      photo_own: "nobody decided: there is no second person to wait for"},
    "inspection_there": {**REPEATS, line_own: THE_ONLY_COPY, line_person: THE_ONLY_COPY},
    "ledger_agrees": {**REPEATS, line_own: THE_ONLY_COPY, line_person: THE_ONLY_COPY},
    "actions_read": {**REPEATS, line_own: THE_ONLY_COPY, line_person: THE_ONLY_COPY},
    "unlinked_reject": REPEATS,
    "basis": JUDGED_BY,
    "settings": JUDGED_BY,
    "inspection_region": {**REPEATS, line_person: LOOKED, photo_person: LOOKED},
    "capture": {**REPEATS, photo_own: NOTHING_NAMED, photo_person: NOTHING_NAMED},
    "refused": {**REPEATS, photo_own: NOTHING_NAMED, photo_person: NOTHING_NAMED},
    "line_basis": {**REPEATS, line_person: WHEN_THE_LINE_ASKS, photo_own: OF_THE_LINE, photo_person: OF_THE_LINE},
    "model_files": {**REPEATS, line_person: WHEN_THE_LINE_ASKS, photo_person: LOOKED},
    "learning_check": {**REPEATS, line_person: LOOKED, photo_person: LOOKED},
    "line": {**REPEATS, line_person: LOOKED, photo_own: OF_THE_LINE, photo_person: OF_THE_LINE},
    "change_watch": {**REPEATS, line_person: WHEN_THE_LINE_ASKS, photo_person: LOOKED},
    "being_written": {**REPEATS, line_person: WHEN_THE_LINE_ASKS, photo_own: BEFORE_ITS_COPY, photo_person: LOOKED},
    "stored_evaluation": {**JUDGED_BY, line_own: BY_A_NEW_REQUEST},
    "region_evaluated": {**JUDGED_BY, line_own: BY_A_NEW_REQUEST},
    "field_evidence": {**JUDGED_BY, line_own: BY_A_NEW_REQUEST},
    "rejected_elsewhere": REPEATS,
    "release": {**REPEATS, line_person: LOOKED, photo_person: LOOKED},
    "completion_signal": {**REPEATS, line_own: "a request brings its photo whole, or it is refused", line_person: LOOKED,
                          photo_person: LOOKED},
    "line_offered": dict.fromkeys((photo_own, photo_repeated, photo_person), "it is about the line; an inspection is offered"),
}


@pytest.mark.parametrize("condition", pass_stops.CONDITIONS, ids=lambda condition: condition.name)
def test_every_condition_is_asked_of_every_kind_of_pass_or_says_why_not(condition, monkeypatch):
    left_out = NOT_ASKED.get(condition.name, {})
    assert set(left_out) == KINDS - condition.asked_of and all(left_out.values())
    stops = pass_stops.Stops({}, {}, None)
    stops._known["settings"] = True

    def alone(ask):
        monkeypatch.setattr(pass_stops, "CONDITIONS", tuple(
            replace(one, ask=ask if one.name == condition.name else lambda stops, given: None) for one in every))

    def cannot_read(stops, given):
        raise ValueError("what the condition needs cannot be read")

    every = pass_stops.CONDITIONS
    for kind in KINDS:
        asked = kind in condition.asked_of
        alone(lambda stops, given: LATER)
        assert stops._first(pass_stops.Pass(*kind)) == (LATER if asked else None), kind
        alone(cannot_read)   # "cannot tell" is a stop
        assert stops._asked(lambda: stops._first(pass_stops.Pass(*kind))) == (pass_stops.UNREADABLE if asked else None), kind


@pytest.mark.parametrize("exit", (line_notice, line_list, line_card, line_answer, line_resend, line_decision))
def test_a_named_condition_reaches_every_exit_of_a_line_pass(exit, reviewers, line, monkeypatch, later_condition):
    api, _, base, project = reviewers
    enable_scoring(monkeypatch, project)   # the operating model passes this photo by itself
    keys = iter(("one", "two"))
    case = SimpleNamespace(api=api, base=base, project=project, receiver=Receiver(monkeypatch, project), send=line[1], confirm=line[0],
                           new_answer=lambda: line[1](next(keys)).raise_for_status().json()["verdict"])
    if exit is not line_list and exit(case) != PASS:
        pytest.fail("the exit does not say pass before the condition is there", pytrace=False)
    later_condition()
    assert exit(case) == ((REVIEW, LATER) if exit is line_list else REVIEW)


@pytest.mark.parametrize("exit", (line_notice, line_list, line_answer, line_resend, line_decision))
def test_a_reject_nobody_can_link_to_its_photo_holds_the_line_at_every_exit(exit, reviewers, line, monkeypatch):
    """R85: only ``pass_stops`` knows it. The first answer and a request that is sent again say what the ledger says."""
    api, _, base, project = reviewers
    enable_scoring(monkeypatch, project)
    keys = iter(("one", "two"))
    case = SimpleNamespace(api=api, base=base, project=project, receiver=Receiver(monkeypatch, project), send=line[1], confirm=line[0],
                           new_answer=lambda: line[1](next(keys)).raise_for_status().json()["verdict"])
    if exit is not line_list and exit(case) != PASS:
        pytest.fail("the exit does not say pass before the reject is there", pytrace=False)
    unlinked_reject(case)
    assert exit(case) == ((REVIEW, "unlinked_reject") if exit is line_list else REVIEW)


@pytest.mark.parametrize("held", (False, True))
def test_the_answer_to_a_settlement_is_the_current_verdict(held, reviewers, line, monkeypatch, later_condition):
    """The author of the defect settles the disagreement with their own good: a pass, unless something stops it now."""
    api, other, base, _ = reviewers
    api.put(line[0], json=dict(revision=0, **DEFECT)).raise_for_status()
    other.put(line[0], json=dict(revision=1, **TAKEN_BACK)).raise_for_status()
    if held:
        later_condition()
    answer = settled_line(api, line[0], 2)
    assert _row(answer) == ((REVIEW, LATER, PASS) if held else (PASS, None, None))
    assert line_list(SimpleNamespace(api=api, base=base)) == _row(answer)[:2]


def test_a_line_is_refused_a_persons_pass_after_a_change_and_then_every_exit_says_so(reviewers, line, monkeypatch):
    """A person's pass stands in every list when the model is held later. The line that asks for it again is refused all the
    same, and from then on the record says at every exit what the line was told, until a person decides it anew."""
    api, _, base, project = reviewers
    receiver = Receiver(monkeypatch, project)
    case = SimpleNamespace(api=api, base=base, project=project, receiver=receiver, send=line[1], confirm=line[0])
    assert line_decision(case) == line_resend(case) == line_notice(case) == PASS
    hold(project)
    assert line_list(case) == (PASS, None) and line_notice(case) == PASS
    refused = case.send().raise_for_status().json()
    assert (refused["verdict"], refused["reasons"]) == (REVIEW, ["drift_hold"])
    assert line_list(case) == (REVIEW, "drift_hold") and line_notice(case) == REVIEW
    assert line_decision(case) == PASS and line_list(case) == (PASS, None)


@pytest.mark.parametrize("scored", (True, False))
def test_a_line_is_refused_a_persons_pass_after_other_model_files(scored, reviewers, line, monkeypatch):
    """The same for the files of the operating model (``Condition.to_line`` of ``model_files``). A photo the model never
    judged (a timeout) names no files: that alone refuses nothing, and a change of them since its arrival does."""
    api, _, base, project = reviewers
    case = SimpleNamespace(api=api, base=base, project=project, send=line[1], confirm=line[0])
    assert line_decision(case) == PASS
    if not scored:
        with decision_records.connection(store.v2_dir(project)) as db:
            db.execute("update mes.decisions set body=json_remove(body,'$.modelFingerprint') where json_extract(body,'$.source')='api'")
            db.commit()
    assert line_resend(case) == PASS
    other_model_files(case)
    assert line_list(case) == (PASS, None)
    refused = case.send().raise_for_status().json()
    assert (refused["verdict"], refused["reasons"]) == (REVIEW, [model_binding.REASON])
    assert line_list(case) == (REVIEW, model_binding.REASON)


@pytest.mark.parametrize("exit", (line_list, line_notice, line_resend))
def test_other_model_files_take_back_the_models_own_line_pass_at_every_exit(exit, reviewers, line, monkeypatch):
    """No person has decided this one: every exit says so at once, without the line asking again."""
    api, _, base, project = reviewers
    case = SimpleNamespace(api=api, base=base, project=project, receiver=Receiver(monkeypatch, project), send=line[1])
    before, after = ((PASS, None), (REVIEW, model_binding.REASON)) if exit is line_list else (PASS, REVIEW)
    assert exit(case) == before
    other_model_files(case)
    assert exit(case) == after


def of_an_earlier_version(case):
    """The record as a version wrote it that kept neither the model files nor the designation."""
    with decision_records.connection(store.v2_dir(case.project)) as db:
        db.execute("""update mes.decisions set body=json_remove(body,'$.modelFingerprint','$.designationRevision')
                      where json_extract(body,'$.source')='api'""")
        db.commit()


@pytest.mark.parametrize("exit", (line_list, line_notice, line_resend))
def test_the_models_own_line_pass_of_an_earlier_version_is_a_recheck_at_every_exit(exit, reviewers, line, monkeypatch):
    """Nothing says which files gave it, and nothing fills that in later (``model_binding.pass_stop``)."""
    api, _, base, project = reviewers
    case = SimpleNamespace(api=api, base=base, project=project, receiver=Receiver(monkeypatch, project), send=line[1])
    of_an_earlier_version(case)
    assert exit(case) == ((REVIEW, model_binding.UNCONFIRMED) if exit is line_list else REVIEW)


def test_a_persons_line_pass_of_an_earlier_version_stands_until_the_line_asks_again(reviewers, line):
    """The person's word does not rest on the files. Whether the model changed since the photo arrived cannot be told, so
    the line that asks once more is refused, and from then on the record says so, until a person decides it anew."""
    api, _, base, project = reviewers
    case = SimpleNamespace(api=api, base=base, project=project, send=line[1], confirm=line[0])
    assert line_decision(case) == PASS
    of_an_earlier_version(case)
    assert line_list(case) == (PASS, None)
    refused = case.send().raise_for_status().json()
    assert (refused["verdict"], refused["reasons"]) == (REVIEW, [model_binding.UNCONFIRMED])
    assert line_list(case) == (REVIEW, model_binding.UNCONFIRMED)


def test_only_a_standing_automatic_pass_can_leave_its_photo_out_of_a_backup(team, monkeypatch):  # noqa: F811
    from backend.api.v2 import lifecycle, line_originals, line_stops
    from backend.tests.test_line_originals import GIB, Line, sha
    from backend.tests.test_line_originals_ledger import passing_at_backup

    # A photo of a pass is stored only while a fifth of the disk is free: the case is not about this machine's disk.
    monkeypatch.setattr(lifecycle, "capacity", lambda *_: (1000 * GIB, 600 * GIB, 5 * GIB))
    line = Line(team, monkeypatch)
    passing_at_backup(line, 90)
    assert line_originals.drain()
    case = SimpleNamespace(project=line.project, digest=sha(png(90)))
    assert omitted_from_backup(case)
    with line_stops.writing(case.project):
        assert not omitted_from_backup(case)


def test_a_line_pass_that_is_none_now_is_no_example_of_a_good_part(team, monkeypatch, later_condition):  # noqa: F811
    """A person's pass of a line photo: the list of photos to learn from, the proposal and the count at a deletion."""
    from backend.tests.test_line_originals import Line

    line = Line(team, monkeypatch)
    first, second = line.confirmed(png(1), "OK", partId="a"), line.confirmed(png(2), "OK", partId="b")
    cases = [SimpleNamespace(api=line.api, base=line.base, project=line.project, id=item["decisionId"])
             for item in (first, second)]
    shown = lambda: [row["decision"]["verdict"] for row in line.api.get(line.base + "/field/line-photos").json()["items"]]  # noqa: E731
    counts = lambda: project_removal.preview(line.project).counts()["undecided"]  # noqa: E731
    assert (line_example(cases[0]), shown(), counts()) == (PASS, [PASS, PASS], 0)
    asked = later_condition()
    assert (line_example(cases[1]), shown(), counts()) == (REVIEW, [REVIEW, REVIEW], 2)
    frozen = line.field("holdout", decisionIds=[cases[1].id], decisionRevisions={cases[1].id: 1})
    assert frozen.status_code == 409 and frozen.json()["code"] == "line_not_confirmed"
    assert ("line", "person") in asked
