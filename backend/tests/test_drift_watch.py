"""Drift watch: the measures on known distributions, the levels on synthetic streams, the hold through the existing
automatic-pass gate (safe direction only), the routes, and persistence across restart, backup and restore."""
import json
import math
import random
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.api.v2 import decision_records as ledger
from backend.api.v2 import drift_measures as dm
from backend.api.v2 import drift_watch as watch
from backend.api.v2 import field_evidence as evidence
from backend.api.v2 import store
from backend.api.v2.drift_reference import evaluation_score, from_rows, ledger_call, ledger_score
from backend.tests.test_api_v2 import create, server  # noqa: F401  (server is a module fixture)
from backend.tests.whole_records import drawn
from scripts.rebuild import simulate_drift_watch as sim

# The stops of a model's own pass are the subject: with the value closed they would hold for the lock alone.
pytestmark = pytest.mark.usefixtures("opened_release")

# ---------------------------------------------------------------- measures on known distributions


def test_ks_statistic_and_p_value_on_known_samples():
    assert dm.ks_2samp([1, 2, 3], [1, 2, 3]) == (0., 1.)
    d, p = dm.ks_2samp(range(50), range(100, 150))
    assert d == 1 and p < 1e-10
    # Ten values against the same ten shifted by five: the empirical distributions differ by at most one half.
    d, p = dm.ks_2samp(range(10), range(5, 15))
    en = math.sqrt(10 * 10 / 20)
    lam = (en + .12 + .11 / en) * .5
    assert d == .5 and p == pytest.approx(2 * sum((-1) ** (j - 1) * math.exp(-2 * j * j * lam * lam) for j in range(1, 60)))
    scipy = pytest.importorskip("scipy.stats")
    rng = random.Random(1)
    a, b = [rng.gauss(0, 1) for _ in range(300)], [rng.gauss(.3, 1) for _ in range(200)]
    ours, theirs = dm.ks_2samp(a, b), scipy.ks_2samp(a, b, method="asymp")
    assert ours[0] == pytest.approx(theirs.statistic) and ours[1] == pytest.approx(theirs.pvalue, rel=.25)


def test_ks_p_value_is_calibrated_under_no_change_and_conservative_with_ties():
    rng = random.Random(20261219)
    small = sum(dm.ks_2samp([rng.random() for _ in range(100)], [rng.random() for _ in range(100)])[1] < .05
                for _ in range(1000))
    assert 20 <= small <= 60      # nominal 50 of 1,000
    tied = sum(dm.ks_2samp([rng.randrange(4) for _ in range(100)], [rng.randrange(4) for _ in range(100)])[1] < .05
               for _ in range(1000))
    assert tied <= 60
    shifted = sum(dm.ks_2samp([rng.gauss(0, 1) for _ in range(100)], [rng.gauss(1, 1) for _ in range(200)])[1] < 1e-4
                  for _ in range(200))
    assert shifted >= 195


def test_psi_on_known_counts_and_shifts():
    p, q = 50.5 / 101, 80.5 / 101
    assert dm.psi([50, 50], [80, 20]) == pytest.approx((q - p) * math.log(q / p) + ((1 - q) - p) * math.log((1 - q) / p))
    assert dm.psi([10, 10], [0, 0]) is None
    rng = random.Random(3)
    reference = sorted(rng.gauss(0, 1) for _ in range(20000))
    cuts = dm.edges(reference)
    assert len(cuts) == 9
    same = dm.psi(dm.counts(reference, cuts), dm.counts([rng.gauss(0, 1) for _ in range(20000)], cuts))
    half = dm.psi(dm.counts(reference, cuts), dm.counts([rng.gauss(.5, 1) for _ in range(20000)], cuts))
    assert same < .005 and .2 < half < .32   # half a standard deviation is the textbook "significant" PSI
    assert len(dm.edges([0.] * 80 + [1.] * 20)) < 9   # ties collapse to fewer bins


