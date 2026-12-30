"""A return and the passes of the kept data that no second person confirmed (R179).

What a return leaves in the pass folder it leaves there on the word of the kept data alone, whatever the earlier version
did with the copy. The records are written as the versions of each time wrote them."""
from contextlib import closing
import json
import sqlite3
from types import SimpleNamespace

import pytest

from backend import upgrade_return as undo
from backend.api.v2 import live_copies as live, review_claims
from backend.tests.test_earlier_records_2026_12_24 import corpus
from backend.tests.output_copies import pytestmark, site  # noqa: F401
from backend.tests.test_return_copies_2026_12_24 import RUN, Return, name

AT = "2026-12-01T00:00:0{}.000000+00:00"
SHOWN = dict(visibleMs=700)   # from 2026-12-21 on
SPANS = {   # what an entry of a person's decision has besides
    "up to 2026-12-19": {}, "2026-12-21": SHOWN, "2026-12-22 settlement": SHOWN,
    "2026-12-23": dict(SHOWN, act=dict(kind="decide", verdict="OK"))}
SHOWS_AS_PASS = "up to 2026-12-19", "2026-12-21"
STILL_SHOWN = "이전 버전은 {}도 합격으로 보므로, 파일을 재검 폴더로 옮겨도 그 사진 1장을 합격으로 표시{}."
WAITS, TAKEN_OVER = "두 번째 사람이 확인하지 않은 합격", "이어받은 합격"


def entry(revision, event="decision", decision="OK", actor="first", **more):
    return dict(pid=1, revision=revision, event=event, previous=None, decision=decision, actor=actor, at=AT.format(revision)) | more


def record(*history, **more):
    return dict(decisionId=f"{RUN}-1", source="run", runId=RUN, rowId=1, name="image.jpg", verdict=live.PASS, humanVerdict="OK",
                decisionSourceRun=None, carriedDecision=None, overrideHistory=list(history), secondCheck=None) | more


def answer(action, revision=1, **more):
    key = f"second/inspection/{RUN}-1/{revision}"
    return {key: dict(id=key, item=key, kind="second", firstReviewer="first", decision="OK", source="inspection", run=RUN,
                      photoId="1", action=action, who="second", at=AT.format(9)) | more}


def settled(**more):
    return (entry(1, decision="NG"), entry(2, "disagreement", None, "second", previous="NG", **more),
            entry(3, "settlement", actor="manager", reason="checked"))


SAID_GOOD = dict(act=dict(kind="disagree", verdict="NG", opinion="OK", target=1))   # two people said good after the reject
REGION = dict(regionHistory=[dict(id=1, evidenceHash="e" * 64, decision="confirm", actor="first", at=AT.format(1), after=0)])
REPEATED = dict(decisionSourceRun="b" * 32, carriedDecision=dict(sourceRun="b" * 32, decision="OK", reviewer="first"))


def prepared(site, monkeypatch, body, answers=None, *, check=100, shows=True, before=(live.PASS, live.PASS), whole=None):  # noqa: F811
    """An installation with this one kept record. ``shows``: the previous version shows such a photo as a pass (None: unknown)."""
    made = Return(site, monkeypatch, {1: before})
    project = made.kept / "projects/sample/v2"
    with closing(sqlite3.connect(project / "line-decisions.sqlite")) as db, db:
        db.execute("update decisions set body=?", (json.dumps(body),))
    with closing(sqlite3.connect(project / "catalog.sqlite")) as db, db:
        db.execute("create table meta(id integer primary key, body text)")
        db.execute("insert into meta values(1,?)", (whole or json.dumps(dict(secondCheckPercent=check, reviewResults=answers or {})),))
    run = undo.subprocess.run

    def asked(command, **options):
        if command[:2] == ["git", "grep"]:
            return SimpleNamespace(returncode={True: 1, False: 0, None: 128}[shows])
        return run(command, **options)
    monkeypatch.setattr(undo.subprocess, "run", asked)
    return made


def back(*asked, **more):
    made = prepared(*asked, **more)
    return made, *made.back()


def left(made, texts, why):
    """It went to the re-check folder, and every text names it once, under this reason and with its count."""
    path = f"{made.out}/{live.PASS}/{name(1)}"
    assert made.places(1) == [live.REVIEW]
    for text in texts:
        lines = text.splitlines()
        title = next(number for number, line in enumerate(lines) if undo.NO_PASS[why] in line)
        assert f"{live.PASS} 폴더의 사본 1장을 " in lines[title] and lines[title + 1].startswith(f"- {path} → {live.REVIEW}")
        assert text.count(path) == 1 and not any(undo.NO_PASS[other] in text for other in undo.NO_PASS if other != why)


