from concurrent.futures import ThreadPoolExecutor
import threading

import pytest

from backend.api.v2 import line_answers, line_inference
from backend.tests.test_team_server import login, team

pytestmark = pytest.mark.usefixtures("opened_release")  # the server's answers to a line


def test_retry_while_first_request_is_in_flight(team, monkeypatch):
    _, api = team
    admin = login(api, "admin")
    pid = api.post("/api/v2/projects", json={"name":"순서 확인", "task":"classification"}, headers=admin).json()["id"]
    project = f"/api/v2/projects/{pid}"
    key = api.post(project + "/inference-keys", headers=admin, json={"name": "입고 라인"}).json()["key"]
    api.cookies.clear()
    entered, release = threading.Event(), threading.Event()
    take = line_answers.take_request
    def pause_first(*args, **more):
        taken = take(*args, **more)
        if taken.answer is None:
            entered.set()
            assert release.wait(10)
        return taken
    monkeypatch.setattr(line_answers, "take_request", pause_first)
    def post(image=b"first"):
        return api.post(project + "/models/missing/infer", files={"file": ("camera.jpg", image)},
                        headers={"Authorization":"Bearer " + key, "Idempotency-Key":"same-part"})
    with ThreadPoolExecutor(max_workers=1) as thread:
        first = thread.submit(post)
        try:
            assert entered.wait(10)
            pending = post()
            assert pending.status_code == 503 and pending.json()["code"] == "decision_pending"
            assert post(b"other").status_code == 409
        finally:
            release.set()
        original = first.result()
    assert original.status_code == 200 and post().json() == original.json()
    login(api, "admin")
    records = api.get(project + "/decisions").json()["items"]
    assert [r["decisionId"] for r in records] == [original.json()["decisionId"]]


def test_refused_model_can_be_retried_without_creating_a_pending_decision(team, monkeypatch):
    from backend.api.v2.errors import ApiV2Error
    _, api = team
    admin = login(api, "admin")
    pid = api.post("/api/v2/projects", json={"name":"모델 거부", "task":"classification"}, headers=admin).json()["id"]
    project = f"/api/v2/projects/{pid}"
    key = api.post(project + "/inference-keys", headers=admin, json={"name": "입고 라인"}).json()["key"]
    def reject(*args, **kwargs):
        raise ApiV2Error(422, "unsupported_model", "검사 모델을 선택하세요.")
    monkeypatch.setattr(line_inference.routes, "require_model_kind", reject)
    for _ in range(2):
        res = api.post(project + "/models/restoration/infer", files={"file": ("camera.jpg", b"a")},
                       headers={"Authorization":"Bearer " + key, "Idempotency-Key":"part-6"})
        assert res.status_code == 422 and res.json()["code"] == "unsupported_model"
    assert api.get(project + "/decisions").json()["items"] == []
