"""Read the answers of the joined inspection and line routes across an update."""
from contextlib import closing
import json
from threading import Event

import pytest

from backend.api.v2 import carried, decision_records, field_evidence, inspection, line_inference, review_claims, store
from backend.tests import test_earlier_records_2026_12_24 as earlier
from backend.tests import test_earlier_forms_2026_12_24 as forms
from backend.tests import test_history_entries_line_2026_12_24 as lines
from backend.tests.test_api_v2 import png, server  # noqa: F401
from backend.tests.test_carried_decisions import earlier_runs, ledger, photo, run_id, trends
from backend.tests.test_crosscheck_verdict import (
    decide, goodbad, held_pass, stand_in, stored_evaluation_pass, terminal, upload,  # noqa: F401
)
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import finding, percent
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart, receipt
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import check, line, reviewers  # noqa: F401
from backend.tests.test_history_entries_2026_12_24 import counts_as_evidence, key, settles, undone
from backend.tests.test_record_recovery_2026_12_23 import book
from backend.tests.test_settled_agreement_2026_12_23 import inspected, plant, says  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401
from backend.tests.test_verdict_enumeration import _copy, _put_back

RELEASE = "2026-12-17-released"


def test_history_and_catalogue_of_the_published_version():
    found = set()
    for old in earlier.corpus(RELEASE):
        if earlier.is_line(old) or not old.get("agreements"):
            continue
        for name, response in old["agreements"].items():
            row = old["ledger"]
            i = int(name.rsplit("/", 1)[1])
            if i > len(row["overrideHistory"]):
                continue
            answer = row["overrideHistory"][i - 1]
            found.add((tuple(old["told"]), response["action"]))
            run = row["decisionId"].rpartition("-")[0]
            assert review_claims.second_check_matches(response, name, run, answer)
            for change in (dict(actor=response["who"]), dict(pid=2), dict(decision="NG" if answer["decision"] == "OK" else "OK")):
                assert not review_claims.second_check_matches(response, name, run, dict(answer, **change))
            assert not review_claims.second_check_matches(response, name, run + "2", answer)
            if response["action"] == "disagree" and old["told"] == ["first OK", "second disagree"]:
                assert earlier.photo_now(dict(old, check=0))[0] != "합격"
    assert {action for _, action in found} == {"agree", "disagree"}


def compare_count(plant, stage):
    with book(plant.project) as db:
        db.execute("begin")   # one state of the ledger: a photo that is settled in the background may be written in between
        rules = db.execute("select key,body from mes.field_summary").fetchall()
        assert rules, stage
        for rule, body in rules:
            totals = json.loads(body)
            actual = field_evidence._recount(db, rule, field_evidence._since(db, rule))
            assert totals == actual, (stage, {k: (totals.get(k), actual.get(k))
                                            for k in totals.keys() | actual.keys() if totals.get(k) != actual.get(k)})


def test_same_picture_and_linked_units_after_each_act(plant):  # noqa: F811
    counts_as_evidence(plant)
    percent(plant.manager, plant.base, 0)

    def taken(dot, group):
        body = plant.manager.post(plant.base + "/models/model/inspections/upload", params={"bundleId": group},
                                  files={"files": (f"piece{dot}.png", png(dot=dot), "image/png")}).raise_for_status()
        run = plant.base + "/inspections/" + body.json()["id"]
        terminal(plant.manager, run)
        compare_count(plant, "intake")
        return run

    a = taken(2, "a")
    says(plant.first, a, "OK").raise_for_status()
    compare_count(plant, "good")
    b = taken(5, "b")
    says(plant.second, b, "NG").raise_for_status()
    compare_count(plant, "reject")
    taken(2, "b")
    taken(5, "a")
    undone(plant.first, a)
    compare_count(plant, "undo")
    says(plant.first, b, "OK", override=True).raise_for_status()
    compare_count(plant, "opposite")
    settles(plant, b)
    compare_count(plant, "settled")
    for setting in (100, 0):
        percent(plant.manager, plant.base, setting)
        compare_count(plant, "settings")
        _restart(plant.project, upgrade=True, service=True)
        compare_count(plant, "start")


def test_counts_after_a_restore_and_withdrawal(plant):  # noqa: F811
    counts_as_evidence(plant)
    percent(plant.manager, plant.base, 0)
    run = inspected(plant, ("first", "OK"))
    compare_count(plant, "before backup")
    project = plant.project
    path = store.v2_dir(project) / decision_records.FILE
    with closing(_copy(path)) as saved, closing(_copy(receipt(project, run))) as snapshot:
        says(plant.first, run, "NG", override=True).raise_for_status()
        compare_count(plant, "new decision")
        assert carried.idle(30)
        _put_back(snapshot, receipt(project, run))
        _put_back(saved, path)
    _restart(project, service=True)
    compare_count(plant, "restored")
    # The two storage calls made by inspection_counts.ensure for a withdrawn input.
    with book(project) as db:
        db.execute("create table withdrawn_records(pid integer primary key, body text)")
        cfg = decision_records.withdraw_prediction(db, run_id(run), 1, "OK",
                                                   dict(modelInputIssue="legacy_model_inputs", needsReview=True))
        assert cfg
        field_evidence.recount_withdrawals(db, {cfg["key"]: cfg})
    compare_count(plant, "withdrawn")


