"""Seventh reading of the open marks: the repairs of OM36, OM37, OM39 and OM40, the copies counted in the pass folder (R810), and
what else the operation status counts apart from its list.
OM numbers: docs/rebuild/crosscheck-openmarks-2026-12-30.md."""
import json
import shutil
import sqlite3
from contextlib import closing
from types import SimpleNamespace

import pytest

from backend import upgrade_comparison as comparison
from backend.api.v2 import carried, decision_records, live_copies, record_wait, store
from backend.api.v2.errors import ApiV2Error
from backend.tests.test_copy_folders_follow_2026_12_23 import (PASS, REVIEW, floor, stored_evaluation_pass,  # noqa: F401
                                                               team)
from backend.tests.test_crosscheck_longlocks_third_2026_12_31 import watching, withdrawn  # noqa: F401
from backend.tests.test_crosscheck_openmarks_fifth_2026_12_31 import OK, PAGE, approved, bare, judged, way  # noqa: F401
from backend.tests.test_released_folder_copies_2026_12_22 import released  # noqa: F401
from backend.tests.test_upgrade_comparison import NEXT, check, ledger, tool
from backend.tests.test_upgrade_return_2026_12_22 import lenient, site  # noqa: F401


def project_of(way):
    path, = way.data.glob("projects/*/project.json")
    return path


def rewrite(path, **fields):
    path.write_text(json.dumps(json.loads(path.read_text(encoding="utf-8")) | fields), encoding="utf-8")


# ---------------------------------------------------------------- OM36: another unread row in the position of an approved one

def put(way, position, number, at="9999"):
    with ledger(way.data) as db:
        bare(db)
        db.execute("delete from decisions where cast(body as text)='{'")
        db.execute("insert into decisions(rowid,id,at,body) values(?,?,?,'{')", (position, number, at))


@pytest.mark.parametrize("first, second, goes_on", [("r1", "r2", False), (None, "r2", False), ("r1", None, False),
                                                    ("r1", b"r1", True), ("r1", "r1", True), (None, None, True)])
def test_another_unread_row_takes_the_position_of_the_approved_one(way, first, second, goes_on):
    """The position tells rows of one run apart. Two runs are compared by the shown number: only a row that reads the same
    goes on, and the report, the page and the terminal then say the same as the approved ones."""
    put(way, 9000, first)
    before = approved(way)
    put(way, 9000, second, "9998")
    status, (after,), said = way.run()
    number = "번호 없음" if second is None else "r2" if second == "r2" else "r1"
    assert after["unreadRecords"][0]["records"] == [number] and f"기록 1건({number})" in said
    if goes_on:
        assert status == 0 and after["result"] == "overridden" and "관리자가 승인해 계속합니다" in said
        assert after["unreadRecords"] == before["unreadRecords"]
    else:
        assert status == comparison.BLOCKED
        assert any("승인할 때와 달리" in line and f"1건 있습니다({number})" in line for line in after["notices"])


def test_an_approved_row_at_another_position_is_the_same_one(way):
    """A ledger that was packed or copied row by row gives new positions."""
    put(way, 9000, "r1")
    approved(way)
    put(way, 9500, "r1")
    assert way.run()[0] == 0


# ---------------------------------------------------------------- OM37: a copy whose number is not known

def copied(way, manifest):
    folder = project_of(way).parent
    copy = folder.with_name(folder.name + "-copy")
    shutil.copytree(folder, copy)
    if manifest is None:
        (copy / "project.json").unlink()
    else:
        (copy / "project.json").write_bytes(manifest)
    return copy


