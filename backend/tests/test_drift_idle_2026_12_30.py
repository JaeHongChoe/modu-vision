"""What the change watch says of a project in which nothing happens (R679). The clock is moved by the test."""
import time
from types import SimpleNamespace

import pytest

from backend.api.v2 import decision_records, drift_gate, drift_watch as watch, store
from backend.tests.test_api_v2 import server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import (  # noqa: F401  (stored_evaluation_pass: autouse fixture)
    goodbad, model_pass, passed, stand_in, stored_evaluation_pass, terminal, upload,
)
from backend.tests.test_drift_hold_paths import stored_allowance
from backend.tests.test_drift_watch import _operating_project
from backend.tests.test_review_claude_drift_2026_12_22 import by_name, earn, reference

pytestmark = pytest.mark.usefixtures("real_watch")
ROUND = watch.THROTTLE + .5      # the loop asks every half second, and a project is looked at again after THROTTLE


@pytest.fixture
def idle(monkeypatch):
    """``idle(directory, seconds, ask)``: the rounds of the loop, and ``ask`` just before each next one. Returns what the
    rounds did: when a full look was made, and when the last one was renewed."""
    clock, did = [time.monotonic()], dict(looks=[], renewed=[])
    for module in (watch, drift_gate):
        monkeypatch.setattr(module, "time", SimpleNamespace(monotonic=lambda: clock[0], time=time.time, sleep=time.sleep))
    monkeypatch.setattr(watch, "_SEEN", {})
    evaluate, refresh = watch.evaluate_inputs, drift_gate.refresh

    def rounds(directory, seconds=35, ask=lambda: None):
        with decision_records.connection(directory):
            pass        # a project without a ledger is not looked at
        with monkeypatch.context() as counted:
            counted.setattr(watch, "evaluate_inputs", lambda *a: (did["looks"].append(clock[0]), evaluate(*a))[1])
            counted.setattr(drift_gate, "refresh", lambda *a: (did["renewed"].append(clock[0]), refresh(*a))[1])
            began = clock[0]
            while clock[0] - began < seconds:
                watch.tick(directory)
                clock[0] += ROUND - .1
                with monkeypatch.context() as asked:
                    asked.setattr(watch, "evaluate_inputs", evaluate)      # the page's own reading is no look
                    ask()
                clock[0] += .1
        return did
    return rounds


@pytest.mark.parametrize("kind, state", [("no model", "no_model"), ("no baseline", "no_reference"), ("baseline", "collecting")])
def test_an_idle_project_keeps_its_state_and_costs_one_small_write(server, idle, kind, state):  # noqa: F811
    app, api = server
    pid, project, directory = _operating_project(app, api)
    with store.transaction(project) as stored:
        if kind != "baseline":
            stored.pop(watch.REFERENCE)
        if kind == "no model":
            stored["activeModelId"] = None
    said = []

    def ask():
        answer = api.get(f"/api/v2/projects/{pid}/drift/watch").json()
        said.append((answer["state"], answer["issues"]))
    did = idle(directory, ask=ask)
    assert said == [(state, [])] * 14
    assert len(did["looks"]) == 1       # the first one; nothing changed after it
    moments = [did["looks"][0], *did["renewed"]]
    assert len(moments) > 2 and all(b - a > drift_gate.STALL / 3 for a, b in zip(moments, moments[1:]))


@pytest.mark.usefixtures("opened_release")
def test_a_renewed_look_without_a_baseline_opens_nothing(server, idle, monkeypatch):  # noqa: F811
    app, api = server
    stand_in(monkeypatch, model_pass)
    _, base, project = goodbad(app, api, "기준 없는 모델")
    stored_allowance(monkeypatch)
    directory, reasons = store.v2_dir(project), []
    with store.transaction(project) as state:
        state.pop(watch.REFERENCE, None)
    did = idle(directory, ask=lambda: reasons.extend(
        watch.unwatched(store.metadata(project)[0], "model", stream) for stream in (watch.RUN, watch.ANY_INPUT)))
    assert did["renewed"] and set(reasons) == {watch.NO_REFERENCE}
    assert drift_gate.looking(drift_gate.read(directory)) and not drift_gate.read(directory)["confirmed"]
    run = upload(api, base, ["a.png"])
    terminal(api, run)
    assert passed(api, run) == 0 and by_name(api, run)["a.png"]["verdict"] == "REVIEW"

    # The same photo passes once the input has earned it: nothing else held it above.
    reference(project)
    idle(directory, seconds=1)          # the baseline that appeared gets a full look
    assert len(did["looks"]) == 2
    earn(project, watch.RUN)
    run = upload(api, base, ["b.png"])
    terminal(api, run)
    assert passed(api, run) == 1
