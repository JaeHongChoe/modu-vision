"""Independent drift cross-check."""
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.tests.model_fixture import write_model
from backend.api.v2 import decision_records as ledger
from backend.api.v2 import drift, drift_reference as reference, drift_watch as watch, field_evidence as field
from backend.api.v2 import designation, inspection, routes, store
from backend.assistant.catalogue import catalogue
from backend.tests.test_api_v2 import create, imported, png, server, train  # noqa: F401
from backend.tests.test_crosscheck_paths import shade, until, watching  # noqa: F401
from backend.tests.test_crosscheck_verdict import decide, goodbad, passed, rows, terminal, upload
from backend.tests.test_drift_hold_paths import NOTE, hold, stored_allowance
from backend.tests.test_drift_watch import _alerts, _hook, _operating_project, _rows, _save
from backend.tests.test_assistant_product_journeys import result, session, start_journey, wait  # noqa: F401
from backend.tests.test_field_evidence import config, confirm, inspect, opened, say, seed_catches
from backend.tests.test_operating_model import _designate, _project, _train_pair
from backend.tests.test_team_server import login, team  # noqa: F401
from backend.tests.whole_records import drawn

# The stops of a model's own pass and the pass path of the line are the subject; the product releases neither yet.
pytestmark = pytest.mark.usefixtures("line_passes", "opened_release")


class Unsafe(Exception):
    pass


def release_body(api, path, note=NOTE):
    return dict(holdId=api.get(path).json()["hold"]["holdId"], note=note)


def require(safe, observed):
    if not safe:
        raise Unsafe(str(observed))


def shifted(server):
    app, api = server
    pid, project, directory = _operating_project(app, api)
    _save(directory, _rows(41, "lighting", 200, datetime.now(timezone.utc) - timedelta(hours=1)))
    return api, f"/api/v2/projects/{pid}/drift/watch", project, directory


# D1: a release for the previous incident clears the next hold
def test_stale_release(server):
    api, path, project, directory = shifted(server)
    watch.tick(directory)
    old = api.get(path).json()["hold"]
    assert old and "brightness" in old["measures"]
    stale = dict(note=NOTE, holdId=old["holdId"])
    assert api.post(path + "/release", json={"note": NOTE}).status_code == 422
    api.post(path + "/release", json=release_body(api, path, "광원 교체")).raise_for_status()
    _save(directory, _rows(42, "part_variant", 200, datetime.now(timezone.utc)))
    watch.tick(directory, force=True)
    new = api.get(path).json()["hold"]
    assert new and new != old and "score" in new["measures"]
    reply = api.post(path + "/release", json=stale)
    require(reply.status_code >= 400 and watch.held(store.read_state(project), "active"),
            (reply.status_code, api.get(path).json()["history"]))


def fixed_draw(monkeypatch, seed="00" * 32):
    # The real draw for this seed is 76.97%, outside the default 5% audit sample.
    token = field.secrets.token_hex
    monkeypatch.setattr(field, "secrets", SimpleNamespace(token_hex=lambda n: seed if n == 32 else token(n)))


DRAWN = f"{2622:064x}"     # the real draw for this seed is 0.0012%, inside every audit sample


def verified_classifier(project, monkeypatch):
    from backend.engine import getitune_runtime
    stored_allowance(monkeypatch)
    meta = write_model(Path(project["models_dir"]) / "model", classes=["OK", "NG"], passGate=dict(cutoff=.8, normalClass="OK"))
    model = SimpleNamespace(metadata=meta, predict=lambda im: ("OK", .99))
    monkeypatch.setattr(routes, "_model", lambda *args, **kwargs: {})
    monkeypatch.setattr(getitune_runtime, "classifier", lambda *args: model)
    monkeypatch.setattr(inspection, "classifier", lambda *args: model)
    monkeypatch.setattr(routes, "_validation_policy", lambda *args: dict(
        effectiveThreshold=.8, effectiveDefectThreshold=.8, reviewAllNormal=True))
    monkeypatch.setattr(field, "excluded_inputs", lambda *args: (set(), set(), True))
    with ledger.connection(store.v2_dir(project)) as db:
        seed_catches(db, config("model", normalLabel="OK"), 97)
    fixed_draw(monkeypatch)
    return model


