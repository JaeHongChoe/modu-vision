"""Independent cross-check of merge 1516f16027 (and current head) on upgrade return, copies, changes, and comparison."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
from types import SimpleNamespace

import pytest

from backend import upgrade_changes, upgrade_comparison as comparison, upgrade_return as undo
from backend.api.v2 import (
    carried, decision_records, explanation_access, live_copies, model_binding, opinions, pass_stops, record_recovery, store,
)
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests import test_upgrade_opinions_corpus as corpus_tests
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_earlier_records_2026_12_24 import FILES, PASS, corpus, inspected, is_line, photo_now, state_of
from backend.api.v2 import return_opinions
from backend.tests.output_copies import site  # noqa: F401
from backend.tests.test_return_copies_2026_12_24 import Return, name as copy_file_name
from backend.tests.test_team_server import team  # noqa: F401


def _kept_copy(case, tmp_path, *, keep_run=True):
    """Copy a Case's project data into a data/ + data/.before-upgrade/data/ layout with a pass copy recorded."""
    pid = Path(case.project["project_dir"]).name
    run = case.root.name
    data = tmp_path / "data"
    checkout = tmp_path / "installation"
    kept = data / undo.KEPT / "data"
    live_proj = data / "projects" / pid
    kept_proj = kept / "projects" / pid
    (checkout / undo.RUNTIMES).mkdir(parents=True)
    (checkout / undo.RUNTIMES / undo.LINKS).touch()
    (live_proj / "v2").mkdir(parents=True)
    (kept_proj / "v2").mkdir(parents=True)
    (kept.parent / undo.LINKS).touch()
    src = Path(case.project["project_dir"])
    shutil.copyfile(src / "project.json", live_proj / "project.json")
    shutil.copyfile(src / "project.json", kept_proj / "project.json")
    for name in ("catalog.sqlite", "line-decisions.sqlite"):
        file = src / "v2" / name
        if file.is_file():
            shutil.copyfile(file, live_proj / "v2" / name)
            shutil.copyfile(file, kept_proj / "v2" / name)
    if keep_run:
        run_dir = kept_proj / "v2" / "inspections" / run
        run_dir.mkdir(parents=True)
        shutil.copyfile(src / "v2" / "inspections" / run / "run.sqlite", run_dir / "run.sqlite")
    copy_name = f"{run}-1-part.png"
    for root in (live_proj, kept_proj):
        ledger = root / "v2" / "line-decisions.sqlite"
        with closing(sqlite3.connect(ledger)) as db, db:
            db.execute("attach database ? as mes", (str(ledger),))
            live_copies.schema(db)
            db.execute(
                """insert into mes.copy_files(run,pid,snapshot,folder,name,photo,label,published,at)
                   values(?,1,'','out',?,'part.png',?,1,'')""",
                (run, copy_name, live_copies.PASS),
            )
    facts = dict(
        phase="opened", checkout=str(checkout), previous="a" * 40, branch=None, keptAt=undo.now(),
        entries=["projects"], decisions={}, runtimes=[], web=False, install=False,
    )
    undo.write_record(data, checkout, facts, links=undo._digest(kept.parent / undo.LINKS), tools={})
    return data, kept, pid, run, copy_name


def _scheduled_copies(data, copy_name, monkeypatch):
    real_run = undo.subprocess.run

    def run(command, **options):
        if command[0] == "git":
            return SimpleNamespace(stderr="", returncode=128)
        return real_run(command, **options)

    monkeypatch.setattr(undo.subprocess, "run", run)
    rows = undo.losses(data)
    return [row for row in rows if row["kind"] == undo.COPY and row.get("file") == copy_name]


# ------------------------------------------------------------------ Question A

