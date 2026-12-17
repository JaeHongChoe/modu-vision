"""Bind job stop approvals to a project-scoped, live server record."""

import re
from datetime import datetime

from fastapi import HTTPException


UNAVAILABLE = "중지할 작업을 확인할 수 없습니다. 프로젝트와 작업 상태를 확인하십시오."
CHANGED = "프로젝트나 작업 상태가 바뀌어 중지 요청을 처리하지 않았습니다. 최신 상태를 확인하십시오."
UNKNOWN = "중지 요청의 처리 결과를 확인할 수 없습니다. 다시 요청하기 전에 작업 기록을 확인하십시오."
ERRORS = {
    UNAVAILABLE: "assistant_job_unavailable",
    CHANGED: "assistant_job_changed",
    UNKNOWN: "assistant_job_unknown",
}


def validate(target, args):
    job_id = target["job_id"]
    if not isinstance(job_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", job_id) or "body" in args:
        raise HTTPException(422, UNAVAILABLE)


def _matches(job, project, job_id):
    # Prelabel jobs live under the same scoped route but omit projectId.
    return (
        isinstance(job, dict) and job.get("id") == job_id
        and job.get("kind") in ("training", "search", "import", "prelabel")
        and (job.get("projectId") == project or job["kind"] == "prelabel" and job.get("projectId") is None)
    )


def _consistent(notice, stopped):
    return isinstance(notice, dict) and all(
        notice.get(flag, stopped) is stopped for flag in ("requested", "exitConfirmed", "reservationReleased")
    )


def _active(job):
    if job.get("state") not in ("queued", "running"):
        return False
    for key in ("cancel", "cancellation"):
        notice = job.get(key)
        if notice is not None and not _consistent(notice, False):
            return False
    return True


async def preview(run, base, target):
    job_id = target["job_id"]
    response = await run["client"].get(f"{base}/jobs/{job_id}")
    if not response.is_success and response.status_code not in (404, 409, 422):
        raise HTTPException(response.status_code, "작업 상태를 읽지 못했습니다.")
    try:
        current = response.json() if response.is_success else None
    except ValueError:
        current = None
    if not _matches(current, run["project"], job_id) or not _active(current):
        if "job" in target:
            raise HTTPException(412, CHANGED)
        raise HTTPException(422, UNAVAILABLE)
    job = {key: current[key] for key in ("id", "kind", "state")}
    # A worker can acquire its first timestamp during preparation. Recheck a displayed timestamp,
    # but do not bind an approval to progress fields which change on every training step.
    if current.get("createdAt") is not None and ("job" not in target or "createdAt" in target["job"]):
        stamp = current["createdAt"]
        try:
            if not isinstance(stamp, str) or datetime.fromisoformat(stamp).tzinfo is None:
                raise ValueError
        except ValueError:
            raise HTTPException(422, UNAVAILABLE) from None
        job["createdAt"] = stamp
    return {"job": job}


def _read_object(response):
    try:
        job = response.json()
    except ValueError:
        raise HTTPException(422, UNKNOWN) from None
    if not isinstance(job, dict):
        raise HTTPException(422, UNKNOWN)
    return job


def check_error(response):
    # Access and storage refusals have dedicated guidance. A server error can come
    # after the action has already run, so never advise a blind retry.
    if response.is_server_error and response.status_code != 507:
        raise HTTPException(422, UNKNOWN)
    if response.status_code in (404, 412) or (
        response.status_code == 409 and _read_object(response).get("code") == "job_finished"
    ):
        raise HTTPException(412, CHANGED)


def read_receipt(response, project, approved):
    job = _read_object(response)
    check_receipt(job, project, approved)
    return job


def check_receipt(job, project, approved):
    if (
        not _matches(job, project, approved["id"])
        or job["kind"] != approved["kind"]
        or job.get("state") not in ("stopping", "stopped", "failed")
        or job["state"] == "stopped" and any(
            job.get(key) is not None and not _consistent(job[key], True) for key in ("cancel", "cancellation")
        )
    ):
        raise HTTPException(422, UNKNOWN)
