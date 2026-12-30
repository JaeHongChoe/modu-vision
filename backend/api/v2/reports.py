"""Generate durable, downloadable evaluation and inspection reports."""
import contextvars
import json
import logging
import re
import shutil
import threading
from contextlib import nullcontext
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse
from .one_press import Receipt
from pydantic import BaseModel

from backend.assistant.catalogue import policy
from backend.engine.job_state import ACTIVE
from backend.engine.job_store import UnknownJob, ledger
from . import inspection, lifecycle, report_access, report_files, report_tables, routes, store
from .errors import ApiV2Error, not_found
from .operation_time import server_zone

router = APIRouter(prefix="/projects/{project_id}")
_pending = set()
_guard = threading.Lock()
WORKERS = 2
REWRITES = 2   # how often a report is written again because its inspection changed meanwhile: three writings in all
KEPT_CHANGING = "kept_changing"


class KeptChanging(RuntimeError):
    """What decides the passes of the report changed during every writing. Nothing is stored."""


class ReportStatus(Receipt):
    id: str
    state: Literal["accepted","running","completed","failed","interrupted"]
    kind: Literal["model","inspection","evaluation"]
    targetId: str
    createdAt: str | None
    # 보고서를 발행한 시각. 발행한 보고서는 그때의 기록이다: 뒤에 바뀐 판정으로 다시 쓰지 않는다.
    issuedAt: str | None = None
    downloadUrls: dict[str,str] | None = None
    error: str | None = None


def directory(project):
    root = store.v2_dir(project) / "reports"
    if root.is_symlink():
        raise ApiV2Error(409,"artifact_integrity","보고서 폴더를 확인하십시오.")
    return root


def record(project, jid):
    if not re.fullmatch("[a-f0-9]{32}",jid):
        raise not_found("보고서 작업")
    with _guard:
        try:
            row = ledger().record(jid)
        except UnknownJob:
            raise not_found("보고서 작업") from None
        if row["kind"] != "v2_report" or row["project_key"] != project["project_dir"]:
            raise not_found("보고서 작업")
        if row["state"] in ACTIVE and jid not in _pending:
            ledger().transition(jid,row["revision"],"interrupt")
            row = ledger().record(jid)
    return row


def issued(row):
    return routes._iso(row["updated_ns"]) if row["state"] == "completed" else None


def view(project, row):
    spec = json.loads(row["spec_json"])
    jid = row["id"]
    prefix = f"/api/v2/projects/{project['id']}/report-jobs/{jid}"
    completed = row["state"] == "completed"
    downloads = None
    if completed:
        downloads = {"html": prefix + "/html", "xlsx": prefix + "/xlsx"}
        if spec["kind"] == "model" and (directory(project) / jid / "report.csv").is_file():
            downloads["csv"] = prefix + "/csv"
    return ReportStatus(id=jid,state=row["state"],kind=spec["kind"],targetId=spec["targetId"],
                        createdAt=routes._iso(row["created_ns"]), issuedAt=issued(row),
                        downloadUrls=downloads,
                        error="보고서 생성이 중단되었습니다." if row["state"] == "interrupted" else
                              _failure(jid) if row["state"] == "failed" else None)


def _failure(jid):
    payload = next((e["payload"] for e in reversed(ledger().events(jid)) if e["event"] == "fail"), None) or {}
    if payload.get("reason") == report_access.OPEN:
        return report_access.SENTENCE
    if payload.get("reason") == KEPT_CHANGING:
        return ("보고서를 작성하는 동안 판정이나 모델 파일이 계속 바뀌어 발행하지 않았습니다. "
                "잠시 후 다시 생성하십시오.")
    return "보고서를 생성하지 못했습니다."


def _write(stage, title, tables, book=None):
    """``book``: the tables of the spreadsheet, where it holds more than the page."""
    report_files.write_html(stage/"report.html",title,tables)
    report_files.write_xlsx(stage/"report.xlsx",book or tables)


def _inspection_report(request, project, jid, target, stage, publish):
    """Write the report and issue it only when nothing it says changed while it was written; otherwise write it again.
    The last attempt keeps the project's lock from the first read on, so that people who decide all the time cannot
    keep a report from being issued."""
    root = inspection.receipt(project,target)
    for attempt in range(REWRITES + 1):
        with store.project_lock(project) if attempt == REWRITES else nullcontext(), \
                report_tables.issuing(project,root) as issue:
            tables = report_tables.make_inspection(request,project,root,lifecycle.timestamp(),jid)
            _write(stage,tables.cover.title,tables)
            report_access.require_no_open_photo(request,project,"inspection",target)
            if issue(tables,publish):
                return
    raise KeptChanging("What decides the passes of the inspection kept changing while its report was written")


