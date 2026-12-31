from backend import release_gate
from backend.api.v2.access import ROUTES
from backend.tests.test_acceptance_route_matrix import OF_THE_LINE, closed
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


@pytest.mark.usefixtures("opened_release")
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
    assert c.post(path+"/inference-keys",headers=m,json={"name": "검사 라인"}).status_code == (200 if role == "manager" else 403)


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
    summary, = client.get(path + "/review?summary=true").json()["items"]
    assert summary["id"] == item["id"] and summary["group"]["mine"] == 1
    assert client.get(path + "/review?claimedOnly=true").status_code == 403
    admin = login(client,"admin")
    assert client.get(path + "/review?summary=true").json() == {"items": [], "counts": {}}
    claimed, = client.get(path + "/review?claimedOnly=true").json()["items"]
    assert claimed["id"] == item["id"] and claimed["claimedBy"] == "member"
    assert client.post(path+"/review/actions",headers=admin,json={"action":"claim","item":item["id"]}).status_code == 409
    member = login(client,"member")
    assert client.post(path+"/review/actions",headers=member,json={"action":"release","item":item["id"]}).is_success
    assert client.patch(path+"/photos/"+item["photoId"],headers=member,
                        json={"label":"OK","revision":item.get("revision",0)}).is_success
    admin = login(client,"admin")
    second, = client.get(path+"/review").json()["items"]
    assert second["kind"] == "second"
    overview = path + "/review?summary=true&kind=second&source="
    assert client.get(overview + "inspection").json() == {"items": [], "counts": {}}
    assert client.get(overview + "photo").json()["items"][0]["id"] == second["id"]
    assert client.get(overview + "invalid").status_code == 422
    assert not client.get(path + "/review?claimedOnly=true").json()["items"]
    assert client.post(path+"/review/actions",headers=admin,json={"action":"claim","item":second["id"]}).is_success
    assert client.post(path+"/review/actions",headers=admin,json={"action":"disagree","item":second["id"]}).status_code == 409
    assert client.post(path+"/review/label-check",headers=admin,json={"item":second["id"],"label":"OK"}).is_success
    assert client.post(path+"/review/actions",headers=admin,json={"action":"disagree","item":second["id"],
                                                                  "reasons":["wrong_class"]}).is_success
    assert client.get(path+"/review/disagreements").json()["items"][0]["who"] == "admin"


def test_queue_overview_prioritizes_claims_and_separates_second_checks_and_trials():
    from backend.api.v2.review_queue import _overview

    def item(identifier, kind="inspection", **fields):
        return dict({"id": identifier, "kind": kind, "claimedBy": None}, **fields)

    rejected = {"by": "first", "reasons": ["wrong_class"]}
    groups, counts = _overview(iter([
        item("a", run="1"), item("b", run="1"), item("c", run="2", claimedBy="me"),
        item("d", run="3", claimedBy="me"), item("e", run="4", trial=True),
        item("f", "second", source="inspection", run="2"),
        item("g", "second", source="photo"), item("h", "photo"),
        item("i", "photo", rejection=rejected), item("j", "photo", rejection=rejected),
    ]), "me")
    assert counts == {"inspection": 5, "second": 2, "photo": 3}
    assert [i["id"] for i in groups] == ["c", "e", "f", "g", "i"]
    assert groups[0]["group"] == {"total": 4, "mine": 2, "rejected": 0, "runCount": 1}
    assert groups[-1]["group"] == {"total": 3, "mine": 0, "rejected": 2, "firstRejection": rejected}
    group, = _overview([item("a", "photo", claimedBy="me"), item("b", "photo", rejection=rejected)], "me")[0]
    assert group["id"] == "a" and group["group"]["firstRejection"] == rejected
    mixed, = _overview([item("a", run="1"), item("b")], "me")[0]
    assert "runCount" not in mixed["group"]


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
    response = client.patch(path + "/photos/" + item["photoId"], headers=member,
                            json={"label": "OK", "revision": item.get("revision", 0)})
    assert response.status_code == status


