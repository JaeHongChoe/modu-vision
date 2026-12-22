"""A miss never disappears and never helps: counting the defects found in parts a rule passed or would have passed."""
import random

import pytest

from backend.api.v2 import carried, decision_records as ledger, field_evidence as field
from backend.tests.test_field_evidence import confirm, inspect, opened


def test_units_that_share_a_photo_count_once_and_one_more_never_lowers_the_count():
    count = field.distinct
    assert count([["a"], ["a"]]) == 1 and count([["a", "b"], ["b"]]) == 1
    assert count([["a"], ["b"], ["a", "b"]]) == 2                # the third does not make one part of the first two
    assert count([[], []]) == 2 and count([]) == 0
    rng = random.Random(20261222)
    for _ in range(400):
        units = [rng.sample("abcdefgh", rng.randint(0, 3)) for _ in range(rng.randint(0, 9))]
        assert count(units) <= count(units + [rng.sample("abcdefgh", rng.randint(0, 3))]) <= count(units) + 1


def person(actor, verdict, **more):
    return dict(actor=actor, decision=verdict, at="now", **more)


@pytest.mark.parametrize("history,verdict,counts", [
    ([person("a", "NG")], "NG", True),
    ([person("a", "NG"), person("a", "OK")], "OK", False),                               # their own correction
    ([person("a", "NG"), person("b", "OK")], "OK", True),                                # one against one
    ([person("a", "NG"), person("b", "OK"), person("c", "OK")], "OK", False),            # two settle it as pass
    ([person("a", "NG"), person("b", None, event="undo", act=dict(kind="disagree"))], None, True),
    ([person("a", "NG"), person("a", None, event="undo", act=dict(kind="undo"))], None, False),
    ([person("a", "OK"), person("b", None, event="disagreement", opinion="NG")], None, True),
    ([person("a", "OK"), person("b", None, event="decision", previous="OK")], None, True),   # an inspection's record
    ([person("a", "OK")], "OK", False),
    ([], None, False),
])
def test_a_defect_opinion_counts_until_two_people_settle_the_part(history, verdict, counts):
    row = dict(fieldAssignment=dict(wouldPass=True), overrideHistory=history, humanVerdict=verdict)
    assert field.missed(row) is counts
    assert not field.missed(dict(row, fieldAssignment=dict(wouldPass=False)))


def test_a_pass_once_given_stays_known_whatever_took_it_back():
    row = dict(source="api", initialVerdict="합격", fieldAssignment=dict(automaticPass=False))
    assert field.passed_automatically(row)
    assert not field.passed_automatically(dict(row, initialVerdict="재검"))
    item = dict(decisionId="x", source="api", verdict="합격", reasons=[], fieldAssignment=dict(automaticPass=True))
    carried.keep_line_base(item)
    assert item["initialVerdict"] == "합격"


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
