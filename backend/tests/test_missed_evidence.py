"""A recorded miss is evidence: nothing one person does removes it, and two people who agree end it."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.api.v2 import (
    automatic_training, enhancement_audit, label_requests, missed_evidence, model_manifests, store, training_options,
)
from backend.main import older_editor_write
from backend.tests.test_api_v2 import create, imported, photos, server, train, wait  # noqa: F401
from backend.tests.test_crosscheck_labelask_2026_12_22 import (
    colleague, evaluate, freeze, relabel, rename, request_change,  # noqa: F401
)
from backend.tests.test_crosscheck_verdict import goodbad, project_of
from backend.tests.model_fixture import write_model
from backend.tests.test_label_quality import photo_bytes
from backend.tests.test_label_requests import (  # noqa: F401
    act, as_user, ask, marked, missed, one, record_miss, save, team,
)
from backend.tests.test_team_server import login

SCORE = training_options._score  # the fixture ``evaluate`` replaces it


def confirm(app, client, base, request):
    reviewer = colleague(app, client, request)
    for action in ("claim", "agree"):
        act(client, base, "correction/" + request["id"], action, note="확대해 보니 반사광입니다.").raise_for_status()
    as_user(client, request["requestedBy"])
    return reviewer


def record_of(project, photo_id):
    state = store.read_state(project)
    return missed_evidence.load(project, state).of(photo_id, state["photos"].get(photo_id))


def test_the_record_refuses_changes_and_deletions(missed):
    _, _, _, _, project, photo = missed
    catalogue, = Path(project["project_dir"]).rglob("catalog.sqlite")
    with closing(sqlite3.connect(catalogue)) as db:
        assert db.execute("SELECT photo, model FROM missed_defects").fetchall() == [(photo["id"], "model")]
        for statement in ("DELETE FROM missed_defects", "UPDATE missed_defects SET sha256=NULL",
                          "DELETE FROM missed_truths", "UPDATE missed_truths SET body='{}'"):
            with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                db.execute(statement)


def test_each_missing_part_of_the_record_is_put_back_by_itself(missed):
    _, _, _, _, project, photo = missed
    before = record_of(project, photo["id"]).last
    with closing(sqlite3.connect(store.v2_dir(project) / "catalog.sqlite")) as db:
        db.execute("DROP TRIGGER missed_defects_delete")
        db.execute("DROP TABLE missed_scans")
        db.commit()
    missed_evidence.refresh(project)
    assert record_of(project, photo["id"]).last["truth"] == before["truth"]
    with closing(sqlite3.connect(store.v2_dir(project) / "catalog.sqlite")) as db:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db.execute("DELETE FROM missed_defects")


def test_results_written_without_naming_the_task_are_read_the_next_time(missed):
    _, _, _, _, project, photo = missed
    other = next(p for p, row in store.read_state(project)["photos"].items() if row["label"] == "NG" and p != photo["id"])
    assert record_of(project, other) is None
    bare = {key: value for key, value in project.items() if key != "task"}
    with store.edit_job(bare, "model") as entry:
        entry["frozenResults"]["mistakes"].append(
            dict(photo=dict(id=other), photoId=other, truth="NG", prediction="OK"))
    assert record_of(project, other).last["model"] == "model"


def test_misses_left_out_of_an_older_training_are_unknown_and_not_zero(missed):
    _, client, _, base, project, _ = missed
    model = "job_older"
    folder = Path(project["models_dir"]) / model
    folder.mkdir(parents=True)
    (folder / "model_meta.json").write_text(json.dumps(dict(classes=["OK", "NG"])), encoding="utf-8")
    with store.transaction(project) as state:
        store.add_job(state, model, "training", last_state="done")
    listed = lambda: next(m for m in client.get(base + "/models").json()["items"] if m["id"] == model)
    assert listed()["recordedMissesLeftOut"] is None
    with store.edit_job(project, model) as entry:
        entry["recordedMissesLeftOut"] = 0
    assert listed()["recordedMissesLeftOut"] == 0


def test_the_record_outlives_the_model_that_missed(missed):
    _, client, _, base, project, photo = missed
    with store.transaction(project) as state:
        state["jobs"]["model"].pop("frozenResults")
        store.add_job(state, "other", "training", last_state="done")
        state["jobs"].pop("model")
    assert relabel(client, base, photo, "OK").json()["code"] == "label_confirmation_required"


def test_two_people_end_the_record_and_a_new_copy_arrives_as_labelled(missed):
    app, client, project_id, base, project, photo = missed
    freeze(project)
    image = store.photo_path(project, store.read_state(project)["photos"][photo["id"]]).read_bytes()
    confirm(app, client, base, request_change(client, base, photo))
    assert record_of(project, photo["id"]) is None
    client.delete(base + "/photos/" + photo["id"]).raise_for_status()
    reply = client.post(base + "/imports", files={"files": ("copy.png", image)}, data={"label": "OK"})
    reply.raise_for_status()
    job = wait(client, project_id, reply.json()["id"])
    assert job["import"]["added"] == 1 and job["import"]["recordedDefects"] == 0
    added, = [p for p in photos(client, project_id)["items"] if p["name"] == "copy.png"]
    assert added["label"] == "OK"


def test_a_copy_of_a_recorded_miss_is_imported_as_the_defect_and_counted(missed):
    _, client, project_id, base, project, photo = missed
    image = store.photo_path(project, store.read_state(project)["photos"][photo["id"]]).read_bytes()
    client.delete(base + "/photos/" + photo["id"]).raise_for_status()
    reply = client.post(base + "/imports", files={"files": ("copy.png", image)}, data={"label": "OK"})
    reply.raise_for_status()
    job = wait(client, project_id, reply.json()["id"])
    assert job["import"]["recordedDefects"] == 1
    added, = [p for p in photos(client, project_id)["items"] if p["name"] == "copy.png"]
    assert added["label"] == "NG"


def test_a_miss_found_after_the_agreement_opens_the_record_again(missed):
    app, client, _, base, project, photo = missed
    confirm(app, client, base, request_change(client, base, photo))
    # A later evaluation of the same agreed label does not count as new evidence. A newly reviewed defect does.
    record_miss(project, photo["id"])
    assert record_of(project, photo["id"]) is None
    relabel(client, base, one(client, base, photo["id"]), "NG").raise_for_status()
    with store.transaction(project) as state:
        store.add_job(state, "next", "training", last_state="done")
        state["jobs"]["next"]["manifestDigest"] = model_manifests.freeze(project, state, {})
        state["jobs"]["next"]["frozenResults"] = dict(
            mistakes=[dict(photo=dict(id=photo["id"]), truth="NG", prediction="OK")])
    assert record_of(project, photo["id"]).last["model"] == "next"


def test_a_good_label_changed_before_the_record_existed_can_be_confirmed_by_two(missed, evaluate):  # noqa: F811
    app, client, _, base, project, photo = missed
    freeze(project)
    with store.transaction(project) as state:
        state["photos"][photo["id"]]["label"] = "OK"
    _, state = evaluate(project)
    assert state["photos"][photo["id"]]["label"] == "NG"
    current = one(client, base, photo["id"])
    assert dict(kind="label", label="OK") in client.get(base + "/label-requests/photo/" + photo["id"]).json()["proposals"]
    confirm(app, client, base, request_change(client, base, current))
    report, state = evaluate(project)
    assert state["photos"][photo["id"]]["label"] == "OK" and report["recordedMisses"]["total"] == 0


def test_the_label_of_a_recorded_miss_cannot_be_deleted(missed):
    app, client, _, base, project, photo = missed
    rows = [p for p in client.get(base + "/photos", params={"limit": 200}).json()["items"] if p["label"] == "NG"]
    client.post(base + "/labels", json={"name": "흠집"}).raise_for_status()
    for row in rows:
        relabel(client, base, row, "흠집").raise_for_status()
    refused = client.delete(base + "/labels", params={"label": "NG"})
    assert refused.status_code == 409 and refused.json()["code"] == "label_in_record"
    confirm(app, client, base, request_change(client, base, one(client, base, photo["id"])))
    client.delete(base + "/labels", params={"label": "NG"}).raise_for_status()


def test_a_deleted_miss_is_held_out_of_the_next_training_and_still_counted(missed):
    _, client, _, base, project, photo = missed
    freeze(project)
    client.delete(base + "/photos/" + photo["id"]).raise_for_status()
    state = store.read_state(project)
    kept = missed_evidence.left_out(project, state)
    row = kept[photo["id"]]
    assert row["label"] == "NG" and row["split"] == "test" and row["recordedMiss"]["reason"] == "removed"
    digest = model_manifests.freeze(project, dict(state, photos={**state["photos"], **kept}), {})
    root = model_manifests.directory(project, digest)
    files = [p for p in (root / "photos").rglob("*.png")]
    assert len(files) == len(state["photos"]) == 7
    frozen = model_manifests.read(project, digest)["state"]["photos"]
    assert missed_evidence.flag(frozen[photo["id"]], "carried")
    rows = automatic_training.evaluation_rows(project, dict(manifestDigest=digest, frozenSource=str(root / "photos")))
    assert len(rows) == 7
    # The held-out photo is not reported as an edit made after the training.
    with store.transaction(project) as fresh:
        store.add_job(fresh, "next", "training", last_state="done", manifestDigest=digest)
    change = next(c for c in model_manifests.changes(project, store.read_state(project), "next") if c["modelId"] == "next")
    assert change["removed"] == []


def test_a_real_training_holds_out_the_misses_it_may_not_learn_as_good_or_cannot_find(server):
    app, api = server
    pid, base, project = goodbad(app, api, "빠진 놓친 불량", designated=False)
    imported(api, pid, per_label=16)
    first = train(api, pid)["modelId"]
    gone, renamed = [p for p, row in store.read_state(project)["photos"].items() if row["label"] == "NG"][:2]
    with store.edit_job(project, first) as entry:
        entry["comparisonScores"] = dict(entry.get("comparisonScores") or {}, seeded=dict(models=[dict(photos=[
            dict(photoId=photo, missed=True) for photo in (gone, renamed)])]))
    api.delete(base + "/photos/" + gone).raise_for_status()

    def trained_without():
        second = train(api, pid)["modelId"]
        entry = store.job_entry(project, second)
        frozen = model_manifests.read(project, entry["manifestDigest"])["state"]["photos"]
        assert api.get(base + "/models/" + second + "/results").status_code == 200
        listed = next(m for m in api.get(base + "/models").json()["items"] if m["id"] == second)
        carried = {p for p, row in frozen.items() if missed_evidence.flag(row, "carried")}
        assert listed["recordedMissesLeftOut"] == len(carried) and not carried & set(entry["photos"].values())
        return carried

    assert trained_without() == {gone}
    # The defect class takes the good role: its other photos are learned as good, the recorded one is not.
    with store.transaction(project) as state:
        store.set_normal_label(state, "NG")
    assert trained_without() >= {gone, renamed}  # and whatever the short trainings themselves missed


def test_a_miss_leaves_the_split_a_model_was_trained_on_unchanged(missed):
    """Neither the mark nor a held-out photo in the input record makes the model's own result look outdated."""
    _, client, _, base, project, photo = missed
    with store.transaction(project) as state:
        for row in state["photos"].values():
            row["split"] = "test"
            row.pop("revision", None)
    state = store.read_state(project)
    counted = missed_evidence.overlay(project, state)
    assert counted["photos"][photo["id"]]["recordedMiss"]["reason"] is None
    trained = training_options.split_digest(state)
    assert training_options.split_digest(counted) == trained
    client.delete(base + "/photos/" + next(p for p in state["photos"] if p != photo["id"])).raise_for_status()
    client.delete(base + "/photos/" + photo["id"]).raise_for_status()
    rest = store.read_state(project)
    kept = missed_evidence.left_out(project, rest)
    assert set(kept) == {photo["id"]}
    frozen = dict(rest, photos={**rest["photos"], **kept})
    assert training_options.split_digest(frozen) == training_options.split_digest(rest) != trained


