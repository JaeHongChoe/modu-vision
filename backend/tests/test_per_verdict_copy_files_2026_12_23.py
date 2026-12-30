"""A file that a per-verdict copy put in its pass folder is withdrawn by the same rules as a watch's copy (T1 to T8 of
docs/rebuild/crosscheck-allowed-folders-round3-2026-12-22.md): each copy on record by itself, looked for only in the
folder it was put in, and shown to a person while the server cannot take it out."""
import errno
import os
import shutil

import pytest

from backend.api.v2 import decision_records, inspection, live_copies, notice_body, second_check_raise, store
from backend.tests.test_crosscheck_allowed_folders_2026_12_20 import (  # noqa: F401  (fixtures)
    isolated, local,
)
from backend.tests.test_crosscheck_allowed_folders_round2_2026_12_22 import line, reject, sorted_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_pass_copy_place_2026_12_22 import alerts, listen
from backend.tests.test_pass_copy_publications_2026_12_22 import base_of, record
from backend.tests.test_review_claude_allowed_folders_2026_12_22 import replace_folder

pytestmark = pytest.mark.usefixtures("opened_release")


@pytest.fixture
def two_copies(sorted_pass):  # noqa: F811
    """One pass in two pass folders: the watch's, and the one of a per-verdict copy."""
    api, project, run, share, _, registration, watched = sorted_pass
    made = api.post(run + "/copy", json=dict(folder="검사"))
    assert made.status_code == 200, made.text
    exported, = (share / "out" / made.json()["snapshot"] / "합격").glob("*.png")
    return api, project, run, share, registration, watched, exported


def states(project):
    with decision_records.connection(store.v2_dir(project)) as db:
        return {snapshot: (state, detail) for snapshot, state, detail in db.execute(
            "select snapshot,state,detail from mes.live_copy_returns")}


def in_exports(project, run):
    """How many files of per-verdict copies the stored list has in a pass folder, by photo."""
    with decision_records.connection(store.v2_dir(project)) as db:
        return dict(db.execute("select pid,count(*) from mes.copy_files where run=? and snapshot!='' and label='합격' "
                               "group by pid", (run.split("/")[-1],)))


def test_both_copies_leave_and_are_not_counted_any_more(two_copies):
    api, project, run, _, _, watched, exported = two_copies
    assert in_exports(project, run) == {1: 1}
    reject(api, run, project)
    snapshot = exported.parents[1].name
    assert states(project) == {None: ("moved", None), snapshot: ("moved", None)}
    for copy in (watched, exported):
        assert not copy.exists() and (copy.parents[1] / "불합격" / copy.name).is_file()
    assert in_exports(project, run) == {} and live_copies.issues(project) is None
    assert second_check_raise.preview(project, 100)["passFolder"] == 0


def test_another_folder_in_its_place_is_not_the_copy_gone(two_copies):
    api, project, run, share, _, watched, exported = two_copies
    listen(project)
    _, back = replace_folder(share / "out")
    reject(api, run, project)
    issues = live_copies.issues(project)
    assert (issues["waiting"], issues["folderChanged"], issues["missing"]) == (2, 2, 0), issues
    assert in_exports(project, run) == {1: 1}   # what is not known to have left is counted as there
    item = next(item for item in issues["items"] if "/" in item["file"])
    assert record(api, run, item).status_code == 409   # and nobody records it as dealt with
    back()
    live_copies.settle(project, retry=True, wait=None)
    assert not watched.exists() and not exported.exists() and live_copies.issues(project) is None


def test_a_released_folder_names_each_file_and_each_is_recorded_by_itself(two_copies):
    api, project, run, share, registration, watched, exported = two_copies
    listen(project)
    assert api.delete(registration).status_code == 204
    reject(api, run, project)
    place = f"{exported.parents[1].name}/합격/{exported.name}"
    issues = api.get(base_of(run) + "/operations-status").json()["passCopyIssues"]
    assert issues["released"] == 2 and {item["file"] for item in issues["items"]} == {watched.name, place}
    assert {notice["file"] for notice in alerts(project)} == {watched.name, place}
    assert all(notice_body.alert(notice) == notice for notice in alerts(project))   # every field is one that is sent
    assert any(f"그 폴더에서 {place} 파일을 직접" in notice["message"] for notice in alerts(project))
    item = next(item for item in issues["items"] if item["file"] == place)
    # The photo has two open copies: one finding does not cover the other, and none is guessed.
    unnamed = {key: item[key] for key in ("run", "photoId")}
    assert record(api, run, unnamed, removed=True).status_code == 409
    assert record(api, run, item, removed=True).status_code == 200
    left, = live_copies.issues(project)["items"]
    assert left["file"] == watched.name


def test_a_withdrawn_file_of_a_per_verdict_copy_holds_the_registration(two_copies):
    api, project, run, share, registration, watched, exported = two_copies
    _, back = replace_folder(share / "out")
    reject(api, run, project)
    refused = api.delete(registration)
    assert refused.status_code == 409 and refused.json()["code"] == "withdrawn_copies_remain", refused.text
    assert {item["file"] for item in refused.json()["details"]["items"]} == {
        watched.name, f"{exported.parents[1].name}/합격/{exported.name}"}
    back()


@pytest.mark.parametrize("published", [True, False])
def test_an_error_of_the_publication_leaves_no_pass_file_that_nobody_knows_of(sorted_pass, monkeypatch, published):  # noqa: F811
    """The pass files are on record before their folder appears. After an error the record stays exactly when the
    folder is there."""
    api, project, run, share, _, _, _ = sorted_pass
    rename, recorded = os.rename, []

    def failing(source, target, *args, **kwargs):
        if "_복사 " not in str(target):
            return rename(source, target, *args, **kwargs)
        recorded.append(in_exports(project, run))
        if published:
            rename(source, target, *args, **kwargs)
        raise OSError(errno.EIO, "rename")

    with monkeypatch.context() as patch:
        patch.setattr(os, "rename", failing)
        with pytest.raises(OSError):
            api.post(run + "/copy", json=dict(folder="검사"))
    assert recorded == [{1: 1}]
    files = list((share / "out").glob("*_복사 */합격/*.png"))
    assert len(files) == int(published) and in_exports(project, run) == ({1: 1} if published else {})
    assert not [path for path in (share / "out").iterdir() if path.name.startswith(".")]
    reject(api, run, project)
    assert not any(path.exists() for path in files) and live_copies.issues(project) is None


def test_a_copy_whose_whole_folder_is_gone_is_reported_missing(two_copies):
    api, project, run, _, _, _, exported = two_copies
    shutil.rmtree(exported.parents[1])
    reject(api, run, project)
    assert states(project)[exported.parents[1].name] == ("missing", "copy_folder_gone")
    assert live_copies.issues(project)["missing"] == 1


def test_a_copy_without_its_folders_on_record_is_moved_and_left_to_a_person(two_copies):
    """A record that does not say which folder the copy was put in: the file is taken out of the one that is there, and
    whether that was the original nobody but a person can say."""
    api, project, run, _, _, _, exported = two_copies
    with inspection.connection(inspection.home(project) / run.split("/")[-1]) as db:
        for column in ("registration", "output", "inside"):
            db.execute(f"alter table export_copies drop column {column}")
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("update mes.copy_files set registration=null,output=null,inside=null where snapshot!=''")
    reject(api, run, project)
    assert not exported.exists() and (exported.parents[1] / "불합격" / exported.name).is_file()
    assert states(project)[exported.parents[1].name] == ("failed", "output_unconfirmed")
    assert live_copies.issues(project)["unconfirmed"] == 1
