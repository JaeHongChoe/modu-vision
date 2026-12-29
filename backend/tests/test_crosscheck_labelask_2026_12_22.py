"""Independent probes for the preservation of missed-defect evidence. Synthetic images only."""
import io
import json
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.api.v2 import designation, label_requests, model_manifests, moves, routes, store, training_options
from backend.engine.getitune_detection import Detector
from backend.tests.model_fixture import write_model
from backend.tests.test_api_v2 import imported, server, wait  # noqa: F401
from backend.tests.test_api_v2_label_exchange import upload
from backend.tests.test_api_v2_prelabel import prelabel_project, submit  # noqa: F401
from backend.tests.test_label_requests import (
    act, as_user, ask, give_role, marked, missed, moved_on, one, save, team,  # noqa: F401
)


def require(condition, observed):
    assert condition, observed


def refused(reply, code="label_confirmation_required"):
    """Whether the rule under test refused. A refusal for any other reason fails here instead of passing the test."""
    if reply.status_code != 409:
        reply.raise_for_status()
        return False
    assert reply.json()["code"] == code, reply.text
    return True


def save_good_label(client, base, label):
    """Name the settings revision a person has on the screen, as choosing the good label requires."""
    return client.patch(base, json={"normalLabel": label}, headers={"If-Match": client.get(base).headers["etag"]})


def freeze(project):
    with store.transaction(project) as state:
        for photo in state["photos"].values():
            photo["split"] = "test"
        state["jobs"]["model"]["manifestDigest"] = model_manifests.freeze(project, state, {})


@pytest.fixture
def evaluate(monkeypatch):
    # Keep selection, input freezing, history, deltas and policy reconciliation real.
    # Only the model lookup and the expensive inference step are stand-ins.
    monkeypatch.setattr(routes, "_model", lambda req, project, mid, **kw: store.job_entry(project, mid))
    monkeypatch.setattr(training_options, "_score", lambda *args, **kw: dict(models=[None]))

    def run(project):
        from backend.api.v2.errors import ApiV2Error
        from backend.engine import model_files

        request = SimpleNamespace(headers={}, state=SimpleNamespace())
        root = Path(project["models_dir"]) / "model"
        if project["task"] in ("detection", "segmentation") and model_files.digests(root) == {}:
            # The stand-in has its input record only. A refused attempt must not enter its history.
            before = store.job_entry(project, "model")
            with pytest.raises(ApiV2Error) as refused:
                routes._reevaluate(request, project, "model")
            assert (refused.value.status, refused.value.code) == (409, "evaluation_files_changed")
            assert store.job_entry(project, "model") == before
            write_model(root, project["task"])
        report = routes._reevaluate(request, project, "model")
        return report, model_manifests.read(project, report["manifestDigest"])["state"]
    return run


def request_change(client, base, photo, kind="label"):
    proposal = {"kind": kind}
    if kind == "label":
        proposal["label"] = "OK"
    reply = ask(client, base, photo, proposal)
    reply.raise_for_status()
    return reply.json()["items"][0]


def colleague(app, client, request):
    name, = [u["username"] for u in app.state.accounts.users() if u["username"] != request["requestedBy"]]
    as_user(client, name)
    return name


def coco(client, base):
    response = client.get(base + "/label-exports/coco")
    response.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        return json.loads(archive.read("annotations.json"))


def relabel(client, base, photo, value):
    return client.patch(f"{base}/photos/{photo['id']}", json=dict(revision=photo["revision"], label=value))


def rename(client, base, old, new):
    return client.patch(base + "/labels", params={"label": old}, json={"name": new})


def test_role_does_not_turn_a_pending_defect_good(missed, evaluate):
    _, client, _, base, project, photo = missed
    freeze(project)
    request_change(client, base, photo)
    response = save_good_label(client, base, "NG")
    if refused(response, "good_label_waiting"):
        return
    report, state = evaluate(project)
    row = state["photos"][photo["id"]]
    require(not label_requests.is_good(project, state, row), (state["normal_label"], report["labelChanges"]))


