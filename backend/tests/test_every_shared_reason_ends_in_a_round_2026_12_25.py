"""Whatever ends every pass of a model or of the project takes their files out of the pass folder in the next round (R227).

The files of the passes are compared for no more than a twentieth of the time. A round in between asks the exits' own
questions (``live_copies._rests_on``), so a reason by which they can say re-check for many passes at once does not wait for
that. ``pass_stops.REASONS`` says of every reason which kind it is; each of that kind has a case here."""
import json
import sqlite3
import time
from types import SimpleNamespace

import pytest

from backend import release_gate
from backend.api.v2 import (
    decision_reasons, decision_records, designation, drift_gate, drift_watch, field_evidence as evidence, inspection_region, live_copies as copies,
    model_binding, pass_stops, record_recovery, store,
)
from backend.api.v2.verdicts import LABEL
from backend.engine import finished_model
from backend.tests import drift_seed
from backend.tests.test_copy_folder_mark_2026_12_24 import again
from backend.tests.test_crosscheck_allowed_folders_2026_12_20 import isolated, local  # noqa: F401
from backend.tests.test_crosscheck_allowed_folders_round2_2026_12_22 import line, sorted_pass  # noqa: F401
from backend.tests.test_crosscheck_paths import publish, shade, stop as stop_watch, until
from backend.tests.test_crosscheck_verdict import _STORED_EVALUATION_PASSES, decide, held_pass, stand_in, stored_evaluation_pass  # noqa: F401
from backend.tests.test_drift_hold_paths import hold
from backend.tests.test_ended_basis_compares_at_once_2026_12_25 import far_from_due, weights
from backend.tests.test_field_evidence import confirm, inspect
from backend.tests.test_inspection_region import LEFT_HALF
from backend.tests.test_one_verdict_at_every_exit import MASKED
from backend.tests.test_pass_copy_place_2026_12_22 import no_round_by_itself  # noqa: F401

# The passes of the model alone are the subject: this release ships them closed.
pytestmark = pytest.mark.usefixtures("opened_release")

FACTS = dict(independentDefects=12, independentMisses=0, missRateUpper95=None, threshold=.8, reason="miss_bound_exceeded")


class Site:
    """One pass of the operating model, given on field evidence and a stored evaluation; its file lies in the pass folder."""

    def __init__(self, sorted_pass, monkeypatch, state=None):  # noqa: F811
        self.api, self.project, self.run, *_, self.path = sorted_pass
        self.monkeypatch, self.directory = monkeypatch, store.v2_dir(self.project)
        self.id = self.run.split("/")[-1] + "-1"
        self.review = self.path.parents[1] / copies.REVIEW / self.path.name
        self.settings(**state or {})
        # The stored evaluation and the inputs as the job of the model has them; the stand-in model has neither.
        monkeypatch.setattr(designation, "stored_pass_facts", lambda project, state, model: (
            None if store.job_entry(project, model).get("evaluations") else dict(split="test", defects=1000, missed=0, missedLocations=0)))
        monkeypatch.setattr(evidence, "excluded_inputs", lambda project, model: (
            set(), set(), "inputsLost" not in store.job_entry(project, model)))
        _STORED_EVALUATION_PASSES["on"] = False
        now = store.metadata(self.project)[0]
        self.config = dict(evidence.configuration("model", FACTS, now), percent=100, inputsKnown=True)
        with self.ledger() as db:
            enough = evidence.needed(0, 0, self.config["target"])
            self.catches = [inspect(db, self.config, f"!{i:03}", group=f"part-{i}", score=.9) for i in range(enough)]
            for item in self.catches:
                confirm(db, item, "NG")
            if since := self.config["reentryAt"]:
                self.summary(db, reentryEvidence=dict(since=since, caught=enough, missed=0, confirmedGood=1))
            given = evidence.assign(db, dict(self.config, percent=0), "d" * 64, "the part", "run", None, False, True)
            assert given["automaticPass"], given
            self.record(db, lambda row: row.update(fieldAssignment=given))

    def ledger(self):
        return decision_records.connection(self.directory)

    def settings(self, **changes):
        with store.transaction(self.project) as state:
            state.update(changes)

    def job(self, **changes):
        with store.transaction(self.project) as state:
            state["jobs"]["model"].update(changes)

    def summary(self, db, **changes):
        body, = db.execute("select body from mes.field_summary where key=?", (self.config["key"],)).fetchone()
        db.execute("update mes.field_summary set body=? where key=?", (json.dumps({**json.loads(body), **changes}), self.config["key"]))

    def record(self, db, change):
        row = json.loads(db.execute("select body from mes.decisions where id=?", (self.id,)).fetchone()[0])
        change(row)
        db.execute("update mes.decisions set body=? where id=?", (json.dumps(row, ensure_ascii=False), self.id))

    def sample_waits(self):
        with self.ledger() as db:
            self.waiting = inspect(db, self.config, "waits", group="part-waits", passed=True)
        assert self.waiting["fieldAssignment"]["stream"] == "audit"

    def shown(self):
        """What the exits say of the photo: the verdict, and the reason."""
        row, = [row for row in self.api.get(self.run.split("/inspections")[0] + "/decisions?newestFirst=true").raise_for_status().json()["items"]
                if row["decisionId"] == self.id]
        return row["verdict"], (row.get("handoutStop") or {}).get("code")


