"""Second-family review of the drift-watch fixes (docs/rebuild/review-claude-drift-2026-12-22.md).

A strict xfail marks a defect that is still open. ``Unsafe`` is raised only by the final safety statement of a
test, so a broken setup fails the test instead of looking like the defect.
"""
import json
import os
import random
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.api.v2 import decision_records as ledger
from backend.api.v2 import (
    designation, drift_gate, drift_watch as watch, field_evidence as field, history_entries, inspection, lifecycle, store,
)
from backend.tests import drift_seed
from backend.tests.photo_shown import look_line
from backend.tests.test_api_v2 import png, server  # noqa: F401
from backend.tests.test_crosscheck_drift_2026_12_20 import (  # noqa: F401
    Unsafe, fixed_draw, held_cfg, line_client, release_body, require, shifted, verified_classifier)
from backend.tests.test_crosscheck_paths import until, watching  # noqa: F401
from backend.tests.test_crosscheck_verdict import decide, goodbad, model_pass, passed, rows, stand_in, terminal, upload
from backend.tests.test_drift_hold_paths import hold, stored_allowance
from backend.tests.test_drift_watch import _operating_project, _rows, _save
from backend.tests.test_field_evidence import config, confirm, inspect, opened, seed_catches
from backend.tests.test_team_server import login, team  # noqa: F401
from scripts.rebuild import simulate_drift_watch as sim

# "line_passes": the pass path of a line, which the product does not release yet
pytestmark = pytest.mark.usefixtures("opened_release", "line_passes")


def defect(reason):
    return pytest.mark.xfail(raises=Unsafe, strict=True, reason=reason)


def in_pass_folder(out):
    """What a finished inspection's copy delivered as passes (``<copy>/합격/<photo>``)."""
    return sorted(p.name for p in out.glob("*/합격/*"))


# ---------------------------------------------------------------- C1: the copy of a finished inspection

def test_copying_a_finished_inspection_during_a_hold_delivers_no_automatic_pass(watching, monkeypatch):  # noqa: F811
    api, base, project, _, _, copies = watching
    folders = copies.folder
    stored_allowance(monkeypatch)
    run = upload(api, base, ["a.png", "ng.png"])
    terminal(api, run)
    assert rows(api, run) == {"a.png": ("OK", None, None), "ng.png": ("NG", None, None)}
    hold(project)
    reply = api.post(run + "/copy", json={"folder": "sorted"})
    assert reply.status_code in (200, 409), reply.text
    require(not in_pass_folder(folders), (reply.status_code, in_pass_folder(folders)))


def test_a_hold_that_begins_during_the_copy_stops_it(watching, monkeypatch):  # noqa: F811
    api, base, project, _, _, copies = watching
    folders = copies.folder
    stored_allowance(monkeypatch)
    run = upload(api, base, ["a.png"])
    terminal(api, run)
    copy = inspection.copy_file

    def slow(*args):
        written = copy(*args)
        hold(project)
        return written

    monkeypatch.setattr(inspection, "copy_file", slow)
    reply = api.post(run + "/copy", json={"folder": "sorted"})
    assert watch.held(store.read_state(project), "model") and reply.status_code in (200, 409), reply.text
    require(not in_pass_folder(folders), (reply.status_code, in_pass_folder(folders)))


def test_a_pass_a_person_gave_this_photo_can_still_be_copied_during_a_hold(watching, monkeypatch):  # noqa: F811
    api, base, project, _, _, copies = watching
    folders = copies.folder
    stored_allowance(monkeypatch)
    hold(project)
    run = upload(api, base, ["a.png"])
    summary = terminal(api, run)
    assert passed(api, run) == 0
    decide(api, run, summary, 1, "OK", 0).raise_for_status()
    api.post(run + "/copy", json={"folder": "sorted"}).raise_for_status()
    assert in_pass_folder(folders) == ["1-a.png"]


# ---------------------------------------------------------------- C2, C3: the live copy

def test_a_live_pass_withheld_from_the_pass_folder_waits_for_a_person(watching, monkeypatch):  # noqa: F811
    api, base, project, start, drop, copies = watching
    stored_allowance(monkeypatch)
    run = start()
    copy = inspection.copy_file

    def delayed(*args):
        written = copy(*args)
        hold(project)
        return written

    monkeypatch.setattr(inspection, "copy_file", delayed)
    drop("late.png", 150)
    until(lambda: copies() == {"재검": ["late.png"]})
    until(lambda: passed(api, run) == 0)
    waiting = json.dumps(api.get(base + "/review").json()["items"], ensure_ascii=False)
    photo, = api.get(run + "/photos").json()["items"]
    assert "late.png" in waiting and photo["needsReview"] and photo["decision"] is None
    assert photo["reasonCode"] == "drift_hold" and "변화 감지" in photo["reasonMessage"]
    record, = records(project)
    assert (record["verdict"], record["reasons"], record["humanVerdict"]) == ("재검", ["drift_hold"], None)
    # The photo says re-check now and, beside it, what was said then (one verdict at every exit, C5); the model's own
    # result is history, not rewritten, and the server's step is in the photo's history.
    assert (photo["verdict"], photo["recordedVerdict"]) == ("REVIEW", "OK")
    assert record["modelVerdict"] == "OK" and record["modelWouldPass"]
    assert [(e["event"], e["actor"], e["decision"]) for e in record["overrideHistory"]] == [("undo", "server", None)]
    # A person ends it, and taking that decision back never returns to the model's pass.
    decide(api, run, api.get(run).json(), 1, "OK", photo["decisionRevision"]).raise_for_status()
    # The file follows the person's pass and its end like every other one (the join: the copy folders follow every pass).
    assert passed(api, run) == 1
    until(lambda: copies() == {"합격": ["late.png"]})
    revision = api.get(run + "/photos").json()["items"][0]["decisionRevision"]
    api.delete(run + "/photos/1/decision", params=dict(
        revision=revision, policyRevision=api.get(run).json()["policyRevision"])).raise_for_status()
    assert passed(api, run) == 0 and rows(api, run)["late.png"][2] is None
    until(lambda: copies() == {"재검": ["late.png"]})


def records(project):
    with ledger.connection(store.v2_dir(project)) as db:
        return [json.loads(body) for body, in db.execute("select body from mes.decisions order by at,id")]


def test_a_repeated_pass_withheld_from_the_pass_folder_waits_for_a_person(watching, monkeypatch):  # noqa: F811
    api, base, project, start, drop, copies = watching
    first = start()   # no automatic pass yet: a person passes this photo
    drop("one.png", 150)
    until(lambda: copies() == {"재검": ["one.png"]})
    photo, = api.get(first + "/photos").json()["items"]
    decide(api, first, api.get(first).json(), 1, "OK", photo["decisionRevision"]).raise_for_status()
    api.post(first + "/cancel").raise_for_status()
    until(lambda: not inspection._workers, 30)
    copy = inspection.copy_file

    def delayed(*args):
        written = copy(*args)
        hold(project)
        return written

    monkeypatch.setattr(inspection, "copy_file", delayed)
    run = start()
    until(lambda: copies() == {"합격": ["one.png"], "재검": ["one.png"]})   # the first is the person's pass and followed it
    photo, = api.get(run + "/photos").json()["items"]
    # No pass is repeated from another inspection (C1): this photo was a re-check of its own before the hold came.
    assert (photo["verdict"], photo["decision"], photo.get("decisionSourceRun")) == ("REVIEW", None, None)
    assert photo["reasonCode"] == "pass_candidate_held"
    assert passed(api, run) == 0
    # The person's decision on the first inspection is theirs and stays.
    assert api.get(first + "/photos").json()["items"][0]["decision"] == "OK" and passed(api, first) == 1


def test_a_copy_that_waited_through_a_designation_keeps_the_hold_of_its_own_model(watching, monkeypatch):  # noqa: F811
    api, base, project, start, drop, copies = watching
    stored_allowance(monkeypatch)
    run = start()
    check, blocked = lifecycle.check_space, []

    def full(target, *args, **kwargs):
        # Only the output folder is full (the copy passes a directory descriptor and the photo's size).
        if isinstance(target, int) and kwargs.get("required") is not None and not blocked:
            blocked.append(True)
            hold(project)
            with store.transaction(project) as state:
                store.add_job(state, "next", "training", last_state="done")
                state["activeModelId"] = "next"
                state["designationHistory"].append(dict(
                    id="n", at=watch.now_iso(), actor="test", origin="designation", modelId="next",
                    previousModelId="model"))
                watch.designated(state, "next", None)
            raise inspection.ApiV2Error(507, "disk_nearly_full", "저장 공간이 부족합니다.")
        return check(target, *args, **kwargs)

    folder = Path(project["models_dir"]) / "next"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "weights.bin").write_bytes(b"stand-in")
    monkeypatch.setattr(lifecycle, "check_space", full)
    drop("waited.png", 150)
    until(lambda: sum(map(len, copies().values())) == 1, 40)
    waited = by_name(api, run)["waited.png"]
    assert blocked and (waited["verdict"], waited["recordedVerdict"]) == ("REVIEW", "OK")   # one verdict everywhere (C5)
    state = store.read_state(project)
    assert watch.history(state)[-1]["event"] == "designation_cleared"
    require(copies() == {"재검": ["waited.png"]}, copies())