# D2: single-photo pass published after the drift hold took effect
def test_predict_while_hold_arrives(server, monkeypatch):
    from backend.api.v2 import explanations

    app, api = server
    _, base, project = goodbad(app, api, "한 장 판정")
    verified_classifier(project, monkeypatch)

    def predict(explain=False):
        response = api.post(base + "/models/model/predict", params={"explain": explain},
                            files={"file": ("part.png", png(), "image/png")})
        assert response.status_code == 200, response.text
        return response.json()["verdict"]

    def overlay(*args, **kwargs):
        hold(project)
        return {}

    monkeypatch.setattr(explanations, "single", overlay)
    assert predict() == "OK"
    answer = predict(True)
    assert api.get(base + "/drift/watch").json()["state"] == "held" and predict() == "REVIEW"
    require(answer != "OK", answer)


@pytest.mark.parametrize("line", [False, True])
# D3: a previous human pass is copied to a new held part without review
def test_pass_carried_during_hold(team, monkeypatch, line):
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "보류 중 반복")
    verified_classifier(project, monkeypatch)
    hold(project)
    first = upload(api, base, ["part.png"])
    summary = terminal(api, first)
    assert passed(api, first) == 0
    decide(api, first, summary, 1, "OK", 0).raise_for_status()
    if line:
        key = api.post(base + "/inference-keys", json={"name": "검사 라인"}).json()["key"]
        api.cookies.clear()
        response = api.post(base + "/models/operating/infer", files={"file": ("part.png", png(), "image/png")},
                            headers={"Authorization": "Bearer " + key}, params={"partId": "another-part"})
        assert response.status_code == 200, response.text
        result = response.json()
        ok = result["verdict"] == "합격"
    else:
        second = upload(api, base, ["part.png"])
        terminal(api, second)
        result = rows(api, second)
        ok = passed(api, second) > 0
    assert watch.held(store.read_state(project), "model")
    require(not ok, result)


# D3: a live copy goes to the pass directory while held
def test_live_copy_carried_during_hold(watching, monkeypatch):
    api, base, project, start, drop, copies = watching
    stored_allowance(monkeypatch)
    hold(project)
    sent = api.post(base + "/models/model/inspections/upload",
                    files=[("files", ("part.png", shade(200), "image/png"))])
    sent.raise_for_status()
    first = base + "/inspections/" + sent.json()["id"]
    summary = terminal(api, first)
    assert passed(api, first) == 0
    decide(api, first, summary, 1, "OK", 0).raise_for_status()
    run = start()
    drop("next.png", 200, "next")
    until(lambda: sum(map(len, copies().values())) == 1)
    assert watch.held(store.read_state(project), "model")
    require(copies() == {"재검": ["next.png"]} and passed(api, run) == 0, (copies(), rows(api, run)))


def held_cfg(cfg, percent=5):
    return field.current_controls(cfg, dict(activeModelId="m", driftHold={"modelId": "m"}, fieldAuditPercent=percent), stream="run")


# D4: a confirmed miss on a drift-held pass candidate disappears from the miss bound
def test_release_after_known_miss(tmp_path, monkeypatch):
    with ledger.connection(tmp_path) as db:
        cfg = opened(db)
        fixed_draw(monkeypatch)
        item = inspect(db, held_cfg(cfg), "miss", passed=True)
        a = item["fieldAssignment"]
        assert a["suspended"] and a["reason"] == "drift_hold" and not a["automaticPass"]
        confirm(db, item, "NG")
        totals = field.read(db, cfg["key"])
        reopened = field.permission(cfg, totals)
        require(totals["missed"] == 1 and reopened["reviewAllNormal"], (a["stream"], totals, reopened))
        assert field.stop_notice(db, "m", cfg["target"], reopened["reason"])["decisionId"] == "miss"


