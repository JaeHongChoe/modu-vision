"""A miss never disappears and never helps: counting the defects found in parts a rule passed or would have passed."""
import random

import pytest

from backend.api.v2 import carried, decision_records as ledger, field_evidence as field
from backend.tests.test_field_evidence import confirm, inspect, opened, seed_catches
from backend.tests.whole_records import drawn


@pytest.mark.usefixtures("opened_release")
def test_a_number_joins_catches_and_goods_but_never_misses(tmp_path):
    with ledger.connection(tmp_path) as db:
        cfg = opened(db)
        caught, good = (field.read(db, cfg["key"])[key] for key in ("caught", "confirmedGood"))
        held = dict(cfg, storedPassHeld=True, percent=0)
        for n in range(3):
            confirm(db, inspect(db, held, f"a{n}", group="7", digest=f"a{n}", passed=True, score=.9), "NG")
            confirm(db, inspect(db, held, f"b{n}", group="8", digest=f"b{n}", score=.1), "NG")
            confirm(db, inspect(db, held, f"c{n}", group="9", digest=f"c{n}", passed=True, score=.9), "OK")
        total = field.read(db, cfg["key"])
        assert total["missed"] == 3 and total["confirmedGood"] == good + 1
        assert caught <= total["caught"] <= caught + 1


@pytest.mark.usefixtures("opened_release")
def test_a_number_hands_on_no_draw_and_the_same_photo_only_a_review(tmp_path):
    with ledger.connection(tmp_path) as db:
        cfg = opened(db)

        def stream(ident, percent, **facts):
            return inspect(db, dict(cfg, percent=percent), ident, passed=True, **facts)["fieldAssignment"]["stream"]

        assert stream("a", 0, group="7", digest="a") == "unsampled"
        assert stream("b", 100, group="7", digest="b") == "audit"        # part 7 of last week was not drawn; this one is
        assert stream("c", 0, group="7", digest="c") == "unsampled"      # nor is its review handed on
        assert stream("d", 0, group="8", digest="b") == "audit"          # the same photo again: still to be looked at
        assert stream("e", 100, digest="a") == "audit"                   # not drawn before excuses it from nothing


@pytest.mark.usefixtures("opened_release")
def test_any_photo_of_a_part_that_was_not_drawn_takes_back_its_catch(tmp_path):
    with ledger.connection(tmp_path) as db:
        cfg = opened(db)
        seed_catches(db, cfg, 1, "spare")   # the gate stays open when one catch falls away
        before = field.read(db, cfg["key"])["caught"]
        # Nobody looked at this photo of the part, whatever the model said of it: the stricter of two rules (merge of 2026-12-29).
        flagged = inspect(db, dict(cfg, percent=0), "flagged", group="part-0", digest="flagged", score=.9)
        assert flagged["fieldAssignment"]["stream"] == "unsampled"
        assert field.read(db, cfg["key"])["caught"] == before - 1
        later = inspect(db, dict(cfg, percent=0), "later", group="part-0", digest="later", passed=True, score=.1)
        assert later["fieldAssignment"]["automaticPass"]
        assert field.read(db, cfg["key"])["caught"] == before - 1
        confirm(db, later, "NG")
        after = field.read(db, cfg["key"])
        assert after["missed"] == 1 and after["caught"] == before - 1


@pytest.mark.usefixtures("opened_release")
def test_a_damaged_assignment_of_the_same_photo_hands_on_nothing_and_stops_nothing(tmp_path):
    """The next inspection of that photo has a draw and a unit of its own, as after any damaged one (``_linkable``)."""
    with ledger.connection(tmp_path) as db:
        cfg = opened(db)

        def again():
            return field.assign(db, dict(cfg, percent=0), "a", None, "run", None, False, True)["stream"]

        assert inspect(db, cfg, "a", passed=True)["fieldAssignment"]["stream"] == "audit" == again()
        for name, value in (("seed", None), ("seed", "no number"), ("percent", "5"), ("excluded", 0), ("config.watchHeld", 7)):
            body, = db.execute("select body from mes.decisions where id='a'").fetchone()
            db.execute("update mes.decisions set body=json_set(body,?,?) where id='a'", ("$.fieldAssignment." + name, value))
            assert again() == "unsampled", name
            db.execute("update mes.decisions set body=? where id='a'", (body,))
        assert again() == "audit"


