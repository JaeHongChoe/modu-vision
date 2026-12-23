"""Labels out of the product and back in: every mark at its place, on its photo, and nobody's work but the author's."""
import io
import json
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from backend.api.v2 import store
from backend.team_server import make_app
from backend.tests.folder_admin import admin_client
from backend.tests.test_api_v2 import create, png, server  # noqa: F401
from backend.tests.test_api_v2_label_exchange import upload
from backend.tests.test_team_server import ORIGIN, PASSWORD, login

A, B, C = "라인 1/불량 사진 1.png", "라인 1/확인 2.png", "라인 2/안 본 사진 3.png"
BOXES = [dict(cls="긁힘 큰 것", x=4, y=5, w=20, h=11), dict(cls="찍힘", x=30.25, y=31.5, w=7.125, h=9)]


def add_photos(api, project, entries):
    answer = api.post(f"/api/v2/projects/{project}/imports",
                      files=[("files", (name.rsplit("/", 1)[-1], data)) for name, data in entries],
                      data={"relativePaths": [name for name, _ in entries]})
    assert answer.status_code == 202, answer.text


def items(api, project):
    return {p["name"].rsplit("/", 1)[-1]: p for p in api.get(f"/api/v2/projects/{project}/photos?limit=500").json()["items"]}


def record(core, project):
    root, = Path(core.state.project_dir).glob(f"*{project}")
    metadata = json.loads((root / "project.json").read_text(encoding="utf-8"))
    return dict(id=project, task=metadata["task"], project_dir=str(root), models_dir=str(root / "models"))


def saved(core, project):
    """The stored records by photo name: what the pages of a person's work read."""
    return {p["name"].rsplit("/", 1)[-1]: p for p in store.read_state(record(core, project))["photos"].values()}


def exported(api, project, format):
    answer = api.get(f"/api/v2/projects/{project}/label-exports/{format}")
    assert answer.status_code == 200, answer.text
    with zipfile.ZipFile(io.BytesIO(answer.content)) as archive:
        return [(name, archive.read(name)) for name in archive.namelist()]


def preview(api, project, entries, **options):
    answer = upload(api, project, entries, **options)
    assert answer.status_code == 200, answer.text
    return answer.json()["preview"]


def apply(api, project, options, report):
    return api.post(f"/api/v2/projects/{project}/label-imports/apply",
                    json=dict(options, previewToken=report["previewToken"]))


def bring_in(api, project, entries, **options):
    report = preview(api, project, entries, **options)
    done = apply(api, project, options, report)
    assert done.status_code == 200, done.text
    return report, done.json()["job"]


def draw(api, project, photo, boxes, reviewed=True):
    for name in {box["cls"] for box in boxes}:
        added = api.post(f"/api/v2/projects/{project}/labels", json={"name": name})
        assert added.status_code == 201 or added.json()["code"] == "label_exists", added.text
    answer = api.put(f"/api/v2/projects/{project}/photos/{photo['id']}/annotation",
                     json=dict(revision=photo["revision"], reviewed=reviewed,
                               boxes=[dict(id=f"b{i}", **box) for i, box in enumerate(boxes)]))
    assert answer.status_code == 200, answer.text


def places(boxes):
    return sorted((b["cls"], *(round(b[k], 6) for k in ("x", "y", "w", "h"))) for b in boxes)


def coco(marks, names=("긁힘",), size=(64, 64)):
    """``marks``: {file name: [(class index, [x, y, w, h])]}; an empty list is a record without a mark."""
    files = list(marks)
    return "labels.json", json.dumps({
        "images": [dict(id=i, file_name=name, width=size[0], height=size[1]) for i, name in enumerate(files)],
        "categories": [dict(id=i, name=name) for i, name in enumerate(names)],
        "annotations": [dict(id=n, image_id=i, category_id=cls, bbox=box) for n, (i, cls, box) in enumerate(
            (i, cls, box) for i, name in enumerate(files) for cls, box in marks[name])],
    }, ensure_ascii=False).encode()


