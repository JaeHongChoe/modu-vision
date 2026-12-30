"""도우미가 두 번째 확인을 기다리는 사진에 대해 말하는 것과 기록하는 것.

2026-12-23 결정(08:14)에 따라 고쳤습니다. 현재 판정과 건수는 누구에게나 같습니다. 두 번째로 확인할 수 있는 검사자에게는 먼저 확인한
사람의 이름, 의견, 시각과 그 사진이 기다린다는 표시만 숨깁니다. 등록된 모든 도구를 한 번씩 불러 대조합니다.

- 검사자: 먼저 합격으로 판정한 사진은 아무도 판정하지 않은 사진과 모든 도구의 답이 같습니다. 먼저 불합격으로 판정한 사진은
  불합격이며, 누가 언제 판정했는지는 어느 답에도 없습니다.
- 담당자: 기다린다는 사실을 볼 수 있으므로, 두 번째 의견을 검토 화면에서 기록하라는 안내를 받습니다."""

import json
import re
import sqlite3
import time

import pytest

from backend.api.v2 import decision_records, store
from backend.assistant import decision_preview, own_page
from backend.tests.assistant_every_tool import Everything, call_every
from backend.tests.photo_shown import look
from backend.tests.test_api_v2_prelabel import prelabel_project  # noqa: F401
from backend.tests.test_crosscheck_astra_round2_2026_12_22 import server  # noqa: F401
from backend.tests.test_team_assistant import session  # noqa: F401
from backend.tests.test_team_server import login

pytestmark = pytest.mark.usefixtures("opened_release")

pytest_plugins = ["backend.tests.test_team_server"]

# What differs between two runs of the same state: identifiers, digests and the run's own numbers of labels, times, and how long
# a measurement took.
VARYING = re.compile(r"label_[0-9a-f]{12}|\b(?=[0-9a-f]*\d)[0-9a-f]{8,}\b|\d{4}-\d\d-\d\dT[\d:.]+(?:Z|[+-]\d\d:\d\d)?|\b1[789]\d{8}\.\d+"
                     r'|(?<="processingMs": )[\d.]+')


def told(outcome):
    """All that a person or the provider is told by one call."""
    card = {key: value for key, value in (outcome["card"] or {}).items() if key not in ("timestamp", "elapsed")}
    # The attachments are listed by their random number.
    provider = dict(outcome["provider"], handles=sorted(outcome["provider"]["handles"].values()))
    return VARYING.sub("#", json.dumps(dict(outcome, card=card, provider=provider), ensure_ascii=False, sort_keys=True, default=str))


def as_admin(it):
    it.client.headers.update(login(it.client, "admin"))


def decide_first(it, verdict):
    as_admin(it)
    run = f"{it.base}/inspections/{it.run}"
    if verdict == "OK":
        look(it.client, run, 1)   # nobody passes a photo they were not shown (``shown``)
    it.client.post(f"{run}/photos/1/decision", json=dict(
        decision=verdict, revision=0, policyRevision=it.policy, visibleMs=900)).raise_for_status()


def hold(it):
    """The other person takes the photo from the queue, whoever decided it before, and stays signed in."""
    it.client.headers.update(login(it.client, "member"))
    item, = [row for row in it.client.get(it.base + "/review").raise_for_status().json()["items"]
             if row.get("run") == it.run and row.get("photoId") == "1"]
    assert "decision" not in item
    it.client.post(it.base + "/review/actions", json=dict(item=item["id"], action="claim")).raise_for_status()
    return item["id"]


def verdict_calls(it, item, revision=1):
    """Each way a tool has to give or take back a verdict on the photo that is held."""
    photo = dict(project_id=it.pid, jid=it.run, pid=1)
    region = dict(evidenceHash=it.region["regionDecisions"][0]["evidenceHash"])
    return [
        *(("review_inspection", dict(photo, body=dict(decision=v, revision=r, policyRevision=it.policy)))
          for v in ("OK", "NG") for r in (revision, revision + 1)),
        ("undo_inspection", dict(photo, revision=max(1, revision), policyRevision=it.policy)),
        *(("review_region", dict(photo, index=0, body=dict(decision=v, **region))) for v in ("confirm", "dismiss")),
        *(("review_action", dict(project_id=it.pid, body=dict(item=item, action=a, **more))) for a, more in (
            ("agree", {}), ("disagree", {}), ("decide", dict(verdict="OK")), ("decide", dict(verdict="NG")))),
    ]


