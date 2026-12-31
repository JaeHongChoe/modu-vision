"""Project access policy shared by the core router and the team listener."""
import sys
from contextlib import nullcontext
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from backend.assistant.catalogue import policy
from . import review_claims, store, stored_values
from .errors import ApiV2Error
from .paging import Limit, Offset

router = APIRouter(prefix="/projects/{project_id}")
Role = Literal["manager", "labeller", "inspector", "viewer"]
Mode = Literal["team", "assigned"]
DefaultRole = Literal["team", "labeller", "inspector", "viewer"]
DEFAULT_ROLE: DefaultRole = "team"


def owner_name(state):
    return state.get("projectOwner", state.get("created_by"))


def is_owner(state, actor):
    owner = owner_name(state)
    return bool(actor and owner not in (None, "process-token") and actor["username"] == owner)


def role(state, actor):
    if not actor or actor["administrator"]:
        return "admin"
    assigned = state.get("projectRoles", {}).get(actor["id"])
    if assigned:
        return assigned
    if is_owner(state, actor):
        return "manager"
    if state.get("accessMode", "team") == "team":
        return team_default(state)
    return None


def team_default(state):
    value = state.get("teamDefaultRole")
    return value if value in ("team", "labeller", "inspector", "viewer") else DEFAULT_ROLE


def visible(project, actor):
    from . import unstarted
    # Who lists the projects has looked at the folder already.
    if not isinstance(project, store.ListedProject) and not store.is_v2_project(Path(project["project_dir"])):
        return False
    return bool(role(unstarted.roles(project), actor))


def check_photo_claim(request, state, photo_id):
    actor = getattr(request.state, "team_actor", {}).get("username", "process-token")
    items = {f"photo/{photo_id}", f"proposal/{photo_id}", f"expert/{photo_id}"}
    items.update(review_claims.expert_requests(state, photo_id))
    from .label_requests import claim_items
    items.update(claim_items(state, photo_id))
    if any(review_claims.active_claim(state, item).get("owner") not in (None, actor) for item in items):
        raise ApiV2Error(409, "claimed", "다른 사람이 검토 중입니다.")


def enforce(request: Request):
    actor = getattr(request.state, "team_actor", None)
    route_name = request.scope["route"].name
    action = ROUTES.get(route_name)
    if action is None:
        raise ApiV2Error(403, "missing_policy", "등록되지 않은 경로입니다.")
    project = getattr(request.state, "scoped_project", None) if "project_id" in request.path_params else None
    if "project_id" in request.path_params and (not project or not store.is_v2_project(Path(project["project_dir"]))):
        raise ApiV2Error(404, "not_found", "프로젝트를 찾을 수 없습니다.")
    if project:
        from . import unstarted
        from .photo_pages import connection, metadata
        state = unstarted.admitted(request, project, actor, ("operations_status", "list_pass_copies", "project_start_check"))
        if state is None:
            return   # the route answers with what keeps the project from being read
        assigned = role(state, actor)
    else:
        assigned = "admin" if not actor or actor["administrator"] else "team"
    if not assigned:
        raise ApiV2Error(404, "not_found", "프로젝트를 찾을 수 없습니다.")
    if project and route_name == "activate_model":
        from .designation import require_designation_owner
        require_designation_owner(request, state)
    else:
        require_action(assigned, action)
    if project and route_name != "project_start_check":
        # The records are compared with the inspections first, here on a worker thread and never in the route, which
        # may run on the event loop. ``_project`` refuses the request when the comparison is not finished.
        from . import carried, designation
        repaired = designation.repair_once(project)
        if carried.compare(project, line=route_name == "infer") or repaired:
            with connection(project) as db:
                state, _ = metadata(db)
    if route_name in CREATING_ROUTES and not may_create_project(request, actor):
        raise ApiV2Error(403, "project_creation_not_allowed", CREATE_DENIAL)

    if project:
        params = request.path_params
        if actor and assigned not in ("manager", "admin"):
            request.state.review_reader = actor["username"]   # not shown how long anyone looked at a photo
            # Every count of re-checks is the same for every reader. How many of them only wait for a second person is told
            # to managers, administrators and viewers, never to somebody who decides photos (``inspection.status``).
            request.state.tell_waiting = "inspect" not in allowed_actions(assigned)
        if plain := plain_reader(state, actor, assigned):
            request.state.plain_reader = plain
        if blind := blind_reader(project, state, actor, assigned):
            # What the first person SAID (name, opinion, time, history) is kept from whoever can still decide second on
            # the record. The current verdict and every count are the same for every reader.
            request.state.blind_reader = blind
            if route_name in {"create_inspection_report", "create_model_report", "create_evaluation_sheet_report", "download_report"}:
                # No report with rows left out is issued: a manager who holds a second check decides or releases it first.
                # Whoever may be the second person is asked by the report itself, by its photos (``report_access``).
                if not plain:
                    from .decision_records import require_unmasked_document
                    require_unmasked_document(project, state, blind)
            elif assigned in ("manager", "admin"):
                # A manager who holds a second check gives their own opinion first.
                if route_name in ("review_region", "settle_inspection") and str(params.get("pid")).isdecimal():
                    require_own_answer_first(project, state, params, blind)   # the route itself refuses any other number
                elif route_name == "settle_line":
                    require_own_line_answer_first(project, state, params["decision_id"], blind)
        if "jid" in params:
            request.state.inspection_archives = state.get("archivedInspections", {})
        # Use the same project snapshot as the permission check, including on status polls.
        if route_name in ("inspection_status", "inspection_results", "inspection_rows", "inspection_csv",
                          "review_inspection", "close_handled", "review_region", "settle_inspection",
                          "undo_inspection", "cancel_inspection", "watch_control") and "jid" in params:
            request.state.inspection_check_state = state
            if route_name == "inspection_status" and actor and "inspect" in allowed_actions(assigned):
                request.state.inspection_claims = review_claims.inspection_claims(
                    state, params["jid"], actor["username"], second=hasattr(request.state, "blind_reader"))
        if route_name in ("inspection_results", "inspection_rows") and "inspect" in allowed_actions(assigned):
            # Older runs record the reason for a return only in the project history.
            request.state.inspection_review_results = state.get("reviewResults", {})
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