@pytest.fixture(scope="module")
def team(tmp_path_factory):
    root = tmp_path_factory.mktemp("team")
    (root / "dist/assets").mkdir(parents=True)
    (root / "dist/index.html").write_text("frontend", encoding="utf-8")
    app = make_app(root, root / "dist", ORIGIN)
    app.state.accounts.bootstrap("admin", PASSWORD)
    for name in ("labeller-a", "importer"):
        app.state.accounts.create_user(name, PASSWORD)
    core = app.state.core if hasattr(app.state, "core") else app.core

    def browser(name):
        client = TestClient(app, base_url=ORIGIN)
        client.headers.update(login(client, name))
        return client
    return core, browser


def team_project(browser, name, task="detection"):
    answer = browser.post("/api/v2/projects", json=dict(name=name, task=task, teamDefaultRole="team"))
    assert answer.status_code == 201, answer.text
    return answer.json()["id"]


@pytest.fixture(scope="module")
def labelled(team):
    """Boxes by two people, a photo confirmed without a defect, and a photo nobody opened."""
    core, browser = team
    person = browser("labeller-a")
    project = team_project(person, "원래 프로젝트")
    originals = [(A, png(dot=1)), (B, png(dot=2)), (C, png(dot=3))]
    add_photos(person, project, originals)
    listed = items(person, project)
    draw(person, project, listed["불량 사진 1.png"], BOXES)
    draw(person, project, listed["확인 2.png"], [])
    with store.transaction(record(core, project)) as state:
        # The second person has no account here any more.
        photo = next(p for p in state["photos"].values() if p["name"].endswith("불량 사진 1.png"))
        for box, author in zip(photo["boxes"], ("labeller-a", "left-long-ago")):
            box.update(createdBy=author, createdAt="2026-12-01T09:00:00+00:00")
    return person, project, originals


# ------------------------------------------------------------ (a) an export and the original photos, into a new project

@pytest.mark.parametrize("format", ["coco", "yolo"])
@pytest.mark.parametrize("reviewed", [True, False])
def test_round_trip_restores_places_authors_and_confirmed_empty_photos(team, labelled, format, reviewed):
    core, browser = team
    person, source, originals = labelled
    importer = browser("importer")
    project = team_project(importer, f"새 프로젝트 {format} {reviewed}")
    entries = [*originals, *exported(person, source, format)]
    report, job = bring_in(importer, project, entries, format=format, reviewed=reviewed)
    assert report["pairedBy"] == {"originalName": 3} and report["unmatchedFiles"] == []
    assert (report["photos"], report["matchedPhotos"], report["newPhotos"]) == (3, 3, 3)
    assert (report["photosWithoutMarks"], report["confirmedEmpty"], report["emptyRecords"]) == (2, [B], [C])
    assert report["authorsKept"] == 1 and job["import"]["added"] == 3
    photos = saved(core, project)
    marked, empty, unopened = (photos[Path(name).name] for name in (A, B, C))
    assert places(marked["boxes"]) == places(BOXES)
    assert not empty["boxes"] and not unopened["boxes"]
    assert [p["reviewed"] for p in (marked, empty, unopened)] == [reviewed, reviewed, False]
    authors = {}
    for box in marked["boxes"]:
        assert (box["origin"], box["importedBy"], box["importId"]) == ("import", "importer", job["id"])
        assert box["importedAt"]
        authors[box["cls"]] = box.get("createdBy")
    assert authors == {"긁힘 큰 것": "labeller-a", "찍힘": None}
    for photo in photos.values():
        assert (photo["importOrigin"]["by"], photo["importOrigin"]["receipt"]) == ("importer", job["id"])
        assert not photo.get("reviewedAt"), "an import is no confirmation at a time"
    assert marked["importOrigin"]["sourceReviewer"] == empty["importOrigin"]["sourceReviewer"] == "labeller-a"
    # The list of people who confirmed photos does not count the person who imported.
    base = f"/api/v2/projects/{project}"
    facets = importer.get(base + "/photo-facets").json()["reviewers"]
    assert facets == ([dict(value="import:", name="가져온 이름표", count=2)] if reviewed else [])

    def found(reviewer):
        answer = importer.post(base + "/photo-search", json=dict(filter=dict(reviewer=reviewer), limit=100, withIds=True))
        assert answer.status_code == 200, answer.text
        return len(answer.json()["ids"])
    assert found("importer") == 0 and found("import:") == (2 if reviewed else 0)