# ---------------------------------------------------------------- C4: photos that arrived in the live folder during the hold

def test_photos_that_reached_the_live_folder_during_a_hold_are_reviewed_after_its_release(watching, monkeypatch):  # noqa: F811
    api, base, project, start, drop, copies = watching
    stored_allowance(monkeypatch)
    run = start()
    drop("before.png", 120)
    until(lambda: copies() == {"합격": ["before.png"]})
    with store.transaction(project) as state:
        watch.place(state, "model", holdId="h1", level=2, measures=["brightness"])
        watch._record(state, event="placed", modelId="model", level=2, measures=["brightness"])
    api.post(run + "/watch/pause").raise_for_status()
    time.sleep(.3)
    drop("during.png", 30)                                  # taken in the dark, while the hold is in force
    time.sleep(.3)
    api.post(base + "/drift/watch/release", json=release_body(api, base + "/drift/watch")).raise_for_status()
    api.post(run + "/watch/resume").raise_for_status()
    until(lambda: api.get(run).json()["processed"] == 2)
    drop("after.png", 200)
    until(lambda: api.get(run).json()["processed"] == 3)
    verdicts = {name: row[0] for name, row in rows(api, run).items()}
    # It came in before the hold: a re-check since, with the pass it had been beside it (V8).
    assert verdicts["before.png"] == "REVIEW" and by_name(api, run)["before.png"]["recordedVerdict"] == "OK"
    after = watch.window(store.v2_dir(project), "model", watch.since(store.read_state(project), "model"))
    require(verdicts["during.png"] == "REVIEW" and verdicts["after.png"] == "OK"
            and [row["name"] for row in after] == ["after.png"], (verdicts, [row["name"] for row in after]))


def test_only_a_file_taken_during_a_past_hold_counts_as_taken_in_it():
    at = datetime(2026, 12, 1, tzinfo=timezone.utc)

    def stamp(minutes):
        return (at + timedelta(minutes=minutes)).timestamp()

    state = {watch.HISTORY: [
        dict(at=(at + timedelta(minutes=10)).isoformat(), event="placed", modelId="m"),
        dict(at=(at + timedelta(minutes=20)).isoformat(), event="released", modelId="m")]}
    assert watch.taken_in_hold(state, "m", stamp(15))
    assert not any(watch.taken_in_hold(state, "m", stamp(minute)) for minute in (5, 30))
    assert not watch.taken_in_hold(state, "other", stamp(15))


# ---------------------------------------------------------------- C5: one stream hides another

def test_a_folder_batch_does_not_hide_a_drifted_line(server):  # noqa: F811
    app, api = server
    pid, project, directory = _operating_project(app, api)
    now = datetime.now(timezone.utc)
    line = _rows(51, "lighting", 300, now - timedelta(seconds=300))
    batch = _rows(52, "none", 900, now - timedelta(seconds=300))
    for i, row in enumerate(line):
        row.update(source="api")
    for i, row in enumerate(batch):                         # three folder photos for every line photo
        row["time"] = (now - timedelta(seconds=300 - i / 3)).isoformat()
    _save(directory, line + batch)
    alone = watch.assess(store.read_state(project)[watch.REFERENCE], line[-watch.WINDOW:], project["task"])
    assert alone["level"] == 2                              # the line by itself would be held
    watch.tick(directory, force=True)
    shown = api.get(f"/api/v2/projects/{pid}/drift/watch").json()
    require(shown["state"] == "held", (shown["state"], shown["level"], shown["photos"]))
    assert shown["input"] == "line:" and [c["key"] for c in shown["hold"]["inputs"]] == ["line:"]
    folder, = [i for i in shown["inputs"] if i["key"] == "run"]
    assert folder["state"] == "normal" and folder["photos"] == 200
    # The hold itself is as wide as the model: every input's automatic passes wait for a person.
    assert field.current_controls(config("active"), store.read_state(project), stream="run")["driftHeld"]


def of(rows, key, name=None):
    return [dict(row, source="api", lineKey=dict(id=key, name=name or key)) for row in rows]


def test_every_line_key_is_watched_by_itself_and_a_new_one_starts_collecting(server):  # noqa: F811
    app, api = server
    pid, project, directory = _operating_project(app, api)
    path = f"/api/v2/projects/{pid}/drift/watch"
    begun = datetime.now(timezone.utc) - timedelta(minutes=20)
    _save(directory, of(_rows(61, "none", 200, begun), "a", "동쪽") + of(_rows(62, "lighting", 40, begun), "b", "서쪽"))
    watch.tick(directory, force=True)
    shown = api.get(path).json()
    assert {i["name"]: (i["state"], i["photos"]) for i in shown["inputs"]} == {
        "동쪽": ("normal", 200), "서쪽": ("collecting", 40)}
    assert shown["state"] == "normal" and shown["inputName"] == "동쪽" and shown["hold"] is None
    _save(directory, of(_rows(63, "lighting", 160, begun + timedelta(minutes=5)), "b", "서쪽"))
    watch.tick(directory, force=True)
    shown = api.get(path).json()
    assert shown["state"] == "held" and [c["name"] for c in shown["hold"]["inputs"]] == ["서쪽"]
    # The ordinary photos of the other line are no return of this one.
    _save(directory, of(_rows(64, "none", 200, begun + timedelta(minutes=10)), "a", "동쪽"))
    watch.tick(directory, force=True)
    assert not api.get(path).json()["recovered"]
    # A second input that changes while the hold stands is named as well; then both have to return.
    _save(directory, of(_rows(65, "lighting", 200, begun + timedelta(minutes=15)), "a", "동쪽"))
    watch.tick(directory, force=True)
    assert [c["name"] for c in api.get(path).json()["hold"]["inputs"]] == ["서쪽", "동쪽"]
    later = begun + timedelta(minutes=20)
    _save(directory, of(_rows(66, "none", 200, later), "b", "서쪽"))
    watch.tick(directory, force=True)
    assert not api.get(path).json()["recovered"]
    _save(directory, of(_rows(67, "none", 200, later), "a", "동쪽"))
    watch.tick(directory, force=True)
    shown = api.get(path).json()
    assert shown["recovered"] and shown["state"] == "held"


def test_the_inputs_of_a_model_are_found_by_the_index(server):  # noqa: F811
    app, api = server
    _, _, directory = _operating_project(app, api)
    _save(directory, [*of(_rows(71, "none", 3), "b"), *of(_rows(72, "none", 3), "a"), *_rows(73, "none", 3),
                      *(dict(row, source="watch") for row in _rows(74, "none", 3))])
    watch.tick(directory, force=True)
    assert watch.streams(directory, "active") == ["line:a", "line:b", "run", "watch"]
    assert watch.streams(directory, "other") == []
    assert [len(watch.window(directory, "active", None, stream=s)) for s in watch.streams(directory, "active")] == [3] * 4
    with ledger.connection(directory) as db:
        plan = str(db.execute("explain query plan select id from mes.drift_order where model='active' and stream='run' "
                              "and seq>5 order by seq desc").fetchall())
    assert "drift_order_input" in plan and "TEMP B-TREE" not in plan


def test_an_input_nobody_uses_any_more_does_not_speak_for_the_model(server):  # noqa: F811
    app, api = server
    pid, project, directory = _operating_project(app, api)
    now = datetime.now(timezone.utc)
    old = of(_rows(75, "none", 200, now - timedelta(days=20)), "gone")
    for row in old[::10]:
        row.update(modelVerdict=None, reasons=["timeout"])
    _save(directory, old + _rows(76, "none", 200, now - timedelta(hours=1)))
    watch.tick(directory, force=True)
    shown = api.get(f"/api/v2/projects/{pid}/drift/watch").json()
    assert shown["state"] == "normal" and shown["input"] == "run" and shown["unscored"] == 0
    assert {i["key"]: i["unscored"] for i in shown["inputs"]} == {"line:gone": 20, "run": 0}


# ---------------------------------------------------------------- C6: a watch that never says "normal"

def test_one_timed_out_request_does_not_turn_a_healthy_watch_into_a_standing_warning(server):  # noqa: F811
    app, api = server
    pid, project, directory = _operating_project(app, api)
    recent = _rows(87, "none", 200, datetime.now(timezone.utc) - timedelta(minutes=10))
    for row in recent:                                      # a line, whose photos are one input (C5)
        row["source"] = "api"
    recent.append(dict(recent[100], decisionId="timeout", source="api", modelVerdict=None, reasons=["timeout"]))
    _save(directory, recent)
    watch.tick(directory, force=True)
    shown = api.get(f"/api/v2/projects/{pid}/drift/watch").json()
    assert shown["photos"] == 200 and shown["level"] == 0 and shown["unscored"] == 1
    require(shown["state"] == "normal", (shown["state"], shown["issues"]))
    # Nine of 200 are still only counted; the tenth asks for a look.
    for count, state in ((9, "normal"), (10, "incomplete")):
        _save(directory, [dict(recent[100], decisionId=f"timeout-{i}", modelVerdict=None, reasons=["timeout"])
                          for i in range(1, count)])
        watch.tick(directory, force=True)
        shown = api.get(f"/api/v2/projects/{pid}/drift/watch").json()
        assert (shown["unscored"], shown["state"]) == (count, state), shown["issues"]
        assert ("unscored" in shown["issues"]) == (state == "incomplete")


