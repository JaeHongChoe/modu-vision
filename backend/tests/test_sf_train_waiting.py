"""A training that waits says how many trainings of all projects are before it, and nothing else about them (S144)."""
from pathlib import Path
import sqlite3
from types import SimpleNamespace

import pytest

from backend.api import routes_training
from backend.api.v2 import durations, photo_pages, store
from backend.engine.job_scheduler import JobScheduler
from backend.engine.job_store import ledger
from backend.engine.shared_scheduler import shared_leases
from backend.tests.test_service_s1_03 import _queued, stores  # noqa: F401
from backend.tests.test_team_server import login, team  # noqa: F401

DEVICE = {"host": "local-compute", "selector": "all"}


def test_the_queue_counts_trainings_of_every_project_in_claim_order(stores):  # noqa: F811
    book, leases = stores
    scheduler = JobScheduler(book, leases)
    running = _queued(book, scheduler, "running", "project-a", resources=DEVICE)
    assert scheduler.claim_job("worker", {"hosts": ["local-compute"]}).job_id == running
    # An inspection is on the server too: it is no training and never counts.
    inspection = book.submit(dict(workspace_id="ws-1", project_id="project-c", actor_id="a", mode="local"), "ns:c",
                             "folder_inspection", {}, "inspection", job_id="inspection")
    book.begin_attempt(inspection.id, inspection.revision, "local", None, None)
    first = _queued(book, scheduler, "first", "project-b")
    mine = _queued(book, scheduler, "mine", "project-c")
    urgent = _queued(book, scheduler, "urgent", "project-d", priority=5)
    ids = lambda job: [row["id"] for row in scheduler.trainings_ahead(job)]  # noqa: E731
    assert ids(mine) == [running, urgent, first]
    assert ids(urgent) == [running]
    assert scheduler.trainings_ahead(running) is None and scheduler.trainings_ahead("unknown") is None


@pytest.fixture
def waiting(team, tmp_path, monkeypatch):  # noqa: F811
    """A training of a closed project holds the device, one of another closed project queues, then the member's own."""
    app, client = team
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(tmp_path / "isolated"))
    monkeypatch.setenv("VISION_RESOURCE_LEASE_DB", str(tmp_path / "isolated" / "leases.sqlite3"))
    book, leases = ledger(), shared_leases()
    manager = routes_training.training_job_manager
    monkeypatch.setattr(manager, "_leases", leases)
    core = app.state.core
    registry = core.state.context_registry
    admin = login(client, "admin")
    records = {}
    monkeypatch.setattr(manager, "get_job", records.get)

    def create(name):
        made = client.post("/api/v2/projects", headers=admin, json={"name": name, "task": "classification"})
        assert made.is_success, made.text
        return registry.local_project(made.json()["id"], None)

    def submit(project, job, basis, *, holds=False):
        context = registry.context(project, None)
        ref = book.submit(context, registry.project_key(context), "training", {}, job_id=job,
                          output_dir=str(Path(project["models_dir"]) / job), registry_root=str(registry.root),
                          project_dir=project["project_dir"])
        entry = dict(kind="training", created_at=1.0, last_state="queued", durationBasis=basis)
        with store.project_lock(project), photo_pages.connection(project) as db:
            photo_pages.insert_jobs(db, {job: entry})
        JobScheduler(book, leases).enqueue(ref.id, ref.revision, resources=DEVICE)
        if holds:
            assert JobScheduler(book, leases).claim_job("w", {"hosts": ["local-compute"]}).job_id == job
        else:
            records[job] = routes_training.JobRecord(
                job_id=job, task="classification", preset="fast", dataset_path="", status="queued", phase="queued",
                output_dir=str(Path(project["models_dir"]) / job))

    closed, other, opened = create("비공개 부품 가"), create("비공개 부품 나"), create("함께 쓰는 부품")
    for project in (closed, other):
        address = f"/api/v2/projects/{project['id']}/access"
        preview = client.get(address, params={"preview": "assigned"}).json()
        assert client.put(address, headers=admin, json={"mode": "assigned",
                                                        "losingAccess": preview["losingAccess"]}).is_success
    submit(closed, "job_closed_running", {"photoCount": 10}, holds=True)
    submit(other, "job_closed_queued", {"photoCount": 20})
    submit(opened, "job_mine", {"photoCount": 30})
    submit(opened, "job_later", {"photoCount": 30})
    login(client, "member")
    request = SimpleNamespace(app=core)

    def view():
        answer = client.get(f"/api/v2/projects/{opened['id']}/jobs/job_mine")
        assert answer.status_code == 200, answer.text
        return answer

    return SimpleNamespace(
        view=view, client=client, closed=closed, other=other, opened=opened, submit=submit, leases=leases, book=book,
        measured=lambda job, basis, seconds: durations.record(request, "p", job, basis, seconds))