def plain_reader(state, actor, assigned=None):
    """The account for which a photo that waits for its second person is an ordinary re-check: everyone who decides on
    inspected photos, except managers and administrators, while the project has the two-person check on and does not
    display the first person's name and opinion. They find the photo in the ordinary queue, are not told that a first
    opinion waits nor how many do, and what they answer is stored as the second opinion.

    The verdict of a record and every number are the same for them as for everybody else."""
    return _decides_photos(state, actor, assigned) if review_claims.checking(state) else None


def _decides_photos(state, actor, assigned=None):
    if not actor or not state.get("secondCheckBlind", True):
        return None  # a single-user installation has no second person
    given = assigned or role(state, actor)
    return actor["username"] if given in ALLOWED["inspect"] and given != "manager" else None


def blind_reader(project, state, actor, assigned=None):
    """THE ONE SOURCE of who is not shown what the first person said (name, opinion, time, memo, history) on a record
    they can still give the second opinion on: whoever decides on photos and manages nothing, also after the check was
    turned off (a line answer may still wait, and an unreadable record may be one that does), and a manager or an
    administrator while they hold a second check. None for everyone else: a viewer decides nothing. Which records those are is
    ``review_claims.hidden_checks`` for an inspection and ``decision_records.hidden_review`` for the ledger.

    Only what was said is left out. It does not make anybody ignorant of it: the verdict, the numbers and what they
    saw before say what they say, and none of this is tracked."""
    if deciding := _decides_photos(state, actor, assigned):
        return deciding
    if (actor and state.get("secondCheckBlind", True) and review_claims.checking(state)
            and (assigned or role(state, actor)) in ("manager", "admin")
            and holds_second_check(project, state, actor["username"])):
        return actor["username"]
    return None


def unaware(state, actor, first, actions):
    """Whether the first person's name and opinion were not displayed to this account until its second opinion was
    stored (``firstOpinionHidden``). It says nothing of what the person knew. True only when all of this holds:

    - the account was a ``plain_reader`` without interruption since the first opinion was stored;
    - the check was on when it was stored, not turned on later;
    - nobody else had said anything on the record before, and the account has not answered since.

    Decided from the project's record of access and setting changes; where that record may be incomplete, it is
    False. The project does not record when a server administrator became an ordinary account. ``first``: the opinion that waits (``actor``, ``at``); ``actions``: who acted on the record when."""
    since = first.get("at")
    history = state.get("accessHistory") or []
    if plain_reader(state, actor) is None or not since or (len(history) >= HISTORY_LIMIT and history[0]["at"] > since):
        return False
    name = actor["username"]
    for action in actions:
        if (action.get("actor"), action.get("at")) == (first.get("actor"), since):
            continue
        if action.get("actor") != name or (action.get("at") or "") > since:
            return False
    after = [entry for entry in history if entry["at"] > since]
    if any(entry["event"] in ("second_check_blind", "change_mode", "change_default_role") for entry in after):
        return False
    assigned = [entry for entry in history if entry["event"] == "assign" and entry.get("userId") == actor["id"]]
    held = [entry.get("role") or team_default(state) for entry in assigned if entry["at"] <= since][-1:]
    held += [entry.get("role") or team_default(state) for entry in assigned if entry["at"] > since]
    if any(given == "manager" or given not in ALLOWED["inspect"] for given in held):
        return False    # in between they were shown everything
    if is_owner(state, actor) or any(entry["event"] == "transfer_ownership" and name in (entry.get("previous"), entry.get("owner"))
                                     for entry in after):
        return False    # an owner without a role of their own is a manager
    changes = [entry for entry in after if entry["event"] == PERCENT_EVENT]
    return not changes or review_claims.checking(dict(secondCheckPercent=changes[0].get("previous")))