@pytest.mark.parametrize("manifest", [b"{", b"\xff\xfe", b"[]", b"{}", b'{"id":["a"]}'])
def test_a_copy_that_cannot_say_its_number_is_named_and_its_approval_ends_once_it_can(way, tmp_path, manifest):
    """An unreadable identity stops both the preflight and a missing comparison, even for an older report."""
    _, (older,), _ = way.run(a=OK)
    copy, cause = copied(way, manifest), tmp_path / "cause"
    whole = copy.with_name(copy.name.removesuffix("-copy")) / "project.json"
    assert check(way.data, "--cause", cause) == comparison.NOT_APPROVABLE
    assert tool(way.data, "missing", NEXT, "capture_failed", "--cause", cause) == comparison.NOT_APPROVABLE
    page = way.client.get(PAGE).json()
    report = page["reports"][0]
    assert report["approvalUnavailable"] and copy.name in page["projectConflict"]
    assert page["unreadableProjects"] == [copy.name] and page["projectConflict"] in report["notices"]
    assert way.approve(report).status_code == way.approve(older).status_code == 409 and not way.files()
    shutil.copy(whole, copy / "project.json")
    assert check(way.data, "--cause", cause) == tool(way.data, "missing", NEXT, "capture_failed") == 5
    assert way.client.get(PAGE).json()["projectConflict"]


def test_a_copy_without_its_project_file_blocks_the_backup(way):
    copied(way, None)
    assert check(way.data) == comparison.NOT_APPROVABLE
    assert way.client.get(PAGE).json()["reports"][0]["approvalUnavailable"]


def test_a_duplicate_beside_an_unreadable_folder_is_told_first(way):
    copy = copied(way, project_of(way).read_bytes())
    broken = copy.with_name("line-b-0badc0de")
    broken.mkdir()
    (broken / "project.json").write_text("{")
    assert check(way.data) == 5
    report = way.client.get(PAGE).json()["reports"][0]
    assert report["approvalUnavailable"] and way.approve(report).status_code == 409


def both(site):  # noqa: F811
    folder = site.ledger.parents[1]
    copy = folder.with_name(folder.name + "-copy")
    shutil.copytree(folder, copy)
    return folder, copy


def test_the_real_upgrade_beside_a_copy_that_cannot_say_its_number(site):  # noqa: F811
    """No switch happens while the copy lies there: the folder is named, and the previous version goes on."""
    folder, copy = both(site)
    (copy / "project.json").write_text("{")
    release = lenient(site)
    first = site.upgrade(release)
    report = site.report()
    if first.returncode != comparison.NOT_APPROVABLE or copy.name not in first.stdout or site.calls() != ["start"]:
        pytest.fail(first.stdout + first.stderr)
    with pytest.raises(ValueError, match="project.json"):
        comparison.approve(site.data, report["id"], "admin", "사본의 설정이 깨진 것을 확인함")
    assert not comparison.approval(site.data, report["id"])
    second = site.upgrade(release)
    if (site.head(), site.health()) != (site.previous, 200) or copy.name not in second.stdout or site.calls() != ["start"]:
        pytest.fail(second.stdout + second.stderr)
    assert second.returncode == comparison.NOT_APPROVABLE
    assert "--approve-comparison" not in first.stderr + second.stderr, second.stderr


def test_the_script_never_suggests_an_approval_beside_a_duplicate(site):  # noqa: F811
    """The check ends before it looks at the folders: the number of photos is set to a value it refuses."""
    folder, copy = both(site)
    done = site.upgrade(lenient(site), MV_COMPARE_PHOTOS="5")
    said = done.stdout + done.stderr
    if done.returncode != 5 or f"‘{copy.name}’" not in said or site.calls() != ["start"] or site.head() != site.previous:
        pytest.fail(said[-3000:])
    assert "--approve-comparison" not in said, said[-1500:]


@pytest.mark.parametrize("new_project", [False, True], ids=["number only", "whole project"])
def test_a_duplicate_found_after_the_switch_returns_and_its_report_says_so(site, new_project):  # noqa: F811
    folder = site.ledger.parents[1]
    copy = folder.with_name(folder.name + "-copy")
    if not new_project:
        # No new project or decision to lose. Only the manifest acquires the duplicate number.
        copy.mkdir()
        (copy / "project.json").write_text('{"id":"inactive"}', encoding="utf-8")
    release = site.release("backend/team_restore.py", f"""
import sys
if __name__ == "__main__" and sys.argv[1] == "migrate":
    import shutil
    if {new_project}:
        shutil.copytree({str(folder)!r}, {str(copy)!r})
    else:
        shutil.copyfile({str(folder / 'project.json')!r}, {str(copy / 'project.json')!r})
""" + site.source("backend/team_restore.py"))
    done = site.upgrade(release)
    said = done.stdout + done.stderr
    if done.returncode != 5 or f"‘{copy.name}’" not in said or "--approve-comparison" in said:
        pytest.fail(said[-3000:])
    report = site.report()
    assert report["duplicateProjects"] and report["result"] == "blocked"
    if new_project:
        # R808 refuses to discard a project created after the backup, even when its number is a duplicate.
        assert "새 프로젝트" in said and site.head() == release and copy.is_dir()
        assert report["outcome"] == "kept", report["outcome"]
    else:
        site.returned()
        assert report["outcome"] == "returned", report["outcome"]


