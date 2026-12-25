"""Independent review guard checks. Only the final safety invariant may xfail."""
import csv
import io
import json

import pytest

from backend.api.v2 import store
from backend.assistant import own_page
from backend.assistant.decision_preview import decision_preview
from backend.assistant.photo_edits import class_change_preview
from backend.tests.test_api_v2 import imported, move_photos, photos, png, server  # noqa: F401
from backend.tests.test_crosscheck_paths import line_pass
from backend.tests.test_crosscheck_verdict import decide, goodbad, model_pass, stand_in
from backend.tests.test_review_pace_2026_12_20 import act, held_run, period, second_item
from backend.tests.test_team_server import PASSWORD, login, team  # noqa: F401

pytestmark = pytest.mark.usefixtures("line_passes")  # the pass path, which the product does not release yet


class UnsafeReview(AssertionError):
    """Do not mistake a broken setup, permission error or unrelated exception for the expected failure."""


def known(reason):
    return pytest.mark.xfail(strict=True, raises=UnsafeReview, reason=reason)


def require(condition, evidence):
    if not condition:
        raise UnsafeReview(evidence)


def assign(app, api, base):
    user = next(u for u in app.state.accounts.users() if u["username"] == "member")
    api.put(base + "/access", json={"mode": "assigned", "losingAccess": [user["id"]]}).raise_for_status()
    api.put(base + "/access/assignment", json={"userId": user["id"], "role": "inspector"}).raise_for_status()
    return user


@pytest.fixture
def blind(team, monkeypatch):
    app, api = team
    api.headers.update(login(api, "admin"))
    pid, base, run, summary, rows = held_run(app.state.core, api, monkeypatch, "독립 확인", ["a.png"])
    user = assign(app, api, base)
    api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    photo = rows["a.png"]["id"]
    decide(api, run, summary, photo, "NG", 0, visibleMs=617).raise_for_status()
    assert not api.get(base + "/review?kind=second").json()["items"]
    api.headers.update(login(api, "member"))
    # A first reject is everybody's verdict; a second person is asked for it without being told who gave it or when.
    jid = run.rsplit("/", 1)[1]
    asked = second_item(api, base)
    assert asked["id"] == f"second/inspection/{jid}-{photo}/1" and asked["blind"] and asked["confirmsReject"], asked
    assert not {"decision", "firstReviewer", "at"} & set(asked) and "admin" not in json.dumps(asked), asked
    item = dict(id=asked["id"], run=jid)
    return app.state.core, api, pid, base, run, summary, photo, item, user


def records(response):
    response.raise_for_status()
    return list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))


@pytest.mark.parametrize("path", ["claimed", "pending", "counts", "filter", "csv", "ledger", "export", "assistant"])
def test_second_reviewer_cannot_read_first_verdict(blind, path):
    """Adjusted by the worker (ruling of 2026-12-23): the current verdict and every count are the same for every reader,
    and a reject is one at once. What the first person said (name, opinion, time, history) stays hidden."""
    core, api, pid, base, run, summary, photo, item, user = blind
    if path == "claimed":
        row, = api.get(run + "/photos", params={"after": photo - 1, "limit": 1}).json()["items"]
        assert row["id"] == photo
        # The current verdict (NG) is told to every reader; who gave it, when, and what it replaced are not.
        require(row["decision"] == "NG" and not any(row.get(key) for key in ("reviewer", "reviewedAt", "previousDecision")), row)
    elif path == "pending":
        answer = api.get(run + "/photos", params={"awaitingSecond": True})   # a list for managers and administrators
        require(answer.status_code == 403 and "NG" not in answer.text, answer.text)
    elif path == "counts":
        status = api.get(run).json()
        # Adjusted by the worker (ruling of 2026-12-23, 11:36): how many photos wait for a second person is told to an
        # inspector nowhere.
        require(status["counts"] == {"NG": 1} and not {"unconfirmedPassCount", "secondChecks"} & set(status), status["counts"])
    elif path == "filter":
        matches = api.get(run + "/photos?current=true&verdict=NG").json()["items"]
        require([r["id"] for r in matches] == [photo] and not matches[0]["reviewer"], matches)
    elif path == "csv":
        row, = records(api.get(run + "/results.csv"))
        require(row["현재 판정"] == "불합격" and not row["검토자"] and not row["두 사람 확인"], row)
    elif path == "ledger":
        row, = api.get(base + "/decisions").json()["items"]
        require(row["verdict"] == "불합격" and not row.get("humanVerdict") and row["overrideHistory"] == [{"revision": 1}], row)
    elif path == "export":
        row, = records(api.get(base + "/decisions?format=csv"))
        require(row["판정"] == "불합격" and "NG" not in row["판정 변경 이력"] and "admin" not in row["판정 변경 이력"], row)
    else:
        target = dict(project_id=pid, jid=item["run"], pid=photo, revision=1, override=True,
                      policyRevision=summary["policyRevision"], decision="OK", closureReason=None)
        with pytest.raises(own_page.OwnPage) as refused:   # R148: a pass is given on the review screen
            decision_preview(core, user, "review_inspection", target)
        require("admin" not in refused.value.detail, refused.value.detail)
        undo = {key: target[key] for key in ("project_id", "jid", "pid", "revision", "policyRevision")}
        preview = decision_preview(core, user, "undo_inspection", undo)
        require(preview["review"]["previous"] == "NG" and "admin" not in json.dumps(preview["review"]), preview["review"])