def holds_second_check(project, state, username):
    held = [item for item in state.get("reviewClaims", {})
            if review_claims.active_claim(state, item).get("owner") == username]
    if any(item.startswith("second/inspection/") for item in held):
        return True
    lines = [item.removeprefix("line/") for item in held if item.startswith("line/")]
    if not lines:
        return False
    from . import decision_records
    if not (store.v2_dir(project) / decision_records.FILE).is_file():
        return False
    # Only a pass waits for a second person here. Hiding things from the holder of a waiting record alone would
    # tell them so: where the check is on, a record in re-check nobody decided counts the same.
    on = review_claims.checking(state)
    with decision_records.connection(store.v2_dir(project)) as db:
        # A record nobody can read may be one that waits.
        return any(first != username and (waits == "pending" or (on and verdict in ("재검", None) and human is None))
                   for first, waits, verdict, human in db.execute(
            f"""select json_extract(body,'$.lineSecondCheck.first'), json_extract(body,'$.lineSecondCheck.state'),
                       json_extract(body,'$.verdict'), json_extract(body,'$.humanVerdict')
                from (select id, case when json_valid(body) then body end as body from mes.decisions)
                where id in ({",".join("?" for _ in lines)})""", lines))


AWAITS_ANSWER = "두 사람 확인을 기다리는 사진입니다. 두 사람 확인을 마친 뒤 다시 진행하십시오."


def require_own_line_answer_first(project, state, decision_id, reader):
    """As ``require_own_answer_first`` for a line record."""
    from . import decision_records
    with decision_records.connection(store.v2_dir(project)) as db:
        row = db.execute("select body from mes.decisions where id=?", (decision_id,)).fetchone()
    record = decision_records.record_recovery.readable(row[0]) if row else None    # the route names an unreadable one
    if record and decision_records.hidden_review(record, state, reader):
        raise ApiV2Error(409, "blind_second_check", AWAITS_ANSWER)


def require_own_answer_first(project, state, params, reader):
    """The second person is not sent the first person's answers on the marked areas (``attach_second_checks``),
    so saving one here would replace an answer nobody showed them; and nobody settles what was said on a photo
    while they are still to give their own opinion on it."""
    from . import inspection
    with inspection.connection(inspection.receipt(project, params["jid"])) as db:
        spec = stored_values.run_spec(db)
        if spec.get("mode") != "sorting" and review_claims.hidden_checks(
                db, state, params["jid"], reader, [int(params["pid"])]):
            raise ApiV2Error(409, "blind_second_check", AWAITS_ANSWER)


def second_checks(state):
    """Whether a decision of this project may wait for a second person: the check is on now
    (``review_claims.checking``), or it was on once, because a line record that waited then keeps waiting. A record of
    changes that may be incomplete counts as yes."""
    history = state.get("accessHistory") or []
    return review_claims.checking(state) or len(history) >= HISTORY_LIMIT or any(
        entry.get("event") == "second_check_percent" and entry.get("previous") for entry in history)


def second_person_reader(project, state, actor):
    """The account that is not told that a first opinion waits (``blind_reader``), where a decision may wait for a second
    person at all; None for everybody else."""
    return blind_reader(project, state, actor) if second_checks(state) else None


HISTORY_LIMIT = 10_000

CREATING_ROUTES = ("create_project", "create_sample_project")
CREATE_DENIAL = ("이 계정은 검사자·라벨러·보기 전용 역할만 받아 새 검사를 만들 수 없습니다. "
                 "새 프로젝트가 필요하면 담당자나 관리자에게 요청하십시오.")


def may_create_project(request, actor):
    """Whether this account may start a new inspection: create a project or its own sample project.

    Roles belong to projects, so the installation has no separate "creator" list. The rule is the one the home
    screen shows: a single-user install, the process token and administrators always may; a team member may
    unless every non-sample project they can see gives them only inspector, labeller or viewer work. A member
    who sees no project yet may create the first one (and becomes its owner)."""
    if not actor or actor["administrator"]:
        return True
    from .paging import project_page
    from .photo_pages import connection, metadata
    from .sample_project import sample_owner
    limited = False
    for project in project_page(request, 0, sys.maxsize):
        if sample_owner(project):
            continue
        with connection(project) as db:
            state, _ = metadata(db)
        if "operate" in allowed_actions(role(state, actor)):
            return True
        limited = True
    return not limited