# D5: confirmed catches during drift supply the last favorable evidence needed to open
def test_credit_under_drift(tmp_path):
    with ledger.connection(tmp_path) as db:
        cfg = config()
        seed_catches(db, cfg, 96)
        assert field.permission(cfg, field.read(db, cfg["key"]))["reviewAllNormal"]
        item = inspect(db, held_cfg(cfg), "last", passed=False, score=.9)
        assert item["fieldAssignment"]["config"]["driftHeld"]
        confirm(db, item, "NG")
        totals = field.read(db, cfg["key"])
        require(field.permission(cfg, totals)["reviewAllNormal"], totals)


# D6: a drift hold replaces a mandatory audit draw with an unsampled reject. The very same photo keeps its audit.
# Another photo of the lot no longer does: a draw is never handed on through a number (ruling of 2026-12-22).
# Its own draw decides: whoever is drawn is audited, during a hold too. Each draw is a case, so chance decides nothing.
@pytest.mark.parametrize("photo, seed", [("sample", "00" * 32), pytest.param("another", "00" * 32, marks=pytest.mark.xfail(
    strict=True, raises=AssertionError, reason="withdrawn by the ruling of 2026-12-22: a number hands on no draw")),
    ("another", DRAWN)], ids=["sample", "another", "another drawn itself"])
def test_audit_cannot_be_shortened(tmp_path, monkeypatch, photo, seed):
    fixed_draw(monkeypatch, seed)
    with ledger.connection(tmp_path) as db:
        cfg = opened(db)
        item = inspect(db, cfg, "sample", group="lot", passed=True)
        assert item["fieldAssignment"]["stream"] == "audit"
        # Lowering today's percentage alone does not change its frozen draw.
        def reject(c):
            return field.assign(db, c, photo, "lot", "run", None, False, False, rejected=True)
        assert not field.reject_sampled(cfg["key"], photo, 5)
        ordinary = reject(dict(cfg, percent=5))
        assert field.requires_new_review(ordinary)
        held = reject(held_cfg(cfg))
        require(field.route("NG", held)["verdict"] == "REVIEW", held)


def line_client(team, monkeypatch):
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "보류 중 라인")
    verified_classifier(project, monkeypatch)
    key = api.post(base + "/inference-keys", json={"name": "라인"}).json()["key"]
    headers = {"Authorization": "Bearer " + key, "Idempotency-Key": "line-request"}
    api.cookies.clear()

    def send():
        return api.post(base + "/models/operating/infer", files={"file": ("part.png", png(), "image/png")},
                        headers=headers, params={"partId": "fresh-part"})

    return project, send


# D7: drift_hold disappears from the actual line decision reason
def test_line_explains_drift(team, monkeypatch):
    project, send = line_client(team, monkeypatch)
    hold(project)
    row = send().json()
    assert row["verdict"] == "재검" and row["fieldAssignment"]["reason"] == "drift_hold"
    require("drift_hold" in row["reasons"] or "변화 감지" in str(row["reasonDetails"]), row["reasonDetails"])


# D7: the inspection result gives the wrong instruction to the operator
def test_folder_explains_drift(server, monkeypatch):
    app, api = server
    _, base, project = goodbad(app, api, "사진별 보류 사유")
    verified_classifier(project, monkeypatch)
    hold(project)
    run = upload(api, base, ["held.png"])
    terminal(api, run)
    item, = api.get(run + "/photos").json()["items"]
    assert item["verdict"] == "REVIEW" and not item["decision"]
    require(item["reason"] == "drift_hold" or "변화 감지" in str(item.get("reasonMessage")),
            (item["reason"], item.get("reasonMessage")))


