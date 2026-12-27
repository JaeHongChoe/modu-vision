from backend.tests.test_api_v2 import png
from backend.tests.test_team_server import login, team


def test_upload_allowance_spans_projects_and_expires(team, monkeypatch):
    from backend import member_allowances
    monkeypatch.setenv("MODU_MEMBER_UPLOAD_FILES", "1")
    now = 10_000
    monkeypatch.setattr(member_allowances, "clock", lambda: now)
    app, client = team
    assert client.get("/api/v2/server/member-allowances").status_code == 401
    admin = login(client, "admin")
    paths = ["/api/v2/projects/" + client.post("/api/v2/projects", headers=admin,
             json={"name": name, "task": "classification", "teamDefaultRole": "team"}).json()["id"] for name in ("A", "B")]
    def upload(path, headers):
        return client.post(path + "/imports", headers=headers, files={"files": ("photo.png", png())})
    member = login(client, "member")
    assert upload(paths[0], member).is_success
    allowance = client.get("/api/v2/server/member-allowances").json()
    assert allowance["uploads"]["files"] == {"limit": 1, "used": 1}
    assert allowance["jobs"] == {"limit": 6, "used": 0}
    for _ in range(2):
        response = upload(paths[1], member)
        assert response.status_code == 429
        details = response.json()["details"]
        assert details["retryAfterSeconds"] == 86400
        assert details["files"] == allowance["uploads"]["files"]
    with app.state.accounts._db() as db:
        assert db.execute("select count(*) from permission_audit where action='quota.upload'").fetchone()[0] == 1
    assert upload(paths[1], login(client, "admin")).is_success
    assert client.get("/api/v2/server/member-allowances").json() == {"uploads": None, "jobs": None}
    now += 86400
    assert upload(paths[1], login(client, "member")).is_success


def test_queued_jobs_and_thread_jobs_share_member_limit(team, monkeypatch):
    import pytest
    from backend import member_allowances as q
    from backend.api.v2.errors import ApiV2Error
    from backend.engine.job_store import ledger
    app, _ = team
    member = next(u for u in app.state.accounts.users() if u["username"] == "member")
    monkeypatch.setenv("MODU_MEMBER_ACTIVE_JOBS", "2")
    book = ledger()
    ctx = dict(actor_id="local", project_id="a", workspace_id="local", mode="local")
    with q.member_context(member, app.state.accounts):
        job = book.submit(ctx, "a", "training", {}, "retry")
        with q.thread_slot() as wrap:
            assert book.submit(ctx, "a", "training", {}, "retry").id == job.id
            with pytest.raises(ApiV2Error) as err:
                book.submit(dict(ctx,project_id="b"), "b", "inspection", {})
            assert err.value.status == 429
            wrap(lambda: None)()
        assert book.submit(dict(ctx,project_id="b"), "b", "inspection", {}).created


def test_assistant_history_hidden_after_project_access_revocation(team):
    app, client = team
    admin = login(client, "admin")
    project = client.post("/api/v2/projects", headers=admin, json={"name":"Private","task":"classification"}).json()["id"]
    uid = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    run = dict(id="history",actor=uid,project=project,state="done",message="private",usage=0,seq=1)
    app.state.assistant.event(run, "result", "Existing private project result")
    assert client.put("/api/v2/projects/" + project + "/access", headers=admin,
                      json={"mode":"assigned","losingAccess":[uid]}).is_success
    login(client, "member")
    assert client.get("/api/v2/assistant/runs").json() == []
    assert client.get("/api/v2/assistant/runs/history/events").status_code == 404


def test_unknown_accounts_do_not_grow_failure_ledger(team):
    import pytest
    app, _ = team
    for name in ("unknown-a", "unknown-b"):
        with pytest.raises(ValueError):
            app.state.accounts.login(name, "not a password")
    with app.state.accounts._db() as db:
        # Names that are not accounts share one row, so varying the name cannot grow the table.
        rows = db.execute("select username from login_failures").fetchall()
    assert [row["username"] for row in rows] == [""]


