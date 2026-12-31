"""Third independent review of the verdict-safety branch (docs/rebuild/review-verdict-third-2026-12-19.md).

Each test reproduces one finding (RV3-n) of that review; on the branch it was written for, each failed on
its last product assertion. They pass since every photo and line record is derived from its whole history
(``verdicts``). Setup steps raise ``Setup`` (not an AssertionError), so a broken setup is reported as an
error instead of a failure. Inference is replaced by a stand-in as in the other verdict tests.
"""
from __future__ import annotations

import json
import threading
import time
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient

from backend.api.v2 import carried, decision_records, inspection, live_copies, store
from backend.tests.photo_shown import keep_line_photo, look, look_line, settled_line
from backend.tests.test_api_v2 import png, server  # noqa: F401  (fixture)
from backend.tests.test_carried_decisions import earlier_runs, ledger, photo, run_id, three_runs
from backend.tests.test_crosscheck_paths import line_pass, sent_by_the_only_line, shade
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_crosscheck_verdict import (
    allow_exception,
    decide,
    goodbad,
    held_pass,
    model_pass,
    project_of,
    stand_in,
    terminal,
    upload,
)
from backend.tests.test_review_verdict_fixes_2026_12_18 import carried_line_pass, index_rows
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)

# The stops of a model's own pass and the pass path of the line are the subject; the product releases neither yet.
pytestmark = pytest.mark.usefixtures("line_passes", "opened_release")


class Setup(RuntimeError):
    """The test could not build the situation it reproduces."""


def must(condition, detail=""):
    if not condition:
        raise Setup(str(detail))


def until(predicate, seconds=20):
    deadline = time.monotonic() + seconds
    while not predicate():
        must(time.monotonic() < deadline, "timed out while setting up")
        time.sleep(.05)


def confirmer(api, base, monkeypatch, decision):
    """Confirm a line record as a named person (the route names the actor through ``inspection.actor``)."""
    url = f"{base}/line-decisions/{decision}/confirmation"

    def confirm(person, revision, verdict):
        with monkeypatch.context() as acting:
            acting.setattr(inspection, "actor", lambda request: person)
            if verdict == "OK":
                look_line(api, base, decision)
            said = dict(revision=revision, verdict=verdict)
            answer = api.put(url, json=said)
            if answer.status_code == 422 and answer.json()["code"] == "part_check_required":   # a pass that is held now (R15)
                assert ledger(api, base)[decision]["verdict"] != "합격"
                answer = api.put(url, json=dict(said, partChecked=True, note="부품을 직접 확인했습니다."))
            return answer

    return confirm


def stored(project, decision):
    with decision_records.connection(store.v2_dir(project)) as db:
        return json.loads(db.execute("select body from mes.decisions where id=?", (decision,)).fetchone()[0])


# ------------------------------------------------------------------ RV3-1

def test_rv3_1_a_line_undo_by_one_person_does_not_erase_another_persons_reject(team, monkeypatch):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "RV3-1 다른 사람의 불합격 되돌리기")
    stand_in(monkeypatch, model_pass)
    first = line_pass(project, monkeypatch, png(dot=0), "part-1")
    must(first["verdict"] == "합격", first)
    confirm = confirmer(api, base, monkeypatch, "line-pass")
    # A confirms the line's pass. B looks at the part and rejects it.
    must(confirm("alice", 0, "OK").json().get("verdict") == "합격")
    must(confirm("bob", 1, "NG").json().get("verdict") == "불합격")
    # A takes back "the current decision", which is B's reject. In an inspection this is a disagreement
    # and the photo waits for a person (inspection.undo_outcome); on a line record A's pass comes back.
    undone = confirm("alice", 2, None)
    must(undone.status_code == 200, undone.text)
    record = stored(project, "line-pass")
    assert record["verdict"] != "합격", (record["verdict"], record["reasons"], record["overrideHistory"])


# ------------------------------------------------------------------ RV3-2

