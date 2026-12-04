from backend.api.v2.access import ROUTES
from backend.tests.test_team_server import login, team
import pytest


def test_every_v2_operation_has_a_role(team):
    app, _ = team
    for listener in (app, app.state.core):
        for path, methods in listener.openapi()["paths"].items():
            if path.startswith("/api/v2/"):
                for op in methods.values():
                    name = op["operationId"].split("_api_v2_")[0]
                    assert name in ROUTES, (path,name)


@pytest.mark.parametrize("role,edit,flag", [("viewer",403,403),("inspector",403,403),
                                            ("labeller",403,404),("manager",200,404)])
def test_project_assignment(team,role,edit,flag):
    app,c=team
    h=login(c,"admin")
    path="/api/v2/projects/"+c.post("/api/v2/projects",headers=h,json={"name":"Roles","task":"classification"}).json()["id"]
    uid=next(u["id"] for u in app.state.accounts.users() if u["username"]=="member")
    assert c.put(path+"/access",headers=h,json={"mode":"assigned"}).status_code==409
    assert c.put(path+"/access",headers=h,json={"mode":"assigned","losingAccess":[uid]}).is_success
    m=login(c,"member")
    assert c.get(path).status_code==404 and not c.get("/api/v2/projects").json()["items"]
    h=login(c,"admin")
    assert c.put(path+"/access/assignment",headers=h,json={"userId":uid,"role":role}).is_success
    m=login(c,"member")
    assert c.get(path).is_success
    assert c.patch(path,headers=m,json={"name":"Edited"}).status_code==edit
    assert c.post(path+"/review/flag",headers=m,json={"photoId":"missing","reason":"check"}).status_code==flag
    assert c.post(path+"/inference-keys",headers=m).status_code==403


def test_queue_claim_and_second_check(team):
    from backend.tests.test_api_v2 import png
    app, client = team
    admin = login(client, "admin")
    path = "/api/v2/projects/" + client.post("/api/v2/projects",headers=admin,json={"name":"queue","task":"classification"}).json()["id"]
    uid = next(u["id"] for u in app.state.accounts.users() if u["username"]=="member")
    assert client.put(path+"/access/assignment", headers=admin,json={"userId":uid,"role":"labeller"}).is_success
    assert client.put(path+"/review/settings",headers=admin,json={"secondCheckPercent":100}).is_success
    assert client.post(path+"/imports",headers=admin,files={"files":("test.png",png())}).is_success
    member = login(client,"member")
    item, = client.get(path+"/review").json()["items"]
    assert client.post(path+"/review/actions",headers=member,json={"action":"claim","item":item["id"]}).is_success
    admin = login(client,"admin")
    assert client.post(path+"/review/actions",headers=admin,json={"action":"claim","item":item["id"]}).status_code == 409
    member = login(client,"member")
    assert client.post(path+"/review/actions",headers=member,json={"action":"release","item":item["id"]}).is_success
    assert client.patch(path+"/photos/"+item["photoId"],headers=member,json={"label":"OK"}).is_success
    admin = login(client,"admin")
    second, = client.get(path+"/review").json()["items"]
    assert second["kind"] == "second"
    for action in ("claim","disagree"):
        assert client.post(path+"/review/actions",headers=admin,json={"action":action,"item":second["id"]}).is_success
    assert client.get(path+"/review/disagreements").json()["items"][0]["who"] == "admin"


@pytest.mark.parametrize("assigned,status", [(None, 404), ("viewer", 403)])
def test_project_permission_precedes_review_claim(team, assigned, status):
    from backend.tests.test_api_v2 import png

    app, client = team
    admin = login(client, "admin")
    project = client.post("/api/v2/projects", headers=admin,
                          json={"name": "Private", "task": "classification"}).json()
    path = "/api/v2/projects/" + project["id"]
    uid = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    assert client.put(path + "/access", headers=admin,
                      json={"mode": "assigned", "losingAccess": [uid]}).is_success
    if assigned:
        assert client.put(path + "/access/assignment", headers=admin,
                          json={"userId": uid, "role": assigned}).is_success
    assert client.post(path + "/imports", headers=admin, files={"files": ("photo.png", png())}).is_success
    item, = client.get(path + "/review").json()["items"]
    assert client.post(path + "/review/actions", headers=admin,
                       json={"action": "claim", "item": item["id"]}).is_success
    member = login(client, "member")
    response = client.patch(path + "/photos/" + item["photoId"], headers=member, json={"label": "OK"})
    assert response.status_code == status


