"""Where the integration's changes meet the settlement rule.

The blind second check (review guard) and the counting of a pass that waits for its second person (X17): each such
pass is counted once, as waiting, by every reader and in every list. B2 through the ordinary screen. The drift
author's carried line pass (C9, D3 outside a drift hold): a named part never takes over a person's verdict."""
from __future__ import annotations

import csv
import io
import time
from pathlib import Path

import pytest

from backend.api.v2 import designation, drift_watch, store

from backend.tests.test_api_v2 import png
from backend.tests.test_carried_decisions import run_id
from backend.tests.test_crosscheck_drift_2026_12_20 import require, verified_classifier
from backend.tests.test_crosscheck_paths import watching  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_review_guard_2026_12_20 import assign
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_crosscheck_verdict import decide, goodbad, held_pass, model_pass, passed, stand_in, terminal, upload
from backend.tests.test_review_pace_2026_12_20 import held_run
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)

# The stops of a model's own pass and the pass path of the line are the subject; the product releases neither yet.
pytestmark = pytest.mark.usefixtures("line_passes", "opened_release")


def _waiting_pass(team, monkeypatch, name):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, run, summary, rows = held_run(app.state.core, api, monkeypatch, name, ["a.png", "b.png"])
    assign(app, api, base)
    api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    decide(api, run, summary, rows["a.png"]["id"], "OK", 0, visibleMs=600).raise_for_status()
    decide(api, run, summary, rows["b.png"]["id"], "NG", 0, visibleMs=600).raise_for_status()
    return api, run, rows


def test_a_blind_reader_counts_like_everybody(team, monkeypatch):  # noqa: F811
    api, run, _ = _waiting_pass(team, monkeypatch, "가린 확인의 대기 합격 집계")
    first = api.get(run)
    assert first.status_code == 200, first.text
    assert first.json()["counts"] == {"REVIEW": 1, "NG": 1}, first.json()["counts"]
    api.headers.update(login(api, "member"))   # the second person: the numbers are the same (ruling of 2026-12-23)
    second = api.get(run)
    assert second.status_code == 200, second.text
    assert second.json()["counts"] == {"REVIEW": 1, "NG": 1}, second.json()["counts"]
    assert first.json()["unconfirmedPassCount"] == 1 and "unconfirmedPassCount" not in second.json()


def test_the_current_verdict_filter_lists_a_pass_waiting_for_its_second_person_as_waiting(team, monkeypatch):  # noqa: F811
    api, run, rows = _waiting_pass(team, monkeypatch, "대기 합격의 현재 판정 거르기")
    for reader in ("admin", "member"):
        api.headers.update(login(api, reader))
        listed = {verdict: api.get(run + "/photos", params=dict(current="true", verdict=verdict)).json()
                  for verdict in ("OK", "NG", "REVIEW")}
        assert (listed["OK"]["items"], listed["OK"]["total"]) == ([], 0), (reader, listed["OK"])
        assert rows["a.png"]["id"] in [item["id"] for item in listed["REVIEW"]["items"]], (reader, listed["REVIEW"])
        assert listed["NG"]["total"] == 1, (reader, listed["NG"])


def test_b2_the_review_screens_pass_over_someone_elses_hidden_reject_is_a_disagreement(team, monkeypatch):  # noqa: F811
    """B2 through the ordinary screen (review guard author's note). The blind check shows the second person the reject
    of now without who gave it (since the ruling of 2026-12-23; before, ``decision`` was null), and a pass is sent as
    an override (``useDecisions``: ``override`` when ``canOverride``, the shown ``decisionRevision``,
    the measured ``visibleMs``). The request is the screen's own; the answer is a disagreement, never a pass."""
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, _ = goodbad(app.state.core, api, "가린 확인의 화면 합격")
    assign(app, api, base)
    stand_in(monkeypatch, model_pass)
    run = upload(api, base, ["ng.png"])
    summary = terminal(api, run)
    # Set after the inspection: under a check of every photo its own reject would have gone to a person (R488).
    api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    decide(api, run, summary, 1, "NG", 0, override=True, visibleMs=617).raise_for_status()   # the first person
    api.headers.update(login(api, "member"))
    shown, = api.get(run + "/photos").json()["items"]
    assert (shown["verdict"], shown["decision"], shown["reviewer"], shown.get("secondCheck")) == ("NG", "NG", None, None), shown
    sent = decide(api, run, summary, 1, "OK", shown["decisionRevision"], override=True, visibleMs=550)
    assert sent.status_code == 200, sent.text
    api.headers.update(login(api, "admin"))
    row, = api.get(run + "/photos").json()["items"]
    assert row["needsReview"] and (row["disputedDecision"], row["disputedOpinion"]) == ("NG", "OK"), row
    assert passed(api, run) == 0 and api.get(run).json()["counts"] == {"REVIEW": 1}
    exported, = csv.DictReader(io.StringIO(api.get(run + "/results.csv").content.decode("utf-8-sig")))
    assert exported["현재 판정"] != "합격", exported
    record, = [item for item in api.get(base + "/decisions").json()["items"] if item["decisionId"] == f"{run_id(run)}-1"]
    # The answer is stored as the second opinion, in the row a second person's disagreement has always had on a photo:
    # ``act`` says what it was (``event`` "disagreement" is an undo of, or a pass over, somebody else's decision).
    last = record["overrideHistory"][-1]
    assert (last["act"]["kind"], last["act"]["via"], last["act"]["opinion"]) == ("disagree", "second", "OK"), last
    assert last["decision"] is None, last


