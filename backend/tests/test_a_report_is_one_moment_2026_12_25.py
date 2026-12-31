"""A stored report is one moment: when anything that decides its passes changed while it was written, the files of the
model among it, it is written again, three times in all, and then none is stored."""
import time

import pytest

from backend.api.v2 import model_binding, report_tables, reports
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_one_verdict_at_every_exit import reviewers, stored_evaluation_pass, team  # noqa: F401

pytestmark = pytest.mark.usefixtures("opened_release")


def judged(case, count):
    exits.stand._STORED_EVALUATION_PASSES["on"] = True
    exits.stand_in(case.monkeypatch, exits.model_pass)
    case.run = exits.upload(case.api, case.base, [f"photo-{number}.png" for number in range(count)])
    assert exits.terminal(case.api, case.run)["counts"]["OK"] == count
    return case


def report(case):
    job = case.api.post(case.run + "/reports").raise_for_status().json()
    for _ in range(600):
        job = case.api.get(f"{case.base}/report-jobs/{job['id']}").raise_for_status().json()
        if job["state"] not in ("accepted", "running"):
            return job
        time.sleep(.05)
    raise AssertionError(job)


def test_a_report_is_written_again_when_the_files_of_the_model_changed(reviewers, monkeypatch):  # noqa: F811
    case = judged(exits.Case(reviewers, monkeypatch), 2)
    original, written = report_tables.make_inspection, []

    def overtaken(*args, **kwargs):
        tables = original(*args, **kwargs)
        written.append(1)
        if len(written) == 1:
            exits.other_model_files(case)
        return tables

    monkeypatch.setattr(report_tables, "make_inspection", overtaken)
    job = report(case)
    assert job["state"] == "completed" and len(written) == 2, job
    html = case.api.get(job["downloadUrls"]["html"]).raise_for_status().text
    # Both photos are re-check now. That they had been a pass stands in its own column, as in every new report.
    assert html.count("<td>재검</td><td>재검</td><td>—</td><td>합격 보류 · 재검 필요</td><td>합격</td>") == 2, html


def test_a_report_that_is_overtaken_three_times_is_not_stored_and_says_why(reviewers, monkeypatch):  # noqa: F811
    case = judged(exits.Case(reviewers, monkeypatch), 1)
    weights = model_binding.folder(case.project, "model") / "weights.bin"
    kept, original, written = weights.read_bytes(), report_tables.make_inspection, []

    def overtaken(*args, **kwargs):
        weights.write_bytes(kept)
        tables = original(*args, **kwargs)
        written.append(1)
        weights.write_bytes(b"files %d" % len(written))
        return tables

    monkeypatch.setattr(report_tables, "make_inspection", overtaken)
    job = report(case)
    assert (job["state"], len(written), job["downloadUrls"], job["issuedAt"]) == ("failed", 3, None, None)
    assert "계속 바뀌어 발행하지 않았습니다" in job["error"]
    assert list(reports.directory(case.project).iterdir()) == []
