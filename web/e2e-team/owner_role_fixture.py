"""Give a project's owner an individual role, as versions before the refusal ``owner_role`` stored it.

Arguments: projects folder, project id, user id, role, name of the administrator who gave it.
"""
from pathlib import Path
import sys
from types import SimpleNamespace

from backend.api.routes_project import _load_project_unfenced
from backend.api.v2 import access, store


def lower(project_dir, project_id, user_id, role, administrator):
    folder, = Path(project_dir).glob(f"*-{project_id}")
    request = SimpleNamespace(state=SimpleNamespace(team_actor={"username": administrator}))
    with store.transaction(_load_project_unfenced(folder)) as state:
        state.setdefault("projectRoles", {})[user_id] = role
        access.audit(state, request, "assign", userId=user_id, role=role)


if __name__ == "__main__":
    lower(*sys.argv[1:])