@pytest.mark.parametrize("version, index, expected_reason", [
    ("2026-12-17-released", 10, "legacy_history"),
    ("2026-12-19-acts", 59, "disagreement"),
    ("2026-12-22-settlement", 160, "decision_undone"),
])
def test_f1_upgrade_return_withdraws_pass_that_product_calls_review(
    version, index, expected_reason, reviewers, monkeypatch, tmp_path,  # noqa: F811
):
    rec = corpus(version)[index]
    assert photo_now(rec) == (live_copies.REVIEW, expected_reason)
    case = exits.Case(reviewers, monkeypatch).automatic()
    row = corpus_tests._put_in_run(case, rec)
    assert row["ledger"]["verdict"] == live_copies.PASS
    # Snapshot the kept older-version state BEFORE carried.rebuild updates run.sqlite/ledger.
    data, _, _, run, copy_name = _kept_copy(case, tmp_path, keep_run=True)
    # Run the startup rebuild (full=True because _put_in_run stamped carry_runs via sync(force=True)).
    carried.rebuild(case.project, full=True)
    shown = case.api.get(case.run + "/photos").raise_for_status().json()["items"][0]
    assert shown["verdict"] == "REVIEW" or shown["decision"] == "REVIEW", f"got {shown}"
    assert exits.live_folder(case) == live_copies.REVIEW
    assert exits.sorted_folder(case) == live_copies.REVIEW
    with decision_records.connection(store.v2_dir(case.project)) as db:
        rebuilt = live_copies.verdict_now(case.project, db, store.metadata(case.project)[0], run, 1)
    assert rebuilt.label == live_copies.REVIEW
    scheduled = _scheduled_copies(data, copy_name, monkeypatch)
    assert [(item["noPass"], item["target"]) for item in scheduled] == [("unclear", live_copies.REVIEW)]


def test_control_f1_corpus_count_across_all_versions():
    """No photo whose own history requires review stays in the pass folder."""
    stay_but_review = 0
    for name in FILES:
        for rec in corpus(name):
            row = rec["ledger"]
            if is_line(rec) or row.get("verdict") != PASS:
                continue
            now_v, now_why = photo_now(rec)
            if now_v == PASS or now_why.startswith("pass_basis_unknown"):
                continue
            run = row["decisionId"].rpartition("-")[0]
            state = state_of(rec)
            why = undo._unfinished(row, run, 1, state)
            if not undo._ask_about_pass(why, row, run, 1, state):
                ret = why
            else:
                with closing(inspected(rec)) as db:
                    stands = return_opinions.in_inspection(db, run, 1, state, rec["inspection"]["run"])
                ret = return_opinions.copy_reason(row, state, stands) or why or "stay"
            if ret == "stay":
                stay_but_review += rec["count"]
        corpus.cache_clear()
    assert stay_but_review == 0


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("kind", ["reasonless_return", "unreadable_field_assignment"])
def test_f2_upgrade_return_checks_pass_held_when_inspection_file_is_gone(
    kind, reviewers, monkeypatch, tmp_path,  # noqa: F811
):
    case = exits.Case(reviewers, monkeypatch).automatic()
    if kind == "reasonless_return":
        corpus_tests._put_in_run(case, corpus("2026-12-22-photo-acts")[373])
    else:
        def corrupt(body):
            body["fieldAssignment"] = "not-a-dict"
        case.record(corrupt)
    data, _, _, run, copy_name = _kept_copy(case, tmp_path, keep_run=False)
    v2 = store.v2_dir(case.project)
    with decision_records.connection(v2) as db:
        record = json.loads(db.execute("select body from mes.decisions where id=?", (case.id,)).fetchone()[0])
        state = store.metadata(case.project)[0]
        held = decision_records.pass_held(record, state)
        now = live_copies.verdict_now(case.project, db, state, run, 1)
    assert held is not None, f"expected pass_held for {kind}"
    assert now.label == live_copies.REVIEW
    assert opinions.defect_opinion_stands(record, state) is False
    scheduled = _scheduled_copies(data, copy_name, monkeypatch)
    assert [(item["noPass"], item["target"]) for item in scheduled] == [("unclear", live_copies.REVIEW)]


