"""Fourth reading of the repaired open marks. OM numbers: docs/rebuild/crosscheck-openmarks-2026-12-30.md."""
import errno
import json
import re
import sqlite3
from contextlib import closing, nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend import upgrade_comparison as comparison
from backend.api.v2 import carried, decision_records as ledger, evidence_check, field_evidence as evidence, field_tally, inspection
from backend.api.v2.errors import ApiV2Error
from backend.tests.test_crosscheck_openmarks_2026_12_30 import prepared, server  # noqa: F401
from backend.tests.test_crosscheck_openmarks_second_2026_12_31 import om
from backend.tests.test_crosscheck_openmarks_third_2026_12_31 import night, opened  # noqa: F401
from backend.tests.test_crosscheck_upgrade_merge_2026_12_28 import _comparison_project
from backend.tests.test_field_evidence import confirm, inspect
from backend.tests.test_held_score_recount import project
from backend.tests.test_release_lock_upgrade import model
from backend.tests.test_upgrade_comparison import NEXT, REASON, finding

REPO = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------- what an approval covers (OM22)

def row(judged=8, photos=10, unread=(), **more):
    return model(photos=photos, judged=judged, neitherJudged=photos - judged, unread=list(unread), **more)


def other(**more):
    return row(**{"project": "q", "name": "둘째", "folder": "q", **more})


TOO_FEW = dict(finding(), kind="too_few", photo=None, name=None, before=None, after=None)


@pytest.fixture
def run(tmp_path):
    def go(*models, blocks=(TOO_FEW,), following=NEXT, **more):
        status = comparison.finish(tmp_path, following, dict(models=list(models), blocks=list(blocks), rows=[], rowsTotal=0, **more))
        return status, comparison.recent(tmp_path)[0]

    go.approve = lambda report: comparison.approve(tmp_path, report["id"], "admin", REASON)
    go.data = tmp_path
    return go


SECOND = finding("2.png", "2" * 64)


@pytest.mark.parametrize("later, blocks, says", [
    ([row(unread=["r1", "r2"])], [TOO_FEW], []),
    ([row(unread=["r1"])], [TOO_FEW], []),
    ([row(9, unread=["r1", "r2"])], [], []),
    ([row(unread=["r1", "r3"])], [TOO_FEW], ["r3"]),
    ([row(unread=["r3"])], [TOO_FEW], ["r3"]),
    ([row(7, unread=["r1"])], [TOO_FEW], ["7장"]),
    ([row(unread=["r1"])], [TOO_FEW, SECOND], ["새 차단 항목"]),
    ([row(7, unread=["r3"])], [TOO_FEW, SECOND], ["새 차단 항목", "r3", "7장"]),
    ([row(unread=["r1"]), other(judged=10)], [TOO_FEW], []),
    ([row(unread=["r1"]), other(judged=10, unread=["r1"])], [TOO_FEW], ["둘째", "0건에서 1건"]),
    ([row(unread=["r1"]), other(judged=0)], [TOO_FEW, dict(TOO_FEW, project="q")], ["새 차단 항목"]),
    ([other(judged=10)], [], ["0장"]),
], ids=["equal", "fewer unread", "better", "one other record", "fewer but another record", "fewer photos", "another finding",
        "all three", "new project", "new project with the same number unread", "new project without a comparison", "project gone"])
def test_a_later_run_is_held_to_what_the_approval_showed(run, later, blocks, says):
    status, first = run(row(unread=["r1", "r2"]))
    assert status == comparison.BLOCKED
    run.approve(first)
    status, report = run(*later, blocks=blocks)
    assert status == (comparison.BLOCKED if says else 0), report["notices"]
    told = "\n".join(report["notices"])
    assert all(word in told for word in says), told
    if says:   # and a person can go on from there
        run.approve(report)
        assert run(*later, blocks=blocks)[0] == 0


def test_an_older_report_approved_late_covers_a_run_that_equals_it(run):
    _, older = run(row(unread=["r1"]))
    _, newer = run(row(7, unread=["r2"]))
    run.approve(older)
    assert run(row(7, unread=["r2"]))[0] == comparison.BLOCKED
    assert run(row(unread=["r1"]))[0] == 0
    run.approve(newer)
    assert run(row(unread=["r1"]))[0] == run(row(7, unread=["r2"]))[0] == 0
    assert run(row(7, unread=["r1"]))[0] == comparison.BLOCKED   # two approvals are not added up


def test_the_earlier_release_reads_no_more_out_of_the_new_form(run):
    """Its rule: ``needed <= set(found["covers"])``, asked only where there are findings."""
    _, report = run(row(unread=["r1"]), blocks=[])
    covers = set(run.approve(report)["covers"])
    assert len(covers) == 1 and not {comparison.key(TOO_FEW)} <= covers
    assert all(isinstance(item, str) for item in covers)