@pytest.mark.parametrize("change", ["reuse", "switch", "sorting"])
def test_recorded_miss_survives_class_changes(missed, change):
    _, client, _, base, project, photo = missed
    freeze(project)
    target = "양품"
    if change == "reuse":
        rename(client, base, "OK", target).raise_for_status()
        assert client.get(base + "/label-requests/photo/" + photo["id"]).json()["missed"]
        response = client.post(base + "/labels", json={"name": "OK"})
    elif change == "switch":
        client.post(base + "/labels", json={"name": target}).raise_for_status()
        response = save_good_label(client, base, target)
    else:
        save_good_label(client, base, None).raise_for_status()
        target = "OK"
        response = relabel(client, base, photo, target)
    if refused(response, "label_name_used" if change == "reuse" else "label_confirmation_required"):
        return
    if change == "sorting":
        reply = save_good_label(client, base, target)
    else:
        reply = relabel(client, base, photo, target)
    refused(reply)
    state = store.read_state(project)
    row = state["photos"][photo["id"]]
    require(not label_requests.is_good(project, state, row), (row["label"], store.normal_names(state)))


@pytest.mark.parametrize("mode", ["clear", "bulk-clear", "exclude", "delete", "bulk-delete"])
def test_miss_stays_in_the_denominator(missed, evaluate, mode):
    _, client, project_id, base, project, photo = missed
    imported(client, project_id, per_label=2, offset=200)
    freeze(project)
    request_change(client, base, photo)
    pid = photo["id"]
    body = {"ids": [pid]}
    if mode == "clear":
        reply = relabel(client, base, photo, None)
    elif mode == "bulk-clear":
        reply = client.post(base + "/photos/move", json=dict(body, revisions={pid: photo["revision"]}, label=None))
    elif mode == "delete":
        reply = client.delete(base + "/photos/" + pid)
    else:
        reply = client.post(base + "/photos/" + mode.removeprefix("bulk-"), json=body)
    refused(reply, "label_request_open" if mode.endswith("clear") else "label_confirmation_required")
    report, state = evaluate(project)
    assert model_manifests.model_state(project, "model")["photos"][pid]["label"] == "NG"
    require(state["photos"].get(pid, {}).get("label") == "NG",
            (report["originalTotal"], report["evaluated"], report["exclusions"].get(pid),
             report["rankingAllowed"], report["labelChanges"]))


@pytest.mark.parametrize("mode", ["upload", "exchange"])
def test_reimport_preserves_miss_by_content(missed, mode):
    _, client, project_id, base, project, photo = missed
    freeze(project)
    old = store.read_state(project)["photos"][photo["id"]]
    image = store.photo_path(project, old).read_bytes()
    removed = client.delete(base + "/photos/" + photo["id"])
    if refused(removed):
        return
    if mode == "upload":
        reply = client.post(base + "/imports", files={"files": ("copy.png", image)}, data={"label": "OK"})
        if refused(reply):
            return
        assert wait(client, project_id, reply.json()["id"])["state"] == "done"
    else:
        options = dict(format="folders", reviewed=True, duplicatePolicy="add")
        preview = upload(client, project_id, [("OK/copy.png", image)], **options)
        if refused(preview):
            return
        reply = client.post(base + "/label-imports/apply",
                            json=dict(options, previewToken=preview.json()["preview"]["previewToken"]))
        if refused(reply):
            return
    same = [p for p in store.read_state(project)["photos"].values() if p["sha256"] == old["sha256"]]
    require(not any(p["label"] == "OK" for p in same), [p["label"] for p in same])


def test_second_cutoff_does_not_erase_the_first_miss(team):
    app, client = team
    _, base, project, pid = marked(app, client, "detection")
    with store.transaction(project) as state:
        state["jobs"]["model"]["frozenResults"] = dict(mistakes=[])
    root = Path(project["models_dir"]) / "model"
    write_model(root, "detection", classes=["NG"])
    photo = state["photos"][pid]
    row = [str(store.photo_path(project, photo)), [[10, 10, 50, 30, 0]], "val", pid, photo["name"]]
    (root / "getitune-input.json").write_text(json.dumps(dict(rows=[row])), encoding="utf-8")
    detector = object.__new__(Detector)
    detector.root, detector.project, detector.meta = root, project, dict(confidence=.5)
    detector.evaluate = lambda cutoff: dict(
        confidenceThreshold=cutoff, inclusiveCutoff=True, defaultThreshold=.5, countsComplete=True,
        truncatedPhotos=0, totalPhotos=1, defectivePhotos=1, photosWithMatchedDefect=int(cutoff <= .8),
        validationScores=[[True, .8, None]], perClass={"NG": dict(found=int(cutoff <= .8), missed=int(cutoff > .8))},
        mistakes=[dict(photoId=pid, missed=[dict(cls="NG", x=10, y=10, w=40, h=20)])] if cutoff > .8 else [])
    Detector.saved_evaluation(detector, .9)
    assert label_requests.missed_in_evaluations(project, store.read_state(project), [pid])
    Detector.saved_evaluation(detector, .7)
    reply = save(client, base, "detection", pid, one(client, base, pid)["revision"], False)
    refused(reply)
    require(not label_requests.is_good(project, {}, store.read_state(project)["photos"][pid]), reply.status_code)


