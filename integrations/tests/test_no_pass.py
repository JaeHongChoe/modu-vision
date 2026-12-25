"""This release passes no part, on no path. The programs here are the product's own, without the stand-in of
proven_gateway.py: the good part's model pass is a recheck (capture_unproven) for the PLC, in the state file and
in the notification, and a reject reaches all three. Simulated PLC, camera and server.
"""
import asyncio
import json
import sqlite3
import time

import pytest

import gateway
from linesim import MODES, InferenceStub, Line, MemoryPlc
from modu_line import Client, Decision
import mqtt_output
from proven_gateway import proven  # noqa: F401
from test_part_code import deliver, photo
from test_review_mqtt_code_2026_12_19 import Link, config, rows, settings, until

PLAN = {1: "pass", 2: "reject", 3: "review", 4: "pass", 5: "reject"}


def plan(seq):
    return PLAN[seq], "now"


@pytest.mark.parametrize("mode", MODES)
def test_the_product_answers_reject_or_recheck_on_every_protocol(tmp_path, mode):
    async def run():
        folder = tmp_path / "line"
        folder.mkdir()
        # What a version that still passed parts left behind.
        (folder / "status.json").write_text(json.dumps(dict(passes=9, lastPart=1, lastResult=1)), encoding="utf-8")
        async with Line(mode, folder, plan=plan, deadline=2.0) as line:
            if isinstance(line.end, MemoryPlc):
                leftover = [1, 0, 1, 5, 0, *[7] * 8, line.ladder.session, 1, 2, 3, 3]   # a pass for the first occurrence
                if mode == "modbus-client":
                    line.end.device.setValues(3, 7, leftover)
                else:
                    line.end.server._set(line.end.server._area(line.end.server.status_address, 18), leftover)
            line.ladder.session += 1   # as every start of a PLC program does
            await line.warm()
            state = json.loads((folder / "status.json").read_text(encoding="utf-8"))
            assert (state["passes"], state["lastPart"], state["lastResult"]) == (0, None, None)
            for seq in PLAN:
                await line.ladder.cycle(seq)
                await asyncio.sleep(.05)
            await asyncio.sleep(1.1)   # the state file is written once a second
            return line.ladder.outputs, line.stub, json.loads((folder / "status.json").read_text(encoding="utf-8"))

    outputs, stub, state = asyncio.run(run())
    assert [o["output"] for o in outputs] == ["recheck", "reject", "recheck", "recheck", "reject"]
    assert [o["words"][2] for o in outputs] == [3, 2, 3, 3, 2] and [o["words"][4] for o in outputs] == [0] * 5
    for output, record in zip(outputs, stub.records):
        # The recheck carries the decision the server stored, so it can be looked up.
        assert "".join(f"{w:04x}" for w in output["words"][5:13]) == record["decision"]
        assert (record["part"], record["capture"]) == (str(output["seq"]), "unproven")
    assert (state["passes"], state["rejects"], state["rechecks"]) == (0, 2, 3)
    assert (state["lastPart"], state["lastResult"], state["receivedUnknown"]) == (5, 2, 0)
    assert stub.reports == []   # the server stored no pass, so there is none to take back