def test_a_confirmation_by_hand_after_an_import_counts_for_the_person(team, labelled):
    core, browser = team
    person, source, originals = labelled
    importer = browser("importer")
    project = team_project(importer, "가져온 뒤 확인")
    bring_in(importer, project, [*originals, *exported(person, source, "coco")], format="coco", reviewed=True)
    photo = items(importer, project)["확인 2.png"]
    draw(importer, project, photo, [])
    facets = importer.get(f"/api/v2/projects/{project}/photo-facets").json()["reviewers"]
    assert {(row["value"], row["count"]) for row in facets} == {("importer", 1), ("import:", 1)}


def test_an_unopened_photo_and_another_tools_photo_without_marks_stay_unconfirmed(server):  # noqa: F811
    app, api = server
    project = create(api, "다른 도구의 빈 사진", "detection")
    entries = [("a.png", png(dot=11)), ("b.png", png(dot=12)), coco({"a.png": [(0, [1, 2, 3, 4])], "b.png": []})]
    report, _ = bring_in(api, project, entries, format="coco", reviewed=True)
    assert (report["photosWithoutMarks"], report["confirmedEmpty"], report["emptyRecords"]) == (1, [], ["b.png"])
    photos = saved(app, project)
    assert photos["a.png"]["reviewed"] and not photos["b.png"]["reviewed"]


def test_a_photo_changed_since_the_export_takes_no_label(server):  # noqa: F811
    app, api = server
    source, target = create(api, "바뀌기 전", "detection"), create(api, "바뀐 뒤", "detection")
    add_photos(api, source, [("부품 1.png", png(dot=21)), ("부품 2.png", png(dot=22))])
    for photo in items(api, source).values():
        draw(api, source, photo, BOXES)
    files = exported(api, source, "coco")
    # The first photo has other content under its old name; the two names of the others are exchanged.
    report, _ = bring_in(api, target, [("부품 1.png", png(dot=23)), ("부품 2.png", png(dot=22)), *files],
                         format="coco", reviewed=True)
    assert report["changedPhotos"] == ["부품 1.png"] and report["matchedPhotos"] == 1
    photos = saved(app, target)
    assert not photos["부품 1.png"]["boxes"] and places(photos["부품 2.png"]["boxes"]) == places(BOXES)


def test_exchanged_names_follow_the_content(server):  # noqa: F811
    app, api = server
    source, target = create(api, "이름 바꾸기 전", "detection"), create(api, "이름 바꾼 뒤", "detection")
    first, second = png(dot=31), png(dot=32)
    add_photos(api, source, [("왼쪽.png", first), ("오른쪽.png", second)])
    listed = items(api, source)
    draw(api, source, listed["왼쪽.png"], BOXES[:1])
    draw(api, source, listed["오른쪽.png"], BOXES[1:])
    bring_in(api, target, [("왼쪽.png", second), ("오른쪽.png", first), *exported(api, source, "yolo")],
             format="yolo", reviewed=True)
    photos = saved(app, target)
    assert places(photos["왼쪽.png"]["boxes"]) == places(BOXES[1:])
    assert places(photos["오른쪽.png"]["boxes"]) == places(BOXES[:1])


# ------------------------------------------------------------ (b) the same export into its own project

@pytest.mark.parametrize("with_photos", [True, False])
@pytest.mark.parametrize("format", ["coco", "yolo"])
def test_an_export_into_its_own_project_adds_no_photo(team, labelled, format, with_photos):
    core, _ = team
    person, project, originals = labelled
    before = saved(core, project)
    entries = [*(originals if with_photos else []), *exported(person, project, format)]
    options = dict(format=format, reviewed=True)
    report = preview(person, project, entries, **options)
    assert report["pairedBy"] == {"originalName" if with_photos else "project": 3}
    assert (report["existingPhotos"], report["newPhotos"], report["attachedPhotos"]) == (3, 0, 0)
    assert (len(report["keptConfirmed"]), len(report["keptUnconfirmed"])) == (2, 0)
    assert report["newLabels"] == [] and report["unmatchedFiles"] == []
    refused = apply(person, project, options, report)
    assert refused.status_code == 409 and refused.json()["code"] == "duplicates_only"
    assert saved(core, project) == before