def test_saved_comparison_is_also_evidence(missed, monkeypatch):
    _, client, _, base, project, photo = missed
    freeze(project)
    pid = photo["id"]
    with store.transaction(project) as state:
        state["jobs"]["model"].pop("frozenResults")
        store.add_job(state, "later", "training", last_state="done",
                      manifestDigest=state["jobs"]["model"]["manifestDigest"])
    monkeypatch.setattr(routes, "_model", lambda *args: {})

    def scores(request, project, models, split, state, **kw):
        calls = [dict(photoId=key, missed=key == pid, prediction="OK" if key == pid else row["label"],
                      modelVerdict="OK" if key == pid or row["label"] == "OK" else "NG")
                 for key, row in state["photos"].items()]
        return dict(split=split, models=[dict(modelId=models[0], missed=1, wrong=1, total=len(calls), photos=calls)])

    monkeypatch.setattr(training_options, "_score", scores)
    result = training_options.compare(None, project, ["model", "later"])
    assert result["models"][0]["missed"] == 1 and store.job_entry(project, "model")["comparisonScores"]
    reply = relabel(client, base, photo, "OK")
    refused(reply)
    require(one(client, base, pid)["label"] == "NG", reply.status_code)


@pytest.mark.parametrize("task", ["detection", "segmentation"])
def test_empty_draft_preserves_evaluation_truth(team, evaluate, task):
    app, client = team
    _, base, project, pid = marked(app, client, task)
    freeze(project)
    photo = one(client, base, pid)
    reply = save(client, base, task, pid, photo["revision"], False, reviewed=False)
    refused(reply)
    report, state = evaluate(project)
    require(pid in state["photos"], report["exclusions"])


def move_mark(client, base, pid, task, revision):
    url = base + "/photos/" + pid
    if task == "detection":
        return client.put(url + "/annotation", json=dict(revision=revision, reviewed=True, boxes=[
            dict(id="b", cls="scratch", x=110, y=10, w=40, h=20)]))
    return client.put(url + "/mask", json=dict(revision=revision, reviewed=True, base="empty", strokes=[
        dict(kind="polygon", cls="scratch", points=[[110, 10], [150, 10], [150, 40]])]))


@pytest.mark.parametrize("task", ["detection", "segmentation"])
@pytest.mark.parametrize("consumer", ["direct", "evaluation", "export", "training"])
def test_missed_region_remains_until_agreement(team, evaluate, task, consumer):
    app, client = team
    _, base, project, pid = marked(app, client, task)
    freeze(project)
    photo = one(client, base, pid)
    original = coco(client, base)["annotations"][0]["bbox"]
    assert original[0] == 10
    if consumer != "direct":
        request = request_change(client, base, photo, "revise")
        colleague(app, client, request)
        act(client, base, "correction/" + request["id"], "claim").raise_for_status()
    reply = move_mark(client, base, pid, task, photo["revision"])
    if refused(reply):
        return
    if consumer != "direct":
        assert client.get(base + "/label-requests/" + request["id"]).json()["state"] == "open"
    if consumer in ("direct", "export"):
        observed = coco(client, base)["annotations"][0]["bbox"]
        require(observed == original, (original, observed))
    else:
        if consumer == "evaluation":
            report, state = evaluate(project)
            assert report["labelChanges"]["openRequests"] == 1
        else:
            digest = model_manifests.freeze(project, store.read_state(project), {})
            state = model_manifests.read(project, digest)["state"]
        old = model_manifests.model_state(project, "model")["photos"][pid]
        require(model_manifests.truth(old) == model_manifests.truth(state["photos"][pid]), consumer)