def test_a_recorded_miss_whose_class_became_good_is_not_learned_as_good(missed):
    _, client, _, base, project, photo = missed
    freeze(project)
    with store.transaction(project) as state:
        store.set_normal_label(state, "NG")
    state = missed_evidence.overlay(project, store.read_state(project))
    assert state["photos"][photo["id"]]["recordedMiss"]["reason"] == "good"
    used = missed_evidence.trainable(project, state)
    assert set(state["photos"]) - set(used["photos"]) == {photo["id"]}
    kept = missed_evidence.left_out(project, used)
    assert set(kept) == {photo["id"]} and kept[photo["id"]]["split"] == "test"
    assert missed_evidence.flag(kept[photo["id"]], "carried")


def test_the_enhancement_comparison_counts_a_recorded_miss_as_a_defect(missed, monkeypatch):
    _, client, _, _, project, photo = missed
    with store.transaction(project) as state:
        for label in ("OK", "NG"):
            rows = [p for p in state["photos"].values() if p["label"] == label]
            for index, row in enumerate(rows):
                row["split"] = "val" if index % 2 else "test"
        state["photos"][photo["id"]]["split"] = "test"
    runtime = SimpleNamespace(metadata={"classes": ["OK", "NG"]})
    monkeypatch.setattr(enhancement_audit, "runtime_pair", lambda *_: (runtime, runtime))

    def cohort():
        # The model was trained on exactly the present photos.
        state = missed_evidence.overlay(project, store.read_state(project))
        digest = training_options.split_digest(missed_evidence.trainable(project, state))
        with store.edit_job(project, "model") as entry:
            entry["splitDigest"] = digest
        rows = enhancement_audit.cohort(project, "model", store.read_state(project))[3]
        return {pid: defective for pid, _, defective in rows["test"]}

    assert cohort()[photo["id"]] is True
    with store.transaction(project) as state:
        store.set_normal_label(state, "NG")
    rows = cohort()
    others = [pid for pid, p in store.read_state(project)["photos"].items()
              if p["label"] == "NG" and p["split"] == "test" and pid != photo["id"]]
    assert rows[photo["id"]] is True and others and not any(rows[pid] for pid in others)