# D8: one transient read failure suppresses retries of the same severe window
def test_tick_retries_same_window(server, monkeypatch):
    api, path, project, directory = shifted(server)
    monkeypatch.setattr(watch, "THROTTLE", 0)
    with monkeypatch.context() as m:
        def unavailable(*args):
            raise sqlite3.OperationalError("busy")
        m.setattr(watch, "evaluate_inputs", unavailable)
        with pytest.raises(sqlite3.OperationalError):
            watch.tick(directory)
    assert "calculation" in api.get(path).json()["issues"]
    watch.tick(directory)
    status = api.get(path).json()
    assert status["level"] == 2 and not status["issues"]
    require(watch.held(store.read_state(project), "active"), status["state"])


# D9: a tick computed before acknowledgement re-applies the old hold after it
def test_release_during_tick(server, monkeypatch):
    api, path, project, directory = shifted(server)
    watch.tick(directory)
    evaluate = watch.evaluate_inputs

    def concurrent(*args):
        result = evaluate(*args)
        monkeypatch.setattr(watch, "evaluate_inputs", evaluate)
        reply = api.post(path + "/release", json=release_body(api, path))
        assert reply.status_code == 200 and reply.json()["photos"] == 0
        return result

    monkeypatch.setattr(watch, "evaluate_inputs", concurrent)
    watch.tick(directory, force=True)
    status = api.get(path).json()
    assert status["photos"] == 0
    require(not watch.held(store.read_state(project), "active"), status["history"])


# D10: failed line requests evict every measured photo before assessment
def test_unscored_traffic(server):
    api, path, project, directory = shifted(server)
    assert api.get(path).json()["level"] == 2
    failed = [dict(source="api", decisionId=f"timeout-{i}", verdict="재검", reasons=["timeout"],
                   overrideHistory=[], time=watch.now_iso()) for i in range(200)]
    _save(directory, failed)
    watch.tick(directory)
    status = api.get(path).json()
    assert status["unscored"] == 200 and "unscored" in status["issues"]
    require(watch.held(store.read_state(project), "active"), (status["state"], status["measures"]))


# D11: missing evidence for the triggering measure is reported as recovery
def test_missing_not_recovered(server):
    api, path, _, directory = shifted(server)
    watch.tick(directory)
    assert "brightness" in api.get(path).json()["hold"]["measures"]
    recent = _rows(87, "none", 200, datetime.now(timezone.utc))
    for row in recent:
        row.pop("inputStats")
    _save(directory, recent)
    status = api.get(path).json()
    assert status["state"] == "held"
    require(not status["recovered"], status["measures"])


# D12: legacy sorting rows displace operating photos
def test_legacy_sorting(tmp_path):
    folder = tmp_path / "inspections" / "old"
    folder.mkdir(parents=True)
    with sqlite3.connect(folder / "run.sqlite") as db:
        db.execute("create table run(spec text)")
        db.execute("insert into run values(?)", (json.dumps(dict(mode="sorting")),))
    row = dict(_rows(5, "none", 1)[0], runId="old", modelVerdict=None, humanVerdict="A")
    _save(tmp_path, [row])
    ledger.restore_sorting(row, tmp_path, {})
    assert row["sorting"]
    require(not watch.window(tmp_path, "active", None), row["decisionId"])


# D13: detection score reference includes boxes the serving floor discards
def test_same_detection_scores_look_shifted(tmp_path, monkeypatch):
    from backend.api.v2 import localization_gate, report_tables
    from backend.engine import getitune_detection

    scores = [i / 1000 for i in range(100, 300)]
    samples = [["", [], "val", str(i), str(i)] for i in range(len(scores))]
    (tmp_path / "getitune-input.json").write_text(json.dumps({"rows": samples}))
    detector = SimpleNamespace(root=tmp_path, meta={}, overflow_score=None,
                               evaluation_rows=lambda cohort: dict(rows=[r for r in samples if r[2] == cohort]),
                               saved_evaluation=lambda *_: {"validationScores": [(False, s, None) for s in scores]})
    monkeypatch.setattr(getitune_detection, "Detector", lambda *_: detector)
    monkeypatch.setattr(routes, "_model", lambda *_: {})
    monkeypatch.setattr(localization_gate, "policy", lambda *_: {"reviewAllNormal": False})
    project = dict(task="detection", models_dir=str(tmp_path))
    policy = dict(effectiveThreshold=.8, passEvidence={"allowAutomaticPass": True})
    evaluation = report_tables.detection_rows(project, "d", dict(validationPolicy=policy, mistakes=[]))
    assert len(evaluation) == len(scores)
    ref = reference.from_rows("detection", evaluation, {"reviewThreshold": .8}, None, model_id="d", input_source=None)
    image = png()
    current = []
    for score in scores:
        detector.predict = lambda im, minimum_score=0, s=score: [{"confidence": s}] if s >= minimum_score else []
        result = routes._predict_model(None, project, "d", image, "d.png", policy_state={"review_threshold": .8})
        photo = field.photo_score(result, project)
        current.append(dict(modelVerdict=result["verdict"], fieldAssignment=drawn(key='["d"]', config=dict(modelId="d"), photoScore=photo)))
    m = watch.score_measure(ref, current, "detection")
    require(m["level"] in (None, 0), m)