def test_second_pass_must_dispute_the_first_reject(blind):
    _, api, _, base, run, summary, photo, item, _ = blind
    result = decide(api, run, summary, photo, "OK", 1, override=True, visibleMs=550)
    result.raise_for_status()
    status = api.get(run).json()
    assert api.get(run + "/photos").json()["items"][0]["returnedForDisagreement"]
    row, = records(api.get(run + "/results.csv"))
    require(not status["counts"].get("OK") or row["현재 판정"] != "합격",
            (status["counts"], row["현재 판정"]))


def test_blind_search_and_aggregate_say_the_current_verdict_and_not_who_gave_it(blind):
    """Adjusted by the worker (ruling of 2026-12-23): before, the verdict was hidden and the counts refused."""
    _, api, _, base, *_ = blind
    search = base + "/decision-search"
    row, = api.get(search, params={"q": "a.png"}).json()["items"]
    assert row["verdict"] == "불합격" and row.get("humanVerdict") is None
    assert "visibleMs" not in json.dumps(row) and "admin" not in json.dumps(row)
    assert [len(api.get(search, params={"verdict": verdict}).json()["items"]) for verdict in ("불합격", "합격", "재검")] == [1, 0, 0]
    bounds = dict(start="2026-12-01T00:00:00Z", end="2026-12-02T00:00:00Z")
    counted = api.get(base + "/decision-summary", params=bounds).raise_for_status().json()
    api.headers.update(login(api, "admin"))
    assert api.get(base + "/decision-summary", params=bounds).raise_for_status().json() == counted
    row, = api.get(search, params={"verdict": "불합격"}).json()["items"]
    assert row["verdict"] == "불합격"
    assert row["overrideHistory"][-1]["decision"] == "NG" and row["overrideHistory"][-1]["visibleMs"] == 617


def test_review_time_is_not_public_in_history(blind):
    _, api, _, base, *_ = blind
    assert api.get(base + "/review-pace", params=period()).status_code == 403
    row, = api.get(base + "/decisions").json()["items"]
    require(not any(e.get("visibleMs") == 617 and e.get("actor") == "admin" for e in row["overrideHistory"]),
            "actor and visibleMs are both present")


def test_role_project_and_stale_second_claim(blind):
    _, api, _, base, run, summary, photo, item, _ = blind
    settings = base + "/review/settings"
    assert api.put(settings, json={"secondCheckPercent": 100, "secondCheckBlind": False}).status_code == 403
    api.headers.update(login(api, "admin"))
    other = api.post("/api/v2/projects", json={"name": "별도 검사", "task": "classification"}).json()["id"]
    foreign = f"/api/v2/projects/{other}"
    user = next(u for u in api.app.state.accounts.users() if u["username"] == "member")
    api.put(foreign + "/access", json={"mode": "assigned", "losingAccess": [user["id"]]}).raise_for_status()
    assert act(api, base, item, "decide", verdict="NG", visibleMs=460).status_code in (404, 409)
    api.delete(f"{run}/photos/{photo}/decision", params={
        "revision": 1, "policyRevision": summary["policyRevision"]}).raise_for_status()
    api.headers.update(login(api, "member"))
    assert api.get(foreign + "/review-pace", params=period()).status_code == 404
    assert act(api, base, item, "decide", verdict="OK", visibleMs=500).status_code in (404, 409)