def test_rv3_2_undoing_an_agreed_line_pass_does_not_bring_back_the_carried_pass_over_a_reject(team, monkeypatch):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "RV3-2 두 사람 합의 되돌리기")
    stand_in(monkeypatch, held_pass)
    first = upload(api, base, ["part.png"])
    summary = terminal(api, first)
    must(decide(api, first, summary, 1, "OK", 0).status_code == 200)
    item = carried_line_pass(project, monkeypatch, first, png(dot=0), "line-carried")
    must(item["verdict"] == "합격" and item.get("carriedDecision"), item)
    keep_line_photo(project, "line-carried", png(dot=0))  # a second person can only agree on the photo
    api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    confirm = confirmer(api, base, monkeypatch, "line-carried")
    # A rejects the part the line was told to pass.
    must(confirm("alice", 0, "NG").json().get("verdict") == "불합격")
    # B's pass (the photo was kept) over A's reject is a disagreement with it (verdicts rule 2): the record
    # waits for a person. C, a manager, settles it as a pass.
    disputed = confirm("bob", 1, "OK").json()
    must(disputed.get("reasons") == ["conflicting_decisions"], disputed)
    with monkeypatch.context() as acting:
        acting.setattr(inspection, "actor", lambda request: "carol")
        settled = settled_line(api, f"{base}/line-decisions/line-carried", 2)
    must(settled.status_code == 200 and settled.json()["verdict"] == "합격", settled.text)
    # C takes the settlement back. What stood before it was B's disagreement with A's reject: never a pass.
    undone = confirm("carol", 3, None)
    must(undone.status_code == 200, undone.text)
    record = stored(project, "line-carried")
    assert record["verdict"] != "합격", (record["verdict"], record["reasons"], record.get("carriedDecision"))


# ------------------------------------------------------------------ RV3-3

def test_rv3_3_one_persons_confirmation_of_a_carried_line_pass_does_not_keep_it_a_pass_after_the_source_is_rejected(
        team, monkeypatch):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "RV3-3 이어받은 합격의 한 사람 확인")
    stand_in(monkeypatch, held_pass)
    first = upload(api, base, ["part.png"])
    summary = terminal(api, first)
    must(decide(api, first, summary, 1, "OK", 0).status_code == 200)
    with monkeypatch.context() as earlier:
        # C1 (round 6; adjusted by the worker): no pass is carried now. The line pass is recorded as an earlier
        # release recorded it, and the upgraded service ends it at its start (carried_pass_ended).
        earlier.setattr(carried, "carries_pass", lambda decision, sorting: False)
        item = carried_line_pass(project, monkeypatch, first, png(dot=0), "line-carried")
    must(item["verdict"] == "합격" and index_rows(project, "line_copies")[0][5] == "carried", item)
    carried._built.clear()
    carried.ensure(project)
    ended = ledger(api, base)["line-carried"]
    assert ended["verdict"] == "재검" and ended["reasons"] == ["carried_pass_ended"], ended
    api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    # One person confirms the record. No photo was shown and no part check was stated. With the check on, one
    # person's confirmation waits for a second person.
    confirmed = confirmer(api, base, monkeypatch, "line-carried")("alice", len(ended["overrideHistory"]), "OK")
    must(confirmed.status_code == 200 and confirmed.json()["verdict"] == "재검"
         and confirmed.json()["reasons"] == ["second_check_pending"], confirmed.text)
    # The original decision is reversed: the same pixels are a defect.
    must(decide(api, first, summary, 1, "NG", 1, override=True).status_code == 200)
    record = ledger(api, base)["line-carried"]
    withdrawn = api.get(base + "/operations-status").json()["withdrawnLinePasses"]
    assert record["verdict"] != "합격" or withdrawn, (record["verdict"], record["reasons"],
                                                      index_rows(project, "line_copies"))


# ------------------------------------------------------------------ RV3-4