def test_beta_binomial_tail_against_direct_sums_and_the_binomial_limit():
    def direct(x, n, a, b):
        norm = math.lgamma(a) + math.lgamma(b) - math.lgamma(a + b)
        return sum(math.comb(n, k) * math.exp(math.lgamma(k + a) + math.lgamma(n - k + b) - math.lgamma(n + a + b)
                                              - norm) for k in range(x, n + 1))
    for x, n, a, b in ((0, 20, 2, 5), (3, 20, 2, 5), (15, 20, 2, 5), (7, 200, 1.5, 98.5), (190, 200, 9, 1)):
        assert dm.betabinom_sf(x, n, a, b) == pytest.approx(direct(x, n, a, b), abs=1e-12)
    assert dm.betabinom_sf(0, 10, 1, 1) == 1 and dm.betabinom_sf(11, 10, 1, 1) == 0
    binomial = sum(math.comb(100, k) * .03 ** k * .97 ** (100 - k) for k in range(8, 101))
    assert dm.betabinom_sf(8, 100, 3e5, 97e5) == pytest.approx(binomial, rel=1e-3)


def test_range_test_is_exact_under_no_change():
    rng = random.Random(7)
    outside = expected = 0
    tails = []
    for _ in range(3000):
        reference = dm.range_reference(sorted(rng.gauss(0, 1) for _ in range(100)))
        result = dm.range_test(reference, [rng.gauss(0, 1) for _ in range(50)])
        outside += result["outside"]
        expected = result["expected"]
        tails.append(result["p"])
    assert outside / (3000 * 50) == pytest.approx(expected, rel=.1)     # 2/101 per photo
    assert sum(p < .01 for p in tails) <= 3000 * .012


def test_rate_test_widens_with_a_small_reference():
    assert dm.rate_test(5, 100, 10, 200)["p"] > .3        # the same 5 % rate
    assert dm.rate_test(5, 100, 40, 200)["p"] < 1e-3      # four times as many
    assert dm.rate_test(1, 20, 20, 200)["p"] > dm.rate_test(10, 200, 20, 200)["p"]   # same rate, smaller cohort


# ---------------------------------------------------------------- reference and window rows


def test_scores_agree_between_evaluation_rows_and_the_ledger():
    assert evaluation_score("classification", dict(prediction="good", confidence=.9), "good") == pytest.approx(.1)
    assert evaluation_score("classification", dict(prediction="crack", confidence=.8), "good") == .8
    assert evaluation_score("classification", dict(prediction="good", confidence=.9), None) is None
    assert evaluation_score("detection", dict(score=None, verdictAtThreshold="OK"), None) == 0.
    assert evaluation_score("anomaly", dict(score=.4), None) == .4
    assert ledger_score("classification", dict(defectScore=.1)) == .1
    assert ledger_score("classification", dict(prediction="good", score=.9, policy=dict(normalLabel="good"))) \
        == pytest.approx(.1)
    assert ledger_score("detection", dict(fieldAssignment=drawn(key='["m"]', config=dict(modelId="m"), photoScore=.7))) == .7
    assert ledger_score("detection", dict(fieldPhotoScore=.6)) == .6
    assert ledger_score("segmentation", dict(regions=[], modelVerdict="OK")) == 0.
    assert ledger_score("segmentation", dict(regions=[dict(confidence=.2), dict(confidence=.5)],
                                             modelVerdict="NG")) == .5
    assert ledger_call(dict(modelVerdict="REVIEW", modelWouldPass=True)) == "pass"
    assert ledger_call(dict(modelVerdict="NG")) == "reject"
    assert ledger_call(dict(modelVerdict="REVIEW", modelWouldPass=False)) == "review"
    assert ledger_call(dict(modelVerdict=None)) is None


