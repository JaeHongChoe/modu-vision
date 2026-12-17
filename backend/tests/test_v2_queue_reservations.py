"""Only a server administrator may confirm the observed, ended worker's reservation."""
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import psutil
import pytest

from backend.api import routes_training
from backend.engine.job_store import ledger
from backend.engine.shared_scheduler import shared_leases
from backend.tests.test_team_server import login, team  # noqa: F401


QUEUE = "/api/v2/server/queue"
REASON = "학습 프로세스 종료 및 장치 상태 확인"


@pytest.fixture
def held(team, tmp_path, monkeypatch):
    app, client = team
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(tmp_path / "isolated"))
    monkeypatch.setenv("VISION_RESOURCE_LEASE_DB", str(tmp_path / "isolated" / "leases.sqlite3"))
    book, leases = ledger(), shared_leases()
    monkeypatch.setattr(routes_training.training_job_manager, "_leases", leases)
    admin = login(client, "admin")
    actor = next(u["id"] for u in app.state.accounts.users() if u["administrator"])
    registry = app.state.core.state.context_registry

    def create(name):
        result = client.post("/api/v2/projects", headers=admin, json={"name": name, "task": "classification"})
        assert result.is_success, result.text
        return result.json()["id"]

    first, second = create("종료한 학습"), create("다른 학습")
    project = registry.local_project(first, None)
    context = registry.context(project, None)
    job = "job_1700000000_a12bcd"
    output = Path(project["models_dir"]) / job
    output.mkdir(parents=True, exist_ok=True)
    metadata = dict(job_id=job, output_dir=str(output), registry_root=str(registry.root),
                    project_dir=project["project_dir"])
    row = book.submit(context, registry.project_key(context), "training", {}, **metadata)
    attempt = book.begin_attempt(job, row.revision, "local", None, None)
    book.transition(job, book.get(job).revision, "interrupt")
    assert leases.acquire_for_job(job, "local-compute", "2", project_id=first)[0]
    assert leases.stamp_fence(job, attempt.fencing_token)
    leases.mark_uncertain_fenced(job, attempt.fencing_token)
    # Use an actual process identity, observed before and after a clean exit. No GPU is used.
    journal = output / "local_job.json"
    with subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE) as child:
        created = psutil.Process(child.pid).create_time()
        child.communicate(b"\n", timeout=10)
        assert child.returncode == 0
    journal.write_text(json.dumps(dict(job_id=job, owner_pid=child.pid, owner_created_at=created)))
    url = f"/api/v2/projects/{first}/queue/reservations/{job}/confirm-release"
    return SimpleNamespace(
        app=app, client=client, admin=admin, actor=actor, first=first, second=second, output=output, url=url,
        job=job, book=book, leases=leases, attempt=attempt, journal=journal,
    )


def observed(h):
    result = h.client.get(QUEUE)
    assert result.status_code == 200, result.text
    assert result.json()["items"] == []  # the owner is no longer an active job
    reservations = result.json()["unconfirmedReservations"]
    assert len(reservations) == 1
    item = reservations[0]
    assert item["jobId"] == h.job and item["projectId"] == h.first and item["projectName"] == "종료한 학습"
    assert item["gpuIndex"] == 2
    assert item["deviceScope"] == "indexed"
    assert set(item) == {"jobId", "projectId", "projectName", "gpuIndex", "deviceScope", "revision", "state"}
    assert str(h.output) not in result.text
    return item


def choice(h):
    current = observed(h)
    assert current["state"] == "ready"
    return {"revision": current["revision"], "confirm": True, "reason": REASON}


def confirmations(h):
    return [e["payload"] for e in h.book.events(h.job) if e["event"] == "reservation_release_confirmed"]


