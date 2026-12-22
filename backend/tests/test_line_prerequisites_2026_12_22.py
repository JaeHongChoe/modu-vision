"""Defects of the line request that must be gone before overlapping requests are ever allowed to wait
(docs/rebuild/line-concurrency-design-2026-12-22.md, sections 2 and 3). A and B are pass-side defects of the first
review; the others were derived by the cross-check of 2026-12-22, or found while reproducing it. A test without the
``finding`` mark guards a closed defect (A, B and F were closed by the verdict settlement branch).

Only the prediction and the prepared model are stand-ins. Admission, scoring policy, the comparison with people's
decisions, ``record_line`` and both stores run as shipped. ``Unsafe`` is raised by the product check alone; a
situation that could not be built raises ``Setup`` and is never an expected failure.
"""
from __future__ import annotations

import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Event, Timer
import time

import pytest

from backend.api.v2 import (
    decision_records, designation, field_evidence, inspection, line_flights, line_inference, line_keys, line_stops, model_manifests,
    operations_status, store,
)
from backend.tests.test_api_v2 import png, server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import decide, goodbad, model_pass, stand_in, terminal, upload
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import (  # noqa: F401  (fixtures)
    Unsafe, check, enable_scoring, line, reviewers,
)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)


def finding(reason):
    """An open defect: only the product check (``Unsafe``) may fail, and a pass fails the test."""
    return pytest.mark.xfail(strict=True, raises=Unsafe, reason=reason)


class Setup(RuntimeError):
    """The test could not build the situation it reproduces."""


def must(condition, detail=""):
    if not condition:
        raise Setup(str(detail))


def recorded(project, answer):
    with decision_records.connection(store.v2_dir(project)) as db:
        row = db.execute("select body from mes.decisions where id=?", (answer["decisionId"],)).fetchone()
    must(row, "the answer has no record")
    return json.loads(row[0])


def summary_of(item):
    return item["verdict"], item["reasons"], (item.get("fieldAssignment") or {}).get("automaticPass")


@pytest.fixture
def own_pass(reviewers, line, monkeypatch):  # noqa: F811
    """A project whose operating model passes this photo by itself: (client, second person, base, project, send)."""
    api, other, base, project = reviewers
    _, send = line
    run = upload(api, base, ["part.png"])  # the same pixels as the line photo, waiting for a person
    summary = terminal(api, run)
    enable_scoring(monkeypatch, project)
    # The control: with nobody's reject and no failure, the same request is the model's own automatic pass.
    control = send("control").raise_for_status().json()
    must(summary_of(control) == ("합격", ["OK"], True), summary_of(control))
    must(control["carriedDecision"] is None, control)
    return other, run, summary, project, send


def test_a_persons_reject_saved_before_the_record_commit_stops_the_models_own_pass(own_pass, monkeypatch):
    other, run, summary, project, send = own_pass
    real, scored = line_inference.record_line, []

    def reject_first(project, item, *args, **kwargs):
        # The last moment outside the record's own lock and transaction: scoring is over, nothing is recorded.
        if not scored:
            scored.append((item["verdict"], item.get("carriedDecision")))
            saved = decide(other, run, summary, 1, "NG", 0)
            must(saved.status_code == 200, saved.text)
        return real(project, item, *args, **kwargs)

    monkeypatch.setattr(line_inference, "record_line", reject_first)
    answer = send("during").raise_for_status().json()
    must(scored == [("합격", None)], scored)
    record = recorded(project, answer)
    # The reject is in force: the same photo under a new request key is not passed.
    later = send("after").raise_for_status().json()
    must(later["verdict"] != "합격", summary_of(later))
    check(answer["verdict"] != "합격" and record["verdict"] != "합격", (summary_of(answer), summary_of(record)))


def test_a_key_store_failure_after_scoring_never_leaves_a_pass_with_a_failure_reason(own_pass, monkeypatch):
    _, _, _, project, send = own_pass
    evaluate, connect, scored, failed = line_inference.evaluate, line_keys.connect, [], []

    def score(*args):
        result = evaluate(*args)
        scored.append(result["verdict"])
        return result

    @contextmanager
    def locked_once(folder):
        # Whatever the request writes to the key store first after scoring meets a store that stayed locked.
        if scored and not failed:
            failed.append(True)
            raise sqlite3.OperationalError("database is locked")
        with connect(folder) as db:
            yield db

    monkeypatch.setattr(line_inference, "evaluate", score)
    monkeypatch.setattr(line_keys, "connect", locked_once)
    answer = send("locked").raise_for_status().json()
    must(scored == ["합격"] and failed, (scored, failed))
    record = recorded(project, answer)
    must(summary_of(record)[:2] == summary_of(answer)[:2], (summary_of(answer), summary_of(record)))
    # Either answer is right: the model's pass with its own reason (the key status is no part of the verdict), or a
    # review that names the failure. A pass that names a failure is neither.
    check(not (answer["verdict"] == "합격" and "processing_failed" in answer["reasons"]), summary_of(record))


def test_a_record_that_does_not_commit_gives_no_verdict_and_frees_its_request_key(own_pass, monkeypatch):
    """B, the record's own commit (the cross-check of the line design, 중대 4): a ledger that stays locked past its
    timeout gives no verdict, and the same request sent again in the same process is decided, not left pending."""
    _, _, _, project, send = own_pass
    real, failed = line_inference.record_line, []

    def locked_once(*args, **kwargs):
        if not failed:
            failed.append(True)
            raise sqlite3.OperationalError("database is locked")
        return real(*args, **kwargs)

    monkeypatch.setattr(line_inference, "record_line", locked_once)
    first = send("commit-locked")
    check(first.status_code == 503 and first.json()["code"] == "decision_pending", (first.status_code, first.text))
    again = send("commit-locked")
    check(again.status_code == 200, (again.status_code, again.text))
    answer = again.json()
    must(summary_of(recorded(project, answer))[:2] == summary_of(answer)[:2], summary_of(answer))


