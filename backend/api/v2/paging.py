"""Bounded collections under the installation's project root."""
import os
import pickle
import sqlite3
from contextlib import ExitStack
from itertools import islice
from pathlib import Path
from typing import Annotated

from fastapi import HTTPException, Query

from . import at_rest, record_wait, shared_cards, store
from .errors import ApiV2Error

_manifests = {}   # project folder -> (state of its files, the project as they describe it)
KEEP = 8000


def _load(directory, listed, before=None):
    """``_load_project_unfenced`` for a list, read again only when one of the two files that say it was written or linked.
    ``before``: ``at_rest.before_reading`` of the project, in which the state of both files stands already."""
    from backend.api.routes_project import _load_project_unfenced, reading

    if not listed or not reading():   # outside of a GET the project gets its current form while it is loaded
        return _load_project_unfenced(directory)
    names = "project.json", "labelsets.json"
    if before:
        at, (records, labelsets, *_) = before
        found = records[0], labelsets
    else:
        at, found = at_rest.now(), [at_rest.mark(f"{directory}/{name}") for name in names]
    marks = tuple((mark, os.path.islink(f"{directory}/{name}")) for mark, name in zip(found, names))
    kept = _manifests.get(str(directory))
    if kept and kept[0] == marks:
        return pickle.loads(kept[1])   # a copy of its own for each reader
    project = _load_project_unfenced(directory, listed=True)
    # A source that is an intake version is refused by what stands in a record of that version.
    source = project.get("source_dataset_dir")
    if at_rest.settled(marks, at) and not (source and Path(source).expanduser().resolve().name == "source"):
        if len(_manifests) >= KEEP:   # projects that are gone are never asked for again
            _manifests.clear()
        _manifests[str(directory)] = marks, pickle.dumps(project)
    return project


def listed(project):
    """This project as a list has it: read once more, after the state of its files was taken. The one that a request names was read
    before, and an answer could be kept beside files it was not read from."""
    from backend.api.routes_project import IncompleteProject

    directory = Path(project["project_dir"]).resolve()
    before = at_rest.before_reading(directory / "v2")
    try:
        again = store.ListedProject(_load(directory, True, before), directory)
    except (IncompleteProject, ValueError, HTTPException, OSError):
        return project
    again.before = before
    return again


Limit = Annotated[int, Query(ge=1, le=500)]
Offset = Annotated[int, Query(ge=0)]


def project_page(request, offset, limit):
    yield from islice(visible_projects(request), offset, offset + limit)


def visible_projects(request):
    """Stream one authorized traversal, including for summaries across all pages."""
    from backend.api.routes_project import IncompleteProject, _load_project_unfenced
    from . import photo_pages, unstarted
    from .access import visible
    route = getattr(getattr(request, "scope", {}).get("route"), "name", None)
    first_page = route in ("home_summary", "list_projects", "review_queue")   # the last one for 오늘
    registry = request.app.state.context_registry
    root = Path(request.app.state.project_dir).resolve()
    actor = getattr(request.state, "team_actor", None)
    # Existing and restored on-disk projects are registered once per listener.
    if not getattr(registry, "_v2_directories_indexed", False):
        # A registered path is loaded below, in row order. Re-registering it also opened a
        # write transaction per project, although an existing registration is never updated.
        with registry._db() as db:
            known = {root / path for path, in db.execute("select path from project_locations")}
        for directory in root.iterdir():
            if directory in known or directory.name.startswith(".") or directory.is_symlink() or not store.is_v2_project(directory):
                continue
            try:
                try:
                    project = _load_project_unfenced(directory, listed=first_page)
                except IncompleteProject as exc:
                    project = exc.project
                registry.register_project(project)
            except (ValueError, HTTPException, OSError):
                continue
        registry._v2_directories_indexed = True

    def projects():
        storage = {}  # only this traversal, never a project setting or an inspection result
        before = None
        while True:
            with registry._db() as db:
                if before is None:
                    rows = db.execute("select rowid,path from project_locations order by rowid desc limit 64").fetchall()
                else:
                    rows = db.execute("select rowid,path from project_locations where rowid<? order by rowid desc limit 64",
                                      (before,)).fetchall()
            for before, path in rows:
                if first_page and record_wait.gone():
                    raise shared_cards.Gone   # nobody waits for the rest of the projects
                directory = root / path
                if directory.parent != root or os.path.islink(directory) or not store.is_v2_project(directory):
                    continue
                with ExitStack() as card:
                    project, shown = None, False
                    try:
                        # Before anything of it is read, or an answer could be kept beside files it was not read from.
                        before_it = at_rest.before_reading(directory / "v2", record_wait.began()) if first_page else None
                        try:
                            project = _load(directory, first_page, before_it)
                        except IncompleteProject as exc:
                            project = exc.project  # still listed; opening it says what is missing
                        if first_page and directory.name != "..":
                            project = store.ListedProject(project, directory)
                            project.before = before_it
                            if route == "home_summary":
                                project.storage = storage
                                card.callback(setattr, project, "storage", None)
                            card.enter_context(photo_pages.card(project))
                            card.enter_context(store.one_reading())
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
