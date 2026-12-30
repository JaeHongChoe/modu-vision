"""One answer to "the same name": the Unicode form and the case of a name make no second label, and take no history away."""
from collections import Counter
from unicodedata import normalize

from backend.tests.test_api_v2 import seen
import pytest

from backend.api.v2 import label_names, missed_evidence, store, training_options, verdict
from backend.tests.test_api_v2 import move_photos, photos, png, server  # noqa: F401
from backend.tests.test_label_names_2026_12_25 import MODEL, bare, create, facts, measured, refused, rename  # noqa: F401

NFD = lambda text: normalize("NFD", text)


@pytest.mark.parametrize("name,again", [("정상", NFD("정상")), ("Fine", "fine"), ("fine", "FINE")])
def test_a_deleted_good_label_that_comes_back_in_another_spelling_keeps_its_names(measured, name, again):  # noqa: F811
    _, client, pid, base, project = measured
    rename(client, base, "양품", name).raise_for_status()
    ids = [photo["id"] for photo in photos(client, pid)["items"] if photo["label"] == name]
    move_photos(client, pid, ids, "오염").raise_for_status()
    client.delete(base + "/labels", params=dict(label=name)).raise_for_status()
    create(client, base, again).raise_for_status()
    client.patch(base, headers=seen(client, base), json=dict(normalLabel=again)).raise_for_status()
    state = store.read_state(project)
    assert store.normal_label(state) == again and store.normal_names(state)[1:] == [name, "양품"]
    assert facts(project) == (2, 60)
    # Its models still know which class of theirs is the good one.
    assert verdict.project_normal_classes(["양품", "균열", name], state) == {"양품", name}
    # The next rename and the way back keep everything too, and nobody else takes one of the names.
    rename(client, base, again, "합격").raise_for_status()
    refused(rename(client, base, "오염", again), again)
    assert facts(project) == (2, 60)
    rename(client, base, "합격", name).raise_for_status()
    assert facts(project) == (2, 60)


def test_a_label_that_came_back_before_that_was_logged_keeps_its_names():
    state = dict(photos={}, labels=[NFD("정상")], labelRenames=[["양품", "정상"], ["정상", None]])
    assert label_names.names_of(state, NFD("정상")) == [NFD("정상"), "정상", "양품"]
    state = dict(state, labels=["합격"], labelRenames=[*state["labelRenames"], [NFD("정상"), "합격"]])
    assert label_names.names_of(state, "합격") == ["합격", NFD("정상"), "정상", "양품"]


def test_a_recorded_class_finds_its_label_in_every_spelling():
    state = dict(photos={}, labels=["금", "Fine"], normal_label="Fine", normal_aliases=["양품"], labelRenames=[["균열", "금"]])
    found = {name: label_names.present(state, name) for name in ("균열", NFD("균열"), NFD("금"), "fine", NFD("양품"), "오염")}
    assert found == {"균열": "금", NFD("균열"): "금", NFD("금"): "금", "fine": "Fine", NFD("양품"): "Fine", "오염": "오염"}
    normal, wrong = training_options.classification_comparison(state)
    assert normal == {"Fine"} and not wrong("금", NFD("균열")) and not wrong("Fine", "fine") and wrong("금", NFD("양품"))


def test_the_twins_of_an_old_project_stay_two_labels():
    """The exact spelling says which of the two is meant, and only the approved one has the good role."""
    twin = NFD("양품")
    state = dict(photos={}, labels=["양품", twin, "균열"], normal_label="양품", labelRenames=[["검사", "양품"]])
    assert label_names.present(state, twin) == twin and label_names.names_of(state, twin) == [twin]
    assert verdict.project_normal_classes(["양품", twin], state) == {"양품"}
    state = dict(state, labels=["양품", "확인 전", "균열"], labelRenames=[["검사", "양품"], [twin, "확인 전"]])
    assert label_names.present(state, twin) == "확인 전" and label_names.present(state, "검사") == "양품"
    assert verdict.project_normal_classes(["양품", twin, "확인 전"], state) == {"양품"}


@pytest.mark.parametrize("folder,label", [(NFD("균열"), "균열"), ("긁힘", "긁힘"), (NFD("긁힘"), NFD("긁힘"))])
def test_reading_the_folders_again_makes_no_twin(bare, folder, label):  # noqa: F811
    _, client, pid, base, project = bare
    for n, name in enumerate((folder, normalize("NFC", folder), NFD(folder))):
        place = store.photos_dir(project) / name
        place.mkdir(exist_ok=True)
        (place / f"new-{n}.png").write_bytes(png(dot=700 + n))
    found = client.post(base + "/photos/reindex")
    assert found.status_code == 200 and found.json()["indexed"] == 9, found.text
    state = store.read_state(project)
    assert len(store.all_labels(state)) == len(set(map(store.label_key, store.all_labels(state)))) == (3 if label == "균열" else 4)
    counted = Counter(store.label_key(photo["label"]) for photo in state["photos"].values())
    assert counted[store.label_key(label)] == (5 if label == "균열" else 3)
    assert all(store.photo_path(project, photo).is_file() for photo in state["photos"].values())
    assert client.post(base + "/photos/reindex").json()["indexed"] == 9  # Nothing moves the second time.
    assert store.read_state(project)["photos"].keys() == state["photos"].keys()


def test_reading_the_folders_again_after_a_rename_of_case_makes_no_twin(bare):  # noqa: F811
    _, client, _, base, project = bare
    rename(client, base, "균열", "Crack").raise_for_status()
    place = store.photos_dir(project) / "crack"
    place.mkdir()
    (place / "new.png").write_bytes(png(dot=700))
    client.post(base + "/photos/reindex").raise_for_status()
    assert store.all_labels(store.read_state(project)) == ["Crack", "양품", "오염"]


def test_a_detector_gets_no_twin_of_a_class(server):  # noqa: F811
    """Its label files are matched like the folders of a classification."""
    state = dict(photos={}, labels=["긁힘"], labelRenames=[["흠집", "긁힘"]])
    photo = dict(label=None, boxes=[dict(cls=NFD("흠집"))], maskClasses=[NFD("긁힘")], defectPixels={NFD("긁힘"): 3, "흠집": 2})
    shown = missed_evidence.renamed(state, photo)
    assert shown["boxes"] == [dict(cls="긁힘")] and shown["maskClasses"] == ["긁힘"] and shown["defectPixels"] == {"긁힘": 5}


def test_a_miss_stays_a_defect_of_its_label_in_every_spelling():
    project, truth = dict(task="classification"), dict(label="균열")
    state = dict(photos={}, labels=["양품", NFD("균열")], normal_label="양품")
    unknown = type("Record", (), dict(roles_known=False, good=set(), truth=truth))()
    assert missed_evidence.shows_defect(project, state, unknown, dict(label=NFD("균열")))
    was_good = type("Record", (), dict(roles_known=True, active=[], good={store.label_key("정상")}, truth=truth))()
    assert not missed_evidence.shows_defect(project, dict(state, labels=[NFD("정상")]), was_good, dict(label=NFD("정상")))
