"""A picture or part learned before cannot count as an independent test."""
import io

import pytest
from PIL import Image, ImageOps

from backend.api.routes_project import _load_project_unfenced
from backend.api.v2 import (
    duplicate_labels, missed_evidence, model_manifests, pass_line, photo_pages, routes, splits, store, training_options,
)
from backend.api.v2.errors import ApiV2Error
from backend.api.v2.training_settings import Advanced
from backend.tests.test_api_v2 import create, photos, server, wait  # noqa: F401
from backend.tests.test_pass_line_2026_12_23 import held
from backend.tests.test_split_record_2026_12_22 import TASKS, photo, project_state, split, trained

CUSTOM = dict(ratios=[.5, .2, .3], seed=7)


def catalogue(server, task):
    app, api = server
    pid = create(api, task, task)
    return _load_project_unfenced(next(app.state.project_dir.glob("*-" + pid)))


def pair(project, *, both=True):
    """One camera file with its old pixel hash and the PNG a user saves after turning it."""
    image = Image.new("RGB", (31, 24), "red")
    image.putpixel((0, 1), (20, 50, 90))
    exif = Image.Exif()
    exif[274] = 6
    raw, upright = io.BytesIO(), io.BytesIO()
    image.save(raw, "JPEG", exif=exif)
    with Image.open(io.BytesIO(raw.getvalue())) as opened:
        ImageOps.exif_transpose(opened).save(upright, "PNG")
        old = duplicate_labels.pixel_digest(Image.frombytes("RGB", opened.size, opened.tobytes()))
        new = duplicate_labels.pixel_digest(opened)
    assert old != new
    directory = store.photos_dir(project) / "defect"
    directory.mkdir(parents=True, exist_ok=True)
    with store.transaction(project) as state:
        for i, (name, data, pixels) in enumerate([("a.jpg", raw.getvalue(), old), ("b.png", upright.getvalue(), new)]):
            if i and not both:
                break
            (directory / name).write_bytes(data)
            state["photos"][f"p_{i}"] = dict(file=name, name=name, label="defect", added_at=i,
                                              sha256=model_manifests.digest_bytes(data), pixelSha256=pixels)
    duplicate_labels.fill_pixel_hashes(project)
    state = store.read_state(project)
    first = state["photos"]["p_0"]
    assert first["pixelSha256"] == old and state["uprightPixels"]["hashes"][first["sha256"]] == new
    return upright.getvalue()


def test_a_legacy_pair_keeps_the_training_side(server):  # noqa: F811
    project = catalogue(server, "classification")
    pair(project)
    state = store.read_state(project)
    a, b = state["photos"].values()
    a["split"], b["split"] = "train", "test"
    state["frozenTrainingSplits"] = {a["sha256"]: "train"}
    store.assign_splits(state)
    assert b["split"] == a["split"] == "train"


def test_anomaly_index_joins_the_parts_during_the_background_pass(server):  # noqa: F811
    project = catalogue(server, "anomaly")
    pair(project)
    with photo_pages.connection(project) as db:
        assert db.execute("SELECT count(distinct gid) FROM parts").fetchone()[0] == 1


def test_import_after_training_shows_the_copy_on_the_duplicate_page(server):  # noqa: F811
    _, api = server
    project = catalogue(server, "classification")
    data = pair(project, both=False)
    with store.transaction(project) as state:
        a = state["photos"]["p_0"]
        a["split"] = "test"
        state["frozenTrainingSplits"] = {a["sha256"]: "test"}
    pid = project["id"]
    response = api.post(f"/api/v2/projects/{pid}/imports", files=[("files", ("b.png", data, "image/png"))],
                        data={"relativePaths": ["defect/b.png"], "label": "defect"})
    assert response.status_code == 202, response.text
    assert wait(api, pid, response.json()["id"])["state"] == "done"
    page = photos(api, pid, duplicate=True)
    assert [(row["name"], row["split"], row["duplicateOf"]) for row in page["items"]] == [("b.png", "test", "p_0")]
    assert page["duplicateCount"] == 1


