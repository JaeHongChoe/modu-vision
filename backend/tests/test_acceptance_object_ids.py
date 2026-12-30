"""Acceptance review: every identifier issued in one project is a missing identifier in another.

Project A holds one object of each kind the v2 routes name: photos (in a label folder and excluded), the import
job, a trained model with a saved reassessment, a folder inspection with its photo rows, a line key, a line decision, a decision webhook
delivery, an alert mail delivery, a defect class with a reference picture, a data snapshot an open label request and an evaluation sheet.
Project B is empty.

Every route mounted under ``/api/v2/projects/{project_id}/`` is then called with B in the path and A's identifiers
in the other path parameters, and again with identifiers of the same shape that were never issued. Write routes are
called with the same body both times. Both answers must have the same status and error code. The same is done
with A's photo identifiers in request bodies (delete, move, exclude, restore, flag, reference, assign, label request). It runs
for the administrator, who can see both projects, and for a person who manages B and has no role in A. Nothing in
A may change.
"""
import difflib
import json
import re
import sqlite3

import pytest
from fastapi.testclient import TestClient

from backend.api.v2 import listed_files
from backend.tests import fault_harness as h
from backend.tests.test_acceptance_route_matrix import mounted

pytestmark = pytest.mark.usefixtures("opened_release")

# Path parameters that are not object identifiers: the same literal goes into both calls.
LITERAL = {"format": "csv", "rendition": "thumbnail", "bx": "0", "by": "0", "level": "0", "col": "0", "row": "0",
           "index": "0", "action": "pause", "asset": "image", "recipe": "default", "key": "k_0000000000000000",
           "check_id": "c_0000000000000000", "proposal_id": "q_0000000000000000", "sample_id": "y_0000000000"}

# Bodies that get past validation, so the object check (not the body check) decides the answer.
BODIES = {
    ("PATCH", "/photos/{photo_id}"): lambda ids: {"label": "NG", "revision": ids["revision"]},
    ("PUT", "/models/{model_id}/active"): lambda ids: {"reason": "범위 시험"},
    ("PATCH", "/models/{model_id}"): lambda ids: {"name": "범위 시험"},
    ("POST", "/models/{model_id}/inspections/folder"): lambda ids: {"folder": "camera"},
    ("POST", "/inspections/{jid}/photos/{pid}/decision"): lambda ids: {"decision": "NG"},
    ("PUT", "/inference-keys/{kid}"): lambda ids: {"name": "범위 시험"},
    ("PUT", "/line-decisions/{decision_id}/confirmation"): lambda ids: {"decision": "NG"},
    ("PUT", "/defect-book/classes/{cls}"): lambda ids: {"definition": "범위 시험"},
    ("POST", "/defect-book/classes/{cls}/references"): lambda ids: {"photoId": ids["photo_id"], "kind": "defect"},
    ("PATCH", "/labels/{label}"): lambda ids: {"name": "범위"},
}

# Routes that name A's photo identifiers in the body.
BODY_IDS = [
    ("POST", "/photos/delete", lambda pid: {"ids": [pid]}),
    ("POST", "/photos/move", lambda pid: {"ids": [pid], "label": "NG", "revisions": {pid: 1}}),
    ("POST", "/photos/exclude", lambda pid: {"ids": [pid]}),
    ("POST", "/photos/restore", lambda pid: {"ids": [pid]}),
    ("POST", "/photos/excluded/delete", lambda pid: {"ids": [pid]}),
    ("POST", "/review/flag", lambda pid: {"photoId": pid, "reason": "범위 시험"}),
    ("POST", "/defect-book/classes/NG/references", lambda pid: {"photoId": pid, "kind": "defect"}),
    ("POST", "/photo-organize/assign", lambda pid: {"selection": {"ids": [pid]}, "person": "admin"}),
    ("POST", "/label-requests", lambda pid: {"photos": [{"photoId": pid, "revision": 1}], "reason": "범위 시험",
                                             "proposal": {"kind": "label", "label": "OK"}}),
]


def never_issued(value):
    """Same prefix and length as an issued identifier, but never handed out."""
    text = str(value)
    if text.isdigit():
        return "987654321"
    prefix, sep, rest = text.rpartition("_")
    body = "".join("0" if ch.isalnum() else ch for ch in (rest if sep else text))
    return (prefix + sep if sep else "") + body


def code_of(response):
    try:
        body = response.json()
    except ValueError:
        return None
    return body.get("code") if isinstance(body, dict) else None


