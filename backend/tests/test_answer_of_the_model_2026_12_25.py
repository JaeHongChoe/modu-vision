"""R208: the count asks what the model answered, not what the record says after a hold. A hold that turns a good of the model
into a re-check never turns a miss into a catch, and a photo gives credit only where the files that judged it are proven."""
import json
import os
from pathlib import Path
import time

import pytest

from backend.tests.model_fixture import write_model
from backend.api.v2 import decision_records, field_evidence, inspection, model_binding, routes, store
from backend.tests.photo_shown import look_line
from backend.tests.test_api_v2 import png
from backend.tests.test_carried_decisions import photo, run_id
from backend.tests.test_crosscheck_verdict import decide, terminal
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: F401  (fixtures)
from backend.tests.test_field_evidence import config
from backend.tests.test_line_answers_2026_12_22 import sender  # noqa: F401  (fixture)
from backend.tests.test_line_prerequisites_2026_12_22 import own_pass, recorded  # noqa: F401
from backend.tests.test_settled_agreement_2026_12_23 import plant, says  # noqa: F401  (fixture)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

SAME, OTHER, STOP = "the same bytes written again", "other bytes", "a stop recorded after the judging"
CHANGES = {SAME: "changed_evidence", OTHER: model_binding.REASON, STOP: model_binding.REASON}
COUNTS = ("caught", "missed", "confirmedGood", "observedPassMiss")
GOOD = {"classification": dict(prediction="OK", confidence=.99, verdict="OK", heldModelGood=False),
        "anomaly": dict(score=.1, regions=[], verdict="OK", heldModelGood=False),
        "detection": dict(boxes=[], verdict="OK", heldModelGood=False)}
BAD = dict(prediction="NG", confidence=.99, verdict="NG", heldModelGood=False)


def weights(project):
    return Path(project["models_dir"]) / "model" / "weights.bin"


def record_a_stop(project):
    def change(state):
        state[model_binding.KEY]["changedAt"] = "2026-12-25T00:00:00+00:00"
    model_binding._update(project, change)


def rewrite(project, change):
    if change in (SAME, OTHER):
        path = weights(project)
        new = path.with_name("new")   # no suffix of a model file: only the replacement is seen
        new.write_bytes(path.read_bytes() if change == SAME else b"another model")
        os.replace(new, path)


@pytest.fixture(autouse=True)
def known_inputs(monkeypatch):
    """The model was trained on another photo: these ones may be evidence."""
    from backend.api.v2 import model_manifests
    monkeypatch.setattr(model_manifests, "model_state", lambda *_: {"photos": {"t": {"sha256": "a" * 64}}})


def judging(monkeypatch, project, said, change=None, task="classification"):
    """The model says ``said`` of the next photo, and ``change`` happens while it does or directly after it."""
    def predict(*_, **__):
        rewrite(project, change)
        return dict(said)

    monkeypatch.setattr(routes, "_model", lambda *_, **__: {})
    monkeypatch.setattr(routes, "_predict", predict)
    evidence = inspection.carry.evidence

    def judged(*args, **kwargs):
        if change == STOP:
            record_a_stop(project)
        return evidence(*args, **kwargs)

    monkeypatch.setattr(inspection.carry, "evidence", judged)
    if task != "classification":
        frozen = inspection.freeze_policy
        monkeypatch.setattr(inspection, "freeze_policy", lambda *args, **more: dict(frozen(*args, **more), task=task))


def open_rule(plant):   # noqa: F811
    """Enough confirmed defects: the model's good photos pass by themselves, and none is drawn for the random sample."""
    plant.monkeypatch.setattr(field_evidence, "DEFAULT_AUDIT_PERCENT", 0)
    cfg = config("model")
    with decision_records.connection(plant.directory) as db:
        for number in range(97):
            item = dict(decisionId=f"!{number:03}", time=f"2026-12-01T00:00:00.{number:06}+00:00", modelId="model", reasons=[],
                        photoHash=f"!{number:03}", overrideHistory=[dict(event="decision", pid=number, revision=1, previous=None, actor="first",
                                              at="2026-12-01T00:00:00+00:00", decision="NG")],
                        humanVerdict="NG", runId="run", rowId=number,
                        fieldAssignment=field_evidence.assign(db, cfg, f"!{number:03}", f"part-{number}", "run", None, False, False))
            decision_records.save(db, item)
        assert not field_evidence.permission(cfg, field_evidence.read(db, cfg["key"]))["reviewAllNormal"]