def test_an_old_division_across_two_sides_is_refused(server):  # noqa: F811
    project = catalogue(server, "classification")
    pair(project)
    state = store.read_state(project)
    state["frozenTrainingSplits"] = {p["sha256"]: s for p, s in zip(state["photos"].values(), ("train", "test"))}
    with pytest.raises(ApiV2Error) as refused:
        routes._prepare_split(project, state, None)
    assert refused.value.code == "split_group_divided"


def test_miss_can_be_found_from_either_file(server):  # noqa: F811
    project = catalogue(server, "classification")
    pair(project)
    state = store.read_state(project)
    a, b = state["photos"].values()
    for first, other in [(a, b), (b, a)]:
        record = missed_evidence.load(project, state, stored=True)
        record.add(dict(kind="missed", photo="removed", sha256=first["sha256"], pixels=first["pixelSha256"]))
        assert record.of("returned", other) is not None


def parent_chain(monkeypatch):
    state = project_state("classification", 20, 20)
    used = trained("classification", state)
    # A previously unseen test file is replaced by a re-encoding of a deleted training photo.
    test, second = [pid for pid, side in used.items() if side == "test"][:2]
    rows = state["photos"]
    old = dict(rows[test], sha256="old", split="train")
    older = dict(rows[second], sha256="older", split="val", pixelSha256="other", groupKey="shared")
    rows[second]["groupKey"] = "shared"
    for pid in (test, second):
        state["frozenTrainingSplits"].pop(rows[pid]["sha256"])
    state["jobs"] = {name: dict(kind="training", inputReference="ref", manifestDigest=name)
                     for name in ("job_a", "job_b")}
    manifests = dict(job_a=dict(state=dict(photos=dict(a=older))),
                     job_b=dict(state=dict(photos=dict(b=old)), inheritedInputs=dict(modelId="job_a", known=True)))
    monkeypatch.setattr(model_manifests, "read", lambda project, digest: manifests[digest])
    return state, test, second


@pytest.mark.parametrize("ancestor", [False, True])
def test_start_from_model_reserves_reencoded_pixels_and_earlier_parts(monkeypatch, ancestor):
    state, current, older = parent_chain(monkeypatch)
    routes._prepare_split(dict(task="classification"), state, Advanced(warmStart="job_b"))
    store.assign_splits(state)
    pid, expected = (older, "val") if ancestor else (current, "train")
    assert state["photos"][pid]["split"] == expected


@pytest.mark.parametrize("conflict", [True, False])
def test_start_from_model_names_the_photo_when_reserving_it_is_impossible(monkeypatch, conflict):
    state, current, _ = parent_chain(monkeypatch)
    if conflict:
        state["photos"][current]["groupKey"] = "shared"
    else:
        state["photos"] = {current: state["photos"][current]}
    with pytest.raises(ApiV2Error) as refused:
        routes._prepare_split(dict(task="classification"), state, Advanced(warmStart="job_b"))
    assert state["photos"][current]["name"] in str(refused.value)


def test_three_labels_have_one_explanation_even_for_the_fast_default(monkeypatch):
    monkeypatch.setattr(training_options, "frozen_available", lambda: True)
    labels = ["OK", "NG", "scratch"]
    state = project_state("classification", 20, 20, labels=labels, normal_label="OK", explicit_roles=True)
    for i, row in enumerate(state["photos"].values()):
        row["label"] = labels[i % 3]
    assert pass_line.default_model(state) == pass_line.FROZEN
    notices = pass_line.before_default(state)
    assert not notices.get("comparisonPassLineNotice")
    assert notices["passLineNotice"] == pass_line.before_training(state, pass_line.FROZEN)
    assert "이름표가 3개 이상이어서" in notices["passLineNotice"]
    line = held(pass_line.FROZEN, labels)["passLine"]
    assert line["advice"] == notices["passLineNotice"] and not line["retrain"]
    for model in (*training_options.MODELS["classification"], *training_options.PATCH_MODELS):
        assert pass_line.before_training(state, model) == line["advice"]
        assert pass_line.after_training(dict(recipe=model), 3) == line


