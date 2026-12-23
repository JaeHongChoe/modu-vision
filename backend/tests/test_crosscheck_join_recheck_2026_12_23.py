"""Checks adjacent to the joined verdict fixes. Only the final comparison can xfail."""
from types import SimpleNamespace

from backend.api.v2 import live_copies
from backend.tests.test_carried_decisions import ledger, photo
from backend.tests.test_copy_folders_follow_2026_12_23 import floor  # noqa: F401
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import finding, first_pass, percent
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart, receipt
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import check, reviewers  # noqa: F401
from backend.tests.test_notice_follow_2026_12_23 import drain
from backend.tests.test_record_recovery_2026_12_23 import answer, key, lose, pair
from backend.tests.test_team_server import team  # noqa: F401
from backend.tests.test_waiting_pass_outputs_2026_12_22 import Receiver


def test_all_three_rows_absent(reviewers):
    api, _, base, project = reviewers
    first, second = pair(reviewers)
    assert ledger(api, base)[key(first)]["verdict"] == "불합격"
    lose(project, key(first), index=True, facts=True)
    _restart(project)
    assert photo(api, first)["decision"] == "NG"
    answer(api, second, "OK").raise_for_status()
    current = photo(api, second)["decision"], ledger(api, base)[key(second)]["verdict"]
    check("합격" not in current and "OK" not in current, current)


def test_deleted_run_in_preview(floor):
    part = floor.copied("sorted")
    floor.say(part, "OK")
    floor.check(part, "합격")
    floor.api.post(part.run + "/archive", json={}).raise_for_status()
    floor.api.delete(part.run).raise_for_status()
    assert floor.files(part.run) == [(1, "합격")]
    preview = floor.preview()
    percent(floor.api, floor.base, 100)
    live_copies.settle(floor.project, wait=None, join=True)
    assert floor.files(part.run) == [(1, "재검")]
    check(preview == 1, preview)


def test_missing_file_while_running(reviewers):
    api, _, base, project = reviewers
    run, _ = first_pass(api, base)
    assert ledger(api, base)[key(run)]["verdict"] == "합격"
    path = receipt(project, run)
    original = path.with_suffix(".saved")
    path.rename(original)
    try:
        path.write_bytes(b"incomplete")
        current = ledger(api, base)[key(run)]["verdict"]
    finally:
        path.unlink()
        original.rename(path)
    check(current != "합격", current)


def test_deleted_run_notice_preview(reviewers, monkeypatch):
    api, _, base, project = reviewers
    case = SimpleNamespace(receiver=Receiver(monkeypatch, project))
    run, _ = first_pass(api, base)
    drain(case)
    assert case.receiver.verdicts(run)[-1:] == ["합격"]
    api.post(run + "/archive", json={}).raise_for_status()
    api.delete(run).raise_for_status()
    drain(case)
    assert ledger(api, base)[key(run)]["verdict"] == "합격"
    preview = api.get(base + "/review/settings/raise?percent=100").raise_for_status().json()
    before = len(case.receiver.verdicts(run))
    percent(api, base, 100)
    drain(case)
    assert ledger(api, base)[key(run)]["verdict"] == "재검"
    actual = case.receiver.verdicts(run)[before:]
    check(preview["notices"] == 1 and actual == ["재검"], (preview, actual))
