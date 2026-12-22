"""A line photo that nothing ties to its part (``capture`` on the record) is never favourable field evidence."""
import json
import time
from types import SimpleNamespace

import pytest

from backend.api.v2 import calibration, carried, field_learning, store, verdicts
from backend.api.v2 import decision_records as ledger
from backend.api.v2 import field_evidence as evidence
from backend.api.v2.errors import ApiV2Error
from backend.tests.test_field_evidence import config


def seen(db, cfg, ident, truth, *, passed, capture):
    """One line record of its own part, with the verdict a person gave it."""
    assignment = evidence.assign(db, cfg, ident, f"part-{ident}", "line", None, False, passed)
    item = dict(decisionId=ident, time=ident, modelId="m", reasons=[], photoHash=ident, source="api",
                overrideHistory=[], fieldAssignment=assignment, **({"capture": capture} if capture else {}))
    ledger.save(db, item)
    item["overrideHistory"].append(dict(at=ident, decision=truth))
    item["humanVerdict"] = truth
    ledger.save(db, item)
    return item


@pytest.mark.parametrize("capture", [None, "unproven"])
def test_an_unproven_photo_adds_no_good_part_and_no_caught_defect(tmp_path, capture):
    cfg = config()
    with ledger.connection(tmp_path) as db:
        for i in range(3):
            seen(db, cfg, f"a{i}", "OK", passed=True, capture=capture)
            seen(db, cfg, f"b{i}", "NG", passed=False, capture=capture)
        totals = evidence.read(db, cfg["key"])
        assert totals == evidence.summarize(evidence.assignments(db, cfg["key"]))
    favourable = {key: totals[key] for key in ("caught", "confirmedGood", "auditGood", "auditCaught",
                                               "auditEligibleCaught", "unsampledGood")}
    if capture:
        assert not any(favourable.values()), favourable
    else:   # the same records of a proven photo do count, so the test sees the difference
        assert favourable["caught"] == 3 and favourable["confirmedGood"] == 3
    assert totals["missed"] == 0 and not totals["observedPassMiss"]


def test_a_defect_on_an_unproven_photo_is_still_the_models_miss(tmp_path):
    cfg = config()
    with ledger.connection(tmp_path) as db:
        missed = seen(db, cfg, "a", "NG", passed=True, capture="unproven")
        totals = evidence.read(db, cfg["key"])
        assert totals["missed"] == 1 and totals["observedPassMiss"] and not totals["caught"]
        reason = evidence.stop_reason([totals], cfg["target"], time.time())
        assert reason in evidence.MISS_STOPS
        notice = evidence.stop_notice(db, "m", cfg["target"], reason)
        assert notice["decisionId"] == missed["decisionId"] and notice["type"] == "field_pass_miss"
        kinds = [row[0] for row in db.execute("select json_extract(body,'$.type') from mes.field_notices")]
        assert "field_pass_miss" in kinds


def test_a_proven_view_of_the_same_part_does_not_make_the_unproven_one_count(tmp_path):
    """Two photos under one part number: the number of the unproven one is not known to be right."""
    cfg = config()
    with ledger.connection(tmp_path) as db:
        for ident, capture in (("a", None), ("b", "unproven")):
            assignment = evidence.assign(db, cfg, ident, "part-1", "line", None, False, False)
            item = dict(decisionId=ident, time=ident, modelId="m", reasons=[], photoHash=ident, humanVerdict="NG",
                        overrideHistory=[dict(at=ident, decision="NG")], fieldAssignment=assignment, source="api",
                        **({"capture": capture} if capture else {}))
            ledger.save(db, item)
        assert not evidence.read(db, cfg["key"])["caught"]


@pytest.mark.parametrize("truth,passed,counts", [("NG", False, {}), ("OK", False, {}), ("NG", True, {"missed": 1})])
def test_a_record_first_answered_with_a_reject_charges_a_miss_and_nothing_else(tmp_path, truth, passed, counts):
    """``verdicts.rejected_first``: the answer is a found defect or an over-detection opinion. The model's own miss stays one."""
    cfg = config()
    with ledger.connection(tmp_path) as db:
        assignment = evidence.assign(db, cfg, "a", "part-a", "line", None, False, passed)
        ledger.save(db, dict(decisionId="a", time="a", modelId="m", reasons=[], photoHash="a", source="api", verdict="불합격",
                             initialVerdict="불합격", humanVerdict=truth, overrideHistory=[dict(at="a", decision=truth)],
                             fieldAssignment=assignment))
        totals = evidence.read(db, cfg["key"])
    named = ("caught", "missed", "confirmedGood", "auditGood", "auditCaught", "auditEligibleCaught", "unsampledGood")
    assert {name: totals[name] for name in named if totals[name]} == counts
    assert not totals["observedPassMiss"]      # nothing left the line as a pass


# ------------------------------------------------------------------ learning, cut-offs, carrying


