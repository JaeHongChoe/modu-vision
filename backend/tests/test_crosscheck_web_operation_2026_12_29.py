"""폴더 접수와 운영 기록의 화면 간 일치 여부."""

import pytest

from backend.api.v2 import inspection, store
from backend.tests.test_api_v2 import create, png, server  # noqa: F401
from backend.tests.test_inspection_runs import terminal
from backend.tests.test_operating_model import _project, mark_designated
from backend.tests.test_start_folders_2026_12_24 import (
    REGISTRY, counted, files, inspect, listed, register, site,  # noqa: F401
)


def test_start_keeps_the_folder_shown_before_submit(site, monkeypatch):
    app, api, admin, shares = site
    project = create(api, "검사", "detection")
    mark_designated(app.state.project_dir, project, "test")
    data = _project(app, project)
    with store.transaction(data) as state:
        store.add_job(state, "test", "training", last_state="done")
    monkeypatch.setattr(inspection, "open_runtime", lambda *_: None)
    monkeypatch.setattr(inspection.routes, "_predict", lambda *a, **kw: dict(verdict="NG", boxes=[]))
    first, other = shares / "처음", shares / "나중"
    files(first, ("처음.png",), png())
    files(other, ("나중.png",), png(120))
    old = register(admin, first, "7")
    seen = listed(api, project)["7"]
    assert seen["path"] == str(first) and counted(api, project, "7")["photos"] == 1
    base = f"/api/v2/projects/{project}"
    mark = api.get(base + "/inspection-folders").json()["inputMarks"]["7"]
    revision = inspection.routes._policy_revision(store.read_state(data))
    assert admin.patch(f"{REGISTRY}/{old}", json=dict(name="이전")).is_success
    assert register(admin, other, "7") != old

    body = dict(folder=seen["name"], folderMark=mark)
    reply = api.post(base + "/models/test/inspections/folder", json=body, headers={"If-Match": revision})
    assert (reply.status_code, reply.json()["code"]) == (409, "folder_changed")
    assert api.get(base + "/inspections").json()["items"] == []


@pytest.mark.parametrize("action", ["count", "folder", "watch", "watch-copy", "copy", "import"])
@pytest.mark.parametrize("case", ["exchange", "legacy", "rename", "gone"])
def test_shown_registration(site, monkeypatch, action, case):
    _, api, admin, shares = site
    project = create(api)
    base = f"/api/v2/projects/{project}"
    for name in ("첫째", "둘째", "별도"):
        files(shares / name, (name + ".png",), png())
    registration = register(admin, shares / "첫째", "7", shares / "사본")
    register(admin, shares / "별도", "8", shares / "별도 사본")
    choices = api.get(base + "/inspection-folders").json()
    inp, out = choices["inputMarks"]["7"], choices["outputMarks"]["7"]
    assert inp != out
    assert admin.patch(f"{REGISTRY}/{registration}", json=dict(name="이전")).is_success
    if case != "gone":
        register(admin, shares / "둘째", "7", shares / "새 사본")
    name = "이전" if case == "rename" else "7"
    body = dict(folder=name)
    if case != "legacy":
        body["folderMark"] = out if action == "copy" else inp
    if action == "count":
        reply = api.get(base + "/inspection-folders/photos", params=body)
    elif action == "import":
        body.update(format="folders", reviewed=False)
        reply = api.post(base + "/label-imports/folder", json=body)
        if reply.is_success:
            body["previewToken"] = reply.json()["preview"]["previewToken"]
            reply = api.post(base + "/label-imports/folder", json=body)
    elif action == "copy":
        run, _ = inspect(api, project, "8")
        reply = api.post(run + "/copy", json=body)
    else:
        live = action.startswith("watch")
        if live:
            mark_designated(site[0].state.project_dir, project, "test")
            with store.transaction(_project(site[0], project)) as state:
                store.add_job(state, "test", "training", last_state="done")
            monkeypatch.setattr(inspection, "load_watch_model", lambda *args: object())
            body["quietSeconds"] = .1
            if action == "watch-copy":
                body.update(folder="8", copyTo=name)
                if case != "legacy":
                    body.update(folderMark=choices["inputMarks"]["8"], copyToMark=out)
        route = "watch" if live else "folder"
        reply = api.post(base + "/models/test/inspections/" + route, json=body)
        if reply.is_success:
            run = base + "/inspections/" + reply.json()["id"]
            if live:
                import time
                until = time.monotonic() + 15
                try:
                    while api.get(run).json()["processed"] < 1 and time.monotonic() < until:
                        time.sleep(.05)
                    assert api.get(run).json()["processed"] == 1
                finally:
                    api.post(run + "/cancel")
                    terminal(api, run)
            else:
                assert terminal(api, run)["state"] == "completed"
    if case in ("exchange", "gone"):
        assert reply.status_code == 409 and reply.json()["code"] == "folder_changed", reply.text
    else:
        assert reply.is_success, reply.text


