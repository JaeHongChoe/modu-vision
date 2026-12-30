"""Switching the two-person check on or off, and asking what it would do, keep no other writer of the ledger waiting (R501):
the numbers are those of one count of everything, made in steps (``review_recount``) or only read (``field_reviews.supposed``)."""
from contextlib import closing
import json
import random
import shutil
import sqlite3
import threading
import time

import pytest

from backend.api.v2 import (
    decision_records, evidence_check, field_evidence, field_reviews, review_claims, review_recount, store,
)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_field_evidence import config
from backend.tests.test_field_tally_2026_12_24 import assignment, decided
from backend.tests.test_team_server import team  # noqa: F401

RULES = [config("m", n=0), config("k", n=0)]


def second(item, said, pick):
    """What the catalogue keeps of a second person who answered the last decision of this photo."""
    entry = item["overrideHistory"][-1]
    key = f"second/inspection/{item['decisionId']}/{entry['revision']}"
    return key, dict(id=key, item=key, kind="second", source="inspection", firstReviewer=entry["actor"],
                     run=item["runId"], photoId=str(item["rowId"]), who=pick.choice(["b", "c"]), action=said,
                     decision=entry["decision"], verdict=entry["decision"] if said == "agree" else None, at=entry["at"].replace("T0", "T1"))


def judged(directory, seed, photos=90):
    """A ledger with a random history of inspected photos of two models, and the answers of second persons."""
    pick, answers = random.Random(seed), {}
    with decision_records.connection(directory) as db:
        for number in range(1, photos + 1):
            cfg, at = pick.choice(RULES), f"2026-12-24T0{number // 60}:{number % 60:02}:00+00:00"
            item = dict(decisionId=f"run-{number}", time=at, modelId=json.loads(cfg["key"])[0], source="run", reasons=[],
                        verdict="재검", humanVerdict=None, runId="run", rowId=number, name=f"{number}.png", photoHash=f"photo-{pick.randrange(60)}",
                        overrideHistory=[], fieldAssignment=assignment(cfg, pick, number, None))
            for _ in range(pick.choice([0, 1, 1, 1, 2, 3])):
                word = None if item["humanVerdict"] and pick.random() < .3 else pick.choice(["OK", "NG"])
                item = decided(item, word, at)
                if word and pick.random() < .5:
                    key, said = second(item, pick.choice(["agree", "agree", "disagree"]), pick)
                    answers[key] = said
            decision_records.save(db, item)
    return answers


def everything(directory):
    with decision_records.connection(directory) as db:
        keys = [key for key, in db.execute("select key from mes.field_summary order by key")]
        return dict(evidence={key: field_evidence.read(db, key) for key in keys},
                    sums=[(key, json.loads(sums)) for key, sums in db.execute("select key,sums from mes.field_tallies order by key")],
                    checks=db.execute("select * from mes.field_checks order by check_id").fetchall(),
                    version=db.execute("select * from mes.field_review_state").fetchall(),
                    kept=db.execute("""select id,json_extract(body,'$.secondOpinions'),json_extract(body,'$.driftReviewHeld')
                                       from mes.decisions order by id""").fetchall())


@pytest.fixture
def project(reviewers):  # noqa: F811
    return reviewers[3]


def other_place(project, tmp_path, name):
    """The ledger as it stands, in a place of its own."""
    directory = tmp_path / name / "v2"
    directory.mkdir(parents=True)
    shutil.copy(store.v2_dir(project) / decision_records.FILE, directory / decision_records.FILE)
    return directory


def counted_whole(directory, state):
    with decision_records.connection(directory) as db:
        field_reviews.sync(db, state, verify=True)
    return everything(directory)


def the_end(project):
    until = time.monotonic() + 60
    while job := review_recount_of(project):
        job.join(1)
        assert time.monotonic() < until, "the count does not come to an end"


def review_recount_of(project):
    return field_reviews.jobs.get(str(store.v2_dir(project) / decision_records.FILE))


def begun(project, seed, on):
    """A project whose count stands with the check off (``on``: it is switched on next), or on."""
    directory = store.v2_dir(project)
    answers = judged(directory, seed)
    with store.transaction(project) as state:
        state.update(secondCheckPercent=0 if on else 100, reviewResults=answers)
    counted_whole(directory, store.metadata(project)[0])
    return directory


@pytest.mark.parametrize("on", [True, False], ids=["switched on", "switched off"])
@pytest.mark.parametrize("seed", range(6))
def test_the_numbers_are_those_of_one_count(project, tmp_path, monkeypatch, seed, on):
    directory = begun(project, seed, on)
    before = everything(directory)
    state = store.copied(store.metadata(project)[0], secondCheckPercent=100 if on else 0)
    whole = counted_whole(other_place(project, tmp_path, "whole"), state)
    assert whole["evidence"] != before["evidence"]

    asked = {key: json.loads(said) for key, said in field_reviews.supposed(directory, state).items()}
    assert everything(directory) == before   # it was only asked
    assert before["evidence"] | asked == json.loads(json.dumps(whole["evidence"]))
    assert all(before["evidence"][key] != said for key, said in asked.items())

    at_once = other_place(project, tmp_path, "at once")
    with decision_records.connection(at_once) as db:
        field_reviews.sync(db, state)
    assert everything(at_once) == whole

    monkeypatch.setattr(field_reviews, "INLINE", 0)
    monkeypatch.setattr(evidence_check, "SLICE", 0)
    with field_reviews.transaction(project) as written:
        written["secondCheckPercent"] = 100 if on else 0
    the_end(project)
    assert everything(directory) == whole