@pytest.mark.usefixtures("opened_release")
def test_a_line_objection_and_an_earlier_photo(plant):  # noqa: F811
    percent(plant.manager, plant.base, 0)
    plant.dots = iter([0])
    run = inspected(plant, ("first", "OK"))
    api = plant.manager
    assert ledger(api, plant.base)[key(run)]["verdict"] == "합격"
    spec = inspection.freeze_policy(plant.project, "model")
    spec["policy"]["modelCreatedAt"] = "2026-12-01T00:00:00+00:00"
    plant.monkeypatch.setattr(line_inference, "prepare_line_model", lambda *args: (spec, None, "runtime"))
    token = api.post(plant.base + "/inference-keys", json={"name": "검사 라인"}).raise_for_status().json()["key"]

    def send():
        return api.post(plant.base + "/models/operating/infer", files={"file": ("part.png", png(dot=0), "image/png")},
                        headers={"Authorization": "Bearer " + token, "Idempotency-Key": "part-1"}).raise_for_status().json()

    initial = send()
    assert initial["verdict"] == "재검", initial.get("reasons")
    assert ledger(api, plant.base)[initial["decisionId"]].get("fieldAssignment"), initial.get("reasons")
    identifier = initial["decisionId"]
    url = plant.base + "/line-decisions/" + identifier + "/confirmation"
    lines.act_on(plant.first, url, 0, "OK")
    lines.act_on(plant.second, url, 1, None)
    with book(plant.project) as db:
        word, = db.execute("select word from mes.line_words where id=?", (identifier,)).fetchone()
    assert word == "disputed", word
    answers = []
    for restart in (False, True):
        if restart:
            _restart(plant.project, upgrade=True, service=True)
        records = ledger(api, plant.base)
        assert records[key(run)]["verdict"] == records[identifier]["verdict"] == send()["verdict"] == "재검"
        row = photo(api, run)
        assert row["decision"] is None
        assert row["verdict"] == "REVIEW"
        passed = api.get(run).raise_for_status().json()["counts"].get("OK", 0)
        tab = api.get(run + "/photos", params=dict(verdict="OK", current=True)).raise_for_status().json()["items"]
        search = api.get(plant.base + "/decision-search", params=dict(verdict="합격")).raise_for_status().json()["items"]
        answers.append((passed, len(tab), len(search), trends(api, plant.base)["passed"]))
    check(answers == [(0, 0, 0, 0)] * 2, answers)


@pytest.mark.parametrize("reversed_source", [True, False])
def test_pending_copies_after_upgrade(server, monkeypatch, reversed_source):  # noqa: F811
    app, api = server
    _, base, project = goodbad(app, api, "판정 복귀")
    stand_in(monkeypatch, held_pass)
    first, _, copies = earlier_runs(api, base, monkeypatch)
    if reversed_source:
        with monkeypatch.context() as old:
            old.setattr(carried, "reindex", lambda *args, **kw: None)
            old.setattr(carried, "flush", lambda *args, **kw: 0)
            decide(api, first, api.get(first).json(), 1, "NG", 1, override=True).raise_for_status()
    with monkeypatch.context() as hold:
        hold.setattr(carried, "_flush", lambda *args, **kw: (0, True))
        _restart(project, upgrade=True)
        with book(project) as db:
            waiting = db.execute("select count(*) from mes.carry_pending").fetchone()[0]
        assert waiting == len(copies)
        words = ledger(api, base)
        for run in copies:
            assert words[key(run)]["verdict"] != "합격"
            result = api.get(run + "/photos")
            assert result.status_code == 503 and result.json()["code"] == "decision_change_pending"
            assert api.get(run + "/results.csv").status_code == 503
        listed = api.get(base + "/inspections").raise_for_status().json()["items"]
        assert {run_id(run) for run in copies} <= {row["id"] for row in listed}
        for row in listed:
            if row["id"] in {run_id(run) for run in copies}:
                assert row["counts"].get("OK", 0) == 0
        assert trends(api, base)["passed"] == int(not reversed_source)
    carried.flush(project, force=True, timeout=None)
    assert all(photo(api, run)["decision"] != "OK" for run in copies)