def _line(api, base, key, *, part=None, dot=0):
    params = {"partId": part} if part else {}
    answer = api.post(base + "/models/operating/infer", files={"file": ("part.png", png(dot=dot), "image/png")},
                      headers={"Authorization": "Bearer " + key}, params=params)
    assert answer.status_code == 200, answer.text
    return answer.json()


@pytest.mark.parametrize("vote", ["OK", "NG"])
def test_a_line_part_is_not_passed_on_a_persons_pass_of_identical_pixels_from_another_photo(team, monkeypatch, vote):  # noqa: F811
    """C9 (the drift author's note, D3 outside a drift hold). On the line a person's verdict is never given to a
    named part it was not made for: the same picture for a named part is answered re-check, with its own reason.
    A request without a part number, and a folder inspection of the same photo, still repeat the person's verdict."""
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, _ = goodbad(app.state.core, api, "다른 부품의 같은 그림")
    stand_in(monkeypatch, held_pass)   # the model alone never passes these: only the carried decision could
    first = upload(api, base, ["part.png"])
    summary = terminal(api, first)
    decide(api, first, summary, 1, vote, 0, visibleMs=600).raise_for_status()
    key = api.post(base + "/inference-keys", json={"name": "검사 라인"}).json()["key"]
    api.cookies.clear()
    named = _line(api, base, key, part="another-part")
    assert named["verdict"] == "재검" and named["carriedDecision"] is None, named
    if vote == "NG":
        assert named["reasons"] == ["same_photo_other_part"], named
        assert "다른 부품" in named["reasonDetails"][0]["message"], named["reasonDetails"]
    unnamed = _line(api, base, key)
    if vote == "OK":
        # C1 (round 6; adjusted by the worker): no pass is carried. Without a part number too the line gets the
        # record's own verdict (a held model pass: re-check), and a folder inspection of the photo is no pass.
        assert unnamed["verdict"] == "재검" and unnamed["carriedDecision"] is None, unnamed
    else:
        # The line is told the reject and the inspection it comes from, and nothing about the decision itself (ruling R3).
        assert unnamed["verdict"] == "불합격" and unnamed["carriedDecision"] is None, unnamed
        assert unnamed["decisionSourceRun"] == first.rsplit("/", 1)[1], unnamed
    api.headers.update(login(api, "admin"))
    again = upload(api, base, ["part.png"])
    assert terminal(api, again) and passed(api, again) == 0, api.get(again).json()["counts"]


# The second drift review's C9 and C10 (``test_review_claude_drift_2026_12_22.py`` on its own branch), carried
# here without their strict-xfail marks: both are fixed on this branch.

def test_a_line_part_does_not_inherit_the_pass_of_another_part(team, monkeypatch):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "다른 부품의 같은 화소")
    verified_classifier(project, monkeypatch)
    monkeypatch.setattr(designation, "stored_pass_facts", lambda *_: None)   # the model may not pass by itself
    first = upload(api, base, ["part.png"])
    summary = terminal(api, first)
    assert passed(api, first) == 0
    decide(api, first, summary, 1, "OK", 0, visibleMs=600).raise_for_status()
    key = api.post(base + "/inference-keys", json={"name": "검사 라인"}).json()["key"]
    api.cookies.clear()
    reply = api.post(base + "/models/operating/infer", files={"file": ("other.png", png(), "image/png")},
                     headers={"Authorization": "Bearer " + key}, params={"partId": "another-part"})
    assert reply.status_code == 200, reply.text
    assert not drift_watch.held(store.read_state(project), "model")
    require(reply.json()["verdict"] != "합격", (reply.json()["verdict"], reply.json()["carriedDecision"]))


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
