"""Two distinct physical parts after the line counter has restarted."""
from datetime import datetime, timezone

import pytest

sheets = pytest.importorskip("backend.api.v2.evaluation_sheets")


class Unsafe(AssertionError):
    pass


def receipt(day, number):
    return dict(decisionId=str(day), source="api", partId=number, photoHash=str(day) * 64,
                arrived=datetime(2026, 1, day, tzinfo=timezone.utc), history=[dict(decision="NG")],
                verdict="불합격", humanVerdict="NG", modelVerdict="OK", modelWouldPass=True,
                state="NG", person="NG", now="불합격", held=None)  # what read_records says of a confirmed reject


def test_number_reuse_counts_both_misses():
    first, second = receipt(1, "7"), receipt(4, "8")
    rows, _ = sheets.classify([first, second], [], set(), set(), {})
    assert len({r["unit"] for r in rows}) == 2
    second["partId"] = "7"
    rows, tally = sheets.classify([first, second], [], set(), set(), {})
    assert tally["defect"] == 2 and all(row["passCandidate"] for row in rows)
    if len({row["unit"] for row in rows}) == 1:
        raise Unsafe("불량 두 장, 놓친 부품 한 개")


def test_reuse_before_fixed_preserves_a_separate_exclusion():
    first, second = receipt(1, "7"), receipt(4, "7")
    rows, tally = sheets.classify([second], [first], set(), set(), {})
    assert tally["before_fixed"] == 1 and rows[0]["passCandidate"]
    assert rows[0]["numbered"]
