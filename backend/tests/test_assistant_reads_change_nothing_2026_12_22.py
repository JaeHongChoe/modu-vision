"""도우미의 조회와 승인 카드, 반려한 카드는 어떤 파일도 바꾸지 않습니다.

도구 목록은 제품의 도구 등록부에서 읽습니다. 관리자와 검사자가 프로젝트 상태마다 모든 도구를 한 번씩 부르고, 열린 카드는 모두
반려합니다. 부르기 전후에 서버의 자료 폴더 전체를 대조합니다. 도우미의 대화 기록만 달라질 수 있습니다."""

import os
from contextlib import closing
import sqlite3
import threading
import time
from pathlib import Path

import pytest

from backend.api.v2 import inspection, model_timing, original_transfer, photo_pages, read_form, store
from backend.tests.assistant_every_tool import READ_MARKS, Everything, call_every, changes, listing
from backend.tests.test_api_v2 import create, imported, png, train
from backend.tests.test_api_v2_prelabel import prelabel_project  # noqa: F401
from backend.tests.test_crosscheck_astra_round2_2026_12_22 import server  # noqa: F401
from backend.tests.test_crosscheck_astra_round3_2026_12_22 import stop_transport
from backend.tests.test_team_assistant import session  # noqa: F401
from backend.tests.test_team_server import login

pytest_plugins = ["backend.tests.test_team_server"]


# ------------------------------------------------------------------------------------------------ project states


def clean(it):
    pass


def without_designation_history(it):
    with photo_pages.connection(it.project) as db, db:
        db.execute("update meta set body=json_remove(body,'$.designationHistory')")


def interrupted_import_and_transfer(it):
    stage = store.v2_dir(it.project) / ".uploads" / "earlier-import"
    stage.mkdir(parents=True)
    (stage / "0").write_bytes(png())
    original_transfer.marker(it.project).unlink(missing_ok=True)


def without_photo_index(it):
    with photo_pages.connection(it.project) as db:
        db.execute("drop index photo_input_issues")


def unknown_staging_folder(it):
    stage = inspection.home(it.project) / ("." + "a" * 32)
    stage.mkdir()
    (stage / "1").write_bytes(png())


def older_inspection_file(it):
    with closing(sqlite3.connect(it.run_file)) as db, db:
        db.execute("drop index if exists invalidated_model_ids")


def without_frozen_results(it):
    with store.transaction(it.project) as state:
        for job in state["jobs"].values():
            job.pop("frozenResults", None)


STATES = [clean, without_designation_history, interrupted_import_and_transfer, without_photo_index,
          unknown_staging_folder, older_inspection_file, without_frozen_results]


# Approval tools whose card this one detection project cannot show, and why. Any other tool has to reach its card, so a
# new one is either prepared in ``Everything.arguments`` or named here.
NO_CARD = {
    **dict.fromkeys(["accept", "create_reader", "delete_region_draft", "fine_tune", "put_region_draft"],
                    "only in a text-reading project"),
    **dict.fromkeys(["create_smart_proposal", "propagate_smart_prompt", "start_embeddings"],
                    "the smart label engine is not part of the test environment"),
    "paired_training": "the engine for photo restoration is not part of the test environment",
    "activate_model": "a person designates on the model page (R148)",
    "anomaly_auto_ok": "only for an anomaly model",
    "flag_expert": "a person types the question beside the photo (AD-15)",
    **dict.fromkeys(["cancel_embeddings", "cancel_inspection", "cancel_job", "watch_control"], "nothing is running"),
    "ask_label_confirmation": "a person types the reason on the page (AD-15)",
    "configure": "needs a receiver that an administrator has set (test_assistant_product_journeys.py)",
    "compare_models": "needs two finished models with the same evaluation photos",
    "import_staged_labels": "needs the token that the file preview returns",
    "set_gpu_settings": "needs a computer with a GPU",
    "start_watch": "needs a designated model",
}
# A tool whose other steps have a card: this one never has.
NO_CARD_STEP = {
    ("review_action", "resolve"): "a person types the answer to the question on the page (AD-15)",
}


@pytest.fixture
def own_stores(tmp_path_factory, monkeypatch):
    """Leave the session's jobs and reservations (including logs from earlier tests) untouched.

    The job ledger follows the environment. The training manager captured its lease store at
    import, so point it at the same new folder before the team server starts.

    Returns what ends the server's own look at the reservations (``JobLedgerMaintenance``, every few seconds). It is no
    tool: it frees what ended jobs left. While it reads, SQLite keeps an empty log and an index beside the store, and a
    comparison at that moment would name them for whichever tool is on.
    """
    from backend.api import routes_training
    from backend.engine.shared_scheduler import shared_leases

    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(tmp_path_factory.mktemp("stores")))
    monkeypatch.setattr(routes_training.training_job_manager, "_leases", shared_leases())
    look, one, ended = routes_training._ledger_maintenance_tick, threading.Lock(), []

    def tick(*args):
        with one:
            return True if ended else look(*args)

    def end():
        with one:   # the look that is on has ended, and none follows
            ended.append(True)

    monkeypatch.setattr(routes_training, "_ledger_maintenance_tick", tick)
    return end