@pytest.mark.parametrize("before", [(live.PASS, live.PASS), (live.PASS, None)], ids=["put there by the earlier version", "made since"])
@pytest.mark.parametrize("span", SPANS)
def test_a_kept_pass_that_waits_for_its_second_person_keeps_no_copy(site, monkeypatch, span, before):  # noqa: F811
    shows = span in SHOWS_AS_PASS
    made, *texts = back(site, monkeypatch, record(entry(1, **SPANS[span])), shows=shows, before=before)
    left(made, texts, "alone")
    assert all((STILL_SHOWN.format(WAITS, "합니다") in text) == shows == ("이전 버전은" in text) for text in texts)


@pytest.mark.parametrize("history, answers", [
    ([entry(1), entry(2, "undo", None, previous="OK"), entry(3)], answer("agree")),
    ([entry(1), entry(2, decision="NG"), entry(3, "undo")], None),
    ([entry(1, stands=True), entry(2, decision=None, actor="second"), entry(3, "undo", actor="second")], answer("disagree")),
    ([entry(1, stands=True), entry(2, decision="NG"), entry(3, "undo"), entry(4)], answer("agree")),
], ids=["agreed before it was withdrawn", "given back by an undo", "the disagreement was withdrawn", "decided once more"])
def test_an_answer_to_another_decision_is_none(site, monkeypatch, history, answers):  # noqa: F811
    # Use the complete earlier agreement to isolate the missing answer to the *new* decision.
    if answers and next(iter(answers.values()))["action"] == "agree":
        _, answers = earlier("2026-12-17-released", 14)
    made, *texts = back(site, monkeypatch, record(*history), answers)
    left(made, texts, "alone")


@pytest.mark.parametrize("history", [
    [entry(1), entry(2, "undo", None, previous="OK"), entry(3)],
    [entry(1, stands=True), entry(2, decision="NG"), entry(3, "undo"), entry(4)],
])
def test_an_incomplete_agreement_before_another_decision(site, monkeypatch, history):  # noqa: F811
    made, *texts = back(site, monkeypatch, record(*history), answer("agree"))
    left(made, texts, "unclear")


def earlier(version, index):
    # Answers actually written by the December 17 and 18 releases, including the claim, photo and decision revision.
    row = corpus(version)[index]
    run = row["ledger"]["decisionId"].rpartition("-")[0]
    row = json.loads(json.dumps(row).replace(run, RUN))
    check, = row["agreements"].values()
    assert review_claims.earlier_answer(check)
    return row["ledger"], row["agreements"]


@pytest.mark.parametrize("version", ["2026-12-17-released", "2026-12-18-returned-repeats"])
@pytest.mark.parametrize("check", [0, 100])
def test_complete_earlier_answers(site, monkeypatch, version, check):  # noqa: F811
    body, answers = earlier(version, 405)
    made, *texts = back(site, monkeypatch, body, answers, check=check)
    left(made, texts, "defect")


@pytest.mark.parametrize("body, answers, check", [
    (None, None, 100),
    (record(entry(1, **SHOWN)), answer("agree", verdict="OK"), 100),
    (record(entry(1, stands=True), entry(2, decision="NG"), entry(3, "undo")), answer("agree", verdict="OK"), 100),
    (record(*settled(**SAID_GOOD)), None, 100),
    (record(entry(1)), None, 0),
    (record(humanVerdict=None), None, 100),
], ids=["an agreement without a verdict of its own", "an agreement with its verdict", "given back and agreed", "settled by a manager after two people said good",
        "the check is off", "the model's pass"])
def test_a_complete_pass_stays(site, monkeypatch, body, answers, check):  # noqa: F811
    if body is None:
        body, answers = earlier("2026-12-17-released", 14)
    made, asked, told, _ = back(site, monkeypatch, body, answers, check=check)
    assert made.places(1) == [live.PASS] and name(1) not in asked + told


def test_a_pass_with_which_the_second_person_disagreed(site, monkeypatch):  # noqa: F811
    """Up to 2026-12-17 the record itself did not say so."""
    made, *texts = back(site, monkeypatch, record(entry(1)), answer("disagree"))
    left(made, texts, "differs")
    assert all(STILL_SHOWN.format(WAITS, "합니다") in text for text in texts)


@pytest.mark.parametrize("check", [0, 100])
@pytest.mark.parametrize("first", ["OK", "NG"])
def test_a_disagreement_that_took_the_decision_back(site, monkeypatch, first, check):  # noqa: F811
    """2026-12-03 to 2026-12-17: the record stands on the model's pass again, and only the answer says why."""
    body = record(entry(1, decision=first), entry(2, "undo", None, "second", previous=first), humanVerdict=None)
    made, *texts = back(site, monkeypatch, body, answer("disagree", decision=first), check=check)
    left(made, texts, "differs")


