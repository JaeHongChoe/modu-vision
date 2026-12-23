"""The clock of the installation for programs that use the API, and for the notice about its setting."""
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel

from backend import site_time
from backend.assistant.catalogue import policy
from backend.assistant.route_policy import EXCLUSIONS
from .access import ROUTES

router = APIRouter()
# The rows of this route in the two tables of policies. They stand here so that the route is one file.
ROUTES["server_clock"] = "read"
EXCLUSIONS["server_clock"] = "도우미는 프로젝트의 검사 날짜와 시간대를 operation_day로 조회합니다."

# The first look at the setting is at the start of the server: an unknown name is in its log before the first request.
site_time.problem()


class ZoneProblem(BaseModel):
    kind: Literal["unset", "unknown"]
    setting: str
    zone: str


class ServerClock(BaseModel):
    timeZone: str
    now: datetime
    # Only administrators can put the setting right, and only they are told.
    problem: ZoneProblem | None = None


@router.get("/server/clock", openapi_extra=policy("direct"))
def server_clock(request: Request) -> ServerClock:
    """The installation's time zone and the present instant (UTC). Every time a person reads is in this zone."""
    actor = getattr(request.state, "team_actor", None)
    problem = site_time.problem() if not actor or actor.get("administrator") else None
    return ServerClock(timeZone=site_time.zone_name(), now=datetime.now(timezone.utc),
                       problem=ZoneProblem(**problem._asdict()) if problem else None)
