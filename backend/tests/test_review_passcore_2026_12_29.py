"""An independent reading of the core: can a defect leave as good? (docs/rebuild/review-passcore-2026-12-29.md)

Inference is a stand-in. The worker, the ledger, the field evidence, the exits and the pass folder are the product's own.
A case that shows a defect is a strict expected failure that raises its own exception, and only where the product goes wrong.
The same story without the disturbance stands beside it and passes, so that the disturbance alone is what the case shows."""
import json
import shutil
import sqlite3
import time
from contextlib import closing

import pytest

from backend.api.v2 import carried, decision_records, designation, field_evidence as evidence, inspection, store
from backend.tests.test_copy_folder_mark_2026_12_24 import again
from backend.tests.test_crosscheck_allowed_folders_2026_12_20 import allow, isolated, local, register  # noqa: F401
from backend.tests.test_crosscheck_paths import publish, shade, stop, until
from backend.tests.test_crosscheck_verdict import goodbad, model_pass, stand_in, terminal
from backend.tests.drift_seed import WATCH_OFF
from backend.tests.test_damaged_history_loses_no_reject_2026_12_26 import nameless, unlinked
from backend.tests.test_deleted_reject_2026_12_23 import deleted
from backend.tests.test_earlier_records_2026_12_24 import FILES, corpus, inspected, is_line
from backend.tests.test_field_evidence import confirm, inspect
from backend.tests.test_older_file_loses_no_reject_2026_12_25 import (  # noqa: F401  (fixtures)
    REJECT, again as once_more, never_passes, newest_put_back, notice, older, plant, stored_evaluation_pass,
)
from backend.tests.test_record_recovery_2026_12_23 import answer
from backend.tests.test_team_server import team  # noqa: F401

pytestmark = pytest.mark.usefixtures("opened_release")

PASS, REVIEW = "합격", "재검"
FACTS = dict(independentDefects=12, independentMisses=0, missRateUpper95=None, threshold=.8, reason="miss_bound_exceeded")
STORED = dict(split="test", defects=1000, missed=0, missedLocations=0)


class OutsideTheEvidence(AssertionError):
    """The model's pass was given without its field assignment: nothing that is found in the field reaches it."""


class Plant:
    """A project whose operating model passes parts by itself: its evaluation allows it and its field evidence is complete."""

    def __init__(self, local, monkeypatch, *, audit=0, unread=0):  # noqa: F811
        self.api, _, self.share = local
        allow(self.api, self.share)
        register(self.api, self.share)
        (self.share / "in" / "a.png").unlink()
        stand_in(monkeypatch, model_pass)
        monkeypatch.setattr(inspection, "load_watch_model", lambda *args: object())
        _, self.base, self.project = goodbad(self.api.app.core, self.api, "합격 시험")
        monkeypatch.setattr(designation, "stored_pass_facts", lambda *args: dict(STORED))
        monkeypatch.setattr(evidence, "excluded_inputs", lambda *args: (set(), set(), True))
        with store.transaction(self.project) as state:
            # The change watch is not what these cases ask about. It holds passes while its last look is older than some
            # seconds or has failed, which a loaded machine brings about at any moment (``drift_gate.STALL``).
            state.update(fieldAuditPercent=audit, **WATCH_OFF)
        now = store.metadata(self.project)[0]
        self.config = dict(evidence.configuration("model", FACTS, now), inputsKnown=True)
        with self.ledger() as db:
            for number in range(evidence.needed(0, 0, self.config["target"])):
                confirm(db, inspect(db, self.config, f"!{number:03}", group=f"part-{number}", score=.9), "NG")
            gate = evidence.permission(self.config, evidence.read(db, self.config["key"]))
            assert not gate["reviewAllNormal"], gate
        self.unread, self.asked = unread, 0
        monkeypatch.setattr(inspection, "policy_view", self.policy_view)

    def policy_view(self, project, model_id, state):
        """What the product reads for this model, but for the first ``unread`` times: a file does not open at that moment."""
        self.asked += 1
        if self.asked <= self.unread:
            raise OSError(24, "Too many open files")
        return dict(fieldConfig=dict(self.config), passCriterion=dict(rule="stored_evaluation", facts=dict(STORED)),
                    reviewThreshold=.8, defectThreshold=.8, normalLabel="OK", automaticPassSuspended=False)

    def ledger(self):
        return decision_records.connection(store.v2_dir(self.project))

    def folder(self):
        """One folder inspection of one photo."""
        sent = self.api.post(self.base + "/models/model/inspections/upload",
                             files=[("files", ("part.png", shade(200), "image/png"))])
        assert sent.status_code == 202, sent.text
        self.run = self.base + "/inspections/" + sent.json()["id"]
        terminal(self.api, self.run)

    def live(self, wanted):
        """One live inspection that copies by verdict. The photo comes after the model was read."""
        started = self.api.post(self.base + "/models/model/inspections/watch",
                                json=dict(folder="검사", copyTo="검사", quietSeconds=.1, publication="rename"))
        assert started.status_code == 202, started.text
        self.run = self.base + "/inspections/" + started.json()["id"]
        try:
            until(lambda: self.asked > self.unread or self.unread and self.asked)
            time.sleep(.5)
            publish(self.share / "in" / "part.png", shade(200))
            until(lambda: self.files(wanted))
        finally:
            stop(self.api, self.run)

    def files(self, label):
        return list((self.share / "out" / label).glob("*.png"))

    def record(self):
        row, = [row for row in self.api.get(self.base + "/decisions?newestFirst=true").raise_for_status().json()["items"]
                if row.get("runId") == self.run.split("/")[-1]]
        return row

    def miss_found(self):
        """A person rejects another part that this model passed under the same rule."""
        with self.ledger() as db:
            missed = inspect(db, dict(self.config, percent=0), "missed", group="part-missed", passed=True)
            confirm(db, missed, "NG")
            assert evidence.permission(self.config, evidence.read(db, self.config["key"]))["reviewAllNormal"]


