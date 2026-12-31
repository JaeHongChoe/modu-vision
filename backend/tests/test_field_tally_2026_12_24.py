"""R117: the count of a rule changes by what one record changes, and is always what a count of all its records gives."""
import json
import random

import pytest

from backend.api.v2 import carried, decision_records, field_evidence, field_tally, inspection, line_answers, line_inference, verdicts, watch
from backend.api.v2.decision_reasons import MESSAGES
from backend.api.v2.errors import ApiV2Error
from backend.tests.test_field_evidence import config

SINCE = 5000.


def same(db, key, since):
    """What is stored, what its parts give, and the definition."""
    stored = json.loads(db.execute("select body from mes.field_summary where key=?", (key,)).fetchone()[0])
    assert stored == field_evidence._recount(db, key, since)


def assignment(cfg, pick, number, since):
    stream = pick.choice(["audit", "held", "held", "unsampled", "unsampled", "rejected"])
    at = 1000. * number if since else 1000. + number
    settings = dict(cfg, driftHeld=pick.random() < .1, dense=pick.random() < .1)
    return dict(
        key=cfg["key"], config=settings, bundle=f"unit-{pick.randrange(14)}", group=pick.choice([None, None, None, "lot-1", "lot-2"]),
        scope="run", visual="", seed="00", draw=.5, stream=stream, excluded=pick.random() < .08, wouldPass=pick.random() < .5,
        suspended=False, percent=5., assignedAt=at, receivedAt=at, auditDeadline=at + 86400 if stream == "audit" else None,
        linkedBundles=[f"unit-{pick.randrange(20)}"] if pick.random() < .15 else [], approximate=pick.random() < .5,
        automaticPass=pick.random() < .7, photoScore=pick.choice([None, .4]), sampled=True, rejected=False, newBundle=True)


def decided(item, word, at):
    """``word`` None: the last decision is taken back."""
    history = item["overrideHistory"]
    act = dict(kind="decide", verdict=word) if word else dict(kind="undo", target=len(history))
    entry = dict(event="decision" if word else "undo", revision=len(history) + 1, pid=item["rowId"], actor="a", at=at, decision=word,
                 previous=item.get("humanVerdict"), act=act)
    return dict(item, overrideHistory=[*history, entry], humanVerdict=word,
                verdict={"OK": "합격", "NG": "불합격", None: "재검"}[word])


def of_line(item, *, withheld=False, unproven=False):
    """The same input as a line record that waits for a person: ``withheld``: the model's pass was not given to the line;
    ``unproven``: the line said that nothing proves which part its photo shows."""
    saw = withheld or item["fieldAssignment"]["wouldPass"]   # the two never contradict each other in what a version writes
    item = dict(item, source="api", modelVerdict="OK" if saw else "NG", partId=f"part-{item['decisionId']}")
    if unproven:
        item["capture"] = "unproven"
    if withheld:
        item.update(verdict="합격", fieldAssignment=dict(item["fieldAssignment"], wouldPass=True, automaticPass=True))
        line_answers.not_passed(item, line_answers.PASS_NOT_RELEASED)
        assert item["fieldAssignment"]["passWithheld"] and not item["fieldAssignment"]["automaticPass"]
    return item


def acted(item, user, word):
    """What ``user`` says on a line record (None: an undo), by the functions of the route: the entry and what then stands."""
    item = json.loads(json.dumps(item))
    entry = line_inference.line_action(item, user, word)
    carried.keep_line_base(item)
    item["overrideHistory"].append(entry)
    out = verdicts.line(item)
    return dict(item, verdict=out["verdict"], reasons=out["reasons"], humanVerdict=out["humanVerdict"])