@pytest.fixture
def scoped(tmp_path, monkeypatch):
    from backend.team_server import make_app
    from backend.tests.test_api_v2 import png

    monkeypatch.setenv("MODU_WEBHOOK_ALLOWLIST", "203.0.113.10/32")
    monkeypatch.setenv("MODU_SMTP_HOST", "relay.mail.test")
    monkeypatch.setenv("MODU_SMTP_FROM", "alerts@mail.test")
    camera = tmp_path / "camera"
    camera.mkdir()
    for index in range(3):
        (camera / f"line-{index}.png").write_bytes(png(dot=900 + index * 37))
    config = tmp_path / "folders.json"
    config.write_text(json.dumps({"input": {"camera": str(camera)}, "output": {}}), encoding="utf-8")
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(config))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(camera))
    (tmp_path / "dist" / "assets").mkdir(parents=True)
    (tmp_path / "dist" / "index.html").write_text("frontend", encoding="utf-8")
    app = make_app(tmp_path / "data", tmp_path / "dist", h.ORIGIN)
    app.state.core.state.v2_training_profile = "smoke"
    app.state.accounts.bootstrap("admin", h.PASSWORD)
    app.state.accounts.create_user("member", h.PASSWORD)
    client = TestClient(app, base_url=h.ORIGIN)
    return app, client, tmp_path / "data"


def sign_in(client, name):
    response = client.post("/api/session/login", headers={"Origin": h.ORIGIN},
                           json={"username": name, "password": h.PASSWORD})
    assert response.status_code == 200, response.text
    return {"Origin": h.ORIGIN, "X-CSRF-Token": response.json()["csrf_token"]}


def build_project_a(app, client, headers, data):
    from backend.tests.test_api_v2 import png

    project = h.create_project(client, headers, "scope-a")
    base = f"/api/v2/projects/{project}"
    # Keep a test split after excluding one photo so the model can be reassessed.
    job = h.import_photos(client, headers, project, {"OK": 20, "NG": 20})["id"]
    rows = h.photo_rows(client, headers, project)
    photo = next(row for row in rows.values() if row.get("label") == "NG")
    excluded = next(pid for pid, row in rows.items() if pid != photo["id"] and row.get("label") == "OK")
    assert client.post(f"{base}/photos/exclude", headers=headers, json={"ids": [excluded]}).status_code == 200
    started = client.post(f"{base}/training", headers=headers, json={"speed": "fast"})
    assert started.status_code == 202, started.text
    model = started.json()["id"]
    assert h.wait_job(client, headers, project, model)["state"] == "done"
    evaluations = f"{base}/models/{model}/evaluations"
    saved = client.post(evaluations, headers=headers)
    assert saved.status_code in (201, 202), saved.text
    record = saved.json()
    if saved.status_code == 202:
        finished = h.wait_job(client, headers, project, record["id"])
        assert finished["state"] == "done", finished
        record = finished["result"]
    assert record["modelId"] == model and record["evaluated"] > 0
    evaluation_id = record["id"]
    checked = client.get(f"{evaluations}/{evaluation_id}/missed", headers=headers)
    assert checked.status_code == 200, checked.text
    assert checked.json()["total"] == record["metrics"]["missed"]
    assert client.put(f"{base}/models/{model}/active", headers=headers, json={"reason": "범위"}).status_code == 200
    run = client.post(f"{base}/models/{model}/inspections/folder", headers=headers, json={"folder": "camera"})
    assert run.status_code == 202, run.text
    jid = run.json()["id"]
    for _ in range(600):
        view = client.get(f"{base}/inspections/{jid}", headers=headers).json()
        if view.get("state") in ("aborted", "completed", "failed", "needs_review"):
            break
        __import__("time").sleep(0.1)
    pid = client.get(f"{base}/inspections/{jid}/photos", headers=headers).json()["items"][0]["id"]
    issued = client.post(f"{base}/inference-keys", headers=headers, json={"name": "라인 1"})
    assert issued.status_code in (200, 201), issued.text
    kid, line_key = issued.json()["id"], issued.json()["key"]
    hook = client.put(f"{base}/decision-webhook", headers=headers, json={"url": "https://203.0.113.10/mes"})
    assert hook.status_code == 200, hook.text
    inferred = client.post(f"{base}/models/operating/infer", headers={"Authorization": f"Bearer {line_key}"},
                           files={"file": ("line.png", png(dot=77), "image/png")})
    assert inferred.status_code == 200, inferred.text
    decision = inferred.json()["decisionId"]
    mail = client.put(f"{base}/alert-mail", headers=headers, json={"recipients": ["qa@mail.test"]})
    assert mail.status_code == 200, mail.text
    queued = client.post(f"{base}/alert-mail/test", headers=headers)
    assert queued.status_code in (200, 202), queued.text
    mail_delivery = queued.json()["deliveryId"]
    defect = client.put(f"{base}/defect-book/classes/NG", headers=headers, json={"definition": "찍힘"})
    assert defect.status_code == 200, defect.text
    reference = client.post(f"{base}/defect-book/classes/NG/references", headers=headers,
                            json={"photoId": photo["id"], "kind": "defect"})
    assert reference.status_code in (200, 201), reference.text
    ref = next(entry for entry in reference.json()["classes"] if entry["cls"] == "NG")["references"][0]["id"]
    snapshot = client.post(f"{base}/snapshots", headers=headers, json={"name": "범위 기준"})
    assert snapshot.status_code in (200, 201), snapshot.text
    asked = client.post(f"{base}/label-requests", headers=headers, json={
        "photos": [{"photoId": photo["id"], "revision": photo["revision"]}], "reason": "범위 시험",
        "proposal": {"kind": "label", "label": "OK"}})
    assert asked.status_code == 201, asked.text
    seen = client.get(f"{base}/evaluation-sheet-preview", headers=headers)
    assert seen.status_code == 200, seen.text
    sheet = client.post(f"{base}/evaluation-sheets", headers=headers, json={"expected": seen.json()["inputs"]})
    assert sheet.status_code == 201, sheet.text
    sheet_id = sheet.json()["id"]
    assert client.get(f"{base}/evaluation-sheets/{sheet_id}", headers=headers).status_code == 200
    (v2,) = list((data / "projects").glob(f"*{project}/v2"))
    # A failed operational alert, as the outbox leaves one after its retries (the retry route names its id).
    db = sqlite3.connect(v2 / "line-decisions.sqlite")
    try:
        with db:
            (outbox,) = db.execute("select id from outbox order by id limit 1").fetchone()
            db.execute("insert into failed_alerts values(?,?,?,datetime('now'),?)",
                       (outbox, "decision", json.dumps({"decisionId": decision}), 5))
        delivery = outbox
    finally:
        db.close()
    return project, {
        "photo_id": photo["id"], "revision": photo["revision"], "excluded": excluded, "job_id": job,
        "model_id": model, "run_id": model, "jid": jid, "pid": pid, "kid": kid, "decision_id": decision,
        "delivery_id": delivery, "mail_delivery": mail_delivery, "cls": "NG", "ref": ref, "label": "NG",
        "snapshot_id": snapshot.json()["id"], "evaluation_id": evaluation_id,
        "request_id": asked.json()["items"][0]["id"],
        "sheet_id": sheet_id,
    }


