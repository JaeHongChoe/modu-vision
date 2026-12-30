"""Every sentence of the product that the comparison of the customer journey quotes (scripts/acceptance/customer_api.py), asked of
the product itself: of the release as it ships, which opens no automatic pass, and of one that opens it. A sentence that the
product puts together is not looked up in its source text (docs/rebuild/customer-life-2026-12-30.md, section 11)."""
import ast
import csv
import io
import json
from pathlib import Path
import re
import zipfile

import pytest

from backend import release_gate
from backend.api.v2 import (decision_reasons, designation, exception_policy, field_evidence, inspection_folders, inspection_region,
                            model_binding, model_use, operations_status, pass_line, pass_stops, report_cover, sample_project,
                            task_availability, training_options, verdicts, watch_progress)
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.test_acceptance_guards_2026_12_30 import HELD_ROW, whole
from backend.tests.test_crosscheck_comparison_2026_12_30 import P, R, compare  # noqa: F401
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_model_use import counts
from backend.tests.test_release_lock_exits import _several, earlier  # noqa: F401
from backend.tests.test_split_record_2026_12_22 import project_state
from backend.tests.test_team_server import team  # noqa: F401
from backend.tests.test_upgrade_report_words_2026_12_30 import _upgrade_notice
from scripts.acceptance import customer_api as life

ROOT = Path(__file__).parents[2]
SAVED = json.loads((Path(__file__).parent / "fixtures/held_passes_answers.json").read_text(encoding="utf-8"))


@pytest.fixture
def release(monkeypatch):
    def is_open(value):
        monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", value)
        monkeypatch.setattr(release_gate, "LINE", value)
    return is_open


def capabilities():
    return sample_project.v2_capabilities().model_dump()


def no_evaluation(_):
    criterion = designation.model_criterion({}, dict(activeModelId=None), None, None)
    assert criterion["certification"]["reason"] == "no_evaluation"
    return criterion["certification"]["notice"]


def anomaly(monkeypatch):
    monkeypatch.setattr(task_availability, "anomaly_installed", lambda: False)
    return capabilities()["unavailableTasks"]["anomaly"]


def exception(task):
    return lambda _: exception_policy.describe(dict(task=task), {}, "m", {})["exceptionNotice"]


# {name: (what the comparison expects of the new release, how the product is asked, what the opened release says instead)}.
# ``SAME``: the sentence does not depend on the release.
SAME = object()
QUOTED = {
    "a pass whose model files nobody can confirm": (
        life.STOP["message"], lambda _: pass_stops.shown(model_binding.UNCONFIRMED)["message"], life.OPENED[1]),
    "an evaluation before the update": (life.UNPROVEN[0], _upgrade_notice, life.OPENED[0]),
    "no evaluation": (life.UNPROVEN[1], no_evaluation, SAME),
    "the line": (life.LINE_CLOSED, lambda _: capabilities()["line"]["message"], None),
    "automatic pass": (life.PASS_CLOSED, lambda _: capabilities()["automaticPass"]["message"], None),
    "no exception": (life.NO_EXCEPTION[0], exception("detection"), SAME),
    "no exception for a classification": (life.NO_EXCEPTION[1], exception("classification"), SAME),
    "a reject that was taken back": (life.UNDONE["message"], lambda _: decision_reasons.reason_message(verdicts.LEGACY_HELD), SAME),
    "the basis is not recorded": (
        life.WAITING["pass_basis_unknown"], lambda _: pass_stops.shown(pass_stops.BASIS_UNKNOWN)["message"], SAME),
    "the receiver after a restore": (life.RECEIVER_REENTRY, lambda _: operations_status.RECEIVER_REENTRY, SAME),
    "a copy folder before the update": (
        life.UNCONFIRMED, lambda _: inspection_folders.MARK_ISSUES[inspection_folders.UNCONFIRMED], SAME),
    "no engine for anomalies": (life.ANOMALY_MISSING, anomaly, SAME),
}


@pytest.mark.parametrize("name", QUOTED)
def test_the_comparison_quotes_the_release_as_it_ships(name, release, monkeypatch):
    quoted, ask, _ = QUOTED[name]
    release(False)
    assert ask(monkeypatch) == quoted


