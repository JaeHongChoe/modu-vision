"""What the last upgrades changed in the verdicts, the photos the next one is compared on, and the override.

deploy/upgrade writes the reports (backend/upgrade_comparison.py) and keeps the way back (backend/upgrade_return.py).
The screen reads them, lets an administrator pin an inspection as the reference, and lets one accept a report that
blocked the switch, with the password entered again and a written reason.
"""

from datetime import datetime, timedelta
import logging
from pathlib import Path
import shlex
import sqlite3
import threading
from typing import Annotated, Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from backend import upgrade_comparison as comparison, upgrade_return
from backend.assistant.catalogue import policy
from .errors import ApiV2Error

router = APIRouter()
SHOWN = 200          # findings and changed photos of one report on the screen; the file on the server has more
PINNED_MOST = 5000   # photos of a pinned inspection: the service is stopped while they are judged twice
_pinning = threading.Lock()

Finding = Literal["new_pass", "pass_unknown", "pass_released", "not_compared", "too_few", "no_photos", "reference_missing",
                  "model_changed", "capture_failed", "comparison_failed"]
Outcome = Literal["stopped", "opened", "returned", "kept", "return_failed", "returned_by_person"]


class UpgradeModelCheck(BaseModel):
    projectId: str
    projectName: str
    modelId: str
    basis: Literal["pinned", "recent", "other_model", "registered"]
    photos: int
    notPassed: int = Field(description="Photos of the set whose verdict at the time of the record was a reject or a re-check.")
    judged: int
    unchanged: int
    heldCandidates: int | None = None  # reports written before the count do not say
    newPass: int
    lostPass: int
    changed: int
    notCompared: int
    neitherJudged: int
    scoreMoved: int
    scoreMovedMost: float


class UpgradeFinding(BaseModel):
    kind: Finding
    projectName: str
    photoName: str | None = None
    before: str | None = None
    after: str | None = None
    cause: str | None = Field(default=None, description="Why there was no comparison.")


class UpgradeUnreadRecords(BaseModel):
    """Judgements of one project that could not be read: they were left out, and no approval speaks for them."""
    projectId: str
    projectName: str
    total: int
    records: list[str]


class UpgradeChangedPhoto(BaseModel):
    kind: Literal["new_pass", "not_compared", "both_none", "lost_pass", "changed"]
    projectName: str
    photoName: str
    before: str
    after: str
    scoreBefore: float | None = None
    scoreAfter: float | None = None


class UpgradeApproval(BaseModel):
    by: str
    at: datetime
    reason: str


class UpgradeReport(BaseModel):
    id: str
    release: str
    at: datetime
    result: Literal["passed", "blocked", "overridden"]
    outcome: Outcome | None = None
    models: list[UpgradeModelCheck]
    findings: list[UpgradeFinding]
    findingsTotal: int
    photos: list[UpgradeChangedPhoto]
    photosTotal: int
    unreadRecords: list[UpgradeUnreadRecords] = Field(default_factory=list)
    withoutComparison: bool = Field(
        default=False, description="Nothing was compared. Approving this report switches without any comparison.")
    notices: list[str] = Field(default_factory=list, description="What the release changes whatever the comparison found.")
    approval: UpgradeApproval | None = None
    approvalUnavailable: bool = Field(default=False, description="This report cannot be approved even after the folders are fixed.")


class UpgradeReference(BaseModel):
    projectId: str
    projectName: str
    modelId: str
    runId: str | None = Field(default=None, description="The pinned inspection; null: the most recent judged photos.")
    photos: int | None = None
    pinnedAt: datetime | None = None
    pinnedBy: str | None = None
    readable: bool = True


class UpgradeKeptCopy(BaseModel):
    """The previous code and data, kept on the server for a return."""
    previous: str
    release: str
    keptAt: datetime
    openedAt: datetime | None = Field(default=None, description="From here on only a person decides about a return.")
    expiresAt: datetime | None = None
    command: str


class UpgradeComparisons(BaseModel):
    teamInstall: bool
    recentPhotos: int
    notPassedPhotos: int
    references: list[UpgradeReference]
    unreadableProjects: list[str] = Field(
        default_factory=list, description="Folders of the projects whose settings or reference could not be read.")
    reports: list[UpgradeReport]
    projectConflict: str | None = Field(default=None, description="Project folders currently prevent all approvals.")
    unreadable: int = Field(default=0, description="Reports that could not be read.")
    kept: UpgradeKeptCopy | None = None


class UpgradeOverride(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=1000)]
    # Never stored or logged.
    password: str | None = Field(default=None, max_length=1024)