# ---------------------------------------------------------------- what is there before, and the change

def nothing(site):
    pass


def a_sample_waits(site):
    site.sample_waits()


def without_region_in_the_record(site):
    with site.ledger() as db:
        site.record(db, lambda row: row["passBasis"].update(region=None))


def a_person_passed_it(site):
    decide(site.api, site.run, site.api.get(site.run).json(), 1, "OK", 0, override=True, visibleMs=600).raise_for_status()


def judged_after_the_second_designation(site):
    with site.ledger() as db:
        site.record(db, lambda row: row["passBasis"].update(designationRevision=2))


def setting(**changes):
    return lambda site: site.settings(**changes)


def region(**changes):
    return setting(**{inspection_region.KEY: dict(dict(revision=1, include=[LEFT_HALF], exclude=[]), **changes)})


def the_hold_cannot_be_read(site):
    def broken(*args):
        raise OSError("the store of the hold cannot be read")
    site.monkeypatch.setattr(drift_watch, "closed_since_intake", broken)


def no_look(site):
    """The loop makes no look of its own, which would answer again or store what was found."""
    site.monkeypatch.setattr(drift_watch, "tick", lambda *args, **more: None)


def the_look_failed(site):
    """For longer than a moment: in the first round of such a silence no file moves (``drift_watch.momentary``)."""
    no_look(site)
    site.monkeypatch.setitem(drift_watch._silent, drift_watch._folder_key(site.directory), 2)
    drift_gate.fail(site.directory, drift_gate.number(site.directory), "model")


def a_change_was_found(site):
    no_look(site)
    drift_seed.found(site.project)


def the_input_is_not_confirmed_any_more(site):
    """The suite gives every unconfirmed input its 200 photos (``conftest.drift_watch_already_satisfied``): here none came."""
    site.monkeypatch.setattr(drift_watch, "unwatched", lambda *args, **more: drift_watch.COLLECTING)


def a_miss_nobody_can_measure(site):
    with site.ledger() as db:
        missed = inspect(db, dict(site.config, percent=0), "missed", group="part-missed", passed=True)
        assert missed["fieldAssignment"]["stream"] == "unsampled"
        confirm(db, missed, "NG")


def the_sample_was_a_miss(site):
    with site.ledger() as db:
        confirm(db, site.waiting, "NG")


def two_days_pass(site):
    site.monkeypatch.setattr(evidence, "time", SimpleNamespace(time=lambda: time.time() + 2 * 86400))


def a_catch_is_corrected(site):
    with site.ledger() as db:
        confirm(db, site.catches[0], "OK")


def new_defect(site):
    from backend.api.v2 import model_description

    site.monkeypatch.setattr(model_description, "require", lambda *_: {"classes": ["OK", "NG"]})
    with store.transaction(site.project) as state:
        state["photos"]["added"] = dict(label="찍힘", file="added.png", name="added.png", added_at=1)


def evaluated_again(site):
    """Over the region of now: the stand-in model has no manifest that could say so."""
    site.monkeypatch.setattr(inspection_region, "assessment", lambda *args: (None, None))
    site.job(evaluations=[dict(at="2026-12-25")])


