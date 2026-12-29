"""Bounded collections under the installation's project root."""
import sqlite3
from itertools import islice
from pathlib import Path
from typing import Annotated

from fastapi import HTTPException, Query

from . import store
from .errors import ApiV2Error

Limit = Annotated[int, Query(ge=1, le=500)]
Offset = Annotated[int, Query(ge=0)]


def project_page(request, offset, limit):
    yield from islice(visible_projects(request), offset, offset + limit)


def visible_projects(request):
    """Stream one authorized traversal, including for summaries across all pages."""
    from backend.api.routes_project import IncompleteProject, _load_project_unfenced
    from . import unstarted
    from .access import visible
    route = getattr(getattr(request, "scope", {}).get("route"), "name", None)
    registry = request.app.state.context_registry
    root = Path(request.app.state.project_dir).resolve()
    actor = getattr(request.state, "team_actor", None)
    # Existing and restored on-disk projects are registered once per listener.
    if not getattr(registry, "_v2_directories_indexed", False):
        for directory in root.iterdir():
            if directory.name.startswith(".") or directory.is_symlink() or not store.is_v2_project(directory):
                continue
            try:
                try:
                    project = _load_project_unfenced(directory)
                except IncompleteProject as exc:
                    project = exc.project
                registry.register_project(project)
            except (ValueError, HTTPException, OSError):
                continue
        registry._v2_directories_indexed = True

    def projects():
        before = None
        while True:
            with registry._db() as db:
                if before is None:
                    rows = db.execute("select rowid,path from project_locations order by rowid desc limit 64").fetchall()
                else:
                    rows = db.execute("select rowid,path from project_locations where rowid<? order by rowid desc limit 64",
                                      (before,)).fetchall()
            for before, path in rows:
                directory = root / path
                if directory.parent != root or directory.is_symlink() or not store.is_v2_project(directory):
                    continue
                project, shown = None, False
                try:
                    try:
                        project = _load_project_unfenced(directory)
                    except IncompleteProject as exc:
                        project = exc.project  # still listed; opening it says what is missing
                    shown = visible(project, actor)
                except (ApiV2Error, sqlite3.Error) as exc:   # its settings cannot be read now: the first page says so
                    unstarted.say(directory / "v2", "A list goes on without a project", exc)
                    if project is not None:
                        # Reserve a place for known readers without consulting the records again.
                        # An unknown role gets only the anonymous notice on Home.
                        notice = (unstarted.notice(project, unstarted.SUMMARY, actor)
                                  if route == "home_summary" or route == "review_queue" and unstarted.passing(exc) else None)
                        unstarted.leave_out(request, project)
                        if notice and notice.projectId:
                            shown = True
                except (ValueError, HTTPException, OSError):
                    pass
                else:
                    unstarted.works(directory / "v2", "A list goes on without a project")
                if shown:
                    yield project
            if len(rows) < 64:
                break
    yield from projects()