def test_a_persons_reject_between_the_record_commit_and_the_answer_is_what_the_answer_says(own_pass, monkeypatch):
    """The cross-check of the line design (중대 6): the answer is read once more after the commit, so a person's reject
    saved in between is answered, not the pass the request held in memory."""
    other, run, _, _, send = own_pass
    base = run.rsplit("/inspections/", 1)[0]
    real, rejected = line_inference.record_line, []

    def then_reject(project, item, *args, **kwargs):
        real(project, item, *args, **kwargs)
        if item["verdict"] == "합격" and not rejected:
            saved = other.put(f"{base}/line-decisions/{item['decisionId']}/confirmation",
                              json=dict(revision=0, verdict="NG"))
            must(saved.status_code == 200, saved.text)
            rejected.append(item["decisionId"])

    monkeypatch.setattr(line_inference, "record_line", then_reject)
    answer = send("rejected-before-answer").raise_for_status().json()
    must(rejected == [answer["decisionId"]], rejected)
    check(answer["verdict"] != "합격" and answer["changedAfterFirstReply"], summary_of(answer))


# ------------------------------------------- derived by the cross-check of the design, or found with it


def line_key(api, base, name):
    return api.post(base + "/inference-keys", json={"name": name}).raise_for_status().json()


def infer(api, base, key, data, name="part.png", request=None, **params):
    headers = {"Authorization": "Bearer " + key["key"]}
    if request:
        headers["Idempotency-Key"] = request
    return api.post(base + "/models/operating/infer", params=params, headers=headers,
                    files={"file": (name, data, "image/png")})


def test_a_region_changed_and_changed_back_while_a_photo_is_scored_stops_its_pass(own_pass, reviewers, monkeypatch):  # noqa: F811
    """A model, rule or good-label change that is changed back is caught by its number. The region is compared by
    its shape only, so the same round trip goes unseen (decided on 2026-12-22: compare the region's number)."""
    api, _, base, _ = reviewers
    _, _, _, project, send = own_pass
    real, revisions = line_inference.record_line, []

    def change(expected, include):
        saved = api.put(base + "/inspection-region", json=dict(expectedRevision=expected, include=include))
        must(saved.status_code == 200, saved.text)
        return saved.json()["region"]

    def round_trip(project, item, *args, **kwargs):
        must(item["verdict"] == "합격", summary_of(item))
        before = store.metadata(project)[0].get("inspectionRegion")
        changed = change((before or {}).get("revision", 0), [dict(kind="rect", points=[[0, 0], [.5, 1]])])
        back = change(changed["revision"], [])
        must(back["whole"] and not changed["whole"], (changed, back))
        revisions.append((changed["revision"], back["revision"]))
        return real(project, item, *args, **kwargs)

    monkeypatch.setattr(line_inference, "record_line", round_trip)
    answer = send("region").raise_for_status().json()
    must(revisions == [(1, 2)], revisions)
    record = recorded(project, answer)
    check(answer["verdict"] != "합격" and record["verdict"] != "합격", (summary_of(answer), summary_of(record)))


def test_a_resend_after_the_region_changed_does_not_repeat_the_pass(own_pass, reviewers):  # noqa: F811
    """Found while checking the region above. After a change of the pass criteria or the good label the same resend
    was refused; the region was compared neither there nor in ``current_answer``."""
    api, _, base, _ = reviewers
    _, _, _, project, send = own_pass
    first = send("kept").raise_for_status().json()
    must(summary_of(first) == ("합격", ["OK"], True), summary_of(first))
    saved = api.put(base + "/inspection-region", json=dict(
        expectedRevision=0, include=[dict(kind="rect", points=[[0, 0], [.5, 1]])]))
    must(saved.status_code == 200, saved.text)
    fresh = send("fresh").raise_for_status().json()  # the control: a new request for the photo does not pass
    must(fresh["verdict"] != "합격", summary_of(fresh))
    resent = send("kept")
    must(resent.status_code in (200, 409), resent.text)
    check(resent.status_code == 409 or resent.json()["verdict"] != "합격",
          (resent.status_code, resent.json().get("verdict")))


def test_replay_after_held_miss(team, monkeypatch):  # noqa: F811
    """Copied from ``test_crosscheck_drift_round2_2026_12_22.py`` of the drift watch's second cross-check (finding R13,
    branch xg-drift-2, b8a3e2148); the rest of that file belongs to the drift watch. A pass given before a hold is sent
    again after a person confirmed a miss on another part and the hold was released."""
    from backend.api.v2 import drift_watch as watch
    from backend.tests.test_crosscheck_drift_2026_12_20 import line_client, release_body
    from backend.tests.test_crosscheck_paths import shade
    from backend.tests.test_team_server import login

    _, api = team
    project, send = line_client(team, monkeypatch)
    base = f"/api/v2/projects/{project['id']}"
    first = send().json()
    assert first["verdict"] == "합격"
    with store.transaction(project) as state:
        state[watch.HOLD] = dict(modelId="model", holdId="h", level=2, placedAt=watch.now_iso(), measures=["brightness"])
        watch._record(state, event="placed", modelId="model", level=2, measures=["brightness"])
    headers = next(c.cell_contents for c in send.__closure__ if isinstance(c.cell_contents, dict))

    def another(part, shade_value):
        reply = api.post(base + "/models/operating/infer", params={"partId": part},
                         headers={**headers, "Idempotency-Key": part},
                         files={"file": (part + ".png", shade(shade_value), "image/png")})
        reply.raise_for_status()
        return reply.json()

    miss = another("other", 100)
    assert miss["verdict"] == "재검" and miss["fieldAssignment"]["wouldPass"]
    api.headers.update(login(api, "admin"))
    api.put(base + f"/line-decisions/{miss['decisionId']}/confirmation",
            json={"revision": 0, "verdict": "NG"}).raise_for_status()
    path = base + "/drift/watch"
    api.post(path + "/release", json=release_body(api, path)).raise_for_status()
    api.cookies.clear()
    new = another("new", 130)
    assert new["verdict"] == "재검" and new["fieldAssignment"]["suspended"]
    assert new["fieldAssignment"]["reason"] == "unmeasured_pass_miss"
    replay = send()
    assert replay.status_code in (200, 409)
    check(replay.status_code == 409 or replay.json()["verdict"] != "합격", replay.status_code)
    # Beyond the copied test: the resend says why, as the fresh request does, and what the first answer was.
    assert replay.json()["reasons"] == new["reasons"] == ["unmeasured_pass_miss"], (replay.json()["reasons"], new["reasons"])
    assert replay.json()["changedAfterFirstReply"]["firstVerdict"] == "합격"