def test_a_recorded_miss_without_its_picture_counts_as_a_miss(missed, evaluate, monkeypatch):  # noqa: F811
    _, client, _, base, project, photo = missed
    freeze(project)
    sha = store.read_state(project)["photos"][photo["id"]]["sha256"]
    client.delete(base + "/photos/" + photo["id"]).raise_for_status()
    model_manifests.object_path(project, sha).unlink()
    report, state = evaluate(project)
    assert report["excluded"] == 0 and report["recordedMisses"]["unreadable"] == 1
    assert report["recordedMisses"]["photos"] == [
        dict(id=photo["id"], name=photo["name"], reason="removed", unreadable=True)]
    # The real scoring loop, without a model that can be loaded: every picture answered as the truth says.
    state = dict(state, jobs=store.read_state(project)["jobs"])
    only = dict(state, photos={photo["id"]: state["photos"][photo["id"]]})
    from backend.api.v2 import routes
    monkeypatch.setattr(training_options, "_score", SCORE)
    monkeypatch.setattr(routes, "_model", lambda *a, **kw: {})
    (Path(project["models_dir"]) / "model").mkdir(parents=True, exist_ok=True)
    counted, = training_options._score(None, project, ["model"], "test", only)["models"]
    assert (counted["total"], counted["missed"], counted["unreadableMisses"]) == (1, 1, 1)


def test_withdrawing_a_correction_puts_the_marks_back(team):
    app, client = team
    _, base, project, pid = marked(app, client, "detection")
    original = model_manifests.truth(store.read_state(project)["photos"][pid])
    request, = ask(client, base, one(client, base, pid), dict(kind="revise")).json()["items"]
    revision = one(client, base, pid)["revision"]
    moved = dict(id="a", cls="scratch", x=120, y=60, w=40, h=20)
    as_user(client, "member")
    act(client, base, "correction/" + request["id"], "claim").raise_for_status()
    client.put(f"{base}/photos/{pid}/annotation",
               json=dict(revision=revision, reviewed=True, boxes=[moved])).raise_for_status()
    as_user(client, "admin")
    client.post(f"{base}/label-requests/{request['id']}/withdraw", json={}).raise_for_status()
    assert model_manifests.truth(store.read_state(project)["photos"][pid]) == original
    alone = client.put(f"{base}/photos/{pid}/annotation",
                       json=dict(revision=one(client, base, pid)["revision"], reviewed=True, boxes=[moved]))
    assert alone.status_code == 409 and alone.json()["code"] == "label_confirmation_required"