def test_control_unrebuilt_corpus_and_missing_pass_basis(reviewers, monkeypatch):  # noqa: F811
    """Before carried.rebuild, an un-rebuilt older run reads photos.decision directly; pass_stops flags missing passBasis."""
    rec = corpus("2026-12-22-settlement")[160]
    assert photo_now(rec) == (live_copies.REVIEW, "decision_undone")
    case = exits.Case(reviewers, monkeypatch).automatic()
    corpus_tests._put_in_run(case, rec)
    shown = case.api.get(case.run + "/photos").raise_for_status().json()["items"][0]
    # Because carried.sync(..., force=True) skips rebuild, /photos still shows the stored OK until rebuild runs.
    assert shown["decision"] == "OK"
    carried.rebuild(case.project, full=True)
    after = case.api.get(case.run + "/photos").raise_for_status().json()["items"][0]
    assert after["decision"] is None and after["needsReview"] is True and after["returnedFor"] == "decision_undone"
    assert exits.live_folder(case) == live_copies.REVIEW
    assert exits.sorted_folder(case) == live_copies.REVIEW
    old = corpus("2026-12-17-released")[166]
    assert pass_stops.basis(old["inspection"]["run"], old["inspection"]["photos"][0]) is None


# ------------------------------------------------------------------ Question B

@pytest.mark.parametrize("taken", [False, True])
def test_f3_upgrade_return_names_an_overwritten_file(site, monkeypatch, taken):  # noqa: F811
    made = Return(site, monkeypatch, {1: (live_copies.REJECT, live_copies.REJECT)})
    path = made.out / live_copies.PASS / copy_file_name(1)
    assert path.is_file()
    inode_before = path.stat().st_ino
    foreign = b"x" * path.stat().st_size if taken else b"foreign-person-content"
    with path.open("r+b") as stream:
        stream.truncate(0)
        stream.write(foreign)
    assert path.stat().st_ino == inode_before
    assert path.read_bytes() == foreign
    dest = made.out / live_copies.REJECT
    dest.mkdir(exist_ok=True)
    occupied = dest / path.name
    if taken:
        occupied.write_bytes(b"another file")
    _, told, written = made.back()
    assert not path.exists()
    assert occupied.exists() == taken
    if taken:
        assert occupied.read_bytes() == b"another file"
    moved, = [file for file in dest.iterdir() if file != occupied]
    assert moved.read_bytes() == foreign
    with closing(sqlite3.connect(made.data / undo.COPIES)) as db:
        assert db.execute("select 1 from copies where path=?", (str(moved.relative_to(made.out)),)).fetchone() is None
    for text in told, written:
        assert f"{undo.STAYS['copy_replaced_moved']}: {moved.relative_to(made.out)}" in text
        assert "그대로 남습니다" not in text


def test_control_question_b_foreign_and_same_content_files(site, monkeypatch):  # noqa: F811
    """A new-inode foreign file with the copy's name stays untouched and named; same bytes under another name stay."""
    made = Return(site, monkeypatch, {1: (live_copies.REJECT, live_copies.REJECT)})
    path = made.out / live_copies.PASS / copy_file_name(1)
    original = path.read_bytes()
    extra = made.out / live_copies.PASS / "unrelated-same-bytes.jpg"
    extra.write_bytes(original)
    # Move the original aside before creating the foreign file so Linux assigns a different inode
    # (note: unlink followed by create often reuses the freed inode, triggering Finding 3).
    path.rename(made.out / "moved-aside.jpg")
    path.write_bytes(b"foreign-new-inode")
    _, told, _ = made.back()
    assert path.read_bytes() == b"foreign-new-inode"
    assert extra.read_bytes() == original
    assert undo.STAYS["copy_not_on_record"] in told
    assert "그대로 남습니다" in told


# ------------------------------------------------------------------ Question C