@pytest.mark.parametrize("since", [None, SINCE], ids=["first service", "a model that came back"])
@pytest.mark.parametrize("seed", range(6))
def test_the_count_after_every_record_is_the_count_of_all_of_them(tmp_path, monkeypatch, seed, since):
    pick, cfg = random.Random(seed), dict(config(n=0), reentryAt=since)
    items, anew = {}, []
    again = field_evidence._count_again
    monkeypatch.setattr(field_evidence, "_count_again", lambda *args: anew.append(args[1]) or again(*args))
    with decision_records.connection(tmp_path) as db:
        for step in range(160):
            at = f"2026-12-24T{step // 60:02}:{step % 60:02}:00+00:00"
            if not items or pick.random() < .45:
                number = len(items) + 1
                name = f"{pick.randrange(10**6):06}-{number}"
                item = dict(decisionId=name, time=at, modelId="m", source="run", reasons=[], verdict="재검", humanVerdict=None, runId="run",
                            rowId=number, photoHash=f"photo-{pick.randrange(60)}", overrideHistory=[],
                            fieldAssignment=assignment(cfg, pick, number, since))
                if pick.random() < .1:
                    item["decisionSourceRun"] = "another"
                elif pick.random() < .4:
                    item = of_line(item, withheld=pick.random() < .5, unproven=pick.random() < .4)
            else:
                item = json.loads(db.execute("select body from mes.decisions where id=?", (pick.choice(list(items)),)).fetchone()[0])
                word = None if item["humanVerdict"] and pick.random() < .3 else pick.choice(["OK", "NG"])
                try:
                    item = acted(item, pick.choice("ab"), word) if item["source"] == "api" else decided(item, word, at)
                except ApiV2Error:
                    continue   # said already, or nothing of theirs to take back
                db.execute("delete from mes.field_checks where check_id=?", (item["decisionId"],))
                if word and pick.random() < .4:
                    db.execute("insert into mes.field_checks values(?,?,?)", (item["decisionId"], cfg["key"], pick.choice([None, at])))
            items[item["decisionId"]] = item
            decision_records.save(db, item)
            same(db, cfg["key"], since)
        assert len(anew) == 1   # the first record of the rule: nothing was kept yet
        rule, sums = db.execute("select rule,sums from mes.field_tallies").fetchone()
        parts = lambda: (sorted(db.execute("select place,sums,old from mes.field_tally_units")),  # noqa: E731
                         db.execute("select sums from mes.field_tallies").fetchone())
        kept = parts()
        again(db, cfg["key"], since)
        assert [json.loads(s) for _, s, _ in kept[0]] == [json.loads(s) for _, s, _ in parts()[0]]
        assert json.loads(kept[1][0]) == json.loads(parts()[1][0])


def waiting(cfg, number, **more):
    """A photo of its own that was held for a person."""
    return dict(decisionId=f"p-{number:06}", time=f"2026-12-24T00:00:00.{number:06}+00:00", modelId="m", source="run", reasons=[],
                verdict="재검", humanVerdict=None, runId="run", rowId=number, photoHash=f"photo-{number}", overrideHistory=[],
                fieldAssignment=dict(
                    key=cfg["key"], config=cfg, bundle=f"unit-{number}", group=None, scope="run", visual="", seed="00", draw=.5,
                    stream="held", excluded=False, wouldPass=False, suspended=False, percent=5., assignedAt=1., receivedAt=1.,
                    linkedBundles=[], approximate=True, automaticPass=False, photoScore=None, newBundle=True), **more)


def shown(db, key):
    """What the count gives after an act; it is the definition's as well (``same``)."""
    same(db, key, None)
    found = field_evidence.read(db, key)
    return {name: int(found[name]) for name in ("missed", "observedPassMiss", "confirmedGood", "auditGood", "auditPending")}


COUNTS = dict(missed=0, observedPassMiss=0, confirmedGood=0, auditGood=0, auditPending=0)


@pytest.mark.parametrize("stream", ["audit", "unsampled"])
def test_a_reject_of_a_pass_the_line_was_not_given_is_a_miss_of_that_pass(tmp_path, stream):
    """The model passed the part by itself, whoever was told so. Beside it the same photo without such a pass, which is a miss
    of the pass only where it was drawn at random. Each is a miss in the number, wherever it was found."""
    cfg, audit = config(n=0), int(stream == "audit")
    with decision_records.connection(tmp_path) as db:
        for number, withheld in ((1, True), (2, False)):
            item = waiting(cfg, number)
            item["fieldAssignment"].update(stream=stream, wouldPass=True, auditDeadline=9e9 if audit else None)
            item = of_line(item, withheld=withheld)
            decision_records.save(db, item)
            assert shown(db, cfg["key"]) == dict(COUNTS, auditPending=audit)
            item = acted(item, "a", "NG")
            decision_records.save(db, item)
            assert shown(db, cfg["key"]) == dict(COUNTS, missed=1, observedPassMiss=int(withheld or audit))
            decision_records.save(db, acted(item, "a", None))
            assert shown(db, cfg["key"]) == dict(COUNTS, auditPending=audit)
            db.execute("delete from mes.decisions")
            field_evidence.finish(db)


@pytest.mark.parametrize("stream", ["audit", "held", "unsampled"])
def test_a_good_on_a_photo_nothing_proves_is_reviewed_and_no_good(tmp_path, stream):
    cfg, audit = config(n=0), int(stream == "audit")
    with decision_records.connection(tmp_path) as db:
        for unproven in (True, False):
            item = waiting(cfg, 1)
            item["fieldAssignment"].update(stream=stream, auditDeadline=9e9 if audit else None)
            item = of_line(item, unproven=unproven)
            decision_records.save(db, item)
            assert shown(db, cfg["key"]) == dict(COUNTS, auditPending=audit)
            item = acted(item, "a", "OK")
            assert item["humanVerdict"] == "OK" and item["verdict"] == ("재검" if unproven else "합격")
            decision_records.save(db, item)
            assert shown(db, cfg["key"]) == (COUNTS if unproven else dict(COUNTS, confirmedGood=1, auditGood=audit))
            assert not field_evidence.word(next(field_evidence.assignments(db, cfg["key"])))["waits"]
            decision_records.save(db, acted(item, "a", None))
            assert shown(db, cfg["key"]) == dict(COUNTS, auditPending=audit)
            db.execute("delete from mes.decisions")
            field_evidence.finish(db)