@pytest.mark.parametrize("stop", ["criterion", "region"])
def test_a_resend_repeats_the_models_pass_only_while_a_fresh_request_could_pass(own_pass, monkeypatch, stop):
    """The other gates of the record transaction, closed after the first answer: the stored evaluation and a region the
    operating model was not evaluated with. The control is the same resend with every gate open."""
    from backend.api.v2 import inspection_region

    _, _, _, _, send = own_pass
    must(send("control").raise_for_status().json()["verdict"] == "합격", "the control resend does not pass")
    if stop == "criterion":
        monkeypatch.setattr(designation, "stored_pass_facts", lambda *_: {"defects": 30, "missed": 1})
    else:
        monkeypatch.setattr(inspection_region, "held", lambda *_: True)
    must(send("fresh").raise_for_status().json()["verdict"] == "재검", "a fresh request still passes")
    resent = send("control").raise_for_status().json()
    check(resent["verdict"] == "재검", summary_of(resent))


@pytest.mark.parametrize("how", ["undo", "stands"])
def test_a_resend_gives_no_persons_pass_over_a_reject_of_the_same_picture(reviewers, line, how):  # noqa: F811
    """The resend part of finding R5-6 (``test_crosscheck_verdict_round5_2026_12_22.py``); the undo itself belongs to
    the settlement of decisions. ``undo``: the pass comes back when the later reject is taken back. ``stands``: the
    person's pass was never touched. The control: with no reject elsewhere the resend repeats the person's pass."""
    from backend.tests.test_verdict_enumeration import STATED

    api, other, base, project = reviewers
    url, send = line
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    votes = ("NG", "OK", "NG") if how == "undo" else ("NG", "OK")
    for revision, vote in enumerate(votes):
        if vote == "NG" and revision:
            control = send().raise_for_status().json()
            must(control["verdict"] == "합격", summary_of(control))
        api.put(url, json=dict(revision=revision, verdict=vote, **(STATED if vote == "OK" else {}))).raise_for_status()
    if how == "stands":
        control = send().raise_for_status().json()
        must(control["verdict"] == "합격", summary_of(control))
    decide(other, run, summary, 1, "NG", 0, override=True).raise_for_status()
    if how == "undo":
        api.put(url, json=dict(revision=3, verdict=None)).raise_for_status()
    replay = send()
    check(replay.status_code == 409 or replay.json()["verdict"] != "합격", replay.text)


def drift_reaches_the_hold(monkeypatch, project):
    """The drift watch's own tick, with the measurement as the only stand-in: this model's photos changed severely."""
    from backend.api.v2 import drift_watch

    # The reference the fixture earned its automatic pass with stays: one that nothing can be compared with holds
    # every pass by itself (``drift_no_reference``), and the photo below would never have been a pass.
    must(drift_watch.comparable(store.metadata(project)[0].get(drift_watch.REFERENCE)), "no usable reference")
    changed = dict(photos=drift_watch.WINDOW, level=2, unscored=0, measures=[dict(
        key="brightness", level=2, n=drift_watch.WINDOW, m=200, value=.6, outside=120, direction="up")],
        input="run", name=None, latest=drift_watch.now_iso(), rows=[])
    monkeypatch.setattr(drift_watch, "evaluate_inputs", lambda project, state: (
        "model", state[drift_watch.REFERENCE], dict(run=changed)))
    return lambda: drift_watch.tick(store.v2_dir(project), force=True)


def announced(project):
    return line_stops._announced.get(line_stops._key(project), 0)


def eventually(condition, seconds=20):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(.01)
    return False


@pytest.mark.parametrize("stop", ["hold", "reject", "both"])
def test_no_pass_while_a_hold_or_a_reject_waits_to_be_written(own_pass, reviewers, monkeypatch, stop):  # noqa: F811
    """Row 7 of the design's table. A second connection holds the ledger. A line record already has the project's lock
    and waits for the ledger with a pass in hand; the hold and a person's reject start now and wait behind it, and one
    more line photo is sent. The record is first in line, but it may not be a pass: what stops it is known."""
    from backend.api.v2 import drift_watch

    api, member, base, _ = reviewers
    other, run, summary, project, send = own_pass
    place_hold = drift_reaches_the_hold(monkeypatch, project)
    real, scored = line_inference.record_line, Event()
    key = line_key(api, base, "라인")
    ledger = sqlite3.connect(store.v2_dir(project) / decision_records.FILE, isolation_level=None, check_same_thread=False)

    def held_up(project, item, *args, **kwargs):
        if not scored.is_set():
            must(item["verdict"] == "합격", summary_of(item))
            ledger.execute("begin immediate")
            scored.set()
        return real(project, item, *args, **kwargs)

    def record_waits():
        if store.project_lock(project).acquire(blocking=False):
            store.project_lock(project).release()
            return False
        return True

    monkeypatch.setattr(line_inference, "record_line", held_up)
    stops = dict(hold=[place_hold], reject=[lambda: decide(member, run, summary, 1, "NG", 0)])
    stops = stops["hold"] + stops["reject"] if stop == "both" else stops[stop]
    with ThreadPoolExecutor(max_workers=4) as pool:
        try:
            first = pool.submit(send, "first")
            must(scored.wait(30) and eventually(record_waits), "the record does not wait for the ledger")
            writers = [pool.submit(write) for write in stops]
            must(eventually(lambda: announced(project) == len(stops)), announced(project))
            second = pool.submit(infer, api, base, key, png(dot=0), request="second")
        finally:
            ledger.execute("rollback")
            ledger.close()
        answers = [future.result().raise_for_status().json() for future in (first, second)]
        written = [writer.result() for writer in writers]
    must(announced(project) == 0, announced(project))
    if stop != "hold":
        must(written[-1].status_code == 200, written[-1].text)
    if stop != "reject":
        must(drift_watch.held(store.metadata(project)[0], "model"), "the hold was not placed")
    check([answer["verdict"] for answer in answers] == ["재검", "재검"], [summary_of(answer) for answer in answers])
    # A hold is known to the drift watch's own store before it is announced; whichever is read first names the reason.
    known = {line_inference.STOP_UNCONFIRMED} | ({drift_watch.FAILED} if stop != "reject" else set())
    must(set(answers[0]["reasons"]) <= known and answers[0]["reasons"], answers[0]["reasons"])
    for answer in answers:
        record = recorded(project, answer)
        check(record["verdict"] == "재검" and record["fieldImageAvailable"], summary_of(record))
    resent = send("first")
    must(resent.status_code == 200, resent.text)
    check(resent.json()["verdict"] != "합격", summary_of(resent.json()))