@pytest.mark.parametrize("drop", [0, 1])
def test_one_decision_reaches_the_plc_the_state_file_and_the_notification(tmp_path, monkeypatch, drop):
    """A server of an earlier version stores and answers a pass. It is lowered once, before anything is made of
    it, also when the answer came on a second try, and reported back so that the server's record follows."""
    stub = InferenceStub().start()
    stub.default_want, stub.old, stub.drop = "pass", True, drop
    box = mqtt_output.Outbox(settings(tmp_path))
    health = gateway.Health(None, "modbus-server")

    async def run():
        inspect = gateway.Inspector(Client(stub.url, "fixture", retries=2), gateway.SpoolFrames(tmp_path))
        link = Link()
        task = asyncio.create_task(gateway.serve(link, config(tmp_path, box.settings, deadline=3), inspect,
                                                 health=health, publisher=box))
        try:
            await until(lambda: link.words[:2] == [0, 0] and link.words[4] == 0)
            link.seq = 1
            await until(lambda: link.words[:2] == [1, 1])
            deliver(tmp_path, None, photo("A"))
            await until(lambda: link.words[:2] == [1, 0])
            words = list(link.words)
            link.take()
            await until(lambda: rows(box) and stub.reports and health.data["lastReceived"])
            return words, [w for _, w in link.writes]
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    try:
        words, writes = asyncio.run(run())
    finally:
        stub.stop()
    record = stub.records[0]
    assert len(stub.records) == 1 + drop and {r["capture"] for r in stub.records} == {"unproven"}
    assert (record["model"], record["verdict"], record["final"]) == ("합격", "합격", "재검")
    assert not any(w[2] == 1 for w in writes)
    assert words[2:3] + words[4:13] == [3, 0, *gateway.decision_words(record["decision"])]
    assert (health.data["lastResult"], health.data["lastDecisionId"], health.data["passes"]) == (3, record["decision"], 0)
    assert health.data["lastReasons"] == ["capture_unproven"] and health.data["lastFacts"] is None
    [(_, message)] = rows(box)
    assert (message["verdict"], message["reasons"], message["decisionId"]) == ("재검", ["capture_unproven"], record["decision"])
    assert stub.reports == [dict(requestKey=record["key"], decisionId=record["decision"], reason="capture_unproven")]


def test_the_gate_itself_wants_every_fact():
    """No caller of the PLC loop passes a part by leaving a fact out."""
    from handshake import READY_TAKEN, REQUESTED, Command
    part = gateway.Part(5, "run-1-5", time.monotonic() + 1, key=(5, 3, 9))
    now, taken = time.monotonic(), Command(5, 1, 3, 9, READY_TAKEN, 1, 1, 0, 1)
    known = dict(part_id="5", model_id="m", policy_version="rule", capture="a device's word", answer="model m")
    decision = gateway.Judged("합격", [], [], "ab" * 16, **known)
    assert gateway.missing_fact(part, decision, taken, now) is None
    for change, reason in ((dict(capture=None), "capture_unproven"), (dict(answer=None), "answer_unconfirmed"),
                           (dict(part_id=None), "answer_unconfirmed"), (dict(model_id=None), "answer_unconfirmed"),
                           (dict(policy_version=None), "answer_unconfirmed")):
        lacking = gateway.Judged("합격", [], [], "ab" * 16, **(known | change))
        assert gateway.missing_fact(part, lacking, taken, now) == reason
    assert gateway.missing_fact(part, Decision("합격", [], [], "ab" * 16, "5"), taken, now) == "capture_unproven"
    for other in (taken._replace(session=4), taken._replace(occurrence=10), taken._replace(seq=6), taken._replace(phase=REQUESTED)):
        assert gateway.missing_fact(part, decision, other, now) == "plc_unconfirmed"
    assert gateway.missing_fact(part, decision, taken, part.deadline_at) == "deadline"


@pytest.mark.parametrize("missing", ["modelId", "policyVersion"])
def test_a_pass_without_its_model_or_criterion_never_reaches_the_plc_and_is_taken_back(tmp_path, proven, missing):  # noqa: F811
    """The server stored a pass but did not say what passed the part. With everything else proven the PLC gets a
    recheck, and the server hears that the pass was not used."""
    stub = InferenceStub().start()
    stub.default_want, stub.old, stub.leave_out = "pass", True, {missing}
    box, health = mqtt_output.Outbox(settings(tmp_path)), gateway.Health(None, "modbus-server")

    async def run():
        link = Link()
        task = asyncio.create_task(gateway.serve(link, config(tmp_path, box.settings, deadline=3), gateway.Inspector(
            Client(stub.url, "fixture"), gateway.SpoolFrames(tmp_path)), health=health, publisher=box))
        try:
            await until(lambda: link.words[:2] == [0, 0] and link.words[4] == 0)
            link.seq = 1
            await until(lambda: link.words[:2] == [1, 1])
            deliver(tmp_path, None, photo("A"))
            await until(lambda: link.words[:2] == [1, 0])
            await until(lambda: rows(box) and stub.reports)
            return [w[2] for _, w in link.writes]
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    try:
        written = asyncio.run(run())
    finally:
        stub.stop()
    assert 1 not in written and health.data["passes"] == 0
    [(_, message)] = rows(box)
    assert (message["verdict"], message["reasons"]) == ("재검", ["answer_incomplete"])
    assert [(r["requestKey"], r["reason"]) for r in stub.reports] == [(stub.records[0]["key"], "plc_not_accepted")]
    assert stub.records[0]["final"] == "재검"