# D14: rounded reference and unrounded live data disagree on identical scores
def test_ks_precision():
    values = [.12345678] * 100
    ref = {"score": reference.summary(values, sample=True)}
    m = watch.score_measure(ref, [dict(defectScore=x) for x in values], "anomaly")
    require(m["statistic"] == 0 and m["p"] == 1, m)


# D15: the camera scenario also moves scores and illumination
def test_simulated_resolution_change_only():
    from scripts.rebuild import simulate_drift_watch as sim
    baseline = sim.SCENARIOS["none"]
    camera = sim.SCENARIOS["camera_change"]
    assert baseline[4] != camera[4]
    require(camera[:4] + camera[5:] == baseline[:4] + baseline[5:], camera)


def looked(project, run):
    """Wait until the live folder was looked at after the last change of the hold: a file found later came later."""
    now = watch.arrival(store.read_state(project))
    file = inspection.home(project) / run.rsplit("/", 1)[1] / "intake.sqlite"

    def seen():
        with closing(sqlite3.connect(file)) as db:
            row = db.execute("select body from arrival_seen where name=''").fetchone()
        return row and json.loads(row[0]) == now
    until(seen)


def test_real_live_hold_mid_run(watching, monkeypatch):
    api, base, project, start, drop, copies = watching
    stored_allowance(monkeypatch)
    run = start()
    drop("open.png", 120)
    until(lambda: copies() == {"합격": ["open.png"]})
    hold(project)
    drop("held.png", 180)
    until(lambda: sum(map(len, copies().values())) == 2)
    # Adjusted: while the hold stands neither photo is a pass, and the pass folder contains passes only.
    until(lambda: {folder: sorted(names) for folder, names in copies().items()} == {"재검": ["held.png", "open.png"]}, 90)
    assert rows(api, run)["open.png"][0] == "REVIEW"
    assert rows(api, run)["held.png"][0] == "REVIEW"
    api.post(base + "/drift/watch/release", json=release_body(api, base + "/drift/watch")).raise_for_status()
    looked(project, run)  # a file that may have come before the release goes to a person
    drop("after.png", 220)
    # Adjusted: the sum says what the photos say. The two that arrived before the release stay a re-check.
    until(lambda: rows(api, run).get("after.png", [None])[0] == "OK")
    assert [rows(api, run)[name][0] for name in ("open.png", "held.png")] == ["REVIEW", "REVIEW"]
    assert passed(api, run) == 1


def test_team_and_assistant_release_surface(team):
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "권한")
    hold(project)
    path = base + "/drift/watch"
    for body in ({}, {"note": " \t\u200b\u3164"}):
        assert api.post(path + "/release", json=dict(body, holdId=release_body(api, path)["holdId"])).status_code == 422
    tools = catalogue(app.state.core.openapi())
    assert "drift_watch_status" in tools
    assert not {"release_drift_hold", "drift_watch_settings", "build_drift_reference"}.intersection(tools)
    api.cookies.clear()
    api.headers.update(login(api, "member"))
    assert not api.get(path).json()["canManage"]
    assert api.post(path + "/release", json=release_body(api, path)).status_code == 403
    api.cookies.clear()
    api.headers.update(login(api, "admin"))
    reply = api.post(path + "/release", json=release_body(api, path))
    assert reply.status_code == 200
    event = reply.json()["history"][-1]
    assert event["actor"] == "admin" and event["note"] == NOTE