def test_rv3_4_after_a_restart_a_repeat_still_queued_for_return_is_not_shown_as_a_pass(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, project = goodbad(app, api, "RV3-4 재시작 뒤 되돌리기 대기")
    stand_in(monkeypatch, held_pass)
    # C1 (round 6; adjusted by the worker): the repeats are made as an earlier release made them.
    first, summary, copies = earlier_runs(api, base, monkeypatch)
    # The reversal is committed and its repeats are queued; the service stops before the worker returns them
    # (RV2-7: "what is left is handled at the next start").
    monkeypatch.setattr(carried, "_later", lambda *args, **kwargs: None)
    must(decide(api, first, summary, 1, "NG", 1, override=True).status_code == 200)
    with decision_records.connection(store.v2_dir(project)) as db:
        queued = [row[0] for row in db.execute("select run from mes.carry_pending order by run,pid")]
    must(sorted(queued) == sorted(run_id(run) for run in copies), queued)
    # The next start: nothing in memory survives.
    for name in ("_dirty", "_built", "_checking", "_stale", "_open"):
        getattr(carried, name).clear()
    gate, reached = threading.Event(), threading.Event()
    real = carried.return_to_review

    def slow(project_, run, *args, **kwargs):
        if run == queued[0]:
            reached.set()
            gate.wait(30)  # the first return of the start flush takes a while (a busy or large inspection)
        return real(project_, run, *args, **kwargs)

    monkeypatch.setattr(carried, "return_to_review", slow)
    check = carried.start_check(project, wait=0.2)  # the service starts serving after the wait
    try:
        must(check is not None and reached.wait(10), "the start flush did not begin")
        later = next(run for run in copies if run_id(run) == queued[1])
        shown = api.get(later)
        rows = api.get(later + "/photos")
        must(shown.status_code in (200, 503) and rows.status_code in (200, 503), (shown.text, rows.text))
        as_pass = (shown.status_code == 200 and shown.json()["counts"].get("OK", 0) > 0,
                   rows.status_code == 200 and any(p["decision"] == "OK" for p in rows.json()["items"]))
        assert not any(as_pass), (shown.status_code, as_pass)
    finally:
        gate.set()
        if check is not None:
            check.join(30)


# ------------------------------------------------------------------ RV3-5

def test_rv3_5_a_watch_copy_of_a_photo_rejected_during_the_backup_leaves_the_pass_folder_after_the_restore(
        tmp_path, monkeypatch):
    from backend import team_restore
    from backend.main import create_app

    inbox, out = tmp_path / "in", tmp_path / "out"
    inbox.mkdir()
    out.mkdir()
    folders = tmp_path / "folders.json"
    folders.write_text(json.dumps({"input": {"cam": str(inbox)}, "output": {"sorted": str(out)}}), encoding="utf-8")
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(folders))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(inbox) + ":" + str(out))
    stand_in(monkeypatch, model_pass)
    monkeypatch.setattr(inspection, "load_watch_model", lambda request, project, recipe: object())
    explanations = []
    monkeypatch.setattr("backend.api.v2.explanations.explain", lambda *args, **kwargs: explanations.append(1))

    def site(root):
        monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(root / "state"))
        app = create_app(project_dir=str(root / "projects"))
        return app, TestClient(app, headers={"X-Vision-Token": app.state.api_token})

    def pass_files():
        folder = out / "합격"
        return sorted(p.name for p in folder.iterdir() if not p.name.startswith(".")) if folder.is_dir() else []

    root, archive = tmp_path / "site", tmp_path / "backup.tar.gz"
    app, client = site(root)
    with client as api:
        pid, base, _ = goodbad(app, api, "RV3-5 복원 뒤 합격 사본")
        must(allow_exception(api, base).status_code == 200)
        started = api.post(base + "/models/model/inspections/watch",
                           json={"folder": "cam", "quietSeconds": 0.1, "publication": "rename", "copyTo": "sorted"})
        must(started.status_code == 202, started.text)
        run = base + "/inspections/" + started.json()["id"]
        (tmp_path / "part.png").write_bytes(shade(200))
        (tmp_path / "part.png").rename(inbox / "part.png")   # without a completion signal nothing passes by itself
        until(lambda: api.get(run).json()["processed"] == 1)
        until(lambda: len(pass_files()) == 1)
        assert not explanations
        api.post(run + "/cancel")
        until(lambda: not inspection._workers, 30)

        scrubbed, made, settle = team_restore._scrubbed_copy, [], live_copies.settle
        withdraw, tried = live_copies._withdraw_first, []

        def blocked(project, row, stop):
            # The folder refuses the pre-commit move. The live service stops
            # before its retry, leaving the restore to find this exact copy.
            tried.append(len(pass_files()))
            return live_copies.FAILED, None, None

        @contextmanager
        def reject_after_the_ledger_is_copied(path, statements, folder, prefix):
            with scrubbed(path, statements, folder, prefix) as copied:
                yield copied
            if path.name == decision_records.FILE and not made:
                # The live ledger alone knows that the move failed during backup.
                monkeypatch.setattr(live_copies, "_withdraw_first", blocked)
                monkeypatch.setattr(live_copies, "settle", lambda *args, **kwargs: 0)
                made.append(decide(api, run, api.get(run).json(), 1, "NG", 0, override=True).status_code)

        monkeypatch.setattr(team_restore, "_scrubbed_copy", reject_after_the_ledger_is_copied)
        team_restore.backup(root, archive)
        must(made == [200], made)
    until(lambda: not inspection._workers, 30)
    monkeypatch.setattr(live_copies, "_withdraw_first", withdraw)
    monkeypatch.setattr(live_copies, "settle", settle)   # the service has stopped; the restored one moves it
    assert tried == [1]
    must(pass_files() == ["part.png"] or len(pass_files()) == 1, pass_files())

    restored = tmp_path / "restored"
    team_restore.restore(restored, archive)
    for name in ("_dirty", "_built", "_checking", "_stale", "_open"):
        getattr(carried, name).clear()
    app2, client2 = site(restored)
    with client2 as api2:
        carried.ensure(project_of(app2, pid))
        live_copies.settle(project_of(app2, pid), retry=True, wait=None)
        must(photo(api2, run)["decision"] == "NG", photo(api2, run))
        status = api2.get(base + "/operations-status").json()
        assert not pass_files() or status.get("passCopyIssues"), (pass_files(), status.get("passCopyIssues"))
    until(lambda: not inspection._workers, 30)