def test_a_stop_announced_after_the_commit_still_keeps_the_pass_from_the_line(own_pass, reviewers, monkeypatch):  # noqa: F811
    """The record committed a pass and a reject starts to wait before the answer leaves. The line gets a re-check, and the
    record says what the line got; a resend answers the same, also of an earlier pass and after the stop. Then a new photo passes as before."""
    api, _, base, _ = reviewers
    _, _, _, project, send = own_pass
    real = line_inference.record_line
    writing = line_stops.writing(project)

    def then_announce(project, item, *args, **kwargs):
        real(project, item, *args, **kwargs)
        must(item["verdict"] == "합격", summary_of(item))
        writing.__enter__()

    with monkeypatch.context() as patch:
        patch.setattr(line_inference, "record_line", then_announce)
        answer = send("announced").raise_for_status().json()
    try:
        check(answer["verdict"] == "재검" and answer["reasons"] == [line_inference.STOP_UNCONFIRMED], summary_of(answer))
        record = recorded(project, answer)
        check(summary_of(record) == summary_of(answer) and record["fieldImageAvailable"], summary_of(record))
        # A resend of a pass given earlier is no pass either while the stop waits, and its record says so too.
        earlier = send("control").raise_for_status().json()
        check(earlier["verdict"] == "재검" and earlier["changedAfterFirstReply"]["firstVerdict"] == "합격", earlier)
        check(summary_of(recorded(project, earlier))[:2] == summary_of(earlier)[:2], "the record says something else")
    finally:
        writing.__exit__(None, None, None)
    check(send("announced").raise_for_status().json()["verdict"] == "재검", "the resend passed")
    check(send("control").raise_for_status().json()["verdict"] == "재검", "the pass taken back came back by itself")
    must(send("next").raise_for_status().json()["verdict"] == "합격", "no photo passes any more")


@pytest.mark.parametrize("fault", ["late", "unreadable"])
def test_a_hold_that_cannot_be_read_in_time_is_no_pass(own_pass, reviewers, monkeypatch, fault):  # noqa: F811
    """What holds automatic pass is read once the record has the project and the ledger. Read after the request's own
    limit, the answer is a re-check; not readable at all, there is no verdict and the request key is free again."""
    api, _, base, _ = reviewers
    _, _, _, project, send = own_pass
    key, real = line_key(api, base, "라인"), line_inference.record_line
    held = []

    def record(project, item, *args, **kwargs):
        if held:
            return real(project, item, *args, **kwargs)
        must(item["verdict"] == "합격", summary_of(item))
        held.append(True)
        if fault == "unreadable":
            with monkeypatch.context() as patch:
                def locked(_):
                    raise sqlite3.OperationalError("database is locked")
                patch.setattr(store, "metadata", locked)
                return real(project, item, *args, **kwargs)
        ledger = sqlite3.connect(store.v2_dir(project) / decision_records.FILE, isolation_level=None,
                                 check_same_thread=False)
        ledger.execute("begin immediate")
        release = Timer(4, lambda: (ledger.execute("rollback"), ledger.close()))
        release.start()
        try:
            return real(project, item, *args, **kwargs)
        finally:
            release.join()

    monkeypatch.setattr(line_inference, "record_line", record)
    answer = infer(api, base, key, png(dot=0), request="slow", timeoutSeconds=3)
    must(held, "the record was not reached")
    if fault == "late":
        check(answer.status_code == 200 and answer.json()["reasons"] == [line_inference.STOP_UNCONFIRMED]
              and answer.json()["verdict"] == "재검", answer.text)
    else:
        check(answer.status_code == 503 and "verdict" not in answer.json(), answer.text)
        must(infer(api, base, key, png(dot=0), request="slow", timeoutSeconds=3).status_code == 200)


