"""What the third review of the maps asked for, beside the reviewer's own cases: a map belongs to one content and to
the files that gave the answer; an export has one frame; notes never push out the records of management."""
import io
import json
from types import SimpleNamespace
import zipfile

from PIL import Image
import pytest

from backend.api.routes_project import _load_project_unfenced
from backend.api.v2 import explanation_access, image_cache, label_export, store
from backend.engine import model_files
from backend.tests.test_api_v2 import create, png, server, wait  # noqa: F401
from backend.tests.test_crosscheck_explain_2026_12_20 import JOB, PID, inspected, saved_result

OTHER = "0" * 64


@pytest.fixture(autouse=True)
def local_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(image_cache, "THUMBNAIL_CACHE_DIR", tmp_path / "maps")


# ---------------------------------------------------------------- one content per picture

def test_every_picture_of_an_inspected_photo_names_and_keeps_its_content(server, monkeypatch):  # noqa: F811
    _, _, root, url = inspected(*server, monkeypatch)
    api, photo = server[1], url.removesuffix("/explanation")
    content = api.get(url).json()["photoContent"]
    assert content == image_cache.content_id(root / "1") == api.get(photo + "/view").json()["photoContent"]
    for address in (url + ".png", photo + "/view/base.jpg", photo + "/pixels/0/0.png"):
        free, named = api.get(address), api.get(address, params={"content": content})
        assert free.is_success and named.is_success, address
        assert free.headers["X-Photo-Content"] == named.headers["X-Photo-Content"] == content
        assert "max-age" not in free.headers["Cache-Control"], "an address without the content may show another photo later"
        refused = api.get(address, params={"content": OTHER})
        assert (refused.status_code, refused.json()["code"]) == (409, "photo_changed")
        assert api.get(address, params={"content": "../x"}).status_code == 422


def test_a_result_map_is_refused_for_a_photo_of_other_content(server, monkeypatch):  # noqa: F811
    _, _, path, _, url = saved_result(*server, monkeypatch, "rotation")
    api = server[1]
    content = api.get(url).json()["photoContent"]
    assert content == store.sha256_file(path)
    assert api.get(url + "/map.png", params={"content": content}).headers["X-Photo-Content"] == content
    assert api.get(url + "/map.png", params={"content": OTHER}).json()["code"] == "photo_changed"


# ---------------------------------------------------------------- the files that gave the answer

@pytest.mark.parametrize("said,reason", [("same", None), ("other", "answer_changed"), ("partial", "unrecorded")])
def test_only_a_complete_evaluation_with_the_same_answer_opens_an_unrecorded_one(server, monkeypatch, said, reason):  # noqa: F811
    project, model, _, answer, url = saved_result(*server, monkeypatch, "rotation")
    with store.edit_job(project, JOB) as job:
        del job["evaluation"]["modelFiles"]
    before = server[1].get(url).json()
    assert not before["available"] and before["reasonCode"] == "unrecorded" and "다시 평가하면" in before["reason"]
    with store.edit_job(project, JOB) as job:
        job["evaluations"] = [dict(
            manifestDigest=job["manifestDigest"], readUpright=True, partial=said == "partial",
            modelFiles=model_files.fingerprint(model.root),
            metrics=dict(photos=[dict(photoId=PID, prediction="another" if said == "other" else answer)]))]
    after = server[1].get(url).json()
    assert (after["available"], after["reasonCode"]) == (reason is None, reason)


# ---------------------------------------------------------------- notes and the records of management

def test_notes_have_a_limit_of_their_own_and_one_line_for_one_photo(monkeypatch):
    monkeypatch.setattr(explanation_access, "NOTE_LIMIT", 5)
    request = SimpleNamespace(state=SimpleNamespace(user=dict(id="u1", username="member")), headers={}, client=None)
    management = [dict(at="2026-12-01T00:00:00", event="role_changed")]
    state = dict(accessHistory=list(management))
    for number in range(8):
        for _ in range(3):
            explanation_access._note(state, request, f"{number:064x}", dict(model="m"))
    assert state["accessHistory"] == management
    lines = explanation_access.noted(state)
    assert len(lines) == 5 and {line["times"] for line in lines} == {3}
    assert all("picture" not in line for line in lines)


# ---------------------------------------------------------------- one frame in an export

def turned_photo():
    exif = Image.Exif()
    exif[274] = 6
    out = io.BytesIO()
    Image.new("RGB", (64, 48), (90, 90, 90)).save(out, "JPEG", exif=exif)
    return out.getvalue()


@pytest.mark.parametrize("format", ["coco", "yolo", "labelme"])
def test_an_export_that_names_the_originals_leaves_out_turned_photos_and_says_so(server, format):  # noqa: F811
    api = server[1]
    project = create(api, "내보내기 " + format, "detection")
    root = f"/api/v2/projects/{project}"
    job = api.post(root + "/imports", data={"relativePaths": ["plain.png", "turned.jpg"]},
                   files=[("files", ("plain.png", png(), "image/png")), ("files", ("turned.jpg", turned_photo(), "image/jpeg"))])
    job.raise_for_status()
    assert wait(api, project, job.json()["id"])["state"] == "done"
    folder, = server[0].state.project_dir.glob(f"*-{project}")
    with store.transaction(_load_project_unfenced(folder)) as state:
        assert len(state["photos"]) == 2
        for photo in state["photos"].values():
            photo.update(boxes=[dict(id="b", cls="흠집", x=4, y=4, w=12, h=12)], reviewed=True)
    answer = api.get(root + f"/label-exports/{format}")
    answer.raise_for_status()
    assert answer.headers["X-Photos-Left-Out"] == "1"
    with zipfile.ZipFile(io.BytesIO(answer.content)) as bundle:
        assert [row["originalName"].split("/")[-1] for row in json.loads(bundle.read("photos.json"))] == ["plain.png"]
        note = bundle.read(label_export.LEFT_OUT).decode()
    assert note.startswith(label_export.left_out_sentence(1)) and "turned.jpg" in note