def test_setting_change_during_claim_and_cached_agreement(blind):
    core, api, pid, base, _, _, _, item, _ = blind
    for enabled in (False, True):
        api.headers.update(login(api, "admin"))
        api.put(base + "/review/settings", json={
            "secondCheckPercent": 100, "secondCheckBlind": enabled}).raise_for_status()
        api.headers.update(login(api, "member"))
        if enabled:
            hidden = second_item(api, base)
            assert hidden["blind"] and not {"decision", "firstReviewer", "at"} & set(hidden), hidden
        else:
            refreshed = second_item(api, base)
            assert refreshed["id"] == item["id"] and refreshed["decision"] == "NG"
            act(api, base, item, "claim").raise_for_status()
    assert act(api, base, item, "agree", visibleMs=800).status_code == 409
    from backend.tests.test_crosscheck_verdict import project_of
    history = store.read_state(project_of(core, pid))["accessHistory"]
    assert [(e["previous"], e["current"]) for e in history if e["event"] == "second_check_blind"] == [
        (True, False), (False, True)]


def test_named_reviewer_is_still_counted(team, monkeypatch):
    app, api = team
    user = app.state.accounts.create_user("server", PASSWORD)
    api.headers.update(login(api, "admin"))
    _, base, run, summary, _ = held_run(app.state.core, api, monkeypatch, "실제 확인자", ["a.png"])
    api.put(base + "/access/assignment", json={"userId": user["id"], "role": "inspector"}).raise_for_status()
    api.headers.update(login(api, "server"))
    decide(api, run, summary, 1, "NG", 0, visibleMs=120).raise_for_status()
    api.headers.update(login(api, "admin"))
    items = api.get(base + "/review-pace", params=period()).json()["items"]
    require(any(i["reviewer"] == "server" and i["underOneSecond"] == 1 for i in items), items)


@pytest.fixture
def pending_line(team, monkeypatch):
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "라인 독립 확인")
    assign(app, api, base)
    stand_in(monkeypatch, model_pass)
    assert line_pass(project, monkeypatch, png(), "part")["verdict"] == "합격"
    api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    url = base + "/line-decisions/line-pass/confirmation"
    api.put(url, json=dict(revision=0, verdict="NG", visibleMs=100)).raise_for_status()
    note = "표면 확인 결과 이상 없음"
    first = api.put(url, json=dict(revision=1, verdict="OK", visibleMs=500, partChecked=True, note=note))
    assert first.json()["verdict"] == "재검"
    repeated = api.put(url, json=dict(revision=2, verdict="OK", visibleMs=500, partChecked=True, note=note))
    assert repeated.status_code == 409 and repeated.json()["code"] == "second_check_same_person"
    return api, base, url, note


def test_line_pending_pass_does_not_reveal_first_opinion(pending_line):
    api, base, _, note = pending_line
    api.headers.update(login(api, "member"))
    items = api.get(base + "/review?kind=line").json()["items"]
    assert any(i["id"] == "line/line-pass" for i in items)
    row = next(r for r in api.get(base + "/decisions").json()["items"] if r["decisionId"] == "line-pass")
    assert "lineSecondCheck" not in row and "partCheck" not in row and "visibleMs" not in json.dumps(row)
    for fmt in ("csv", "jsonl"):
        response = api.get(base + "/decisions?format=" + fmt)
        response.raise_for_status()
        assert note not in response.text and "visibleMs" not in response.text
    require(note not in json.dumps(row, ensure_ascii=False) and not row["overrideHistory"],
            "first decision or part check visible")


def test_selected_line_stays_selected_after_ratio_change(pending_line):
    api, base, url, note = pending_line
    api.put(base + "/review/settings", json={"secondCheckPercent": 0}).raise_for_status()
    api.put(url, json=dict(revision=2, verdict=None)).raise_for_status()
    again = api.put(url, json=dict(revision=3, verdict="OK", visibleMs=500, partChecked=True, note=note))
    again.raise_for_status()
    require(again.json()["verdict"] != "합격", again.json()["verdict"])