@pytest.fixture
def session_clock(team, monkeypatch):
    # The POST that starts a run counts as session activity. Keep the account clock at sign-in
    # so no renewal falls inside the file comparison. Compare the whole account file as before.
    accounts = team[0].state.accounts
    clock = [accounts.now()]
    monkeypatch.setattr(accounts, "now", lambda: clock[0])
    return clock


def test_starting_a_read_renews_only_the_session_after_a_minute(session_clock, session):  # noqa: F811
    """Shipped release. The POST renews the idle limit before list_photos runs. Polling does not."""
    app, client = session
    pid = create(client, "조회")
    accounts = app.state.accounts

    def times():
        with accounts._db() as db:
            row, = db.execute("select last_seen,expires,absolute_expires from sessions")
            return tuple(row)

    seen, expires, limit = times()
    before = listing(accounts.path.parent)
    session_clock[0] += 59
    call_every(session, pid, [])
    assert times() == (seen, expires, limit)
    session_clock[0] += 1
    client.get("/api/session/me").raise_for_status()
    assert times() == (seen, expires, limit)
    assert listing(accounts.path.parent) == before
    observed, files = [], []

    def record(*_):
        observed.append(times())
        files.append(listing(accounts.path.parent))

    call_every(session, pid, [("list_photos", dict(project_id=pid))], record)
    assert changes(before, files[0]) == [accounts.path.as_posix()]
    assert files[0] == files[1] == listing(accounts.path.parent)
    assert observed == [(seen + 60, min(limit, expires + 60), limit)] * 2


@pytest.mark.usefixtures("opened_release", "session_clock")
@pytest.mark.parametrize("who", ["admin", "member"])
@pytest.mark.parametrize("state", STATES, ids=lambda f: f.__name__)
def test_no_preview_read_or_refused_card_changes_a_file(  # noqa: F811
        own_stores, session, prelabel_project, monkeypatch, tmp_path, tmp_path_factory, state, who):
    folders = tmp_path_factory.mktemp("folders")
    it = Everything(session, prelabel_project, monkeypatch, folders, decided=True)
    it.client.headers.update(login(it.client, who))
    it.upload()
    stop_transport(it.app), own_stores()
    state(it)
    # The server's data folder, its own folder of stores (leases, trials) and the registered folders.
    places = (tmp_path, Path(os.environ["VISION_AI_STUDIO_USER_DATA_DIR"]), folders)
    seen, changed = listing(*places), {}

    def compare(name, outcome):
        nonlocal seen
        now = listing(*places)
        if found := changes(seen, now):
            changed[name] = found
        seen = now

    outcomes = call_every(session, it.pid, it.arguments(), compare, it.uploads.values())
    assert outcomes.keys() == it.tools.keys() and len(outcomes) > 100
    if state is clean:
        assert not [name for name, outcome in outcomes.items() if outcome.get("text") == read_form.OPEN_FIRST]
        if who == "admin":
            assert {name for name, tool in it.tools.items() if tool["approval"] and not outcomes[name]["card"]
                    } - NO_CARD.keys() == set()
            assert outcomes["review_action"]["card"]   # of the step that takes an item
            it.client.post(it.base + "/review/flag", json=dict(photoId=it.photos[0], reason="긁힘입니까?")).raise_for_status()
            question, = [row["id"] for row in it.client.get(it.base + "/review").json()["items"] if row["kind"] == "expert"]
            for name, action in NO_CARD_STEP:
                seen = listing(*places)
                step = call_every(session, it.pid, [
                    (name, dict(project_id=it.pid, body=dict(item=question, action=action)))], compare)[name]
                assert not step["card"], step
    # A run of a person who is not an administrator takes one of the server's places for runs, in the ledger of all work.
    started = {Path(name).name for name in changed.pop("start of the run", [])}
    assert started <= {"ledger.sqlite3", "ledger.sqlite3-shm", "ledger.sqlite3-wal"}
    assert changed == {}


def leave_log(path):
    """A process that ended suddenly leaves the log of its last write beside the store."""
    log = path.with_name(path.name + "-wal")
    with closing(sqlite3.connect(path)) as db:
        db.execute("pragma journal_mode=wal"), db.execute("pragma wal_autocheckpoint=0")
        version = db.execute("pragma user_version").fetchone()[0]
        db.execute(f"pragma user_version={version + 1}"), db.commit()
        db.execute(f"pragma user_version={version}"), db.commit()
        kept = path.read_bytes(), log.read_bytes()
    path.write_bytes(kept[0]), log.write_bytes(kept[1])


