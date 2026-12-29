"""An earlier name of the good label that another label had once is ended for good (R349, the exact name).

The good label 정상 was called Fine once. An earlier version let a photo bring a label with that name, and a defect got it. The
model learned 정상, Fine and 균열. No act of today makes "Fine" good: neither the rename nor the deletion of the defect label, nor
the good label chosen away and back, nor its rename, whether the repair of such a project has run by then or not. The stand-ins are those
of ``test_names_of_deleted_labels_2026_12_25``; two cases gather the evidence of the field through the product instead."""
import io

import numpy as np
from backend.tests.test_api_v2 import seen
import pytest
from PIL import Image

from backend.api.v2 import designation, field_evidence, inspection, label_names, routes, search_jobs, store, verdict
from backend.engine.getitune_runtime import Classifier
from backend.tests.test_api_v2 import create, imported, server  # noqa: F401
from backend.tests.test_crosscheck_verdict import project_of, terminal
from backend.tests.test_earlier_name_of_the_good_label_2026_12_26 import GOOD, REJECTED, SCRATCH, choose, says, train
from backend.tests.test_names_of_deleted_labels_2026_12_25 import CRACK, DOORS, MODEL, PASSES, refused, site  # noqa: F401

OLD, UPGRADE = "Fine", "이전 이름"
MOVED = "평가한 뒤 사진 10장의 이름표가 바뀌었습니다."
PRODUCT = {name: getattr(field_evidence, name) for name in ("read", "excluded_inputs", "DEFAULT_AUDIT_PERCENT")}


@pytest.fixture
def left(site):  # noqa: F811
    """``build(name)``: the project as an earlier version left it. The photos brought the label, and nothing logged it."""
    def build(name, *, missed=0, listed=True):
        place = site(OLD, SCRATCH, missed=0)
        place.rename(OLD, GOOD).raise_for_status()
        with store.transaction(place.project) as state:
            for photo in state["photos"].values():
                if photo["label"] == SCRATCH:
                    photo.update(storageFolder=store.photo_folder(photo), label=name)
            state["labels"] = [GOOD, *([name] if listed else []), CRACK]
            assert state["normal_aliases"] == [OLD] and state["labelRenames"] == [[OLD, GOOD]]
        train(place, name, missed)
        return place
    return build


def without_repair(monkeypatch):
    """The repair of a start also runs when a project is opened and before an inspection. Without it the reading answers alone."""
    monkeypatch.setattr(designation, "_end_taken_names", lambda project, meta, counts: False)


def rename(place, name):
    place.rename(name, "흠").raise_for_status()


def delete(place, name):
    """Two people confirm the two photos that the model took for good, and then the label can go."""
    place.settle(place.move_to_crack(name)[:2])
    place.delete(name)


def rename_and_choose_again(place, name):
    rename(place, name)
    choose(place, CRACK)
    choose(place)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("repaired", [False, True], ids=["by the reading alone", "after the repair"])
@pytest.mark.parametrize("name", [OLD, "FINE"])
@pytest.mark.parametrize("act", [rename, delete, rename_and_choose_again], ids=lambda act: act.__name__)
def test_no_act_makes_the_name_good_again(left, monkeypatch, act, name, repaired):
    place = left(name, missed=2)
    if repaired:
        assert designation.migrate(place.project)
    else:
        without_repair(monkeypatch)
    says(monkeypatch, name)
    assert place.counted_good(GOOD, name, CRACK) == {GOOD} and place.rule() == ("held", 2)

    act(place, name)

    assert place.counted_good(GOOD, name, OLD, CRACK) == {GOOD}
    if act is delete:
        place.assert_changed(MOVED)
    else:
        assert place.rule() == ("held", 2)
    assert place.doors() == REJECTED
    policy = inspection.freeze_policy(place.project, MODEL)["policyState"]
    assert verdict.project_normal_classes([GOOD, name, OLD, CRACK], policy) == {GOOD}


