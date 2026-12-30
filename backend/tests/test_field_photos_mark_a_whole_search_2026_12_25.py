"""R247: every candidate of a search is trained with the same photos, so when some of them came from the field, each
candidate has to be compared with the operating model on the fixed field photos before it is designated. An earlier
version set the mark only for the first candidate."""
import hashlib
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from backend.api.v2 import decision_records, designation, field_learning, inspection, model_manifests, routes, store
from backend.api.v2 import training_options
from backend.tests import test_every_candidate_sees_the_region_of_its_search_2026_12_25 as candidates
from backend.tests.test_api_v2 import create, png, server  # noqa: F401
from backend.tests.test_model_identity_after_a_move_2026_12_24 import opened
from backend.tests.test_operating_model import stand_in_weights


def sent_from_the_field(project):
    with store.transaction(project) as state:
        state["fieldCandidates"] = {photo["sha256"]: dict(photoId=pid, events=[], sentAt=1.0)
                                    for pid, photo in state["photos"].items()}


@pytest.mark.parametrize("way", candidates.WAYS)
@pytest.mark.parametrize("task", candidates.TASKS)
def test_every_candidate_carries_the_mark_of_the_first(tmp_path, monkeypatch, task, way):
    """Also when the project no longer names the photos at the start of the second candidate."""
    def settle(project):
        sent_from_the_field(project)

        def scored(*given):
            with store.transaction(project) as state:
                state.pop("fieldCandidates", None)
            return candidates.score(*given)

        monkeypatch.setattr(training_options, "compare", scored)

    found = candidates.searched(tmp_path, monkeypatch, task, way, region=False, settle=settle)
    assert "fieldCandidates" not in store.metadata(found.project)[0]
    assert [entry["usedFieldCandidates"] for _, entry in found.candidates] == [True, True]
    assert all(field_learning.trained_with_field_photos(found.project, entry) for _, entry in found.candidates)


@pytest.mark.parametrize("task", candidates.TASKS)
def test_a_search_without_field_photos_has_no_mark(tmp_path, monkeypatch, task):
    found = candidates.searched(tmp_path, monkeypatch, task, "automatic", region=False)
    assert [entry["usedFieldCandidates"] for _, entry in found.candidates] == [False, False]
    assert not any(field_learning.trained_with_field_photos(found.project, entry) for _, entry in found.candidates)


@pytest.fixture
def earlier(server, monkeypatch):  # noqa: F811
    """A project of an earlier version: an operating model, one fixed field photo, and a search of two candidates."""
    app, api = server
    pid = create(api)
    project = opened(app.state.project_dir.parent, pid)
    root = inspection.home(project) / ("b" * 32)
    root.mkdir(parents=True)
    data = png(99)
    (root / "1").write_bytes(data)
    did = root.name + "-1"
    with inspection.connection(root) as db:
        db.execute("create table photos(id integer primary key,name text,result text,decision text,reviewer text,"
                   "reviewedAt text)")
        db.execute("insert into photos values(1,'held.png',?,'NG','reviewer','2026-01-02')",
                   (json.dumps(dict(verdict="REVIEW")),))
    with decision_records.connection(store.v2_dir(project)) as db:
        decision_records.save(db, dict(decisionId=did, time=datetime.now(timezone.utc).isoformat(), source="run",
                                       name="held.png", photoHash=hashlib.sha256(data).hexdigest()))
    base = f"/api/v2/projects/{pid}"
    with store.transaction(project) as state:
        store.add_job(state, "active", "training", last_state="done",
                      manifestDigest=model_manifests.freeze(project, state, {}))
        state["activeModelId"] = "active"
    assert api.post(base + "/field/holdout", json=dict(decisionIds=[did])).status_code == 200
    with store.transaction(project) as state:
        digest = model_manifests.freeze(project, state, {})
        for model in ("first", "second"):
            store.add_job(state, model, "training", last_state="done", manifestDigest=digest, searchId="search",
                          usedFieldCandidates=False)
        store.add_job(state, "search", "search", last_state="done", manifestDigest=digest,
                      candidates=[dict(jobId=model, state="done", options={}) for model in ("first", "second")])
    monkeypatch.setattr(routes, "_model", lambda *args, **kwargs: {})
    monkeypatch.setattr(routes, "_predict", lambda request, project, model, *args, **kwargs: dict(
        verdict="OK" if model == "active" else "NG"))
    stand_in_weights(project, "second")
    return SimpleNamespace(api=api, base=base, project=project)


