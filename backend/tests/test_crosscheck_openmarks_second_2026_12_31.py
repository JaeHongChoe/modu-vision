"""Second reading of the repaired open marks. OM numbers: docs/rebuild/crosscheck-openmarks-2026-12-30.md."""
import json
import re
import sqlite3
import subprocess
import threading
import time
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from backend import inspection_device, upgrade_comparison as comparison
from backend.api.v2 import carried, decision_records as ledger, field_evidence as evidence, store
from backend.tests.test_a_project_is_repaired_before_its_first_request_2026_12_26 import MODEL, part, place, site  # noqa: F401
from backend.tests.test_api_v2 import create
from backend.tests.test_crosscheck_openmarks_2026_12_30 import REPO, prepared, server, tree  # noqa: F401
from backend.tests.test_crosscheck_paths import until
from backend.tests.test_crosscheck_upgrade_merge_2026_12_28 import _comparison_project, _fake_answers
from backend.tests.test_field_evidence import config
from backend.tests.test_held_score_recount import previous, project


def om(number, says):
    return pytest.mark.xfail(strict=True, reason=f"OM{number} {says}")


BEFORE = dict(models=[], blocks=[], capturedAt="then", device=None)


def told(data):
    ledger._sure.clear()
    assert comparison.finish(data, "a" * 40, comparison.compare(data, BEFORE)) == 0
    return comparison.summary(comparison.recent(data)[0])


# ---------------------------------------------------------------- the two sentences of the report

@om(15, "a project without inspections is told that its records are short")
def test_a_project_that_never_inspected_is_not_told_that_records_are_gone(tmp_path):
    from backend.main import create_app

    app = create_app(project_dir=str(tmp_path / "projects"))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        api.get(f"/api/v2/projects/{create(api, '새 프로젝트')}/photos").raise_for_status()
    assert not [line for line in told(tmp_path) if "판정 기록이 부족" in line]


@om(16, "every later update says the same removal again")
def test_a_later_update_does_not_say_again_what_an_earlier_one_removed(tmp_path, monkeypatch):
    previous(project(tmp_path, "기록"), monkeypatch)
    assert [line for line in told(tmp_path) if "현장 근거에서 제외했습니다" in line]
    assert not [line for line in told(tmp_path) if "현장 근거에서 제외했습니다" in line]


@om(12, "the sentence reads as if defects were lost")
def test_the_sentence_says_why_and_that_misses_still_count(tmp_path, monkeypatch):
    previous(project(tmp_path, "기록"), monkeypatch)
    text = " ".join(line for line in told(tmp_path) if line.startswith("기록 · "))
    assert "보정" in text or "점수" in text, text
    assert "놓친 불량" in text, text


# ---------------------------------------------------------------- the recount itself

def test_records_written_by_the_earlier_release_after_the_recount(tmp_path, monkeypatch):
    """The receipt is there already: the check at the start has to find them."""
    cfg, needed = previous(tmp_path, monkeypatch)
    with ledger.connection(tmp_path) as db:
        assert evidence.read(db, cfg["key"])["caught"] == 0
        word = evidence.word
        with monkeypatch.context() as patch:
            patch.setattr(evidence, "word", lambda row: dict(word(row), barred=False))
            evidence.recount_withdrawals(db, {cfg["key"]: cfg})
        assert evidence.read(db, cfg["key"])["caught"] == needed
    ledger._sure.clear()
    with ledger.connection(tmp_path) as db:
        evidence.finish(db)
        assert evidence.read(db, cfg["key"])["caught"] == evidence.read(db, cfg["key"])["confirmedGood"] == 0


def test_two_openings_at_once_count_once(tmp_path, monkeypatch):
    cfg, needed = previous(tmp_path, monkeypatch)
    seen, gate, count = [], threading.Barrier(2), evidence._recount_stored_evidence

    def both(db):
        try:
            gate.wait(3)
        except threading.BrokenBarrierError:
            pass
        count(db)

    monkeypatch.setattr(evidence, "_recount_stored_evidence", both)

    def opening():
        try:
            with ledger.connection(tmp_path) as db:
                seen.append((evidence.removed_credits(db), evidence.read(db, cfg["key"])["caught"]))
        except Exception as exc:
            seen.append(exc)

    jobs = [threading.Thread(target=opening) for _ in range(2)]
    for job in jobs:
        job.start()
    for job in jobs:
        job.join(60)
    assert seen == [((1, needed), 0)] * 2
    with sqlite3.connect(tmp_path / ledger.FILE) as disk:
        assert disk.execute("select count(*) from field_recounts").fetchone() == (1,)
        assert disk.execute("select count(*) from field_credit_recounts").fetchone() == (1,)


