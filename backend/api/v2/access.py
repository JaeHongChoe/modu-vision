"""Project access policy shared by the core router and the team listener."""
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from backend.assistant.catalogue import policy
from . import review_claims, store
from .errors import ApiV2Error
from .paging import Limit, Offset

router = APIRouter(prefix="/projects/{project_id}")
Role = Literal["manager", "labeller", "inspector", "viewer"]
Mode = Literal["team", "assigned"]


def role(state, actor):
    if not actor or actor["administrator"]:
        return "admin"
    explicit = state.get("projectRoles", {})
    if actor["id"] in explicit:
        assigned = explicit[actor["id"]]
    else:
        assigned = "manager" if actor["username"] == state.get("created_by") and state.get("created_by") != "process-token" else None
    return assigned or ("team" if state.get("accessMode", "team") == "team" else None)


def visible(project, actor):
    from .photo_pages import connection, metadata
    if not store.is_v2_project(Path(project["project_dir"])):
        return False
    with connection(project) as db:
        state, _ = metadata(db)
    return bool(role(state, actor))


def check_photo_claim(request, state, photo_id):
    actor = getattr(request.state, "team_actor", {}).get("username", "process-token")
    if any(review_claims.active_claim(state, f"{kind}/{photo_id}").get("owner") not in (None, actor)
           for kind in ("photo", "proposal", "expert")):
        raise ApiV2Error(409, "claimed", "다른 사람이 검토 중입니다.")


def enforce(request: Request):
    actor = getattr(request.state, "team_actor", None)
    action = ROUTES.get(request.scope["route"].name)
    if action is None:
        raise ApiV2Error(403, "missing_policy", "등록되지 않은 경로입니다.")
    project = getattr(request.state, "scoped_project", None) if "project_id" in request.path_params else None
    if "project_id" in request.path_params and (not project or not store.is_v2_project(Path(project["project_dir"]))):
        raise ApiV2Error(404, "not_found", "프로젝트를 찾을 수 없습니다.")
    if project:
        from .photo_pages import connection, metadata
        with connection(project) as db:
            state, _ = metadata(db)
        assigned = role(state, actor)
    else:
        assigned = "admin" if not actor or actor["administrator"] else "team"
    if not assigned:
        raise ApiV2Error(404, "not_found", "프로젝트를 찾을 수 없습니다.")
    if action not in allowed_actions(assigned):
        raise ApiV2Error(403, "forbidden", "이 작업에 필요한 권한이 없습니다.")

    if project:
        params = request.path_params
        item_keys = []
        if action in ("label", "inspect"):
            if "decision_id" in params:
                item_keys.append(f"line/{params['decision_id']}")
            if "photo_id" in params:
                check_photo_claim(request, state, params["photo_id"])
            if "jid" in params and "pid" in params:
                item_keys.extend(f"{kind}/{params['jid']}-{params['pid']}" for kind in ("inspection","blocked"))
        user = (actor or {}).get("username","process-token")
        if any(review_claims.active_claim(state, key).get("owner") not in (None,user) for key in item_keys):
            raise ApiV2Error(409,"claimed","다른 사람이 검토 중입니다.")


PATCH_MANAGED_FIELDS = {"missRateTarget", "targetReviewShare"}


ALLOWED = {
    "read": {"team", "manager", "labeller", "inspector", "viewer"},
    "label": {"team", "manager", "labeller"},
    "inspect": {"team", "manager", "inspector"},
    "operate": {"team", "manager"},
    "manage": {"manager"},
    "admin": set(),
    "review": {"team", "manager", "inspector", "labeller"},
}


ProjectAction = Literal["read", "label", "inspect", "operate", "manage", "admin", "review"]


class EffectiveAccess(BaseModel):
    role: Literal["team", "manager", "labeller", "inspector", "viewer", "admin"]
    actions: list[ProjectAction]


def allowed_actions(assigned):
    return [action for action, roles in ALLOWED.items() if assigned == "admin" or assigned in roles]


def effective_access(state, actor):
    assigned = role(state, actor)
    return {"role": assigned, "actions": allowed_actions(assigned)}


class Assignment(BaseModel):
    userId: str
    role: Role | None


class AccessChange(BaseModel):
    mode: Mode
    losingAccess: list[str] = Field(default_factory=list)