def test_rename_after_agreement_preserves_both_people(missed, evaluate):
    app, client, _, base, project, photo = missed
    freeze(project)
    request = request_change(client, base, photo)
    reviewer = colleague(app, client, request)
    item = "correction/" + request["id"]
    for action in ("claim", "agree"):
        act(client, base, item, action, note="확대해 보니 반사광입니다.").raise_for_status()
    assert one(client, base, photo["id"])["label"] == "OK"
    as_user(client, request["requestedBy"])
    rename(client, base, "OK", "양품").raise_for_status()
    report, _ = evaluate(project)
    changes = report["labelChanges"]
    assert changes["toGood"] == 1
    require(dict(changedBy=request["requestedBy"], confirmedBy=reviewer, count=1) in changes["people"],
            changes["people"])


def test_outdated_request_is_not_in_open_page(missed):
    _, client, _, base, project, photo = missed
    request_change(client, base, photo)
    client.post(base + "/labels", json={"name": "흠집"}).raise_for_status()
    assert relabel(client, base, photo, "흠집").json()["code"] == "label_request_open"
    moved_on(project, photo["id"])
    pending = client.get(base + "/label-requests?state=open").json()
    closed = client.get(base + "/label-requests?state=decided").json()
    assert pending["totals"]["outdated"] == 1
    require(pending["total"] == 0 and not pending["items"] and closed["total"] == 1,
            (pending["total"], pending["totals"], closed["total"]))


def test_restored_and_confirmed_is_accounted_for(missed, evaluate):
    app, client, _, base, project, photo = missed
    freeze(project)
    pid = photo["id"]
    reply = client.post(base + "/photos/exclude", json={"ids": [pid]})
    if refused(reply):
        return
    previous, _ = evaluate(project)
    # Ruling of 2026-12-22: a recorded miss that one person excluded stays in the denominator, as a defect.
    assert previous["excluded"] == 0 and previous["evaluated"] == 8
    assert previous["recordedMisses"]["photos"] == [dict(id=pid, name=photo["name"], reason="removed", unreadable=False)]
    client.post(base + "/photos/restore", json={"ids": [pid]}).raise_for_status()
    request = request_change(client, base, one(client, base, pid))
    reviewer = colleague(app, client, request)
    for action in ("claim", "agree"):
        act(client, base, "correction/" + request["id"], action, note="확대해 보니 반사광입니다.").raise_for_status()
    report, state = evaluate(project)
    assert state["photos"][pid]["label"] == "OK" and report["evaluated"] == 8
    changes = report["labelChanges"]
    require(changes["toGood"] == 1 and any(p["confirmedBy"] == reviewer for p in changes["people"]), changes)


def test_original_survives_request_split_change_restore_and_export(missed, evaluate):
    from backend.team_restore import rebind_db
    _, client, _, base, project, photo = missed
    freeze(project)
    pid = photo["id"]
    original = model_manifests.model_state(project, "model")["photos"][pid]
    request = request_change(client, base, photo)
    catalogue, = Path(project["project_dir"]).rglob("catalog.sqlite")
    rebind_db(catalogue, "synthetic-before", "synthetic-after")
    with store.transaction(project) as state:
        state["photos"][pid]["split"] = "train"
    assert client.get(base + "/label-requests/" + request["id"]).json()["originalRecord"]["label"] == "NG"
    report, state = evaluate(project)
    assert report["labelChanges"]["changed"] == 0 and report["labelChanges"]["openRequests"] == 1
    assert state["photos"][pid]["split"] == "test" and state["photos"][pid]["label"] == "NG"
    assert model_manifests.model_state(project, "model")["photos"][pid] == original
    assert designation.stored_pass_facts(project, store.read_state(project), "model") is None
    archive = coco(client, base)
    image, = [p for p in archive["images"] if p["photoId"] == pid]
    assert archive["categories"][image["classId"]]["name"] == "NG"


def test_prelabel_empty_confirmation_refused(prelabel_project):
    client, project_id, base, project, mid, _, empty, _, _ = prelabel_project
    pid = empty["id"]
    assert wait(client, project_id, submit(client, base, modelId=mid))["state"] == "done"
    job = submit(client, base, modelId=mid, budget=3, photoIds=[pid])
    assert wait(client, project_id, job)["state"] == "done"
    with store.transaction(project) as state:
        state["jobs"][mid]["frozenResults"] = dict(mistakes=[dict(photoId=pid, missed=[dict(x=1)])])
    reply = client.post(f"{base}/photos/{pid}/prelabel/{job}/review",
                        json=dict(action="confirm", operationId="confirm", revision=0, photoVersion=empty["photoVersion"]))
    assert reply.status_code == 409 and reply.json()["code"] == "label_confirmation_required"
    assert not store.read_state(project)["photos"][pid]["reviewed"]