@pytest.mark.parametrize("older", [False, True])
def test_handled_watch_record_is_no_longer_waiting(server, older):
    import json
    from backend.api.v2 import operation_trends
    from backend.tests.test_v2_operation_trends import line, seed

    _, api = server
    pid, _, directory, ledger = seed(*server)
    item = dict(line("run-1", "재검", model_verdict="REVIEW", reasons=["replaced_before_inspection"]),
                source="watch", runId="run")
    with ledger.connection(directory) as db:
        ledger.save(db, item)
        closed = dict(item, handled=dict(note="다시 촬영함", by="1", at=item["time"]))
        if older:
            # A completed older fill still has the original waiting fact and a closed decision body.
            db.execute("update mes.decisions set body=? where id=?", (json.dumps(closed), item["decisionId"]))
            db.execute("delete from mes.trend_ready")
            db.execute("insert into mes.trend_ready values(10,1,1)")
            assert db.execute("select sum(pending) from mes.trend_totals").fetchone()[0] == 1
        else:
            ledger.save(db, closed)
    base = f"/api/v2/projects/{pid}"
    record, = api.get(base + "/decisions").json()["items"]
    if not record["handled"]:
        pytest.fail("처리 기록 없음")
    reply = api.get(base + "/operation-trends?days=7")
    reply.raise_for_status()
    totals = reply.json()["totals"]
    assert (totals["pending"], totals["total"], totals["routed"]) == (0, 1, 1)
    found = api.get(base + "/decision-search", params=dict(verdict="재검")).json()["items"]
    assert [r["decisionId"] for r in found] == ["run-1"]
    with ledger.connection(directory) as db:
        assert db.execute("select done from mes.trend_ready where id=?", (operation_trends.FILL_REVISION,)).fetchone()[0]
        assert not db.execute("select 1 from mes.trend_run_reviews where pending=1").fetchone()


def test_one_day_keeps_both_spellings_of_the_same_instant(server, monkeypatch):
    import json
    from backend.tests.test_v2_operation_trends import line, seed

    monkeypatch.setenv("TZ", "Asia/Seoul")
    _, api = server
    pid, _, directory, ledger = seed(*server)
    with ledger.connection(directory) as db:
        for key, when in (("a", "2026-12-05T14:00:00+00:00"), ("b", "2026-12-05T23:00:00+09:00")):
            ledger.save(db, line(key, "불합격", model_verdict="NG", when=when))
    base = f"/api/v2/projects/{pid}"
    bounds = dict(start="2026-12-04T15:00:00.000Z", end="2026-12-05T15:00:00.000Z")

    def read(path, **extra):
        response = api.get(base + path, params=dict(bounds, **extra))
        response.raise_for_status()
        return response

    records = read("/decisions").json()["items"]
    docs = read("/decisions", format="jsonl").text.splitlines()
    sheet = read("/decisions", format="csv").content.decode("utf-8-sig")
    matches = read("/decision-search", verdict="불합격").json()["items"]
    daily = read("/decision-summary").json()
    got = ([r["decisionId"] for r in records], [json.loads(r)["decisionId"] for r in docs],
           [key for key in ("a", "b") if key + ".png" in sheet], len(matches), daily["failed"])
    assert {row["time"] for row in records} == {"2026-12-05T14:00:00+00:00"}
    assert tuple(sorted(ids) for ids in got[:3]) + got[3:] == (["a", "b"], ["a", "b"], ["a", "b"], 2, 2), got


def test_chosen_label_keeps_both_spaces(server):
    from backend.tests.test_api_v2 import imported, move_photos, photos

    _, api = server
    project = create(api, "이름표")
    imported(api, project, per_label=1)
    for name in ("표면 흠", "표면  흠"):
        api.post(f"/api/v2/projects/{project}/labels", json=dict(name=name)).raise_for_status()
    pid = photos(api, project)["items"][0]["id"]
    move_photos(api, project, [pid], "표면  흠").raise_for_status()
    assert next(p["label"] for p in photos(api, project)["items"] if p["id"] == pid) == "표면  흠"
