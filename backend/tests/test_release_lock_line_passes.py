"""Every line pass that an earlier version stored is a re-check while the line is closed, whoever gave it
(docs/rebuild/design-release-locks-2026-12-23.md, 10.1). An installation with line records does not open at all
(``test_release_lock_records.py``); this is the second line behind that: list, search, counts, CSV and notice. A report is
about the photos of an inspection and holds no line record."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from backend import release_gate
from backend.api.v2 import decision_records, store
from backend.tests.test_carried_decisions import trends
from backend.tests.test_crosscheck_paths import today, two_people  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: F401  (fixtures)
from backend.tests.test_one_verdict_at_every_exit import _csv
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

PASS, REVIEW = "합격", "재검"
STOP = dict(code="line_not_offered", message="이번 버전은 라인 연동을 제공하지 않습니다.")


@pytest.fixture
def earlier_version(monkeypatch):
    """The version that answered the line. What it returns starts this release as it ships."""
    def values(value):
        monkeypatch.setattr(release_gate, "LINE", value)
        monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", value)
    values(True)
    return lambda: values(False)


def says_the_release(row):
    assert (row["verdict"], row["recordedVerdict"], row["reasons"]) == (REVIEW, PASS, [STOP["code"]])
    assert [(detail["code"], detail["message"]) for detail in row["reasonDetails"]] == [tuple(STOP.values())]


def is_a_recheck_everywhere(api, base, project, decision):
    row, = [r for r in api.get(base + "/decisions").raise_for_status().json()["items"] if r["decisionId"] == decision]
    says_the_release(row)
    for verdict in (PASS, REVIEW, "불합격"):
        found = api.get(base + "/decision-search", params=dict(verdict=verdict)).raise_for_status().json()["items"]
        assert any(r["decisionId"] == decision for r in found) == (verdict == REVIEW), verdict
    filed = _csv(SimpleNamespace(api=api), base + "/decisions?format=csv", ("판정 번호", decision))
    assert filed["판정"] == REVIEW and any(STOP["message"] in (value or "") for value in filed.values())
    day, counted = trends(api, base), today(api, base)
    assert (day["passed"], day["pending"]) == (0, 1) and (counted["passed"], counted["waiting"]) == (0, 1)
    sent = decision_records._published(store.v2_dir(project), dict(decisionId=decision, verdict=PASS))
    assert (sent["verdict"], sent["reasons"]) == (REVIEW, [STOP["code"]])


def test_a_pass_of_one_person_stands_nowhere(earlier_version, two_people):  # noqa: F811
    """The second check was off when one person gave it, so no other condition holds it. It is turned on afterwards."""
    api, base, project, send, by, confirm, queued, stored = two_people
    check = lambda percent: api.put(base + "/review/settings", json={"secondCheckPercent": percent}).raise_for_status()  # noqa: E731
    check(0)
    decision = send("k-1")["decisionId"]
    assert confirm(decision, 0, "OK").json()["verdict"] == PASS
    before = stored(decision)
    earlier_version()
    is_a_recheck_everywhere(api, base, project, decision)
    check(100)
    is_a_recheck_everywhere(api, base, project, decision)
    with pytest.raises(AssertionError, match="line_not_offered"):   # the request sent again
        send("k-1")
    assert confirm(decision, 1, None).json()["code"] == "line_not_offered"
    assert stored(decision) == before


def test_a_pass_of_the_model_stands_nowhere(earlier_version, reviewers, line):  # noqa: F811
    api, _, base, project = reviewers
    earlier_version()
    refused = line[1]()
    assert (refused.status_code, refused.json()["code"], refused.json()["message"]) == (403, *STOP.values())
    row, = [r for r in api.get(base + "/decisions").raise_for_status().json()["items"] if r["decisionId"] == "line-pass"]
    says_the_release(row)
