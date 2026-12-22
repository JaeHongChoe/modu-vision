"""A good-label answer is about the labels the person saw. Names alone cannot show that they were exchanged."""
import pytest

from backend.api.v2 import approval_revision, photo_pages, store
from backend.api.v2.routes import project_change_revision
from backend.tests.test_api_v2 import create, imported, png, save_good_label, seen, server, wait  # noqa: F401  (fixtures)


def context(app, path):
    root = next(app.state.project_dir.glob("*-" + path.split("/")[-1]))
    return {"project_dir": str(root), "task": "classification"}


@pytest.fixture
def labelled(server):  # noqa: F811
    app, api = server
    pid = create(api)
    imported(api, pid, labels=("원형", "찍힘"))
    return app, api, f"/api/v2/projects/{pid}"


def rename(api, path, old, new):
    api.patch(f"{path}/labels/{old}", json={"name": new}).raise_for_status()


def refused(api, path, headers, label="원형", code="policy_changed"):
    answer = api.patch(path, headers=headers, json={"normalLabel": label})
    assert (answer.status_code, answer.json()["code"]) == (409, code)
    assert api.get(path).json()["normalLabel"] is None


def test_exchanged_names_are_not_the_labels_that_were_shown(labelled):
    _, api, path = labelled
    before = seen(api, path)
    names = api.get(path + "/photos/counts").json()["counts"]["labels"]
    for old, new in (("원형", "임시"), ("찍힘", "원형"), ("임시", "찍힘")):
        rename(api, path, old, new)
    assert api.get(path + "/photos/counts").json()["counts"]["labels"] == names  # the same names and numbers
    refused(api, path, before)


@pytest.mark.parametrize("change", ["create", "delete", "import", "move"])
def test_creation_and_deletion_of_a_label_make_the_answer_stale(labelled, change):
    _, api, path = labelled
    api.post(path + "/labels", json={"name": "빈 이름"}).raise_for_status()
    before = seen(api, path)
    if change == "create":
        api.post(path + "/labels", json={"name": "긁힘"}).raise_for_status()
    elif change == "delete":
        api.delete(path + "/labels/빈 이름").raise_for_status()
    elif change == "import":
        imported(api, path.split("/")[-1], labels=("긁힘",), per_label=2, offset=50)
    else:
        photo = api.get(path + "/photos").json()["items"][0]
        api.patch(f"{path}/photos/{photo['id']}",
                  json={"label": "긁힘", "revision": photo["revision"]}).raise_for_status()
    refused(api, path, before)
    save_good_label(api, path, "원형").raise_for_status()


def test_an_answer_without_a_revision_is_refused_for_every_choice(labelled):
    _, api, path = labelled
    for choice in ("원형", None):
        refused(api, path, {}, choice, "revision_required")
    assert not api.get(path).json()["normalLabelCleared"]


def test_the_number_is_never_lowered_by_an_older_copy(labelled):
    app, api, path = labelled
    project = context(app, path)
    old = store.read_state(project)
    rename(api, path, "원형", "둥근 것")
    raised = store.metadata(project)[0]["labelRevision"]
    # R6-4: a save made from an older read is refused as a whole, so it cannot lower the number either.
    with pytest.raises(store.ApiV2Error) as refused, photo_pages.connection(project) as db:
        photo_pages.write_metadata(db, project, dict(old, labels=["둥근 것"]))
    assert (refused.value.status, refused.value.code) == (409, "project_changed")
    now = store.metadata(project)[0]
    assert now["labelRevision"] == raised and "둥근 것" in now["labels"]
    # A body that names the present state but an older label number does not lower it.
    with photo_pages.connection(project) as db:
        photo_pages.write_metadata(db, project, dict(old, labels=now["labels"], stateRevision=now["stateRevision"]))
    assert store.metadata(project)[0]["labelRevision"] >= raised


def test_the_assistant_approval_covers_the_labels(labelled):
    app, api, path = labelled
    project = context(app, path)
    args = {"body": {"normalLabel": "원형"}}
    with approval_revision.scope("patch_project", args):
        before = approval_revision.revision(store.read_state(project))
        for old, new in (("원형", "임시"), ("찍힘", "원형"), ("임시", "찍힘")):
            rename(api, path, old, new)
        after = approval_revision.revision(store.read_state(project))
    assert approval_revision.changed(before, after) == ["이름표 목록"]


def test_an_approved_answer_needs_the_reviewed_labels_instead_of_the_settings_revision(labelled):
    """The assistant sends the project it showed for approval in its own header and no If-Match."""
    app, api, path = labelled
    project = context(app, path)
    body = {"normalLabel": "원형"}

    def reviewed():
        with approval_revision.scope("patch_project", {"body": body}):
            return project_change_revision(
                approval_revision.revision(store.read_state(project)), api.get(path).json()["name"])

    def answer(header):
        with approval_revision.scope("patch_project", {"body": body}):
            return api.patch(path, headers={"x-mv-project-review": header}, json=body)

    old = reviewed()
    for before, after in (("원형", "임시"), ("찍힘", "원형"), ("임시", "찍힘")):
        rename(api, path, before, after)
    for header in (old, ""):  # an empty header is not an approval either
        refusal = answer(header)
        assert (refusal.status_code, refusal.json()["code"]) == (412, "revision_changed")
        assert api.get(path).json()["normalLabel"] is None
    answer(reviewed()).raise_for_status()
    assert api.get(path).json()["normalLabel"] == "원형"


def test_every_change_of_the_good_label_is_in_the_history(labelled):
    app, api, path = labelled
    project = context(app, path)
    for choice in ("원형", "원형", None, "찍힘"):
        save_good_label(api, path, choice).raise_for_status()
    rename(api, path, "찍힘", "합격")
    log = [row for row in store.read_state(project)["accessHistory"] if row.get("field") == "normalLabel"]
    assert [(row["previous"], row["value"]) for row in log] == [
        (None, "원형"), ("원형", None), (None, "찍힘"), ("찍힘", "합격")]
    assert all(row["actor"] and row["at"] and row["event"] == "policy_target_changed" for row in log)