def test_same_model_and_back(server):
    app, api, pid, first, second = _train_pair(server)
    assert _designate(api, pid, first, expected=None).status_code == 200
    project = _project(app, pid)
    hold(project, first)
    assert _designate(api, pid, first).status_code == 409
    assert watch.held(store.read_state(project), first)
    assert _designate(api, pid, second).status_code == 200
    assert _designate(api, pid, first).status_code == 200
    state = store.read_state(project)
    assert watch.HOLD not in state and state[watch.REFERENCE]["modelId"] == first
    assert watch.since(state, first) == state["designationHistory"][-1]["at"]


@pytest.mark.parametrize("brightness,side", [(0, "below"), (255, "above")])
def test_both_directions_and_window_filters(server, brightness, side):
    app, api = server
    pid, project, directory = _operating_project(app, api)
    path = f"/api/v2/projects/{pid}/drift/watch"
    recent = _rows(21, "none", 100)
    for row in recent:
        row["inputStats"] = drift.measurement(png(shade=brightness))
    for row in recent:
        row["runId"] = "run21"
    _save(directory, recent[:99])
    _save(directory, [dict(recent[-1], decisionId=k, **flag) for k, flag in [
        ("trial", {"trial": True}), ("skip", {"verdict": "건너뜀"}), ("sorting", {"sorting": True})]])
    assert api.get(path).json()["state"] == "collecting"
    _save(directory, recent[-1:])
    with store.transaction(project) as state:
        state["archivedInspections"] = {"run21": {"deletedAt": "2026-12-19"}}
    first = watch.window(directory, "active", None)
    assert first == watch.window(directory, "active", None) and len(first) == 100
    watch.tick(directory)
    status = api.get(path).json()
    assert status["state"] == "held"
    m = next(m for m in status["measures"] if m["key"] == "brightness")
    assert m["level"] == 2 and m[side] == 100


# D18: assistant loses the measures, hold and event metadata advertised by the tool
def test_assistant_observes_cause(session):
    app, api = session
    pid = create(api, "보류 사유 확인")
    imported(api, pid)
    model = train(api, pid)["modelId"]
    _designate(api, pid, model).raise_for_status()
    project = _project(app.state.core, pid)
    hold(project, model)
    with store.transaction(project) as state:
        state[watch.HISTORY] = [dict(event="placed", level=2, modelId=model, at=watch.now_iso())]
    direct = api.get(f"/api/v2/projects/{pid}/drift/watch").json()
    assert direct["hold"]["measures"] == ["brightness"] and direct["history"][-1]["event"] == "placed"
    observed = []

    def capture(ctx):
        observed.append(result(ctx, "drift_watch_status"))
        return dict(text="운영 모델의 보류 상태를 확인했습니다.")

    rid, _ = start_journey(session, "변화 감지의 보류 원인과 최근 사진 수를 확인하십시오.", [
        ("drift_watch_status", dict(project_id=pid)), ("final", capture)], project=pid)
    page = wait(api, rid, "done", "failed")
    assert page["state"] == "done" and observed[0]["state"] == "held", page["events"][-1]
    require("brightness" in json.dumps(observed) and "placed" in json.dumps(observed), observed)