def test_a_small_correction_of_the_outline_stays_ordinary_work(team):
    app, client = team
    _, base, project, pid = marked(app, client, "detection")
    near = dict(id="a", cls="scratch", x=12, y=11, w=40, h=20)
    client.put(f"{base}/photos/{pid}/annotation", json=dict(
        revision=one(client, base, pid)["revision"], reviewed=True, boxes=[near])).raise_for_status()
    state = store.read_state(project)
    record = missed_evidence.load(project, state).of(pid, state["photos"][pid])
    assert missed_evidence.shows_defect(project, state, record, state["photos"][pid])


def test_a_lower_cut_off_adds_misses_and_a_higher_one_keeps_them(server):  # noqa: F811
    app, client = server
    pid = create(client, "기준 변경", "anomaly")
    base = f"/api/v2/projects/{pid}"
    job = client.post(base + "/imports", files={"files": ("part.png", photo_bytes(80, 60))}).json()["id"]
    assert wait(client, pid, job)["state"] == "done"
    photo, = client.get(base + "/photos").json()["items"]
    client.patch(f"{base}/photos/{photo['id']}", json=dict(label="defect", revision=photo["revision"])).raise_for_status()
    project = project_of(app, pid)
    with store.transaction(project) as state:
        store.add_job(state, "model", "training", last_state="done")
        state["jobs"]["model"]["frozenResults"] = dict(photos=[dict(
            photoId=photo["id"], label="defect", score=.6, verdictAtThreshold="NG", verdict="NG")])
    assert record_of(project, photo["id"]) is None
    for cutoff in (.7, .5):
        with store.transaction(project) as state:
            state["review_threshold"] = cutoff
        assert record_of(project, photo["id"]) is not None, cutoff


def test_stored_mistakes_keep_the_kind_they_had_when_measured(missed):
    _, client, _, base, project, photo = missed
    freeze(project)
    rename(client, base, "OK", "양품").raise_for_status()
    state = store.read_state(project)
    rows = [dict(truth="NG", prediction="OK"), dict(truth="OK", prediction="NG"), dict(truth="NG", prediction="흠집")]
    kinds = missed_evidence.mistake_kinds(project, "model", state["jobs"]["model"], state, rows)
    assert [row["kind"] for row in kinds] == ["missed", "falseAlarm", "other"]


def test_the_result_opens_after_a_good_label_is_chosen_for_a_model_that_only_sorted(missed, evaluate):  # noqa: F811
    """The settings alone, without the photos, are what the result request has at hand. (``evaluate`` stands in for the
    lookup of a trained model.)"""
    _, client, _, base, project, photo = missed
    with store.transaction(project) as state:
        store.set_normal_label(state, None)
        state["explicit_roles"] = True
    freeze(project)
    url = base + "/models/model/results"
    before = client.get(url)
    assert before.status_code == 200, before.text
    assert ["kind" in row for row in before.json()["mistakes"]] == [False]
    client.patch(base, json={"normalLabel": "OK"}, headers={"If-Match": client.get(base).headers["etag"]}).raise_for_status()
    after = client.get(url)
    assert after.status_code == 200, after.text
    assert [row["kind"] for row in after.json()["mistakes"]] == ["missed"]


def test_reading_the_record_changes_nothing_and_an_unchanged_model_is_read_once(missed, monkeypatch):
    _, _, _, _, project, photo = missed
    calls = []
    found = missed_evidence._found
    monkeypatch.setattr(missed_evidence, "_found", lambda *args: calls.append(1) or found(*args))
    for _ in range(3):
        assert label_requests.missed_in_evaluations(project, store.read_state(project), [photo["id"]])
    assert not calls


@pytest.mark.parametrize("method,path,refused", [
    ("POST", "/api/dataset/generate", True), ("POST", "/api/dataset/split", True), ("PUT", "/api/annotations/a.png", True),
    ("POST", "/api/class-rename", True), ("POST", "/api/project/update", True), ("GET", "/api/dataset/split", False),
    ("POST", "/api/dataset/operations/backup", False), ("POST", "/api/training/start", False),
])
def test_the_older_editor_does_not_write_into_a_web_project(server, method, path, refused):  # noqa: F811
    app, client = server
    pid = client.post("/api/v2/projects", json={"name": "이전 편집기", "task": "classification"}).json()["id"]
    project = project_of(app, pid)
    assert older_editor_write(path, method, project) is refused
    assert not older_editor_write(path, method, dict(project, project_dir=str(Path(project["project_dir"]).parent / "none")))


def test_an_older_editor_request_for_a_web_project_is_answered_with_a_refusal(server):  # noqa: F811
    app, client = server
    pid = client.post("/api/v2/projects", json={"name": "이전 편집기 요청", "task": "classification"}).json()["id"]
    reply = client.post("/api/dataset/split", json={}, headers={"X-Vision-Project": project_of(app, pid)["id"]})
    assert reply.status_code == 409 and "웹 화면" in json.dumps(reply.json(), ensure_ascii=False)


# ---------------------------------------------------------------- one record that cannot be interpreted

ODD_ROWS = [7, dict(photoId="x", truth=["NG"], prediction="OK"), dict(photo="x", truth="NG", prediction="OK")]