def test_photos_nobody_could_judge_do_not_hide_the_return_during_a_hold(server):  # noqa: F811
    app, api = server
    pid, project, directory = _operating_project(app, api)
    path = f"/api/v2/projects/{pid}/drift/watch"
    begun = datetime.now(timezone.utc) - timedelta(minutes=20)
    _save(directory, _rows(88, "lighting", 200, begun))
    watch.tick(directory, force=True)
    assert api.get(path).json()["state"] == "held"
    back = _rows(89, "none", 220, begun + timedelta(minutes=10))
    for row in back[::11]:
        row.update(modelVerdict=None, reasons=["timeout"])
    _save(directory, back)
    watch.tick(directory, force=True)
    shown = api.get(path).json()
    assert shown["state"] == "held" and shown["unscored"] >= 10 and "unscored" in shown["issues"]
    assert shown["recovered"]


# ---------------------------------------------------------------- C7: the loop that places holds

def drifted(project):
    """The running service's own loop has to notice this: a reference, then 200 photos under other lighting."""
    with store.transaction(project) as state:
        state[watch.REFERENCE] = dict(sim.reference(random.Random(5)), modelId="model")
    with ledger.connection(store.v2_dir(project)) as db:
        for row in _rows(41, "lighting", 200, datetime.now(timezone.utc) - timedelta(hours=1)):
            ledger.save(db, dict(row, modelId="model", project=project["id"]))


def held_within(project, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if watch.held(store.read_state(project), "model"):
            return True
        time.sleep(.1)
    return False


def test_the_running_service_places_a_hold_by_itself(watching):  # noqa: F811
    _, _, project, *_ = watching
    drifted(project)
    assert held_within(project, 8)


def test_a_damaged_project_does_not_stop_the_watch_of_the_others(watching):  # noqa: F811
    api, _, project, *_ = watching
    damaged = Path(api.app.state.project_dir) / "damaged-project"
    (damaged / "v2").mkdir(parents=True)
    (damaged / "v2" / "state.json").write_text("{}", encoding="utf-8")
    (damaged / "project.json").write_text("null", encoding="utf-8")
    time.sleep(6)                                           # the loop looks at every project's inputs each 5 seconds
    drifted(project)
    require(held_within(project, 8), [t.name for t in api.app.state.inspection_threads if t.is_alive()])


def test_a_damaged_project_does_not_end_the_alert_loop(watching):  # noqa: F811
    api, *_ = watching
    loop, = [t for t in api.app.state.inspection_threads if t.name == "InspectionWebhook"]
    assert loop.is_alive()
    damaged = Path(api.app.state.project_dir) / "damaged-project"
    (damaged / "v2").mkdir(parents=True)
    (damaged / "v2" / "state.json").write_text("{}", encoding="utf-8")
    (damaged / "project.json").write_text("null", encoding="utf-8")
    time.sleep(7)
    require(loop.is_alive(), "the delivery thread has ended")


def test_a_silent_webhook_receiver_does_not_delay_the_hold(watching, monkeypatch):  # noqa: F811
    _, _, project, *_ = watching
    waiting, answered = threading.Event(), threading.Event()

    def silent(directory):
        waiting.set()
        answered.wait(20)                                   # several projects, each up to webhook_transport.DELIVERY_SECONDS

    monkeypatch.setattr(ledger, "deliver", silent)
    with ledger.connection(store.v2_dir(project)):
        pass                                                # the loop delivers for projects that have a ledger
    try:
        assert waiting.wait(5)
        drifted(project)
        require(held_within(project, 8), "no hold within 8 seconds")
    finally:
        answered.set()


# ---------------------------------------------------------------- C8: misses under the other holds (author's lead)

@pytest.mark.parametrize("other", ["storedPassHeld", "inputsKnown"])
def test_a_miss_found_under_another_hold_is_counted(tmp_path, monkeypatch, other):
    with ledger.connection(tmp_path) as db:
        cfg = opened(db)
        fixed_draw(monkeypatch)
        during = dict(cfg, percent=5, storedPassHeld=True) if other == "storedPassHeld" else dict(
            cfg, percent=5, inputsKnown=False)
        item = inspect(db, during, "miss", passed=True)
        a = item["fieldAssignment"]
        assert a["suspended"] and a["stream"] == "unsampled" and not a["automaticPass"], a
        confirm(db, item, "NG")
        totals = field.read(db, cfg["key"])
        gate = field.permission(cfg, totals)                # the other hold has ended
        require(totals["missed"] == 1 and gate["reviewAllNormal"], (totals["missed"], gate["reason"]))


@defect("withdrawn by the ruling of 2026-12-22: a draw is never handed on through a number. Another photo of an audited "
        "number has its own draw, so a reject among them can stand; it stands as a reject, never as a pass")
def test_an_audited_part_keeps_its_audit_under_another_hold(tmp_path):
    with ledger.connection(tmp_path) as db:
        cfg = opened(db)
        item = inspect(db, cfg, "sample", group="lot", passed=True)
        assert item["fieldAssignment"]["stream"] == "audit"
        assert not field.reject_sampled(cfg["key"], "another", 5)
        held = field.assign(db, dict(cfg, percent=5, storedPassHeld=True), "another", "lot", "run", None, False,
                            False, rejected=True)
        assert held["suspended"]
        require(field.route("NG", held)["verdict"] == "REVIEW", held["stream"])


# ---------------------------------------------------------------- C9: carrying between parts

# Closed by the ruling that no pass is carried from one record to another (C1).
def test_a_line_part_does_not_inherit_the_pass_of_another_part(team, monkeypatch):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "다른 부품의 같은 화소")
    verified_classifier(project, monkeypatch)
    monkeypatch.setattr(designation, "stored_pass_facts", lambda *_: None)   # the model may not pass by itself
    first = upload(api, base, ["part.png"])
    summary = terminal(api, first)
    assert passed(api, first) == 0
    decide(api, first, summary, 1, "OK", 0).raise_for_status()
    key = api.post(base + "/inference-keys", json={"name": "검사 라인"}).json()["key"]
    api.cookies.clear()
    reply = api.post(base + "/models/operating/infer", files={"file": ("other.png", png(), "image/png")},
                     headers={"Authorization": "Bearer " + key}, params={"partId": "another-part"})
    assert reply.status_code == 200, reply.text
    assert not watch.held(store.read_state(project), "model")
    require(reply.json()["verdict"] != "합격", (reply.json()["verdict"], reply.json()["carriedDecision"]))
    assert reply.json()["verdict"] == "재검" and not reply.json().get("carriedDecision")


# ---------------------------------------------------------------- behaviour examined and found as stated

def test_a_release_without_a_cure_opens_automatic_pass_for_one_more_window(server):  # noqa: F811
    """Not a defect by itself: how much an unfounded release costs. The watch says nothing before 100 photos."""
    api, path, project, directory = shifted(server)
    watch.tick(directory, force=True)
    api.post(path + "/release", json=release_body(api, path)).raise_for_status()
    same = _rows(43, "lighting", watch.MIN_WINDOW, datetime.now(timezone.utc) + timedelta(seconds=1))
    _save(directory, same[:-1])
    watch.tick(directory, force=True)
    assert not watch.held(store.read_state(project), "active")
    _save(directory, same[-1:])
    watch.tick(directory, force=True)
    assert watch.held(store.read_state(project), "active")


def test_a_miss_found_during_a_hold_keeps_automatic_pass_closed_after_the_release(tmp_path):
    """The release alone never reopens the field gate of a model with a miss found during its hold."""
    with ledger.connection(tmp_path) as db:
        cfg = config()                                      # a gate that was never open
        item = inspect(db, held_cfg(cfg), "miss", passed=True)
        assert item["fieldAssignment"]["stream"] == "held"
        confirm(db, item, "NG")
        seed_catches(db, cfg, 400, "later-")
        gate = field.permission(cfg, field.read(db, cfg["key"]))
        assert gate["reviewAllNormal"] and gate["reason"] == "unmeasured_pass_miss", gate


def test_a_person_confirmed_line_pass_is_also_refused_on_a_resend_during_a_hold(team, monkeypatch):  # noqa: F811
    """Stricter than needed, in the safe direction: stated in the review, not a defect."""
    project, send = line_client(team, monkeypatch)
    hold(project)
    first = send().json()
    assert first["verdict"] == "재검"
    with ledger.connection(store.v2_dir(project)) as db:
        body = json.loads(db.execute("select body from mes.decisions where id=?", (first["decisionId"],)).fetchone()[0])
        at = watch.now_iso()
        body.update(verdict="합격", humanVerdict="OK", reasons=["operator_decision"],
                    overrideHistory=[dict(at=at, previous=None, decision="OK", revision=1, actor="tester")])
        ledger.save(db, body, field_state=store.read_state(project))
    answer = send()
    assert answer.status_code == 409 or answer.json()["verdict"] == "재검", answer.text