def confirmed(db, ident, truth, prediction, *, capture, photo=None, at=None):
    """A line photo of the model ``m`` with the verdict one person gave it."""
    at = at or "2026-01-01T00:01:00+00:00"
    item = dict(decisionId=ident, time=at, modelId="m", reasons=[], photoHash=photo or ident, source="api", name="photo",
                prediction=prediction, score=.9, modelVerdict="OK" if prediction == "good" else "NG", humanVerdict=truth,
                overrideHistory=[dict(at=at, decision=truth, revision=1)], **({"capture": capture} if capture else {}))
    ledger.save(db, item)
    return item


@pytest.mark.parametrize("capture", [None, "unproven"])
def test_cut_offs_take_only_the_missed_defect_from_an_unproven_photo(tmp_path, capture):
    """A good part or a caught defect could open the automatic answers further; a missed defect only closes them."""
    with ledger.connection(tmp_path) as db:
        for ident, truth, prediction in (("a", "OK", "good"), ("b", "OK", "crack"), ("c", "NG", "crack"), ("d", "NG", "good")):
            confirmed(db, ident, truth, prediction, capture=capture)
        rows, _ = calibration.confirmed_rows(db, "m", {"good"}, {})
    seen_as = {(row["truth"], row["normal"]) for row in rows}
    assert seen_as == ({("NG", True)} if capture else {("OK", True), ("OK", False), ("NG", False), ("NG", True)})
    assert all("unproven" not in row for row in rows)


def test_a_later_good_on_an_unproven_photo_does_not_replace_a_defect(tmp_path):
    with ledger.connection(tmp_path) as db:
        confirmed(db, "a", "NG", "good", capture=None, photo="same", at="2026-01-01T00:01:00+00:00")
        confirmed(db, "b", "OK", "good", capture="unproven", photo="same", at="2026-01-01T00:02:00+00:00")
        rows, _ = calibration.confirmed_rows(db, "m", {"good"}, {})
    assert [row["truth"] for row in rows] == ["NG"]


@pytest.mark.parametrize("capture", [None, "unproven"])
def test_checked_rejects_of_unproven_photos_say_nothing_about_the_reject_rule(tmp_path, capture):
    cfg = dict(config(), percent=100)
    with ledger.connection(tmp_path) as db:
        for ident, truth in (("a", "OK"), ("b", "NG")):
            assignment = evidence.assign(db, cfg, ident, None, "line", None, False, False, photo_score=.9, rejected=True)
            item = dict(confirmed(db, ident, truth, "crack", capture=capture), fieldAssignment=assignment)
            ledger.save(db, item)
        assert calibration.sampled_rejects(db, "m", 0) == ((0, 0) if capture else (2, 1))


@pytest.mark.parametrize("verdict", ["불합격", "재검"])
def test_an_unproven_photo_is_no_learning_candidate(tmp_path, monkeypatch, verdict):
    """Named before anything else is looked at, so that a later version that keeps line originals refuses it as well."""
    monkeypatch.setattr(store, "v2_dir", lambda project: tmp_path)
    with ledger.connection(tmp_path) as db:
        for ident, capture in (("a", "unproven"), ("b", None)):
            ledger.save(db, dict(confirmed(db, ident, "NG", "crack", capture=capture), verdict=verdict))
    codes = []
    for ident in ("a", "b"):
        with pytest.raises(ApiV2Error) as refused:
            field_learning.record(SimpleNamespace(), ident)
        codes.append((refused.value.status, refused.value.code))
    assert codes == [(409, "capture_unproven"), (409, "original_unavailable")]


def test_a_decision_on_an_unproven_photo_is_never_repeated_for_another_part(tmp_path):
    with ledger.connection(tmp_path) as db:
        carried.schema(db)
        for truth in ("OK", "NG"):
            confirmed(db, f"line-{truth}", truth, "good", capture="unproven", photo="same")
            word = carried.standing(db, "same", "photo", trial=False, sorting=False, fingerprint=None)
            assert word == dict(kind=None, row=None, decision=None)
        kept = [json.loads(body)["capture"] for body, in db.execute("select body from mes.decisions")]
    assert kept == ["unproven", "unproven"]


def test_the_line_pc_and_the_server_use_the_same_code_word():
    """The line PC runs without the server's code and keeps its own copy of the word; the two must not part."""
    import ast
    from pathlib import Path
    root = Path(__file__).resolve().parents[2] / "integrations"

    def constant(path, name):
        for node in ast.parse((root / path).read_text(encoding="utf-8")).body:
            if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Tuple):
                names = [target.id for target in node.targets[0].elts]
                if name in names:
                    return ast.literal_eval(node.value)[names.index(name)]
            elif isinstance(node, ast.Assign) and node.targets[0].id == name:
                return ast.literal_eval(node.value)
        raise AssertionError(f"{name} is not in {path}")

    word = verdicts.CAPTURE_UNPROVEN
    assert constant("gateway/gateway.py", "CAPTURE") == word
    assert word in constant("python/modu_line/__init__.py", "PASS_WITHHELD")
    assert word in constant("python/modu_line/__init__.py", "NOT_DELIVERED")
    assert verdicts.capture_unproven({"source": "api", "capture": constant("gateway/gateway.py", "UNPROVEN")})