def marked(earlier, model="first", **facts):
    with store.edit_job(earlier.project, model) as entry:
        entry.update(facts or dict(usedFieldCandidates=True))


def without(earlier, job):
    with store.transaction(earlier.project) as state:
        state["jobs"].pop(job)


def asked(earlier):
    preview = earlier.api.get(f"{earlier.base}/models/second/designation-preview")
    assert preview.status_code == 200, preview.text
    return preview.json()["fieldComparisonRequired"]


def designate(earlier):
    return earlier.api.put(f"{earlier.base}/models/second/active", json=dict(reason="현장 비교 확인"))


STATES = {
    "no field photos": (lambda earlier: None, False),
    "the first candidate has the mark": (marked, True),
    "the first candidate was deleted, its record holds the mark": (
        lambda earlier: marked(earlier, usedFieldCandidates=True, deletedAt="2026-01-01"), True),
    "the first candidate was deleted, its record holds no mark": (
        lambda earlier: marked(earlier, deletedAt="2026-01-01"), False),
    "the record of the first candidate is gone": (lambda earlier: without(earlier, "first"), True),
    "the record of the search is gone": (lambda earlier: without(earlier, "search"), True),
}


@pytest.mark.parametrize("case", STATES)
def test_the_designation_asks_what_the_search_was_trained_with(earlier, case):
    change, comparison = STATES[case]
    change(earlier)
    assert not store.job_entry(earlier.project, "second")["usedFieldCandidates"]
    assert asked(earlier) is comparison
    answer = designate(earlier)
    if not comparison:
        assert answer.status_code == 200, answer.text
        return
    assert (answer.status_code, answer.json()["code"]) == (409, "field_comparison_required")
    assert store.metadata(earlier.project)[0]["activeModelId"] == "active"
    # The comparison is the one that any model can have, and then the designation goes on.
    compared = earlier.api.post(earlier.base + "/field/compare/second")
    assert compared.status_code == 200, compared.text
    assert not asked(earlier)
    answer = designate(earlier)
    assert answer.status_code == 200 and answer.json()["entry"]["candidateField"], answer.text
    assert not uncompared(earlier)


def test_without_the_fixed_photos_it_cannot_be_designated(earlier):
    marked(earlier)
    for original in (store.v2_dir(earlier.project) / "field-holdout").iterdir():
        original.write_bytes(png(23))
    compared = earlier.api.post(earlier.base + "/field/compare/second")
    assert (compared.status_code, compared.json()["code"]) == (409, "original_changed")
    assert asked(earlier) and designate(earlier).json()["code"] == "field_comparison_required"


def uncompared(earlier, model="second"):
    """What the result page of a model is told."""
    with store.edit_job(earlier.project, model) as entry:
        entry["frozenResults"] = dict(modelId=model, split="test", total=2, correct=2)
    answer = earlier.api.get(f"{earlier.base}/models/{model}/results")
    assert answer.status_code == 200, answer.text
    return answer.json().get("designatedUncompared", False)


def operating(earlier, *designations):
    """An earlier version designated these models one after the other: (model, the one before)."""
    with store.transaction(earlier.project) as state:
        state["activeModelId"] = designations[-1][0]
        state[designation.HISTORY] = [
            dict(id=str(number), at="2026-12-20T00:00:00+00:00", actor="manager", origin="designation", modelId=model,
                 previousModelId=before) for number, (model, before) in enumerate(designations)]


def test_an_operating_model_that_was_not_compared_says_so_and_goes_on(earlier):
    operating(earlier, ("active", None), ("second", "active"))
    assert not uncompared(earlier)
    marked(earlier)
    assert uncompared(earlier) and not uncompared(earlier, "first")
    assert store.metadata(earlier.project)[0]["activeModelId"] == "second"
    # It is measured on the fixed photos beside any other model that is compared with it.
    with store.transaction(earlier.project) as state:
        store.add_job(state, "later", "training", last_state="done",
                      manifestDigest=model_manifests.freeze(earlier.project, state, {}))
    compared = earlier.api.post(earlier.base + "/field/compare/later")
    assert compared.status_code == 200 and set(compared.json()["facts"]) == {"second", "later"}, compared.text
    assert not uncompared(earlier)


@pytest.mark.parametrize("designations, said", [
    ([("second", None)], False),                                              # there was no model to compare it with
    ([("active", None), ("second", "active"), ("second", "second")], True),   # designated again after its files changed
    ([("second", None), ("second", "second")], False),
])
def test_which_designation_says_it(earlier, designations, said):
    marked(earlier)
    operating(earlier, *designations)
    assert uncompared(earlier) is said