def counted(project, record):
    """The four counts of the rule of ``record``, as they are kept and as the definition gives them."""
    key = record["fieldAssignment"]["key"]
    with decision_records.connection(store.v2_dir(project)) as db:
        stored = json.loads(db.execute("select body from mes.field_summary where key=?", (key,)).fetchone()[0])
        assert stored == field_evidence._recount(db, key, record["fieldAssignment"]["config"].get("reentryAt"))
    return {name: int(stored[name]) for name in COUNTS}


def trend(project, record):
    with decision_records.connection(store.v2_dir(project)) as db:
        return db.execute("select would_pass from mes.trend_facts where id=?", (record["decisionId"],)).fetchone()[0]


def inspected(plant):   # noqa: F811
    picture = ("files", ("part.png", png(dot=next(plant.dots)), "image/png"))
    sent = plant.manager.post(plant.base + "/models/model/inspections/upload", files=[picture]).raise_for_status().json()
    run = plant.base + "/inspections/" + sent["id"]
    terminal(plant.manager, run)
    return run


def stored(plant, run):   # noqa: F811
    with decision_records.connection(plant.directory) as db:
        return json.loads(db.execute("select body from mes.decisions where id=?", (run_id(run) + "-1",)).fetchone()[0])


def after(plant, run, word, **more):   # noqa: F811
    """What the word of a person on the photo adds to the count of its rule."""
    before = counted(plant.project, stored(plant, run))
    says(plant.first, run, word, **more).raise_for_status()
    now = counted(plant.project, stored(plant, run))
    return {name: now[name] - before[name] for name in COUNTS}


def gives(**counts):
    return {**dict.fromkeys(COUNTS, 0), **counts}


# ---------------------------------------------------------------- a folder inspection

@pytest.mark.parametrize("change", CHANGES)
@pytest.mark.parametrize("task", GOOD)
def test_a_reject_of_a_good_judged_while_the_files_changed_is_a_miss(plant, monkeypatch, task, change):   # noqa: F811
    judging(monkeypatch, plant.project, GOOD[task], change, task)
    run = inspected(plant)
    record, row = stored(plant, run), photo(plant.manager, run)
    assert (row["verdict"], row["reason"], row["heldModelGood"]) == ("REVIEW", CHANGES[change], False)
    assert "modelWouldPass" not in row   # what the model answered is the server's own fact, like its files
    assert (record["modelWouldPass"], record["fieldAssignment"]["wouldPass"], trend(plant.project, record)) == (True, True, 1)
    assert after(plant, run, "NG") == gives(missed=1)


@pytest.mark.parametrize("change", CHANGES)
def test_a_persons_good_counts_only_for_files_that_are_proven(plant, monkeypatch, change):   # noqa: F811
    judging(monkeypatch, plant.project, GOOD["classification"], change)
    run = inspected(plant)
    assert stored(plant, run)["fieldAssignment"].get("filesUnproven", False) is (change != SAME)
    assert after(plant, run, "OK") == gives(confirmedGood=int(change == SAME))


@pytest.mark.parametrize("change", CHANGES)
def test_a_confirmed_reject_of_the_model_is_a_catch_only_for_files_that_are_proven(plant, monkeypatch, change):   # noqa: F811
    judging(monkeypatch, plant.project, BAD, change)
    run = inspected(plant)
    assert photo(plant.manager, run)["verdict"] in ("NG", "REVIEW")   # one reject in some is drawn for a person
    assert after(plant, run, "NG", override=True) == gives(caught=int(change == SAME))


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("change", CHANGES)
def test_a_pass_that_the_files_took_back_is_a_miss_of_that_pass(plant, monkeypatch, change):   # noqa: F811
    """Automatic pass is open: the photo would have passed without anybody looking. A reject says what a reject of a pass that
    went out says, and closes the pass. It is among the missed parts as well: every good answer that a person rejects is."""
    open_rule(plant)
    judging(monkeypatch, plant.project, GOOD["classification"], change)
    run = inspected(plant)
    given = stored(plant, run)["fieldAssignment"]
    assert (given["stream"], given["automaticPass"], given["passWithheld"]) == ("unsampled", False, True)
    assert photo(plant.manager, run)["reason"] == CHANGES[change]
    assert after(plant, run, "NG") == gives(observedPassMiss=1, missed=1)


