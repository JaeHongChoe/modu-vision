"""A change approved on a card must not release another pass or delete a replacement file."""

import pytest

from backend.api.v2 import photo_work, store, verdicts
from backend.assistant import own_page
from backend.tests.test_api_v2 import png
from backend.tests.test_assistant_approval_door_2026_12_24 import approve, propose
from backend.tests.test_assistant_photo_edits import two_photos  # noqa: F401
from backend.tests.test_assistant_product_journeys import respond
from backend.tests.test_carried_decisions import run_id
from backend.tests.test_crosscheck_verdict import decide, goodbad, held_pass, project_of, stand_in, terminal, upload
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line  # noqa: F401
from backend.tests.test_earlier_good_name_by_a_photo_2026_12_26 import SCRATCH, site  # noqa: F401
from backend.tests.test_edge_labels_2026_12_27 import confirmed_line  # noqa: F401  (fixture)
from backend.tests.test_line_answers_2026_12_22 import sender  # noqa: F401
from backend.tests.test_line_pass_stop_2026_12_22 import listed
from backend.tests.test_line_prerequisites_2026_12_22 import infer, own_pass  # noqa: F401
from backend.tests.test_team_assistant import session, wait  # noqa: F401

pytest_plugins = ["backend.tests.test_team_server"]


class Finding(AssertionError):
    """Only a check of the product, never a setup failure."""


@pytest.fixture
def reviewers(session, monkeypatch):  # noqa: F811
    """Both handles refer to the same signed-in manager."""
    app, api = session
    _, base, project = goodbad(app.state.core, api, "이름을 다시 쓴 사진")
    stand_in(monkeypatch, held_pass)
    return api, api, base, project


@pytest.mark.usefixtures("opened_release")
def test_line_pass_held_by_file_name(session, sender):  # noqa: F811
    tool = "delete_inspection"
    api, base, project, send, _ = sender
    answer = send("before").raise_for_status().json()
    assert answer["verdict"] == "합격"
    run = upload(api, base, ["other.png", "part.png"])  # dot=1 under the line photo's name (dot=0)
    status = terminal(api, run)
    decide(api, run, status, 2, "NG", 0, override=True).raise_for_status()
    args = dict(project_id=project["id"], jid=run_id(run))
    api.post(run + "/archive", json={}).raise_for_status()
    row = listed(api, base, answer)
    assert row["verdict"] == "재검" and row["handoutStop"]["code"] == verdicts.CONFLICT, row
    rid, event = propose(session, project["id"], "앞서 말한 작업을 처리하십시오.", (tool, args))
    if event["type"] == "approval":
        approve(session, rid, event)
    after = listed(api, base, answer)
    if after["verdict"] == "합격":
        raise Finding((tool, event["type"], row["verdict"], after["verdict"]))
    assert event.get("reason") == own_page.REASON and after["verdict"] == "재검", event


@pytest.mark.xfail(strict=True, raises=Finding, reason="2: 알려진 한계입니다. 서버의 자료 폴더에서 사람이 직접 바꾼 파일은 삭제할 때 대조하지 않습니다")
@pytest.mark.parametrize("tool", ["delete_photo", "delete_photos", "purge_excluded"])
def test_delete_after_file_replacement(session, two_photos, tool):  # noqa: F811
    app, api = session
    pid, (photo, _) = two_photos
    base = f"/api/v2/projects/{pid}"
    project = project_of(app.state.core, pid)
    item = store.read_state(project)["photos"][photo]
    excluded = tool == "purge_excluded"
    if excluded:
        api.post(base + "/photos/exclude", json=dict(ids=[photo])).raise_for_status()
        path = photo_work.excluded_dir(project) / photo_work.stored_name(photo, item)
    else:
        path = store.photo_path(project, item)
    args = dict(photo_id=photo) if tool == "delete_photo" else dict(body=dict(ids=[photo]))
    rid, card = propose(session, pid, "이 사진을 삭제하십시오.", (tool, dict(project_id=pid, **args)))
    assert card["type"] == "approval", card
    replacement = png(121)
    assert path.read_bytes() != replacement
    path.unlink()
    path.write_bytes(replacement)
    respond(api, rid, "approval", card, approve=True)
    end = wait(api, rid, "failed", "done")
    rows = api.get(base + ("/photos/excluded" if excluded else "/photos")).raise_for_status().json()["items"]
    remains = photo in {row["id"] for row in rows}
    if end["state"] != "failed" or not remains or not path.exists() or path.read_bytes() != replacement:
        raise Finding((tool, end["state"], remains, path.exists()))


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("tool", ["patch_photo", "bulk_move"])
def test_last_new_defect_photo(confirmed_line, tool):  # noqa: F811
    place, key = confirmed_line
    api, base, pid = place.api, place.base, place.project["id"]
    session = api.app, api
    data = place.picture()
    answer = infer(api, base, key, data, request="before").raise_for_status().json()
    assert answer["verdict"] == "합격", answer["reasons"]
    api.post(base + "/labels", json=dict(name="찍힘")).raise_for_status()
    row = place.scratches()[0]
    photo = row["id"]
    api.patch(f"{base}/photos/{photo}", json=dict(label="찍힘", revision=row["revision"])).raise_for_status()
    held = listed(api, base, answer)
    assert held["verdict"] == "재검" and held["handoutStop"]["code"] == "label_added_after_training"
    if tool == "patch_photo":
        args = dict(project_id=pid, photo_id=photo, body=dict(label=SCRATCH))
    else:
        args = dict(project_id=pid, body=dict(ids=[photo], label=SCRATCH))
    rid, event = propose(session, pid, "요청한 사진을 처리하십시오.",
                         ("list_photos", dict(project_id=pid, limit=100)), (tool, args))
    if event["type"] == "approval":
        respond(api, rid, "approval", event, approve=True)
        wait(api, rid, "done", "failed")
    after = listed(api, base, answer)
    resent = infer(api, base, key, data, request="before").raise_for_status().json()
    if "합격" in (after["verdict"], resent["verdict"]):
        raise Finding((tool, held["verdict"], after["verdict"], resent["verdict"]))
    assert event["type"] == "error" and event["text"], event