@pytest.mark.parametrize("first", ["the reject", "the good"])
def test_both_in_one_unit_and_an_undo_of_each(tmp_path, monkeypatch, first):
    """One part, two photos: a pass that was withheld and that a person rejects, and a good on a photo nothing proves. After
    every act the parts say what the definition says, and no act counts the rule again."""
    cfg, anew = config(n=0), []
    with decision_records.connection(tmp_path) as db:
        items = {}
        for number, how in ((1, dict(withheld=True)), (2, dict(unproven=True))):
            item = waiting(cfg, number)
            item["fieldAssignment"].update(bundle="one part", stream="audit", wouldPass=True, auditDeadline=9e9)
            items[number] = of_line(item, **how)
            decision_records.save(db, items[number])
        monkeypatch.setattr(field_evidence, "_count_again", lambda *args: anew.append(args) or pytest.fail("counted again"))

        def says(number, word):
            items[number] = acted(items[number], "a", word)
            decision_records.save(db, items[number])
            return shown(db, cfg["key"])

        waits, missed = dict(COUNTS, auditPending=1), dict(COUNTS, missed=1, observedPassMiss=1)
        assert shown(db, cfg["key"]) == waits
        if first == "the reject":
            assert says(1, "NG") == dict(missed, auditPending=1)
            assert says(2, "OK") == missed
            assert says(1, None) == waits
            assert says(1, "NG") == missed
            assert says(2, None) == dict(missed, auditPending=1)
        else:
            assert says(2, "OK") == waits
            assert says(1, "OK") == dict(COUNTS, confirmedGood=1, auditGood=1)   # the good of the photo that is proven
            assert says(1, None) == waits
            assert says(1, "NG") == missed
            assert says(2, None) == dict(missed, auditPending=1)
            assert says(1, None) == waits
        assert not anew


@pytest.mark.usefixtures("opened_release")
def test_a_start_counts_each_rule_once_and_repairs_what_differs(tmp_path, monkeypatch):
    cfg, counted = config(n=0), []
    again = field_evidence._count_again
    monkeypatch.setattr(field_evidence, "_count_again", lambda *args: counted.append(args[1]) or again(*args))
    with decision_records.connection(tmp_path) as db:
        with field_evidence.together():
            for number in range(1, 40):
                decision_records.save(db, decided(waiting(cfg, number), "NG", "2026-12-24T01:00:00+00:00"))
            assert not counted and field_evidence.read(db, cfg["key"])["caught"] == 0
        field_evidence.finish(db)
        assert counted == [cfg["key"]] and field_evidence.read(db, cfg["key"])["caught"] == 39
        assert not db.execute("select 1 from mes.field_behind").fetchone()
        same(db, cfg["key"], None)
        db.execute("update mes.field_summary set body=json_set(body,'$.caught',500)")
        field_evidence.finish(db)
        assert field_evidence.read(db, cfg["key"])["caught"] == 39
        assert not field_evidence.permission(cfg, field_evidence.read(db, cfg["key"]))["verified"]
        gate = json.loads(db.execute("select gate from mes.field_policy").fetchone()[0])
        assert gate["reviewAllNormal"] and gate["independentDefects"] == 39
        field_evidence.finish(db)
        notice, = [json.loads(body) for body, in db.execute("select body from mes.field_notices")]
        assert notice["type"] == "field_gate_closed" and notice["gate"] == gate
        assert not notice["previousGate"]["reviewAllNormal"] and not notice["decisionId"]


def test_parts_that_do_not_give_the_count_are_not_used(tmp_path, monkeypatch, caplog):
    cfg = config(n=0)
    monkeypatch.setattr(field_tally, "build", lambda *args: {})
    with decision_records.connection(tmp_path) as db:
        for number in (1, 2):
            decision_records.save(db, decided(waiting(cfg, number), "NG", "2026-12-24T01:00:00+00:00"))
            same(db, cfg["key"], None)
    assert "counted anew each time" in caplog.text


@pytest.mark.usefixtures("opened_release")
def test_what_opened_or_missed_in_a_start_is_told_once(tmp_path):
    cfg = config(n=0)
    with decision_records.connection(tmp_path) as db:
        with field_evidence.together():
            for number in range(1, 98):
                decision_records.save(db, decided(waiting(cfg, number), "NG", "2026-12-24T01:00:00+00:00"))
        field_evidence.finish(db)
        assert not field_evidence.permission(cfg, field_evidence.read(db, cfg["key"]))["reviewAllNormal"]
        kinds = [json.loads(body)["type"] for body, in db.execute("select body from mes.field_notices order by id")]
        assert kinds == ["field_gate_opened"]
        with field_evidence.together():
            for number in range(98, 101):
                item = waiting(cfg, number)
                item["fieldAssignment"].update(stream="audit", wouldPass=True, automaticPass=True, auditDeadline=9e9)
                decision_records.save(db, decided(item, "NG", "2026-12-24T01:00:00+00:00"))
        field_evidence.finish(db)
        kinds = [json.loads(body)["type"] for body, in db.execute("select body from mes.field_notices order by id")]
        assert kinds == ["field_gate_opened", *["field_pass_miss"] * 3]
        field_evidence.finish(db)
        assert db.execute("select count(*) from mes.field_notices").fetchone()[0] == 4