class UpgradeReferenceChange(BaseModel):
    expectedRunId: str | None = None
    model_config = ConfigDict(extra="forbid")
    runId: str | None = Field(default=None, pattern="^[a-f0-9]{32}$")


def data_root(request):
    return Path(request.app.state.project_dir).resolve().parent


def _team(request):
    return hasattr(request.app.state, "team_accounts")


def _report(root, facts):
    changed = [UpgradeChangedPhoto(
        kind=row["what"], projectName=row["projectName"], photoName=row["name"], before=comparison.shown(row["before"]),
        after=comparison.shown(row["after"]), scoreBefore=row["before"].get("score"), scoreAfter=row["after"].get("score"))
        for row in facts["rows"][:SHOWN]]
    approval = facts.get("approval") or comparison.approval(root, facts["id"])
    return UpgradeReport(
        id=facts["id"], release=facts["next"], at=facts["at"], result=facts["result"], outcome=facts.get("outcome"),
        models=[UpgradeModelCheck(projectId=row["project"], projectName=row["name"], modelId=row["model"],
                                  **{name: row[name] for name in UpgradeModelCheck.model_fields if name in row})
                for row in facts["models"]],
        findings=[UpgradeFinding(kind=row["kind"], projectName=row["projectName"], photoName=row.get("name"),
                                 before=row.get("before"), after=row.get("after"), cause=row.get("cause"))
                  for row in facts["blocks"][:SHOWN]],
        findingsTotal=len(facts["blocks"]), photos=changed, photosTotal=facts["rowsTotal"],
        unreadRecords=[UpgradeUnreadRecords(projectId=row["project"], projectName=row["name"], total=len(row["records"]),
                                            records=row["records"][:SHOWN]) for row in comparison.unread_records(facts)],
        withoutComparison=bool(comparison.without_comparison(facts)),
        notices=facts.get("notices") or [], approvalUnavailable=bool(comparison.approval_problem(facts)),
        approval=UpgradeApproval(**{name: approval[name] for name in ("by", "at", "reason")}) if approval else None)


def start(app):
    """Remove the kept copy when its days are over, on every installation: a scheduled backup is optional."""
    root, stop = Path(app.state.project_dir).resolve().parent, app.state.inspection_shutdown

    def loop():
        while not stop.is_set():
            try:
                if upgrade_return.expire_data(root, upgrade_return.keep_days()):
                    logging.info("업그레이드 전 버전으로 되돌리기 위한 사본의 보관 기간이 지나 지웠습니다.")
            except Exception:
                logging.exception("되돌리기용 사본의 보관 기한 점검 실패")
            stop.wait(3600)

    thread = threading.Thread(target=loop, name="UpgradeCopyRetention", daemon=True)
    thread.start()
    from . import decision_records
    decision_records.background(app, thread)


def _kept(root):
    facts = upgrade_return.record(root)
    if facts is None:
        return None
    days = upgrade_return.keep_days()
    opened = datetime.fromisoformat(facts["openedAt"]) if facts["openedAt"] else None
    checkout = Path(facts["checkout"])
    return UpgradeKeptCopy(
        previous=facts["previous"], release=facts["next"], keptAt=facts["keptAt"], openedAt=opened,
        expiresAt=opened + timedelta(days=days) if opened else None,
        command=f"MV_DATA={shlex.quote(str(root))} {shlex.quote(str(checkout / 'deploy' / 'upgrade'))} --return "
                f"{shlex.quote(str(checkout))} {shlex.quote(str(checkout / 'deploy' / 'teamctl'))}")


def overview(request):
    root = data_root(request)
    if not _team(request):
        return UpgradeComparisons(teamInstall=False, recentPhotos=comparison.RECENT, notPassedPhotos=comparison.NOT_PASSED,
                                   references=[], reports=[])
    try:
        unread, copies, invalid = [], [], []
        pins, targets = comparison.references(root), comparison.in_use(root, unread, copies=copies, invalid=invalid)
        problem = comparison.approval_problem(dict(duplicateProjects=copies, invalidProjects=invalid))
        reports = []
        for facts in comparison.recent(root):
            try:
                reports.append(_report(root, facts))
            except (KeyError, TypeError, ValueError, AttributeError):
                continue
        unreadable = len(comparison.report_files(root)) - len(reports)
        kept = _kept(root)
        rows = []
        for target in targets:
            pin = pins.get(target["project"])
            try:
                rows.append(UpgradeReference(
                    projectId=target["project"], projectName=target["name"], modelId=target["model"],
                    **(dict(runId=pin["runId"], photos=pin["photos"], pinnedAt=pin["pinnedAt"], pinnedBy=pin["pinnedBy"],
                            readable=comparison.pinned_size(target, pin["runId"]) == pin["photos"]) if pin else {})))
            except comparison.DAMAGED:
                unread.append(comparison.shown_name(target["folder"].name))
    except (OSError, sqlite3.Error, ValueError, KeyError) as exc:
        raise ApiV2Error(503, "upgrade_comparisons_unreadable",
                         "업그레이드 대조 기록을 읽지 못했습니다. 서버의 데이터 폴더를 확인하십시오.") from exc
    return UpgradeComparisons(teamInstall=True, recentPhotos=comparison.RECENT, notPassedPhotos=comparison.NOT_PASSED,
                               references=rows, unreadableProjects=unread, reports=reports, unreadable=unreadable,
                               projectConflict=str(problem) if problem else None, kept=kept)


