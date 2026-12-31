"""A settings approval describes what will change and binds the save to the displayed values."""

from contextlib import contextmanager
from pathlib import Path

import pytest
from fastapi import HTTPException

from backend.api.v2 import photo_pages, second_check_raise, store
from backend.assistant.runtime import approval_target
from backend.tests.test_assistant_product_journeys import API, respond, session, start_journey, wait

pytest_plugins = ["backend.tests.test_team_server"]


CASES = {
    "field_settings": (
        "/review/field-settings",
        dict(fieldPendingHours=48, fieldAuditPercent=15, goodOnlyStartingMode="hold_until_verified"),
        # The "pass while unverified" start is refused for every model type, so the edit keeps the holding start.
        dict(fieldAuditPercent=97, goodOnlyStartingMode="hold_until_verified"),
        dict(fieldPendingHours=48, fieldAuditPercent=97, goodOnlyStartingMode="hold_until_verified"),
    ),
    "review_settings": (
        # C3 (adjusted by the worker): the check is off (0) or every pass (100); 88 is refused with 422.
        # AD-14: only the direction that makes a pass harder has a card.
        "/review/settings", dict(secondCheckPercent=0, secondCheckBlind=True, partCheckAllowed=False),
        dict(secondCheckPercent=100), dict(secondCheckPercent=100, secondCheckBlind=True, partCheckAllowed=False),
    ),
    "drift_thresholds": (
        "/drift/thresholds",
        dict(reviewRate=.07, passToFailRate=.005, inputRelativeChange=.81),
        dict(reviewRate=.001),
        dict(reviewRate=.001, passToFailRate=.005, inputRelativeChange=.81),
    ),
    "set_retention": (
        "/retention", dict(keepRecentModels=5), dict(keepRecentModels=0), dict(keepRecentModels=0)
    ),
}


@pytest.mark.parametrize("tool", CASES)
@pytest.mark.parametrize("when", ["approved", "waiting", "writing"])
def test_approval_binds_current_settings_and_effective_defaults(session, monkeypatch, tool, when, caplog):
    check_settings_approval(session, monkeypatch, tool, when, caplog=caplog)


def test_mask_change_alone_invalidates_the_approval_inside_the_write(session, monkeypatch):
    check_settings_approval(session, monkeypatch, "review_settings", "writing", change_mask=True)


def check_settings_approval(session, monkeypatch, tool, when, *, change_mask=False, caplog=None):
    _, client = session
    path, previous, requested, after = CASES[tool]
    pid = client.post(API, json={"name": "설정 대조"}).json()["id"]
    base = f"{API}/{pid}"

    def current():
        if tool == "drift_thresholds":
            return client.get(base + "/drift").json()["thresholds"]
        saved = client.get(base + path).json()
        return {key: saved[key] for key in previous}

    def save(data):
        body = data
        if tool == "drift_thresholds":
            revision = current()["revision"]
            body = dict(data, revision=revision)
            data = dict(data, revision=revision + 1)
        elif tool == "field_settings":
            body = dict(data, expected=current())  # going back to a smaller share is refused without the state that was read
        client.put(base + path, json=body).raise_for_status()
        assert current() == data
        return data

    initial = current()
    if change_mask:
        # The card explicitly keeps masking on. Only that setting changes after the last GET.
        requested = dict(requested, secondCheckBlind=True)
        initial = dict(previous, secondCheckBlind=False)
    previous = save(previous)
    if tool == "drift_thresholds":
        assert initial["revision"] == 0 and previous["revision"] == 1
        requested = dict(requested, revision=previous["revision"])
        after = dict(after, revision=previous["revision"] + 1)
    steps = [(tool, {"project_id": pid, "body": requested}), ("final", {"text": "설정을 확인하십시오."})]
    rid, scripted = start_journey(session, "프로젝트 설정을 바꾸십시오.", steps, project=pid)
    notice = wait(client, rid, "approval", "failed")["events"][-1]
    assert notice["tool"] == tool
    target = notice["target"]
    assert target["previousSettings"] == previous
    assert target["requestedSettings"] == requested
    assert target["nextSettings"] == after
    if tool == "field_settings":
        assert target["otherSamplePercent"] == 0
        assert target["sampleScope"] == "sorting"
    elif tool == "review_settings":
        assert target["otherSamplePercent"] == 5
        rows = {row["path"]: row for row in notice["writeValues"]["rows"]}
        assert rows["body.secondCheckBlind"]["label"] == "첫 확인자의 이름과 의견 표시 안 함"
        assert rows["body.secondCheckBlind"]["value"] == "사용"
    if tool == "drift_thresholds":
        assert target["defaultedThresholds"] == []
        for field in ("inputRelativeChange", "passToFailRate"):
            assert field not in target["requestedSettings"]
            assert target["nextSettings"][field] == previous[field]
    assert current() == previous
    writes = []
    if when == "waiting":
        initial = save(initial)
    elif when == "writing":
        # A second save wins the project lock after the assistant's last GET.
        if tool == "drift_thresholds":
            # The threshold route edits only the catalogue metadata.
            initial = dict(initial, revision=previous["revision"] + 1)
            module, method = photo_pages, "connection"
        else:
            module, method = store, "transaction"
        original = getattr(module, method)

        @contextmanager
        def late_change(project):
            if project["id"] == pid and not writes and store.check_before_update.get() is not None:
                writes.append(project["id"])
                with original_for_other_editor(project) as state:
                    if tool == "drift_thresholds":
                        state["driftThresholds"] = initial
                    else:
                        state.update(initial)
            with original(project) as state:
                yield state

        @contextmanager
        def original_for_other_editor(project):
            with store.project_lock(project):
                state = store.read_state(project)
                yield state
                store.write_state(project, state)

        monkeypatch.setattr(module, method, late_change)

    if caplog is not None:
        caplog.clear()
    respond(client, rid, "approval", notice, approve=True)
    if when == "approved":
        wait(client, rid, "done")
        if tool == "review_settings":
            # What follows from the change was carried out in the same request, and nothing of it failed.
            root = next(Path(session[0].state.core.state.project_dir).glob(f"*-{pid}"))
            kept = store.metadata(dict(id=pid, task="classification", project_dir=str(root)))[0]
            assert second_check_raise.FOLLOW not in kept
            assert not [record.getMessage() for record in caplog.records if record.levelname == "ERROR"]
        assert scripted.calls == [tool, "final"]
        assert current() == after
    else:
        failure = wait(client, rid, "failed", "done")["events"][-1]
        assert failure["tool"] == tool
        assert failure["status"] == 412 and failure["reason"] == "assistant_settings_changed"
        if change_mask:
            assert "첫 확인자의 이름과 의견 표시 안 함" in failure["text"]
        assert scripted.calls == [tool]
        assert writes == ([pid] if when == "writing" else [])
        assert current() == initial
        # The failed request must not block a direct, independent edit.
        save(previous)


