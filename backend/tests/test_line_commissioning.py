"""Commissioning requests: answered as production would, never part of production history (RC-1)."""
import pytest

from backend.api.v2 import decision_records, field_evidence, line_commissioning
from backend.tests.test_field_evidence import opened
from backend.tests.test_team_server import login, team  # noqa: F401  (pytest fixture)

RUN, OTHER = "0123456789abcdef", "fedcba9876543210"


def setup(api):
    admin = login(api, "admin")
    pid = api.post("/api/v2/projects", json={"name": "시운전", "task": "classification"}, headers=admin).json()["id"]
    base = f"/api/v2/projects/{pid}"
    key = api.post(base + "/inference-keys", headers=admin, json={"name": "검사 라인"}).json()["key"]
    api.cookies.clear()
    return base, {"Authorization": "Bearer " + key}


def infer(api, base, token, run=None, key="part-1"):
    params = {"commissioningRun": run} if run else {}
    return api.post(base + "/models/missing/infer", params=params, files={"file": ("x.png", b"photo")},
                    headers=dict(token, **{"Idempotency-Key": key}))


def test_commissioning_requests_stay_out_of_production(team, tmp_path):
    app, api = team
    base, token = setup(api)
    window = base + "/line-commissioning"
    # Outside a window the marker is never a pass, and nothing is recorded as production.
    closed = infer(api, base, token, RUN)
    assert closed.status_code == 200, closed.text
    assert (closed.json()["verdict"], closed.json()["reasons"]) == ("재검", ["commissioning_closed"])
    assert closed.json()["commissioningRun"] == RUN
    # Only the line key opens a window; a session or no key does not.
    assert api.post(window, json={"run": RUN, "seconds": 60}).status_code == 401
    opened_window = api.post(window, headers=token, json={"run": RUN, "seconds": 60})
    assert opened_window.status_code == 200 and opened_window.json()["open"] is True
    assert api.post(window, headers=token, json={"run": RUN, "seconds": 301}).status_code == 422
    # Another run cannot take over a live window.
    assert api.post(window, headers=token, json={"run": OTHER, "seconds": 60}).status_code == 409
    login(api, "admin")
    shown = api.get(base + "/operations-status").json()["lineCommissioning"]
    assert shown["keyName"] == "검사 라인" and shown["expiresAt"] > shown["openedAt"]
    api.cookies.clear()
    # Inside the window: the same answer production gives this photo, kept apart from production.
    trial = infer(api, base, token, RUN, key="part-2")
    production = infer(api, base, token, key="part-3")
    assert trial.status_code == production.status_code == 200
    assert (trial.json()["verdict"], trial.json()["reasons"]) == (production.json()["verdict"], production.json()["reasons"])
    assert trial.json()["commissioningRun"] == RUN and production.json().get("commissioningRun") is None
    # A commissioning request reserves no request key: the same key later is an ordinary production request.
    again = infer(api, base, token, key="part-2")
    assert again.json()["decisionId"] != trial.json()["decisionId"]
    login(api, "admin")
    recorded = {item["decisionId"] for item in api.get(base + "/decisions").json()["items"]}
    assert recorded == {production.json()["decisionId"], again.json()["decisionId"]}
    queue = str(api.get(base + "/review").json())
    assert trial.json()["decisionId"] not in queue and closed.json()["decisionId"] not in queue
    api.cookies.clear()
    assert api.post(window, headers=token, json={"run": RUN, "seconds": 0}).json()["open"] is False
    assert infer(api, base, token, RUN, key="part-4").json()["reasons"] == ["commissioning_closed"]
    login(api, "admin")
    assert api.get(base + "/operations-status").json().get("lineCommissioning") is None
    # The commissioning answers are kept as commissioning records only.
    ledger, = tmp_path.rglob(decision_records.FILE)
    with decision_records.connection(ledger.parent) as db:
        kept = dict(db.execute("select id, run from mes.commissioning_decisions").fetchall())
    assert len(kept) == 3 and set(kept.values()) == {RUN}
    assert {closed.json()["decisionId"], trial.json()["decisionId"]} <= set(kept)


def test_window_expires_and_is_bound_to_one_run_and_key(tmp_path):
    with decision_records.connection(tmp_path) as db:
        assert line_commissioning.change(db, "k", "검사 라인", RUN, 60, now=1000)["expiresAt"] == 1060
    with decision_records.connection(tmp_path) as db:
        assert line_commissioning.live(db, RUN, "k", now=1059)
        assert not line_commissioning.live(db, RUN, "other-key", now=1059)
        assert not line_commissioning.live(db, OTHER, "k", now=1059)
        assert not line_commissioning.live(db, RUN, "k", now=1060)
    with decision_records.connection(tmp_path) as db:
        # An expired window no longer blocks another run.
        assert line_commissioning.change(db, "k", None, OTHER, 30, now=1061)["open"]
    with decision_records.connection(tmp_path) as db:
        renewed = line_commissioning.change(db, "k", None, OTHER, 30, now=1080)
        assert renewed["expiresAt"] == 1110 and line_commissioning.current(db, now=1100)["openedAt"] == 1061


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("audit", [True, False])
def test_commissioning_draws_no_audit_sample(tmp_path, audit):
    """With the gate open and a 100% audit, production draws an audit sample; commissioning does not, and the
    photo gets the answer an unsampled photo gets."""
    with decision_records.connection(tmp_path) as db:
        cfg = opened(db)
        assigned = field_evidence.assign(db, cfg, "photo", "part", "line", None, False, True, audit=audit)
    assert assigned["stream"] == ("audit" if audit else "unsampled")
    assert assigned["automaticPass"] is (not audit)
