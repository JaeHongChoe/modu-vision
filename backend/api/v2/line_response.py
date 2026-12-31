"""The line's response times and overload of one project, from the notes ``backend.line_timing`` keeps.

Read only: nothing here takes part in an answer to the line. A period in which requests may be missing has neither a
total nor a rate; it says when and why. Verdicts are neither shown nor counted here (a count
that moves with a photo would tell what the model said of it); the operation trends hold them.
"""
import csv
import io
import sqlite3
import time
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel

from backend import line_timing
from backend.assistant.catalogue import policy
from . import line_keys, read_form, routes
from .decision_reasons import MESSAGES
from .display_names import zone_label
from .errors import ApiV2Error
from .operation_time import server_zone, zone_name
from .report_files import spreadsheet_text

router = APIRouter(prefix="/projects/{project_id}")

OUTCOME_LABELS = dict(judged="제시간에 판정", busy="서버가 바빠 재검", timeout="기한 초과", resent="재전송", limited="요청 한도 초과",
                      failed="처리 실패·거절")

INCOMPLETE_LABELS = dict(start="기록을 시작하기 전", expired="보관 한도로 지운 기록",
                         unwritten="답했지만 기록하지 못한 요청이 있음", cut="답을 보내기 전에 끊긴 요청이 있음",
                         stopped="서버가 정상으로 종료되지 않아 기록이 빠졌을 수 있음",
                         clock="서버 시계가 뒤로 바뀌어 시각이 겹침", writing="아직 기록 중")


class LineResponseGap(BaseModel):
    """A part of the period in which requests may be missing, both ends included (``backend.line_timing.GAPS``)."""
    start: str
    end: str
    reason: Literal["start", "expired", "unwritten", "cut", "stopped", "clock", "writing"]


class LineResponseCounts(BaseModel):
    """Every noted request is in exactly one of ``judged`` ... ``failed``. The times are of requests that got a verdict
    (``timed`` = judged + late), from arrival to answer; None when too few of them."""
    # all of them; None when the period is ``incomplete``: then there is no total and nothing to make a rate of
    requests: int | None
    # a verdict within the deadline the request carried (``assumedSeconds`` if it carried none)
    judged: int
    # a verdict after it: the line must not act on it, so it is not judged
    late: int
    busy: int
    timeout: int
    resent: int
    limited: int
    failed: int
    timed: int
    medianMs: float | None
    p95Ms: float | None
    maxMs: float | None
    # median time between two arrivals, repeated requests left out
    spacingMs: float | None


class LineResponseKey(LineResponseCounts):
    keyId: str
    keyName: str | None
    # shortest mean time between this key's requests over 30 seconds or more, not rounded; below 60000 / keyLimitPerMinute the
    # line cannot keep its pace without refusals
    cycleMs: float | None


class LineResponse(BaseModel):
    state: Literal["none", "empty", "ready"]
    hours: int
    start: str
    # the last moment by which every request is over, a little before now: longer while a request is running
    end: str
    timeZone: str
    # the deadline taken for requests that carried none, and how many requests with a verdict that concerns
    assumedSeconds: float
    withoutDeadline: int
    retentionDays: int
    retentionRows: int
    # requests one line key may send in a minute; more are refused before the photo is looked at (``limited``)
    keyLimitPerMinute: int
    # requests with a verdict below which the median and the 95th percentile are None
    minimumMedian: int
    minimumP95: int
    # the parts of the period in which requests may be missing from every count below, and why; empty: none is missing
    incomplete: list[LineResponseGap]
    commissioning: int
    totals: LineResponseCounts | None
    lines: list[LineResponseKey]


@router.get("/line-response", openapi_extra=policy("read"), response_model=LineResponse,
            responses={200: {"model": LineResponse, "content": {"text/csv": {"schema": {"type": "string"}}}}})
