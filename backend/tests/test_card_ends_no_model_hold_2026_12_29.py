"""No card for a change of photos or labels that ends a hold of the operating model (``pass_holds``, R148), nor for one that
frees the model's own pass on the line of a photo with the same file name (``pass_releases``). The cases of the independent
reader of 2026-12-29 (findings 1 and 3), and what goes with them."""
import asyncio
import re

import pytest

from backend.api.v2 import designation, drift_watch, model_manifests, pass_holds, photo_pages, store, verdicts
from backend.assistant import own_page
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_api_v2_prelabel import prelabel_project, submit, wait as job_ends  # noqa: F401
from backend.tests.test_assistant_approval_door_2026_12_24 import approve, no_card, propose
from backend.tests.test_carried_decisions import run_id
from backend.tests.test_crosscheck_verdict import decide, goodbad, held_pass, stand_in, terminal, upload
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line  # noqa: F401
from backend.tests.test_earlier_good_name_by_a_photo_2026_12_26 import CRACK, MODEL, OLD, SCRATCH, site  # noqa: F401
from backend.tests.test_edge_labels_2026_12_27 import confirmed_line  # noqa: F401  (fixture)
from backend.tests.test_line_answers_2026_12_22 import sender  # noqa: F401
from backend.tests.test_line_pass_stop_2026_12_22 import listed
from backend.tests.test_line_prerequisites_2026_12_22 import infer, own_pass  # noqa: F401
from backend.tests.test_assistant_product_journeys import respond
from backend.tests.test_team_assistant import session, wait  # noqa: F401

pytest_plugins = ["backend.tests.test_team_server"]
NEW = "찍힘"
ASK = "요청한 사진을 처리하십시오."


@pytest.fixture
def reviewers(session, monkeypatch):  # noqa: F811
    """Both handles refer to the same signed-in manager."""
    # The fixture confirms the new key on first use. A newer look at the empty test window
    # between drift_gate.number and finish would discard that confirmation on the first resend.
    monkeypatch.setattr(drift_watch, "tick", lambda *args, **kwargs: None)
    app, api = session
    _, base, project = goodbad(app.state.core, api, "이름을 다시 쓴 사진")
    stand_in(monkeypatch, held_pass)
    return api, api, base, project


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("tool", ["delete_inspection", "undo_inspection"])
def test_line_pass_held_by_file_name(session, sender, tool):  # noqa: F811
    api, base, project, send, _ = sender
    answer = send("before").raise_for_status().json()
    assert answer["verdict"] == "합격"
    run = upload(api, base, ["other.png", "part.png"])  # dot=1 under the name of the line's photo (dot=0)
    status = terminal(api, run)
    decide(api, run, status, 2, "NG", 0, override=True).raise_for_status()
    args = dict(project_id=project["id"], jid=run_id(run))
    # The fixtures sent the same photo before: every one of these records waits for this name alone.
    rows = api.get(base + "/decisions?limit=1000").raise_for_status().json()["items"]
    waiting = sum(not re.fullmatch("[a-f0-9]{32}-[0-9]+", row["decisionId"]) and row["verdict"] == "재검"
                  and (row.get("handoutStop") or {}).get("code") == verdicts.CONFLICT for row in rows)
    if tool == "delete_inspection":
        api.post(run + "/archive", json={}).raise_for_status()
    else:
        args.update(pid=2, revision=1, policyRevision=status["policyRevision"])
    row = listed(api, base, answer)
    assert row["verdict"] == "재검" and row["handoutStop"]["code"] == verdicts.CONFLICT, row
    rid, event = propose(session, project["id"], "앞서 말한 작업을 처리하십시오.", (tool, args))
    if tool == "undo_inspection" and event["type"] == "approval":
        approve(session, rid, event)   # the undone photo waits for a person, which may hold the name as well
    else:
        assert event.get("reason") == own_page.REASON and f"라인 기록 {waiting}건이 합격이 됩니다" in event["text"], event
    assert listed(api, base, answer)["verdict"] == "재검"