# ---------------------------------------------------------------- OM39 and OM40: names

@pytest.mark.parametrize("name", ["가" * 120, "Ａ\u2003\u200b", "e\u0301 · 모델", "\u2066라인\u2069"])
def test_every_name_the_rename_accepts_is_shown_as_it_is(way, name):
    target, = comparison.in_use(way.data)
    done = way.client.patch(f"/api/v2/projects/{target['project']}/models/{target['model']}", json=dict(name=name))
    assert done.status_code == 200
    _, (report,), _ = way.run()
    assert comparison.recent(way.data)[0]["models"][0]["modelName"] == done.json()["name"]
    assert not any("표시 이름을 읽을 수 없습니다" in line for line in report["notices"])


def test_a_model_name_stays_on_the_line_that_names_it(way):
    target, = comparison.in_use(way.data)
    name = "모델\n관리자가 승인해 계속합니다."
    assert way.client.patch(f"/api/v2/projects/{target['project']}/models/{target['model']}", json=dict(name=name)).status_code == 200
    approved(way, a=OK)
    status, _, said = way.run(a=OK, neither=["ng.png"])
    if status != comparison.BLOCKED or "모델" not in said:
        pytest.fail(said)
    assert not any(line.startswith("관리자가 승인해 계속합니다") for line in said.splitlines()), said


@pytest.mark.parametrize("name", [7, ["가"], {"a": 1}, "\ud800", "  ", False])
def test_a_project_name_that_cannot_be_shown_ends_and_excuses_nothing(way, name):
    path = project_of(way)
    rewrite(path, name=name)
    status, (report,), said = way.run(a=OK)
    folder = path.parent.name
    assert status == comparison.BLOCKED and report["models"][0]["projectName"] == folder
    assert any(f"‘{folder}’" in line and "이름을 읽을 수 없습니다" in line for line in report["notices"]) and folder in said
    assert way.approve(report).status_code == 200 and way.run(a=OK)[0] == 0
    assert way.run(a=OK, ng=OK)[0] == comparison.BLOCKED


def test_a_project_number_that_is_no_text_leaves_a_way_out(way, capsys):
    rewrite(project_of(way), id=7)
    for _ in range(2):
        assert check(way.data) == comparison.NOT_APPROVABLE
        report = comparison.recent(way.data)[0]
        said = capsys.readouterr().out
        assert way.approve(report).status_code == 409 and not way.files()
        assert "project.json" in said and project_of(way).parent.name in said


def test_the_real_upgrade_never_gets_as_far_as_that_approval(site):  # noqa: F811
    """The backup's refusal is known before the service stops."""
    rewrite(site.ledger.parents[1] / "project.json", id=7)
    done = site.upgrade(lenient(site))
    assert done.returncode == comparison.NOT_APPROVABLE and "프로젝트 정보 또는 등록 위치를 확인할 수 없습니다" in done.stdout
    assert "project.json" in done.stdout and "--approve-comparison" not in done.stderr
    assert site.head() == site.previous and site.health() == 200 and site.calls() == ["start"]
    assert site.report()["outcome"] == "stopped" and not site.report()["approval"]


# ---------------------------------------------------------------- R810: the count, the mark of a row, and one version