@pytest.mark.parametrize("where", ["admission", "scoring", "recording", "answering"])
def test_no_pass_leaves_after_the_parts_own_time_is_over(own_pass, reviewers, monkeypatch, where):  # noqa: F811
    """``remainingMs`` is counted from the arrival of the request, wherever the time goes. The control takes as long
    and does not say how much time it had."""
    api, _, base, _ = reviewers
    _, _, _, project, _ = own_pass
    key, data = line_key(api, base, "라인"), png(dot=0)
    holder, name = {"admission": (line_keys, "authorize"), "scoring": (line_inference, "evaluate")}.get(
        where, (line_inference, "record_line"))
    real = getattr(holder, name)

    def slow(*args, **kwargs):
        if where != "answering":
            time.sleep(1.2)
        result = real(*args, **kwargs)
        if where == "answering":  # recorded as a pass in time; the answer has not left yet
            must(args[1]["verdict"] == "합격", summary_of(args[1]))
            time.sleep(1.2)
        return result

    infer(api, base, key, data, request="warm").raise_for_status()
    with monkeypatch.context() as patch:
        patch.setattr(holder, name, slow)
        control = infer(api, base, key, data, request="as-long").raise_for_status().json()
        must(control["verdict"] == "합격", summary_of(control))
        late = infer(api, base, key, data, request="late", remainingMs=1000).raise_for_status().json()
    check(summary_of(late)[:2] == ("재검", ["timeout"]), summary_of(late))
    check(recorded(project, late)["verdict"] == "재검", summary_of(recorded(project, late)))
    eventually(lambda: line_inference._slot.acquire(blocking=False) and (line_inference._slot.release() or True))
    ample = infer(api, base, key, data, request="ample", remainingMs=60000).raise_for_status().json()
    must(ample["verdict"] == "합격", summary_of(ample))


def test_a_resend_with_less_time_left_is_the_same_request(own_pass, reviewers):  # noqa: F811
    api, _, base, _ = reviewers
    _, _, _, project, _ = own_pass
    key, data = line_key(api, base, "라인"), png(dot=0)
    first = infer(api, base, key, data, request="again", remainingMs=60000).raise_for_status().json()
    must(first["verdict"] == "합격", summary_of(first))
    again = infer(api, base, key, data, request="again", remainingMs=30000)
    check(again.status_code == 200 and again.json()["verdict"] == "합격", again.text)
    over = infer(api, base, key, data, request="again", remainingMs=0).raise_for_status().json()
    check(over["verdict"] == "재검" and over["reasons"] == ["timeout"], summary_of(over))
    # The record says what the line was told last, and the resend says what the first answer was.
    check(summary_of(recorded(project, over))[:2] == ("재검", ["timeout"]), summary_of(recorded(project, over)))
    check(over["changedAfterFirstReply"]["firstVerdict"] == "합격", over)


def test_a_photo_whose_time_is_over_on_arrival_is_not_scored(own_pass, reviewers, monkeypatch):  # noqa: F811
    api, _, base, _ = reviewers
    key = line_key(api, base, "라인")
    monkeypatch.setattr(line_inference, "evaluate", lambda *_: must(False, "scored"))
    answer = infer(api, base, key, png(dot=0), request="gone", remainingMs=0).raise_for_status().json()
    check(answer["verdict"] == "재검" and answer["reasons"] == ["timeout"], summary_of(answer))


def test_the_same_request_key_from_another_line_key_is_refused(own_pass, reviewers):  # noqa: F811
    api, _, base, _ = reviewers
    _, _, _, project, _ = own_pass
    first_line, second_line = line_key(api, base, "라인 1"), line_key(api, base, "라인 2")
    data = png(dot=11)
    first = infer(api, base, first_line, data, request="shared").raise_for_status().json()
    must(recorded(project, first)["lineKey"]["id"] == first_line["id"])
    again = infer(api, base, first_line, data, request="shared")  # the control: a resend by the same device
    must(again.status_code == 200 and again.json()["decisionId"] == first["decisionId"], again.text)
    other = infer(api, base, second_line, data, request="shared")
    must(other.status_code in (200, 409), other.text)
    check(other.status_code == 409, (other.status_code, other.json().get("verdict"),
                                     "the first device's record" if other.json().get("decisionId") == first["decisionId"]
                                     else "a record of its own"))


@pytest.mark.parametrize("state", ["unfinished", "earlier version"])
def test_a_request_key_stays_with_its_line_key(own_pass, reviewers, state):  # noqa: F811
    """Unfinished: the first device's request is still open when the second sends the same key. Earlier version: the
    row was written before the line key was kept in it, and the stored decision says whose it is."""
    api, _, base, _ = reviewers
    _, _, _, project, _ = own_pass
    first_line, second_line = line_key(api, base, "라인 1"), line_key(api, base, "라인 2")
    data = png(dot=12)
    first = infer(api, base, first_line, data, request="kept").raise_for_status().json()
    with decision_records.connection(store.v2_dir(project)) as db:
        if state == "unfinished":
            db.execute("update mes.line_requests set decision=null where key='kept'")
        else:
            db.execute("alter table mes.line_requests drop column line_key")
    other = infer(api, base, second_line, data, request="kept")
    check(other.status_code == 409 and other.json()["code"] == "idempotency_conflict", other.text)
    own = infer(api, base, first_line, data, request="kept")
    must(own.status_code == 503 if state == "unfinished" else own.json()["decisionId"] == first["decisionId"], own.text)


@pytest.mark.parametrize("others", [False, True])
def test_an_answer_of_unknown_origin_goes_to_nobody_but_the_only_line(own_pass, reviewers, others):  # noqa: F811
    """A record of a version that kept no line key anywhere. With one line key in the project it can only be that
    line's; with a second one, also a revoked one, nobody gets it (ruling: one key never receives another's answer)."""
    api, _, base, _ = reviewers
    _, _, _, project, send = own_pass
    first = send("old").raise_for_status().json()
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("update mes.line_requests set line_key=null, decision=json_remove(decision,'$.lineKey') where key='old'")
    if others:
        second = line_key(api, base, "둘째 라인")
        check(infer(api, base, second, png(dot=0), request="old").status_code == 409, "the second line got the answer")
        api.delete(f"{base}/inference-keys/{second['id']}").raise_for_status()
    again = send("old")
    if others:
        check(again.status_code == 409 and again.json()["code"] == "idempotency_conflict", again.text)
    else:
        must(again.json()["decisionId"] == first["decisionId"], again.text)