def test_release_audits_the_authenticated_administrator_and_only_the_observed_reservation(held):
    h = held
    body = choice(h)
    assert h.client.post(h.url, json=body).status_code == 403
    other = h.url.replace(h.first, h.second)
    assert h.client.post(other, json=body, headers=h.admin).status_code == 404
    assert not confirmations(h)
    assert len(h.leases.list()) == 1
    response = h.client.post(h.url, json={**body, "reason": " " + REASON + " "}, headers=h.admin)
    assert response.status_code == 200, response.text
    assert response.json() == {"jobId": h.job, "released": True, "outcomeRecorded": True}
    assert h.client.get(QUEUE).json()["unconfirmedReservations"] == []
    assert h.leases.list() == []
    assert h.client.post(h.url, json=body, headers=h.admin).status_code == 409
    assert len(confirmations(h)) == 1
    event = confirmations(h)[0]
    assert event["actor"] == h.actor and event["reason"] == REASON and event["liveness"] == "gone"
    assert event["fence"] == h.attempt.fencing_token
    released = [e["payload"] for e in h.book.events(h.job) if e["event"] == "reservation_released"]
    assert len(released) == 1 and released[0]["actor"] == h.actor
    assert h.book.record(h.job)["state"] == "interrupted"


def test_unreadable_release_reason_never_changes_the_lease_or_the_record(held):
    h = held
    body = choice(h)
    for reason in ("\u115f\u1160\u3164", "\u034f" * 3, "\u2800" * 3, "\uffa0" * 3, "\u0300" * 3,
                   "\u3164" * 3, "종료\u2028확인", "종료\u2029확인"):
        reply = h.client.post(h.url, json={**body, "reason": reason}, headers=h.admin)
        assert reply.status_code == 422 and reply.json()["code"] == "invalid_request"
        assert choice(h) == body and not confirmations(h)
    reason = "장치 e\u0301 종료 확인"
    h.client.post(h.url, json={**body, "reason": reason}, headers=h.admin).raise_for_status()
    assert confirmations(h)[0]["reason"] == reason


def test_release_requires_administrator_even_for_an_assigned_quality_manager(held):
    h = held
    body = choice(h)
    uid = next(u["id"] for u in h.app.state.accounts.users() if not u["administrator"])
    for role in ("manager", "inspector", "viewer"):
        admin = login(h.client, "admin")
        changed = h.client.put(f"/api/v2/projects/{h.first}/access/assignment", headers=admin,
                               json={"userId": uid, "role": role})
        assert changed.is_success, changed.text
        headers = login(h.client, "member")
        assert h.client.get(QUEUE).status_code == 403
        assert h.client.post(h.url, headers=headers, json=body).status_code == 403
    assert len(h.leases.list()) == 1 and not confirmations(h)


def test_release_needs_a_real_confirmation_a_reason_and_the_same_revision(held):
    h = held
    body = choice(h)
    for altered in ({"confirm": False}, {"confirm": 1}, {"reason": "  가  "}, {"reason": "가" * 501},
                    {"revision": None}, {"actor": "다른 사람"}, {"fence": 1},
                    {"reason": "\u200b" * 3}, {"reason": "작업\u202e종료"}):
        response = h.client.post(h.url, json={**body, **altered}, headers=h.admin)
        assert response.status_code == 422, response.text
    for key in body:
        response = h.client.post(h.url, json={k: v for k, v in body.items() if k != key}, headers=h.admin)
        assert response.status_code == 422
    assert h.leases.stamp_fence(h.job, h.attempt.fencing_token + 1)
    stale = h.client.post(h.url, headers=h.admin, json=body)
    assert stale.status_code == 409 and stale.json()["code"] == "reservation_changed"
    assert h.leases.list()[0]["fence"] == h.attempt.fencing_token + 1 and not confirmations(h)