@pytest.mark.parametrize("name", QUOTED)
def test_what_the_opened_release_says_is_known_and_is_not_what_is_expected(name, release, monkeypatch):
    quoted, ask, opened = QUOTED[name]
    release(True)
    said = ask(monkeypatch)
    assert said == (quoted if opened is SAME else opened)
    if isinstance(opened, str):
        assert said != quoted and said in life.OPENED and not life.text(said) and life.text(quoted)


def test_the_codes_beside_the_sentences_are_those_of_the_product():
    assert (life.STOP["code"], life.UNDONE["code"], [*life.WAITING]) == (
        model_binding.UNCONFIRMED, verdicts.LEGACY_HELD, [pass_stops.BASIS_UNKNOWN])
    assert life.NOT_SHOWN == release_gate.AUTOMATIC_PASS_CODE and watch_progress.DEFAULT_LIMIT == 300


def test_a_changed_sentence_of_the_product_is_noticed(release, monkeypatch):
    """The parts of a sentence are asked for where they are put together: a change of any of them shows."""
    release(False)
    monkeypatch.setattr(release_gate, "AUTOMATIC_PASS_MESSAGE", "다른 문장입니다.")
    monkeypatch.setattr(designation.release_answers, "said", lambda opened, instead: opened)
    for name in ("a pass whose model files nobody can confirm", "an evaluation before the update", "automatic pass"):
        quoted, ask, _ = QUOTED[name]
        assert ask(monkeypatch) != quoted, name


# Of the published version: what it said of a pass of its model, in its own saved answers. Of the journey: what it types itself.
OWN = {"설치 확인을 위해 합성 사진으로 학습한 모델입니다."}
PUBLISHED = "모델이 합격으로 판정했습니다."


def sentences(path):
    return {node.value.strip() for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and re.search(r"[가-힣].*\.$", node.value.strip())}


def test_no_sentence_is_quoted_that_nobody_asks_the_product_for():
    asked = {quoted for quoted, *_ in QUOTED.values()} | {*life.OPENED}
    written = sentences(Path(life.__file__)) - OWN - {PUBLISHED}
    assert len(written) > 10
    assert {one for one in written if not any(one in whole_ for whole_ in asked)} == set()


def test_the_published_version_keeps_its_own_sentence():
    before, after = (json.dumps(SAVED[side], ensure_ascii=False) for side in ("before", "compare"))
    assert PUBLISHED in before and life.STOP["message"] not in before and life.STOP["message"] in after
    assert not life.said_when_opened(before) and not life.said_when_opened(after)


# ---------- the other sentences that change with the release: the comparison quotes none of them, and refuses the opened form

def before_a_training(monkeypatch):
    """The model that has a pass line is installed, so the advice names the way to it."""
    monkeypatch.setattr(training_options, "frozen_available", lambda: True)
    state = project_state("classification", 3, 3, labels=["good", "defect"], normal_label="good", explicit_roles=True)
    return pass_line.before_training(state, "efficientnet_b0")


# {the part of a sentence that only an opened release says: how the product is asked for the whole of it}
ASKED = {
    0: _upgrade_notice,
    1: lambda _: pass_stops.shown(model_binding.UNCONFIRMED)["message"],
    2: lambda _: pass_line.after_training(dict(recipe="efficientnet_b0"))["advice"],
    3: before_a_training,
    4: lambda _: model_use.answer(counts(6, 6))["action"],
    5: lambda _: report_cover.held_reason(field_evidence.REENTRY_REASON, None),
    6: lambda _: report_cover.outlived_region({}, {inspection_region.KEY: dict(revision=3, exclude=[dict(kind="rect", points=[[.7, .1], [.9, .9]], handling="review")])}),
}


@pytest.mark.parametrize("number", range(len(life.OPENED)))
def test_each_part_is_said_by_the_opened_release_and_not_by_the_closed_one(number, release, monkeypatch):
    """The product is asked, in both states, for the sentence of each entry. That another entry stands in the same source line
    proves nothing of this one."""
    release(True)
    opened = ASKED[number](monkeypatch)
    release(False)
    closed = ASKED[number](monkeypatch)
    assert opened and closed and life.OPENED[number] in opened and not life.said_when_opened(closed), (opened, closed)
    assert life.OPENED[number] in life.said_when_opened(life.spoken(json.dumps(dict(message=opened)).encode()))   # with escapes