def test_the_control_without_a_change_counts_as_before(plant, monkeypatch):   # noqa: F811
    judging(monkeypatch, plant.project, GOOD["classification"])
    first, second = inspected(plant), inspected(plant)
    assert photo(plant.manager, first)["reason"] == "pass_candidate_held"
    assert after(plant, first, "NG") == gives(missed=1) and after(plant, second, "OK") == gives(confirmedGood=1)


# ---------------------------------------------------------------- the other holds that take a good back before the count asks

def test_an_automatic_pass_permission_that_was_withdrawn_leaves_the_answer(plant, monkeypatch):   # noqa: F811
    judging(monkeypatch, plant.project, GOOD["classification"])
    frozen = inspection.freeze_policy

    def allowed(*args, **more):
        spec = frozen(*args, **more)
        return dict(spec, policyState=dict(spec["policyState"], autoOkOverride=dict(modelId="model", reason="miss_bound_exceeded")))

    monkeypatch.setattr(inspection, "freeze_policy", allowed)
    run = inspected(plant)
    assert photo(plant.manager, run)["reason"] == "automatic_pass_override_revoked"
    assert stored(plant, run)["modelWouldPass"] and after(plant, run, "NG") == gives(missed=1)


@pytest.mark.parametrize("held", [False, True], ids=["good", "held good"])
def test_a_picture_that_looks_like_a_capture_fault_keeps_the_answer_of_the_model(plant, monkeypatch, held):   # noqa: F811
    """The real route of an anomaly model: a low score on an empty picture. The verdict is a re-check, the answer was good."""
    import numpy as np

    from backend.engine import patchcore_runtime

    facts = dict(threshold=.5, reason="miss_bound_exceeded" if held else None, autoOkOverride=None)
    with monkeypatch.context() as patch:
        patch.setattr(routes, "_anomaly_data", lambda *_: (None, None, facts))
        patch.setattr(patchcore_runtime, "evaluate", lambda *_, **__: (np.full((8, 8), .1), None))
        patch.setattr(patchcore_runtime, "render", lambda *_: (b"", []))
        patch.setattr(routes.anomaly, "capture_fault", lambda *_: "flat_image")
        said = routes._anomaly_predict(plant.project, "model", png(), "a.png")
    assert (said["verdict"], said["reason"], said["heldModelGood"]) == ("REVIEW", routes.anomaly.CAPTURE_FAULT, False), said
    assert field_evidence.model_answer(said, dict(task="anomaly", policy=facts)) is True
    judging(monkeypatch, plant.project, said, None, "anomaly")
    run = inspected(plant)
    assert photo(plant.manager, run)["reason"] == routes.anomaly.CAPTURE_FAULT
    assert stored(plant, run)["modelWouldPass"] and after(plant, run, "NG") == gives(missed=1)


@pytest.mark.parametrize("said, good", [("OK", True), ("NG", False), ("REVIEW", False)])
def test_a_learned_enhancement_keeps_the_answer_of_the_model(plant, monkeypatch, said, good):   # noqa: F811
    from backend.api.v2.enhancement_options import EnhancementRecipe

    spec = EnhancementRecipe(name="화질 개선", method="realesrnet").resolved()
    monkeypatch.setattr(routes, "require_original_bytes", lambda *_: None)
    monkeypatch.setattr(routes, "require_model_kind", lambda *_: dict(enhancement=spec))
    write_model(weights(plant.project).parent, enhancement=spec)
    monkeypatch.setattr(routes, "_predict_model", lambda *_, **__: dict(prediction="OK", confidence=.9, verdict=said, heldModelGood=False))
    result = routes._predict_photo(None, plant.project, "model", png(), "a.png", policy_state={}, runtime=None, audit=False)
    assert (result["verdict"], result["reason"]) == ("REVIEW", "learned_enhancement_requires_review")
    assert field_evidence.model_answer(result, dict(task="classification", policy={})) is good