def rounds(session, prelabel_project, monkeypatch, role, first):  # noqa: F811
    """One project, asked once for each word in ``first`` (None: nobody decided photo 1 yet). ``member`` holds the photo."""
    it = Everything(session, prelabel_project, monkeypatch)
    it.client.put(it.base + "/access/assignment", json=dict(userId=it.member, role=role)).raise_for_status()
    it.client.put(it.base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    for verdict in first:
        as_admin(it)
        if verdict:
            decide_first(it, verdict)
        counts = it.client.get(f"{it.base}/inspections/{it.run}").raise_for_status().json()["counts"]
        item = hold(it)
        it.upload()
        # An inspector reads a pass that waits with the number of a photo nobody decided (R195).
        number = int(verdict is not None and (verdict, role) != ("OK", "inspector"))
        calls = verdict_calls(it, item, number)
        before = kept_records(it)
        # As a screen does, the ordinary decision names the state of the photo that was read.
        others = [(name, dict(args, body=dict(args["body"], revision=number)) if name == "review_inspection"
                   else args) for name, args in it.arguments()]
        outcomes = call_every(session, it.pid, [*calls, *others], handles=it.uploads.values())
        assert kept_records(it) == before
        assert outcomes.keys() >= it.tools.keys() and len(outcomes) > 100
        yield it, verdict, counts, outcomes, list(outcomes)[:len(calls)]
        it.client.post(it.base + "/review/actions", json=dict(item=item, action="release")).raise_for_status()


def kept_records(it):
    with decision_records.preview_connection(store.v2_dir(it.project)) as db:
        return db.execute("select id, body from mes.decisions order by id").fetchall()


@pytest.mark.parametrize("first", [(None, "OK"), ("NG",)], ids=["pass", "reject"])
def test_an_inspector_is_told_the_verdict_and_not_that_somebody_was_first(  # noqa: F811
        session, prelabel_project, monkeypatch, first):
    seen, cards = {}, {}
    for it, verdict, counts, outcomes, calls in rounds(session, prelabel_project, monkeypatch, "inspector", first):
        row, = outcomes["inspection_results"]["result"]["items"]
        told_counts = outcomes["inspection_status"]["result"]["counts"]
        assert told_counts == counts, (verdict, told_counts, counts)
        assert row["verdict"] == ("NG" if verdict == "NG" else "REVIEW") and row.get("decision") in (None, "NG"), row
        assert not any(row.get(key) for key in ("reviewer", "reviewedAt", "secondCheck")), row
        if verdict:
            record, = [json.loads(body) for ident, body in kept_records(it) if ident == f"{it.run}-1"]
            when = record["overrideHistory"][-1]["at"]
            assert when and not [label for label, outcome in outcomes.items()
                                 if when in json.dumps(outcome, ensure_ascii=False, default=str)]
        if verdict != "NG":
            seen[verdict] = {label: AS_ANY_RECHECK.sub("", told(outcome)).replace("second/inspection/", "inspection/").replace(
                *BUSY_WATCH)
                             for label, outcome in outcomes.items()}
        # The ordinary decision of a re-check is offered here as on the screen, and is their second opinion. A rejected
        # photo is a decided one, as for everybody.
        # R148: a pass has no card, whatever was said of the photo before; the sentence is the same each time.
        for label in calls[:2]:
            assert (outcomes[label].get("status"), outcomes[label].get("text")) == (
                409, own_page.photo_pass(it.run, 1, "점검용.png").detail), outcomes[label]
        label = calls[2]
        if verdict == "NG":
            assert (outcomes[label].get("status"), outcomes[label].get("text")) == (412, decision_preview.CHANGED)
        else:
            view = outcomes[label]["card"]["target"]["review"]
            assert view["previous"] is None and "admin" not in json.dumps(view), view
            assert view["outcome"] == dict(verdict="NG", secondCheck=None), view
            # What that can be instead is said on every such card, whether or not somebody was first.
            assert view["reviewIfPassWaits"] is True, view
            cards[verdict] = {key: value for key, value in view.items() if key != "photoName"}
    # Nothing differs. (There is no such report here: the refusal of one is in the next case.)
    # The list of what to confirm names an ordinary re-check since the merge with ``rc-guard-1``.
    if seen:
        assert cards[None] == cards["OK"]
        left = difference(seen[None], seen["OK"])
        assert not left, "\n".join(f"{label}: {pair}" for label, pair in left.items())


def test_a_report_is_refused_in_the_assistant_as_on_the_page(session, prelabel_project, monkeypatch):  # noqa: F811
    """One that the manager had made. Whoever may be the second person reads why, and the same whether or not somebody passed
    the photo first."""
    it = Everything(session, prelabel_project, monkeypatch)
    it.client.put(it.base + "/access/assignment", json=dict(userId=it.member, role="inspector")).raise_for_status()
    it.client.put(it.base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    as_admin(it)
    job = it.client.post(f"{it.base}/inspections/{it.run}/reports").raise_for_status().json()["id"]
    until = time.monotonic() + 45
    while it.client.get(f"{it.base}/report-jobs/{job}").raise_for_status().json()["state"] != "completed":
        assert time.monotonic() < until
        time.sleep(.05)
    answers = []
    for first in (None, "OK"):
        if first:
            decide_first(it, first)
        it.client.headers.update(login(it.client, "member"))
        page = it.client.get(f"{it.base}/report-jobs/{job}/html")
        assert (page.status_code, page.json()["code"]) == (403, "report_photos_open")
        calls = [("report_status", dict(project_id=it.pid, job_id=job)),
                 ("download_report", dict(project_id=it.pid, job_id=job, format="html"))]
        outcomes = call_every(session, it.pid, calls)
        assert [(one.get("status"), one.get("text")) for one in outcomes.values()] == [(403, page.json()["message"])] * 2, outcomes
        answers.append([told(one) for one in outcomes.values()])
    assert AS_ANY_RECHECK.sub("", str(answers[0])) == AS_ANY_RECHECK.sub("", str(answers[1]))


# The number of the project's state, which counts any change of it. That of the photo itself is no difference (R195).
AS_ANY_RECHECK = re.compile(r'"stateRevision": \d+,? ?')
# On a busy machine the change watch may just have missed its turn in one of the two rounds. It says so of the project.
BUSY_WATCH = '"issues": ["calculation"]', '"issues": []'


def difference(one, other):
    return {label: next((a[max(0, i - 80):i + 80], b[max(0, i - 80):i + 80]) for i in range(len(a) + 1)
                        if a[:i + 1] != b[:i + 1]) for label in one for a, b in [(one[label], other[label])] if a != b}


@pytest.mark.parametrize("first", ["OK", "NG"])
def test_a_manager_gives_the_second_opinion_on_the_review_screen(  # noqa: F811
        session, prelabel_project, monkeypatch, first):
    for it, verdict, _, outcomes, calls in rounds(session, prelabel_project, monkeypatch, "manager", (first,)):
        # R148: a pass is answered in the same words as for any other photo.
        no_pass = own_page.photo_pass(it.run, 1, "점검용.png").detail
        for number, label in enumerate(calls):
            assert (outcomes[label].get("status"), outcomes[label].get("text")) == (
                409, no_pass if number < 2 else decision_preview.SECOND), (verdict, label, outcomes[label])


def test_one_damaged_record_does_not_stop_the_card_of_the_setting(session, prelabel_project, monkeypatch):  # noqa: F811
    """The settings card counts what waits. A record that cannot be read is named in the log, and the others are counted."""
    if sqlite3.sqlite_version_info < (3, 42, 0):
        pytest.skip("This SQLite version rejects trailing commas at write time")
    it = Everything(session, prelabel_project, monkeypatch)
    it.client.put(it.base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    decide_first(it, "OK")
    state = store.metadata(it.project)[0]
    sound = decision_records.second_check_counts(it.project, state, 0)
    assert sound["waiting"] == 1
    with decision_records.connection(store.v2_dir(it.project)) as db:
        # A trailing comma: SQLite and the ledger's indexes read it, and no strict reader does.
        for ident, body in (("0" * 31 + "a-1", '{"source": "run", "humanVerdict": "OK",}'), ("0" * 31 + "b-1", "[]"),
                            ("0" * 31 + "c-1", json.dumps(dict(source="run", humanVerdict="OK", verdict="합격", overrideHistory=5))),
                            # A good that nobody signed (``decision_records.legible``).
                            ("0" * 31 + "d-1", json.dumps(dict(
                                source="run", humanVerdict="OK", verdict="합격", runId="0" * 31 + "d", rowId=1, overrideHistory=[
                                    dict(event="decision", decision="OK", pid=1, revision=1, at="2026-12-10T00:00:00+00:00")])))):
            db.execute("insert into mes.decisions(id, body) values(?, ?)", (ident, body))
        db.commit()
    assert decision_records.second_check_counts(it.project, state, 0) == sound


@pytest.mark.parametrize("percent", [0, 100])
@pytest.mark.parametrize("who", ["admin", "member"])
def test_a_pass_of_a_line_part_without_proven_capture_is_recorded_by_whoever_checked_it(  # noqa: F811
        session, prelabel_project, monkeypatch, who, percent):
    it = Everything(session, prelabel_project, monkeypatch)
    it.client.put(it.base + "/review/settings", json=dict(secondCheckPercent=percent)).raise_for_status()
    # A pass that the server took back: a person may decide the record even when its photo cannot be shown.
    assigned = dict(sourceDecisionChanged=dict(at="2026-12-10T00:00:00+00:00"))
    records = {
        "kept photo": it.line_record("d" * 32, 41, capture="unproven", **assigned),
        "unreadable photo": it.line_record("e" * 32, 42, capture="unproven", **assigned),
        "no photo": it.line_record("f" * 32, 43, kept=False, capture="unproven", **assigned),
    }
    with decision_records.connection(store.v2_dir(it.project)) as db:
        db.execute("update mes.field_images set data=x'00' where digest=(select json_extract(body,'$.photoHash') "
                   "from mes.decisions where id=?)", (records["unreadable photo"],))
    it.client.headers.update(login(it.client, who))
    it.upload()
    stated = dict(partChecked=True, note="부품을 꺼내 표면을 직접 확인했습니다.")
    refused = [("confirm_line", dict(project_id=it.pid, decision_id=ident, body=dict(revision=0, **body)))
               for ident in records.values()
               for body in (dict(verdict="OK"), dict(stated, verdict="OK"), dict(stated, verdict="NG"))]
    rejects = [("confirm_line", dict(project_id=it.pid, decision_id=ident, body=dict(revision=0, verdict="NG")))
               for ident in records.values()]
    outcomes = call_every(session, it.pid, [*refused, *rejects, *it.arguments()], handles=it.uploads.values())
    labels = [label for label in outcomes if label.startswith("confirm_line")]
    for number, label in enumerate(labels[:len(refused)]):
        # Each record is asked for a pass, for a pass with a statement and for a reject with a statement. R148: whoever
        # asks for a pass is sent to the review screen, where the statement is made.
        said = (422, decision_preview.UNPROVEN) if number % 3 == 2 else (
            409, own_page.line_pass(refused[number][1]["decision_id"], "part.png", False).detail)
        assert (outcomes[label].get("status"), outcomes[label].get("text")) == said, (label, outcomes[label])
    # A reject is proposed as on any other line record.
    masked = who == "member" and percent
    for label in labels[len(refused):len(refused) + len(rejects)]:
        if masked:
            assert outcomes[label]["text"] == decision_preview.RECHECK, outcomes[label]
        else:
            assert outcomes[label]["card"]["target"]["review"]["outcome"]["verdict"] == "NG", outcomes[label]
    with decision_records.preview_connection(store.v2_dir(it.project)) as db:
        for ident in records.values():
            saved = json.loads(db.execute("select body from mes.decisions where id=?", (ident,)).fetchone()[0])
            assert saved["overrideHistory"] == [] and saved["verdict"] == "재검"
