"""Resolve the effective roles of all members before an assistant approval."""
from fastapi import HTTPException

from backend.api.v2.access import DEFAULT_ROLE_DENIAL, is_owner, member_revision

from . import own_page

ACCESS_CHANGED = "구성원 또는 역할이 바뀌었습니다. 프로젝트 설정에서 권한을 다시 확인하십시오."


async def read_members(client, url, mode):
    members = {}
    losing = set()
    page_size = 500
    header = None
    while True:
        response = await client.get(url, params={"preview": mode, "limit": page_size, "offset": len(members)})
        if not response.is_success:
            raise HTTPException(response.status_code, "구성원의 접근 권한을 확인할 수 없습니다.")
        page = response.json()
        current = {k: page[k] for k in ("mode", "defaultRole", "owner")}
        if header is not None and current != header:
            raise HTTPException(412, ACCESS_CHANGED)
        header = current
        for person in page["users"]:
            if person["userId"] in members:
                raise HTTPException(412, ACCESS_CHANGED)
            members[person["userId"]] = person
        losing.update(page["losingAccess"])
        if len(page["users"]) < page_size:
            return {**current, "users": list(members.values()), "losingAccess": sorted(losing)}


async def access_preview(run, url, tool, target):
    mode = target["mode"] if tool == "set_access" else "assigned"
    if tool == "set_access" and target.get("defaultRole") and not run["access"].get("canSetTeamDefault"):
        raise HTTPException(403, DEFAULT_ROLE_DENIAL)
    snapshot = await read_members(run["client"], url, mode)
    revision = member_revision(snapshot)
    if run.setdefault("reviewed_members", revision) != revision:
        raise HTTPException(412, ACCESS_CHANGED)
    users = {user["userId"]: user for user in snapshot["users"]}
    if tool == "assign_role":
        user = users.get(target["userId"])
        if not user:
            raise HTTPException(404, "역할을 변경할 계정을 찾을 수 없습니다.")
        owner = is_owner({"projectOwner": snapshot["owner"]}, user)
        if owner and target["role"] is not None:
            raise own_page.owner_role()
        # A role that an earlier version gave an owner: the server administrator takes it away, on a card or on the page.
        if owner and not run.get("admin") and (user["role"] != "manager" or user["roleAfterTransfer"] == "manager"):
            raise own_page.owner_role_kept()
        if user["role"] == "admin":
            role = "admin"
        elif target["role"] is not None:
            role = target["role"]
        elif owner:
            role = "manager"
        else:
            role = snapshot["defaultRole"] if snapshot["mode"] == "team" else None
        return {"username": user["username"], "previousRole": user["role"], "nextRole": role,
                "ownerAssignment": owner}

    if sorted(target["losingAccess"]) != snapshot["losingAccess"]:
        raise HTTPException(409, "접근 권한을 잃는 사용자를 다시 확인하십시오.")
    default = target["defaultRole"] or snapshot["defaultRole"]
    gained = []
    affected = []
    if target["mode"] == "team":
        for user in users.values():
            if user["role"] is None:
                gained.append(user["username"])
            elif user["usesDefault"] and user["role"] != default:
                affected.append(user["username"])
    return {
        "previousMode": snapshot["mode"],
        "previousDefaultRole": snapshot["defaultRole"],
        "nextDefaultRole": default,
        "losingUsers": sorted(users[uid]["username"] for uid in snapshot["losingAccess"]),
        "gainingUsers": sorted(gained),
        "affectedDefaultUsers": sorted(affected),
    }