def test_designating_the_held_model_again_after_its_retirement_does_not_reopen_automatic_pass(server, monkeypatch):  # noqa: F811
    """``designated`` ends the hold, so the re-entry rule is what keeps the passes closed: check that it does."""
    app, api = server
    _, base, project = goodbad(app, api, "해제 뒤 다시 지정")
    stand_in(monkeypatch, model_pass)
    stored_allowance(monkeypatch)
    hold(project)
    with store.transaction(project) as state:
        designation._retire_designation(project, state, "model", designation.INPUT_REMOVAL)
    with store.transaction(project) as state:
        state["activeModelId"] = "model"
        state["designationHistory"].append(dict(id="again", at=watch.now_iso(), actor="test", origin="designation",
                                                modelId="model", previousModelId=None))
        watch.designated(state, "model", None)
        assert watch.HOLD not in state
    run = upload(api, base, ["a.png"])
    terminal(api, run)
    assert passed(api, run) == 0 and rows(api, run)["a.png"][0] == "REVIEW", rows(api, run)


def test_a_refused_resend_leaves_two_records_of_the_same_part(team, monkeypatch):  # noqa: F811
    """The author's point on D22: the pass stays in the ledger and the new request adds a review of the same part."""
    project, send = line_client(team, monkeypatch)
    first = send().json()
    assert first["verdict"] == "합격"
    hold(project)
    assert send().raise_for_status().json()["verdict"] == "재검"
    headers = next(c.cell_contents for c in send.__closure__ if isinstance(c.cell_contents, dict))
    headers["Idempotency-Key"] = "line-request-again"
    second = send().json()
    assert second["verdict"] == "재검" and second["partId"] == first["partId"]
    with ledger.connection(store.v2_dir(project)) as db:
        kept = [json.loads(r[0]) for r in db.execute("select body from mes.decisions order by at")]
    mine = [r["verdict"] for r in kept if r.get("partId") == first["partId"]]
    assert sorted(mine) == ["재검", "합격"]


# ---------------------------------------------------------------- decisions of 2026-12-22

@pytest.mark.parametrize("reason", ["drift_hold", "drift_recheck"])
def test_a_photo_the_watch_sent_back_says_so_everywhere(reason):
    from backend.api.v2 import decision_reasons, decision_records

    waiting = dict(needsReview=True, returnedFor=reason)
    assert decision_records.inspection_reason(dict(decision=None, reason="OK"), waiting) == reason
    assert "changed" not in reason and reason in decision_reasons.MESSAGES
    # An unusable input or model still names itself, and a person's decision ends the wait.
    assert decision_records.inspection_reason(dict(decision=None), dict(waiting, inputIssue="unreadable")) == "unreadable"
    assert decision_records.inspection_reason(dict(decision=None), dict(waiting, modelInputIssue=True)) == "legacy_model_inputs"
    assert decision_records.inspection_reason(dict(decision="OK"), dict(waiting, needsReview=False)) == "operator_decision"
    assert decision_records.inspection_reason(dict(decision=None), dict(needsReview=True)) == "changed_evidence"


def test_a_line_pass_sent_to_recheck_is_a_known_kind_of_withdrawal():
    from backend.api.v2 import operations_status

    at = "2026-12-22T00:00:00+00:00"
    assert ledger.SourceDecisionChanged(reason="drift_recheck", at=at).reason == "drift_recheck"
    assert operations_status.WithdrawnLinePass(decisionId="a" * 32, reason="drift_recheck", at=at).reviewable
    with pytest.raises(ValueError):
        ledger.SourceDecisionChanged(reason="anything", at=at)


# ---------------------------------------------------------------- after a release or a designation: earned per input

NOTE = "카메라와 조명을 점검했습니다."


def reference(project, model="model"):
    with store.transaction(project) as state:
        state[watch.REFERENCE] = dict(sim.reference(random.Random(5)), modelId=model)


def earn(project, *streams, model="model"):
    """What the watch records once it saw a full window in range on these inputs."""
    drift_seed.confirm_inputs(store.metadata(project)[0], model, *(drift_seed.input_key(project, key) for key in streams))


def release(api, path):
    body = dict(note=NOTE, holdId=api.get(path).json()["hold"]["holdId"])
    api.post(path + "/release", json=body).raise_for_status()


def test_an_input_earns_the_automatic_pass_again_after_a_release(server, real_watch):  # noqa: F811
    app, api = server
    pid, project, directory = _operating_project(app, api)
    path = f"/api/v2/projects/{pid}/drift/watch"
    begun = datetime.now(timezone.utc) - timedelta(minutes=30)

    def waiting(stream=watch.ANY_INPUT):
        return watch.unwatched(store.read_state(project), "active", stream)

    def see(seed, scenario, count, start):
        _save(directory, _rows(seed, scenario, count, start))
        watch.tick(directory, force=True)
        return api.get(path).json()

    assert waiting("run") == waiting() == "drift_collecting"
    shown = see(21, "none", 199, begun)
    assert shown["state"] == "normal" and shown["passHold"] == "drift_collecting"      # in range, not yet a full window
    assert not shown["inputs"][0]["cleared"] and waiting("run") == "drift_collecting"
    shown = see(22, "none", 1, begun + timedelta(minutes=5))
    assert shown["inputs"][0]["cleared"] and shown["passHold"] is None
    assert waiting("run") is None and waiting() is None and waiting("line:a") == "drift_collecting"
    assert see(23, "lighting", 200, begun + timedelta(minutes=10))["state"] == "held"
    assert not _rows_earn(project, directory, begun)
    release(api, path)
    assert waiting("run") == waiting() == "drift_collecting"
    later = datetime.now(timezone.utc) + timedelta(seconds=1)
    assert see(24, "none", 150, later)["state"] == "normal" and waiting("run") == "drift_collecting"
    see(25, "none", 50, later + timedelta(minutes=5))
    assert waiting("run") is None


def _rows_earn(project, directory, begun):
    """Photos in range do not lift a hold, nor do they earn anything while it stands."""
    _save(directory, _rows(26, "none", 200, begun + timedelta(minutes=15)))
    watch.tick(directory, force=True)
    state = store.read_state(project)
    assert watch.held(state, "active")
    return drift_gate.read(directory)["confirmed"]


def test_a_window_with_a_caution_or_with_gaps_does_not_earn(server, real_watch):  # noqa: F811
    app, api = server
    pid, project, directory = _operating_project(app, api)
    begun = datetime.now(timezone.utc) - timedelta(minutes=30)
    rows = _rows(31, "none", 200, begun)
    for row in rows[:40]:                                   # a caution: brightness out of range on one photo in five
        row["inputStats"] = dict(row["inputStats"], brightness=0)
    _save(directory, rows)
    watch.tick(directory, force=True)
    state = store.read_state(project)
    assert state[watch.WATCH]["level"] == 1 and not watch.held(state, "active")
    assert watch.unwatched(state, "active", "run") == "drift_collecting"
    gaps = _rows(32, "none", 215, begun + timedelta(minutes=5))
    for row in gaps[::14]:
        row.update(modelVerdict=None, reasons=["timeout"])
    _save(directory, gaps)
    watch.tick(directory, force=True)
    assert watch.unwatched(store.read_state(project), "active", "run") == "drift_collecting"
    _save(directory, _rows(33, "none", 200, begun + timedelta(minutes=10)))
    watch.tick(directory, force=True)
    assert watch.unwatched(store.read_state(project), "active", "run") is None
    # A later caution alone takes nothing back by default; from "caution" on it is a hold of its own.
    again = _rows(34, "none", 200, begun + timedelta(minutes=15))
    for row in again[:40]:
        row["inputStats"] = dict(row["inputStats"], brightness=0)
    _save(directory, again)
    watch.tick(directory, force=True)
    state = store.read_state(project)
    assert state[watch.WATCH]["level"] == 1 and watch.unwatched(state, "active", "run") is None


def confirmed_state(directory, **more):
    """The settings of a project whose watch has just confirmed the uploaded photos of model ``m``."""
    state = store.State(activeModelId="m", driftReference=dict(modelId="m", builtAt="a", calls=dict(m=30)), **more)
    state.directory = directory
    with ledger.connection(directory):
        pass
    drift_seed.confirm_inputs(state, "m", "run")
    return state


