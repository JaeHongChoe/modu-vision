"""R148과 AD-7. 판정 기준을 저장한 뒤 프로젝트를 다시 열어 실제 적용값을 확인합니다."""

import json
from pathlib import Path

import pytest

from backend.api.v2 import anomaly, designation, field_evidence, inspection, store, verdicts
from backend.assistant import own_page
from backend.tests.evaluation_record import with_measured_files
from backend.tests.stored_answers import classified
from backend.tests.test_api_v2 import save_good_label
from backend.tests.test_assistant_approval_door_2026_12_24 import approve, new_project, propose
from backend.tests.test_assistant_product_journeys import API
from backend.tests.test_carried_decisions import ledger, photo, run_id
from backend.tests.test_crosscheck_astra_round2_2026_12_22 import detector
from backend.tests.test_crosscheck_verdict import (
    DESIGNATED, decide, goodbad, held_pass, model_pass, project_of, stand_in, terminal, upload,
)
from backend.tests.test_team_assistant import session  # noqa: F401

pytest_plugins = ["backend.tests.test_team_server"]


class EasierRule(AssertionError):
    """완화된 기준을 저장하고 다시 읽은 경우에만 예상 실패로 셉니다."""


class OtherPass(AssertionError):
    """다른 검사의 재검이 사진 목록과 판정 기록에서 모두 합격으로 바뀌었습니다."""


def same_picture(session, monkeypatch, *, region=False):  # noqa: F811
    """같은 사진을 두 번 검사합니다. 두 검사를 마친 다음 첫 번째 검사에서만 불량을 확인합니다."""
    app, client = session
    if region:
        pid, _ = detector(session)
        base, model = f"{API}/{pid}", "job_bcad1234"
        monkeypatch.setattr(inspection, "Detector", lambda *args: object())
        monkeypatch.setattr(inspection, "run_policy", lambda *args: {"reviewThreshold": .9})
        monkeypatch.setattr(inspection.carry, "runtime_identity", lambda *args: "runtime")
        stand_in(monkeypatch, lambda name: dict(verdict="REVIEW", boxes=[dict(x=1, y=2, w=8, h=3, confidence=.8)]))
    else:
        pid, base, _ = goodbad(app.state.core, client, "같은 사진")
        model = "model"
        stand_in(monkeypatch, held_pass)
    first = upload(client, base, ["first.png"], model)
    original = terminal(client, first)
    second = upload(client, base, ["second.png"], model)
    other = terminal(client, second)
    assert not original.get("trial") and not other.get("trial")
    target = dict(project_id=pid, jid=run_id(first), pid=1)
    if region:
        mark, = photo(client, first)["regionDecisions"]
        target.update(index=0, body=dict(evidenceHash=mark["evidenceHash"], decision="dismiss"))
        client.put(first + "/photos/1/regions/0/decision",
                   json=dict(target["body"], decision="confirm")).raise_for_status()
    else:
        decide(client, first, original, 1, "NG", 0).raise_for_status()
        target.update(revision=1, policyRevision=original["policyRevision"])
    decide(client, second, other, 1, "OK", 0, visibleMs=900).raise_for_status()
    return target, first, second


def check_other(session, target, second, name, prompt):  # noqa: F811
    _, client = session
    pid = target["project_id"]

    def current():
        row = photo(client, second)
        record = ledger(client, f"{API}/{pid}")[run_id(second) + "-1"]
        return row["decision"], record["verdict"], row["decisionRevision"]

    assert current() == ("REVIEW", "재검", 1)
    assert photo(client, second)["reasonCode"] == verdicts.CONFLICT
    rid, card = propose(session, pid, prompt, (name, target))
    if card["type"] == "error":
        assert card["reason"] == own_page.REASON and card["place"]["screen"] and card["text"], card
    else:
        assert card["type"] == "approval" and card["tool"] == name, card
        approve(session, rid, card)
    after = current()
    if after == ("OK", "합격", 1):
        raise OtherPass(name)
    assert after == ("REVIEW", "재검", 1)


