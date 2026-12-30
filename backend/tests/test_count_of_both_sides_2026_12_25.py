"""The count where two changes meet: what the model answered (R208, ``test_answer_of_the_model``) and the candidates outside the
sample, the unproven photos and the first rejects of a line (``test_field_tally``). ``field_evidence.word`` says all of it once."""
import json
import random
import time

import pytest

from backend.api.v2 import decision_records, field_evidence, line_answers, store
from backend.api.v2.errors import ApiV2Error
from backend.tests.line_photos import damage, file_of, lose
from backend.tests.photo_shown import look_line
from backend.tests.test_answer_of_the_model_2026_12_25 import GOOD, counted, gives, judging, known_inputs  # noqa: F401  (fixture)
from backend.tests.test_api_v2 import png, server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: F401  (fixtures)
from backend.tests.test_field_evidence import config
from backend.tests.test_field_tally_2026_12_24 import acted, candidate, decided, of_line, same, told, waiting
from backend.tests.test_line_answers_2026_12_22 import sender  # noqa: F401  (fixture)
from backend.tests.test_line_originals import sha
from backend.tests.test_line_prerequisites_2026_12_22 import own_pass, recorded  # noqa: F401  (fixture)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

FILES = dict(filesUnproven=True)


def of_form(cfg, form):
    """One photo the model calls good, and what became of that answer before a person rejects it."""
    item = candidate(cfg, 1)
    given = item["fieldAssignment"]
    if form == "passed":
        given.update(automaticPass=True, suspended=False)
        return dict(item, verdict="합격", reasons=["OK"])
    if form == "a record of the first version":
        given.pop("automaticPass")
    elif form == "drawn for the sample":
        given.update(stream="audit", auditDeadline=9e9)
    elif form == "before the gate opened":
        given.update(stream="held")
    elif form == "change watch, in the settings":
        given.update(config=dict(cfg, driftHeld=True))
    elif form == "change watch, in the policy of the review":
        item["fieldReviewPolicy"] = dict(cfg, driftHeld=True)
    elif form == "change watch, in the record":
        item["driftReviewHeld"] = True
    elif form == "unproven files":
        given.update(FILES)
    elif form == "unproven files, and the pass was taken back":
        given.update(FILES, passWithheld=True)
    elif form == "unproven photo of a line":
        item = of_line(item, unproven=True)
    elif form == "pass not given to the line":
        item = of_line(item, withheld=True)
    elif form == "the answer repeats a person's reject":
        item = dict(of_line(item, withheld=True), verdict="불합격", reasons=["operator_decision"])
    return item


# What a person's reject of each is: ``observedPassMiss``, ``missed`` (every such reject, wherever it was found) and
# ``unmeasured`` (a pass outside the sample, which later catches cannot outweigh), whether the stop names this record
# (``stop_notice``), and whether it is told although automatic pass was closed before (``_announce``): a part that left as good is.
FORMS = {
    "a candidate held again": (0, 1, 0, 0, 0),
    "before the gate opened": (0, 1, 0, 0, 0),
    "passed": (1, 1, 1, 1, 1),
    "a record of the first version": (1, 1, 1, 0, 1),
    "drawn for the sample": (1, 1, 0, 1, 1),
    "change watch, in the settings": (1, 1, 1, 1, 1),
    "change watch, in the policy of the review": (1, 1, 1, 1, 0),
    "change watch, in the record": (1, 1, 1, 1, 1),
    "unproven files": (0, 1, 0, 0, 0),
    "unproven files, and the pass was taken back": (1, 1, 1, 1, 0),
    "unproven photo of a line": (1, 1, 1, 1, 1),
    "pass not given to the line": (1, 1, 1, 1, 0),
    "the answer repeats a person's reject": (1, 1, 1, 1, 0),
}


@pytest.mark.parametrize("form", FORMS)
def test_what_a_persons_reject_of_a_good_answer_is(tmp_path, form):
    """One rule: the two numbers are read side by side and never added, and no form gives a catch. Two places repeat a part of
    the rule in their own words, and this says where they answer less than it."""
    cfg = config(n=0)
    with decision_records.connection(tmp_path) as db:
        item = of_form(cfg, form)
        decision_records.save(db, item)
        assert told(db, cfg["key"])[:2] == (0, 0) and not field_evidence.read(db, cfg["key"])["observedPassMiss"]
        item = acted(item, "a", "NG") if item["source"] == "api" else decided(item, "NG", "2026-12-24T01:00:00+00:00")
        decision_records.save(db, item)
        same(db, cfg["key"], None)
        totals = field_evidence.read(db, cfg["key"])
        row, = field_evidence._records(db, cfg["key"])
        said = field_evidence.word(row)
        assert totals["observedPassMiss"] == said["passMiss"] and not totals["caught"]
        reason = field_evidence.stop_reason([totals], .05, time.time())
        assert (reason in field_evidence.MISS_STOPS) is said["passMiss"]
        notice = field_evidence.stop_notice(db, "m", .05, reason)
        assert notice is None or notice["decisionId"] == item["decisionId"]
        announced = db.execute("select count(*) from mes.field_notices where json_extract(body,'$.type')='field_pass_miss'").fetchone()[0]
        assert (int(said["passMiss"]), totals["missed"], int(said["unmeasured"]), int(notice is not None), announced) == FORMS[form]


