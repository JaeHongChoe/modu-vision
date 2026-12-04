"""Home cards from catalog metadata and aggregate inspection results."""
import json
import sqlite3
from pathlib import Path
from typing import Literal

from .paging import Limit, Offset, project_page
from .response_models import ProjectTask
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from backend.api.routes_project import _load_project_unfenced
from backend.assistant.catalogue import policy
from backend.engine.job_store import UnknownJob
from . import access, inspection, photo_pages, routes, store
from .errors import ApiV2Error

router = APIRouter()


class HomeRun(BaseModel):
    id: str
    displayName: str
    modelId: str
    modelDisplayName: str
    state: str
    createdAt: str | None


class FieldNotice(BaseModel):
    type: Literal["field_gate_opened", "field_gate_closed", "field_pass_miss"]
    time: str
    modelId: str
    decisionId: str
    runId: str | None = None
    rowId: str | None = None
    lineDecisionId: str | None = None
    goodOnlyUnverified: bool | None = None
    goodOnlyFirstMiss: bool | None = None
    gate: dict
    previousGate: dict


class HomeProject(BaseModel):
    access: access.EffectiveAccess
    projectId: str
    name: str
    stage: Literal["photos", "labels", "model", "inspection"]
    nextAction: Literal["add_photos", "label_photos", "train_model", "start_inspection", "open_inspection", "review_inspection"]
    latestRun: HomeRun | None
    reviewRunId: str | None
    reviewRun: HomeRun | None
    task: ProjectTask
    coverUrl: str | None
    reviewCount: int
    needsReviewCount: int
    automaticPassHeld: bool | None = None
    latestFieldNotice: FieldNotice | dict | None = None
    awaitingReviewCount: int


class HomeSummary(BaseModel):
    items: list[HomeProject]


def summarize(project, actor=None):
    from .model_kind import project_model_kind

    with photo_pages.connection(project) as db:
        db.execute("BEGIN")
        state, counts = photo_pages.metadata(db)
        if not access.role(state, actor):
            return None
        cover = db.execute("select id from photos order by added, id limit 1").fetchone()
        state["jobs"] = dict((jid, json.loads(body)) for jid, body in db.execute("select id, body from jobs"))
    archives = state.get("archivedInspections", {})
    runs = []
    for root in inspection.home(project).glob("[!.]*"):
        if root.name in archives or root.is_symlink() or not (root / "run.sqlite").is_file():
            continue
        try:
            runs.append(inspection.status(root, project=project, model_entries=state["jobs"]))
        except UnknownJob:
            continue
        except sqlite3.OperationalError:
            if (root / "run.sqlite").is_file():
                raise
    runs.sort(key=lambda run: (run["createdAt"] or "", run["id"]), reverse=True)
    latest = next(iter(runs), None)
    review_run = next((run for run in runs if run["reviewCount"]), None)
    blocked = sum(run["needsReviewCount"] for run in runs)
    awaiting = sum(run["reviewCount"] for run in runs)
    model_id = routes._latest_model(state, kind=project_model_kind(project))
    if latest:
        stage, action = "inspection", "review_inspection" if review_run else "open_inspection"
    elif model_id:
        stage, action = "model", "start_inspection"
    elif not counts["total"]:
        stage, action = "photos", "add_photos"
    # Classification counts report "unlabeled"; box and region projects report "reviewed".
    elif counts["total"] == counts.get("unlabeled", counts["total"] - counts.get("reviewed", 0)):
        stage, action = "labels", "label_photos"
    else:
        stage, action = "model", "train_model"
    held = notice = None
    designated = routes.active_model(project, state)
    if designated and project["task"] in ("anomaly", "classification", "detection", "segmentation"):
        facts = inspection.run_policy(project, designated, state) or {}
        held = facts.get("automaticPassSuspended")
        config = facts.get("fieldConfig")
        if config:
            from . import decision_records
            with decision_records.connection(store.v2_dir(project)) as db:
                last = db.execute("select body from mes.field_notices where key=? order by id desc limit 1",
                                  (config["key"],)).fetchone()
                notice = json.loads(last[0]) if last else None
    return dict(automaticPassHeld=held, latestFieldNotice=notice, access=access.effective_access(state, actor), projectId=project["id"], name=project["name"], stage=stage, nextAction=action,
                latestRun=latest, reviewRunId=review_run["id"] if review_run else None, reviewRun=review_run,
                task=project["task"], coverUrl=routes._thumbnail_url(project, cover[0]) if cover else None,
                reviewCount=awaiting - blocked, needsReviewCount=blocked, awaitingReviewCount=awaiting)


@router.get("/home", openapi_extra=policy("read"))
def home_summary(request: Request, limit: Limit = 100, offset: Offset = 0) -> HomeSummary:
    actor = getattr(request.state, "team_actor", None)
    items = []
    for project in project_page(request, offset, limit):
        item = summarize(project, actor)
        if item is not None:
            items.append(item)
    return {"items": items}
