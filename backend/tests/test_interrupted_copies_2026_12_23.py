"""Copies whose publication was interrupted (rule C5, cross-check J8): what goes into a pass folder is on record before it
is visible there, so a server that stops in between leaves no file that nobody knows of. The case the reviewer of the join
found is in ``test_crosscheck_join_2026_12_23.py``; here is a server that stops without running another line."""
import threading

import pytest

from backend.api.v2 import decision_records, inspection, live_copies, store
from backend.tests.test_carried_decisions import run_id
from backend.tests.test_crosscheck_paths import allow_exception, until, watching  # noqa: F401
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_crosscheck_verdict import decide, held_pass, stand_in
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import first_pass
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart


def started(project):
    with decision_records.connection(store.v2_dir(project)) as db:
        live_copies.export_schema(db)
        return db.execute("select count(*) from mes.export_copy_started").fetchone()[0]


def passes_in(copies):
    """Of the visible folders: what a stop left staged is in a hidden one."""
    return [path.name for path in copies.folder.rglob("*") if path.is_file() and path.parent.name == "합격"
            and not any(part.startswith(".") for part in path.relative_to(copies.folder).parts)]


def stop_at_the_rename(api, run, monkeypatch, *, before):
    """The server stops at the publication: nothing after that point runs, neither the clean-up nor the confirmation."""
    rename = inspection.os.rename

    def stopped(source, target, **kwargs):
        if not before:
            rename(source, target, **kwargs)
        raise OSError("stopped")

    with monkeypatch.context() as patch:
        patch.setattr(inspection.os, "rename", stopped)
        patch.setattr(inspection, "_publication_stopped", lambda *args: None)
        patch.setattr(live_copies, "not_published", lambda *args, **kwargs: None)   # a stop leaves the staged folder as well
        try:
            api.post(run + "/copy", json={"folder": "sorted"})
        except OSError:
            pass


@pytest.mark.parametrize("restart", [False, True])
def test_a_copy_that_was_published_when_the_server_stopped_follows_its_record(watching, monkeypatch, restart):  # noqa: F811
    api, base, project, _, _, copies = watching
    stand_in(monkeypatch, held_pass)
    run, summary = first_pass(api, base)
    stop_at_the_rename(api, run, monkeypatch, before=False)
    assert len(passes_in(copies)) == 1 and started(project) == 1
    if restart:
        _restart(project)
        assert started(project) == 0 and len(passes_in(copies)) == 1   # it is a pass, and a copy like any other now
    decide(api, run, summary, 1, "NG", 1, override=True).raise_for_status()
    live_copies.settle(project, retry=True, wait=None)
    assert not passes_in(copies)
    live_copies.unfinished(project)
    assert started(project) == 0 and not live_copies.issues(project)


def test_a_record_that_changed_unseen_is_compared_with_an_interrupted_copy_at_the_start(watching, monkeypatch):  # noqa: F811
    """The change did not reach the copy (here: its queue was lost). The start asks the record itself."""
    api, base, project, _, _, copies = watching
    stand_in(monkeypatch, held_pass)
    run, summary = first_pass(api, base)
    stop_at_the_rename(api, run, monkeypatch, before=False)
    with monkeypatch.context() as patch:
        patch.setattr(live_copies, "take_back", lambda *args, **kwargs: False)
        decide(api, run, summary, 1, "NG", 1, override=True).raise_for_status()
    assert len(passes_in(copies)) == 1
    _restart(project)
    assert not passes_in(copies) and started(project) == 0


def test_a_copy_that_was_never_published_is_no_missing_part(watching, monkeypatch):  # noqa: F811
    api, base, project, _, _, copies = watching
    stand_in(monkeypatch, held_pass)
    run, summary = first_pass(api, base)
    stop_at_the_rename(api, run, monkeypatch, before=True)
    assert not passes_in(copies) and started(project) == 1
    _restart(project)
    assert started(project) == 0
    with inspection.connection(inspection.home(project) / run_id(run)) as db:
        assert db.execute("select count(*) from export_copies").fetchone()[0] == 0
    decide(api, run, summary, 1, "NG", 1, override=True).raise_for_status()
    live_copies.settle(project, retry=True, wait=None)
    assert not live_copies.issues(project)


@pytest.mark.usefixtures("opened_release")
def test_a_watch_copy_that_was_visible_when_the_server_stopped_follows_its_record(watching, monkeypatch):  # noqa: F811
    api, base, project, start, drop, copies = watching
    assert allow_exception(api, base).status_code == 200
    real, stopped = live_copies.copied, []

    def stop(db, pid, label, name):
        if label == "합격" and not stopped:
            stopped.append(pid)   # visible, on record as planned, and nothing after that
            return None
        return real(db, pid, label, name)

    # The watch does not copy again: the server did not come back to it.
    copy = inspection.copy_watch_results
    monkeypatch.setattr(live_copies, "copied", stop)
    monkeypatch.setattr(inspection, "copy_watch_results", lambda *a, **kw: None if stopped else copy(*a, **kw))
    run = start()
    drop("a.png", 200)
    until(lambda: stopped)
    until(lambda: passes_in(copies))
    summary = api.get(run).json()
    item = api.get(run + "/photos").json()["items"][0]
    decide(api, run, summary, item["id"], "NG", item["decisionRevision"], override=True).raise_for_status()
    live_copies.settle(project, retry=True, wait=None)
    assert not passes_in(copies)
    assert not live_copies.issues(project)


@pytest.mark.usefixtures("opened_release")
def test_a_watch_copy_goes_to_the_verdict_of_now_when_the_copying_continues(watching, monkeypatch):  # noqa: F811
    api, base, project, start, drop, copies = watching
    assert allow_exception(api, base).status_code == 200
    real, stopped, hold = live_copies.copied, [], threading.Event()

    def stop(db, pid, label, name):
        if label == "합격" and not stopped:
            stopped.append(pid)   # visible, on record as planned, and nothing after that
            return None
        return real(db, pid, label, name)

    copy = inspection.copy_watch_results
    monkeypatch.setattr(live_copies, "copied", stop)
    monkeypatch.setattr(inspection, "copy_watch_results",
                        lambda *a, **kw: None if stopped and not hold.is_set() else copy(*a, **kw))
    run = start()
    drop("a.png", 200)
    until(lambda: stopped and passes_in(copies))
    item = api.get(run + "/photos").json()["items"][0]
    decide(api, run, api.get(run).json(), item["id"], "NG", item["decisionRevision"], override=True).raise_for_status()
    hold.set()
    drop("ng.png", 40)
    until(lambda: "ng.png" in copies().get("불합격", []))
    live_copies.settle(project, retry=True, wait=None)
    assert not passes_in(copies)
    assert not live_copies.issues(project)


def test_the_status_of_a_project_without_an_interrupted_copy_asks_no_folder(watching, monkeypatch):  # noqa: F811
    _, _, project, *_ = watching
    monkeypatch.setattr(live_copies, "_there", lambda *args: pytest.fail("no copy was interrupted"))
    assert live_copies.unfinished(project) == 0