@pytest.mark.parametrize("role", ["manager", "labeller", "inspector", "viewer", "team"])
def test_published_project_role_contract(missed, role):
    app, client, _, base, _, photo = missed
    if role == "team":
        client.put(base + "/access", json=dict(mode="team", defaultRole="team")).raise_for_status()
    give_role(app, client, base, None if role == "team" else role)
    request = request_change(client, base, photo)
    colleague(app, client, request)
    assert client.get(base).json()["access"]["role"] == role
    url = base + "/label-requests"
    for path in ("", "/" + request["id"], "/photo/" + photo["id"]):
        assert client.get(url + path).status_code == 200
    other = next(p for p in client.get(base + "/photos").json()["items"] if p["label"] == "OK")
    reply = ask(client, base, other, dict(kind="label", label="NG"))
    assert reply.status_code == (403 if role == "viewer" else 201)
    withdrawn = client.post(url + "/" + request["id"] + "/withdraw", json={})
    assert withdrawn.status_code == (200 if role == "manager" else 403)
    if role != "manager":
        queue = client.get(base + "/review")
        if role == "viewer":
            assert queue.status_code == 200 and not queue.json()["items"]
        else:
            rows = [r for r in queue.json()["items"] if r["kind"] == "correction"]
            assert bool(rows) == (role in ("labeller", "team"))
            if rows:
                assert rows[0]["reason"] == request["reason"] and rows[0]["correction"]["missed"]


def test_legacy_defect_to_good_is_not_a_cosmetic_rename(missed, evaluate):
    _, _, _, _, project, photo = missed
    freeze(project)
    pid = photo["id"]
    # Model the earlier catalogue, in which provenance was not recorded.
    with store.project_lock(project), moves.journaled(project), store.transaction(project) as state:
        store.move_photo(project, state, pid, "OK")
        row = state["photos"][pid]
        assert row.get("reviewedBy") is None and row.get("reviewedAt") is None
    designation.migrate(project)
    report, state = evaluate(project)
    # Ruling of 2026-12-22: the change is counted, but the recorded miss stays a defect until two people settle it.
    assert state["photos"][pid]["label"] == "NG" and state["photos"][pid]["recordedMiss"]["reason"] == "good"
    changes = report["labelChanges"]
    require(changes["changed"] == changes["toGood"] == 1 and changes["renamed"] == 0, changes)


def test_upgrade_and_reopen_preserve_request_and_original(missed):
    app, client, _, base, project, photo = missed
    request = request_change(client, base, photo)
    url = base + "/label-requests/" + request["id"]
    original = client.get(url).json()["originalRecord"]
    for _ in range(2):
        designation.migrate_all(app.state.core)
        current = client.get(url).json()
        assert current["state"] == "open" and current["originalRecord"] == original
        assert one(client, base, photo["id"])["label"] == "NG"
    colleague(app, client, request)
    item = "correction/" + request["id"]
    for action in ("claim", "agree"):
        act(client, base, item, action, note="확대해 보니 반사광입니다.").raise_for_status()
    assert client.get(url).json()["originalRecord"] == original
    assert one(client, base, photo["id"])["label"] == "OK"


def test_model_switch_and_stale_claim_do_not_authorize_edits(missed):
    app, client, _, base, project, photo = missed
    with store.transaction(project) as state:
        store.add_job(state, "later", "training", last_state="done", frozenResults={"mistakes": []})
        state["activeModelId"] = "later"
    assert relabel(client, base, photo, "OK").json()["code"] == "label_confirmation_required"
    request = request_change(client, base, photo)
    colleague(app, client, request)
    item = "correction/" + request["id"]
    act(client, base, item, "claim").raise_for_status()
    assert relabel(client, base, photo, "찍힘").json()["code"] == "label_request_open"
    moved_on(project, photo["id"])
    outdated = act(client, base, item, "agree")
    assert (outdated.status_code, outdated.json()["code"]) in ((404, "not_found"), (409, "label_request_outdated"))
    assert one(client, base, photo["id"])["label"] == "NG"


