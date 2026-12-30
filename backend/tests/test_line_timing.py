"""Line response times and overload: judged requests apart from busy, late, repeated and refused ones, and a
measurement that can never change, delay or drop an answer."""
import ast
import asyncio
import csv
import importlib
import inspect
import io
import json
import random
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend import line_timing as T
from backend.api.v2 import decision_records, line_answers, line_flights, line_inference, line_keys, line_response, store
from backend.api.v2.decision_reasons import MESSAGES
from backend.api.v2.original_input import INPUT_GUIDANCE
from backend.tests.test_api_v2 import png
from backend.tests.test_operating_model import _project
from backend.tests.test_team_server import ORIGIN, login, team  # noqa: F401  (pytest fixture)


def row(outcome="judged", at=0.0, ms=400.0, *, deadline=5.0, project="p", hold=None, commissioning=False, key="k"):
    return dict(outcome=outcome, at=at, ms=ms, deadline=deadline, project=project, key=key, reason=None,
                commissioning=commissioning, slotMs=hold)


def judged(at, hold=300.0):
    return row(at=at, ms=hold + 100, hold=hold)


# ------------------------------------------------------------------------------------------------ the numbers

# Every reason that is no judgment. A reason the product has must be here or in ``JUDGED_REASONS``.
FAILURES = {"processing_failed", "engine_error", "no_verdict", "unreadable", "too_large", "commissioning_closed",
            "inference_busy", "timeout", "model_not_designated", "model_evidence_unavailable", "legacy_model_inputs",
            "training_history_unavailable", "duplicate_content", "derived_image", "synthetic", "unsupported_format",
            "no_photo", "photo_incomplete", "invalid_request_key", "model_files_changed", "inspection_region_unreadable",
            "stored_unreadable", "model_not_ready",  # no model could judge it
            "removed_before_inspection", "replaced_before_inspection",
            "stopped_before_inspection", "stopped_without_copy", "kept_photo_unused", "secured_copy_changed",  # the model never saw the photo
            "record_damaged",  # nobody can read what was decided: not known is not judged
            *INPUT_GUIDANCE}
# Placed before the work that brings them is merged; there each of them has a message.
ARRIVING = {"drift_calculation_failed", "drift_collecting", "drift_no_reference", "drift_recheck"}
V2 = Path(line_inference.__file__).parent


def reasons_written(source, constant=lambda module, name: None):
    """The reasons a module's code gives to a result: texts and named constants under ``reason``, ``reasons``,
    ``refused``, ``processingError`` or a name that ends in ``_reason``, or handed to a function that writes them.
    ``constant``: the text of a module's constant (module None: the module itself)."""
    keys, found = ("reason", "reasons", "refused", "processingError"), set()
    writers = ("failed", "_not_passed", "_never_answered", "_resend_not_passed")

    def collect(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            found.add(node.value)
        elif isinstance(node, ast.Name):
            found.add(constant(None, node.id))
        elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            found.add(constant(node.value.id, node.attr))
        for part in (*getattr(node, "elts", ()), *getattr(node, "values", ())) if not isinstance(node, ast.Dict) else ():
            collect(part)
        if isinstance(node, ast.IfExp):
            collect(node.body), collect(node.orelse)

    def assign(target, value):
        name = target.id if isinstance(target, ast.Name) else getattr(getattr(target, "slice", None), "value", None)
        if name in keys or isinstance(name, str) and name.endswith("_reason"):
            collect(value)
        elif isinstance(target, ast.Tuple) and isinstance(value, ast.IfExp):
            assign(target, value.body), assign(target, value.orelse)
        elif isinstance(target, ast.Tuple) and isinstance(value, ast.Tuple):
            for pair in zip(target.elts, value.elts):
                assign(*pair)

    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.keyword) and node.arg in keys:
            collect(node.value)
        elif isinstance(node, ast.Call) and getattr(node.func, "id", None) in writers:
            for value in node.args:
                collect(value)
        elif isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values):
                if getattr(key, "value", None) in keys:
                    collect(value)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                assign(target, node.value)
    return found - {None}


def constants_of(own):
    """The text constants a module can name, its own and those of the modules it uses."""
    def constant(module, name):
        value = getattr(own if module is None else getattr(own, module, None), name, None)
        return value if isinstance(value, str) else None
    return constant


def test_every_reason_of_the_product_is_placed():
    """A new reason fails here until someone decides whether the photo was judged."""
    assert T.JUDGED_REASONS.isdisjoint(FAILURES)
    placed = T.JUDGED_REASONS | FAILURES
    assert set(MESSAGES) <= placed, sorted(set(MESSAGES) - placed)
    # Those with a message, and three that only the code knows: nothing stays placed that no longer exists.
    assert placed - set(MESSAGES) - ARRIVING == {
        "learned_enhancement_requires_review", "calibration_processing_failed", "insufficient_good_score_variation"}
    # A reason may also be written without a message: read the modules that give a line's photo its reason.
    written = {}
    kept_photos = V2 / "line_originals.py"  # its reasons say why a photo was not kept, not what came of it
    for path in [*(set(V2.glob("line_*.py")) - {kept_photos}), *(V2 / f"{name}.py" for name in (
            "inspection", "decision_records", "verdicts", "carried", "pass_invariant"))]:
        own = importlib.import_module(f"backend.api.v2.{path.stem}")
        for reason in reasons_written(path.read_text(encoding="utf-8"), constants_of(own)):
            written.setdefault(reason, path.name)
    assert not {reason: name for reason, name in written.items() if reason not in placed}
    assert {"timeout", "drift_hold", "inspection_region_changed", "pass_rule_changed", "no_verdict"} <= set(written)
    # The reading itself finds a reason in each form the code uses.
    assert reasons_written("""
item.update(verdict="x", reasons=["a"])
reason = "b" if held else region.NEW
item["processingError"] = reason or "c"
verdict, reason = "REVIEW", "d" if one else "e"
verdict, reason = ("REVIEW", OWN) if two else (verdict, None)
found = {"reason": "f", "label": "not one"}
failed("g")
own_reason = "h" if three else None
""", lambda module, name: f"{module}.{name}" if name.isupper() else None) == {
        "a", "b", "region.NEW", "c", "d", "e", "None.OWN", "f", "g", "h"}


def test_what_rewrites_a_reason_and_what_finds_a_decision_are_placed():
    """Two more lists beside the judging reasons, each with its own question. A new reason ``record_line`` writes, or a
    new refusal of ``take_request``, fails here until someone decides it."""
    # May this reason stand over a refusal or a failure? Then the replay tool cannot say what the answer was.
    only_over_a_judgment = {"pass_candidate_held", "redesignation_confirmation_required", "reject_suspended",
                            "inspection_region_hidden", "drift_hold", "changed_evidence", "low_confidence",
                            "same_photo_other_part", "capture_unproven", "stop_unconfirmed", "line_pass_not_released",
                            "timeout"}  # over a pass, when the time the device had left is over
    # ``record_line`` may hand the work to a function of the same name with an underscore.
    source = "".join(inspect.getsource(getattr(line_inference, name)) for name in ("record_line", "_record_line")
                     if hasattr(line_inference, name))
    written = reasons_written(source, constants_of(line_inference))
    assert {"pass_rule_changed", "normal_label_changed", "model_not_designated"} <= written  # the scan reads the right place
    assert written <= T.REWRITTEN | only_over_a_judgment
    assert T.REWRITTEN <= T.JUDGED_REASONS | FAILURES
    # Did the request key already have a decision? A key used for another photo is a refusal of its own.
    codes = {node.args[1].value for node in ast.walk(ast.parse(inspect.getsource(line_answers.take_request)))
             if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "ApiV2Error"}
    assert "decision_pending" in codes and codes <= T.STORED_CODES | {"idempotency_conflict"}