def person_formatter(request):
    accounts = getattr(request.app.state, "team_accounts", None)
    names = accounts.display_names() if accounts is not None else {}

    def format_person(username):
        display = names.get(username)
        return f"{display} ({username})" if display and display != username else username

    return format_person


def team_users(request, **options):
    accounts = getattr(request.app.state, "team_accounts", None)
    if accounts is None:
        raise ApiV2Error(409, "team_required", "팀 서버에서 프로젝트 권한을 설정하십시오.")
    return accounts.users(**options)


def snapshot(request, state, mode, limit=None, offset=0):
    accounts = team_users(request, enabled_only=True, limit=limit, offset=offset)
    hypothetical = dict(state, accessMode=mode)
    return dict(mode=state.get("accessMode", "team"), users=[
        dict(userId=u["id"], username=u["username"], role=role(state, u)) for u in accounts if not u["disabled"]
    ], losingAccess=sorted(u["id"] for u in accounts if not u["disabled"] and role(state,u) and not role(hypothetical,u)))


def audit(state, request, event, **details):
    history = state.setdefault("accessHistory", [])
    history.append(dict(event=event, at=datetime.now(timezone.utc).isoformat(),
        actor=getattr(request.state, "team_actor", {}).get("username", "process-token"), **details))
    del history[:-10000]


@router.get("/access", openapi_extra=policy("read"))
def project_access(project_id: str, request: Request, preview: Mode = "assigned",
                   limit: Limit = 100, offset: Offset = 0) -> dict:
    from .routes import _project
    from .photo_pages import connection, metadata
    with connection(_project(request)) as db:
        state, _ = metadata(db)
    return {**snapshot(request,state,preview,limit,offset), "history":state.get("accessHistory",[])[offset:offset+limit]}


@router.put("/access", openapi_extra=policy("destructive", AccessChange))
def set_access(project_id: str, request: Request, body: AccessChange) -> dict:
    from .routes import _project
    with store.transaction(_project(request)) as state:
        current = snapshot(request,state,body.mode)
        if current["losingAccess"] != sorted(body.losingAccess):
            raise ApiV2Error(409,"access_preview_changed","접근 권한을 잃는 사용자를 다시 확인하십시오.")
        audit(state,request,"change_mode",previous=current["mode"],mode=body.mode,losingAccess=current["losingAccess"])
        state["accessMode"] = body.mode
    return {"mode":body.mode}


@router.put("/access/assignment", openapi_extra=policy("destructive", Assignment))
def assign_role(project_id: str, request: Request, body: Assignment) -> dict:
    from .routes import _project
    if not any(user["id"] == body.userId for user in team_users(request)):
        raise ApiV2Error(404,"unknown_user","사용자를 찾을 수 없습니다.")
    with store.transaction(_project(request)) as state:
        state.setdefault("projectRoles", {})[body.userId] = body.role
        audit(state,request,"assign",userId=body.userId,role=body.role)
    return body.model_dump()