def test_a_miss_of_a_reused_number_counts_after_a_new_designation(tmp_path):
    def row(at, ident, passed):
        return inspected([person("a", "NG")], photoHash=ident, decisionId=ident, humanVerdict="NG", fieldAssignment=sample(
            bundle=ident, group="7", receivedAt=at, assignedAt=at, wouldPass=passed, stream="held", automaticPass=False))
    assert field.summarize_reentry([row(1, "old", False), row(9, "new", True)], 5)["missed"] == 1
    assert field.summarize_reentry([row(1, "old", False), row(9, "new", False)], 5)["caught"] == 0


NOW = "2026-12-22T00:00:00+00:00"


def person(actor, verdict, **more):
    return dict(dict(actor=actor, previous=None, decision=verdict, at=NOW), **more)


def sample(**facts):
    """The assignment of a photo of the model ``m``, with all that every version writes."""
    return drawn(**{**dict(key='["m"]', config=dict(modelId="m")), **facts})


def on_a_line(*history):
    """The same decisions as a line record keeps them: with their number, and with neither ``event`` nor photo."""
    return [dict(row, revision=n) for n, row in enumerate(history, 1)]


def inspected(history, **more):
    """The record of an inspected photo whose decisions these are, in their order (the revision counts them)."""
    rows = [dict(dict(event="decision", revision=n, pid=1), **row) for n, row in enumerate(history, 1)]
    return dict(dict(source="run", decisionId="run-1", runId="run", rowId=1, overrideHistory=rows), **more)


def agreement(who, revision=2, first="b", decision="OK"):
    """What the record keeps of a second person's agreement (``opinions.agreements``)."""
    key = f"second/inspection/run-1/{revision}"
    return dict(id=key, item=key, kind="second", source="inspection", run="run", photoId="1", decision=decision,
                firstReviewer=first, who=who, action="agree", verdict=decision, at=NOW)


@pytest.mark.parametrize("history,verdict,counts", [
    ([person("a", "NG")], "NG", True),
    ([person("a", "NG"), person("a", "OK")], "OK", False),                               # their own correction
    ([person("a", "NG"), person("b", "OK")], "OK", True),                                # one against one
    ([person("a", "NG"), person("b", "OK"), person("c", "OK")], "OK", False),            # two settle it as pass
    ([person("a", "NG"), person("b", None, event="undo", previous="NG",
                              act=dict(kind="disagree", verdict="NG", via="undo", target=1))], None, True),
    ([person("a", "NG"), person("a", None, event="undo", act=dict(kind="undo", target=1))], None, False),
    ([person("a", "OK"), person("b", None, event="disagreement", opinion="NG")], None, True),
    ([person("a", "OK"), person("b", None, event="decision", previous="OK")], None, True),   # an inspection's record
    ([person("a", "OK")], "OK", False),
    ([], None, False),
    # The first person's reject, a second person's undo, one manager's pass: one good, not two.
    ([person("a", "NG"), person("b", None, event="undo", previous="NG", act=dict(kind="disagree", verdict="NG", via="undo", target=1)),
      person("m", "OK")], "OK", True),
    ([person("a", "NG"), person("b", None, event="decision", previous="NG"), person("m", "OK")], "OK", True),
    ([person("a", "NG"), person("b", None, event="disagreement"), person("m", "OK")], "OK", True),
    ([person("a", "NG"), person("b", None, event="decision", act=dict(kind="disagree", verdict="NG", opinion="OK")),
      person("m", "OK")], "OK", False),                                                  # the second said so in so many words
    # Nobody can be named: neither of two people, and nobody else's entry to take back.
    ([person("a", "NG"), person(None, "OK"), person("m", "OK")], "OK", True),
    ([person("a", "NG"), person(" ", "OK"), person("m", "OK")], "OK", True),
    ([person("a", "NG"), person("process-token", "OK"), person("m", "OK")], "OK", True),
    ([person(None, "NG"), person(None, "OK")], "OK", True),
    ([person("process-token", "NG"), person("process-token", "OK")], "OK", False),        # one computer, no accounts
    # An undo leaves its author no earlier statement (the join, section 10): the reject before the dispute that was taken
    # back is history too, and the other person took theirs back. Nobody says defect any more.
    ([person("b", "NG"), person("a", "NG"), person("b", None, event="undo", previous="NG",
                                                      act=dict(kind="disagree", verdict="NG", via="undo", target=2)),
      person("b", None, event="undo", act=dict(kind="undo", target=3)), person("a", None, event="undo", act=dict(kind="undo", target=2)),
      person("m", "OK")], "OK", False),
])
def test_a_defect_opinion_counts_until_two_people_settle_the_part(history, verdict, counts):
    row = inspected(history, fieldAssignment=sample(wouldPass=True), humanVerdict=verdict)
    assert field.missed_defect(row) is counts and field.defect_stands(row) is counts
    assert not field.missed_defect(dict(row, fieldAssignment=sample(wouldPass=False)))


