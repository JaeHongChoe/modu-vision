"""The good label is not taken away while a stored result is unread under it: a miss under a good label is found only
while that label is in force."""
import errno

from backend.tests.test_api_v2 import seen
import pytest

from backend.api.v2 import missed_evidence, store
from backend.api.v2.display_names import model_reference
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_assistant_project_changes import decide, launch
from backend.tests.test_good_label_waiting_2026_12_24 import make_good, waits
from backend.tests.test_label_requests import missed  # noqa: F401
from backend.tests.test_misses_before_good_label_2026_12_24 import (  # noqa: F401
    as_an_earlier_version_left_it, recorded, relabel, sorted_first,
)
from backend.tests.test_team_assistant import wait
from backend.tests.test_team_server import login, team  # noqa: F401

RUNNING = ("저장된 모델 평가에서 놓친 불량을 다시 확인하고 있습니다. 확인이 끝날 때까지 양품 이름표 지정을 해제할 수 없습니다. "
           "잠시 뒤 다시 시도하십시오.")


def failed(project, *models):
    first = models[0]
    name = model_reference(project, first, entry=store.job_entry(project, first))
    more = f" 외 {len(models) - 1}개" if len(models) > 1 else ""
    return (f"모델 ‘{name}’({first}){more}의 저장된 평가를 읽지 못해 놓친 불량을 확인하지 못했습니다. 확인하기 전에는 양품 이름표 "
            "지정을 해제할 수 없습니다. 잠시 뒤 다시 시도하십시오. 같은 문제가 계속되면 서버 관리자에게 문의하십시오.")


def refused(reply, message):
    assert (reply.status_code, reply.json()["code"], reply.json()["message"]) == (409, "good_label_unread", message)


def unreadable(monkeypatch, *models):
    """The results of these models cannot be read for a reason that is not in them."""
    real = missed_evidence._found

    def found(project, model_id, *rest):
        if model_id in models:
            raise RuntimeError("the reading failed")
        return real(project, model_id, *rest)

    monkeypatch.setattr(missed_evidence, "_found", found)


def settings(s):
    body = s.client.get(s.base).json()
    return body["name"], body["normalLabel"]


def gone_with_its_misses(s):
    """The good label goes, the miss under it is in the record, and the choice of NG names both misses."""
    make_good(s.client, s.base, None).raise_for_status()
    assert settings(s)[1] is None and recorded(s.project) == [s.defect]
    waits(make_good(s.client, s.base, "NG"), 0, 2)


def test_the_good_label_stays_while_a_result_cannot_be_read(sorted_first, monkeypatch):  # noqa: F811
    s = sorted_first
    as_an_earlier_version_left_it(s)
    before = settings(s)
    assert before[1] == "OK"
    for models in (("model", "sorter"), ("sorter",)):  # The first one is read as soon as it can be.
        with monkeypatch.context() as patch:
            unreadable(patch, *models)
            reply = make_good(s.client, s.base, None)
            refused(reply, failed(s.project, *models))
            assert reply.json()["details"] == dict(modelIds=list(models))
            refused(s.client.patch(s.base, headers=seen(s.client, s.base), json=dict(name="다른 이름", normalLabel=None)), failed(s.project, *models))
        assert settings(s) == before and recorded(s.project) == []
    gone_with_its_misses(s)


def test_the_good_label_stays_while_the_results_are_read_after_an_update(sorted_first):  # noqa: F811
    s = sorted_first
    as_an_earlier_version_left_it(s)
    missed_evidence.refresh_at_start(s.project)
    assert missed_evidence.reading(s.project)
    before = settings(s)
    for body in (dict(normalLabel=None), dict(name="다른 이름", normalLabel=None)):
        refused(s.client.patch(s.base, headers=seen(s.client, s.base), json=body), RUNNING)
    assert settings(s) == before and recorded(s.project) == []
    missed_evidence.start_reading(getattr(s.app.state, "core", s.app)).join(30)
    gone_with_its_misses(s)


