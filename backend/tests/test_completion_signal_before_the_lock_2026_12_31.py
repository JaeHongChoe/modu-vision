"""R812: the lock of the release is the last condition before the line's own. A watch without a completion signal is asked about
before it, so its photo names what a person can act on, and every exit, list and sum names the same."""
import json

import pytest

from backend import release_gate
from backend.api.v2 import decision_records, held_now, operation_trends, pass_stops, store, watch
from backend.api.v2.decision_reasons import reason_message
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.test_carried_decisions import trends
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


@pytest.mark.usefixtures("line_passes", "opened_release")
def test_the_sums_and_filters_ask_the_way_of_intake_per_inspection(watching, monkeypatch, tmp_path):  # noqa: F811
    """Z61. One registered folder, inspected once and then watched without a completion signal, in records of one basis: the
    sums, the filters and the rows name the same photo, with the lock open and closed."""
    api, base, project, start, drop, _ = watching
    assert allow_exception(api, base).status_code == 200

    def ended(run, count):
        return until(lambda: (now := api.get(run).raise_for_status().json())["processed"] == count
                     and now["state"] in ("completed", "aborted"))

    with monkeypatch.context() as earlier:   # a version that did not ask how the photo came in
        earlier.setattr(watch, "without_signal", lambda recipe: False)
        drop("once.png", 200)
        sent = api.post(base + "/models/model/inspections/folder", json=dict(folder="cam"))
        assert sent.status_code == 202, sent.text
        once = base + "/inspections/" + sent.json()["id"]
        ended(once, 1)
        (tmp_path / "in" / "once.png").unlink()
        watched = start(publication="settled")
        drop("part.png", 210)
        until(lambda: api.get(watched).raise_for_status().json()["processed"] == 1)
        api.post(watched + "/cancel").raise_for_status()
        ended(watched, 1)
        assert rows(api, once)["once.png"][0] == rows(api, watched)["part.png"][0] == "OK"
    first, second = (exits.run_id(run) + "-1" for run in (once, watched))
    with decision_records.connection(store.v2_dir(project)) as db:
        kept = {identifier: json.loads(body) for identifier, body in db.execute(
            "select id,body from mes.decisions where id in (?,?)", (first, second))}
        assert kept[first]["intake"]["input"] and isinstance(kept[first]["intake"]["driftSeen"], dict)
        for body in kept.values():   # one basis
            body["passBasis"].pop("withoutSignal", None)
            body["passBasis"].update({name: kept[first]["passBasis"].get(name) for name in ("createdAt", "designationRevision")})
            body["intake"] = kept[first]["intake"]
        db.executemany("update mes.decisions set body=? where id=?", [(json.dumps(body), identifier) for identifier, body in kept.items()])
        db.commit()
        while not operation_trends._fill_lookup(db):
            pass
        assert db.execute("select count(*),count(distinct basis) from mes.trend_waiting where id in (?,?)", (first, second)).fetchone()[:] == (2, 1)

    def said():
        with decision_records.preview_connection(store.v2_dir(project)) as db:
            held = held_now.read(project, store.metadata(project)[0], ledger=db)
            sums = {identifier: getattr(held.of(identifier[:-2], ledger=db).get(1), "reason", None) for identifier in (first, second)}
        found = {row["decisionId"]: verdict for verdict in (PASS, REVIEW) for row in api.get(
            base + "/decision-search", params=dict(verdict=verdict)).raise_for_status().json()["items"]}
        shown = {identifier: api.get(run + "/photos").raise_for_status().json()["items"][0].get("reasonCode")
                 for identifier, run in ((first, once), (second, watched))}
        counts = {identifier: {word: n for word, n in api.get(run).raise_for_status().json()["counts"].items() if n}
                  for identifier, run in ((first, once), (second, watched))}
        day = trends(api, base)
        return dict(sums=sums, found=found, shown=shown, counts=counts, day=(day["passed"], day["pending"]))

    until(lambda: api.get(watched).raise_for_status())
    assert said() == dict(sums={first: None, second: watch.NO_SIGNAL}, found={first: PASS, second: REVIEW},
                          shown={first: None, second: watch.NO_SIGNAL}, counts={first: dict(OK=1), second: dict(REVIEW=1)}, day=(1, 1))
    monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", False)
    lock = release_gate.AUTOMATIC_PASS_CODE
    assert said() == dict(sums={first: lock, second: watch.NO_SIGNAL}, found={first: REVIEW, second: REVIEW},
                          shown={first: lock, second: watch.NO_SIGNAL}, counts={first: dict(REVIEW=1), second: dict(REVIEW=1)}, day=(0, 2))


@pytest.mark.usefixtures("line_passes", "opened_release")
@pytest.mark.parametrize("closed", [True, False], ids=["the lock is closed", "the lock is open"])
@pytest.mark.parametrize("met", [True, False], ids=["the evaluation allows it", "the evaluation does not"])
@pytest.mark.parametrize("way", ["settled", "rename"])
def test_a_fresh_photo_names_what_an_earlier_pass_of_the_same_watch_names(watching, monkeypatch, closed, met, way):  # noqa: F811
    """Z63. What is judged now and what an earlier version left as a pass: one reason for one situation. The
    sentence is one as well, except where the stored evaluation holds the photo: ``pass_candidate_held`` of a fresh photo has the
    sentence of every held candidate (``reason_message``), and the earlier pass names the evaluation."""
    api, base, _, start, drop, _ = watching
    assert allow_exception(api, base).status_code == 200
    run = start(publication=way)
    with monkeypatch.context() as earlier:
        earlier.setattr(watch, "without_signal", lambda recipe: False)
        drop("old.png", 200)
        until(lambda: api.get(run).raise_for_status().json()["processed"] == 1)
        assert rows(api, run)["old.png"][0] == "OK"
    monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", not closed)
    allow_exception(api, base, met)
    drop("new.png", 210)
    until(lambda: api.get(run).raise_for_status().json()["processed"] == 2)
    items = {item["name"]: item for item in api.get(run + "/photos").raise_for_status().json()["items"]}
    old, new = items["old.png"], items["new.png"]
    reason = ("pass_candidate_held" if not met else watch.NO_SIGNAL if way == "settled"
              else release_gate.AUTOMATIC_PASS_CODE if closed else None)
    said = {release_gate.AUTOMATIC_PASS_CODE: "pass_candidate_held"}   # a fresh photo says the lock with this code and its sentence
    assert (old["verdict"], new["verdict"]) == (("REVIEW", "REVIEW") if reason else ("OK", "OK"))
    assert (old.get("reasonCode"), new.get("reason")) == (reason, said.get(reason, reason))
    if reason and met:
        assert old["reasonMessage"] == reason_message(new["reason"], new.get("fieldAssignment"), new)
