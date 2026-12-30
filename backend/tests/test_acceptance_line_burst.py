"""Acceptance review: 200 line requests at once while a training runs.

The team listener runs on a real loopback socket (uvicorn on 127.0.0.1, an ephemeral port; nothing else is
contacted). A model is designated as the operating model and a long training of another model is started. Then
200 line requests with the line key arrive at the same moment. Every answer must be one of:

* 200 with a decision: 합격 (pass) only with no busy or failure reason, otherwise 불합격 or 재검; and exactly one
  decision record with the same id, verdict and reasons;
* 429 (the per-peer admission limit, or a line key store that stayed locked past its wait) with the formal refusal
  text and no decision record.

No answer may be a server error or be lost, no record may exist without its answer, and the training is running
when the burst starts and is not disturbed by it: it is still running afterwards and stops cleanly when cancelled,
or it finished as done after the burst began (the training cannot be made to outlast every burst on every machine).
"""
import socket
import threading
import time
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor

import pytest

from backend.tests import fault_harness as h

pytestmark = pytest.mark.usefixtures("opened_release")

BURST = 200


@pytest.fixture
def listener(tmp_path):
    import uvicorn
    from fastapi.testclient import TestClient

    from backend.team_server import make_app

    (tmp_path / "dist" / "assets").mkdir(parents=True)
    (tmp_path / "dist" / "index.html").write_text("frontend", encoding="utf-8")
    app = make_app(tmp_path / "data", tmp_path / "dist", h.ORIGIN)
    app.state.core.state.v2_training_profile = "smoke"
    app.state.accounts.bootstrap("admin", h.PASSWORD)
    client = TestClient(app, base_url=h.ORIGIN)
    login = client.post("/api/session/login", headers={"Origin": h.ORIGIN},
                        json={"username": "admin", "password": h.PASSWORD})
    assert login.status_code == 200, login.text
    headers = {"Origin": h.ORIGIN, "X-CSRF-Token": login.json()["csrf_token"]}
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_level="warning", limit_concurrency=None,
                                           backlog=BURST * 2))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    try:
        yield client, headers, f"http://127.0.0.1:{sock.getsockname()[1]}"
    finally:
        server.should_exit = True
        thread.join(30)
        sock.close()


def test_two_hundred_line_requests_during_training_each_get_one_true_answer(listener):
    import httpx

    from backend.tests.test_api_v2 import png

    client, headers, address = listener
    project = h.create_project(client, headers, "라인 동시 요청")
    h.import_photos(client, headers, project, {"OK": 24, "NG": 24})  # enough for the long training to outlast the burst
    base = f"/api/v2/projects/{project}"
    first = client.post(f"{base}/training", headers=headers, json={"speed": "fast"})
    assert first.status_code == 202, first.text
    model = first.json()["id"]
    assert h.wait_job(client, headers, project, model)["state"] == "done"
    designated = client.put(f"{base}/models/{model}/active", headers=headers, json={"reason": "동시 요청 시험"})
    assert designated.status_code == 200, designated.text
    key = client.post(f"{base}/inference-keys", headers=headers, json={"name": "라인 1"}).json()["key"]
    long = client.post(f"{base}/training", headers=headers, json={"speed": "precise"})
    assert long.status_code == 202, long.text
    training = long.json()["id"]
    h.wait_job(client, headers, project, training, until=("running", "done", "failed", "stopped"))

    photos = [png(dot=3000 + i * 13) for i in range(BURST)]
    gate = threading.Barrier(BURST)

    def send(index):
        with httpx.Client(timeout=60) as http:
            gate.wait()
            response = http.post(f"{address}{base}/models/operating/infer",
                                 headers={"Authorization": f"Bearer {key}"},
                                 files={"file": (f"line-{index}.png", photos[index], "image/png")})
            return response.status_code, response.json()

    before = client.get(f"{base}/jobs/{training}", headers=headers).json()["state"]
    assert before == "running", before
    burst_started = time.time()
    with ThreadPoolExecutor(BURST) as pool:
        answers = list(pool.map(send, range(BURST)))
    view = client.get(f"{base}/jobs/{training}", headers=headers).json()
    during = view["state"]

    problems = []
    decided = {}
    for index, (status, body) in enumerate(answers):
        if status == 200:
            if body["verdict"] not in ("합격", "불합격", "재검"):
                problems.append(f"{index}: verdict {body['verdict']}")
            if body["verdict"] == "합격" and set(body["reasons"]) & {"inference_busy", "timeout", "processing_failed"}:
                problems.append(f"{index}: a pass with {body['reasons']}")
            decided[body["decisionId"]] = body
        elif status == 429:
            if body.get("message") != "요청이 너무 많습니다. 잠시 뒤 다시 시도하십시오.":
                problems.append(f"{index}: 429 with {body}")
        else:
            problems.append(f"{index}: status {status} {str(body)[:200]}")
    records = client.get(f"{base}/decisions", headers=headers, params={"limit": 1000}).json()["items"]
    by_id = {}
    for record in records:
        by_id.setdefault(record["decisionId"], []).append(record)
    for decision_id, body in decided.items():
        kept = by_id.pop(decision_id, [])
        if len(kept) != 1:
            problems.append(f"{decision_id}: {len(kept)} records")
        elif (kept[0]["verdict"], kept[0]["reasons"]) != (body["verdict"], body["reasons"]):
            problems.append(f"{decision_id}: answered {body['verdict']} {body['reasons']}, "
                            f"recorded {kept[0]['verdict']} {kept[0]['reasons']}")
    if by_id:
        problems.append(f"records without an answer: {sorted(by_id)[:5]}")
    assert not problems, problems[:20]
    assert len(decided) >= BURST // 2, f"only {len(decided)} of {BURST} were admitted"
    if during == "done":
        finished = datetime.strptime(view["finishedAt"], "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc).timestamp()
        assert finished >= burst_started, (view["finishedAt"], burst_started)
    else:
        assert during == "running", view
        stopped = client.post(f"{base}/jobs/{training}/cancel", headers=headers)
        assert stopped.status_code == 202, stopped.text
        assert h.wait_job(client, headers, project, training)["state"] == "stopped"
    counts, reasons = {}, {}
    for _, body in answers:
        counts[body.get("verdict", "429")] = counts.get(body.get("verdict", "429"), 0) + 1
        for reason in body.get("reasons") or ():
            reasons[reason] = reasons.get(reason, 0) + 1
    print({"answers": counts, "reasons": reasons, "records": len(decided), "training_after_burst": during})