# ------------------------------------------------------------ (c) labels for photos the project has

def test_labels_go_to_the_photos_of_a_registered_folder(server, tmp_path, monkeypatch):  # noqa: F811
    app, api = server
    project = create(api, "폴더 사진", "detection")
    folder = tmp_path / "검사 사진"
    folder.mkdir()
    photos = {f"부품 {i}.png": png(dot=40 + i) for i in range(3)}
    for name, data in photos.items():
        (folder / name).write_bytes(data)
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(tmp_path))
    added = admin_client(app).post("/api/v2/server/inspection-folders", json=dict(name="검사 사진", input=str(folder)))
    assert added.status_code == 201, added.text
    url = f"/api/v2/projects/{project}/label-imports/folder"
    plain = dict(folder="검사 사진", format="folders", reviewed=False)
    report = api.post(url, json=plain).json()["preview"]
    assert (report["photos"], report["newPhotos"]) == (3, 3)
    assert api.post(url, json=dict(plain, previewToken=report["previewToken"])).json()["job"]["import"]["added"] == 3
    before = items(api, project)

    marks = {name: [(0, [1 + i, 2, 10, 12])] for i, name in enumerate(photos)}
    name, data = coco(marks)
    (folder / name).write_bytes(data)
    options = dict(folder="검사 사진", format="coco", reviewed=True)
    report = api.post(url, json=options).json()["preview"]
    assert (report["existingPhotos"], report["attachedPhotos"], report["newPhotos"]) == (3, 3, 0)
    done = api.post(url, json=dict(options, previewToken=report["previewToken"]))
    assert done.status_code == 200, done.text
    after = items(api, project)
    assert {n: p["id"] for n, p in after.items()} == {n: p["id"] for n, p in before.items()} and len(after) == 3
    for i, name in enumerate(photos):
        assert places(after[name]["boxes"]) == [("긁힘", 1 + i, 2, 10, 12)] and after[name]["reviewed"]


def test_new_and_existing_photos_in_one_import(server):  # noqa: F811
    app, api = server
    project = create(api, "섞인 자료", "detection")
    add_photos(api, project, [("있는 사진.png", png(dot=50))])
    old = items(api, project)["있는 사진.png"]["id"]
    # The photo has another name in the files: the content decides.
    entries = [("다른 이름.png", png(dot=50)), ("새 사진.png", png(dot=51)),
               coco({"다른 이름.png": [(0, [1, 1, 5, 5])], "새 사진.png": [(0, [2, 2, 6, 6])]})]
    report, job = bring_in(api, project, entries, format="coco", reviewed=True)
    assert (report["existingPhotos"], report["attachedPhotos"], report["newPhotos"]) == (1, 1, 1)
    assert job["import"]["added"] == 1
    after = saved(app, project)
    assert set(after) == {"있는 사진.png", "새 사진.png"} and items(api, project)["있는 사진.png"]["id"] == old
    assert places(after["있는 사진.png"]["boxes"]) == [("긁힘", 1, 1, 5, 5)]