@pytest.fixture
def copies(tmp_path):
    project = {"id": "p1", "task": "classification", "project_dir": str(tmp_path)}
    store.v2_dir(project).mkdir()
    with decision_records.connection(store.v2_dir(project)):
        pass

    def add(pid, state=live_copies.FAILED, detail=None, label=PASS, entering=0, target=REVIEW, left=None, leaves=None, ack=None,
            snapshot="", record=True):
        with closing(sqlite3.connect(store.v2_dir(project) / decision_records.FILE, timeout=0)) as db, db:
            if record:
                db.execute("""insert into copy_files(run,pid,snapshot,folder,name,photo,label,published,at,entering)
                              values('run',?,?,'out','a.png','a.png',?,1,'2026',?)""", (pid, snapshot, label, entering))
            db.execute("""insert into live_copy_returns(run,pid,name,photo,folder,state,target,at,detail,leftAt,leaves,ackAt,publication)
                          values('run',?,'a.png','a.png','out',?,?,'2026',?,?,?,?,?)""",
                       (pid, state, target, detail, left, leaves, ack, snapshot))

    return SimpleNamespace(project=project, add=add)


def test_every_state_is_marked_and_counted_alike(copies, monkeypatch):
    """Every combination of what the condition reads, over pages of seven."""
    details = (None, live_copies.NOT_FLUSHED + PASS, live_copies.NOT_FLUSHED + REVIEW, live_copies.PLACE_CHANGED, live_copies.PLACE_UNKNOWN,
               live_copies.RELEASED, "PermissionError")
    pid = 0
    for state in (live_copies.PENDING, live_copies.FAILED, live_copies.MISSING, live_copies.UNCLEAR):
        for detail in details:
            for label, entering in ((PASS, 0), (REVIEW, 0), (REVIEW, 1), (None, 0)):
                for more in ({}, dict(target=PASS), dict(left="2026"), dict(left="2026", leaves=REVIEW + "/a.png"), dict(ack="2026"),
                             dict(record=False), dict(snapshot="s")):
                    pid += 1
                    copies.add(pid, state, detail, label, entering, **more)
    monkeypatch.setattr(live_copies, "SHOWN", 97)
    rows, offset = [], 0
    while offset is not None:
        page = live_copies.issues(copies.project, offset=offset)
        rows, offset = rows + page["items"], page["next"]
    marked = [row["photoId"] for row in rows if row["inPassFolder"]]
    assert len(set(marked)) == len(marked) == page["inPassFolder"] > 50 and len(rows) > 400
    with decision_records.connection(store.v2_dir(copies.project)) as db:
        photos = [dict(id=number) for number in range(1, pid + 1)]
        live_copies.withdrawal_warnings(db, "run", items=photos)
    warned = [row["photoId"] for row in rows if row["warnsPhoto"]]
    assert all(row["warnsPhoto"] for row in rows if row["inPassFolder"])
    assert set(warned) - set(marked)  # This setup includes missing copies of withdrawn passes.
    assert len(warned) == page["warnsPhoto"]
    assert {row["id"] for row in photos if row.get("passCopyWarning")} == set(warned)


@pytest.mark.parametrize("tries", [1, 2, 3, 9])
@pytest.mark.parametrize("before", ["select shown,count(*),sum(in_pass_folder)", "publication, finding limit ? offset ?"])
def test_a_page_is_of_one_version_or_there_is_none(copies, monkeypatch, tries, before):
    """A second process commits between two statements of a try, the last time after the count or before the rows."""
    copies.add(1)
    execute, written = record_wait.Ledger.execute, []

    def between(db, sql, *args):
        if before in sql and len(written) < tries:
            written.append(len(written) + 2)
            copies.add(written[-1])
        return execute(db, sql, *args)

    monkeypatch.setattr(record_wait.Ledger, "execute", between)
    if tries >= 3:
        with pytest.raises(ApiV2Error) as refused:
            live_copies.issues(copies.project)
        assert refused.value.code == "record_file_in_use" and refused.value.status == 503 and len(written) == 3
        return
    page = live_copies.issues(copies.project)
    assert len(written) == tries and page["waiting"] == page["inPassFolder"] == len(page["items"]) == tries + 1


@pytest.mark.parametrize("withdrawn", ["released"], indirect=True)
def test_a_released_folder_with_the_file_in_it_counts(withdrawn):  # noqa: F811
    state, api, base, _, project = withdrawn
    issues = api.get(base + "/operations-status").raise_for_status().json()["passCopyIssues"]
    row, = issues["items"]
    if row["state"] != "released" or row["target"] == PASS:
        pytest.fail(str(row))
    assert row["inPassFolder"] and issues["inPassFolder"] == 1, issues