def test_every_sentence_that_changes_with_the_release_is_known_to_the_comparison():
    """Those of a report too: the journey reads reports as pages, tables and workbooks."""
    unknown, seen = [], 0
    for path in sorted((ROOT / "backend/api/v2").glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (isinstance(node, ast.Call) and getattr(node.func, "attr", getattr(node.func, "id", None)) == "said"
                    and (getattr(getattr(node.func, "value", None), "id", None) == "release_answers" or path.name == "release_answers.py")):
                seen += 1
                opened = ast.literal_eval(node.args[0])
                if not any(one in opened or opened.strip() in one for one in life.OPENED):
                    unknown.append((path.name, node.lineno, opened))
    assert seen >= 8 and not unknown


def carried(form, words):
    """The sentence as an answer carries it."""
    if form == "a page":
        return f"<html><body><p>{words[:9]}<b>{words[9:]}</b></p></body></html>".encode()
    if form == "a page with numbered letters":
        return ("<p>" + "".join(f"&#{ord(one)};" for one in words) + "</p>").encode()
    if form == "a workbook":
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as bundle:
            bundle.writestr("xl/sharedStrings.xml", f"<sst><si><t>{words}</t></si></sst>")
        return out.getvalue()
    if form == "a refusal":
        return json.dumps(dict(code="x", message=words)).encode()
    return json.dumps(dict(body=json.dumps(dict(message=words)))).encode()   # a text that carries an answer


@pytest.mark.parametrize("form", ["a page", "a page with numbered letters", "a workbook", "a refusal", "an answer in an answer"])
def test_a_sentence_is_read_whatever_carries_it(form):
    for sentence in life.OPENED:
        assert sentence in life.said_when_opened(life.spoken(carried(form, f"앞. {sentence} 뒤."))), sentence
    assert not life.said_when_opened(life.spoken(carried(form, life.STOP["message"])))
    assert life.spoken(b"\x89PNG" + life.OPENED[0].encode()) == ""   # a picture says nothing


@pytest.mark.parametrize("ask", [
    lambda: pass_line.after_training(dict(recipe="efficientnet_b0"))["advice"],
    lambda: model_use.answer(counts(6, 6))["action"]], ids=["the advice after a training", "the next step of a model"])
def test_a_sentence_that_is_not_quoted_is_accepted_in_its_closed_form_alone(release, ask):
    release(True)
    assert life.said_when_opened(ask()) and not life.text(ask())
    release(False)
    assert not life.said_when_opened(ask()) and life.text(ask())


# ---------- in the answers

def test_every_place_of_the_product_says_what_the_comparison_expects(reviewers, monkeypatch, earlier):  # noqa: F811
    """The photo, the two lists of decisions and the three files, of a pass that an earlier version gave without a person."""
    case, _ = _several(reviewers, monkeypatch, earlier, 2)
    exits.without_model_files(case)

    def read(path):
        return case.api.get(path).raise_for_status()

    def table(path):
        return [*csv.DictReader(io.StringIO(read(path).content.decode("utf-8-sig"), newline=""))]

    def places():
        photo, = read(case.run + "/photos").json()["items"]
        told = [(photo, life.photo_says(dict(verdict="OK", decision=None, decisionRevision=0), ()))]
        row = dict(verdict="합격", reasons=["OK"])
        for path in ("/decisions", "/decision-search?q=.png"):
            told += [(one, life.decision_says(row, ())) for one in read(case.base + path).json()["items"] if one["decisionId"] == case.id]
        row = {"판정": "합격", "사유": PUBLISHED}
        for path in ("/decisions?format=csv", "/decision-search?q=.png&format=csv"):
            told += [(one, life.decision_says(row, ())) for one in table(case.base + path) if one["판정 번호"] == case.id]
        lines = [json.loads(line) for line in read(case.base + "/decision-search?q=.png&format=jsonl").text.splitlines()]
        told += [(one, life.decision_says(dict(verdict="합격", reasons=["OK"]), ())) for one in lines if one["decisionId"] == case.id]
        told += [(one, life.decision_says({"현재 판정": "합격", "수정 판정": "", "번호": "1"}, ())) for one in table(case.run + "/results.csv")]
        return told

    told = places()
    assert len(told) == 7
    for number, (row, says) in enumerate(told):
        assert says and {key: life.at(row, key) for key in says} == says, number
    with monkeypatch.context() as opened:
        opened.setattr(release_gate, "AUTOMATIC_PASS", True)
        told = places()
        assert len(told) == 7
        for number, (row, says) in enumerate(told):
            assert {key: life.at(row, key) for key in says} != says and life.said_when_opened(json.dumps(row, ensure_ascii=False)), number


def test_the_columns_that_the_comparison_names_are_those_of_the_files(reviewers, monkeypatch, earlier):  # noqa: F811
    case, _ = _several(reviewers, monkeypatch, earlier, 1)

    def columns(path):
        return next(csv.reader(io.StringIO(case.api.get(path).raise_for_status().content.decode("utf-8-sig"), newline="")))
    decisions, results = columns(case.base + "/decisions?format=csv"), columns(case.run + "/results.csv")
    assert {name[1:] for name in life.DECISION_FILE} <= {re.sub(r"\([^)]*\)$", "(UTC)", name) for name in decisions}
    ruled = life.ADDED[life.RUN + "/results.csv"]
    assert {name.removeprefix(".items[].") for name in ruled} <= {re.sub(r"\([^)]*\)$", "(UTC)", name) for name in results}
    for row, header in (({"판정": "합격", "사유": PUBLISHED}, decisions), ({"현재 판정": "합격", "수정 판정": "", "번호": "1"}, results)):
        assert {key for key, in life.decision_says(row, ())} <= {*header}


@pytest.mark.parametrize("step", ["compare", "restore-1", "restore-2", "reinstall"])
@pytest.mark.parametrize("sentence", life.OPENED)
def test_a_sentence_of_the_opened_release_is_a_difference_wherever_it_stands(compare, sentence, step):  # noqa: F811
    """Also where the published version had said the same."""
    def errors(words):
        body = {P + "/access": dict(users=[], note=words)}
        compare(body, body)   # a restore is held against what the update said
        return compare(body, body, step=step)
    assert errors("앞의 말. 뒤의 말.") == []
    for form in (f"앞의 말. {sentence} 뒤의 말.", json.dumps(f"앞의 말. {sentence} 뒤의 말.", ensure_ascii=False)):
        found, = errors(form)
        assert found.endswith(f"speaks as a release that opens automatic pass, sentence {life.OPENED.index(sentence)}")


@pytest.mark.parametrize("step", ["compare", "continue", "restore-1"])
def test_a_photo_that_is_read_again_gives_no_reason_of_the_opened_release(monkeypatch, step):
    monkeypatch.setattr(life, "step", step, raising=False)
    old, url = whole(verdict="OK"), "/api/v2" + R + "/photos"
    assert life.another_photo(old, HELD_ROW, url) == set()
    for stop in (dict(life.STOP, message=life.OPENED[1]), dict(life.STOP, message="다른 문장입니다."), dict(code="another_model", message=life.OPENED[1])):
        assert life.another_photo(old, dict(HELD_ROW, handoutStop=stop, reasonCode=stop["code"], reasonMessage=stop["message"]), url) >= {
            "handoutStop", "reasonMessage"}, stop


@pytest.mark.parametrize("message, right", [(life.STOP["message"], True), (life.OPENED[1], False), ("", False)])
def test_the_work_list_gives_the_reason_of_the_closed_release(message, right):
    entry = dict(id="inspection/r-1", kind="inspection", photoId="1", photoName="a", run="r", runDisplayName="r",
                 reason=life.STOP["code"], reasonText=message, earlierPass=True)
    assert life.waits_rightly(entry) is right


@pytest.mark.parametrize("notice, right", [*((one, True) for one in life.UNPROVEN), (life.OPENED[0], False)])
def test_a_criterion_gives_the_notice_of_the_closed_release(notice, right):
    value = dict(met=False, cohort=None, reason="no_evaluation", notice=notice, basis=None)
    assert life.CRITERION[".certification"](value, {}, (), "") is right
    old = dict(passCriterion=dict(rule="stored_evaluation", facts=dict(missed=0)))
    assert life.held_without_proof(old, dict(passCriterion=dict(rule="held", facts=None, certification=value))) is right
