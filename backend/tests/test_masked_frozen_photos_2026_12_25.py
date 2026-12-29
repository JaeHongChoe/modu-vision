"""The frozen photos of a training with a masked region are painted copies, while the manifest names the digests of the
originals. The evaluation of such a model paints the kept original again and compares the pictures."""
import base64
import hashlib
import io
import os

from PIL import Image
import pytest

from backend.api.v2 import inspection_region, model_manifests, region_geometry as geometry, store
from backend.tests.test_api_v2 import png
from backend.tests.test_crosscheck_explain_2026_12_20 import JOB
from backend.tests.test_evaluation_by_the_frozen_photos_2026_12_25 import (  # noqa: F401
    HIDDEN, asked, frozen, opened, place, replaced, without_time)
from backend.tests.test_model_identity_after_a_move_2026_12_24 import moved


def winner(project):
    """The model is the one an automatic training chose: its held-out photos are evaluated afterwards."""
    with store.transaction(project) as state:
        store.add_job(state, "search", "search", automatic=True, selectedModelId=JOB, last_state="done")
        state["jobs"][JOB].update(validationOnly=True, searchId="search")


def original(project, path):
    photos = model_manifests.read(project, store.job_entry(project, JOB)["manifestDigest"])["state"]["photos"].values()
    photo, = (p for p in photos if p["file"] == path.name)
    return model_manifests.object_path(project, photo["sha256"])


def saved(path, change=lambda image: image, **options):
    with Image.open(path) as image:
        picture = change(image.convert("RGB"))
    out = io.BytesIO()
    picture.save(out, "PNG", **options)
    assert out.getvalue() != path.read_bytes()
    replaced(path, out.getvalue())


def one_pixel(image):
    image.putpixel((40, 40), tuple(value ^ 1 for value in image.getpixel((40, 40))))
    return image


def turned(path):
    tag = Image.Exif()
    tag[0x0112] = 3
    saved(path, exif=tag)


# change -> (what is done to the frozen file and its original, what the answer says is not as it was)
CHANGES = {
    "one pixel of the frozen file": (lambda file, kept: saved(file, one_pixel), "photo"),
    "the frozen file missing": (lambda file, kept: file.unlink(), "photo"),
    "the frozen file is the unmasked original": (lambda file, kept: replaced(file, kept.read_bytes()), "photo"),
    "the frozen file turned": (lambda file, kept: turned(file), "photo"),
    "the frozen file in another mode": (lambda file, kept: saved(file, lambda im: im.convert("RGBA")), "photo"),
    "the frozen file in another size": (lambda file, kept: saved(file, lambda im: im.resize((32, 32))), "photo"),
    "the frozen file no picture": (lambda file, kept: replaced(file, b"no picture"), "photo"),
    "the original changed": (lambda file, kept: replaced(kept, png(shade=9)), "original"),
    "the original missing": (lambda file, kept: kept.unlink(), "original"),
}
KINDS = ("the winner of an automatic training", "after a move")


def prepared(place, kind):  # noqa: F811
    root, pid = place(kind if kind == "after a move" else "the same place", inspectionRegion=HIDDEN)
    project = opened(root, pid)
    if kind != "after a move":
        winner(project)
    return root, pid, project, frozen(project)[1]["val"]


@pytest.mark.parametrize("kind", KINDS)
def test_masked_photos_that_are_as_they_were_are_evaluated(place, monkeypatch, kind):  # noqa: F811
    root, pid, project, path = prepared(place, kind)
    with Image.open(path) as image:
        assert image.getpixel((40, 5)) == geometry.FILL != image.getpixel((5, 5))
    answer, stored = asked(root, pid, monkeypatch)
    assert answer.status_code == 200 and stored["total"], answer.text


def test_the_numbers_are_those_of_the_unmoved_server(place, tmp_path, monkeypatch):  # noqa: F811
    root, pid = place("the same place", inspectionRegion=HIDDEN)
    answer, before = asked(root, pid, monkeypatch)
    assert answer.status_code == 200, answer.text
    with store.edit_job(opened(root, pid), JOB) as job:
        del job["evaluation"], job["frozenResults"]
    moved(root, tmp_path / "moved", "today")
    answer, after = asked(tmp_path / "moved", pid, monkeypatch)
    assert answer.status_code == 200 and without_time(after) == without_time(before), answer.text


@pytest.mark.parametrize("change", CHANGES)
@pytest.mark.parametrize("kind", KINDS)
def test_a_masked_photo_that_is_not_as_it_was_is_refused(place, monkeypatch, kind, change):  # noqa: F811
    root, pid, project, path = prepared(place, kind)
    apply, what = CHANGES[change]
    apply(path, original(project, path))
    answer, stored = asked(root, pid, monkeypatch)
    assert answer.status_code == 409 and stored is None, answer.text
    said = answer.json()
    assert said["code"] == "photo_integrity" and said["details"] == dict(evaluationPhoto=path.name, changed=what)
    assert path.name in said["message"]
    assert ("다시 학습하십시오" in said["message"]) == (what == "photo")
    assert ("재색인" in said["message"]) == (what == "original")


def test_the_same_pixels_in_other_bytes_are_the_same_photo(place, monkeypatch):  # noqa: F811
    """The model reads pixels."""
    root, pid, project, path = prepared(place, "after a move")
    saved(path, compress_level=1)
    answer, stored = asked(root, pid, monkeypatch)
    assert answer.status_code == 200 and stored["total"], answer.text