def test_an_unconfirmed_folder_counts(copies):
    copies.add(1, detail=live_copies.PLACE_UNKNOWN)
    page = live_copies.issues(copies.project)
    if [row["state"] for row in page["items"]] != ["unconfirmed"]:
        pytest.fail(str(page))
    assert page["inPassFolder"] == 1 and page["items"][0]["inPassFolder"], page


# ---------------------------------------------------------------- the order of the copy list (eighth round)

@pytest.mark.parametrize("detail,state", [(None, "waiting"), (live_copies.RELEASED, "released")], ids=["waiting", "released"])
def test_the_first_answer_names_a_file_in_the_pass_folder(copies, detail, state):
    """One such file only. The twenty others are gone: nobody can take them out of any folder."""
    for pid in range(1, live_copies.SHOWN + 1):
        copies.add(pid, live_copies.MISSING)
    copies.add(99, detail=detail)
    first = live_copies.issues(copies.project)
    rest = live_copies.issues(copies.project, offset=first["next"] or 0)["items"]
    both = sorted((row["photoId"], row["state"]) for row in first["items"] + rest)
    assert both == [(pid, live_copies.MISSING) for pid in range(1, 21)] + [(99, state)]
    assert 99 in [row["photoId"] for row in first["items"]], [row["photoId"] for row in first["items"]]


def test_the_order_neither_adds_nor_drops_a_row(copies, monkeypatch):
    """All kinds of targets, a row without one among them, over pages of every small size: each row once, the count beside it."""
    pid = 0
    for state in (live_copies.PENDING, live_copies.FAILED, live_copies.MISSING, live_copies.UNCLEAR, live_copies.MOVED):
        for target in (PASS, REVIEW, "불합격", None):
            for left in (None, "2026"):
                pid += 1
                copies.add(pid, state, target=target, left=left)
    for size in (1, 2, 3, 7, 20):
        monkeypatch.setattr(live_copies, "SHOWN", size)
        rows, offset = [], 0
        while offset is not None:
            page = live_copies.issues(copies.project, offset=offset)
            rows, offset = rows + page["items"], page["next"]
        told = [row["photoId"] for row in rows]
        assert len(told) == len(set(told)) == sum(page[state] for state in (*live_copies._FOR_A_PERSON, "waiting")) == 32, (size, told)


# ---------------------------------------------------------------- counts beside their lists

def commits_before(monkeypatch, project, marker, *statements):
    execute, done = record_wait.Ledger.execute, []

    def between(db, sql, *args):
        if marker in sql and not done:
            done.append(1)
            with closing(sqlite3.connect(store.v2_dir(project) / decision_records.FILE, timeout=0)) as other, other:
                for statement in statements:
                    other.execute(statement)
        return execute(db, sql, *args)

    monkeypatch.setattr(record_wait.Ledger, "execute", between)
    return done


def written(project, *statements):
    with decision_records.connection(store.v2_dir(project)) as db:
        for statement in statements:
            db.execute(statement)


LINE = "insert into {}line_copies(id,source_run,decision,state,reason,at) values('{}','run','OK','" + carried.WITHDRAWN + "','x','2026')"


def test_withdrawn_line_passes_name_as_many_as_they_count(copies, monkeypatch):
    written(copies.project, LINE.format("mes.", "a"), LINE.format("mes.", "b"))
    done = commits_before(monkeypatch, copies.project, "select c.id,c.reason,c.at", "delete from line_copies where id='a'")
    _, lines = carried.waiting(copies.project)
    if not done:
        pytest.fail("nothing was written in between")
    assert lines["count"] == len(lines["items"]), lines


def test_returned_decisions_name_as_many_as_they_count(copies, monkeypatch):
    written(copies.project, "insert or replace into mes.carry_index values(1,1,1,1,'2026')",
            "insert into mes.carry_returned values('run',1,'2026')")
    done = commits_before(monkeypatch, copies.project, "from mes.carry_returned c", "update carry_index set returned=returned+1",
                          "insert into carry_returned values('run',2,'2026')")
    found = carried.returned(copies.project)
    if not done:
        pytest.fail("nothing was written in between")
    assert found["count"] == len(found["items"]), found