class Held:
    """A trained model that passed a part on the line, and the photos of the project."""

    def __init__(self, place, key):
        self.place = place
        self.api, self.base, self.project = place.api, place.base, place.project
        self.session, self.pid = (place.api.app, place.api), place.project["id"]
        self.key, self.data = key, place.picture()
        self.answer = self.send()
        assert self.answer["verdict"] == "합격"

    def send(self):
        return infer(self.api, self.base, self.key, self.data, request="before").raise_for_status().json()

    def label(self, row, label):
        self.api.patch(f"{self.base}/photos/{row['id']}", json=dict(label=label, revision=self.revision(row))).raise_for_status()

    def revision(self, row):
        return store.read_state(self.project)["photos"][row["id"]]["revision"]

    def now(self):
        """The record in the list, and the same request sent again."""
        return listed(self.api, self.base, self.answer)["verdict"], self.send()["verdict"]

    def new_label(self, *rows):
        self.api.post(self.base + "/labels", json=dict(name=NEW)).raise_for_status()
        for row in rows:
            self.label(row, NEW)
        assert listed(self.api, self.base, self.answer)["handoutStop"]["code"] == "label_added_after_training"

    def step(self, tool, *rows, label=SCRATCH):
        ids = [row["id"] for row in rows]
        args = {"patch_photo": dict(photo_id=ids[0], body=dict(label=label)), "bulk_move": dict(body=dict(ids=ids, label=label)),
                "delete_photo": dict(photo_id=ids[0])}.get(tool, dict(body=dict(ids=ids)))
        return ("list_photos", dict(project_id=self.pid, limit=100)), (tool, dict(args, project_id=self.pid))


@pytest.fixture
def held(confirmed_line, opened_release):  # noqa: F811
    return Held(*confirmed_line)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("tool", ["patch_photo", "bulk_move"])
def test_the_last_photo_of_a_new_defect_label(held, tool):
    row = held.place.scratches()[0]
    never_sent_again = infer(held.api, held.base, held.key, held.place.picture(), request="once").raise_for_status().json()
    shown = lambda: listed(held.api, held.base, never_sent_again)["verdict"]  # noqa: E731
    assert shown() == "합격"
    held.new_label(row)
    assert held.now() == ("재검", "재검") and shown() == "재검"
    sentence = no_card(held.session, held.pid, ASK, *held.step(tool, row), screen="data", photos=[row["id"]])
    assert "운영 모델의 합격 보류가 끝나" in sentence and "직접 처리하십시오" in sentence
    assert held.now() == ("재검", "재검") and shown() == "재검"
    held.label(row, SCRATCH)   # the page goes on as before, and the record is a pass again
    assert shown() == "합격"
    assert held.now() == ("재검", "재검")   # whose key was refused meanwhile stays refused (R483)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("tool", ["patch_photo", "bulk_move"])
def test_the_recorded_labels_of_the_evaluated_photos(held, tool):
    """No new label: the only hold is that the evaluation was made of other labels (``other_criterion``)."""
    row = held.place.scratches()[0]
    held.label(row, CRACK)
    state = store.read_state(held.project)
    assert designation.operating_criterion(held.project, state, MODEL)["certification"]["reason"] == "other_criterion"
    assert held.now() == ("재검", "재검")
    sentence = no_card(held.session, held.pid, ASK, *held.step(tool, row), screen="data", photos=[row["id"]])
    assert "운영 모델의 합격 보류가 끝나" in sentence
    assert held.now() == ("재검", "재검")


@pytest.mark.usefixtures("opened_release")
def test_more_photos_of_the_new_label_have_their_card(held):
    first, second, *_ = held.place.scratches()
    held.new_label(first)
    rid, card = propose(held.session, held.pid, ASK, *held.step("bulk_move", second, label=NEW))
    assert card["type"] == "approval", card
    approve(held.session, rid, card)
    assert store.read_state(held.project)["photos"][second["id"]]["label"] == NEW and held.now() == ("재검", "재검")