def test_project_scoped_lists_do_not_mix_requests(missed):
    _, client, _, base, _, photo = missed
    request_change(client, base, photo)
    second = client.post("/api/v2/projects", json={"name": "두 번째", "task": "classification"})
    second.raise_for_status()
    other = "/api/v2/projects/" + second.json()["id"]
    assert client.get(other + "/label-requests").json()["total"] == 0
    assert client.get(base + "/label-requests").json()["total"] == 1


def test_alias_rename_alone_keeps_the_historical_miss(missed):
    _, client, _, base, _, photo = missed
    rename(client, base, "OK", "양품").raise_for_status()
    assert client.get(base + "/label-requests/photo/" + photo["id"]).json()["missed"]
    assert relabel(client, base, photo, "양품").json()["code"] == "label_confirmation_required"
    assert rename(client, base, "NG", "양품").json()["code"] == "label_exists"
    assert client.delete(base + "/labels", params={"label": "NG"}).json()["code"] == "label_not_empty"


def test_reindex_preserves_missed_content(missed):
    _, client, _, base, project, photo = missed
    freeze(project)
    state = store.read_state(project)
    old = state["photos"][photo["id"]]
    good = next(p for p in state["photos"].values() if p["label"] == "OK")
    source = store.photo_path(project, old)
    destination = store.photo_path(project, good).with_name("relocated.png")
    source.rename(destination)
    preview = client.post(base + "/photos/reindex-preview")
    if refused(preview):  # Before anything is planned.
        assert preview.json()["details"]["photoIds"]
        assert store.read_state(project)["photos"][photo["id"]]["label"] == "NG"
        return
    response = client.post(base + "/photos/reindex", headers={"X-Modu-Photo-Revision": preview.json()["revision"]})
    if refused(response):
        return
    same = [p for p in store.read_state(project)["photos"].values() if p["sha256"] == old["sha256"]]
    require(not any(p["label"] == "OK" for p in same), [p["label"] for p in same])


def test_duplicate_request_and_withdrawn_request_are_not_decisions(missed):
    app, client, _, base, _, photo = missed
    first = request_change(client, base, photo)
    colleague(app, client, first)
    assert ask(client, base, photo, dict(kind="label", label="OK")).json()["code"] == "label_request_open"
    as_user(client, first["requestedBy"])
    client.post(base + "/label-requests/" + first["id"] + "/withdraw", json={}).raise_for_status()
    second = request_change(client, base, photo)
    assert first["id"] != second["id"]
    colleague(app, client, second)
    assert act(client, base, "correction/" + first["id"], "claim").status_code == 404
    assert one(client, base, photo["id"])["label"] == "NG"


def test_exchange_cannot_attach_over_confirmed_defect(team):
    from backend.tests.test_v2_label_import_matching import coco as box_file

    app, client = team
    project_id, base, project, pid = marked(app, client, "detection")
    before = store.read_state(project)["photos"][pid]
    photo = store.photo_path(project, before).read_bytes()
    entries = [("part.png", photo), ("labels.json", box_file(["part.png"], size=(200, 100)))]
    reply = upload(client, project_id, entries, format="coco", reviewed=True, duplicatePolicy="attach")
    # The matched photo has a finished label: the preview keeps it, and there is nothing to import.
    assert reply.status_code == 200, reply.text
    preview = reply.json()["preview"]
    assert (preview["attachedPhotos"], preview["newPhotos"], preview["keptConfirmed"]) == (0, 0, ["part.png"])
    applied = upload(client, project_id, entries, format="coco", reviewed=True, duplicatePolicy="attach",
                     previewToken=preview["previewToken"])
    assert refused(applied, "duplicates_only")
    assert store.read_state(project)["photos"][pid] == before


def test_history_can_fetch_the_501st_record_by_offset(missed):
    _, client, _, base, project, photo = missed
    record = request_change(client, base, photo)
    url = base + "/label-requests"
    detail = client.get(url + "/" + record["id"]).json()
    with store.transaction(project) as state:
        original = state["labelRequests"][record["id"]]
        for index in range(500):
            key = f"prior{index:03}"
            row = dict(original, id=key, originalRecord=detail["originalRecord"])
            label_requests.close(row, "withdrawn", record["requestedBy"])
            state["labelRequests"][key] = row
    first = client.get(url, params=dict(limit=500)).json()
    last = client.get(url, params=dict(limit=500, offset=500)).json()
    assert first["total"] == last["total"] == 501
    assert len(first["items"]) == 500 and len(last["items"]) == 1
    assert len({r["id"] for r in first["items"] + last["items"]}) == 501