@pytest.mark.parametrize("task", TASKS)
def test_personal_shares_guide_each_catalogue_writer(task):
    state = project_state(task, 20, 20, customSplit=CUSTOM, normal_label="good", explicit_roles=True)
    first = training_options.apply_split(dict(task=task), state, **CUSTOM)
    state["frozenTrainingSplits"] = {state["photos"][pid]["sha256"]: side for pid, side in first.items()}
    state["photos"].update({f"x{i}": photo(task, i, True) for i in range(40, 60)})
    outlook = splits.held_out_outlook(task, state)
    if task == "anomaly":
        routes._assign(dict(task=task), state)
    else:
        split(task, state)
    assert sum(p.get("split") == "test" for pid, p in state["photos"].items()
               if pid.startswith("x") or int(pid[1:]) >= 20) == outlook.now.testDefects


@pytest.mark.parametrize("task", ["anomaly", "classification"])
def test_append_uses_the_saved_seed_and_shares(server, task):  # noqa: F811
    project = catalogue(server, task)
    state = project_state(task, 20, 20, customSplit=CUSTOM)
    with photo_pages.connection(project) as db:
        meta, counts = photo_pages.metadata(db)
        photo_pages.append(db, project, dict(meta, **state), counts)
    actual = store.read_state(project)
    expected = splits.assign(task, state["photos"], {}, **CUSTOM)
    assert {pid: p["split"] for pid, p in actual["photos"].items()} == expected
    # A second batch can interleave with the first in the seeded order. Check ids, not just totals.
    more = {f"x{i}": photo(task, i, True) for i in range(40, 60)}
    with photo_pages.connection(project) as db:
        meta, counts = photo_pages.metadata(db)
        photo_pages.append(db, project, dict(meta, photos=more, jobs={}), counts)
    actual = store.read_state(project)
    expected = splits.assign(task, {**state["photos"], **more}, {}, **CUSTOM)
    assert {pid: p["split"] for pid, p in actual["photos"].items()} == expected


def test_29_anomaly_photos_show_the_shares_of_the_counted_photos():
    state = project_state("anomaly", 15, 14)
    now = splits.held_out_outlook("anomaly", state).now
    sides = list(split("anomaly", state).values())
    assert now.testDefects == 7
    assert now.ratios == pytest.approx([sides.count(side) / 29 for side in splits.SPLITS])


def test_catalogue_follows_bytes_then_pixels_to_the_first_photo_even_without_the_index(server):  # noqa: F811
    from backend.tests.test_api_v2 import png
    from backend.tests.test_api_v2_photo_duplicates import plan

    _, api = server
    project = catalogue(server, "classification")
    folder = store.photos_dir(project) / "defect"
    folder.mkdir(parents=True, exist_ok=True)
    original = png(dot=2)
    with Image.open(io.BytesIO(original)) as opened:
        pixels = duplicate_labels.pixel_digest(opened)
    a, b, c = ["p_" + letter * 32 for letter in "abc"]
    with store.transaction(project) as state:
        for i, letter in enumerate("cba"):
            data = original if letter == "c" else original + b"copy"
            name = letter + ".png"
            (folder / name).write_bytes(data)
            state["photos"]["p_" + letter * 32] = dict(
                file=name, name=name, revision=0, label="defect", added_at=i, sha256=model_manifests.digest_bytes(data),
                pixelSha256=None if letter == "a" else pixels)
    with photo_pages.connection(project) as db:
        db.execute("DROP INDEX IF EXISTS photo_pixels")
    pid = project["id"]
    # Only A is on this page. B shares its file, and C is an older, differently saved copy of B.
    last = photos(api, pid, limit=1, cursor="2")["items"]
    assert [(p["id"], p["duplicateOf"]) for p in last] == [(a, c)]
    with photo_pages.connection(project) as db:
        assert db.execute("SELECT 1 FROM sqlite_master WHERE name='photo_pixels'").fetchone()
    copies = photos(api, pid, duplicate=True)["items"]
    assert [(p["id"], p["duplicateOf"]) for p in copies] == [(b, c), (a, c)]
    assert [p["id"] for p in photos(api, pid, duplicate=False)["items"]] == [c]
    api.post(f"/api/v2/projects/{pid}/photos/delete", json=plan(copies)).raise_for_status()
    assert [p["id"] for p in photos(api, pid)["items"]] == [c]