@pytest.mark.parametrize("verdict", ["OK", "NG"])
def test_a_history_that_nobody_can_read_speaks_for_no_model(verdict):
    """An entry that cannot be read could have been a reject: the record is no good part and no catch, and no other photo
    of the same part makes it one. What the person found still weighs against the model."""
    def row(ident, history, *, group="7", passed=verdict == "OK"):
        return inspected(history, decisionId=ident, photoHash=ident, humanVerdict=verdict, fieldAssignment=sample(
            bundle=ident, group=group, wouldPass=passed, stream="held", automaticPass=False))

    def speaks(*rows):
        found = field.summarize(rows)
        return found["confirmedGood"] + found["caught"]

    whole = row("whole", [person("a", verdict)])
    assert speaks(whole) == 1
    for damage in ("x", None, 7, [1]):
        broken = row("broken", [person("a", verdict)])
        broken["overrideHistory"].insert(0, damage)
        assert speaks(broken) == 0 and speaks(whole, broken) == 0
        assert speaks(row("other", [person("a", verdict)], group="8"), broken) == 1     # one record stops no other
    assert speaks(dict(whole, overrideHistory="x")) == speaks(dict(whole, overrideHistory=7)) == 0
    missed = row("missed", [person("a", "NG")], passed=True)
    missed.update(humanVerdict="NG", overrideHistory=["x", *missed["overrideHistory"]])
    assert field.summarize([missed])["missed"] == 1


@pytest.mark.parametrize("facts,saw", [
    (dict(modelWouldPass=True, modelVerdict="OK"), True),                                # held or timed out: still seen as good
    (dict(modelWouldPass=True, fieldAssignment=sample(wouldPass=False)), True),
    (dict(modelWouldPass=False, fieldAssignment=sample(wouldPass=True)), True),
    (dict(modelWouldPass=False, modelVerdict="REVIEW"), False),
    (dict(modelVerdict="NG"), False),
    (dict(modelVerdict=None), False),                                                    # ended before the model answered
    (dict(modelVerdict="REVIEW"), None),
    (dict(modelVerdict="REVIEW", fieldAssignment=sample(wouldPass=False, withdrawn=True)), None),
    (dict(modelVerdict="REVIEW", reasons=["pass_candidate_held"]), True),
])
def test_a_held_part_that_a_person_rejects_is_a_miss_on_every_screen(facts, saw):
    from backend.api.v2 import operation_trends as trends
    row = dict(dict(decisionId="x", source="api", modelId="m", time="2026-12-22T00:00:00+00:00", name="x.png", verdict="재검",
                    reasons=["response_timeout"], initialVerdict="재검", humanVerdict="NG",
                    overrideHistory=on_a_line(person("a", "NG"))), **facts)
    assert field.model_passed(row) is saw and field.missed_defect(row) is saw
    for settled in (row, dict(row, humanVerdict="OK", verdict="합격", overrideHistory=on_a_line(person("a", "NG"), person("b", "OK")))):
        fact = trends.fact(settled)
        assert field.missed_defect(settled) is saw and field._charged(settled) is (saw is True)
        assert (fact["held"], fact["miss"], fact["human"]) == (int(saw is True), {True: 1, False: 0, None: None}[saw],
                                                               settled["humanVerdict"])
    agreed = dict(row, humanVerdict="OK", verdict="합격",
                  overrideHistory=on_a_line(person("a", "NG"), person("b", "OK"), person("c", "OK")))
    assert field.missed_defect(agreed) is False and trends.fact(agreed)["miss"] == 0


