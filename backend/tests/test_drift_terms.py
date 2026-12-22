"""Step 1 of the smallest drift watch (docs/rebuild/design-drift-smallest-2026-12-22.md): the tables and the functions of
``drift_terms``, before anything calls them. The numbers in the names are the statements of its section 4.
What the product itself has to do is in ``test_drift_terms_next_steps``."""
import hashlib
import io
import json
import os
import random
import shutil
import signal
import sqlite3
import subprocess
import sys
import threading
import time
from contextlib import contextmanager, nullcontext
from copy import deepcopy
from dataclasses import asdict, replace
from functools import lru_cache
from pathlib import Path

import pytest
from PIL import Image

from backend.api.v2 import decision_records as ledger, drift_terms as gate, drift_watch as watch, store
from backend.api.v2.drift import image_stats
from backend.api.v2.drift_reference import summary
from scripts.rebuild import simulate_drift_watch as simulate

BASIS, CAMERA = "designation-1", "folder:camera"
REFERENCE = dict(simulate.reference(random.Random(7)), modelId="m")


def values(row):
    return dict(row["inputStats"], score=row["defectScore"])


def normal(count, seed=1):
    """Photos of an unchanged input, each inside the reference's own range."""
    rng, out = random.Random(seed), []
    while len(out) < count:
        found = values(simulate.photo(rng, "none"))
        if not gate._outside(REFERENCE, [found[key] for key in gate._VALUES]):
            out.append(found)
    return out


def dark(found):
    return dict(found, brightness=REFERENCE["inputs"]["brightness"]["range"]["lo"] - 20)


SOURCES = dict(line=gate.LINE, folder=gate.LIVE)


class Project:
    """A ledger, and the settings that live in another file. Every write tells the settings, as step 2 will."""

    def __init__(self, directory, *, tables=True):
        self.directory, self.model, self.basis, self.known, self.count = directory, "m", BASIS, None, 0
        self.now = 1_800_000_000.
        directory.mkdir(exist_ok=True)
        if tables:
            self.migrate()

    @contextmanager
    def open(self):
        with ledger.connection(self.directory) as db:
            db.execute("pragma mes.synchronous=off")   # no test here cuts the power, only the process
            yield db

    def migrate(self):
        with self.open() as db:
            return gate.migrate(db, now=self.now)

    def keep(self, new):
        self.known = gate.advance(self.known, new)

    @contextmanager
    def write(self, *, keep=True):
        """``keep`` False: the settings take what they are told, and lose it (an older settings file comes back)."""
        with self.open() as db, gate.writing(db, note=self.keep if keep else lambda new: None) as write:
            yield write

    def begin(self, cause=gate.DESIGNATED, *, keep=True, **facts):
        self.count += 1
        last = self.term()
        facts = dict(dict(model="m", basis=self.basis, reference=REFERENCE, request=f"request-{self.count}",
                          expected=last.uid if last else None, known=self.known, now=self.now), **facts)
        with self.write(keep=keep) as write:
            if cause == gate.RELEASED:          # the person was told the number and names it
                facts = dict(dict(missing=gate.missing(write, facts["known"]) or None), **facts)
            begun = gate.begin(write, cause=cause, **facts)
        assert not keep or begun.settings == self.known
        return begun.term

    def release(self, **facts):
        return self.begin(gate.RELEASED, **dict(dict(actor="manager", note="조명을 고쳤습니다."), **facts))

    def take_off(self, **facts):
        return self.begin(gate.UNDESIGNATED, **dict(dict(model=None, basis=None, reference=None), **facts))

    def receive(self, request, camera=CAMERA, **facts):
        with self.write() as write:
            self.receipt = gate.receive(write, **dict(dict(
                source=SOURCES.get(camera.split(":")[0], camera), input=camera, part=None, request=request, basis=self.basis,
                known=self.known, now=self.now), **facts))
        return self.receipt.intake

    def admitted(self):
        """The term a photo received now could pass in: none when the ledger is not the one the settings know, although such
        a ledger keeps the receipt. Nothing of the question stays."""
        class Undo(Exception):
            pass
        found = []
        try:
            with self.write() as write:
                uid = gate.receive(write, source=gate.LIVE, input="folder:asked", request="asked", basis=self.basis,
                                   known=self.known, now=self.now)
                found += [gate.current(write).uid] if uid and not write._apart else []
                raise Undo
        except Undo:
            return found[0] if found else None

    def photo(self, found, *, name=None, camera=CAMERA, received=True, model=None, digest=None, candidate=True):
        """A photo the server took in just now (``received`` False: nobody knows when)."""
        self.count += 1
        name = name or f"photo-{self.count}"
        return gate.Photo(id=name, model=model or self.model, basis=self.basis, input=camera, source=SOURCES.get(camera.split(":")[0], camera),
                          request=f"key-{name}", part=None, intake=self.receive(f"key-{name}", camera) if received else None,
                          digest=digest or f"digest-{name}", values=found, candidate=candidate)

    def judge(self, photo, **facts):
        self.now += 1
        with self.write() as write:
            return gate.gate(write, photo, **dict(dict(basis=self.basis, known=self.known, now=self.now), **facts))

    def feed(self, founds, *, camera=CAMERA, **facts):
        """Photos that are received and judged one after the other."""
        photos, answers = [], []
        with self.open() as db:   # one connection for all of them; test_7 compares with one for each
            once, self.open = self.open, lambda: nullcontext(db)
            try:
                for found in founds:
                    photos.append(self.photo(found, camera=camera))
                    answers.append(self.judge(photos[-1], **facts))
            finally:
                self.open = once
        return photos, answers

    def leave(self, *photos, **facts):
        with self.write() as write:
            return gate.leave(write, [asdict(p) for p in photos],
                              **dict(dict(basis=self.basis, known=self.known, now=self.now), **facts))

    def rows(self, sql="select id,allowed from mes.watch_photo order by seq"):
        with self.open() as db:
            return db.execute(sql).fetchall()

    def term(self):
        with self.open() as db:
            return gate.current(db)

    def close(self, camera="folder:other"):
        """Another input turns dark until the term ends."""
        _, answers = self.feed([dark(found) for found in normal(100, seed=9)], camera=camera)
        assert answers[-1].reason == gate.CHANGED and answers[-1].ended
        return self.term()

    def tamper(self, *statements):
        """Change what the product's own statements cannot: without the triggers, which come back as they were."""
        with self.open() as db:
            kept = db.execute("select name,sql from mes.sqlite_master where type='trigger' and tbl_name like 'watch_%'").fetchall()
            for name, _ in kept:
                db.execute(f"drop trigger mes.{name}")
            for statement in statements:
                db.execute(*statement if isinstance(statement, tuple) else (statement,))
            for name, sql in kept:
                db.execute(sql.replace(f"TRIGGER {name}", f"TRIGGER mes.{name}", 1))


@pytest.fixture
def project(tmp_path):
    made = Project(tmp_path / "v2")
    made.begin()
    return made


@pytest.fixture(scope="module")
def filled(tmp_path_factory):
    made = Project(tmp_path_factory.mktemp("filled") / "v2")
    made.begin()
    photos, answers = made.feed(normal(200))
    assert [a.allowed for a in answers] == [False] * 199 + [True]
    return made, photos[-1]


@pytest.fixture
def ready(filled, tmp_path):
    """(the project, the last photo of a first full window: an allowed pass), a copy for each test"""
    made, photo = filled
    project = Project(tmp_path / "v2", tables=False)
    shutil.copyfile(made.directory / ledger.FILE, project.directory / ledger.FILE)
    project.known, project.now, project.count = made.known, made.now, made.count
    return project, photo


# ---------------------------------------------------------------- 1, 6: the window

def test_1_6_the_first_199_photos_of_every_input_of_a_term_do_not_pass(ready):
    project, _ = ready
    answers = project.feed(normal(200, seed=2), camera="line:7")[1]
    assert [a.reason for a in answers[:199]] == [gate.COLLECTING] * 199 and answers[199].allowed
    project.close()
    project.release()
    assert not any(a.allowed for a in project.feed(normal(199, seed=3))[1])
    assert project.feed(normal(1, seed=4))[1][0].allowed


def test_1_a_pass_has_its_row_in_the_same_transaction(ready):
    project, photo = ready
    assert project.rows()[-1] == (photo.id, 1)


def test_1_nothing_is_asked_or_written_outside_its_own_transaction(ready):
    """The module takes both locks itself: an open transaction proves neither of them."""
    project, photo = ready
    with project.open() as db:
        db.execute("begin immediate")
        for call in (lambda: gate.gate(db, photo, basis=BASIS, known=project.known),
                     lambda: gate.leave(db, [asdict(photo)], basis=BASIS, known=project.known),
                     lambda: gate.receive(db, source=gate.LINE, input="line:1", request="r", basis=BASIS, known=project.known),
                     lambda: gate.begin(db, cause=gate.UPDATED, model="m", basis=BASIS, reference=REFERENCE, request="r",
                                        expected=project.term().uid, known=project.known),
                     lambda: gate.migrate(db), lambda: gate.writing(db, note=project.keep).__enter__()):
            with pytest.raises(RuntimeError):
                call()
        db.rollback()
    with project.write() as write:
        pass
    with pytest.raises(RuntimeError):      # nor after it
        gate.leave(write, [asdict(photo)], basis=BASIS, known=project.known)
    before, later = project.rows(), project.photo(normal(1, seed=17)[0])
    with pytest.raises(RuntimeError, match="the transaction is over"), project.write() as write:
        write.db.execute("commit")         # nor after its end inside the block: the row would be there without its verdict
        gate.gate(write, later, basis=BASIS, known=project.known, now=project.now + 1)
    assert project.rows() == before


def test_1_the_transaction_holds_the_lock_of_the_project(project):
    """Someone who only has the ledger open does not get in between."""
    lock, taken = store.project_lock(dict(project_dir=project.directory.parent)), []
    with project.write():
        thread = threading.Thread(target=lambda: taken.append(lock.acquire(timeout=.1)))
        thread.start(), thread.join(10)
    assert taken == [False] and lock.acquire(timeout=1)
    lock.release()


@pytest.mark.parametrize("first,second", [("gate", "begin"), ("begin", "gate"), ("gate", "gate"), ("begin", "begin"),
                                          ("leave", "begin"), ("leave", "gate"), ("receive", "gate")])
def test_1_one_verdict_or_one_new_term_in_a_transaction(ready, first, second):
    project, old = ready
    before, term, photos = project.rows(), project.term(), [project.photo(found) for found in normal(2, seed=18)]

    def do(write, what):
        if what == "gate":
            assert gate.gate(write, photos.pop(), basis=BASIS, known=project.known, now=project.now + 1).allowed
        elif what == "begin":
            gate.begin(write, cause=gate.UPDATED, model="m", basis=BASIS, reference=REFERENCE, request=f"r{len(photos)}",
                       expected=term.uid, known=project.known)
        elif what == "leave":
            assert gate.leave(write, [asdict(old)], basis=BASIS, known=project.known, now=project.now) == {}
        else:
            assert gate.receive(write, source=gate.LINE, input="line:1", request="r", basis=BASIS, known=project.known)
    with pytest.raises(RuntimeError, match="does not belong"), project.write() as write:
        do(write, first)
        do(write, second)
    assert project.rows() == before and project.term() == term


@pytest.mark.parametrize("meanwhile", [
    ["commit"], ["update mes.watch_term set ended=1,endedCause='replaced'"],
    ["drop trigger mes.watch_photo_once", "update mes.watch_photo set allowed=0 where seq=(select max(seq) from mes.watch_photo)"]])
def test_1_the_rows_are_looked_at_again_before_the_commit(ready, meanwhile):
    """The caller's own statements in the same transaction cannot leave a pass in a term that has ended."""
    project, _ = ready
    photo, known = project.photo(normal(1, seed=19)[0]), project.known
    with pytest.raises(RuntimeError), project.write() as write:
        assert gate.gate(write, photo, basis=BASIS, known=project.known, now=project.now + 1).allowed
        for statement in meanwhile:
            assert write.execute(statement).rowcount in (-1, 1)
    assert project.known == known and project.term().ended is None


def test_1_caution_is_a_recheck_and_the_input_recovers_by_itself(ready):
    project, _ = ready
    founds = normal(300, seed=5)
    answers = project.feed([dark(f) for f in founds[:30]] + founds[30:])[1]
    reasons = [a.reason for a in answers]
    assert gate.CAUTION in reasons and gate.CHANGED not in reasons and answers[-1].allowed
    # The photo itself is outside its range although the window as a whole is still in order.
    assert reasons[0] == gate.OUTSIDE and answers[0].level == 0


@pytest.mark.parametrize("impossible", [
    dict(pixels=-1), dict(pixels=0), dict(brightness=1e100), dict(brightness=-.1), dict(brightness=255.1), dict(contrast=-1),
    dict(contrast=128), dict(sharpness=-1), dict(sharpness=2e4), dict(score=1.01), dict(score=-.01),
    dict(pixels=float("inf")), dict(sharpness=float("nan"))])
def test_2_a_value_that_cannot_be_is_not_measured_whatever_the_settings_say(ready, impossible):
    project, _ = ready
    answer = project.feed([dict(normal(1, seed=6)[0], **impossible)], own_range=False)[1][0]
    assert (answer.allowed, answer.reason) == (False, gate.UNMEASURED)
    assert project.rows("select score,brightness,pixels from mes.watch_photo order by seq desc limit 1") == [(None,) * 3]


def test_1_the_single_photo_check_can_only_be_switched_off_explicitly(ready):
    project, _ = ready
    outside = [dark(f) for f in normal(2, seed=6)]
    assert project.feed(outside[:1], own_range=None)[1][0].reason == gate.OUTSIDE
    assert project.feed(outside[1:], own_range=False)[1][0].allowed


def test_1_levels_are_those_of_the_shipped_watch():
    rng, compared = random.Random(3), 0
    for scenario in ("none", "lighting", "lens_dirt", "part_variant", "camera_change", "subtle_score", "defect_surge"):
        rows = [simulate.photo(rng, "none") for _ in range(200)] + [simulate.photo(rng, scenario) for _ in range(200)]
        for end in range(100, 401, 20):
            part = rows[max(0, end - 200):end]
            found = [tuple(values(r)[key] for key in gate._VALUES) for r in part]
            shipped = [watch.score_measure(REFERENCE, part, "anomaly")["level"],
                       *(watch.input_measure(REFERENCE, part, key)["level"] for key in gate.FEATURES)]
            assert gate._assess(REFERENCE, found)[0] == max(shipped), (scenario, end)
            compared += 1
    assert compared == 112


def test_1_two_inputs_in_turn_do_not_share_a_window(project):
    founds = normal(398, seed=8)
    for index, found in enumerate(founds):
        assert not project.feed([found], camera=("line:1", "line:2")[index % 2])[1][0].allowed


@pytest.mark.parametrize("camera", [CAMERA, "line:2"])
def test_1_the_same_photo_under_another_name_or_input_is_no_further_evidence(ready, camera):
    """No row, no pass, and not a lost photo either: 60 of them do not make an input look disturbed."""
    project, photo = ready
    if camera != CAMERA:
        project.feed(normal(199, seed=12), camera=camera)
    before = project.rows()
    for _ in range(60):
        again = project.judge(project.photo(photo.values, camera=camera, digest=photo.digest))
        assert (again.allowed, again.reason, again.seq) == (False, gate.REPEATED, None)
    assert project.rows() == before
    assert project.feed(normal(1, seed=11), camera=camera)[1][0].allowed


def test_1_a_verdict_number_and_a_receipt_are_used_once(ready):
    project, photo = ready
    fresh = project.photo(normal(1, seed=11)[0])
    assert project.judge(replace(fresh, id=photo.id)).reason == gate.REPEATED
    for again in (photo, replace(photo, id="other", digest="other"), fresh):
        assert project.judge(again).reason == gate.REPEATED


