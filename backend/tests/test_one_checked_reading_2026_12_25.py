"""Whatever is damaged in the stored results of one model, no route fails: it answers 200 with "unknown", or 409 (R264).

The rows of the examination of 148fd4f4f, then a survey: any place of any stored result takes a value of another form, and
every GET route is asked, those with a further identifier included. ``RESULT_SURVEY`` sets how many damages each kind takes.
"""
import copy
import json
import os
import random
import time
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.api.v2 import (field_evidence, localization_gate, missed_evidence, model_manifests, photo_pages, routes, store,
                            stored_results)
from backend.tests.stored_result_models import DEFECTS, FILES, HARMED, TASKS, WHOLE, finish, harm, pictures, two  # noqa: F401
from backend.tests.test_api_v2 import create, png, server  # noqa: F401
from backend.tests.test_damaged_results_pages_2026_12_25 import later, listed, operate
from backend.tests.test_crosscheck_verdict import project_of
from backend.tests.test_team_server import login, team  # noqa: F401

PHOTO = f"p_{0:032x}"
GONE = object()
VALUES = (GONE, None, 5, -1, .5, "x", True, [], [5], {})


@pytest.fixture
def asked(two, server):  # noqa: F811
    """As ``two``, and an error of the server is an answer: 500."""
    def build(task, **options):
        client, base, project = two(task, **options)
        return TestClient(server[0], headers=dict(client.headers), raise_server_exceptions=False), base, project
    return build


def no_failure(client, urls):
    answers = {url: client.get(url).status_code for url in urls}
    assert {url: code for url, code in answers.items() if code >= 500} == {}
    return answers


def in_file(task, **fields):
    def change(entry, root):
        path = root / FILES[task]
        path.write_text(json.dumps(dict(json.loads(path.read_text(encoding="utf-8")), **fields)), encoding="utf-8")
    return change


def pages(base):
    model = f"{base}/models/{HARMED}"
    return ["/api/v2/home", "/api/v2/projects", base, f"{base}/models", f"{base}/operations-status", f"{base}/inspection-region",
            f"{base}/models/{WHOLE}/designation-preview", f"{model}/designation-preview", f"{model}/results",
            f"{model}/routing-forecast", f"{base}/evaluation-charts?modelId={HARMED}"]


# ---------------------------------------------------------------- the rows of the examination

SPLITS = [5, {}, [], ["test"], True, "sixth"]


@pytest.mark.parametrize("scores", [[[True, .9]], [[]], [5], 5, {"a": 1}, [["x", "y", "z"]], None])
def test_the_start_page_with_scores_of_another_form(asked, scores):
    client, base, project = asked("detection")
    operate(project, HARMED)
    harm(project, in_file("detection", validationScores=scores))

    answers = no_failure(client, pages(base))

    assert answers["/api/v2/home"] == answers[f"{base}/models"] == answers[base] == 200
    assert listed(client, base, "detection")[1] is None


@pytest.mark.parametrize("split", SPLITS, ids=str)
@pytest.mark.parametrize("task", TASKS)
@pytest.mark.parametrize("place", ["frozen", "own"])
def test_the_lists_with_a_split_of_another_form(asked, task, split, place):
    client, base, project = asked(task)
    whole, _ = listed(client, base, task)
    operate(project, HARMED)
    if place == "frozen":
        harm(project, lambda entry, root: entry["frozenResults"].update(split=split))
    elif task == "detection":
        harm(project, in_file(task, split=split))
    elif task == "classification":
        harm(project, lambda entry, root: entry["evaluation"].update(split=split))
    else:
        def rows(entry, root):
            path = root / FILES[task]
            first, *rest = json.loads(path.read_text(encoding="utf-8"))
            path.write_text(json.dumps([dict(first, split=split), *rest]), encoding="utf-8")
        harm(project, rows)

    answers = no_failure(client, pages(base))

    assert answers["/api/v2/home"] == answers[f"{base}/models"] == answers[f"{base}/models/{WHOLE}/designation-preview"] == 200
    assert listed(client, base, task) == (whole, None)


OF_DETECTOR = [(name, value) for name, values in dict(
    confidenceThreshold=["x", None, [], 7], defaultThreshold=["x", {}, None], inclusiveCutoff=["x", None, 5],
    perClass=[5, [], None, {"scratch": 5}], photosWithMatchedDefect=["x", None, []], truncatedPhotos=["x", None, {}],
    validationScores=[5, [5]], defectivePhotos=["x", None, []]).items() for value in values]