# ------------------------------------------------------------------ RV3-1 seen from the line

def test_rv3_1b_the_restored_pass_is_not_answered_to_a_resend(team, monkeypatch):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "RV3-1 재전송과 집계")
    stand_in(monkeypatch, model_pass)
    data = png(dot=0)
    line_pass(project, monkeypatch, data, "part-1")
    key = api.post(base + "/inference-keys", json={"name": "검사 라인"}).json()["key"]
    sent_by_the_only_line(project)
    confirm = confirmer(api, base, monkeypatch, "line-pass")
    must(confirm("alice", 0, "OK").json().get("verdict") == "합격")
    must(confirm("bob", 1, "NG").json().get("verdict") == "불합격")
    must(confirm("alice", 2, None).status_code == 200)
    resent = api.post(base + "/models/operating/infer", files={"file": ("part.png", data, "image/png")},
                      headers={"Authorization": "Bearer " + key, "Idempotency-Key": "part-1"})
    must(resent.status_code in (200, 409), resent.text)
    assert not (resent.status_code == 200 and resent.json()["verdict"] == "합격"), resent.json()


# ------------------------------------------------------------------ RV3-6

def test_rv3_6_after_a_disputed_reject_is_settled_and_the_settlement_undone_a_new_inspection_does_not_pass(
        team, monkeypatch):  # noqa: F811
    from backend.tests.test_crosscheck_verdict import passed

    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "RV3-6 다른 의견 뒤 되돌리기")
    stand_in(monkeypatch, model_pass)
    must(allow_exception(api, base).status_code == 200)
    member = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    must(api.put(base + "/access/assignment", json={"userId": member, "role": "inspector"}).is_success)
    api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    first = upload(api, base, ["part.png"])
    summary = terminal(api, first)
    later = upload(api, base, ["part.png"])  # the same picture again, before anyone looked at it
    terminal(api, later)
    must(passed(api, first) == 1 and passed(api, later) == 1)
    # The administrator rejects the photo; the second person disagrees; the photo waits for a person.
    must(decide(api, first, summary, 1, "NG", 0, override=True).status_code == 200)
    api.headers.update(login(api, "member"))
    # The second person is not told who rejected it: they change a photo that reads as a reject.
    must(decide(api, first, summary, 1, "OK", 1, override=True).status_code == 200)
    api.headers.update(login(api, "admin"))
    must(photo(api, first)["decision"] is None and photo(api, first)["needsReview"], photo(api, first))
    api.put(base + "/review/settings", json={"secondCheckPercent": 0}).raise_for_status()
    # A third person, a manager, settles it as a pass and takes that back.
    with monkeypatch.context() as person:
        person.setattr(inspection, "actor", lambda request: "carol")
        revision = photo(api, first)["decisionRevision"]
        look(api, first, 1)    # V12: who settles as good has opened the photo
        settled = api.post(f"{first}/photos/1/settlement", json=dict(
            decision="OK", reason="부품을 다시 확인했습니다.", revision=revision,
            policyRevision=summary["policyRevision"]))
        must(settled.status_code == 200, settled.text)
        undone = api.delete(f"{first}/photos/1/decision",
                            params=dict(revision=revision + 1, policyRevision=summary["policyRevision"]))
        must(undone.status_code == 200, undone.text)
    must(passed(api, first) == 0 and photo(api, first)["needsReview"], photo(api, first))
    # What stood before the settlement was a disputed reject. A new inspection of the same picture must not
    # pass it.
    again = upload(api, base, ["part.png"])
    terminal(api, again)
    assert passed(api, again) == 0, (photo(api, again), index_rows(project, "photo_decisions"),
                                     index_rows(project, "photo_disputes"))