@pytest.mark.parametrize("first", ["OK", "NG"])
def test_a_disagreement_after_the_first_person_took_the_decision_back(site, monkeypatch, first):  # noqa: F811
    """It is kept under the number of that undo."""
    body = record(entry(1, decision=first), entry(2, "undo", None, previous=first), humanVerdict=None)
    made, *texts = back(site, monkeypatch, body, answer("disagree", 2, decision=None))
    left(made, texts, "differs")


def test_a_pass_of_the_first_ledgers_is_a_persons_pass(site, monkeypatch):  # noqa: F811
    """2026-12-02: the verdict of the person stands in the history only."""
    made, *texts = back(site, monkeypatch, record(entry(1, decision="NG"), entry(2), humanVerdict=None))
    left(made, texts, "alone")


TAKEN_BACK = entry(1, decision="NG"), entry(2, "undo", None, "second", previous="NG")


@pytest.mark.parametrize("shows", [True, False])
@pytest.mark.parametrize("body, check", [
    (record(humanVerdict=None, **REGION), 100), (record(entry(1), **REGION), 0), (record(*TAKEN_BACK, humanVerdict=None), 100),
    (record(entry(1, decision="NG"), entry(2, actor="second", previous="NG")), 0), (record(*settled()), 100), (record(*settled()), 0),
], ids=["a region on the model's pass", "a region on a person's pass", "somebody else took the reject back",
        "somebody else said good after it", "settled by a manager", "settled, and the check is off"])
def test_a_pass_on_which_a_defect_opinion_stands(site, monkeypatch, body, check, shows):  # noqa: F811
    """The question is the product's (``opinions.defect_opinion_stands``), for a settlement as well. A version that weighs the
    opinions itself still shows some of these as a pass, so the text says that it can."""
    made, *texts = back(site, monkeypatch, body, check=check, shows=shows)
    left(made, texts, "defect")
    assert all(STILL_SHOWN.format("불량이라는 의견이 있는 합격", "합니다" if shows else "할 수 있습니다") in text for text in texts)


REJECTED, WITHDRAWN = entry(1, decision="NG"), entry(2, "undo", None, previous="NG")
AGREED = answer("agree", decision="NG", at=AT.format(1))   # incomplete, unlike the answers in earlier()


@pytest.mark.parametrize("check", [0, 100])
@pytest.mark.parametrize("own", [{}, dict(verdict="NG")], ids=["without a verdict of its own", "with its verdict"])
@pytest.mark.parametrize("body, answers", [
    (record(REJECTED, WITHDRAWN, humanVerdict=None), AGREED),
    (record(REJECTED, entry(2, previous="NG")), AGREED),
    (record(REJECTED, entry(2, actor="third", previous="NG"), entry(3, "undo", "NG", "third", previous="OK"),
            entry(4, "undo", None, previous="NG"), humanVerdict=None), answer("agree", 3, decision="NG", at=AT.format(3))),
], ids=["the first person took it back", "the first person says good instead", "agreed after it was given back"])
def test_a_second_persons_agreement_with_a_reject(site, monkeypatch, body, answers, check, own):  # noqa: F811
    """R228/R239. Neither an incomplete answer nor an answer to the undo itself can release a pass."""
    complete = own and answers is AGREED
    answers = {key: said | own for key, said in answers.items()}
    made, *texts = back(site, monkeypatch, body, answers, check=check)
    left(made, texts, "defect" if complete else "unclear")


@pytest.mark.parametrize("check", [0, 100])
def test_one_later_good_is_not_enough_for_an_incomplete_answer(site, monkeypatch, check):  # noqa: F811
    body = record(REJECTED, WITHDRAWN, entry(3, actor="second"))
    made, *texts = back(site, monkeypatch, body, AGREED, check=check)
    left(made, texts, "unclear")


def test_two_people_say_good_after_an_incomplete_answer(site, monkeypatch):  # noqa: F811
    body = record(REJECTED, entry(2, previous="NG"), entry(3, actor="third"))
    made, asked, told, _ = back(site, monkeypatch, body, AGREED, check=0)
    assert made.places(1) == [live.PASS] and name(1) not in asked + told


@pytest.mark.parametrize("body, stays", [(record(humanVerdict=None), True), (record(entry(1)), False),
                                         (record(humanVerdict=None, **REGION), False)],
                         ids=["nobody said anything", "a person's pass", "a region"])
def test_a_product_that_cannot_be_asked_confirms_no_word_of_a_person(site, monkeypatch, body, stays):  # noqa: F811
    monkeypatch.setattr(undo, "ASK_OPINIONS", "raise SystemExit(1)")
    made, *texts = back(site, monkeypatch, body, check=0)
    if stays:
        assert made.places(1) == [live.PASS] and name(1) not in "".join(texts)
    else:
        left(made, texts, "unclear")