def test_only_an_answer_that_judged_the_photo_is_a_verdict():
    result = dict(verdict="재검", modelVerdict="REVIEW", policyVersion="v", reasons=["low_confidence"])
    for code in T.JUDGED_REASONS | FAILURES:
        assert T.evaluated(dict(result, reasons=[code])) == (code if code in FAILURES else "judged"), code
    # An unknown reason, a missing verdict of the model and an error are no judgment.
    assert T.evaluated(dict(result, modelVerdict=None, reasons=["operator_decision"])) == "no_verdict"
    assert T.evaluated(dict(result, reasons=[])) == T.evaluated(None) == T.evaluated([]) == "no_verdict"
    # Nor is a reason that reads like the mark of success.
    assert T.evaluated(dict(result, reasons=[T.JUDGED])) == "no_verdict"


@pytest.mark.parametrize("verdict,model", [("합격", "OK"), ("불합격", "NG"), ("재검", "REVIEW")])
def test_a_reason_nobody_placed_is_never_judged_in_time(verdict, model):
    body = dict(verdict=verdict, modelVerdict=model, policyVersion="v", reasons=["a_reason_of_tomorrow", "OK"])
    seen = [T.classify(200, body, engine=T.evaluated(body)),  # decided and observed
            T.classify(200, body),  # answered, the decision not observed
            T.seen_from_outside(200, body)]  # by the replay tool
    assert seen == [("failed", "a_reason_of_tomorrow")] * 3
    found = T.summarize([dict(row(ms=10.0), outcome=outcome) for outcome, _ in seen])
    assert (found["judged"], found["late"], found["timed"], found["failed"]) == (0, 0, 0, 3)


def test_what_happened_decides_the_outcome_and_not_how_the_answer_reads():
    answer = lambda reason: dict(verdict="재검", policyVersion="v", reasons=[reason])
    assert T.classify(200, answer("low_confidence"), engine="judged") == ("judged", None)
    # Another model was designated meanwhile: a judged photo stays judged, a failed one stays failed.
    assert T.classify(200, answer("model_not_designated"), engine="judged") == ("judged", None)
    assert T.classify(200, answer("model_not_designated"), engine="processing_failed") == ("failed", "processing_failed")
    # The rule changed meanwhile: what was refused or failed before it keeps its own class.
    for reason, outcome in (("inference_busy", "busy"), ("timeout", "timeout"), ("processing_failed", "failed")):
        for rewritten in ("pass_rule_changed", "normal_label_changed", "model_not_designated"):
            assert T.classify(200, answer(rewritten), engine=reason)[0] == outcome
    # Answered as judged, but nobody saw the decision: not known, and never judged.
    assert T.classify(200, answer("low_confidence")) is None
    assert T.classify(200, answer("too_large")) == ("failed", "too_large")
    assert T.classify(200, answer("inference_busy"))[0] == "busy" and T.classify(200, answer("timeout"))[0] == "timeout"
    assert T.classify(200, None)[0] == T.classify(200, [])[0] == T.classify(None, None)[0] == "failed"
    # A stored decision, given again or refused, is a repeat and says nothing about why.
    for status, body in ((200, answer("low_confidence")), (409, dict(code="pass_rule_changed")), (503, dict(code="decision_pending"))):
        assert T.classify(status, body, stored=True, engine=None) == ("resent", None)
    assert T.classify(409, dict(code="idempotency_conflict")) == ("failed", "idempotency_conflict")
    assert T.classify(429, {}, limited=True) == ("limited", None) and T.classify(429, {}) == ("failed", "http_429")
    # A client sees the answer only.
    assert T.seen_from_outside(200, answer("low_confidence"))[0] == "judged"
    assert T.seen_from_outside(200, dict(answer("low_confidence"), policyVersion=None))[0] == "failed"
    assert T.seen_from_outside(200, answer("pass_rule_changed")) == ("failed", "pass_rule_changed")
    assert T.seen_from_outside(200, dict(answer("low_confidence"), verdict="ok"))[0] == "failed"
    assert T.seen_from_outside(None, None)[0] == T.seen_from_outside(429, {})[0] == "failed"


def test_instant_busy_answers_never_enter_the_response_time():
    rows = [judged(i, 300) for i in range(20)] + [row("busy", at=i + .1, ms=3) for i in range(60)]
    rows += [row("timeout", at=50, ms=5100), row("resent", at=51, ms=2), row("limited", at=52, ms=1), row("failed", at=53, ms=1)]
    out = T.summarize(rows)
    assert (out["medianMs"], out["p95Ms"], out["maxMs"]) == (400, 400, 400)
    assert {name: out[name] for name in T.OUTCOMES} == dict(judged=20, busy=60, timeout=1, resent=1, limited=1, failed=1)
    assert sum(out[name] for name in T.OUTCOMES) == out["requests"] == 84
    assert (out["judged"], out["late"], out["timed"]) == (20, 0, 20)


def test_an_answer_after_the_deadline_is_late_and_never_judged():
    rows = [row(ms=900, deadline=5), row(ms=1100, deadline=1), row("busy", ms=2, deadline=5)]
    counts = lambda rows, *assumed: tuple(T.summarize(rows, *assumed)[name] for name in ("judged", "late", "busy", "requests"))
    # The deadline a request carried stands, whatever is assumed for others.
    assert counts(rows) == counts(rows, .5) == counts(rows, 60) == (1, 1, 1, 3)
    bare = [*rows, row(ms=1500, deadline=None)]
    assert (counts(bare), counts(bare, 1.5), counts(bare, 1.4)) == ((2, 1, 1, 4), (2, 1, 1, 4), (1, 2, 1, 4))
    # On the deadline is in time; the late answer stays among the times, where the slowest one must be seen.
    assert T.summarize([row(ms=1000, deadline=1)])["judged"] == 1
    assert (T.summarize(rows)["timed"], T.summarize(rows)["maxMs"]) == (2, 1100)


