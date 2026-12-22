"""두 번째 확인은 검토 화면에서 합니다. 도우미는 그 사진의 판정을 기록하지 않고, 첫 판정을 어디에서도 알리지 않습니다.

두 번째 확인을 맡은 사람이 등록된 모든 도구를 한 번씩 부릅니다. 첫 판정만 다른 두 상태에서 결과, 카드, 거절 문구, 제공자에게 넘긴
내용이 모두 같아야 합니다. 첫 판정이나 그 판정에 따라 움직이는 수가 하나라도 보이면 두 상태의 답이 달라집니다."""

import json
import re
import shutil
from pathlib import Path

import pytest

from backend.api.v2 import decision_records, store
from backend.assistant import decision_preview
from backend.tests.assistant_every_tool import Everything, call_every
from backend.tests.test_api_v2_prelabel import prelabel_project  # noqa: F401
from backend.tests.test_crosscheck_astra_round2_2026_12_22 import server  # noqa: F401
from backend.tests.test_review_pace_2026_12_20 import second_item
from backend.tests.test_team_assistant import session  # noqa: F401
from backend.tests.test_team_server import login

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
    it.client.post(f"{it.base}/inspections/{it.run}/photos/1/decision", json=dict(
        decision=verdict, revision=0, policyRevision=it.policy, visibleMs=900)).raise_for_status()


def hold_second(it):
    """The other person takes the second check of the photo, and stays signed in."""
    it.client.headers.update(login(it.client, "member"))
    item = second_item(it.client, it.base)
    assert item["blind"] and "decision" not in item
    it.client.post(it.base + "/review/actions", json=dict(item=item["id"], action="claim")).raise_for_status()
    return item["id"]


def verdict_calls(it, item):
    """Each way a tool has to give or take back a verdict on the photo that is held."""
    photo = dict(project_id=it.pid, jid=it.run, pid=1)
    region = dict(evidenceHash=it.region["regionDecisions"][0]["evidenceHash"])
    return [
        *(("review_inspection", dict(photo, body=dict(decision=v, revision=r, policyRevision=it.policy)))
          for v in ("OK", "NG") for r in (0, 1)),
        ("undo_inspection", dict(photo, revision=1, policyRevision=it.policy)),
        *(("review_region", dict(photo, index=0, body=dict(decision=v, **region))) for v in ("confirm", "dismiss")),
        *(("review_action", dict(project_id=it.pid, body=dict(item=item, action=a, **more))) for a, more in (
            ("agree", {}), ("disagree", {}), ("decide", dict(verdict="OK")), ("decide", dict(verdict="NG")))),
    ]


@pytest.mark.parametrize("role", ["manager", "inspector"])
def test_no_tool_tells_the_first_verdict_to_whoever_holds_the_second_check(  # noqa: F811
        session, prelabel_project, monkeypatch, tmp_path, role):
    """Part B (C4): what the assistant itself tells. No screen or document says that the second person cannot know."""
    it = Everything(session, prelabel_project, monkeypatch)
    it.client.put(it.base + "/access/assignment", json=dict(userId=it.member, role=role)).raise_for_status()
    it.client.put(it.base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    root, kept = Path(it.project["project_dir"]), tmp_path / "before-the-first-decision"
    shutil.copytree(root, kept)

    seen = {}
    for verdict in ("OK", "NG"):
        shutil.rmtree(root)
        shutil.copytree(kept, root, copy_function=shutil.copy)   # new times, so no cache answers for the other state
        decide_first(it, verdict)
        item = hold_second(it)
        it.upload()
        ledger = store.v2_dir(it.project)
        with decision_records.preview_connection(ledger) as db:
            before = db.execute("select id, body from mes.decisions order by id").fetchall()
        opinions = verdict_calls(it, item)
        outcomes = call_every(session, it.pid, [*opinions, *it.arguments()], handles=it.uploads.values())
        for label in list(outcomes)[:len(opinions)]:
            assert (outcomes[label].get("status"), outcomes[label].get("text")) == (409, decision_preview.SECOND), (
                label, outcomes[label])
        with decision_records.preview_connection(ledger) as db:
            assert db.execute("select id, body from mes.decisions order by id").fetchall() == before
        assert outcomes.keys() >= it.tools.keys() and len(outcomes) > 100
        row, = outcomes["inspection_results"]["result"]["items"]
        assert row.get("decision") is None, row
        seen[verdict] = {label: told(outcome) for label, outcome in outcomes.items()}

    differing = {label: (seen["OK"][label], seen["NG"][label]) for label in seen["OK"]
                 if seen["OK"][label] != seen["NG"][label]}
    assert not differing, {label: next((a[max(0, i - 80):i + 80], b[max(0, i - 80):i + 80]) for i in range(len(a) + 1)
                                       if a[:i + 1] != b[:i + 1]) for label, (a, b) in differing.items()}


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
    for label in labels[:len(refused)]:
        assert (outcomes[label].get("status"), outcomes[label].get("text")) == (422, decision_preview.UNPROVEN), (
            label, outcomes[label])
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
