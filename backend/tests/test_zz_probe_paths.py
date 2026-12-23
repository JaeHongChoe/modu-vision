"""Scratch probe: the minute loop's round is put into each pause of the preparation, instead of waiting for it."""
import inspect
import re

import pytest

from backend.api.v2 import live_copies
from backend.tests import test_crosscheck_paths as paths
from backend.tests.test_crosscheck_paths import watching  # noqa: F401
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse)

REAL = live_copies.retry_waiting
SOURCE = inspect.getsource(paths.test_a_region_decision_takes_an_earlier_versions_copy_of_a_rejected_photo_out_of_the_pass_folder)
MARKS = {"before the reject": "    # The earlier version: a person rejected",
         "after the reject": "    earlier_version(inspection.home(project)",
         "after the earlier version": "    assert copies() == {\"합격\": [\"a.png\"]} and returns(project) == []\n    region",
         "before the region's request": "    confirmed = api.put("}


@pytest.mark.parametrize("repaired", [True, False], ids=["with the line of 83aaaa34b", "without it"])
@pytest.mark.parametrize("place", [None, *MARKS])
def test_round(watching, monkeypatch, capsys, place, repaired):  # noqa: F811
    text = SOURCE
    if not repaired:
        text, n = re.subn(r"    monkeypatch\.setattr\(live_copies, \"retry_waiting\".*\n", "", text)
        assert n == 1
    if place:
        assert text.count(MARKS[place]) == 1
        text = text.replace(MARKS[place], "    ROUND(project)\n" + MARKS[place])

    def one_round(project):
        # What carried.follow_up does for a project each minute; the name is looked up as the loop looks it up.
        live_copies._retry_at.clear()
        live_copies._compare_at.clear()
        live_copies.retry_waiting(project)

    space = dict(vars(paths), ROUND=one_round)
    exec(compile(text, "probe", "exec"), space)
    test = space["test_a_region_decision_takes_an_earlier_versions_copy_of_a_rejected_photo_out_of_the_pass_folder"]
    try:
        test(watching, monkeypatch)
        word = "passed"
    except AssertionError as error:
        word = "FAILED " + str(error).replace("\n", " ")[:260]
    with capsys.disabled():
        print("\nPROBE paths", "repaired" if repaired else "earlier form", "| round:", place, "|", word)