def ng(project, *besides):
    return next(p for p, row in store.read_state(project)["photos"].items() if row["label"] == "NG" and p not in besides)


def rewrite(project, statement, *values):
    """Damage as a disk leaves it: the triggers that refuse a change are not asked."""
    with closing(sqlite3.connect(store.v2_dir(project) / "catalog.sqlite")) as db, db:
        for name, in db.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name LIKE 'missed_%'").fetchall():
            db.execute(f"DROP TRIGGER {name}")
        assert db.execute(statement, values).rowcount == 1


def test_a_result_row_that_cannot_be_read_stops_no_save_and_hides_no_other_miss(missed, evaluate, caplog):  # noqa: F811
    _, client, _, base, project, photo = missed
    freeze(project)
    other, last = ng(project, photo["id"]), ng(project, photo["id"], ng(project, photo["id"]))
    with store.edit_job(project, "model") as entry:  # the commit itself reads the result
        rows = entry["frozenResults"]["mistakes"]
        rows[:] = [*ODD_ROWS, *rows, dict(photoId=other, truth="NG", prediction="OK")]
        entry["comparisonScores"] = dict(a=["no comparison"], b=dict(models=[dict(photos=[dict(photoId=last, missed=True)])]))
    assert all(record_of(project, pid) for pid in (photo["id"], other))
    evidence = missed_evidence.load(project, store.read_state(project))
    assert evidence.unread == {"model"}
    client.patch(base, json={"name": "다른 이름"}, headers={"If-Match": client.get(base).headers["etag"]}).raise_for_status()
    assert relabel(client, base, one(client, base, other), "OK").json()["code"] == "label_confirmation_required"
    with store.edit_job(project, "model") as entry:
        entry["comparisonScores"].pop("a")
    assert record_of(project, last), "the readable comparison was not read again"
    report, _ = evaluate(project)
    assert report["recordedMisses"]["total"] == 3 and report["recordedMisses"]["unreadModels"] == 1
    # It is said once, with the model, however often the record is read.
    told = [r.getMessage() for r in caplog.records if "cannot be interpreted" in r.getMessage() and "model model" in r.getMessage()]
    assert told and len(told) == len(set(told))


@pytest.mark.parametrize("statement", [
    "UPDATE missed_truths SET body='{'", "UPDATE missed_truths SET body='[]'", "DELETE FROM missed_truths",
    "UPDATE missed_truths SET body='{\"label\": 7}'", "UPDATE missed_truths SET body=CAST(x'7B22FF227D' AS TEXT)",
])
def test_a_miss_whose_marks_cannot_be_read_stays_a_miss_and_is_not_learned(missed, evaluate, monkeypatch, statement):  # noqa: F811
    _, client, project_id, base, project, photo = missed
    freeze(project)
    stored = store.read_state(project)["photos"][photo["id"]]
    image = store.photo_path(project, stored).read_bytes()
    rewrite(project, statement)
    assert relabel(client, base, photo, "OK").json()["code"] == "label_confirmation_required"
    # Its own label still says defective: it is counted by that, and learned from.
    counted = missed_evidence.overlay(project, store.read_state(project))["photos"][photo["id"]]
    assert counted["label"] == "NG" and not missed_evidence.flag(counted, "unreadable")
    client.delete(base + "/photos/" + photo["id"]).raise_for_status()
    report, state = evaluate(project)
    assert report["excluded"] == 0 and report["recordedMisses"]["unreadable"] == 1
    monkeypatch.setattr(training_options, "_score", SCORE)
    (Path(project["models_dir"]) / "model").mkdir(parents=True, exist_ok=True)
    only = dict(state, jobs=store.read_state(project)["jobs"], photos={photo["id"]: state["photos"][photo["id"]]})
    scored, = training_options._score(None, project, ["model"], "test", only)["models"]
    assert (scored["total"], scored["missed"]) == (1, 1)
    kept = missed_evidence.left_out(project, store.read_state(project))
    assert missed_evidence.flag(kept[photo["id"]], "carried") and missed_evidence.flag(kept[photo["id"]], "unreadable")
    # Another copy does not arrive as a good photo: nobody can say which defect it is, so it waits for a label.
    reply = client.post(base + "/imports", files={"files": ("copy.png", image)}, data={"label": "OK"})
    reply.raise_for_status()
    assert wait(client, project_id, reply.json()["id"])["import"]["recordedDefects"] == 1
    added, = [row for row in store.read_state(project)["photos"].values() if row["name"] == "copy.png"]
    assert added["label"] is None
    assert missed_evidence.names_in_use(project, store.read_state(project)) == set()  # the class check reads the record too
    assert client.get(base + "/label-exports/coco").status_code == 200


def test_marks_that_cannot_be_read_hold_a_detection_photo_out_of_the_training(team, evaluate):  # noqa: F811
    app, client = team
    _, base, project, pid = marked(app, client, "detection")
    write_model(Path(project["models_dir"]) / "model", "detection")
    freeze(project)
    rewrite(project, "UPDATE missed_truths SET body='{'")
    rewrite(project, "UPDATE missed_defects SET body='{'")
    record = record_of(project, pid)
    assert record and not record.legible
    state = missed_evidence.overlay(project, store.read_state(project))
    row = state["photos"][pid]
    assert row["reviewed"] is False and row["boxes"] == [] and missed_evidence.flag(row, "unknown")
    assert pid not in missed_evidence.trainable(project, state)["photos"]
    assert set(missed_evidence.left_out(project, missed_evidence.trainable(project, state))) == {pid}
    report, _ = evaluate(project)
    assert report["recordedMisses"]["unreadable"] == 1 and report["excluded"] == 0


