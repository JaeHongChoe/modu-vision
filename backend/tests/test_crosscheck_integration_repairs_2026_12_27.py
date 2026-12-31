"""Independent review of the integration repairs with synthetic photos and stand-in models."""
import csv
import io
import json
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path

import pytest

from backend.api.v2 import decision_records, project_removal, routes, store
from backend.api.v2.errors import ApiV2Error
from backend.engine.getitune_detection import Detector
from backend.tests.stored_result_models import WHOLE, two  # noqa: F401
from backend.tests.test_api_v2 import create, save_good_label, server  # noqa: F401
from backend.tests.test_carried_decisions import ledger, photo, run_id
from backend.tests.test_class_board_2026_12_24 import add, base, board, listing, with_imported_labels
from backend.tests.test_crosscheck_paths import today
from backend.tests.test_crosscheck_verdict import decide, terminal, upload
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: F401
from backend.tests.test_earlier_good_name_by_a_photo_2026_12_26 import CRACK, GOOD, site  # noqa: F401
from backend.tests.test_evaluation_proves_its_photos_2026_12_25 import (
    DetectionEvaluation, as_if_trained, evaluated, trainings,  # noqa: F401
)
from backend.tests.test_one_checked_reading_2026_12_25 import answering  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401


class Mismatch(AssertionError):
    """Only the observed mismatch may fail as expected."""


def test_unreadable_detector_photo_names_the_input(trainings, monkeypatch):
    project, model = trainings("detection", "no region")
    root = Path(project["models_dir"]) / model
    file, photo, _ = evaluated(project, model, DetectionEvaluation, on_its_side=False)
    monkeypatch.setattr(Detector, "__init__", lambda self, project, _: self.__dict__.update(
        root=root, project=project, meta=dict(classes=["pit"], confidence=.5)))
    sha = store.sha256_file
    denied = []

    def read(path):
        if Path(path) == file:
            denied.append(path)
            raise PermissionError("cannot read")
        return sha(path)

    monkeypatch.setattr(store, "sha256_file", read)
    with as_if_trained(project, model), pytest.raises(ApiV2Error) as error:
        routes._evaluate(None, project, model)
    if not denied:
        pytest.fail("the evaluator did not try to read the frozen photo")
    assert error.value.status == 409 and photo["name"] in str(error.value)


def test_board_does_not_request_an_unavailable_imported_name(server):
    _, api = server
    pid = create(api, "대기 중인 이름")
    with_imported_labels(api, pid, {"긁힘": 1})
    add(api, pid, "긁힘")
    before, = listing(api, pid).values()
    labels = base(pid) + "/labels"
    api.patch(labels, params={"label": "긁힘"}, json={"name": "흠집"}).raise_for_status()
    counts = board(api, pid)
    assert counts["importedLabels"] == {"흠집": 1} and counts["labelOrder"] == ["흠집"]
    after, = listing(api, pid).values()
    assert after["pendingLabel"] == "흠집" and after["revision"] == before["revision"] + 1
    assert not after["reviewed"] and after["label"] is None
    assert api.post(labels, json={"name": "긁힘"}).status_code == 409
    api.patch(labels, params={"label": "흠집"}, json={"name": "금"}).raise_for_status()
    assert board(api, pid)["importedLabels"] == {"금": 1}
    assert api.post(labels, json={"name": "흠집"}).status_code == 409
    assert api.post(labels, json={"name": "긁힘"}).status_code == 409


def test_recreated_label_and_good_role_leave_imports_waiting(server):
    _, api = server
    pid = create(api, "이름표 복구")
    with_imported_labels(api, pid, {"자국": 1})
    add(api, pid, "자국", "정상", "새것")
    labels = base(pid) + "/labels"
    save_good_label(api, base(pid), "정상").raise_for_status()
    api.patch(labels, params={"label": "자국"}, json={"name": "흠집"}).raise_for_status()
    api.delete(labels, params={"label": "흠집"}).raise_for_status()
    add(api, pid, "흠집")
    save_good_label(api, base(pid), "새것").raise_for_status()
    with_imported_labels(api, pid, {"흠집": 1}, start=20)
    assert api.post(labels, json={"name": "자국"}).status_code == 409
    assert board(api, pid)["importedLabels"] == {"흠집": 2}
    assert all(not row["reviewed"] and row["label"] is None for row in listing(api, pid).values())