# ------------------------------------------- an assignment that cannot be read makes no rule more favorable (J6-4, J6-5)

KEYS = ("key", "config", "bundle", "group", "stream", "excluded", "wouldPass", "linkedBundles", "assignedAt", "receivedAt",
        "auditDeadline", "approximate", "automaticPass", "photoScore", "reason", "passAuthority", "passWithheld", "reentryEvidence", "withdrawn",
        "filesUnproven")
FAVORABLE = ("caught", "confirmedGood", "auditCaught", "auditEligibleCaught", "auditGood", "unsampledGood")


@pytest.mark.parametrize("stream", ["audit", "held", "unsampled"])
@pytest.mark.parametrize("word, passes", [("NG", True), ("NG", False), ("OK", True), (None, True)])
def test_a_record_that_loses_its_assignment_only_takes_away(tmp_path, stream, word, passes):
    cfg, now = config(n=0), 2_000_000.
    with decision_records.connection(tmp_path) as db:
        for number in range(1, 6):
            item = waiting(cfg, number)
            item["fieldAssignment"].update(assignedAt=now, receivedAt=now)
            if number == 3:
                item["fieldAssignment"].update(stream=stream, wouldPass=passes, auditDeadline=now + 86400 if stream == "audit" else None)
                item = decided(item, word, "2026-12-24T01:00:00+00:00") if word else item
            else:
                item = decided(item, "NG" if number % 2 else "OK", "2026-12-24T01:00:00+00:00")
            decision_records.save(db, item)
        name, whole = "p-000003", field_evidence._recount(db, cfg["key"], None)
        body, = db.execute("select body from mes.decisions where id=?", (name,)).fetchone()
        for key in KEYS:
            for value in (None, "", 7, [], {}, "gone"):
                item = json.loads(body)
                if value == "gone":
                    item["fieldAssignment"].pop(key, None)
                else:
                    item["fieldAssignment"][key] = value
                if field_evidence.complete(item["fieldAssignment"]):
                    continue
                db.execute("update mes.decisions set body=? where id=?", (json.dumps(item), name))
                found = field_evidence._recount(db, cfg["key"], None)
                assert all(found[count] <= whole[count] for count in FAVORABLE), (key, value, found)
                assert found["missed"] >= whole["missed"] and found["observedPassMiss"] >= whole["observedPassMiss"], (key, value, found)
                stop = [field_evidence.stop_reason([count], .05, at) for count in (whole, found) for at in (now + 1, now + 90000)]
                assert all(after or not before for before, after in zip(stop[:2], stop[2:])), (key, value, stop)


def test_the_next_decision_of_a_person_ends_it(tmp_path):
    cfg = config(n=0)
    with decision_records.connection(tmp_path) as db:
        item = waiting(cfg, 1)
        item["fieldAssignment"].update(stream="audit", wouldPass=True, automaticPass=True, auditDeadline=9e9)
        item = decided(item, "NG", "2026-12-24T01:00:00+00:00")
        decision_records.save(db, item)
        damaged = json.loads(json.dumps(item))
        damaged["fieldAssignment"].pop("key")
        db.execute("update mes.decisions set body=?", (json.dumps(damaged),))
        field_evidence.finish(db)
        assert field_evidence.read(db, cfg["key"])["missed"] == 1   # a confirmed miss of a rule of this model
        decision_records.save(db, dict(decided(item, "OK", "2026-12-24T02:00:00+00:00"), fieldAssignment=None))
        same(db, cfg["key"], None)
        assert field_evidence.read(db, cfg["key"])["missed"] == 0 and not field_evidence.read(db, cfg["key"])["observedPassMiss"]
        decision_records.save(db, decided(item, "NG", "2026-12-24T03:00:00+00:00"))
        same(db, cfg["key"], None)
        assert field_evidence.read(db, cfg["key"])["missed"] == 1


