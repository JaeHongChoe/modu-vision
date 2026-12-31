"""Two checks meet at an upgrade: the comparison of the verdicts, and the project's own check of its earlier records.

The comparison waits for that check, moves no file outside the data folder, and what the check writes by itself is not
taken for something a person did when a return lists what it would undo.
"""
from contextlib import closing
import json
import sqlite3
from types import SimpleNamespace

import pytest

from backend import upgrade_changes, upgrade_comparison as comparison, upgrade_return
from backend.api.v2 import carried, live_copies
from backend.tests.test_api_v2 import server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_paths import watching  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import decide, held_pass, stand_in
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import first_pass
from backend.tests.test_upgrade_changes_2026_12_23 import CATALOG, FOLDER, LEDGER, settings, site  # noqa: F401

RUN = "b" * 32
AT = "2026-12-22T01:{:02d}:00+00:00".format


# ---------- the comparison waits for the check ----------

class Project:
    """The predict request of a project that is still being checked. ``answers``: status and body, the last repeats."""

    def __init__(self, *answers):
        self.answers, self.asked = list(answers), 0

    def request(self, *_, **__):
        self.asked += 1
        status, body = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        return SimpleNamespace(status_code=status, is_success=status == 200, json=lambda: body)


def asking(monkeypatch, *answers):
    clock = SimpleNamespace(now=0.)
    monkeypatch.setattr(comparison, "time", SimpleNamespace(
        monotonic=lambda: clock.now, sleep=lambda seconds: setattr(clock, "now", clock.now + seconds)))
    ask = object.__new__(comparison.Answers)
    ask.client = Project(*answers)
    return ask, clock


def running(done):
    return 503, dict(code=carried.CHECK_RUNNING, message="확인하는 중", details=dict(done=done, total=3000))


FAILED = 503, dict(code=carried.CHECK_FAILED, message=carried.CHECK_FAILED_MESSAGE)
JUDGED = 200, dict(verdict="NG", score=.9)


def test_a_project_still_being_checked_is_waited_for_as_long_as_it_goes_on(monkeypatch):
    ask, clock = asking(monkeypatch, *(running(done) for done in range(2000)), JUDGED)
    assert ask.photo("p", "m", "a.png", b"")["verdict"] == "NG"
    assert clock.now > comparison.STALLED and ask.client.asked == 2001


@pytest.mark.parametrize("answer", [running(7), FAILED], ids=["stands still", "fails"])
def test_a_check_that_does_not_end_is_a_missing_comparison_and_no_answer_about_a_photo(monkeypatch, answer):
    for question in (lambda ask: ask.photo("p", "m", "a.png", b""), lambda ask: ask.passes("p", "m")):
        ask, _ = asking(monkeypatch, answer)
        with pytest.raises(ValueError, match="프로젝트 p의 이전 기록을 .*(실패했습니다|15분 동안 진행되지 않았습니다)"):   # main() ends with 1: "missing"
            question(ask)


def test_a_check_that_failed_once_is_asked_again(monkeypatch):
    ask, _ = asking(monkeypatch, FAILED, running(1), JUDGED)
    assert ask.photo("p", "m", "a.png", b"")["verdict"] == "NG"


def test_another_refusal_is_told_as_before(monkeypatch):
    ask, _ = asking(monkeypatch, (503, dict(code="decision_change_pending")))
    assert ask.photo("p", "m", "a.png", b"") == dict(kind="none", reason="decision_change_pending")