@pytest.mark.parametrize("reason", ["model_deleted", "not_found", "line_model_mode", "enhancement_mismatch", "unsupported_model"])
def test_no_field_draw_for_a_model_that_could_not_judge(plant, monkeypatch, reason):  # noqa: F811
    judging(monkeypatch, plant.project, dict(verdict="REVIEW", reason=reason, processingError=reason))
    run = inspected(plant)
    assert photo(plant.manager, run)["verdict"] == "REVIEW"
    assert not stored(plant, run).get("fieldAssignment")


def test_learned_enhancement_does_not_open_a_field_draw(plant, monkeypatch):  # noqa: F811
    from backend.api.v2.enhancement_options import EnhancementRecipe

    spec = EnhancementRecipe(name="화질 개선", method="realesrnet").resolved()
    write_model(weights(plant.project).parent, enhancement=spec)
    with store.edit_job(plant.project, "model") as job:
        job["enhancement"] = spec
    monkeypatch.setattr(inspection, "classifier", lambda *_: None)
    monkeypatch.setattr(routes, "_field_policy", lambda *_: dict(fieldConfig=config("model"), effectiveThreshold=.8,
                                                               effectiveDefectThreshold=.8, reviewAllNormal=False))
    monkeypatch.setattr(inspection, "run_policy", inspection.policy_view)
    judging(monkeypatch, plant.project, dict(GOOD["classification"], verdict="REVIEW",
                                           reason="learned_enhancement_requires_review", heldModelGood=True))
    run = inspected(plant)
    assert photo(plant.manager, run)["verdict"] == "REVIEW"
    assert not stored(plant, run).get("fieldAssignment")


@pytest.mark.parametrize("reason", ["calibration_processing_failed", "insufficient_good_score_variation"])
@pytest.mark.parametrize("good, word", [(True, "OK"), (True, "NG"), (False, "NG")])
def test_a_held_score_can_charge_a_miss_but_never_give_credit(plant, monkeypatch, reason, good, word):  # noqa: F811
    from backend.api.v2 import anomaly

    scores = [.2, .2] if reason == "insufficient_good_score_variation" else [.2, .3, None]
    rows = [dict(photoId=f"g{i}", split="val", label="good", score=score) for i, score in enumerate(scores)]
    rows.extend(dict(photoId=split, split=split, label="defect", score=.9) for split in ("val", "test"))
    facts = anomaly.assessment(rows, {}, "model", .1, require_release=True, field_gate=True)
    assert facts["reason"] == reason
    policy = field_evidence.configuration("model", facts, {})
    assert policy["baseReason"] == reason
    monkeypatch.setattr(inspection, "run_policy", lambda *_: dict(
        fieldConfig=policy, fieldReason=reason, reviewThreshold=facts["threshold"],
        normalLabel="good", automaticPassSuspended=True))
    score = .1 if good else .7
    verdict = anomaly.decision(score, facts)
    assert verdict == "REVIEW"
    would_pass = anomaly.decision(score, dict(facts, reason=None)) == "OK"
    judging(monkeypatch, plant.project, dict(facts, score=score, regions=[], verdict=verdict, heldModelGood=would_pass),
            task="anomaly")
    run = inspected(plant)
    assert photo(plant.manager, run)["verdict"] == "REVIEW"
    record = stored(plant, run)
    assert record["fieldAssignment"]["wouldPass"] is good
    assert after(plant, run, word) == gives(missed=int(good and word == "NG"))


@pytest.mark.usefixtures("opened_release")
def test_a_hold_after_the_draw_leaves_the_miss_of_the_pass(plant, monkeypatch):   # noqa: F811
    """Automatic pass is open and a part of the picture is hidden from the model: the pass it gave is held afterwards."""
    open_rule(plant)
    judging(monkeypatch, plant.project, GOOD["classification"])
    monkeypatch.setattr(inspection.inspection_region, "hidden", lambda *_: True)
    run = inspected(plant)
    assert photo(plant.manager, run)["reason"] == inspection.inspection_region.HIDDEN_REASON
    given = stored(plant, run)["fieldAssignment"]
    assert (given["stream"], given["automaticPass"], given["passWithheld"]) == ("unsampled", False, True)
    assert after(plant, run, "NG") == gives(observedPassMiss=1, missed=1)


# ---------------------------------------------------------------- a live inspection