def reject(place, monkeypatch, n=100):
    """The product's own way to evidence: an upload, and a person's reject of each photo that the model is unsure of."""
    monkeypatch.setattr(Classifier, "predict", lambda self, image: (CRACK, .5))
    pixels, files = np.random.default_rng(7), []
    for i in range(n):
        out = io.BytesIO()
        Image.fromarray(pixels.integers(0, 255, (8, 8, 3), dtype=np.uint8)).resize((64, 64), 0).save(out, "PNG")
        files.append(("files", (f"part-{i}.png", out.getvalue(), "image/png")))
    sent = place.api.post(f"{place.base}/models/{MODEL}/inspections/upload", files=files).raise_for_status().json()
    run = f"{place.base}/inspections/{sent['id']}"
    terminal(place.api, run)
    rows = place.api.get(run + "/photos", params=dict(limit=100)).raise_for_status().json()["items"]
    assert len(rows) == n
    for row in rows:
        told = dict(decision="NG", visibleMs=700, revision=row.get("revision"), policyRevision=row.get("policyRevision"))
        sent = place.api.post(f"{run}/photos/{row['id']}/decision", json=told)
        assert sent.is_success, sent.text


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("repaired", [False, True], ids=["by the reading alone", "after the repair"])
@pytest.mark.parametrize("act", [rename, delete], ids=lambda act: act.__name__)
def test_the_evidence_of_before_opens_no_pass_for_the_name(left, monkeypatch, act, repaired):
    """The evidence belongs to the model, its cut-off and the name of the good label, and an act on another label ends none of it."""
    for name, value in PRODUCT.items():
        monkeypatch.setattr(field_evidence, name, value)
    place = left(OLD)
    if not repaired:
        without_repair(monkeypatch)
    reject(place, monkeypatch)
    says(monkeypatch, GOOD)
    assert place.doors() == PASSES  # The evidence is enough for a good part.

    act(place, OLD)

    if act is delete:   # The photos of the label had to go to another one first, and the evaluation speaks for the labels of then.
        assert place.answers() == dict.fromkeys(DOORS, ("REVIEW", "pass_candidate_held"))
        place.assert_changed(MOVED)
    else:
        assert place.doors() == PASSES
    says(monkeypatch, OLD)
    assert place.doors() == REJECTED


@pytest.mark.parametrize("name", [OLD, "FINE"])
def test_the_good_label_does_not_take_the_name_back(left, name):
    place = left(name)
    rename(place, name)

    refused(place.rename(GOOD, OLD))


def asked(state):
    return (state.get("normalRevision", 0), state.get("passRuleRevision", 0), state.get("autoPassException"),
            [row for row in state.get("passCriterionHistory", []) if UPGRADE in row["reason"]])


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("listed", [True, False], ids=["listed", "only on photos"])
@pytest.mark.parametrize("name", [OLD, "FINE"])
def test_a_start_ends_the_name_in_the_list_and_in_the_log(left, monkeypatch, name, listed):
    place = left(name, listed=listed)
    with store.transaction(place.project) as state:
        state["autoPassException"] = dict(enabled=True, reason="예외 신청")
    revision, rule, *_ = asked(state)
    says(monkeypatch, GOOD)
    with monkeypatch.context() as earlier:
        without_repair(earlier)
        sent = place.api.post(f"{place.base}/models/{MODEL}/inspections/upload",
                              files=[("files", ("part.png", place.picture(), "image/png"))]).raise_for_status().json()
        run = f"{place.base}/inspections/{sent['id']}"
        terminal(place.api, run)
    given = lambda: place.api.get(run + "/photos").raise_for_status().json()["items"][0]  # noqa: E731
    assert given()["verdict"] == "OK"

    assert designation.migrate(place.project)

    state = store.read_state(place.project)
    assert state["normal_aliases"] == [] and store.normal_label(state) == GOOD
    assert state["labelRenames"] == [[OLD, GOOD], [None, OLD]] and label_names.earlier_names(state, GOOD) == []
    now, ruled, exception, (told,) = asked(state)
    assert (now, ruled > rule, exception) == (revision + 1, True, None)
    assert f"‘{OLD}’" in told["reason"] and (told["actor"], told["origin"], told["normalLabel"]) == ("server", "upgrade", GOOD)
    assert (given()["verdict"], given()["reasonCode"]) == ("REVIEW", "normal_label_changed")
    assert not designation.migrate(place.project)  # Only once.
    place.move_to_crack(name)  # A label that only photos had is gone with them, and no entry says so.
    assert place.counted_good(GOOD, OLD, name) == {GOOD}