def published(run, report):
    """The page of the release that still runs writes the approval: no counts in it."""
    approved = run.approve(report)
    approved["covers"] = [item for item in approved["covers"] if not item.startswith('["judged",')]
    comparison.write_json(run.data / comparison.REPORTS / f"{report['id']}.approval.json", approved, run.data)


def test_an_approval_without_counts_holds_for_a_run_without_gaps(run):
    _, report = run(row(10), blocks=[finding()])
    published(run, report)
    assert run(row(10), blocks=[finding()])[0] == 0
    assert run(row(9), blocks=[finding()])[0] == comparison.BLOCKED
    assert run(row(10, unread=["r1"]), blocks=[finding()])[0] == comparison.BLOCKED


@om(24, "the page of the running release writes approvals the new tool never accepts, and nothing names the terminal")
def test_a_person_who_approves_on_the_page_of_the_running_release_can_go_on(run):
    """During an upgrade the page is served by the earlier release. A run with a gap is refused after every such approval."""
    for _ in range(3):
        status, report = run(row())
        if not status or "터미널" in " ".join(report["notices"]) or "--approve-comparison" in " ".join(report["notices"]):
            return
        published(run, report)
    pytest.fail("\n".join(report["notices"]))


@om(25, "one damaged approval of any release stops every later upgrade, also one without a finding, and leaves no report")
@pytest.mark.parametrize("text", ["", "{", "[]", "{}", '{"next": "%s", "covers": ["[\\"judged\\", [[1]]]"]}' % NEXT],
                         ids=["empty", "cut off", "a list", "no fields", "a count of another form"])
def test_a_damaged_approval_does_not_stop_a_clean_run(run, text):
    folder = run.data / comparison.REPORTS
    folder.mkdir(parents=True)
    (folder / f"20260101T000000000000Z-{NEXT[:12]}.approval.json").write_text(text)
    status, report = run(row(10), blocks=[])
    assert status == 0 and report["result"] == "passed"


@pytest.mark.parametrize("text", ["", "{", "[]", "{}"])
def test_a_damaged_approval_is_never_an_approval(run, text):
    folder = run.data / comparison.REPORTS
    folder.mkdir(parents=True)
    (folder / f"20260101T000000000000Z-{NEXT[:12]}.approval.json").write_text(text)
    try:
        status = run(row())[0]
    except (ValueError, KeyError, TypeError):
        return
    assert status == comparison.BLOCKED


@om(26, "two photos nobody compared were approved, and the same approval covers ninety-two")
def test_an_approval_does_not_cover_more_photos_without_a_comparison(run):
    _, report = run(row(8, 10))
    run.approve(report)
    status, later = run(row(8, 100))
    assert status == comparison.BLOCKED, later["result"]


@om(27, "records without a number are one record, however many they are")
def test_records_without_a_number_are_counted(tmp_path):
    data, _ = _comparison_project(tmp_path)
    with closing(sqlite3.connect(data / "projects/p1/v2" / ledger.FILE)) as db, db:
        db.execute("create table decisions(id text primary key, at text, body text)")
        db.executemany("insert into decisions values(null,?,'{')", [("1",), ("2",), ("3",)])
    target, = comparison.select(data)[0]
    assert len(target["unread"]) == 3, target["unread"]


@om(28, "a refusal names the project by its internal number")
def test_a_refusal_names_the_project_as_people_do(run):
    _, first = run(row(project="0f3c9a"))
    run.approve(first)
    _, later = run(row(7, project="0f3c9a"))
    line, = [line for line in later["notices"] if "줄었습니다" in line]
    assert "부품" in line, line


# ---------------------------------------------------------------- the startup recount (OM20)

def earlier_release(directory, rules=3, each=2):
    """A project with several rules, counted by the earlier release."""
    with ledger.connection(directory) as db:
        for rule in range(rules):
            cfg = dict(evidence.configuration("m", dict(independentDefects=12, independentMisses=0, missRateUpper95=None,
                       threshold=.5 + rule / 10, reason="miss_bound_exceeded"), dict(fieldAuditPercent=100)), target=.5)
            for index in range(each):
                confirm(db, inspect(db, cfg, f"{rule}-{index}", group=f"g{rule}-{index}", score=.9), "NG")
        assert len(evidence_check.keys(db)) == rules
        db.execute("delete from mes.field_repairs where name=?", (evidence.RECOUNT_REASON,))
        db.execute("drop table mes.field_credit_recounts")
    ledger._sure.clear()