def line_response(project_id: str, request: Request, hours: int = Query(24, ge=1, le=24 * line_timing.RETENTION_DAYS),
                  assumedSeconds: float = Query(line_timing.DEFAULT_TIMEOUT, gt=0, le=60), format: Literal["json", "csv"] = "json"):
    """Response times of line requests that got a verdict, and the busy, timed-out, repeated and refused ones counted apart."""
    line_keys.require_line()
    routes._project(request)
    folder = request.app.state.project_dir
    # Requests still running, and the last moments before now, are left to the next period: they are not over.
    end = min(time.time(), line_timing.settled(line_timing.store_path(folder)))
    since = end - hours * 3600
    try:
        kept = line_timing.read(folder, project_id, since, end, quiet=read_form.active())
    except (sqlite3.Error, OSError) as exc:
        raise ApiV2Error(503, "line_response_unavailable",
                         "라인 응답 기록을 읽을 수 없습니다. 라인 판정에는 영향이 없습니다. 관리자에게 알리십시오.") from exc
    names = {row[0]: row[5] if isinstance(row[5], str) and row[5] and line_keys.readable_name(row[5]) else None
             for row in line_keys.input_sources(folder, project_id)}
    if format == "csv":
        return _csv(kept["rows"], names, assumedSeconds, kept["incomplete"])
    complete = not kept["incomplete"]
    production = [row for row in kept["rows"] if not row["commissioning"]]
    by_key = {}
    for row in production:
        by_key.setdefault(row["key"], []).append(row)
    return dict(
        state="ready" if production else "empty" if kept["known"] else "none", hours=hours,
        start=_iso(since), end=_iso(end), timeZone=zone_name(server_zone()), assumedSeconds=assumedSeconds,
        withoutDeadline=sum(row["deadline"] is None and row["outcome"] == "judged" for row in production),
        incomplete=[dict(gap, start=_iso(gap["start"]), end=_iso(gap["end"])) for gap in kept["incomplete"]],
        retentionDays=line_timing.RETENTION_DAYS, retentionRows=line_timing.RETENTION_ROWS,
        minimumMedian=line_timing.MIN_MEDIAN, minimumP95=line_timing.MIN_P95,
        keyLimitPerMinute=line_keys.PER_MINUTE,
        commissioning=len(kept["rows"]) - len(production),
        totals=line_timing.summarize(production, assumedSeconds, complete=complete) if production else None,
        lines=sorted((dict(line_timing.summarize(rows, assumedSeconds, complete=complete), keyId=key, keyName=names.get(key),
                           cycleMs=line_timing.cycle(rows)) for key, rows in by_key.items()),
                     key=lambda line: (line["keyName"] or "", line["keyId"])))


def _iso(at):
    return datetime.fromtimestamp(at, timezone.utc).isoformat()


def _csv(rows, names, assumed=line_timing.DEFAULT_TIMEOUT, incomplete=()):
    """One row per request, then one without an arrival for each part of the period in which requests may be missing.
    The replay tool reads the first column as its arrival pattern. Times are as measured, not rounded. No column says
    or hints at a verdict: a resend has no reason."""
    zone = server_zone()
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow((f"접수 시각({zone_label(zone)})", "라인", "라인 키 번호", "결과", "응답 시간(ms)", "요청 기한(초)",
                     "가정한 기한(초)", "판정 시간(ms)", "구분", "실패 사유",
                     "빠졌을 수 있는 구간"))
    for row in rows:
        writer.writerow([spreadsheet_text(value) if isinstance(value, str) else value for value in (
            datetime.fromtimestamp(row["at"], zone).isoformat(timespec="milliseconds"), names.get(row["key"]) or "",
            row["key"], "늦게 판정" if row["outcome"] == "judged" and line_timing.is_late(row, assumed) else
            OUTCOME_LABELS[row["outcome"]], row["ms"], "" if row["deadline"] is None else row["deadline"],
            assumed if row["deadline"] is None else "",
            "" if row["slotMs"] is None else row["slotMs"], "시운전" if row["commissioning"] else "운영",
            MESSAGES.get(row["reason"], row["reason"]) or "", "")])
    for gap in incomplete:
        writer.writerow(("", "", "", INCOMPLETE_LABELS[gap["reason"]], "", "", "", "", "", "", " ~ ".join(
            datetime.fromtimestamp(gap[side], zone).isoformat(timespec="milliseconds") for side in ("start", "end"))))
    return Response(out.getvalue().encode("utf-8-sig"), media_type="text/csv",
                    headers={"X-Record-Count": str(len(rows))})