UNREAD = 1   # the criterion of the model cannot be read once, at the start of the inspection (F1)


@pytest.mark.parametrize("unread", [0, UNREAD])
def test_a_miss_found_later_ends_the_passes_of_a_folder_inspection(local, monkeypatch, unread):  # noqa: F811
    plant = Plant(local, monkeypatch, unread=unread)
    plant.folder()
    given = plant.record()["verdict"]
    if not unread:
        assert given == PASS
    plant.miss_found()
    if (now := plant.record()["verdict"]) == PASS:
        raise OutsideTheEvidence(now)
    assert now == REVIEW


@pytest.mark.parametrize("unread", [0, UNREAD])
def test_a_miss_found_later_takes_the_file_of_a_live_inspection_out_of_the_pass_folder(local, monkeypatch, unread):  # noqa: F811
    plant = Plant(local, monkeypatch, unread=unread)
    plant.live(PASS)
    plant.miss_found()
    again(plant.project, start=True)
    if plant.files(PASS):
        raise OutsideTheEvidence(plant.record()["verdict"])
    assert plant.files(REVIEW) and plant.record()["verdict"] == REVIEW


@pytest.mark.parametrize("unread", [0, UNREAD])
def test_every_pass_is_drawn_while_all_of_them_are_to_be_looked_at(local, monkeypatch, unread):  # noqa: F811
    """The share of passes that a person looks at is set to all of them."""
    plant = Plant(local, monkeypatch, audit=100, unread=unread)
    plant.folder()
    if (given := plant.record()["verdict"]) == PASS:
        raise OutsideTheEvidence(given)
    assert given == REVIEW


# ------------------------------------------------------------------ F2: a reject known by the bytes of a file that cannot be read

HELD = (REVIEW, "REVIEW")


def out_of_reach(older, monkeypatch):  # noqa: F811
    """The file of photo 2 is there and cannot be read. Returns what ends that."""
    read, ended = carried._digest, []
    monkeypatch.setattr(carried, "_digest", lambda path: (
        None if not ended and (path.parent.name, path.name) == (older.name, "2") else read(path)))
    return lambda: ended.append(True)


def test_a_reject_known_by_its_bytes_stands_when_the_other_photo_cannot_be_read(older, monkeypatch):  # noqa: F811
    """The number has another picture, whose file cannot be read during the comparison of the start: the reject is on the
    picture it was given for, not on the one that is there now."""
    back = []

    def before_the_start():
        nameless(older)
        (older.plant.place / "cam1" / "other.png").unlink()
        back.append(out_of_reach(older, monkeypatch))

    newest_put_back(older, before_the_start)
    assert carried.idle(30) and older.rows()[1][:2] == (2, "two.png")
    held = [(older.name, 2, "other.png", "picture")]
    assert unlinked(older) == held and once_more(older, 77)[0] == HELD
    older.plant.restarted(lambda: None)
    assert carried.idle(30) and unlinked(older) == held   # a second reading says the same
    back[0]()
    older.plant.restarted(lambda: None)
    assert carried.idle(30) and unlinked(older) == held   # it can be read, and is not the rejected picture
    never_passes(older, 160)
    assert not unlinked(older) and notice(older) == [(older.name, 2, "other.png")]
    assert once_more(older, 78)[0] == (PASS, "OK")