@pytest.mark.parametrize("column", ["body", "photo", "source", "model", "sha256", "pixels", "truth", "kind"])
def test_a_text_that_is_not_utf_8_stops_no_reading_and_ends_no_miss(missed, evaluate, column):  # noqa: F811
    """SQLite itself refuses to return such a text."""
    _, client, _, base, project, photo = missed
    freeze(project)
    other = ng(project, photo["id"])
    rewrite(project, f"UPDATE missed_defects SET {column}=CAST(x'FF' AS TEXT)")
    with store.edit_job(project, "model") as entry:  # the commit reads what is already recorded
        entry["frozenResults"]["mistakes"].append(dict(photoId=other, truth="NG", prediction="OK"))
    assert record_of(project, photo["id"]) and record_of(project, other)
    assert relabel(client, base, photo, "OK").json()["code"] == "label_confirmation_required"
    assert evaluate(project)[0]["recordedMisses"]["total"] == 2
    missed_evidence.refresh(project)
    # Which picture has to be kept can no longer be told from a damaged hash: then none is removed.
    spare = model_manifests.object_path(project, "0" * 64)
    spare.parent.mkdir(parents=True, exist_ok=True)
    spare.write_bytes(b"x")
    model_manifests.collect(project, store.read_state(project))
    assert spare.exists() == (column == "sha256")


def test_an_agreement_that_cannot_be_read_ends_no_record(missed):
    app, client, _, base, project, photo = missed
    confirm(app, client, base, request_change(client, base, photo))
    assert record_of(project, photo["id"]) is None
    rewrite(project, "UPDATE missed_defects SET body='{}' WHERE kind='settled'")
    assert record_of(project, photo["id"]).last["model"] == "model"


def test_the_good_class_of_the_time_that_cannot_be_read_hides_no_miss(missed):
    _, client, _, base, project, photo = missed
    client.post(base + "/labels", json={"name": "third"}).raise_for_status()
    rewrite(project, "UPDATE missed_defects SET body='[]'")
    state = store.read_state(project)
    record = record_of(project, photo["id"])
    shows = lambda label: missed_evidence.shows_defect(project, state, record, dict(state["photos"][photo["id"]], label=label))
    assert shows("NG") and not shows("third") and not shows("OK")


def test_a_start_goes_on_when_the_results_of_one_project_cannot_be_read(team, monkeypatch, caplog):
    """A real start with two projects. The step of this record raises in one of them, whatever the reason."""
    from backend.api.v2 import designation
    app, client = team
    as_user(client, "admin")
    bases, projects = [], []
    for name in ("Odd", "Other"):
        pid, base, project = goodbad(app.state.core, client, name)
        imported(client, pid, per_label=2)
        photo = ng(project)
        with store.transaction(project) as state:
            state["jobs"]["model"]["frozenResults"] = dict(mistakes=[dict(photoId=photo, truth="NG", prediction="OK")])
        with closing(sqlite3.connect(store.v2_dir(project) / "catalog.sqlite")) as db, db:
            db.execute("DELETE FROM missed_scans")  # as a project from before this record
        bases.append(base)
        projects.append(project)
    real, reconciled, policy = missed_evidence.scan, [], designation.reconcile_pass_policy

    def scan(db, project, *args, **kwargs):
        if project["project_dir"] == projects[0]["project_dir"] and not reconciled_once:
            raise RuntimeError("something nobody thought of")
        return real(db, project, *args, **kwargs)

    def reconcile(p, *, app=None):
        reconciled.append(p["project_dir"])
        return policy(p, app=app)

    reconciled_once = []
    monkeypatch.setattr(missed_evidence, "scan", scan)
    monkeypatch.setattr(designation, "reconcile_pass_policy", reconcile)
    with client:
        client.headers.update(login(client, "admin"))
        assert {p["project_dir"] for p in projects} <= set(reconciled), "a step of the pass policy was left out"
        told = [r.getMessage() for r in caplog.records if "missed defects of project" in r.getMessage()]
        assert len(told) == 1 and Path(projects[0]["project_dir"]).name in told[0]
        reconciled_once.append(True)
        for base, project in zip(bases, projects):
            for path in ("", "/photos", "/review", "/label-requests", "/operations-status", "/models"):
                assert client.get(base + path).status_code == 200, path
            photo = ng(project)
            assert record_of(project, photo), "the next reading reads the results"
            assert relabel(client, base, one(client, base, photo), "OK").json()["code"] == "label_confirmation_required"


def legacy_rename(api, base, project, old, new):
    """Only an earlier version could leave this state. Its log ended the alias after a successful rename."""
    refused = rename(api, base, old, new)
    assert (refused.status_code, refused.json()["code"]) == (409, "label_name_used")
    with store.transaction(project) as state:
        state.setdefault("labelRenames", []).append([old, new])
        state["labels"] = [new if name == old else name for name in state.get("labels", [])]
        if state.get("normal_label") == old:
            state.update(normal_label=new, normal_aliases=[old])
        else:
            state["normal_aliases"] = [name for name in state.get("normal_aliases", []) if name != new]
        for photo in state["photos"].values():
            if photo["label"] == old:
                photo.update(storageFolder=store.photo_folder(photo), label=new)


def legacy_add(project, name):
    with store.transaction(project) as state:
        state.setdefault("labels", []).append(name)