@pytest.mark.parametrize("name,value", OF_DETECTOR, ids=str)
def test_the_pages_of_a_detector_with_a_field_of_another_form(asked, name, value):
    client, base, project = asked("detection")
    harm(project, in_file("detection", **{name: value}))

    no_failure(client, pages(base))

    result = client.get(f"{base}/models/{HARMED}/results")
    assert result.status_code == 200 and result.json()["unreadResults"] == ["training"], result.text
    assert result.json()["evaluationFacts"] is None and listed(client, base, "detection")[1] is None


@pytest.mark.parametrize("name,value", [("mistakes", GONE), ("validationPolicy", -1), ("validationPolicy", {}), ("validationPolicy", GONE)],
                         ids=lambda value: "gone" if value is GONE else str(value))
def test_the_forecast_of_a_detector_whose_frozen_copy_is_damaged(asked, name, value):
    client, base, project = asked("detection")

    def change(entry, root):
        entry["frozenResults"].pop(name, None)
        if value is not GONE:
            entry["frozenResults"][name] = value
    harm(project, change)

    no_failure(client, pages(base))

    answer = client.get(f"{base}/models/{HARMED}/routing-forecast")
    assert answer.status_code == 200 and answer.json()["held"] is True, answer.text


@pytest.mark.parametrize("task", TASKS)
def test_the_pages_without_the_frozen_result(asked, task):
    client, base, project = asked(task)
    operate(project, HARMED)
    harm(project, lambda entry, root: entry.update(frozenResults=None))

    answers = no_failure(client, pages(base))

    assert answers["/api/v2/home"] == answers[f"{base}/models"] == 200 and answers[f"{base}/models/{HARMED}/results"] in (200, 409)
    assert listed(client, base, task)[1] is None


def opened(project):
    """A later evaluation of photos kept for the test, whose one missed photo the page can open."""
    entry = store.job_entry(project, HARMED)
    state = model_manifests.read(project, entry["manifestDigest"])["state"]
    for photo in state["photos"].values():
        photo["split"] = "test"
    with store.edit_job(project, HARMED) as entry:
        entry["manifestDigest"] = model_manifests.freeze(project, state, {})
        made = later(project, entry, [dict(photoId=pid, name=photo["name"], missed=pid == PHOTO, prediction="OK")
                                      for pid, photo in state["photos"].items()])
    made["metrics"].update(total=len(state["photos"]), missed=1)
    return made


@pytest.mark.parametrize("task", TASKS)
@pytest.mark.parametrize("items", ["number", "null", "[number]", "[number, whole]", "metrics", "no metrics"])
def test_the_missed_photos_of_a_later_evaluation(asked, task, items):
    client, base, project = asked(task)
    whole = opened(project)
    harm(project, lambda entry, root: entry.update(evaluations={
        "number": 5, "null": None, "[number]": [5], "[number, whole]": [5, whole], "metrics": [dict(whole, metrics=5)],
        "no metrics": [{name: value for name, value in whole.items() if name != "metrics"}]}[items]))
    model = f"{base}/models/{HARMED}"

    shown = client.get(f"{model}/evaluations")
    missed, wrong = (client.get(f"{model}/evaluations/evaluation-1/missed{query}") for query in ("", "?metric=wrong"))

    assert shown.status_code == 200, shown.text
    assert [item["id"] for item in shown.json()] == (["evaluation-1"] if "whole" in items else [])
    assert missed.status_code == (200 if "whole" in items else 404), missed.text
    assert wrong.status_code < 500, wrong.text
    if "whole" in items:
        assert [item["id"] for item in missed.json()["items"]] == [PHOTO]
    no_failure(client, pages(base))
    row = next(item for item in client.get(f"{base}/models").json()["items"] if item["id"] == HARMED)
    assert row["unreadResults"] == ["reevaluation"]


# ---------------------------------------------------------------- the two requests that are no GET, and the deep file

def own_file(task):
    return FILES.get(task, "validation_scores.json")