@pytest.mark.parametrize("since", [None, SINCE], ids=["first service", "a model that came back"])
@pytest.mark.parametrize("seed", range(4))
def test_a_record_that_names_no_rule_is_counted_by_what_it_changes_under_every_rule(tmp_path, monkeypatch, seed, since):
    """A record whose assignment names no rule is read by every rule of its model. Damaged in the ledger, damaged by the
    writing, named again, or of the other rule now: every act leaves both counts as the definition gives them. No act counts
    a rule anew. Only for a model that came back can that be needed (``field_tally.change``)."""
    pick = random.Random(seed)
    rules = [dict(config(n=0), reentryAt=since, key=json.dumps(["m", name])) for name in ("one", "two")]
    whole, anew, again = {}, [], field_evidence._count_again
    monkeypatch.setattr(field_evidence, "_count_again", lambda *args: anew.append(args[1]) or again(*args))
    with decision_records.connection(tmp_path) as db:
        for number in range(1, 25):
            cfg = rules[number % 2]
            item = dict(waiting(cfg, number), fieldAssignment=assignment(cfg, pick, number, since), photoHash=f"photo-{pick.randrange(12)}")
            whole[item["decisionId"]] = item["fieldAssignment"]
            decision_records.save(db, of_line(item) if pick.random() < .5 else item)
        assert sorted(set(anew)) == sorted(cfg["key"] for cfg in rules) and len(anew) == 2
        counted = 0
        for step in range(120):
            name = pick.choice(sorted(whole))
            item = json.loads(db.execute("select body from mes.decisions where id=?", (name,)).fetchone()[0])
            damage = pick.choice(["no key", "a number", "a text", "nothing", "the other rule", "whole", "whole"])
            found = dict(whole[name])
            if damage == "no key":
                found.pop("key")
            elif damage in ("a number", "the other rule"):
                found["key"] = 7 if damage == "a number" else next(cfg["key"] for cfg in rules if cfg["key"] != found["key"])
            found = {"a text": "a text", "nothing": None}.get(damage, found)
            item["fieldAssignment"] = found
            if damage in ("no key", "a number", "a text") and pick.random() < .5:   # nobody counted this; the act that follows does
                db.execute("update mes.decisions set body=? where id=?", (json.dumps(item), name))
            word = None if item["humanVerdict"] and pick.random() < .3 else pick.choice(["OK", "NG"])
            try:
                item = (acted(item, pick.choice("ab"), word) if item["source"] == "api"
                        else decided(item, word, f"2026-12-24T{step // 60:02}:{step % 60:02}:00+00:00"))
            except ApiV2Error:
                pass   # said already, or nothing of theirs to take back: written as it is
            decision_records.save(db, item)
            for cfg in rules:
                same(db, cfg["key"], since)
            counted += damage != "whole"
        assert counted and (since or len(anew) == 2)


def test_a_record_that_is_no_json_stops_neither_the_opening_of_a_ledger_nor_a_count(tmp_path):
    """A ledger of an earlier version has no index of the records that name no rule. It is made when this version opens it,
    also over a damaged record (kept in the trends test as well: such a record can be written over a good one)."""
    cfg = config(n=0)
    with decision_records.connection(tmp_path) as db:
        for number in (1, 2, 3, 4):
            item = waiting(cfg, number)
            item["fieldAssignment"].update(stream="audit", wouldPass=True, automaticPass=True, auditDeadline=9e9)
            if number == 4:
                item["fieldAssignment"].pop("key")
            decision_records.save(db, decided(item, "NG", "2026-12-24T01:00:00+00:00"))
        whole = field_evidence._recount(db, cfg["key"], None)
        assert whole["missed"] == 4
        db.execute("drop index mes.field_no_rule")
        db.create_function("json_extract", 2, lambda body, key: None, deterministic=True)   # as the trends test does
        db.execute("insert into mes.decisions values('broken','2026-12-24T00:00:00+00:00','{')")
    decision_records.forget(tmp_path)
    with decision_records.connection(tmp_path) as db:
        plan = " ".join(row[3] for row in db.execute(
            f"explain query plan select id from mes.decisions where {field_evidence._UNNAMED} and json_extract(body,'$.modelId')='m'"))
        assert "field_no_rule" in plan and "SCAN" not in plan
        assert field_evidence._recount(db, cfg["key"], None) == whole


# Where each reason of a record stands in the count (``field_evidence.word``). The photo or the request was not judged:
# its record has no sample assignment, and is no observation of any rule.
NOT_JUDGED = frozenset((
    "model_deleted", "not_found", "line_model_mode", "enhancement_mismatch", "unsupported_model",
    "processing_failed", "unreadable", "too_large", "engine_error", "model_evidence_unavailable", "training_history_unavailable",
    "replaced_before_inspection", "removed_before_inspection", "stopped_before_inspection", "stopped_without_copy",
    "kept_photo_unused", "secured_copy_changed", "no_photo", "photo_incomplete", "unsupported_format", "unsupported_depth", "multiple_frames",
    "derived_image", "synthetic", "invalid_request_key", "inference_busy", "commissioning_closed", "duplicate_content",
    "model_not_ready", "stored_unreadable", "line_not_offered"))
