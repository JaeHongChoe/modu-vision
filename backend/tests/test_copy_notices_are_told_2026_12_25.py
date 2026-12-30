"""What waits for an administrator is not hidden from the administrator (screen walk 2026-12-25, A1 to A3).

A copy folder that nobody has confirmed holds every new copy. The operation page says so; so do the administrator's summary,
the first page of whoever manages the project, and the list of folders the pages of an inspection read."""
import time

import pytest

from backend.api.v2 import access, folder_facts, home_summary, inspection_folders as folders, live_copies as copies, server_setup, unstarted
from backend.tests.test_copy_folder_mark_2026_12_24 import due, earlier_version
from backend.tests.test_crosscheck_allowed_folders_2026_12_20 import isolated, local  # noqa: F401
from backend.tests.test_crosscheck_allowed_folders_round2_2026_12_22 import line, reject, sorted_pass  # noqa: F401
from backend.tests.test_crosscheck_paths import until
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_pass_copy_place_2026_12_22 import no_round_by_itself  # noqa: F401
from backend.tests.test_pass_copy_publications_2026_12_22 import base_of


def alerts(api):
    return api.get("/api/v2/server/admin-summary").raise_for_status().json()["alerts"]


def holds(api, run):
    return api.get(base_of(run) + "/inspection-folders").raise_for_status().json().get("outputHolds")


def home(api, project):
    return next(row for row in api.get("/api/v2/home").raise_for_status().json()["items"] if row["projectId"] == project["id"])


def test_a_folder_that_waits_for_an_administrator_is_told_wherever_it_is_used(line):  # noqa: F811
    api, project, run, share, _, registration = line
    said = alerts(api)
    assert (said["copyFolders"], said["copyNotices"], said["affectedProjects"]) == ([], 0, [])
    assert holds(api, run) is None and home(api, project)["copyFolderHold"] is None
    earlier_version(project)
    until(lambda: due(api, run) == {"검사": "unconfirmed"})
    said = alerts(api)
    assert said["copyFolders"] == ["검사"] and [row["id"] for row in said["affectedProjects"]] == [project["id"]]
    assert holds(api, run) == {"검사": "unconfirmed"} and home(api, project)["copyFolderHold"] == "unconfirmed"
    api.post(registration + "/confirm-output").raise_for_status()
    assert holds(api, run) is None
    until(lambda: due(api, run) is None)
    said = alerts(api)
    assert (said["copyFolders"], said["copyNotices"], said["affectedProjects"]) == ([], 0, [])
    assert home(api, project)["copyFolderHold"] is None


@pytest.mark.usefixtures("opened_release")
def test_a_pass_copy_that_waits_for_a_person_is_counted(sorted_pass):  # noqa: F811
    api, project, run, _, _, _, copy = sorted_pass
    copy.unlink()
    reject(api, run, project)
    waiting = copies.issues(project)
    assert waiting and waiting["missing"] == 1
    said = alerts(api)
    assert said["copyNotices"] == 1 and said["copyFolders"] == [] and said["projectsWithIssues"] == 1


@pytest.mark.parametrize("found, expected", [
    (None, ((), 0)),
    (dict(waiting=2, inPassFolder=2, moved=9, acknowledged=4, notCompared=None), ((), 2)),
    (dict(notCompared=dict(folders=[dict(folder="a", reason="unconfirmed"), dict(folder="b", reason="missing"),
                                    dict(folder="c", reason="other"), dict(folder="d", reason="no_answer")], inspections=2)),
     (("a", "b", "c"), 3)),
    (dict(settingsUnreadSince="2026-12-25T00:00:00Z"), ((), 1)),
    *((dict({state: 1}), ((), 1)) for state in copies._FOR_A_PERSON),
])
def test_every_part_of_the_notice_is_counted_once(found, expected):
    assert server_setup._copy_notices(found) == expected


def test_a_project_with_an_unreadable_inspection_is_no_project_without_notices(line, monkeypatch):  # noqa: F811
    api, project, *_ = line
    monkeypatch.setattr(unstarted, "unreadable_inspections", lambda project: {"a": "2026-12-25T00:00:00Z"})
    said = alerts(api)
    assert said["stoppedProjects"] == 1 and said["projectsWithIssues"] == 1


def test_only_whoever_manages_the_project_reads_it_on_the_first_page(line, monkeypatch):  # noqa: F811
    _, project, *_ = line
    monkeypatch.setattr(copies, "open_questions", lambda project: dict(
        since="", inspections=0, folders=[dict(folder="a", reason="no_answer"), dict(folder="b", reason="other")]))
    for role, told in (("admin", "other"), ("manager", "other"), ("inspector", None), ("labeller", None)):
        with monkeypatch.context() as patch:   # (whoever stops the watch afterwards is the administrator again)
            patch.setattr(access, "role", lambda state, actor, role=role: role)
            assert home_summary.summarize(project, None)["copyFolderHold"] == told, role


@pytest.mark.parametrize("how, why", [("gone", "missing"), ("another", "other"), ("closed", "no_answer"), ("silent", "no_answer")])
def test_every_reason_why_a_folder_takes_nothing(line, monkeypatch, how, why):  # noqa: F811
    api, _, run, share, *_ = line
    mark = share / "out" / folders.MARK
    if how == "gone":
        mark.unlink()
    elif how == "another":
        mark.write_text(folders._MARK_TEXT.format("0" * 32), encoding="utf-8")
    elif how == "closed":
        (share / "out").rename(share / "elsewhere")
    else:
        real = folders.open_directory

        def silent(value, kind, **kwargs):
            if kind == "output":
                time.sleep(1.5)
            return real(value, kind, **kwargs)
        monkeypatch.setattr(folder_facts, "ANSWER_SECONDS", .3)
        monkeypatch.setattr(folders, "open_directory", silent)
    assert holds(api, run) == {"검사": why}