PATCH_MANAGED_FIELDS = {"missRateTarget", "targetReviewShare", "reviewThreshold", "normalLabel", "fieldSettings"}


ACTION_DENIAL = {
    "read": "이 프로젝트를 볼 권한이 없습니다.",
    "manage": "프로젝트 담당자 또는 서버 관리자만 이 작업을 할 수 있습니다.",
    "export": "보기 전용 권한으로는 모델 패키지와 사진 자료를 내려받을 수 없습니다.",
    "label": "이 작업에는 사진 등록 또는 라벨 권한이 필요합니다.",
    "operate": "이 작업에는 프로젝트 작업 또는 학습 권한이 필요합니다.",
    "inspect": "이 작업에는 검사 판정 권한이 필요합니다.",
    "review": "이 작업에는 검토 권한이 필요합니다.",
    "admin": "서버 관리자만 이 작업을 할 수 있습니다.",
}


def require_action(assigned, action):
    if action not in allowed_actions(assigned):
        raise ApiV2Error(403, "forbidden", ACTION_DENIAL[action])


def can_delete_photo(state, actor, photo):
    assigned = role(state, actor)
    return assigned in ("admin", "manager") or (
        assigned in ALLOWED["label"] and photo.get("addedById") == actor["id"]
    )


ALLOWED = {
    "read": {"team", "manager", "labeller", "inspector", "viewer"},
    "label": {"team", "manager", "labeller"},
    "export": {"team", "manager", "labeller", "inspector"},
    "inspect": {"team", "manager", "inspector"},
    "operate": {"team", "manager"},
    "manage": {"manager"},
    "admin": set(),
    "review": {"team", "manager", "inspector", "labeller"},
}


ProjectAction = Literal["read", "label", "inspect", "operate", "manage", "admin", "review", "export"]


class EffectiveAccess(BaseModel):
    role: Literal["team", "manager", "labeller", "inspector", "viewer", "admin"]
    canDesignate: bool = False
    canSetTeamDefault: bool = False
    teamDefaultRole: DefaultRole = DEFAULT_ROLE
    newUserMode: Mode | None = None
    actions: list[ProjectAction]


def allowed_actions(assigned):
    return [action for action, roles in ALLOWED.items() if assigned == "admin" or assigned in roles]


OWNER_ROLE = ("프로젝트 소유자에게는 개별 역할을 지정할 수 없습니다. 소유자의 역할을 바꾸려면 서버 관리자가 "
              "프로젝트 설정에서 프로젝트 소유권을 다른 구성원에게 먼저 이전해야 합니다.")
OWNER_ROLE_KEPT = "프로젝트 소유자의 개별 역할은 서버 관리자만 해제할 수 있습니다. 서버 관리자에게 요청하십시오."
DEFAULT_ROLE_DENIAL = "서버 관리자 또는 담당자 권한이 있는 프로젝트 소유자만 기본 역할을 바꿀 수 있습니다."


def can_set_team_default(state, actor):
    return not actor or actor["administrator"] or (
        is_owner(state, actor) and "manage" in allowed_actions(role(state, actor))
    )


def effective_access(state, actor):
    assigned = role(state, actor)
    from .designation import can_designate
    return {
        "canDesignate": can_designate(state, actor),
        "canSetTeamDefault": can_set_team_default(state, actor),
        "teamDefaultRole": team_default(state),
        **({"newUserMode": state.get("accessMode", "team")} if actor and actor["administrator"] else {}),
        "role": assigned,
        "actions": allowed_actions(assigned),
    }


class Assignment(BaseModel):
    userId: str
    role: Role | None


class OwnershipTransfer(BaseModel):
    userId: str


class AccessChange(BaseModel):
    mode: Mode
    defaultRole: DefaultRole | None = None
    losingAccess: list[str] = Field(default_factory=list)


LOCAL_OPERATOR_ID = "process-token"
LOCAL_OPERATOR_NAME = "현장 사용자"


def person_formatter(request):
    accounts = getattr(request.app.state, "team_accounts", None)
    names = accounts.display_names() if accounts is not None else {}

    def format_person(username):
        # 로그인 없는 단일 사용자 구성의 기록 이름은 보고서에 내부 이름 대신 화면과 같은 말로 적는다.
        if username == LOCAL_OPERATOR_ID:
            return LOCAL_OPERATOR_NAME
        display = names.get(username)
        return f"{display} ({username})" if display and display != username else username

    return format_person