def test_recreated_imported_label_keeps_its_number_on_rename(server):
    _, api = server
    pid = create(api, "다시 만든 이름표 순서")
    with_imported_labels(api, pid, {"자국": 1})
    add(api, pid, "자국")
    labels = base(pid) + "/labels"
    api.delete(labels, params={"label": "자국"}).raise_for_status()
    add(api, pid, "자국", "정상")
    before = board(api, pid)["labelOrder"]
    api.patch(labels, params={"label": "자국"}, json={"name": "흠집"}).raise_for_status()
    if not (board(api, pid)["labelOrder"] == ["흠집" if name == "자국" else name for name in before]):
        raise Mismatch((before, board(api, pid)["labelOrder"]))


def _approved(reviewers):
    api, _, base, project = reviewers
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    decide(api, run, summary, 1, "OK", 0, visibleMs=700).raise_for_status()
    key = run_id(run) + "-1"
    if ledger(api, base)[key]["verdict"] != "합격" or project_removal.open_work(project) != (0, 0):
        pytest.fail("expected one approved photo with no work left")
    return api, base, project, run, key


def _damage_result(project, run):
    path = store.v2_dir(project) / "inspections" / run_id(run) / "run.sqlite"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""update photos set result=json_set(result,'$.score','bad') where id=1""")


def test_removal_counts_a_recheck_visible_in_decisions(reviewers):
    api, base, project, run, key = _approved(reviewers)
    _damage_result(project, run)
    work = project_removal.open_work(project)
    listed = ledger(api, base)[key]
    if listed["verdict"] != "재검":
        pytest.fail(str(listed))
    assert work == (0, 1), listed


def test_trial_removal_skips_originals_after_an_external_edit(server, monkeypatch):
    from backend.tests.test_crosscheck_verdict import goodbad, held_pass, stand_in
    app, api = server
    _, base, project = goodbad(app, api, "시험 검사", designated=False)
    stand_in(monkeypatch, held_pass)
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    decide(api, run, summary, 1, "OK", 0).raise_for_status()
    key = run_id(run) + "-1"
    before = ledger(api, base)[key]
    _damage_result(project, run)
    work = project_removal.open_work(project)
    listed = ledger(api, base)[key]
    assert (before["verdict"], listed["verdict"]) == ("합격", "재검")
    assert work == (0, 1)


def _summary(api, base, key):
    listed = ledger(api, base)[key]
    csv_data = api.get(base + "/decisions?format=csv").raise_for_status().content.decode("utf-8-sig")
    exported = next(row for row in csv.DictReader(io.StringIO(csv_data)) if row["판정 번호"] == key)
    hits = {}
    for word in ("합격", "재검", "불합격"):
        response = api.get(base + "/decision-search", params={"verdict": word}).raise_for_status().json()
        for row in response["items"]:
            if row["decisionId"] == key:
                hits[word] = row["verdict"]
    queue = api.get(base + "/review").raise_for_status().json()["items"]
    if listed.get("source") == "api":
        day = listed["time"][:10]
        raw = api.get(base + "/decision-summary", params={"start": day + "T00:00:00+00:00",
                      "end": day + "T23:59:59+00:00"}).raise_for_status().json()
        totals = {name: raw[name] for name in ("passed", "failed", "waiting")}
    else:
        totals = today(api, base)
    return (listed["verdict"], exported["판정"], hits, totals,
            [(x["id"], x.get("reason")) for x in queue if x["id"].endswith(key)])


def _odd_policy(project, key):
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("""update mes.decisions set body=json_set(body,'$.policy','bad') where id=?""", (key,))


def test_inspection_views(reviewers):
    api, base, project, run, key = _approved(reviewers)
    _odd_policy(project, key)
    view = _summary(api, base, key)
    assert view[:3] == ("재검", "재검", {"재검": "재검"})
    assert view[3]["waiting"] == 1
    item = photo(api, run)
    assert item["decision"] == "REVIEW" and item["settledPassAsks"]
    assert view[4] == [("inspection/" + key, item["reasonCode"])]
    decide(api, run, api.get(run).json(), 1, "NG", item["decisionRevision"], visibleMs=700).raise_for_status()
    _restart(project, service=True)
    view = _summary(api, base, key)
    assert view[:3] == ("불합격", "불합격", {"불합격": "불합격"})
    assert view[3]["failed"] == 1 and not view[4]
    assert photo(api, run)["decision"] == "NG"


@pytest.mark.usefixtures("opened_release")
def test_line_views(reviewers, line):
    api, _, base, project = reviewers
    url, send = line
    key = "line-pass"
    _odd_policy(project, key)
    before = _summary(api, base, key)
    assert before[:3] == ("재검", "재검", {"재검": "재검"}) and before[4]
    assert before[3]["waiting"] == 1

    answer = api.put(url, json=dict(revision=0, verdict="NG")).raise_for_status().json()
    assert answer["verdict"] == "불합격" and "stored_unreadable" in answer["reasons"]
    _restart(project, service=True)
    after = _summary(api, base, key)
    assert after[:3] == ("불합격", "불합격", {"불합격": "불합격"}) and not after[4]
    assert after[3]["failed"] == 1
    assert send().raise_for_status().json()["verdict"] == "불합격"


def test_external_edit_is_seen_before_the_search_and_counts_are_refilled(reviewers):
    api, base, project, run, key = _approved(reviewers)
    assert _summary(api, base, key)[3]["passed"] == 1
    _damage_result(project, run)
    current = _summary(api, base, key)
    assert current[:2] == ("재검", "재검")
    work = project_removal.open_work(project)
    # R796, by the coordinator's ruling of 2026-12-31. Until then: {"합격": "재검"}; passed 1, waiting 0; an empty queue.
    # The sums follow the ledger, so they are asked once the comparison that the first question began has ended.
    from backend.api.v2 import carried
    from backend.tests.test_crosscheck_paths import until
    carried.compare(project)
    until(lambda: carried.ready(project), 60)
    assert carried.idle(30)
    current = _summary(api, base, key)
    assert current[2] == {"재검": "재검"}
    assert current[3] == {"inspected": 1, "passed": 0, "failed": 0, "waiting": 1}
    assert current[4] == [("blocked/" + key, "stored_unreadable")] and work == (0, 1)


def test_human_reject_after_review(site, monkeypatch):
    from backend.engine.getitune_runtime import Classifier
    from backend.tests.test_crosscheck_good_label_seams_2026_12_26 import upload as inspect_one

    place = site("NG")
    place.move(CRACK)
    place.train(passGate=dict(normalClass="NG", cutoff=.7))
    place.rename("NG", GOOD)
    monkeypatch.setattr(Classifier, "predict", lambda self, image: (CRACK, .51))
    run, summary = inspect_one(place)
    assert photo(place.api, run)["verdict"] == "REVIEW"
    decide(place.api, run, summary, 1, "NG", 0, override=True, visibleMs=700).raise_for_status()
    proposal = place.api.post(place.base + "/field/candidates", json=dict(
        decisionId=run_id(run) + "-1", decisionRevision=1)).raise_for_status().json()
    candidate = place.state()["photos"][proposal["photoId"]]
    assert not candidate.get("label")
    assert proposal["proposedLabel"] is None and not proposal["pendingReview"]
    assert candidate.get("pendingLabel") is None


def test_corrected_reject_withdraws_an_earlier_good_proposal(site, monkeypatch):
    from backend.engine.getitune_runtime import Classifier
    from backend.tests.test_crosscheck_good_label_seams_2026_12_26 import upload as inspect_one

    place = site("NG")
    place.move(CRACK)
    place.train(passGate=dict(normalClass="NG", cutoff=.7))
    place.rename("NG", "OK")
    monkeypatch.setattr(Classifier, "predict", lambda self, image: (CRACK, .51))
    run, summary = inspect_one(place)
    key = run_id(run) + "-1"

    def send(revision):
        return place.api.post(place.base + "/field/candidates", json=dict(
            decisionId=key, decisionRevision=revision)).raise_for_status().json()

    decide(place.api, run, summary, 1, "OK", 0, visibleMs=700).raise_for_status()
    first = send(1)
    pid = first["photoId"]
    before = place.state()["photos"][pid]
    assert before["pendingLabel"] == "OK"
    decide(place.api, run, summary, 1, "NG", 1, override=True, visibleMs=700).raise_for_status()
    again = send(2)
    assert again["photoId"] == pid and again["proposedLabel"] is None and not again["pendingReview"]
    after = place.state()["photos"][pid]
    assert not after.get("pendingLabel") and not after.get("label")
    assert after["revision"] == before.get("revision", 0) + 1
    send(2)
    assert place.state()["photos"][pid]["revision"] == after["revision"]


def test_first_reject_remains_a_reject():
    row = dict(source="api", verdict="합격", reasons=["OK"], modelVerdict="NG",
               initialVerdict="불합격", initialReasons=["defect_found"], overrideHistory=[])
    shown = decision_records.show_verdict(row, {})
    assert (shown["verdict"], shown["reasons"]) == ("불합격", ["defect_found"])


def test_reduced_sample_gets_enough_steps_without_typed_options(team, monkeypatch, tmp_path):
    from backend.api.v2 import model_manifests, scratch_recipe, training_options
    from backend.tests.test_api_v2 import move_photos, wait
    from backend.tests.test_crosscheck_verdict import project_of
    from backend.tests.test_team_server import login
    from backend.tests.test_training_after_a_move_2026_12_25 import stopping_engine

    app, api = team
    api.headers.update(login(api, "admin"))
    app.state.core.state.v2_training_profile = "product"
    app.state.core.state.device_preference = "cpu"
    monkeypatch.setattr(training_options, "frozen_available", lambda: False)
    monkeypatch.setattr(training_options, "available", lambda _: False)
    monkeypatch.setenv("MODU_GETITUNE_PYTHON", str(stopping_engine(tmp_path)))
    pid = api.post("/api/v2/sample-project").raise_for_status().json()["id"]
    project = project_of(app.state.core, pid)
    rows = store.read_state(project)["photos"]
    keep = set()
    for label in {p["label"] for p in rows.values()}:
        for split in ("train", "val"):
            keep.add(next(k for k, p in rows.items() if p["label"] == label and p["split"] == split))
    move_photos(api, pid, sorted(set(rows) - keep), None).raise_for_status()
    start = api.post(base(pid) + "/training", json={"speed": "fast"}).raise_for_status().json()
    ended = wait(api, pid, start["id"])
    entry = store.job_entry(project, start["id"])
    frozen = model_manifests.read(project, entry["manifestDigest"])
    defaults = frozen["options"]["config_overrides"]
    facts = scratch_recipe.facts(frozen["state"], defaults, defaults.get("advanced"))
    assert facts["photos"] == 2 and ended["state"] == "failed" and "종료 코드 3" in ended["error"]
    recipe = json.loads((Path(project["models_dir"]) / start["id"] / "getitune-input.json").read_bytes())
    training = [label for _, label, split in recipe["rows"] if split == "train"]
    assert len(training) == len(set(training)) == 2
    assert recipe["batch"] >= len(training) and not recipe["pretrained"]
    assert recipe["epochs"] == facts["steps"]
    assert facts["steps"] == facts["minimumSteps"] == 100


@pytest.mark.usefixtures("opened_release")
def test_line_refusal_is_explained_in_queue(reviewers, line):
    api, _, base, project = reviewers
    _odd_policy(project, "line-pass")
    record = ledger(api, base)["line-pass"]
    api.get(base + "/decision-search", params={"verdict": "재검"}).raise_for_status()
    waiting = api.get(base + "/review").raise_for_status().json()["items"]
    item = next(row for row in waiting if row["id"] == "line/line-pass")
    answer = api.put(line[0], json=dict(revision=item["revision"], verdict="OK", visibleMs=700))
    assert answer.status_code == 409 and answer.json()["code"] == "stored_unreadable"
    assert answer.json()["code"] in record["reasons"]
    assert item["reason"] == answer.json()["code"]
    assert item["reasonText"] == answer.json()["message"]


@pytest.mark.parametrize("counts,ratio,training,steps", [((9, 9), .5, 10, 100), ((8, 15), .42, 9, 50)],
                         ids=["unneeded-warning", "missing-warning"])
def test_custom_ratio_preflight_uses_the_actual_training_split(server, monkeypatch, counts, ratio, training, steps):
    from backend.api.v2 import training_options
    from backend.tests.test_api_v2 import imported, move_photos

    app, api = server
    monkeypatch.setattr(app.state, "v2_training_profile", "product")
    monkeypatch.setattr(training_options, "frozen_available", lambda: False)
    monkeypatch.setattr(training_options, "available", lambda _: False)
    pid = create(api, f"직접 분할 {training}")
    imported(api, pid, labels=("양품", "흠집"), per_label=counts[1])
    rows = listing(api, pid)
    if counts[0] < counts[1]:
        ids = [rows[f"양품-{i}.png"]["id"] for i in range(counts[0], counts[1])]
        move_photos(api, pid, ids, None).raise_for_status()
    assert board(api, pid)["labels"] == {"양품": counts[0], "흠집": counts[1]}
    options = dict(model="efficientnet_b0", pretrained=False, epochs=50, batchSize=8,
                   splitRatios=[ratio, 1 - ratio, 0])
    result = api.post(base(pid) + "/training/preflight", json={"advanced": options}).raise_for_status().json()
    facts = result["fromNothing"]
    assert (facts["photos"], facts["rounds"], facts["steps"]) == (training, 50, steps)
    models = api.get(base(pid) + "/training/catalogue").raise_for_status().json()["models"]
    choice = next(m["fromNothing"] for m in models if m["model"] == options["model"])
    dataset = dict(kind="classification", labels=[dict(count=n) for n in counts])
    # Only the pure calculation is needed. Use the page's implementation with the server's catalogue.
    source = (Path(__file__).resolve().parents[2] / "web/src/domain/training.ts").read_text(encoding="utf-8")
    begin = source.index("export function shortScratch(")
    function = source[begin:source.index("\n}", begin) + 2]
    args = json.dumps([options, choice, dataset])
    program = function + "\nconsole.log(JSON.stringify(shortScratch(..." + args + ")));"
    process = subprocess.run(["node", "--input-type=module-typescript", "-"], input=program,
                             capture_output=True, text=True, timeout=15)
    assert process.returncode == 0, process.stderr
    hint = json.loads(process.stdout)
    assert hint == ({"epochs": 50, "needed": 100} if steps < facts["minimumSteps"] else None)


def test_count_limits_auxiliary_inspection_reads(reviewers, monkeypatch):
    _, _, project, run, _ = _approved(reviewers)
    connect = sqlite3.connect
    opened = []

    def mark(path, *args, **kwargs):
        if run_id(run) + "/run.sqlite" in str(path):
            opened.append(True)
        return connect(path, *args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", mark)
    assert project_removal.open_work(project) == (0, 0)
    # Sorting and matching the carried decision can each open the run.
    assert len(opened) <= 2


@pytest.mark.usefixtures("opened_release")
def test_line_queue_before_search(reviewers, line):
    api, _, base, project = reviewers
    _odd_policy(project, "line-pass")
    assert ledger(api, base)["line-pass"]["verdict"] == "재검"

    def entries():
        return [row["id"] for row in api.get(base + "/review").raise_for_status().json()["items"]
                if row["id"] == "line/line-pass"]

    from threading import Event
    from time import monotonic

    with api:
        until, tick = monotonic() + 10, Event()
        first = entries()
        while not first and monotonic() < until:
            tick.wait(.05)
            first = entries()
        api.get(base + "/decision-search", params={"verdict": "재검"}).raise_for_status()
        later = entries()
    assert later == ["line/line-pass"]
    if first != later:
        raise Mismatch((first, later))


def test_originals_release_a_reader_at_the_end_of_the_answer(reviewers):
    from backend.api.v2 import pass_stops
    _, _, project, run, _ = _approved(reviewers)
    stops = pass_stops.Stops(project, store.metadata(project)[0], None)
    path = store.v2_dir(project) / "inspections" / run_id(run) / "run.sqlite"
    with closing(sqlite3.connect(path, timeout=0)) as writer:
        with stops.originals():
            first, _, _ = stops._original(run_id(run), 1)
            assert first.in_transaction
            assert writer.execute("pragma journal_mode").fetchone()[0] == "delete"
            writer.execute("update photos set result=result where id=1")
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                writer.commit()
            writer.rollback()
        with pytest.raises(sqlite3.ProgrammingError):
            first.execute("select 1")
        writer.execute("update photos set result=result where id=1")
        writer.commit()


def test_automatic_candidate_keeps_its_steps_when_restarted(server, monkeypatch, tmp_path):
    from uuid import uuid4
    from backend.api.v2 import search_jobs, training_options
    from backend.tests.test_api_v2 import imported, move_photos, wait
    from backend.tests.test_operating_model import _project
    from backend.tests.test_training_after_a_move_2026_12_25 import stopping_engine

    app, api = server
    monkeypatch.setattr(app.state, "v2_training_profile", "product")
    monkeypatch.setattr(training_options, "frozen_available", lambda: False)
    monkeypatch.setattr(training_options, "available", lambda _: False)
    monkeypatch.setenv("MODU_GETITUNE_PYTHON", str(stopping_engine(tmp_path)))
    pid = create(api, "자동 학습 이어서")
    imported(api, pid, labels=("양품", "흠집", "찍힘"), per_label=12)
    project = _project(app, pid)
    pictures = store.read_state(project)["photos"]
    move_photos(api, pid, [next(iter(pictures))], None).raise_for_status()
    url = base(pid) + "/training"
    facts = api.post(url + "/preflight", json={}).raise_for_status().json()["fromNothing"]
    start = api.post(url, json={"candidateBudget": 4}).raise_for_status().json()
    assert len(start["candidates"]) == 1
    jid = start["id"]

    def received():
        assert wait(api, pid, jid)["state"] == "failed"
        entry = store.job_entry(project, jid)
        child = entry["candidates"][0]["jobId"]
        recipe = json.loads((Path(project["models_dir"]) / child / "getitune-input.json").read_bytes())
        train = [label for _, label, split in recipe["rows"] if split == "train"]
        assert not recipe["pretrained"] and len(set(train)) == 3
        assert len(recipe["rows"]) == 35 and len(train) == facts["photos"]
        steps = ((len(train) // 3 * 3 + recipe["batch"] - 1) // recipe["batch"]) * recipe["epochs"]
        assert steps == facts["steps"] >= 100
        return child, (sorted(train), recipe["batch"], recipe["epochs"])

    original, first = received()
    # Recreate the state after loss of the first worker. Keep the search's real frozen input.
    with store.project_lock(project):
        entry = store.job_entry(project, jid)
        assert entry["manifestDigest"]
        entry.update(last_state="running", finishedAt=None, error=None)
        entry["candidates"][0].update(state="training", jobId="job_" + uuid4().hex, error=None)
        search_jobs.save(project, jid, entry)
    assert search_jobs.recover_project(Path(project["project_dir"]), resume=True) == [(jid, 0)]
    search_jobs.resume(app, project, jid, 0)
    resumed, second = received()
    assert original != resumed and first == second


def test_one_photo_per_label_cannot_start_classification(server, monkeypatch):
    from backend.api.v2 import training_options
    from backend.tests.test_api_v2 import imported

    app, api = server
    monkeypatch.setattr(app.state, "v2_training_profile", "product")
    monkeypatch.setattr(training_options, "frozen_available", lambda: False)
    monkeypatch.setattr(training_options, "available", lambda _: False)
    pid = create(api, "한 장씩")
    imported(api, pid, labels=("양품", "흠집"), per_label=1)
    reply = api.post(base(pid) + "/training", json={"speed": "fast"})
    assert reply.status_code == 422 and reply.json()["code"] == "not_enough_photos"


@pytest.mark.usefixtures("opened_release")
def test_refused_new_measurement_does_not_replace_stored_detector_evidence(two, answering, monkeypatch):
    from backend.api.v2 import field_evidence, localization_gate, model_manifests
    from backend.tests import stored_result_models
    from backend.tests.test_api_v2 import png

    # Use the existing model fixture with real files for all its validation and test rows, before binding its identity.
    finish = stored_result_models.finish

    def with_inputs(project, task, model, *args):
        finish(project, task, model, *args)
        photos = store.read_state(project)["photos"]
        path = Path(project["models_dir"]) / model / "getitune-input.json"
        recipe = json.loads(path.read_bytes())
        for row in recipe["rows"] + recipe["heldOutRows"]:
            row[0] = str(store.photo_path(project, photos[row[3]]))
        path.write_text(json.dumps(recipe), encoding="utf-8")

    monkeypatch.setattr(stored_result_models, "finish", with_inputs)
    api, project_url, project = two("detection", with_test=True)
    root = Path(project["models_dir"]) / WHOLE
    meta = json.loads((root / "model_meta.json").read_bytes())
    monkeypatch.setitem(localization_gate.PINNED_WEIGHTS, meta.get("recipe"), ("", meta["initialWeightsSha256"]))
    counted = field_evidence.read
    monkeypatch.setattr(field_evidence, "read", lambda db, key: dict(counted(db, key), caught=500))
    with store.transaction(project) as state:
        state.update(fieldAuditPercent=0, secondCheckPercent=0)
    path = project_url + "/models/" + WHOLE
    pictures = [(r[0], r[3], r[4]) for r in json.loads((root / "getitune-input.json").read_bytes())["rows"]]
    model_manifests.prove(project, WHOLE, pictures)
    damaged, _, name = pictures[0]
    Path(damaged).write_bytes(png(dot=3080))
    error = api.patch(project_url, json={"reviewThreshold": .45})
    assert error.status_code == 409 and error.json()["code"] == "photo_integrity" and name in error.text, error.text
    one = api.post(path + "/predict", files=dict(file=("part.png", png(dot=3000), "image/png")))
    current = one.raise_for_status().json()
    sent = api.post(path + "/inspections/upload", files=[("files", ("part.png", png(dot=3001), "image/png"))])
    run = project_url + "/inspections/" + sent.raise_for_status().json()["id"]
    summary = terminal(api, run)
    result = photo(api, run)
    record = ledger(api, project_url)[run_id(run) + "-1"]
    assert localization_gate.measured_counts(project, WHOLE, .45) == {}
    assert current["verdict"] == "OK" and summary["counts"] == {"OK": 1}
    assert not result["needsReview"] and record["verdict"] == "합격"


def test_damaged_inspection_notice_and_rejection(reviewers):
    from backend.api.v2 import notice_follow

    api, base, project, run, key = _approved(reviewers)
    directory = store.v2_dir(project)

    def changes():
        with decision_records.connection(directory) as db:
            body, = db.execute("select body from mes.decisions where id=?", (key,)).fetchone()
            return notice_follow._differing(directory, db, [(key, "합격", True, None, body)])[0]

    assert changes() == {}
    _damage_result(project, run)
    assert ledger(api, base)[key]["verdict"] == "재검"
    assert changes() == {key: False}
    item = photo(api, run)
    assert item["verdict"] == "REVIEW" and item["decision"] is None and not item.get("handled")
    assert not item.get("processingError") and item["reasonCode"] == "stored_unreadable"
    summary = api.get(run).raise_for_status().json()
    revision = item["decisionRevision"]
    denied = decide(api, run, summary, 1, "OK", revision, visibleMs=700)
    assert denied.status_code == 409 and denied.json()["code"] == "stored_unreadable"
    answer = decide(api, run, summary, 1, "NG", revision, visibleMs=700).raise_for_status().json()
    assert answer["decision"] == "NG"
    undone = api.delete(run + "/photos/1/decision", params=dict(
        revision=answer["decisionRevision"], policyRevision=summary["policyRevision"]))
    assert undone.status_code == 409 and undone.json()["code"] == "stored_unreadable"
    _restart(project, service=True)
    assert photo(api, run)["decision"] == "NG"
    after = _summary(api, base, key)
    assert after[:3] == ("불합격", "불합격", {"불합격": "불합격"})
    assert not after[4] and after[3]["failed"] == 1
