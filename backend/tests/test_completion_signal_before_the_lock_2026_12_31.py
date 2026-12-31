"""R812: the lock of the release is the last condition before the line's own. A watch without a completion signal is asked about
before it, so its photo names what a person can act on, and every exit, list and sum names the same."""
import pytest

from backend import release_gate
from backend.api.v2 import decision_records, held_now, pass_stops, store, watch
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.test_crosscheck_paths import watching  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import allow_exception, rows
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_watch_intake_2026_12_30 import until

PASS, REVIEW = "합격", "재검"


@pytest.mark.usefixtures("line_passes", "opened_release")
@pytest.mark.parametrize("closed", [True, False], ids=["the lock is closed", "the lock is open"])
@pytest.mark.parametrize("way", ["settled", "rename"])
def test_an_earlier_pass_of_a_watch_names_one_reason_everywhere(watching, monkeypatch, closed, way):  # noqa: F811
    api, base, project, start, drop, _ = watching
    assert allow_exception(api, base).status_code == 200
    with monkeypatch.context() as earlier:   # a version that did not ask how the photo came in
        earlier.setattr(watch, "without_signal", lambda recipe: False)
        run = start(publication=way)
        drop("part.png", 200)
        until(lambda: api.get(run).raise_for_status().json()["processed"] == 1)
        assert rows(api, run)["part.png"][0] == "OK"
        api.post(run + "/cancel").raise_for_status()
        until(lambda: api.get(run).raise_for_status().json()["state"] in ("aborted", "completed"))
    with decision_records.connection(store.v2_dir(project)) as db:   # and whose record does not say it
        db.execute("update mes.decisions set body=json_remove(body,'$.passBasis.withoutSignal')")
        db.commit()
    monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", not closed)
    reason = watch.NO_SIGNAL if way == "settled" else release_gate.AUTOMATIC_PASS_CODE if closed else None
    case = exits.Case((api, None, base, project), monkeypatch)
    case.run, case.summary = run, api.get(run).json()
    verdict = REVIEW if reason else PASS
    case.expected, case.state = (verdict, verdict, reason), "the model's pass"
    case.receiver.sent.clear()
    decision_records.announce(case.receiver.directory, case.id)

    def left():   # this server runs, and its own round may hold the queue at the moment
        case.receiver.deliver(due=True)
        return [notice for notice in case.receiver.sent if notice.get("decisionId") == case.id]

    until(left)
    notice = left()[-1]
    said = dict(notice=(notice["verdict"], notice["reasons"][0] if reason else None),
                sorted_folder=(exits.sorted_folder(case), reason), decision_list=exits.decision_list(case),
                photo_list=exits.photo_list(case), report=exits.report(case))
    with decision_records.preview_connection(store.v2_dir(project)) as db:
        held = held_now.read(project, store.metadata(project)[0], ledger=db)
        said["sums"] = verdict, getattr(held.of(exits.run_id(run), ledger=db).get(1), "reason", None)
    assert said == dict.fromkeys(said, (verdict, reason))


def test_the_stop_of_a_watch_is_asked_before_the_lock_and_after_what_people_said():
    names = [condition.name for condition in pass_stops.CONDITIONS]
    assert names.index("rejected_elsewhere") < names.index("completion_signal") < names.index("release")