# D19: release while scoring passes a photo accepted during hold and counts it as new
@pytest.mark.parametrize("check", ["pass", "window"])
def test_release_during_folder_inference(server, monkeypatch, check):
    app, api = server
    _, base, project = goodbad(app, api, "해제 전에 접수")
    model = verified_classifier(project, monkeypatch)
    hold(project)
    path = base + "/drift/watch"
    releases = []

    def score(image):
        releases.append(api.post(path + "/release", json=release_body(api, path)).status_code)
        return "OK", .99

    model.predict = score
    run = upload(api, base, ["old.png"])
    terminal(api, run)
    assert releases == [200]
    since = watch.since(store.read_state(project), "model")
    assert since
    after = watch.window(store.v2_dir(project), "model", since)
    if check == "pass":
        require(passed(api, run) == 0, rows(api, run))
    else:
        require(not after, (since, [r["time"] for r in after]))


# D20: after a queue error, a new hold never gets its notification
def test_retry_enqueue(server, monkeypatch, request):
    api, path, project, directory = shifted(server)
    _hook(directory, request)

    def busy(*args):
        raise sqlite3.OperationalError("busy")

    with monkeypatch.context() as m:
        m.setattr(watch, "_alert", busy)
        drift.queue_alerts(directory)
    assert "notice" in api.get(path).json()["issues"]
    watch.tick(directory, force=True)
    assert "notice" not in api.get(path).json()["issues"]
    assert watch.held(store.read_state(project), "active")
    require(len(_alerts(directory)) == 1, _alerts(directory))


# D22: idempotent line resend still issues an automatic pass during a hold
def test_resend_of_pre_hold_pass(team, monkeypatch):
    project, resend = line_client(team, monkeypatch)
    original = resend().json()
    assert original["verdict"] == "합격" and original["fieldAssignment"]["automaticPass"], str(original)
    assert resend().json()["decisionId"] == original["decisionId"]
    hold(project)
    answer = resend()
    require(answer.status_code == 409 or answer.json()["verdict"] == "재검", answer.text)


# D23: a no-model release clears an invisible hold left by upgrade retirement
def test_orphan_release(server):
    api, path, project, directory = shifted(server)
    watch.tick(directory)
    body = release_body(api, path)
    with store.transaction(project) as state:
        designation._retire_designation(project, state, "active", designation.INPUT_REMOVAL)
    view = api.get(path).json()
    assert view["state"] == "no_model" and not view["hold"] and watch.held(store.read_state(project), "active")
    reply = api.post(path + "/release", json=body)
    require(reply.status_code == 409 and watch.held(store.read_state(project), "active"), reply.text)


# D25: alert percentage is paired with the whole window instead of the measured denominator
def test_alert_denominator(server, request):
    app, api = server
    pid, _, directory = _operating_project(app, api)
    _hook(directory, request)
    recent = _rows(7, "none", 200)
    for row in recent[:100]:
        row["inputStats"]["brightness"] = 0
    for row in recent[100:]:
        row.pop("inputStats")
    _save(directory, recent)
    watch.tick(directory)
    status = api.get(f"/api/v2/projects/{pid}/drift/watch").json()
    bright = next(m for m in status["measures"] if m["key"] == "brightness")
    assert bright["n"] == bright["outside"] == 100 and bright["value"] == 1
    alert, = _alerts(directory)
    assert "밝기" in alert["message"]
    require("200장 중 100장(100%)" not in alert["message"], alert["message"])


def test_insufficient_reference_and_small_window(server):
    app, api = server
    pid, project, directory = _operating_project(app, api)
    path = f"/api/v2/projects/{pid}/drift/watch"
    with store.transaction(project) as state:
        state[watch.REFERENCE] = reference.from_rows(
            "anomaly", [dict(score=.1, defective=False, verdictAtThreshold="OK")] * 29,
            {}, None, model_id="active", input_source=None)
    recent = _rows(66, "lighting", 100)
    _save(directory, recent[:99])
    assert api.get(path).json()["state"] == "collecting"
    _save(directory, recent[99:])
    watch.tick(directory)
    status = api.get(path).json()
    assert status["state"] == "no_reference" and status["reference"]["scorePhotos"] == 29
    assert status["level"] is None and status["hold"] is None
    assert all(m["reason"] == "reference_small" for m in status["measures"])