def test_the_answers_of_a_project_are_sent_once(monkeypatch):
    sent, answers = [], answer("agree")
    monkeypatch.setattr(undo, "_ask", lambda code, asked: sent.append(asked) or SimpleNamespace(returncode=0, stdout="[false, null]"))
    assert undo._defects([(record(entry(1)), answers), ({}, answers)]) == [False, None]
    assert sent[0]["results"] == [answers] and [place for _, place in sent[0]["records"]] == [0, 0]


@pytest.mark.parametrize("check", [0, 100])
@pytest.mark.parametrize("more", [REPEATED, dict(REPEATED, carriedDecision=None), dict(REPEATED, carriedDecision=None, humanVerdict=None)],
                         ids=["2026-12-05 and later", "2026-12-02", "2026-12-02 without a verdict"])
def test_a_repeated_decision(site, monkeypatch, more, check):  # noqa: F811
    """Every version that kept such a pass showed it as one, also those that hold a pass that waits."""
    made, *texts = back(site, monkeypatch, record(**more), check=check, shows=False)
    left(made, texts, "repeats")
    assert all(STILL_SHOWN.format(TAKEN_OVER, "합니다") in text for text in texts)


@pytest.mark.parametrize("body, more", [
    (record(), {}), (record("text"), {}), (record(entry(1, decision="NG")), {}), (record(entry(None)), {}),
    (record(entry(1, "other")), {}), (record(entry(1), humanVerdict=["OK"]), {}), (record(humanVerdict="PASS"), dict(check=0)), (record(entry(1)), dict(whole='{"secondCheckPercent": 100, "reviewResults": ["text"]}')), (record(entry(1)), dict(whole="{")),
], ids=["no history", "an entry that is no entry", "another verdict", "no revision", "an unknown entry", "a verdict that is a list", "a verdict nobody defined", "no answers", "no settings"])
def test_what_cannot_be_read_confirms_nothing(site, monkeypatch, body, more):  # noqa: F811
    made, *texts = back(site, monkeypatch, body, **more)
    left(made, texts, "unclear")


@pytest.mark.parametrize("gone", ["the file", "the table", "the row"])
@pytest.mark.parametrize("both", [False, True], ids=["in the kept data", "on both sides"])
def test_settings_that_are_gone_do_not_say_that_the_check_was_off(site, monkeypatch, gone, both):  # noqa: F811
    """What is not there is no answer, as with the ledger. The list says so even where both sides lack it."""
    made = prepared(site, monkeypatch, record(entry(1)), check=0)
    for root in (made.kept, made.data) if both else (made.kept,):
        path = root / "projects/sample/v2/catalog.sqlite"
        if gone == "the file":
            path.unlink(missing_ok=True)
        else:
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("create table if not exists meta(id integer primary key, body text)")
                db.execute("drop table meta" if gone == "the table" else "delete from meta")
    asked, told, written = made.back()
    left(made, (asked, told, written), "unclear")
    assert "이전 데이터의 설정 기록" in asked and "설정 기록이 없음" in asked and "이전과 같습니다" not in asked


def test_settings_that_are_gone_change_nothing_about_the_models_passes(site, monkeypatch):  # noqa: F811
    made = prepared(site, monkeypatch, record(humanVerdict=None))
    (made.kept / "projects/sample/v2/catalog.sqlite").unlink()
    asked, told, _ = made.back()
    assert made.places(1) == [live.PASS] and name(1) not in asked + told and "설정 기록이 없음" not in asked


def test_a_version_that_cannot_be_asked_may_show_it(site, monkeypatch):  # noqa: F811
    made, *texts = back(site, monkeypatch, record(entry(1)), shows=None)
    left(made, texts, "alone")
    assert all(STILL_SHOWN.format(WAITS, "할 수 있습니다") in text for text in texts)


def test_a_copy_that_cannot_be_moved_is_named_with_the_reason(site, monkeypatch):  # noqa: F811
    monkeypatch.setattr(undo, "ASK_COPIES", "raise SystemExit(1)")
    made, *texts = back(site, monkeypatch, record(entry(1)))
    assert made.places(1) == [live.PASS]
    for text in texts:
        assert "사본 1장이 그대로 남습니다" in text and undo.NO_PASS["alone"] in text and "이전 버전은" not in text


def test_this_version_has_the_mark_by_which_a_return_knows_the_versions():
    """A version whose program has it shows a pass that waits as a re-check."""
    from backend.api.v2 import review_claims
    assert hasattr(review_claims, undo.HOLDS[0]) and undo.HOLDS[1] == "backend/api/v2/review_claims.py"