def test_a_good_label_with_everything_read_goes_at_once(sorted_first, monkeypatch):  # noqa: F811
    s = sorted_first
    make_good(s.client, s.base, "OK").raise_for_status()
    unreadable(monkeypatch, "model", "sorter")  # Nothing is read again.
    make_good(s.client, s.base, None).raise_for_status()
    make_good(s.client, s.base, None).raise_for_status()
    assert settings(s)[1] is None and recorded(s.project) == [s.defect]


@pytest.mark.parametrize("way", ["cannot be read", "is being read"])
def test_an_empty_good_label_is_not_deleted_before_that_either(sorted_first, monkeypatch, way):  # noqa: F811
    s = sorted_first
    s.client.post(s.base + "/labels", json=dict(name="정상")).raise_for_status()
    as_an_earlier_version_left_it(s, "정상")
    delete = lambda: s.client.delete(s.base + "/labels", params=dict(label="정상"))  # noqa: E731
    if way == "is being read":
        missed_evidence.refresh_at_start(s.project)
        refused(delete(), RUNNING)
    else:
        with monkeypatch.context() as patch:
            unreadable(patch, "sorter")
            refused(delete(), failed(s.project, "sorter"))
    state = store.read_state(s.project)
    assert store.normal_label(state) == "정상" and "정상" in store.all_labels(state)
    if way == "is being read":
        missed_evidence.start_reading(getattr(s.app.state, "core", s.app)).join(30)
    delete().raise_for_status()
    state = store.read_state(s.project)
    assert store.normal_label(state) is None and "정상" not in store.all_labels(state)


def test_a_card_of_the_assistant_does_not_clear_it_and_shows_why(sorted_first, monkeypatch):  # noqa: F811
    s = sorted_first
    as_an_earlier_version_left_it(s)
    real, started = missed_evidence.start_reading, []
    monkeypatch.setattr(missed_evidence, "start_reading", started.append)
    with s.client as client:
        client.headers.update(login(client, "admin"))
        assert missed_evidence.reading(s.project)
        pid = s.base.rsplit("/", 1)[-1]
        ended = decide(client, launch(s.app, client, pid, {"normalLabel": None}))
        last = ended["events"][-1]
        assert (ended["state"], last["status"], last["reason"], last["text"]) == (
            "failed", 409, "assistant_good_label_unread", RUNNING)
        assert settings(s)[1] == "OK" and recorded(s.project) == []
        real(started[0]).join(30)
        rid = launch(s.app, client, pid, {"normalLabel": None})
        wait(client, rid, "approval")
        assert decide(client, rid)["state"] == "done"
        assert settings(s)[1] is None and recorded(s.project) == [s.defect]


def test_whoever_needs_a_result_that_cannot_be_read_is_told_which_one(sorted_first, monkeypatch):  # noqa: F811
    """A save, a choice of the good label and a list are refused with one sentence, and nothing is written."""
    s = sorted_first
    as_an_earlier_version_left_it(s)
    before = store.read_state(s.project)
    with monkeypatch.context() as patch:
        unreadable(patch, "sorter")
        name = model_reference(s.project, "sorter", entry=store.job_entry(s.project, "sorter"))
        for reply in (relabel(s.client, s.base, s.good, "NG"), make_good(s.client, s.base, "NG")):
            assert (reply.status_code, reply.json()["code"], reply.json()["message"]) == (
                503, "missed_results_unreadable",
                f"모델 ‘{name}’(sorter)의 저장된 평가를 읽지 못해 놓친 불량을 확인하지 못했습니다. 확인하기 전에는 작업을 마칠 수 "
                "없습니다. 잠시 뒤 다시 시도하십시오. 같은 문제가 계속되면 서버 관리자에게 문의하십시오.")
            assert reply.json()["details"] == dict(modelIds=["sorter"])
        # A full disk keeps its own answer.
        patch.setattr(missed_evidence, "_found", lambda *a: (_ for _ in ()).throw(OSError(errno.ENOSPC, "full")))
        assert relabel(s.client, s.base, s.good, "NG").status_code == 507
    after = store.read_state(s.project)
    assert (after["photos"], after["normal_label"]) == (before["photos"], before["normal_label"])
    relabel(s.client, s.base, s.good, "NG").raise_for_status()
    assert recorded(s.project) == [s.defect]