def test_a_designation_or_a_new_reference_voids_what_was_earned(tmp_path, real_watch):
    state = confirmed_state(tmp_path, designationHistory=[dict(modelId="m", at="2026-12-01T00:00:00+00:00")])
    assert watch.unwatched(state, "m", "run") is None and watch.unwatched(state, "m", watch.ANY_INPUT) is None
    assert watch.unwatched(state, "m", "watch") == "drift_collecting"
    again = state.extended(designationHistory=[*state["designationHistory"], dict(modelId="m", at="2026-12-02T00:00:00+00:00")])
    other = state.extended(activeModelId="n", driftReference=dict(modelId="n", builtAt="a", calls=dict(m=30)))
    built = state.extended(driftReference=dict(state["driftReference"], builtAt="b"))
    assert watch.unwatched(again, "m", "run") == watch.unwatched(built, "m", "run") == "drift_collecting"
    assert watch.unwatched(other, "n", "run") == "drift_collecting"
    # Only the operating model is watched, and a manager who chose to be told only is told only.
    assert watch.unwatched(other, "m", "run") is None
    assert watch.unwatched(again.extended(driftWatchSettings=dict(holdAt="off")), "m", "run") is None


def test_waiting_for_the_watch_only_fills_an_empty_reason(real_watch):
    """The rules that already hold a pass after a designation speak first; the watch adds no second mechanism."""
    state = dict(activeModelId="m", driftReference=dict(modelId="m", builtAt="a", calls=dict(m=30)))
    rng = random.Random(3)
    for _ in range(2000):
        cfg = dict(config(), baseReason=rng.choice([None, "miss_bound_exceeded", "scratch_initialization"]),
                   inputsKnown=rng.random() < .8)
        facts = dict(field.empty(), caught=rng.choice([0, 96, 97, 500]), missed=rng.choice([0, 0, 1]))
        waiting = field.current_controls(cfg, state, stream="run")
        assert waiting["watchHeld"] == "drift_collecting" and not waiting["storedPassHeld"]
        with_watch, without = field.permission(waiting, facts), field.permission(dict(waiting, watchHeld=None), facts)
        assert with_watch["reviewAllNormal"]
        assert with_watch["reason"] == (without["reason"] or "drift_collecting")


def collecting_then_earned(api, base, project, send, stream):
    """``send(name)`` judges one photo the model passes: (whether it passed, its reason)."""
    reference(project)
    assert send("first.png") == (False, "drift_collecting")
    earn(project, "some-other-input")
    assert send("second.png") == (False, "drift_collecting")
    earn(project, stream)
    assert send("third.png")[0]


def test_folder_inspection_waits_for_the_watch(server, monkeypatch, real_watch):  # noqa: F811
    app, api = server
    stand_in(monkeypatch, model_pass)
    stored_allowance(monkeypatch)
    _, base, project = goodbad(app, api, "지정 뒤 폴더")

    def send(name):
        run = upload(api, base, [name])
        terminal(api, run)
        verdict, reason, _ = rows(api, run)[name]
        return verdict == "OK" and passed(api, run) == 1, reason

    collecting_then_earned(api, base, project, send, "run")


def test_a_live_watch_started_while_waiting_passes_later(watching, monkeypatch, real_watch):  # noqa: F811
    api, base, project, start, drop, copies = watching
    stored_allowance(monkeypatch)
    run = start()
    count = iter(range(1, 9))

    def send(name):
        done = next(count)
        drop(name, 150 + 20 * done)
        until(lambda: api.get(run).json()["processed"] == done)
        verdict, reason, _ = rows(api, run)[name]
        return verdict == "OK", reason

    collecting_then_earned(api, base, project, send, "folder:cam")
    until(lambda: copies() == {"재검": ["first.png", "second.png"], "합격": ["third.png"]})


def test_the_line_waits_for_the_watch_of_its_own_key_and_so_does_a_resend(team, monkeypatch, real_watch):  # noqa: F811
    from backend.tests.test_crosscheck_drift_2026_12_20 import verified_classifier

    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "지정 뒤 라인")
    verified_classifier(project, monkeypatch)
    monkeypatch.setattr(designation, "require_designated", lambda *_: None)
    key = api.post(base + "/inference-keys", json={"name": "동쪽"}).json()
    session = dict(api.cookies)
    api.cookies.clear()

    def infer(name, part):
        return api.post(base + "/models/operating/infer", files={"file": (name, png(), "image/png")},
                        headers={"Authorization": "Bearer " + key["key"], "Idempotency-Key": name},
                        params={"partId": part})

    def send(name):
        body = infer(name, name).json()
        return body["verdict"] == "합격", body["reasons"][0]

    reference(project)
    assert send("first.png") == (False, "drift_collecting")
    stream = next(watch.stream_of(row) for row in records(project) if row.get("source") == "api")
    assert stream.startswith("line:") and stream != "line:"
    earn(project, "line:another")
    assert send("second.png") == (False, "drift_collecting")
    earn(project, stream)
    assert send("third.png")[0]
    assert infer("third.png", "third.png").json()["verdict"] == "합격"
    # After a release the pass of before is not repeated, nor is a person's given to the line: the watch changed since.
    with store.transaction(project) as state:
        watch.place(state, "model", level=2, holdId="one")
    with store.transaction(project) as state:
        assert watch.release(state, SimpleNamespace(state=SimpleNamespace()), NOTE, "one")
    again = infer("third.png", "third.png")
    assert again.status_code == 200 and (again.json()["verdict"], again.json()["reasons"]) == ("재검", ["drift_collecting"]), again.text
    first = next(row for row in records(project) if row.get("name") == "first.png")
    api.cookies.update(session)
    look_line(api, base, first["decisionId"])
    confirmed = api.put(f"{base}/line-decisions/{first['decisionId']}/confirmation", json=dict(revision=0, verdict="OK"))
    assert confirmed.status_code == 200, confirmed.text
    api.cookies.clear()
    assert next(row for row in records(project) if row.get("name") == "first.png")["verdict"] == "합격"
    assert infer("first.png", "first.png").json()["verdict"] == "재검"


def test_a_persons_pass_is_not_repeated_while_the_watch_is_not_satisfied(server, monkeypatch, real_watch):  # noqa: F811
    app, api = server
    stand_in(monkeypatch, model_pass)
    stored_allowance(monkeypatch)
    _, base, project = goodbad(app, api, "이어받기")
    reference(project)
    first = upload(api, base, ["same.png"])
    decide(api, first, terminal(api, first), 1, "OK", 0).raise_for_status()
    second = upload(api, base, ["same.png"])
    terminal(api, second)
    assert rows(api, second)["same.png"] == ("REVIEW", "drift_collecting", None) and passed(api, second) == 0
    earn(project, "run")
    third = upload(api, base, ["same.png"])
    terminal(api, third)
    assert passed(api, third) == 1


def test_the_designation_preview_speaks_of_the_stored_evaluation(monkeypatch, real_watch):
    facts = dict(split="test", defects=40, missed=0)
    monkeypatch.setattr(designation, "stored_pass_facts", lambda *_: facts)
    seen = []
    monkeypatch.setattr(designation, "operating_criterion",
                        lambda project, state, model: seen.append(designation.pass_criterion(state, model, facts)))
    state = dict(activeModelId="old", driftHold=dict(modelId="old"), photoLabels=[])
    designation.projected_criterion(dict(task="anomaly"), state, "new")
    designation.projected_criterion(dict(task="anomaly"), state, "old")
    assert [criterion["rule"] for criterion in seen] == ["stored_evaluation"] * 2
    assert designation.pass_criterion(dict(activeModelId="old"), "old", facts)["rule"] == "held"


# ---------------------------------------------------------------- when the watch cannot watch

def test_a_model_without_a_baseline_passes_nothing_until_one_is_built(server, monkeypatch, real_watch):  # noqa: F811
    from backend.api.v2 import drift_reference

    app, api = server
    pid, project, directory = _operating_project(app, api)
    path = f"/api/v2/projects/{pid}/drift/watch"
    with store.transaction(project) as state:
        baseline = state.pop(watch.REFERENCE)
    _save(directory, _rows(41, "none", 200, datetime.now(timezone.utc) - timedelta(minutes=30)))
    watch.tick(directory, force=True)
    shown = api.get(path).json()
    assert shown["state"] == "no_reference" and shown["passHold"] == "drift_no_reference" and shown["canManage"]
    assert designation.pass_criterion(store.read_state(project), "active", dict(defects=40, missed=0))["rule"] == "held"
    # The action on the screen builds it; the photos received since the designation count at once.
    monkeypatch.setattr(drift_reference, "build", lambda *_: baseline)
    assert api.post(path + "/reference").json()["passHold"] == "drift_collecting"
    watch.tick(directory, force=True)
    shown = api.get(path).json()
    assert shown["state"] == "normal" and shown["passHold"] is None and shown["inputs"][0]["cleared"]
    # A baseline in which nothing reaches the smallest number is none; one with a single measure is one.
    few = dict(activeModelId="m", driftReference=dict(modelId="m", score=dict(m=29), calls=dict(m=29), inputs=None))
    assert watch.unwatched(few, "m", watch.ANY_INPUT) == "drift_no_reference"
    few["driftReference"]["inputs"] = dict(brightness=dict(m=300))
    assert watch.unwatched(few, "m", watch.ANY_INPUT) == "drift_collecting"


