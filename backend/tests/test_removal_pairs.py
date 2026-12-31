"""Removal in the shipped release when two ledger pages cannot be read."""
from itertools import combinations

import pytest

from backend.tests import test_crosscheck_notices_2026_12_30 as reading
from backend.tests import test_crosscheck_notices_sixth_2026_12_31 as sixth
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.test_crosscheck_notices_sixth_2026_12_31 import (  # noqa: F401
    at_rest, reviewers, session, stored_evaluation_pass, team,
)
from backend.tests.test_crosscheck_verdict import goodbad, held_pass, stand_in
from backend.tests.test_removal_ledger_pages import _remove


TABLES = ("hook", "hook_revision", "notice_pass_due", "notice_told", "decisions", "decision_revisions",
          "damaged_decisions", "outbox", "mail_outbox", "delivery_attempts", "alert_first_failure",
          "drift_fill", "photo_decisions", "line_words")


@pytest.mark.parametrize("route", ["page", "assistant"])
@pytest.mark.parametrize("receiver", ["off", "on"])
def test_two_unreadable_pages(at_rest, session, monkeypatch, route, receiver):  # noqa: F811
    app, api = session
    stand_in(monkeypatch, held_pass)
    make = reading._owed_with_receiver if receiver == "on" else reading.owed_without_receiver
    failures = []
    switches = deleted = 0
    for pair in combinations(TABLES, 2):
        _, base, project = goodbad(app.state.core, api, "삭제 확인")
        case = make(exits.Case((api, None, base, project), monkeypatch))
        for table in pair:
            reading._page(case, table)
        try:
            shown, refusal = _remove(case, session, route)
            if refusal:
                assert "해제" in refusal and case.root.exists(), refusal
                assert sixth._off(case) == 200
                switches += 1
                shown, refusal = _remove(case, session, route)
            assert not refusal and not case.root.exists(), refusal
            record = reading.recorded(case)
            words = [n["verdict"] for n in reading.told(case)]
            assert words in ([exits.PASS], [exits.PASS, exits.REJECT]), words
            if words == [exits.PASS]:
                for result in (shown, record):
                    assert case.id in result["correctionIds"] + result.get("unverifiedDecisionIds", [])
            deleted += 1
        except Exception as exc:
            failures.append((pair, str(exc)[:220]))
            print(route, receiver, failures[-1], flush=True)
    print(route, receiver, "removed", deleted, "after disconnect", switches, flush=True)
    assert not failures and deleted == 91, failures


@pytest.mark.parametrize("route", ["page", "assistant"])
def test_uncertain_pass_is_separate(at_rest, session, reviewers, monkeypatch, route):  # noqa: F811
    case = sixth._told(exits.Case(reviewers, monkeypatch), 9)
    sixth._leaf(case)
    preview = reading.seen_before(case)
    assert preview["undeliveredCorrections"] is None and not preview["correctionIds"]
    names = preview["unverifiedDecisionIds"]
    assert 0 < len(names) < 9 and "잘못된 합격" in preview["correctionMessage"]
    assert preview["holds"]["correctionSet"]
    shown, refusal = _remove(case, session, route)
    assert not refusal and not case.root.exists()
    assert names == shown["unverifiedDecisionIds"] == reading.recorded(case)["unverifiedDecisionIds"]


def test_settings_bind_the_readable_queue(at_rest, reviewers, monkeypatch):  # noqa: F811
    case = reading._owed_with_receiver(exits.Case(reviewers, monkeypatch))
    reading._page(case, "failed_alerts")
    state = sixth._settings(case).raise_for_status()
    assert state.json()["failedCount"] is None
    records = sixth.decision_records
    headers = {key: state.headers[key] for key in (records.HOOK_REVISION, records.QUEUE_REVISION)}
    with records.connection(case.receiver.directory) as db:
        db.execute("insert into mes.outbox(body) values(?)", ('{"type":"test"}',))
    response = case.api.put(case.base + "/decision-webhook", headers=headers, json={"url": None})
    assert response.status_code == 412 and response.json()["code"] == "delivery_queue_changed"
    assert sixth._settings(case, url=None).status_code == 200


def test_preview_releases_project_and_approval_counts_once(at_rest, reviewers, monkeypatch):  # noqa: F811
    """A decision really saves while the dialog is reading. The approval notices it."""
    import threading
    from concurrent.futures import ThreadPoolExecutor
    from backend.api.v2 import project_removal
    case = sixth._told(exits.Case(reviewers, monkeypatch), 2)
    assert sixth._off(case) == 200
    opened, go = threading.Event(), threading.Event()
    count = project_removal._open_work
    scans = []

    def held(*args):
        scans.append(True)
        if len(scans) == 1:
            opened.set()
            assert go.wait(60)
        return count(*args)

    monkeypatch.setattr(project_removal, "_open_work", held)
    with ThreadPoolExecutor(max_workers=2) as pool:
        preview = pool.submit(reading.seen_before, case)
        try:
            assert opened.wait(30)
            pool.submit(case.say, 1, "NG").result(30)
        finally:
            go.set()
        seen = preview.result()
    assert reading._confirmed(case, seen).status_code == 409
    current = reading.seen_before(case)
    scans.clear()
    reading._confirmed(case, current).raise_for_status()
    assert len(scans) == 1