@pytest.mark.parametrize("change", [SAME, OTHER])
def test_the_same_in_a_live_inspection(plant, monkeypatch, tmp_path_factory, change):   # noqa: F811
    place = tmp_path_factory.mktemp("place")   # the product refuses a folder inside its own data folder
    camera, folders = place / "camera", place / "folders.json"
    camera.mkdir()
    folders.write_text(json.dumps({"input": {"camera": str(camera)}}))
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(folders))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(camera))
    monkeypatch.setattr(inspection, "load_watch_model", lambda *_: None)
    judging(monkeypatch, plant.project, GOOD["classification"], change)
    (camera / "part.png").write_bytes(png(dot=1))
    sent = plant.manager.post(plant.base + "/models/model/inspections/watch", json=dict(folder="camera", quietSeconds=.1))
    assert sent.status_code == 202, sent.text
    run = plant.base + "/inspections/" + sent.json()["id"]
    deadline = time.monotonic() + 30
    try:
        while not plant.manager.get(run + "/photos").json()["items"]:
            assert time.monotonic() < deadline, plant.manager.get(run).json()
            time.sleep(.05)
    finally:
        plant.manager.post(run + "/cancel").raise_for_status()
    terminal(plant.manager, run)
    record = stored(plant, run)
    assert (record["source"], record["reasons"], record["modelWouldPass"]) == ("watch", [CHANGES[change]], True)
    assert after(plant, run, "NG") == gives(missed=1)


# ---------------------------------------------------------------- the line

@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("word", ["NG", "OK"])
@pytest.mark.parametrize("change", CHANGES)
def test_the_same_on_the_line(sender, monkeypatch, change, word):   # noqa: F811
    """The line asks the model before it compares the files. Its pass was held, and the count was told of neither."""
    api, base, project, infer, _ = sender
    judging(monkeypatch, project, GOOD["classification"], change)
    answer = infer("changed", data=png(dot=7)).raise_for_status().json()
    record = recorded(project, answer)
    assert (answer["verdict"], record["modelWouldPass"], record["fieldAssignment"]["wouldPass"]) == ("재검", True, True)
    given = record["fieldAssignment"]
    assert (given["stream"], given["automaticPass"], given["passWithheld"]) == ("unsampled", False, True)
    assert given.get("filesUnproven", False) is (change != SAME) and "filesUnproven" not in record
    before = counted(project, record)
    if word == "OK":
        look_line(api, base, answer["decisionId"])
    said = api.put(base + f"/line-decisions/{answer['decisionId']}/confirmation", json=dict(revision=0, verdict=word))
    said.raise_for_status()
    now = counted(project, record)
    unproven = int(change != SAME)
    assert {name: now[name] - before[name] for name in COUNTS} == (
        gives(observedPassMiss=1, missed=1) if word == "NG" else gives(confirmedGood=1 - unproven))


def in_a_folder(api, base):
    sent = api.post(base + "/models/model/inspections/upload", files=[("files", ("part.png", png(dot=7), "image/png"))])
    run = base + "/inspections/" + sent.raise_for_status().json()["id"]
    return run, terminal(api, run)


def repeats_a_reject(api, base, project, monkeypatch, judge):
    """The model calls a picture bad and a person rejects it; then it calls the same picture good (``judge``). A decision is
    repeated for the same evidence only: the fingerprint of the evidence is made the same by hand for all of them."""
    judged = inspection.carry.evidence
    monkeypatch.setattr(inspection.carry, "evidence", lambda *args, **kwargs: dict(judged(*args, **kwargs), fingerprint="same"))
    judging(monkeypatch, project, BAD)
    run, summary = in_a_folder(api, base)
    decide(api, run, summary, 1, "NG", 0, override=True).raise_for_status()
    judging(monkeypatch, project, GOOD["classification"])
    return judge()


def is_observed(project, identifier, reject):
    """The part was rejected without a look, because a person had rejected the same evidence. When a person rejects this record
    too, the model has missed it: observed, and among the missed parts like every good answer that a person rejects."""
    record = recorded(project, dict(decisionId=identifier))
    given = record["fieldAssignment"]
    assert (record["verdict"], bool(record["carriedDecision"]), record["modelWouldPass"]) == ("불합격", True, True), record["reasons"]
    assert (given["stream"], given["wouldPass"], given["automaticPass"], given["passWithheld"]) == ("unsampled", True, False, True)
    before = counted(project, record)
    reject().raise_for_status()
    now = counted(project, record)
    assert {name: now[name] - before[name] for name in COUNTS} == gives(observedPassMiss=1, missed=1)