def test_a_failed_computation_holds_until_it_succeeds_again(server, monkeypatch, real_watch):  # noqa: F811
    app, api = server
    pid, project, directory = _operating_project(app, api)
    path = f"/api/v2/projects/{pid}/drift/watch"
    _save(directory, _rows(42, "none", 200, datetime.now(timezone.utc) - timedelta(minutes=30)))
    watch.tick(directory, force=True)
    assert watch.unwatched(store.read_state(project), "active", "run") is None
    with monkeypatch.context() as m:
        def broken(*_):
            raise ValueError("unreadable")
        m.setattr(watch, "evaluate_inputs", broken)
        with pytest.raises(ValueError):
            watch.tick(directory, force=True)
        shown = api.get(path).json()
        assert shown["state"] == "incomplete" and shown["passHold"] == "drift_calculation_failed"
        assert "calculation" in shown["issues"] and shown["reference"]
        assert watch.unwatched(store.read_state(project), "active", "run") == "drift_calculation_failed"
    watch.tick(directory, force=True)
    assert watch.unwatched(store.read_state(project), "active", "run") is None


def test_a_watch_loop_that_ended_holds(tmp_path, monkeypatch, real_watch):
    from types import SimpleNamespace

    state = confirmed_state(tmp_path)
    assert watch.unwatched(state, "m", "run") is None
    monkeypatch.setattr(watch, "_ENDED", threading.Event())
    monkeypatch.setattr(threading, "excepthook", lambda *_: None)
    started = []
    monkeypatch.setattr(ledger, "background", lambda app, thread: started.append(thread))

    def end(*_):
        raise SystemExit

    monkeypatch.setattr(watch.at_rest, "ledgers", end)
    watch.dispatch(SimpleNamespace(state=SimpleNamespace(inspection_shutdown=threading.Event(), project_dir="unused")))
    started[0].join(10)
    assert watch.unwatched(state, "m", "run") == "drift_calculation_failed"


def test_a_changed_resolution_holds_and_names_the_photo_size(server, real_watch):  # noqa: F811
    app, api = server
    pid, project, directory = _operating_project(app, api)
    path = f"/api/v2/projects/{pid}/drift/watch"
    begun = datetime.now(timezone.utc) - timedelta(minutes=30)
    _save(directory, _rows(43, "none", 200, begun))
    watch.tick(directory, force=True)
    assert api.get(path).json()["state"] == "normal"
    _save(directory, _rows(44, "camera_change", 100, begun + timedelta(minutes=10)))
    watch.tick(directory, force=True)
    shown = api.get(path).json()
    assert shown["state"] == "held" and shown["hold"]["measures"] == ["pixels"]


@pytest.mark.parametrize("code", ["drift_no_reference", "drift_collecting"])
def test_a_single_photo_is_not_passed_by_an_unwatched_model(server, monkeypatch, real_watch, code):  # noqa: F811
    app, api = server
    _, base, project = goodbad(app, api, "한 장 판정 " + code)
    verified_classifier(project, monkeypatch)
    if code == "drift_collecting":
        reference(project)

    def predict():
        reply = api.post(base + "/models/model/predict", files={"file": ("a.png", png(), "image/png")})
        assert reply.status_code == 200, reply.text
        return reply.json()

    held = predict()
    assert (held["verdict"], held["reason"]) == ("REVIEW", code)
    reference(project)
    earn(project, "line:1")
    held = predict()
    assert (held["verdict"], held["reason"]) == ("REVIEW", "drift_collecting")   # it is an uploaded photo
    earn(project, "run")
    assert predict()["verdict"] == "OK"


# ---------------------------------------------------------------- decision 4: passes that left before the hold

def test_the_beginning_of_a_change_is_found_or_the_whole_window_counts():
    ref = sim.reference(random.Random(5))

    def beginning(*parts, keys):
        rows = [row for i, (scenario, n) in enumerate(parts) for row in _rows(60 + i, scenario, n)]
        for number, row in enumerate(rows):
            row["number"] = number
        first, estimated = watch.change_start(ref, rows[::-1], keys, "anomaly")
        return first["number"], estimated

    first, estimated = beginning(("none", 120), ("lighting", 80), keys=["brightness"])
    assert estimated and 100 <= first <= 120
    first, estimated = beginning(("none", 100), ("part_variant", 100), keys=["score"])
    assert estimated and 40 <= first <= 100
    # The change may be older than the window, the evidence too weak, or the measure a rate of many photos.
    assert beginning(("lighting", 200), keys=["brightness"]) == (0, False)
    assert beginning(("none", 200), keys=["brightness", "score"]) == (0, False)
    assert beginning(("none", 100), ("lighting", 100), keys=["reviewRate"]) == (0, False)


def suspected(project, since, *keys):
    """The hold the watch places when these inputs changed at ``since``."""
    hold(project)
    watch.position(store.v2_dir(project))
    with ledger.connection(store.v2_dir(project)) as db:
        first, = db.execute("select min(o.seq) from mes.drift_order o join mes.decisions d on d.id=o.id where d.at>=?",
                            (since,)).fetchone()
    with store.transaction(project) as state:
        state[watch.HOLD].update(holdId="incident", inputs=[
            dict(key=drift_seed.input_key(project, key), name=None, measures=["brightness"], startedAt=since, startedSeq=first, estimated=True)
            for key in keys])


def by_name(api, run):
    return {row["name"]: row for row in api.get(run + "/photos").json()["items"]}


def test_the_hold_says_since_when_the_photos_changed(server, real_watch):  # noqa: F811
    app, api = server
    pid, project, directory = _operating_project(app, api)
    path = f"/api/v2/projects/{pid}/drift/watch"
    begun = datetime.now(timezone.utc) - timedelta(minutes=30)
    passes = dict(verdict="합격", humanVerdict=None)
    _save(directory, [dict(row, **passes) for row in _rows(71, "none", 200, begun)])
    watch.tick(directory, force=True)
    assert api.get(path + "/passes").json() == dict(photos=[], total=0)
    changed = begun + timedelta(minutes=10)
    _save(directory, [dict(row, **passes) for row in _rows(72, "lighting", 80, changed)])
    watch.tick(directory, force=True)
    cause, = api.get(path).json()["hold"]["inputs"]
    assert cause["estimated"] and changed - timedelta(minutes=9) < datetime.fromisoformat(cause["startedAt"]) <= changed
    # Nothing was sent anywhere by itself, and the inspections of these made-up records do not exist.
    shown = api.get(path).json()["hold"]
    assert shown["passes"]["photos"] == 0 and 80 <= shown["passes"]["unavailable"] <= 100 and shown["recheck"] is None


def test_a_manager_sends_the_earlier_passes_to_a_person_in_one_action(watching, monkeypatch):  # noqa: F811
    api, base, project, start, drop, copies = watching
    stored_allowance(monkeypatch)
    path = base + "/drift/watch"
    before = upload(api, base, ["before.png"])
    terminal(api, before)
    since = watch.now_iso()
    folder = upload(api, base, ["a.png", "b.png", "ng.png"])
    terminal(api, folder)
    run = start()
    drop("live.png", 150)
    until(lambda: copies() == {"합격": ["live.png"]})
    until(lambda: passed(api, run) == 1)
    # A person has already looked at one of them: that decision is theirs and stays.
    with ledger.connection(store.v2_dir(project)) as db:
        mine = next(json.loads(b) for b, in db.execute("select body from mes.decisions") if json.loads(b)["name"] == "b.png")
        mine.update(humanVerdict="OK", overrideHistory=[dict(
            pid=mine["rowId"], event="decision", revision=1, previous=None, decision="OK", actor="first", at=watch.now_iso())])
        db.execute("update mes.decisions set body=? where id=?", (json.dumps(mine), mine["decisionId"]))
    suspected(project, since, "run", "folder:cam")
    listed = api.get(path + "/passes").json()
    assert (listed["total"], {p["name"] for p in listed["photos"]}) == (2, {"a.png", "live.png"})
    assert api.get(path).json()["hold"]["passes"] == dict(photos=2, unavailable=0)
    assert api.post(path + "/recheck", json=dict(holdId="another")).status_code == 409
    # The hold alone makes the model's pass a re-check in every count, as in every list. The person's pass stays one.
    assert passed(api, folder) == 1 and copies() == {"합격": ["live.png"]}

    answer = api.post(path + "/recheck", json=dict(holdId="incident"))
    assert answer.status_code == 200, answer.text
    shown = answer.json()
    assert shown["state"] == "held" and shown["hold"]["passes"]["photos"] == 0
    assert shown["hold"]["recheck"]["photos"] == 2 and shown["hold"]["recheck"]["actor"]
    until(lambda: copies() == {"재검": ["live.png"]})
    photos = by_name(api, folder)
    assert photos["a.png"]["reasonCode"] == "drift_recheck" and photos["a.png"]["needsReview"]
    assert (photos["a.png"]["verdict"], photos["a.png"]["recordedVerdict"], photos["a.png"]["decision"]) == ("REVIEW", "OK", None)
    assert not photos["b.png"]["needsReview"] and passed(api, folder) == 1
    # While the hold stands every pass of the model is a re-check, also one from before the change. The action writes nothing on it.
    assert passed(api, before) == passed(api, run) == 0
    kept = {row["name"]: row for row in records(project)}
    assert kept["before.png"]["verdict"] == "합격" and not kept["before.png"].get("overrideHistory")
    assert (kept["live.png"]["verdict"], kept["live.png"]["reasons"]) == ("재검", ["drift_recheck"])
    for name in ("a.png", "live.png"):      # what the action wrote is taken by the one reader of an entry
        assert history_entries.whole(kept[name], words=True), kept[name]["overrideHistory"]
        assert [(e["event"], e["act"]["kind"]) for e in kept[name]["overrideHistory"]] == [("undo", "return")]
    waiting = json.dumps(api.get(base + "/review").json()["items"], ensure_ascii=False)
    assert "a.png" in waiting and "live.png" in waiting and "b.png" not in waiting

    # Asking again sends nothing twice, and the record says who sent how many.
    again = api.post(path + "/recheck", json=dict(holdId="incident")).json()
    assert again["hold"]["recheck"]["photos"] == 2
    assert [(e["event"], e["photos"]) for e in again["history"] if e["event"] == "rechecked"] == [("rechecked", 2)]
    audit = [e for e in store.read_state(project)["accessHistory"] if e["event"] == "drift_recheck"]
    assert [(e["photos"], e["holdId"]) for e in audit] == [(2, "incident")]