@pytest.mark.parametrize("mode", ["team", "assigned"])
@pytest.mark.parametrize("role,actions", [
    ("viewer", {"read"}), ("inspector", {"read","inspect","review"}),
    ("labeller", {"read","label","review"}), ("manager", {"read","label","inspect","review","operate","manage"}),
    (None, {"read","label","inspect","review","operate"}),
    ("admin", {"read","label","inspect","review","operate","manage","admin"}),
])
def test_effective_access_in_project_responses(team, mode, role, actions):
    app,c=team
    headers=login(c,"admin")
    path="/api/v2/projects"
    pid=c.post(path,headers=headers,json={"name":"Access","task":"classification"}).json()["id"]
    member=next(u for u in app.state.accounts.users() if u["username"]=="member")
    project=f"{path}/{pid}"
    if role not in (None, "admin"):
        assert c.put(project+"/access/assignment",headers=headers,json={"userId":member["id"],"role":role}).is_success
    preview=c.get(project+"/access",params={"preview":mode}).json()
    assert c.put(project+"/access",headers=headers,json={"mode":mode,"losingAccess":preview["losingAccess"]}).is_success
    login(c,"admin" if role=="admin" else "member")
    detail=c.get(project)
    lists=[c.get(path).json()["items"],c.get("/api/v2/home").json()["items"]]
    if mode=="assigned" and role is None:
        assert detail.status_code==404 and lists==[[],[]]
        return
    for response in [detail.json(),lists[0][0],lists[1][0]]:
        assert response["access"]["role"]==(role or "team")
        assert set(response["access"]["actions"])==actions


def project_operations():
    from fastapi import FastAPI
    from backend.api.v2 import router
    app = FastAPI()
    app.include_router(router)
    for template, methods in app.openapi()["paths"].items():
        if template.startswith("/api/v2/projects/{project_id}"):
            for method, operation in methods.items():
                name = operation["operationId"].split("_api_v2_")[0]
                yield pytest.param(method, template, name, id=method+"-"+name)


@pytest.fixture(scope="module", params=[None, "viewer", "inspector", "labeller", "manager"])
def assigned_session(request, tmp_path_factory):
    from fastapi.testclient import TestClient
    from backend.team_server import make_app
    from backend.tests.test_team_server import ORIGIN, PASSWORD
    root = tmp_path_factory.mktemp("schema-policy")
    dist = root / "dist"
    (dist / "assets").mkdir(parents=True)
    app = make_app(root, dist, ORIGIN)
    app.state.accounts.bootstrap("admin", PASSWORD)
    uid = app.state.accounts.create_user("member", PASSWORD)["id"]
    with TestClient(app, base_url=ORIGIN) as client:
        admin = login(client, "admin")
        projects = "/api/v2/projects"
        pid = client.post(projects, headers=admin, json={"name":"Restricted","task":"classification"}).json()["id"]
        base = projects + "/" + pid
        assert client.put(base+"/access", headers=admin, json={"mode":"assigned","losingAccess":[uid]}).is_success
        assigned = request.param
        if assigned:
            assert client.put(base+"/access/assignment", headers=admin,json={"userId":uid,"role":assigned}).is_success
        from uuid import uuid4
        from backend.api.routes_project import _load_project_unfenced
        from backend.api.v2 import image_cache, store
        from backend.engine.job_store import ledger
        from backend.tests.test_api_v2 import png
        from PIL import Image
        shared = client.post(projects, headers=admin, json={"name":"Shared","task":"classification"}).json()["id"]
        imported = client.post(base+"/imports", headers=admin,files={"files":("private.png",png())})
        assert imported.is_success
        photo = client.get(base+"/photos").json()["items"][0]["id"]
        model = "job_" + uuid4().hex
        project = _load_project_unfenced(next(app.state.core.state.project_dir.glob("*-"+pid)))
        with store.transaction(project) as state:
            from backend.api.v2 import model_manifests
            digest = model_manifests.freeze(project,state,{})
            store.add_job(state, model, "training", last_state="done", manifestDigest=digest)
        for rendition in ("original","preview","thumbnail"):
            evidence = client.get(base+f"/models/{model}/evidence/photos/{photo}/{rendition}")
            assert evidence.is_success and evidence.headers["content-type"].startswith("image/")
        cache_key = image_cache.save_mask(store.v2_dir(project), "classification-display-"+model, Image.new("RGB",(4,4)))
        ctx = dict(workspace_id="local",project_id=pid,actor_id="admin",mode="local")
        report = ledger().submit(ctx,project["project_dir"],"v2_report",dict(kind="model",targetId=model))
        ledger().transition(report.id, report.revision, "interrupt")
        import json
        from backend.api.v2 import inspection
        spec = dict(modelId=model, mode="inspection", createdAt="2026-01-01T00:00:00Z")
        run = ledger().submit(ctx,project["project_dir"],"inspection",spec)
        ledger().transition(run.id, run.revision, "interrupt")
        run_dir = inspection.home(project) / run.id
        run_dir.mkdir(parents=True)
        with inspection.connection(run_dir) as db:
            db.execute("create table run(spec text)")
            db.execute("insert into run values(?)", (json.dumps(spec),))
            db.execute("create table photos(id integer primary key,name text,result text,decision text,reviewer text,reviewedAt text)")
            db.execute("insert into photos(id,name) values(1,'private.png')")
        (run_dir / "1").write_bytes(png())
        foreign = dict(jid=run.id, pid="1", photo_id=photo, model_id=model, job_id=imported.json()["id"], key=cache_key,
                       report_id=report.id)
        yield client, pid, login(client,"member"), assigned, shared, foreign


