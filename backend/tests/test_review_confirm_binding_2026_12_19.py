"""A confirmation is bound to the photo and the revision the reviewer's screen showed.

The review screen (web/src/screens/inspection/confirmGate.ts) refuses a key press that reached a
photo shown for less than 400 ms, and drops a press whose photo changed before it was applied.
The server is the second line: a pass needs its own record that this photo was sent to this account
at least 0.4 s earlier and refuses one reported under 400 ms, the photo is the address of the request and the revision the screen displayed
travels with it. A confirmation whose revision no longer matches is refused with 409 and
never lands on that photo or on any other one.
"""

from backend.tests.photo_shown import look
from backend.tests.test_api_v2 import png, server  # noqa: F401
from backend.tests.test_crosscheck_verdict import decide, goodbad, held_pass, stand_in, terminal


def _held_run(app, api, monkeypatch, name):
    _, base, _ = goodbad(app, api, name)
    stand_in(monkeypatch, held_pass)
    files = [("files", (f"bind-{i}.png", png(dot=i), "image/png")) for i in (1, 2, 3)]
    sent = api.post(base + "/models/model/inspections/upload", files=files)
    assert sent.status_code == 202, sent.text
    run = base + "/inspections/" + sent.json()["id"]
    summary = terminal(api, run)
    return run, summary


def _rows(api, run):
    return {r["id"]: r for r in api.get(run + "/photos").json()["items"]}


def test_a_confirmation_lands_only_on_the_addressed_photo(server, monkeypatch):  # noqa: F811
    app, api = server
    run, summary = _held_run(app, api, monkeypatch, "확정 대상 고정")
    before = _rows(api, run)
    assert [r["decision"] for r in before.values()] == [None, None, None]
    look(api, run, 1, 3)  # the neighbours were opened, this photo was not
    early = decide(api, run, summary, 2, "OK", before[2]["decisionRevision"], visibleMs=5000, seen=False)
    assert early.status_code == 422 and early.json()["code"] == "photo_not_shown"
    assert _rows(api, run) == before
    look(api, run, 2)
    early = decide(api, run, summary, 2, "OK", before[2]["decisionRevision"], visibleMs=399, seen=False)
    assert early.status_code == 422 and early.json()["code"] == "pass_too_fast"
    assert _rows(api, run) == before
    answer = decide(api, run, summary, 2, "OK", before[2]["decisionRevision"], visibleMs=400, seen=False)
    answer.raise_for_status()
    after = _rows(api, run)
    assert after[2]["decision"] == "OK"
    # The neighbours, which a fast second press could have reached on the screen, are untouched.
    for pid in (1, 3):
        assert after[pid]["decision"] is None
        assert after[pid]["decisionRevision"] == before[pid]["decisionRevision"]


def test_a_confirmation_for_a_revision_no_longer_shown_is_refused(server, monkeypatch):  # noqa: F811
    app, api = server
    run, summary = _held_run(app, api, monkeypatch, "지난 기록 번호 거절")
    shown = _rows(api, run)[1]["decisionRevision"]
    decide(api, run, summary, 1, "NG", shown).raise_for_status()
    current = _rows(api, run)[1]
    # Another window undoes the decision: the photo is pending again under a newer revision.
    api.delete(f"{run}/photos/1/decision",
               params={"revision": current["decisionRevision"],
                       "policyRevision": summary["policyRevision"]}).raise_for_status()
    reopened = _rows(api, run)
    assert reopened[1]["decision"] is None
    assert reopened[1]["decisionRevision"] > shown
    # A pass sent from a screen that still shows the earlier revision is refused, not applied.
    early = decide(api, run, summary, 1, "OK", reopened[1]["decisionRevision"], visibleMs=5000, seen=False)
    assert early.status_code == 422 and early.json()["code"] == "photo_not_shown"
    look(api, run, 1, 3)
    early = decide(api, run, summary, 1, "OK", reopened[1]["decisionRevision"], visibleMs=399, seen=False)
    assert early.status_code == 422 and early.json()["code"] == "pass_too_fast"
    stale = decide(api, run, summary, 1, "OK", shown, visibleMs=400, seen=False)
    assert stale.status_code == 409, stale.text
    assert stale.json()["code"] == "revision_conflict"
    after = _rows(api, run)
    assert after[1]["decision"] is None
    assert after[1]["decisionRevision"] == reopened[1]["decisionRevision"]
    # The same stale revision sent to a different photo does not make it apply there either.
    other = decide(api, run, summary, 3, "OK", current["decisionRevision"], seen=False)
    assert other.status_code == 409, other.text
    assert other.json()["code"] == "revision_conflict"
    assert _rows(api, run)[3]["decision"] is None


def test_a_second_check_item_names_the_revision_it_checks():
    from backend.api.v2 import review_claims

    first = review_claims.second_key("inspection", "run-1", 2, 100)
    later = review_claims.second_key("inspection", "run-1", 4, 100)
    # The item a second reviewer answers carries the first decision's revision. Once that decision
    # changes, the earlier item no longer exists and the answer is refused (404 not_found).
    assert first is not None and later is not None
    assert first != later
    assert first.endswith("/2") and later.endswith("/4")