@pytest.mark.parametrize(("change", "state"), [
    ("alive", "active"), ("missing", "unverified"), ("unreadable", "unverified"),
    ("remote", "remote"), ("active", "active"), ("unknown", "unverified"),
])
def test_release_rechecks_exit_and_refuses_when_evidence_is_not_sufficient(held, monkeypatch, change, state):
    from backend.engine import local_training_worker

    h = held
    body = choice(h)
    if change in ("alive", "unknown"):
        monkeypatch.setattr(local_training_worker, "_liveness", lambda _: True if change == "alive" else None)
    elif change == "remote":
        with h.leases.connect() as db:
            db.execute("UPDATE leases SET remote=1 WHERE job_id=?", (h.job,))
    elif change == "missing":
        h.journal.unlink()
    elif change == "unreadable":
        h.journal.write_text("{")
    elif change == "active":
        h.book.transition(h.job, h.book.get(h.job).revision, "resume")
    view = h.client.get(QUEUE).json()["unconfirmedReservations"][0]
    assert view["state"] == state
    for revision in (body["revision"], view["revision"]):
        refused = h.client.post(h.url, json={**body, "revision": revision}, headers=h.admin)
        assert refused.status_code == 409
        assert refused.json()["code"] in ("reservation_changed", "reservation_held")
    assert h.leases.list()[0]["uncertain"] and not confirmations(h)


def test_release_verifies_the_project_namespace_and_does_not_offer_an_unrelated_job(held):
    h = held
    body = choice(h)
    with h.book._connect() as db:
        db.execute("UPDATE jobs SET project_key=? WHERE id=?", ("different", h.job))
        db.commit()
    assert h.client.get(QUEUE).json()["unconfirmedReservations"] == []
    assert h.client.post(h.url, json=body, headers=h.admin).status_code == 404
    assert h.leases.list()[0]["uncertain"] and not confirmations(h)


def test_release_records_confirmation_first_and_returns_an_incomplete_outcome_honestly(held, monkeypatch):
    import sqlite3
    h = held
    body = choice(h)
    save = h.book.record_event
    def refuse(*args, **kwargs):
        raise sqlite3.OperationalError("unavailable")
    monkeypatch.setattr(h.book, "record_event", refuse)
    response = h.client.post(h.url, json=body, headers=h.admin)
    assert response.status_code == 409 and response.json()["code"] == "reservation_held"
    assert h.leases.list()[0]["uncertain"] and not confirmations(h)

    def refuse_outcome(job, event, payload):
        if event == "reservation_released":
            refuse()
        save(job, event, payload)
    monkeypatch.setattr(h.book, "record_event", refuse_outcome)
    result = h.client.post(h.url, json=body, headers=h.admin)
    assert result.status_code == 200 and result.json()["outcomeRecorded"] is False
    assert not h.leases.list() and len(confirmations(h)) == 1


def test_a_different_or_invalid_worker_identity_cannot_authorize_release(held):
    h = held
    body = choice(h)
    original = json.loads(h.journal.read_text())
    # Even a different worker that has since exited requires its own confirmation.
    with subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE) as other:
        created = psutil.Process(other.pid).create_time()
        other.communicate(b"\n", timeout=10)
        assert other.returncode == 0
    h.journal.write_text(json.dumps(dict(original, owner_pid=other.pid, owner_created_at=created)))
    assert choice(h)["revision"] != body["revision"]
    refused = h.client.post(h.url, json=body, headers=h.admin)
    assert refused.status_code == 409 and refused.json()["code"] == "reservation_changed"
    for other_identity in ({"owner_pid": None}, {"owner_created_at": 0}, {"owner_created_at": float("inf")},
                           {"output_dir": str(h.output.parent)}, {"job_id": h.job + "2"},
                           {"lease_owner": "different"}, {"lease_path": str(h.output / "other.sqlite3")}):
        h.journal.write_text(json.dumps(dict(original, **other_identity)))
        view = observed(h)
        assert view["state"] == "unverified"
        assert h.client.post(h.url, json={**body, "revision": view["revision"]}, headers=h.admin).status_code == 409
    assert h.leases.list()[0]["uncertain"] and not confirmations(h)


