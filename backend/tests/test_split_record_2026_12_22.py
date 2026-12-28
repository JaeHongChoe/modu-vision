"""A photo keeps the side it had in an earlier training, and the same picture or part never crosses a split.

Every test here states the behaviour from outside: what a project looks like after photos were added, removed,
relabelled or saved again, for each task and for both training paths (one button and advanced)."""
import io
from collections import Counter

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.api.routes_project import _load_project_unfenced
from backend.api.v2 import anomaly, detection, photo_pages, store, training_options
from backend.api.v2.errors import ApiV2Error

TASKS = ("classification", "anomaly", "detection", "segmentation")


def photo(task, index, defect, **extra):
    row = dict(name=f"{index:03}.png", file=f"{index:03}.png", sha256=f"bytes-{index}", pixelSha256=f"pixels-{index}",
               added_at=float(index), split=None, revision=0, label=None)
    if task in ("classification", "anomaly"):
        row["label"] = "defect" if defect else "good"
    else:
        row.update(reviewed=True, boxes=[dict(cls="pit", x=1, y=1, w=4, h=4)] if defect else [],
                   defectPixels={"pit": 16} if defect else {})
    return row


def project_state(task, good=30, bad=30, **extra):
    photos = {f"p{i:03}": photo(task, i, i >= good) for i in range(good + bad)}
    return {**dict(photos=photos, jobs={}, labels=["pit"]), **extra}


def split(task, state):
    """What a one-button training would use now, for the photos that take part."""
    photos = state["photos"]
    if task == "classification":
        store.assign_splits(state)
        return {pid: p["split"] for pid, p in photos.items() if p["label"]}
    if task == "anomaly":
        try:
            from backend.api.v2 import splits
            return anomaly.partitions(photos, splits.record(state))
        except ImportError:
            return anomaly.partitions(photos)
    reviewed = [(pid, p) for pid, p in sorted(photos.items()) if p["reviewed"]]
    assign = getattr(detection, "assign_state", None)
    if assign:
        assign(state, reviewed, masks=task == "segmentation")
    else:
        detection.assign_splits(reviewed, masks=task == "segmentation")
    return {pid: p["split"] for pid, p in reviewed}


def trained(task, state):
    used = split(task, state)
    for pid, side in used.items():
        state["photos"][pid]["split"] = side
    state["frozenTrainingSplits"] = {state["photos"][pid]["sha256"]: side for pid, side in used.items()}
    state["jobs"]["j"] = dict(kind="training", inputReference="r")
    return used


@pytest.mark.parametrize("task", TASKS)
def test_the_default_split_has_a_test_part_from_thirty_photos(task):
    sides = Counter(split(task, project_state(task, 30, 30)).values())
    assert sides["test"] and sides["val"] and sides["train"]
    if task != "anomaly":
        assert sides["train"] == 42 and min(sides["val"], sides["test"]) >= 8
        few = Counter(split(task, project_state(task, 14, 15)).values())
        assert not few["test"] and few["val"] and few["train"] > few["val"]


def test_anomaly_halves_the_defects_between_validation_and_test():
    for bad, val, test in ((59, 30, 29), (60, 30, 30)):
        state = project_state("anomaly", 20, bad)
        sides = split("anomaly", state)
        held = Counter(side for pid, side in sides.items() if state["photos"][pid]["label"] == "defect")
        assert held == dict(val=val, test=test)


@pytest.mark.parametrize("task", ["anomaly", "detection", "segmentation"])
@pytest.mark.parametrize("change", ["add", "remove"])
def test_one_photo_more_or_less_keeps_every_recorded_split(task, change):
    state = project_state(task, 20, 21)
    before = trained(task, state)
    for step in range(6):
        if change == "add":
            pid = f"n{step}"
            state["photos"][pid] = photo(task, 500 + step, defect=step % 2)
        else:
            state["photos"].pop(sorted(state["photos"])[step * 5])
        now = split(task, state)
        assert {pid: now[pid] for pid in before if pid in now} == {pid: s for pid, s in before.items() if pid in now}


@pytest.mark.parametrize("task", ["detection", "segmentation"])
def test_photos_added_after_a_training_without_a_test_part_fill_it(task):
    state = project_state(task, 14, 14)
    before = trained(task, state)
    assert "test" not in before.values()
    state["photos"].update({f"n{i}": photo(task, 500 + i, defect=i % 2) for i in range(12)})
    now = split(task, state)
    assert all(now[pid] == side for pid, side in before.items())
    assert "test" in {now[f"n{i}"] for i in range(1, 12, 2)}