# A judged photo can carry it, or the state of its record says it. The count is that of the assignment and of the person's
# word: whatever stopped the pass, or sent the record back, gives nothing and takes nothing away.
COUNTED = frozenset((
    "learned_enhancement_requires_review", "calibration_processing_failed", "insufficient_good_score_variation",
    "evidence_check_running", "drift_no_reference", "drift_calculation_failed", "drift_collecting", "drift_recheck",
    "confirmed_pass_miss", "unmeasured_pass_miss", "overdue_audit", "drift_hold", "unverifiable_inputs",
    "redesignation_confirmation_required", "field_confirmation", "pass_candidate_held", "automatic_pass_not_offered",
    "inherited_review", "reject_suspended",
    "reject_sample", "audit_sample", "trial_run", "normal_label_required", "normal_label_changed", "label_added_after_training",
    "pass_rule_changed",
    "model_not_designated", "no_completion_signal", "model_files_changed", "model_files_unconfirmed", "learning_check_failed", "anomaly_review_band", "anomaly_no_reject",
    "suspected_capture_fault", "miss_bound_exceeded", "low_confidence", "line_pass_not_released", "capture_unproven",
    "not_delivered", "automatic_pass_suspended", "automatic_pass_override_revoked", "unverified_empty_detection", "box_limit",
    "outside_inspection_region", "inspection_region_hidden", "inspection_region_unreadable", "inspection_region_changed",
    "independent_defect_missed", "no_independent_defect_check", "calibration_defect_missed", "legacy_model_inputs",
    "legacy_model_reviewed", "stop_unconfirmed", "changed_evidence", "pass_basis_unknown", "pass_unconfirmed",
    "answer_unconfirmed", "same_photo_other_part", "source_decision_changed", "conflicting_decisions", "opinions_differ",
    "deleted_inspection_reject", "carried_pass_ended", "settlement_open", "region_defect", "source_decision_waiting",
    "decision_undone", "first_answer_unknown", "legacy_history", "record_behind", "record_unmatched", "record_damaged",
    "inspection_unavailable", "unlinked_reject", "unverified_source", "operator_decision", "timeout", "sorted_by_model",
    "no_verdict", "second_check_pending", "restored_pass_held", "OK", "NG", "REVIEW"))


def test_every_reason_code_has_its_place_in_the_count():
    """A new code belongs to one of the two lists before it is used: whoever adds it says whether its photo was judged."""
    assert not NOT_JUDGED & COUNTED
    assert set(MESSAGES) == NOT_JUDGED | COUNTED
    assert {code for code in MESSAGES if inspection.failed(dict(reason=code))} <= NOT_JUDGED
    assert {*watch.WITHOUT_PHOTO, watch.STOPPED} <= NOT_JUDGED


@pytest.mark.parametrize("code", sorted(MESSAGES))
def test_a_reason_neither_gives_evidence_nor_takes_it_away(tmp_path, code):
    """Each code on a record of every stream, before a person said anything, after a good and after a reject. The record of
    a photo that was not judged leaves the count where it was, also with a person's word."""
    cfg = config(n=0)

    def steps(db, reasons, first=0, judged=True):
        number = first
        for stream in ("audit", "unsampled", "held", "rejected"):
            for word in (None, "OK", "NG"):
                number += 1
                item = dict(waiting(cfg, number), rowId=1, runId=f"run-{number}", reasons=reasons, modelReason=(reasons or [None])[0])
                item["fieldAssignment"].update(stream=stream, wouldPass=stream != "rejected", auditDeadline=9e9 if stream == "audit" else None)
                if not judged:
                    item["fieldAssignment"] = None
                decision_records.save(db, item)
                if word:
                    decision_records.save(db, decided(item, word, "2026-12-24T01:00:00+00:00"))
        return shown(db, cfg["key"])

    plain = tmp_path / "plain"
    plain.mkdir()
    with decision_records.connection(plain) as db:
        expected = steps(db, [])
    assert all(expected.values())
    with decision_records.connection(tmp_path) as db:
        assert steps(db, [code] if code in COUNTED else []) == expected
        assert steps(db, [code], first=100, judged=False) == expected


# ------------------------------------------- a pass candidate outside the sample, and a record first answered with a reject

def candidate(cfg, number, **given):
    """A part the model calls good, of a unit drawn while automatic pass was open. Now it is held, so a person is asked."""
    item = waiting(cfg, number)
    item["fieldAssignment"].update(dict(stream="unsampled", wouldPass=True, suspended=True), **given)
    return item


def told(db, key):
    """Catches, misses, goods and the photo that holds back a catch, by the parts and by the definition."""
    same(db, key, None)
    found = field_evidence.read(db, key)
    return found["caught"], found["missed"], found["confirmedGood"], (found["waitingForReview"] or {}).get("decisionId")


def settled(item, word):
    """A manager settles the disagreement on a line record (``line_inference.settle_line``)."""
    item = json.loads(json.dumps(item))
    item["overrideHistory"].append(dict(
        actor="manager", at="2026-12-25T03:00:00+00:00", revision=len(item["overrideHistory"]) + 1, event="settlement", decision=word,
        previous=item.get("humanVerdict"), reason="looked at together", act=dict(kind=verdicts.SETTLE, verdict=word)))
    out = verdicts.line(item)
    return dict(item, verdict=out["verdict"], reasons=out["reasons"], humanVerdict=out["humanVerdict"])