@pytest.mark.parametrize("method,template,name", project_operations())
def test_schema_project_denials(assigned_session, method, template, name):
    import re
    from backend.api.v2.access import allowed_actions
    from backend.api.v2.scope import not_found_body
    client, pid, headers, assigned, shared, foreign = assigned_session
    path = re.sub(r"\{[^}]+}", "1", template.replace("{project_id}", pid))
    if name == "infer":
        assert client.post(path, headers=headers).status_code == 401
    elif assigned is None or ROUTES[name] not in allowed_actions(assigned):
        response = client.request(method, path, headers=headers, json={})
        assert response.status_code == (403 if assigned else 404), response.text
        if assigned is None:
            assert response.json() == not_found_body()
    else:
        # Exercise the allowed decision in isolation so write handlers cannot
        # delete the fixture or launch work shared by subsequent route cases.
        from types import SimpleNamespace
        from starlette.requests import Request
        from backend.api.v2.access import enforce
        app = client.app.state.core
        actor = next(u for u in client.app.state.accounts.users() if u["username"]=="member")
        scope = {"type":"http", "app":app, "route":SimpleNamespace(name=name), "path_params":{"project_id":pid}}
        req = Request(scope)
        req.state.team_actor = actor
        req.state.scoped_project = app.state.context_registry.local_project(pid, req)
        enforce(req)

    # Address actual objects from the assigned project under the team project's
    # path. Compare with the same handler's response for a never-issued ID.
    if method == "get" and any("{"+key+"}" in template for key in ("photo_id","model_id","job_id","key","jid")):
        def child_url(existing):
            values = dict(foreign)
            if name in ("download_report", "report_status"):
                values["job_id"] = foreign["report_id"]
            if not existing:
                values.update(photo_id="p_"+"0"*32,model_id="job_"+"0"*32,job_id="0"*32,key="0"*64,jid="0"*32)
            values.update(project_id=shared, format="html",rendition="original")
            unknown = set(re.findall(r"\{([^}]+)\}",template)) - values.keys()
            assert not unknown, f"Missing project role fixture values for {sorted(unknown)} in {method} {template}"
            return template.format(**values)
        other = client.get(child_url(True))
        missing = client.get(child_url(False))
        assert other.status_code == missing.status_code, template
        assert other.content == missing.content, template


def test_private_project_rejected_before_body_parsing(team):
    app, client = team
    admin = login(client, "admin")
    project = client.post("/api/v2/projects", headers=admin, json={"name":"Hidden","task":"classification"}).json()
    path = "/api/v2/projects/" + project["id"]
    uid = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    assert client.put(path + "/access", headers=admin, json={"mode":"assigned","losingAccess":[uid]}).is_success
    headers = {**login(client, "member"), "Content-Type": "application/json"}
    responses = [client.put(url + "/access", headers=headers, content=b"{") for url in (path, "/api/v2/projects/00000000")]
    assert [r.status_code for r in responses] == [404, 404]
    assert responses[0].content == responses[1].content


def test_project_pages_skip_invisible_rows(team):
    app, client = team
    admin = login(client, "admin")
    path = "/api/v2/projects"
    ids = [client.post(path,headers=admin,json={"name":name,"task":"classification"}).json()["id"]
           for name in ("First","Private","Last")]
    uid = next(u["id"] for u in app.state.accounts.users() if u["username"]=="member")
    assert client.put(path+"/"+ids[1]+"/access",headers=admin,json={"mode":"assigned","losingAccess":[uid]}).is_success
    login(client, "member")
    for url, key in [(path,"id"),("/api/v2/home","projectId")]:
        pages = [client.get(url,params={"limit":1,"offset":i}).json()["items"] for i in range(3)]
        assert [len(page) for page in pages] == [1,1,0]
        assert {page[0][key] for page in pages[:2]} == {ids[0], ids[2]}
        assert client.get(url,params={"limit":501}).status_code == 422