def test_a_full_confirmation_store_keeps_the_reservation_and_explains_the_shortage(held, monkeypatch):
    import errno

    h = held
    body = choice(h)

    def out_of_space(*args):
        raise OSError(errno.ENOSPC, "full")

    monkeypatch.setattr(h.book, "record_event", out_of_space)
    result = h.client.post(h.url, json=body, headers=h.admin)
    assert result.status_code == 507 and result.json()["code"] == "disk_nearly_full"
    assert h.leases.list()[0]["uncertain"] and not confirmations(h)


def test_reservation_evidence_is_rechecked_under_the_existing_confirmation_lock(held, monkeypatch):
    h = held
    body = choice(h)
    submit = routes_training.confirm_reservation_release

    def change(command, request):
        h.journal.unlink()
        return submit(command, request)

    monkeypatch.setattr(routes_training, "confirm_reservation_release", change)
    refused = h.client.post(h.url, json=body, headers=h.admin)
    assert refused.status_code == 409 and refused.json()["code"] == "reservation_held"
    assert h.leases.list()[0]["uncertain"] and not confirmations(h)


def test_queue_checks_the_registered_workspace_and_path_before_displaying_a_job(held):
    h = held
    registry = h.app.state.core.state.context_registry
    project = registry.local_project(h.first, None)
    context = registry.context(project, None)
    key = registry.project_key(context)
    local = dict(workspace_id="local", project_id=h.first, mode="local", actor_id=context.actor_id)
    other = context.model_copy(update={"workspace_id": "missing"})
    directory = project["project_dir"]
    unrelated = registry.local_project(h.second, None)["project_dir"]
    cases = [
        (other, key, {}),
        (context, "unknown", {}),
        (context, key, dict(project_dir=unrelated)),
        (context, key, dict(registry_root=unrelated)),
        (local, unrelated, {}),
        (other, directory, {}),
        (context, key, dict(registry_root=str(registry.root), project_dir=directory)),
        (local, directory, {}),
    ]
    for index, (owner, scope, paths) in enumerate(cases):
        job = h.book.submit(owner, scope, "training", {}, job_id=f"queue-{index}", **paths)
        h.book.enqueue(job.id, job.revision)
    response = h.client.get(QUEUE).json()
    assert [row["id"] for row in response["items"]] == ["queue-6", "queue-7"]
    # Positions reflect the real scheduler, including reservations the administrator cannot address.
    assert [row["position"] for row in response["items"]] == [7, 8]
    for offset in (0, 1):
        result = h.client.get(QUEUE, params={"offset": offset, "limit": 1}).json()
        assert result["items"] == [response["items"][offset]]
        assert len(result["unconfirmedReservations"]) == (0 if offset else 1)


def test_queue_does_not_claim_an_empty_list_when_project_lookup_runs_out_of_space(held, monkeypatch):
    import errno

    h = held
    registry = h.app.state.core.state.context_registry
    context = registry.context(registry.local_project(h.first, None), None)
    job = h.book.submit(context, registry.project_key(context), "training", {})
    h.book.enqueue(job.id, job.revision)

    def full(*args, **kwargs):
        raise OSError(errno.ENOSPC, "full")

    monkeypatch.setattr(registry, "local_project", full)
    response = h.client.get(QUEUE)
    assert response.status_code == 507 and response.json()["code"] == "disk_nearly_full"


def test_an_active_or_unknown_manager_state_is_never_releasable_with_a_stale_exit_record(held, monkeypatch):
    h = held
    body = choice(h)
    record = routes_training._ledger_job_record(h.book.record(h.job), "disconnected", "")
    monkeypatch.setattr(routes_training.training_job_manager, "get_job", lambda _: record)
    for status, expected in (("disconnected", "active"), ("detached", "active"), ("unknown", "unverified")):
        record.status = status
        current = observed(h)
        assert current["state"] == expected
        for revision in (body["revision"], current["revision"]):
            result = h.client.post(h.url, json={**body, "revision": revision}, headers=h.admin)
            assert result.status_code == 409
    assert h.leases.list()[0]["uncertain"] and not confirmations(h)


