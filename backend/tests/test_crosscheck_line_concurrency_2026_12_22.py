"""A clock step must not erase a drift hold that overlapped an in-flight line decision."""
from datetime import datetime, timedelta

import pytest

from backend.api.v2 import drift_watch, line_inference, store
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import check, line, reviewers  # noqa: F401
from backend.tests.test_drift_hold_paths import NOTE
from backend.tests.test_drift_watch import _request
from backend.tests.test_line_prerequisites_2026_12_22 import own_pass, recorded  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401


@pytest.mark.parametrize("forgotten", [False, True], ids=["in history", "dropped out of the history"])
def test_released_hold_survives_clock_step_before_record(own_pass, monkeypatch, forgotten):  # noqa: F811
    _, _, _, project, send = own_pass
    real_record = line_inference.record_line
    offsets = iter((0, -1))
    events = []

    def interrupt(project, item, *args, **kwargs):
        assert item["verdict"] == "합격"
        arrival = datetime.fromisoformat(item["time"])
        offset = next(offsets)
        result = {"run": dict(level=2, photos=100, input="run", name=None, measures=[dict(key="score", level=2, n=100)])}
        with store.transaction(project) as state:
            assert drift_watch._apply(state, project, item["modelId"], result, {})
            held = state[drift_watch.HOLD]
        assert drift_watch.held(store.metadata(project)[0], item["modelId"])
        # Only the release clock changes. Both writes still commit after scoring and before record_line.
        released_at = (arrival + timedelta(seconds=offset)).isoformat() if offset else drift_watch.now_iso()
        with monkeypatch.context() as patch:
            patch.setattr(drift_watch, "now_iso", lambda: released_at)
            with store.transaction(project) as state:
                assert drift_watch.release(state, _request({}), NOTE, held["holdId"]) == held
        state = store.metadata(project)[0]
        assert not drift_watch.held(state, item["modelId"])
        event = drift_watch.history(state)[-1]
        assert event["event"] == "released" and event["at"] == released_at
        if forgotten:
            with store.transaction(project) as state:
                state[drift_watch.HISTORY] = []
        events.append(offset)
        return real_record(project, item, *args, **kwargs)

    monkeypatch.setattr(line_inference, "record_line", interrupt)
    control = send("clock-forward").raise_for_status().json()
    assert control["verdict"] == recorded(project, control)["verdict"] == "재검"
    answer = send("clock-back").raise_for_status().json()
    record = recorded(project, answer)
    assert events == [0, -1]
    check("합격" not in (answer["verdict"], record["verdict"]), (answer["verdict"], record["verdict"]))