def test_a_backup_of_the_time_before_is_counted_again_once(tmp_path, monkeypatch):
    cfg, needed = previous(tmp_path, monkeypatch)
    old = (tmp_path / ledger.FILE).read_bytes()
    for _ in range(2):
        (tmp_path / ledger.FILE).write_bytes(old)
        ledger._sure.clear()
        with ledger.connection(tmp_path) as db:
            assert evidence.removed_credits(db) == (1, needed)
            assert evidence.read(db, cfg["key"])["caught"] == 0


def test_a_look_before_the_recount_never_shows_the_old_credits(tmp_path, monkeypatch):
    cfg, needed = previous(tmp_path, monkeypatch)
    before = (tmp_path / ledger.FILE).read_bytes()
    with ledger.preview_connection(tmp_path) as db:
        assert evidence.read(db, cfg["key"])["caught"] == 0
    assert (tmp_path / ledger.FILE).read_bytes() == before


@om(13, "the recount shows no progress, so a large ledger ends every upgrade after 15 minutes")
def test_a_long_recount_shows_that_it_moves(tmp_path, monkeypatch):
    """The comparison of an upgrade gives up after STALLED seconds without a change of these two numbers."""
    directory = project(tmp_path, "p1")
    previous(directory, monkeypatch)
    here = dict(id="p1", name="p1", project_dir=str(directory.parent))
    seen, count = [], evidence.recount_withdrawals

    def slow(db, affected):
        with carried._guard:
            seen.append([dict(x) for x in carried._checking.values()])
        count(db, affected)
        with carried._guard:
            seen.append([dict(x) for x in carried._checking.values()])

    monkeypatch.setattr(evidence, "recount_withdrawals", slow)
    ledger._sure.clear()
    carried.start_check(here, wait=60)
    assert len(seen) >= 2 and seen[0], seen
    assert seen[-1][0]["total"] and seen[0] != seen[-1], seen


@pytest.fixture
def held_recount(opened_release, place, monkeypatch):  # noqa: F811
    """A running server whose project still has the count of the earlier release: its recount does not end."""
    api, base, project, key = place.api, place.base, place.project, place.key
    api.get(base + "/photos").raise_for_status()
    assert carried.idle(30)
    with ledger.connection(store.v2_dir(project)) as db:   # as the earlier release left it
        db.execute("delete from mes.field_repairs where name=?", (evidence.RECOUNT_REASON,))
        db.execute("drop table mes.field_credit_recounts")
    began, go, count = threading.Event(), threading.Event(), evidence._recount_stored_evidence
    calls = []

    def slow(db):
        if not db.execute("select 1 from mes.field_repairs where name=?", (evidence.RECOUNT_REASON,)).fetchone():
            if threading.current_thread().name != "CarriedCompare":   # a background reader waits for the ledger and gives up
                raise sqlite3.OperationalError("database is locked")
            db.execute("insert or ignore into mes.field_repairs values('a page of the recount')")   # the lock of the real one
            calls.append(threading.current_thread().name)
            began.set()
            assert go.wait(280)
        count(db)

    monkeypatch.setattr(evidence, "_recount_stored_evidence", slow)
    ledger._sure.clear()
    with carried._guard:
        carried._built.discard(carried._key(project))
    yield SimpleNamespace(photo=lambda: part(place), api=api, base=base, project=project, key=key, began=began, go=go, calls=calls)
    go.set()
    assert carried.idle(60)


LISTED = re.findall(r'"GET (/api/v2/[^"]+)"', (REPO / "web/src/api/generated.ts").read_text(encoding="utf-8"))
OF_PROJECT = sorted(path for path in LISTED if "{project_id}" in path and path.count("{") == 1)
OF_SERVER = sorted(path for path in LISTED if "{" not in path) + ["/health"]
WAITS = ("/api/v2/projects", "/api/v2/server/disk-usage")   # 프로젝트 목록, 관리 → 저장 공간


