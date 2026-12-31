"""One name for each number of evaluation photos that go to a person, the same on the server and on the pages (V37, V38, V40)."""
import json
import re
from pathlib import Path

import pytest

from backend.api.v2 import review_counts

API = Path(review_counts.__file__).parent
SHARED = json.loads((Path(__file__).parent / "fixtures" / "review_count_names.json").read_text(encoding="utf-8"))


def test_the_three_names_are_those_of_the_pages():
    """web/src/domain/reviewNames.test.ts reads the same file."""
    assert review_counts.NAMES == SHARED["names"]
    assert len(set(SHARED["names"].values())) == 4


@pytest.mark.parametrize("case", SHARED["cases"], ids=lambda case: case["says"])
def test_the_same_numbers_give_the_same_phrase(case):
    assert review_counts.work_text({key: case[key] for key in ("review", "own", "held")}) == case["says"]


def test_a_total_is_never_called_a_re_check():
    names = review_counts.NAMES
    for work in SHARED["cases"]:
        rows = dict(review_counts.work_rows(work))
        if names["all"] in rows:
            assert rows[names["all"]] == work["review"] and rows[names["own"]] == work["own"]
        else:
            assert rows == {names["own"]: work["review"]} and work["held"] == 0


def test_an_evaluation_from_before_the_parts_tells_only_the_total():
    """The ledger of an upgraded server can hold it: until 2026-12-29 an evaluation made again kept ``review`` alone."""
    old = dict(total=8, review=7, missed=1, goods=5, defects=3)
    work = review_counts.evaluation_work(old, held=False)
    assert work == dict(review=7, own=None, held=None)
    assert review_counts.work_text(work) == "사람이 확인할 사진 7장"
    assert dict(review_counts.work_rows(work)) == {"사람이 확인할 사진": 7, "재검": None, "보류한 합격 후보": None}


# A number beside 재검 in what the server writes about an evaluation. What an inspection counted has its own names
# (``inspected``), and a sorting model passes nothing: its 재검 is its own.
BESIDE = re.compile(r"재검 \{|[\[(]\s*[\"']재검[\"']\s*,(?!\s*[\"'])|평가 재검률|평가 사진의 재검")
LISTED = {
    "report_cover.py": ["재검 {"],      # 자동 판정 재검: photos of an inspection
    "report_sorting.py": ["재검 {", '("재검",'],   # an inspection that sorts, and the bar of a sorting evaluation
}


def test_no_report_builds_the_name_or_the_sentence_itself():
    found = {}
    for path in sorted([*API.glob("report_*.py"), API / "model_use.py", API / "model_binding.py", API / "inspection_region.py",
                        API / "routing_forecast.py", API / "pass_progress.py"]):
        hits = [hit.group(0) for hit in BESIDE.finditer(path.read_text(encoding="utf-8"))]
        if hits:
            found[path.name] = hits
    assert found == LISTED
