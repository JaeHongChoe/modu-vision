"""Read-only administrator view of the installation's persisted scheduler queue."""
from functools import lru_cache
from itertools import islice
from pathlib import Path
from typing import Literal

from .paging import Limit, Offset
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from backend.assistant.catalogue import policy
from backend.engine.job_store import ACTIVE, HOLDING, ledger
from backend.engine.shared_scheduler import shared_leases
from . import store

router = APIRouter()


class QueueJob(BaseModel):
    id: str
    projectId: str
    projectName: str
    kind: str
    state: Literal["accepted", "preparing", "queued", "running", "stopping", "detached", "disconnected"]
    gpuIndex: int | None
    waitReason: str | None
    position: int | None


class ServerQueue(BaseModel):
    items: list[QueueJob]


@router.get("/server/queue", openapi_extra=policy("read", role="admin"))
def server_queue(request: Request, limit: Limit = 100, offset: Offset = 0) -> ServerQueue:
    registry = request.app.state.context_registry
    root = Path(request.app.state.project_dir).resolve()

    @lru_cache(maxsize=500)
    def project_name(pid):
        try:
            project = registry.local_project(pid, request)
            directory = Path(project["project_dir"])
            if directory.parent == root and store.is_v2_project(directory):
                return project["name"]
        except (HTTPException, OSError, ValueError):
            pass
        return None

    # Match JobScheduler._ordered, including running work held by each actor and project.
    marks = ",".join("?" * len(HOLDING))
    active_marks = ",".join("?" * len(ACTIVE))
    query = f"""
        WITH held AS (SELECT project_key, actor_id FROM jobs WHERE state IN ({marks})),
        projects AS (SELECT project_key, count(*) AS n FROM held GROUP BY project_key),
        actors AS (SELECT actor_id, count(*) AS n FROM held GROUP BY actor_id),
        waiting AS (
            SELECT j.id, row_number() OVER (ORDER BY priority DESC, coalesce(p.n,0),
                   coalesce(a.n,0), coalesce(queued_ns,0), j.id) AS position
            FROM jobs j LEFT JOIN projects p USING(project_key) LEFT JOIN actors a USING(actor_id)
            WHERE state='queued'
        )
        SELECT j.id, project_id, kind, state, wait_reason, position
        FROM jobs j LEFT JOIN waiting USING(id) WHERE state IN ({active_marks})
        ORDER BY position IS NULL, position, created_ns, j.id
    """
    with ledger()._connect() as db:
        rows = db.execute(query, (*HOLDING, *sorted(ACTIVE)))
        visible = ((row, name) for row in rows if (name := project_name(row["project_id"])) is not None)
        page = list(islice(visible, offset, offset + limit))

    items = []
    with shared_leases().connect() as leases:
        for row, name in page:
            lease = leases.execute("SELECT selector FROM leases WHERE host='local-compute' AND job_id=?", (row["id"],)).fetchone()
            selector = (lease["selector"] or "") if lease else ""
            position = row["position"]
            items.append(QueueJob(id=row["id"], projectId=row["project_id"], projectName=name, kind=row["kind"],
                                  state=row["state"], gpuIndex=int(selector) if selector.isdecimal() else None,
                                  waitReason=(row["wait_reason"] or "priority") if position else None, position=position))
    return ServerQueue(items=items)