@pytest.mark.parametrize("stop", ["before_record", "after_record", "after_receipt"])
def test_f4_interrupted_return_records_new_place_before_receipt(site, monkeypatch, stop):  # noqa: F811
    # Copies were already in the pass folder when the kept snapshot was taken (e.g. waiting rejection).
    made = Return(site, monkeypatch, {1: (live_copies.REJECT, live_copies.PASS),
                                      2: (live_copies.REJECT, live_copies.PASS)})
    assert made.recorded(1) == [f"{live_copies.PASS}/{copy_file_name(1)}"]
    rows = undo.losses(made.data)
    real_ask = undo.ASK_COPIES
    crashing_ask = undo.PACKAGES + f"""
import os, sys, time
from backend.api.v2 import copy_records, return_copies
if sys.argv[2] == "move":
    real_move = copy_records.moved_files
    def record(*args):
        time.sleep(.1)  # an asynchronous write would lose the race with the receipt
        if {stop == "before_record"}:
            os._exit(1)
        real_move(*args)
        if {stop == "after_record"}:
            os._exit(1)
    copy_records.moved_files = record
    real_fsync = os.fsync
    def crash_after_first(fd):
        real_fsync(fd)
        if os.path.exists(sys.argv[3]) and os.path.getsize(sys.argv[3]) > 0:
            os._exit(1)
    os.fsync = crash_after_first
return_copies.main()
"""
    real_run = undo.subprocess.run

    def cut(command, **options):
        result = real_run(command, **options)
        if command[0] != "git" and "move" in command:
            raise KeyboardInterrupt
        return result

    with monkeypatch.context() as patch, pytest.raises(KeyboardInterrupt):
        patch.setattr(undo, "ASK_COPIES", crashing_ask)
        patch.setattr(undo.subprocess, "run", cut)
        undo.put_back(made.data, made.checkout, undo.loss_digest(rows))
    # The second file has not moved yet. Only a receipt after the first record may skip the first file.
    moved_first = [pid for pid in (1, 2) if made.places(pid) == [live_copies.REJECT]]
    assert len(moved_first) == 1
    first_pid = moved_first[0]
    second_pid = 3 - first_pid
    assert (made.data / undo.MARKER_FILE).exists()
    folder = live_copies.PASS if stop == "before_record" else live_copies.REJECT
    assert made.recorded(first_pid) == [f"{folder}/{copy_file_name(first_pid)}"]
    monkeypatch.setattr(undo, "ASK_COPIES", real_ask)
    calls = []

    def listened(command, **options):
        if command[0] != "git":
            calls.append((next((word for word in ("look", "move") if word in command), "another"), json.loads(options["input"])))
        return real_run(command, **options)

    monkeypatch.setattr(undo.subprocess, "run", listened)
    undo.put_back(made.data, made.checkout)
    # What is new is looked at before the return goes on (K116), and that look moves nothing. The copies are moved in one call.
    assert [what for what, _ in calls] == ["look", "move"]
    retry = calls[-1][1]
    assert {r["pid"] for r in retry["rows"]} == ({second_pid} if stop == "after_receipt" else {1, 2})
    assert made.places(first_pid) == [live_copies.REJECT]
    assert made.places(second_pid) == [live_copies.REJECT]
    assert made.recorded(second_pid) == [f"{live_copies.REJECT}/{copy_file_name(second_pid)}"]
    assert made.recorded(first_pid) == [f"{live_copies.REJECT}/{copy_file_name(first_pid)}"]


# ------------------------------------------------------------------ Question D

def _minimal_pair(tmp_path, kept_state, after_state):
    data = tmp_path / "data"
    checkout = tmp_path / "installation"
    kept = data / undo.KEPT / "data"
    (checkout / undo.RUNTIMES).mkdir(parents=True)
    (checkout / undo.RUNTIMES / undo.LINKS).touch()
    (kept.parent).mkdir(parents=True, exist_ok=True)
    (kept.parent / undo.LINKS).touch()
    for root, state in ((kept, kept_state), (data, after_state)):
        proj = root / "projects" / "p1"
        (proj / "v2").mkdir(parents=True)
        (proj / "project.json").write_text(json.dumps(dict(id="p1", name="P1", task="classification")), encoding="utf-8")
        with closing(sqlite3.connect(proj / "v2" / "catalog.sqlite")) as db, db:
            db.execute("create table meta(id integer primary key, body text)")
            db.execute("insert into meta values(1,?)", (json.dumps(state),))
    facts = dict(
        phase="opened", checkout=str(checkout), previous="a" * 40, branch=None, keptAt=undo.now(),
        entries=["projects"], decisions={}, runtimes=[], web=False, install=False,
    )
    undo.write_record(data, checkout, facts, links=undo._digest(kept.parent / undo.LINKS), tools={})
    return data, kept


def test_f5_map_notes_are_records(tmp_path):
    kept_state = {}
    after_state = {}
    request = SimpleNamespace(state=SimpleNamespace(team_actor={"username": "inspector"}))
    explanation_access._note(after_state, request, "pic-1", {"modelId": "m1", "rows": [], "count": 1})
    assert explanation_access.NOTES in after_state
    data, kept = _minimal_pair(tmp_path, kept_state, after_state)
    rows = upgrade_changes.compare(data, kept)
    loss_rows = undo.losses(data)
    assert rows == loss_rows == []