@pytest.fixture
def answering(monkeypatch):
    """The networks answer "nothing found"; everything after their answer is the product's."""
    from backend.engine import patchcore_runtime
    from backend.engine.getitune_detection import Detector
    from backend.engine.getitune_runtime import Classifier
    from backend.engine.segmentation_runtime import Segmenter

    def nothing(self, image, minimum_score=0):
        self.overflow_score = None
        return []

    def start(self, root):
        self.root, self.meta = root, json.loads((root / "model_meta.json").read_text())
    monkeypatch.setattr(Detector, "predict", nothing)
    monkeypatch.setattr(Segmenter, "__init__", start)
    monkeypatch.setattr(Segmenter, "run", lambda self, image: (np.zeros((image.size[1], image.size[0]), np.uint8),
                                                              np.ones((image.size[1], image.size[0]), np.float32)))
    monkeypatch.setattr(Classifier, "predict", lambda self, image: ("OK", .99))
    monkeypatch.setattr(patchcore_runtime, "evaluate",
                        lambda root, data, model=None: (np.linspace(.04, .05, 64 * 64).reshape(64, 64), None))


@pytest.mark.parametrize("task", TASKS)
def test_one_photo_with_a_cut_file_is_not_passed(asked, answering, task):
    client, base, project = asked(task)
    operate(project, HARMED)
    ask = lambda: client.post(f"{base}/models/{HARMED}/predict", files={"file": ("a.png", png(dot=99), "image/png")})  # noqa: E731
    assert ask().status_code == 200, ask().text
    harm(project, lambda entry, root: (root / own_file(task)).write_bytes((root / own_file(task)).read_bytes()[:200]))

    answer = ask()

    assert answer.status_code in (200, 409), answer.text
    if answer.status_code == 200:
        assert answer.json().get("verdict") != "OK", answer.text
    else:
        assert answer.json()["code"] == "results_unreadable"


@pytest.mark.parametrize("task", TASKS)
@pytest.mark.parametrize("damage", ["number", "null", "own"])
def test_a_later_evaluation_is_refused_and_nothing_is_lost(asked, task, damage):
    client, base, project = asked(task)
    harm(project, lambda entry, root: (root / own_file(task)).write_text("[5]") if damage == "own"
         else entry.update(evaluations={"number": 5, "null": None}[damage]))
    before = dict(store.job_entry(project, HARMED))

    answer = client.post(f"{base}/models/{HARMED}/evaluations", json={})

    assert 400 <= answer.status_code < 500 or answer.status_code == 502 and answer.json()["code"], answer.text
    assert dict(store.job_entry(project, HARMED)) == before


@pytest.mark.parametrize("task", TASKS)
def test_a_deep_file_is_a_damaged_one(asked, task):
    client, base, project = asked(task)
    whole, _ = listed(client, base, task)
    operate(project, HARMED)
    harm(project, lambda entry, root: (root / own_file(task)).write_bytes(b"[" * 200_000))

    answers = no_failure(client, pages(base))

    assert answers["/api/v2/home"] == answers[f"{base}/models"] == 200
    assert listed(client, base, task) == (whole, None)
    assert missed_evidence.unreadable(project, HARMED, store.job_entry(project, HARMED)) == ["training"]


# ---------------------------------------------------------------- the report, and what a line request asks