def test_only_consistent_worker_journals_can_prove_exit(held):
    from backend.engine.local_training_worker import _index

    h = held
    body = choice(h)
    original = json.loads(h.journal.read_text())
    index = _index()
    index.mkdir(parents=True, exist_ok=True)
    copy = index / (h.job + ".json")
    copy.write_text(json.dumps(dict(original, status="launching")))
    # A cancellation update on one of the copies is not a change of worker identity.
    h.journal.write_text(json.dumps(dict(original, status="ready", cancel_requested_at=1)))
    assert choice(h) == body
    for damaged in ("{", "[]", json.dumps(dict(original, owner_pid=original["owner_pid"] + 1)),
                    json.dumps(dict(original, spec_sha256="other"))):
        for first, second in [(copy, h.journal), (h.journal, copy)]:
            first.write_text(damaged)
            second.write_text(json.dumps(original))
            current = observed(h)
            assert current["state"] == "unverified"
            for revision in (body["revision"], current["revision"]):
                response = h.client.post(h.url, json={**body, "revision": revision}, headers=h.admin)
                assert response.status_code == 409
            assert h.leases.list()[0]["uncertain"] and not confirmations(h)
    h.journal.unlink()
    copy.write_text(json.dumps(original))
    assert choice(h) == body
    assert h.client.post(h.url, json=body, headers=h.admin).status_code == 200
    assert not h.leases.list()


@pytest.mark.parametrize("selector", ["3" * 5000, "０", "-1", b"4", "1,０"], ids=["long", "unicode", "negative", "binary", "mixed"])
def test_the_queue_never_converts_an_invalid_selector_to_a_device_number(held, selector):
    h = held
    with h.leases.connect() as db:
        db.execute("UPDATE leases SET selector=? WHERE job_id=?", (selector, h.job))
    response = h.client.get(QUEUE)
    assert response.status_code == 200
    reservation, = response.json()["unconfirmedReservations"]
    assert reservation["state"] == "unverified"
    assert reservation["gpuIndex"] is None
    assert reservation["deviceScope"] == "unknown"
    body = {"revision": reservation["revision"], "confirm": True, "reason": REASON}
    assert h.client.post(h.url, headers=h.admin, json=body).status_code == 409
    assert h.leases.list()[0]["uncertain"] and not confirmations(h)


@pytest.mark.parametrize("selector", [None, "", "all", "0,1", "GPU-1abcdef0", "MIG-GPU-1abcdef0/1/0"])
def test_a_lease_covering_multiple_or_unnumbered_devices_does_not_disclose_the_identifier(held, selector):
    h = held
    with h.leases.connect() as db:
        db.execute("UPDATE leases SET selector=? WHERE job_id=?", (selector, h.job))
    response = h.client.get(QUEUE)
    assert response.status_code == 200
    reservation, = response.json()["unconfirmedReservations"]
    assert reservation["state"] == "ready" and reservation["gpuIndex"] is None
    scope = "entire" if selector in (None, "", "all") else ("group" if "," in selector else "identified")
    assert reservation["deviceScope"] == scope
    if selector:
        assert selector not in response.text
    body = {"revision": reservation["revision"], "confirm": True, "reason": REASON}
    assert h.client.post(h.url, headers=h.admin, json=body).status_code == 200
    assert not h.leases.list() and confirmations(h)