# ------------------------------------------------------------------ RV3-7 (minor)

def test_rv3_7_an_undo_after_the_pass_criterion_closed_does_not_bring_back_the_models_pass(server, monkeypatch):  # noqa: F811
    from backend.tests.test_crosscheck_verdict import passed

    app, api = server
    _, base, _ = goodbad(app, api, "RV3-7 기준이 닫힌 뒤 되돌리기")
    stand_in(monkeypatch, model_pass)
    must(allow_exception(api, base).status_code == 200)  # the stored evaluation allows the model's pass
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    must(passed(api, run) == 1)
    must(decide(api, run, summary, 1, "OK", 0, override=True).status_code == 200)  # a person confirms
    allow_exception(api, base, allow=False)  # the facts change: the model may no longer pass by itself
    fresh = upload(api, base, ["part.png"])
    terminal(api, fresh)
    must(passed(api, fresh) == 0, photo(api, fresh))  # a new result is held now
    undone = api.delete(f"{run}/photos/1/decision",
                        params=dict(revision=photo(api, run)["decisionRevision"], policyRevision=summary["policyRevision"]))
    must(undone.status_code == 200, undone.text)
    assert passed(api, run) == 0, photo(api, run)


# ------------------------------------------------------------------ RV3-8 (minor)

def test_rv3_8_the_home_summary_does_not_answer_from_a_project_still_being_checked(server, monkeypatch):  # noqa: F811
    from backend.tests.test_carried_decisions import forget_index
    from backend.tests.test_review_verdict_fixes_2026_12_18 import closing_connection

    app, api = server
    pid, base, project = goodbad(app, api, "RV3-8 확인 중의 홈 요약")
    stand_in(monkeypatch, held_pass)
    first, _, _ = three_runs(api, base)
    # As after a restore of a backup made while people worked: the inspection says reject, the index does not.
    with closing_connection(inspection.home(project) / run_id(first) / "run.sqlite") as db:
        db.execute("update photos set decision='NG' where id=1")
        db.commit()
    forget_index(project)
    entered, release = threading.Event(), threading.Event()
    real = carried._reread

    def slow(found, root, state):
        entered.set()
        release.wait(60)
        return real(found, root, state)

    monkeypatch.setattr(carried, "_reread", slow)
    monkeypatch.setattr(carried, "START_WAIT_SECONDS", 0.1)
    try:
        inspection.recover_watches(app)
        must(entered.wait(10), "the start check did not begin")
        refused = api.get(base)
        must(refused.status_code == 503 and refused.json()["code"] == "upgrade_check_running", refused.text)
        home = api.get("/api/v2/home")
        # The home summary answers the same as the project's own routes, and names the project.
        assert (home.status_code, home.json()["code"], home.json()["details"]["project"]) == (
            503, "upgrade_check_running", pid), home.text
    finally:
        release.set()
        until(lambda: carried.checking(project) is None, 30)

