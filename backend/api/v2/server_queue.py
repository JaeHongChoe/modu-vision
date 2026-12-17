"""Administrator view of the persisted scheduler queue and confirmed reservation release."""
from functools import lru_cache
from hashlib import sha256
from itertools import islice
from typing import Literal

from .paging import Limit, Offset
from fastapi import APIRouter, Request
from pydantic import BaseModel

from backend.assistant.catalogue import policy
from backend.engine.job_store import ACTIVE, HOLDING, ledger
from backend.engine.shared_scheduler import shared_leases
from .queue_reservations import (
    QueueReleaseRequest, QueueReleaseResult, QueueReservation, gpu_index, registered_owner, release, reservations,
)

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
    orderRevision: str
    unconfirmedReservations: list[QueueReservation]


@router.get("/server/queue", openapi_extra=policy("read", role="admin"))
def server_queue(request: Request, limit: Limit = 100, offset: Offset = 0) -> ServerQueue:
    @lru_cache(maxsize=500)
    def project_name(*identity):
        project = registered_owner(request, *identity, allow_path_key=True)
        return project["name"] if project else None

    def visible_rows(rows):
        for row in rows:
            name = project_name(row["project_id"], row["workspace_id"], row["project_key"], row["mode"],
                                row["registry_root"], row["project_dir"])
            if name is not None:
                yield row, name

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
        SELECT j.id, project_id, kind, state, wait_reason, position, workspace_id, project_key,
               mode, registry_root, project_dir
        FROM jobs j LEFT JOIN waiting USING(id) WHERE state IN ({active_marks})
        ORDER BY position IS NULL, position, created_ns, j.id
    """
    with ledger()._connect() as db:
        # The scheduler records admissions, queue changes and transitions in the same
        # transaction as the job. Bind the order marker and this page to one read view.
        # Do not expose details of the latest job or read all jobs to build a marker.
        db.execute("BEGIN")
        latest = db.execute(
            "SELECT rowid,job_id,seq,at_ns FROM events WHERE from_state IS NOT to_state ORDER BY rowid DESC LIMIT 1"
        ).fetchone()
        revision = sha256(repr(tuple(latest or ())).encode()).hexdigest()
        rows = db.execute(query, (*HOLDING, *sorted(ACTIVE)))
        page = list(islice(visible_rows(rows), offset, offset + limit))

    items = []
    claims = shared_leases()
    with claims.connect() as leases:
        for row, name in page:
            lease = leases.execute("SELECT selector FROM leases WHERE host='local-compute' AND job_id=?", (row["id"],)).fetchone()
            selector = (lease["selector"] or "") if lease else ""
            position = row["position"]
            items.append(QueueJob(id=row["id"], projectId=row["project_id"], projectName=name, kind=row["kind"],
                                  state=row["state"], gpuIndex=gpu_index(selector),
                                  waitReason=(row["wait_reason"] or "priority") if position else None, position=position))
    return ServerQueue(items=items, orderRevision=revision,
                       unconfirmedReservations=reservations(request, claims) if not offset else [])


@router.post("/projects/{project_id}/queue/reservations/{job_id}/confirm-release",
             openapi_extra=policy("direct", QueueReleaseRequest, role="admin"))
def release_queue_reservation(project_id: str, job_id: str, body: QueueReleaseRequest,
                              request: Request) -> QueueReleaseResult:
    return release(request, project_id, job_id, body)