def test_the_pace_of_a_line_is_a_mean_over_half_a_minute():
    steady = [row(at=i * .4) for i in range(100)]
    assert T.cycle(steady) == pytest.approx(400, abs=.5)
    # Refused and repeated requests are part of the pace; three photos at once every three
    # seconds are 30 seconds with 33 photos, not one a second: the stretch may begin and end with a burst.
    assert T.cycle([dict(item, outcome=("limited", "resent")[i % 2]) for i, item in enumerate(steady)]) == T.cycle(steady)
    assert T.cycle([row(at=i // 3 * 3) for i in range(60)]) == 937.5
    # The fastest stretch counts, not the average of the day; a short run says nothing.
    assert T.cycle([row(at=-10_000 + i * 60) for i in range(50)] + steady) == T.cycle(steady)
    assert T.cycle(steady[:50]) is None and T.cycle([]) is None


def test_the_fastest_stretch_is_the_fastest_of_all_and_never_crosses_the_limit_by_rounding():
    draw = random.Random(1)
    for _ in range(300):
        at, moment = [], 0
        for _ in range(draw.randrange(40)):
            moment += draw.choice([0, 0, .01, 1, 5, 29, 30, draw.random() * 40])
            at.append(moment)
        every = [(b - a) / (j - i) for i, a in enumerate(at) for j, b in enumerate(at) if j > i and b - a >= 30]
        assert T.cycle([row(at=moment) for moment in at]) == (
            round(1000 * min(every), 5) if every else None)
    limit = 60_000 / line_keys.PER_MINUTE
    epoch = 1.8e9
    assert T.cycle([row(at=epoch + i * limit / 1000) for i in range(200)]) == limit
    for beside in (.01, .00005):
        assert T.cycle([row(at=epoch + i * (limit - beside) / 1000) for i in range(200)]) < limit
        assert T.cycle([row(at=epoch + i * (limit + beside) / 1000) for i in range(200)]) > limit


@pytest.mark.parametrize("count,median,p95", [(0, False, False), (4, False, False), (5, True, False), (19, True, False), (20, True, True)])
def test_too_few_samples_give_no_percentile(count, median, p95):
    out = T.summarize([row(at=i, ms=100 + i) for i in range(count)] + [row("busy", at=99, ms=1)] * 30)
    assert (out["medianMs"] is not None, out["p95Ms"] is not None) == (median, p95)
    assert out["maxMs"] == (99 + count if count else None)
    if p95:
        assert out["p95Ms"] == 118 < out["maxMs"]  # nearest rank: the 19th of 20


def test_spacing_leaves_repeated_requests_out():
    rows = [row(at=i * 1.5) for i in range(8)] + [row("resent", at=i * 1.5 + .01, ms=1) for i in range(8)]
    assert T.summarize(rows)["spacingMs"] == 1500


# ------------------------------------------------------------------------------------------------ the notes

def event(at, project="p", **more):
    return dict(id=f"{project}-{at}", at=at, project=project, key="k", ms=1.0, deadline=5.0, status=429, limited=True, body=[],
                commissioning=False, slotMs=None) | more


def reasons(kept):
    return [gap["reason"] for gap in kept["incomplete"]]


def forget_start(path):
    """As if recording had begun long ago."""
    path.touch()
    assert T.RECORDER.flush(10, look=[path])
    with closing(sqlite3.connect(path, timeout=10)) as db, db:
        db.execute("delete from gaps where reason='start'")


@pytest.fixture
def notes(tmp_path, monkeypatch):
    monkeypatch.setattr(T, "RECORDER", T.Recorder())
    monkeypatch.setattr(T, "SETTLE", 0)
    path = tmp_path / T.FILE

    def restart(clean=True):
        """The next server on the same file."""
        if clean:
            assert T.RECORDER.close([path])
        monkeypatch.setattr(T, "RECORDER", T.Recorder())  # the one before writes nothing any more

    yield SimpleNamespace(path=path, put=lambda *args, **more: T.RECORDER.put(path, "request", event(*args, **more)),
                          read=lambda *args, project="p": T.read(tmp_path / "projects", project, *args),
                          begun=lambda: forget_start(path), restart=restart, projects=tmp_path / "projects")
    T.RECORDER.flush(10)
    for db in T.RECORDER._stores.values():
        db.close()


def test_notes_are_bounded_by_days_and_rows_per_project(notes, monkeypatch):
    monkeypatch.setattr(T, "RETENTION_ROWS", 3)
    now = time.time()
    T.RECORDER.CLEAN_EVERY = 0
    for at in [now - 31 * 86400, *(now - i for i in range(6))]:
        notes.put(at)
    notes.put(now - 5, "quiet")
    notes.begun()
    with closing(sqlite3.connect(notes.path)) as db:
        assert db.execute("select project,at from requests order by project,at").fetchall() == [
            ("p", now - 2), ("p", now - 1), ("p", now), ("quiet", now - 5)]
    # Up to the last one cut off nothing is complete, that moment included; another project is not touched.
    assert reasons(notes.read(now - 3)) == ["expired"] and reasons(notes.read(now - 2.5)) == []
    assert reasons(notes.read(now - 10, project="quiet")) == []
    assert reasons(notes.read(now - 32 * 86400, project="quiet")) == ["expired"]


def test_a_period_before_recording_began_is_incomplete(notes):
    begun = time.time()
    assert reasons(notes.read(begun - 100)) == ["start"] and not notes.path.exists()  # reading alone makes no file
    T.start(notes.projects)
    kept = notes.read(begun - 100)
    assert (kept["rows"], kept["known"], reasons(kept)) == ([], False, ["start"])
    assert kept["incomplete"][0]["start"] == begun - 100 and kept["incomplete"][0]["end"] == pytest.approx(begun, abs=5)
    time.sleep(.01)
    assert reasons(notes.read(time.time())) == []


def test_what_cannot_be_written_marks_its_minute_and_its_project(notes):
    now = time.time()
    notes.path.mkdir()  # the file cannot be opened
    notes.put(now - 200)
    assert not T.RECORDER.flush()
    assert {"unwritten", "writing"} <= set(reasons(notes.read(now - 300)))
    notes.path.rmdir()
    notes.put(now - 100)
    notes.begun()
    kept = notes.read(now - 300)
    assert (len(kept["rows"]), reasons(kept)) == (1, ["unwritten"])
    gap, = kept["incomplete"]
    assert gap["start"] <= now - 200 <= gap["end"] and gap["end"] - gap["start"] <= 60
    assert reasons(notes.read(now - 139)) == [] and reasons(notes.read(now - 300, project="other")) == []


def test_marks_reach_the_file_without_another_request_or_reader(notes):
    now = time.time()
    T.RECORDER.LINGER = T.RECORDER.RETRY = .05
    notes.path.mkdir()
    notes.put(now - 7200)
    assert not T.RECORDER.flush()
    notes.path.rmdir()
    limit = time.monotonic() + 10
    while T.RECORDER.missing(notes.path, "p") and time.monotonic() < limit:
        time.sleep(.05)
    assert not T.RECORDER.missing(notes.path, "p")
    notes.begun()
    notes.restart()
    assert [reasons(notes.read(now - ago)) for ago in (86400, 3600)] == [["unwritten"], []]


def test_a_write_that_does_not_end_makes_the_period_incomplete(notes, monkeypatch):
    now = time.time()
    notes.put(now - 1)
    notes.begun()
    assert reasons(notes.read(now - 10)) == []
    stuck, write = threading.Event(), T.RECORDER._write
    monkeypatch.setattr(T.RECORDER, "_write", lambda *args: stuck.wait(30) and write(*args))
    try:
        notes.put(now)
        kept = notes.read(now - 10)
        assert (len(kept["rows"]), reasons(kept)) == (1, ["writing"])
    finally:
        stuck.set()
    assert T.RECORDER.flush(10)
    kept = notes.read(now - 10)
    assert (len(kept["rows"]), reasons(kept)) == (2, [])


def test_a_request_whose_outcome_nobody_saw_is_marked_rather_than_guessed(notes):
    now = time.time()
    notes.put(now, status=200, limited=False,
              body=[json.dumps(dict(verdict="재검", policyVersion="v", reasons=["low_confidence"])).encode()])
    notes.begun()
    kept = notes.read(now - 10)
    assert (kept["rows"], reasons(kept)) == ([], ["unwritten"])


def test_an_answer_that_could_not_be_sent_is_marked(notes):
    now = time.time()
    request = SimpleNamespace(state=SimpleNamespace(line_received_at=now), query_params={})

    async def gone(message):
        raise OSError("connection closed")

    send = T.observe(request, gone, notes.projects, "p")
    T.admit(request, 200, "k")
    for kind in ("http.response.start", "http.response.body"):
        with pytest.raises(OSError, match="connection closed"):
            asyncio.run(send(dict(type=kind, status=200)))
    T.ended(vars(request.state), notes.projects, "p")
    notes.begun()
    kept = notes.read(now - 10)
    assert (kept["rows"], reasons(kept)) == ([], ["cut"])


def test_a_running_request_ends_the_settled_period_before_its_arrival(notes):
    notes.put(time.time())
    notes.begun()
    arrival = time.time()
    request = SimpleNamespace(state=SimpleNamespace(line_received_at=arrival), query_params={})

    async def sink(message):
        pass

    send = T.observe(request, sink, notes.projects, "p")
    T.admit(request, 429, "k")
    kept = notes.read(arrival - 10)
    assert kept["until"] < arrival and (len(kept["rows"]), reasons(kept)) == (1, [])
    # Who asks for more than that is told so, and a server that ends now does not end cleanly.
    assert reasons(notes.read(arrival - 10, time.time())) == ["writing"]
    assert T.RECORDER.close([notes.path])
    with closing(sqlite3.connect(notes.path)) as db:
        assert db.execute("select running from state").fetchone() == (1,)
    for message in (dict(type="http.response.start", status=429), dict(type="http.response.body", body=b"{}")):
        asyncio.run(send(message))
    T.ended(vars(request.state), notes.projects, "p")
    kept = notes.read(arrival - 10)
    assert kept["until"] > arrival and (len(kept["rows"]), reasons(kept)) == (2, [])


def test_only_a_clean_stop_leaves_no_mark_for_the_next_start(notes):
    now = time.time()
    notes.put(now)
    notes.begun()
    notes.restart()
    assert reasons(notes.read(now - 10)) == []
    stopped = time.time()
    notes.restart(clean=False)
    kept = notes.read(now - 10)
    gap, = kept["incomplete"]
    assert gap["reason"] == "stopped" and now - .1 <= gap["start"] <= stopped and gap["end"] >= stopped
    assert reasons(notes.read(now - 10, project="other")) == ["stopped"]  # nobody knows whose request was lost


def files(folder):
    return {path.name: path.read_bytes() for path in folder.iterdir() if path.is_file()}


@pytest.mark.parametrize("left", ["no file", "a clean stop", "a stop in the middle", "another reader has it open"])
def test_a_quiet_read_of_a_file_the_server_has_not_opened_changes_no_file(notes, tmp_path, left):
    """An ordinary reader of a file that nobody has open makes its log and index, and on closing writes the log into it."""
    now = time.time()
    if left != "no file":
        notes.put(now)
        notes.begun()
        if left != "a stop in the middle":
            notes.restart()
        else:
            store, = T.RECORDER._stores.values()   # as the disk is when the server is killed: the log is not in the file yet
            store.execute("pragma wal_autocheckpoint=0")
            notes.put(now - 1)
            assert T.RECORDER.flush(10)
            killed = files(tmp_path)
            notes.restart(clean=False)
            store.close()
            for name, data in killed.items():
                if not name.endswith("-shm"):
                    (tmp_path / name).write_bytes(data)
            assert (tmp_path / (T.FILE + "-wal")).stat().st_size
    for path in tmp_path.glob("*-shm"):
        path.unlink()
    before = files(tmp_path)
    with closing(sqlite3.connect(tmp_path / T.FILE if left == "another reader has it open" else ":memory:")) as other:
        if left == "another reader has it open":
            other.execute("select count(*) from requests").fetchone()
            before = files(tmp_path)
        kept = T.read(notes.projects, "p", now - 10, quiet=True)
        assert files(tmp_path) == before and not T.RECORDER.holds(notes.path)
    rows = {"no file": [], "a stop in the middle": [now - 1, now]}.get(left, [now])
    assert ([one["at"] for one in kept["rows"]], reasons(kept)) == (
        rows, {"no file": ["start"], "a stop in the middle": ["stopped"]}.get(left, []))
    # The ordinary read says the same of the period. It is the server's own: it opens the file and notes what it found.
    said = notes.read(now - 10)
    assert ([one["at"] for one in said["rows"]], reasons(said)) == (rows, reasons(kept))


def test_a_quiet_read_beside_the_server_leaves_the_file_and_its_log(notes, tmp_path):
    now = time.time()
    notes.put(now)
    notes.begun()
    notes.put(now - 1)
    assert T.RECORDER.flush(10) and T.RECORDER.holds(notes.path)
    kept = lambda: {name: data for name, data in files(tmp_path).items() if not name.endswith("-shm")}
    before = kept()
    said = T.read(notes.projects, "p", now - 10, quiet=True)
    assert [one["at"] for one in said["rows"]] == [now - 1, now] and reasons(said) == []
    assert kept() == before and before[T.FILE + "-wal"]


def test_a_clock_that_goes_back_is_marked_and_stays_marked(notes, monkeypatch):
    now = time.time()
    notes.put(now)
    notes.begun()
    clock = SimpleNamespace(time=lambda: time.time() - 600, monotonic=time.monotonic, perf_counter=time.perf_counter, sleep=time.sleep)
    with monkeypatch.context() as back:
        back.setattr(T, "time", clock)
        kept = notes.read(now - 3600)
        assert (kept["rows"], reasons(kept)) == ([], ["clock"])
        notes.put(now - 600)
        assert reasons(notes.read(now - 3600)) == ["clock"]
    # The clock has passed that moment again: the time that happened twice is still said.
    kept = notes.read(now - 3600)
    gap, = kept["incomplete"]
    assert (len(kept["rows"]), gap["reason"]) == (2, "clock")
    assert now - 662 <= gap["start"] <= now - 600 and gap["end"] >= now
    # The same across a restart.
    assert T.RECORDER.close([notes.path])
    monkeypatch.setattr(T, "RECORDER", T.Recorder())
    clock.time = lambda: time.time() - 7200
    monkeypatch.setattr(T, "time", clock)
    assert reasons(notes.read(now - 7300)) == ["clock"]


def test_a_file_of_an_earlier_format_is_set_aside_and_never_read(notes):
    for text in ("first", "second"):
        with closing(sqlite3.connect(notes.path)) as db, db:
            db.execute("create table requests(id text, project text, reason text)")
            db.execute("insert into requests values(?,?,?)", (text, "p", "pass_rule_changed"))
        T.RECORDER.flush(look=[notes.path])
        assert notes.read(0)["rows"] == []
        for db in T.RECORDER._stores.values():
            db.close()
        notes.restart(clean=False)
        notes.path.unlink()
    for number, text in ((1, "first"), (2, "second")):
        with closing(sqlite3.connect(notes.path.with_name(f"line-timing.earlier-{number}.sqlite"))) as db:
            assert db.execute("select id from requests").fetchall() == [(text,)]


def test_a_stuck_disk_neither_blocks_nor_grows(notes, monkeypatch):
    recorder, stuck = T.RECORDER, threading.Event()
    recorder.MAX_EVENTS, recorder.LINGER = 5, .01
    monkeypatch.setattr(recorder, "_store", lambda path: stuck.wait(20) and (_ for _ in ()).throw(OSError()))
    try:
        notes.put(1.0)
        assert not recorder.flush(.2)
        begin = time.perf_counter()
        for i in range(50):
            notes.put(100.0 + i)
        assert time.perf_counter() - begin < 1
        assert len(recorder._events) == 5
        assert sorted(recorder.missing(notes.path, "p")) == [(60, 120, "unwritten"), (120, 180, "unwritten")]
    finally:
        stuck.set()


# ------------------------------------------------------------------------------------------------ the real server

@pytest.fixture
def line(team, monkeypatch):  # noqa: F811
    app, api = team
    admin = login(api, "admin")
    pid = api.post("/api/v2/projects", json={"name": "라인", "task": "classification"}, headers=admin).json()["id"]
    core = app.state.core
    project = _project(core, pid)
    with store.transaction(project) as state:
        store.add_job(state, "m", "training", last_state="done")
        state.update(activeModelId="m", designationHistory=[dict(modelId="m")])
    base = f"/api/v2/projects/{pid}"
    key = api.post(base + "/inference-keys", headers=admin, json={"name": "=1+1 라인"}).json()["key"]
    act = SimpleNamespace(during=lambda: None)

    @T.holds_slot
    def evaluate(request, *_):
        act.during()
        return dict(verdict="재검", modelVerdict="REVIEW", reasons=["low_confidence"], policyVersion="v", score=.5)

    monkeypatch.setattr(line_inference, "evaluate", evaluate)
    monkeypatch.setattr(T, "SETTLE", 0)  # a request counts as soon as it is over

    def send(name="p.png", *, request_key=None, timeout=5, token=key, params=None):
        headers = {"Authorization": "Bearer " + token} | ({"Idempotency-Key": request_key} if request_key else {})
        return TestClient(app, base_url=ORIGIN).post(
            base + "/models/operating/infer", params=({} if timeout is None else dict(timeoutSeconds=timeout)) | (params or {}), headers=headers,
            files={"file": (name, png(), "image/png")})

    def numbers(**params):
        """The numbers of a server that has recorded since long ago."""
        forget_start(T.store_path(core.state.project_dir))
        response = api.get(base + "/line-response", params=params)
        assert response.status_code == 200, response.text
        return response.json()

    return SimpleNamespace(app=app, api=api, admin=admin, base=base, pid=pid, key=key, send=send, numbers=numbers,
                           act=act, core=core, evaluate=evaluate)


def test_the_product_function_in_the_slot_is_the_observed_one():
    """The slot is held until ``_evaluate`` ends: ``evaluate`` and the write of a reject."""
    assert line_inference._evaluate.__wrapped__.__name__ == "_evaluate"
    assert not hasattr(line_inference.evaluate, "__wrapped__")


def test_every_place_that_settles_or_finds_a_decision_is_observed():
    observed = [line_inference.record_line, line_inference._record_unread, line_answers.take_request, line_answers.found]
    assert [step.__wrapped__.__name__ for step in observed] == ["record_line", "_record_unread", "take_request", "found"]


def outcomes(line, *names):
    """The kept notes in arrival order, and nothing of the period is missing."""
    line.numbers()
    kept = T.read(line.core.state.project_dir, line.pid, time.time() - 3600)
    assert kept["incomplete"] == []
    return [tuple(note[name] for name in ("outcome", *names)) for note in kept["rows"]]


@pytest.mark.usefixtures("opened_release")
def test_the_shorter_of_the_two_times_a_request_carries_is_its_deadline(line):
    line.send(timeout=5, params=dict(remainingMs=60_000))
    line.send(timeout=2, params=dict(remainingMs=60_000))
    line.send(timeout=None, params=dict(remainingMs=60_000))
    # The photo is judged and its part's time ends before the record is written: judged, and late.
    slow = line_inference.record_line

    def record(*args, **more):
        slow(*args, **more)
        time.sleep(1)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(line_inference, "record_line", record)
        late = line.send(params=dict(remainingMs=900))
    assert late.json()["reasons"] == ["low_confidence"]
    # Nothing was left when the photo came: it is not judged.
    assert line.send(params=dict(remainingMs=0)).json()["reasons"] == ["timeout"]
    assert outcomes(line, "deadline") == [("judged", 5), ("judged", 2), ("judged", 60), ("judged", .9), ("timeout", 0)]
    totals = line.numbers()["totals"]
    assert (totals["judged"], totals["late"], totals["timeout"], totals["timed"]) == (3, 1, 1, 4)


@pytest.mark.usefixtures("opened_release")
def test_a_refused_photo_leaves_a_note_with_its_reason(line):
    """With a request key it is answered 200 from a record, without one it is refused; neither is a judgment."""
    client = TestClient(line.app, base_url=ORIGIN)
    url, bearer = line.base + "/models/operating/infer", {"Authorization": "Bearer " + line.key}
    form = {"Content-Type": "multipart/form-data; boundary=x"}
    huge = {**bearer, **form, "Content-Length": str(300 * 1024**2)}
    recorded = [client.post(url, headers={**bearer, "Idempotency-Key": "empty"}, files={"file": ("p.png", b"", "image/png")}),
                client.post(url, headers={**huge, "Idempotency-Key": "huge"}, content=b"")]
    assert [(answer.status_code, answer.json()["reasons"]) for answer in recorded] == [(200, ["no_photo"]), (200, ["too_large"])]
    assert client.post(url, headers=huge, content=b"").status_code == 413
    assert [note[0] for note in outcomes(line)] == ["failed"] * 3
    assert outcomes(line, "reason")[:2] == [("failed", "no_photo"), ("failed", "too_large")]


@pytest.mark.usefixtures("opened_release")
def test_an_evaluation_that_does_not_end_leaves_a_note_for_every_request(line, monkeypatch):
    begun, release = threading.Event(), threading.Event()
    line.act.during = lambda: (begun.set(), release.wait(30))
    monkeypatch.setattr(line_flights, "STUCK_SECONDS", 0)
    try:
        assert line.send(timeout=.3, request_key="stuck").json()["reasons"] == ["timeout"]
        assert begun.is_set() and line_flights.stuck()["projectId"] == line.pid
        assert line.send().json()["reasons"] == ["inference_busy"]
        assert line.send(timeout=.3, request_key="stuck").json()["reasons"] == ["timeout"]  # the stored answer
        assert outcomes(line, "slotMs") == [("timeout", None), ("busy", None), ("resent", None)]
    finally:
        release.set()
    for _ in range(100):
        if line_flights.stuck() is None and outcomes(line, "slotMs")[0][1] is not None:
            break
        time.sleep(.05)
    assert outcomes(line, "slotMs")[0][1] >= 300


@pytest.mark.usefixtures("opened_release")
def test_the_write_of_a_reject_is_part_of_the_time_the_slot_is_held(line, monkeypatch):
    """Another writer holds the ledger while the reject of the model is written: the slot is held as long, and the next
    line is answered busy."""
    line.send()  # makes the ledger
    ledger = store.v2_dir(_project(line.core, line.pid)) / decision_records.FILE
    scored, refused = threading.Event(), threading.Event()
    monkeypatch.setattr(line_answers, "REJECT_WAIT_MS", 20_000)  # the load of the machine does not end the wait

    def reject(*_):  # without a mark of its own: what is noted is the product's
        writer.execute("begin immediate")
        scored.set()
        return dict(verdict="불합격", modelVerdict="NG", reasons=["NG"], policyVersion="v", score=.9)

    record = line_inference.record_line

    def recorded(project, item, *args, **more):
        if item["reasons"] == ["inference_busy"]:
            refused.set()
        return record(project, item, *args, **more)

    monkeypatch.setattr(line_inference, "evaluate", reject)
    monkeypatch.setattr(line_inference, "record_line", recorded)
    with (closing(sqlite3.connect(ledger, timeout=10, check_same_thread=False, isolation_level=None)) as writer,
          ThreadPoolExecutor(2) as pool):
        try:
            first = pool.submit(line.send, timeout=30)
            assert scored.wait(20)
            held = time.monotonic()
            second = pool.submit(line.send, timeout=30)
            assert refused.wait(20)
            time.sleep(max(0, .5 - (time.monotonic() - held)))
        finally:
            if writer.in_transaction:
                writer.execute("rollback")
        assert first.result().json()["verdict"] == "불합격"
        assert second.result().json()["reasons"] == ["inference_busy"]
    _, (outcome, slot), busy = outcomes(line, "slotMs")
    assert (outcome, busy) == ("judged", ("busy", None)) and slot >= 500


@pytest.mark.usefixtures("opened_release")
def test_a_reject_found_again_is_no_second_judgment(line, monkeypatch):
    """The model rejected the photo and the record could not be written. The same request is answered from what was kept."""
    evaluate = line_inference.evaluate
    monkeypatch.setattr(line_inference, "evaluate", lambda *args: dict(
        evaluate(*args), verdict="불합격", modelVerdict="NG", reasons=["NG"]))

    def locked(*_, **__):
        raise sqlite3.OperationalError("database is locked")

    with monkeypatch.context() as patch:
        patch.setattr(line_inference, "record_line", T.settles(locked))
        assert (refused := line.send(request_key="part")).status_code == 503, refused.text
    assert refused.json()["code"] == "decision_pending"
    monkeypatch.setattr(line_inference, "evaluate", lambda *_: pytest.fail("judged again"))
    assert line.send(request_key="part").json()["verdict"] == "불합격"
    assert outcomes(line, "reason") == [("failed", "decision_pending"), ("resent", None)]


@pytest.mark.usefixtures("opened_release")
def test_an_answer_without_readable_settings_is_noted_and_no_judgment(line, monkeypatch):
    def unreadable(project):
        raise line_inference.SettingsUnreadable

    with monkeypatch.context() as patch:
        patch.setattr(line_inference, "_settings", unreadable)
        assert line.send().json()["reasons"] == ["stop_unconfirmed"]
    assert outcomes(line, "reason") == [("failed", "no_verdict")]


@pytest.mark.usefixtures("opened_release")
def test_each_kind_of_answer_is_counted_once(line):
    assert line.numbers()["state"] == "none" and line.numbers()["totals"] is None
    begun, release = threading.Event(), threading.Event()
    line.act.during = lambda: (begun.set(), release.wait(10))
    with ThreadPoolExecutor(1) as pool:
        first = pool.submit(line.send, request_key="a")
        assert begun.wait(10)
        busy = line.send(request_key="b")
        release.set()
        assert first.result().json()["reasons"] == ["low_confidence"]
    assert busy.json()["reasons"] == ["inference_busy"]
    again = line.send(request_key="a")
    assert again.json()["decisionId"] == first.result().json()["decisionId"]
    # A repeated request that was answered busy is a repeat, not a second overlap.
    assert line.send(request_key="b").json()["reasons"] == ["inference_busy"]
    slow = threading.Event()
    line.act.during = lambda: slow.wait(10)
    late = line.send(timeout=.1)
    assert late.json()["reasons"] == ["timeout"]
    slow.set()
    line.act.during = lambda: None
    assert line.send(token="wrong").status_code == 401
    out = line.numbers()
    totals = out["totals"]
    assert (out["state"], totals["requests"], totals["judged"], totals["busy"], totals["timeout"], totals["resent"],
            totals["limited"], totals["failed"]) == ("ready", 5, 1, 1, 1, 2, 0, 0)
    assert totals["medianMs"] is None and totals["maxMs"] > 0 and (totals["late"], totals["timed"]) == (0, 1)
    # What waiting would have made of the busy one is not guessed, here or in the file.
    assert "waiting" not in out and "추정" not in line.api.get(line.base + "/line-response", params={"format": "csv"}).text
    assert [(row["keyName"], row["requests"]) for row in out["lines"]] == [("=1+1 라인", 5)]
    assert out["incomplete"] == []
    # An assumed deadline does not touch requests that carried their own.
    strict = line.numbers(assumedSeconds=.001)
    assert (strict["totals"]["judged"], strict["totals"]["late"], strict["withoutDeadline"]) == (1, 0, 0)
    assert out["keyLimitPerMinute"] == line_keys.PER_MINUTE == 120 and out["lines"][0]["cycleMs"] is None


@pytest.mark.usefixtures("opened_release")
def test_an_assumed_deadline_applies_only_to_requests_that_carried_none(line):
    line.send(timeout=None)
    line.send()
    counts = lambda **ask: [(out["totals"][name]) for out in [line.numbers(**ask)] for name in ("judged", "late")]
    out = line.numbers()
    assert (out["assumedSeconds"], out["withoutDeadline"]) == (5, 1)
    assert (counts(), counts(assumedSeconds=.001)) == ([2, 0], [1, 1])
    text = line.api.get(line.base + "/line-response", params={"format": "csv", "assumedSeconds": .001})
    _, bare, own = csv.reader(io.StringIO(text.content.decode("utf-8-sig")))
    assert (bare[3], bare[5:7], own[3], own[5:7]) == ("늦게 판정", ["", "0.001"], "제시간에 판정", ["5.0", ""])
    assert bare[10] == own[10] == ""


@pytest.mark.usefixtures("opened_release")
def test_an_inference_that_outlives_its_deadline_is_measured_to_its_end(line):
    release = threading.Event()
    line.act.during = lambda: release.wait(10)
    line.send(timeout=.1)
    time.sleep(.4)
    release.set()
    for _ in range(100):
        kept, = T.read(line.core.state.project_dir, line.pid, 0)["rows"]
        if kept["slotMs"] is not None:
            break
        time.sleep(.05)
    assert kept["outcome"] == "timeout" and kept["slotMs"] >= 400


@pytest.mark.usefixtures("opened_release")
def test_over_the_key_limit_is_counted_and_is_no_verdict(line):
    with line_keys.connect(line.core.state.project_dir) as db:
        # Whichever minute the request falls in, the window is full.
        for shift in (0, 1):
            db.execute("update keys set window=?,used=120", (int(time.time()) // 60 + shift,))
            db.commit()
            if line.send().status_code == 429:
                break
    totals = line.numbers()["totals"]
    assert totals["limited"] >= 1 and totals["limited"] + totals["judged"] == totals["requests"]


@pytest.mark.usefixtures("opened_release")
def test_commissioning_requests_are_left_out_and_named(line):
    window = line.base + "/line-commissioning"
    run = "0123456789abcdef"
    client = TestClient(line.app, base_url=ORIGIN)
    opened = client.post(window, headers={"Authorization": "Bearer " + line.key}, json={"run": run, "seconds": 60})
    assert opened.status_code == 200, opened.text
    assert line.send(params={"commissioningRun": run}).json()["commissioningRun"] == run
    out = line.numbers()
    assert (out["state"], out["commissioning"], out["totals"]) == ("empty", 1, None)
    line.send()
    assert (line.numbers()["commissioning"], line.numbers()["totals"]["requests"]) == (1, 1)


def test_download_names_an_answer_after_its_deadline_late():
    from backend.api.v2.line_response import _csv
    rows = [dict(row(ms=1001, deadline=1), reason=None, slotMs=5), dict(row(ms=1000, deadline=1), reason=None, slotMs=5)]
    text = _csv(rows, {}).body.decode("utf-8-sig")
    assert [item[3] for item in csv.reader(io.StringIO(text))][1:] == ["늦게 판정", "제시간에 판정"]


@pytest.mark.usefixtures("opened_release")
def test_download_lists_every_request_and_no_verdict(line):
    line.send()
    line.numbers()
    text = line.api.get(line.base + "/line-response", params={"format": "csv"}).content.decode("utf-8-sig")
    header, only = csv.reader(io.StringIO(text))
    assert header[0].startswith("접수 시각(") and only[1] == "'=1+1 라인" and only[3] == "제시간에 판정"
    assert "재검" not in text and "low_confidence" not in text


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("reason", T.GAPS)
def test_an_incomplete_period_has_no_total_and_says_when_and_why(line, monkeypatch, reason):
    line.send()
    assert line.numbers()["totals"]["requests"] == line.numbers()["lines"][0]["requests"] == 1
    path, at = T.store_path(line.core.state.project_dir), time.time() - 600
    with closing(sqlite3.connect(path, timeout=10)) as db, db:
        db.execute("insert into gaps values('',?,?,?)", (at, at + 60, reason))
    out = line.api.get(line.base + "/line-response").json()
    gap, = out["incomplete"]
    assert gap["reason"] == reason
    assert [datetime.fromisoformat(gap[side]).timestamp() for side in ("start", "end")] == pytest.approx([at, at + 60], abs=.01)
    assert out["totals"]["requests"] is None and out["lines"][0]["requests"] is None and out["totals"]["judged"] == 1
    text = line.api.get(line.base + "/line-response", params={"format": "csv"}).content.decode("utf-8-sig")
    *_, last = csv.reader(io.StringIO(text))
    assert last[0] == "" and last[3] == line_response.INCOMPLETE_LABELS[reason]
    assert [datetime.fromisoformat(side).timestamp() for side in last[10].split(" ~ ")] == pytest.approx([at, at + 60], abs=.01)


@pytest.mark.usefixtures("opened_release")
def test_only_people_of_the_project_read_it(line):
    line.send()
    member = TestClient(line.app, base_url=ORIGIN)
    login(member, "member")
    assert member.get(line.base + "/line-response").status_code == 200  # a team project: everyone may look
    preview = line.api.get(line.base + "/access", params={"preview": "assigned"}).json()
    closed = line.api.put(line.base + "/access", headers=line.admin,
                          json={"mode": "assigned", "losingAccess": preview["losingAccess"]})
    assert closed.status_code == 200, closed.text
    assert member.get(line.base + "/line-response").status_code in (403, 404)
    assert TestClient(line.app, base_url=ORIGIN).get(line.base + "/line-response").status_code == 401
    # The line key reads nothing either.
    keyed = TestClient(line.app, base_url=ORIGIN).get(line.base + "/line-response",
                                                      headers={"Authorization": "Bearer " + line.key})
    assert keyed.status_code == 401


@pytest.mark.usefixtures("opened_release")
def test_a_damaged_file_is_said_and_answers_go_on(line):
    T.store_path(line.core.state.project_dir).write_bytes(b"not a database" * 100)
    assert line.send().json()["reasons"] == ["low_confidence"]
    refused = line.api.get(line.base + "/line-response")
    assert (refused.status_code, refused.json()["code"]) == (503, "line_response_unavailable")


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("damage", ["outcome='nothing'", "ms='soon'", "deadline=9e999", "reason=x'ff'", "key=x'ff'",
                                    "outcome=cast(x'ff' as text)", "commissioning='x'"])
def test_a_note_that_cannot_be_used_is_left_out_and_named(line, damage):
    for _ in range(3):
        line.send()
    before = line.numbers()
    assert before["totals"]["requests"] == 3 and before["incomplete"] == []
    path = T.store_path(line.core.state.project_dir)
    with closing(sqlite3.connect(path, timeout=10)) as db, db:
        db.execute(f"update requests set {damage} where id=(select id from requests order by at limit 1)")
    out = line.numbers()
    # The page answers with the other two; it gives no total and says when a request is missing.
    assert (out["totals"]["judged"], out["totals"]["requests"]) == (2, None)
    assert [gap["reason"] for gap in out["incomplete"]] == ["unwritten"]
    file = line.api.get(line.base + "/line-response", params={"format": "csv"})
    assert file.status_code == 200 and file.headers["X-Record-Count"] == "2"


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("damage", ["update requests set at='x'||at where id=(select id from requests limit 1)",
                                    "update requests set at=1e12 where id=(select id from requests limit 1)",
                                    "update requests set at=9e999 where id=(select id from requests limit 1)",
                                    "insert into gaps select '',at,at,'nothing' from requests limit 1",
                                    "insert into gaps values('','a','b','cut')"])
def test_a_note_or_mark_that_cannot_be_placed_makes_the_whole_period_incomplete(line, damage):
    for _ in range(2):
        line.send()
    assert line.numbers()["incomplete"] == []
    with closing(sqlite3.connect(T.store_path(line.core.state.project_dir), timeout=10)) as db, db:
        db.execute(damage)
    out = line.numbers(hours=1)
    assert out["totals"]["requests"] is None and [gap["reason"] for gap in out["incomplete"]] == ["unwritten"]
    assert (out["incomplete"][0]["start"], out["incomplete"][0]["end"]) == (out["start"], out["end"])
    line.send()  # what is there does not keep the next one from being noted
    assert line.numbers()["totals"]["judged"] == out["totals"]["judged"] + 1


# ------------------------------------------------------------------------------------------------ never in the way

VOLATILE = {"decisionId", "time"}


def plain(response):
    return response.status_code, {k: v for k, v in response.json().items() if k not in VOLATILE}


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("broken", ["observe", "sent", "put", "released", "disk"])
def test_a_failure_to_record_changes_no_answer(line, monkeypatch, broken):
    control = plain(line.send())

    def fail(*_, **__):
        raise RuntimeError("measuring failed")

    target = dict(observe=(T.Observation, "__init__"), sent=(T.Observation, "sent"), released=(T.Observation, "released"),
                  put=(T.RECORDER, "put"), disk=(T.RECORDER, "_store"))[broken]
    with monkeypatch.context() as patch:
        patch.setattr(*target, fail)
        assert plain(line.send()) == control
    decisions = line.api.get(line.base + "/decisions").json()["items"]
    assert len(decisions) == 2
    # And nothing of it is silent: both requests are noted, or the second is marked. A missing time of the
    # inference slot is an empty cell and no missing request.
    out = line.numbers()
    assert out["totals"]["requests"] == 2 or [gap["reason"] for gap in out["incomplete"]] == ["unwritten"]
    assert broken != "released" or out["totals"]["requests"] == 2


@pytest.mark.usefixtures("opened_release")
def test_no_answer_waits_for_a_lock_of_the_recorder(line, monkeypatch):
    """Every lock the recorder has, and the write lock of its file, are held from before the request until after it."""
    recorder = T.Recorder()
    monkeypatch.setattr(T, "RECORDER", recorder)
    recorder.LINGER = .01
    line.send()
    line.numbers()
    control = plain(line.send())
    locks = [value for value in vars(recorder).values() if hasattr(value, "acquire")]
    assert locks
    held, over = threading.Event(), threading.Event()

    def hold():
        for lock in locks:
            lock.acquire()
        with closing(sqlite3.connect(T.store_path(line.core.state.project_dir), timeout=10)) as db:
            db.execute("begin immediate")
            held.set()
            over.wait(60)
        for lock in locks:
            lock.release()

    holder = threading.Thread(target=hold)
    holder.start()
    try:
        assert held.wait(10)
        assert plain(line.send()) == control and control[1]["reasons"] == ["low_confidence"]
        assert line.send(token="wrong").status_code == 401
    finally:
        over.set()
        holder.join()
    totals = line.numbers()["totals"]
    assert (totals["requests"], totals["judged"], totals["late"]) == (3, 3, 0)


@pytest.mark.usefixtures("opened_release")
def test_no_clock_the_observation_reads_can_change_an_answer(line, monkeypatch):
    control = plain(line.send())

    def broken():
        raise OSError("no clock")

    # The writing thread reads the same clocks; it goes on when they are back.
    with monkeypatch.context() as patch:
        patch.setattr(T, "time", SimpleNamespace(time=broken, perf_counter=broken, monotonic=broken, sleep=time.sleep))
        assert plain(line.send()) == control
    for step in ("occupied", "released", "sent"):
        with monkeypatch.context() as patch:
            patch.setattr(T.Observation, step, lambda *_: broken())
            assert plain(line.send()) == control
    out = line.numbers()
    assert [gap["reason"] for gap in out["incomplete"]] == ["unwritten"] and out["totals"]["judged"] == 3


@pytest.mark.usefixtures("opened_release")
def test_the_server_marks_its_start_and_its_clean_stop(line):
    path = T.store_path(line.core.state.project_dir)

    def running():
        with closing(sqlite3.connect(path, timeout=10)) as db:
            return db.execute("select running from state").fetchone()[0]

    async def life():
        async with line.app.router.lifespan_context(line.app):
            return running()

    assert not path.exists()
    assert asyncio.run(life()) == 1 and running() == 0


@pytest.mark.usefixtures("opened_release")
def test_a_failing_recorder_stops_neither_the_start_nor_the_stop_of_the_server(line, monkeypatch):
    """The server starts, answers the line and, when it stops, still closes the assistant and the training jobs."""
    from backend.api.routes_training import training_job_manager
    asked, closed = [], []

    def broken(name):
        def fail(*_, **__):
            asked.append(name)
            raise RuntimeError(name)
        return fail

    close = line.app.state.assistant.close

    async def close_assistant():
        closed.append("assistant")
        await close()

    monkeypatch.setattr(T.RECORDER, "flush", broken("flush"))
    monkeypatch.setattr(T.RECORDER, "close", broken("close"))
    monkeypatch.setattr(line.app.state.assistant, "close", close_assistant)
    monkeypatch.setattr(training_job_manager, "abort_all", lambda: closed.append("training"))

    async def life():
        async with line.app.router.lifespan_context(line.app):
            assert (asked, closed) == (["flush"], [])
            return await asyncio.to_thread(line.send)

    assert asyncio.run(life()).json()["reasons"] == ["low_confidence"]
    assert asked == ["flush", "close"] and closed == ["assistant", "training"]


@pytest.mark.usefixtures("opened_release")
def test_a_stuck_recorder_delays_no_answer(line, monkeypatch):
    line.send()  # loads what the first request loads
    stuck = threading.Event()
    writing = threading.Event()

    def store_(path):
        writing.set()
        stuck.wait(60)
        raise OSError("disk")

    monkeypatch.setattr(T.RECORDER, "_store", store_)
    monkeypatch.setattr(T.RECORDER, "LINGER", .01)
    try:
        line.send()
        T.RECORDER.flush(0)
        assert writing.wait(10)
        # The disk now takes a minute. Answers do not wait for it.
        begin = time.perf_counter()
        for _ in range(3):
            assert line.send().json()["reasons"] == ["low_confidence"]
        assert time.perf_counter() - begin < 30
    finally:
        stuck.set()


@pytest.mark.usefixtures("opened_release")
def test_an_inference_error_passes_through_the_observation(line):
    def fail():
        raise RuntimeError("engine")

    line.act.during = fail
    assert line.send().json()["reasons"] == ["processing_failed"]
    line.act.during = lambda: None
    assert line.send().json()["reasons"] == ["low_confidence"]  # the slot was given back
    totals = line.numbers()["totals"]
    assert (totals["judged"], totals["failed"]) == (1, 1)
