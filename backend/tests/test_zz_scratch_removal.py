import asyncio, dataclasses, os, time
from contextlib import contextmanager

import pytest

from backend.api.v2 import project_removal, store
from backend.tests.test_assistant_decision_preview import inspection_project, pending  # noqa
from backend.tests.test_assistant_project_removal import removal
from backend.tests.test_crosscheck_verdict import project_of
from backend.tests.test_team_assistant import session, wait  # noqa
pytest_plugins = ["backend.tests.test_team_server"]


@pytest.mark.parametrize("n", range(6))
def test_what_moves(session, inspection_project, monkeypatch, n):
    app, client = session
    pid = inspection_project[0]["project_id"]
    seen, files, reached = [], [], []
    original, walk = project_removal._read, project_removal.inventory

    def inventory(project):
        rows = walk(project)
        files.append(dict((r[0], r[1:]) for r in rows))
        return rows

    @contextmanager
    def read(project, *, preview):
        with original(project, preview=preview) as review:
            root = store.v2_dir(project)
            stat = {p.relative_to(root).as_posix(): (p.stat().st_size, p.stat().st_mtime_ns) for p in root.rglob("*") if p.is_file()}
            seen.append((time.time(), preview, review, stat))
            yield review

    monkeypatch.setattr(project_removal, "inventory", inventory)
    monkeypatch.setattr(project_removal, "_read", read)
    rid, provider, event = pending(session, "delete_project", dict(project_id=pid))
    runtime = app.state.assistant
    invoke = runtime.invoke

    async def competing(run, name, params):
        reached.append(name)
        return await invoke(run, name, params)

    monkeypatch.setattr(runtime, "invoke", competing)
    answer = removal(client, rid, event)
    end = wait(client, rid, "failed", "done")["events"][-1]
    lines = [str((answer, end.get("status"), end.get("reason"), reached))]
    for (t0, _, a, fa), (t1, p, b, fb) in zip(seen, seen[1:]):
        if a != b:
            lines.append(str((round(t1 - t0, 2), p, {f.name: (getattr(a, f.name), getattr(b, f.name)) for f in dataclasses.fields(a)
                                                     if getattr(a, f.name) != getattr(b, f.name)})))
            lines.append(str({k: (fa.get(k), fb.get(k)) for k in fa.keys() | fb.keys() if fa.get(k) != fb.get(k)}))
    for a, b in zip(files, files[1:]):
        if a != b:
            lines.append("files " + str({k: (a.get(k), b.get(k)) for k in a.keys() | b.keys() if a.get(k) != b.get(k)}))
    assert end["type"] != "error" and "delete_project" in reached, "\n".join(lines)