@pytest.fixture
def after_a_catch(tmp_path, monkeypatch):
    """``start(item)``: this photo waits, and a later part was caught. Returns ``said(item)``: what counts once it is written.
    From then on no act counts the rule anew."""
    cfg = config(n=0)
    with decision_records.connection(tmp_path) as db:
        def said(item):
            decision_records.save(db, item)
            return told(db, cfg["key"])

        def start(item):
            said(item)
            said(waiting(cfg, 2))
            monkeypatch.setattr(field_evidence, "_count_again", lambda *_: pytest.fail("counted again"))
            return said, said(decided(waiting(cfg, 2), "NG", "2026-12-24T01:00:00+00:00"))

        yield cfg, db, start


FIRST = "p-000001"


@pytest.mark.parametrize("source", ["folder", "line"])
def test_a_candidate_outside_the_sample_holds_a_later_catch_and_its_defect_is_missed(after_a_catch, source):
    cfg, db, start = after_a_catch
    item = candidate(cfg, 1)
    if source == "line":
        item = of_line(item)
        act = lambda word, user="a": acted(item, user, word)   # noqa: E731
    else:
        act = lambda word: decided(item, word, "2026-12-24T02:00:00+00:00")   # noqa: E731
    said, counted = start(item)
    assert counted == (0, 0, 0, FIRST)
    item = act("OK")
    assert said(item) == (1, 0, 1, None)
    item = act(None)
    assert said(item) == (0, 0, 0, FIRST)
    item = act("NG")
    assert said(item) == (1, 1, 0, None)
    assert not field_evidence.read(db, cfg["key"])["observedPassMiss"]   # nobody was given a pass for it
    item = act(None)
    assert said(item) == (0, 0, 0, FIRST)


@pytest.mark.parametrize("what, missed, stops", [
    ("candidate", 1, False), ("withheld", 1, True), ("passed", 1, True), ("audit", 1, True), ("drift hold", 1, True),
    ("unproven", 1, True), ("model's reject", 0, False)])
def test_what_a_found_defect_is_charged_as(tmp_path, what, missed, stops):
    """``missed`` is a number, ``observedPassMiss`` says that the rule has to stop: nothing adds the two. Every
    good answer that a person rejects is in the number, wherever it was found (since the drift branch; before, a pass outside the
    sample was only a reason to stop). The rule stops where the model passed the part by itself, where the photo was drawn, under
    a drift hold, and where nothing ties the photo to its part."""
    cfg = config(n=0)
    item = candidate(cfg, 1, wouldPass=what != "model's reject")
    if what == "audit":
        item["fieldAssignment"].update(stream="audit", auditDeadline=9e9)
    if what == "drift hold":
        item["fieldAssignment"].update(config=dict(cfg, driftHeld=True))
    if what == "passed":
        item = dict(of_line(item), verdict="합격", reasons=["OK"])
        item["fieldAssignment"].update(automaticPass=True, suspended=False)
    else:
        item = of_line(item, withheld=what == "withheld", unproven=what == "unproven")
    with decision_records.connection(tmp_path) as db:
        decision_records.save(db, item)
        decision_records.save(db, acted(item, "a", "NG"))
        assert told(db, cfg["key"])[1] == missed
        assert field_evidence.read(db, cfg["key"])["observedPassMiss"] is stops


def test_a_second_person_and_a_settlement_on_such_a_candidate(after_a_catch):
    cfg, db, start = after_a_catch
    said, _ = start(of_line(candidate(cfg, 1)))
    item = acted(of_line(candidate(cfg, 1)), "a", "OK")
    db.execute("insert into mes.field_checks values(?,?,null)", (FIRST, cfg["key"]))
    assert said(item) == (0, 0, 0, FIRST) and field_evidence.read(db, cfg["key"])["waitingForReview"]["secondCheck"]
    db.execute("update mes.field_checks set agreed_at='2026-12-24T02:00:00+00:00'")
    assert said(item) == (1, 0, 1, None)
    item = acted(item, "b", "NG")
    assert item["verdict"] == "불합격" and said(item) == (1, 1, 0, None)
    assert verdicts.unsettled(verdicts.line(item)["standing"])
    passed = settled(item, "OK")
    # The second person's defect opinion outlives the settlement: the part waits for them, and is a miss until then.
    assert said(passed) == ((1, 0, 1, None) if passed["humanVerdict"] == "OK" else (0, 1, 0, FIRST))
    item = settled(item, "NG")
    assert (item["verdict"], item["humanVerdict"]) == ("불합격", "NG") and said(item) == (1, 1, 0, None)