@pytest.mark.parametrize("stream", ["held", "audit", "unsampled"])
@pytest.mark.parametrize("good, passes, excluded, verdict", [
    (good, passes, excluded, verdict) for good in (True, False) for passes in (True, False) for excluded in (True, False)
    for verdict in ("재검", "합격", "불합격")])
def test_a_photo_the_evidence_needs_is_one_the_count_waits_for(stream, good, passes, excluded, verdict):
    """``_required_photo`` says of a photo nobody decided what ``word`` calls waiting, and leaves out the ones that give no
    evidence, but for the sample. A reject of the held period it asks for by the draw, which the count does not know."""
    item = dict(candidate(config(n=0), 1), verdict=verdict)
    item["fieldAssignment"].update(stream=stream, wouldPass=good, automaticPass=passes, excluded=excluded)
    waits = field_evidence.word(item)["waits"]
    assert field_evidence._required_photo(item["fieldAssignment"], verdict) is (waits and (stream == "audit" or not excluded))


@pytest.mark.parametrize("seed", range(6))
def test_every_mixture_with_unproven_files_is_counted_by_its_parts(tmp_path, seed):
    pick, cfg, items = random.Random(seed), config(n=0), {}
    with decision_records.connection(tmp_path) as db:
        for _ in range(120):
            if len(items) < 4 or pick.random() < .4:
                number = len(items) + 1
                item = candidate(cfg, number, bundle=f"unit-{pick.randrange(12)}", wouldPass=pick.random() < .8,
                                 stream=pick.choice(["unsampled", "unsampled", "held", "audit", "rejected"]), auditDeadline=9e9)
                if pick.random() < .5:
                    item["fieldAssignment"].update(FILES, **({"passWithheld": True} if pick.random() < .5 else {}))
                if pick.random() < .7:
                    item = of_line(item, unproven=pick.random() < .3)
                    if pick.random() < .3:
                        item.update(verdict="불합격", reasons=["defect_found"])
            else:
                item = items[pick.choice(list(items))]
                try:
                    word = pick.choice(["OK", "NG", None])
                    item = (acted(item, pick.choice("ab"), word) if item["source"] == "api"
                            else decided(item, word, "2026-12-24T01:00:00+00:00"))
                except ApiV2Error:
                    continue   # said already, or nothing of theirs to take back
            items[item["decisionId"]] = item
            decision_records.save(db, item)
            same(db, cfg["key"], None)


def test_a_first_reject_that_a_resend_brings_back_bars_the_part_at_once(tmp_path):
    """An earlier version took what stood after a person for the first answer. The request key knows better: the record learns it
    with a resend, and the count is told, because the first answer is what bars the part."""
    cfg = config(n=0)
    with decision_records.connection(tmp_path) as db:
        item = acted(of_line(waiting(cfg, 1)), "a", "NG")
        decision_records.save(db, item)
        assert told(db, cfg["key"])[:3] == (1, 0, 0)
        assert line_answers.keep_first(item, ("불합격", ["defect_found"]))
        db.execute("update mes.decisions set body=? where id=?", (json.dumps(item), item["decisionId"]))
        field_evidence.recount_record(db, item)
        assert told(db, cfg["key"])[:3] == (0, 0, 0)


def test_the_gate_reads_the_defects_and_the_misses_of_the_same_count(tmp_path):
    """``independentDefects`` and ``independentMisses`` are what every page and report reads. A pass that was observed and not
    measured is a miss in both, and closes the gate by its own reason besides."""
    cfg = config(n=0)
    with decision_records.connection(tmp_path) as db:
        def gate():
            found = field_evidence.permission(cfg, field_evidence.read(db, cfg["key"]))
            return found["independentDefects"], found["independentMisses"], found["reason"]

        decision_records.save(db, decided(waiting(cfg, 1), "NG", "2026-12-24T01:00:00+00:00"))
        assert gate() == (1, 0, "miss_bound_exceeded")
        decision_records.save(db, decided(candidate(cfg, 2), "NG", "2026-12-24T01:00:00+00:00"))
        assert gate() == (2, 1, "miss_bound_exceeded")
        decision_records.save(db, acted(of_line(candidate(cfg, 3), withheld=True), "a", "NG"))
        assert gate() == (3, 2, "unmeasured_pass_miss")


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("word", [None, "NG", "OK"])
def test_the_kept_photo_of_a_line_is_no_part_of_the_count(sender, known_inputs, monkeypatch, word):  # noqa: F811
    """There, damaged and lost: the record is counted again and nothing changes. The model passed the part, and the line was
    not given the pass."""
    api, base, project, infer, _ = sender
    judging(monkeypatch, project, GOOD["classification"])
    data = png(dot=7)
    answer = infer("kept", data=data).raise_for_status().json()
    if word:
        look_line(api, base, answer["decisionId"])
        api.put(base + f"/line-decisions/{answer['decisionId']}/confirmation",
                json=dict(revision=0, verdict=word)).raise_for_status()
    record = recorded(project, answer)
    first = counted(project, record)
    assert first == gives(caught=97, missed=int(word == "NG"), observedPassMiss=int(word == "NG"), confirmedGood=int(word == "OK"))   # (``own_pass``)
    kept = file_of(project, sha(data))
    assert kept.read_bytes() == data
    for change in (lambda *_: None, damage, lose):
        change(project, sha(data))
        with decision_records.connection(store.v2_dir(project)) as db:
            field_evidence.recount_record(db, record)
        assert counted(project, record) == first
    assert not kept.exists()