def test_a_label_already_there_stays_until_two_choices_replace_it(server):  # noqa: F811
    app, api = server
    project = create(api, "이미 있는 이름표", "detection")
    add_photos(api, project, [(f"{n}.png", png(dot=60 + i)) for i, n in enumerate(("확인", "미확인", "빈 사진"))])
    listed = items(api, project)
    mine = [dict(cls="긁힘", x=1, y=1, w=9, h=9)]
    draw(api, project, listed["확인.png"], mine)
    draw(api, project, listed["미확인.png"], mine, reviewed=False)
    entries = [(f"{n}.png", png(dot=60 + i)) for i, n in enumerate(("확인", "미확인", "빈 사진"))]
    entries.append(coco({name: [(0, [30, 30, 8, 8])] for name, _ in entries}))
    theirs, base = [("긁힘", 30, 30, 8, 8)], dict(format="coco", reviewed=True)
    kept = preview(api, project, entries, **base)
    assert (kept["keptConfirmed"], kept["keptUnconfirmed"], kept["attachedPhotos"]) == (["확인.png"], ["미확인.png"], 1)
    first = preview(api, project, entries, **base, replaceExisting=True)
    assert (first["keptConfirmed"], first["replacedPhotos"], first["replacedConfirmed"]) == (["확인.png"], ["미확인.png"], 0)
    # The second choice alone does nothing.
    assert preview(api, project, entries, **base, replaceConfirmed=True)["replacedPhotos"] == []
    # A choice that was not previewed is not applied.
    assert apply(api, project, dict(base, replaceExisting=True, replaceConfirmed=True), first).status_code == 409
    assert apply(api, project, dict(base, replaceExisting=True), first).status_code == 200
    after = saved(app, project)
    assert places(after["확인.png"]["boxes"]) == places(mine)
    assert places(after["미확인.png"]["boxes"]) == places(after["빈 사진.png"]["boxes"]) == theirs, "never both"
    both = dict(base, replaceExisting=True, replaceConfirmed=True)
    report, _ = bring_in(api, project, entries, **both)
    assert report["replacedConfirmed"] == 3
    assert places(saved(app, project)["확인.png"]["boxes"]) == theirs


def test_a_record_without_a_mark_takes_no_label_away(server):  # noqa: F811
    app, api = server
    project = create(api, "빈 기록", "detection")
    add_photos(api, project, [("a.png", png(dot=70))])
    draw(api, project, items(api, project)["a.png"], [dict(cls="긁힘", x=1, y=1, w=9, h=9)])
    options = dict(format="coco", reviewed=True, replaceExisting=True, replaceConfirmed=True)
    report = preview(api, project, [("a.png", png(dot=70)), coco({"a.png": []})], **options)
    assert report["keptConfirmed"] == ["a.png"] and report["attachedPhotos"] == 0
    assert apply(api, project, options, report).status_code == 409
    assert len(saved(app, project)["a.png"]["boxes"]) == 1


def test_classification_labels_move_the_photos_that_are_there(server):  # noqa: F811
    app, api = server
    project = create(api, "분류 붙이기", "classification")
    names = ["정상 1.png", "불량 1.png", "불량 2.png"]
    add_photos(api, project, [(name, png(dot=80 + i)) for i, name in enumerate(names)])
    ids = {name: p["id"] for name, p in items(api, project).items()}
    entries = [(f"사진 모음/{'좋음' if '정상' in name else '긁힘 큰 것'}/{name}", png(dot=80 + i)) for i, name in enumerate(names)]
    report, _ = bring_in(api, project, entries, format="folders", reviewed=True)
    assert report["attachedPhotos"] == 3 and report["newPhotos"] == 0
    after = items(api, project)
    assert {n: p["id"] for n, p in after.items()} == ids
    assert {n: p["label"] for n, p in after.items()} == {"정상 1.png": "좋음", "불량 1.png": "긁힘 큰 것", "불량 2.png": "긁힘 큰 것"}
    where = record(app, project)
    for photo in saved(app, project).values():
        assert store.photo_path(where, photo).is_file()


def test_a_twin_with_a_turn_mark_is_not_the_same_photo(server):  # noqa: F811
    _, api = server
    project = create(api, "돌린 사진", "detection")
    # Equal pixels in the file, shown turned by half: a place in one is another place in the other.
    picture, out = Image.new("RGB", (64, 64), (9, 90, 200)), io.BytesIO()
    picture.putpixel((3, 3), (255, 255, 255))
    turned = Image.Exif()
    turned[274] = 3
    picture.save(out, "PNG", exif=turned)
    add_photos(api, project, [("원본.png", out.getvalue())])
    out = io.BytesIO()
    picture.save(out, "PNG")
    entries = [("원본.png", out.getvalue()), coco({"원본.png": [(0, [1, 1, 5, 5])]})]
    report = preview(api, project, entries, format="coco", reviewed=True)
    assert report["existingPhotos"] == 0 and report["attachedPhotos"] == 0