@pytest.mark.usefixtures("opened_release")
def test_a_comparison_that_stops_before_the_last_count(plant, request, monkeypatch):  # noqa: F811
    counts_as_evidence(plant)
    run = inspected(plant, ("first", "OK"))
    line_api = request.getfixturevalue("line")
    reached, leave = Event(), Event()

    def hold(db, *, verify=True):
        reached.set()
        if not leave.wait(45):
            raise AssertionError("the caller did not return")
        raise carried.Stopped()

    def run_requests():
        api, base = plant.manager, plant.base
        return [api.get(base + path) for path in ("/models", "/models/model/designation-preview", "/field", "/decisions")] + [
            line_api[1](), api.post(base + "/models/model/inspections/upload",
                                files={"files": ("fresh.png", png(dot=8), "image/png")})]

    with monkeypatch.context() as paused:
        paused.setattr(field_evidence, "finish", hold)
        paused.setattr(carried, "START_WAIT_SECONDS", .01)
        carried.begin_again(plant.project)
        job = carried.start_check(plant.project, wait=0)
        try:
            assert reached.wait(30)
            assert not carried.ready(plant.project)
            during = run_requests()
        finally:
            leave.set()
            job.join(45)
        assert not job.is_alive() and job.failure is None
        assert not carried.ready(plant.project)
        assert all(r.status_code == 503 for r in during)
        # Hold the next comparison at its entrance. Nobody may see the preceding totals yet.
        paused.setattr(carried, "compare", lambda project, *, line=False: False)
        assert all(r.status_code == 503 for r in run_requests())
    _restart(plant.project, service=True)
    assert carried.ready(plant.project)
    assert forms.outcome(plant, run)[0] == "합격"
    compare_count(plant, "after another start")


@pytest.mark.parametrize("trial,again", [
    (False, False),
    (True, False),
    (False, True),
])
def test_differences_kept_beside_the_inspection(plant, trial, again):  # noqa: F811
    """The published writer kept a trial marker and wrote the second answer outside the photo."""
    from backend.tests.test_history_entries_2026_12_24 import second_says
    from backend.tests.test_review_verdict_fixes_2026_12_18 import closing_connection

    plant.monkeypatch.setattr(inspection, "run_policy", lambda *args: dict(automaticPassSuspended=False))
    if trial:
        with store.transaction(plant.project) as state:
            state["activeModelId"] = None
            state["designationHistory"] = []
    percent(plant.manager, plant.base, 100)
    run = upload(plant.manager, plant.base, ["part.png"])
    terminal(plant.manager, run)
    says(plant.first, run, "OK").raise_for_status()
    if again:
        undone(plant.first, run)
        says(plant.first, run, "OK").raise_for_status()
    second_says(plant, run, "OK")
    # Keep the fields produced by this request that the old writer stored, as in earlier_forms.differed.
    with store.transaction(plant.project) as state:
        answer = state["reviewResults"][forms.answer_of(plant, run, 3 if again else 1)]
        for name in forms.SINCE:
            answer.pop(name, None)
        assert answer.keys() == review_claims.EARLIER_ANSWERS[1] | ({"trial"} if trial else set())
        answer.update(action="disagree")
    with closing_connection(inspection.home(plant.project) / run_id(run) / "run.sqlite") as db:
        db.execute("delete from decision_actions")
        db.commit()
    with book(plant.project) as db:
        row = json.loads(db.execute("select body from mes.decisions where id=?", (key(run),)).fetchone()[0])
        assert not row.get("fieldAssignment")
        for entry in row["overrideHistory"]:
            entry.pop("act", None)
        db.execute("update mes.decisions set body=? where id=?", (json.dumps(row), key(run)))
    percent(plant.manager, plant.base, 0)
    _restart(plant.project, upgrade=True, service=True)

    def shown():
        return forms.outcome(plant, run)[0], photo(plant.manager, run)["decision"], forms.asked(plant, run)

    responses = [shown()]
    if again:
        response = says(plant.first, run, "OK", override=True)
        assert response.status_code in (200, 409)
        responses.append(shown())
    check(all(verdict != "합격" and said != "OK" for verdict, said, _ in responses), responses)
    assert responses[0][2]


@pytest.mark.parametrize("trial", [False, True])
@finding("C1 인접 · 공개본 분류 검사에서 두 번째 사람이 남긴 이견을 찾지 못합니다")
def test_a_difference_about_a_class_in_the_published_version(trial):
    """The published queue kept sorting on a class decision, and trial as well on a trial run."""
    from backend.api.v2 import opinions

    form = dict(sorting=True, decision="갑")
    if trial:
        form["trial"] = True
    record, state, item = forms.one_difference(form)
    record.update(sorting=True, trial=trial)
    entry = record["overrideHistory"][0]
    entry["decision"] = "갑"
    answer = state["reviewResults"][item]
    assert len(answer) == (21 if trial else 20)
    assert review_claims.second_check_matches(answer, item, record["runId"], entry)
    assert not review_claims.consents(dict(answer, action="agree"), entry["actor"])
    found = review_claims.earlier_differences(state), opinions.not_entered(record, state)
    check(found == ({"run": {1}}, True), found)