def the_new_sample_is_incomplete_again(site):
    with site.ledger() as db:
        site.summary(db, reentryEvidence=dict(since=site.config["reentryAt"], caught=0, missed=0, confirmedGood=0))


def an_unlinked_reject(site):
    with site.ledger() as db:
        db.execute("insert into mes.unlinked_words values(?,?,?,?,?,?)",
                   ("f" * 32 + "-1", "f" * 32, 1, "other.png", "picture", "2026-12-25T00:00:00+00:00"))


TWICE = dict(designationHistory=[dict(id=str(n), at=f"2026-12-0{n}T00:00:00+00:00", actor="test", origin="designation", modelId="model")
                                 for n in (1, 2)])
# reason -> (what is there before, the change). The five of the examiner are marked.
CASES = {
    "normal_label_required": (nothing, setting(normalLabelRequired=True)),
    "normal_label_changed": (nothing, setting(normalRevision=99)),
    "pass_rule_changed": (nothing, setting(passRuleRevision=7)),
    "model_not_designated": (nothing, setting(activeModelId=None)),
    pass_stops.SECOND_PERSON: (a_person_passed_it, setting(secondCheckPercent=100)),
    pass_stops.UNREADABLE: (nothing, the_hold_cannot_be_read),
    inspection_region.HIDDEN_REASON: (nothing, setting(**{inspection_region.KEY: MASKED})),
    inspection_region.CHANGED_REASON: (nothing, region()),
    inspection_region.UNREADABLE_REASON: (without_region_in_the_record, region()),
    evidence.DRIFT_HOLD: (nothing, lambda site: hold(site.project)),
    drift_watch.NO_REFERENCE: (nothing, setting(**{drift_watch.REFERENCE: None})),
    drift_watch.FAILED: (nothing, the_look_failed),
    drift_watch.WRITING: (nothing, a_change_was_found),
    drift_watch.COLLECTING: (nothing, the_input_is_not_confirmed_any_more),
    evidence.REENTRY_REASON: (judged_after_the_second_designation, the_new_sample_is_incomplete_again),
    model_binding.REASON: (nothing, lambda site: weights(site.project).write_bytes(b"other files")),
    model_binding.UNCONFIRMED: (nothing, lambda site: weights(site.project).unlink()),
    pass_stops.LEARNING_UNCHECKED: (nothing, lambda site: weights(site.project).with_name(finished_model.CHECK_FAILED).touch()),
    "confirmed_pass_miss": (a_sample_waits, the_sample_was_a_miss),
    "unverifiable_inputs": (nothing, lambda site: site.job(inputsLost=True)),
    "unmeasured_pass_miss": (a_sample_waits, a_miss_nobody_can_measure),                       # one of the five
    "overdue_audit": (a_sample_waits, two_days_pass),                                          # one of the five
    "miss_bound_exceeded": (nothing, a_catch_is_corrected),                                    # one of the five
    "label_added_after_training": (nothing, new_defect),
    "pass_candidate_held": (nothing, evaluated_again),   # one of the five
    record_recovery.UNLINKED: (nothing, an_unlinked_reject),                                   # one of the five
    release_gate.AUTOMATIC_PASS_CODE: (nothing, lambda site: site.monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", False)),
}
FIVE = ("unmeasured_pass_miss", "overdue_audit", "miss_bound_exceeded", "pass_candidate_held", record_recovery.UNLINKED)
SEEN_BY_THE_SETTING = {pass_stops.SECOND_PERSON}   # asked of the record before every other question, never by ``ended_together``


@pytest.fixture
def site(request, sorted_pass, monkeypatch):  # noqa: F811
    return Site(sorted_pass, monkeypatch, TWICE if getattr(request, "param", None) == evidence.REENTRY_REASON else None)


def ready(site, reason):
    before, change = CASES[reason]
    before(site)
    far_from_due(site.project)
    assert site.path.exists() and site.shown() == (LABEL["OK"], None)
    return change


def alone(monkeypatch, *, without=None):
    """Only the answers are compared: the settings and the files of the model say in every round what they said at the last
    comparison."""
    real = copies._rests_on

    def rests(project, state):
        value = real(project, state)
        kept = copies._compare_at[str(store.v2_dir(project))][1]
        return value and (*kept[:-1], tuple(found for found in value[-1] if without is None or found[1] not in without))

    monkeypatch.setattr(copies, "_rests_on", rests)


def test_every_reason_of_the_product_says_whom_it_ends():
    said = {code for code in decision_reasons.MESSAGES if code not in ("OK", "NG", "REVIEW")}
    said |= set(pass_stops.SINCE) | set(evidence.AUTHORITY_REASONS) | {
        pass_stops.BASIS_UNKNOWN, pass_stops.UNMATCHED, pass_stops.NOT_CARRIED, pass_stops.SECOND_PERSON, pass_stops.UNREADABLE}
    assert not said - pass_stops.REASONS.keys(), "a reason of the product has no class"
    assert not pass_stops.REASONS.keys() - said, "a class is given to a reason that the product does not know"
    assert all(type(condition.every) is bool for condition in pass_stops.CONDITIONS), "nobody said whom this condition ends"


def test_every_shared_reason_has_a_case():
    assert CASES.keys() == {reason for reason, whom in pass_stops.REASONS.items() if whom == pass_stops.EVERY}


def test_a_photo_sent_back_for_its_model_or_score_ends_only_its_own_record():
    from backend.tests.test_crosscheck_openmarks_2026_12_30 import EIGHT

    for reason in EIGHT:
        assert pass_stops.REASONS[reason] == pass_stops.RECORD


@pytest.mark.parametrize("site, reason", [(reason, reason) for reason in CASES], indirect=["site"], ids=CASES)
def test_the_file_leaves_in_the_next_round(site, reason):
    change = ready(site, reason)
    change(site)
    said, why = site.shown()
    assert said == LABEL["REVIEW"] and (why == reason or reason in SEEN_BY_THE_SETTING), why
    again(site.project)
    assert not site.path.exists() and site.review.exists()


@pytest.mark.parametrize("site, reason", [(reason, reason) for reason in CASES if reason not in SEEN_BY_THE_SETTING],
                         indirect=["site"], ids=[reason for reason in CASES if reason not in SEEN_BY_THE_SETTING])
def test_the_answer_alone_is_enough_and_without_it_the_file_stays(site, reason, monkeypatch):
    change = ready(site, reason)
    with site.ledger() as db:
        assert copies._ended_together(site.project, store.metadata(site.project)[0], db) == ()
    change(site)
    with site.ledger() as db:
        answers = {why for _, why in copies._ended_together(site.project, store.metadata(site.project)[0], db)}
    assert answers == {reason} if reason in (*FIVE, release_gate.AUTOMATIC_PASS_CODE) else reason in answers, answers
    with monkeypatch.context() as patch:
        alone(patch, without=answers)
        again(site.project)
        assert site.path.exists() and site.shown()[0] == LABEL["REVIEW"]
    alone(monkeypatch)
    again(site.project)
    assert not site.path.exists() and site.review.exists()


# ---------------------------------------------------------------- the passes that a round has to ask for

def test_a_pass_that_a_person_gave_since_the_comparison_leaves_as_well(line, monkeypatch):  # noqa: F811
    """No pass stood when the files were compared; this one's copy went into the pass folder afterwards."""
    api, project, run, share, *_ = line
    stand_in(monkeypatch, held_pass)
    publish(share / "in" / "part.png", shade(200))
    out = share / "out"
    until(lambda: len(list((out / copies.REVIEW).glob("*.png"))) == 1)
    stop_watch(api, run)
    far_from_due(project)
    decide(api, run, api.get(run).json(), 1, "OK", 0, visibleMs=600).raise_for_status()
    until(lambda: len(list((out / copies.PASS).glob("*.png"))) == 1)
    an_unlinked_reject(SimpleNamespace(ledger=lambda: decision_records.connection(store.v2_dir(project))))
    again(project)
    assert not list((out / copies.PASS).glob("*.png")) and len(list((out / copies.REVIEW).glob("*.png"))) == 1


@pytest.mark.parametrize("broken", ["question", "comparison"])
def test_a_round_that_breaks_off_forgets_no_pass_that_entered(line, monkeypatch, broken):  # noqa: F811
    """The ledger is busy once, in the first round of a hold. The next round asks for the file again, and it leaves then."""
    api, project, run, share, *_ = line
    stand_in(monkeypatch, held_pass)
    publish(share / "in" / "part.png", shade(200))
    out, key = share / "out", str(store.v2_dir(project))
    until(lambda: len(list((out / copies.REVIEW).glob("*.png"))) == 1)
    stop_watch(api, run)
    far_from_due(project)
    decide(api, run, api.get(run).json(), 1, "OK", 0, visibleMs=600).raise_for_status()
    until(lambda: len(list((out / copies.PASS).glob("*.png"))) == 1)
    an_unlinked_reject(SimpleNamespace(ledger=lambda: decision_records.connection(store.v2_dir(project))))
    holder, name = (pass_stops, "ended_together") if broken == "question" else (copies, "_compare")
    real, raised = getattr(holder, name), []

    def busy(*args, **kwargs):
        if raised:
            return real(*args, **kwargs)
        raised.append(1)
        copies._entered.setdefault(key, set()).add(("another", 1))   # it enters in this very moment
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(holder, name, busy)
    again(project)
    assert raised and len(list((out / copies.PASS).glob("*.png"))) == 1
    assert copies._entered[key] == {(run.split("/")[-1], 1), ("another", 1)}
    again(project)
    assert not list((out / copies.PASS).glob("*.png")) and len(list((out / copies.REVIEW).glob("*.png"))) == 1


def test_a_round_asks_only_and_compares_nothing_while_the_answers_stay(site, monkeypatch):
    site.sample_waits()
    far_from_due(site.project)
    real, compared = copies._compare, []
    monkeypatch.setattr(copies, "_compare", lambda *args, **kwargs: compared.append(args) or real(*args, **kwargs))
    for number in range(3):   # each sample changes the counters, and no answer
        with site.ledger() as db:
            confirm(db, inspect(db, site.config, f"more-{number}", group=f"more-{number}", score=.9), "NG")
        again(site.project)
    assert not compared and site.path.exists()


def test_what_ended_is_compared_once_and_comes_back_in_its_turn(site, monkeypatch):
    """A pass that ends leaves at once. One that stands again waits for the next comparison, and that one is made."""
    ready(site, record_recovery.UNLINKED)(site)
    real, compared = copies._compare, []
    monkeypatch.setattr(copies, "_compare", lambda *args, **kwargs: compared.append(args) or real(*args, **kwargs))
    key = str(site.directory)
    for _ in range(3):
        again(site.project)
        copies._compare_at[key] = time.monotonic() + 3600, copies._compare_at[key][1]
    assert len(compared) == 1 and site.review.exists()
    with site.ledger() as db:
        db.execute("delete from mes.unlinked_words")
    again(site.project)
    assert len(compared) == 1 and site.review.exists() and site.shown() == (LABEL["OK"], None)
    copies._compare_at[key] = 0, copies._compare_at[key][1]   # its turn: twenty times as long as the last comparison took
    again(site.project)
    assert site.path.exists() and not site.review.exists()
    copies._compare_at[key] = time.monotonic() + 3600, copies._compare_at[key][1]
    an_unlinked_reject(site)   # and it is among those that a round asks for again
    again(site.project)
    assert site.review.exists() and not site.path.exists()


def test_an_answer_that_costs_much_is_kept_only_while_nothing_it_is_read_from_changed(site, monkeypatch):
    real, asked = evidence.excluded_inputs, []
    monkeypatch.setattr(evidence, "excluded_inputs", lambda project, model: asked.append(model) or real(project, model))
    monkeypatch.setattr(pass_stops.model_files, "SETTLED_NS", 0)
    far_from_due(site.project)
    asked.clear()
    copies._evidence.clear()
    for _ in range(3):
        again(site.project)
    assert len(asked) == 1
    for change in (lambda: site.job(note="changed"), lambda: weights(site.project).with_name("scores.json").write_text("{}"),
                   lambda: site.settings(fieldPendingHours=23)):
        before = len(asked)
        change()
        with site.ledger() as db:
            copies._ended_together(site.project, store.metadata(site.project)[0], db)
            assert len(asked) == before + 1
            copies._ended_together(site.project, store.metadata(site.project)[0], db)
        assert len(asked) == before + 1