def test_the_reference_keeps_no_photo_identifier_and_uses_good_photos_for_scores():
    rows = [dict(photoId=f"secret-{i}", name=f"line-{i}.png", defective=i % 4 == 0, score=i / 100,
                 verdictAtThreshold="NG" if i % 4 == 0 else "OK") for i in range(80)]
    reference = from_rows("anomaly", rows, {}, None, model_id="m", input_source="training")
    text = json.dumps(reference)
    assert "secret" not in text and "line-" not in text
    assert reference["score"]["m"] == reference["calls"]["m"] == 60 and reference["score"]["defects"] == 20
    assert reference["calls"] == dict(m=60, review=0, reject=0) and reference["inputs"] is None


def _rows(seed, scenario, n, start=None):
    rng = random.Random(seed)
    start = start or datetime(2026, 12, 18, tzinfo=timezone.utc)
    out = []
    for i in range(n):
        row = sim.photo(rng, scenario)
        out.append(dict(row, decisionId=f"run{seed}-{scenario}-{i}", time=(start + timedelta(seconds=i)).isoformat(),
                        source="run", verdict="재검", reasons=[], overrideHistory=[]))
    return out


def test_no_statement_before_the_minimum_and_without_a_reference():
    reference = sim.reference(random.Random(1))
    few = watch.assess(reference, _rows(1, "lighting", watch.MIN_WINDOW - 1), "anomaly")
    assert few["level"] is None and {m["reason"] for m in few["measures"]} == {"window_small"}
    small = sim.reference(random.Random(1), good=watch.MIN_REFERENCE - 1)
    result = watch.assess(small, _rows(1, "part_variant", 200), "anomaly")
    by_key = {m["key"]: m for m in result["measures"]}
    assert by_key["score"]["reason"] == "reference_small" and by_key["score"]["level"] is None
    assert watch.assess(None, _rows(1, "none", 200), "anomaly")["level"] is None


@pytest.mark.parametrize("scenario, level, keys", [
    ("lighting", 2, {"score", "brightness"}),
    ("lens_dirt", 2, {"sharpness"}),
    ("part_variant", 2, {"score"}),
    ("camera_change", 2, {"pixels"}),
])
def test_a_shifted_window_raises_its_level_and_names_the_measure(scenario, level, keys):
    reference = sim.reference(random.Random(11))
    result = watch.assess(reference, _rows(12, scenario, watch.WINDOW), "anomaly")
    raised = {m["key"] for m in result["measures"] if m["level"]}
    assert result["level"] == level and keys <= raised, result
    if scenario == "camera_change":   # a different resolution alone is enough: the model was not evaluated on it
        assert [m["key"] for m in result["measures"] if m["level"] == 2] == ["pixels"]


def test_an_unshifted_window_of_the_same_size_stays_normal():
    reference = sim.reference(random.Random(11))
    result = watch.assess(reference, _rows(12, "none", watch.WINDOW), "anomaly")
    assert result["level"] == 0, [m for m in result["measures"] if m["level"]]


def test_false_alarm_and_detection_rates_over_many_seeds():
    """Every look of a sliding window counts: a stream alarms falsely if any look of 800 photos does."""
    null = sim.rates("none", 200)
    assert null["caution"] <= .02 and null["severe"] == 0, null
    for scenario in ("lighting", "lens_dirt", "part_variant"):
        shifted = sim.rates(scenario, 40)
        assert shifted["severe"] >= .95 and shifted["severeDelay"] <= 150, shifted
    print("drift watch rates:", null, [sim.rates(s, 40) for s in ("camera_change", "subtle_score")])


# ---------------------------------------------------------------- the hold through the automatic-pass gate


def _config(model="m"):
    facts = dict(independentDefects=12, independentMisses=0, missRateUpper95=None, threshold=.8, reason=None)
    return evidence.configuration(model, facts, dict(activeModelId=model, fieldAuditPercent=1))