def test_the_region_is_the_one_of_the_manifest(place, monkeypatch):  # noqa: F811
    root, pid, project, _ = prepared(place, "after a move")
    with store.transaction(project) as state:
        state[inspection_region.KEY] = dict(HIDDEN, include=[dict(kind="rect", points=[[.5, 0], [1, 1]])])
    answer, stored = asked(root, pid, monkeypatch)
    assert answer.status_code == 200 and stored["total"], answer.text


def test_a_region_that_cannot_be_read_ends_it(place, monkeypatch):  # noqa: F811
    root, pid, project, _ = prepared(place, "the winner of an automatic training")
    read = model_manifests.read

    def unreadable(*given):
        value = read(*given)
        value["state"][inspection_region.APPLIED] = dict(include=[dict(kind="none")], outside="mask")
        return value

    from backend.api.v2.automatic_training import evaluation_rows
    from backend.api.v2.errors import ApiV2Error
    monkeypatch.setattr(model_manifests, "read", unreadable)
    with pytest.raises(ApiV2Error, match="검사 영역을 읽을 수 없어") as refused:
        evaluation_rows(project, store.job_entry(project, JOB))
    assert refused.value.code == "manifest_integrity"


# A turned JPEG of 24 x 16 pixels.
PHOTO = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/4QAiRXhpZgAATU0AKgAAAAgAAQESAAMAAAABAAYAAAAAAAD/2wBDAAMCAgMCAgMDAwMEAwMEBQgFBQQE"
    "BQoHBwYIDAoMDAsKCwsNDhIQDQ4RDgsLEBYQERMUFRUVDA8XGBYUGBIUFRT/2wBDAQMEBAUEBQkFBQkUDQsNFBQUFBQUFBQUFBQUFBQUFBQU"
    "FBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBT/wAARCAAQABgDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcI"
    "CQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6"
    "Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW"
    "19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAEC"
    "AxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0"
    "dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oA"
    "DAMBAAIRAxEAPwD4h0D4Tbtv7n9K9I0D4Pbtv7j9K+ifDHwm3bP3P6V654Y+D27Z+4/Svz7LMd/attb3PkeF/EPk5ffPmPQPgru2/uP0or7j"
    "074bQaa6R/ZjNPgHYowB9T2orrxWP4ZwNaWHxmJSqR3SjOVn2bjGSv3V7rqf1XlXiFWlhouMtPU//9k=")
SHAPES = dict(include=[dict(kind="polygon", points=[[0, 0], [1, .1], [.8, 1], [.1, .9]])], outside="mask",
              exclude=[dict(kind="rect", points=[[.4, .4], [.6, .6]], handling="mask")])
PINNED = "8903937f74c6568e1d779f75da23db1036072494efac8d341c4eb1b65a48ef37"


def test_the_steps_of_the_masking_are_pinned():
    """If this fails, every frozen photo of an earlier manifest with a masked region is refused: the steps of then have
    to be kept for those manifests, and a new manifest has to say by which steps it was painted."""
    painted = inspection_region.masked_photo(io.BytesIO(PHOTO), SHAPES)
    assert (painted.mode, painted.size) == ("RGB", (16, 24))
    assert hashlib.sha256(painted.tobytes()).hexdigest() == PINNED


def test_the_writer_paints_with_the_same_steps(tmp_path):
    given, written = tmp_path / "a.jpg", tmp_path / "b.jpg"
    given.write_bytes(PHOTO)
    inspection_region.place_photo(given, written, SHAPES)
    with Image.open(written) as image:
        assert hashlib.sha256(image.tobytes()).hexdigest() == PINNED


@pytest.mark.skipif(not os.getenv("MODU_GETITUNE_PYTHON"), reason="isolated product engine required")
def test_an_automatic_training_with_a_masked_region_shows_its_test_photos(tmp_path):
    """The whole way with the engine of the product, as a person starts it."""
    from backend.tests.learnable_photos import imported_learnable
    from backend.tests.test_api_v2 import create, wait
    from backend.tests.test_evaluation_after_a_move_2026_12_25 import mask_the_right_half
    from backend.tests.test_getitune_journey import EVERY_CANDIDATE, live_daemon

    with live_daemon(tmp_path, setup=EVERY_CANDIDATE) as start:
        api, _ = start()
        pid = create(api)
        # With the right half masked, the second candidate sometimes missed every defect
        # at all seven checks on 16 photos per label. Give it more training steps.
        imported_learnable(api, pid, per_label=64)
        mask_the_right_half(api, pid)
        started = api.post(f"/api/v2/projects/{pid}/training", json=dict(candidateBudget=2))
        assert started.status_code == 202, started.text
        # A training from nothing has one setting (scratch_recipe), so without the feature model it is one candidate.
        planned = 2 if api.get(f"/api/v2/projects/{pid}/training/catalogue").json()["default"] == "frozen_resnet18" else 1
        done = wait(api, pid, started.json()["id"], timeout=1200, while_moving=True)
        assert done["state"] == "done" and [row["state"] for row in done["candidates"]] == ["done"] * planned, done
        page = api.get(f"/api/v2/projects/{pid}/models/{done['selectedModelId']}/results")
        assert page.status_code == 200, page.text
        assert page.json()["split"] == "test" and page.json()["total"] and not page.json()["usedForSelection"]
