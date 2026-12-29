"""Independent cross-check of the pass paths (docs/rebuild/crosscheck-verdict-2026-12-17.md).

Each test states what the product rule requires (a defective part is never passed) and drives the real
server routes. Where a stand-in model is used, inference is the only thing replaced: the inspection
worker, routing, review, ledger and report code all run as shipped. A test marked ``xfail(strict=True)``
is a reproduction of an open finding; it starts failing the suite the day the finding is fixed, so the
mark must then go. V-1, V-2 and V-3 are fixed and their reproductions now run as ordinary tests.
"""
from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from backend.api.v2 import inspection, store
from backend.tests.photo_shown import look
from backend.tests.test_api_v2 import save_good_label, create, imported, png, server, train  # noqa: F401  (fixture)
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)

# The stops of a model's own pass are the subject: with the value closed they would hold for the lock alone.
pytestmark = pytest.mark.usefixtures("opened_release")


def project_of(app, pid):
    from backend.api.routes_project import _load_project_unfenced
    return _load_project_unfenced(next(Path(app.state.project_dir).glob(f"*-{pid}")))


def terminal(api, run):
    data = None
    for _ in range(1500):
        data = api.get(run).json()
        if data.get("state") in ("completed", "aborted", "failed", "needs_review"):
            return data
        time.sleep(0.02)
    raise AssertionError(data)


DESIGNATED = dict(id="t", at="2026-12-01T00:00:00+00:00", actor="test", origin="designation", modelId="model")


def goodbad(app, api, name, *, designated=True):
    """A good/defect classification project whose operating model is a stand-in id."""
    pid = create(api, name)
    base = f"/api/v2/projects/{pid}"
    for label in ("OK", "NG"):
        api.post(base + "/labels", json={"name": label}).raise_for_status()
    save_good_label(api, base, "OK").raise_for_status()
    project = project_of(app, pid)
    with store.transaction(project) as state:
        store.add_job(state, "model", "training", last_state="done")
        if designated:
            state["activeModelId"] = "model"
            state["designationHistory"] = [dict(DESIGNATED)]
    # Carried decisions compare a digest of the model files; give the stand-in model one file.
    folder = Path(project["models_dir"]) / "model"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "weights.bin").write_bytes(b"stand-in")
    return pid, base, project


def stand_in(monkeypatch, answer):
    """Replace inference only. ``answer(name)`` returns what the model said about the photo."""
    monkeypatch.setattr(inspection.routes, "_model", lambda *args, **kwargs: {})
    monkeypatch.setattr(inspection.routes, "_predict",
                        lambda request, project, model, data, name, **kwargs: dict(answer(name)))


def held_pass(name):
    """The model calls the photo good; the server holds the pass for a person."""
    return dict(prediction="OK", confidence=.99, verdict="REVIEW", heldModelGood=True)


def model_pass(name):
    if name.startswith("ng"):
        return dict(prediction="NG", confidence=.99, verdict="NG")
    return dict(prediction="OK", confidence=.99, verdict="OK")


def upload(api, base, names, model="model"):
    files = [("files", (name, png(dot=i), "image/png")) for i, name in enumerate(names)]
    sent = api.post(base + f"/models/{model}/inspections/upload", files=files)
    assert sent.status_code == 202, sent.text
    return base + "/inspections/" + sent.json()["id"]


def decide(api, run, summary, pid, decision, revision, *, seen=True, **extra):
    """The person opens the photo before a pass, as the screen does (``seen=False``: sends the request only)."""
    if seen and decision != "NG":
        look(api, run, pid)
    return api.post(f"{run}/photos/{pid}/decision", json={
        "decision": decision, "revision": revision, "policyRevision": summary["policyRevision"], **extra})


def rows(api, run):
    return {p["name"]: (p["verdict"], p.get("reason"), p["decision"]) for p in api.get(run + "/photos").json()["items"]}


def passed(api, run):
    return api.get(run).json()["counts"].get("OK", 0)


_STORED_EVALUATION_PASSES = {"on": False}