@pytest.fixture(autouse=True)
def verify_watch_gate():
    """Every statistical or lifecycle scenario must run with both safety connections intact."""
    from backend.api.v2 import designation
    state = dict(photoLabels=[], activeModelId="m", driftHold=dict(modelId="m"))
    assert evidence.permission(evidence.current_controls(_config(), state, stream="run"),
                               dict(evidence.empty(), caught=97))["reason"] == evidence.DRIFT_HOLD
    assert designation.pass_criterion(state, "m", {"split": "test", "defects": 10000, "missed": 0})["reason"] == watch.CRITERION_REASON


def _random_field(rng):
    caught, missed = rng.choice((0, 30, 97, 200)), rng.choice((0, 0, 1))
    field = dict(evidence.empty(), caught=caught, missed=missed)
    if rng.random() < .2:
        field.update(pendingDeadline=0., pendingSince=0.)
    if missed and rng.random() < .5:
        field.update(observedPassMiss=True, auditMissed=rng.random() < .5)
    return field


def test_the_drift_hold_never_opens_or_replaces_another_reason():
    """With driftHold set, no input produces an open gate that would not also be open without it."""
    rng = random.Random(20261219)
    base = _config()
    seen_open = 0
    for _ in range(3000):
        config = dict(base, watchHeld=None, baseReason=rng.choice((None, None, "miss_bound_exceeded", "scratch_initialization")),
                      storedPassHeld=rng.random() < .2, designationMismatch=rng.random() < .1,
                      inputsKnown=rng.choice((True, True, False)), version=rng.choice((2, 2, 2, 1)),
                      target=rng.choice((.05, .1)))
        field = _random_field(rng)
        without = evidence.permission(dict(config, driftHeld=False), field, at=1.)
        controls = evidence.current_controls(config, dict(activeModelId="m", driftHold=dict(modelId="m")), stream="run")
        held = evidence.permission(dict(config, driftHeld=controls["driftHeld"]), field, at=1.)
        assert held["reviewAllNormal"] or not without["reviewAllNormal"]
        assert held["verified"] <= without["verified"]
        if without["reason"] is not None:
            assert held["reason"] == without["reason"]      # never replaces another reason
        else:
            seen_open += 1
            assert held["reason"] == evidence.DRIFT_HOLD and held["reviewAllNormal"]
    assert seen_open > 100


def test_current_controls_read_the_hold_of_the_same_model_only():
    assert evidence.current_controls(_config(), dict(activeModelId="m", driftHold=dict(modelId="m")), stream="run")["driftHeld"]
    assert not evidence.current_controls(_config(), dict(activeModelId="m", driftHold=dict(modelId="x")), stream="run")["driftHeld"]
    assert not evidence.current_controls(_config(), dict(activeModelId="m"), stream="run")["driftHeld"]


def test_held_photos_that_would_pass_go_to_review_and_rejects_stay_rejects(tmp_path):
    verified = dict(evidence.empty(), caught=97)
    with ledger.connection(tmp_path) as db:
        key = _config()["key"]
        db.execute("insert into mes.field_summary(key,body) values(?,?)", (key, json.dumps(verified)))
        open_state, held_state = dict(activeModelId="m"), dict(activeModelId="m", driftHold=dict(modelId="m"))
        # Only the hold itself is asked about here: the input counts as confirmed by the watch.
        free = [evidence.assign(db, dict(evidence.current_controls(_config(), open_state, stream="run"), watchHeld=None), f"{i:064x}",
                                None, "run", None, False, True) for i in range(40)]
        assert sum(a["automaticPass"] for a in free) >= 30   # the gate is open without the hold
        for i in range(40):
            config = dict(evidence.current_controls(_config(), held_state, stream="run"), watchHeld=None)
            passing = evidence.assign(db, config, f"{1000 + i:064x}", None, "run", None, False, True)
            assert passing["automaticPass"] is False and passing["reason"] == evidence.DRIFT_HOLD
            assert evidence.route("OK", passing)["verdict"] == "REVIEW"
            rejecting = evidence.assign(db, config, f"{2000 + i:064x}", None, "run", None, False, False, rejected=True)
            update = evidence.route("NG", rejecting)
            assert rejecting["automaticPass"] is False and update["verdict"] in ("NG", "REVIEW")