def test_no_file_leaves_an_output_folder_before_the_new_release_starts(watching, monkeypatch):  # noqa: F811
    """A blocked comparison returns to the release before. The folders of the line are outside what a return reaches."""
    api, base, project, _, _, copies = watching
    stand_in(monkeypatch, held_pass)
    run, summary = first_pass(api, base)
    api.post(run + "/copy", json={"folder": "sorted"}).raise_for_status()
    exported, = copies.folder.glob("*/합격/*")
    monkeypatch.setenv("MODU_UPGRADE_COMPARISON", "1")
    decide(api, run, summary, 1, "NG", 1, override=True).raise_for_status()
    assert carried.idle(30)
    live_copies.settle(project, retry=True, wait=None)
    assert exported.is_file() and not list(copies.folder.glob("*/재검/*")) + list(copies.folder.glob("*/불합격/*"))
    monkeypatch.delenv("MODU_UPGRADE_COMPARISON")
    live_copies.settle(project, retry=True, wait=None)   # the first start does this (``carried.ensure``)
    assert not exported.exists() and len(list(copies.folder.glob("*/불합격/*"))) == 1


# ---------- what a return would undo ----------

def row(actor, kind, decision=None, minute=1, **act):
    """An entry as the program writes it (``history_entries``)."""
    event, more = dict(settle="settlement").get(kind, "decision"), {"verdict": decision} if decision else {}
    if kind == "return":
        event, more = "undo", dict(reason="evidence")
    return dict(actor=actor, at=AT(minute), revision=minute, pid=1, event=event, previous=None, decision=decision,
                act=dict(kind=kind, **(more | act)))


def record(*history, photo=1, **fields):
    return dict(dict(decisionId=f"{RUN}-{photo}", source="run", runId=RUN, rowId=photo, name=f"{photo}.png", time=AT(0),
                     modelVerdict="OK", verdict="합격", humanVerdict="OK", reasons=[],
                     overrideHistory=[dict(entry, pid=photo) for entry in history]), **fields)


def store(root, *records, regions=None):
    path = root / LEDGER
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("create table if not exists decisions(id text primary key, at text, body text)")
        db.executemany("insert or replace into decisions values(?,?,?)",
                       [(item["decisionId"], item["time"], json.dumps(item)) for item in records])
    if regions is not None:
        path = root / "projects" / FOLDER / "v2" / "inspections" / RUN / "run.sqlite"
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("create table region_decisions(id integer primary key, pid integer)")
            db.executemany("insert into region_decisions values(?,1)", [(identifier,) for identifier in regions])


@pytest.fixture
def both(site):  # noqa: F811
    data, _ = site
    return data, data / upgrade_return.KEPT / "data"


def lost(data):
    return [(item["kind"], item["id"]) for item in upgrade_return.losses(data)]


@pytest.mark.usefixtures("opened_release")
def test_what_the_first_start_writes_by_itself_is_no_loss(both):
    data, kept = both
    repeated = row("kim", "carried", "OK")
    store(kept, record(repeated), record(photo=2), record(photo=3, humanVerdict=None))
    after = dict(verdict="재검", humanVerdict=None)
    store(data, record(repeated, row("server", "return", minute=2), **after),
          # A return after a first decision changed is written in that person's name; a decision without any history
          # gets its row in the name of its reviewer.
          record(row("kim", "carried", "OK"), row("lee", "return", minute=3), photo=2, **after),
          record(row("lee", "decide", "OK", unverified=True), photo=3))
    settings(data, stateRevision=12, secondCheckFollow=dict(at=AT(1)))
    assert upgrade_return.losses(data) == []


@pytest.mark.usefixtures("opened_release")
def test_a_persons_word_after_the_first_start_is_a_loss(both):
    data, kept = both
    store(kept, record(row("kim", "carried", "OK")))
    store(data, record(row("kim", "carried", "OK"), row("server", "return", minute=2), row("lee", "decide", "NG", 3),
                       verdict="불합격", humanVerdict="NG"))
    assert lost(data) == [("decision", f"{RUN}-1"), ("miss", f"{RUN}-1")]
    text = upgrade_return.again_text(upgrade_return.losses(data))
    assert "당시 판정 불합격" in text


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("history, miss", [
    ([row("kim", "decide", "NG")], True),
    # Rejected, then found good by two other people: the opinion no longer counts (``opinions``).
    ([row("kim", "decide", "NG"), row("lee", "decide", "OK", 2), row("han", "settle", "OK", 3)], False),
    # One other person is not enough, whatever stands on the record.
    ([row("kim", "decide", "NG"), row("lee", "decide", "OK", 2)], True),
])
def test_a_miss_is_a_defect_opinion_that_counts_and_not_what_stands_on_the_record(both, history, miss):
    data, kept = both
    store(kept, record(humanVerdict=None))
    store(data, record(*history, humanVerdict=history[-1]["decision"]))
    assert (("miss", f"{RUN}-1") in lost(data)) is miss
    assert ("decision", f"{RUN}-1") in lost(data)


