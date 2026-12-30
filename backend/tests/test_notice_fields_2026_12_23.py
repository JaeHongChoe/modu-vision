"""What leaves the server in a notice: the fields ``notice_body`` names, and nothing about a person."""
import json

import pytest

from backend.api.v2 import alert_retries, decision_records, notice_body
from backend.tests.test_waiting_pass_outputs_2026_12_22 import personal

WHO, MEMO, LOOKED = "account-of-a-person", "what-a-person-wrote", 987654
ACT = dict(actor=WHO, reviewer=WHO, firstReviewer=WHO, by=WHO, note=MEMO, reason=MEMO, visibleMs=LOOKED, restored=dict(actor=WHO),
           act=dict(kind="settle", reason=MEMO, held=dict(reviewer=WHO)))
CARRIED = dict(sourceRun="run-1", decision="OK", reviewer=WHO, reviewedAt="2026-12-22T00:00:00+00:00")
FIELD = ("field_gate_opened", "field_gate_closed", "field_pass_miss")


def record(**changes):
    """A record of the ledger with a person's name, memo and viewing time at every place that can hold one."""
    changes = dict(dict(source="api"), **changes)
    return dict(
        decisionId="one", time="2026-12-22T00:00:00+00:00", project="p", name="part.png", partId="7",
        verdict="불합격", humanVerdict="NG", reasons=["person_reject"], regions=[dict(cls="scratch", x=1)],
        reasonDetails=[dict(code="person_reject", message="사람이 불합격으로 판정했습니다.", actor=WHO)],
        overrideHistory=[dict(ACT, revision=n + 1, event=event, decision="NG", previous="OK", opinion="NG",
                              at="2026-12-22T00:00:00+00:00")
                         for n, event in enumerate(("decision", "disagreement", "undo", "settlement"))] + ["unreadable"],
        regionDecisions=[dict(ACT, evidenceHash="r1", decision="confirm", reviewedAt="2026-12-22T00:00:00+00:00")],
        regionHistory=[dict(ACT, id=1, evidenceHash="r1", decision="confirm")],
        carriedDecision=CARRIED, initialCarriedDecision=CARRIED,
        sourceDecisionChanged=dict(reason="source_decision_changed", at="2026-12-22T00:00:00+00:00", carriedDecision=CARRIED),
        partCheck=dict(by=WHO, note=MEMO), lineKey=dict(id="k", name=WHO),
        policy=dict(threshold=.5, passCriterion=dict(rule="held", exceptionReason=MEMO, changedBy=WHO), approvedBy=WHO),
        fieldAssignment=dict(stream="audit", automaticPass=False, config=dict(releasedBy=WHO, note=MEMO)),
        somethingNew=dict(owner=WHO, memo=MEMO), **ACT, **changes)


def deliver(directory, monkeypatch, notice):
    sent = []

    def post(_url, payload, _headers):
        sent.append(payload.decode())
        return 204

    monkeypatch.setattr(decision_records.webhook_transport, "post", post)
    with decision_records.connection(directory) as db:
        db.execute("insert into mes.hook values(1,'receiver','test-signing-key')")
        db.execute("insert into mes.outbox(body) values(?)", (json.dumps(notice, ensure_ascii=False),))
    decision_records.deliver(directory)
    text, = sent
    for private in (WHO, MEMO, str(LOOKED), "visibleMs"):
        assert private not in text, text
    assert not personal(json.loads(text)), text
    return json.loads(text)


@pytest.mark.parametrize("kept,source", [(True, "api"), (False, "api"), (False, "run")],
                         ids=["the record as it stands", "the record is gone", "the record of an inspected photo is gone"])
def test_a_decision_notice_says_what_was_decided_and_not_by_whom(tmp_path, monkeypatch, kept, source):
    if kept:
        with decision_records.connection(tmp_path) as db:
            db.execute("insert into mes.decisions values(?,?,?)",
                       ("one", record()["time"], json.dumps(record(source=source))))
    sent = deliver(tmp_path, monkeypatch, record(source=source))
    if source == "api":   # a line is told the verdict, its reason and the identifier, and nothing people did (ruling R3)
        assert (sent["decisionId"], sent["verdict"], sent["reasons"], sent["partId"]) == ("one", "불합격", ["person_reject"], "7")
        assert not {"humanVerdict", "overrideHistory", "carriedDecision", "initialCarriedDecision", "regionDecisions",
                    "regionHistory", "sourceDecisionChanged", "partCheck"} & {key for key in sent if sent[key] is not None}, sent
        assert sent["lineKey"] == {"id": "k"} and sent["policy"] == dict(threshold=.5, passCriterion=dict(rule="held"))
        return
    assert (sent["decisionId"], sent["verdict"], sent["humanVerdict"], sent["partId"]) == ("one", "불합격", "NG", "7")
    assert [e["event"] for e in sent["overrideHistory"]] == ["decision", "disagreement", "undo", "settlement", "unreadable"]
    assert sent["overrideHistory"][0] == dict(revision=1, event="decision", decision="NG", previous="OK", opinion="NG",
                                              at="2026-12-22T00:00:00+00:00")
    assert sent["carriedDecision"] == {key: CARRIED[key] for key in ("sourceRun", "decision", "reviewedAt")}
    assert sent["lineKey"] == {"id": "k"} and sent["policy"] == dict(threshold=.5, passCriterion=dict(rule="held"))