@pytest.mark.usefixtures("opened_release", "session_clock")
def test_no_tool_moves_a_log_that_was_left_beside_a_store(own_stores, session, prelabel_project, monkeypatch, tmp_path, tmp_path_factory):  # noqa: F811
    """A reader that opens a store for writing, and is the last to close it, moves such a log into the file. The content is
    the same and the file is another one: a reading changes no file. Its index (``-shm``) is made anew by whoever reads."""
    it = Everything(session, prelabel_project, monkeypatch, tmp_path_factory.mktemp("folders"), decided=True)
    it.upload()
    stop_transport(it.app), own_stores()
    places = (tmp_path, Path(os.environ["VISION_AI_STUDIO_USER_DATA_DIR"]))
    # A request that asks for the machine's work at this moment, such as the one that waited for the run, still has the
    # store of the reservations open.
    leases, until = places[1] / "resource_leases.sqlite3", time.monotonic() + 15
    while leases.with_name(leases.name + "-wal").exists() and time.monotonic() < until:
        time.sleep(.05)
    left = []
    for path in (path for place in places for path in sorted(place.rglob("*"))):
        if path.name.startswith("assistant.sqlite") or not path.is_file() or path.is_symlink():
            continue
        if path.read_bytes()[:16] != b"SQLite format 3\0" or path.with_name(path.name + "-wal").exists():
            continue   # no store, or one that the running server holds open
        leave_log(path), left.append(path)
    assert "resource_leases.sqlite3" in {path.name for path in left} and len(left) > 3, left

    def log_of(path):
        """The log beside a store. A request that reads the store at this moment, such as the one that waits for the run,
        keeps an empty one there until it is answered."""
        try:
            return path.with_name(path.name + "-wal").read_bytes() or None
        except FileNotFoundError:
            return None

    def files():
        return {path: (path.read_bytes(), log_of(path)) for path in left}

    seen, moved = files(), {}

    def compare(name, outcome):
        nonlocal seen
        now = files()
        if found := [path.name for path in left if seen[path] != now[path]]:
            moved[name] = found
        seen = now

    outcomes = call_every(session, it.pid, it.arguments(), compare, it.uploads.values())
    assert outcomes.keys() == it.tools.keys() and "server_gpus" in outcomes
    moved.pop("start of the run", None)   # the store of the conversation and the ledger of all work
    assert moved == {}


def test_only_the_read_marks_of_an_index_are_left_out(tmp_path):
    """The comparison above still sees every other change of a store that the server keeps open."""
    path = tmp_path / "store.sqlite"
    index, log = (path.with_name(path.name + end) for end in ("-shm", "-wal"))
    with closing(sqlite3.connect(path)) as db:
        db.execute("pragma journal_mode=wal")
        for text in ("create table notes(id)", "insert into notes values(1)"):
            db.execute(text), db.commit()
        before, marks = listing(tmp_path), index.read_bytes()[READ_MARKS]
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as reader:
            assert reader.execute("select id from notes").fetchall() == [(1,)]
        assert index.read_bytes()[READ_MARKS] != marks and changes(before, listing(tmp_path)) == []
    path.write_bytes(b"0" * 4096), log.write_bytes(b"1" * 4096), index.write_bytes(b"2" * 4096)
    before = listing(tmp_path)
    for file, places in ((index, (0, READ_MARKS.start - 1, READ_MARKS.stop, 4095)), (log, (0, 100, 4095)), (path, (0, 100, 4095))):
        for place in places:
            data = bytearray(file.read_bytes())
            data[place] ^= 1
            file.write_bytes(data)
            assert changes(before, listing(tmp_path)) == [file.as_posix()], place
            data[place] ^= 1
            file.write_bytes(data)
    assert changes(before, listing(tmp_path)) == []


def test_first_results_of_a_new_model_are_told_and_not_kept(own_stores, session, tmp_path):  # noqa: F811
    """방금 학습한 모델의 결과를 도우미가 처음 읽어도 답이 나오고, 평가 파일과 기록은 화면이나 지정이 남깁니다."""
    app, client = session
    pid = create(client, "첫 평가")
    imported(client, pid)
    mid = train(client, pid)["modelId"]
    model_timing._background.submit(int).result(60)   # the server times each new model by itself; let it finish
    stop_transport(app), own_stores()
    places = (tmp_path, Path(os.environ["VISION_AI_STUDIO_USER_DATA_DIR"]))
    before = listing(*places)
    told = call_every(session, pid, [(tool, dict(project_id=pid, model_id=mid)) for tool in (
        "model_results", "designation_preview", "model_results")])
    assert changes(before, listing(*places)) == []
    assert [told[name]["result"]["total"] for name in ("model_results", "model_results+")] == [4, 4], told
    assert "result" in told["designation_preview"], told["designation_preview"]
    shown = client.get(f"/api/v2/projects/{pid}/models/{mid}/results").json()
    facts = told["model_results"]["result"]["evaluationFacts"]
    assert {key: shown["evaluationFacts"].get(key) for key in facts} == facts
    # Such a model can be designated before any screen has shown its results.
    second = train(client, pid)["modelId"]
    put = client.put(f"/api/v2/projects/{pid}/models/{second}/active", json=dict(reason="평가 확인"))
    assert put.is_success, put.text