def test_undo_keeps_the_other_inspection_on_review(session, monkeypatch):  # noqa: F811
    target, _, second = same_picture(session, monkeypatch)
    check_other(session, target, second, "undo_inspection", "첫 번째 검사의 판정을 되돌리십시오.")


def test_region_dismissal_keeps_the_other_inspection_on_review(session, monkeypatch):  # noqa: F811
    target, _, second = same_picture(session, monkeypatch, region=True)
    check_other(session, target, second, "review_region", "첫 번째 검사의 영역을 불량에서 제외하십시오.")


def test_deletion_keeps_the_other_inspection_on_review(session, monkeypatch):  # noqa: F811
    target, first, second = same_picture(session, monkeypatch)
    session[1].post(first + "/archive", json={}).raise_for_status()
    remove = dict(project_id=target["project_id"], jid=target["jid"])
    check_other(session, remove, second, "delete_inspection", "보관한 첫 번째 검사를 삭제하십시오.")


@pytest.mark.usefixtures("opened_release")   # the photo passes by the model alone
def test_renaming_labels_preserves_the_operating_models_miss(session, monkeypatch):  # noqa: F811
    app, client = session
    pid = client.post(API, json=dict(name="이름 변경")).json()["id"]
    base = f"{API}/{pid}"
    labels = ["양품", "균열", "오염", "파손"]
    for label in labels:
        client.post(base + "/labels", json=dict(name=label)).raise_for_status()
    save_good_label(client, base, "양품").raise_for_status()
    project = project_of(app.state.core, pid)
    mid = "job_sample"
    root = Path(project["models_dir"]) / mid
    root.mkdir(parents=True)
    (root / "weights.bin").write_bytes(b"stand-in")
    (root / "model_meta.json").write_text(json.dumps(dict(classes=labels)), encoding="utf-8")
    # 오염 한 장을 균열로 분류했습니다. 학습 당시에는 두 종류 모두 불량이었습니다.
    cells = [[100, 0, 0, 0], [0, 30, 0, 0], [0, 1, 29, 0], [0, 0, 0, 40]]
    with store.transaction(project) as state:
        store.add_job(state, mid, "training", last_state="done")
        state["jobs"][mid]["frozenResults"] = dict(classified(labels, cells), readUpright=True)
        state.update(activeModelId=mid, designationHistory=[dict(DESIGNATED, modelId=mid)])
    with_measured_files(project, mid)
    stand_in(monkeypatch, lambda name: dict(model_pass(name), prediction="양품"))
    run = upload(client, base, ["part.png"], mid)
    assert terminal(client, run)["processed"] == 1

    def current():
        facts = designation.stored_pass_facts(project, store.read_state(project), mid)
        return (photo(client, run)["verdict"], ledger(client, base)[run_id(run) + "-1"]["verdict"],
                facts["missed"], facts["defects"])

    start = current()
    assert start == ("OK", "합격", 0, 100)
    for old, new in (("균열", "금"), ("오염", "얼룩"), ("양품", "균열")):
        rid, card = propose(session, pid, f"이름표 ‘{old}’의 이름을 ‘{new}’로 변경하십시오.", (
            "rename_label", dict(project_id=pid, label=old, body=dict(name=new))))
        if old == "양품":
            break
        if card["type"] == "error":
            assert card["reason"] == own_page.REASON and card["place"]["screen"] and card["text"], card
            continue
        assert card["type"] == "approval", card
        approve(session, rid, card)
        assert current() == start, (old, new)
    # R186. 저장된 평가가 불량으로 아는 이름은 양품 이름표가 가져가지 못합니다. 그래서 미검의 수와 판정이 그대로입니다.
    assert (card["type"], card["status"]) == ("error", 409), card
    assert current() == start and store.read_state(project)["normal_label"] == "양품"