@pytest.mark.parametrize("kind", sorted(notice_body.ALERTS) + ["a kind of a later version"])
def test_every_other_notice_carries_only_its_named_fields(tmp_path, monkeypatch, kind):
    named = {key: 3 if key in ("consecutive", "photos") else f"{key} of the notice" for key in notice_body.ALERTS.get(kind, ())}
    sent = deliver(tmp_path, monkeypatch, dict(named, **ACT, type=kind) if "reason" not in named else
                   dict(ACT, **{**named, "type": kind}))
    assert set(sent) == set(named) | {"type"}


def test_a_line_notice_keeps_the_review_reason_and_its_sentence(tmp_path, monkeypatch):
    from backend.api.v2 import decision_reasons
    from backend.tests.test_crosscheck_openmarks_2026_12_30 import EIGHT

    for code in EIGHT:
        directory = tmp_path / code
        directory.mkdir()
        details = decision_reasons.reason_details([code])
        notice = dict(record(), verdict="재검", humanVerdict=None, reasons=[code],
                      reasonDetails=[dict(details[0], actor=WHO)])
        sent = deliver(directory, monkeypatch, notice)
        assert (sent["verdict"], sent["reasons"], sent["reasonDetails"]) == ("재검", [code], details)


def test_every_kind_of_notice_is_named():
    """A kind added later is named together with its fields, or this fails."""
    assert set(notice_body.ALERTS) == {"test", *FIELD, *alert_retries.ALERT_KINDS}


def test_every_operating_notice_has_a_body_mail_and_page_names(tmp_path, monkeypatch):
    from email import message_from_bytes, policy
    from backend.tests.test_alert_mail import address
    from backend.tests.test_team_addresses import GIVEN, NUMBER, link_first
    from pathlib import Path
    from backend.api.v2 import alert_mail, unread_notices

    root = Path(__file__).parents[2]
    kinds = alert_retries.ALERT_KINDS
    assert {'inspection_on_cpu', 'certificate_ending', 'model_files_changed', 'passes_changed'} <= kinds
    assert kinds == unread_notices.ALERT_KINDS == alert_mail.MAIL_ALERTS
    assert kinds == set(alert_mail.ACTIONS) == set(alert_mail.TITLES) - {'test'}
    manual = (root / 'docs/manual/administrator.md').read_text(encoding='utf-8').split('### 통보(메일)', 1)[-1]
    names = (root / 'web/src/messages.operation.ts').read_text(encoding='utf-8')
    # The page about mail takes the same names from there instead of keeping a second list.
    assert 'overview.deliveryFailures' in (root / 'web/src/messages.notify.ts').read_text(encoding='utf-8')
    monkeypatch.setattr(alert_mail.mail_transport, 'settings', lambda: {'sender': address('sender')})
    origin = link_first(GIVEN, NUMBER)[0]
    for kind in kinds:
        assert kind in notice_body.ALERTS
        when = {'day': '2026-12-26'} if kind == 'drift_alert' else {'time': '2026-12-26T00:00:00Z'}
        body = {'type': kind, 'project': 'project', **when}
        assert notice_body.alert(body) == body
        title = alert_mail.TITLES[kind]
        assert title and title in manual and alert_mail.ACTIONS[kind], kind
        raw = alert_mail.compose(tmp_path / 'project' / 'v2', body, 1, [address('receiver')], origin)
        mail = message_from_bytes(raw, policy=policy.default)
        assert title in str(mail['Subject']) and alert_mail.ACTIONS[kind] in mail.get_content(), kind
        assert NUMBER + '/p/project/' in mail.get_content(), kind
        assert f"{kind}: '{title}'" in names, kind


def test_cpu_fallback_is_queued_once_per_change(tmp_path, monkeypatch):
    from backend.api.v2 import operations_status as status
    monkeypatch.setattr(status.store, "v2_dir", lambda project: tmp_path)
    monkeypatch.setattr(status, "status", lambda *a, **kw: dict(storageIssues=[], watches=[], lineKeys=[]))
    monkeypatch.setattr(status.alert_retries, "webhook_enabled", lambda db: True)
    monkeypatch.setattr(status.server_certificate, "alerts", lambda *a: {})
    with decision_records.connection(tmp_path) as db:
        db.execute("insert into mes.mail_route(id,recipients) values(1,'[]')")
    for at in ("first", "first", None, "second"):
        monkeypatch.setattr(status.inspection_device, "fallback", lambda: at and dict(since=at, message="CPU"))
        status.queue_alerts({"id": "p"})
    with decision_records.connection(tmp_path) as db:
        for table in ("outbox", "mail_outbox"):
            assert [json.loads(body)["time"] for body, in db.execute(
                f"select body from mes.{table} where json_extract(body,'$.type')='inspection_on_cpu' order by id"
            )] == ["first", "second"]