def has_accounts(request):
    """Whether people sign in to this server, each with an account of their own. An installation without a team has one
    user, whoever sits at the screen: what needs two people can never be answered there."""
    return getattr(request.app.state, "team_accounts", None) is not None


def team_users(request, **options):
    accounts = getattr(request.app.state, "team_accounts", None)
    if accounts is None:
        raise ApiV2Error(409, "team_required", "팀 서버에서 프로젝트 권한을 설정하십시오.")
    return accounts.users(**options)


def others_may(request, state, actor, action):
    """Is there an enabled account besides ``actor`` that has ``action`` in this project? Without accounts there is nobody else."""
    return has_accounts(request) and any(user["username"] != actor and action in allowed_actions(role(state, user))
                                         for user in team_users(request, enabled_only=True))


def snapshot(request, state, mode, limit=None, offset=0):
    accounts = team_users(request, enabled_only=True, limit=limit, offset=offset)
    hypothetical = dict(state, accessMode=mode)
    users, losing = [], []
    for user in accounts:
        if user["disabled"]:
            continue
        owner = is_owner(state, user)
        assigned = state.get("projectRoles", {}).get(user["id"])
        entry = dict(userId=user["id"], username=user["username"], role=role(state, user),
                     usesDefault=not (user["administrator"] or owner or assigned))
        if owner:
            # The old owner's explicit assignment survives a transfer, even when
            # it happens to match the implicit manager role.
            entry["roleAfterTransfer"] = role(dict(state, projectOwner=None), user)
        users.append(entry)
        if entry["role"] and not role(hypothetical, user):
            losing.append(user["id"])
    return dict(mode=state.get("accessMode", "team"), defaultRole=team_default(state),
                owner=owner_name(state), users=users, losingAccess=sorted(losing))