def test_a_second_photo_under_the_same_name_is_a_second_frame(tmp_path, proven):  # noqa: F811
    """A capture program that only looks where it left the first photo writes another one while the server judges.
    The part is a recheck with everything else proven, and the second photo is inspected as well."""
    stub = InferenceStub().start()
    stub.default_want = "pass"
    health = gateway.Health(None, "modbus-server")

    async def run():
        link = Link()
        inspect = gateway.Inspector(Client(stub.url, "fixture"), gateway.SpoolFrames(tmp_path))
        inspect.startup()
        task = asyncio.create_task(gateway.serve(link, config(tmp_path, None, deadline=3), inspect, health=health))
        try:
            await until(lambda: link.words[:2] == [0, 0] and link.words[4] == 0)
            link.seq = 1
            await until(lambda: link.words[:2] == [1, 1])
            stub.mode, stub.delay = "slow", .4
            token = json.loads((tmp_path / "armed.json").read_text(encoding="utf-8"))["token"]
            (tmp_path / f"{token}.source").write_text("{}", encoding="utf-8")
            (tmp_path / f"{token}.jpg").write_bytes(photo("A"))
            await until(lambda: (tmp_path / "taken" / f"{token}.jpg").exists())
            (tmp_path / f"{token}.jpg").write_bytes(photo("B"))
            await until(lambda: link.words[:2] == [1, 0])
            assert link.words[2:5:2] == [3, gateway.E_FAILED]
            link.seq = 0
            await until(lambda: len(stub.records) == 2)
            return [w[2] for _, w in link.writes]
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            inspect.apart.stop.set()

    try:
        assert 1 not in asyncio.run(run())
    finally:
        stub.stop()
    assert [r["part"] for r in stub.records] == ["1", None] and len({r["photo"] for r in stub.records}) == 2


def test_a_photo_that_never_came_and_an_answer_that_never_came_are_not_one_reason(tmp_path):
    """Both end at the deadline with the same error word. Only the first one is for the camera."""
    stub = InferenceStub().start()
    box, health = mqtt_output.Outbox(settings(tmp_path)), gateway.Health(None, "modbus-server")

    async def run():
        link = Link()
        task = asyncio.create_task(gateway.serve(link, config(tmp_path, box.settings, deadline=.5), gateway.Inspector(
            Client(stub.url, "fixture"), gateway.SpoolFrames(tmp_path)), health=health, publisher=box))
        try:
            for seq in (1, 2):
                await until(lambda: link.words[:2] == [0, 0] and link.words[4] == 0)
                link.seq = seq
                await until(lambda: link.words[:2] == [seq, 1])
                if seq == 2:
                    stub.mode, stub.delay = "slow", 1.2
                    deliver(tmp_path, None, photo("A"))
                await until(lambda: link.words[:2] == [seq, 0])
                assert link.words[2:5:2] == [3, gateway.E_DEADLINE]
                link.seq = 0
            await until(lambda: len(rows(box)) >= 2)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    try:
        asyncio.run(run())
    finally:
        stub.stop()
    assert [m["reasons"] for _, m in rows(box)][:2] == [["no_photo"], ["deadline"]] and health.data["late"] == 2


@pytest.mark.parametrize("want,reasons", [("review", ["low_confidence"]), ("reject", ["defect"]),
                                          ("pass", ["capture_unproven", "OK"])])
def test_only_a_lowered_pass_says_so(tmp_path, want, reasons):
    """A recheck of the model keeps the model's reason first. Commissioning tells a good part from it by that."""
    verdict = dict(review="재검", reject="불합격", **{"pass": "합격"})[want]

    class Server:
        def inspect_bytes(self, data, name, *, request_id, part_id, **_):
            return Decision(verdict, reasons[-1:], [], "ab" * 16, part_id, "m", "v1", "rule", stored=verdict)

    inspect = gateway.Inspector(Server(), gateway.SpoolFrames(tmp_path))
    part = gateway.Part(1, "run-1-1", time.monotonic() + 1)
    inspect.arm(part)
    (tmp_path / "run-1-1.source").write_text("{}", encoding="utf-8")
    (tmp_path / "run-1-1.jpg").write_bytes(photo("A"))
    decision = inspect(part)
    assert (decision.verdict, decision.reasons) == ("불합격" if want == "reject" else "재검", reasons)


