"""Third security review C, branch fx-verdictout-1: where the comparison of a whole project runs.

Run in a copy of the branch; without its code the file is skipped. The test states the safe behaviour last."""
import asyncio
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from backend.api.v2 import carried
from backend.tests.test_api_v2 import create, png, server  # noqa: F401
from backend.tests.test_crosscheck_verdict import goodbad, held_pass, stand_in
from backend.tests.test_team_server import login, team  # noqa: F401

if not hasattr(carried, "CHECK_FAILED"):
    pytest.skip("the branch fx-verdictout-1 is not merged here", allow_module_level=True)


def test_a_request_does_not_compare_all_inspections_on_the_event_loop(server, monkeypatch):  # noqa: F811
    _, api = server
    project = create(api, name="비교")
    url = "/api/v2/projects/" + project
    if api.get(url).status_code != 200:
        pytest.fail("the project is not readable before the test")
    ran = []
    rebuild = carried.rebuild

    def watched(*args, **kwargs):
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            ran.append("worker thread")
        else:
            ran.append("event loop")
        return rebuild(*args, **kwargs)

    monkeypatch.setattr(carried, "rebuild", watched)
    # The state after a start check that was interrupted or failed.
    with carried._guard:
        carried._built.clear()
    answer = api.patch(url, json={"name": "비교 2"})
    if answer.status_code != 200 or not ran:
        pytest.fail(f"the request did not start the comparison: {answer.status_code} {ran}")
    # Every other project and every line waits while the event loop is busy.
    assert "event loop" not in ran


LINE = "/models/operating/infer"


@pytest.mark.parametrize("path", ("", "/decisions", LINE))
def test_the_other_projects_are_answered_while_one_is_compared(path, team, monkeypatch):  # noqa: F811
    """The project that is compared is refused after a bounded wait, whichever kind of route is asked (the
    rename runs on the event loop); another project, its line too, is answered meanwhile. One thread compares."""
    app, api = team
    api.headers.update(login(api, "admin"))
    stand_in(monkeypatch, held_pass)
    _, slow, project = goodbad(app.state.core, api, "비교 중")
    _, other, _ = goodbad(app.state.core, api, "다른 프로젝트")
    assert api.get(slow).status_code == api.get(other).status_code == 200
    gate, entered, ran = threading.Event(), threading.Event(), []
    rebuild = carried.rebuild

    def held(found, **kwargs):
        if found["id"] == project["id"]:
            ran.append(threading.current_thread().name)
            entered.set()
            assert gate.wait(60)
        return rebuild(found, **kwargs)

    keys = {base: api.post(base + "/inference-keys", json={"name": "라인"}).json()["key"] for base in (slow, other)}
    pc = TestClient(app, base_url=str(api.base_url))   # the line's computer has a key and no session

    def line(base):
        return pc.post(base + LINE, headers={"Authorization": "Bearer " + keys[base]}, files={"file": ("p.png", png(dot=3), "image/png")})

    def ask():
        return line(slow) if path == LINE else api.get(slow + path) if path else api.patch(slow, json={"name": "비교"})

    monkeypatch.setattr(carried, "rebuild", held)
    monkeypatch.setattr(carried, "START_WAIT_SECONDS", 2)
    assert line(other).status_code == 200
    with carried._guard:
        carried._built.discard(carried._key(project))
    try:
        with ThreadPoolExecutor(4) as pool:
            asked = [pool.submit(ask) for _ in range(3)]
            assert entered.wait(30)
            assert (line(other).status_code, api.get(other).status_code) == (200, 200)
            assert not any(answer.done() and answer.result().status_code != 503 for answer in asked)
            refused = [answer.result(30) for answer in asked] + [ask()]
        assert {(answer.status_code, answer.json()["code"]) for answer in refused} == {(503, carried.CHECK_RUNNING)}
        assert api.get(slow + "/start-check").json()["running"]
        assert ran == ["CarriedCompare"]
    finally:
        gate.set()
    deadline = time.monotonic() + 30
    while api.get(slow + "/start-check").json()["running"]:
        assert time.monotonic() < deadline
        time.sleep(.05)
    assert api.get(slow).status_code == 200 and line(slow).status_code == 200 and ran == ["CarriedCompare"]


def test_a_comparison_that_fails_is_not_repeated_by_every_request(server, monkeypatch):  # noqa: F811
    _, api = server
    url = "/api/v2/projects/" + create(api, name="비교 실패")
    assert api.get(url).status_code == 200
    rebuild, ran = carried.rebuild, []

    def broken(*args, **kwargs):
        ran.append(1)
        raise OSError("disk")

    monkeypatch.setattr(carried, "rebuild", broken)
    with carried._guard:
        carried._built.clear()
    answers = [api.get(url) for _ in range(4)]
    assert {(answer.status_code, answer.json()["code"]) for answer in answers} == {(503, carried.CHECK_FAILED)}
    assert len(ran) == 1
    monkeypatch.setattr(carried, "rebuild", rebuild)
    monkeypatch.setattr(carried, "_failed", {key: (time.monotonic(), exc) for key, (_, exc) in carried._failed.items()})
    assert api.get(url).status_code == 200 and not carried._failed
