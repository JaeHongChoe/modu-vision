"""Delivery interleavings with a real line rejection and a transport stub, no network."""
import json

import pytest

from backend.api.v2 import decision_records as ledger, store
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_crosscheck_paths import watching  # noqa: F401
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import (  # noqa: F401
    check, line, reviewers,
)
from backend.tests.test_team_server import team  # noqa: F401

# The stops of a model's own pass are the subject: with the value closed they would hold for the lock alone.
pytestmark = pytest.mark.usefixtures("opened_release")


@pytest.mark.parametrize("during", [False, True], ids=["queued", "after_read"])
def test_reject_before_transport(reviewers, line, monkeypatch, during):
    api, _, _, project = reviewers
    url, _ = line
    folder = store.v2_dir(project)
    sent, rejected = [], []

    def capture(url, payload, headers):
        item = json.loads(payload)
        if item.get("decisionId") == "line-pass" and "verdict" in item:
            assert rejected == ["불합격"]
            sent.append(item["verdict"])
        return 204

    def reject():
        response = api.put(url, json=dict(revision=0, verdict="NG")).raise_for_status().json()
        rejected.append(response["verdict"])

    monkeypatch.setattr(ledger.webhook_transport, "post", capture)
    with ledger.connection(folder) as db:
        db.execute("insert into mes.hook values(1,'','')")
        db.execute("insert into mes.outbox(body) select body from mes.decisions where id='line-pass'")
        assert json.loads(db.execute("select body from mes.outbox").fetchone()[0])["verdict"] == "합격"
    if during:
        publish = ledger._published

        def interleave(*args, **kwargs):
            row = publish(*args, **kwargs)
            if not rejected:
                assert row["verdict"] == "합격"
                reject()
            return row

        monkeypatch.setattr(ledger, "_published", interleave)
    else:
        reject()
    for _ in range(4):  # a field miss can also queue an alert
        ledger.deliver(folder)
    assert sent and sent[-1] == "불합격"
    check("합격" not in sent, sent)


def test_watch_reject_before_publish(watching, monkeypatch):
    from threading import Event

    from backend.api.v2 import inspection, live_copies
    from backend.tests.test_crosscheck_verdict import allow_exception, decide, passed

    api, base, _, start, drop, copies = watching
    allow_exception(api, base)
    staged, resume, published = Event(), Event(), Event()
    copy, record = inspection.copy_file, live_copies.copied
    visible = []

    def pause(*args, **kwargs):
        copy(*args, **kwargs)
        staged.set()
        assert resume.wait(30)

    def observe(*args, **kwargs):
        visible.append(copies())
        published.set()
        return record(*args, **kwargs)

    monkeypatch.setattr(inspection, "copy_file", pause)
    monkeypatch.setattr(live_copies, "copied", observe)
    run = start()
    drop("a.png", 200)
    try:
        assert staged.wait(30) and passed(api, run) == 1
        summary = api.get(run).raise_for_status().json()
        decide(api, run, summary, 1, "NG", 0, override=True).raise_for_status()
        assert not passed(api, run)
    finally:
        resume.set()
    assert published.wait(30) and visible
    check(not visible[0].get("합격"), visible[0])
