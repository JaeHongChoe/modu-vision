"""The check of a pass and the start of its publication are one step (rule C5), for notices and reports. The cases the
reviewer of the join found are in ``test_crosscheck_join_2026_12_23.py`` (J3, J12, J13); here is what they do not reach."""
import re
import threading

from backend.api.v2 import decision_records, report_files, store
from backend.tests.test_crosscheck_paths import until
from backend.tests.test_crosscheck_verdict import decide
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import first_pass, percent
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401
from backend.tests.test_waiting_pass_outputs_2026_12_22 import Receiver


def test_a_setting_that_changes_after_the_number_was_given_stops_the_transport(reviewers, monkeypatch):  # noqa: F811
    """J3 one step later: the notice has its revision already."""
    api, _, base, project = reviewers
    receiver = Receiver(monkeypatch, project)
    run, _ = first_pass(api, base)
    real, raised = decision_records._claim, []

    def claimed(*args):
        answer = real(*args)
        if answer and not raised:
            raised.append(True)
            changed.set()
        return answer

    changed, still = threading.Event(), decision_records._still_newest

    def asked(*args):
        if changed.is_set():
            changed.clear()
            percent(api, base, 100)
        return still(*args)

    monkeypatch.setattr(decision_records, "_claim", claimed)
    monkeypatch.setattr(decision_records, "_still_newest", asked)
    for _ in range(4):
        receiver.deliver()
    assert raised and receiver.verdicts(run) and "합격" not in receiver.verdicts(run)


def test_a_pass_that_stands_is_sent_once_and_no_lock_is_held_while_it_is_sent(reviewers, monkeypatch):  # noqa: F811
    api, _, base, project = reviewers
    receiver = Receiver(monkeypatch, project)
    run, _ = first_pass(api, base)
    free = []

    def post(url, payload, headers):
        def look():
            lock = store.project_lock(project)
            free.append(lock.acquire(timeout=5))
            lock.release()
            with decision_records.connection(store.v2_dir(project)) as db:
                db.execute("begin immediate")

        thread = threading.Thread(target=look)
        thread.start()
        thread.join(10)
        assert not thread.is_alive()
        return receiver.post(url, payload, headers)

    monkeypatch.setattr(decision_records.webhook_transport, "post", post)
    for _ in range(3):
        receiver.deliver()
    assert free == [True] and receiver.verdicts(run) == ["합격"]


def finished(api, base, job):
    until(lambda: api.get(f"{base}/report-jobs/{job['id']}").json()["state"] not in ("accepted", "running"), 60)
    return api.get(f"{base}/report-jobs/{job['id']}").raise_for_status().json()


def current(api, job):
    text = api.get(job["downloadUrls"]["html"]).raise_for_status().text
    return next(re.findall(r"<td[^>]*>(.*?)</td>", row) for row in text.split("</tr>") if ">part.png</td>" in row)[4]


def test_a_report_is_written_again_only_when_what_it_says_changed(reviewers, monkeypatch):  # noqa: F811
    """The ledger gets a record with every line answer: that alone is no reason to write a report again."""
    api, _, base, project = reviewers
    run, summary = first_pass(api, base)
    write, writes = report_files.write_xlsx, []

    def written(*args):
        writes.append(True)
        with decision_records.connection(store.v2_dir(project)) as db:
            db.execute("begin immediate")
            db.execute("insert into mes.outbox(body) values('{}')")
            db.execute("delete from mes.outbox")
        return write(*args)

    monkeypatch.setattr(report_files, "write_xlsx", written)
    job = finished(api, base, api.post(run + "/reports").raise_for_status().json())
    assert job["state"] == "completed" and len(writes) == 1 and current(api, job) == "합격"
    # An issued report is the record of its day: a later reject does not change it.
    decide(api, run, summary, 1, "NG", 1, override=True).raise_for_status()
    assert current(api, job) == "합격"


def test_a_report_is_issued_although_the_settings_keep_changing(reviewers, monkeypatch):  # noqa: F811
    api, _, base, project = reviewers
    run, _ = first_pass(api, base)
    percent(api, base, 100)
    write, writes, waiting = report_files.write_xlsx, [], []

    def written(*args):
        writes.append(True)
        thread = threading.Thread(target=lambda n=len(writes): percent(api, base, 0 if n % 2 else 100))
        thread.start()
        thread.join(3)
        waiting.append(thread.is_alive())
        return write(*args)

    monkeypatch.setattr(report_files, "write_xlsx", written)
    job = finished(api, base, api.post(run + "/reports").raise_for_status().json())
    assert job["state"] == "completed"
    # The last attempt keeps the project's lock: the third change waits until the report is issued.
    assert waiting == [False, False, True]
    assert current(api, job) == "재검"   # written while the check was on (after the second change)
    until(lambda: store.metadata(project)[0].get("secondCheckPercent") == 0, 30)