def test_a_second_copy_needs_its_own_choice(server):  # noqa: F811
    _, api = server
    project = create(api, "두 번째 사본", "detection")
    add_photos(api, project, [("a.png", png(dot=90))])
    entries = [("a.png", png(dot=90)), coco({"a.png": [(0, [1, 1, 5, 5])]})]
    report, job = bring_in(api, project, entries, format="coco", reviewed=True, duplicatePolicy="add")
    assert report["newPhotos"] == 1 and job["import"]["added"] == 1
    assert len(api.get(f"/api/v2/projects/{project}/photos").json()["items"]) == 2


# ------------------------------------------------------------ (d) names the project does not have

def test_unknown_names_are_asked_and_nothing_is_stored_before_the_answer(server):  # noqa: F811
    app, api = server
    project = create(api, "이름 묻기", "detection")
    add_photos(api, project, [("있던 사진.png", png(dot=100))])
    draw(api, project, items(api, project)["있던 사진.png"], [dict(cls="긁힘", x=1, y=1, w=5, h=5)])
    before = saved(app, project)
    entries = [("새 사진.png", png(dot=101)),
               coco({"새 사진.png": [(0, [1, 1, 5, 5]), (1, [9, 9, 5, 5]), (2, [20, 20, 5, 5])]},
                    names=("긁힘", "scratch", "이물 검정"))]
    options = dict(format="coco", reviewed=True)
    report = preview(api, project, entries, **options)
    assert report["projectLabels"] == ["긁힘"] and report["newLabels"] == ["scratch", "이물 검정"]
    refused = apply(api, project, options, report)
    assert refused.status_code == 422 and refused.json()["code"] == "label_names"
    assert refused.json()["details"] == {"labels": ["scratch", "이물 검정"]}
    # One answer of two is no answer.
    half = dict(options, mapping={"scratch": "긁힘"})
    assert apply(api, project, half, preview(api, project, entries, **half)).status_code == 422
    assert saved(app, project) == before
    assert store.all_labels(store.read_state(record(app, project))) == ["긁힘"]
    answered = dict(options, mapping={"scratch": "긁힘", "이물 검정": "이물 검정"})
    report, _ = bring_in(api, project, entries, **answered)
    assert report["newLabels"] == [] and report["labelsPerClass"] == {"긁힘": 2, "이물 검정": 1}
    assert places(saved(app, project)["새 사진.png"]["boxes"]) == [
        ("긁힘", 1, 1, 5, 5), ("긁힘", 9, 9, 5, 5), ("이물 검정", 20, 20, 5, 5)]


# ------------------------------------------------------------ (e) lines that cannot be read

def test_every_faulty_yolo_line_is_listed_and_leaving_the_files_out_imports_the_others(server):  # noqa: F811
    app, api = server
    project = create(api, "읽을 수 없는 줄", "detection")
    good = b"0 0.5 0.5 0.25 0.25\n"
    texts = {"사진 1": b"\xff\xfe", "사진 2": good + b"7 0.5 0.5 0.1 0.1\n0 0.5 0.5 0.1\n",
             "사진 3": b"\n" + good + b"x 1 1 1 1\n0 0.5 nan 0.1 0.1\n", "사진 4": good, "사진 5": good}
    entries = [("classes.txt", "긁힘".encode())]
    for i, (name, text) in enumerate(texts.items()):
        entries += [(f"images/{name}.png", png(dot=110 + i)), (f"labels/{name}.txt", text)]
    options = dict(format="yolo", reviewed=True)
    report = preview(api, project, entries, **options)
    assert [(row["file"], row["line"], row["reason"]) for row in report["faultyLines"]] == [
        ("labels/사진 1.txt", 0, "encoding"),
        ("labels/사진 2.txt", 2, "unknown_class"), ("labels/사진 2.txt", 3, "value_count"),
        ("labels/사진 3.txt", 3, "class_number"), ("labels/사진 3.txt", 4, "number")]
    assert (report["faultyTotal"], report["faultyFiles"]) == (5, 3)
    refused = apply(api, project, options, report)
    assert refused.status_code == 422 and refused.json()["code"] == "invalid_labels"
    assert api.get(f"/api/v2/projects/{project}/photos").json()["items"] == []
    left, _ = bring_in(api, project, entries, **options, leaveOutFaulty=True)
    assert left["newPhotos"] == 2
    photos = saved(app, project)
    assert set(photos) == {"사진 4.png", "사진 5.png"}
    assert all(places(p["boxes"]) == [("긁힘", 24, 24, 16, 16)] for p in photos.values())