def test_a_missed_defect_keeps_its_meaning_when_it_takes_the_earlier_good_name(missed):
    _, api, _, base, project, row = missed
    rename(api, base, "OK", "정상").raise_for_status()
    legacy_rename(api, base, project, "NG", "OK")
    state = store.read_state(project)
    photo = state["photos"][row["id"]]
    record = record_of(project, row["id"])
    assert photo["label"] == "OK" and store.normal_names(state) == ["정상"]
    assert missed_evidence.shows_defect(project, state, record, photo)
    counted = missed_evidence.counted(project, state, record, row["id"], photo)
    assert counted["recordedMiss"]["reason"] is None and not label_requests.is_good(project, state, counted)
    assert not label_requests.open_requests(state)


def test_a_removed_miss_keeps_the_new_defect_name_when_good_takes_its_old_name(missed):
    _, api, _, base, project, row = missed
    rename(api, base, "NG", "흠집").raise_for_status()
    legacy_rename(api, base, project, "OK", "NG")
    api.delete(base + "/photos/" + row["id"]).raise_for_status()
    state = store.read_state(project)
    carried = missed_evidence.left_out(project, state)[row["id"]]
    assert carried["label"] == "흠집" and carried["recordedMiss"]["reason"] == "removed"
    assert not label_requests.is_good(project, state, carried)
    assert "흠집" in missed_evidence.names_in_use(project, state)


@pytest.mark.parametrize("legacy", [False, True])
def test_a_new_copy_does_not_follow_a_rename_older_than_the_miss(team, legacy):
    app, api = team
    as_user(api, "admin")
    pid, base, project = goodbad(app.state.core, api, "이름표 변경 순서")
    imported(api, pid, per_label=4)
    photo_id = ng(project)
    rename(api, base, "OK", "GOOD").raise_for_status()
    legacy_rename(api, base, project, "NG", "OK")
    record_miss(project, photo_id, prediction="GOOD", truth="OK")
    record = record_of(project, photo_id)
    assert record.truth["renames"] == record.last["body"]["renames"] == 2
    if legacy:
        rewrite(project, "UPDATE missed_truths SET body=json_remove(body, '$.renames')")
        rewrite(project, "UPDATE missed_defects SET body=json_remove(body, '$.renames')")
    rename(api, base, "OK", "NG").raise_for_status()
    state = store.read_state(project)
    data = store.photo_path(project, state["photos"][photo_id]).read_bytes()
    api.delete(base + "/photos/" + photo_id).raise_for_status()
    assert missed_evidence.names_in_use(project, store.read_state(project)) == ({"OK"} if legacy else {"NG"})
    sent = api.post(base + "/imports", files={"files": ("copy.png", data)}, data={"label": "GOOD"})
    job = wait(api, pid, sent.raise_for_status().json()["id"])
    assert job["import"]["recordedDefects"] == 1
    state = store.read_state(project)
    copy, = [key for key, row in state["photos"].items() if row["name"] == "copy.png"]
    assert state["photos"][copy]["label"] == (None if legacy else "NG")
    counted = missed_evidence.overlay(project, state)["photos"][copy]
    assert counted["recordedMiss"]["count"] >= 1
    assert training_options.compared_photo("classification", copy, counted, {"GOOD"})["defective"]


def test_reusing_the_old_defect_name_does_not_take_the_record(missed):
    _, api, _, base, project, photo = missed
    rename(api, base, "NG", "X").raise_for_status()
    legacy_add(project, "NG")
    state = store.read_state(project)
    assert missed_evidence.recorded_label(project, state, record_of(project, photo["id"])) == "X"
    assert missed_evidence.names_in_use(project, state) == {"X"}


@pytest.mark.parametrize("task", ["detection", "segmentation"])
def test_reusing_a_class_name_leaves_the_miss_request_and_agreed_marks_with_the_renamed_class(team, task):
    app, api = team
    _, base, project, pid = marked(app, api, task)
    rename(api, base, "scratch", "X").raise_for_status()
    legacy_add(project, "scratch")
    state = store.read_state(project)
    truth = missed_evidence.renamed(state, record_of(project, pid).truth)
    assert ([box["cls"] for box in truth["boxes"]] if task == "detection" else truth["maskClasses"]) == ["X"]
    if task == "segmentation":
        assert set(truth["defectPixels"]) == {"X"}

    request, = ask(api, base, one(api, base, pid), dict(kind="revise")).raise_for_status().json()["items"]
    original = label_requests.saved_original(project, request["id"])
    assert original["renames"] == 1
    with store.transaction(project) as state:
        missed_evidence.agree(state, "truth", pid, state["photos"][pid], request["id"], "admin", "member")
    rename(api, base, "X", "Y").raise_for_status()
    legacy_add(project, "X")
    state = store.read_state(project)
    agreed = record_of(project, pid).agreed
    assert agreed["truth"]["renames"] == agreed["body"]["renames"] == 1
    assert missed_evidence.names_in_use(project, state) == {"Y"}
    for saved in (original, agreed["truth"]):
        marks = missed_evidence.renamed(state, saved)
        assert ([box["cls"] for box in marks["boxes"]] if task == "detection" else marks["maskClasses"]) == ["Y"]