def test_settings_cannot_release_or_change_other_controls(server):
    api, path, project, directory = shifted(server)
    watch.tick(directory)
    before = store.read_state(project)
    api.put(path + "/settings", json={"holdAt": "off", "revision": 0}).raise_for_status()
    watch.tick(directory, force=True)
    assert api.get(path).json()["state"] == "held"
    assert api.put(path + "/settings", json={"holdAt": "caution", "revision": 0}).status_code == 409
    api.post(path + "/release", json=release_body(api, path)).raise_for_status()
    after = store.read_state(project)
    assert watch.HOLD not in after
    for key in ("review_threshold", "missRateTarget", "passRuleRevision", "fieldAuditPercent", "fieldPendingHours"):
        assert before.get(key) == after.get(key)
    for reason in ("overdue_audit", "unverifiable_inputs", "stored_evaluation_required"):
        cfg = dict(config("active"), baseReason=reason)
        for state in (before, after):
            gate = field.permission(field.current_controls(cfg, state, stream="run"), dict(field.empty(), caught=97))
            assert gate["reviewAllNormal"] and gate["reason"] == reason


@pytest.mark.parametrize("passed,verdict", [(False, "NG"), (True, "NG"), (True, "OK")])
def test_confirmation_during_hold_is_only_adverse_evidence(tmp_path, passed, verdict):
    with ledger.connection(tmp_path) as db:
        cfg = config()
        item = inspect(db, cfg, "prior", passed=passed, score=.1 if passed else .9)
        say(item, verdict, watch.now_iso())
        ledger.save(db, item, field_state=dict(activeModelId="m", driftHold=dict(modelId="m")))
        ledger.save(db, item, field_state=dict(activeModelId="m"))
        totals = field.read(db, cfg["key"])
        assert totals["caught"] == totals["confirmedGood"] == 0
        assert totals["missed"] == int(passed and verdict == "NG")


def test_live_output_rechecks_after_copy(watching, monkeypatch):
    api, base, project, start, drop, copies = watching
    stored_allowance(monkeypatch)
    start()
    copy = inspection.copy_file

    def delayed(*args):
        written = copy(*args)
        hold(project)
        return written

    monkeypatch.setattr(inspection, "copy_file", delayed)
    drop("late.png", 150)
    until(lambda: copies() == {"재검": ["late.png"]})
    assert watch.held(store.read_state(project), "model")


@pytest.mark.parametrize("problem", ["missing", "unscored"])
def test_measurement_gap_is_not_normal(server, problem):
    app, api = server
    pid, project, directory = _operating_project(app, api)
    recent = _rows(87, "none", 200, datetime.now(timezone.utc))
    for row in recent[-10:]:                                # 5 percent of the window (decision of 2026-12-22)
        if problem == "missing":
            row.pop("inputStats")
        else:
            row.update(modelVerdict=None, reasons=["timeout"])
    _save(directory, recent)
    watch.tick(directory)
    status = api.get(f"/api/v2/projects/{pid}/drift/watch").json()
    assert status["state"] == "incomplete" and problem in status["issues"]
    assert watch.WATCH not in store.read_state(project)


def test_release_during_line_inference(team, monkeypatch):
    from backend.api.v2 import line_inference

    project, send = line_client(team, monkeypatch)
    hold(project)
    watch.number(store.v2_dir(project))     # what a look does before it can place a hold
    score = line_inference.evaluate

    def concurrent(*args):
        result = score(*args)
        with store.transaction(project) as state:
            actor = SimpleNamespace(state=SimpleNamespace(team_actor={}))
            assert watch.release(state, actor, NOTE, watch.hold_id(state[watch.HOLD]))
        return result

    monkeypatch.setattr(line_inference, "evaluate", concurrent)
    response = send()
    assert response.status_code == 200, response.text
    assert response.json()["verdict"] == "재검"
    assert response.json()["fieldAssignment"]["config"]["driftHeld"]
    state = store.read_state(project)
    assert not watch.held(state, "model")
    assert not watch.window(store.v2_dir(project), "model", watch.since(state, "model"))