def test_1_an_input_that_paused_or_a_clock_that_went_back_starts_again(ready):
    project, _ = ready
    project.now += gate.IDLE + 60
    assert project.feed(normal(1, seed=13))[1][0].reason == gate.COLLECTING
    assert not any(a.allowed for a in project.feed(normal(198, seed=14))[1])
    assert project.feed(normal(1, seed=15))[1][0].allowed
    project.now -= 86400
    assert project.feed(normal(1, seed=16))[1][0].reason == gate.COLLECTING


@pytest.mark.parametrize("later,leaves", [(gate.IDLE, True), (gate.IDLE + 1, False), (365 * 86400, False),
                                          (-gate.CLOCK_SLACK, True), (-gate.CLOCK_SLACK - 1, False)])
def test_5_a_pass_leaves_by_the_clock_a_new_photo_would_meet(ready, later, leaves):
    project, photo = ready
    # A pause counts from the receipt of the newest photo, a clock that went back from its verdict.
    since = project.rows(f"select max(at) from mes.{'watch_intake' if later > 0 else 'watch_photo'}")[0][0]
    assert project.leave(photo, now=since + later) == ({} if leaves else {photo.id: gate.COLLECTING})
    fresh = project.photo(normal(1, seed=17)[0], received=False)
    fresh = replace(fresh, intake=project.receive(fresh.request, now=since + later))
    assert project.judge(fresh, now=since + later).allowed is leaves


def test_1_the_first_pass_needs_a_measured_window_and_later_ones_do_not(tmp_path):
    """9 of 200 without a measure open an input, 10 do not (as the watch before); after a first pass caution decides."""
    for missing in (9, 10):
        project = Project(tmp_path / str(missing))
        project.begin()
        answers = project.feed([None] * missing + normal(200 - missing, seed=10))[1]
        assert answers[-1].level == 0 and answers[-1].reason == (gate.GAPS if missing == 10 else None)
    # The tenth leaves the window with the next photo.
    assert project.feed(normal(1, seed=11))[1][0].allowed
    assert [a.reason for a in project.feed([None] * 12 + normal(1, seed=12))[1]] == [gate.UNMEASURED] * 12 + [None]


# ---------------------------------------------------------------- the review's major 1: receipt and term

def test_photos_that_piled_up_while_closed_do_not_fill_the_next_window(ready):
    """201 ordinary photos wait while the term is closed; after the release they are judged first, in order."""
    project, _ = ready
    closed = project.close()
    waiting = [project.photo(found) for found in normal(201, seed=20)]
    project.release()
    answers = [project.judge(photo) for photo in waiting]
    assert {a.reason for a in answers} == {gate.ADMISSION}
    # They are no evidence either: a fresh photo is the first of the new window, not the 202nd.
    assert project.feed(normal(1, seed=21))[1][0].reason == gate.COLLECTING
    assert len(project.rows(f"select id from mes.watch_photo where term={project.term().id}")) == 1
    # The same request again after the release keeps its first receipt.
    assert project.receive(waiting[0].request) == waiting[0].intake
    assert project.rows(f"select count(*) from mes.watch_intake where term={closed.id}") == [(501,)]


def test_a_photo_that_waited_does_not_pass_after_200_fresh_ones(ready):
    project, _ = ready
    project.close()
    late, unknown = project.photo(normal(1, seed=22)[0]), project.photo(normal(1, seed=23)[0], received=False)
    project.release()
    assert project.feed(normal(200, seed=24))[1][-1].allowed
    assert project.judge(late).reason == project.judge(unknown).reason == gate.ADMISSION
    assert project.judge(replace(unknown, intake="made up")).reason == gate.ADMISSION


def test_a_photo_overtaken_by_a_whole_window_does_not_pass(ready):
    project, _ = ready
    early, late = [project.photo(found) for found in normal(2, seed=26)]
    project.feed(normal(198, seed=27))
    assert project.judge(late).allowed               # 199 newer ones: still one of the last 200
    project.feed(normal(1, seed=28))
    assert project.judge(early).reason == gate.OVERTAKEN


@pytest.mark.parametrize("source", ["upload", "folder", "commissioning", "", None])
def test_6_a_source_that_never_passes_gets_no_receipt_and_no_row(ready, source):
    project, _ = ready
    assert project.receive("r", source=source) is None
    assert project.judge(replace(project.photo(normal(1, seed=29)[0]), source=source)).reason == gate.SOURCE
    assert len(project.rows()) == 200


@pytest.mark.parametrize("request_key", [None, "", "  "])
def test_6_a_line_request_without_a_key_gets_no_receipt_and_no_row(ready, request_key):
    project, _ = ready
    assert project.receive(request_key, "line:1") is None
    photo = replace(project.photo(normal(1, seed=29)[0], camera="line:1"), request=request_key)
    assert project.judge(photo).reason == gate.SOURCE and len(project.rows()) == 200


def test_1_a_request_is_received_once(ready):
    project, _ = ready
    first = project.receive("key-1", "line:1", part="A")
    assert first and project.receive("key-1", "line:1", part="A") == first
    assert project.receive("key-1", "line:2", part="A") is None and project.receive("key-1", "line:1", part="B") is None


def test_photos_of_a_closed_term_are_seen_but_never_pass(ready):
    project, _ = ready
    closed = project.close()
    answers = project.feed(normal(250, seed=25))[1]
    assert {a.reason for a in answers} == {gate.CLOSED} and answers[-1].level == 0
    assert project.term() == closed


# ---------------------------------------------------------------- major 3: missing measures, another model

@pytest.mark.parametrize("missing", ["score", "sharpness", "all", "nan", "bool"])
def test_2_a_photo_without_a_measure_never_passes_and_keeps_its_place(ready, missing):
    project, _ = ready
    found = normal(1, seed=30)[0]
    broken = (None if missing == "all" else dict(found, score=float("nan")) if missing == "nan"
              else dict(found, brightness=True) if missing == "bool" else {k: v for k, v in found.items() if k != missing})
    answer = project.feed([broken])[1][0]
    assert (answer.allowed, answer.reason) == (False, gate.UNMEASURED)
    assert project.rows("select score,brightness,pixels from mes.watch_photo order by seq desc limit 1") == [(None,) * 3]
    # One failure does not cost the input its window.
    assert project.feed(normal(1, seed=31))[1][0].allowed


@pytest.mark.parametrize("digest", [None, ""])
def test_2_a_photo_without_its_hash_never_passes_and_keeps_its_place(ready, digest):
    """The same photo sent again and again could not be told from new ones."""
    project, _ = ready
    for found in normal(3, seed=34):
        answer = project.judge(replace(project.photo(found), digest=digest))
        assert (answer.allowed, answer.reason) == (False, gate.UNMEASURED) and answer.seq


def test_2_a_hundred_unmeasured_photos_are_not_skipped_over(project):
    """199 ordinary photos, 100 blurred ones without a score, one ordinary: not 200 good ones in a row."""
    project.feed(normal(199, seed=32))
    answers = project.feed([None] * 100)[1]
    assert not any(a.allowed for a in answers) and gate.CHANGED in {a.reason for a in answers}
    assert not project.feed(normal(1, seed=33))[1][0].allowed


def test_2_a_measured_zero_is_a_score(project):
    photo = project.feed([dict(normal(1)[0], score=0.)])[0][0]
    assert project.rows("select id,score from mes.watch_photo") == [(photo.id, 0.)]


def test_9_a_photo_of_another_model_or_basis_leaves_no_trace(project):
    """The basis is asked twice: what the verdict was made with, and what the settings say now."""
    project.feed(normal(199, seed=34))
    late, other = [project.photo(found) for found in normal(2, seed=35)]
    assert project.judge(replace(late, model="former")).reason == gate.OTHER_BASIS
    assert project.judge(replace(other, basis="designation-0")).reason == gate.OTHER_BASIS
    fresh = project.photo(normal(1, seed=36)[0])
    assert project.judge(fresh, basis="designation-2").reason == project.judge(fresh, basis=None).reason == gate.OTHER_BASIS
    assert len(project.rows()) == 199 and project.judge(fresh).allowed


def broken_reference(damage):
    """A reference with one thing wrong; the names say what."""
    ref = deepcopy(REFERENCE)
    score, bright = ref["score"], ref["inputs"]["brightness"]
    dict(model=lambda: ref.update(modelId="other"), version=lambda: ref.update(version=2),
         no_score=lambda: ref.update(score=None), no_inputs=lambda: ref.pop("inputs"),
         no_contrast=lambda: ref["inputs"].pop("contrast"), no_range=lambda: bright.update(range=None),
         score_small=lambda: (score.update(m=29, sample=score["sample"][:29])), score_m=lambda: score.update(m=101),
         score_m_text=lambda: score.update(m="100"), sample_short=lambda: score.update(sample=[.2]),
         sample_order=lambda: score["sample"].reverse(), sample_range=lambda: score["sample"].__setitem__(-1, 1.5),
         sample_nan=lambda: score["sample"].__setitem__(3, float("nan")),
         edges_order=lambda: score["edges"].reverse(), edges_twice=lambda: score["edges"].__setitem__(1, score["edges"][0]),
         edges_none=lambda: score.update(edges=[], counts=[100]), edges_nan=lambda: score["edges"].__setitem__(0, float("nan")),
         counts_short=lambda: score.update(counts=[score["counts"][0] + score["counts"][1], *score["counts"][2:]]),
         counts_sum=lambda: score["counts"].__setitem__(0, score["counts"][0] + 1),
         counts_negative=lambda: score["counts"].__setitem__(slice(0, 2), [-1, score["counts"][0] + score["counts"][1] + 1]),
         counts_nan=lambda: score["counts"].__setitem__(0, float("nan")), median=lambda: score.update(median=None),
         input_small=lambda: (bright.update(m=29), bright["range"].update(m=29, k=1)),
         range_m=lambda: bright["range"].update(m=299), no_k=lambda: bright["range"].pop("k"),
         k_none=lambda: bright["range"].update(k=0), k_large=lambda: bright["range"].update(k=200),
         k_wide=lambda: bright["range"].update(k=60), k_fraction=lambda: bright["range"].update(k=3.),
         range_turned=lambda: bright["range"].update(lo=200, hi=100), range_inf=lambda: bright["range"].update(hi=float("inf")),
         range_unit=lambda: bright["range"].update(hi=300),
         # parts that are each possible and contradict one another
         version_true=lambda: ref.update(version=True),
         counts_moved=lambda: score["counts"].__setitem__(slice(0, 2), [score["counts"][0] - 1, score["counts"][1] + 1]),
         edges_moved=lambda: score["edges"].__setitem__(0, score["edges"][0] - .001),
         median_moved=lambda: score.update(median=score["median"] + .001),
         pixels_fraction=lambda: ref["inputs"]["pixels"]["range"].update(lo=ref["inputs"]["pixels"]["range"]["lo"] - .5),
         input_counts=lambda: bright["counts"].__setitem__(0, bright["counts"][0] + 1),
         input_median=lambda: bright.update(median=bright["range"]["hi"] + 1))[damage]()
    return ref


DAMAGES = ("model version no_score no_inputs no_contrast no_range score_small score_m score_m_text sample_short sample_order "
           "sample_range sample_nan edges_order edges_twice edges_none edges_nan counts_short counts_sum counts_negative "
           "counts_nan median input_small range_m no_k k_none k_large k_wide k_fraction range_turned range_inf range_unit "
           "version_true counts_moved edges_moved median_moved pixels_fraction input_counts input_median").split()


@pytest.mark.parametrize("damage", DAMAGES)
def test_2_a_damaged_reference_starts_no_term_and_is_noticed_later(ready, damage):
    """``begin`` refuses it, and one that got into the ledger all the same gives no pass and does not end the term."""
    project, photo = ready
    before = project.term()
    with pytest.raises(gate.Refused):
        project.begin(gate.REFERENCED, reference=broken_reference(damage))
    assert project.term() == before
    project.tamper(("update mes.watch_term set reference=?", (json.dumps(broken_reference(damage)),)))
    assert {a.reason for a in project.feed([dark(f) for f in normal(3, seed=41)] + normal(2, seed=42))[1]} == {gate.NO_REFERENCE}
    assert project.leave(photo) == {photo.id: gate.NO_REFERENCE} and project.term().ended is None


def test_2_without_a_reference_a_term_begins_and_nothing_passes(tmp_path):
    project = Project(tmp_path / "v2")
    assert project.begin(reference=None).ended is None
    photos, answers = project.feed(normal(200))
    assert {a.reason for a in answers} == {gate.NO_REFERENCE}
    assert project.leave(photos[-1]) == {photos[-1].id: gate.NOT_ALLOWED}


@pytest.mark.parametrize("number", [None, float("nan"), float("inf")])
@pytest.mark.parametrize("of", ["psi", "ks_2samp", "betabinom_sf"])
def test_2_a_result_that_is_no_number_is_a_failed_calculation(ready, monkeypatch, of, number):
    """It would otherwise compare as below every limit. The window is one where all three are worked out."""
    project, photo = ready
    odd = [dict(dark(f), score=.95) for f in normal(39, seed=43)]
    assert project.feed(odd)[1][-1].level == 1
    monkeypatch.setattr(gate.dm, of, lambda *_: (number, number) if of == "ks_2samp" else number)
    assert project.leave(photo) == {photo.id: gate.FAILED}
    assert project.feed(normal(1, seed=44))[1][0].reason == gate.FAILED and project.term().ended is None