def early(older):  # noqa: F811
    """The evidence of an early version: it does not say which file was judged."""
    with closing(sqlite3.connect(older.file)) as db, db:
        db.execute("update evidence set details=json_remove(details,'$.photoContent')")


def listed(older):  # noqa: F811
    """The verdict of photo 2 in the list of decisions. (No copy is asked for: the file of the photo is not there.)"""
    said, = [item["verdict"] for item in older.client.get(older.part.base + "/decisions?limit=200").raise_for_status().json()["items"]
             if item["decisionId"] == older.name + "-2"]
    return said


def behind_and_gone(older):  # noqa: F811
    """Photo 2 is the rejected one. Its inspection comes back from before the reject, and its file is not there."""
    older.folder(completed=True)
    older.keep()
    answer(older.client, older.run, "NG", 2).raise_for_status()
    assert carried.idle(30)

    def between():
        nameless(older)
        for end in ("-wal", "-shm"):
            older.file.with_name("run.sqlite" + end).unlink(missing_ok=True)
        shutil.copy(older.older, older.file)
        early(older)
        (older.root / "2").rename(older.plant.place / "2.saved")
    older.plant.restarted(between)
    assert carried.idle(30)
    assert unlinked(older) == [(older.name, 2, "two.png", "picture")] and listed(older) == REJECT
    assert once_more(older, 77)[0] == HELD


def file_back(older):  # noqa: F811
    (older.plant.place / "2.saved").rename(older.root / "2")


@pytest.mark.parametrize("ends", ("start", "person"))
def test_the_hold_ends_when_the_file_can_be_read_again(older, ends):  # noqa: F811
    behind_and_gone(older)
    older.plant.restarted(lambda: None)
    assert carried.idle(30) and unlinked(older) == [(older.name, 2, "two.png", "picture")]
    if ends == "start":
        older.plant.restarted(lambda: file_back(older))
    else:
        file_back(older)
        answer(older.client, older.run, "NG", 2).raise_for_status()
    assert carried.idle(30)
    assert not unlinked(older) and not notice(older) and listed(older) == REJECT
    assert once_more(older, 78)[0] == (PASS, "OK")
    never_passes(older, 110)


def test_the_hold_ends_with_its_inspection(older):  # noqa: F811
    behind_and_gone(older)
    deleted(older.client, older.run)
    assert carried.idle(30) and not unlinked(older)
    assert once_more(older, 78)[0] == (PASS, "OK")


@pytest.mark.parametrize("known", (lambda older: None, early), ids=("by its file", "by its history"))
def test_a_photo_that_is_gone_for_good_holds_no_project(older, known):  # noqa: F811
    """A record of an early version whose inspection has the reject and the identity, but no photo any more."""
    older.folder(completed=True)
    answer(older.client, older.run, "NG", 2).raise_for_status()
    assert carried.idle(30)

    def between():
        nameless(older)
        known(older)
        (older.root / "2").unlink()
        older.ledger("update mes.carry_runs set mark=null where run=?", older.name)
    older.plant.restarted(between)
    assert carried.idle(30)
    assert not unlinked(older) and not notice(older) and listed(older) == REJECT
    assert once_more(older, 77)[0] == (PASS, "OK")
    never_passes(older, 110)


def test_no_record_of_an_earlier_version_is_kept_apart_without_its_photo(tmp_path):
    """Every inspected photo of the corpus, its picture known to the inspection alone and its file gone."""
    asked, apart = 0, []
    for name in FILES:
        for record in corpus(name):
            row = record["ledger"]
            if is_line(record) or row.get("verdict") == PASS or not (
                    row.get("overrideHistory") or row.get("regionHistory") or row.get("humanVerdict") == "NG"):
                continue
            with closing(inspected(record)) as db:
                asked += 1
                row = {key: value for key, value in row.items() if key != "pixels"}
                if carried._by_bytes(db, tmp_path, 1, dict(row, photoHash=row.get("photoHash") or "judged"), "picture"):
                    apart.append((name, json.dumps(record["told"], ensure_ascii=False)))
    assert asked > 100 and not apart, (asked, len(apart), apart[:5])