def _request(actor=None):
    return SimpleNamespace(state=SimpleNamespace(team_actor=actor))


def test_release_removes_only_the_drift_hold_and_is_recorded():
    state = dict(activeModelId="m", driftHold=dict(modelId="m", level=2, placedAt="t", measures=["score"]),
                 passRuleRevision=3, autoPassMinimumDefects=40, inspectionRegionHold=dict(regionHold="x"),
                 fieldPendingHours=12)
    before = {k: v for k, v in state.items() if k != watch.HOLD}
    released = watch.release(state, _request(dict(username="manager", administrator=False, id="u1")), "조명을 교체함", watch.hold_id(state[watch.HOLD]))
    assert released["level"] == 2 and watch.HOLD not in state
    assert {k: v for k, v in state.items() if k in before} == before
    event = state[watch.HISTORY][-1]
    assert event["event"] == "released" and event["actor"] == "manager" and event["note"] == "조명을 교체함"
    assert state["accessHistory"][-1]["event"] == "drift_hold_release"
    assert watch.release(state, _request(), "다시", "m/t") is None


def test_only_a_manager_may_change_or_release():
    from backend.api.v2 import drift
    from backend.api.v2.errors import ApiV2Error

    member = dict(administrator=False, id="u2", username="worker")
    with pytest.raises(ApiV2Error) as refused:
        drift._require_manager(dict(projectRoles={"u2": "operator"}), _request(member))
    assert refused.value.status == 403
    drift._require_manager(dict(projectRoles={"u2": "manager"}), _request(member))
    drift._require_manager({}, _request(None))   # the local single-user token is the administrator


def test_a_new_designation_ends_the_hold_and_replaces_the_reference():
    state = dict(driftHold=dict(modelId="a"), driftWatch=dict(modelId="a", level=2),
                 driftReference=dict(modelId="a"))
    watch.designated(state, "b", dict(modelId="b", builtAt="t"))
    assert watch.HOLD not in state and watch.WATCH not in state and state[watch.REFERENCE]["modelId"] == "b"
    assert state[watch.HISTORY][-1]["event"] == "designation_cleared"
    watch.designated(state, "c", None)
    assert watch.REFERENCE not in state


# ---------------------------------------------------------------- the background watch and the routes


def _operating_project(app, api, task="anomaly"):
    from backend.tests.test_operating_model import _project

    pid = create(api, "변화 감지", task)
    project = _project(app, pid)
    with store.transaction(project) as state:
        store.add_job(state, "active", "training", last_state="done")
        state["activeModelId"] = "active"
        state["driftReference"] = dict(sim.reference(random.Random(5)), modelId="active")
    return pid, project, store.v2_dir(project)


def _save(directory, rows):
    with ledger.connection(directory) as db:
        for row in rows:
            ledger.save(db, dict(row, modelId="active", project="p"))


def _hook(directory, request):
    import socket
    listener = socket.create_server(("localhost", 0))
    request.addfinalizer(listener.close)
    with ledger.connection(directory) as db:
        db.execute("insert or replace into mes.hook values(1,?,'test')",
                   (f"http://localhost:{listener.getsockname()[1]}/hook",))


def _alerts(directory):
    with ledger.connection(directory) as db:
        return [b for b in (json.loads(r[0]) for r in db.execute("select body from mes.outbox"))
                if b.get("type") == "drift_watch"]