def member_revision(current):
    """Approval snapshots contain access decisions, never unrelated account details or audit text."""
    import hashlib
    import json

    # Match the browser's UTF-8 JSON arrays after it collects every page.
    people = sorted([u["userId"], u["username"], u["role"], u["usesDefault"], u.get("roleAfterTransfer")]
                    for u in current["users"])
    reviewed = [current["mode"], current["defaultRole"], current["owner"], people]
    return hashlib.sha256(json.dumps(reviewed, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def _check_review(request, state, current=None):
    from .routes import _check_approval_revision

    _check_approval_revision(request, state)
    expected = request.headers.get("x-mv-access-review")
    if expected is not None:
        live = current if current is not None else snapshot(request, state, "assigned")
        if member_revision(live) != expected:
            raise ApiV2Error(412, "revision_changed", "구성원 또는 역할이 바뀌었습니다. 다시 확인하십시오.")


PERCENT_EVENT = "second_check_percent"
# Entries a full history may lose, the first kind first: notes that anyone who inspects can cause at will (written here
# by an earlier version; now they have a list of their own, explanation_access.NOTES), then the review assignments a
# manager changes in daily work. Every other entry stays, also one a later version adds:
# a change of role or of a setting is never pushed out. Line keys have their own record (line_keys.KEY_EVENTS).
ORDINARY_EVENTS = ("map_during_second_check", "review_release", "review_takeover")


def _trim(history):
    """Drop the oldest ordinary entries of a full history, never the entry just written."""
    for ordinary in ORDINARY_EVENTS:
        excess = len(history) - HISTORY_LIMIT
        if excess <= 0:
            return
        oldest = set([i for i, entry in enumerate(history[:-1])
                      if isinstance(entry, dict) and entry.get("event") == ordinary][:excess])
        history[:] = [entry for i, entry in enumerate(history) if i not in oldest]


def audit(state, request, event, **details):
    history = state.setdefault("accessHistory", [])
    history.append(dict(event=event, at=datetime.now(timezone.utc).isoformat(),
        actor=getattr(request.state, "team_actor", {}).get("username", "process-token"), **details))
    _trim(history)


def check_new_user_projects(app, administrator, expected):
    """Recheck the project list and the rights a new account inherits without an individual role."""
    if expected is None:
        return
    import hashlib
    import json
    from types import SimpleNamespace
    from .paging import project_page
    from .photo_pages import connection, metadata

    request = SimpleNamespace(app=app, state=SimpleNamespace(team_actor=administrator))
    entries = []
    for project in project_page(request, 0, sys.maxsize):
        with connection(project) as db:
            state, _ = metadata(db)
        entries.append([project["id"], project["name"], state.get("accessMode", "team"), team_default(state)])
    entries.sort()
    encoded = json.dumps(entries, ensure_ascii=False, separators=(",", ":")).encode()
    if hashlib.sha256(encoded).hexdigest() != expected:
        raise ApiV2Error(412, "new_user_projects_changed",
                         "프로젝트 목록이나 접근 설정이 바뀌어 사용자를 추가하지 않았습니다. 적용할 역할을 다시 확인하십시오.")
    # Positions are meaningful only in the exact list whose digest the administrator confirmed.
    return [entry[0] for entry in entries]


def reserve_roles(app, administrator, roles, username=None):
    """Store the project roles chosen together with a new account, before that account exists.

    ``roles`` maps project ids to roles. Every project is checked first; then each role is stored under a fresh
    account id, which is returned with a function that removes them again. The caller creates the account with
    that id and calls the function when the account is refused, so an account is never left with only part of
    the roles its administrator chose (it would work under the project's default role instead).
    ``username``: a project may name an owner who has no account yet; the owner gets no role here either (``assign_role``).
    Project locks are never held together with the account store, so this cannot wait on a request that reads
    accounts inside a project transaction."""
    import logging
    import uuid
    from types import SimpleNamespace
    from .paging import project_page
    request = SimpleNamespace(app=app, state=SimpleNamespace(team_actor=administrator))
    found = {project["id"]: project for project in project_page(request, 0, sys.maxsize) if project["id"] in roles}
    missing = sorted(set(roles) - set(found))
    if missing:
        raise ApiV2Error(404, "unknown_project", "역할을 정한 프로젝트를 찾을 수 없습니다. 화면을 새로 고친 뒤 다시 시도하십시오.",
                         details={"projects": missing})
    identifier = uuid.uuid4().hex
    stored = []

    def release(reason="account_not_created"):
        for project_id in stored:
            try:
                with store.transaction(found[project_id]) as state:
                    state.get("projectRoles", {}).pop(identifier, None)
                    audit(state, request, "assign", userId=identifier, role=None, reason=reason)
            except Exception:  # the role belongs to an id no account will ever have; it is invisible and inert
                logging.getLogger(__name__).exception("Could not remove a reserved project role")
        stored.clear()

    try:
        for project_id, chosen in roles.items():
            with store.transaction(found[project_id]) as state:
                if is_owner(state, {"username": username}):
                    raise ApiV2Error(409, "owner_role", OWNER_ROLE, details={"project": found[project_id]["name"]})
                state.setdefault("projectRoles", {})[identifier] = chosen
                audit(state, request, "assign", userId=identifier, role=chosen, withNewAccount=True)
            stored.append(project_id)
    except Exception as error:
        release()
        if isinstance(error, ApiV2Error) and error.code == "owner_role":
            raise
        raise ApiV2Error(503, "roles_not_saved", "프로젝트 역할을 저장하지 못해 계정을 만들지 않았습니다. 잠시 뒤 다시 시도하십시오.") from error
    return identifier, release


@router.get("/access", openapi_extra=policy("read"))
def project_access(project_id: str, request: Request, preview: Mode = "assigned",
                   limit: Limit = 100, offset: Offset = 0) -> dict:
    from .routes import _project
    from .photo_pages import connection, metadata
    with connection(_project(request)) as db:
        state, _ = metadata(db)
    from .explanation_access import noted
    history = state.get("accessHistory", [])
    if notes := noted(state):
        history = sorted(history + notes, key=lambda entry: entry["at"])
    return {**snapshot(request,state,preview,limit,offset), "history":history[offset:offset+limit]}


@router.put("/access", openapi_extra=policy("destructive", AccessChange))
def set_access(project_id: str, request: Request, body: AccessChange) -> dict:
    from .routes import _project
    # Serialize changes to inherited access with a reviewed account's final check and creation.
    with getattr(request.app.state, "team_access_lock", nullcontext()), store.transaction(_project(request)) as state:
        actor = getattr(request.state, "team_actor", None)
        require_action(role(state, actor), "manage")
        if body.defaultRole is not None and not can_set_team_default(state, actor):
            raise ApiV2Error(403, "forbidden", DEFAULT_ROLE_DENIAL)
        current = snapshot(request,state,body.mode)
        _check_review(request, state, current)
        if current["losingAccess"] != sorted(body.losingAccess):
            raise ApiV2Error(409,"access_preview_changed","접근 권한을 잃는 사용자를 다시 확인하십시오.")
        if current["mode"] != body.mode:
            audit(state,request,"change_mode",previous=current["mode"],mode=body.mode,losingAccess=current["losingAccess"])
        state["accessMode"] = body.mode
        if body.defaultRole is not None and body.defaultRole != current["defaultRole"]:
            audit(state, request, "change_default_role", previous=current["defaultRole"], role=body.defaultRole)
            state["teamDefaultRole"] = body.defaultRole
    return {"mode":body.mode}


@router.put("/access/owner", openapi_extra=policy("destructive", OwnershipTransfer))
def transfer_ownership(project_id: str, request: Request, body: OwnershipTransfer) -> dict:
    from .routes import _project
    require_action("admin" if getattr(request.state, "team_actor", {}).get("administrator") else None, "admin")
    with store.transaction(_project(request)) as state:
        current = snapshot(request, state, "assigned")
        _check_review(request, state, current)
        target = next((u for u in current["users"] if u["userId"] == body.userId), None)
        if target is None:
            raise ApiV2Error(404, "unknown_user", "사용 중인 팀 구성원 계정을 선택하십시오.")
        previous = owner_name(state)
        if target["username"] != previous:
            state["projectOwner"] = target["username"]
            previous_role = state.setdefault("projectRoles", {}).pop(body.userId, None)
            audit(state, request, "transfer_ownership", previous=previous, owner=target["username"],
                  userId=body.userId, previousRole=previous_role)
    return {"owner": target["username"]}


@router.put("/access/assignment", openapi_extra=policy("destructive", Assignment))
def assign_role(project_id: str, request: Request, body: Assignment) -> dict:
    from .routes import _project
    member = next((user for user in team_users(request) if user["id"] == body.userId), None)
    if member is None:
        raise ApiV2Error(404,"unknown_user","사용자를 찾을 수 없습니다.")
    with store.transaction(_project(request)) as state:
        actor = getattr(request.state, "team_actor", None)
        require_action(role(state, actor), "manage")
        if is_owner(state, member):
            if body.role is not None:
                # Anybody with this right could lower the owner, who could not undo it.
                raise ApiV2Error(409, "owner_role", OWNER_ROLE)
            if body.userId in state.get("projectRoles", {}) and actor and not actor["administrator"]:
                # One that stands from an earlier version: taking it away gives the owner every right again.
                raise ApiV2Error(403, "forbidden", OWNER_ROLE_KEPT)
        _check_review(request, state)
        assignments = state.setdefault("projectRoles", {})
        if body.role is None:
            assignments.pop(body.userId, None)
        else:
            assignments[body.userId] = body.role
        audit(state,request,"assign",userId=body.userId,role=body.role)
    return body.model_dump()


ROUTES = {
    "create_smart_proposal": "label", "get_smart_proposal": "read", "review_smart_proposal": "label",
    "start_embeddings": "label", "embedding_status": "read", "cancel_embeddings": "label",
    "propagate_smart_prompt": "label",
    "result_heatmap": "read", "uploaded_preview": "read", "label_queue": "read", "evaluation_charts": "read", "routing_forecast": "read",
    "calibration_preview": "read", "reject_safety": "read", "apply_calibration": "operate", "rollback_calibration": "operate",
    "home_summary": "read", "operations_status": "read", "list_pass_copies": "read", "get_gpu_settings": "read", "get_region_draft": "read",
    "put_region_draft": "label", "delete_region_draft": "label",
    "list_registered_folders": "admin", "add_registered_folder": "admin",
    "rename_registered_folder": "admin", "remove_registered_folder": "admin",
    "release_registered_folder": "admin", "confirm_output_folder": "admin",
    "add_allowed_folder": "admin", "remove_allowed_folder": "admin",
    "drift_report":"read", "drift_thresholds":"manage", "operation_trends":"read", "search_decisions":"read",
    "drift_watch_status": "read", "drift_watch_settings": "manage", "release_drift_hold": "manage",
    "build_drift_reference": "manage", "drift_earlier_passes": "read", "recheck_earlier_passes": "manage",
    "send_candidate":"review","field_summary":"read","freeze_holdout":"operate","compare_field":"operate",
    "holdout_image":"operate",
    "review_queue":"read", "review_settings":"manage", "get_review_settings":"manage", "review_settings_raise":"manage", "flag_expert":"label",
    "disagreements":"manage","review_action":"review",
    "configure": "manage",
    "create_inference_key": "manage",
    "configure_inference_key": "manage",
    "resume_inference_key": "manage",
    "delete_settings_key": "admin",
    "read_settings": "admin",
    "revoke_inference_key": "manage",
    "server_disk_usage": "admin",
    "pretrained_files": "read", "start_pretrained_upload": "admin", "pretrained_upload_status": "admin",
    "append_pretrained_upload": "admin", "complete_pretrained_upload": "admin",
    "cancel_pretrained_upload": "admin", "approve_pretrained_file": "admin",
    "server_backups": "admin", "admin_summary": "admin", "held_work": "admin",
    "server_certificate": "admin",
    "upgrade_comparisons": "admin", "approve_upgrade_comparison": "admin", "set_upgrade_reference": "admin",
    "copy_reports": "admin",
    "backup_controls": "admin", "start_backup": "admin", "set_backup_keep": "admin",
    "start_backup_drill": "admin", "cancel_backup_drill": "admin",
    "copy_retention": "admin", "set_copy_retention": "admin", "confirm_copy_removal": "admin",
    "server_upgrade_readiness": "admin", "check_upgrade_readiness": "admin",
    "server_original_transfers": "admin",
    "member_allowances": "read",
    "server_queue": "admin",
    "release_queue_reservation": "admin",
    "set_gpu_settings": "admin",
    "set_retention": "admin",
    "settings": "admin",
    "subscription_admin": "admin",
    "subscription_configure": "admin",
    "subscription_force_disconnect": "admin",
    "test_connection": "admin",
    "test_webhook": "manage",
    "acknowledge_ledger_loss": "manage",
    "retry_operational_alert": "admin", "acknowledge_pass_copies": "manage", "save_watch_limit": "manage", "acknowledge_upgrade_notices": "manage",
    "alert_mail_state": "manage", "set_alert_mail": "manage", "test_alert_mail": "manage",
    "alert_mail_failures": "read", "retry_alert_mail": "admin",
    "line_pass_basis": "read",
    "line_review_photo": "read",
    "line_original_status": "read", "line_original": "read", "line_original_settings": "admin",
    "decided_line_photos": "read",
    "confirm_line": "inspect",
    "field_settings": "manage",
    "get_field_settings": "read",
    "review_inspection": "inspect",
    "close_handled": "inspect",
    "review_region": "inspect",
    "undo_inspection": "inspect",
    "settle_inspection": "manage",
    "settle_line": "manage",
    "accept": "label",
    "bulk_move": "label",
    "correct": "label",
    "create_label": "label",
    "import_csv": "manage",
    "import_labels": "label",
    "import_labels_folder": "label",
    "label_import_folders": "label",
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
    "removal_holds": "manage",
    "assign_role": "manage",
    "transfer_ownership": "admin",
    "delete_inspection": "manage",
    "delete_model": "manage",
    "delete_project": "manage",
    "list_inference_keys": "manage",
    "project_access": "manage",
    "preview_photo_reindex": "manage",
    "reindex_photos": "manage",
    "retention_settings": "manage",
    "set_access": "manage",
    "verify_photos": "manage",
    "webhook_state": "manage",
    "training_history": "read", "training_curves": "read", "model_timing": "read", "measure_model_timing": "operate",
    "activate_model": "operate",
    "change_pass_criterion": "operate",
    "save_reviewed_criterion": "operate",
    "anomaly_auto_ok": "manage",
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
    "create_inspection_report": "read",
    "create_model_report": "read",
    "create_project": "operate",
    "create_sample_project": "operate", "v2_capabilities": "read",
    "create_reader": "operate",
    "crop": "operate",
    "delete_label": "operate",
    "delete_label_legacy": "operate",
    "delete_photo": "label",
    "delete_photos": "manage",
    "describe_model": "operate",
    "fine_tune": "operate",
    "generate_synthetic_preview": "operate",
    "infer": "operate",
    "line_commissioning_window": "operate",
    "line_answer_not_delivered": "operate",
    "inspect_folder": "operate",
    "inspect_uploaded": "operate",
    "paired_training": "operate",
    "patch_project": "operate",
    "predict": "operate",
    "preview_enhancement": "operate",
    "search_models": "operate",
    "set_recipe": "manage",
    "start": "operate",
    "start_prelabel": "operate",
    "start_training": "operate",
    "start_watch": "manage",
    "subscription_disconnect": "operate",
    "subscription_login": "operate",
    "training_preflight": "operate",
    "upload": "operate",
    "watch_control": "manage",
    "anomaly_heatmap": "read",
    "availability": "read",
    "converted_labels": "export",
    "decisions": "read",
    "operation_day": "read",
    "line_response": "read",
    "decision_summary": "read",
    "review_pace": "manage",
    "designations": "read",
    "designation_preview": "read",
    "detection_original": "export",
    "download_model_package": "export",
    "download_report": "read",
    "enhancement_catalogue": "read",
    "events": "read",
    "export_labels": "export",
    "get_job": "read",
    "get_mask": "read",
    "get_prelabel_calibration": "read",
    "get_prelabel_photo": "read",
    "get_project": "read", "project_start_check": "read",
    "get_recipe": "read",
    "inspection_archive_status": "read",
    "inspection_csv": "read",
    "inspection_folders": "read",
    "inspection_folder_photos": "read",
    "inspection_image": "read",
    "inspection_results": "read",
    "inspection_rows": "read",
    "inspection_status": "read",
    "inspection_unjudged": "read",
    "list_inspections": "read",
    "list_photos": "read",
    "list_projects": "read",
    "mask_labelme": "export",
    "mask_overlay": "read",
    "model_results": "read",
    "model_evaluations": "read",
    "missed_evaluation_photos": "read",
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