@pytest.fixture
def station(server, monkeypatch):  # noqa: F811
    """One monitored line key, and a way to send a photo with it. Copied, reduced, with the two tests below from the
    cross-checks of the inspection time (branch xg-perf-2, e97f65e38: ``test_review_claude_perf_2026_12_22.py`` and
    ``test_crosscheck_perf_round2_2026_12_22.py``); the rest of those files belongs to that work."""
    import io
    from types import SimpleNamespace

    from fastapi import Request, UploadFile

    from backend.tests.test_api_v2 import create
    from backend.tests.test_operating_model import _project

    app, api = server
    pid = create(api)
    project = _project(app, pid)
    with store.transaction(project) as state:
        store.add_job(state, "m", "training", last_state="done")
        state.update(activeModelId="m", designationHistory=[dict(modelId="m")])
    folder = app.state.project_dir
    kid = line_keys.issue(folder, pid, "admin", "검사", monitor=True)["id"]

    def send(part, *, key):
        request = Request(dict(type="http", app=app, path_params={"project_id": pid}))
        request.state.scoped_project = project
        request.state.line_key_id = kid
        request.state.line_received_at = time.time()
        return line_inference.infer(pid, "operating", request, UploadFile(io.BytesIO(png()), filename="p.png"),
                                    timeoutSeconds=10, partId=part, idempotency_key=key)

    return SimpleNamespace(project=project, folder=folder, send=send)


def test_region_changed_after_pass(station, monkeypatch):
    """C10. Closed by the region number (D2); the change is made as that cross-check made it."""
    from backend.api.v2 import inspection_region, routes

    monkeypatch.setattr(designation, "stored_pass_facts", lambda *_: dict(
        split="val", total=1000, defects=500, missed=0, overcalls=0, missedLocations=None))
    monkeypatch.setattr(line_inference, "evaluate", lambda *_: dict(
        verdict="합격", reasons=["OK"], modelVerdict="OK", score=.99,
        policy=dict(inspectionRegion=inspection_region.record(None))))
    must(station.send("a", key="original")["verdict"] == "합격")
    with store.transaction(station.project) as state:
        store.invalidate_pass_exceptions(state, "test", "영역 변경", changed_rule=False)
        state[inspection_region.KEY] = dict(inspection_region.empty(1),
                                            include=[dict(kind="rect", points=[[0, 0], [.5, 1]])])
    must(station.send("a", key="new")["verdict"] == "재검")
    try:
        replay = station.send("a", key="original")
    except routes.ApiV2Error as error:
        must(error.status == 409, error.code)
        return
    check(replay["verdict"] != "합격", replay["reasons"])


def test_status_write_does_not_prevent_replay(station, monkeypatch):
    """C5. The note that a photo arrived cannot be written; the answer on record is still given. A new photo is
    inspected as well."""
    monkeypatch.setattr(line_inference, "evaluate", lambda *_: dict(
        verdict="불합격", modelVerdict="NG", reasons=["NG"], score=.99))
    first = station.send("a", key="retry")
    must(first["verdict"] == "불합격", first["reasons"])
    with line_keys.connect(station.folder) as db:
        db.execute("""create trigger full_activity before insert on key_input
                      begin select raise(abort, 'activity unavailable'); end""")
    try:
        try:
            again = station.send("a", key="retry")
        except sqlite3.IntegrityError as error:
            raise Unsafe("the committed reject cannot be retrieved") from error
        check(again["decisionId"] == first["decisionId"] and again["verdict"] == "불합격", again)
        fresh = station.send("b", key="fresh")
        check(fresh["verdict"] == "불합격" and fresh["decisionId"] != first["decisionId"], fresh)
    finally:
        with line_keys.connect(station.folder) as db:
            db.execute("drop trigger full_activity")


def test_a_failed_ledger_commit_does_not_leave_the_request_key_stuck(own_pass, monkeypatch):
    _, _, _, project, send = own_pass
    record, connect, recording, failed = line_inference.record_line, decision_records.connection, [], []

    @contextmanager
    def fails_at_commit(directory):
        with connect(directory) as db:
            yield db
            if recording and db.in_transaction and not failed:
                failed.append(db.total_changes)  # raised inside the connection's own block: SQLite rolls back
                raise sqlite3.OperationalError("database is locked")

    def recorded_once(*args, **kwargs):
        recording.append(True)
        try:
            return record(*args, **kwargs)
        finally:
            recording.clear()

    monkeypatch.setattr(line_inference, "record_line", recorded_once)
    monkeypatch.setattr(decision_records, "connection", fails_at_commit)
    try:
        first = send("commit")
        first = (first.status_code, first.json().get("verdict"))
    except sqlite3.OperationalError as error:  # the test client hands on what the server answers as a 500
        first = (500, str(error))
    must(failed and first[1] != "합격", (failed, first))
    resent = send("commit")
    must(resent.status_code in (200, 503), resent.text)
    # The store works again. The resend must get an answer that is on record; how the first try was answered (a
    # review, or an error the caller counts as one) is left to the fix.
    check(resent.status_code == 200, (first, resent.status_code, resent.json().get("code")))
    must(recorded(project, resent.json())["verdict"] == resent.json()["verdict"], resent.text)


def evidence_project(app, api, monkeypatch, name, readable):
    """Open field evidence whose confirmations all date from a time when the training record was not readable: the
    evidence is complete, but no automatic pass has ever been open. The policy is frozen per request as shipped."""
    from backend.tests.test_field_evidence import config, seed_catches

    _, base, project = goodbad(app.state.core, api, name)
    stand_in(monkeypatch, model_pass)
    facts = dict(independentDefects=12, independentMisses=0, missRateUpper95=None, threshold=.8,
                 reason="miss_bound_exceeded", reviewThreshold=.8, modelCreatedAt="2026-12-01T00:00:00.000Z")
    monkeypatch.setattr(inspection, "run_policy", lambda project, model, state: field_evidence.apply(
        project, model, state, dict(facts, automaticPassSuspended=False)))
    monkeypatch.setattr(designation, "stored_pass_facts", lambda *_: {"defects": 30, "missed": 0})
    monkeypatch.setattr(field_evidence, "DEFAULT_AUDIT_PERCENT", 0)

    def model_state(*args):
        if not readable["now"]:
            raise OSError("the training record cannot be read")
        return {"photos": {"t": {"sha256": "a" * 64}}}

    monkeypatch.setattr(model_manifests, "model_state", model_state)
    cfg = dict(config("model"), inputsKnown=False)
    with decision_records.connection(store.v2_dir(project)) as db:
        seed_catches(db, cfg, 97)
        must(units(db) == {cfg["key"]: 0}, units(db))
    return base, project