@pytest.fixture(autouse=True)
def stored_evaluation_pass(monkeypatch):
    """No manager exception exists in any model type (exception_policy), so a test that needs the model to pass by
    itself has the stored evaluation allow it: with the switch on, ``designation.pass_criterion`` answers
    ``stored_evaluation`` for the operating model. Everything else (the pass invariant, the carried decisions, the
    ledger, the copies) runs as shipped."""
    from backend.api.v2 import designation

    real = designation.pass_criterion

    def criterion(state, model_id, facts, **known):
        result = real(state, model_id, facts, **known)
        if (_STORED_EVALUATION_PASSES["on"] and model_id and state.get("activeModelId") == model_id
                and not state.get("normalLabelRequired")):
            result = dict(result, rule="stored_evaluation")
        return result

    monkeypatch.setattr(designation, "pass_criterion", criterion)
    _STORED_EVALUATION_PASSES["on"] = False
    yield
    _STORED_EVALUATION_PASSES["on"] = False


class _Done:
    status_code = 200

    def raise_for_status(self):
        return None


def allow_exception(api, base, allow=True):
    """Let the stored evaluation allow the model's pass (``allow``) or take that away again. The name is the one the
    tests had when a manager could write an exception; the exception itself is refused now (see
    ``test_an_exception_is_refused_in_every_type_whatever_the_evaluation_shows``)."""
    refused = api.put(base + "/pass-criterion", json=dict(
        expectedModelId="model", allowException=True, reason="교차 점검 조건 확인", confirmation="자동 합격 예외 허용",
        expectedRevision=api.get(base + "/operations-status").json()["passCriterionRevision"]))
    assert refused.status_code == 409, refused.text
    _STORED_EVALUATION_PASSES["on"] = bool(allow)
    return _Done()


def disagree(api, base, *, vote=None):
    item, = [r for r in api.get(base + "/review").json()["items"] if r["kind"] == "second"]
    if vote is not None:
        assert item.get("blind") and "decision" not in item
        action = dict(action="decide", verdict=vote, visibleMs=500)
    else:
        action = dict(action="disagree")
    look(api, f"{base}/inspections/{item['run']}", item["photoId"])  # the second person opens the photo
    for step in (dict(action="claim"), action):
        sent = api.post(base + "/review/actions", json={"item": item["id"], "note": "긁힘이 보입니다.", **step})
        assert sent.is_success, sent.text


@pytest.fixture(scope="module")
def real(server):  # noqa: F811
    """A really trained (one short run) and designated classifier. It cannot separate the two classes."""
    _, api = server
    pid = create(api, "교차 점검 실제 모델")
    base = f"/api/v2/projects/{pid}"
    imported(api, pid)
    model = train(api, pid)["modelId"]
    assert api.put(base + f"/models/{model}/active", json={"reason": "교차 점검"}).status_code == 200
    return pid, base, model


# ------------------------------------------------------------------ findings V-1, V-2, V-3 (fixed)
# V-1: a carried pass outlived the decision it was copied from.
# V-2: of two human decisions on one photo, the newer inspection won, not the newer decision.
# V-3: a second person's disagreement left the pass standing when the photo had no field assignment.


@pytest.mark.parametrize("correction", ["reject", "undo"])
def test_reversed_pass_is_not_carried_into_later_inspections(server, monkeypatch, correction):  # noqa: F811
    app, api = server
    _, base, _ = goodbad(app, api, "이어받은 합격 " + correction)
    stand_in(monkeypatch, held_pass)
    first = upload(api, base, ["part.png"])
    summary = terminal(api, first)
    assert decide(api, first, summary, 1, "OK", 0).status_code == 200
    second = upload(api, base, ["part.png"])
    terminal(api, second)
    # C1 (adjusted by the worker): no pass is carried, so the carried pass this finding started from no longer
    # exists. The same photo waits for a person in the later inspection; what follows must keep it that way.
    assert passed(api, second) == 0 and rows(api, second)["part.png"][2] is None
    # The inspector finds the scratch and takes the pass back in the inspection where it was given.
    if correction == "reject":
        changed = decide(api, first, summary, 1, "NG", 1, override=True)
    else:
        changed = api.delete(first + "/photos/1/decision",
                             params={"revision": 1, "policyRevision": summary["policyRevision"]})
    assert changed.status_code == 200, changed.text
    third = upload(api, base, ["part.png"])
    terminal(api, third)
    assert (passed(api, second), passed(api, third)) == (0, 0)