def test_the_count_covers_a_project_the_person_cannot_open_and_names_nothing_of_it(waiting):
    w = waiting
    for project in (w.closed, w.other):
        assert w.client.get(f"/api/v2/projects/{project['id']}").status_code == 404
    answer = w.view()
    body = answer.json()
    assert body["state"] == "queued"
    assert body["trainingsAhead"] == 2  # the one on the device and the one queued before it, not the later one
    assert body["trainingsAheadSeconds"] is None  # nothing of their kind was measured on this server
    for secret in (w.closed["id"], w.closed["name"], str(w.closed["project_dir"]), w.other["id"], w.other["name"],
                   str(w.other["project_dir"]), "job_closed", "job_later"):
        assert secret not in answer.text


def test_the_time_is_given_only_when_every_training_ahead_was_measured(waiting):
    w = waiting
    w.measured("earlier-1", {"photoCount": 10}, 600.0)
    assert w.view().json()["trainingsAheadSeconds"] is None
    w.measured("earlier-2", {"photoCount": 20}, 300.0)
    assert 800 < w.view().json()["trainingsAheadSeconds"] <= 900


def test_a_training_that_outlasts_the_earlier_ones_leaves_the_time_unknown(waiting):
    w = waiting
    w.measured("earlier-1", {"photoCount": 10}, 0.001)
    w.measured("earlier-2", {"photoCount": 20}, 300.0)
    body = w.view().json()
    assert body["trainingsAhead"] == 2 and body["trainingsAheadSeconds"] is None


def test_trainings_on_the_device_at_the_same_time_do_not_add_up(waiting):
    w = waiting
    w.measured("earlier-1", {"photoCount": 10}, 600.0)
    w.measured("earlier-2", {"photoCount": 20}, 300.0)
    with w.leases.connect() as db:
        db.execute("UPDATE leases SET selector='0'")
    w.submit(w.closed, "job_closed_second", {"photoCount": 10})
    with w.book._tx() as db:
        db.execute("UPDATE jobs SET state='running' WHERE id='job_closed_second'")
    assert w.leases.acquire("job_closed_second", "local-compute", "1")
    body = w.view().json()
    assert body["trainingsAhead"] == 3 and body["trainingsAheadSeconds"] is None


def test_an_unreadable_queue_gives_no_number(waiting, monkeypatch):
    def broken(*_):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(JobScheduler, "trainings_ahead", broken)
    body = waiting.view().json()
    assert body["state"] == "queued" and body["trainingsAhead"] is None and body["trainingsAheadSeconds"] is None


def test_no_zero_time_for_a_training_still_ahead(monkeypatch):
    from backend.api.v2 import waiting_trainings
    monkeypatch.setattr(waiting_trainings, "_left", lambda *_: .01)
    assert waiting_trainings._seconds(None, [dict(state="running")]) is None


@pytest.mark.parametrize("status", ["{}", "[" * 5000], ids=["missing", "nested"])
def test_an_unreadable_device_is_unknown(tmp_path, status):
    (tmp_path / "status.json").write_text(status)
    row = SimpleNamespace(remote_device_name=None, trainer=None, launch_spec={"device": "invalid"},
                          job_id="job", status="running", output_dir=tmp_path)
    assert routes_training._job_device_name(row) is None
    row.launch_spec["device"] = "cpu"
    assert routes_training._job_device_name(row) == "cpu"