def test_f6_pass_stops_and_gpu_limits_are_named_on_return(tmp_path):
    base_state = {
        "activeModelId": "m1",
        "designationHistory": [{"modelId": "m1"}],
        model_binding.KEY: {"modelId": "m1", "digest": "d1", "files": {"m.onnx": "d1"}},
    }
    after_state = json.loads(json.dumps(base_state))
    after_state[model_binding.KEY]["changedAt"] = "2026-12-28T00:00:00+00:00"
    record = {"modelId": "m1", "modelFingerprint": "d1", "designationRevision": 1}
    assert model_binding.pass_stop(base_state, record, "d1") is None
    assert model_binding.pass_stop(after_state, record, "d1") == model_binding.REASON
    data, kept = _minimal_pair(tmp_path, base_state, after_state)
    # Also record unlinked_words / unread_runs pass stops in the ledger and GPU restrictions in resource_leases.sqlite3.
    ledger = data / "projects" / "p1" / "v2" / "line-decisions.sqlite"
    with closing(sqlite3.connect(ledger)) as db, db:
        db.execute("attach database ? as mes", (str(ledger),))
        record_recovery.schema(db)
        db.execute("insert into mes.unlinked_words values('r1-1','r1',1,'p.png','missing','2026-12-28T00:00:00+00:00')")
        db.execute("insert into mes.unread_runs values('r2','2026-12-28T00:00:00+00:00')")
    leases = data / "state" / "resource_leases.sqlite3"
    leases.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(leases)) as db, db:
        db.execute("create table gpu_settings(id integer primary key, settings text not null)")
        db.execute("insert into gpu_settings values(1,?)", (json.dumps({"allowedGpuIndices": [], "maxConcurrentJobs": 0}),))
    changes = upgrade_changes.compare(data, kept)
    loss_rows = undo.losses(data)
    for rows in (changes, loss_rows):
        assert {row["entry"] for row in rows} == {"model_changed", "unlinked_words", "unread_runs", "gpu_settings"}
        assert len(rows) == 4 and all(row["kind"] == upgrade_changes.CHANGED for row in rows)
    listed = " ".join(undo.loss_text(loss_rows))
    assert all(text in listed for text in ("모델 파일", "연결하지 못한 불합격", "검사 기록을 읽지 못해", "허용한 GPU 없음", "최대 0건"))
    shutil.copyfile(ledger, kept / ledger.relative_to(data))
    (kept / "state").mkdir()
    shutil.copyfile(leases, kept / leases.relative_to(data))
    assert [row["entry"] for row in upgrade_changes.compare(data, kept)] == ["model_changed"]


# ------------------------------------------------------------------ Question E

def _comparison_project(tmp_path, count=10, *, write_state_json=True):
    data = tmp_path / "data"
    proj = data / "projects" / "p1"
    (proj / "v2").mkdir(parents=True)
    (proj / "project.json").write_text(
        json.dumps(dict(id="p1", name="P1", task="classification")), encoding="utf-8",
    )
    state = dict(activeModelId="m1")
    with closing(sqlite3.connect(proj / "v2" / "catalog.sqlite")) as db, db:
        db.execute("create table meta(id integer primary key, body text)")
        db.execute("insert into meta values(1,?)", (json.dumps(state),))
        db.execute("create table photos(id text primary key, added real, body text)")
        photos = []
        for idx in range(count):
            blob = f"photo-bytes-{idx}".encode()
            digest = hashlib.sha256(blob).hexdigest()
            dest = proj / "v2" / "originals" / digest[:2] / digest
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(blob)
            name = f"p-{idx}.png"
            db.execute(
                "insert into photos values(?,?,?)",
                (f"ph-{idx}", float(idx), json.dumps(dict(sha256=digest, file=name))),
            )
            photos.append(dict(source=["photo", digest], name=name, sha256=digest, stored=None))
    if write_state_json:
        (proj / "v2" / "state.json").write_text(json.dumps(state), encoding="utf-8")
    return data, photos