@pytest.mark.parametrize("method", ["patch", "bulk", "reason", "assistant"])
def test_missed_defect_requires_a_durable_reason(server, method):
    app, api = server
    pid, base, project = goodbad(app, api, "오답 사유 " + method)
    imported(api, pid, per_label=4)
    photo = next(p for p in photos(api, pid)["items"] if p["label"] == "NG")
    key = photo["id"]
    mistake = dict(photo=photo, name=photo["name"], truth="NG", prediction="OK", confidence=.99)
    with store.transaction(project) as state:
        state["jobs"]["model"]["frozenResults"] = dict(
            modelId="model", split="test", total=1, correct=0, mistakes=[mistake],
            confusion=dict(labels=["NG", "OK"], cells=[[0, 1], [0, 0]]))
    assert store.read_state(project)["jobs"]["model"]["frozenResults"]["mistakes"][0]["truth"] == "NG"
    reason = "원본을 확대하여 반사광임을 확인했습니다."
    if method == "bulk":
        reply = move_photos(api, pid, [key], "OK")
    else:
        body = dict(label="OK", revision=photo["revision"], existingLabelOnly=True)
        if method == "reason":
            body["reason"] = reason
        if method == "assistant":
            with pytest.raises(own_page.OwnPage) as refused:   # AD-15: no card, the person types the reason on the page
                class_change_preview(app, {}, "patch_photo", {"project_id": pid, "photo_id": key, "body": body})
            assert refused.value.place["photos"] == [key]
        reply = api.patch(base + "/photos/" + key, json=body)
    saved = store.read_state(project)
    if method == "reason":
        require(reply.status_code == 200 and reason in json.dumps(saved, ensure_ascii=False), reply.status_code)
    else:
        assert reply.status_code in (200, 409, 422)
        require(saved["photos"][key]["label"] == "NG" and reply.status_code != 200, reply.status_code)
        assert reply.json()["code"] == "correction_reason_required"
        if method == "bulk":
            payload = dict(ids=[key], revisions={key: photo["revision"]}, label="OK", reason=reason)
            with pytest.raises(own_page.OwnPage):   # also with a reason in the call
                class_change_preview(app, {}, "bulk_move", {"project_id": pid, "body": payload})
            api.post(base + "/photos/move", json=payload).raise_for_status()
    if method in ("bulk", "reason"):
        changed = store.read_state(project)["photos"][key]
        event, = changed["labelCorrections"]
        assert event["reason"] == reason and event["previous"] == "NG" and changed["label"] == "OK"
        assert event["revision"] == changed["revision"]


def test_changed_site_zone_and_csv_midnight(server, monkeypatch):
    from backend.tests.test_v2_operation_trends import line, seed

    _, api = server
    pid, _, directory, ledger = seed(*server)
    base = f"/api/v2/projects/{pid}"
    with ledger.connection(directory) as db:
        ledger.save(db, line("before", "재검", when="2026-12-20T23:59:00+00:00"))
        ledger.save(db, line("after", "재검", when="2026-12-21T00:01:00+00:00"))
    for zone, expected in [("Asia/Seoul", ["2026-12-21 08:59", "2026-12-21 09:01"]),
                           ("UTC", ["2026-12-20 23:59", "2026-12-21 00:01"])]:
        monkeypatch.setenv("MV_TIMEZONE", zone)
        assert api.get(base + "/operation-day").json()["timeZone"] == zone
        rows = records(api.get(base + "/decisions?format=csv"))
        assert [r[f"시각({zone})"][:16] for r in rows] == expected
        assert f"모델 생성 시각({zone})" in rows[0]


def test_csv_from_remote_browser_keeps_site_zone(blind, monkeypatch):
    _, api, _, _, run, *_ = blind
    api.headers.update(login(api, "admin"))   # the time of the first opinion is hidden from the second person
    monkeypatch.setenv("MV_TIMEZONE", "Asia/Seoul")
    api.headers.update(login(api, "admin"))  # the time of a hidden decision is hidden as well
    local, = records(api.get(run + "/results.csv"))
    assert local["검토 시각(Asia/Seoul)"]
    remote, = records(api.get(run + "/results.csv?timeZone=UTC"))
    require(remote.get("검토 시각(Asia/Seoul)") == local["검토 시각(Asia/Seoul)"],
            [column for column in remote if "시각" in column])


def test_write_and_backup_are_mutually_exclusive(tmp_path):
    from backend.team_restore import data_lock

    for backup_first in (True, False):
        backup, write = {"wait": 0.05}, {}
        first, second = (backup, write) if backup_first else (write, backup)
        with data_lock(tmp_path, **first):
            with pytest.raises(ValueError, match="실행 중"), data_lock(tmp_path, **second):
                pytest.fail("simultaneous access")
        with data_lock(tmp_path, **second):
            (tmp_path / "probe").touch()
