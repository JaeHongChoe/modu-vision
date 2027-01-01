"""A save of settings that was made on an older state never undoes what another window protected in between (V53)."""
import pytest

from backend.api.v2 import store
from backend.tests.test_api_v2 import create, server  # noqa: F401
from backend.tests.test_operating_model import _project

REVIEW, FIELD = "/review/settings", "/review/field-settings"


@pytest.fixture
def windows(server):  # noqa: F811
    app, api = server
    pid = create(api, "두 창의 설정")
    return api, f"/api/v2/projects/{pid}", _project(app, pid)


def refused(answer, code):
    assert (answer.status_code, answer.json()["code"]) == (409, code), answer.text
    assert answer.json()["message"].startswith("다른 담당자가 기준을 변경했습니다.")


@pytest.mark.parametrize("sent", [
    dict(secondCheckPercent=0, secondCheckBlind=False),
    dict(secondCheckPercent=0, partCheckAllowed=False),
    dict(secondCheckPercent=0, secondCheckBlind=False, expected=dict(secondCheckPercent=0, secondCheckBlind=True)),
    dict(secondCheckPercent=0, secondCheckBlind=False, expected=dict(secondCheckBlind=True)),
    dict(secondCheckBlind=False, expected=dict(secondCheckPercent=0, secondCheckBlind=True, partCheckAllowed=True))])
def test_an_older_page_does_not_turn_the_second_person_off(windows, sent):
    api, base, project = windows
    assert api.get(base + REVIEW).json()["secondCheckPercent"] == 0                       # window 1 reads
    api.put(base + REVIEW, json=dict(secondCheckPercent=100)).raise_for_status()          # window 2 turns it on
    before = store.metadata(project)[0]
    refused(api.put(base + REVIEW, json=sent), "review_settings_changed")                 # window 1 saves another setting
    assert store.metadata(project)[0] == before   # nothing of the refused save is kept, and no record of it


def test_a_save_of_one_setting_leaves_the_others(windows):
    api, base, _ = windows
    api.put(base + REVIEW, json=dict(secondCheckPercent=100)).raise_for_status()
    now = api.put(base + REVIEW, json=dict(secondCheckBlind=False, expected=dict(secondCheckBlind=True)))
    assert now.json() == dict(secondCheckPercent=100, secondCheckBlind=False, partCheckAllowed=True)
    refused(api.put(base + REVIEW, json=dict(secondCheckBlind=True, expected=dict(secondCheckBlind=True))), "review_settings_changed")
    for body in ({}, dict(expected=dict(secondCheckPercent=100)), dict(secondCheckPercent=None)):
        assert api.put(base + REVIEW, json=body).status_code == 422, body


def test_who_saw_the_check_on_can_turn_it_off(windows):
    api, base, _ = windows
    for body in (dict(secondCheckPercent=0), dict(secondCheckPercent=0, secondCheckBlind=False, expected=dict(secondCheckPercent=100))):
        api.put(base + REVIEW, json=dict(secondCheckPercent=100)).raise_for_status()
        assert api.put(base + REVIEW, json=body).json()["secondCheckPercent"] == 0, body


def test_the_share_of_samples_is_not_lowered_by_an_older_page(windows):
    api, base, _ = windows
    old = api.get(base + FIELD).json()
    api.put(base + FIELD, json=dict(old, fieldAuditPercent=80, expected=old)).raise_for_status()
    for sent in (dict(old, fieldPendingHours=12), dict(old, fieldPendingHours=12, expected=old)):
        refused(api.put(base + FIELD, json=sent), "field_settings_changed")
    now = api.get(base + FIELD).json()
    assert now == dict(old, fieldAuditPercent=80)
    assert api.put(base + FIELD, json=dict(now, fieldAuditPercent=90)).is_success          # stricter needs no word of it
    lower = dict(old, expected=dict(now, fieldAuditPercent=90))
    assert api.put(base + FIELD, json=lower).json()["fieldAuditPercent"] == old["fieldAuditPercent"]
    # A model that starts to pass before a defect was seen is the other setting that this save guards.
    waiting = api.get(base + FIELD).json()
    if waiting["goodOnlyStartingMode"] == "hold_until_verified":
        answer = api.put(base + FIELD, json=dict(waiting, goodOnlyStartingMode="pass_while_unverified"))
        assert answer.status_code == 409