def test_cached_explanation_is_reauthorized_on_conditional_and_range_reads(team, monkeypatch):
    from PIL import Image
    from backend.api.v2 import image_cache, routes, store
    from backend.api.routes_project import _load_project_unfenced

    app, client = team
    admin = login(client, "admin")
    pid = client.post("/api/v2/projects", headers=admin, json={"name":"Cache","task":"classification"}).json()["id"]
    project = _load_project_unfenced(next(app.state.core.state.project_dir.glob("*-" + pid)))
    model = "job_cache"
    with store.transaction(project) as state:
        store.add_job(state, model, "training", last_state="done")
    monkeypatch.setattr(routes, "_job_view", lambda *args: {"state": "done"})
    key = image_cache.save_mask(store.v2_dir(project), "classification-display-" + model, Image.new("RGB",(8,8)))
    path = "/api/v2/projects/" + pid
    image = path + "/models/" + model + "/explanations/uploads/" + key
    from backend.tests.test_api_v2 import png
    assert client.post(path + "/imports", headers=admin, files={"files": ("test.png", png())}).is_success
    photo = client.get(path + "/photos").json()["items"][0]["id"]
    photo_path = path + "/photos/" + photo
    resources = [image, *(photo_path + "/" + variant for variant in ("original", "thumbnail", "preview"))]
    validators = {}
    for resource in resources:
        cached = client.get(resource)
        assert cached.status_code == 200 and cached.content
        assert client.get(resource).content == cached.content
        validators[resource] = cached.headers.get("etag", '"default"')
    assert client.get(photo_path + "/thumbnail", headers={"If-None-Match": validators[photo_path + "/thumbnail"]}).status_code == 304
    assert client.get(image, headers={"Range": "bytes=0-2"}).status_code == 206
    uid = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    assert client.put(path + "/access", headers=admin, json={"mode":"assigned","losingAccess":[uid]}).is_success
    login(client, "member")
    for resource, etag in validators.items():
        for headers in ({}, {"Range":"bytes=0-2"}, {"If-None-Match":etag}):
            hidden = client.get(resource, headers=headers)
            absent = client.get(resource.replace(pid,"00000000",1), headers=headers)
            assert hidden.status_code == absent.status_code == 404 and hidden.content == absent.content
            assert not {"etag","last-modified","accept-ranges","content-range"} & hidden.headers.keys()


def test_line_key_is_only_accepted_for_its_own_project_inference(team):
    import re
    app, client = team
    admin = login(client, "admin")
    projects = "/api/v2/projects"
    ids = [client.post(projects, headers=admin, json={"name": name, "task":"classification"}).json()["id"]
           for name in ("one", "two")]
    secret = client.post(f"{projects}/{ids[0]}/inference-keys", headers=admin).json()["key"]
    client.cookies.clear()
    headers = {"Authorization": "Bearer " + secret}
    operations = set()
    for listener in (app, app.state.core):
        for template, methods in listener.openapi()["paths"].items():
            if template.startswith("/api/v2/"):
                operations.update((method, template) for method in methods)
    inference = projects + "/{project_id}/models/{model_id}/infer"
    assert ("post", inference) in operations
    for method, template in sorted(operations):
        if (method, template) == ("post", inference):
            continue
        path = re.sub(r"\{[^}]+}", "1", template.replace("{project_id}", ids[0]))
        assert client.request(method, path, headers=headers).status_code == 401, (method, template)
    for project, expected in zip(ids, (200, 401)):
        path = inference.format(project_id=project, model_id="missing")
        assert client.post(path, headers=headers, files={"file":("photo.png", b"test")}).status_code == expected

@pytest.mark.parametrize("rendition", ["original","preview","thumbnail"])
def test_frozen_photo_visibility_after_admin_read(assigned_session,rendition):
    client,pid,headers,assigned,shared,foreign = assigned_session
    suffix = "/models/{model_id}/evidence/photos/{photo_id}/".format(**foreign) + rendition
    conditional = {**headers,"If-None-Match":"*"}
    actual = client.get(f"/api/v2/projects/{pid}"+suffix,headers=conditional)
    if assigned is None:
        missing = client.get("/api/v2/projects/00000000"+suffix,headers=conditional)
        assert actual.status_code == missing.status_code == 404
        assert actual.content == missing.content
    else:
        assert actual.status_code in (200,304)
    wrong = client.get(f"/api/v2/projects/{shared}"+suffix,headers=conditional)
    unknown = client.get(f"/api/v2/projects/{shared}/models/unknown/evidence/photos/unknown/{rendition}",headers=conditional)
    assert wrong.status_code == unknown.status_code == 404
    assert wrong.content == unknown.content