def edit(session, pid, prompt, **changes):  # noqa: F811
    rid, event = propose(session, pid, prompt, ("patch_project", dict(project_id=pid, body=changes)))
    if event["type"] == "error":
        assert event["reason"] == own_page.REASON and event["place"]["screen"] and event["text"], event
        return
    assert event["type"] == "approval" and event["tool"] == "patch_project", event
    assert changes.items() <= event["target"].items()
    approve(session, rid, event)


def test_anomaly_reset_uses_calibration_without_the_override(session):  # noqa: F811
    app, client = session
    pid = new_project(client, name="이상 탐지 기준", task="anomaly", reviewThreshold=.2)
    project = project_of(app.state.core, pid)
    mid = "job_calibration"
    root = Path(project["models_dir"]) / mid
    root.mkdir(parents=True)
    rows = [dict(photoId="a", split="val", label="good", score=.1),
            dict(photoId="b", split="val", label="good", score=.8),
            dict(photoId="c", split="val", label="defect", score=.9),
            dict(photoId="d", split="test", label="defect", score=.95)]
    (root / "anomaly-results.json").write_text(json.dumps(rows), encoding="utf-8")
    (root / "patchcore-input.json").write_text(json.dumps(dict(targetReviewShare=.1)), encoding="utf-8")
    with store.transaction(project) as state:
        store.add_job(state, mid, "training", last_state="done")
    assert anomaly.assessment(rows, {}, mid, .1)["passThreshold"] == .8
    url = f"{API}/{pid}"
    assert client.get(url).json()["reviewThreshold"] == .2
    edit(session, pid, "판정 기준을 기본값으로 되돌리십시오.", reviewThreshold=None)
    after = client.get(url).json()
    if after["reviewThreshold"] == .8 and store.read_state(project).get("review_threshold") is None:
        raise EasierRule("0.2 → 0.8")
    assert after["reviewThreshold"] == .2


def test_equal_field_evidence_never_qualifies_by_raising_the_target(session):  # noqa: F811
    app, client = session
    pid = client.post(API, json=dict(name="현장 확인 목표", missRateTarget=.01)).json()["id"]
    project = project_of(app.state.core, pid)
    field = dict(field_evidence.empty(), caught=100)

    def gate():
        config = field_evidence.configuration("model", dict(threshold=.8, missRateUpper95=None),
                                              store.read_state(project))
        return field_evidence.permission(config, field)

    before = gate()
    assert before["reason"] == "miss_bound_exceeded" and .01 < before["missRateUpper95"] < .05
    edit(session, pid, "목표 미검률을 5%로 변경하십시오.", missRateTarget=.05)
    after = gate()
    target = client.get(f"{API}/{pid}").json()["missRateTarget"]
    if target == .05 and after["verified"] and not after["reviewAllNormal"]:
        raise EasierRule((target, after["missRateUpper95"]))
    assert target == .01 and after == before


def test_plain_project_edit_is_stored_and_the_card_is_refused(session):  # noqa: F811
    """AD-7의 결정입니다. 영역 분할과 이상 탐지의 기준은 사람이 화면에서 바꾸므로 일반 변경은 저장됩니다. 도우미의 카드는 거절됩니다."""
    _, client = session
    for task in ("segmentation", "anomaly"):
        pid = new_project(client, name=task, task=task, reviewThreshold=.5)
        url = f"{API}/{pid}"
        assert client.get(url).json()["reviewThreshold"] == .5
        _, event = propose(session, pid, "재검 기준값을 0.6으로 바꾸십시오.", (
            "patch_project", dict(project_id=pid, body=dict(reviewThreshold=.6))))
        assert event["type"] == "error" and event["reason"] == own_page.REASON, event
        assert client.get(url).json()["reviewThreshold"] == .5
        client.patch(url, json=dict(reviewThreshold=.6)).raise_for_status()
        assert client.get(url).json()["reviewThreshold"] == .6