def units(db):
    return dict(db.execute("select key,verifiedOpened from mes.field_units").fetchall())


@pytest.mark.parametrize("left", ["timeout", "commissioning", "home"])
def test_only_a_recorded_photo_steers_the_sampling_of_later_photos(reviewers, monkeypatch, left):  # noqa: F811
    """A photo held on arrival and inspected again later: a person sees it, unless something without a production
    record (an answer given up on, a commissioning photo, the home screen) read the policy in between."""
    api = reviewers[0]
    app = api.app
    readable = {"now": False}

    def scenario(name, leave):
        base, project = evidence_project(app, api, monkeypatch, name, readable)
        key = line_key(api, base, "라인")
        readable["now"] = True
        if leave == "timeout":
            real, release, scored = line_inference.evaluate, Event(), []

            def slow(*args):
                result = real(*args)
                scored.append(result["verdict"])
                must(release.wait(20))
                return result

            with monkeypatch.context() as patch:
                patch.setattr(line_inference, "evaluate", slow)
                try:
                    late = infer(api, base, key, png(dot=21), "late.png", timeoutSeconds=1).json()
                finally:
                    release.set()
                must(line_inference._slot.acquire(timeout=20))
                line_inference._slot.release()
            must(scored and late["reasons"] == ["timeout"] and not late["fieldAssignment"], (scored, late))
        elif leave == "commissioning":
            run = "0123456789abcdef"
            opened = api.post(base + "/line-commissioning", json=dict(run=run, seconds=60),
                              headers={"Authorization": "Bearer " + key["key"]})
            must(opened.status_code == 200 and opened.json()["open"], opened.text)
            trial = infer(api, base, key, png(dot=21), "late.png", commissioningRun=run).json()
            must(trial["commissioningRun"] == run, trial)
        elif leave == "home":
            must(any(item["projectId"] == project["id"] for item in api.get("/api/v2/home").json()["items"]))
        # The training record is unreadable again when the photo arrives, and readable when it is inspected again.
        readable["now"] = False
        held = infer(api, base, key, png(dot=22), "photo.png").json()
        must(held["verdict"] == "재검" and held["fieldAssignment"], held)
        must(held["fieldAssignment"]["suspended"], held)
        readable["now"] = True
        again = infer(api, base, key, png(dot=22), "photo.png").json()
        must(again["fieldAssignment"]["bundle"] == held["fieldAssignment"]["bundle"], again)
        return held["fieldAssignment"]["stream"], again["verdict"], again["reasons"]

    control = scenario("근거 대조", None)
    must(control == ("held", "재검", ["inherited_review"]), control)
    after = scenario("근거 잔여", left)
    check(after == control, (control, after))


def test_looking_at_a_policy_or_recounting_it_registers_nothing(reviewers, monkeypatch):  # noqa: F811
    """The siblings of the reads above that ended in the same registration: a recount (which a read starts when a
    second person's opinion was not projected yet) and a changed target. The figures shown stay what they were."""
    api = reviewers[0]
    readable = {"now": True}
    _, project = evidence_project(api.app, api, monkeypatch, "근거 조회", readable)
    state = store.metadata(project)[0]
    facts = inspection.run_policy(project, "model", state)
    must(facts["verified"] and facts["verifiedOpenedUnits"] == facts["registeredUnits"] == 1, facts)
    key = facts["fieldConfig"]["key"]
    with decision_records.connection(store.v2_dir(project)) as db:
        field_evidence.recount_withdrawals(db, {key: facts["fieldConfig"]})
        must(field_evidence.permission(facts["fieldConfig"], field_evidence.read(db, key))["verified"])
    field_evidence.change_target(project, state)
    with decision_records.connection(store.v2_dir(project)) as db:
        check(units(db) == {key: 0}, units(db))


def test_resuming_one_line_does_not_send_another_lines_part_to_review(own_pass, reviewers, monkeypatch):  # noqa: F811
    """Not a way to a pass: the harm is a part of a line nobody touched that goes to review as busy. The other line
    belongs to another project, because a line of the same project waits for the project lock the resume holds."""
    api, member, base, _ = reviewers
    stopped = line_key(api, base, "멈춘 라인")
    _, other_base, _ = goodbad(api.app.state.core, api, "다른 라인")
    running = line_key(api, other_base, "도는 라인")
    before = infer(api, other_base, running, png(dot=31), "before.png").raise_for_status().json()
    must(before["reasons"] != ["inference_busy"], before)
    prepare, loading, release = line_inference.prepare_line_model, Event(), Event()

    def slow_load(*args):
        if not loading.is_set():  # only the resume's own model check
            loading.set()
            must(release.wait(20))
        return prepare(*args)

    monkeypatch.setattr(line_inference, "prepare_line_model", slow_load)
    with ThreadPoolExecutor(max_workers=1) as pool:
        resuming = pool.submit(api.post, f"{base}/inference-keys/{stopped['id']}/resume")
        try:
            must(loading.wait(15), "the resume did not reach the model check")
            during = infer(member, other_base, running, png(dot=32), "during.png").raise_for_status().json()
        finally:
            release.set()
        must(resuming.result().status_code == 200, resuming.result().text)
    check(during["reasons"] != ["inference_busy"], summary_of(during))


def error_of(api, base, key):
    return next(row for row in api.get(base + "/operations-status").json()["lineKeys"] if row["id"] == key["id"])["stopReason"]