@pytest.mark.usefixtures("opened_release")
def test_an_answer_that_repeats_a_persons_reject_is_a_pass_taken_back_on_the_line(sender, monkeypatch):   # noqa: F811
    api, base, project, infer, _ = sender
    answer = repeats_a_reject(api, base, project, monkeypatch,
                              lambda: infer("again", data=png(dot=7)).raise_for_status().json())
    is_observed(project, answer["decisionId"], lambda: api.put(
        base + f"/line-decisions/{answer['decisionId']}/confirmation", json=dict(revision=0, verdict="NG")))


@pytest.mark.usefixtures("opened_release")
def test_an_answer_that_repeats_a_persons_reject_is_a_pass_taken_back_in_a_folder(plant, monkeypatch):   # noqa: F811
    api = plant.manager
    open_rule(plant)
    run, summary = repeats_a_reject(api, plant.base, plant.project, monkeypatch, lambda: in_a_folder(api, plant.base))
    is_observed(plant.project, run_id(run) + "-1",
                lambda: decide(api, run, summary, 1, "NG", photo(api, run)["decisionRevision"]))


# ---------------------------------------------------------------- the readers

def test_no_reader_derives_the_answer_from_the_verdict(plant, monkeypatch):   # noqa: F811
    """A photo without an assignment (the operating model changed meanwhile) still says what the model answered."""
    judging(monkeypatch, plant.project, GOOD["classification"])
    monkeypatch.setattr(inspection, "crossed_designation", lambda *_: True)
    run = inspected(plant)
    record = stored(plant, run)
    assert (record["reasons"], record["fieldAssignment"], record["modelWouldPass"]) == (["model_not_designated"], None, True)
    assert trend(plant.project, record) == 1


def test_the_answer_changes_no_fingerprint_of_the_evidence():
    """An earlier version did not keep it: the same photo judged again is still the same evidence."""
    spec = dict(modelId="m", policyState={}, policy={}, mode="inspection", classes=["OK", "NG"])
    plain = inspection.carry.evidence(png(), spec, dict(GOOD["classification"]), "runtime")
    assert plain["fingerprint"]
    assert plain == inspection.carry.evidence(png(), spec, dict(GOOD["classification"], modelWouldPass=True), "runtime")


@pytest.mark.parametrize("stream", ["audit", "held", "unsampled", "rejected"])
@pytest.mark.parametrize("word, passes", [("NG", True), ("NG", False), ("OK", True)])
def test_a_photo_judged_by_unproven_files_only_takes_away(tmp_path, stream, word, passes):
    """In every stream, by the kept parts of the count and by its definition."""
    from backend.tests.test_field_tally_2026_12_24 import decided, waiting

    found, cfg = [], config(n=0)
    for number, unproven in enumerate((False, True)):
        (tmp_path / str(number)).mkdir()
        with decision_records.connection(tmp_path / str(number)) as db:
            item = waiting(cfg, 1)
            item["fieldAssignment"].update(stream=stream, wouldPass=passes, automaticPass=passes and stream == "unsampled",
                                           auditDeadline=9e9 if stream == "audit" else None, **({"filesUnproven": True} if unproven else {}))
            assert field_evidence.complete(item["fieldAssignment"])
            decision_records.save(db, decided(item, word, "2026-12-25T01:00:00+00:00"))
            kept = field_evidence.read(db, cfg["key"])
            assert json.loads(db.execute("select body from mes.field_summary").fetchone()[0]) == field_evidence._recount(db, cfg["key"], None)
            found.append(kept)
    proven, unproven = found
    favorable = ("caught", "confirmedGood", "auditCaught", "auditEligibleCaught", "auditGood", "unsampledGood")
    assert not any(unproven[name] for name in favorable), unproven
    assert unproven["missed"] == int(word == "NG" and passes) >= proven["missed"]
    assert unproven["observedPassMiss"] == proven["observedPassMiss"]