ROUTES = {
    "create_smart_proposal": "label", "get_smart_proposal": "read", "review_smart_proposal": "label",
    "start_embeddings": "label", "embedding_status": "read", "cancel_embeddings": "label",
    "propagate_smart_prompt": "label",
    "result_heatmap": "read", "uploaded_preview": "read", "label_queue": "read",
    "home_summary": "read", "get_gpu_settings": "read", "get_region_draft": "read",
    "put_region_draft": "label", "delete_region_draft": "label",
    "list_registered_folders": "admin", "add_registered_folder": "admin",
    "rename_registered_folder": "admin", "remove_registered_folder": "admin",
    "drift_report":"read", "drift_thresholds":"manage",
    "send_candidate":"review","field_summary":"read","freeze_holdout":"operate","compare_field":"operate",
    "review_queue":"read", "review_settings":"manage", "get_review_settings":"manage", "flag_expert":"label",
    "disagreements":"manage","review_action":"review",
    "configure": "admin",
    "create_inference_key": "admin",
    "delete_settings_key": "admin",
    "read_settings": "admin",
    "revoke_inference_key": "admin",
    "server_disk_usage": "admin",
    "server_original_transfers": "admin",
    "member_allowances": "read",
    "server_queue": "admin",
    "set_gpu_settings": "admin",
    "set_retention": "admin",
    "settings": "admin",
    "subscription_admin": "admin",
    "subscription_configure": "admin",
    "subscription_force_disconnect": "admin",
    "test_connection": "admin",
    "test_webhook": "admin",
    "line_review_photo": "read",
    "confirm_line": "inspect",
    "field_settings": "manage",
    "get_field_settings": "read",
    "review_inspection": "inspect",
    "review_region": "inspect",
    "undo_inspection": "inspect",
    "accept": "label",
    "bulk_move": "label",
    "correct": "label",
    "create_label": "label",
    "import_csv": "label",
    "import_labels": "label",
    "import_labels_folder": "label",
    "import_photos": "label",
    "import_staged_labels": "label",
    "patch_photo": "label",
    "put_annotation": "label",
    "put_mask": "label",
    "rename_label": "label",
    "rename_label_legacy": "label",
    "reserve_import": "label",
    "review_prelabel": "label",
    "archive_inspection": "manage",
    "artifact_audit": "manage",
    "assign_role": "manage",
    "delete_inspection": "manage",
    "delete_model": "manage",
    "delete_project": "manage",
    "list_inference_keys": "manage",
    "project_access": "manage",
    "reindex_photos": "manage",
    "retention_settings": "manage",
    "set_access": "manage",
    "verify_photos": "manage",
    "webhook_state": "manage",
    "activate_model": "operate",
    "anomaly_auto_ok": "operate",
    "answer": "operate",
    "approve": "operate",
    "attach_files": "operate",
    "audit_enhancement": "operate",
    "cancel": "operate",
    "cancel_inspection": "operate",
    "cancel_job": "operate",
    "candidate_training_estimate": "operate",
    "compare_models": "operate",
    "reevaluate": "operate",
    "copy_inspection": "operate",
    "create_inspection_report": "operate",
    "create_model_report": "operate",
    "create_project": "operate",
    "create_sample_project": "operate", "v2_capabilities": "read",
    "create_reader": "operate",
    "crop": "operate",
    "delete_label": "operate",
    "delete_label_legacy": "operate",
    "delete_photo": "operate",
    "delete_photos": "operate",
    "describe_model": "operate",
    "fine_tune": "operate",
    "generate_synthetic_preview": "operate",
    "infer": "operate",
    "inspect_folder": "operate",
    "inspect_uploaded": "operate",
    "paired_training": "operate",
    "patch_project": "operate",
    "predict": "operate",
    "preview_enhancement": "operate",
    "search_models": "operate",
    "set_recipe": "operate",
    "start": "operate",
    "start_prelabel": "operate",
    "start_training": "operate",
    "start_watch": "operate",
    "subscription_disconnect": "operate",
    "subscription_login": "operate",
    "training_preflight": "operate",
    "upload": "operate",
    "watch_control": "operate",
    "anomaly_heatmap": "read",
    "availability": "read",
    "converted_labels": "read",
    "decisions": "read",
    "detection_original": "read",
    "download_model_package": "read",
    "download_report": "read",
    "enhancement_catalogue": "read",
    "events": "read",
    "export_labels": "read",
    "get_job": "read",
    "get_mask": "read",
    "get_prelabel_calibration": "read",
    "get_prelabel_photo": "read",
    "get_project": "read",
    "get_recipe": "read",
    "inspection_archive_status": "read",
    "inspection_csv": "read",
    "inspection_folders": "read",
    "inspection_image": "read",
    "inspection_results": "read",
    "inspection_rows": "read",
    "inspection_status": "read",
    "list_inspections": "read",
    "list_photos": "read",
    "list_projects": "read",
    "mask_labelme": "read",
    "mask_overlay": "read",
    "model_results": "read",
    "model_evaluations": "read",
    "model_photo": "read",
    "past": "read",
    "photo_counts": "read",
    "photo_preview": "read",
    "photo_thumbnail": "read",
    "project_disk_usage": "read",
    "project_models": "read",
    "propose": "read",
    "report_status": "read",
    "server_gpus": "read",
    "subscription_status": "read",
    "synthetic_asset": "read",
    "training_catalogue": "read",
    "training_estimate": "read",
    "transcript": "read",
    "usage": "read",
}