@pytest.mark.usefixtures("opened_release")
def test_nothing_is_asked_without_such_a_hold(held, monkeypatch):
    """The usual state: the settings alone say that the model is not held by its photos."""
    monkeypatch.setattr(pass_holds, "_criterion", lambda *args: pytest.fail("the evaluation was read"))
    monkeypatch.setattr(pass_holds, "made", lambda *args: pytest.fail("the photos were read"))
    rid, card = propose(held.session, held.pid, ASK, *held.step("patch_photo", held.place.scratches()[0], label=CRACK))
    assert card["type"] == "approval", card
    approve(held.session, rid, card)


@pytest.mark.usefixtures("opened_release")
def test_the_approved_act_is_asked_again_where_it_is_stored(held, monkeypatch):
    """The hold is one that the last look before the approval did not find."""
    row = held.place.scratches()[0]
    held.new_label(row)
    monkeypatch.setattr(pass_holds, "ends_hold", lambda *args: False)
    rid, card = propose(held.session, held.pid, ASK, *held.step("patch_photo", row))
    assert card["type"] == "approval", card
    respond(held.api, rid, "approval", card, approve=True)
    end = wait(held.api, rid, "done", "failed")
    told = end["events"][-1]
    assert (end["state"], told.get("reason"), told.get("place")) == (
        "failed", own_page.REASON, dict(screen="data", photos=[row["id"]])), told
    photo = store.read_state(held.project)["photos"][row["id"]]
    assert photo["label"] == NEW and store.photo_path(held.project, photo).is_file()
    assert held.now() == ("재검", "재검")


@pytest.mark.usefixtures("opened_release")
def test_what_cannot_be_calculated_has_no_card_during_such_a_hold(held):
    assert [pass_holds.ends_hold(held.project, tool, {}) for tool in sorted(pass_holds.UNKNOWN)] == [False] * 3
    held.new_label(held.place.scratches()[0])
    assert [pass_holds.ends_hold(held.project, tool, {}) for tool in sorted(pass_holds.UNKNOWN)] == [None] * 3
    sentence = no_card(held.session, held.pid, "사진 폴더를 다시 읽어 주십시오.", ("reindex_photos", dict(project_id=held.pid)),
                       screen="data")
    assert "미리 확인할 수 없습니다" in sentence


@pytest.mark.parametrize("tool", ["import_labels_folder", "import_staged_labels"])
def test_only_the_second_call_of_an_import_is_asked(session, monkeypatch, tool):  # noqa: F811
    """The first one shows what the files would do and writes no label."""
    runtime, asked = session[0].state.assistant, []

    async def card(*args):
        return {}

    monkeypatch.setattr(runtime, "_sensitive_target", card)
    run = dict(check_hold=lambda *args: asked.append(args))
    for token in (None, "a" * 64):
        asyncio.run(runtime.sensitive_target(run, tool, {}, {}, dict(body=dict(previewToken=token))))
    assert [(name, args["body"]["previewToken"]) for name, args, _ in asked] == [(tool, "a" * 64)]


def catalogue(project, jobs=None):
    with store.project_lock(project), photo_pages.connection(project) as db:
        state, counts = photo_pages.metadata(db)
        return pass_holds._settings(dict(state, jobs=jobs or photo_pages.records(db, "jobs")), counts)


def judged(state):
    """What the two holds read of the settings."""
    return dict(used=state["photoLabels"], labels=sorted(state["labels"]), good=store.normal_label(state),
                inputs=state.get("evaluationInputs"))


def same_as_the_route(project, tool, args, act):
    before = catalogue(project)
    with store.project_lock(project), photo_pages.connection(project) as db:
        expected = judged(pass_holds.made(project, db, before, tool, args))
    assert judged(catalogue(project)) == judged(before)   # the copy alone was changed
    act().raise_for_status()
    assert judged(catalogue(project)) == expected
    return judged(before) != expected