def test_a_resume_waits_for_its_own_lines_photo_only(own_pass, reviewers, monkeypatch):  # noqa: F811
    """Defect C, both ways: a photo of another line does not refuse the resume; a photo of this line does, also after
    its request was answered re-check (timeout) while the evaluation still runs."""
    api, member, base, _ = reviewers
    mine, other = line_key(api, base, "재개할 라인"), line_key(api, base, "도는 라인")
    evaluate, scoring, release = line_inference.evaluate, Event(), Event()

    def slow(*args):
        scoring.set()
        must(release.wait(30))
        return evaluate(*args)

    def resume(key):
        return api.post(f"{base}/inference-keys/{key['id']}/resume")

    must(resume(mine).status_code == 200)
    monkeypatch.setattr(line_inference, "evaluate", slow)
    try:
        answer = infer(member, base, other, png(dot=0), timeoutSeconds=1).raise_for_status().json()
        must(scoring.is_set() and answer["reasons"] == ["timeout"], summary_of(answer))
        check(resume(mine).status_code == 200, "a photo of another line refuses the resume")
        check(resume(other).status_code == 409, "the line's own evaluation still runs")
    finally:
        release.set()
    must(eventually(lambda: resume(other).status_code == 200), "the resume stays refused")


def test_a_resume_does_not_hide_an_error_found_after_it_began(own_pass, reviewers, monkeypatch):  # noqa: F811
    api, _, base, _ = reviewers
    folder = api.app.state.core.state.project_dir
    key = line_key(api, base, "라인")
    path = f"{base}/inference-keys/{key['id']}/resume"
    line_keys.set_error(folder, key["id"], time.time(), "이전 오류.")
    prepare = line_inference.prepare_line_model

    def found_meanwhile(*args):
        # A request that arrived long before the resume finds its error while the resume checks the model.
        line_keys.set_error(folder, key["id"], time.time() - 60, "새 오류.")
        return prepare(*args)

    with monkeypatch.context() as patch:
        patch.setattr(line_inference, "prepare_line_model", found_meanwhile)
        check(api.post(path).status_code == 409, "resumed over a new error")
    check("새 오류." in (error_of(api, base, key) or ""), error_of(api, base, key))
    must(api.post(path).status_code == 200 and error_of(api, base, key) is None, error_of(api, base, key))
    # The request arrived before the resume and finds its error after it.
    line_keys.set_error(folder, key["id"], time.time() - 60, "늦게 찾은 오류.")
    check("늦게 찾은 오류." in (error_of(api, base, key) or ""), error_of(api, base, key))
    # A photo that arrived before the error was found proves nothing about it; one that arrived later does.
    line_keys.set_error(folder, key["id"], time.time() - 30, None)
    check("늦게 찾은 오류." in (error_of(api, base, key) or ""), error_of(api, base, key))
    line_keys.set_error(folder, key["id"], time.time() + 1, None)
    must(error_of(api, base, key) is None, error_of(api, base, key))


def test_an_evaluation_that_never_ends_stands_as_an_alert_that_names_its_line(own_pass, reviewers, monkeypatch):  # noqa: F811
    """Every line of the server is answered re-check meanwhile. The alert is one per evaluation however many photos
    follow, names the line only inside its own project, and goes when the evaluation ends."""
    api, member, base, project = reviewers
    app = api.app.state.core
    _, other_base, other_project = goodbad(app, api, "다른 프로젝트")
    stuck_line, second = line_key(api, base, "멈춘 라인"), line_key(api, base, "둘째 라인")
    quiet, foreign = line_key(api, base, "조용한 라인"), line_key(api, other_base, "바깥 라인")
    evaluate, scoring, release = line_inference.evaluate, Event(), Event()

    def endless(*args):
        scoring.set()
        must(release.wait(60))
        return evaluate(*args)

    def alerts(project):
        operations_status.queue_alerts(project)
        with decision_records.connection(store.v2_dir(project)) as db:
            return [json.loads(row[0]) for row in db.execute(
                "select body from mes.outbox where json_extract(body,'$.type')='input_stopped' order by id")]

    monkeypatch.setattr(decision_records.webhook_transport, "destination", lambda _: None)
    monkeypatch.setattr(decision_records, "deliver", lambda *_: None)  # nothing leaves the test
    api.put(base + "/decision-webhook", json={"url": "https://localhost/hook"}).raise_for_status()
    monkeypatch.setattr(line_inference, "evaluate", endless)
    try:
        first = infer(member, base, stuck_line, png(dot=0), timeoutSeconds=1).raise_for_status().json()
        must(scoring.is_set() and first["reasons"] == ["timeout"], summary_of(first))
        must(error_of(api, base, stuck_line) is None and not alerts(project), "an alert before the limit")
        monkeypatch.setattr(line_flights, "STUCK_SECONDS", 0.)
        for key, where in ((second, base), (second, base), (foreign, other_base)):
            busy = infer(member, where, key, png(dot=0)).raise_for_status().json()
            must(busy["verdict"] == "재검" and busy["reasons"] == ["inference_busy"], summary_of(busy))
            alerts(project)
        for key in (stuck_line, second):
            check("라인 ‘멈춘 라인’" in (error_of(api, base, key) or ""), error_of(api, base, key))
        must(error_of(api, base, quiet) is None, "a line that sent nothing is alerted")
        reason = error_of(api, other_base, foreign) or ""
        check("다른 프로젝트의 라인" in reason and "멈춘 라인" not in reason, reason)
        sent = alerts(project)
        check([(row["inputId"], row["message"]) for row in sent].count(
            (stuck_line["id"], operations_status.STUCK_MESSAGE)) == 1 and len(sent) == 2, sent)
    finally:
        release.set()
    must(eventually(lambda: line_flights.stuck() is None), "the evaluation did not end")
    for where, key in ((base, stuck_line), (base, second), (other_base, foreign)):
        check(error_of(api, where, key) is None, "the alert stays after the evaluation ended")
    must(infer(member, base, second, png(dot=0)).raise_for_status().json()["reasons"] != ["inference_busy"])