def test_a_pass_once_given_stays_known_whatever_took_it_back():
    row = dict(source="api", initialVerdict="합격", fieldAssignment=dict(automaticPass=False))
    assert field.passed_automatically(row)
    assert not field.passed_automatically(dict(row, initialVerdict="재검"))
    # The very first version did not write ``automaticPass``: what the model saw as good passed there, outside a hold.
    for stream, passed, given in (("unsampled", True, True), ("audit", True, True), ("held", True, False), ("unsampled", False, False)):
        assert field.passed_automatically(dict(source="run", fieldAssignment=sample(stream=stream, wouldPass=passed))) is given
    item = dict(decisionId="x", source="api", verdict="합격", reasons=[], fieldAssignment=dict(automaticPass=True))
    carried.keep_line_base(item)
    assert item["initialVerdict"] == "합격"


@pytest.mark.usefixtures("opened_release")
def test_a_defect_never_leaves_a_gate_open_that_the_same_photo_as_a_pass_would_close(tmp_path):
    """Over random mixes of sampled, held and automatic passes under three cutoffs: every defect a person finds keeps
    or closes each gate, and taking the finding back is the only thing that can open one."""
    rng = random.Random(20261222)
    with ledger.connection(tmp_path) as db:
        rules = [opened(db, prefix=p, threshold=t) for p, t in (("!", .8), ("a", .7), ("b", .9))]

        def gates():
            return [field.permission(rule, field.read(db, rule["key"])) for rule in rules]

        for n in range(40):
            rule = dict(rng.choice(rules), percent=rng.choice((0, 100)), storedPassHeld=rng.random() < .3,
                        driftHeld=rng.random() < .2)
            digest = f"photo-{rng.randint(0, 12)}"
            # On either side of the cutoff: in some models a pass is a high score, in others a low one.
            item = inspect(db, rule, f"z{n:03}", digest=digest, passed=True, score=rng.choice((.75, .85, .95)))
            confirm(db, item, "OK")
            before = gates()
            confirm(db, item, "NG")
            after = gates()
            for old, new in zip(before, after):
                assert new["reviewAllNormal"] or not old["reviewAllNormal"]
                assert new["independentMisses"] >= old["independentMisses"]
                assert new["reviewAllNormal"] or new["missRateUpper95"] <= rule["target"]
            if rng.random() < .6:
                confirm(db, item, "OK")


@pytest.mark.parametrize("who,settles", [("c", True), ("b", False), ("a", True), ("process-token", False), (None, False)])
def test_a_second_check_counts_only_with_the_name_of_somebody_else(who, settles):
    history = [person("a", "NG"), person("b", "OK")]
    row = inspected(history, fieldAssignment=sample(wouldPass=True), humanVerdict="OK", secondCheckedAt=NOW)
    assert field.missed_defect(row)                                                       # a time names nobody
    agreed = dict(row, secondOpinions=[agreement(who)])
    assert field.missed_defect(agreed) is not settles
    # The first person says their good once more after the agreement: it says the same, and the agreement holds.
    repeated = dict(row["overrideHistory"][-1], revision=3)
    assert field.missed_defect(dict(agreed, overrideHistory=[*row["overrideHistory"], repeated])) is not settles
    # Agreeing with somebody else's decision, or with one that is not in the history, is no word about this one.
    for other in (agreement(who, first="d"), agreement(who, revision=3)):
        assert field.missed_defect(dict(row, secondOpinions=[other]))


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("restart", [False, True])
def test_the_agreement_on_a_photo_is_named_in_its_record_for_every_reader(tmp_path, restart):
    """The evidence, the trends and an export read the record; the agreement itself lives in the catalog."""
    key = "second/inspection/run-1/2"
    pending = dict(secondCheckPercent=100, inspectionReviewRevision="1")
    result = dict(id=key, item=key, kind="second", source="inspection", firstReviewer="b", run="run", photoId="1",
                  who="c", action="agree", decision="OK", verdict="OK", at="2026-01-01T00:01:00Z")
    agreed = dict(pending, inspectionReviewRevision="2", reviewResults={key: result})
    with ledger.connection(tmp_path) as db:
        cfg = opened(db)
        item = inspect(db, cfg, "run-1", passed=True)
        item.update(source="run", rowId=1, time="2026-01-01T00:00:00Z", name="1.png")
        for revision, (who, truth) in enumerate((("a", "NG"), ("b", "OK")), 1):
            item.update(humanVerdict=truth, verdict="불합격" if truth == "NG" else "합격")
            item["overrideHistory"].append(dict(pid=1, event="decision", actor=who, revision=revision, previous=None,
                                                decision=truth, at="2026-01-01T00:00:00Z"))
            ledger.save(db, item, field_state=pending)
        assert field.read(db, cfg["key"])["missed"] == 1
        from backend.api.v2 import field_reviews
        field_reviews.sync(db, agreed, previous=None if restart else field_reviews._version(pending),
                           opinion=None if restart else result)
        assert field.read(db, cfg["key"])["missed"] == 0
        whole, = (ledger.json.loads(raw) for raw, in db.execute("select body from mes.decisions where id='run-1'"))
        assert [check["who"] for check in whole["secondOpinions"]] == ["c"]
        assert [field.missed_defect(row) for row in (whole, *(r for r in field.assignments(db, cfg["key"])
                                                              if r["decisionId"] == "run-1"))] == [False, False]
        assert db.execute("select human,miss from mes.trend_facts where id='run-1'").fetchone() == ("OK", 0)
        ledger.save(db, {k: v for k, v in item.items() if k != "secondOpinions"}, field_state=agreed)   # written again
        assert field.read(db, cfg["key"])["missed"] == 0