def asked(here, paths, limit=15):
    """The status and the seconds of each page, or None for one that had no answer after ``limit`` seconds."""
    here.api.get(here.base + "/photos")
    assert here.began.wait(20)
    answers = {}

    def ask(path):
        start = time.monotonic()
        reply = here.api.get(path.replace("{project_id}", here.base.rsplit("/", 1)[1]))
        answers[path] = reply.status_code, round(time.monotonic() - start, 2), reply.text[:200]

    for path in paths:
        job = threading.Thread(target=ask, args=(path,), daemon=True)
        job.start()
        job.join(limit)
        answers.setdefault(path, None)
    seen = dict(answers)
    return seen


def test_no_page_of_the_project_waits_for_the_recount(held_recount):
    assert len(OF_PROJECT) > 50
    seen = asked(held_recount, OF_PROJECT)
    assert not [path for path, row in seen.items() if row is None or row[1] > 3 or row[0] == 500], seen
    silent = [path for path, row in seen.items() if row[0] == 503 and "upgrade_check_running" not in row[2]]
    assert not silent, silent


def test_no_page_of_the_server_waits_for_the_recount(held_recount):
    seen = asked(held_recount, [path for path in OF_SERVER if path not in WAITS])
    assert not [path for path, row in seen.items() if row is None or row[0] == 500], seen


@pytest.mark.parametrize("path", WAITS)
def test_no_page_waits_for_the_lock_of_the_project(held_recount, path):
    assert asked(held_recount, [path])[path]


def test_an_inspection_and_a_line_hear_what_is_going_on(held_recount):
    here = held_recount
    equipment, times = TestClient(here.api.app, base_url=here.api.base_url), []
    for _ in range(3):
        start = time.monotonic()
        reply = equipment.post(here.base + "/models/operating/infer", files=dict(file=here.photo()),
                              headers=dict(Authorization="Bearer " + here.key))
        times.append((reply.status_code, reply.json().get("code"), round(time.monotonic() - start, 2), reply.headers.get("Retry-After")))
    start = time.monotonic()
    reply = here.api.post(f"{here.base}/models/{MODEL}/inspections/upload", files=[("files", here.photo())])
    times.append((reply.status_code, reply.json().get("code"), round(time.monotonic() - start, 2)))
    assert all(row[:2] == (503, "upgrade_check_running") and row[2] < 3 for row in times), times
    assert len(here.calls) == 1, here.calls
    here.go.set()
    assert carried.idle(60)
    until(lambda: here.api.get(here.base + "/photos").status_code == 200, 60)
    assert len(here.calls) == 1, here.calls


# ---------------------------------------------------------------- the device of the comparison

@pytest.mark.parametrize("service", [
    pytest.param("cuda:0", marks=om(14, "R759: both runs fell back to the CPU and nobody is told")), "cpu"])
def test_a_comparison_on_another_device_than_the_service_says_so(tmp_path, monkeypatch, service):
    data, photos = _comparison_project(tmp_path)
    monkeypatch.setattr("deploy.prepared.require_prepared", lambda *_, **__: None)
    inspection_device.write(data, dict(device=service, message="판정 장치", reason="ready", checkedAt="2026-12-31T00:00:00+00:00"))
    assert inspection_device.read(data)["device"] == service

    def no_answer(command, **_):
        raise subprocess.TimeoutExpired(command, 135)

    with monkeypatch.context() as patch:
        patch.setattr(comparison.subprocess, "run", no_answer)
        assert comparison.environment(data, tmp_path)["MODU_PATCH_ORT_DEVICE"] == "cpu"   # both runs
    _fake_answers(monkeypatch, {photo["name"]: comparison.meaning(dict(verdict="OK", confidence=.95)) for photo in photos})
    before = comparison.capture(data, "b" * 40)
    assert comparison.finish(data, before["next"], comparison.compare(data, before)) == 0
    lines = comparison.summary(comparison.recent(data)[0])
    warned = [line for line in lines if line.startswith("확인 필요") and "cuda:0" in line and "cpu" in line]
    assert bool(warned) == (service == "cuda:0"), lines


# ---------------------------------------------------------------- a return that was cut short

@pytest.fixture
def returning(prepared):  # noqa: F811
    """The state upgrade_return.py leaves between the two moves of the data: accounts are away, the marker is there."""
    import hashlib

    root = prepared.data
    (root / "accounts").rename(prepared.tmp / "accounts-away")
    (root / ".team-restore-incomplete").write_bytes(b"set aside in progress\n")
    kept, way = root / ".before-upgrade", prepared.install / ".team-previous"
    kept.mkdir()
    way.mkdir()
    prepared.record = dict(phase="returning", checkout=str(prepared.install), previous="a" * 40, next="b" * 40)

    def seal(record=None, sealed=None):
        raw = json.dumps(record or prepared.record, indent=1).encode()
        (kept / "return.json").write_bytes(raw)
        (way / "seal.json").write_text(json.dumps(dict(record=[sealed or hashlib.sha256(raw).hexdigest()], tools={})))
        return raw

    prepared.seal = seal
    seal()
    return prepared