def test_the_list_of_faulty_lines_ends_at_fifty_with_the_total(server):  # noqa: F811
    _, api = server
    project = create(api, "많은 줄", "detection")
    entries = [("classes.txt", b"scratch"), ("a.png", png(dot=120)), ("a.txt", b"0 1 1\n" * 60)]
    report = preview(api, project, entries, format="yolo", reviewed=False)
    assert (len(report["faultyLines"]), report["faultyTotal"], report["faultyFiles"]) == (50, 60, 1)


# ------------------------------------------------------------ (f) what was right stays right

def test_edges_outside_boxes_and_polygons_are_as_before(server):  # noqa: F811
    app, api = server
    project = create(api, "가장자리", "detection")
    entries = [("걸친 박스.png", png(dot=130)), ("바깥 박스.png", png(dot=131)),
               coco({"걸친 박스.png": [(0, [60, 60, 10, 10])], "바깥 박스.png": [(0, [70, 70, 5, 5])]})]
    report, _ = bring_in(api, project, entries, format="coco", reviewed=True)
    assert (report["boxesClipped"], report["clippedFiles"]) == (1, ["걸친 박스.png"])
    assert (report["boxesDropped"], report["boxesOutsideImage"]) == (1, ["바깥 박스.png"])
    photos = saved(app, project)
    assert places(photos["걸친 박스.png"]["boxes"]) == [("긁힘", 60, 60, 4, 4)]
    assert not photos["바깥 박스.png"]["boxes"] and not photos["바깥 박스.png"]["reviewed"]


@pytest.mark.parametrize("format", ["coco", "labelme"])
def test_a_mask_comes_back_exactly_with_the_original_photo(server, format):  # noqa: F811
    _, api = server
    source, target = create(api, "영역 내보내기", "segmentation"), create(api, "영역 가져오기", "segmentation")
    photo, points = ("영역 사진 1.png", png(dot=140)), [5, 5, 40, 9, 22, 37]
    document = json.dumps({"images": [dict(id=1, file_name=photo[0], width=64, height=64)],
                           "categories": [dict(id=1, name="긁힘 큰 것")],
                           "annotations": [dict(id=1, image_id=1, category_id=1, segmentation=[points])]}).encode()
    bring_in(api, source, [photo, ("labels.json", document)], format="coco", reviewed=True)
    report, _ = bring_in(api, target, [photo, *exported(api, source, format)], format=format, reviewed=True)
    assert report["matchedPhotos"] == 1 and report["pairedBy"] == {"originalName": 1}

    def mask(project):
        return Image.open(io.BytesIO(api.get(items(api, project)[photo[0]]["maskUrl"]).content)).tobytes()
    assert mask(source) == mask(target)


# ------------------------------------------------------------ the list of registered folders (S282)

def test_the_folder_list_says_which_folder_holds_folders(server, tmp_path, monkeypatch):  # noqa: F811
    app, api = server
    project = create(api, "폴더 목록")
    (tmp_path / "종류별/긁힘 큰 것").mkdir(parents=True)
    (tmp_path / "종류별/좋음").mkdir()
    (tmp_path / "종류별/.숨은 폴더").mkdir()
    (tmp_path / "사진만").mkdir()
    (tmp_path / "사진만/사진 1.png").write_bytes(png())
    (tmp_path / "사진만/연결").symlink_to(tmp_path / "종류별", target_is_directory=True)
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(tmp_path))
    for name in ("종류별", "사진만"):
        added = admin_client(app).post("/api/v2/server/inspection-folders", json=dict(name=name, input=str(tmp_path / name)))
        assert added.status_code == 201, added.text
    answer = api.get(f"/api/v2/projects/{project}/label-imports/folders")
    assert answer.status_code == 200, answer.text
    listed = {row["name"]: row for row in answer.json()["items"]}
    assert listed["종류별"] == dict(name="종류별", subfolders=2, photos=False, more=False)
    assert listed["사진만"] == dict(name="사진만", subfolders=0, photos=True, more=False)
    assert str(tmp_path) not in answer.text