def test_no_sequence_of_renames_and_reused_names_returns_a_good_label_for_a_missed_copy():
    """Walk three names, up to two changes before recording the miss and four after it."""
    from copy import deepcopy

    project = dict(task="classification")
    start = dict(labels=["a", "b"], normal_label="a", normal_aliases=[], explicit_roles=True,
                 photos={"p": dict(label="b")}, labelRenames=[], jobs={})

    def steps(state):
        defect = state["photos"]["p"]["label"]
        good = store.normal_label(state)
        for new in sorted({"a", "b", "c"} - set(state["labels"])):
            created = deepcopy(state)
            store.label_taken(created, new)
            created["labels"].append(new)
            yield created
            for old in state["labels"]:
                changed = deepcopy(state)
                changed["labelRenames"].append([old, new])
                store.label_taken(changed, new)
                changed["labels"][changed["labels"].index(old)] = new
                if old == good:
                    changed["normal_label"] = new
                    changed["normal_aliases"] = [old, *[n for n in changed["normal_aliases"] if n != new]]
                if old == defect:
                    changed["photos"]["p"]["label"] = new
                yield changed
        for name in state["labels"]:
            if name != good:
                chosen = deepcopy(state)
                store.set_normal_label(chosen, name)
                yield chosen
            if name != defect:
                removed = deepcopy(state)
                removed["labels"].remove(name)
                if name == good:
                    store.set_normal_label(removed, None)
                yield removed

    def walk(initial, depth):
        seen, todo = set(), [initial]
        for level in range(depth + 1):
            following = []
            for state in todo:
                key = (tuple(sorted(state["labels"])), state["normal_label"], tuple(state["normal_aliases"]),
                       state["photos"]["p"]["label"], tuple(map(tuple, state["labelRenames"])))
                if key in seen:
                    continue
                seen.add(key)
                yield state
                if level < depth:
                    following.extend(steps(state))
            todo = following

    for before in walk(start, 2):
        photo = before["photos"]["p"]
        if not store.normal_label(before) or store.normal_label(before) == photo["label"]:
            continue
        record = missed_evidence.Record()
        record.add(dict(kind="missed", at=1, truth=dict(photo, renames=len(before["labelRenames"])),
                        body=dict(good=store.normal_names(before), truthAt=0, regions=None)))
        for state in walk(before, 4):
            good = store.normal_label(state)
            current = state["photos"]["p"]["label"]
            assert missed_evidence.renamed(state, record.truth)["label"] == current
            assert missed_evidence.recorded_label(project, state, record) == (None if current == good else current)
            if good:
                assert not missed_evidence.shows_defect(project, state, record, dict(label=good))


def test_refresh_copies_before_writing_and_can_resume(missed, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    _, _, _, _, project, photo = missed
    catalogue = store.v2_dir(project) / "catalog.sqlite"
    with closing(sqlite3.connect(catalogue)) as db:
        db.execute("DROP TABLE missed_scans")
        db.execute("DROP TABLE missed_defects")
    copies = []
    preserve = model_manifests.preserve

    def copy(project, truth):
        if not copies:
            from backend.tests.test_good_label_change_waits_for_nobody_2026_12_24 import free
            assert free(project) == (True, True)
        with closing(sqlite3.connect(catalogue, timeout=0)) as other:
            other.execute("BEGIN IMMEDIATE")
            copies.append(truth["sha256"])
            if len(copies) == 1:
                raise InterruptedErrorForTest()
        return preserve(project, truth)

    class InterruptedErrorForTest(Exception):
        pass

    monkeypatch.setattr(model_manifests, "preserve", copy)
    with pytest.raises(InterruptedErrorForTest):
        missed_evidence.refresh(project)
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(missed_evidence.refresh, [project, project]))
    assert len(copies) == 2
    assert record_of(project, photo["id"]).last["model"] == "model"


def test_model_list_reads_the_learning_warning_from_the_copied_model(missed):
    from backend.engine import finished_model
    import shutil

    _, client, _, base, project, _ = missed
    root = Path(project["models_dir"]) / "job_unchecked"
    root.mkdir(parents=True)
    (root / "model_meta.json").write_text(json.dumps(dict(classes=["OK", "NG"])), encoding="utf-8")
    finished_model.require_learned(root, "classification", dict(normal_classes=["OK"]))
    copied = shutil.copytree(root, root.with_name("job_copy"))
    checked = shutil.copytree(root, root.with_name("job_checked"))
    (checked / finished_model.CHECK_FAILED).unlink()
    with store.transaction(project) as state:
        for folder in (copied, checked):
            store.add_job(state, folder.name, "training", last_state="done")
    items = client.get(base + "/models").raise_for_status().json()["items"]
    flags = {item["id"]: item["learningCheckFailed"] for item in items}
    assert flags[copied.name] and not flags[checked.name]


def test_log_entries_after_a_miss_do_not_shift_when_a_legacy_alias_is_saved():
    from backend.api.v2 import label_undo
    state = dict(photos={}, labels=["OK", "X"], normal_label="OK", normal_aliases=["Fine"],
                 labelRenames=[["X", "Y"], ["NG", "X"]])
    store.set_normal_label(state, "X")
    assert missed_evidence.renamed(state, dict(label="X", renames=2))["label"] == "X"
    assert state["labelRenames"][:2] == [["X", "Y"], ["NG", "X"]]
    state["labelRenames"].extend([["Y", None], [None, "Z"]])
    assert label_undo._present(state, None, 2) is None
    assert missed_evidence.present_name(state, "Y", ["Z"], renames=2) == "Y"


def test_update_notes_explain_the_first_scan_after_a_good_label_is_known():
    from pathlib import Path

    notes = Path(__file__).parents[2] / "docs/rebuild/update-notes-draft-2026-12-23.md"
    assert any(all(word in line for word in ("양품 이름표", "분류 모델", "이전 평가", "한 번", "놓친 불량", "보류"))
               for line in notes.read_text(encoding="utf-8").splitlines())