def generate(request, project, jid, spec):
    book = ledger()
    stage = published = None
    try:
        book.transition(jid,book.get(jid).revision,"start")
        lifecycle.check_space(project["project_dir"])
        stage = directory(project) / ("." + jid)
        published = stage.with_name(jid)
        stage.mkdir(parents=True)
        from . import model_manifests

        def publish():
            if spec["kind"] != "inspection":   # asked before its records are held (``_inspection_report``)
                report_access.require_no_open_photo(request,project,spec["kind"],spec["targetId"])
            stage.rename(published)
            book.transition(jid,book.get(jid).revision,"complete")

        with model_manifests.pin(project):
            if spec["kind"] == "inspection":
                _inspection_report(request,project,jid,spec["targetId"],stage,publish)
            elif spec["kind"] == "evaluation":   # a stored sheet never changes: nothing to compare before it is issued
                from . import report_evaluation
                tables, full = report_evaluation.make(request,project,spec["targetId"],lifecycle.timestamp(),jid)
                _write(stage,tables.cover.title,tables,full)
                publish()
            else:
                tables = report_tables.make_model(request,project,spec["targetId"],lifecycle.timestamp(),jid)
                report_files.write_evaluation_csv(stage / "report.csv", tables)
                _write(stage,"모델 결과 보고서",tables)
                publish()
    except Exception as exc:
        logging.getLogger(__name__).exception("Could not generate v2 report %s",jid)
        for path in (stage, published):
            if path is not None:
                shutil.rmtree(path,ignore_errors=True)
        book.transition(jid,book.get(jid).revision,"fail",
                        dict(reason=KEPT_CHANGING) if isinstance(exc,KeptChanging) else
                        dict(reason=exc.code) if isinstance(exc,ApiV2Error) and exc.code == report_access.OPEN else None)
    finally:
        with _guard:
            _pending.discard(jid)


def submit(request, project, kind, target):
    from . import one_press
    report_access.require_no_open_photo(request, project, kind, target)
    number = one_press.number(request, "report-" + kind)
    context = dict(workspace_id="local", project_id=project["id"], actor_id=inspection.actor(request), mode="local")
    with store.project_lock(project):
        if number:
            row = ledger().reserved(context, project["project_dir"], "v2_report", number)
            if row:
                one_press.check(json.loads(row["spec_json"])["targetId"], target)
                return view(project, record(project, row["id"])).model_copy(update={"idempotentReplay": True})
        lifecycle.check_space(project["project_dir"])
        if kind == "inspection":
            inspection.receipt(project,target)
            if ledger().get(target).state in ACTIVE:
                raise ApiV2Error(409,"inspection_active","검사가 끝난 뒤 보고서를 생성하십시오.")
        elif kind == "model":
            entry = routes.require_model_kind(project, target)
            if not entry.get("deletedAt"):
                routes._model(request,project,target)
        with _guard:
            if len(_pending) >= WORKERS:
                raise ApiV2Error(409,"report_busy","진행 중인 보고서 생성이 끝난 뒤 다시 시도하십시오.")
            spec = dict(kind=kind,targetId=target)
            book = ledger()
            job = book.submit(context, project["project_dir"], "v2_report", spec, idempotency_key=number)
            accepted = view(project,book.record(job.id))
            _pending.add(job.id)
            try:
                threading.Thread(target=contextvars.copy_context().run,
                    args=(generate,request,project,job.id,spec),name=f"Report-{job.id}",daemon=True).start()
            except RuntimeError as exc:
                _pending.discard(job.id)
                book.transition(job.id,job.revision,"fail")
                raise ApiV2Error(503,"report_unavailable","보고서 작업을 시작할 수 없습니다.") from exc
            return accepted


@router.post("/models/{model_id}/reports",status_code=202,openapi_extra=policy("compute"))
def create_model_report(project_id: str, model_id: str, request: Request) -> ReportStatus:
    return submit(request,routes._project(request),"model",model_id)


@router.post("/inspections/{jid}/reports",status_code=202,openapi_extra=policy("compute"))
def create_inspection_report(project_id: str, jid: str, request: Request) -> ReportStatus:
    return submit(request,routes._project(request),"inspection",jid)


def _require_no_open_photo(request, project, job):
    spec = json.loads(job["spec_json"])
    report_access.require_no_open_photo(request,project,spec["kind"],spec["targetId"])


@router.get("/report-jobs/{job_id}",openapi_extra=policy("read"))
def report_status(project_id: str, job_id: str, request: Request) -> ReportStatus:
    project = routes._project(request)
    job = record(project,job_id)
    if job["state"] not in ACTIVE:   # one that is being written says nothing yet, and is asked about again and again
        _require_no_open_photo(request,project,job)
    return view(project,job)


@router.get(
    "/report-jobs/{job_id}/{format}", openapi_extra=policy("read"),
    response_class=FileResponse,
    responses={200: {"content": {
        media: {"schema": {"type": "string", "format": "binary"}} for media in (
            "text/html", "text/csv", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
    }}},
)
def download_report(project_id: str, job_id: str, format: Literal["html","xlsx","csv"], request: Request):
    project = routes._project(request)
    job = record(project,job_id)
    _require_no_open_photo(request,project,job)
    if job["state"] != "completed":
        raise ApiV2Error(409,"report_not_ready","보고서 생성 상태를 확인하십시오.")
    root = directory(project) / job_id
    path = root / f"report.{format}"
    if root.is_symlink() or path.is_symlink() or not path.is_file():
        raise not_found("보고서 파일")
    # The file is served as it was issued, and says when: its verdicts are those of that moment.
    stamp = datetime.fromtimestamp(job["updated_ns"] / 1e9, server_zone()).strftime("%Y%m%d-%H%M")
    return FileResponse(path,filename=f"report-issued-{stamp}-{job_id}.{format}",media_type="text/csv" if format == "csv" else "text/html" if format == "html"
                        else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Cache-Control":"private, no-store","X-Content-Type-Options":"nosniff",
                                 "X-Issued-At":issued(job)})