@router.get("/server/upgrade-comparisons", openapi_extra=policy("direct", role="admin"))
def upgrade_comparisons(request: Request) -> UpgradeComparisons:
    return overview(request)


@router.post("/server/upgrade-comparisons/{report_id}/approval",
             openapi_extra=policy("direct", UpgradeOverride, role="admin"))
def approve_upgrade_comparison(report_id: str, body: UpgradeOverride, request: Request) -> UpgradeComparisons:
    """Accept exactly the findings of one blocked report. The next run for the same release may then go on."""
    from .inspection_folders import reauthenticate

    if not getattr(request.state, "account_session_token", None):
        raise ApiV2Error(403, "forbidden", "관리자 계정으로 로그인한 뒤 승인하십시오.")
    reauthenticate(request, body.password)
    root, actor = data_root(request), request.state.team_actor
    with _pinning:
        try:
            accounts = getattr(request.state, "team_accounts", None) or request.app.state.team_accounts
            comparison.approve(root, report_id, actor["username"], body.reason, accounts=accounts, actor=actor["id"])
        except ValueError as exc:
            raise ApiV2Error(409, "upgrade_comparison_not_approvable", str(exc)) from exc
    return overview(request)


@router.put("/projects/{project_id}/upgrade-reference",
            openapi_extra=policy("direct", UpgradeReferenceChange, role="admin"))
def set_upgrade_reference(project_id: str, body: UpgradeReferenceChange, request: Request) -> UpgradeComparisons:
    """Pin one inspection of the project as the photos every upgrade is compared on, or go back to the recent ones."""
    root = data_root(request)
    if not _team(request):
        raise ApiV2Error(409, "team_install_required", "업그레이드 전후 대조는 팀 서버 설치에서 사용합니다.")
    unread, copies = [], []
    target = next((row for row in comparison.in_use(root, unread, copies=copies) if row["project"] == project_id), None)
    if target is None and copies:
        raise ApiV2Error(409, "upgrade_project_conflict", str(comparison.DuplicateProject(copies)))
    if target is None and any(name.endswith(f"-{project_id}") for name in unread):
        raise ApiV2Error(503, "upgrade_comparisons_unreadable",
                         "프로젝트 설정을 읽지 못했습니다. 서버의 데이터 폴더를 확인하십시오.")
    if target is None:
        raise ApiV2Error(409, "no_operating_model", "운영 모델을 지정한 프로젝트에만 기준 자료를 고정할 수 있습니다.")
    actor = (getattr(request.state, "team_actor", None) or {}).get("username") or "process-token"
    with _pinning:
        pins = comparison.references(root)
        current = pins.get(project_id, {}).get("runId")
        if "expectedRunId" in body.model_fields_set and body.expectedRunId != current:
            raise ApiV2Error(409, "upgrade_reference_changed", "기준 자료가 바뀌었으므로 고정한 검사를 다시 확인하십시오.",
                             details=dict(runId=current))
        if body.runId is None:
            pins.pop(project_id, None)
        else:
            count = comparison.pinned_size(target, body.runId)
            if not count:
                raise ApiV2Error(409, "reference_unreadable",
                                 "이 검사의 사진 원본을 모두 읽을 수 없어 기준 자료로 고정할 수 없습니다. 다른 검사를 선택하십시오.")
            if count > PINNED_MOST:
                raise ApiV2Error(409, "reference_too_large",
                                 f"기준 자료는 사진 {PINNED_MOST:,}장 이하인 검사로 고정하십시오. 이 검사는 {count:,}장입니다.")
            pins[project_id] = dict(runId=body.runId, photos=count, pinnedAt=comparison.now(), pinnedBy=actor)
        comparison.write_json(root / comparison.REFERENCES, dict(version=1, references=pins))
    return overview(request)