@pytest.mark.parametrize("task", TASKS)
def test_a_photo_removed_and_added_again_takes_its_recorded_split(task):
    state = project_state(task)
    before = trained(task, state)
    away = [pid for pid, side in before.items() if side != "train"]
    for pid in away:
        state["photos"]["z" + pid] = dict(state["photos"].pop(pid), split=None, added_at=999.0)
    # Photos never seen before arrive in the same batch and must not take the places of the returning ones.
    state["photos"].update({f"n{i}": photo(task, 100 + i, i % 2 == 0) for i in range(20)})
    after = split(task, state)
    assert {pid: after["z" + pid] for pid in away} == {pid: before[pid] for pid in away}


@pytest.mark.parametrize("task", TASKS)
def test_equal_pixels_and_one_part_key_stay_in_one_split(task):
    state = project_state(task, 30, 30)
    photos = state["photos"]
    for i in range(0, 60, 6):
        photos[f"p{i:03}"]["pixelSha256"] = photos[f"p{i + 1:03}"]["pixelSha256"] = f"same-{i}"
        photos[f"p{i + 2:03}"]["groupKey"] = photos[f"p{i + 3:03}"]["groupKey"] = f"part-{i}"
    sides = split(task, state)
    for i in range(0, 60, 6):
        assert sides[f"p{i:03}"] == sides[f"p{i + 1:03}"]
        assert sides[f"p{i + 2:03}"] == sides[f"p{i + 3:03}"]


@pytest.mark.parametrize("task", TASKS)
def test_a_new_copy_of_a_recorded_photo_joins_its_side(task):
    state = project_state(task)
    before = trained(task, state)
    for n, side in enumerate(sorted(set(before.values()))):
        pid = next(pid for pid, s in before.items() if s == side)
        copy = dict(state["photos"][pid], sha256=f"saved-again-{n}", split=None, added_at=900.0 + n)
        part = dict(photo(task, 700 + n, defect=copy.get("label") == "defect" or copy.get("boxes")), groupKey=f"g{n}")
        state["photos"][pid]["groupKey"] = f"g{n}"
        state["photos"].update({f"c{n}": copy, f"g{n}": part})
        now = split(task, state)
        assert now[f"c{n}"] == now[f"g{n}"] == side


def test_a_good_photo_that_turns_out_defective_is_never_learned_as_good_nor_used_to_certify():
    state = project_state("anomaly", 30, 30)
    before = trained("anomaly", state)
    pid = next(pid for pid, side in before.items() if side == "train")
    state["photos"][pid]["label"] = "defect"
    assert split("anomaly", state)[pid] == "val"
    assert state["frozenTrainingSplits"][state["photos"][pid]["sha256"]] == "train"


def test_a_persons_own_shares_follow_the_same_record_and_groups():
    state = project_state("detection", 30, 30)
    before = training_options.apply_split(dict(task="detection"), state, [.6, .2, .2], 7)
    state["frozenTrainingSplits"] = {state["photos"][pid]["sha256"]: s for pid, s in before.items()}
    copy = next(pid for pid, s in before.items() if s == "test")
    state["photos"]["c"] = dict(state["photos"][copy], sha256="again", split=None)
    after = training_options.apply_split(dict(task="detection"), state, [.6, .2, .2], 7)
    assert all(after[pid] == side for pid, side in before.items()) and after["c"] == "test"


def new_defects_for(task, recorded, *, whole_project):
    """New defect photos until 30 of them are test photos, for a project whose recorded defects are 75/25/0."""
    from backend.api.v2 import splits

    kept = {f"bytes-{i}": "val" if i % 4 == 0 else "train" for i in range(recorded)}
    for new in range(1, 260):
        first = 0 if whole_project else recorded
        photos = {f"p{i:04}": photo(task, i, True) for i in range(first, recorded + new)}
        if list(splits.assign(task, photos, kept).values()).count("test") >= 30:
            return new