class Stopped:
    """The steps wait until they are let go."""

    def __init__(self, monkeypatch):
        self.go, self.came, part = threading.Event(), threading.Event(), review_recount.Recount.part

        def step(job, db, *given):
            self.came.set()
            if not self.go.is_set() and given[-1] >= 20:
                time.sleep(.01)
                return given[-1]
            return part(job, db, *given)

        monkeypatch.setattr(review_recount.Recount, "part", step)
        monkeypatch.setattr(field_reviews, "INLINE", 0)
        monkeypatch.setattr(evidence_check, "SLICE", 0)


@pytest.mark.parametrize("on", [True, False], ids=["switched on", "switched off"])
def test_nothing_passes_and_nobody_waits_until_it_is_counted(project, tmp_path, monkeypatch, on):
    directory, steps = begun(project, 11, on), Stopped(monkeypatch)
    start = time.monotonic()
    with field_reviews.transaction(project) as state:
        state["secondCheckPercent"] = 100 if on else 0
    assert steps.came.wait(20)
    state, cfg = store.metadata(project)[0], RULES[0]
    with decision_records.connection(directory) as db:
        assert field_reviews.recounting(db) and not field_reviews.is_current(db, state)
        shown = field_evidence._present(db, dict(reviewAllNormal=False, reason=None, verified=True))
        assert (shown["reviewAllNormal"], shown["reason"]) == (True, field_evidence.CHECK_RUNNING)
    assert field_evidence.model_stop(project, "m", state)
    # A judgement, an agreement and one that is taken back in the meantime: each is stored at once, and counted once.
    with decision_records.connection(directory) as db:
        item = json.loads(db.execute("select body from mes.decisions where id='run-70'").fetchone()[0])
        item = decided(item, "NG", "2026-12-24T03:00:00+00:00")
        decision_records.save(db, item, field_state=state)
    key, answer = second(item, "agree", random.Random(1))
    asking = type("Asked", (), dict(action="agree", item=key))
    with field_reviews.transaction(project, asking) as state:
        state["reviewResults"][key] = answer
    given = next(key for key, said in state["reviewResults"].items() if said["action"] == "agree" and said["photoId"] == "70" or
                 said["action"] == "agree" and int(said["photoId"]) > 40)
    photo = dict(run="run", photoId=state["reviewResults"][given]["photoId"])
    with field_reviews.transaction(project, undone=photo) as state:
        review_claims.take_answer_back(state, given, state["reviewResults"][given]["who"], "2026-12-24T19:00:00+00:00")
    assert time.monotonic() - start < 20 and review_recount_of(project)
    # The setting is put back and changed once more before the first count is done.
    for percent in (0 if on else 100, 100 if on else 0):
        with field_reviews.transaction(project) as state:
            state["secondCheckPercent"] = percent
    steps.go.set()
    the_end(project)
    state, found = store.metadata(project)[0], everything(directory)
    with decision_records.connection(directory) as db:
        assert field_reviews.is_current(db, state) and cfg["key"] in found["evidence"]
        assert field_evidence._present(db, dict(reviewAllNormal=False))["reviewAllNormal"] is False
    assert found == counted_whole(other_place(project, tmp_path, "whole"), state)


def test_a_stopped_server_goes_on(project, tmp_path, monkeypatch):
    """The process ended after some of the steps. The next one that asks for the count sees to the rest."""
    directory, steps = begun(project, 5, True), Stopped(monkeypatch)
    with field_reviews.transaction(project) as state:
        state["secondCheckPercent"] = 100
    assert steps.came.wait(20)
    review_recount_of(project).cancel.set()
    the_end(project)
    state = store.metadata(project)[0]
    with decision_records.connection(directory) as db:
        assert field_reviews.recounting(db)
        steps.go.set()
        field_reviews.ensure_current(db, project, state)
    the_end(project)
    assert everything(directory) == counted_whole(other_place(project, tmp_path, "whole"), state)


def test_the_preview_takes_no_write_lock(reviewers):  # noqa: F811
    api, _, base, project = reviewers
    directory = begun(project, 3, True)
    ask = lambda: api.get(base + "/review/settings/raise", params=dict(percent=100))  # noqa: E731
    first = ask().raise_for_status().json()
    with closing(sqlite3.connect(directory / decision_records.FILE, isolation_level=None)) as other:
        other.execute("begin immediate")   # somebody writes, and goes on writing
        start = time.monotonic()
        assert ask().raise_for_status().json() == first and time.monotonic() - start < 10
        other.execute("rollback")