@pytest.mark.parametrize("large", [False, True])
@pytest.mark.parametrize("damaged", [0, 2])
def test_each_sentence_of_the_recount_counts_to_its_own_end(tmp_path, monkeypatch, large, damaged):
    earlier_release(tmp_path)
    with sqlite3.connect(tmp_path / ledger.FILE) as db:
        for index in range(damaged):
            db.execute("update decisions set body=json_set(body,'$.fieldAssignment','?') where id=?", (f"{index}-0",))
        records = db.execute("select count(*) from decisions").fetchone()[0]
    monkeypatch.setattr(evidence_check, "large", lambda db: large)
    monkeypatch.setattr(field_tally, "PROGRESS_EVERY", 1)
    said = []
    with evidence.together(progress=lambda done, total: said.append((done, total, evidence.recount_message()))):
        with ledger.connection(tmp_path):
            pass
    lists = {}
    for done, total, text in said:
        rule, unit, of, to = re.fullmatch(r"(집계 기준 [\d,]+/[\d,]+) · (판정 기록|부품 묶음) ([\d,]+)[건개] 가운데 ([\d,]+)[건개]를? ?.*", text
                                          .replace("건을", "건")).groups()
        assert (int(to), int(of)) == (done, total), text
        lists.setdefault((rule, unit), []).append((done, total))
    assert len({rule for rule, _ in lists}) == 3
    assert {unit for _, unit in lists} == ({"판정 기록", "부품 묶음"} if large else {"판정 기록"})
    for name, steps in lists.items():
        assert steps == [(n, steps[0][1]) for n in range(1, steps[0][1] + 1)], (name, steps)
        assert steps[0][1] <= records


@om(29, "a stop is no longer asked for between the rules of a recount")
def test_a_stop_between_two_small_rules_ends_the_recount(tmp_path):
    directory = project(tmp_path, "p1")
    earlier_release(directory)
    asked = []

    def stop():
        asked.append(1)
        return True

    with pytest.raises(carried.Stopped):
        carried.ensure(opened(directory), stop=stop)
    assert asked


# ---------------------------------------------------------------- the sentence about a restart (OM21)

def refused_copy(monkeypatch, code):
    causes = []
    monkeypatch.setattr(inspection, "_copies_wait", lambda request, db, name, path, cause: causes.append(cause))

    def registered(*_):
        raise OSError(code, "refused")

    monkeypatch.setattr(inspection.registry, "registered", registered)
    writes = SimpleNamespace(store=lambda *_: nullcontext())
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(inspection_writes=writes)))
    try:
        inspection.write_watch_copies(request, dict(id="p"), Path("run"), None, dict(watch=dict(copyTo="보관함")))
    except ApiV2Error as exc:
        return causes, exc.message
    return causes, ""


@pytest.mark.parametrize("code, says", [(errno.EROFS, True), (errno.ENOSPC, False), (errno.EDQUOT, False)])
def test_a_restart_is_named_for_the_restriction_and_not_for_a_full_disk(monkeypatch, code, says):
    causes, message = refused_copy(monkeypatch, code)
    assert causes == ["unavailable" if says else "full"] and ("서비스를 다시 시작" in message) is says


@om(30, "a missing right and a file in the place of the folder are answered with a restart")
@pytest.mark.parametrize("code", [errno.EACCES, errno.ENOTDIR, errno.ESTALE], ids=errno.errorcode.get)
def test_a_restart_is_not_named_where_it_cannot_help(monkeypatch, code):
    """The restriction of the service answers EROFS. These three have another cause."""
    _, message = refused_copy(monkeypatch, code)
    assert message and "서비스를 다시 시작" not in message, message


# ---------------------------------------------------------------- the guide and the scripts (OM18, OM19)

@pytest.mark.parametrize("answer", ["", "unknown"])
def test_an_empty_or_unknown_state_writes_nothing(night, answer):  # noqa: F811
    night.unit.write_text(answer + "\n")
    refused = night.restore("--new-installation")
    assert refused.returncode == 78 and not night.data.exists(), refused.stderr


def test_the_commands_of_the_guide_exist():
    said = (REPO / "deploy/restore").read_text(encoding="utf-8")
    server = (REPO / "backend/team_server.py").read_text(encoding="utf-8")
    for option in re.findall(r"--[a-z]+", said[said.index("deploy/run"):said.index("를 실행하십시오")]):
        assert f"add_argument('{option}'" in server, option
    assert "start|stop|" in (REPO / "deploy/teamctl").read_text(encoding="utf-8")
    assert (REPO / "deploy/modu-team-backup.timer").is_file()


@om(32, "a scheduled backup that already runs starts the service again in the middle of a manual copy")
def test_the_guide_waits_for_a_backup_that_runs_already():
    """`systemctl stop` of a timer leaves the backup it started. That one ends with `deploy/teamctl start`."""
    assert "trap resume EXIT" in (REPO / "deploy/backup").read_text(encoding="utf-8")
    paragraph, = [line for line in (REPO / "docs/deploy.md").read_text(encoding="utf-8").splitlines()
                  if line.startswith("데이터 폴더를 복사하거나 다시 놓을 때는")]
    assert "modu-team-backup.service" in paragraph, paragraph
