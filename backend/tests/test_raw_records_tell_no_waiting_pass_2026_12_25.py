"""The raw records of ``GET /decisions``: a person who must not know that a pass waits reads the record of a waiting pass like
the one of a photo nobody decided, key by key (``decision_records.decision_response``)."""
import json

import pytest

from backend.api.v2 import line_originals
from backend.tests.test_api_v2 import png, server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_lineorig_2026_12_22 import member_of
from backend.tests.test_line_originals import fresh, line  # noqa: F401  (fixtures)
from backend.tests.test_open_totals_2026_12_23 import three  # noqa: F401  (fixture)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("opened_release")

KEYS = ("humanVerdict", "carriedDecision", "initialVerdict")
MISSING = object()


def records(api, base, form):
    """Every record as it is sent, by its number."""
    answer = api.get(base + "/decisions", params=dict(format=form)).raise_for_status()
    rows = answer.json()["items"] if form == "json" else [json.loads(text) for text in answer.text.splitlines()]
    return {row["decisionId"]: row for row in rows}


def of_a_photo(three, form):  # noqa: F811
    """The same photo, before and after the first person passed it."""
    api, base, run, by, first, _ = three
    by("member", "inspector")
    identifier = run.rsplit("/", 1)[1] + "-1"
    nobody = records(api, base, form)[identifier]
    first(1, "OK")
    known = records(api, base, form)[identifier]
    by("member")
    return nobody, records(api, base, form)[identifier], known


def of_a_line(line, team, form):  # noqa: F811
    item = line.send(png(66))
    assert line_originals.drain()
    line.api.put(line.base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    member = member_of(line, team, "inspector")
    nobody = records(member, line.base, form)[item["decisionId"]]
    assert line.decide(item, "OK").status_code == 200
    return nobody, records(member, line.base, form)[item["decisionId"]], records(line.api, line.base, form)[item["decisionId"]]


@pytest.fixture
def told(request):
    """What the second person reads of a photo nobody decided and of the same photo with a waiting pass, and what the first reads."""
    source, form = request.param
    return (of_a_photo(request.getfixturevalue("three"), form) if source == "photo"
            else of_a_line(request.getfixturevalue("line"), request.getfixturevalue("team"), form))


SOURCES = pytest.mark.parametrize("told", [(source, form) for source in ("photo", "line") for form in ("json", "jsonl")],
                                  indirect=True, ids=lambda case: "-".join(case))


@SOURCES
@pytest.mark.parametrize("key", KEYS)
def test_the_key_is_as_on_a_record_nobody_decided(told, key):
    nobody, waits, known = told
    assert [entry["actor"] for entry in known["overrideHistory"]] == ["admin"] and nobody["verdict"] == waits["verdict"] == "재검"
    assert waits.get(key, MISSING) == nobody.get(key, MISSING)


@SOURCES
def test_nothing_else_in_the_record_tells_it(told):
    nobody, waits, _ = told
    assert waits == nobody and list(waits) == list(nobody)