def test_account_and_assistant_lists_obey_page_limits(team):
    app, client = team
    headers = login(client, "admin")
    for resource in ("/api/session/users", "/api/v2/assistant/subscription/admin", "/api/v2/assistant/usage"):
        assert client.get(resource, params={"limit":501}).status_code == 422
    page = lambda n: client.get("/api/session/users",params={"limit":1,"offset":n}).json()["users"]
    assert [u["username"] for u in page(0)+page(1)] == ["admin","member"]
    pid = client.post("/api/v2/projects", headers=headers, json={"name":"Access","task":"classification"}).json()["id"]
    for offset, name in enumerate(("admin","member")):
        body = client.get(f"/api/v2/projects/{pid}/access",params={"limit":1,"offset":offset}).json()
        assert [u["username"] for u in body["users"]] == [name]


def test_pending_import_counts_across_projects_and_releases_on_cancel(team, monkeypatch):
    _, client = team
    monkeypatch.setenv("MODU_MEMBER_ACTIVE_JOBS", "1")
    headers = login(client, "member")
    projects = ["/api/v2/projects/" + client.post("/api/v2/projects", headers=headers,
                json={"name":name,"task":"classification"}).json()["id"] for name in ("one","two")]
    def reserve(path):
        return client.post(path + "/imports/reserve", headers=headers)
    first = reserve(projects[0])
    assert first.is_success
    refused = reserve(projects[1])
    assert refused.status_code == 429
    assert refused.json()["details"] == {"limit": 1, "used": 1}
    assert client.get("/api/v2/server/member-allowances").json()["jobs"] == refused.json()["details"]
    assert client.post(projects[0]+"/jobs/"+first.json()["id"]+"/cancel", headers=headers).is_success
    assert reserve(projects[1]).is_success


def test_member_upload_bytes_admitted_atomically(team, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from types import SimpleNamespace
    from backend.api.v2.errors import ApiV2Error
    from backend.member_allowances import charge

    app, _ = team
    accounts = app.state.accounts
    member = next(u for u in accounts.users() if u["username"] == "member")
    request = SimpleNamespace(state=SimpleNamespace(team_actor=member, team_accounts=accounts))
    monkeypatch.setenv("MODU_MEMBER_UPLOAD_BYTES", "17")
    def upload(_):
        try:
            charge(request, [SimpleNamespace(filename="one.png", size=17)])
            return 200
        except ApiV2Error as error:
            return error.status
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sorted(pool.map(upload, range(4))) == [200, 429, 429, 429]
    with accounts._db() as db:
        assert db.execute("select sum(bytes),sum(files) from member_uploads").fetchone()[:] == (17, 1)
        assert db.execute("select count(*) from permission_audit where action='quota.upload'").fetchone()[0] == 1


def test_review_and_access_pages_do_not_materialize_photo_catalogue(team, monkeypatch):
    from backend.api.v2 import photo_pages
    _, client = team
    headers = login(client, "admin")
    pid = client.post("/api/v2/projects", headers=headers,
                      json={"name":"Paged", "task":"classification"}).json()["id"]
    def all_records(*args):
        raise AssertionError("a single page must not read every photo and job")
    monkeypatch.setattr(photo_pages, "records", all_records)
    for suffix in ("review", "review/disagreements", "access"):
        assert client.get(f"/api/v2/projects/{pid}/{suffix}?limit=1").is_success


def test_original_transfer_summary_is_admin_only(team):
    _, client = team
    url = "/api/v2/server/original-transfers"
    assert client.get(url).status_code == 401
    headers = login(client, "admin")
    project = client.post("/api/v2/projects", headers=headers, json={
        "name": "Transfer example", "task": "classification",
    }).json()
    rows = client.get(url).json()["items"]
    assert len(rows) == 1
    assert rows[0]["projectId"] == project["id"]
    assert rows[0]["projectName"] == project["name"]
    assert rows[0]["originalTransfer"]["state"] == "done"
    login(client, "member")
    assert client.get(url).status_code == 403