GUARD = ["deploy/require-data", "DATA", "--remember", "--resume-return"]


def guard(server, *more):  # noqa: F811
    return server.call(*(word.replace("DATA", str(server.data)) for word in GUARD), *more)


def test_the_sealed_return_goes_on(returning):
    assert guard(returning).returncode == 0


@pytest.mark.parametrize("change", ["record altered", "other checkout", "other phase", "no seal", "damaged seal", "other marker", "record a link"])
def test_a_return_that_does_not_match_its_seal_is_not_resumed(returning, change):
    root, way = returning.data, returning.install / ".team-previous"
    if change == "record altered":
        returning.seal(sealed="0" * 64)
    elif change == "other checkout":
        returning.seal(dict(returning.record, checkout="/srv/another"))
    elif change == "other phase":
        returning.seal(dict(returning.record, phase="opened"))
    elif change == "no seal":
        (way / "seal.json").unlink()
    elif change == "damaged seal":
        (way / "seal.json").write_text("[1")
    elif change == "other marker":
        (root / ".team-restore-incomplete").write_text("{}")
    else:
        (root / ".before-upgrade/return.json").rename(returning.tmp / "elsewhere.json")
        (root / ".before-upgrade/return.json").symlink_to(returning.tmp / "elsewhere.json")
    before = tree(returning.volume)
    result = guard(returning)
    assert result.returncode == 78, result.stderr
    assert tree(returning.volume) == before


@om(17, "an interrupted return is called an interrupted restore")
@pytest.mark.parametrize("entry", ["deploy/backup", "deploy/install-service", "deploy/install"])
def test_a_half_returned_upgrade_names_the_return(returning, entry):
    """The accounts are aside, not lost, and no backup is to be restored over them."""
    result = returning.call(entry, *(["save.tar.gz"] if entry == "deploy/backup" else []))
    assert result.returncode, result.stdout
    assert "--return" in result.stdout + result.stderr, result.stdout + result.stderr


def test_the_service_says_which_command_ends_the_return(returning):
    result = returning.call("deploy/run", "--behind-proxy")
    assert result.returncode and "--return" in result.stderr, result.stderr


# ---------------------------------------------------------------- trying again every five seconds

def test_a_retry_in_the_middle_of_a_copy_starts_on_half_of_it(prepared):  # noqa: F811
    """Observed, no wish: the start check reads the accounts only, and they come first in an alphabetical copy. This is
    why a person has to stop the service before putting the folder back."""
    (prepared.data / "projects/p1").mkdir(parents=True)
    (prepared.data / "projects").rename(prepared.tmp / "projects-not-copied-yet")
    result = prepared.start()
    assert result.returncode == 0 and "started 1 accounts" in result.stdout


@om(11, "the refusal does not say to stop the service before the folder is put back")
def test_the_refusal_says_to_stop_the_service_before_the_folder_is_put_back(prepared):  # noqa: F811
    prepared.data.rename(prepared.tmp / "moved-away")
    result = prepared.start()
    assert result.returncode == 78 and "디스크" in result.stderr
    assert "중지" in result.stderr, result.stderr


@om(11, "the service starts by itself on restored accounts and keys nobody looked at")
def test_a_restore_beside_a_service_that_keeps_trying_asks_to_stop_it(prepared):  # noqa: F811
    """The disk is gone and the service tries every five seconds. Five seconds after the restore it would run by itself,
    with the line keys and accounts of the day of the backup, which docs/deploy.md has a person look at first."""
    (prepared.data / "projects").mkdir(exist_ok=True)
    saved = prepared.tmp / "saved.tar.gz"
    made = prepared.call("deploy/backup", saved)
    assert made.returncode == 0, made.stderr
    prepared.data.rename(prepared.tmp / "disk-that-died")
    result = prepared.call("deploy/restore", "--new-installation", saved, UNIT_STATE="activating")
    text = result.stdout + result.stderr
    assert re.search("서비스[^.]{0,20}(중지|멈)", text), (result.returncode, text[-1500:])