def test_an_automatic_pass_waits_for_nobody_until_the_line_is_refused_it(after_a_catch):
    """The answer sent again: the record is a re-check from then on, and its defect is a miss of the pass the model gave."""
    cfg, db, start = after_a_catch
    item = dict(of_line(candidate(cfg, 1, suspended=False, automaticPass=True)), verdict="합격", reasons=["OK"])
    said, counted = start(item)
    assert counted == (1, 0, 0, None)
    line_answers.not_passed(item, verdicts.CONFLICT)
    assert said(item) == (0, 0, 0, FIRST)
    assert said(acted(item, "a", "NG")) == (1, 1, 0, None)
    assert field_evidence.read(db, cfg["key"])["observedPassMiss"] and field_evidence.read(db, cfg["key"])["unmeasuredPassMiss"]


@pytest.mark.parametrize("passes", [False, True])
def test_a_line_record_first_answered_with_a_reject_bars_its_part_and_no_other(after_a_catch, passes):
    """Its word is a found defect or an opinion on an over-detection. A second photo of the part, from a folder, was caught."""
    cfg, db, start = after_a_catch
    item = dict(of_line(waiting(cfg, 1)), verdict="불합격", reasons=["defect_found"])
    item["fieldAssignment"].update(wouldPass=passes, bundle="one part", **({} if passes else dict(stream="rejected", rejected=True)))
    said, counted = start(item)
    assert counted == ((0, 0, 0, FIRST) if passes else (1, 0, 0, None))
    other = waiting(cfg, 3)
    other["fieldAssignment"]["bundle"] = "one part"
    other = decided(other, "NG", "2026-12-24T01:00:00+00:00")
    assert said(other) == ((0, 0, 0, FIRST) if passes else (2, 0, 0, None))
    item = acted(item, "a", "NG")
    assert said(item) == (1, int(passes), 0, None)
    # A good there is an opinion on an over-detection. No verdict stands by it, so the count is the one before anybody looked.
    item = acted(item, "a", "OK")
    assert (item["verdict"], item["humanVerdict"]) == ("불합격", None)
    assert said(item) == ((0, 0, 0, FIRST) if passes else (2, 0, 0, None))


@pytest.mark.parametrize("since", [None, SINCE], ids=["first service", "a model that came back"])
@pytest.mark.parametrize("seed", range(4))
def test_every_mixture_of_them_is_counted_by_its_parts(tmp_path, monkeypatch, seed, since):
    """Few parts and many photos of each: candidates, passes, withheld and unproven ones, first rejects, and what people say,
    settle and take back, in any order."""
    pick, cfg = random.Random(seed), dict(config(n=0), reentryAt=since)
    items, anew, again = {}, [], field_evidence._count_again
    monkeypatch.setattr(field_evidence, "_count_again", lambda *args: anew.append(args[1]) or again(*args))
    with decision_records.connection(tmp_path) as db:
        for step in range(120):
            if len(items) < 4 or pick.random() < .4:
                number = len(items) + 1
                at = 1000. * number if since else 1000. + number
                item = candidate(cfg, number, bundle=f"unit-{pick.randrange(12)}", assignedAt=at, receivedAt=at,
                                 stream=pick.choice(["unsampled", "unsampled", "held", "rejected"]), wouldPass=pick.random() < .7)
                item = of_line(item, withheld=item["fieldAssignment"]["stream"] == "unsampled" and pick.random() < .3,
                               unproven=pick.random() < .3)
                if not item["fieldAssignment"]["wouldPass"] and pick.random() < .6:
                    item.update(verdict="불합격", reasons=["defect_found"])
                elif item["fieldAssignment"]["stream"] == "unsampled" and item["fieldAssignment"]["wouldPass"] and pick.random() < .3:
                    item["fieldAssignment"].update(automaticPass=True)
                    item["verdict"] = "합격"
            else:
                item = items[pick.choice(list(items))]
                try:
                    item = (settled(item, pick.choice(["OK", "NG"])) if verdicts.unsettled(verdicts.line(item)["standing"])
                            and pick.random() < .5 else acted(item, pick.choice("ab"), pick.choice(["OK", "NG", None])))
                except ApiV2Error:
                    continue   # said already, or nothing of theirs to take back
            items[item["decisionId"]] = item
            decision_records.save(db, item)
            same(db, cfg["key"], since)
        assert len(anew) == 1


def test_parts_kept_by_a_version_that_read_less_of_a_record_are_made_again(tmp_path):
    cfg = config(n=0)
    with decision_records.connection(tmp_path) as db:
        decision_records.save(db, candidate(cfg, 1))
        db.execute("alter table mes.field_tally_rows drop column barred")
    decision_records.forget(tmp_path)
    with decision_records.connection(tmp_path) as db:
        assert not db.execute("select 1 from mes.field_tallies").fetchone()
        decision_records.save(db, decided(candidate(cfg, 1), "NG", "2026-12-24T01:00:00+00:00"))
        assert told(db, cfg["key"]) == (0, 1, 0, None) and db.execute("select 1 from mes.field_tallies").fetchone()