def test_a_shifted_stream_holds_automatic_pass_and_an_unshifted_one_does_not(server, request):  # noqa: F811
    app, api = server
    pid, project, directory = _operating_project(app, api)
    _hook(directory, request)
    base = f"/api/v2/projects/{pid}/drift/watch"
    assert api.get(base).json()["state"] == "collecting"
    start = datetime.now(timezone.utc) - timedelta(hours=2)
    _save(directory, _rows(21, "none", 200, start))
    watch.tick(directory, force=True)
    shown = api.get(base).json()
    assert shown["state"] == "normal" and shown["photos"] == 200 and shown["hold"] is None, shown
    assert not _alerts(directory) and not store.read_state(project).get(watch.HOLD)
    _save(directory, _rows(22, "lighting", 200, start + timedelta(hours=1)))
    watch.tick(directory, force=True)
    shown = api.get(base).json()
    assert shown["state"] == "held" and shown["hold"]["level"] == 2, shown
    assert "brightness" in shown["hold"]["measures"] and shown["chart"]["key"] in ("score", "brightness")
    alert, = _alerts(directory)
    assert alert["state"] == "held" and alert["modelId"] == "active" and "최근 사진 200장" in alert["message"]
    # The hold reaches the automatic-pass gate of every inspection path through the stored project state.
    assert evidence.current_controls(_config("active"), store.read_state(project), stream="run")["driftHeld"]
    # A recovered measure does not lift the hold.
    _save(directory, _rows(23, "none", 200, start + timedelta(hours=1, minutes=30)))
    watch.tick(directory, force=True)
    shown = api.get(base).json()
    assert shown["state"] == "held" and shown["recovered"] is True and shown["level"] == 0


def test_a_look_that_ends_at_a_full_window_leaves_the_ledger_free(tmp_path, monkeypatch):
    """The reading stops at the last photo of the window. Nothing of it may stay open behind the closed connection: the
    ledger would be locked for the notice of this very look and for every inspection."""
    _save(tmp_path, _rows(21, "none", 250))
    left = []
    monkeypatch.setattr(sys, "unraisablehook", left.append)
    assert len(watch.window(tmp_path, "active", None)) == watch.WINDOW
    with closing(sqlite3.connect(tmp_path / ledger.FILE, timeout=0, isolation_level=None)) as other:
        other.execute("begin exclusive")
        other.execute("rollback")
    assert not left, left


def test_a_caution_warns_and_holds_only_when_configured(server, request):  # noqa: F811
    app, api = server
    pid, project, directory = _operating_project(app, api)
    _hook(directory, request)
    base = f"/api/v2/projects/{pid}/drift/watch"
    changed = _rows(31, "none", 200)
    for row in changed[:40]:                                # one photo in five out of the brightness range
        row["inputStats"] = dict(row["inputStats"], brightness=0)
    _save(directory, changed)
    watch.tick(directory, force=True)
    shown = api.get(base).json()
    assert shown["state"] == "caution" and shown["level"] == 1 and shown["hold"] is None, shown
    assert [a["state"] for a in _alerts(directory)] == ["caution"]
    stale = api.put(base + "/settings", json=dict(holdAt="caution", revision=5))
    assert stale.status_code == 409
    saved = api.put(base + "/settings", json=dict(holdAt="caution", revision=0))
    assert saved.json() == dict(holdAt="caution", revision=1)
    watch.tick(directory, force=True)
    assert api.get(base).json()["state"] == "held"
    assert [a["state"] for a in _alerts(directory)] == ["caution", "held"]


def test_release_needs_a_note_restarts_the_watch_and_a_later_change_holds_again(server):  # noqa: F811
    app, api = server
    pid, project, directory = _operating_project(app, api)
    base = f"/api/v2/projects/{pid}/drift/watch"
    start = datetime.now(timezone.utc) - timedelta(hours=3)
    _save(directory, _rows(41, "part_variant", 200, start))
    watch.tick(directory, force=True)
    assert api.get(base).json()["state"] == "held"
    other = dict(passRuleRevision=store.read_state(project).get("passRuleRevision"),
                 activeModelId="active")
    incident = api.get(base).json()["hold"]["holdId"]
    assert api.post(base + "/release", json=dict(holdId=incident, note="   ")).status_code == 422
    released = api.post(base + "/release", json=dict(holdId=incident, note="새 부품 사양을 확인함"))
    assert released.status_code == 200, released.text
    assert released.json()["state"] == "collecting" and released.json()["history"][-1]["event"] == "released"
    state = store.read_state(project)
    assert watch.HOLD not in state and {k: state.get(k) for k in other} == other
    assert state["accessHistory"][-1]["event"] == "drift_hold_release"
    assert api.post(base + "/release", json=dict(holdId=incident, note="다시")).status_code == 409
    watch.tick(directory, force=True)   # the photos before the release do not count again
    assert watch.HOLD not in store.read_state(project)
    _save(directory, _rows(42, "part_variant", 200, datetime.now(timezone.utc) + timedelta(seconds=5)))
    watch.tick(directory, force=True)
    assert api.get(base).json()["state"] == "held"