@pytest.mark.parametrize("task", ["classification", "detection", "segmentation"])
def test_new_photos_fill_the_test_part_of_the_whole_project_not_only_a_share_of_the_new_ones(task):
    """The test part is furthest below its share of the whole project, so it is filled first."""
    # Taking only their own share, the new photos of any project would need this many.
    assert new_defects_for(task, 300, whole_project=False) == 198
    # Filling the part furthest below its share of the whole project needs only as many as are missing.
    assert new_defects_for(task, 300, whole_project=True) == 30
    # A project with few recorded defects also has to grow until 15% of all its defects are 30.
    assert new_defects_for(task, 200, whole_project=True) == 43
    assert new_defects_for(task, 100, whole_project=True) == 98


@pytest.mark.parametrize("task", TASKS)
def test_stored_shares_without_a_test_part_end_at_thirty_photos(task):
    from backend.api.v2 import routes, splits

    stored = dict(ratios=[.75, .25, 0], seed=42)
    small = project_state(task, 14, 14, customSplit=dict(stored))
    assert splits.chosen(task, small) == stored
    project = dict(task=task)
    assert "test" not in routes._prepare_split(project, small, None).values()
    # 29 photos keep them, one more ends them, whoever chose them.
    small["photos"]["n0"] = photo(task, 900, True)
    assert splits.chosen(task, small) == stored
    small["photos"]["n1"] = photo(task, 901, True)
    assert splits.chosen(task, small) is None and routes._prepare_split(project, small, None) is None
    # Recorded photos stay; the ones added from then on fill the test part.
    before = {pid: p["split"] for pid, p in small["photos"].items() if p["split"]}
    small["frozenTrainingSplits"] = {small["photos"][pid]["sha256"]: side for pid, side in before.items()}
    small["photos"].update({f"m{i}": photo(task, 950 + i, defect=i % 2) for i in range(12)})
    now = split(task, small)
    assert all(now[pid] == side for pid, side in before.items()) and "test" in now.values()
    # Shares with a test part are untouched.
    own = dict(ratios=[.6, .2, .2], seed=7)
    assert splits.chosen(task, project_state(task, 100, 100, customSplit=own)) == own


@pytest.mark.parametrize("trained_before", [False, True])
def test_typed_shares_without_a_test_part_are_refused_from_thirty_photos(trained_before):
    from backend.api.v2 import routes
    from backend.api.v2.training_settings import Advanced

    typed = Advanced(splitRatios=[.75, .25, 0])
    project = dict(task="detection")
    jobs = dict(j=dict(kind="training", inputReference="r")) if trained_before else {}
    small = project_state("detection", 15, 14, jobs=jobs, customSplit=dict(ratios=[.75, .25, 0], seed=42))
    assert "test" not in routes._prepare_split(project, small, typed).values()
    large = project_state("detection", 15, 15, jobs=jobs, customSplit=dict(ratios=[.75, .25, 0], seed=42))
    with pytest.raises(ApiV2Error) as refused:
        routes._prepare_split(project, large, typed)
    assert refused.value.code == "invalid_training_option" and "시험 비율을 0보다 크게" in refused.value.message


def test_the_photos_a_part_needs_follow_the_shares_in_use():
    from backend.api.v2 import splits

    def needed(count=10, **state):
        return splits.photos_for("detection", project_state("detection", count, 0, **state), "val", 20)
    assert needed() == 134  # 15% of the photos from 30 on
    assert needed(customSplit=dict(ratios=[.5, .25, .25], seed=1)) == 80
    assert needed(customSplit=dict(ratios=[.75, .25, 0], seed=1)) == 134  # those shares end before 80 photos
    assert splits.photos_for("detection", project_state("detection", 10, 0), "val", 5) == 20


# ---------------------------------------------------------------- over HTTP, with real files