def test_a_start_ends_a_name_that_only_the_log_knows_as_another_labels(left):
    place = left(OLD)
    rename(place, OLD)
    log = store.read_state(place.project)["labelRenames"]

    designation._repaired.pop(designation._catalogue(place.project)[0], None)
    place.api.get(place.base).raise_for_status()  # A project from an archive is opened, and has no start.

    state = store.read_state(place.project)
    assert state["normal_aliases"] == [] and state["labelRenames"] == log == [[OLD, GOOD], [OLD, "흠"]]
    assert label_names.names_of(state, "흠") == ["흠", OLD] and label_names.names_of(state, GOOD) == [GOOD]


def test_a_start_leaves_the_names_of_the_good_label_alone(site):  # noqa: F811
    """Its own earlier names, also in the spelling that a folder of an earlier version gave it."""
    place = site(OLD, SCRATCH, missed=0)
    place.rename(OLD, GOOD).raise_for_status()
    place.rename(GOOD, "Ware").raise_for_status()
    place.rename(SCRATCH, "흠").raise_for_status()
    with store.transaction(place.project) as state:
        for photo in state["photos"].values():
            if photo["label"] == "Ware":
                photo.update(storageFolder=store.photo_folder(photo), label="WARE")
        state["labels"] = ["WARE", "흠", CRACK]
    before = store.read_state(place.project)
    assert before["normal_label"] == "Ware" and store.normal_label(before) == "WARE"

    designation.migrate(place.project)

    state = store.read_state(place.project)
    assert state["normal_aliases"] == [GOOD, OLD] and asked(state) == asked(before)
    assert place.counted_good("WARE", GOOD, OLD, SCRATCH, "흠") == {"WARE", GOOD, OLD}


# ---------------------------------------------------------------- a search in a project whose good label was renamed

@pytest.mark.parametrize("path, body", [("/training/search", dict(maxRuns=2)), ("/training", dict(candidateBudget=2, speed="fast"))],
                         ids=["search", "several candidates"])
def test_a_search_starts_after_the_good_label_was_renamed(server, monkeypatch, path, body):  # noqa: F811
    monkeypatch.setattr(routes, "_getitune_device", lambda *args, **kwargs: "cpu")
    monkeypatch.setattr("backend.api.v2.training_options.available", lambda model: True)
    monkeypatch.setattr(search_jobs, "run", lambda *args, **kwargs: None)
    core, api = server
    pid = create(api)
    imported(api, pid, per_label=16)
    base = f"/api/v2/projects/{pid}"
    api.patch(base, headers=seen(api, base), json=dict(normalLabel="OK")).raise_for_status()
    api.patch(base + "/labels", params=dict(label="OK"), json=dict(name="양품")).raise_for_status()

    sent = api.post(base + path, json=body)

    assert sent.status_code == 202, sent.text
    policy = store.job_entry(project_of(core, pid), sent.json()["id"])["policy"]
    assert (policy["normal_label"], policy["normal_aliases"]) == ("양품", ["OK"])


def test_a_project_page_reads_the_rename_log_once(site, monkeypatch):  # noqa: F811
    place = site(OLD, SCRATCH, missed=0)
    place.rename(OLD, GOOD).raise_for_status()
    calls, read = [], label_names._history

    def counted(log):
        if log:
            calls.append(tuple(map(tuple, log)))
        return read(log)

    monkeypatch.setattr(label_names, "_history", counted)
    for n in (1, 2):
        place.api.get(place.base).raise_for_status()
        assert calls == [((OLD, GOOD),)] * n