def test_2_too_few_scores_in_a_full_window_are_a_severe_change_by_themselves():
    """Why ``_assess`` has no rule of its own for a full window with fewer than 100 whole photos: the others are outside
    every range, and more than half is severe against the widest reference that is allowed."""
    whole = [tuple(found[key] for key in gate._VALUES) for found in normal(99)]
    for m in (30, 49, 50, 99, 100, 200, 300, 1000):
        ref = deepcopy(REFERENCE)
        for key, part in ref["inputs"].items():
            lo, hi = part["range"]["lo"], part["range"]["hi"]
            ref["inputs"][key] = summary([lo] * (m // 2) + [hi] * (m - m // 2))
        assert gate._whole(ref, "m") and gate._assess(ref, whole + [gate._LOST] * 101)[0] == 2


def test_2_a_failed_calculation_is_a_recheck_and_does_not_stay_allowed(ready, monkeypatch):
    project, photo = ready
    monkeypatch.setattr(gate.dm, "psi", lambda *_: 1 / 0)
    failed = project.feed(normal(1, seed=40))
    assert failed[1][0].reason == gate.FAILED
    assert project.leave(photo) == {photo.id: gate.FAILED}
    monkeypatch.undo()
    assert project.leave(photo) == {} and project.leave(failed[0][0]) == {failed[0][0].id: gate.NOT_ALLOWED}


def test_2_a_ledger_without_terms_lets_nothing_pass(tmp_path):
    project = Project(tmp_path / "v2", tables=False)
    photo = project.photo(normal(1)[0])
    assert photo.intake is None and project.judge(photo).reason == gate.NO_TERM
    assert project.leave(photo) == {photo.id: gate.NO_TERM}
    with pytest.raises(gate.Refused):
        project.begin()
    with project.open() as db:   # none of the questions creates anything
        assert not gate._stored(db)
    assert project.migrate() is False and project.migrate() is False
    assert project.judge(project.photo(normal(1)[0])).reason == gate.NO_TERM and project.begin().ended is None


# ---------------------------------------------------------------- 4: closing, and stops in the middle

def test_4_the_photo_that_shows_the_change_ends_the_term_for_every_input(ready):
    project, photo = ready
    uid = project.term().uid
    photos, answers = project.feed([dark(f) for f in normal(80, seed=50)])
    index = next(i for i, a in enumerate(answers) if a.ended)
    ended = project.term()
    assert answers[index].reason == gate.CHANGED and not any(a.allowed for a in answers)
    assert (ended.uid, ended.endedCause, ended.photo, ended.input) == (uid, gate.DRIFT, photos[index].id, CAMERA)
    assert {a.reason for a in answers[index + 1:]} == {gate.CLOSED}
    assert project.leave(photo) == {photo.id: gate.CLOSED}
    # What it concerns is fixed by rows nobody can change: the one pass inside the window that ended the term.
    with project.open() as db:
        assert gate.closing_window(db, uid) == gate.exposed(db, uid) == [photo.id] and ended.allowed == 1


def test_10_the_passes_that_are_turned_and_the_passes_a_person_is_shown(ready):
    """Two lists: inside the window that ended the term, and everything the input was allowed in the term."""
    project, first = ready
    project.feed(normal(199, seed=45), camera="line:1")
    passed, others = [first.id], []
    for one, two in zip(normal(230, seed=46), normal(230, seed=47)):
        for camera, found, into in ((CAMERA, one, passed), ("line:1", two, others)):
            photos, answers = project.feed([found], camera=camera)
            into += [photos[0].id] if answers[0].allowed else []
    for found in normal(80, seed=48):               # the other input goes on between them, inside the same window
        if project.feed([dark(found)])[1][0].ended:
            break
        project.feed([found], camera="line:1")
    term = project.term()
    with project.open() as db:
        assert gate.exposed(db, term.uid) == passed and len(passed) == 231 and others
        turned = gate.closing_window(db, term.uid)
    assert turned == passed[-term.allowed:] and 0 < len(turned) < 200


def test_4_every_photo_outside_its_range_still_ends_the_term(project):
    """The check of the single photo comes after the window is judged, not instead of it."""
    answers = project.feed([dark(f) for f in normal(100, seed=51)])[1]
    assert answers[-1].reason == gate.CHANGED


def routes(project, *names):
    with project.open() as db:
        if "hook" in names:
            db.execute("insert into mes.hook values(1,'http://127.0.0.1:9/x','s')")
        if "mail" in names:
            db.execute("insert into mes.mail_route values(1,'[]',null,null)")


@pytest.mark.parametrize("names", [(), ("hook",), ("mail",), ("hook", "mail")])
def test_10_one_change_is_told_once_on_every_route_there_is(ready, names):
    """The ended term is the event: it is there without a route too."""
    project, _ = ready
    routes(project, *names)
    project.feed([dark(f) for f in normal(100, seed=52)], notice=dict(project="p", inputName="카메라"))
    assert project.term().endedCause == gate.DRIFT
    for route, table in (("hook", "outbox"), ("mail", "mail_outbox")):
        bodies = [json.loads(body) for body, in project.rows(f"select body from mes.{table}")]
        assert [(b["type"], b["state"], b["eventId"]) for b in bodies] == (
            [("drift_watch", "held", project.term().uid)] if route in names else [])
        assert all(b["message"].startswith("카메라: 최근 사진 200장 중") for b in bodies)


def test_10_an_alert_that_never_arrives_changes_nothing_about_the_hold(ready):
    project, photo = ready
    routes(project, "hook", "mail")
    project.close()
    closed = project.term()
    with project.open() as db:                      # what the senders do with an alert they give up
        for table in ("outbox", "mail_outbox"):
            db.execute(f"update mes.{table} set attempts=10")
            db.execute(f"delete from mes.{table}")
    assert project.term() == closed and project.leave(photo) == {photo.id: gate.CLOSED}
    assert project.begin(gate.UPDATED).hold == closed.uid


class Between:
    """A connection that lets one statement fail, or go missing without a word."""

    def __init__(self, db, start, how):
        self.db, self.start, self.how = db, start, how

    @property
    def in_transaction(self):
        return self.db.in_transaction

    def execute(self, sql, *args):
        if sql.startswith(self.start):
            if self.how == "error":
                raise sqlite3.OperationalError("disk I/O error")
            return self.db.execute("select 1 where 0")
        return self.db.execute(sql, *args)


@pytest.mark.parametrize("how", ["error", "nothing"])
@pytest.mark.parametrize("statement", ["insert into mes.outbox", "insert into mes.mail_outbox", "insert into mes.watch_photo",
                                       "update mes.watch_term"])
def test_4_a_row_that_is_not_written_while_closing_leaves_nothing_and_no_answer(ready, statement, how):
    project, photo = ready
    routes(project, "hook", "mail")
    project.feed([dark(f) for f in normal(59, seed=53)])
    before, known, last = project.rows(), project.known, project.photo(dark(normal(1, seed=54)[0]))
    known = project.known
    with pytest.raises((sqlite3.OperationalError, RuntimeError)), project.open() as db:
        with gate.writing(Between(db, statement, how), note=project.keep) as write:
            gate.gate(write, last, basis=BASIS, known=known, now=project.now + 1)
    assert project.rows() == before and project.term().ended is None and project.known == known
    assert not project.rows("select 1 from mes.outbox union all select 1 from mes.mail_outbox")
    assert project.judge(last).reason == gate.CHANGED      # the same photo again finds the same
    assert project.leave(photo) == {photo.id: gate.CLOSED}


@pytest.mark.parametrize("statement", ["insert into mes.watch_photo", "insert into mes.watch_intake",
                                       "insert into mes.watch_term", "update mes.watch_term", "update mes.watch_intake"])
def test_4_a_write_that_did_not_happen_is_an_error(ready, statement):
    project, photo = ready
    photos = [project.photo(found) for found in normal(2, seed=49)]
    term, known = project.term(), project.known
    calls = {"insert into mes.watch_photo": lambda w: gate.gate(w, photos[0], basis=BASIS, known=known, now=project.now),
             "insert into mes.watch_intake": lambda w: gate.receive(w, source=gate.LINE, input="line:1", request="r", basis=BASIS,
                                                                    known=known, now=project.now),
             "update mes.watch_intake": lambda w: gate.gate(w, replace(photos[1], digest=photo.digest), basis=BASIS, known=known)}
    begin = lambda w: gate.begin(w, cause=gate.UPDATED, model="m", basis=BASIS, reference=REFERENCE, request="r",  # noqa: E731
                                 expected=term.uid, known=known)
    with pytest.raises(RuntimeError, match="did not take"), project.open() as db:
        with gate.writing(Between(db, statement, "nothing"), note=project.keep) as write:
            calls.get(statement, begin)(write)
    assert project.term() == term and len(project.rows()) == 200


CRASH = """
import json, os, signal, sys
from pathlib import Path
from backend.api.v2 import decision_records as ledger, drift_terms as gate
where, known, photo, now = json.loads(sys.argv[1])
def stop(*_, **__):
    os.kill(os.getpid(), signal.SIGKILL)
stage = sys.argv[2]
def note(new):
    (Path(where) / "position.json").write_text(json.dumps(gate.advance(known, new)), encoding="utf-8")
    if stage == "noted":
        stop()
with ledger.connection(Path(where)) as db, gate.writing(db, note=note) as write:
    if stage == "computed":
        original = gate._assess
        gate._assess = lambda *a: (original(*a), stop())
    if stage == "closed":
        gate._announce = stop
    answer = gate.gate(write, gate.Photo(**photo), basis="designation-1", known=known, now=now)
    if stage == "announced":
        stop()
print(answer.reason, flush=True)
stop()                          # committed, and the answer never sent
"""


@pytest.mark.skipif(sys.platform == "win32", reason="SIGKILL")
@pytest.mark.parametrize("stage", ["computed", "closed", "announced", "noted", "committed"])
def test_4_7_a_stop_at_any_point_leaves_all_of_it_or_nothing(ready, stage):
    project, photo = ready
    project.feed([dark(f) for f in normal(59, seed=55)])
    before, last = project.rows(), project.photo(dark(normal(1, seed=56)[0]))
    done = subprocess.run([sys.executable, "-c", CRASH, json.dumps(
        [str(project.directory), project.known, last.__dict__, project.now + 1]), stage],
        capture_output=True, text=True, cwd=Path(__file__).resolve().parents[2], timeout=120, env=os.environ)
    assert done.returncode == -signal.SIGKILL, done.stderr
    term, told = project.term(), project.directory / "position.json"
    assert told.exists() == (stage in ("noted", "committed"))
    if told.exists():
        project.known = json.loads(told.read_text(encoding="utf-8"))
        assert project.known["ended"] is True
    if stage == "noted":                        # the settings know of a closing the ledger does not have
        assert term.ended is None and project.rows() == before
        assert project.leave(photo) == {photo.id: gate.SEPARATED} and project.judge(last).reason == gate.SEPARATED
        assert project.begin(gate.UPDATED).holdKind == gate.BY_RESTORE and project.release().ended is None
    elif stage == "committed":
        assert done.stdout.strip() == gate.CHANGED and term.endedCause == gate.DRIFT
        assert project.rows() == [*before, (last.id, 0)]
        assert project.judge(last).reason == gate.REPEATED    # the request again: one row, one closing
        assert project.leave(photo) == {photo.id: gate.CLOSED}
    else:
        assert term.ended is None and project.rows() == before
        assert project.judge(last).reason == gate.CHANGED


def test_4_a_photo_lost_in_a_stop_counts_against_the_input(ready):
    """59 of 199 outside, the 60th is lost in a stop and never sent again, then an ordinary one."""
    project, photo = ready
    project.feed([dark(f) for f in normal(59, seed=57)])
    project.photo(dark(normal(1, seed=58)[0]))
    assert project.term().ended is None
    assert project.feed(normal(1, seed=58))[1][0].reason == gate.CHANGED
    assert project.leave(photo) == {photo.id: gate.CLOSED}


def test_4_a_photo_lost_long_ago_says_nothing_about_the_window(ready):
    project, _ = ready
    for found in normal(100, seed=59):
        project.photo(found)
    project.now += gate.IDLE + 60
    assert {a.reason for a in project.feed(normal(199, seed=59))[1]} == {gate.COLLECTING}


def test_4_photos_lost_before_the_first_verdict_of_an_input_count(ready):
    project, photo = ready
    for found in normal(99, seed=59):
        project.photo(found, camera="line:new")
    assert project.leave(photo) == {}
    assert project.feed(normal(1, seed=58), camera="line:new")[1][0].reason == gate.CHANGED
    assert project.leave(photo) == {photo.id: gate.CLOSED}


def test_5_what_storing_counts_as_lost_handing_out_counts_too(ready):
    project, photo = ready
    for found in normal(40, seed=59):
        project.photo(found)
    assert project.leave(photo) == {}                     # they may still wait for their turn in the folder
    assert project.feed(normal(1, seed=58))[1][0].reason == gate.CAUTION
    assert project.leave(photo) == {photo.id: gate.CAUTION}


def test_5_a_line_request_without_an_answer_is_lost_after_a_minute(project):
    """Nothing newer has to come for it, and a process that starts again finds the same."""
    photo = project.feed(normal(200), camera="line:1")[0][-1]
    for found in normal(40, seed=59):
        project.photo(found, camera="line:1")
    assert project.leave(photo, now=project.now + gate.LINE_ANSWERED) == {}
    assert project.leave(photo, now=project.now + gate.LINE_ANSWERED + 1) == {photo.id: gate.CAUTION}
    again = Project(project.directory, tables=False)
    again.known, again.now = project.known, project.now + gate.LINE_ANSWERED + 1
    assert again.leave(photo) == {photo.id: gate.CAUTION}


def test_4_a_lost_photo_that_comes_back_takes_its_place(ready):
    """A line sends the request again after a stop: the first receipt, and no gap any more."""
    project, _ = ready
    lost = [project.photo(found) for found in normal(30, seed=59)]
    assert project.feed(normal(1, seed=58))[1][0].reason == gate.CAUTION
    for photo in lost:
        assert project.receive(photo.request) == photo.intake
        project.judge(photo)
    assert project.feed(normal(1, seed=56))[1][0].allowed


# ---------------------------------------------------------------- 1, 7: two at a time, and restarts

def test_1_two_photos_at_once_take_two_places(project):
    """Both start from 198: one becomes the 199th, only the other the 200th. Where the one received later comes first, the
    other has only 199 up to it, and the next photo is the first to pass."""
    project.feed(normal(198, seed=60))
    photos = [project.photo(found) for found in normal(2, seed=61)]
    start, answers = threading.Barrier(2), {}

    def work(photo):
        with project.open() as db:
            start.wait()
            with gate.writing(db, note=project.keep) as write:
                answers[photo.id] = gate.gate(write, photo, basis=BASIS, known=project.known, now=project.now + 1)
                time.sleep(.05)
    threads = [threading.Thread(target=work, args=(photo,)) for photo in photos]
    [t.start() for t in threads], [t.join(30) for t in threads]
    rows, first, second = project.rows(), *(p.id for p in photos)
    assert len(rows) == 200 and {k: int(a.allowed) for k, a in answers.items()} == dict(rows[-2:])
    assert rows[-2:] in ([(first, 0), (second, 1)], [(second, 0), (first, 0)])
    assert project.judge(project.photo(normal(1, seed=62)[0]), now=project.now + 2).allowed


def test_4_a_pass_waiting_for_the_lock_of_the_closing_photo_is_refused(ready):
    """The pass is asked for while the photo that ends the term is still being stored."""
    project, photo = ready
    project.feed([dark(f) for f in normal(59, seed=62)])
    last, held, seen = project.photo(dark(normal(1, seed=63)[0])), threading.Event(), {}

    def closing():
        with project.write() as write:
            held.set()
            time.sleep(.2)
            seen["closing"] = gate.gate(write, last, basis=BASIS, known=project.known, now=project.now + 1).reason
    thread = threading.Thread(target=closing)
    thread.start()
    held.wait(10)
    seen["leave"] = project.leave(photo)
    thread.join(30)
    assert seen == dict(closing=gate.CHANGED, leave={photo.id: gate.CLOSED})


def test_7_answers_do_not_depend_on_memory(tmp_path):
    """The same photos, with every connection new and with one kept open, get the same answers."""
    founds = normal(210, seed=64) + [dark(f) for f in normal(70, seed=65)] + normal(20, seed=66)
    apart, together = Project(tmp_path / "a"), Project(tmp_path / "b")
    apart.begin(), together.begin()
    one = [(a.allowed, a.reason, a.level) for a in (apart.judge(apart.photo(found)) for found in founds)]
    two = [(a.allowed, a.reason, a.level) for a in together.feed(founds)[1]]
    assert one == two and {gate.CHANGED, gate.CLOSED, None} <= {reason for _, reason, _ in one}


# ---------------------------------------------------------------- major 2 and 3, 5, 6: terms

def test_3_terms_receipts_and_photos_are_only_added(ready):
    project, photo = ready
    project.photo(normal(1, seed=69)[0])
    term, before = project.term(), {t: project.rows(f"select * from mes.{t}") for t in gate.TABLES}
    refused = ["delete from mes.watch_term", "update mes.watch_term set basis='other'", "delete from mes.watch_photo",
               "update mes.watch_term set ended=1,endedCause='replaced',hold='x'",
               "update mes.watch_photo set allowed=1", "delete from mes.watch_intake", "update mes.watch_intake set at=1",
               "update mes.watch_intake set settled='x' where id=1", "update mes.watch_intake set settled='x',part='y' where id=201",
               # an end under the number of another one: REPLACE would remove that receipt
               "update or replace mes.watch_intake set settled='x',endChain='c',endStep=(select endStep from mes.watch_intake "
               "where id=1) where id=201",
               # a second open term, a term that skips the last one, a photo or a receipt of another term
               f"insert into mes.watch_term(uid,version,before,cause,request,at) values('u',1,'{term.uid}','released','r',1)",
               "insert into mes.watch_intake(uid,term,input,source,request,at) values('u',99,'i','live','r',1)",
               "insert into mes.watch_intake(uid,term,input,source,request,at) values('u',1,'i','upload','r',1)",
               "insert into mes.watch_photo(id,term,input,intake,at,allowed) values('x',99,'i',201,1,0)",
               "insert into mes.watch_photo(id,term,input,intake,at,allowed) values('x',1,'other',201,1,0)",
               f"insert into mes.watch_photo(id,term,input,intake,at,allowed) values('x',1,'{CAMERA}',999,1,0)",
               # a pass without a hash, and the hash of a photo that is there
               f"insert into mes.watch_photo(id,term,input,intake,at,allowed,score) values('x',1,'{CAMERA}',201,1,1,.1)",
               f"insert into mes.watch_photo(id,term,input,intake,digest,at,allowed) values('x',1,'{CAMERA}',201,'{photo.digest}',1,0)"]
    for statement in refused:
        with pytest.raises(sqlite3.IntegrityError), project.open() as db:
            db.execute(statement)
    assert {t: project.rows(f"select * from mes.{t}") for t in gate.TABLES} == before
    closed = project.close()
    for statement in ("update mes.watch_term set ended=null,endedCause=null", "update mes.watch_term set ended=2",
                      f"insert into mes.watch_photo(id,term,input,intake,digest,at,allowed,score) values('x',{closed.id},'{CAMERA}',201,'d',1,1,.1)",
                      "insert into mes.watch_term(uid,version,cause,request,at) values('u',1,'released','r',1)"):
        with pytest.raises(sqlite3.IntegrityError), project.open() as db:
            db.execute(statement)


@pytest.mark.parametrize("verb", ["replace", "insert or replace", "insert or ignore", "upsert"])
@pytest.mark.parametrize("table", gate.TABLES)
def test_3_no_form_of_insert_changes_or_removes_a_row(ready, table, verb):
    """The connection's ``recursive_triggers`` stays off, as the product has it: REPLACE does not ask the delete triggers."""
    project, _ = ready
    if table == "watch_term":
        project.close()
    waiting = project.receive("waiting")
    rows = project.rows(f"select * from mes.{table} order by 1")
    keys = dict(watch_term=("id", "uid", "request", "step"), watch_intake=("id", "uid", "request"), watch_photo=("seq", "id", "intake"))[table]
    with project.open() as db:
        assert db.execute("pragma recursive_triggers").fetchone() == (0,)
        columns = [row[1] for row in db.execute(f"pragma mes.table_info({table})")]
        free, = db.execute("select max(id) from mes.watch_intake where uid=?", (waiting,)).fetchone()
        last = gate.current(db).uid
    for same in ((), *[(key,) for key in keys], keys):      # none, which is taken; each key by itself, the others new
        row = dict(zip(columns, rows[-1], strict=True))
        row.update({key: 10 ** 6 if isinstance(row[key], int) else "new" for key in keys if key not in same})
        if "digest" in row:
            row.update(digest="new", allowed=0, intake=row["intake"] if "intake" in same else free)
        else:
            row.update(dict(settled=None) if table == "watch_intake" else
                       dict(before=last, ended=None, endedCause=None, hold=None, holdKind=None))
        sql = (f"{'insert' if verb == 'upsert' else verb} into mes.{table} values({','.join('?' * len(row))})"
               + (f" on conflict do update set {keys[1]}='changed'" if verb == "upsert" else ""))
        if not same:
            with project.open() as db:
                db.execute("begin immediate")
                assert db.execute(sql, tuple(row.values())).rowcount == 1
                db.rollback()
            continue
        with pytest.raises(sqlite3.IntegrityError), project.open() as db:
            db.execute(sql, tuple(row.values()))
    assert project.rows(f"select * from mes.{table} order by 1") == rows


def test_3_both_lookups_of_every_photo_use_their_index(project):
    """Without them each photo reads the whole term: no wrong answer, but a line that waits."""
    with project.open() as db:
        for sql, index in (("select max(intake) from mes.watch_photo where term=1 and input='i'", "watch_photo_input"),
                           ("select 1 from mes.watch_photo where term=1 and digest='d'", "watch_photo_digest"),
                           ("select max(id) from mes.watch_intake where term=1 and input='i' and endStep is not null",
                            "watch_intake_input"),
                           ("select id from mes.watch_intake where input='i' and id<=9 order by id desc", "autoindex_watch_intake")):
            assert index in str(db.execute("explain query plan " + sql).fetchall())


DAMAGED = {
    "no delete trigger": ["drop trigger mes.watch_photo_kept"],
    "another trigger of the name": ["drop trigger mes.watch_photo_kept",
                                    "create trigger mes.watch_photo_kept before delete on watch_photo begin select 1; end"],
    "a trigger more": ["create trigger mes.more before insert on watch_photo begin select raise(ignore); end"],
    "no index": ["drop index mes.watch_photo_digest"], "a column more": ["alter table mes.watch_photo add column more"],
    "no table": ["drop table mes.watch_intake"],
    "no constraints": ["create temp table saved as select * from mes.watch_photo", "drop table mes.watch_photo",
                       "create table mes.watch_photo as select * from temp.saved"]}


@pytest.mark.parametrize("damage", DAMAGED)
def test_8_tables_that_are_not_exactly_these_let_nothing_pass_until_repaired_and_released(ready, damage):
    project, photo = ready
    term, fresh = project.term(), project.photo(normal(1, seed=68)[0])
    before = {t: project.rows(f"select * from mes.{t} order by 1") for t in gate.TABLES}
    with project.open() as db:
        for statement in DAMAGED[damage]:
            db.execute(statement)
    assert project.judge(fresh).reason == gate.UNSOUND and project.leave(photo) == {photo.id: gate.UNSOUND}
    assert project.admitted() is None
    with pytest.raises(gate.Refused):
        project.begin(gate.UPDATED)
    assert project.migrate() is True and project.migrate() is False
    after = {t: project.rows(f"select * from mes.{t} order by 1") for t in gate.TABLES}
    assert after["watch_photo"] == before["watch_photo"] and len(after["watch_term"]) == 2
    held = project.term()
    assert (held.cause, held.before, held.hold, held.holdKind) == (gate.REPAIRED, term.uid, held.uid, gate.BY_RESTORE)
    assert project.leave(photo) == {photo.id: gate.SEPARATED}
    assert project.begin(gate.UPDATED).ended is not None
    assert project.release().ended is None
    # Without its receipt nobody can say any more what the pass was given for.
    assert project.leave(photo) == {photo.id: gate.NOT_ALLOWED if damage == "no table" else gate.CLOSED}


def test_8_rows_that_no_longer_fit_are_kept_beside_the_repaired_table(ready):
    project, _ = ready
    with project.open() as db:
        db.execute("create temp table saved as select * from mes.watch_photo")
        db.execute("drop table mes.watch_photo")
        db.execute("create table mes.watch_photo as select * from temp.saved")
        db.execute("insert into mes.watch_photo select * from temp.saved where seq=200")
    assert project.migrate() is True and len(project.rows()) == 200
    aside, = [name for name, in project.rows("select name from mes.sqlite_master where name like 'aside_%'")]
    assert project.rows(f"select count(*) from mes.{aside}") == [(201,)]


@pytest.mark.parametrize("cause", [gate.DESIGNATED, gate.REFERENCED, gate.UPDATED, gate.RESTORED, gate.UNDESIGNATED])
def test_5_a_term_appended_while_a_pass_is_in_flight_ends_that_pass(ready, cause):
    """The pass was allowed under the open term; another term follows before it is handed out."""
    project, photo = ready
    assert project.leave(photo) == {}
    before = project.term()
    project.take_off() if cause == gate.UNDESIGNATED else project.begin(cause)
    assert project.leave(photo) == {photo.id: gate.OTHER_BASIS if cause == gate.UNDESIGNATED else gate.CLOSED}
    assert project.term().id == before.id + 1
    with project.open() as db:
        assert gate.current(db, where="where id=?", values=(before.id,)).endedCause == gate.REPLACED


def test_5_a_pass_of_a_closed_term_stays_refused_after_the_release(ready):
    project, photo = ready
    project.close()
    project.release()
    assert project.leave(photo) == {photo.id: gate.CLOSED}
    project.feed(normal(200, seed=70))
    assert project.leave(photo) == {photo.id: gate.CLOSED}


def test_a_photo_judged_across_a_new_term_does_not_pass(ready):
    project, _ = ready
    scoring = project.photo(normal(1, seed=71)[0])
    project.begin(gate.REFERENCED)
    assert project.judge(scoring).reason == gate.ADMISSION


@pytest.mark.parametrize("cause", [gate.REFERENCED, gate.UPDATED, gate.RESTORED, gate.DESIGNATED])
def test_6_only_a_release_lifts_a_hold(ready, cause):
    project, _ = ready
    closed = project.close()
    term = project.begin(cause, actor="manager", note="다시 지정" if cause == gate.DESIGNATED else None)
    assert (term.endedCause, term.hold) == (gate.HELD, term.uid if cause == gate.RESTORED else closed.uid)
    assert not any(a.allowed for a in project.feed(normal(201, seed=72))[1])
    for incomplete in (dict(actor=None), dict(note=" "), dict(model="other"), dict(expected=closed.uid)):
        with pytest.raises(gate.Stale):
            project.release(**incomplete)
    assert project.release().hold is None
    assert not any(a.allowed for a in project.feed(normal(199, seed=73))[1])


def test_6_a_hold_survives_taking_the_model_off_and_designating_it_again(ready):
    project, _ = ready
    closed = project.close()
    project.begin(gate.UNDESIGNATED, model=None, basis=None, reference=None, actor="manager", note="점검")
    assert project.begin(actor="manager", note="다시 지정").hold == closed.uid
    assert project.release().ended is None


OTHER = dict(model="n", basis="designation-2", reference=dict(REFERENCE, modelId="n"))


def test_6_another_model_lifts_the_hold_of_a_change_only_by_a_person_with_a_reason(ready):
    project, _ = ready
    closed = project.close()
    for incomplete in ({}, dict(actor="manager"), dict(note="교체"), dict(actor="server", note="교체")):
        term = project.begin(**dict(OTHER, **incomplete))
        assert (term.hold, term.holdKind) == (closed.uid, gate.BY_DRIFT)
    term = project.begin(**dict(OTHER, model="o", reference=dict(REFERENCE, modelId="o")), actor="manager", note="새 모델로 교체")
    assert (term.hold, term.holdKind, term.ended) == (None, None, None)


@pytest.mark.parametrize("why", ["restore", "restore on a hold", "no match", "no match on a hold"])
def test_8_the_hold_of_a_restore_or_a_mismatch_ends_only_by_a_release(ready, why):
    """Another model does not lift it; it names the term that started it; what was held before can still be read."""
    project, photo = ready
    closed = project.close() if "on a hold" in why else None
    if "restore" in why:
        held = project.begin(gate.RESTORED)
    else:
        project.known = dict(project.known, digest="of-another-ledger")
        held = project.begin(gate.REFERENCED)
    assert (held.hold, held.holdKind, held.endedCause) == (held.uid, gate.BY_RESTORE, gate.HELD)
    project.begin(gate.UPDATED)
    other = project.begin(**OTHER, actor="manager", note="새 모델로 교체")
    assert (other.hold, other.holdKind, other.endedCause) == (held.uid, gate.BY_RESTORE, gate.HELD)
    project.basis = "designation-2"
    assert not any(a.allowed for a in project.feed(normal(201, seed=74))[1])
    with project.open() as db:
        standing = gate.holds(db)
        assert [t.uid for t in standing] == [held.uid, *([closed.uid] if closed else [])]
        if closed:
            assert gate.exposed(db, closed.uid) == [] and standing[1].input == "folder:other"
    released = project.release(**OTHER)
    assert (released.hold, released.ended) == (None, None) and project.leave(photo) == {photo.id: gate.CLOSED}
    with project.open() as db:
        assert gate.holds(db) == []


@pytest.mark.parametrize("actor", [None, "", "  ", "\t", "process-token", "server", " server "])
def test_6_only_a_person_releases(ready, actor):
    project, _ = ready
    closed = project.close()
    with pytest.raises(gate.Refused):
        project.release(actor=actor)
    assert project.term() == closed


def test_6_a_hold_of_the_older_watch_moves_with_its_number(tmp_path):
    project = Project(tmp_path / "v2")
    for wrong in (dict(older_hold=None), dict(older_hold=True), dict(older_hold="3"), dict(cause=gate.UPDATED, older_hold=3)):
        with pytest.raises(gate.Refused):
            project.begin(**dict(dict(cause=gate.MIGRATED), **wrong))
    moved = project.begin(gate.MIGRATED, request="older-hold-3", older_hold=3)
    assert (moved.hold, moved.holdKind, moved.olderHold, moved.endedCause) == (moved.uid, gate.BY_DRIFT, 3, gate.HELD)
    assert project.begin(gate.MIGRATED, request="older-hold-3", older_hold=3, expected=None) == moved
    assert project.begin(gate.UPDATED).hold == moved.uid
    assert project.release().ended is None


@pytest.mark.parametrize("facts", [
    dict(request=""), dict(request="  "), dict(request=None), dict(basis=None), dict(basis=" "), dict(model=None),
    dict(model=""), dict(cause="other"), dict(cause=gate.REPAIRED), dict(cause=gate.UNDESIGNATED),
    dict(cause=gate.UNDESIGNATED, model=None, basis=None)])
@pytest.mark.parametrize("cause", [gate.DESIGNATED, gate.RESTORED])
def test_6_a_term_that_is_not_whole_does_not_begin(ready, cause, facts):
    project, photo = ready
    before = project.term()
    with pytest.raises(gate.Refused):
        project.begin(**dict(dict(cause=cause), **facts))
    assert project.term() == before and project.leave(photo) == {}


def test_8_after_a_restore_nothing_passes_until_a_release(ready):
    project, photo = ready
    assert project.begin(gate.RESTORED).endedCause == gate.HELD
    assert not any(a.allowed for a in project.feed(normal(201, seed=74))[1])
    project.release()
    assert project.leave(photo) == {photo.id: gate.CLOSED}
    assert project.feed(normal(200, seed=75))[1][-1].allowed


def test_the_same_event_starts_one_term(ready):
    project, _ = ready
    closed = project.close()
    first = project.release(request="release-1", expected=closed.uid)
    assert project.release(request="release-1", expected=closed.uid) == first
    with pytest.raises(gate.Stale):                      # a second manager who still looks at the closed term
        project.release(request="release-2", expected=closed.uid)
    with pytest.raises(gate.Stale):                      # nothing is held any more
        project.release()
    project.begin(gate.REFERENCED)
    with pytest.raises(gate.Stale):                      # an old request does not come back to life
        project.release(request="release-1", expected=closed.uid)


@pytest.mark.parametrize("change", [
    dict(cause=gate.UPDATED), dict(OTHER), dict(basis="designation-2"), dict(reference=None),
    dict(reference=dict(REFERENCE, builtAt="later")), dict(actor="another"), dict(note="다른 메모"), dict(expected="another")])
def test_the_same_request_with_other_content_is_refused(ready, change):
    project, _ = ready
    kept = project.term()
    sent = dict(cause=gate.REFERENCED, request="r-1", actor="manager", note="메모", expected=kept.uid)
    begun = project.begin(**sent)
    assert project.begin(**sent) == begun
    with pytest.raises(gate.Stale):
        project.begin(**dict(sent, **change))
    assert project.term() == begun


def test_two_releases_at_once_start_one_term(ready):
    project, _ = ready
    closed, results = project.close(), []
    known = project.known

    def work(name):
        try:
            with project.write(keep=False) as write:
                results.append(gate.begin(write, cause=gate.RELEASED, model="m", basis=BASIS, reference=REFERENCE, actor=name,
                                          note="확인", request=name, expected=closed.uid, known=known))
        except gate.Stale:
            results.append(None)
    threads = [threading.Thread(target=work, args=(name,)) for name in ("a", "b")]
    [t.start() for t in threads], [t.join(30) for t in threads]
    assert sum(r is not None for r in results) == 1 and project.term().id == closed.id + 1


def test_a_stop_between_the_settings_and_the_ledger_leaves_the_project_closed(ready):
    """Whichever file was written, the two no longer belong together, also when the model's name is the same."""
    project, photo = ready
    kept = project.known
    # The settings already say the new designation, the ledger not yet.
    assert project.leave(photo, basis="designation-2") == {photo.id: gate.OTHER_BASIS}
    # The ledger has the new term, the settings were not written.
    begun = project.begin(gate.REFERENCED, keep=False, request="reference-1")
    assert project.known == kept and project.admitted() is None and project.leave(photo) == {photo.id: gate.SEPARATED}
    # The same request again finishes nothing; a person looks first.
    with pytest.raises(gate.Stale):
        project.begin(gate.REFERENCED, request="reference-1", expected=kept["term"])
    assert project.term() == begun and "apart" in project.known
    assert project.release().ended is None and project.feed(normal(1, seed=76))[1][0].reason == gate.COLLECTING


@pytest.mark.parametrize("state", ["before the closing", "another ledger", "two photos behind"])
def test_the_same_request_does_not_complete_from_any_other_state(ready, state):
    project, _ = ready
    kept = project.term()
    known = project.known
    if state == "before the closing":        # the settings know the change, the ledger that comes back does not
        keep(project, "open")
        project.close()
        known = project.known
        swap(project, "open")
        with pytest.raises(gate.Stale):
            project.begin(request=kept.request, expected=None)
        return nothing_passes(project, None)
    if state == "two photos behind":
        project.feed(normal(2, seed=77))
    begun = project.begin(gate.REFERENCED, keep=False, request="r-1", known=known)
    assert begun.holdKind == (gate.BY_RESTORE if state == "two photos behind" else None)
    if state == "another ledger":
        known = dict(known, digest="of-another-ledger")
    with pytest.raises(gate.Stale):
        project.begin(gate.REFERENCED, request="r-1", expected=kept.uid, known=known)


# ---------------------------------------------------------------- major 4: a row is not a permission

def test_a_row_without_the_right_to_pass_never_leaves(ready):
    project, allowed = ready
    photos, answers = project.feed([dark(normal(1, seed=80)[0]), None])
    assert [a.reason for a in answers] == [gate.OUTSIDE, gate.UNMEASURED]
    rejected = project.photo(normal(1, seed=83)[0], candidate=False)   # judged, but no pass by the model itself
    assert project.judge(rejected).reason == gate.NO_CANDIDATE
    stranger, others = project.photo(normal(1, seed=81)[0]), [*photos, rejected]
    assert project.leave(allowed, *others, stranger) == {p.id: gate.NOT_ALLOWED for p in (*others, stranger)}


def test_an_allowed_pass_does_not_leave_while_its_input_is_at_caution(ready):
    project, photo = ready
    assert project.feed([dark(f) for f in normal(40, seed=82)])[1][-1].reason == gate.CAUTION
    assert project.leave(photo) == {photo.id: gate.CAUTION}


def test_a_pass_leaves_only_as_the_photo_and_input_it_was_allowed_for(ready):
    """A resend under a line key that has not been checked itself must not find the row of the first key."""
    project, photo = ready
    whole = asdict(photo)
    wrong = [dict(whole, **{key: value}) for key in gate._CLAIM for value in ("another", None) if whole[key] != value]
    wrong += [{k: v for k, v in whole.items() if k != key} for key in gate._CLAIM]
    assert len(wrong) == 17
    for claim in wrong:
        with project.write() as write:
            assert gate.leave(write, [claim], basis=BASIS, known=project.known, now=project.now) == {photo.id: gate.OTHER_PHOTO}
    assert project.leave(photo) == {}


@pytest.mark.parametrize("key", ["input", "source", "request", "part"])
def test_a_photo_is_judged_as_what_it_was_received_as(ready, key):
    project, _ = ready
    photo = project.photo(normal(1, seed=84)[0])
    assert project.judge(replace(photo, **{key: gate.LINE if key == "source" else "another"})).reason == gate.OTHER_PHOTO
    assert project.judge(photo).allowed        # the wrong one took nothing from it


# ---------------------------------------------------------------- major 7, 8: the ledger and its copies

def swap(project, name):
    """Put a kept copy of the ledger file in place of the present one."""
    shutil.copyfile(project.directory.parent / name, project.directory / ledger.FILE)


def keep(project, name):
    shutil.copyfile(project.directory / ledger.FILE, project.directory.parent / name)


def nothing_passes(project, photo):
    fresh = project.photo(normal(1, seed=90)[0])        # a ledger with a term keeps the receipt, and gives no pass for it
    assert project.judge(fresh).reason in (gate.SEPARATED, gate.NO_TERM) and project.admitted() is None
    if photo:
        assert project.leave(photo) == {photo.id: project.judge(fresh).reason}


def test_an_older_copy_from_before_the_closing_does_not_open_the_project(ready):
    project, photo = ready
    keep(project, "open")
    project.close()
    swap(project, "open")
    assert project.term().ended is None
    nothing_passes(project, photo)
    # Designating the model again does not lift it either; a release by a person does.
    assert project.begin(actor="manager", note="다시").ended is not None
    assert project.release().ended is None


@pytest.mark.parametrize("what", ["a photo", "a receipt"])
def test_an_older_copy_of_the_same_term_is_noticed_at_the_first_row_it_lacks(ready, what):
    project, photo = ready
    keep(project, "short")
    fresh = project.photo(normal(1, seed=91)[0])
    if what == "a photo":
        project.judge(fresh)
    swap(project, "short")
    nothing_passes(project, photo)


def test_a_copy_that_went_another_way_is_noticed_although_it_is_as_long(ready):
    project, photo = ready
    keep(project, "fork")
    before = project.known
    project.feed(normal(3, seed=92))
    known, project.known = project.known, before
    swap(project, "fork")
    project.feed(normal(3, seed=93))
    assert len(project.rows()) == 203 and project.known["seq"] == known["seq"]
    project.known = known
    nothing_passes(project, photo)


@pytest.mark.parametrize("behind", [1, 2])
def test_a_term_that_begins_any_write_after_the_settings_waits_for_a_person(ready, behind):
    project, _ = ready
    kept = project.known
    for n in range(behind):
        project.receive(f"unnoted-{n}", known=project.known)
    project.known = kept
    term = project.begin(gate.REFERENCED)
    assert (term.endedCause, term.holdKind) == (gate.HELD, gate.BY_RESTORE)


@pytest.mark.parametrize("known", [
    None, {}, "text", [], dict(term=""), dict(term=1), dict(term="foreign"), dict(number=True), dict(number=9), dict(number=-1),
    dict(ended=0), dict(ended=None), dict(ended=True), dict(seq=-1), dict(seq=402.), dict(seq=402.9), dict(seq=True),
    dict(seq="402"), dict(seq=0), dict(seq=401), dict(seq=403), dict(seq=10 ** 30), dict(digest=None), dict(digest=""),
    dict(digest="another"), dict(more=1), dict(receipts=-1), dict(receipts=None), "without digest"])
def test_8_a_position_that_is_not_exactly_the_ledgers_lets_nothing_pass(ready, known):
    project, photo = ready
    fresh = project.photo(normal(1, seed=95)[0])
    assert project.known["seq"] == 402         # the term, 200 photos received and judged, one more received
    if known == "without digest":
        known = {k: v for k, v in project.known.items() if k != "digest"}
    elif isinstance(known, dict) and known:
        known = dict(project.known, **known)
    own = project.known
    assert project.leave(photo, known=known) == {photo.id: gate.SEPARATED} and "apart" in project.known
    assert project.judge(fresh, known=known).reason == gate.SEPARATED
    assert project.leave(photo) == {photo.id: gate.SEPARATED}       # the mark stays, also with the right ledger
    project.known = own
    assert project.leave(photo) == {} and project.judge(fresh).allowed


def test_8_the_settings_only_move_forward(ready):
    project, _ = ready
    start = project.known
    project.feed(normal(1, seed=96))
    longer = project.known
    project.close()
    ended = project.known
    project.release()
    order = [start, longer, ended, project.known]
    for at, kept in enumerate(order):
        for to, new in enumerate(order):
            if to >= at:
                assert gate.advance(kept, new) == new
            else:
                with pytest.raises(gate.Stale):
                    gate.advance(kept, new)
    for wrong in (dict(longer, term="another"), dict(longer, digest="another"), dict(longer, seq=longer["seq"] - 1),
                  dict(longer, ended=True), None, {}):
        with pytest.raises(gate.Stale):
            gate.advance(longer, wrong)
    assert gate.advance(None, start) == gate.advance("unreadable", start) == start


def test_a_newer_ledger_with_older_settings_does_not_pass(ready):
    project, photo = ready
    old = project.known
    project.close()
    project.release()
    project.known = old
    nothing_passes(project, photo)


def test_a_ledger_of_another_project_with_the_same_model_does_not_pass(ready, tmp_path):
    project, photo = ready
    other = Project(tmp_path / "other")
    other.begin()
    other.feed(normal(200))
    shutil.copyfile(other.directory / ledger.FILE, project.directory / ledger.FILE)
    nothing_passes(project, photo)


def test_a_lost_ledger_is_not_a_new_installation(ready):
    project, photo = ready
    project.begin(gate.REFERENCED)
    before = project.known
    (project.directory / ledger.FILE).unlink()
    nothing_passes(project, photo)
    project.migrate()
    nothing_passes(project, photo)
    term = project.begin(actor="manager", note="다시 지정")
    assert term.ended is not None and term.id > before["number"]     # the settings move forward to it
    assert not any(a.allowed for a in project.feed(normal(201, seed=92))[1])
    project.release()
    assert project.feed(normal(200, seed=93))[1][-1].allowed


def test_a_ledger_of_another_version_does_not_pass_and_an_update_starts_a_term_of_this_one(ready, monkeypatch):
    project, photo = ready
    monkeypatch.setattr(gate, "VERSION", gate.VERSION + 1)
    assert project.leave(photo) == {photo.id: gate.NO_TERM} and project.admitted() is None
    begun = project.begin(gate.UPDATED)
    assert (begun.version, begun.ended) == (gate.VERSION, None) and project.leave(photo) == {photo.id: gate.CLOSED}


# ---------------------------------------------------------------- the settings first, the ledger second (ruling D4-2)

def full(_):
    raise OSError("no space")


def test_d2_without_the_settings_nothing_is_stored_and_the_caller_gets_the_error(ready):
    project, photo = ready
    fresh, kept = project.photo(normal(1, seed=94)[0]), project.known
    before = {t: project.rows(f"select * from mes.{t}") for t in (*gate.TABLES, "decisions")}
    project.keep = full
    with pytest.raises(gate.Unnoted) as error, project.write() as write:
        write.execute("insert into mes.decisions values('with it','2026-12-22','{}')")
        assert gate.gate(write, fresh, basis=BASIS, known=project.known, now=project.now).allowed
    assert error.value.reason == gate.UNNOTED
    for call in (lambda: project.receive("later"), lambda: project.begin(gate.REFERENCED)):
        with pytest.raises(gate.Unnoted):
            call()
    assert {t: project.rows(f"select * from mes.{t}") for t in before} == before and project.known == kept
    assert project.leave(fresh) == {fresh.id: gate.NOT_ALLOWED} and project.leave(photo) == {}
    del project.keep
    assert project.judge(fresh).allowed         # nothing was seen or lost: it goes on where it was


def test_d2_a_mark_that_cannot_be_kept_changes_no_answer_and_keeps_no_receipt(ready):
    project, photo = ready
    kept, project.keep = project.known, full
    project.known = dict(kept, digest="another")
    assert project.leave(photo) == {photo.id: gate.SEPARATED}
    with project.write() as write:              # the caller's own record of a photo without a pass is stored
        write.execute("insert into mes.decisions values('recheck','2026-12-22','{}')")
        assert gate.gate(write, photo, basis=BASIS, known=project.known, now=project.now).reason == gate.SEPARATED
    assert project.rows("select 1 from mes.decisions where id='recheck'") == [(1,)]
    with pytest.raises(gate.Unnoted):
        project.receive("later")
    assert project.rows("select count(*) from mes.watch_intake") == [(200,)]


class Stopped(BaseException):
    """The process ends here."""


@pytest.mark.parametrize("receipts", [0, 3])
def test_d2_after_a_stop_between_the_two_nothing_passes_until_a_release_that_names_the_number(ready, receipts):
    project, photo = ready
    fresh, tell = project.photo(normal(1, seed=94)[0]), project.keep

    def stops(new):
        tell(new)
        raise Stopped
    project.keep = stops
    with pytest.raises(Stopped), project.write() as write:
        if not receipts:
            gate.gate(write, fresh, basis=BASIS, known=project.known, now=project.now)
        for n in range(receipts):
            gate.receive(write, source=gate.LIVE, input=CAMERA, request=f"lost-{n}", basis=BASIS, known=project.known)
    project.keep = tell
    assert project.rows("select count(*) from mes.watch_intake") == [(201,)]
    assert project.leave(photo) == {photo.id: gate.SEPARATED} and project.judge(fresh).reason == gate.SEPARATED
    assert not any(a.allowed for a in project.feed(normal(201, seed=95))[1])     # nor does more of the same open it
    term = project.begin(gate.REFERENCED)       # another term keeps the hold and the number
    assert (term.holdKind, term.missing) == (gate.BY_RESTORE, receipts)
    with project.open() as db:
        assert gate.missing(db, project.known) == receipts
    for wrong in (receipts + 1, *([None, 0] if receipts else [])):
        with pytest.raises(gate.Refused, match=f"{receipts} photos may be missing"):
            project.release(missing=wrong)
    released = project.release(missing=receipts)
    assert (released.ended, released.missing) == (None, receipts)
    with project.open() as db:
        assert gate.missing(db, project.known) == 0
    assert project.feed(normal(200, seed=96))[1][-1].allowed


@pytest.mark.parametrize("copy", ["before the release", "the last", "one more", "all of them"])
def test_d2_no_earlier_copy_of_the_ledger_takes_a_hold_away(ready, copy):
    """The settings lose the update of one write. The difference is seen once; then the file is exchanged for each
    earlier copy, the one the settings belong to among them."""
    project, _ = ready
    keep(project, "before the release")
    project.begin(gate.RESTORED)
    project.release()
    photo = project.feed(normal(200, seed=97))[0][-1]
    assert project.leave(photo) == {}
    keep(project, "the last")
    kept = project.known
    project.receive("unknown to the settings")
    project.known = kept
    keep(project, "one more")
    assert project.leave(photo) == {photo.id: gate.SEPARATED} and "apart" in project.known
    assert project.receive("kept all the same")
    for name in ("before the release", "the last", "one more") if copy == "all of them" else (copy,):
        swap(project, name)
        assert project.leave(photo) == {photo.id: gate.SEPARATED}, name
        assert project.photo(normal(1, seed=98)[0]).intake and project.admitted() is None
    assert project.begin(gate.UPDATED).holdKind == gate.BY_RESTORE and project.leave(photo) == {photo.id: gate.CLOSED}
    assert project.release().ended is None


def test_d2_the_hold_a_term_took_over_is_not_lost_with_its_file(ready):
    """The mark gives way to a term that is held; without that term's ledger there is a difference again."""
    project, photo = ready
    keep(project, "theirs")
    kept = project.known
    project.receive("unknown to the settings")
    project.known = kept
    assert project.leave(photo) == {photo.id: gate.SEPARATED}
    assert project.begin(gate.UPDATED).holdKind == gate.BY_RESTORE and "apart" not in project.known
    swap(project, "theirs")
    assert project.leave(photo) == {photo.id: gate.SEPARATED}


@pytest.mark.parametrize("what", ["a receipt", "a verdict", "a closing", "a release"])
def test_d2_earlier_settings_beside_the_same_ledger_pass_nothing_until_a_release(ready, what):
    project, photo = ready
    if what == "a release":
        project.begin(gate.RESTORED)
    fresh, earlier = project.photo(normal(1, seed=99)[0]), project.known
    if what == "a receipt":
        project.receive("one more")
    elif what == "a verdict":
        photo = fresh
        assert project.judge(fresh).allowed
    elif what == "a closing":
        project.close()
    else:
        project.release()
        photo = project.feed(normal(200, seed=99))[0][-1]
    project.known = earlier
    assert project.leave(photo) == {photo.id: gate.SEPARATED}
    assert not any(a.allowed for a in project.feed(normal(201, seed=100))[1])
    assert project.release().ended is None and project.leave(photo) == {photo.id: gate.CLOSED}


def test_d2_settings_that_were_read_before_the_lock_pass_nothing(ready):
    """Two photos are judged at once and both took the settings before their turn: the second has an older state."""
    project, photo = ready
    first, second, early = *(project.photo(found) for found in normal(2, seed=101)), project.known
    assert project.judge(first, known=early).allowed
    assert project.judge(second, known=early).reason == gate.SEPARATED
    assert project.leave(photo, first) == dict.fromkeys((photo.id, first.id), gate.SEPARATED)
    assert project.release().ended is None


@pytest.mark.parametrize("seen", ["before the repair", "by the repair"])
def test_d2_a_repair_holds_also_when_the_file_from_before_it_comes_back(ready, seen):
    project, photo = ready
    keep(project, "whole")
    with project.open() as db:
        db.execute("drop trigger mes.watch_photo_kept")
    if seen == "before the repair":
        assert project.leave(photo) == {photo.id: gate.UNSOUND} and "apart" in project.known
    with project.open() as db:
        assert gate.migrate(db, now=project.now, known=project.known, note=project.keep)
    swap(project, "whole")
    assert project.leave(photo) == {photo.id: gate.SEPARATED}


def test_d2_a_difference_stays_seen_when_the_block_fails_after_it(ready):
    project, photo = ready
    keep(project, "theirs")
    kept = project.known
    project.receive("unknown to the settings")
    project.known = kept
    with pytest.raises(LookupError), project.write() as write:
        assert gate.leave(write, [asdict(photo)], basis=BASIS, known=project.known, now=project.now) == {photo.id: gate.SEPARATED}
        raise LookupError("of the caller")
    swap(project, "theirs")
    assert project.leave(photo) == {photo.id: gate.SEPARATED}


def test_d2_a_separated_ledger_takes_receipts_of_its_own_basis_only(ready):
    project, _ = ready
    project.known = dict(project.known, digest="another")
    with project.write() as write:
        for basis, wanted in (("another", gate.OTHER_BASIS), (BASIS, None)):
            assert gate.receive(write, source=gate.LIVE, input=CAMERA, request=basis, basis=basis,
                                known=project.known).reason == wanted
    assert project.rows("select request from mes.watch_intake where id>200") == [(BASIS,)]


def test_d2_what_is_missing_is_known_also_when_the_held_term_is_lost(ready):
    """Four receipts are missing in the copy. The hold names them; without the ledger of the hold the settings do."""
    project, _ = ready
    keep(project, "theirs")
    for n in range(4):
        project.receive(f"later-{n}")
    swap(project, "theirs")
    assert project.begin(gate.UPDATED).missing == 4
    swap(project, "theirs")
    with project.open() as db:
        assert gate.missing(db, project.known) == 4
    with pytest.raises(gate.Refused, match="4 photos"):
        project.release(missing=0)


def test_d2_a_repair_hands_the_number_of_a_hold_on(ready):
    project, _ = ready
    keep(project, "theirs")
    for n in range(4):
        project.receive(f"later-{n}")
    swap(project, "theirs")
    project.begin(gate.UPDATED)
    with project.open() as db:
        db.execute("drop trigger mes.watch_photo_kept")
        assert gate.migrate(db, now=project.now, known=project.known, note=project.keep)
        assert (gate.current(db).cause, gate.current(db).missing) == (gate.REPAIRED, 4)
        named = gate.missing(db, project.known)
    assert named >= 4           # never too low; counted twice where two differences followed each other
    with pytest.raises(gate.Refused):
        project.release(missing=0)
    assert project.release(missing=named).ended is None


def test_d2_only_a_new_term_takes_a_mark_off_the_settings():
    anchor = dict(term="t", number=3, ended=False, seq=10, digest="d", receipts=5)
    mark = dict(apart=True, number=3, seq=10, receipts=5)
    fine = [(anchor, mark), (mark, dict(mark, receipts=6)), (mark, dict(mark, seq=11)), (mark, mark),
            (mark, dict(anchor, term="u", number=4, seq=11)), (None, mark)]
    back = [(anchor, dict(mark, seq=9)), (anchor, dict(mark, number=2)), (anchor, dict(mark, receipts=4)),
            (mark, dict(mark, seq=9)), (mark, dict(mark, receipts=4)),
            (mark, anchor), (mark, dict(anchor, seq=11)),                # the same term, further on
            (mark, dict(anchor, number=4)), (mark, dict(anchor, number=2, seq=11)),
            (mark, dict(mark, apart=False)), (mark, dict(mark, apart=1, seq=11)), (mark, {k: mark[k] for k in ("apart", "seq")})]
    for kept, new in fine:
        assert gate.advance(kept, new) == new, (kept, new)
    for kept, new in back:
        with pytest.raises(gate.Stale):
            gate.advance(kept, new)


def test_d2_a_lost_ledger_file_leaves_its_mark(ready):
    project, photo = ready
    keep(project, "theirs")
    (project.directory / ledger.FILE).unlink()
    assert project.leave(photo) == {photo.id: gate.NO_TERM} and "apart" in project.known
    swap(project, "theirs")
    assert project.leave(photo) == {photo.id: gate.SEPARATED}


def test_d2_a_write_that_tells_nobody_is_not_begun(ready):
    project, _ = ready
    with project.open() as db:
        with pytest.raises(TypeError), gate.writing(db):
            pass
        with pytest.raises(TypeError, match="not told"), gate.writing(db, note=None):
            pass


# ---------------------------------------------------------------- the eight sentences of the second review
# Each through the ledger file and a new connection for every step, as the settings and the ledger are used.

LOW, HIGH = .1, .35


def test_r1_a_lost_photo_never_makes_an_input_look_better(tmp_path):
    """However many were lost after them, the judged photos alone still show the caution. (That they also end it is
    ``test_1_caution_is_a_recheck_and_the_input_recovers_by_itself``.)"""
    project = Project(tmp_path / "v2")
    project.begin(reference=dict(REFERENCE, score=summary([LOW, HIGH] * 50, sample=True)))
    # Of the last 200 scores 154 are high, just enough for a caution, and the first photos to be pushed out are high ones:
    # a few lost photos hide it from the window of all places, long before they make a caution of their own.
    scores = [LOW, HIGH] * 54 + [HIGH] * 12 + [LOW, HIGH] * 34 + [LOW] * 12 + [HIGH] * 108
    photos, answers = project.feed([dict(f, score=v) for f, v in zip(normal(len(scores)), scores, strict=True)], camera="line:1")
    old = photos[199]
    assert answers[199].allowed and answers[-1].reason == gate.CAUTION
    later = project.now + gate.LINE_ANSWERED + 1
    for more in (*[1] * 40, 20, 140, 100):      # 1 to 40, then 60, 200 and 300 lost in all
        with project.write() as write:
            for _ in range(more):
                project.count += 1
                assert gate.receive(write, source=gate.LINE, input="line:1", request=f"lost-{project.count}", basis=BASIS,
                                    known=project.known, now=project.now)
        assert project.leave(old, now=later) == {old.id: gate.CAUTION}, more


def test_r1_a_lost_photo_does_not_bridge_a_pause(ready):
    project, photo = ready
    project.now += 4 * 86400
    project.photo(normal(1, seed=5)[0])
    project.now += 4 * 86400
    assert project.feed(normal(1, seed=6))[1][0].reason == gate.COLLECTING
    assert project.leave(photo) == {photo.id: gate.COLLECTING}


@pytest.mark.parametrize("why", [gate.REPEATED, gate.OTHER_BASIS])
def test_r1_a_later_photo_that_was_settled_ends_the_wait_of_those_before_it(ready, why):
    project, photo = ready
    for found in normal(40, seed=7):
        project.photo(found)
    last = project.photo(normal(1, seed=8)[0], digest=photo.digest if why == gate.REPEATED else None)
    assert project.leave(photo) == {}
    assert project.judge(last if why == gate.REPEATED else replace(last, model="former")).reason == why
    assert project.leave(photo) == {photo.id: gate.CAUTION} and len(project.rows()) == 200


def test_r2_an_input_keeps_the_one_source_of_its_first_receipt(ready):
    project, photo = ready
    project.begin(gate.REFERENCED)              # in every later term too
    for name, wrong, right in ((CAMERA, gate.LINE, gate.LIVE), ("line:1", gate.LIVE, gate.LINE)):
        assert project.receive(f"first-{name}", name) is not None
        assert project.receive(f"wrong-{name}", name, source=wrong) is None and project.receipt.reason == gate.SOURCE_MISMATCH
        assert not project.receipt
        assert project.receive(f"right-{name}", name, source=right) is not None and project.receipt
    before = project.rows("select * from mes.watch_intake")
    with pytest.raises(sqlite3.IntegrityError), project.open() as db:       # nor by a statement of its own
        db.execute(f"""insert into mes.watch_intake(uid,term,input,source,request,at,step,chain)
                       values('u',2,'{CAMERA}','line','r',1,9999,'c')""")
    assert project.rows("select * from mes.watch_intake") == before
    # The other answers without a receipt can be told from it.
    assert project.receive("u", "upload:1") is None and project.receipt.reason == gate.SOURCE
    assert project.receive("k", basis="another") is None and project.receipt.reason == gate.OTHER_BASIS


@pytest.mark.parametrize("since", ["nothing", "a receipt", "a verdict", "an end"])
@pytest.mark.parametrize("cause", ["the first term", gate.REFERENCED, gate.RELEASED])
def test_r3_a_repeated_request_finishes_nothing(tmp_path, cause, since):
    """It is answered where the settings and the ledger agree. Settings from before it, or none, need a person."""
    project = Project(tmp_path / "v2")
    sent = dict(request="asked")
    if cause != "the first term":
        project.begin()
        project.feed(normal(3))
        if cause == gate.RELEASED:
            project.begin(gate.RESTORED)
        sent = dict(sent, cause=cause, actor="manager", note="확인")
    before, expected = project.known, project.term() and project.term().uid
    begun = project.begin(**sent)               # the settings that know this are lost below
    if since != "nothing":
        photo = project.photo(normal(1, seed=9)[0])
        if since != "a receipt":
            project.judge(photo)
        if since == "an end":
            project.close()
    after = project.known
    assert project.begin(**sent, expected=expected).uid == begun.uid and project.known == after     # changes nothing
    for lost in (before, None, dict(after, digest="another")):
        project.known = lost
        with pytest.raises(gate.Stale):
            project.begin(**sent, expected=expected)
        assert project.known == lost and project.admitted() is None


def recomputed(project):
    """[(number, running digest)] of every write, worked out from the stored rows alone."""
    with project.open() as db:
        def rows(table):
            names = [row[1] for row in db.execute(f"pragma mes.table_info({table})")]
            return [dict(zip(names, row, strict=True)) for row in db.execute(f"select * from mes.{table} order by 1")]
        terms, intakes, photos = map(rows, gate.TABLES)
    facts = []
    for t in terms:
        began = {k: t[k] for k in ("id uid version before model basis reference hold holdKind olderHold cause actor note "
                                   "request missing at").split()}
        closed = (t["at"], t["endedCause"]) if t["endedCause"] in (gate.HELD, gate.UNDESIGNATED) else (None, None)
        facts.append(((t["step"], 0), t["chain"], ("term", *began.values(), *closed)))
    for i in intakes:
        facts.append(((i["step"], i["id"]), i["chain"],
                      ("receipt", *(i[k] for k in ("uid", "term", "input", "source", "request", "part", "at")))))
        if i["endStep"]:
            photo = next((p for p in photos if p["intake"] == i["id"]), None)
            ending = next((t for t in terms if photo and t["photo"] == photo["id"]), None)
            facts.append(((i["endStep"], 0), i["endChain"], (
                "end", i["id"], i["settled"], *(photo.values() if photo else ()),
                *([ending[k] for k in ("ended", "endedCause", "photo", "input", "first", "last", "allowed")] if ending else ()))))
    found, chain = [], ""
    for (step, _), stored, fields in sorted(facts, key=lambda f: f[0]):
        text = json.dumps([chain, *fields], ensure_ascii=False, separators=(",", ":"))
        chain = hashlib.sha256(text.encode()).hexdigest()
        assert chain == stored, (step, fields)
        found.append((step, chain))
    return found


def test_r4_the_digest_covers_every_stored_field(ready):
    """Two terms, photos of two inputs, a block of receipts, settled ones, a closing and a hold; every row counts."""
    project, photo = ready
    with project.write() as write:
        for n in range(3):
            assert gate.receive(write, source=gate.LIVE, input=CAMERA, request=f"block-{n}", part="부품", basis=BASIS,
                                known=project.known, now=project.now)
    project.judge(project.photo(photo.values, digest=photo.digest))
    project.feed([None, dark(normal(1)[0])])
    project.close()
    project.begin(gate.UPDATED)
    project.release()
    project.take_off()
    writes = recomputed(project)
    with project.open() as db:
        assert writes[-1] == gate._head(db) == (project.known["seq"], project.known["digest"])
    assert sorted({step for step, _ in writes}) == list(range(1, writes[-1][0] + 1))       # one number for each write


@pytest.mark.parametrize("other", [dict(at=.5), dict(values="less"), dict(values=None), dict(digest="another"),
                                   dict(candidate=False), dict(model="former"), dict(model="former", digest="another")])
def test_r4_a_ledger_as_long_as_ours_with_any_other_history_is_noticed(ready, tmp_path, other):
    """The same receipts and the same verdict numbers on both copies, and three ordinary photos after the difference."""
    project, old = ready
    photos = [project.photo(found) for found in normal(4, seed=11)]
    twin = Project(tmp_path / "twin", tables=False)
    shutil.copyfile(project.directory / ledger.FILE, twin.directory / ledger.FILE)
    twin.known, twin.now = project.known, project.now
    change = dict(other)
    twin.now += change.pop("at", 0)
    if change.get("values") == "less":
        change["values"] = dict(photos[0].values, score=photos[0].values["score"] / 2)
    first = replace(photos[0], model="former") if "digest" in change and "model" in change else photos[0]
    project.judge(first), twin.judge(replace(photos[0], **change))
    for photo in photos[1:]:
        twin.now = project.now
        project.judge(photo), twin.judge(photo)
    same = other == dict(model="former", digest="another")      # nothing of the photo is kept: that is no other history
    assert project.known["seq"] == twin.known["seq"] and (project.known == twin.known) == same
    assert project.leave(old) == {}
    shutil.copyfile(twin.directory / ledger.FILE, project.directory / ledger.FILE)
    assert project.leave(old) == ({} if same else {old.id: gate.SEPARATED})


@pytest.mark.parametrize("damage", ["pixels=-1", "pixels=1", "pixels=640.5", "pixels=null", "score=2", "score='text'",
                                    "contrast=-1", "sharpness=-1", "brightness=0", "brightness=255", "contrast=0"])
def test_r5_a_stored_measure_that_cannot_be_true_is_a_failed_measure(ready, damage):
    project, photo = ready
    other = project.feed(normal(1, seed=12))[0][0]
    project.tamper(f"update mes.watch_photo set {damage} where seq=200")
    assert project.leave(photo) == {photo.id: gate.UNMEASURED} and project.leave(other) == {}
    project.tamper(f"update mes.watch_photo set {damage} where seq between 2 and 41")
    assert project.leave(photo, other) == {photo.id: gate.UNMEASURED, other.id: gate.CAUTION}


@pytest.mark.parametrize("found", [dict(pixels=640.5), dict(pixels=8), dict(pixels=True), dict(brightness=0), dict(contrast=0),
                                   dict(brightness=255), dict(brightness=10, contrast=60)])
def test_r5_a_measure_that_cannot_be_true_is_not_stored_as_one(ready, found):
    project, _ = ready
    assert project.feed([dict(normal(1)[0], **found)], own_range=False)[1][0].reason == gate.UNMEASURED
    assert project.rows("select score,pixels,allowed from mes.watch_photo order by seq desc limit 1") == [(None, None, 0)]


def test_r5_pictures_that_can_be_are_measured():
    """The product's own measures of a black, a white, a grey and a half black picture, and of the smallest one."""
    for colour, size in ((0, (64, 48)), (255, (64, 48)), (128, (3, 3)), (None, (640, 480)), (None, (1200, 90))):
        picture = Image.new("L", size, colour or 0)
        if colour is None:
            picture.paste(255, (0, 0, size[0] // 2, size[1]))
        file = io.BytesIO()
        picture.save(file, "PNG")
        measures = image_stats(io.BytesIO(file.getvalue()))
        assert None not in gate._measured(dict(measures, score=.1)), measures


def test_r5_a_large_reference_is_taken_with_its_shortened_sample(tmp_path):
    rng = random.Random(3)
    project = Project(tmp_path / "v2")
    assert project.begin(reference=dict(REFERENCE, score=summary([rng.random() for _ in range(1200)], sample=True))).ended is None


@pytest.mark.parametrize("digest", ["", " ", "   ", "\t\n"])
def test_r6_a_hash_of_blanks_is_no_hash(ready, digest):
    project, photo = ready
    for found in normal(2, seed=13):            # nor are two of them the same photo
        blank = replace(project.photo(found), digest=digest)
        assert project.judge(blank).reason == gate.UNMEASURED
        assert project.leave(blank) == {blank.id: gate.NOT_ALLOWED}
    assert project.rows("select digest,score from mes.watch_photo order by seq desc limit 2") == [(None, None)] * 2
    waiting = project.receive("waiting")
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"), project.open() as db:
        db.execute(f"""insert into mes.watch_photo(id,term,input,intake,digest,at,allowed,score) values(
                       'x',1,'{CAMERA}',(select id from mes.watch_intake where uid='{waiting}'),'  ',1,1,.1)""")


def test_r7_one_write_at_a_time_and_only_the_one_that_was_handed_out(ready):
    project, _ = ready
    photo, before = project.photo(normal(1, seed=14)[0]), project.known
    with project.open() as db, gate.writing(db, note=project.keep) as write:
        with pytest.raises(RuntimeError, match="belongs in"):
            gate.gate(gate.Write(db), photo, basis=BASIS, known=project.known, now=project.now)
        db.execute("commit")                    # the transaction is over, the block is not
        with pytest.raises(RuntimeError, match="one at a time"), gate.writing(db, note=project.keep):
            pass
        db.execute("begin immediate")
    with project.open() as db:                  # one after the other on one connection
        for _ in range(2):
            with gate.writing(db, note=project.keep) as write:
                assert gate.leave(write, [], basis=BASIS, known=project.known) == {}
    assert project.known == before and project.judge(photo).allowed


def test_r7_a_row_the_caller_adds_to_these_tables_itself_takes_everything_back(ready):
    """The settings would be told a last write that is not the last one."""
    project, _ = ready
    before, known = project.rows("select * from mes.watch_intake"), project.known
    with pytest.raises(RuntimeError, match="does not end with"), project.write() as write:
        assert gate.receive(write, source=gate.LIVE, input=CAMERA, request="received", basis=BASIS, known=known, now=project.now)
        write.execute("insert into mes.watch_intake(uid,term,input,source,request,at,step,chain) "
                      f"values('own',1,'{CAMERA}','live','own',1,{known['seq'] + 2},'c')")
    assert project.rows("select * from mes.watch_intake") == before and project.known == known


@pytest.mark.parametrize("fails", ["the outbox", "a statement of the caller", "a second verdict", "a statement and no verdict"])
def test_r7_an_error_that_the_caller_caught_still_takes_everything_back(ready, fails):
    project, old = ready
    if fails == "the outbox":
        routes(project, "hook", "mail")
        with project.open() as db:
            db.execute("create trigger mes.full before insert on mail_outbox begin select raise(abort,'full'); end")
        project.feed([dark(f) for f in normal(59, seed=57)])
    photo = project.photo(dark(normal(1, seed=58)[0]) if fails == "the outbox" else normal(1, seed=58)[0])
    before, known = {t: project.rows(f"select * from mes.{t}") for t in (*gate.TABLES, "outbox", "decisions")}, project.known
    with nullcontext() if fails == "a statement and no verdict" else pytest.raises(RuntimeError, match="none of it"):
        with project.write() as write:
            write.execute("insert into mes.decisions values('kept?','2026-12-22','{}')")
            if fails == "the outbox":
                with pytest.raises(sqlite3.IntegrityError, match="full"):
                    gate.gate(write, photo, basis=BASIS, known=project.known, now=project.now)
            elif fails != "a statement and no verdict":
                assert gate.gate(write, photo, basis=BASIS, known=project.known, now=project.now).allowed
            if fails == "a second verdict":
                with pytest.raises(RuntimeError, match="does not belong"):
                    gate.gate(write, photo, basis=BASIS, known=project.known, now=project.now)
            elif fails != "the outbox":
                with pytest.raises(sqlite3.IntegrityError):
                    write.execute("insert into mes.decisions values('kept?','2026-12-22','{}')")
    assert {t: project.rows(f"select * from mes.{t}") for t in before} == before and project.known == known
    assert project.leave(old) == ({} if fails != "the outbox" else {old.id: gate.CAUTION})


@pytest.mark.parametrize("key", [-1, 0, -5])
@pytest.mark.parametrize("table", gate.TABLES)
def test_r8_keys_are_positive(ready, table, key):
    """An insert trigger cannot tell an explicit -1 from no key at all; the table can."""
    project, _ = ready
    if table == "watch_term":
        project.close()
    waiting = project.receive("waiting")
    with project.open() as db:
        free, = db.execute("select max(id) from mes.watch_intake where uid=?", (waiting,)).fetchone()
        names = [row[1] for row in db.execute(f"pragma mes.table_info({table})")]
        row = dict(zip(names, db.execute(f"select * from mes.{table} order by 1 desc limit 1").fetchone(), strict=True))
        row.update(dict(watch_term=dict(uid="n", request="n", step=9999, before=gate.current(db).uid, ended=None, endedCause=None),
                        watch_intake=dict(uid="n", request="n"), watch_photo=dict(id="n", digest="n", intake=free))[table])
        sql = f"insert into mes.{table} values({','.join('?' * len(row))})"
        row[names[0]] = key
        with pytest.raises(sqlite3.IntegrityError, match="CHECK" if key == -1 else ""):
            db.execute(sql, tuple(row.values()))
        db.rollback()
        row[names[0]] = None                    # without a key the same row is taken
        assert db.execute(sql, tuple(row.values())).rowcount == 1
        db.rollback()


@pytest.mark.parametrize("change,kept", [
    (["alter table mes.{t} add column more text default 'recorded'"], True),
    (["create temp table saved as select * from mes.{t}", "drop table mes.{t}",
      "create table mes.{t}({c})", "insert into mes.{t} select * from temp.saved",      # no types: a text stays a text
      "update mes.{t} set at=cast(at as text) where rowid=1"], True),
    (["create temp table saved as select * from mes.{t}", "drop table mes.{t}",
      "create table mes.{t} as select * from temp.saved"], False),
    (["drop trigger mes.{t}_kept"], False)])
@pytest.mark.parametrize("table", gate.TABLES)
def test_r8_a_migration_drops_no_table_whose_every_column_and_row_it_does_not_have(ready, table, change, kept):
    project, photo = ready
    with project.open() as db:
        names = ",".join(row[1] for row in db.execute(f"pragma mes.table_info({table})"))
        for statement in change:
            db.execute(statement.format(t=table, c=names))
    before = project.rows(f"select * from mes.{table} order by 1")
    assert project.migrate() is True
    aside = [name for name, in project.rows("select name from mes.sqlite_master where name like 'aside_%'")]
    assert len(aside) == kept and all(project.rows(f"select * from mes.{name} order by 1") == before for name in aside)
    if not kept:
        assert project.rows(f"select * from mes.{table} order by 1")[:len(before)] == [
            row if table != "watch_term" else project.rows("select * from mes.watch_term order by 1")[0] for row in before]
    held = project.term()
    assert (held.cause, held.holdKind) == (gate.REPAIRED, gate.BY_RESTORE) and photo.id in project.leave(photo)
    assert project.release().ended is None


# ---------------------------------------------------------------- everything at once

class Model:
    """What must come out, worked out from the events alone: no row of the ledger is read and nothing of ``drift_terms``
    is called. The levels are those of the shipped watch, for which a photo without measures is given values far
    outside every range."""

    def __init__(self):
        self.received, self.open, self.seen = [], True, set()

    def term(self, opened):
        self.received, self.open, self.seen = [], opened, set()

    def reached(self, camera, now, own=None):
        """How many of the first receipts of an input nothing waits for any more."""
        mine = [e for e in self.received if e["camera"] == camera]
        return max((i + 1 for i, e in enumerate(mine) if e is own or e["judged"] or e.get("gone")
                    or camera.startswith("line:") and now - e["at"] > 60), default=0)

    def places(self, camera, now, own):
        found, later = [], now
        for e in reversed([e for e in self.received if e["camera"] == camera][:self.reached(camera, now, own)]):
            if e.get("gone"):
                continue
            seen = e["judged"] or e is own
            if not -300 <= later - e["at"] <= 7 * 86400 or e["judged"] and now - e["judged"] < -300:
                break
            later = e["at"] if seen else later
            found.append((e, seen))
        return found

    @staticmethod
    @lru_cache(maxsize=4096)
    def level(rows):
        rows = [dict(defectScore=None if e is None else e[0], inputStats=dict.fromkeys(gate.FEATURES, -1e9) if e is None
                     else dict(zip(gate.FEATURES, e[1:], strict=True))) for e in rows]
        return None if len(rows) < 100 else max(watch.score_measure(REFERENCE, rows, "anomaly")["level"] or 0, *(
            watch.input_measure(REFERENCE, rows, key)["level"] for key in gate.FEATURES))

    def look(self, camera, now, own=None):
        """(level, whether the input is in order for ``own``, or for handing out). The level is the strictest over every
        way to count only the newest ones of the lost photos."""
        found = self.places(camera, now, own)
        photos, lost = [e for e, seen in found if seen], [e for e, seen in found if not seen]
        levels, reach = [], 0
        for n in range(len(lost) + 1):
            window = [(e, seen) for e, seen in found if seen or any(e is o for o in lost[:n])][:200]
            reach = max(reach, sum(not seen for _, seen in window))
            levels.append(self.level(tuple(tuple(e["values"][k] for k in ("score", *gate.FEATURES))
                                           if seen and e["values"] else None for e, seen in window)))
        level = max((v for v in levels if v is not None), default=None)
        at = 0 if own is None else next((i for i, e in enumerate(photos) if e is own), None)
        first = reach + sum(e["values"] is None for e in photos[:200]) < 10 or any(e["allowed"] for e in photos[:200])
        return level, level == 0 and at is not None and at < 200 and len(photos) - at >= 200 and first

    def judge(self, event, now, own_range=True):
        if event not in self.received or event["photo"].digest in self.seen:
            mine = [e for e in self.received if e["camera"] == event["camera"]]
            if event in mine and mine.index(event) >= self.reached(event["camera"], now):
                event["gone"] = True    # it has its answer: no place, but nothing before it waits any more
            return False, False         # one that was lost by then stays lost
        level, fine = self.look(event["camera"], now, event)
        values, ranges = event["values"], REFERENCE["inputs"]
        inside = values is not None and all(ranges[k]["range"]["lo"] <= values[k] <= ranges[k]["range"]["hi"] for k in gate.FEATURES)
        allowed, closes = self.open and fine and inside and event["photo"].candidate, self.open and level == 2
        event.update(judged=now, allowed=allowed)
        self.seen.add(event["photo"].digest)
        self.open = self.open and not closes
        return allowed, closes


@pytest.mark.parametrize("seed", range(4))
def test_1_to_10_hold_over_random_orders_of_events(tmp_path, seed):
    """Photos of a line and a folder, some of them waiting, lost, repeated, unmeasured or rejected; dark spells, pauses,
    a clock set back, new terms, releases, another ledger file. Every answer, at storing and at handing out, is compared
    with ``Model``, and the alerts of each route with the changes."""
    rng, model = random.Random(seed), Model()
    project = Project(tmp_path / "v2")
    routes(project, "hook", "mail")
    project.begin()
    good = {name: iter(normal(1600, seed=100 + seed)) for name in ("line:1", CAMERA)}
    waiting, passed, counted, dim = [], [], dict(passed=0, closed=0, left=0, refused=0, lost=0, swapped=0), 0

    def renew(cause, **facts):
        nonlocal waiting
        term = project.begin(cause, **facts)
        model.term(term.ended is None)
        return term

    keep(project, "copy")
    for step in range(1500):
        event = rng.random() if step > 430 else 1.     # both inputs fill a window first
        if event < .0015:
            dim = 80
        elif event < .003:
            renew(rng.choice([gate.REFERENCED, gate.UPDATED, gate.RESTORED]))
        elif event < .03 and not model.open:
            renew(gate.RELEASED, actor="manager", note="확인")
            dim = 0
        elif .03 <= event < .031:
            project.now += rng.choice([8 * 86400, -400, 3600])
        elif .031 <= event < .0325 and passed:
            # Another file in place of the ledger: an older copy of it, which the settings do not match.
            swap(project, "copy")
            refused = project.leave(*(e["photo"] for e in passed[-3:]))
            assert len(refused) == len(passed[-3:]) and project.receive(f"swapped-{step}", "line:1") and not project.admitted()
            assert renew(gate.UPDATED).holdKind == gate.BY_RESTORE
            counted["swapped"] += 1
        elif .0325 <= event < .08 and waiting:
            late = waiting.pop(rng.randrange(len(waiting)))
            answer, wanted = project.judge(late["photo"]), model.judge(late, project.now)
            assert (answer.allowed, bool(answer.ended)) == wanted, (step, answer)
            counted["closed"] += wanted[1]
        else:
            camera = rng.choice(["line:1", CAMERA]) if not dim else "line:1"
            found = next(good[camera])
            found = None if rng.random() < .008 else dark(found) if dim else found
            twice = rng.choice(passed)["photo"].digest if passed and rng.random() < .01 else None
            photo = project.photo(found, camera=camera, digest=twice, candidate=rng.random() > .02)
            dim = max(0, dim - 1)
            entry = dict(photo=photo, camera=camera, at=project.now, values=found, judged=False, allowed=False)
            model.received.append(entry)
            if rng.random() < .015:
                waiting.append(entry)
                if rng.random() < .3:
                    waiting.pop()             # it never comes back
                    counted["lost"] += 1
                continue
            answer, wanted = project.judge(photo), model.judge(entry, project.now)
            assert (answer.allowed, bool(answer.ended)) == wanted, (step, answer)
            counted["closed"] += wanted[1]
            if wanted[0]:
                passed.append(entry)
                counted["passed"] += 1
        if step % 400 == 100:
            keep(project, "copy")
        if passed and rng.random() < .15:
            later = project.now + rng.choice([0, 0, 61, 8 * 86400, -400])
            sample = rng.sample(passed, min(3, len(passed))) + passed[-1:]
            refused = project.leave(*(e["photo"] for e in sample), now=later)
            for e in sample:
                leaves = model.open and e in model.received and not e.get("gone") and model.look(e["camera"], later)[1]
                assert (e["photo"].id not in refused) == leaves, (step, refused)
                counted["left" if leaves else "refused"] += 1
        for table in ("outbox", "mail_outbox"):
            assert project.rows(f"select count(*) from mes.{table}") == project.rows(
                "select count(*) from mes.watch_term where endedCause='drift'"), step
    assert counted["passed"] > 20 and counted["left"] and counted["refused"] and counted["lost"], counted
    TOTAL.append(counted)
    if len(TOTAL) == 4:
        assert all(sum(c[key] for c in TOTAL) for key in counted), TOTAL


TOTAL = []


# ---------------------------------------------------------------- the third review
# D4-1 and D4-3 to D4-8. (D4-2 stands beside the settings above.)

@pytest.mark.parametrize("camera", ["line:1", CAMERA])
def test_d1_no_number_of_losses_and_no_time_lowers_a_caution(tmp_path, camera):
    """153 of 200 high scores pass, one loss makes 153 of 199, a second 152 of 198. After every further loss the caution
    stands, also a month later; a photo that is judged with a low score lowers it again."""
    project = Project(tmp_path / "v2")
    project.begin(reference=dict(REFERENCE, score=summary([LOW, HIGH] * 50, sample=True)))
    scores = [LOW, HIGH] * 47 + [HIGH] * 106
    photos, answers = project.feed([dict(f, score=v) for f, v in zip(normal(200), scores, strict=True)], camera=camera)
    old = photos[-1]
    assert answers[-1].allowed and project.leave(old) == {}
    for lost in range(1, 30):
        assert project.receive(f"lost-{lost}", camera)
        if camera == CAMERA:                    # a photo already counted comes again: the one before it is lost
            assert project.judge(project.photo(old.values, digest=old.digest)).reason == gate.REPEATED
        else:
            project.now += gate.LINE_ANSWERED + 1
        assert project.leave(old) == {old.id: gate.CAUTION}, lost
    for days in (1, 3, 6):
        assert project.leave(old, now=project.now + days * 86400) == {old.id: gate.CAUTION}
    assert project.leave(old, now=project.now + 30 * 86400) == {old.id: gate.COLLECTING}
    assert len(project.rows()) == 200


def test_d1_a_repeated_verdict_that_comes_late_does_not_take_a_loss_back(ready):
    """20 line requests are lost after a minute. Then their verdicts come, all of a photo that was counted before."""
    project, _ = ready
    photo = project.feed(normal(200, seed=102), camera="line:1")[0][-1]
    late = [project.photo(photo.values, camera="line:1", digest=photo.digest) for _ in range(20)]
    project.now += gate.LINE_ANSWERED + 1
    assert project.leave(photo) == {photo.id: gate.CAUTION}
    for again in late:
        assert project.judge(again).reason == gate.REPEATED
        assert project.leave(photo) == {photo.id: gate.CAUTION}
    assert project.rows("select count(*) from mes.watch_intake where settled is not null") == [(0,)]


def test_d1_lost_photos_fill_no_window(ready):
    """199 judged photos do not pass; that some were lost beside them must not help."""
    project, _ = ready
    for found in normal(5, seed=103):
        project.photo(found, camera="line:1")
    answers = project.feed(normal(200, seed=104), camera="line:1")[1]
    assert {a.reason for a in answers[:199]} == {gate.COLLECTING} and answers[199].allowed


def test_d1_a_photo_that_was_received_early_needs_200_before_it(ready):
    """It is judged last, but only 199 judged photos with it came before it: those after it do not stand in for them."""
    project = ready[0]
    early = project.photo(normal(1, seed=109)[0], camera="line:1")
    project.feed(normal(1, seed=110), camera="line:1")
    project.feed(normal(198, seed=111), camera="line:1")
    assert project.judge(early).reason == gate.COLLECTING


def test_d1_a_photo_from_before_a_pause_is_told_that_the_input_begins_again(ready):
    project = ready[0]
    early = project.photo(normal(1, seed=112)[0])
    assert project.judge(early, now=project.now + gate.IDLE + 100).reason == gate.COLLECTING


def test_d3_a_pass_leaves_only_with_the_end_that_belongs_to_it(ready):
    """Rows put in by a statement of the caller, with every trigger in force, and rows changed without them."""
    project, _ = ready
    photo = project.photo(normal(1, seed=105)[0])
    with project.write() as write:
        write.execute("""insert into mes.watch_photo(id,term,input,intake,digest,at,allowed,score,brightness,contrast,sharpness,
                         pixels) select ?,term,input,id,?,?,1,?,?,?,?,? from mes.watch_intake where uid=?""",
                      (photo.id, photo.digest, project.now, *(float(photo.values[k]) for k in gate._VALUES), photo.intake))
    assert project.leave(photo) == {photo.id: gate.INCOMPLETE}
    project.tamper(f"update mes.watch_intake set endStep={project.known['seq'] + 1},endChain='c' where id=201")
    project.known = dict(project.known, seq=project.known["seq"] + 1, digest="c")
    assert project.leave(photo) == {photo.id: gate.INCOMPLETE}


@pytest.mark.parametrize("change", ["score=score/2", "brightness=brightness+1", "at=at+1", "input='line:1'"])
def test_d3_a_photo_that_is_not_what_its_end_says_does_not_leave(ready, change):
    project, photo = ready
    project.tamper(f"update mes.watch_photo set {change} where seq=200")
    assert project.leave(photo) == {photo.id: gate.INCOMPLETE}


def test_d3_a_photo_without_its_end_is_a_lost_place(ready):
    project, _ = ready
    project.tamper("update mes.watch_intake set endStep=null,endChain=null where id between 150 and 170")
    project.known = None
    with project.open() as db:
        term = gate.current(db)
        look = gate._look(db, term, gate._reference(term), CAMERA, project.now)
    assert look.reason == gate.CAUTION and sum(not place.judged for place in look.places) == 21


@pytest.mark.parametrize("pixels", [10, 11, 13, 14, 1228801, 3 * 1000003, 3 * 401])
def test_d4_a_number_of_pixels_no_measured_picture_has_is_not_measured(ready, pixels):
    """Primes, twice a prime, and strips that are thinner than 3 once the picture is reduced to 128."""
    project, _ = ready
    assert gate._measured(dict(normal(1)[0], pixels=pixels)) == gate._LOST
    assert not project.judge(project.photo(dict(normal(1)[0], pixels=pixels)), own_range=False).allowed


@pytest.mark.parametrize("found", [
    dict(pixels=9, sharpness=1), dict(pixels=12, sharpness=127.5 ** 2 + 1), dict(pixels=15, sharpness=15000),
    dict(brightness=127.5, contrast=.4), dict(brightness=100.2, contrast=0, sharpness=0),
    dict(brightness=100, contrast=0, sharpness=5)])
def test_d4_measures_that_exclude_each_other_are_not_measured(found):
    assert gate._measured(dict(dict(score=.1, brightness=100, contrast=20, sharpness=0, pixels=640), **found)) == gate._LOST


@pytest.mark.parametrize("size", [(3, 3), (3, 4), (5, 3), (7, 9), (128, 3), (300, 200), (640, 480), (1000, 24), (4000, 3000)])
def test_d4_every_picture_the_product_measures_can_be(size):
    """The two hardest pictures for each bound: noise of black and white, and one white point."""
    rng = random.Random(size[0])
    noise = Image.frombytes("L", size, bytes(rng.choice((0, 255)) for _ in range(size[0] * size[1])))
    point = Image.new("L", size)
    point.putpixel((size[0] // 2, size[1] // 2), 255)
    for picture in (noise, point, Image.new("L", size, 77)):
        kept = io.BytesIO()
        picture.save(kept, "PNG")
        found = image_stats(io.BytesIO(kept.getvalue()))
        assert found and None not in gate._measured(dict(found, score=.1)), (size, found)


@pytest.mark.parametrize("damage", ["histogram", "median", "range low", "range high", "a cut", "long sample"])
def test_d4_a_reference_whose_bins_exclude_what_it_says_is_refused(damage):
    rng = random.Random(3)
    values = sorted(rng.random() for _ in range(800))
    ref = deepcopy(REFERENCE)
    part, score = ref["inputs"]["brightness"], summary(values, sample=True)
    ref["score"] = score
    assert gate._whole(ref, "m")
    if damage == "histogram":
        part["counts"] = [part["m"]] + [0] * len(part["edges"])
    elif damage == "median":
        part["median"] = (part["edges"][5] + part["edges"][6]) / 2
    elif damage == "range low":
        part["range"]["lo"] = part["edges"][0] + .01
    elif damage == "range high":
        part["range"]["hi"] = part["edges"][-1] - .01
    elif damage == "a cut":                     # the median and the ends still fit
        part["counts"][1:3] = [part["counts"][1] - 20, part["counts"][2] + 20]
    else:
        score["sample"] = sorted(v ** 2 for v in score["sample"])
    assert not gate._whole(ref, "m")


def test_d4_every_reference_the_product_makes_is_taken():
    rng = random.Random(5)
    draw = [rng.random, lambda: rng.choice((LOW, HIGH)), lambda: round(rng.random(), 1), lambda: rng.betavariate(.3, 6), lambda: .5]
    for turn in range(300):
        made = summary([draw[turn % 5]() for _ in range(rng.choice((30, 31, 50, 99, 100, 101, 499, 500, 501, 900)))], sample=True)
        assert gate._whole(dict(REFERENCE, score=made), "m"), (turn, made["m"])


@pytest.mark.parametrize("blank", ["\t\n", "\u00a0", "\u2003 ", "\x0b\x0c", ""])
def test_d5_a_stored_blank_hash_is_no_hash_when_it_is_read(ready, blank):
    """SQLite's trim takes only spaces; the rule on reading is the one on writing."""
    project, photo = ready
    if blank:
        project.tamper(("update mes.watch_photo set digest=? where seq=200", (blank,)))
    assert project.leave(replace(photo, digest=blank)) == {photo.id: gate.UNMEASURED if blank else gate.OTHER_PHOTO}
    if blank:
        with project.open() as db:              # and its place in the window is one that was not measured
            term = gate.current(db)
            assert gate._look(db, term, gate._reference(term), CAMERA, project.now).places[0].values == gate._LOST


@pytest.mark.parametrize("key,column", [("input", "input"), ("request", "request"), ("intake", "uid")])
def test_d5_two_blank_names_are_no_match(ready, key, column):
    project, photo = ready
    project.tamper(f"update mes.watch_intake set {column}=char(9) where id=200")
    assert project.leave(replace(photo, **{key: "\t"})) == {photo.id: gate.OTHER_PHOTO}


@pytest.mark.parametrize("read", ["fetchall", "fetchmany", "fetchone", "for"])
def test_d6_an_error_on_a_later_row_takes_everything_back(ready, read):
    project, _ = ready
    photo = project.photo(normal(1, seed=106)[0])
    with pytest.raises(RuntimeError, match="none of it"), project.write() as write:
        assert gate.gate(write, photo, basis=BASIS, known=project.known, now=project.now).allowed
        rows = write.execute("select 1 union all select 2 union all select abs(-9223372036854775808)")
        with pytest.raises(sqlite3.OperationalError):
            if read == "for":
                list(rows)
            else:
                assert rows.fetchone() == (1,)
                getattr(rows, read)()
    assert len(project.rows()) == 200


def test_d6_a_cursor_ends_with_the_block(ready):
    project, _ = ready
    photo = project.photo(normal(1, seed=106)[0])
    with project.open() as db:
        with gate.writing(db, note=project.keep) as write:
            assert gate.gate(write, photo, basis=BASIS, known=project.known, now=project.now + 1).allowed
            rows = write.execute("select 1 union all select 2 union all select abs(-9223372036854775808)")
            assert rows.fetchone() == (1,) and rows.description[0][0] == "1"
        with pytest.raises(sqlite3.ProgrammingError):
            rows.fetchone()
        with pytest.raises(RuntimeError, match="is over"):
            write.execute("insert into mes.decisions values('after it','2026-12-22','{}')")
    assert len(project.rows()) == 201


@pytest.mark.parametrize("statement", [
    "commit", "COMMIT", "end", "end transaction", "rollback", "savepoint a", "release a", "begin", "begin immediate",
    " \n;commit", "-- a word\ncommit", "/* one */ /* two\n*/commit", "\ufeffcommit", "/**/;--\n;\trollback"])
@pytest.mark.parametrize("empty", [True, False])
def test_d6_a_statement_that_ends_or_begins_a_transaction_is_refused(ready, statement, empty):
    project, _ = ready
    photo = project.photo(normal(1, seed=107)[0])
    before, known = project.rows(), project.known
    with nullcontext() if empty else pytest.raises(RuntimeError, match="none of it"), project.write() as write:
        write.execute("insert into mes.decisions values('kept?','2026-12-22','{}')")
        if not empty:
            assert gate.gate(write, photo, basis=BASIS, known=project.known, now=project.now).allowed
        with pytest.raises(RuntimeError, match="itself"):
            write.execute(statement)
    assert project.rows() == before and project.known == known
    assert not project.rows("select 1 from mes.decisions where id='kept?'")


def test_d6_nothing_is_stored_after_a_statement_that_ended_the_transaction(ready):
    """A conflict that rolls back leaves the connection without a transaction: what follows would be stored by itself."""
    project, _ = ready
    photo = project.photo(normal(1, seed=108)[0])
    with pytest.raises(RuntimeError, match="none of it"), project.write() as write:
        assert gate.gate(write, photo, basis=BASIS, known=project.known, now=project.now).allowed
        write.execute("insert into mes.decisions values('twice','2026-12-22','{}')")
        with pytest.raises(sqlite3.IntegrityError):
            write.execute("insert or rollback into mes.decisions values('twice','2026-12-22','{}')")
        assert not write.in_transaction
        with pytest.raises(RuntimeError, match="is over"):
            write.execute("insert into mes.decisions values('after it','2026-12-22','{}')")
    assert len(project.rows()) == 200 and not project.rows("select 1 from mes.decisions where id='after it'")


def test_d8_what_waits_is_not_read_for_each_photo(ready):
    """2,000 photos in one block, judged in order: a verdict costs what it costs when nothing waits."""
    project, _ = ready

    def cost(intake, name):
        work = [0]
        photo = gate.Photo(id=name, model="m", basis=BASIS, input=CAMERA, source=gate.LIVE, request=name, part=None,
                           intake=intake, digest=name, values=normal(1)[0], candidate=True)
        with project.write() as write:
            write.db.set_progress_handler(lambda: work.__setitem__(0, work[0] + 1), 10)
            assert gate.gate(write, photo, basis=BASIS, known=project.known, now=project.now).allowed
            write.db.set_progress_handler(None, 0)
        return work[0]

    alone = cost(project.receive("alone"), "alone")
    with project.write() as write:
        waiting = [gate.receive(write, source=gate.LIVE, input=CAMERA, request=f"batch-{n}", basis=BASIS, known=project.known,
                                now=project.now).intake for n in range(2000)]
    found = [cost(intake, f"batch-{n}") for n, intake in enumerate(waiting[:3])]
    assert max(found) < alone * 1.05, (alone, found)       # one step for each of the 2,000 would add 200