def state_of(client, headers, project):
    """Everything a write through B could have touched in A."""
    base = f"/api/v2/projects/{project}"
    reads = ["", "/photos?limit=500", "/photos/excluded", "/models", "/inspections", "/inference-keys",
             "/decisions?limit=500", "/designations", "/defect-book", "/snapshots", "/alert-mail/failures",
             "/decision-webhook", "/label-requests", "/evaluation-sheets"]
    seen = {}
    for path in reads:
        body = client.get(base + path, headers=headers).json()
        seen[path] = json.dumps(body, sort_keys=True, ensure_ascii=False)
    return seen


def identifier_value(name, template, ids):
    if name == "delivery_id":
        return ids["mail_delivery"] if "/alert-mail/" in template else ids["delivery_id"]
    if name == "jid" and not template.startswith("/inspections/"):
        return None  # label-draft and embedding jobs: none issued in A, so both calls use the literal
    return ids.get(name)


def calls(app, ids):
    """Every project route that takes an identifier, as (method, suffix template, A path, missing path, body)."""
    found = []
    for method, template, _ in sorted(set(mounted(app.state.core))):
        prefix = "/api/v2/projects/{project_id}"
        if not template.startswith(prefix + "/") or method in ("HEAD", "OPTIONS"):
            continue
        suffix = template[len(prefix):]
        names = re.findall(r"\{([^}]+)\}", suffix)
        if not names:
            continue
        real, fake, any_object = suffix, suffix, False
        for name in names:
            value = identifier_value(name, suffix, ids)
            if value is None:
                assert name in LITERAL or name == "jid", f"identifier {name} in {method} {template} has no object"
                value = missing = LITERAL.get(name, "j_000000000000")
            else:
                missing = never_issued(value)
                any_object = True
            real = real.replace("{" + name + "}", str(value), 1)
            fake = fake.replace("{" + name + "}", str(missing), 1)
        if any_object:
            body = BODIES.get((method, suffix))
            found.append((method, suffix, real, fake, body(ids) if body else {}))
    return found