@pytest.mark.parametrize("task", TASKS)
def test_the_card_of_the_report_says_what_its_table_says(asked, monkeypatch, task):
    from backend.api.v2 import report_tables
    from backend.tests.test_api_v2_reports import files
    client, base, project = asked(task)
    harm(project, lambda entry, root: (root / own_file(task)).write_text("[5]") if task != "detection"
         else in_file(task, perClass=5)(entry, root))
    made, build = [], report_tables.make_model
    monkeypatch.setattr(report_tables, "make_model", lambda *args, **kwargs: made.append(build(*args, **kwargs)) or made[-1])

    files(client, client.post(f"{base}/models/{HARMED}/reports"))

    tables = made[-1]
    card = {kpi.label: kpi.value for kpi in tables.cover.kpis}
    table = {row[0]: row[1] for row in tables[0].rows}
    assert card["놓친 불량"] == table["놓친 불량"] == "알 수 없음"
    assert card["평가 사진"].rstrip("장").replace(",", "") == str(table["평가 사진"]) != "0"
    if task != "anomaly":  # Its card counts at the criterion of the test, the table names both counts.
        assert card["과검출"] == table["과검출 (양품을 불합격으로 판정)"] == "미측정"


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("task", ["classification", "detection"])
def test_a_line_request_asks_once_and_the_next_one_does_not_ask(team, answering, monkeypatch, tmp_path, task, line_passes):  # noqa: F811
    app, client = team
    counted = field_evidence.read  # Enough confirmed defects of the field, so a whole classification passes a good part.
    monkeypatch.setattr(field_evidence, "read", lambda db, key: dict(counted(db, key), caught=500))
    monkeypatch.setattr(field_evidence, "excluded_inputs", lambda *args: (set(), set(), True))
    client.headers.update(login(client, "admin"))
    pid = create(client, "라인", task)
    project, base = project_of(app.state.core, pid), f"/api/v2/projects/{pid}"
    original = routes._model
    monkeypatch.setattr(routes, "_model", lambda request, project, model_id, *, kind=None, require_files=True: original(
        request, project, model_id, kind=kind) if model_id != HARMED else routes.require_model_kind(project, model_id, kind=kind))
    finish(project, task, HARMED, pictures(project, task), 0, tmp_path / "weights", monkeypatch)
    if task == "classification":
        path = Path(project["models_dir"]) / HARMED / "model_meta.json"
        meta = json.loads(path.read_text())
        path.write_text(json.dumps(dict(meta, passGate=dict(cutoff=.9, normalClass="OK"))))
        from backend.tests.evaluation_record import with_measured_files
        with_measured_files(project, HARMED)
    client.get(f"{base}/models/{HARMED}/results").raise_for_status()
    operate(project, HARMED)
    with store.transaction(project) as state:
        state.update(fieldAuditPercent=0, secondCheckPercent=0)  # No sample goes to a person.
    line = dict(Authorization="Bearer " + client.post(f"{base}/inference-keys", json=dict(name="라인")).json()["key"])
    client.cookies.clear()
    seen, check = [], stored_results.check
    monkeypatch.setattr(stored_results, "check", lambda *args: seen.append(1) or check(*args))
    ask = lambda n: client.post(f"{base}/models/operating/infer", headers=line,  # noqa: E731
                                files={"file": ("part.png", png(dot=n), "image/png")})
    first = ask(201)
    assert first.status_code == 200, first.text
    assert task == "detection" or first.json()["verdict"] == "합격"  # So the last answer below is one of the damage.
    asked_first = len(seen)

    assert ask(202).status_code == 200
    assert asked_first == 1 and len(seen) == asked_first  # The same catalogue and files: the answer is kept.

    harm(project, lambda entry, root: (root / own_file(task)).write_text("[5]"))
    damaged = ask(203)

    # Another file: the kept answer does not count any more, and the very next request sees the damage.
    assert damaged.status_code == 200 and damaged.json()["verdict"] == "재검", damaged.text


def missed_more(task, text):
    """The same number of bytes, and a defect that the model found is one that it passed."""
    if task == "classification":
        rows = json.loads(text)
        next(row for row in rows if row[0] == "NG")[1] = "OK"
        return json.dumps(rows)
    if task == "detection":
        return text.replace('"found": %d' % DEFECTS, '"found": %d' % (DEFECTS - 1), 1).replace("[true, 0.9, null]", "[true, 0.1, null]", 1)
    if task == "segmentation":
        return text.replace('"found": 1, "missed": 0', '"found": 0, "missed": 1', 1)
    return text.replace('"score": 0.9', '"score": 0.0', 1)


def swap(path, text):
    """In place, with the same length and the time of before, as ``rsync -t --inplace`` leaves it."""
    info, new = path.stat(), text.encode()
    assert len(new) == info.st_size
    time.sleep(.05)  # The clock of the file system takes steps of some milliseconds.
    with path.open("r+b") as stream:
        stream.write(new)
    os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
    after = path.stat()
    assert (after.st_ino, after.st_mtime_ns, after.st_size) == (info.st_ino, info.st_mtime_ns, info.st_size)


@pytest.mark.parametrize("task", TASKS)
def test_a_file_changed_in_place_is_read_again(asked, task):
    """Its number, its time and its length are the same (R344)."""
    client, base, project = asked(task)
    path = Path(project["models_dir"]) / WHOLE / own_file(task)
    path.write_text(json.dumps(json.loads(path.read_text())))
    seen = stored_results._marks(project, WHOLE)
    swap(path, missed_more(task, path.read_text()))

    assert stored_results._marks(project, WHOLE) != seen