def test_drift_rejects_an_old_revision_before_approval_and_keeps_the_revision_for_a_noop(session):
    _, client = session
    pid = client.post(API, json={"name": "변화 감지 확인"}).json()["id"]
    path = f"{API}/{pid}/drift"
    saved = client.put(path + "/thresholds", json={"revision": 0, "passToFailRate": .001})
    saved.raise_for_status()
    before = saved.json()
    assert before["revision"] == 1
    for revision in (0, 1):
        args = {"project_id": pid, "body": {"revision": revision, "passToFailRate": .001}}
        steps = [("drift_thresholds", args), ("final", {"text": "허용 범위를 확인했습니다."})]
        rid, scripted = start_journey(session, "변경률을 확인하십시오.", steps, project=pid)
        events = wait(client, rid, "failed", "approval")["events"]
        if revision == 0:
            assert all(event["type"] != "approval" for event in events)
            assert events[-1]["status"] == 412 and events[-1]["reason"] == "assistant_settings_changed"
            assert scripted.calls == ["drift_thresholds"]
        else:
            assert events[-1]["target"]["nextSettings"] == before
            respond(client, rid, "approval", events[-1], approve=True)
            assert wait(client, rid, "done", "failed")["state"] == "done"
            assert scripted.calls == ["drift_thresholds", "final"]
        assert client.get(path).json()["thresholds"] == before


@pytest.mark.parametrize("tool, body", [
    ("set_retention", {}),
    ("set_retention", {"keepRecentModels": -1}),
    ("set_retention", {"keepRecentModels": True}),
    ("review_settings", {"secondCheckPercent": "0"}),
    ("review_settings", {"secondCheckPercent": 101}),
    ("review_settings", {"secondCheckPercent": 10, "secondCheckBlind": None}),
    ("review_settings", {"secondCheckPercent": 10, "nextSettings": {}}),
    ("field_settings", {"fieldAuditPercent": 0, "goodOnlyStartingMode": "hold_until_verified"}),
    ("field_settings", {"fieldAuditPercent": 11, "goodOnlyStartingMode": "unknown"}),
    ("field_settings", {**CASES["field_settings"][2], "expected": {"fieldAuditPercent": 4}}),
    ("drift_thresholds", {}),
    ("drift_thresholds", {"revision": 0}),
    ("drift_thresholds", {"reviewRate": .01}),
    ("drift_thresholds", {"revision": True, "reviewRate": .01}),
    ("drift_thresholds", {"revision": 0, "passToFailRate": 1.1}),
    ("drift_thresholds", {"revision": 0, "inputRelativeChange": float("inf")}),
    ("drift_thresholds", {"revision": 0, "reviewRate": float("nan")}),
    ("drift_thresholds", {"revision": 0, "reviewRate": True}),
    ("drift_thresholds", {"revision": 0, "inputRelativeChange": 10**400}),
])
def test_settings_reject_ambiguous_values_before_showing_approval(tool, body):
    with pytest.raises(HTTPException) as err:
        approval_target(tool, {"project_id": "p", "body": body})
    assert err.value.status_code == 422


def test_explicit_null_disables_cleanup_and_is_not_a_missing_setting():
    assert approval_target("set_retention", {"project_id": "p", "body": {"keepRecentModels": None}}) == {
        "project_id": "p", "requestedSettings": {"keepRecentModels": None}
    }


@pytest.mark.parametrize("change,reason", [
    ({"expected": {"fieldAuditPercent": 85, "fieldPendingHours": 24, "goodOnlyStartingMode": "hold_until_verified"}},
     "assistant_settings_changed"),
    ({"fieldAuditPercent": 0}, "assistant_settings_incomplete"),
])
def test_false_preconditions_or_invalid_audit_prevent_approval(session, change, reason):
    _, client = session
    pid = client.post(API, json={"name": "설정 확인"}).json()["id"]
    path = f"{API}/{pid}/review/field-settings"
    before = client.get(path).json()
    args = {"project_id": pid, "body": {**before, "fieldAuditPercent": 45, **change}}
    rid, _ = start_journey(session, "표본 확인 비율을 바꾸십시오.", [("field_settings", args)], project=pid)
    events = wait(client, rid, "failed", "approval")["events"]
    assert all(event["type"] != "approval" for event in events)
    assert events[-1]["reason"] == reason and events[-1]["tool"] == "field_settings"
    assert client.get(path).json() == before
