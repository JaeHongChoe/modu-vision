"""A line photo that nothing ties to its part (``capture`` on the record) is never favourable field evidence."""
import json
import time

import pytest

from backend.api.v2 import calibration, carried, field_learning, line_answers, store, verdicts
from backend.api.v2 import decision_records as ledger
from backend.api.v2 import field_evidence as evidence
from backend.api.v2.errors import ApiV2Error
from backend.tests.test_api_v2 import png
from backend.tests.test_crosscheck_lineorig_2026_12_22 import candidate, freeze
from backend.tests.test_field_evidence import config, say
from backend.tests.test_line_originals import fresh, line  # noqa: F401  (fixtures)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

AT = "2026-01-01T00:00:00+00:00"


def seen(db, cfg, ident, truth, *, passed, capture):
    """One line record of its own part, with the verdict a person gave it."""
    assignment = evidence.assign(db, cfg, ident, f"part-{ident}", "line", None, False, passed)
    item = dict(decisionId=ident, time=ident, modelId="m", reasons=[], photoHash=ident, source="api", verdict="재검", initialVerdict="재검",
                overrideHistory=[], fieldAssignment=assignment, **({"capture": capture} if capture else {}))
    ledger.save(db, item)
    ledger.save(db, say(item, truth, AT))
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
            item = dict(decisionId=ident, time=ident, modelId="m", reasons=[], photoHash=ident, verdict="재검", initialVerdict="재검",
                        fieldAssignment=assignment, source="api", **({"capture": capture} if capture else {}))
            ledger.save(db, say(item, "NG", AT))
        assert not evidence.read(db, cfg["key"])["caught"]


@pytest.mark.parametrize("truth,passed,counts", [("NG", False, {}), ("OK", False, {}), ("NG", True, {"missed": 1})])
def test_a_record_first_answered_with_a_reject_charges_a_miss_and_nothing_else(tmp_path, truth, passed, counts):
    """``verdicts.rejected_first``: the answer is a found defect or an over-detection opinion. The model's own miss stays one."""
    cfg = config()
    with ledger.connection(tmp_path) as db:
        assignment = evidence.assign(db, cfg, "a", "part-a", "line", None, False, passed)
        ledger.save(db, say(dict(decisionId="a", time="a", modelId="m", reasons=[], photoHash="a", source="api", verdict="불합격",
                                 initialVerdict="불합격", fieldAssignment=assignment), truth, AT))
        totals = evidence.read(db, cfg["key"])
    named = ("caught", "missed", "confirmedGood", "auditGood", "auditCaught", "auditEligibleCaught", "unsampledGood")
    assert {name: totals[name] for name in named if totals[name]} == counts
    assert not totals["observedPassMiss"]      # nothing left the line as a pass


# ------------------------------------------------------------------ learning, cut-offs, carrying


def confirmed(db, ident, truth, prediction, *, capture, photo=None, at=None):
    """A line photo of the model ``m`` with the verdict one person gave it."""
    at = at or "2026-01-01T00:01:00+00:00"
    item = dict(decisionId=ident, time=at, modelId="m", reasons=[], photoHash=photo or ident, source="api", name="photo",
                prediction=prediction, score=.9, modelVerdict="OK" if prediction == "good" else "NG", verdict="재검", initialVerdict="재검",
                **({"capture": capture} if capture else {}))
    ledger.save(db, say(item, truth, at))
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


def body_of(line, item):
    with ledger.connection(store.v2_dir(line.project)) as db:
        return json.loads(db.execute("select body from mes.decisions where id=?", (item["decisionId"],)).fetchone()[0])


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("verdict", ["불합격", "재검"])
def test_an_unproven_photo_is_no_learning_candidate(line, verdict):
    """Named before anything else is looked at: the original of a line photo is kept, and the sound record beside it is
    answered by its decision alone."""
    unproven, sound = line.confirmed(png(71), partId="one"), line.confirmed(png(72), partId="two")
    with ledger.connection(store.v2_dir(line.project)) as db:
        for item, capture in ((unproven, {"capture": "unproven"}), (sound, {})):
            ledger.save(db, dict(body_of(line, item), verdict=verdict, **capture))

    def refused(item):
        with pytest.raises(ApiV2Error) as answer:
            field_learning.record(line.project, item["decisionId"])
        return answer.value.status, answer.value.code

    assert refused(unproven) == (409, "capture_unproven")
    if verdict == "재검":
        assert refused(sound) == (409, "line_not_confirmed")
    else:
        d, photo, original = field_learning.record(line.project, sound["decisionId"])
        assert d["decisionId"] == sound["decisionId"] and photo["decision"] == "NG"
        assert original.read_bytes() == png(72)


def taken_back(line, item):
    """What the server does when the line PC says that the photo is not proven to be the part's."""
    with ledger.connection(store.v2_dir(line.project)) as db:
        line_answers.withdraw(db, line.project, body_of(line, item), "capture_unproven", key="-")


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("path", ["candidates", "holdout"])
@pytest.mark.parametrize("truth", ["OK", "NG"])
def test_a_photo_found_unproven_while_it_is_sent_is_refused_under_the_lock(line, monkeypatch, path, truth):
    """The line PC says so after the record was read and before the project's lock was taken. A reject changes neither
    its verdict nor its history then: only the mark tells."""
    item, read = line.confirmed(png(73), truth, partId="one"), field_learning.record

    def then_marked(*args, **kwargs):
        found = read(*args, **kwargs)
        taken_back(line, item)
        return found

    monkeypatch.setattr(field_learning, "record", then_marked)
    answer = (candidate if path == "candidates" else freeze)(line, item)
    assert (answer.status_code, answer.json()["code"]) == (409, "capture_unproven"), answer.text
    after = body_of(line, item)
    assert after["capture"] == "unproven" and after["verdict"] == ("재검" if truth == "OK" else "불합격")
    state = store.read_state(line.project)
    assert not state["photos"] and not state.get("fieldCandidates") and not state.get("fieldHoldout")


@pytest.mark.usefixtures("opened_release")
def test_the_list_names_why_an_unproven_photo_cannot_be_sent(line):
    """Its original is kept and would open: without its own reason the page would offer it."""
    unproven, sound = line.confirmed(png(74), partId="one"), line.confirmed(png(75), partId="two")
    taken_back(line, unproven)
    rows = line.api.get(line.base + "/field/line-photos").raise_for_status().json()["items"]
    assert {r["decision"]["decisionId"]: r["holdoutReason"] for r in rows} == {
        unproven["decisionId"]: field_learning.UNPROVEN, sound["decisionId"]: None}
    seen = {row["decision"]["decisionId"]: (row["originalAvailable"], row["originalReason"]) for row in rows}
    assert seen == {unproven["decisionId"]: (False, field_learning.UNPROVEN), sound["decisionId"]: (True, None)}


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


@pytest.mark.usefixtures("opened_release")
def test_a_frozen_defect_without_capture_proof_holds_the_comparison(line):
    item = line.confirmed(png(76), "NG", partId="one")
    freeze(line, item).raise_for_status()
    state = store.read_state(line.project)
    frozen = state["fieldHoldout"]
    assert list(field_learning._present_truths(line.project, state, frozen).values()) == ["NG"]
    taken_back(line, item)
    assert list(field_learning._present_truths(line.project, state, frozen).values()) == [None]
    assert body_of(line, item)["verdict"] == "불합격"