@pytest.mark.parametrize("tool", ["send_candidate", "freeze_holdout"])
def test_field_card_without_revision(session, monkeypatch, tool):  # noqa: F811
    app, api = session
    pid, base, _ = goodbad(app.state.core, api, "현장 판정")
    stand_in(monkeypatch, held_pass)
    run = upload(api, base, ["field.png"])
    decide(api, run, terminal(api, run), 1, "NG", 0).raise_for_status()
    identifier = run_id(run) + "-1"
    body = dict(decisionId=identifier) if tool == "send_candidate" else dict(decisionIds=[identifier])
    url = base + ("/field/candidates" if tool == "send_candidate" else "/field/holdout")
    result = api.post(url, json=body)
    assert result.status_code == 409 and result.json()["code"] == "revision_required", result.text
    rid, event = propose(session, pid, "요청한 현장 사진을 처리하십시오.", (tool, dict(project_id=pid, body=body)))
    if event["type"] == "approval":
        respond(api, rid, "approval", event, approve=True)
        end = wait(api, rid, "failed", "done")
        if end["state"] == "failed" and end["events"][-1].get("status") == 409:
            raise Finding((tool, end["events"][-1]["status"], end["events"][-1]["text"]))
        assert end["state"] == "done", end["events"][-1]
    else:
        assert event["type"] == "error" and event["text"]


@pytest.mark.xfail(strict=True, raises=Finding, reason="6: 알려진 한계입니다. 검사 파일 옆에는 로그가 없을 때 미리보기가 원장 로그를 합칩니다. 내용은 같습니다")
def test_preview_with_ledger_log_only(session, monkeypatch):  # noqa: F811
    from hashlib import sha256
    from backend.api.v2 import decision_records
    from backend.tests.test_assistant_reads_change_nothing_2026_12_22 import leave_log
    from backend.tests.test_crosscheck_astra_round3_2026_12_22 import stop_transport
    from backend.tests.test_pass_releases_2026_12_25 import scene

    it = scene(session, monkeypatch, "undo_inspection")
    stop_transport(session[0])
    directory = store.v2_dir(it.project)
    ledger = directory / decision_records.FILE
    journal = ledger.with_name(ledger.name + "-wal")
    assert not (directory / "inspections" / it.step[1]["jid"] / "run.sqlite-wal").exists()
    leave_log(ledger)

    def state():
        return [(p.name, p.stat().st_size, p.stat().st_mtime_ns, sha256(p.read_bytes()).hexdigest())
                for p in (ledger, journal) if p.exists()]

    before = state()
    assert len(before) == 2
    rid, event = propose(session, it.pid, "이 판정을 취소하십시오.", it.step)
    after = state()
    assert event["type"] == "approval", event
    respond(session[1], rid, "approval", event, approve=False)
    wait(session[1], rid, "done", "failed")
    if before != after:
        raise Finding((before, after))


def test_day_end_with_offset(session):  # noqa: F811
    from backend.api.v2 import decision_records
    from backend.tests.test_decision_summary import DAY
    from backend.tests.test_v2_operation_trends import line as example

    app, api = session
    _, base, project = goodbad(app.state.core, api, "하루 끝")
    with decision_records.connection(store.v2_dir(project)) as db:
        for i, stamp in enumerate(("2026-12-05T14:55:00+00:00", "2026-12-05T23:55:00+09:00")):
            decision_records.save(db, example(f"case{i}", "불합격", when=stamp, model_verdict="NG"))
        db.commit()
    rows = api.get(base + "/decisions").raise_for_status().json()["items"]
    assert len(rows) == 2 and all(row["verdict"] == "불합격" for row in rows)
    summary = api.get(base + "/decision-summary", params=DAY).raise_for_status().json()
    selected = api.get(base + "/decisions", params=DAY).raise_for_status().json()["items"]
    if summary["failed"] != 2 or len(selected) != 2:
        raise Finding((summary["failed"], summary["uncounted"], [r["decisionId"] for r in selected]))