FORMS = dict(
    human=[dict(humanVerdict="NG"), dict(humanVerdict="OK"), dict(humanVerdict=None)],
    history=[inspected([person("a", "NG")]), inspected([person("a", "NG"), person("b", "OK")]),
             inspected([person("a", "NG"), person("b", "OK")], secondOpinions=[agreement("c")]),
             dict(decisionId="run-1")],
    assignment=[sample(wouldPass=True), sample(wouldPass=False), sample(wouldPass=False, withdrawn=True),
                sample(wouldPass=True, withdrawn=True), sample(wouldPass=None)],
    model=[dict(modelWouldPass=True), dict(modelWouldPass=False), dict(modelWouldPass=None), dict(modelWouldPass=1),
           dict(wouldPass=True), dict(wouldPass=False), dict(modelVerdict="OK"), dict(modelVerdict="NG"),
           dict(modelVerdict="REVIEW"), dict(modelVerdict="REVIEW", reasons=["pass_candidate_held"]),
           dict(modelVerdict="REVIEW", reasons=["operator_decision"], initialReasons=["pass_candidate_held"]), dict()],
    source=[dict(source="api"), dict(source="run")])


def test_the_excerpt_and_the_whole_record_give_one_answer(tmp_path):
    """The evidence reads an excerpt by SQL, every screen the whole record. An assignment that does not say what the model
    said is none (``field_evidence.complete``): the evidence gets no excerpt of such a record."""
    import itertools
    import json

    forms, seen = list(itertools.product(*FORMS.values())), set()
    with ledger.connection(tmp_path) as db:
        for n, (human, history, assignment, model, source) in enumerate(forms):
            body = {**human, **history, **model, **source, "modelId": "m", "fieldAssignment": assignment}
            db.execute("insert into mes.decisions values(?,?,?)", (f"{n:05}", "2026-01-01", json.dumps(body)))
        excerpts = list(field.assignments(db, '["m"]'))
        whole = [json.loads(raw) for raw, in db.execute("select body from mes.decisions order by id")]
    assert len(whole) == len(forms) == 3 * 4 * 5 * 12 * 2
    whole = [row for row in whole if row["fieldAssignment"]["wouldPass"] is not None]
    assert len(whole) == len(excerpts) == 3 * 4 * 4 * 12 * 2
    for one, other in zip(whole, excerpts):
        for question in (field.model_passed, field.defect_stands, field.missed_defect, field._charged):
            assert question(one) is question(other), (question.__name__, one, other)
        seen.add(field.missed_defect(one))
    assert seen == {True, False, None}