@pytest.mark.usefixtures("opened_release")
def test_a_changed_file_holds_the_pass_at_the_single_photo(asked, answering, monkeypatch):
    counted = field_evidence.read
    monkeypatch.setattr(field_evidence, "read", lambda db, key: dict(counted(db, key), caught=500))
    monkeypatch.setattr(field_evidence, "excluded_inputs", lambda *args: (set(), set(), True))
    client, base, project = asked("segmentation", with_test=True)
    root = Path(project["models_dir"]) / WHOLE
    meta = json.loads((root / "model_meta.json").read_text())
    monkeypatch.setitem(localization_gate.PINNED_WEIGHTS, meta.get("recipe"), ("", meta["initialWeightsSha256"]))
    operate(project, WHOLE)
    ask = lambda: client.post(f"{base}/models/{WHOLE}/predict", files={"file": ("a.png", png(dot=99), "image/png")}).json()  # noqa: E731
    assert ask()["verdict"] == ask()["verdict"] == "OK"
    swap(root / own_file("segmentation"), missed_more("segmentation", (root / own_file("segmentation")).read_text()))

    held = ask()

    assert (held["verdict"], held["reason"]) == ("REVIEW", "model_files_changed")


def test_a_kept_answer_is_not_older_than_a_minute(asked, monkeypatch):
    """Damage that changes no mark of the file is seen without a restart (R344)."""
    client, base, project = asked("segmentation")
    now, seen, check = [1000.], [], stored_results.check
    monkeypatch.setattr(stored_results.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(stored_results, "check", lambda *args: seen.append(1) or check(*args))
    ask = lambda: stored_results.unread(project, WHOLE)  # noqa: E731
    stored_results._kept.clear()
    assert ask() == () and len(seen) == 1
    now[0] += 59
    assert ask() == () and len(seen) == 1  # Asked by many, and it does not get younger by that.
    path = Path(project["models_dir"]) / WHOLE / own_file("segmentation")
    marks = stored_results._marks(project, WHOLE)
    path.write_text("[5]")
    monkeypatch.setattr(stored_results, "_marks", lambda *args: marks)
    assert ask() == ()

    now[0] += 1

    assert ask() == ("training",) and len(seen) == 2


@pytest.mark.parametrize("task", TASKS)
def test_a_result_file_that_is_a_link(asked, server, answering, task):  # noqa: F811
    """Results are moved to another disk, and a link is left (R354). It is read, and one that leads elsewhere is read again.
    Detector pages refuse such a file. Single inference also binds the model files and refuses links for every task."""
    client, base, project = asked(task)
    operate(project, WHOLE)
    path = Path(project["models_dir"]) / WHOLE / own_file(task)
    before = {url: client.get(url).status_code for url in get_routes(server[0], base, WHOLE)}
    other = path.with_name("elsewhere.json")
    path.rename(other)
    path.symlink_to(other)

    after = {url: client.get(url).status_code for url in before}
    one = client.post(f"{base}/models/{WHOLE}/predict", files={"file": ("a.png", png(dot=99), "image/png")})

    changed = {url.removeprefix(f"{base}/models/{WHOLE}"): code for url, code in after.items() if code != before[url]}
    assert changed == (dict.fromkeys(("/results", "/evaluation-charts", "/routing-forecast"), 502) if task == "detection" else {})
    assert (one.status_code, one.json()["code"]) == (502, "model_files_unreadable"), one.text
    assert "바로 가기" in one.json()["message"] and "다른 사진" not in one.json()["message"]
    assert stored_results.unread(project, WHOLE) == ()
    broken = path.with_name("broken.json")
    broken.write_text("[5]")
    os.utime(broken, ns=(other.stat().st_atime_ns, other.stat().st_mtime_ns))
    path.unlink()
    path.symlink_to(broken)
    assert stored_results.unread(project, WHOLE) == ("training",)


@pytest.mark.parametrize("task", TASKS)
def test_the_single_photo_reads_the_record_once(asked, answering, monkeypatch, task):
    client, base, project = asked(task)
    operate(project, WHOLE)
    ask = lambda: client.post(f"{base}/models/{WHOLE}/predict", files={"file": ("a.png", png(dot=99), "image/png")})  # noqa: E731
    first = ask().raise_for_status().json()
    seen, opened_ = [], photo_pages.connection

    @contextmanager
    def watched(*args, **kwargs):
        with opened_(*args, **kwargs) as db:
            db.set_trace_callback(lambda text: seen.append(text) if "FROM jobs" in text else None)
            yield db
    monkeypatch.setattr(photo_pages, "connection", watched)

    again = ask().raise_for_status().json()

    assert len(seen) == 1, seen
    assert (again["verdict"], again.get("reason")) == (first["verdict"], first.get("reason"))


# ---------------------------------------------------------------- the survey

def places(value, path=(), depth=4):
    """The value and what is in it. Of a list the first element stands for all."""
    yield path
    inner = value.items() if isinstance(value, dict) else list(enumerate(value))[:1] if isinstance(value, list) else ()
    for key, item in inner if depth else ():
        yield from places(item, (*path, key), depth - 1)


def changed(root, path, value):
    if not path:
        return value
    root = copy.deepcopy(root)
    at = root
    for key in path[:-1]:
        at = at[key]
    if value is GONE:
        del at[path[-1]]
    else:
        at[path[-1]] = value
    return root


def get_routes(app, base, model):
    """Every GET route, each identifier filled in: a real one where a stored result is behind it."""
    names = dict(project_id=base.rsplit("/", 1)[1], model_id=model, job_id=model, run_id=model, photo_id=PHOTO, pid=PHOTO,
                 evaluation_id="evaluation-1", rendition="original", format="coco")
    urls = []
    for path, methods in app.openapi()["paths"].items():
        if "get" in methods and path.startswith("/api/v2"):
            for name in [part[1:-1] for part in path.split("/") if part.startswith("{")]:
                path = path.replace("{" + name + "}", names.get(name, "none"))
            urls.append(path.replace(".csv}", ".csv"))
    return urls + [f"{base}/models/{model}/evaluations/evaluation-1/missed?metric=wrong"]


def damages(entry, files):
    for key in ("frozenResults", "evaluation", "evaluations", "comparisonScores"):
        for path in places(entry[key]) if key in entry else ():
            yield from (("row", (key, *path), value) for value in VALUES if path or value is not GONE)
    for name, raw in files.items():
        for path in places(json.loads(raw)):
            yield from ((name, path, value) for value in VALUES if path or value is not GONE)
        yield from ((name, None, broken) for broken in (b"", b"{", b"\xff\xfe\x00", raw[:200], b"[" * 50_000))


@pytest.mark.parametrize("operating", [HARMED, WHOLE], ids=["damaged-operates", "whole-operates"])
@pytest.mark.parametrize("task", TASKS)
def test_no_get_route_fails_whatever_is_damaged(asked, server, task, operating):  # noqa: F811
    client, base, project = asked(task)
    root = Path(project["models_dir"]) / HARMED
    with store.edit_job(project, HARMED) as entry:
        entry["evaluations"] = [later(project, entry, [dict(photoId=PHOTO, name="photo-0.png", missed=True)])]
        entry["comparisonScores"] = dict(k1=dict(models=[dict(
            model=HARMED, photos=[dict(photoId=PHOTO, missed=False, prediction="OK", verdict="OK", score=.9)])]))
    first = dict(store.job_entry(project, HARMED))
    # A classifier and a detector are loaded with their description, as with their weights: that file is no result.
    files = {name: (root / name).read_bytes() for name in stored_results.OWN_FILES
             if (root / name).is_file() and (name != "model_meta.json" or task == "segmentation")}
    operate(project, operating)
    urls = dict.fromkeys([*get_routes(server[0], base, HARMED), *get_routes(server[0], base, WHOLE)])
    # What a fixture without engines cannot answer for a whole result either says nothing about a damaged one.
    urls = [url for url in urls if client.get(url).status_code < 500]
    assert len(urls) > 100 and f"{base}/models/{HARMED}/evaluations/evaluation-1/missed" in urls
    every = list(damages(first, files))
    random.Random(26).shuffle(every)
    failed = {}
    for where, path, value in every[:int(os.environ.get("RESULT_SURVEY", "8"))]:
        with store.edit_job(project, HARMED) as entry:
            entry.clear()
            entry.update(copy.deepcopy(first) if where != "row" else changed(first, path, value))
        for name, raw in files.items():
            (root / name).write_bytes(raw if name != where else value if path is None
                                      else json.dumps(changed(json.loads(raw), path, value)).encode())
        for url in urls:
            answer = client.get(url)
            if answer.status_code >= 500:
                failed.setdefault((answer.status_code, url.replace(base, "")), []).append(
                    (where, path, "gone" if value is GONE else str(value)[:20]))
    assert failed == {}


def test_a_held_result_and_the_changed_folder_do_not_share_an_answer(asked):
    from backend.engine import model_files

    _, _, project = asked("anomaly")
    root = Path(project["models_dir"]) / WHOLE
    name = own_file("anomaly")
    original = stored_results.file(project, WHOLE, name)
    files = model_files.read(root)
    (root / name).write_text("[5]")
    assert stored_results.unread(project, WHOLE) == ("training",)
    with model_files.using(files):
        assert stored_results.unread(project, WHOLE) == ()
        assert stored_results.file(project, WHOLE, name) == original
    assert stored_results.unread(project, WHOLE) == ("training",)