@pytest.mark.usefixtures("opened_release")
def test_an_answer_to_a_region_is_a_loss_and_an_earlier_one_is_not(both):
    data, kept = both
    said = [dict(id=1, evidenceHash="r1", decision="reject", actor="kim", at=AT(1), after=None)]
    store(kept, record(humanVerdict=None), regions=[1])        # the release before kept it in the inspection only
    store(data, record(humanVerdict=None, regionHistory=said), regions=[1])
    assert lost(data) == []
    said.append(dict(id=2, evidenceHash="r2", decision="confirm", actor="lee", at=AT(2), after=0))
    store(data, record(humanVerdict=None, regionHistory=said))
    assert lost(data) == [("decision", f"{RUN}-1"), ("miss", f"{RUN}-1")]


@pytest.mark.usefixtures("opened_release")
def test_a_second_persons_agreement_is_a_loss(both):
    data, kept = both
    first = dict(who="lee", at=AT(1), action="agree", kind="second")
    for root in (data, kept):
        settings(root, reviewResults=dict(one=first))
    assert lost(data) == []
    settings(data, reviewResults=dict(one=first, two=dict(first, who="han", at=AT(2), name="2.png")))
    found, = upgrade_return.losses(data)
    assert (found["kind"], found["id"], found["name"]) == ("review", "two", "2.png")
    assert "재검 목록에서 남긴 확인 1건" in "\n".join(upgrade_return.loss_text([found]))


@pytest.mark.usefixtures("opened_release")
def test_an_opinion_that_cannot_be_read_is_asked_about(both, monkeypatch):
    data, kept = both
    store(kept, record(humanVerdict=None))
    store(data, record(row("kim", "decide", "NG"), humanVerdict="NG"))
    monkeypatch.setattr(upgrade_return, "ASK_OPINIONS", "raise SystemExit(1)")
    told = [item for item in upgrade_return.losses(data) if item["kind"] == upgrade_changes.UNREAD]
    assert [item["label"] for item in told] == ["놓침으로 확인한 불량"]


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("now, before, words", [
    (100, 0, "지금 모든 합격 → 되돌리면 꺼짐"),
    (0, 30, "지금 꺼짐 → 되돌리면 모든 합격(저장된 비율 30)"),
])
def test_the_second_check_is_off_or_every_pass(both, now, before, words):
    data, kept = both
    settings(kept, secondCheckPercent=before)
    settings(data, secondCheckPercent=now)
    found, = upgrade_return.losses(data)
    assert upgrade_changes.sentence(found).endswith(": " + words)


def test_comparison_neither_retries_moves_nor_contacts_a_receiver(monkeypatch, tmp_path):
    from backend.api.v2 import decision_records

    monkeypatch.setenv("MODU_UPGRADE_COMPARISON", "1")
    project = {"project_dir": str(tmp_path)}
    monkeypatch.setattr(live_copies, "settle", lambda *a, **kw: pytest.fail("scheduled a move"))
    monkeypatch.setattr(decision_records, "connection", lambda *a: pytest.fail("claimed a notice"))
    assert live_copies.retry_withdrawals(project) == live_copies.retry_waiting(project) == 0
    assert not decision_records.deliver(tmp_path)
    assert not decision_records._deliver_one(tmp_path, correction=1)
    with pytest.raises(OSError):
        live_copies._rename("old", -1, "new", -1)