@pytest.mark.usefixtures("opened_release")
def test_a_defect_nobody_can_place_is_neither_a_miss_nor_a_catch(tmp_path):
    with ledger.connection(tmp_path) as db:
        cfg = opened(db)
        before = field.read(db, cfg["key"])
        item = inspect(db, dict(cfg, percent=100), "unknown", group="other part", score=.9)
        item["fieldAssignment"].update(wouldPass=False, withdrawn=True)
        item.update(modelVerdict="REVIEW")
        confirm(db, item, "NG")
        after = field.read(db, cfg["key"])
        assert field.missed_defect(item) is None
        assert (after["caught"], after["missed"], after["missUnknown"]) == (before["caught"], before["missed"], 1)
        gate = field.permission(cfg, after)
        assert gate["missUnknownRecords"] == 1 and gate["missedRecords"] == 0
        assert gate["caughtParts"] == gate["independentDefects"] == before["caught"]


def test_a_withdrawn_prediction_takes_no_miss_back():
    from backend.api.v2 import operation_trends as trends
    row = dict(decisionId="x", source="run", modelId="m", time="2026-12-22T00:00:00+00:00", name="x.png", verdict="불합격",
               reasons=[], initialVerdict="재검", humanVerdict="NG", modelVerdict="REVIEW",
               overrideHistory=inspected([person("a", "NG")])["overrideHistory"],
               fieldAssignment=sample(wouldPass=True, withdrawn=True))
    fact = trends.fact(row)
    assert field.model_passed(row) is None and field.missed_defect(row) is True
    assert (fact["would_pass"], fact["held"], fact["miss"]) == (None, 0, 1)


def test_the_count_of_a_gate_names_its_unit():
    """Two photos of one missed part are two records; a caught part is one however many photos it had."""
    gate = field.permission(dict(version=2, target=.05, baseReason=None), dict(field.empty(), caught=3, missed=2, _otherMisses=4))
    assert (gate["caughtParts"], gate["missedRecords"], gate["missedRecordsOfOtherRules"]) == (3, 2, 4)
    assert (gate["independentDefects"], gate["independentMisses"]) == (9, 6)      # the two numbers of the bound


@pytest.mark.parametrize("filled", [7, 8])
def test_facts_of_an_earlier_version_get_their_miss_and_keep_the_last_decision(tmp_path, filled):
    from backend.api.v2 import operation_trends as trends
    names = [c for c in trends.COLUMNS if c != "miss"]
    with ledger.connection(tmp_path) as db:
        for n, history in enumerate(([("a", "NG")], [("a", "NG"), ("b", "OK")], [("b", "OK")], [])):
            item = dict(decisionId=f"d{n}", source="api", modelId="m", time="2026-12-22T00:00:00+00:00", name="x.png",
                        verdict="재검", initialVerdict="재검", reasons=["pass_candidate_held"], modelWouldPass=True, regions=[],
                        humanVerdict=history[-1][1] if history else None,
                        overrideHistory=on_a_line(*(person(*entry) for entry in history)))
            ledger.save(db, item)
        totals = db.execute("select held,held_ok,held_ng,held_open from mes.trend_totals").fetchall()
        facts = db.execute("select id,human,miss from mes.trend_facts order by id").fetchall()
        assert facts == [("d0", "NG", 1), ("d1", "OK", 1), ("d2", "OK", 0), ("d3", None, 0)] and totals == [(4, 1, 2, 1)]
        # The table as the version before left it: no column, and in revision 8 the miss in place of the decision.
        db.execute(f"create table mes.kept as select {','.join(names)} from mes.trend_facts")
        db.execute("drop table mes.trend_facts")
        db.execute("alter table mes.kept rename to trend_facts")
        db.execute("create unique index mes.kept_id on trend_facts(id)")
        if filled == 8:
            db.execute("update mes.trend_facts set human='NG' where id='d1'")
        else:
            db.execute("update mes.trend_totals set held_ok=2, held_ng=1")
        db.execute("delete from mes.trend_ready")
        db.execute("insert into mes.trend_ready values(?,99,1)", (filled,))
    with ledger.connection(tmp_path) as db:
        db.commit()
        assert trends.prepare(db) is None
        assert db.execute("select id,human,miss from mes.trend_facts order by id").fetchall() == facts
        assert db.execute("select held,held_ok,held_ng,held_open from mes.trend_totals").fetchall() == totals