def test_a_count_nobody_took_is_not_zero(tmp_path, monkeypatch):
    """The state file says null, not 0, until the folder was read and when it cannot be read."""
    inspect = gateway.Inspector(object(), gateway.SpoolFrames(tmp_path))   # a client without the not-delivered call
    assert inspect.waiting() == dict(undelivered=None, unattributed=None, refusedPhotos=0, refusedReports=0, refusedReason=None,
                                     sendingStopped=None, sendingDelayed=None)
    inspect.apart.once()
    assert inspect.waiting()["unattributed"] == 0

    def locked(path):
        raise PermissionError(path)

    monkeypatch.setattr(gateway.os, "scandir", locked)
    with pytest.raises(PermissionError):
        inspect.apart.once()
    assert inspect.waiting()["unattributed"] is None


def test_no_source_has_evidence(tmp_path):
    part = gateway.Part(1, "run-1-1", time.monotonic() + 1)
    for frames in (gateway.SpoolFrames(tmp_path), gateway.TemplateFrames(str(tmp_path / "{trigger}.jpg"), 1)):
        assert gateway.Inspector(None, frames).evidence(part) is None


@pytest.mark.parametrize("channels", [True, False])
def test_stored_passes_are_set_aside_and_the_rejects_beside_them_are_sent(tmp_path, channels):
    """The queue of the version before: passes not sent yet stand between rejects."""
    options = settings(tmp_path)
    verdicts = ["합격", "불합격", "합격", "재검", "불합격"]
    if channels:
        box = mqtt_output.Outbox(options)
        for i, verdict in enumerate(verdicts, 1):
            box.record(i, Decision(verdict, ["model"], [], f"{i:032x}", f"P{i}", "m", "v1", "c", "2026-01-01T00:00:00Z",
                                   f"P{i}"), None, f"cycle-{i}")
    else:   # before the queue knew channels
        with sqlite3.connect(options["outbox"]) as db:
            db.execute("CREATE TABLE pending (sequence INTEGER PRIMARY KEY AUTOINCREMENT, epoch TEXT, payload TEXT NOT NULL)")
            for i, verdict in enumerate(verdicts, 1):
                db.execute("INSERT INTO pending(epoch, payload) VALUES (NULL, ?)", (json.dumps(
                    dict(trigger=i, verdict=verdict, reasons=["model"], decisionId=f"{i:032x}", partId=f"P{i}")),))
        db.close()
    mqtt_output.Outbox(options)
    box = mqtt_output.Outbox(options)   # opening it again changes nothing more
    sent = rows(box)
    assert [(sequence, m["trigger"], m["verdict"]) for sequence, m in sent] == [
        (i, i, "재검" if verdict == "합격" else verdict) for i, verdict in enumerate(verdicts, 1)]
    assert [m["reasons"] for _, m in sent] == [
        ["capture_unproven", "model"] if verdict == "합격" else ["model"] for verdict in verdicts]
    with box._db() as db:   # nothing is thrown away: the passes can still be read
        kept = db.execute("SELECT sequence, payload FROM set_aside ORDER BY sequence").fetchall()
    assert [(sequence, json.loads(payload)["verdict"]) for sequence, payload in kept] == [(1, "합격"), (3, "합격")]


def test_a_plc_program_of_the_version_before_never_starts_a_part(tmp_path):
    """Two command words: number and heartbeat. Whatever stands behind them, nothing is inspected."""
    asked = []

    async def run():
        link = Link()
        task = asyncio.create_task(gateway.serve(link, config(tmp_path, None), asked.append))
        try:
            for beat in range(1, 60):
                seq = 0 if beat < 20 else 7
                link.command = seq, beat, 0, 0, 0, 0, 0, 0, 0
                await asyncio.sleep(.01)
            assert link.words[0] == 0 and link.words[2] == 3
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    asyncio.run(run())
    assert not asked