def compare(client, headers, other, routes, ids):
    differ = []
    base = f"/api/v2/projects/{other}"
    for method, suffix, real, fake, body in routes:
        kwargs = {} if method in ("GET", "DELETE") else {"json": body}
        foreign = client.request(method, base + real, headers=headers, **kwargs)
        missing = client.request(method, base + fake, headers=headers, **kwargs)
        if (foreign.status_code, code_of(foreign)) != (missing.status_code, code_of(missing)):
            differ.append((method, suffix, foreign.status_code, code_of(foreign), missing.status_code,
                           code_of(missing)))
        elif foreign.status_code < 300 and any(
            str(ids[k]) in foreign.text for k in ("photo_id", "model_id", "evaluation_id", "jid", "request_id", "sheet_id")
        ):
            differ.append((method, suffix, "answer carries an identifier of the other project"))
    for method, suffix, make in BODY_IDS:
        foreign = client.request(method, base + suffix, headers=headers, json=make(ids["photo_id"]))
        missing = client.request(method, base + suffix, headers=headers, json=make(never_issued(ids["photo_id"])))
        if (foreign.status_code, code_of(foreign)) != (missing.status_code, code_of(missing)):
            differ.append((method, suffix, "body", foreign.status_code, code_of(foreign), missing.status_code,
                           code_of(missing)))
        foreign = client.request(method, base + suffix, headers=headers, json=make(ids["excluded"]))
        missing = client.request(method, base + suffix, headers=headers, json=make(never_issued(ids["excluded"])))
        if (foreign.status_code, code_of(foreign)) != (missing.status_code, code_of(missing)):
            differ.append((method, suffix, "body excluded", foreign.status_code, code_of(foreign),
                           missing.status_code, code_of(missing)))
    return differ


def test_identifiers_of_one_project_are_missing_identifiers_in_another(scoped):
    from backend.tests.test_api_v2 import wait_for_model_timings
    app, client, data = scoped
    admin = sign_in(client, "admin")
    project, ids = build_project_a(app, client, admin, data)
    other = h.create_project(client, admin, "scope-b")
    routes = calls(app, ids)
    kinds = {name for _, suffix, _, _, _ in routes for name in re.findall(r"\{([^}]+)\}", suffix)} - set(LITERAL)
    assert {"photo_id", "job_id", "model_id", "run_id", "jid", "pid", "kid", "decision_id", "delivery_id", "cls",
            "ref", "label", "snapshot_id", "evaluation_id", "request_id", "sheet_id"} <= kinds, kinds
    member_id = next(user["id"] for user in app.state.accounts.users() if user["username"] == "member")
    for target, role in ((project, None), (other, "manager")):
        preview = client.get(f"/api/v2/projects/{target}/access", headers=admin, params={"preview": "assigned"})
        changed = client.put(f"/api/v2/projects/{target}/access", headers=admin,
                             json={"mode": "assigned", "losingAccess": preview.json()["losingAccess"]})
        assert changed.is_success, changed.text
        if role:
            assert client.put(f"/api/v2/projects/{target}/access/assignment", headers=admin,
                              json={"userId": member_id, "role": role}).is_success
    # Compare the complete record, including timing, after the asynchronous measurement has settled. A first list has the
    # files of the model read behind it, and says so until that is done.
    wait_for_model_timings()
    state_of(client, admin, project)
    listed_files._reader.submit(lambda: None).result(timeout=15)
    before = state_of(client, admin, project)
    differ = compare(client, admin, other, routes, ids)
    member = sign_in(client, "member")
    assert client.get(f"/api/v2/projects/{project}", headers=member).status_code == 404
    differ += [("member",) + row for row in compare(client, member, other, routes, ids)]
    admin = sign_in(client, "admin")
    after = state_of(client, admin, project)
    changed = {path: list(difflib.unified_diff(before[path].split(", "), after[path].split(", "), lineterm="", n=1))
               for path in before if before[path] != after[path]}
    assert not differ, differ[:20]
    assert not changed, changed
    assert len(routes) >= 100, len(routes)
    print(json.dumps({"routes": len(routes), "kinds": sorted(kinds), "bodyRoutes": len(BODY_IDS)}))