@pytest.mark.parametrize("change", ["device", "second-journal", "job-state", "lease-owner", "deleted-journal"])
def test_release_revalidates_the_reviewed_lease_after_recording_confirmation(held, monkeypatch, change):
    """The last write before release can itself let a worker refresh or replace its evidence."""
    from backend.engine.local_training_worker import _index

    h = held
    body = choice(h)
    save = h.book.record_event

    def change_after_confirmation(job, event, payload):
        save(job, event, payload)
        if event != "reservation_release_confirmed":
            return
        if change == "device":
            with h.leases.connect() as db:
                db.execute("update leases set selector='4' where job_id=?", (h.job,))
        elif change == "lease-owner":
            with h.leases.connect() as db:
                db.execute("update leases set owner='changed' where job_id=?", (h.job,))
        elif change == "job-state":
            with h.book._connect() as db:
                db.execute("update jobs set state='running' where id=?", (h.job,))
        elif change == "second-journal":
            index = _index()
            index.mkdir(parents=True, exist_ok=True)
            other = json.loads(h.journal.read_text())
            other["owner_pid"] += 1
            (index / (h.job + ".json")).write_text(json.dumps(other))
        else:
            h.journal.unlink()

    monkeypatch.setattr(h.book, "record_event", change_after_confirmation)
    response = h.client.post(h.url, json=body, headers=h.admin)
    assert response.status_code == 409
    assert h.leases.list()[0]["uncertain"] and len(confirmations(h)) == 1
    outcomes = [e["event"] for e in h.book.events(h.job) if e["event"].startswith("reservation_release")]
    assert outcomes == ["reservation_release_confirmed", "reservation_release_refused"]


def test_device_status_retains_occupancy_without_disclosing_an_inaccessible_job(held, monkeypatch):
    from backend.engine import gpu_pool

    h = held
    path = "/api/v2/server/gpus"

    def inventory(leases):
        assert any(r["job_id"] == h.job for r in leases)
        return [dict(index=2, logicalIndex=None, uuid="device", name="연산 장치", totalMiB=4096, freeMiB=1024,
                     heldBy=[h.job], externalProcess=False)]

    monkeypatch.setattr(gpu_pool, "inventory", inventory)
    old = h.client.get(path, headers=h.admin).json()["devices"][0]
    assert old["heldBy"] == [h.job] and old["heldByProjects"] == {h.job: h.first}
    api = f"/api/v2/projects/{h.first}"
    before = h.client.get(api + "/access", headers=h.admin).json()
    assert before["losingAccess"]
    change = {"mode": "assigned", "losingAccess": before["losingAccess"]}
    assert h.client.put(api + "/access", json=change, headers=h.admin).status_code == 200
    member = login(h.client, "member")
    assert h.client.get(api, headers=member).status_code == 404
    assert h.client.get(QUEUE, headers=member).status_code == 403
    result = h.client.get(path, headers=member)
    assert result.status_code == 200
    assert h.job not in result.text and h.first not in result.text
    card = result.json()["devices"][0]
    assert card["freeMiB"] == 1024 and len(card["heldBy"]) == 1 and card["heldByProjects"] == {}
    assert card["heldBy"] == [""]
    admin = login(h.client, "admin")
    assert h.client.put(api + "/access", json={"mode": "team"}, headers=admin).status_code == 200
    reader = login(h.client, "member")
    assert h.client.get(path, headers=reader).json()["devices"][0] == old
    admin = login(h.client, "admin")
    assert h.client.get(path, headers=admin).json()["devices"][0] == old
    with h.book._connect() as db:
        db.execute("UPDATE jobs SET project_key=? WHERE id=?", ("different", h.job))
    hidden = h.client.get(path, headers=admin)
    assert hidden.status_code == 200
    assert h.job not in hidden.text and h.first not in hidden.text
    assert len(hidden.json()["devices"][0]["heldBy"]) == 1


def test_space_failure_reading_gpu_reservations_is_not_a_device_disconnect(held, monkeypatch):
    import errno

    def full(self):
        assert self.path == held.leases.path
        raise OSError(errno.ENOSPC, "test volume")

    monkeypatch.setattr(type(held.leases), "list", full)
    error = held.client.get("/api/v2/server/gpus", headers=held.admin)
    assert error.status_code == 507 and error.json()["code"] == "disk_nearly_full"