def _fake_answers(monkeypatch, replies, *, passes_value=True):
    class FakeAnswers:
        device = "cpu"

        def __init__(self, _data):
            pass

        def prepare(self, _model):
            pass

        def passes(self, _project, _model):
            return passes_value

        def photo(self, _project, _model, name, _image):
            return replies[name]

    monkeypatch.setattr(comparison, "Answers", FakeAnswers)


@pytest.mark.parametrize("new,what,label", [
    (dict(processingError="unreadable"), "both_none", "판정 없음"),
    (dict(verdict="NG"), "changed", "불합격"),
    (dict(verdict="REVIEW"), "changed", "재검"),
])
def test_f7_unjudged_photos_and_an_old_model_without_an_answer(tmp_path, monkeypatch, new, what, label):
    from backend.api.v2 import upgrade_comparisons

    data, photos = _comparison_project(tmp_path)
    ok = comparison.meaning(dict(verdict="OK", confidence=.95))
    replies = {photo["name"]: ok for photo in photos}
    replies[photos[0]["name"]] = comparison.meaning(new)
    _fake_answers(monkeypatch, replies)
    before = comparison.capture(data, "b" * 40)
    if what == "changed":
        old = next(item for item in before["models"][0]["photos"] if item["name"] == photos[0]["name"])
        old["answer"] = dict(kind="none", reason="500")
    assert comparison.finish(data, before["next"], comparison.compare(data, before)) == 0
    report = upgrade_comparisons._report(data, comparison.recent(data)[0])
    model, = report.models
    assert model.unchanged == model.judged == 9 and model.notCompared == 0
    assert (model.neitherJudged, model.changed) == ((1, 0) if what == "both_none" else (0, 1))
    row, = report.photos
    assert (row.kind, row.before, row.after) == (what, "판정 없음", label)


def test_f8_operating_project_without_its_mark_is_named(tmp_path):
    data, _ = _comparison_project(tmp_path, count=1, write_state_json=False)
    unread = []
    assert comparison.in_use(data, unread) == [] and unread == ["p1"]
    with pytest.raises(ValueError, match="p1"):
        comparison.capture(data, "c" * 40)


@pytest.mark.parametrize("old,new,why", [
    ((404, {}), True, None), ((200, {}), True, None),
    ((500, {}), True, "pass_unknown"), ((404, {"code": "model_missing"}), False, "pass_unknown"),
    ((200, {"passCriterion": {"rule": "held"}}), True, "pass_released"),
    ((200, {"passCriterion": {"rule": "held"}}), None, "pass_unknown"),
    ((200, {"passCriterion": {"rule": "stored_evaluation"}}), comparison.UNSUPPORTED, "pass_unknown"),
    ((200, {}), None, "pass_unknown"),
])
def test_f8_failed_designation_preview_requires_approval(tmp_path, monkeypatch, old, new, why):
    from backend.api.v2 import upgrade_comparisons

    data, photos = _comparison_project(tmp_path, count=1)
    code, body = old
    monkeypatch.setattr(comparison, "ask", lambda *_: (SimpleNamespace(status_code=code, is_success=code == 200), body))
    answer = comparison.Answers.passes(SimpleNamespace(client=None), "p1", "m1")
    replies = {photos[0]["name"]: comparison.meaning(dict(verdict="NG"))}
    _fake_answers(monkeypatch, replies, passes_value=answer)
    before = comparison.capture(data, "c" * 40)
    _fake_answers(monkeypatch, replies, passes_value=new)
    compared = comparison.compare(data, before)
    assert [row["kind"] for row in compared["blocks"]] == ([why] if why else [])
    assert comparison.finish(data, before["next"], compared) == (comparison.BLOCKED if why else 0)
    if why == "pass_unknown":
        reported = comparison.recent(data)[0]
        assert "자동 합격을 허용하는지 확인하지 못했습니다." in " ".join(comparison.summary(reported))
        shown = upgrade_comparisons._report(data, reported)
        assert shown.findings[0].kind == why and not shown.withoutComparison
        comparison.approve(data, shown.id, "admin", "자동 합격을 허용하는지 직접 확인했습니다.")
        assert comparison.finish(data, before["next"], compared) == 0