@pytest.mark.usefixtures("opened_release")
def test_the_copy_is_what_the_route_makes(held):
    api, base, project = held.api, held.base, held.project
    first, second, third, fourth = held.place.scratches()
    held.new_label(first)
    ids = lambda *rows: dict(ids=[row["id"] for row in rows])  # noqa: E731
    at = lambda row: held.revision(row)  # noqa: E731
    steps = [
        ("patch_photo", dict(photo_id=first["id"], body=dict(label=SCRATCH, revision=at(first))),
         lambda args: api.patch(f"{base}/photos/{first['id']}", json=args["body"])),
        ("bulk_move", dict(body=dict(ids(second, third), label=NEW, revisions={row["id"]: at(row) for row in (second, third)})),
         lambda args: api.post(base + "/photos/move", json=args["body"])),
        ("rename_label", dict(label=NEW, body=dict(name="눌림")),
         lambda args: api.patch(base + "/labels", params=dict(label=NEW), json=args["body"])),
        ("rename_label", dict(label=OLD, body=dict(name="통과")),
         lambda args: api.patch(base + "/labels", params=dict(label=OLD), json=args["body"])),
        ("exclude_photos", dict(body=ids(second, third)), lambda args: api.post(base + "/photos/exclude", json=args["body"])),
        ("restore_photos", dict(body=ids(third)), lambda args: api.post(base + "/photos/restore", json=args["body"])),
        ("delete_photo", dict(photo_id=third["id"]), lambda args: api.delete(f"{base}/photos/{third['id']}")),
        ("delete_label", dict(label="눌림"), lambda args: api.delete(base + "/labels", params=dict(label="눌림"))),
        ("delete_photos", dict(body=ids(first, fourth)), lambda args: api.post(base + "/photos/delete", json=args["body"])),
    ]
    changed = [same_as_the_route(project, tool, args, lambda: act(args)) for tool, args, act in steps]
    assert all(changed), dict(zip([tool for tool, *_ in steps], changed))


def test_the_copy_of_marks_is_what_the_route_makes(prelabel_project):  # noqa: F811
    api, pid, base, project, model, target, empty, *_ = prelabel_project
    for asked in ({}, dict(budget=3, photoIds=[target["id"], empty["id"]])):   # the first one measures the model
        job = submit(api, base, modelId=model, **asked)
        assert job_ends(api, pid, job)["state"] == "done"
    found = next(view for row in api.get(base + "/photos").json()["items"]
                 if (view := api.get(f"{base}/photos/{row['id']}/prelabel").json())["batch"] and view["batch"]["proposals"])
    photo, batch = found["photo"], found["batch"]
    used = []
    for number, proposal in enumerate(batch["proposals"]):
        body = dict(action="accept" if number == 0 else "reject", proposalId=proposal["id"], operationId=f"답-{number}",
                    photoVersion=batch["photoVersion"], revision=photo["revision"] + (number > 0))
        same_as_the_route(project, "review_prelabel", dict(photo_id=photo["id"], job_id=job, body=body),
                          lambda: api.post(f"{base}/photos/{photo['id']}/prelabel/{job}/review", json=body))
    confirm = dict(action="confirm", operationId="확인", photoVersion=batch["photoVersion"], revision=photo["revision"] + 1)
    used.append(same_as_the_route(project, "review_prelabel", dict(photo_id=photo["id"], job_id=job, body=confirm),
                                  lambda: api.post(f"{base}/photos/{photo['id']}/prelabel/{job}/review", json=confirm)))
    row = api.get(f"{base}/photos/{photo['id']}/prelabel").json()["photo"]
    body = dict(revision=row["revision"], reviewed=False, boxes=[
        {key: box[key] for key in ("id", "cls", "x", "y", "w", "h")} for box in row["boxes"]])
    used.append(same_as_the_route(project, "put_annotation", dict(photo_id=photo["id"], body=body),
                                  lambda: api.put(f"{base}/photos/{photo['id']}/annotation", json=body)))
    assert used == [True, True]   # confirmed, the class is in use; taken back, it is not


@pytest.mark.usefixtures("opened_release")
def test_an_unread_model_is_no_hold_of_the_photos(held, monkeypatch):
    held.new_label(held.place.scratches()[0])
    state = catalogue(held.project)
    monkeypatch.setattr(designation, "unlearned", lambda *args: designation.UNREAD_RESULTS)
    monkeypatch.setattr(model_manifests, "input_change", lambda *args: None)
    assert pass_holds._model(held.project, state) is None