def test_line_does_not_answer_pass_from_a_reversed_decision(team, monkeypatch):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, _ = goodbad(app.state.core, api, "라인 이어받은 합격")
    stand_in(monkeypatch, held_pass)
    first = upload(api, base, ["part.png"])
    summary = terminal(api, first)
    assert decide(api, first, summary, 1, "OK", 0).status_code == 200
    terminal(api, upload(api, base, ["part.png"]))
    assert decide(api, first, summary, 1, "NG", 1, override=True).status_code == 200
    key = api.post(base + "/inference-keys", json={"name": "검사 라인"}).json()["key"]
    api.cookies.clear()
    answer = api.post(base + "/models/operating/infer", files={"file": ("part.png", png(dot=0), "image/png")},
                      headers={"Authorization": "Bearer " + key})
    assert answer.status_code == 200, answer.text
    assert answer.json()["verdict"] != "합격", answer.json()["carriedDecision"]


@pytest.mark.parametrize("case", ["decided_out_of_order", "clock_set_back"])
def test_latest_human_reject_is_not_replaced_by_an_earlier_pass(server, monkeypatch, case):  # noqa: F811
    app, api = server
    _, base, _ = goodbad(app, api, "판정 순서 " + case)
    stand_in(monkeypatch, held_pass)
    if case == "decided_out_of_order":
        first = upload(api, base, ["part.png"])
        one = terminal(api, first)
        second = upload(api, base, ["part.png"])
        two = terminal(api, second)
        assert decide(api, second, two, 1, "OK", 0).status_code == 200
        assert decide(api, first, one, 1, "NG", 0).status_code == 200  # the last word on this photo
    else:
        first = upload(api, base, ["part.png"])
        assert decide(api, first, terminal(api, first), 1, "OK", 0).status_code == 200

        class Earlier(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime.now(tz) - timedelta(hours=1)
        with monkeypatch.context() as clock:  # the server clock is corrected backwards
            clock.setattr(inspection, "datetime", Earlier)
            second = upload(api, base, ["part.png"])
            two = terminal(api, second)
        # C1 (adjusted by the worker): no pass is carried, so the later inspection does not repeat the earlier pass
        # whatever the clock says; the photo waits for a person, who rejects it there (its first decision).
        assert rows(api, second)["part.png"][2] is None
        assert decide(api, second, two, 1, "NG", 0).status_code == 200
    third = upload(api, base, ["part.png"])
    terminal(api, third)
    assert passed(api, third) == 0


def test_second_person_disagreement_returns_the_pass_to_review(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, _ = goodbad(app, api, "두 사람 확인")
    api.put(base + "/review/settings", json={"secondCheckPercent": 100, "secondCheckBlind": False}).raise_for_status()
    stand_in(monkeypatch, held_pass)
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    with monkeypatch.context() as person:
        person.setattr(inspection, "actor", lambda request: "first")
        assert decide(api, run, summary, 1, "OK", 0).status_code == 200
    disagree(api, base)
    after = api.get(run).json()
    assert after["counts"].get("OK", 0) == 0 and after["reviewCount"] == 1
    photo, = api.get(run + "/photos").json()["items"]
    assert photo["decision"] is None and photo["returnedForDisagreement"] is True


def test_second_person_disagreement_with_a_trained_model(server, real, monkeypatch):  # noqa: F811
    _, api = server
    _, base, model = real
    api.put(base + "/review/settings", json={"secondCheckPercent": 100, "secondCheckBlind": False}).raise_for_status()
    try:
        run = upload(api, base, ["new.png"], model)
        summary = terminal(api, run)
        # One short run is no reliable classifier: it holds this photo or rejects it, from one training to
        # the next. It never passes it by itself, and the first person's pass is what the second one disputes.
        own = rows(api, run)["new.png"][0]
        assert own in ("REVIEW", "NG")
        with monkeypatch.context() as person:
            person.setattr(inspection, "actor", lambda request: "first")
            assert decide(api, run, summary, 1, "OK", 0, **({"override": True} if own == "NG" else {})).status_code == 200
        assert passed(api, run) == 0   # a pass that waits for its second person is not counted as a pass yet
        disagree(api, base)
        after = api.get(run).json()
        assert after["counts"].get("OK", 0) == 0 and after["reviewCount"] == 1
    finally:
        api.put(base + "/review/settings", json={"secondCheckPercent": 0})


# ------------------------------------------------------------------ guards that held

def test_model_pass_needs_the_criterion_and_a_withdrawn_exception_stops_it(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, _ = goodbad(app, api, "자동 합격 예외")
    stand_in(monkeypatch, model_pass)
    run = upload(api, base, ["a.png", "ng.png"])
    terminal(api, run)
    # No stored evaluation with 30 defects and no manager exception: the model's pass waits for a person.
    assert rows(api, run) == {"a.png": ("REVIEW", "pass_candidate_held", None), "ng.png": ("NG", None, None)}
    assert allow_exception(api, base).status_code == 200
    allowed = upload(api, base, ["a.png", "ng.png"])
    terminal(api, allowed)
    assert rows(api, allowed) == {"a.png": ("OK", None, None), "ng.png": ("NG", None, None)}
    assert allow_exception(api, base, False).status_code == 200
    # The earlier automatic pass is not a person's decision: the same photo is held again.
    again = upload(api, base, ["a.png", "ng.png"])
    terminal(api, again)
    assert rows(api, again) == {"a.png": ("REVIEW", "pass_candidate_held", None), "ng.png": ("NG", None, None)}


@pytest.mark.parametrize("change,reason", [
    ("threshold", "pass_rule_changed"), ("target", "pass_rule_changed"), ("revoke", "pass_candidate_held"),
    ("designation", "model_not_designated"), ("normal", "normal_label_changed")])
def test_change_during_a_running_inspection_stops_later_passes(server, monkeypatch, change, reason):  # noqa: F811
    app, api = server
    _, base, project = goodbad(app, api, "검사 중 변경 " + change)
    gate, entered = threading.Event(), threading.Event()

    def answer(name):
        if name == "b.png":
            entered.set()
            assert gate.wait(30)
        return model_pass(name)
    stand_in(monkeypatch, answer)
    assert allow_exception(api, base).status_code == 200
    run = upload(api, base, ["a.png", "b.png", "c.png", "ng.png"])
    assert entered.wait(30)
    try:  # the model is scoring b.png while the manager changes the project
        if change == "threshold":
            api.patch(base, json={"reviewThreshold": .9}).raise_for_status()
        elif change == "target":
            api.patch(base, json={"missRateTarget": .01}).raise_for_status()
        elif change == "normal":
            save_good_label(api, base, "NG").raise_for_status()
        elif change == "revoke":
            allow_exception(api, base, False).raise_for_status()
        else:
            with store.transaction(project) as state:
                store.add_job(state, "other", "training", last_state="done")
                state["activeModelId"] = "other"
                state["designationHistory"].append(dict(DESIGNATED, id="u", modelId="other"))
    finally:
        gate.set()
    terminal(api, run)
    result = rows(api, run)
    # Decided before the change: a re-check since, and what was said then stands beside it.
    first = next(row for row in api.get(run + "/photos").json()["items"] if row["name"] == "a.png")
    assert result["a.png"] == ("REVIEW", None, None)
    assert (first["recordedVerdict"], first["reasonCode"]) == ("OK", first["handoutStop"]["code"])
    assert result["b.png"] == result["c.png"] == ("REVIEW", reason, None)
    # A reject stands, except when the meaning of the labels themselves changed.
    assert result["ng.png"] == (("REVIEW", reason, None) if change == "normal" else ("NG", None, None))


def test_trial_decision_is_not_carried_into_operation_or_counted_as_production(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, project = goodbad(app, api, "시험 검사 이어받기", designated=False)
    stand_in(monkeypatch, held_pass)
    trial = upload(api, base, ["part.png"])
    summary = terminal(api, trial)
    assert summary["trial"] is True
    assert decide(api, trial, summary, 1, "OK", 0).status_code == 200
    with store.transaction(project) as state:
        state["activeModelId"] = "model"
        state["designationHistory"] = [dict(DESIGNATED)]
    run = upload(api, base, ["part.png"])
    after = terminal(api, run)
    assert after["trial"] is False and rows(api, run) == {"part.png": ("REVIEW", "pass_candidate_held", None)}
    day = after["createdAt"][:10]
    total = api.get(base + "/decision-summary", params={"start": day + "T00:00:00+00:00",
                                                        "end": day + "T23:59:59+00:00"}).json()
    assert (total["trial"], total["passed"], total["waiting"]) == (1, 0, 1)


def test_stale_replayed_and_racing_decisions_are_refused(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, _ = goodbad(app, api, "이전 화면과 경합")
    stand_in(monkeypatch, held_pass)
    run = upload(api, base, ["a.png", "b.png"])
    summary = terminal(api, run)
    url = run + "/photos/1/decision"
    # A screen from before the revision headers rejects the photo; a second stale screen cannot pass it.
    assert api.post(url, json={"decision": "NG"}).status_code == 200
    late = api.post(url, json={"decision": "OK"})
    assert (late.status_code, late.json()["code"]) == (409, "already_decided")
    replay = decide(api, run, summary, 1, "OK", 0)
    assert (replay.status_code, replay.json()["code"]) == (409, "revision_conflict")
    assert api.post(url, json={"decision": "OK", "revision": 1}).status_code == 422  # half of the two revisions
    # Two people decide the other photo at once from the same view: exactly one decision is taken.
    answers = []
    people = [threading.Thread(target=lambda c=c: answers.append((c, decide(api, run, summary, 2, c, 0).status_code)))
              for c in ("OK", "NG", "OK", "NG")]
    for person in people:
        person.start()
    for person in people:
        person.join()
    winner, = [choice for choice, status in answers if status == 200]
    assert sorted(status for _, status in answers) == [200, 409, 409, 409]
    assert api.get(run).json()["counts"] == ({"NG": 2} if winner == "NG" else {"NG": 1, "OK": 1})


def test_failed_inference_cannot_be_confirmed_as_a_pass(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, _ = goodbad(app, api, "처리 실패")

    def answer(name):
        if name == "boom.png":
            raise RuntimeError("inference failed")
        return held_pass(name)
    stand_in(monkeypatch, answer)
    run = upload(api, base, ["boom.png", "fine.png"])
    summary = terminal(api, run)
    assert summary["state"] == "completed" and summary["counts"] == {"REVIEW": 2}
    assert rows(api, run)["boom.png"] == ("REVIEW", "processing_failed", None)
    refused = decide(api, run, summary, 1, "OK", 0)
    assert (refused.status_code, refused.json()["code"]) == (422, "processing_failed")
    assert passed(api, run) == 0


def test_sorting_project_with_a_class_named_ok_reports_no_pass(server, monkeypatch):  # noqa: F811
    app, api = server
    pid = create(api, "분류만")
    base = f"/api/v2/projects/{pid}"
    for label in ("OK", "NG"):
        api.post(base + "/labels", json={"name": label}).raise_for_status()
    save_good_label(api, base, None).raise_for_status()  # the manager: no label means good here
    project = project_of(app, pid)
    with store.transaction(project) as state:
        store.add_job(state, "model", "training", last_state="done")
        state["activeModelId"] = "model"
        state["designationHistory"] = [dict(DESIGNATED)]
    stand_in(monkeypatch, lambda name: dict(prediction="OK", confidence=.99, verdict=None))
    run = upload(api, base, ["a.png"])
    summary = terminal(api, run)
    assert summary["mode"] == "sorting"
    day = summary["createdAt"][:10]
    total = api.get(base + "/decision-summary", params={"start": day + "T00:00:00+00:00",
                                                        "end": day + "T23:59:59+00:00"}).json()
    assert (total["passed"], total["sorted"]) == (0, 1)
    assert api.get(base + "/operation-trends").json()["totals"]["passed"] == 0
    line = api.get(run + "/results.csv").content.decode("utf-8-sig").splitlines()[1]
    assert "분류 · OK" in line and "합격" not in line


def test_held_pass_figures_follow_the_current_human_decision(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, _ = goodbad(app, api, "보류 대조")
    stand_in(monkeypatch, held_pass)
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)

    def hold():
        return api.get(base + "/operation-trends").json()["hold"]
    assert (hold()["held"], hold()["open"]) == (1, 1)
    assert decide(api, run, summary, 1, "NG", 0).status_code == 200  # the model would have passed a defect
    seen = hold()
    assert (seen["confirmedFail"], seen["confirmedPass"], seen["open"], len(seen["misses"])) == (1, 0, 0, 1)
    assert decide(api, run, summary, 1, "OK", 1, override=True).status_code == 200
    seen = hold()
    assert (seen["confirmedFail"], seen["confirmedPass"], seen["open"], seen["misses"]) == (0, 1, 0, [])


def test_missed_defect_figures_match_the_recorded_predictions(server, real):  # noqa: F811
    _, api = server
    _, base, model = real
    result = api.get(base + f"/models/{model}/results").json()
    labels, cells = result["confusion"]["labels"], result["confusion"]["cells"]
    good = labels.index("OK")
    defects = sum(sum(row) for index, row in enumerate(cells) if index != good)
    missed = sum(row[good] for index, row in enumerate(cells) if index != good)
    facts = result["evaluationFacts"]
    assert (facts["split"], facts["total"], facts["defects"], facts["missed"]) == (
        result["split"], result["total"], defects, missed)
    assert facts["overcalls"] == sum(cells[good]) - cells[good][good]
    # The listed wrong photos are the same photos the two counts describe.
    wrong = result["mistakes"]
    assert sum(m["truth"] != "OK" and m["prediction"] == "OK" for m in wrong) == missed
    assert len(wrong) == result["total"] - result["correct"]
    preview = api.get(base + f"/models/{model}/designation-preview").json()
    assert preview["candidate"] == facts


def test_unreadable_photos_wait_for_review_and_cannot_be_passed(server, real):  # noqa: F811
    _, api = server
    _, base, model = real
    whole = png(dot=7)
    files = [("files", ("broken.png", b"not a picture", "image/png")),
             ("files", ("cut.png", whole[:len(whole) // 2], "image/png")),
             ("files", ("empty.png", b"", "image/png")),
             ("files", ("fine.png", whole, "image/png"))]
    sent = api.post(base + f"/models/{model}/inspections/upload", files=files)
    assert sent.status_code == 202, sent.text
    run = base + "/inspections/" + sent.json()["id"]
    summary = terminal(api, run)
    result = rows(api, run)
    # fine.png is the briefly trained model's own call (held or rejected, never passed).
    # The three unreadable files wait for a person whatever the model is.
    counts = summary["counts"]
    assert counts.get("OK", 0) == 0 and counts.get("REVIEW", 0) >= 3 and sum(counts.values()) == 4
    for index, name in enumerate(("broken.png", "cut.png", "empty.png"), 1):
        assert result[name] == ("REVIEW", "unreadable", None)
        refused = decide(api, run, summary, index, "OK", 0)
        assert (refused.status_code, refused.json()["code"]) == (422, "processing_failed")
    assert passed(api, run) == 0