def picture(shade, dot, form="PNG"):
    image = Image.new("RGB", (40, 40), (shade, 90, 60))
    image.putpixel((dot % 40, dot // 40), (0, 0, 0))
    data = io.BytesIO()
    image.save(data, form, **(dict(compress_level=1) if form == "PNG" else {}))
    return data.getvalue()


@pytest.fixture(scope="module")
def app_api(tmp_path_factory):
    from backend.main import create_app

    app = create_app(project_dir=str(tmp_path_factory.mktemp("splits") / "projects"))
    app.state.device_preference = "cpu"
    app.state.v2_training_profile = "smoke"
    return app, TestClient(app, headers={"X-Vision-Token": app.state.api_token})


def send(api, pid, files, names=None):
    from backend.tests.test_api_v2 import wait

    response = api.post(f"/api/v2/projects/{pid}/imports", files=[("files", (n.split("/")[-1], d)) for n, d in files],
                        data=dict(relativePaths=["set/" + n for n, _ in files]))
    assert response.status_code == 202, response.text
    assert wait(api, pid, response.json()["id"])["state"] == "done"


def new_project(app_api, task, count=20):
    app, api = app_api
    # These cases exercise import and splitting only. The hosted machine has no anomaly engine.
    with pytest.MonkeyPatch.context() as patch:
        if task == "anomaly":
            patch.setattr("backend.api.v2.task_availability.anomaly_installed", lambda: True)
        created = api.post("/api/v2/projects", json=dict(name=f"{task} {count}", task=task))
    assert created.status_code == 201, created.text
    pid = created.json()["id"]
    good, bad = ("good", "defect") if task == "anomaly" else ("OK", "NG")
    send(api, pid, [(f"{label}/{label}{i}.png", picture(80 + 90 * n, i)) for n, label in enumerate((good, bad))
                    for i in range(count)])
    return api, _load_project_unfenced(next(app.state.project_dir.glob("*-" + pid))), pid


def named(state):
    return {p["name"]: (pid, p) for pid, p in state["photos"].items()}


def record_all(project):
    with store.transaction(project) as state:
        state["frozenTrainingSplits"] = {p["sha256"]: p["split"] for p in state["photos"].values() if p.get("split")}
        return {pid: p["split"] for pid, p in state["photos"].items()}


def relabel(api, pid, photo_id, project, label, **extra):
    revision = store.read_state(project)["photos"][photo_id].get("revision", 0)
    response = api.patch(f"/api/v2/projects/{pid}/photos/{photo_id}", json=dict(label=label, revision=revision, **extra))
    assert response.is_success, response.text
    return response.json()


@pytest.mark.parametrize("task", ["classification", "anomaly"])
def test_a_label_taken_off_and_set_again_keeps_the_recorded_split(app_api, task):
    api, project, pid = new_project(app_api, task, 24)
    before = record_all(project)
    for side in ("train", "val", "test"):
        photo_id = next(p for p, s in before.items() if s == side)
        label = store.read_state(project)["photos"][photo_id]["label"]
        relabel(api, pid, photo_id, project, None)
        assert store.read_state(project)["photos"][photo_id]["split"] is None
        relabel(api, pid, photo_id, project, label)
        assert store.read_state(project)["photos"][photo_id]["split"] == side
    # While the whole test part is unlabelled, a training photo that gets its label back must not fill the gap.
    photos = store.read_state(project)["photos"]
    label = photos[next(p for p, s in before.items() if s == "test")]["label"]
    away = [p for p, s in before.items() if s == "test" and photos[p]["label"] == label]
    back = [next(p for p, s in before.items() if s == "train" and photos[p]["label"] == label), *away]
    for photo_id in back:
        relabel(api, pid, photo_id, project, None)
    for photo_id in back:
        relabel(api, pid, photo_id, project, label)
    after = store.read_state(project)["photos"]
    assert {p: after[p]["split"] for p in before} == before


@pytest.mark.parametrize("task", ["classification", "anomaly"])
def test_an_import_puts_copies_with_their_picture(app_api, task):
    api, project, pid = new_project(app_api, task, 25)
    before = record_all(project)
    label = "defect" if task == "anomaly" else "NG"
    folder = store.read_state(project)["photos"]
    chosen = {}
    for side in ("val", "test"):
        photo_id = next(p for p, s in before.items() if s == side and folder[p]["label"] == label)
        chosen[side] = int(folder[photo_id]["name"][len(label):-4])
    send(api, pid, [(f"{label}/copy-{side}.bmp", picture(170, dot, "BMP")) for side, dot in chosen.items()])
    state = store.read_state(project)
    for side in chosen:
        assert named(state)[f"copy-{side}.bmp"][1]["split"] == side
    assert {p: state["photos"][p]["split"] for p in before} == before
    counted = Counter(p["split"] for p in state["photos"].values())
    shown = api.get(f"/api/v2/projects/{pid}/photos?limit=1").json()["counts"]
    if task == "classification":
        assert {k: shown[k] for k in ("train", "val", "test")} == {k: counted[k] for k in ("train", "val", "test")}


@pytest.mark.parametrize("task", ["classification", "anomaly"])
def test_the_part_key_guard_is_the_same_in_both_request_shapes(app_api, task, monkeypatch):
    from backend.api.v2 import routes

    api, project, pid = new_project(app_api, task, 6)
    photo_id, saved = next(iter(store.read_state(project)["photos"].items()))
    path = f"/api/v2/projects/{pid}/photos/{photo_id}"
    revision = saved.get("revision", 0)
    shapes = (dict(groupKey="part-1", revision=revision), dict(groupKey="part-1", revision=revision, label=saved["label"]))
    for shape in shapes:
        stale = api.patch(path, json=dict(shape, revision=revision + 5))
        assert stale.status_code == 409 and "groupKey" not in store.read_state(project)["photos"][photo_id], stale.text

    def busy(*args, **kwargs):
        raise ApiV2Error(409, "training_running", "학습이 진행 중입니다.")

    with monkeypatch.context() as patched:
        patched.setattr(routes, "_refuse_while_busy", busy)
        assert [api.patch(path, json=shape).status_code for shape in shapes] == [409, 409]

    def claimed(*args, **kwargs):
        raise ApiV2Error(409, "claimed", "다른 사람이 검토 중입니다.")

    with monkeypatch.context() as patched:
        patched.setattr("backend.api.v2.access.check_photo_claim", claimed)
        assert [api.patch(path, json=shape).json()["code"] for shape in shapes] == ["claimed", "claimed"]
    for shape in shapes:
        revision = store.read_state(project)["photos"][photo_id].get("revision", 0)
        response = api.patch(path, json=dict(shape, revision=revision))
        assert response.is_success, response.text
        assert store.read_state(project)["photos"][photo_id]["groupKey"] == "part-1"


def test_one_part_key_in_classification_moves_the_unused_photo_to_the_used_side(app_api):
    api, project, pid = new_project(app_api, "classification", 20)
    before = record_all(project)
    send(api, pid, [(f"NG/later{i}.png", picture(170, 200 + i)) for i in range(8)])
    held = next(p for p, s in before.items() if s == "test" and store.read_state(project)["photos"][p]["label"] == "NG")
    api.patch(f"/api/v2/projects/{pid}/photos/{held}", json=dict(groupKey="shaft-1")).raise_for_status()
    for i in range(8):
        later = named(store.read_state(project))[f"later{i}.png"][0]
        api.patch(f"/api/v2/projects/{pid}/photos/{later}", json=dict(groupKey="shaft-1")).raise_for_status()
        assert store.read_state(project)["photos"][later]["split"] == "test"


def start(api, pid, **body):
    from backend.tests.test_api_v2 import wait

    response = api.post(f"/api/v2/projects/{pid}/training", json=dict(speed="fast", **body))
    if not response.is_success:
        return response.json()
    return wait(api, pid, response.json()["id"], until=("done", "failed", "stopped"), timeout=240)


def test_the_one_button_training_never_replaces_a_record_and_refuses_a_state_that_disagrees(app_api):
    api, project, pid = new_project(app_api, "classification", 10)
    before = record_all(project)
    record = dict(store.read_state(project)["frozenTrainingSplits"])
    photo_id = next(p for p, s in before.items() if s == "val")
    with store.transaction(project) as state:
        state["photos"][photo_id]["split"] = "train"
    refused = start(api, pid)
    assert refused.get("code") == "split_record_changed", refused
    text = refused.get("message") or refused.get("error")
    assert store.read_state(project)["photos"][photo_id]["name"] in text and "다시 지정하면" in text
    assert store.read_state(project)["frozenTrainingSplits"] == record
    # Following the sentence works.
    label = store.read_state(project)["photos"][photo_id]["label"]
    relabel(api, pid, photo_id, project, None)
    relabel(api, pid, photo_id, project, label)
    assert store.read_state(project)["photos"][photo_id]["split"] == "val"


def test_the_one_button_training_names_a_part_that_earlier_trainings_put_on_two_sides(app_api):
    api, project, pid = new_project(app_api, "classification", 10)
    before = record_all(project)
    pair = [next(p for p, s in before.items() if s == side) for side in ("train", "val")]
    for photo_id in pair:
        api.patch(f"/api/v2/projects/{pid}/photos/{photo_id}", json=dict(groupKey="one-part")).raise_for_status()
    refused = start(api, pid)
    assert refused.get("code") == "split_group_divided", refused
    assert "중복 사진 화면에서" in (refused.get("message") or refused.get("error"))