@pytest.mark.parametrize("mode", ["team", "assigned"])
@pytest.mark.parametrize("role,actions", [
    ("viewer", {"read"}), ("inspector", {"read","inspect","review","export"}),
    ("labeller", {"read","label","review","export"}), ("manager", {"read","label","inspect","review","export","operate","manage"}),
    (None, {"read"}),
    ("admin", {"read","label","inspect","review","export","operate","manage","admin"}),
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
        assert response["access"]["role"]==(role or "viewer")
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
        from backend.tests.stored_answers import reevaluated
        from backend.tests.test_api_v2 import png
        from PIL import Image
        shared = client.post(projects, headers=admin, json={"name":"Shared","task":"classification","teamDefaultRole":"team"}).json()["id"]
        imported = client.post(base+"/imports", headers=admin,files={"files":("private.png",png())})
        assert imported.is_success
        photo = client.get(base+"/photos").json()["items"][0]["id"]
        model = "job_" + uuid4().hex
        evaluation_id = uuid4().hex
        project = _load_project_unfenced(next(app.state.core.state.project_dir.glob("*-"+pid)))
        with store.transaction(project) as state:
            from backend.api.v2 import model_manifests
            snapshot = dict(photos={photo: dict(state["photos"][photo], split="test", label="흠")},
                            labels=["양품", "흠"], normal_label="양품")
            digest = model_manifests.freeze(project, snapshot, {})
            revised = model_manifests.freeze(project, snapshot, {"evaluationOf": digest})
            call = dict(photoId=photo, prediction="양품", missed=True, modelVerdict="OK", verdict="REVIEW")
            evaluation = reevaluated(id=evaluation_id, modelId=model, trainingManifestDigest=digest, manifestDigest=revised,
                                     metrics=dict(modelId=model, total=1, missed=1, photos=[call]))
            store.add_job(state, model, "training", last_state="done", manifestDigest=digest, evaluations=[evaluation])
        misses = client.get(base+f"/models/{model}/evaluations/{evaluation_id}/missed")
        assert misses.is_success and misses.json()["items"][0]["id"] == photo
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
                       report_id=report.id, evaluation_id=evaluation_id)
        yield client, pid, login(client,"member"), assigned, shared, foreign


@pytest.mark.parametrize("method,template,name", project_operations())
def test_schema_project_denials(assigned_session, method, template, name):
    import re
    from backend.api.v2.access import allowed_actions
    from backend.api.v2.scope import not_found_body
    client, pid, headers, assigned, shared, foreign = assigned_session
    path = re.sub(r"\{[^}]+}", "1", template.replace("{project_id}", pid))
    if closed(name):   # whoever asks, before anybody looks who it is
        response = client.request(method, path, headers=headers, json={})
        assert (response.status_code, response.json()["code"]) == (403, release_gate.LINE_CODE)
        return
    if name in ("infer", "line_commissioning_window", "line_answer_not_delivered"):
        assert client.post(path, headers=headers).status_code == 401
    elif assigned is None or name == "activate_model" or ROUTES[name] not in allowed_actions(assigned):
        response = client.request(method, path, headers=headers, json={})
        assert response.status_code == (403 if assigned else 404), response.text
        if assigned is None:
            assert response.json() == not_found_body()
        elif name == "activate_model":
            assert response.json()["code"] == "designation_forbidden"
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
                values.update(photo_id="p_"+"0"*32,model_id="job_"+"0"*32,job_id="0"*32,key="0"*64,jid="0"*32,
                              evaluation_id="0"*32)
            values.update(project_id=shared, format="html",rendition="original",level=0,col=0,row=0, check_id="acc_"+"0"*16,bx=0,by=0)
            unknown = set(re.findall(r"\{([^}]+)\}",template)) - values.keys()
            assert not unknown, f"Missing project role fixture values for {sorted(unknown)} in {method} {template}"
            return template.format(**values)
        other = client.get(child_url(True))
        missing = client.get(child_url(False))
        assert other.status_code == missing.status_code, template
        assert other.content == missing.content, template


@pytest.mark.parametrize("method,template,name", [case for case in project_operations() if case.values[2] in OF_THE_LINE])
def test_the_roles_of_a_line_that_is_open(assigned_session, method, template, name, opened_release):
    test_schema_project_denials(assigned_session, method, template, name)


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


@pytest.mark.usefixtures("opened_release")
def test_line_key_is_only_accepted_for_its_own_project_inference(team):
    import re
    app, client = team
    admin = login(client, "admin")
    projects = "/api/v2/projects"
    ids = [client.post(projects, headers=admin, json={"name": name, "task":"classification"}).json()["id"]
           for name in ("one", "two")]
    secret = client.post(f"{projects}/{ids[0]}/inference-keys", headers=admin, json={"name": "검사 라인"}).json()["key"]
    client.cookies.clear()
    headers = {"Authorization": "Bearer " + secret}
    operations = set()
    for listener in (app, app.state.core):
        for template, methods in listener.openapi()["paths"].items():
            if template.startswith("/api/v2/"):
                operations.update((method, template) for method in methods)
    inference = projects + "/{project_id}/models/{model_id}/infer"
    commissioning = projects + "/{project_id}/line-commissioning"
    undelivered = projects + "/{project_id}/line-answers/not-delivered"
    line_only = {("post", inference), ("post", commissioning), ("post", undelivered)}
    assert line_only <= operations
    for method, template in sorted(operations):
        if (method, template) in line_only:
            continue
        path = re.sub(r"\{[^}]+}", "1", template.replace("{project_id}", ids[0]))
        assert client.request(method, path, headers=headers).status_code == 401, (method, template)
    for project, expected in zip(ids, (200, 401)):
        path = inference.format(project_id=project, model_id="missing")
        assert client.post(path, headers=headers, files={"file":("photo.png", b"test")}).status_code == expected
        window = commissioning.format(project_id=project)
        assert client.post(window, headers=headers, json={"run": "0" * 16, "seconds": 0}).status_code == expected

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
    elif assigned == "viewer" and rendition == "original":
        assert actual.status_code == 403
    else:
        assert actual.status_code in (200,304)
    wrong = client.get(f"/api/v2/projects/{shared}"+suffix,headers=conditional)
    unknown = client.get(f"/api/v2/projects/{shared}/models/unknown/evidence/photos/unknown/{rendition}",headers=conditional)
    assert wrong.status_code == unknown.status_code == 404
    assert wrong.content == unknown.content


def test_team_default_does_not_grant_project_management(team):
    from backend.tests.test_api_v2 import png

    app, client = team
    admin = login(client, "admin")
    project = client.post("/api/v2/projects", headers=admin,
                          json={"name": "Shared roles", "task": "classification", "teamDefaultRole": "team"}).json()
    path = f"/api/v2/projects/{project['id']}"
    assert client.post(path + "/imports", headers=admin, files={"files": ("first.png", png())}).is_success
    photo = client.get(path + "/photos").json()["items"][0]["id"]
    member = login(client, "member")
    for fields in ({"reviewThreshold": .75}, {"missRateTarget": .1}, {"targetReviewShare": .2},
                   {"normalLabel": "OK"}):
        assert client.patch(path, headers=member, json=fields).status_code == 403
    for endpoint in ("/inference-keys", "/models/missing/inspections/watch", "/models/missing/ocr/transcripts/import"):
        assert client.post(path + endpoint, headers=member, json={}).status_code == 403
    assert client.put(path + "/decision-webhook", headers=member, json={}).status_code == 403
    assert client.delete(path + "/models/missing", headers=member).status_code == 403
    assert client.delete(path, headers=member).status_code == 403
    assert client.delete(path + "/photos/" + photo, headers=member).status_code == 403
    assert client.post(path + "/photos/delete", headers=member, json={"ids": [photo]}).status_code == 403
    assert client.post(path + "/imports", headers=member, files={"files": ("second.png", png())}).is_success
    own = next(p["id"] for p in client.get(path + "/photos").json()["items"] if p["name"] == "second.png")
    assert client.delete(path + "/photos/" + own, headers=member).is_success

    admin = login(client, "admin")
    assert client.put(path + "/access", headers=admin, json={"mode": "team", "defaultRole": "viewer"}).is_success
    login(client, "member")
    assert client.get(path).json()["access"]["role"] == "viewer"
    for endpoint in ("/models/unknown/package", "/label-exports/coco", "/photos/" + photo + "/original"):
        response = client.get(path + endpoint)
        assert response.status_code == 403, response.text


@pytest.mark.usefixtures("opened_release")
def test_default_role_changes_only_unassigned_members(team):
    app, client = team
    admin = login(client, "admin")
    uid = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    created = client.post("/api/v2/projects", headers=admin, json={"name": "Roles"}).json()
    path = "/api/v2/projects/" + created["id"]
    assert client.put(path + "/access", headers=admin,
                      json={"mode": "team", "defaultRole": "manager"}).status_code == 422
    assert client.put(path + "/access", headers=admin,
                      json={"mode": "team", "defaultRole": "viewer"}).is_success
    assert client.put(path + "/access/assignment", headers=admin,
                      json={"userId": uid, "role": "manager"}).is_success
    member = login(client, "member")
    access = client.get(path).json()["access"]
    assert access["role"] == "manager" and access["teamDefaultRole"] == "viewer"
    assert not access["canSetTeamDefault"] and not access["canDesignate"]
    assert client.put(path + "/access", headers=member,
                      json={"mode": "team", "defaultRole": "team"}).status_code == 403
    assert client.get(path + "/decision-webhook").is_success
    key = client.post(path + "/inference-keys", headers=member, json={"name": "검사 라인"})
    assert key.is_success
    assert client.delete(path + "/inference-keys/" + key.json()["id"], headers=member).is_success

    admin = login(client, "admin")
    assert client.put(path + "/access/assignment", headers=admin, json={"userId": uid, "role": None}).is_success
    login(client, "member")
    assert client.get(path).json()["access"]["role"] == "viewer"
    assert client.get(path + "/decisions?format=csv").is_success


def test_admin_transfers_project_ownership_with_audit(team):
    app, client = team
    member = login(client, "member")
    created = client.post("/api/v2/projects", headers=member, json={"name": "Transfer"}).json()
    assert created["access"]["teamDefaultRole"] == "viewer"
    target = app.state.accounts.create_user("next-owner", "cobalt rotor cedar glass")
    path = f"/api/v2/projects/{created['id']}"
    body = {"userId": target["id"]}
    assert client.put(path + "/access/owner", headers=member, json=body).status_code == 403
    admin = login(client, "admin")
    assert client.put(path + "/access/assignment", headers=admin,
                      json={**body, "role": "viewer"}).is_success
    assert client.put(path + "/access/owner", headers=admin, json=body).is_success
    snapshot = client.get(path + "/access").json()
    assert snapshot["owner"] == "next-owner"
    event = snapshot["history"][-1]
    assert event["previousRole"] == "viewer"
    assert (event["event"], event["actor"], event["previous"], event["owner"]) == (
        "transfer_ownership", "admin", "member", "next-owner",
    )
    login(client, "member")
    access = client.get(path).json()["access"]
    assert access["role"] == "viewer" and not access["canDesignate"]
    response = client.post("/api/session/login", headers={"Origin": str(client.base_url).rstrip("/")},
                           json={"username": "next-owner", "password": "cobalt rotor cedar glass"})
    assert response.is_success, response.text
    access = client.get(path).json()["access"]
    assert access["role"] == "manager" and access["canDesignate"]


@pytest.mark.parametrize("assigned", ["viewer", "inspector", "labeller"])
def test_owner_with_restricted_role_cannot_manage_team_default(team, assigned):
    from backend.api.routes_project import _load_project_unfenced
    from backend.api.v2 import store

    app, client = team
    member = login(client, "member")
    created = client.post("/api/v2/projects", headers=member, json={"name": "권한 확인"}).json()
    path = "/api/v2/projects/" + created["id"]
    uid = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    change = {"mode": "team", "defaultRole": "inspector"}
    with store.transaction(_load_project_unfenced(
            next(app.state.core.state.project_dir.glob("*-" + created["id"])))) as state:
        state.setdefault("projectRoles", {})[uid] = assigned   # as an earlier version allowed
    for role in (assigned, None):
        if role is None:
            admin = login(client, "admin")
            assert client.put(path + "/access/assignment", headers=admin,
                              json={"userId": uid, "role": None}).is_success
        member = login(client, "member")
        access = client.get(path).json()["access"]
        assert access["role"] == (role or "manager")
        assert access["canSetTeamDefault"] is access["canDesignate"] is (role is None)
        assert ("manage" in access["actions"]) is (role is None)
        status = 403 if role else 200
        assert client.put(path + "/access", headers=member, json=change).status_code == status
        for suffix in ("/access", "/alert-mail", "/decision-webhook"):
            assert client.get(path + suffix).status_code == status
        assert client.get(path).json()["access"]["teamDefaultRole"] == ("viewer" if role else "inspector")


def test_owner_can_set_default_without_server_administration(team):
    _, client = team
    member = login(client, "member")
    created = client.post("/api/v2/projects", headers=member, json={"name": "Owned project"}).json()
    path = "/api/v2/projects/" + created["id"]
    assert created["access"]["canSetTeamDefault"] and created["access"]["canDesignate"]
    assert client.put(path + "/access", headers=member,
                      json={"mode": "team", "defaultRole": "inspector"}).is_success
    assert client.get(path).json()["access"]["teamDefaultRole"] == "inspector"
    assert client.get("/api/session/users").status_code == 403



def test_legacy_project_inherits_working_default(team):
    from backend.api.routes_project import _load_project_unfenced
    from backend.api.v2 import photo_pages

    app, client = team
    admin = login(client, "admin")
    created = client.post("/api/v2/projects", headers=admin, json={"name": "Legacy project"}).json()
    pid = created["id"]
    project = _load_project_unfenced(next(app.state.core.state.project_dir.glob("*-" + pid)))
    with photo_pages.connection(project) as db:
        db.execute("UPDATE meta SET body=json_remove(body, '$.teamDefaultRole')")
    login(client, "member")
    access = client.get(f"/api/v2/projects/{pid}").json()["access"]
    assert access["role"] == "team" and access["teamDefaultRole"] == "team"
    assert {"label", "operate"} <= set(access["actions"])
    assert "manage" not in access["actions"]


@pytest.mark.parametrize("assigned,status", [("viewer", 403), ("inspector", 403), ("labeller", 403), ("manager", 200)])
def test_synthetic_source_search_requires_the_same_role_as_generation(team, assigned, status):
    app, client = team
    admin = login(client, "admin")
    created = client.post("/api/v2/projects", headers=admin, json={"name": "합성 원본 권한", "task": "classification"})
    path = "/api/v2/projects/" + created.json()["id"]
    uid = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    assert client.put(path + "/access/assignment", headers=admin, json={"userId": uid, "role": assigned}).is_success
    user = login(client, "member")
    assert client.post(path + "/photo-search", headers=user, json={}).status_code == 200
    result = client.post(path + "/photo-search", headers=user, json={"syntheticSources": True})
    assert result.status_code == status, result.text
    if status == 403:
        assert result.json()["code"] == "forbidden"


def test_today_queue_checks_each_role_claim_and_blind_second_label(team):
    from backend.tests.test_api_v2 import png

    app, client = team
    admin = login(client, "admin")
    uid = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")

    def path(pid):
        return "/api/v2/projects/" + pid

    def project(name, role):
        pid = client.post("/api/v2/projects", headers=admin, json={"name": name, "task": "classification"}).json()["id"]
        if role:
            client.put(path(pid) + "/access/assignment", headers=admin,
                       json={"userId": uid, "role": role}).raise_for_status()
        else:
            client.put(path(pid) + "/access", headers=admin,
                       json={"mode": "assigned", "losingAccess": [uid]}).raise_for_status()
        client.post(path(pid) + "/imports", headers=admin, files={"files": (name + ".png", png())}).raise_for_status()
        return pid

    primary = project("첫 확인", "labeller")
    second = project("독립 확인", "labeller")
    claimed = project("다른 사람", "labeller")
    inspection = project("판정만", "inspector")
    viewer = project("보기만", "viewer")
    private = project("접근 제한", None)
    client.put(path(second) + "/review/settings", headers=admin, json={"secondCheckPercent": 100}).raise_for_status()
    photo, = client.get(path(second) + "/review").json()["items"]
    client.patch(path(second) + "/photos/" + photo["photoId"], headers=admin,
                 json={"label": "OK", "revision": photo.get("revision", 0)}).raise_for_status()
    taken, = client.get(path(claimed) + "/review").json()["items"]
    client.post(path(claimed) + "/review/actions", headers=admin,
                json={"action": "claim", "item": taken["id"]}).raise_for_status()

    member = login(client, "member")
    mine, = client.get(path(primary) + "/review").json()["items"]
    client.post(path(primary) + "/review/actions", headers=member,
                json={"action": "claim", "item": mine["id"]}).raise_for_status()
    summary = "/review?summary=true"
    today = summary + "&includeOtherProjects=true"
    result = client.get(path(primary) + today)
    assert result.status_code == 200, result.text
    data = result.json()
    assert data["unavailable"] == {}
    assert data["counts"] == {"photo": 1} and data["items"][0]["group"]["mine"] == 1
    assert set(data["otherProjects"]) == {second, claimed, inspection}
    assert data["otherProjects"][claimed] == data["otherProjects"][inspection] == []
    blind, = data["otherProjects"][second]
    assert blind["kind"] == "second" and blind["source"] == "photo" and "decision" not in blind
    assert data["otherProjects"][second] == client.get(path(second) + summary).json()["items"]
    assert "otherProjects" not in client.get(path(primary) + summary).json()
    assert client.get(path(private) + today).status_code == 404
    assert client.get(path(viewer) + today).status_code == 403
    for option in ("claimedOnly=true", "includeClaimed=true", "kind=photo", "source=photo", "focus=x",
                   "offset=1", "limit=1"):
        assert client.get(path(primary) + today + "&" + option).status_code == 422
    assert client.get(path(primary) + "/review?includeOtherProjects=true").status_code == 422