def test_designation_builds_a_reference_and_clears_a_hold(server):  # noqa: F811
    from backend.tests.test_operating_model import _designate, _project, _train_pair

    app, api, pid, first, second = _train_pair(server)
    assert _designate(api, pid, first, expected=None).status_code == 200
    project = _project(app, pid)
    reference = store.read_state(project).get(watch.REFERENCE)
    assert reference and reference["modelId"] == first and reference["inputSource"] in ("training", "evaluation")
    with store.transaction(project) as state:
        state[watch.HOLD] = dict(modelId=first, level=2, placedAt="t", measures=["score"])
    assert api.get(f"/api/v2/projects/{pid}/drift/watch").json()["state"] == "held"
    assert _designate(api, pid, second).status_code == 200
    state = store.read_state(project)
    assert watch.HOLD not in state and state[watch.REFERENCE]["modelId"] == second


def test_the_hold_survives_restart_backup_and_restore(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from backend.team_restore import backup, restore
    from backend.team_server import make_app
    from backend.tests.test_operating_model import _project

    origin, password = "https://team.test", "fixture-password-123"
    data, dist = tmp_path / "data", tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("frontend", encoding="utf-8")
    data.mkdir()

    def client(folder):
        app = make_app(folder, dist, origin)
        api = TestClient(app, base_url=origin)
        login = api.post("/api/session/login", headers={"Origin": origin},
                         json={"username": "admin", "password": password})
        assert login.status_code == 200, login.text
        api.headers.update({"Origin": origin, "X-CSRF-Token": login.json()["csrf_token"]})
        return app, api

    app = make_app(data, dist, origin)
    app.state.accounts.bootstrap("admin", password)
    app, api = client(data)
    monkeypatch.setattr("backend.api.v2.task_availability.anomaly_installed", lambda: True)
    pid = api.post("/api/v2/projects", json={"name": "보류 유지", "task": "anomaly"}).json()["id"]
    project = _project(SimpleNamespace(state=SimpleNamespace(project_dir=data / "projects")), pid)
    model = Path(project["project_dir"]) / "models" / "active"
    model.mkdir(parents=True)
    (model / "model.onnx").write_bytes(b"stand-in model file")   # a backup carries every model's files
    with store.transaction(project) as state:
        store.add_job(state, "active", "training", last_state="done")
        state["activeModelId"] = "active"
        state[watch.HOLD] = dict(modelId="active", level=2, placedAt="2026-12-19T00:00:00+00:00", measures=["score"])
    path = f"/api/v2/projects/{pid}/drift/watch"
    assert api.get(path).json()["state"] == "held"
    _, again = client(data)                               # a restart reads the same project record
    assert again.get(path).json()["state"] == "held"
    archive = tmp_path / "backup.tar.gz"
    backup(data, archive)
    restore(tmp_path / "restored", archive)
    _, restored = client(tmp_path / "restored")
    shown = restored.get(path).json()
    assert shown["state"] == "held" and shown["hold"]["measures"] == ["score"]
    restored_project = _project(SimpleNamespace(state=SimpleNamespace(project_dir=tmp_path / "restored" / "projects")), pid)
    assert evidence.current_controls(_config("active"), store.read_state(restored_project), stream="run")["driftHeld"]