def test_a_line_pass_sent_to_recheck_is_no_longer_answered_as_a_pass(team, monkeypatch):  # noqa: F811
    app, api = team
    project, send = line_client(team, monkeypatch)
    first = send().json()
    assert first["verdict"] == "합격"
    stream, = {watch.stream_of(row) for row in records(project) if row.get("source") == "api"}
    suspected(project, first["time"], stream)
    session = login(api, "admin")
    path = f"/api/v2/projects/{project['id']}/drift/watch"
    shown = api.get(path, headers=session).json()
    assert shown["hold"]["passes"] == dict(photos=1, unavailable=0)
    listed, = api.get(path + "/passes", headers=session).json()["photos"]
    assert (listed["partId"], listed["imageUrl"], listed["input"]) == ("fresh-part", None, stream)
    api.post(path + "/recheck", json=dict(holdId="incident"), headers=session).raise_for_status()
    record, = (row for row in records(project) if row["decisionId"] == first["decisionId"])
    assert record["verdict"] == "재검" and record["sourceDecisionChanged"]["reason"] == "drift_recheck"
    with store.transaction(project) as state:
        state.pop(watch.HOLD)
    api.cookies.clear()
    answer = send()
    assert answer.status_code == 409 or answer.json()["verdict"] == "재검", answer.text


def test_only_a_manager_sends_passes_to_recheck_and_only_while_the_hold_stands(team, monkeypatch):  # noqa: F811
    app, api = team
    project, send = line_client(team, monkeypatch)
    first = send().json()
    stream, = {watch.stream_of(row) for row in records(project) if row.get("source") == "api"}
    suspected(project, first["time"], stream)
    path = f"/api/v2/projects/{project['id']}/drift/watch/recheck"
    refused = api.post(path, json=dict(holdId="incident"), headers=login(api, "member"))
    assert refused.status_code in (403, 404), refused.text
    session = login(api, "admin")
    listed = watch.earlier_passes

    def released_meanwhile(project, state):
        found = listed(project, state)
        with store.transaction(project) as fresh:
            fresh.pop(watch.HOLD)
        return found

    monkeypatch.setattr(watch, "earlier_passes", released_meanwhile)
    api.post(path, json=dict(holdId="incident"), headers=session)
    record, = (row for row in records(project) if row["decisionId"] == first["decisionId"])
    assert record["verdict"] == "합격"


def test_a_release_records_how_many_earlier_passes_nobody_looked_at(server, monkeypatch):  # noqa: F811
    app, api = server
    stand_in(monkeypatch, model_pass)
    stored_allowance(monkeypatch)
    _, base, project = goodbad(app, api, "보류 전 합격")
    since = watch.now_iso()
    run = upload(api, base, ["a.png"])
    terminal(api, run)
    suspected(project, since, "run")
    path = base + "/drift/watch"
    release(api, path)
    event = api.get(path).json()["history"][-1]
    assert (event["event"], event["photos"]) == ("released", 1)
    assert passed(api, run) == 0   # the release hands no earlier pass out again, in no count either


# ---------------------------------------------------------------- decision 7: a hold number that only goes up

def test_a_hold_is_remembered_by_its_number_whatever_the_clock_and_the_history_say():
    state = dict(activeModelId="m")
    before = watch.arrival(state)
    assert not watch.hold_since_arrival(state, "m", before)
    hold = watch.place(state, "m", level=2)
    during = watch.arrival(state)
    assert watch.hold_since_arrival(state, "m", before) and watch.hold_since_arrival(state, "m", during)
    state.pop(watch.HOLD)                                   # released: neither time nor history is consulted
    assert hold["holdId"] and watch.HISTORY not in state
    assert watch.hold_since_arrival(state, "m", before) and watch.hold_since_arrival(state, "m", during)
    after = watch.arrival(state)
    assert not watch.hold_since_arrival(state, "m", after)
    watch.place(state, "m", level=2)
    state.pop(watch.HOLD)
    assert watch.hold_since_arrival(state, "m", after)                # a second hold is not mistaken for the first
    # Whatever cannot be read is an unknown, and an unknown goes to a person.
    now = watch.arrival(state)
    assert not watch.hold_since_arrival(state, "m", now)
    assert watch.hold_since_arrival(state, "m", None) and watch.hold_since_arrival(state, "m", {}) and watch.hold_since_arrival(state, "m", "2")
    for damaged in ("2", None, -1, True, 2.0):
        broken = dict(state, **{watch.HOLDS: damaged})
        assert watch.hold_since_arrival(broken, "m", watch.arrival(broken)), damaged


def test_the_functions_whose_meaning_changed_have_no_old_name():
    """``overlaps`` once took a time. Given one now it would hold every pass, so an old caller must fail, not run.
    ``_seen`` reads the arrival store; another ``_seen`` in the same file would silently replace it."""
    from backend.api.v2 import watch as intake
    assert not hasattr(watch, "overlaps") and not hasattr(intake, "_seen")
    assert watch.hold_since_arrival({}, "m", time.time())    # a time is no reading of the holds: held
    with sqlite3.connect(":memory:") as db:
        db.execute("create table snapshots(name text)")
        intake.ensure_seen(db)
        assert intake._arrival_seen(db, "photo.png") is None


def test_photos_from_before_a_release_do_not_earn_after_the_clock_was_set_back(server, monkeypatch, real_watch):  # noqa: F811
    app, api = server
    pid, project, directory = _operating_project(app, api)
    path = f"/api/v2/projects/{pid}/drift/watch"
    now = datetime.now(timezone.utc)
    _save(directory, _rows(81, "none", 200, now - timedelta(minutes=10)))
    with store.transaction(project) as state:
        watch.place(state, "active", level=2, measures=["brightness"])
    monkeypatch.setattr(watch, "now_iso", lambda: (now - timedelta(hours=1)).isoformat())
    release(api, path)
    watch.tick(directory, force=True)
    state = store.read_state(project)
    assert not watch.held(state, "active") and watch.unwatched(state, "active", "run") == "drift_collecting"
    # A person correcting an old record does not make it one of the new photos.
    old = _rows(81, "none", 200, now - timedelta(minutes=10))
    _save(directory, [dict(row, humanVerdict="OK") for row in old])
    watch.tick(directory, force=True)
    assert watch.unwatched(store.read_state(project), "active", "run") == "drift_collecting"
    # Whatever time they carry, the photos recorded after the release are the ones that count.
    _save(directory, _rows(83, "none", 200, now - timedelta(days=1)))
    watch.tick(directory, force=True)
    assert watch.unwatched(store.read_state(project), "active", "run") is None


def test_a_file_found_after_a_hold_came_and_went_is_reviewed_whatever_its_times(watching, monkeypatch):  # noqa: F811
    api, base, project, start, drop, copies = watching
    stored_allowance(monkeypatch)
    run = start()
    drop("before.png", 120)
    until(lambda: copies() == {"합격": ["before.png"]})
    api.post(run + "/watch/pause").raise_for_status()
    time.sleep(.3)
    drop("unknown.png", 30)
    os.utime(next(folder for folder in copies.folder.parent.glob("in/unknown.png")), (1, 1))
    with store.transaction(project) as state:
        watch.place(state, "model", level=2, measures=["brightness"])
        state.pop(watch.HOLD)                               # released, and dropped out of the history
    api.post(run + "/watch/resume").raise_for_status()
    until(lambda: api.get(run).json()["processed"] == 2)
    drop("after.png", 200)
    until(lambda: api.get(run).json()["processed"] == 3)
    verdicts = {name: row[0] for name, row in rows(api, run).items()}
    assert verdicts == {"before.png": "REVIEW", "unknown.png": "REVIEW", "after.png": "OK"}
    # The one that came in before the hold had been a pass and is none since (V8); the other never was one.
    said = {name: row.get("recordedVerdict") for name, row in by_name(api, run).items()}
    assert (said["before.png"], said["unknown.png"]) == ("OK", None)


def test_a_hold_that_came_and_went_during_an_upload_sends_the_photo_to_a_person(server, monkeypatch):  # noqa: F811
    app, api = server
    stand_in(monkeypatch, model_pass)
    stored_allowance(monkeypatch)
    _, base, project = goodbad(app, api, "전송 중 보류")
    stage = inspection.stage_run

    def held_meanwhile(*args, **kwargs):
        with store.transaction(project) as state:
            watch.place(state, "model", level=2)
            state.pop(watch.HOLD)
        return stage(*args, **kwargs)

    monkeypatch.setattr(inspection, "stage_run", held_meanwhile)
    run = upload(api, base, ["a.png"])
    terminal(api, run)
    assert passed(api, run) == 0 and rows(api, run)["a.png"][:2] == ("REVIEW", "drift_hold")
    monkeypatch.setattr(inspection, "stage_run", stage)
    run = upload(api, base, ["b.png"])
    terminal(api, run)
    assert passed(api, run) == 1


# ---------------------------------------------------------------- a busy project (cross-check R6 and "중대 6")

def test_line_records_ahead_of_a_waiting_hold_already_go_to_people(server, monkeypatch, real_watch):  # noqa: F811
    """A stream of line records can keep the lock from the hold. From detection on none of them passes by itself."""
    app, api = server
    _, project, directory = _operating_project(app, api)
    begun = datetime.now(timezone.utc) - timedelta(minutes=30)
    _save(directory, _rows(91, "none", 200, begun))
    watch.tick(directory, force=True)
    assert watch.unwatched(store.read_state(project), "active", "run") is None
    _save(directory, _rows(92, "lighting", 200, begun + timedelta(minutes=10)))
    with store.project_lock(project):          # the lock a line record holds; the test's thread plays the line
        waiting = threading.Thread(target=lambda: pytest.raises(watch.Busy, watch.tick, directory, force=True))
        waiting.start()
        until(lambda: watch.unwatched(store.read_state(project), "active", "run") == "stop_unconfirmed")
        assert drift_seed.pending(project, "active") and not watch.held(store.read_state(project), "active")
        waiting.join(10)
        assert not waiting.is_alive()          # a bounded wait: the other projects are looked at next
        assert watch.unwatched(store.read_state(project), "active", "run") == "stop_unconfirmed"
    watch.tick(directory, force=True)
    state = store.read_state(project)
    assert watch.held(state, "active") and not drift_seed.pending(project, "active")


def test_a_project_that_does_not_answer_holds_and_is_named_once(server, monkeypatch, real_watch):  # noqa: F811
    app, api = server
    pid, project, directory = _operating_project(app, api)
    api.put(f"/api/v2/projects/{pid}/decision-webhook", json=dict(url="http://127.0.0.1:9/hook"))
    told = []
    monkeypatch.setattr(watch, "_alert", lambda directory, notice: told.append(notice))
    monkeypatch.setattr(watch, "_TOLD", {})
    monkeypatch.setattr(drift_gate, "STALL", 2.)
    _save(directory, _rows(93, "none", 200, datetime.now(timezone.utc) - timedelta(minutes=30)))
    watch.tick(directory, force=True)
    assert watch.unwatched(store.read_state(project), "active", "run") is None

    def look():
        with pytest.raises(watch.Busy):
            watch.tick(directory, force=True)

    def busy(what):
        thread = threading.Thread(target=what)
        thread.start()
        thread.join(10)
        assert not thread.is_alive()

    # A look that has nothing to store asks for no lock: a project that is only busy stays watched.
    with store.project_lock(project):
        time.sleep(drift_gate.STALL + .1)
        busy(lambda: watch.tick(directory, force=True))
        assert watch.unwatched(store.read_state(project), "active", "run") is None
    with store.transaction(project) as state:
        del state[watch.WATCH]                 # what the inputs showed last has to be stored again
    with store.project_lock(project):
        for _ in range(6):
            thread = threading.Thread(target=look)
            thread.start()
            thread.join(10)
        assert watch.unwatched(store.read_state(project), "active", "run") == "drift_calculation_failed"
    until(lambda: told)
    notice, = told
    assert (notice["project"], notice["state"]) == (pid, "unwatched") and "감시하지 못하고" in notice["message"]
    watch.tick(directory, force=True)
    assert watch.unwatched(store.read_state(project), "active", "run") is None and len(told) == 1


def test_a_watch_that_stopped_looking_holds(tmp_path, monkeypatch, real_watch):
    state = confirmed_state(tmp_path)
    assert watch.unwatched(state, "m", "run") is None
    with sqlite3.connect(tmp_path / drift_gate.FILE) as db:
        db.execute("update look set at=?", (time.monotonic() - drift_gate.STALL + 2,))
    assert watch.unwatched(state, "m", "run") is None
    with sqlite3.connect(tmp_path / drift_gate.FILE) as db:
        db.execute("update look set at=?", (time.monotonic() - drift_gate.STALL - .1,))
    assert watch.unwatched(state, "m", "run") == "drift_calculation_failed"


def test_records_of_an_earlier_version_keep_the_folder_they_came_from(watching, monkeypatch):  # noqa: F811
    api, base, project, start, drop, copies = watching
    stored_allowance(monkeypatch)
    terminal(api, upload(api, base, ["up.png"]))
    run = start()
    drop("live.png", 150)
    until(lambda: copies() == {"합격": ["live.png"]})
    directory = store.v2_dir(project)

    def listed():
        with ledger.connection(directory) as db:
            watch.ordered(db, directory)
            return db.execute("select stream,aside from mes.drift_order order by seq").fetchall()

    fresh = [tuple(row) for row in listed()]
    assert fresh == [("run", 0), (drift_seed.input_key(project, "folder:cam"), 0)]
    api.post(run + "/cancel").raise_for_status()
    terminal(api, run)
    with ledger.connection(directory) as db:   # the ledger as an earlier version left it
        db.execute("drop trigger mes.drift_order_record")
        db.execute("drop table mes.drift_order")
        db.execute("drop table mes.drift_note")
        db.commit()
    assert [tuple(row) for row in listed()] == fresh


# ---------------------------------------------------------------- misses at every cutoff that would pass them (R9, R10)

def _missed(db, cfg, ident, score, **kw):
    # Not drawn as a sample: a sampled miss already stops every rule of the model.
    item = inspect(db, dict(cfg, storedPassHeld=True, percent=0), ident, passed=True, score=score, **kw)
    confirm(db, item, "NG")
    return item


@pytest.mark.parametrize("score,strict,loose", [(.85, .9, .7), (.3, .2, .5)])  # confidence in good; score of a defect
def test_a_miss_counts_at_every_cutoff_that_would_pass_it(tmp_path, score, strict, loose):
    with ledger.connection(tmp_path) as db:
        cfg = opened(db)
        stricter, looser = opened(db, prefix="s", threshold=strict), opened(db, prefix="l", threshold=loose)
        item = _missed(db, cfg, "miss", score)
        held = {name: field.permission(c, field.read(db, c["key"]))["reviewAllNormal"]
                for name, c in (("own", cfg), ("strict", stricter), ("loose", looser))}
        assert held == dict(own=True, strict=False, loose=True)
        saved = json.loads(db.execute("select gate from mes.field_policy where key=?", (looser["key"],)).fetchone()[0])
        assert saved["reviewAllNormal"] and saved["independentMisses"] == 1   # what the screens read
        # More evidence at that cutoff outweighs the miss there, as it does at its own.
        seed_catches(db, looser, 30, "m")
        assert not field.permission(looser, field.read(db, looser["key"]))["reviewAllNormal"]
        # Correcting the decision takes it back everywhere, and nothing was stored twice.
        confirm(db, item, "OK")
        assert not field.permission(cfg, field.read(db, cfg["key"]))["reviewAllNormal"]
        assert "_otherMisses" not in field.read(db, looser["key"])
        assert not any("_other" in body for body, in db.execute("select body from mes.field_summary"))


def test_a_miss_of_unknown_score_or_another_region_counts():
    key = json.dumps(["m", .8, "good", "prospective-v2"])
    assert field.would_pass_at(None, key, json.dumps(["m", .99, "good", "prospective-v2"]))
    assert field.would_pass_at(.81, key, json.dumps(["m", .99, "good", "prospective-v2", "region"]))
    assert not field.would_pass_at(.81, key, json.dumps(["m", .99, "good", "prospective-v2"]))


@pytest.mark.parametrize("why", [dict(inputsKnown=False), dict(storedPassHeld=True), dict(driftHeld=True),
                                 dict(watchHeld="drift_collecting")])
@pytest.mark.parametrize("excluded", [False, True])
def test_the_reason_for_a_hold_never_erases_a_miss(tmp_path, why, excluded):
    with ledger.connection(tmp_path) as db:
        cfg = opened(db)
        item = inspect(db, dict(cfg, **why), "miss", excluded=excluded, passed=True, score=.9)
        confirm(db, item, "NG")
        assert field.read(db, cfg["key"])["missed"] == 1
        assert field.permission(cfg, field.read(db, cfg["key"]))["reviewAllNormal"]
