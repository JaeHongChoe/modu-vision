"""The three rules of the comparison of the customer journey (scripts/acceptance/customer_api.py), each with its own cases:
what no rule names is a difference, an answer is read strictly before it is compared, and things are matched one to one by
their identity in every project (docs/rebuild/customer-life-2026-12-30.md, section 8). All answers are synthetic."""
from copy import deepcopy
from datetime import datetime, timezone
import contextlib
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import tempfile
import time
from types import SimpleNamespace
import zipfile

from PIL import Image
import pytest

from backend.api.v2 import label_order, store
from backend.tests.test_api_v2 import server, wait  # noqa: F401
from backend.tests.test_closed_release_answers_2026_12_30 import comparison
from backend.tests.test_crosscheck_comparison_2026_12_30 import ADMIN, M, P, R, attempt, blob, compare, observe, queue  # noqa: F401
from backend.tests.test_crosscheck_verdict import project_of, stored_evaluation_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401
from scripts.acceptance import customer_api as life
from scripts.rebuild.installed_smoke import photo

SCRIPTS = Path(life.__file__).parent


# ---------- an answer is read strictly before it is compared, on either side

def file_of(image, kind="PNG", **options):
    out = io.BytesIO()
    image.save(out, kind, **options)
    return out.getvalue()


def archive(*names):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as bundle:
        for name in names:
            bundle.writestr(name, "x")
    return out.getvalue()


PNG = photo(400, "good")[0]
HTML = b"<!doctype html><html><body>error</body></html>"
GOOD = {"/access": b'{"users":[]}', "/decisions?format=jsonl": b'{"a":1}\n', "/decisions?format=csv": b"a,b\n1,2\n",
        "/photos/1/original": PNG, "/models/m/package": archive("a", "b"),
        "/inspections/r/archive": b'{"id":"r","archivedAt":null}', "/report-jobs/1/html": HTML,
        "/snapshots/1/export": b"a\n1\n", "/models/m/explanations/photos/1": PNG}


@pytest.mark.parametrize("path", GOOD)
def test_a_body_of_its_kind_is_read(path):
    assert life.unread("/api/v2" + P + path, GOOD[path]) is None


@pytest.mark.parametrize("path, body, said", [
    ("/access", b'{"users":[],"users":[]}', "names a key twice users"),
    ("/access", b'{"a":[{"verdict":"OK","verdict":"NG"}]}', "names a key twice verdict"),
    ("/access", HTML, "is no JSON"), ("/access", b"", "is no JSON"), ("/access", b'{"rate":NaN}', "is no JSON"),
    ("/access", b'{"code":"internal_error","message":"x"}', "tells an error with status 200"),
    ("/decisions?format=jsonl", b'{"a":1,"a":1}\n', "names a key twice a"), ("/decisions?format=jsonl", b"[1]\n", "is no lines of JSON"),
    ("/decisions?format=csv", HTML, "is no CSV"), ("/decisions?format=csv", b"a,a\n1,1\n", "names a column twice a"),
    ("/photos/1/original", HTML, "is no picture"), ("/photos/1/original", PNG[:200], "is no picture"),
    ("/models/m/package", HTML, "is no zip"), ("/inspections/r/archive", HTML, "is no JSON"), ("/report-jobs/1/html", b"{}", "is no HTML"),
    ("/models/m/explanations/photos/1", b'{"available":true,"available":false}', "names a key twice available")])
def test_the_same_unreadable_body_on_both_sides_is_no_agreement(tmp_path, monkeypatch, path, body, said):
    """Before: equal bytes were equal answers, whatever they were."""
    errors = []
    before = tmp_path / "before"
    before.mkdir()
    url = "/api/v2" + P + path
    for name, value in dict(urls=json.dumps([url]), events="[]", sorted="{}").items():
        (before / name).write_text(value)
    (before / "0").write_bytes(body)
    (before / "0.status").write_text("200")
    api = SimpleNamespace(origin="", http=SimpleNamespace(get=lambda url, timeout: SimpleNamespace(status_code=200, content=body)))
    for name, value in dict(root=tmp_path, step="compare", api=api, get=lambda path: dict(items=[]), fail=errors.append, service=lambda: None,
                            verify_passes=lambda copies: None, expected_copies=dict).items():
        monkeypatch.setattr(life, name, value, raising=False)
    life.snapshot("before", False)
    assert any(error.endswith(said) and "the earlier answer" not in error for error in errors), errors
    assert any(error.endswith("the earlier answer " + said) for error in errors), errors


def asked(tmp_path, monkeypatch, path, status, code, *, step="compare", task="classification"):
    """What the comparison says of an address that is refused in the same way before and after."""
    errors, before, url = [], tmp_path / "before", "/api/v2" + path
    before.mkdir()
    (tmp_path / "base").write_text(P)
    refused = json.dumps(dict(code=code, message="x")).encode()
    for name, value in dict(urls=json.dumps([url]), events="[]", sorted="{}").items():
        (before / name).write_text(value)
    (before / "0").write_bytes(refused)
    (before / "0.status").write_text(str(status))
    api = SimpleNamespace(origin="", http=SimpleNamespace(get=lambda url, timeout: SimpleNamespace(status_code=status, content=refused)))
    project = dict(id=P.rpartition("/")[2], name="a b c", task=task)
    for name, value in dict(root=tmp_path, step=step, api=api, get=lambda path: dict(items=[project]), fail=errors.append,
                            service=lambda: None, verify_passes=lambda copies: None, expected_copies=dict).items():
        monkeypatch.setattr(life, name, value, raising=False)
    life.snapshot("before", False)
    return [error for error in errors if "refused" in error]


@pytest.mark.parametrize("step", ["compare", "return", "restore-1", "reinstall"])
@pytest.mark.parametrize("path, status, code", [
    (P, 403, "forbidden"), (P + "/decisions", 404, "not_found"), (P + "/access", 401, "unauthorized"), (R + "/photos", 422, "invalid_request"),
    (P + "/label-drafts", 403, "forbidden"), (P + "/label-drafts", 422, "invalid_request"), (P + "/review/label-check", 403, "invalid_request"),
    (P + "/evaluation-sheet-preview", 409, "evaluation_sheet_unavailable"), ("/server/backups", 403, "forbidden")])
def test_the_same_refusal_on_both_sides_is_no_agreement(tmp_path, monkeypatch, step, path, status, code):
    assert asked(tmp_path, monkeypatch, path, status, code, step=step)


@pytest.mark.parametrize("path, status, code, task, step, right", [
    (P + "/label-drafts", 422, "invalid_task", "classification", "compare", True),
    (P + "/label-drafts", 422, "invalid_task", "detection", "compare", False),   # where boxes are drawn it has to be read
    (M + "/prelabel-calibration", 422, "detection_required", "segmentation", "compare", True),
    (M + "/prelabel-calibration", 422, "detection_required", "detection", "compare", False),
    (P + "/ocr/region-draft", 404, "not_found", "detection", "restore-2", True),
    (M + "/explanations/photos/1", 404, "not_found", "classification", "return", True),   # the published version draws fewer maps
    (M + "/explanations/photos/1", 404, "not_found", "classification", "restore-1", False),
    (P + "/line-response", 403, "line_not_offered", "classification", "reinstall", True),
    (P + "/line-response", 403, "line_not_offered", "classification", "return", False),
    (P + "/label-imports/folders", 422, "unsupported_task", "anomaly", "reinstall", True),
    (P + "/label-imports/folders", 422, "unsupported_task", "classification", "reinstall", False),
    (P + "/report-jobs/1", 404, "not_found", "classification", "reinstall", False)])   # the published data names this report
def test_a_refusal_with_a_reason_belongs_to_its_project_and_its_step(tmp_path, monkeypatch, path, status, code, task, step, right):
    assert (asked(tmp_path, monkeypatch, path, status, code, step=step, task=task) == []) is right


def test_a_report_made_after_the_backup_is_not_there_after_a_restore(tmp_path, monkeypatch):
    (tmp_path / "before").mkdir()
    (tmp_path / "before/urls").write_text(json.dumps(["/api/v2" + P + "/report-jobs/old"]))
    monkeypatch.setattr(life, "root", tmp_path, raising=False)
    monkeypatch.setattr(life, "step", "reinstall", raising=False)
    for name, right in (("new", True), ("old", False)):
        for form in ("", "/html", "/xlsx"):
            assert life.may_refuse(f"/api/v2{P}/report-jobs/{name}{form}", 404, "not_found", {}) is right


def test_a_file_twice_in_an_archive_is_refused(recwarn):
    assert life.unread("/api/v2" + M + "/package", archive("a", "a")) == "is no zip"


def test_a_preview_may_be_compressed_in_another_way_and_shows_the_same_photo():
    """The published previews halve the colour, those of this release do not. Every other photo of the same journey differs
    by more than that, and so do a black picture and a smaller one."""
    photos = [Image.open(io.BytesIO(photo(400 + i, kind)[0])) for i in range(6) for kind in ("good", "defect")]
    for i, one in enumerate(photos):
        for quality in (85, 90, 92):   # both releases save each preview at the same quality
            assert life.same_picture(file_of(one, "JPEG", quality=quality, subsampling=2), file_of(one, "JPEG", quality=quality, subsampling=0))
        for other in photos[i + 1:]:
            assert not life.same_picture(file_of(one, "JPEG", quality=90), file_of(other, "JPEG", quality=90)), i
    assert not life.same_picture(PNG, file_of(Image.new("RGB", photos[0].size)))
    assert not life.same_picture(PNG, file_of(photos[0].resize((96, 64))))


def test_the_map_of_a_decision_is_fetched(monkeypatch):
    url = "/api/v2" + M + "/explanations/photos/1"
    told = json.dumps(dict(available=True, mapUrl=url + "/map.png", reasonCode=None)).encode()
    monkeypatch.setattr(life, "step", "compare", raising=False)
    for before in (PNG, blob(dict(code="not_found")), blob(dict(code="explanation_unavailable"))):
        assert life.explained(life.MODEL + "/explanations/photos/*", before, told, url)
        assert not life.explained(life.MODEL + "/explanations/photos/*", before, told, url.replace("/1", "/2"))
    asked = []
    answers = [(200, PNG, True), (200, HTML, False), (422, b"{}", False), (200, file_of(Image.new("RGB", (2, 2)), "JPEG"), False)]
    for status, body, right in answers:
        def get(place, timeout):
            asked.append(place)
            return SimpleNamespace(status_code=status, content=body)
        monkeypatch.setattr(life, "api", SimpleNamespace(origin="", http=SimpleNamespace(get=get)), raising=False)
        assert life.drawn(url, told) is right
    assert {*asked} == {url + "/map.png"}


@pytest.mark.parametrize("part, evaluated, reason, right", [
    ("test", "test", "unrecorded", True), ("test", "test", "no_prediction", False), ("val", "test", "no_prediction", False),
    ("val", "test", "not_evaluated", True), ("test", "val", "not_evaluated", True), ("test", "test", "not_evaluated", False),
    ("val", "test", "unrecorded", False), ("test", "val", "no_prediction", False), (None, "test", "no_prediction", False),
    ("val", None, "no_prediction", False), ("val", "test", "photo_changed", False), ("test", "test", "time_limit", False)])
def test_a_map_that_was_drawn_is_only_missing_where_the_evaluation_says_why(monkeypatch, part, evaluated, reason, right):
    """The published version drew validation and test photos; its evaluation holds the calls of one of the two."""
    results = dict(split=evaluated, explanationPhotos=[dict(photoId="1", split=part)] if part else [])
    monkeypatch.setattr(life, "published", {M + "/results": results}.get)
    monkeypatch.setattr(life, "step", "compare", raising=False)
    told = blob(dict(available=False, mapUrl=None, reasonCode=reason, reason="표시할 수 없습니다."))
    assert life.explained(life.MODEL + "/explanations/photos/*", PNG, told, "/api/v2" + M + "/explanations/photos/1") is right


def catalogue(**model):
    return dict(models=[dict(dict(model="efficientnet_b0", engineAvailable=False, pretrainedChoices=[False], defaults={}, ranges={}), **model)])


def patience_catalogues():
    def entry(model, epochs, patience, limit, pretrained):
        return dict(model=model, engineAvailable=True, pretrainedChoices=[pretrained],
                    defaults=dict(epochs=epochs, patience=patience, pretrained=pretrained, warmStart=None),
                    ranges=dict(epochs=[1, 200], patience=[1, limit]))

    old = {
        P + "/training/catalogue": dict(task="detection", models=[
            entry("yolox_tiny", 36, 10, 50, False), entry("yolox_s", 36, 10, 50, True),
            entry("patch_resnet18", 36, 6, 30, True),
            dict(model="rfdetr_nano_obb", defaults=dict(epochs=8, pretrained=True), ranges=dict(epochs=[1, 200]))]),
        "/projects/c/training/catalogue": dict(task="classification", models=[entry("efficientnet_b0", 40, 5, 50, False)]),
        P + "/enhancement/catalogue": dict(task="image_enhancement", models=[
            dict(model="restoration", defaults=dict(epochs=8), ranges=dict(epochs=[1, 50]))]),
    }
    new = deepcopy(old)
    # Only the enhancement route serializes the shared response class, including its nulls.
    new[P + "/enhancement/catalogue"]["models"][0]["patienceWithWeights"] = None
    scratch, weighted = new[P + "/training/catalogue"]["models"][:2]
    for detector in (scratch, weighted):
        detector["patienceWithWeights"] = 10
        detector["ranges"]["patience"] = [1, 200]
    scratch["defaults"].update(epochs=42, patience=42)
    weighted["defaults"]["epochs"] = 42
    return old, new


@pytest.mark.parametrize("step", ["compare", "restore-1", "restore-2"])
def test_catalogue_patience_after_update(tmp_path, compare, step):  # noqa: F811
    old, new = patience_catalogues()
    (tmp_path / "compare").mkdir()
    for i, answer in enumerate(new.values()):
        (tmp_path / f"compare/{i}").write_bytes(blob(answer))
        (tmp_path / f"compare/{i}.status").write_text("200")
    assert compare(old, new, step=step) == []


def test_catalogue_patience_uses_the_published_number(compare):  # noqa: F811
    old, new = patience_catalogues()
    path = P + "/training/catalogue"
    old[path]["models"][0]["defaults"]["patience"] = 7
    new[path]["models"][0]["patienceWithWeights"] = 7
    assert compare(old, new) == []
    new[path]["models"][0]["patienceWithWeights"] = 10
    assert compare(old, new)


@pytest.mark.parametrize("path, index, field, wrong", [
    (P + "/training/catalogue", 0, "patienceWithWeights", 42),
    (P + "/training/catalogue", 0, "patienceWithWeights", life.ABSENT),
    (P + "/training/catalogue", 0, "defaults", 10),
    (P + "/training/catalogue", 1, "defaults", 42),
    (P + "/training/catalogue", 1, "ranges", [1, 50]),
    (P + "/training/catalogue", 2, "patienceWithWeights", 6),
    (P + "/training/catalogue", 2, "ranges", [1, 200]),
    (P + "/training/catalogue", 3, "patienceWithWeights", 10),
    ("/projects/c/training/catalogue", 0, "patienceWithWeights", 5),
    ("/projects/c/training/catalogue", 0, "defaults", 40),
    (P + "/enhancement/catalogue", 0, "patienceWithWeights", 10),
], ids=["other-weight", "missing", "scratch", "weighted", "range", "patch", "patch-range", "rotated",
        "classifier", "class-default", "enhancement"])
def test_catalogue_patience_rejects_one_wrong_value(compare, path, index, field, wrong):  # noqa: F811
    old, new = patience_catalogues()
    assert compare(old, new) == []
    model = new[path]["models"][index]
    if wrong is life.ABSENT:
        del model[field]
    elif field == "patienceWithWeights":
        model[field] = wrong
    else:
        model[field]["patience"] = wrong
    errors = compare(old, new)
    assert any(f".models[].{field}" in error for error in errors), errors


@pytest.mark.parametrize("step", ["compare", "restore-1", "restore-2"])
@pytest.mark.parametrize("shares, right", [
    ([.75, .25, 0.], True), ([.75, .25, 0], True), ([.75, .25, .01], False), ([.7, .3, 0.], False), ([.75, .25, False], False),
    ([.75, .25, None], False), ([.75, .25], False), ([.75, .25, 0., 0.], False), (None, False)])
def test_a_share_of_nothing_is_the_same_number_however_it_is_written(tmp_path, compare, step, shares, right):  # noqa: F811
    """A project of fewer than 30 photos: the published program answers [0.75,0.25,0], this one [0.75,0.25,0.0]."""
    path = P + "/training/catalogue"
    new = catalogue(defaults=dict(splitRatios=shares))
    (tmp_path / "compare").mkdir()   # a restore is held against the answer after the update as well: here the same one
    (tmp_path / "compare/0").write_bytes(blob(new))
    (tmp_path / "compare/0.status").write_text("200")
    errors = compare({path: catalogue(defaults=dict(splitRatios=[.75, .25, 0]))}, {path: new}, step=step)
    assert (errors == []) is right, errors


def test_the_shares_of_a_small_project_are_those_of_the_product():
    from backend.api.v2.splits import default_ratios
    assert json.dumps(list(default_ratios(12))) == "[0.75, 0.25, 0.0]"
    published_ones = [.75, .25, 0]
    assert [*life.changes(published_ones, list(default_ratios(12)))] == ["[]"]   # what the second hosted life said


@pytest.mark.parametrize("added, right", [
    (dict(defaults=dict(splitRatios=[.7, .15, .15])), True), (dict(defaults=dict(splitRatios=[.7, "x", .15])), False),
    (dict(defaults=dict(other=[1, 2])), False), (dict(fromNothing=dict(batchSize=8, labels=2, minimumSteps=1, photos=12, rounds=1)), True),
    (dict(fromNothing=dict(batchSize=8, labels=[2], minimumSteps=1, photos=12, rounds=1)), False), (dict(other=dict(inner=[1, 2])), False)])
def test_an_added_list_is_one_addition_and_its_elements_are_no_difference(compare, added, right):  # noqa: F811
    """Also a list inside an added object. The rule of the field reads what it holds; a field without a rule is refused by its name."""
    path = P + "/training/catalogue"
    old, new = catalogue(), catalogue(**added)
    assert all(place.endswith("+") and "[]" not in place.removeprefix(".models[]") for place in life.changes(old, new))
    errors = compare({path: old}, {path: new})
    assert (errors == []) is right, errors
    assert all(" adds " in error for error in errors)


@pytest.mark.parametrize("refused, right", [([], True), (["dent"], True), ([1], False), ("dent", False)])
def test_a_list_inside_an_added_object_is_read_by_the_rule_of_the_object(compare, refused, right):  # noqa: F811
    session = dict(state="reused", refused=refused, photos=2, defects=1, goods=1, differing=0, checkedAt=None)
    assert [*life.changes({}, dict(sessionReuse=session))] == [".sessionReuse+"]
    errors = compare({M + "/acceleration": {}}, {M + "/acceleration": dict(sessionReuse=session)})
    assert (errors == []) is right, errors
    assert all(" adds .sessionReuse" in error for error in errors)


READ = "2026-12-31T04:05:06.700000+00:00"
TODAY = P + "/review?summary=true&includeOtherProjects=true"


def shown(path, *read_at):
    """An answer of the page, with the time at which its figures were read where one is given."""
    told = dict(readAt=read_at[0]) if read_at else {}
    if path == TODAY:
        return dict(items=[], counts={}, otherProjects={}, unavailable={}, **told)
    return dict(items=[dict(dict(id="p", projectId="p", name="a goodbad b"), **told)])


@pytest.mark.parametrize("path, read_at, right", [
    *((path, read_at, right) for path in ("/projects", "/home") for read_at, right in (
        ((), True), ((READ,), True), (("soon",), False), ((7,), False), (("2026-12-31T04:05:06",), False))),
    ("/projects", (None,), False), ("/home", (None,), True),   # the list says it only of a busy project
    *((TODAY, read_at, right) for read_at, right in (
        ((), True), (({"p": READ},), True), (({"p": READ, "q": READ},), True), (({},), False), (({"p": None},), False), ((READ,), False)))])
def test_the_time_of_figures_of_a_moment_ago_is_named_where_a_project_can_be_busy(compare, path, read_at, right):  # noqa: F811
    errors = compare({path: shown(path)}, {path: shown(path, *read_at)})
    assert (errors == []) is right, errors
    assert all("readAt" in error for error in errors)


@pytest.mark.parametrize("path, first, second", [
    *((path, first, second) for path in ("/projects", "/home") for first, second in (
        ((), (READ,)), ((READ,), ()), ((READ,), (READ.replace("06", "09"),)))),
    ("/home", (None,), (READ,)), ("/home", (READ,), (None,)),
    (TODAY, (), ({"p": READ},)), (TODAY, ({"p": READ},), ()), (TODAY, ({"p": READ},), ({"q": READ},))])
def test_a_project_can_be_busy_after_the_update_or_after_the_restore_alone(tmp_path, compare, path, first, second):  # noqa: F811
    """A restore is held against the answer after the update: that a project was busy at one of the two moments is no difference."""
    (tmp_path / "compare").mkdir()
    (tmp_path / "compare/0").write_bytes(blob(shown(path, *first)))
    (tmp_path / "compare/0.status").write_text("200")
    assert compare({path: shown(path)}, {path: shown(path, *second)}, step="restore-1") == []
    other = shown(path, *second)
    other["items" if path == TODAY else "stoppedProjects"] = [dict(id="x")]
    assert any("differs from the answer after the update" in error for error in
               compare({path: shown(path)}, {path: other}, step="restore-1"))


# ---------- one to one, by identity, in every project

def text(**values):
    return dict(decisionId="a", project="p", verdict="불합격", humanVerdict="NG", photoHash="1") | values


@pytest.mark.parametrize("kept, sent, right", [
    ({}, {}, True), ({}, dict(verdict="재검"), False), ({}, dict(verdict="합격"), False),
    ({}, dict(photoHash="2"), False), ({}, dict(decisionId="b"), False), ({}, dict(humanVerdict="OK"), False),
    ({}, dict(noticeRevision=7), True), ({}, dict(noticeRevision=True), False), ({}, dict(reasons=["NG"]), False),
    (dict(reasons=["NG"], reasonDetails=[dict(code="NG", message="a")]), dict(reasonDetails=[dict(code="NG", message="b")]), True),
    (dict(reasons=["NG"], reasonDetails=[dict(code="NG", message="a")]), dict(reasonDetails=[dict(code="OK", message="b")]), False),
    (dict(score=1), dict(score=1.), False), (dict(score=1), dict(score=True), False), ({}, dict(reviewer="x"), False),
    (dict(verdict="합격", humanVerdict="OK"), dict(verdict="합격", humanVerdict="OK"), True),
    (dict(verdict="합격", humanVerdict="OK"), dict(verdict="합격", humanVerdict=None), False),
    (dict(verdict="합격", humanVerdict=None), dict(verdict="재검", humanVerdict=None), True),   # held by this release
    (dict(verdict="합격", humanVerdict=None), dict(verdict="재검", humanVerdict="OK"), False),
    (dict(verdict="합격", humanVerdict=None, modelVerdict="OK"), dict(verdict="재검", modelVerdict="NG"), False),
    (dict(verdict="합격", humanVerdict=None), dict(verdict="불합격", humanVerdict=None), False),
    (dict(verdict="재검", humanVerdict=None), dict(verdict="불합격", humanVerdict=None), False)])
def test_a_delivery_says_what_waited_under_its_number(kept, sent, right):
    kept = text(**kept)
    sent = dict(kept, **sent, delivery="1")
    backup, now = queue(texts=[[1, kept]]), queue(waiting=[], attempts=[attempt()])
    assert ("a notice arrived that says something else than the one that waited"
            in life.receipts_match(backup, now, [sent], 0)) is not right


def test_an_alert_keeps_its_facts_and_not_its_sentence():
    kept = dict(type="drift_watch", project="p", time="2026-12-30", photos=1, message="a")
    waited = queue(waiting=[[1, "drift_watch", 0, None]], texts=[[1, kept]])
    assert not life.says_otherwise(waited, 1, dict(kept, message="b", delivery="1"))
    for change in (dict(photos=2), dict(time="2026-12-29"), dict(day="new"), dict(photos=True), dict(message=""), dict(message=None)):
        assert life.says_otherwise(waited, 1, dict(kept, delivery="1", **change))


def test_a_pass_under_a_new_number_needs_a_person():
    now = queue(last=2, waiting=[], attempts=[attempt(2), attempt(1)])
    for human, right in (("OK", True), (None, False), ("NG", False)):
        events = [dict(delivery="1", decisionId="a"), dict(delivery="2", decisionId="b", verdict="합격", humanVerdict=human)]
        assert ("a pass went out that no person gave" in life.receipts_match(queue(), now, events, 0)) is not right


@pytest.mark.parametrize("later, right", [(text(), True), (text(verdict="합격", humanVerdict="OK"), False), (text(decisionId="b"), False)])
def test_a_later_number_says_the_same(later, right):
    row = [2, "decision", 0, later["decisionId"]]
    now = queue(last=2, waiting=[row], texts=[[2, later]])
    now["attempts"] = [[1, "2026-12-30T01:00:03Z", 1, None, "superseded", "decision"]]
    assert ("a waiting notice is lost" in life.notices_follow(queue(texts=[[1, text()]]), now, [])) is not right
    now["attempts"] = []   # nothing says that it took the place of number 1
    assert "a waiting notice is lost" in life.notices_follow(queue(texts=[[1, text()]]), now, [])


def test_what_arrived_accounts_for_the_same_record_only():
    now = queue(waiting=[], attempts=[])
    assert "a waiting notice is lost" in life.notices_follow(queue(), now, [dict(delivery="1", decisionId="b")])
    assert "a waiting notice is lost" in life.notices_follow(queue(), now, [dict(delivery="1", type="drift_alert", decisionId="a")])
    failed = queue(waiting=[], failed=[[1, "drift_alert"]])
    assert "a failed notice is lost" in life.notices_follow(failed, queue(waiting=[], failed=[[1, "certificate_ending"]]), [])


def test_receipts_between_the_snapshot_and_the_backup_have_their_attempts():
    """The attempts known when the receipts were counted decide which are new, not those of the later backup."""
    first = [1, "2026-12-30T01:00:01Z", 1, None, "timeout", "decision"]
    backup, now = queue(waiting=[[1, "decision", 1, "a"]], attempts=[first]), queue(waiting=[], attempts=[attempt(1, 2), first])
    twice = [dict(delivery="1", decisionId="a")] * 2
    assert not life.receipts_match(backup, now, twice, 0, [])
    assert life.receipts_match(backup, now, twice, 0, [first])


FAILED = [1, "2026-12-30T01:00:00Z", 1, None, "timeout", "decision"]


def two(**second):
    return queue(others=dict(q=queue(**second)))


OTHER = {
    "it lost a decision": (two(), two(waiting=[]), "a waiting notice is lost"),
    "it says another verdict": (two(bodies=[[1, "x"]]), two(bodies=[[1, "y"]]), "a waiting notice says something else"),
    "it is gone": (two(), queue(others={}), "the queue is gone"),
    "it joined": (queue(others={}), two(), "a project sends to a receiver that nobody registered"),
    "an attempt is gone": (two(attempts=[FAILED], waiting=[[1, "decision", 1, "a"]]), two(waiting=[[1, "decision", 1, "a"]]),
                              "the attempts do not continue those of the backup")}


@pytest.mark.parametrize("then, now, said", OTHER.values(), ids=OTHER)
def test_the_queue_of_every_project_is_followed(compare, tmp_path, monkeypatch, then, now, said):  # noqa: F811
    observe(tmp_path, monkeypatch, then, now, [])
    assert f"notices of project 1: {said}" in compare({}, {})
    observe(tmp_path, monkeypatch, then, then, [])
    assert compare({}, {}) == []


def test_a_receipt_counts_in_its_own_project(compare, tmp_path, monkeypatch):  # noqa: F811
    then, now = dict(two(), at=5), queue(waiting=[], attempts=[attempt()], others=dict(q=queue()))
    event = dict(delivery="1", decisionId="a", project="p", arrivedAt=6.)
    observe(tmp_path, monkeypatch, then, now, [event])
    assert compare({}, {}) == []
    gone = queue(waiting=[], attempts=[attempt()], others=dict(q=queue(waiting=[])))
    observe(tmp_path, monkeypatch, then, gone, [dict(event, project="q")])
    errors = compare({}, {})
    assert "notices of project 1: a notice arrived without an attempt of its own" in errors
    assert "notices: a recorded delivery did not arrive, or its notice still waits" in errors
    observe(tmp_path, monkeypatch, then, now, [event, dict(event, project="z")])
    assert "notices: one arrived for a project that has no queue" in compare({}, {})


def held(count, named):
    return dict(alerts=dict(heldAlerts=count, projectIdsByAlert=dict(heldAlerts=named), projectsWithIssues=len(named),
                            affectedProjects=[dict(id=one) for one in named]))


def test_the_page_of_the_server_names_the_projects_of_all_queues(tmp_path, monkeypatch):
    monkeypatch.setattr(life, "root", tmp_path, raising=False)
    (tmp_path / "base").write_text(P)
    alert = queue(address=False, waiting=[[1, "drift_alert", 0, None]])
    both = dict(alert, others=dict(q=alert))
    assert not life.notices_told(ADMIN, held(2, ["p", "q"]), both, both)
    for wrong in (held(1, ["p"]), held(2, ["p"]), held(2, ["p", "p"]), held(2, ["p", "z"])):
        assert life.notices_told(ADMIN, wrong, both, both)


@pytest.mark.parametrize("change", [
    dict(projectsWithIssues=0), dict(projectsWithIssues=2), dict(affectedProjects=[]), dict(affectedProjects=[dict(id="p"), dict(id="p")]),
    dict(copyNotices=0), dict(projectIdsByAlert={}), dict(projectIdsByAlert=dict(copyNotices=["p", "p"])), dict(projectIdsByAlert=dict(other=["p"])),
    dict(affectedProjects=[dict(id="p"), dict(id="q")], projectsWithIssues=2)])
def test_the_page_of_the_server_counts_what_it_lists(change):
    right = dict(copyNotices=1, projectsWithIssues=1, affectedProjects=[dict(id="p")], projectIdsByAlert=dict(copyNotices=["p"]))
    assert not life.miscounted(dict(alerts=right))
    assert life.miscounted(dict(alerts=dict(right, **change)))


@pytest.mark.parametrize("step", ["restore-1", "restore-2"])
def test_nothing_arrives_after_the_last_server_with_an_address_was_stopped(compare, tmp_path, monkeypatch, step):  # noqa: F811
    frozen, event = queue(address=False), dict(delivery="1", decisionId="a")
    observe(tmp_path, monkeypatch, frozen, frozen, [event])
    (tmp_path / f"{step}.received").write_text(json.dumps(event) + "\n")
    assert compare({}, {}, step=step) == []
    (tmp_path / f"{step}.received").write_text("")
    assert "notices: one arrived while no server knew the address" in compare({}, {}, step=step)


# ---------- the scripts

def shell(tmp_path, code):
    return subprocess.run(["bash", "-c", "set -euo pipefail\n" + code], cwd=tmp_path, capture_output=True, text=True, timeout=30)


@pytest.mark.parametrize("head, running, right", [("old", "old", True), ("new", "new", False), ("old", "new", False)])
def test_a_return_ends_at_the_published_version(tmp_path, head, running, right):
    script = (SCRIPTS / "customer_life.sh").read_text(encoding="utf-8")
    function = script[script.index("return_old() {"):script.index("\nrestore() {")]
    (tmp_path / "return-list.log").write_text("tool --accept-loss 0123456789abcdef now\n")
    done = shell(tmp_path, function + f"""
LIFE=$PWD src=$PWD old=old MV_RELEASE=new
systemctl() {{ :; }}
git() {{ echo {head}; }}
health() {{ echo {running}; }}
python3() {{ if [[ $2 == return-list ]]; then return 3; fi; }}
ready() {{ :; }}
api() {{ echo "api $*"; }}
upgrade() {{ echo upgrade; }}
fail() {{ echo FAILED; }}
return_old
echo finished
""")
    assert (done.returncode == 0) is right, done
    assert ("api serving published end\napi compare before\nupgrade\nfinished" in done.stdout) is right and ("FAILED" in done.stdout) is not right


def life_function(first, following):
    script = (SCRIPTS / "customer_life.sh").read_text(encoding="utf-8")
    return script[script.index(f"\n{first}() {{") + 1:script.index(f"\n{following}() {{") + 1]


COMMAND = "  MV_DATA=/home/somebody/data /home/somebody/modu-vision/.team-previous/tools/upgrade --return /home/somebody/modu-vision"


def after_interruption(tmp_path, line_at, answers_at=99):
    """The wait after a killed upgrade on a clock of its own: the journal holds the command from second ``line_at``."""
    script = (SCRIPTS / "customer_life.sh").read_text(encoding="utf-8")
    limit = next(line for line in script.splitlines() if line.startswith("RECOVERY_WAIT="))
    (tmp_path / "early").write_text(
        "Started Modu Vision team web server.\nTraceback in /home/somebody/modu-vision/deploy/prepared.py\n"
        "MV_ADMIN_PASSWORD=hunter\nhttps://10.1.2.3:9443 refused\n", encoding="utf-8")
    (tmp_path / "late").write_text(COMMAND + "\n", encoding="utf-8")
    return shell(tmp_path, f"""{limit}
{life_function("recovery", "listener")}
LIFE=$PWD step=kill-install
unset SECONDS; SECONDS=0
sleep() {{ SECONDS=$((SECONDS+$1)); }}
result() {{ echo "RESULT $step: $*"; }}
fail() {{ echo "FAILED $step: $*"; }}
health() {{ ((SECONDS >= {answers_at})) && echo revision; }}
systemctl() {{ echo ActiveState=activating; }}
journalctl() {{ [[ "$*" == *'--since @7'* ]] || exit 9; cat early; if ((SECONDS >= {line_at})); then cat late; fi; }}
recovery @7
echo "looked for $SECONDS s"
""")


def test_a_recovery_command_that_comes_after_five_seconds_is_waited_for(tmp_path):
    done = after_interruption(tmp_path, 5)
    assert done.returncode == 0 and "FAILED" not in done.stdout, done
    assert "recovery command in journal after 5s" in done.stdout and "looked for 5 s" in done.stdout


def test_a_recovery_command_that_never_comes_fails_and_shows_what_the_product_said(tmp_path):
    done = after_interruption(tmp_path, 99)
    said = done.stdout.splitlines()
    assert done.returncode == 0 and said[-1] == "looked for 30 s", done
    assert said[-2] == "FAILED kill-install: missing recovery command in journal"
    assert "RESULT kill-install: journal: Started Modu Vision team web server." in said
    assert "RESULT kill-install: journal: Traceback in [path]/prepared.py" in said
    assert any("4 lines, 2 of them may be shown" in line for line in said)
    assert not any(word in done.stdout for word in ("somebody", "hunter", "10.1.2.3"))


@pytest.mark.parametrize("answers_at, right", [(3, False), (99, True)])
def test_an_early_recovery_command_does_not_shorten_the_look_at_the_server(tmp_path, answers_at, right):
    done = after_interruption(tmp_path, 0, answers_at)
    assert done.returncode == 0 and "looked for 4 s" in done.stdout, done
    assert ("FAILED kill-install: answered before recovery" in done.stdout) is not right


@pytest.mark.parametrize("status_at, answers_at, retried, waited", [(6, 99, True, 6), (99, 2, False, 2), (99, 99, False, 15)])
def test_the_status_of_the_published_unit_is_waited_for(tmp_path, status_at, answers_at, retried, waited):
    (tmp_path / "deploy").mkdir()
    (tmp_path / "deploy/install-service").write_text("#!/bin/sh\n")
    (tmp_path / "deploy/install-service").chmod(0o755)
    (tmp_path / "modu-team.service").write_text("NoNewPrivileges=yes\nProtectKernelModules=yes\n")
    done = shell(tmp_path, f"""{life_function("register", "install_code")}
LIFE=$PWD units=$PWD origin=here MV_DATA=$PWD old=old
unset SECONDS; SECONDS=0
sleep() {{ SECONDS=$((SECONDS+$1)); }}
result() {{ echo "RESULT $*"; }}
fail() {{ echo "FAILED $*"; }}
git() {{ echo old; }}
health() {{ ((SECONDS >= {answers_at})); }}
systemctl() {{ if [[ $2 == show ]]; then if ((SECONDS >= {status_at})); then echo 218; else echo 0; fi; else echo "$2"; fi; }}
register
echo "waited $SECONDS s"
""")
    assert done.returncode == 0 and "FAILED" not in done.stdout and f"waited {waited} s" in done.stdout, done
    assert ("restart" in done.stdout.split()) is retried
    assert ("ProtectKernelModules" in (tmp_path / "modu-team.service").read_text()) is not retried


@pytest.mark.parametrize("fault", [None, "wrong pass", "other content", "a third pass"])
def test_the_copies_after_a_return_are_followed_by_photo_and_content(tmp_path, fault):
    script = (SCRIPTS / "upgrade_comparison.sh").read_text(encoding="utf-8")
    functions = script[script.index("copies() {"):script.index("\nrc=0; upgrade", script.index("copies_follow() {"))]
    folder = tmp_path / "out/검사본"
    for i in range(10):
        file = folder / ("합격" if i < 2 or fault == "a third pass" and i == 5 else "불합격") / f"{i}-{i}.png"
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(bytes([i]))
    (tmp_path / "photos").write_text("0-0.png\n1-1.png\n불합격\n", encoding="utf-8")
    (tmp_path / "log").write_text("합격 폴더의 사본 1장을 뺐습니다\n", encoding="utf-8")
    moved = 0 if fault == "wrong pass" else 1
    change = "printf x > 'out/검사본/합격/0-0.png'" if fault == "other content" else ":"
    done = shell(tmp_path, f"""root=$PWD
{functions}
copies_expected
mv 'out/검사본/합격/{moved}-{moved}.png' 'out/검사본/불합격/'
{change}
copies_follow log
echo finished""")
    assert ("finished" in done.stdout) is (fault is None), done


# ---------- what no rule names is a difference

RUNS = json.loads((Path(__file__).parent / "fixtures/held_passes_answers.json").read_text(encoding="utf-8"))
NO_LINE = json.loads((Path(__file__).parent / "fixtures/closed_release_answers.json").read_text(encoding="utf-8"))
REAL = [(name, path) for name, answers in (("held", RUNS), ("no line", NO_LINE)) for path in answers["compare"]
        if path in answers["before"]]


@pytest.fixture(params=["compare", "restore-1", "restore-2"])
def told(request, tmp_path, monkeypatch, capsys):
    def read(answers, path, change):
        refused = comparison(answers["before"], tmp_path, monkeypatch, capsys)
        assert refused("compare", answers["compare"]) == []
        new = deepcopy(answers["compare"])
        new[path] = change(new[path])
        return refused(request.param, new)
    return read


@pytest.mark.parametrize("value", [None, False, 0, "OK"])
@pytest.mark.parametrize("name, path", REAL)
def test_a_field_that_nobody_named_is_refused_in_every_answer(tmp_path, monkeypatch, capsys, name, path, value):
    """Also one that says nothing: whoever adds it says here what it is."""
    answers = RUNS if name == "held" else NO_LINE
    refused = comparison(answers["before"], tmp_path, monkeypatch, capsys)
    assert refused("compare", answers["compare"]) == []
    new = deepcopy(answers["compare"])
    if isinstance(body := new[path], str):
        if path.endswith("jsonl"):
            new[path] = "".join(json.dumps(dict(json.loads(line), surprise=value)) + "\n" for line in body.splitlines())
        else:
            head, *lines = body.splitlines()
            new[path] = "\n".join([head + ",surprise", *(line + "," + str(value or "") for line in lines)]) + "\n"
    else:
        body["surprise"] = value
    assert any("surprise+ no rule names" in line for line in refused("compare", new)), path


SPOILT = {
    "a bucket of an inspection": ("/projects/project1/inspections/run4", lambda body: body["counts"].update(SKIP=0)),
    "a verdict of a day": ("/projects/project1/drift", lambda body: body["days"][-1]["verdictMix"].update(새=0)),
    "a line of the queue": ("/projects/project1/review", lambda body: body["counts"].update(other=1)),
    "deep in a policy": ("/projects/project1/review/settings", lambda body: body["validationPolicy"]["counts"].update(ignored=1)),
    "in a point of the chart": ("/projects/project1/models/job_model1/evaluation-charts", lambda body: body["preview"]["sweep"][0].update(ok=1)),
    "beside a certification": ("/home", lambda body: body["items"][0]["passCriterion"]["certification"].update(until="2027")),
    "a certification that is met": ("/home", lambda body: body["items"][0]["passCriterion"]["certification"].update(cohort="test")),
    "a photo that a model of nobody judged": ("/projects/project1/drift", lambda body: body["days"][-1].update(otherModels=1)),
    "a record that nobody can read": ("/projects/project1/drift", lambda body: body["days"][-1].update(unreadableRecords=1)),
    "a zero that is no number": ("/projects/project1/drift", lambda body: body["days"][-1].update(unreadableRecords=False)),
    "another reason of a photo": ("/projects/project1/inspections/run4/photos", lambda body: next(
        row for row in body["items"] if row["verdict"] == "NG").update(returnedFor="record_unmatched"))}


@pytest.mark.parametrize("path, change", SPOILT.values(), ids=SPOILT)
def test_an_addition_with_a_name_has_its_value(told, path, change):
    def spoil(body):
        change(body)
        return body
    assert told(RUNS, path, spoil)


def row(**values):
    return dict(id=1, decision=None, decisionRevision=0, verdict="NG") | values


DAY = P + "/decision-summary?start=2026-12-30T00:00:00Z&end=2026-12-31T00:00:00Z"
ADDS = {
    "a pass is offered": ("/capabilities", {}, dict(automaticPass=dict(offered=True, message=None))),
    "it is not offered in other words": ("/capabilities", {}, dict(automaticPass=dict(offered=False, message="soon"))),
    "and one key more": ("/capabilities", {}, dict(line=dict(offered=False, message=life.LINE_CLOSED, trial=True))),
    "fewer projects than before": ("/home", dict(items=[]), dict(places=1)),
    "a project that did not start": ("/projects", dict(items=[]), dict(stoppedProjects=[dict(id="x")])),
    "another threshold": (P, dict(reviewThreshold=.6), dict(defaultReviewThreshold=.5)),
    "a record in no count": (DAY, dict(passed=0, waiting=0), dict(uncounted=1)),
    "more passes than there are": (DAY, dict(passed=0, waiting=0), dict(humanPasses=dict(unknownScale=1))),
    "a receiver is asked for that nobody registered": (P + "/decision-webhook", dict(enabled=False), dict(reentryRequired=True)),
    "photos of a line": (P + "/disk-usage", dict(bytes={}), dict(bytes=dict(linePhotos=1))),
    "a loss of the ledger": (P + "/operations-status", dict(lineKeys=[]), dict(ledgerLoss=dict(foundAt="x", hadAddress=False))),
    "an inspection left out": (P + "/operations-status", dict(lineKeys=[]), dict(omittedInspectionCount=1)),
    "a photo of another file": (R + "/photos/1/view", dict(width=1), dict(photoContent="0" * 64)),
    "a model that may not inspect": (P + "/models", dict(items=[dict(id="m", metrics={})]),
                                     dict(items=[dict(id="m", metrics={}, inspectionRefusal=dict(reason="box_limit"))])),
    "misses that the name does not count": (P + "/models", dict(items=[dict(id="m", metrics=dict(test=dict(missed=2)))]),
                                            dict(items=[dict(id="m", metrics=dict(test=dict(missed=2, misclassifiedDefects=1)))])),
    "a lower number of known misses": (M + "/designation-preview", dict(candidate=dict(missed=2)),
                                       dict(candidateMisses=dict(missed=1, misclassifiedDefects=0, missedLocations=0))),
    "a folder too many": (P + "/inspection-folders", dict(input=["a"], output=[]), dict(inputMarks=dict(a="0" * 64, b="1" * 64))),
    "a copy in the pass folder that nobody speaks of": (P + "/operations-status", dict(lineKeys=[]), dict(passCopyIssues=None)),
    "a second copy that no record names": (P + "/operations-status", dict(lineKeys=[]), dict(passCopyIssues=dict(unlisted=2, items=[]))),
    "a receiver is missed after an update": (P + "/operations-status", dict(lineKeys=[]), dict(
        receiverReentry=dict(heldCount=0, message="판정 통보 수신 주소가 복원되지 않았습니다. 주소와 서명 암호를 다시 등록해 주십시오."))),
    "a certificate that names no miss": (M + "/routing-forecast", dict(held=True, stored=dict(split="test", missed=0)), dict(
        stored=dict(split="test", missed=0, certification=dict(met=False, cohort="test", reason="missed", notice="x")))),
    "a first answer of a record that nobody decided": (P + "/decisions", dict(items=[dict(verdict="재검", overrideHistory=[])]), dict(
        items=[dict(verdict="재검", overrideHistory=[], firstAnswer=dict(verdict="합격", reasonDetails=[]))])),
    "no first answer of a decided record": (P + "/decisions", dict(items=[dict(verdict="불합격", overrideHistory=[dict(revision=1)])]), dict(
        items=[dict(verdict="불합격", overrideHistory=[dict(revision=1)], firstAnswer=None)])),
    "a reject that is forgotten": (R + "/photos", dict(items=[row(decision="NG", verdict="NG")]),
                                   dict(items=[row(decision="NG", verdict="NG", rejectedBefore=False)])),
    "an undo that nobody made": (R + "/photos", dict(items=[row()]), dict(items=[row(undoneToRecheck=True)])),
    "a kind that has no photo": (P + "/photos/counts", dict(counts=dict(labels=dict(a=1))), dict(
        counts=dict(labels=dict(a=1), labelOrder=["a", "b"]))),
    "defects that no photo is": (P + "/training/estimate", {}, dict(heldOutOutlook=dict(
        changeable=True, defects=1, notShown=life.NOT_SHOWN, now=dict(
            ratios=[.8, .2, 0], trainPhotos=4, trainDefects=2, validationDefects=1, testDefects=0)))),
    "a session that differs": (M + "/acceleration", {}, dict(sessionReuse=dict(
        state="differs", refused=[], photos=2, defects=1, goods=1, differing=1, checkedAt=None))),
    "a share of tests without a reason": (P + "/training/estimate", {}, dict(singleReason="from_nothing")),
    "the map of another photo": (M + "/results", dict(explanationPhotos=[dict(photoId="1")]), dict(
        explanationPhotos=[dict(photoId="1", explanationUrl="/api/v2" + M + "/explanations/photos/2")])),
    "a folder that is confirmed by itself": (P + "/inspection-folders", dict(input=[], output=["a"]), dict(outputHolds=dict(a=None))),
    "an old backup is damaged": ("/server/backups", {}, dict(files=dict(count=1, bytes=1, keptCount=0, keptBytes=0, damaged=[{}])))}


@pytest.mark.parametrize("path, old, new", ADDS.values(), ids=ADDS)
def test_a_named_addition_that_says_something_else_is_refused(compare, path, old, new):  # noqa: F811
    errors = compare({path: old}, {path: {**old, **new}})
    assert any(" adds ." in error for error in errors), errors


RIGHT = {
    "/capabilities": ({}, dict(automaticPass=dict(offered=False, message=life.PASS_CLOSED), line=dict(offered=False, message=life.LINE_CLOSED))),
    "/home": (dict(items=[]), dict(places=0, stoppedProjects=[], uncounted=[])),
    P: (dict(reviewThreshold=.6), dict(defaultReviewThreshold=.6, modelFilesChangedAt=None)),
    P + "/decision-webhook": (dict(enabled=True), dict(reentryRequired=False)),
    P + "/operations-status": (dict(lineKeys=[]), dict(receiverReentry=None, watchBehindLimitSeconds=300)),
    P + "/decisions": (dict(items=[dict(verdict="불합격", overrideHistory=[dict(revision=1)])]), dict(
        items=[dict(verdict="불합격", overrideHistory=[dict(revision=1)], firstAnswer=dict(verdict="재검", reasonDetails=[]))])),
    P + "/photos/counts": (dict(counts=dict(labels=dict(a=1, b=2))), dict(
        counts=dict(labels=dict(a=1, b=2), labelOrder=["a", "b"], importedLabels={}))),
    P + "/training/estimate": ({}, dict(singleReason=None, fromNothing=None, evaluationSample=dict(
        split="val", good=0, defects=1, minimum=5, passMinimum=None))),
    M + "/acceleration": ({}, dict(earlierApproval=None, sessionReuse=dict(
        state="unchecked", refused=[], photos=0, defects=0, goods=0, differing=0, checkedAt=None))),
    P + "/models": (dict(items=[dict(id="m", metrics=dict(test=dict(missed=2)))]),
                    dict(items=[dict(id="m", inspectionRefusal=None, metrics=dict(test=dict(missed=2, misclassifiedDefects=2, earlierMissed=2)))])),
    P + "/inspection-folders": (dict(input=["a"], output=[]), dict(inputMarks=dict(a="0" * 64), outputMarks={}, inputs=[
        dict(name="a", path="x", unreadable=False, training=None, output=False)]))}


@pytest.mark.parametrize("step, right", [("compare", True), ("return", False), ("reinstall", False)])
@pytest.mark.parametrize("path", RIGHT)
def test_only_the_update_and_a_restore_after_it_add_anything(compare, path, step, right):  # noqa: F811
    old, new = RIGHT[path]
    errors = [error for error in compare({path: old}, {path: {**old, **new}}, step=step) if " adds ." in error]
    assert (errors == []) is right, errors


def labels(form, marked=True, **added):
    """An export of one photo, with a box of the kind ``pit`` at (0, 0) or without a mark."""
    photo = dict(id=1, photoId="a", file_name="images/a.png", reviewed=True, width=2, height=2, **added)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as bundle:
        bundle.writestr("photos.json", json.dumps([photo]))
        if form == "coco":
            bundle.writestr("annotations.json", json.dumps(dict(images=[photo], categories=[dict(id=0, name="pit")], annotations=[
                dict(id=1, image_id=1, category_id=0, bbox=[0, 0, 1, 1])] * marked)))
        elif form == "yolo":
            bundle.writestr("classes.txt", "pit")
            bundle.writestr("labels/a.txt", "0 0.25 0.25 0.5 0.5" * marked)
        elif form == "labelme":
            bundle.writestr("images/a.json", json.dumps(dict(shapes=[dict(label="pit", shape_type="rectangle", points=[[0, 0], [1, 1]])] * marked)))
    return out.getvalue()


@pytest.mark.parametrize("form", ["coco", "yolo"])
@pytest.mark.parametrize("added, right", [
    (dict(sha256="0" * 64), True), (dict(sha256="0" * 64, reviewedBy="a", reviewedAt="2026-12-30T00:00:00Z"), True),
    (dict(sha256="0" * 63), False), (dict(ignored=True), False), (dict(ignored=None), False), (dict(reviewedBy="a"), False),
    (dict(boxAuthors=[dict(cls="pit", x=0, y=0, w=1, h=1, createdBy="a", createdAt="2026-12-30T00:00:00Z")]), True),
    (dict(boxAuthors=[dict(cls="pit", verdict="OK")]), False)])
def test_an_export_of_labels_adds_only_where_they_come_from(monkeypatch, form, added, right):
    monkeypatch.setattr(life, "step", "compare", raising=False)
    assert life.same_labels(labels(form), labels(form, **added)) is right
    monkeypatch.setattr(life, "step", "return", raising=False)
    assert not life.same_labels(labels(form), labels(form, **added))


@pytest.mark.parametrize("form", ["coco", "yolo", "labelme"])
def test_a_marked_photo_is_not_confirmed_as_empty(monkeypatch, form):
    monkeypatch.setattr(life, "step", "compare", raising=False)
    assert life.same_labels(labels(form, False), labels(form, False, confirmedEmpty=True))
    assert not life.same_labels(labels(form), labels(form, confirmedEmpty=True))
    assert not life.same_labels(labels("none"), labels("none", confirmedEmpty=True))   # no file says that it has no mark


@pytest.mark.parametrize("form", ["coco", "yolo", "labelme"])
@pytest.mark.parametrize("change, right", [({}, True), (dict(cls="dent"), False), (dict(x=1), False), (dict(w=2), False)])
def test_a_box_with_an_author_is_one_of_the_marks(monkeypatch, form, change, right):
    monkeypatch.setattr(life, "step", "compare", raising=False)
    author = dict(cls="pit", x=0, y=0, w=1, h=1, createdBy="a", createdAt="2026-12-30T00:00:00Z") | change
    assert life.same_labels(labels(form), labels(form, boxAuthors=[author])) is right
    assert not life.same_labels(labels(form), labels(form, boxAuthors=[author] * 2))


@pytest.mark.parametrize("told, right", [(dict(heldCount=0, message=None), False), (None, False), ("the product", True)])
def test_a_restored_project_asks_for_the_receiver_it_had(tmp_path, monkeypatch, told, right):
    """The page of the operation of a project whose receiver was registered, after a restore. Every other project says nothing."""
    monkeypatch.setattr(life, "step", "restore-1", raising=False)
    monkeypatch.setattr(life, "published", {P + "/decision-webhook": dict(enabled=True), "/projects/q/decision-webhook": dict(enabled=False)}.get)
    said = dict(heldCount=0, message=life.RECEIVER_REENTRY)
    rule, url = life.ADDED[life.PROJECT + "/operations-status"][".receiverReentry"], "/api/v2{}/operations-status"
    assert rule(said if right else told, {}, (), url.format(P)) is right
    assert rule(None, {}, (), url.format("/projects/q")) and not rule(said, {}, (), url.format("/projects/q"))
    page = dict(retryingAlerts=[], receiverReentry=None)   # a project without a receiver: read before, and no reason to stop
    empty = queue(waiting=[], address=False)
    assert life.notices_told(life.PROJECT + "/operations-status", page, empty, empty) == set()


def test_the_copy_that_no_record_names_is_told_once(tmp_path, monkeypatch):
    """After the update the operator reads of the one copy in the pass folder of the project of the journey, and nobody else does."""
    (tmp_path / "base").write_text(P)
    (tmp_path / "copy").write_text(json.dumps(["run", "copies"]))
    monkeypatch.setattr(life, "root", tmp_path, raising=False)
    item = dict(state="unlisted", run="", publication="", photoId=0, folderChanged=False, inPassFolder=False, warnsPhoto=False, finding=1,
                at="2026-12-30T01:00:00Z", file="copies/합격", folder="검사", place="합격", cause=None, name=None,
                other=None, path=None, reason=None, target=None)
    numbers = dict.fromkeys(("missing", "waiting", "released", "unconfirmed", "unclear", "found", "elsewhere", "foreign", "replaced", "noted",
                             "folderChanged", "inPassFolder", "warnsPhoto", "passFolderMissing", "moved", "acknowledged"), 0)
    told = dict(numbers, unlisted=1, settingsUnreadSince=None, notCompared=None, next=None, items=[item])

    def right(value, project=P):
        return life.ADDED[life.PROJECT + "/operations-status"][".passCopyIssues"](value, {}, (), f"/api/v2{project}/operations-status")
    monkeypatch.setattr(life, "step", "compare", raising=False)
    assert right(told) and right(None, "/projects/q") and not right(None) and not right(told, "/projects/q")
    assert not right(told | dict(items=[item | dict(inPassFolder=True)]))
    assert not right(told | dict(items=[item | dict(warnsPhoto=True)]))
    assert not right(told | dict(warnsPhoto=1))
    assert not right(told | dict(passFolderMissing=1))
    assert not right(told | dict(items=[item | dict(passFolderMissing=False)]))
    for wrong in (dict(unlisted=2), dict(missing=1), dict(items=[]), dict(items=[item, item]), dict(items=[item | dict(file="other/합격")])):
        assert not right(told | wrong), wrong
    monkeypatch.setattr(life, "step", "restore-1", raising=False)
    assert right(None) and not right(told)


def test_the_table_of_the_additions_speaks_of_routes_that_exist():
    """Its sentences are asked of the product in test_life_sentences_2026_12_30.py."""
    root = Path(__file__).parents[2]
    contract = {re.sub(r"\{[^}]*\}", "*", path) for path in re.findall(
        r'"GET (/api/v2[^"]*)"', (root / "web/src/api/generated.ts").read_text(encoding="utf-8"))}
    assert life.ADDED.keys() - {life.PROJECT + "/photos/*"} <= contract   # /photos/counts, as ``grouped`` spells it
    assert life.PROJECT + "/photos/counts" in contract


# ---------- after the second reading (section 9): a notice is followed from the snapshot, by its content, and a value that follows
# from stored facts is derived

DRIFT = dict(type="drift_alert", project="p", day="2026-12-30", modelId="m", metric="volume", value=8, threshold=5)


def filed(**notices):
    """The keys of a queue that hold the text of each notice."""
    texts = [[int(number.lstrip("n")), body] for number, body in notices.items()]
    return dict(texts=texts, bodies=[[number, life.digest(body)] for number, body in texts])


LOST = {
    "a decision": (queue(), queue(waiting=[]), [], "a waiting notice is lost"),
    "a decision whose event was there before the snapshot": (
        queue(), queue(waiting=[]), [dict(delivery="1", decisionId="a")], "a waiting notice is lost"),
    "a failed alert": (queue(failed=[[1, "drift_alert"]], waiting=[]), queue(waiting=[]), [], "a failed notice is lost"),
    "the text of a decision": (queue(**filed(n1=text())), queue(**filed(n1=text(verdict="합격"))), [], "a waiting notice says something else"),
    "the text of a failed alert": (queue(waiting=[], failed=[[1, "drift_alert"]], **filed(n1=DRIFT)),
                                   queue(waiting=[], failed=[[1, "drift_alert"]], **filed(n1=dict(DRIFT, value=1))), [],
                                   "a waiting notice says something else"),
    "an attempt": (queue(waiting=[[1, "decision", 1, "a"]], attempts=[FAILED]), queue(), [], "the attempts do not continue those of the backup"),
    "a decision of another project": (two(), two(waiting=[]), [], "a waiting notice is lost"),
    "another project": (two(), queue(others={}), [], "the queue is gone"),
    "an alert that failed without a first failure": (queue(waiting=[[1, "drift_alert", 9, None]], **filed(n1=DRIFT)), queue(
        waiting=[], failed=[[1, "drift_alert"]], **filed(n1=DRIFT)), [], "a notice failed without a first failure")}


def backed_up(tmp_path, monkeypatch, live, held, events, before=0):
    errors, folder = [], tmp_path / "before"
    folder.mkdir()
    (tmp_path / "base").write_text(P)
    (tmp_path / "received").write_text("".join(json.dumps(event) + "\n" for event in events))
    (folder / "arrived").write_text(str(before))
    if live is not None:
        (folder / "notices").write_text(json.dumps(live))
    for name, value in dict(root=tmp_path, step="backup", fail=errors.append, notices_in=lambda source: held).items():
        monkeypatch.setattr(life, name, value, raising=False)
    life.keep_notices("before", tmp_path)
    assert json.loads((tmp_path / "before.notices").read_text()) == held
    return errors


@pytest.mark.parametrize("live, held, events, said", LOST.values(), ids=LOST)
def test_a_backup_that_loses_a_notice_is_no_baseline(tmp_path, monkeypatch, live, held, events, said):
    held = dict(held, address=False)
    errors = backed_up(tmp_path, monkeypatch, live, held, events, before=len(events))
    assert any(error.endswith(": " + said) for error in errors), errors


@pytest.mark.parametrize("live, held, events", [
    (queue(), queue(), []), (two(), two(), []), (queue(waiting=[]), queue(waiting=[], last=1), []),
    (queue(at=5), queue(waiting=[], attempts=[attempt()]), [dict(delivery="1", decisionId="a", arrivedAt=6.)]),   # before the backup
    (queue(waiting=[[1, "drift_alert", 9, None]], **filed(n1=DRIFT)),   # it failed for good, with the sentence of now
     queue(waiting=[], failed=[[1, "drift_alert"]], retried=[1], **filed(n1=DRIFT)), [])])
def test_a_backup_keeps_the_queue_as_it_was(tmp_path, monkeypatch, live, held, events):
    assert backed_up(tmp_path, monkeypatch, live, dict(held, address=False), events) == []


def test_without_the_queue_of_the_snapshot_nothing_can_be_told(tmp_path, monkeypatch, compare):  # noqa: F811
    (tmp_path / "url").write_text("x")
    assert "notices: no queue of the backup to hold them against" in compare({}, {})


@pytest.mark.parametrize("held, live, events, said", [
    (queue(), queue(waiting=[]), [], "a waiting notice is lost"), (two(), two(waiting=[]), [], "a waiting notice is lost"),
    # Number 1 was a test of an earlier server, long ago. Nothing says that this decision arrived.
    (queue(), queue(waiting=[]), [dict(delivery="1", decisionId="a")], "a waiting notice is lost"),
    (queue(), queue(), [], None), (queue(**filed(n1=text())), queue(**filed(n1=text())), [dict(delivery="1", type="test")], None),
    (queue(at=5), queue(waiting=[], attempts=[attempt()]), [dict(delivery="1", decisionId="a", arrivedAt=6.)], None),
    # The number arrived under an earlier server; the time says so, or nobody knows when.
    *((queue(at=5), queue(waiting=[], attempts=[attempt()]), [dict(delivery="1", decisionId="a", **when)], "a waiting notice is lost")
      for when in (dict(arrivedAt=4.), {}, dict(arrivedAt=True)))])
def test_a_backup_before_the_snapshot_is_held_against_it(tmp_path, monkeypatch, held, live, events, said):
    """The removal: customer_life.sh reads its backup first and saves the answers of the server after it."""
    script = (SCRIPTS / "customer_life.sh").read_text(encoding="utf-8")
    assert script.index("api notices retained") < script.index("api save retained")
    assert script.index("api save before") < script.index("api notices before")
    errors = []
    (tmp_path / "base").write_text(P)
    (tmp_path / "url").write_text("x")
    (tmp_path / "received").write_text("".join(json.dumps(event) + "\n" for event in events))
    monkeypatch.setenv("MV_DATA", str(tmp_path))
    queues = iter([dict(held, address=False), live])
    for name, value in dict(root=tmp_path, step="remove", fail=errors.append, notices_in=lambda source: next(queues), routes=lambda: [],
                            get=lambda path: dict(items=[]), service=lambda: None, verify_passes=lambda copies: None).items():
        monkeypatch.setattr(life, name, value, raising=False)
    life.keep_notices("retained", tmp_path)
    assert errors == []
    life.snapshot("retained", True)
    assert errors == ([f"notices in the backup{' of another project' if 'others' in held else ''}: {said}"] if said else [])


@pytest.mark.parametrize("repaired", [True, False])
def test_the_journey_shows_a_number_key_that_moved(server, tmp_path, monkeypatch, repaired):  # noqa: F811
    """The project that the journey makes, as the published version leaves it, read by the product with the repair and without."""
    app, client = server

    def v2(method, path, **kwargs):
        return client.request(method, "/api/v2" + path, **kwargs).raise_for_status().json()

    def import_photos(base, files, paths):
        reply = client.post(f"/api/v2{base}/imports", files=[("files", one) for one in files], data=dict(relativePaths=paths))
        assert wait(client, base.rpartition("/")[2], reply.raise_for_status().json()["id"])["state"] == "done"

    for name, value in dict(api=SimpleNamespace(v2=v2, import_photos=import_photos), photo=photo, step="work").items():
        monkeypatch.setattr(life, name, value, raising=False)
    path = life.numbered() + "/photos/counts"
    told = client.get("/api/v2" + path).json()
    before = dict(told, counts={key: value for key, value in told["counts"].items() if key not in ("labelOrder", "importedLabels")})
    project = project_of(app, path.split("/")[2])
    with sqlite3.connect(store.v2_dir(project) / "catalog.sqlite") as db:
        db.execute("DROP TABLE label_order")
    db.close()
    folder, errors = tmp_path / "before", []
    folder.mkdir()
    for name, body in {"urls": ["/api/v2" + path], "events": [], "sorted": {}, "0": before, "0.status": 200}.items():
        (folder / name).write_text(json.dumps(body))

    def read(url, timeout):
        with monkeypatch.context() as without:   # only the server is without the repair: the comparison asks the function too
            if not repaired:
                without.setattr(label_order, "shown_before", list)
            return client.get(url)
    http = SimpleNamespace(get=read)
    for name, value in dict(root=tmp_path, step="compare", api=SimpleNamespace(origin="", http=http), get=lambda path: dict(items=[]),
                            service=lambda: None, fail=errors.append, verify_passes=lambda copies: None, expected_copies=dict).items():
        monkeypatch.setattr(life, name, value, raising=False)
    life.snapshot("before", False)
    assert (errors == []) if repaired else any(".counts.labelOrder+" in error for error in errors), errors


@pytest.mark.parametrize("step", ["compare", "return", "restore-1", "restore-2", "reinstall"])
@pytest.mark.parametrize("body, change", [
    (text(), dict(verdict="합격", humanVerdict="OK")), (text(), dict(verdict="재검")), (text(name="a.png"), dict(name="b.png")),
    (DRIFT, dict(value=1)), (DRIFT, dict(more=1))])
def test_the_text_of_a_notice_is_held_against_every_server(compare, tmp_path, monkeypatch, step, body, change):  # noqa: F811
    kind, said = body.get("type", "decision"), "a notice arrived that says something else than the one that waited"
    frozen = step.startswith("restore")
    waited = queue(waiting=[[1, kind, 0, body.get("decisionId")]], address=not frozen, at=5, **filed(n1=body))
    body = dict(body, noticeRevision=1) if step == "reinstall" and kind == "decision" else body   # this release sent it
    now = waited if frozen else queue(waiting=[], attempts=[[*attempt()[:-1], kind]])
    observe(tmp_path, monkeypatch, waited, now, [dict(body, delivery="1", arrivedAt=6.)])
    assert compare({}, {}, step=step) == []
    if not frozen:   # it arrived before the boundary: that does not say what became of the one that waited then
        observe(tmp_path, monkeypatch, waited, now, [dict(body, delivery="1", arrivedAt=4.)])
        assert "notices: a waiting notice is lost" in compare({}, {}, step=step)
    observe(tmp_path, monkeypatch, waited, now, [dict(body, delivery="1", **change)])
    assert f"notices: {said}" in compare({}, {}, step=step)


@pytest.mark.parametrize("body", [text(verdict="재검", humanVerdict=None, reasons=["NG"], score=.5, policy=dict(threshold=.5), time="t"), DRIFT])
def test_each_fact_of_the_queue_arrives(body):
    waited, sent = queue(**filed(n1=body)), dict(body, delivery="1")
    assert not life.says_otherwise(waited, 1, sent)
    for key in body:
        assert life.says_otherwise(waited, 1, {one: value for one, value in sent.items() if one != key}), key


def test_the_facts_are_those_that_the_product_sends():
    """No list of them stands in the comparison: every field that leaves is asked of notice_body, also below a field."""
    from backend.api.v2 import notice_body
    kept = {key: f"{key} of the record" for key, below in notice_body.DECISION.items() if below is None} | dict(memo="stays")
    assert life.named_body(kept) == notice_body.decision(kept) and "memo" not in life.named_body(kept)
    for kind, fields in notice_body.ALERTS.items():
        kept = {key: f"{key} of the notice" for key in fields} | dict(type=kind, memo="stays")
        assert life.named_body(kept) == notice_body.alert(kept) and "memo" not in life.named_body(kept)


@pytest.mark.parametrize("step", ["compare", "return", "restore-2"])
def test_a_photo_that_was_no_pass_never_arrives_as_one(compare, tmp_path, monkeypatch, step):  # noqa: F811
    """Whatever the number is: also for a decision that had not waited."""
    old = {P + "/decisions": dict(items=[dict(decisionId="a", verdict="불합격", reasons=["NG"]), dict(decisionId="b", verdict="합격", reasons=["HUMAN"])])}
    idle = queue(waiting=[], last=0, address=not step.startswith("restore"), opened="2026-12-30T01:00:00+00:00")
    for decision, verdict, right in (("a", "합격", False), ("a", "OK", False), ("a", "불합격", True), ("b", "합격", True), ("c", "합격", False)):
        observe(tmp_path, monkeypatch, idle, idle, [dict(delivery="3", decisionId=decision, verdict=verdict, humanVerdict=verdict, arrivedAt=1.)])
        said = [error for error in compare(old, old, step=step) if "as a pass" in error]
        assert (not said) is right, (decision, verdict)


def retried(number=1, kind="drift_alert", attempts=1):
    return dict(lineKeys=[], retryingAlerts=[dict(deliveryId=number, type=kind, attempts=attempts)])


@pytest.mark.parametrize("answer, right", [
    (retried(), True), (retried(attempts=2), False), (retried(kind="low_disk_space"), False), (retried(2), False), (retried(3), True),
    (retried(3, attempts=2), False), (retried(4), False), (retried(5), False), (retried(6, "backup_failed", 3), False),
    (retried(6, "backup_failed", 11), False), (retried(attempts=True), False), (retried(attempts=-1), False)])
def test_an_alert_that_is_tried_again_is_one_of_the_queue(tmp_path, monkeypatch, answer, right):
    """1 waits, 3 was delivered at its second attempt, 4 is a decision, 5 nobody knows, and of 6 there is only a receipt:
    nothing says that it failed before."""
    monkeypatch.setattr(life, "root", tmp_path, raising=False)
    (tmp_path / "base").write_text(P)
    alert = [1, "drift_alert", 1, None]
    before = queue(waiting=[alert], last=1, retried=[1])
    now = queue(waiting=[alert], last=6, attempts=[[4, "t", 1, 204, None, "decision"], [3, "t", 2, 204, None, "drift_alert"],
                                                  [3, "t", 1, None, "timeout", "drift_alert"]])
    received = [dict(delivery="6", type="backup_failed")]
    assert (life.notices_told(life.PROJECT + "/operations-status", answer, before, now, received) == set()) is right


def test_only_alerts_that_failed_can_be_tried_again():
    taken, failed = [3, "t", 2, 204, None, "drift_alert"], [3, "t", 1, None, "timeout", "drift_alert"]
    assert life.alerts_told(queue(waiting=[]), queue(waiting=[], last=3, attempts=[attempt(2), taken, failed]))[1] == 1
    assert life.alerts_told(queue(waiting=[]), queue(waiting=[], last=3, attempts=[attempt(2), taken]))[1] == 0


def test_a_retry_whose_failure_left_the_list_is_known_by_its_receipt(tmp_path, monkeypatch):
    monkeypatch.setattr(life, "root", tmp_path, raising=False)
    (tmp_path / "base").write_text(P)
    many = [[9, "t", 40 - n, None, "timeout", "drift_alert"] for n in range(life.SHOWN)]
    item, received = dict(deliveryId=6, type="backup_failed", attempts=3), [dict(delivery="6", type="backup_failed")]
    before = queue(waiting=[], attempts=[[1, "t", 1, 204, None, "test"]])
    assert life.told_of_alert(item, before, queue(waiting=[], last=9, attempts=many), received)
    assert not life.told_of_alert(item, before, queue(waiting=[], last=9, attempts=many), [])
    assert not life.told_of_alert(item, before, queue(waiting=[], last=9, attempts=[*many[:-1], *before["attempts"]]), received)


@pytest.mark.parametrize("name", ["A+", "A-", "a.b", "a[]", 'a"', "length", "content", "", "A+-"])
def test_a_name_of_the_data_is_no_sign_of_the_comparison(compare, name):  # noqa: F811
    path = P + "/photos/counts"
    for step in ("compare", "return"):
        assert compare({path: dict(counts=dict(labels={name: 1}))}, {path: dict(counts=dict(labels={name: 0}))}, step=step)
    assert compare({path: dict(counts=dict(labels={name: 1}))}, {path: dict(counts=dict(labels={}))}, step="return")
    table = P + "/decisions?format=csv"
    if name.strip("-+") and '"' not in name:
        assert compare({table: f"a,{name}\n1,2\n"}, {table: f"a,{name}\n1,3\n"}, step="return")
    assert [*life.changes({"a": {"b": 1}}, {"a": {"b": 2}})] != [*life.changes({"a.b": 1}, {"a.b": 2})]


@pytest.mark.parametrize("ground, mark", [((118, 121, 126), (78, 81, 86)), ((40, 38, 36), (90, 88, 86)), ((214, 210, 198), (255, 255, 255))])
def test_a_small_mark_that_is_gone_is_another_picture(ground, mark):
    for quality in (85, 92):
        plain = Image.new("RGB", (96, 96), ground)
        marked = plain.copy()
        for x in (40, 41):
            for y in (40, 41):
                marked.putpixel((x, y), mark)
        whole = file_of(marked, "JPEG", quality=quality, subsampling=2)
        assert life.same_picture(whole, file_of(marked, "JPEG", quality=quality, subsampling=0))
        assert not life.same_picture(whole, file_of(plain, "JPEG", quality=quality, subsampling=0))


@pytest.mark.parametrize("before, code, right", [
    (PNG, "unrecorded", True), (PNG, "unsupported_model", False), (PNG, "no_prediction", False), (PNG, "failed", False),
    (b'{"code":"not_found"}', "unrecorded", True), (b'{"code":"not_found"}', "unsupported_model", True), (b'{"code":"not_found"}', "no_prediction", True),
    (b'{"code":"not_found"}', "model_missing", False), (b'{"code":"not_found"}', "photo_changed", False), (b'{"code":"not_found"}', None, False)])
def test_a_map_is_missing_for_a_reason_that_applies(monkeypatch, before, code, right):
    monkeypatch.setattr(life, "step", "compare", raising=False)
    monkeypatch.setattr(life, "published", lambda path: None)   # nothing says that the photo lies outside the evaluation
    group, told = life.MODEL + "/explanations/photos/*", dict(available=False, mapUrl=None, reasonCode=code, reason="x")
    assert life.explained(group, before, json.dumps(told).encode(), "/x") is right
    assert not life.explained(group, before, json.dumps(dict(told, reason="")).encode(), "/x")
    from backend.api.v2 import explanations
    assert {*life.NO_MAP} <= explanations.REASONS.keys()


@pytest.mark.parametrize("line, held", [
    ("MODU_SERVICE_WRITE_RESTRICTION=applied", "applied"), ('A=1 "MODU_SERVICE_WRITE_RESTRICTION=applied" B=2', "applied"),
    ('"NOTE=a MODU_SERVICE_WRITE_RESTRICTION=applied"', None), ('"NOTE=\\"MODU_SERVICE_WRITE_RESTRICTION=applied\\""', None),
    ("MODU_SERVICE_WRITE_RESTRICTION=applied MODU_SERVICE_WRITE_RESTRICTION=disabled", "applied and disabled"), ('"A=1', "unread")])
def test_the_environment_of_the_service_is_read_by_assignments(monkeypatch, line, held):
    monkeypatch.setenv("MV_TEAM_UNIT", "x")
    monkeypatch.setenv("MV_DATA", "/data")
    monkeypatch.setattr(life.subprocess, "run", lambda *a, **kw: SimpleNamespace(stdout=f"MainPID=42\nEnvironment={line}\n"))
    monkeypatch.setattr(Path, "read_text", lambda *a, **kw: "1 0 8:1 / / rw - ext4 root rw\n")
    running = life.service()
    assert ("unread" in running) if held == "unread" else running["held"] == held


def test_a_refusal_with_two_codes_is_refused_on_either_side(tmp_path, monkeypatch, compare):  # noqa: F811
    errors, before, url = [], tmp_path / "before", "/api/v2" + P + "/ocr/region-draft"
    once, twice = b'{"code":"not_found"}', b'{"code":"forbidden","code":"not_found"}'
    for old, new, right in ((once, once, True), (once, twice, False), (twice, once, False), (twice, twice, False)):
        for name, body in (("urls", json.dumps([url]).encode()), ("0", old), ("0.status", b"404")):
            (before / name).write_bytes(body)
        api = SimpleNamespace(origin="", http=SimpleNamespace(get=lambda url, timeout: SimpleNamespace(status_code=404, content=new)))
        for name, value in dict(api=api, get=lambda path: dict(items=[]), fail=errors.append).items():
            monkeypatch.setattr(life, name, value, raising=False)
        errors.clear()
        life.snapshot("before", False)
        assert (errors == []) is right, (old, new, errors)


WHOLE = dict(stream="unsampled", bundle="b", group=None, excluded=False, wouldPass=True, key='["m"]', config=dict(rule="a"))
MOMENTS = ("2026-12-30T01:00:00+00:00", "2026-12-30T03:00:00Z", "2026-12-30T01:00:00.5Z", "2026-12-30T10:00:00+09:00", "2026-12-30T12:00:00+09:00",
           "2026-12-30T01:00:00", "2026-12-30", "2025-01-01", "20261230T010000Z", "", None, 5)
DRAWN = [None, {}, [], "x", dict(automaticPass=True), dict(automaticPass=False), dict(WHOLE, automaticPass=1), dict(WHOLE, automaticPass=None),
         WHOLE, dict(WHOLE, automaticPass=True), dict(WHOLE, automaticPass=False)]
FIRST = [{key: value for key, value in dict(
             source=source, modelVerdict=model, initialVerdict=initial, verdict="불합격", overrideHistory=history, time="2026-12-30T02:00:00+00:00",
             fieldAssignment=assigned, **more).items() if value != "absent"}
         for source in ("run", "watch", "api", "folder", None) for model in ("OK", "NG", "REVIEW", None, "absent")
         for initial in ("합격", "불합격", "재검", None, "absent")
         for history in ([], None, [dict(revision=1)], [None], [dict(at=MOMENTS[0])], [dict(at=MOMENTS[1])], "absent")
         for assigned in DRAWN for more in ({}, dict(decisionSourceRun="r"), dict(humanVerdict="NG"), dict(rejectSample=dict(percent=5)))]
HELD_ONCE = dict(source="run", modelVerdict="OK", initialVerdict="재검", verdict="불합격", overrideHistory=[dict(at=MOMENTS[1])], time="2026-12-30T02:00:00Z")


def test_the_first_verdict_is_that_of_the_product():
    """The answer is held against operation_trends.initial_verdict for every record: a field at a time is absent, is of another
    kind, or says something else. No other verdict is accepted."""
    from backend.api.v2 import decision_records, field_evidence
    from backend.api.v2.operation_trends import initial_verdict
    odd = ("absent", None, "", " ", "\ud800", "x", "audit", "rejected", 0, 1.5, True, False, [], ["x"], [""], {}, dict(a=1), '["m"]', '[" "]', "[]", "{}")
    names = [*WHOLE, "linkedBundles", "reason", "passAuthority", "bundleGroup", "assignedAt", "receivedAt", "linkedBundleCount", "auditDeadline",
             "photoScore", "reentryEvidence", *field_evidence._FLAGS]
    drawn = []
    for name in names:
        for value in odd:
            found, (where, _, inner) = deepcopy(dict(WHOLE, automaticPass=True)), name.rpartition(".")
            place = found[where] if where else found
            place.pop(inner, None) if value == "absent" else place.update({inner: value})
            drawn.append(found)
    records = [*FIRST, *(dict(HELD_ONCE, fieldAssignment=found) for found in drawn), *(
        dict(HELD_ONCE, overrideHistory=[dict(at=at)], time=time, **more) for at in MOMENTS for time in MOMENTS
        for more in ({}, dict(decisionSourceRun="r"), dict(fieldAssignment=dict(WHOLE, automaticPass=False))))]
    asked = 0
    for record in records:
        if record.get("overrideHistory") and not decision_records.undecided_sample(record):
            due, asked = initial_verdict(deepcopy(record)), asked + 1
            for verdict in {due, "합격", "불합격", "재검", None}:
                assert life.first_answer(dict(verdict=verdict, reasonDetails=[]), record, (), "") is (verdict == due), (verdict, record)
        else:
            assert life.first_answer(None, record, (), "") and not life.first_answer(dict(verdict="합격", reasonDetails=[]), record, (), "")
    assert asked > 1000
    # Without the proof that the inspection wrote, no pass is told.
    first = dict(verdict="합격", reasonDetails=[])
    assert not life.first_answer(first, HELD_ONCE, (), "") and not life.first_answer(first, dict(HELD_ONCE, fieldAssignment=dict(automaticPass=True)), (), "")
    assert life.first_answer(first, dict(HELD_ONCE, fieldAssignment=dict(WHOLE, automaticPass=True)), (), "")


@pytest.mark.parametrize("labels, order", [
    (["불량", "양품"], ["불량", "양품"]), (["양품", "10", "2"], ["2", "10", "양품"]), (["b", "01", "0", "a"], ["0", "b", "01", "a"]),
    (["-1", "1.5", "4294967295", "7"], ["7", "-1", "1.5", "4294967295"])])
def test_the_board_of_a_browser(labels, order):
    assert life.board_order(dict.fromkeys(labels, 1)) == label_order.shown_before(dict.fromkeys(labels, 1)) == order


@pytest.mark.parametrize("old, new, right", [
    (dict(labels=dict(b=1, a=1)), dict(labels=dict(b=1, a=1)), True), (dict(labels=dict(b=1, a=1)), dict(labels=dict(a=1, b=1)), False),
    (dict(labels={"b": 1, "2": 1}), dict(labels={"2": 1, "b": 1}), True),   # a browser shows both with the number first
    (dict(labels=dict(b=1, a=1)), dict(labels=dict(a=1, b=1), labelOrder=["b", "a"]), True),
    (dict(labels=dict(b=1, a=1), labelOrder=["a", "b"]), dict(labels=dict(b=1, a=1)), False),
    (dict(labels=dict(b=1, a=1), labelOrder=["a", "b"]), dict(labels=dict(b=1, a=1), labelOrder=["b", "a"]), False),
    (dict(perClass=dict(b=1, a=1)), dict(perClass=dict(a=1, b=1)), False), (dict(b=1, a=1), dict(a=1, b=1), True)])
def test_names_of_the_data_keep_the_order_of_the_page(old, new, right):
    assert (list(life.reordered(dict(items=[old]), dict(items=[new]))) == []) is right


DERIVED = {
    "a mistake of the other kind": (M + "/results", dict(mistakes=[dict(truth="bad", prediction="good")]), "kind", "missed", "falseAlarm"),
    "a false alarm called a miss": (M + "/results", dict(mistakes=[dict(truth="good", prediction="bad")]), "kind", "falseAlarm", "missed"),
    "another defect called a miss": (M + "/results", dict(mistakes=[dict(truth="bad", prediction="worse")]), "kind", "other", "missed")}


@pytest.mark.parametrize("path, old, key, right, wrong", DERIVED.values(), ids=DERIVED)
def test_the_kind_of_a_mistake_follows_from_its_names(monkeypatch, path, old, key, right, wrong):
    monkeypatch.setattr(life, "evaluated", lambda *place: SimpleNamespace(normal=["good"]))
    was = old["mistakes"][0]
    assert life.mistake_kind(right, was, (), "/api/v2" + path)
    assert not life.mistake_kind(wrong, was, (), "/api/v2" + path)


def test_a_reject_that_was_taken_back_stays_known(monkeypatch):
    url, was = "/api/v2" + R + "/photos", row(decisionRevision=2)
    listed = dict(items=[dict(decisionId="r-1", overrideHistory=[dict(revision=1, decision="NG"), dict(revision=2, decision=None)])])
    monkeypatch.setattr(life, "published", {P + "/decisions": listed}.get)
    assert life.rejected_before(True, was, (), url) and not life.rejected_before(False, was, (), url)
    monkeypatch.setattr(life, "published", lambda path: None)
    assert life.rejected_before(True, was, (), url) and not life.rejected_before(True, row(), (), url)


def test_the_digest_in_an_export_is_that_of_the_photo(monkeypatch):
    monkeypatch.setattr(life, "step", "compare", raising=False)
    monkeypatch.setattr(life, "published", {P + "/photos": dict(items=[dict(id="a", photoVersion="1" * 64)])}.get)
    url = "/api/v2" + P + "/label-exports/yolo"
    assert life.same_labels(labels("yolo"), labels("yolo", sha256="1" * 64), url)
    assert not life.same_labels(labels("yolo"), labels("yolo", sha256="2" * 64), url)


def told_use(split="test", **counts):
    from backend.api.v2 import model_use
    return model_use.answer(dict(total=20, good=10, defects=10, missed=0, review=2, rejected=1, reviewGood=1) | counts, split=split)


@pytest.mark.parametrize("known, use, right", [
    (1, told_use(missed=1), True), (1, told_use(), False), (0, told_use(), True), (1, told_use(missed=2), True),
    (0, told_use("val"), False), (0, told_use(None), False), (None, told_use(None, missed=1), False), (0, told_use(missed=None), False),
    (0, told_use(defects=9, total=19), False), (0, dict(told_use(), missed=11), False), (0, dict(told_use(), missed=False), False),
    (0, dict(told_use(missed=None), code="usable"), False), (0, dict(told_use(review=None), code="usable"), False),
    (0, dict(told_use(good=3, total=13), code="usable"), False), (1, dict(told_use(missed=1), code="usable"), False),
    (0, dict(told_use(), good=11), False), (0, dict(told_use(), total=21), False), (0, dict(told_use(), short=["good"]), False),
    (0, dict(told_use(), rangeOnly=True), False), (0, dict(told_use(), noGoodPass=True), False), (0, dict(told_use(), bound=None), False)])
def test_what_is_said_of_a_model_stays_inside_what_was_compared(monkeypatch, known, use, right):
    facts = dict(missed=known, defects=10)
    # Ten good photos and ten defects that the journey brought, and the calls on them: the card is held against these, and gives no number itself.
    calls = dict(labels=["불량", "양품"], cells=[[8, 2] if known else [9, 1], [1, 9]])
    photos = [dict(split="test", label="양품" if i % 2 else "불량") for i in range(20)]
    monkeypatch.setattr(life, "published", {M + "/results": dict(split="test", evaluationFacts=facts, confusion=calls), P + "/photos": dict(items=photos),
                                            M + "/evaluation-charts": dict(preview=dict(normalLabels=["양품"]))}.get)
    assert life.usable(use, {}, ({},), "/api/v2" + M + "/routing-forecast") is right


@pytest.mark.parametrize("split", ["test", "val"])
def test_the_use_of_a_model_is_that_of_the_product(monkeypatch, split):
    """Whole, small, absent and impossible figures: accepted is what model_use.from_evaluation says of the published
    evaluation, and the same figures with another word of the product about them are refused."""
    from itertools import product
    from backend.api.v2 import model_use
    url, codes = "/api/v2" + M + "/routing-forecast", set()
    monkeypatch.setattr(life, "step", "compare", raising=False)
    for good, defects, missed, complete in product((None, 0, 4, 5, 12), (None, 0, 4, 5, 12), (None, 0, 1, 3), (None, False)):
        if None not in (missed, defects) and missed > defects:
            continue
        facts = {key: value for key, value in dict(defects=defects, missed=missed).items() if value is not None}
        result = dict(split=split, evaluationFacts=facts, **({} if complete is None else dict(countsComplete=complete)))
        monkeypatch.setattr(life, "published", {M + "/results": result}.get)
        due = model_use.from_evaluation(dict(task="classification"), dict(result, validationPolicy={}), {}, [], False)
        due = due and json.loads(json.dumps(due))
        if due is None:
            continue
        assert life.usable(due, {}, ({},), url), (result, due)
        codes.add(due["code"])
        for change in ({"code": "usable"} if due["code"] != "usable" else {"code": "misses"}, {"missed": 7}, {"split": "train"}, {"bound": 0.}, {"more": 1}):
            assert not life.usable(dict(due, **change), {}, ({},), url), (result, change)
    assert len(codes) > 1


def test_the_shares_of_a_split_are_those_that_the_product_takes():
    from backend.api.v2 import splits, training_options
    from backend.api.v2.errors import ApiV2Error
    from backend.api.v2.training_settings import Advanced
    parts = (None, True, "x", -.1, 0, 0., 1e-13, .15, .25, .5, .7, .75, 1, 1.5)
    grid = [[], [1.], [.5, .5], [.25] * 4, None, {}, *([a, b, c] for a in parts for b in parts for c in parts)]
    for shares in grid:
        plain = isinstance(shares, list) and all(type(one) in (int, float) for one in shares)
        try:
            taken = plain and bool(training_options.resolve(
                "classification", Advanced(model="efficientnet_b0", splitRatios=shares), {}, "cpu", enforce_memory=False))
        except (ApiV2Error, ValueError):
            taken = False
        assert life.split_shares(shares) is bool(taken), shares
    assert all(life.split_shares(list(splits.default_ratios(count))) for count in (0, splits.WITH_TEST))


@pytest.mark.parametrize("step", ["return", "reinstall"])
def test_the_programs_of_a_package_change_with_the_update_only(compare, monkeypatch, step):  # noqa: F811
    path, kept = M + "/package", {}
    def bundle(text):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as zipped:
            zipped.writestr("predict.py", text)
            zipped.writestr("model", "x")
        return out.getvalue()
    folder = life.root / "before"
    kept["old"], kept["new"] = bundle("a"), bundle("b")
    for where, right in (("compare", True), (step, False)):
        errors = []
        (folder / "urls").write_text(json.dumps(["/api/v2" + path]))
        (folder / "0").write_bytes(kept["old"])
        (folder / "0.status").write_text("200")
        api = SimpleNamespace(origin="", http=SimpleNamespace(get=lambda url, timeout: SimpleNamespace(status_code=200, content=kept["new"])))
        for name, value in dict(step=where, api=api, get=lambda path: dict(items=[]), fail=errors.append).items():
            monkeypatch.setattr(life, name, value, raising=False)
        life.snapshot("before", False)
        assert (errors == []) is right, errors


# ---------- the fourth round (section 10): three rules in place of single cases

class Sent:
    """The product with its transport replaced: what waits, what a list says of it, and what arrives."""

    def __init__(self, case, decide=None):
        self.case, folder = case, case.receiver.directory
        if decide:
            decide(case)
        self.queue = life.queue_of(folder / life.LEDGER)
        listed = case.api.get(case.base + "/decisions").raise_for_status().json()["items"]
        self.records = {row["decisionId"]: row for row in listed}
        for _ in range(6):
            case.receiver.deliver(due=True)
        self.events = [dict(body, delivery=number, arrivedAt=time.time() + 1) for body, number in zip(case.receiver.sent, case.receiver.numbers)]


@pytest.mark.parametrize("name", ["by_person", "by_person_with_region", "repeated", "rejected"])
def test_the_table_on_the_way_holds_for_what_the_product_sends(reviewers, tmp_path, monkeypatch, name):  # noqa: F811
    """The whole body that waits, the whole one that arrives and the whole line of the list, of real decisions."""
    from backend.tests import test_one_verdict_at_every_exit as exits
    case = exits.Case(reviewers, monkeypatch)
    sent = Sent(getattr(case, name)() if name != "rejected" else case.by_person(), exits.rejected_directly if name == "rejected" else None)
    assert sent.queue["waiting"] and sent.events
    newest = {event["decisionId"]: event for event in sent.events}
    waited = {number: text for number, text in sent.queue["texts"]}
    for event in sent.events:
        assert life.differing(waited[int(event["delivery"])], event) == set(), event
        held = event["verdict"] == "재검" and life.ON_THE_WAY["a pass that is held"].keys()   # these are asked for one by one below
        for key in event.keys() - {*(held or ())} - {"delivery", "arrivedAt", "noticeRevision", "reasonDetails", "rejectSample", "sourceDecisionChanged"}:
            assert key in life.differing(waited[int(event["delivery"])], dict(event, **{key: "another"})), key
            assert key in life.differing(waited[int(event["delivery"])], {one: value for one, value in event.items() if one != key}), key
    (tmp_path / "before").mkdir()
    (tmp_path / "before/urls").write_text("[]")
    monkeypatch.setattr(life, "root", tmp_path, raising=False)
    for row in sent.records.values():   # the published version listed a pass that this release holds as the pass it was
        if row.get("recordedVerdict"):
            row.update(verdict=row["recordedVerdict"], reasons=["OK"], reasonDetails=[])
    monkeypatch.setattr(life, "published", lambda path: dict(items=[*sent.records.values()]))
    assert life.against_the_record("p", [*newest.values()]) == set(), [
        (key, sent.records[one].get(key), event[key]) for one, event in newest.items() for key in life.differing(
            {key: value for key, value in sent.records[one].items() if key in event}, {key: value for key, value in event.items() if key in sent.records[one]})]


def test_a_pass_that_nothing_proves_any_more_leaves_as_the_table_says(reviewers, monkeypatch):  # noqa: F811
    """The model's own pass, queued while a version gave one, and sent by this release, which holds it."""
    from backend import release_gate
    from backend.tests import test_one_verdict_at_every_exit as exits
    case = exits.Case(reviewers, monkeypatch)
    with monkeypatch.context() as earlier:
        earlier.setattr(release_gate, "AUTOMATIC_PASS", True)
        case.automatic()
        queue_ = life.queue_of(case.receiver.directory / life.LEDGER)
    sent = Sent(case)
    (number, kept), = queue_["texts"]
    assert kept["verdict"] == "합격" and not kept.get("humanVerdict") and sent.events
    event = sent.events[-1]
    assert event["verdict"] == "재검" and life.differing(kept, event) == set(), (kept, event)
    for change in (dict(verdict="불합격"), dict(humanVerdict="OK"), dict(modelVerdict="NG"), dict(reasons=[]), dict(reasons=["OK"])):
        assert life.differing(kept, dict(event, **change)), change


def every_alert():
    from backend.api.v2 import notice_body
    return sorted(notice_body.ALERTS)


@pytest.mark.parametrize("kind", every_alert())
def test_the_table_on_the_way_holds_for_every_alert(tmp_path, monkeypatch, kind):
    from backend.api.v2 import notice_body
    from backend.tests.test_notice_fields_2026_12_23 import deliver
    kept = dict({key: 3 if key in ("consecutive", "photos") else f"{key} of the notice" for key in notice_body.ALERTS[kind]}, type=kind)
    if kind == "frozen_camera":
        kept.update(inputType="watch")   # the product writes these three itself when it sends
    if "gate" in kept:
        kept.update(gate=dict(reviewAllNormal=False, reason=None), previousGate=dict(reviewAllNormal=False, reason=None), history=True)
    sent = deliver(tmp_path, monkeypatch, dict(kept, note="stays"))
    assert life.differing(dict(kept, note="stays"), dict(sent, delivery="1", arrivedAt=1.)) == set()
    for key in kept.keys() - {"type"}:
        assert key in life.differing(kept, {one: value for one, value in sent.items() if one != key}), key
    for change in (dict(note="stays"), dict(project="another")):
        assert life.differing(kept, dict(sent, **change)), change


def test_every_exception_names_its_reason():
    for table in life.ON_THE_WAY.values():
        assert all(callable(rule) and len(why) > 5 for rule, why in table.values())
    assert all(len(why) > 20 for why in life.BEYOND.values())


def whole(**values):
    return dict(id=1, name="a.png", verdict="NG", decision=None, decisionRevision=0, needsReview=False, reasonCode=None, reasonMessage=None,
                prediction="불량", confidence=1., previewUrl="/x") | values


HELD_ROW = whole(verdict="REVIEW", reasonCode=life.STOP["code"], reasonMessage=life.STOP["message"], recordedVerdict="OK", handoutStop=life.STOP)
OTHER_STOP = dict(code="another_model", message="다른 모델이 판정한 사진입니다.")


@pytest.mark.parametrize("step, old, new, wrong", [
    ("compare", whole(), whole(), set()), ("compare", whole(), whole(prediction="양품"), {"prediction"}), ("compare", whole(), whole(needsReview=0), {"needsReview"}),
    ("compare", whole(), whole(confidence=1), {"confidence"}), ("compare", whole(), whole(verdict="REVIEW"), {"verdict"}), ("compare", whole(), whole(later=None), {"later"}),
    ("compare", whole(), {key: value for key, value in whole().items() if key != "name"}, {"name"}),
    ("compare", whole(heatmapUrl="/m"), whole(), set()), ("return", whole(heatmapUrl="/m"), whole(), {"heatmapUrl"}),
    ("compare", whole(), whole(returnedFor=None), set()), ("return", whole(), whole(returnedFor=None), {"returnedFor"}),
    ("compare", whole(verdict="OK"), HELD_ROW, set()), ("return", whole(verdict="OK"), HELD_ROW, {"verdict", "reasonCode", "reasonMessage", "recordedVerdict", "handoutStop"}),
    ("compare", whole(verdict="OK"), dict(HELD_ROW, reasonCode="x"), {"reasonCode"}), ("compare", whole(verdict="OK"), dict(HELD_ROW, name="b"), {"name"}),
    ("continue", whole(verdict="OK"), dict(HELD_ROW, handoutStop=OTHER_STOP, reasonCode="another_model", reasonMessage=OTHER_STOP["message"]), set()),
    ("compare", whole(verdict="OK"), dict(HELD_ROW, handoutStop=OTHER_STOP, reasonCode="another_model", reasonMessage=OTHER_STOP["message"]), {*life.WHY_NOW}),
    ("continue", whole(), whole(handoutStop=OTHER_STOP, reasonCode="another_model", reasonMessage=OTHER_STOP["message"]), {*life.WHY_NOW})])
def test_a_photo_that_is_read_again_is_the_same_in_every_field(monkeypatch, step, old, new, wrong):
    monkeypatch.setattr(life, "step", step, raising=False)
    assert life.another_photo(old, new, "/api/v2" + R + "/photos") == wrong


def test_a_notice_that_joined_before_the_removal_is_asked_for_after_the_reinstall(compare, tmp_path, monkeypatch):  # noqa: F811
    """In both queues, of the journey and of another project: it waits, or it arrived after the snapshot."""
    backup = queue(waiting=[], address=False, at=1, others=dict(q=queue(waiting=[], address=False)))
    alert = queue(waiting=[[1, "drift_alert", 0, None]], address=False, **filed(n1=DRIFT))
    saved = queue(at=5, others=dict(q=alert))
    (tmp_path / "before/notices").write_text(json.dumps(saved))
    sent = dict(delivery="1", decisionId="a")
    gone = queue(waiting=[], attempts=[attempt()], others=dict(q=alert))
    for now, events, said in (
            (saved, [], set()), (gone, [dict(sent, arrivedAt=6.)], set()), (gone, [dict(sent, arrivedAt=4.)], {"notices of the snapshot: a waiting notice is lost"}),
            (queue(others=dict(q=dict(alert, waiting=[]))), [], {"notices of the snapshot of another project: a notice of the backup does not wait"})):
        observe(tmp_path, monkeypatch, backup, now, events)
        assert {error for error in compare({}, {}, step="reinstall") if "of the snapshot" in error} == said


def test_a_project_without_a_receiver_has_no_receipts(compare, tmp_path, monkeypatch):  # noqa: F811
    idle = queue(waiting=[], address=False)
    event = dict(project="q", delivery="7", type="low_disk_space")
    for step in ("compare", "return", "restore-1", "reinstall"):
        observe(tmp_path, monkeypatch, queue(waiting=[], address=False, others=dict(q=idle)), queue(
            waiting=[], address=not step.startswith("restore"), others=dict(q=idle)), [event])
        assert "notices of project 1: one arrived for a project that has no receiver" in compare({}, {}, step=step)


@pytest.mark.parametrize("listed, sent, right", [
    (dict(modelDisplayName="ResNet-18 · 2026-12-30 09:00"), dict(modelDisplayName="ResNet-18 · 2026-12-30 00:00"), True),
    (dict(modelDisplayName="ResNet-18 · 2026-12-30 09:00"), dict(modelDisplayName="ResNet-18 · 2026-12-30 00:07"), False),
    (dict(modelDisplayName="ResNet-18 · 2026-12-30 09:00"), dict(modelDisplayName="ResNet-50 · 2026-12-30 00:00"), False), (dict(modelId="m"), dict(modelId="n"), False),
    (dict(prediction="a"), {}, False), ({}, dict(prediction="a"), True),   # a body is whole; what the list hides is no difference
    (dict(fieldAssignment=dict(stream="audit"), regions=[]), dict(fieldAssignment=dict(stream="audit", wouldPass=True), regions=[1]), True),
    (dict(fieldAssignment=dict(stream="held")), dict(fieldAssignment=dict(stream="held", wouldPass=True)), False),
    (dict(fieldAssignment=dict(stream="audit")), dict(fieldAssignment=dict(stream="held")), False), (dict(regions=[]), dict(regions=[1]), False)])
def test_a_decision_that_arrives_says_what_the_published_list_says(tmp_path, monkeypatch, listed, sent, right):
    (tmp_path / "before").mkdir()
    (tmp_path / "before/urls").write_text("[]")
    row = dict(decisionId="a", verdict="불합격")
    monkeypatch.setattr(life, "root", tmp_path, raising=False)
    monkeypatch.setattr(life, "published", lambda path: dict(items=[dict(row, **listed)]))
    assert (life.against_the_record("p", [dict(row, **sent)]) == set()) is right


def test_a_summary_takes_the_place_of_a_pass_only():
    told = dict(change="c", ended=1, standing=0)
    now = queue(last=2, waiting=[[2, "passes_changed", 0, None]], covered=[["c", "a", "재검"]], summaries=[told], **filed(n2=dict(told, type="passes_changed")))
    for verdict, right in (("합격", True), ("불합격", False), ("재검", False)):
        assert ("a waiting notice is lost" in life.notices_follow(queue(texts=[[1, text(verdict=verdict)]]), now, [])) is not right


def test_a_share_that_is_nearly_zero_is_not_zero():
    assert life.close(0, 0.) and life.close(.1 + .2, .3)
    assert not any((life.close(1e-13, 0.), life.close(0., 1e-13), life.close(False, 0.), life.close(None, 0.), life.close(.3, .3000001)))


# ---------- the fifth round (section 12): the construction itself. Each case below would be red over the comparison before it.

def with_first(body, **values):
    return queue(waiting=[[1, body.get("type", "decision"), 0, body.get("decisionId")]], **filed(n1=body), **values)


def followed_notice(monkeypatch):
    """A field that the product names tomorrow is held against the queue; one that it stops naming is refused."""
    from backend.api.v2 import notice_body
    kept = text(shift="A")
    before = life.differing(kept, dict(text(), shift="A")), life.differing(kept, dict(text(), shift="B"))
    monkeypatch.setattr(notice_body, "DECISION", {**notice_body.DECISION, "shift": None})
    return before, ({"shift"}, {"shift"}), (life.differing(kept, dict(text(), shift="A")), life.differing(kept, dict(text(), shift="B"))), (set(), {"shift"})


def followed_gate(monkeypatch):
    from backend.api.v2 import field_evidence
    kept = dict(type="field_pass_miss", gate=dict(reviewAllNormal=True, independentMisses=1), message="m")
    other = dict(kept, gate=dict(reviewAllNormal=True, independentMisses=2))
    before = bool(life.differing(kept, other))
    monkeypatch.setattr(field_evidence, "notice_now", lambda notice: dict(notice, gate=dict(notice["gate"], independentMisses=2)))
    return before, True, bool(life.differing(kept, other)), False


def followed_hold(monkeypatch):
    from backend.api.v2 import decision_reasons
    kept = text(verdict="합격", humanVerdict=None, reasons=["OK"], reasonDetails=[dict(code="OK", message="a")])
    def sent(message):
        return dict(kept, verdict="재검", reasons=[life.STOP["code"]], reasonDetails=[dict(code=life.STOP["code"], message=message)])
    before = life.differing(kept, sent(life.STOP["message"])), life.differing(kept, sent("다른 문장입니다."))
    monkeypatch.setattr(decision_reasons, "reason_details", lambda codes, assigned=None: [dict(code=code, message="다른 문장입니다.") for code in codes])
    return before, (set(), {"reasonDetails"}), (life.differing(kept, sent("다른 문장입니다.")),), (set(),)


def followed_model(monkeypatch):
    from backend.api.v2 import model_use
    monkeypatch.setattr(life, "published", {M + "/results": dict(split="test", evaluationFacts=dict(defects=10, missed=1))}.get)
    def says(use):
        return life.usable(json.loads(json.dumps(use)), {}, ({},), "/api/v2" + M + "/routing-forecast")
    def due():
        return model_use.from_evaluation(dict(task="classification"), dict(split="test", evaluationFacts=dict(defects=10, missed=1), validationPolicy={}), {}, [], False)
    old, asked = due(), model_use.from_evaluation
    before = says(old), says(dict(old, code="reviewed"))
    monkeypatch.setattr(model_use, "from_evaluation", lambda *args, **named: (one := asked(*args, **named)) and dict(one, code="reviewed"))
    return before, (True, False), (says(old), says(due())), (False, True)


def followed_forecast(monkeypatch):
    from backend.api.v2 import routing_forecast
    old = dict(held=True, holdReason="x", evaluation=None, stored=None, field=None, remedy="a")
    said = [routing_forecast.told(json.loads(json.dumps(old)))]
    monkeypatch.setattr(routing_forecast, "told", lambda out: dict(out, remedy="tomorrow"))
    said.append(routing_forecast.told(json.loads(json.dumps(old))))
    monkeypatch.undo()
    monkeypatch.setattr(life, "step", "compare", raising=False)
    policy = dict(noPassLine=False)
    monkeypatch.setattr(life, "published", lambda path: dict(validationPolicy=policy, activeModelId="m", split="test") if "?" not in path else None)
    def remedy():
        return (life.release_says(life.MODEL + "/routing-forecast", "/api/v2" + M + "/routing-forecast", old, said[0]) or {}).get(("remedy",), "unsaid")
    before = remedy()
    monkeypatch.setattr(routing_forecast, "told", lambda out: dict(out, remedy="tomorrow"))
    return before, None, remedy(), "tomorrow"


def followed_list(monkeypatch):
    """The hidden fields of a photo that waits in the random sample."""
    from backend.api.v2 import decision_records
    row = dict(decisionId="a", verdict="재검", prediction=None, score=.5, fieldAssignment=dict(stream="audit", sampled=True))
    monkeypatch.setattr(decision_records, "undecided_sample", lambda record: True)
    monkeypatch.setattr(decision_records, "hide_pending_prediction", lambda shown: shown.update(prediction=None))
    before = life.as_listed("prediction", row, dict(prediction="a")), life.as_listed("score", row, dict(score=.7))
    monkeypatch.setattr(decision_records, "hide_pending_prediction", lambda shown: shown.update(score=.5))
    return before, ("a", .5), (life.as_listed("prediction", row, dict(prediction="a")), life.as_listed("score", row, dict(score=.7))), (None, .7)


@pytest.mark.parametrize("followed", [followed_notice, followed_gate, followed_hold, followed_model, followed_forecast, followed_list])
def test_the_comparison_follows_a_changed_function_of_the_product(monkeypatch, followed):
    """Rule 1. The function of the product is another one; no line of the comparison is."""
    before, due_before, after, due_after = followed(monkeypatch)
    assert before == due_before and after == due_after, (before, after)


def built(place, leaf):
    """An answer with ``leaf`` at the place, in the first of two rows of each list on the way."""
    inner = leaf
    for part in reversed(place.strip(".").split(".")):
        name, _, listed = part.partition("[")
        inner = {name: [inner, {"id": "another"}] if listed else inner, "beside": 1}
    return inner


def table_places():
    for name, table in (("TO_DATE", life.TO_DATE), ("UPDATED", life.UPDATED), ("AGAIN", life.AGAIN)):
        for group, places in table.items():
            for place in places.split():
                if place != "bytes" and not place.endswith(".length"):   # such a list is that of another folder, or measured again
                    yield pytest.param(name, group, place, id=f"{name} {group} {place}")


def left_over(name, group, old, new):
    """What the comparison reports for two answers of a route, after the exceptions of this table."""
    if name == "AGAIN":
        allowed = life.AGAIN[group].split()
        return {place for place in life.changes(old, new) if not life.excepted(place, allowed)} | {*life.beyond(group, old, new, {*allowed})}
    allowed = life.expected(group)
    return {*life.changes(old, new), *life.beyond(group, old, new, allowed)} - allowed


@pytest.mark.parametrize("name, group, place", table_places())
def test_an_exception_allows_one_change_and_no_other(monkeypatch, name, group, place):
    """Rule 2, over every entry of the three tables: another value is allowed; a field that joins inside it, a fact that goes
    and a row that goes are not, unless the entry says with a sign, or EMPTIED with a reason, that it may go."""
    step = "restore-1" if name == "AGAIN" else "compare"
    monkeypatch.setattr(life, "step", step, raising=False)
    gone, plain = place.endswith("-"), place.rstrip("+-")
    old = built(plain, "a")
    if gone:
        new = json.loads(json.dumps(old).replace(json.dumps(plain.rpartition(".")[2]) + ': "a", ', ""))
        assert new != old and not left_over(name, group, old, new)
        assert left_over(name, group, old, built(plain, "b"))   # it may go, and it may not say something else
        assert left_over(name, group, old, built(plain, None))
        return
    assert not left_over(name, group, old, built(plain, "b"))
    assert bool(left_over(name, group, old, built(plain, None))) is (step not in life.EMPTIED.get(place, ())), "a fact that goes"
    assert left_over(name, group, old, built(plain, dict(b=1))) and left_over(name, group, built(plain, dict(a=1)), built(plain, dict(a=1, b=1)))
    assert left_over(name, group, built(plain, ["a", "b"]), built(plain, ["a"])), "a row that goes"
    assert left_over(name, group, old, dict(built(plain, "b"), more=1))


@pytest.mark.parametrize("table", life.ON_THE_WAY)
def test_an_exception_of_a_notice_allows_one_change_and_no_other(table):
    """Rule 2 for what leaves the server: for each field that a table names."""
    details = [dict(code="NG", message="a"), dict(code="LOW", message="b")]
    facts = dict(rejectSample=dict(percent=5), sourceDecisionChanged=dict(reason="r"), noticeRevision=3, carriedDecision=dict(decision="OK"),
                 decisionSourceRun="r", regionDecisions=[dict(decision="OK")], policy=dict(threshold=.5))
    if table == "an alert":
        kept = dict(type="low_disk_space", project="p", time="t", message="a")
        sent = dict(kept, message="b")
    elif table == "a decision":
        kept = text(reasons=["NG", "LOW"], reasonDetails=details, **facts)
        sent = dict(kept, reasonDetails=[dict(one, message="c") for one in details])
    else:
        kept = text(verdict="합격", humanVerdict="OK", reasons=["OK"], reasonDetails=[dict(code="OK", message="a")], **facts)
        sent = dict(kept, verdict="재검", humanVerdict=None, reasons=[life.STOP["code"]], reasonDetails=[life.STOP], carriedDecision=None,
                    decisionSourceRun=None, regionDecisions=None, sourceDecisionChanged=None)
    may_go = {key for key in kept if sent.get(key) is None}
    assert life.differing(kept, sent) == set()
    for key in kept.keys() - {"type"}:
        value = sent[key]
        if key not in may_go:
            assert key in life.differing(kept, dict(sent, **{key: None})), f"{key} goes"
        if isinstance(value, dict):
            assert key in life.differing(kept, dict(sent, **{key: dict(value, more=1)})), f"a field joins {key}"
        if isinstance(value, list):
            longer = [dict(one, more=1) if isinstance(one, dict) else one + "x" for one in value]
            assert key in life.differing(kept, dict(sent, **{key: longer})) and key in life.differing(kept, dict(sent, **{key: value[1:]})), key
    assert life.differing(kept, dict(sent, more=1)) == {"more"}


def test_an_exception_of_a_photo_allows_one_change_and_no_other(monkeypatch):
    """Rule 2 for the rows of an inspection, of one that changes nothing and of one that is held now."""
    monkeypatch.setattr(life, "step", "compare", raising=False)
    url, drawn = "/api/v2" + R + "/photos", dict(fieldAssignment=dict(stream="unsampled", wouldPass=True))
    for old, new in ((whole(**drawn), whole(**drawn)), (whole(verdict="OK", **drawn), dict(HELD_ROW, **drawn))):
        assert life.another_photo(old, new, url) == set()
        for key in new:
            if new[key] is not None:
                assert key in life.another_photo(old, dict(new, **{key: None}), url), key
            assert key in life.another_photo(old, {one: value for one, value in new.items() if one != key}, url), key
        assert "fieldAssignment" in life.another_photo(old, dict(new, fieldAssignment=dict(new["fieldAssignment"], more=1)), url)
        assert "more" in life.another_photo(old, dict(new, more=1), url)


def new_rows(monkeypatch, group, place):
    """Three rows as this release gives them for the list."""
    if group == life.SERVER + "/pretrained":
        with tempfile.TemporaryDirectory() as folder:
            items = life.product("server_setup").registry.status(cache=Path(folder))["items"]
        return [{key: value for key, value in row.items() if key != "required"} for row in items][:3]
    if place[-1] == "affectedProjects":
        rows = [dict(id=name, name=name.upper()) for name in "abc"]
        monkeypatch.setattr(life, "published", {"/projects": dict(items=rows)}.get)
        return rows
    fields = life.product("server_setup").BackupRecord(result="succeeded", kind="upgrade", startedAt="2026-12-01T01:00:00+00:00", finishedAt="2026-12-01T01:00:09+00:00", durationSeconds=9., sizeBytes=5,
                                                             archive="a.tar.gz", projects=1, photos=2, models=1, decisions=0).model_dump(mode="json")
    return [dict(fields, startedAt=f"2026-12-0{n}T01:00:00+00:00", finishedAt=f"2026-12-0{n}T01:00:09+00:00") for n in (3, 2, 1)]


@pytest.mark.parametrize("group", sorted(life.GROWING))
def test_a_list_that_grows_keeps_every_row(monkeypatch, group):
    monkeypatch.setattr(life, "step", "compare", raising=False)
    for place, (names, _) in life.GROWING[group].items():
        rows = new_rows(monkeypatch, group, place)
        def left(old, new):
            old, new = (built("." + ".".join(place), listed) for listed in (old, new))
            joined, _ = life.without_new_rows(group, old, new)
            return {*life.changes(old, joined)} - life.expected(group)
        assert not left(rows[:2], rows) and not left(rows[1:], rows)
        for new in (rows[1:], [], [rows[1], rows[0], rows[2]], [dict(rows[0], more=1), *rows[1:]], [{names[0]: rows[0][names[0]]}, *rows[1:]],
                    [rows[0], rows[0], rows[1]], [*rows[:2], dict(rows[2], more=1)], [*rows[:2], {names[0]: rows[2][names[0]]}],
                    *([*rows[:2], dict(rows[2], **{key: "x"})] for key in rows[2])):
            assert left(rows[:2], new), (place, new)
    if group == life.SERVER + "/pretrained":
        assert life.without_new_rows(group, dict(items=[]), dict(items=[dict(recipe="unknown")]))[1] == 0


REJECT, PASS_ = text(), text(verdict="합격", humanVerdict=None)
REPLACED = [2, "2026-12-30T01:00:03Z", 1, None, "superseded", "decision"]


def order(kind, place):
    """What the comparison says of one kind of evidence, at its place in the order of events and out of it."""
    if kind == "a receipt after the reading of the queue":
        waited, gone = with_first(REJECT, at=5.), queue(waiting=[])
        event = dict(REJECT, delivery="1", arrivedAt=6. if place else 4.)
        return life.notices_follow(waited, gone, [event], life.arrived_after(waited, [event]))
    if kind == "a receipt after the reading of this project's own queue":
        waited, gone = with_first(REJECT, at=5.), queue(waiting=[])
        event = dict(REJECT, delivery="1", arrivedAt=6. if place else 4.)
        return life.notices_follow(waited, gone, [event], life.arrived_after(waited, [event], dict(at=1.)))   # the first of all was read at 1
    if kind == "a receipt with an attempt that was made since":
        made = attempt(1)
        waited, now = with_first(REJECT, attempts=[] if place else [made]), queue(waiting=[], attempts=[made])
        return life.receipts_match(waited, now, [dict(REJECT, delivery="1")], 0)
    if kind == "a later number with the attempt of the one that it replaced":
        waited = with_first(REJECT)
        later = queue(last=2, waiting=[[2, "decision", 0, "a"]], texts=[[2, REJECT]], attempts=[[1, *REPLACED[1:]]] if place else [])
        return {one for one in life.notices_follow(waited, later, []) if "lost" in one}
    if kind == "a later number whose replacement was made after the backup":
        done = [1, *REPLACED[1:]]
        waited = with_first(REJECT, attempts=[] if place else [done])
        later = queue(last=2, waiting=[[2, "decision", 0, "a"]], texts=[[2, REJECT]], attempts=[done])
        return {one for one in life.notices_follow(waited, later, []) if "lost" in one}
    if kind == "a summary that counts each record once":
        covered = [["c", "a", "재검"], *([] if place else [["c", "a", "합격"]])]
        told = dict(change="c", ended=1, standing=0 if place else 1)
        now = queue(last=2, waiting=[[2, "passes_changed", 0, None]], covered=covered, summaries=[told], **filed(n2=dict(told, type="passes_changed")))
        return {one for one in life.notices_follow(with_first(PASS_), now, []) if "lost" in one}
    # a pass of the model alone, that the published server sent before this release opened the ledger
    event = dict(PASS_, delivery="1", arrivedAt=datetime(2026, 12, 30, 1 if place else 3, tzinfo=timezone.utc).timestamp())
    now = queue(waiting=[], attempts=[attempt()], opened="2026-12-30T02:00:00+00:00")
    return {one for one in life.receipts_match(with_first(PASS_), now, [event], 0) if "no person" in one}


KINDS = ("a receipt after the reading of the queue", "a receipt after the reading of this project's own queue",
         "a receipt with an attempt that was made since", "a later number with the attempt of the one that it replaced",
         "a later number whose replacement was made after the backup", "a summary that counts each record once",
         "a pass of the model alone from the published server")


@pytest.mark.parametrize("kind", KINDS)
def test_evidence_counts_at_its_own_place_in_the_order_of_events(monkeypatch, kind):
    """Rule 3."""
    monkeypatch.setattr(life, "step", "continue", raising=False)
    assert order(kind, True) == set()
    assert order(kind, False)


def test_no_number_excuses_a_pass_between_two_installations_of_this_release(monkeypatch):
    event = dict(PASS_, delivery="1", arrivedAt=datetime(2026, 12, 30, 1, tzinfo=timezone.utc).timestamp())
    now = queue(waiting=[], attempts=[attempt()], opened="2026-12-30T02:00:00+00:00")
    for step, right in (("compare", True), ("continue", True), ("reinstall", False)):
        monkeypatch.setattr(life, "step", step, raising=False)
        assert ("a pass went out that no person gave" in life.receipts_match(with_first(PASS_), now, [event], 0)) is not right, step


def test_each_queue_is_read_at_its_own_moment(tmp_path, monkeypatch):
    clock = iter(range(1, 100))
    monkeypatch.setattr(life, "root", tmp_path, raising=False)
    monkeypatch.setattr(life, "time", SimpleNamespace(time=lambda: float(next(clock))))
    (tmp_path / "base").write_text(P)
    for number in ("p", "q"):
        folder = tmp_path / f"projects/demo-{number}/v2"
        folder.mkdir(parents=True)
        (folder / life.LEDGER).touch()
    monkeypatch.setattr(life, "queue_of", lambda file: next(clock) and queue(waiting=[]))
    found = life.notices_in(tmp_path)
    assert {found["at"], found["others"]["q"]["at"]} == {2., 4.}   # after each was read, not once before all


# ---------- what the fourth hosted life showed (section 13)

def said(revision, decision, event="decision"):
    return dict(pid=1, revision=revision, event=event, previous="OK" if event == "undo" else None, decision=decision, actor="admin", at=f"2026-12-30T01:00:0{revision}+00:00")


BEGAN = datetime(2026, 12, 30, 1, tzinfo=timezone.utc).timestamp()


def recorded(*history, **values):
    """A record of the published version: a photo that waited for a person at first."""
    last = history[-1]["decision"] if history else None
    return dict(decisionId="r-1", rowId=1, name="part-0.png", photoHash="1", source="run", modelVerdict="REVIEW", initialVerdict="재검", humanVerdict=last,
                verdict={"OK": "합격", "NG": "불합격", None: "재검"}[last], reasons=["operator_decision" if last else "low_confidence"], overrideHistory=[*history]) | values


@pytest.fixture
def beside(tmp_path, monkeypatch):
    """``beside(record, *events)``: what is said of the notices of one photo beside its published record."""
    (tmp_path / "before").mkdir()
    (tmp_path / "before/urls").write_text("[]")
    monkeypatch.setattr(life, "root", tmp_path, raising=False)
    monkeypatch.setattr(life, "step", "compare", raising=False)

    # The published server ran from the beginning on. Each notice arrives half a second after the last decision that it names.
    (tmp_path / "acts").write_text("".join(json.dumps(dict(act="serving", release=life.PUBLISHED, phase=phase, at=1.)) + "\n" for phase in ("start", "end")))

    def read(record, *events):
        monkeypatch.setattr(life, "published", lambda path: dict(items=[record]))
        return life.against_the_record("p", [dict(event, delivery=str(number), project="p", arrivedAt=BEGAN + .5 + len(event["overrideHistory"]))
                                             for number, event in enumerate(events, 1)])
    return read


def test_a_notice_is_held_against_the_record_as_it_stood(beside):
    ok, undone, ng = said(1, "OK"), said(2, None, "undo"), said(1, "NG")
    waits, passed, refused = recorded(), recorded(ok), recorded(ng)
    for record, notices in ((passed, [waits, passed]), (refused, [waits, refused]), (recorded(ng, undone), [waits, refused, recorded(ng, undone)]),
                            (recorded(ok, undone), [waits, passed, recorded(ok, undone)])):
        assert beside(record, *notices) == set(), record["overrideHistory"]
    # A pass before anybody gave one, after the reject and after the undo: whatever the record says in the end.
    for record, event in ((passed, dict(waits, verdict="합격")), (refused, dict(refused, verdict="합격")), (recorded(ok, undone), dict(recorded(ok, undone), verdict="합격")),
                          (recorded(ng, undone), dict(refused, verdict="합격"))):
        found, = beside(record, event)
        assert "as a pass" in found or "that nobody made" in found, (record, event, found)
    for change in (dict(photoHash="2"), dict(modelVerdict="OK"), dict(verdict="불합격"), dict(humanVerdict="NG"), dict(overrideHistory=[said(1, "NG")])):
        assert beside(passed, dict(waits, **change)), change


def test_a_difference_of_a_notice_is_one_line_that_names_it(beside, tmp_path, monkeypatch):
    record, wrong = recorded(said(1, "OK")), dict(recorded(), photoHash="2", name="second.png")
    for number, stage in enumerate(("before", "compare")):
        (tmp_path / stage).mkdir(exist_ok=True)
        (tmp_path / stage / "events").write_text(json.dumps([dict(wrong, delivery="1", project="p", arrivedAt=1.)]))
        os.utime(tmp_path / stage / "events", (number, number))
    line, = beside(record, wrong)
    assert line == f"{life.ANOTHER}: first at the snapshot, photo 1, name,photoHash; verdict 재검 -> 재검, revision 1 -> 0"
    assert "part-0" not in line and "second" not in line
    assert beside(record, wrong) == {line}   # asked twice at one stage
    monkeypatch.setattr(life, "step", "return")
    assert beside(record, wrong) == set() and beside(record, dict(wrong, score=2), dict(wrong, name="third.png"))


def test_a_refused_answer_does_not_hide_which_snapshot_it_is(compare, tmp_path, monkeypatch):  # noqa: F811
    """The names of the refusals took the place of the name of the snapshot, and every notice since the beginning counted as new."""
    path, asked = P + "/review/label-check", []
    idle, event = queue(waiting=[], at=1.), dict(delivery="1", type="low_disk_space", arrivedAt=1.)
    observe(tmp_path, monkeypatch, idle, idle, [event])
    (tmp_path / "before/arrived").write_text("1")
    since = life.since_the_queue
    monkeypatch.setattr(life, "since_the_queue", lambda name, received: asked.append(name) or since(name, received))
    assert compare({}, {}) is not None and asked == ["before"]
    refused = json.dumps(dict(code="invalid_request")).encode()
    (tmp_path / "before/urls").write_text(json.dumps(["/api/v2" + path]))
    (tmp_path / "before/0").write_bytes(refused)
    (tmp_path / "before/0.status").write_text("422")
    monkeypatch.setattr(life, "api", SimpleNamespace(origin="", http=SimpleNamespace(get=lambda url, timeout: SimpleNamespace(status_code=422, content=refused))))
    life.snapshot("before", False)
    assert asked == ["before"] * 2


def test_the_published_version_sends_the_body_as_it_waited_and_this_release_names_no_person(monkeypatch):
    monkeypatch.setattr(life, "step", "compare", raising=False)
    kept = text(overrideHistory=[said(1, "NG")])
    assert "actor" in kept["overrideHistory"][0]
    waited, sent = with_first(kept), dict(kept, delivery="1", arrivedAt=datetime(2026, 12, 30, 1, tzinfo=timezone.utc).timestamp())
    for opened, right in (("2026-12-30T02:00:00+00:00", True), ("2026-12-30T00:30:00+00:00", False)):
        found = life.receipts_match(waited, queue(waiting=[], attempts=[attempt()], opened=opened, **filed(n1=kept)), [sent], 0)
        assert (found == set()) is right, found
    assert life.differing(kept, life.named_body(kept)) == set()
    assert life.differing(kept, dict(kept, overrideHistory=[dict(said(1, "NG"), actor="another")])) == {"overrideHistory"}


def test_a_pass_that_the_journey_took_back_is_asked_for_in_every_field(monkeypatch):
    monkeypatch.setattr(life, "step", "continue", raising=False)
    monkeypatch.setattr(life, "get", lambda path: dict(displayName="폴더 검사"))
    old = whole(verdict="NG", decision="OK", decisionRevision=1, reviewer="admin", reviewedAt="t", previousDecision=None, returnedFor=None, reasonCode="operator_decision")
    due, url = life.rejected_since(old, R, 1, "a.png"), "/api/v2" + R + "/photos"
    assert due["reasonMessage"] and due["decisionRevision"] == 2 and life.another_photo(due, dict(due), url) == set()
    assert life.another_photo(due, old, url) >= {"decision", "verdict", "returnedFor", "rejectElsewhere"}   # it still passes
    for key in ("decision", "verdict", "decisionRevision", "needsReview", "returnedFor", "reasonMessage", "previousDecision", "rejectElsewhere", "reviewer"):
        assert key in life.another_photo(due, dict(due, **{key: "x"}), url), key


@pytest.mark.parametrize("notices, right", [
    ([("합격", "OK", 1, 5), ("재검", None, 2, 6)], True), ([("합격", "OK", 1, 5)], False), ([("재검", None, 2, 6)], False), ([], False),
    ([("합격", "OK", 1, 5), ("재검", None, 2, 6), ("합격", "OK", 3, 7)], False), ([("합격", "OK", 1, 5), ("재검", None, 2, 5)], False),
    ([("합격", "OK", 1, 5), ("불합격", "NG", 2, 6)], False)])
def test_the_receiver_is_told_that_a_pass_was_taken_back(tmp_path, monkeypatch, notices, right):
    errors = []
    (tmp_path / "url").write_text("registered")
    (tmp_path / "base").write_text(P)
    (tmp_path / "copy").write_text(json.dumps([R, "x"]))
    (tmp_path / "rejected").write_text(json.dumps([P + "/inspections/new", 1, "part-0.png"]))
    os.utime(tmp_path / "rejected", (5.5, 5.5))
    history = {None: [], "OK": [said(1, "OK")], "NG": [said(1, "OK"), said(2, "NG")]}
    sent = [dict(decisionId="r-1", verdict=verdict, humanVerdict=human, delivery=str(number), noticeRevision=revision, arrivedAt=float(revision),
                 overrideHistory=history[human] if human else [said(1, "OK"), said(2, None, "undo")], reasons=["changed_evidence", "conflicting_decisions"])
            for verdict, human, number, revision in [("재검", "first", 1, 0), *notices] if human != "first"]
    sent.insert(0, dict(decisionId="r-1", verdict="재검", humanVerdict=None, delivery="1", arrivedAt=1., overrideHistory=[], reasons=["low_confidence"]))
    for name, value in dict(root=tmp_path, step="continue", fail=errors.append, notices=lambda: sent, time=SimpleNamespace(sleep=lambda seconds: None)).items():
        monkeypatch.setattr(life, name, value, raising=False)
    life.taken_back_told(P)
    assert (errors == []) is right, errors


# ---------- the sixth round (section 14): one case for each rule, with the neighbours of the record that showed it

class Journal:
    """A small journey with the marks of its acts and the order of the listener. Second n is place n of the listener."""

    def __init__(self, root, monkeypatch, *, marked=True):
        self.root, self.events, self.records, self.errors = root, [], [], []
        (root / "before").mkdir()
        (root / "before/urls").write_text("[]")
        (root / "base").write_text(P)
        (root / "url").write_text("registered")
        (root / "copy").write_text(json.dumps([R, "copy"]))
        for name, value in dict(root=root, step="continue", fail=self.errors.append, notices=lambda: self.events, result=lambda fact: None,
                                published=lambda path: dict(items=self.records), time=SimpleNamespace(sleep=lambda seconds: None)).items():
            monkeypatch.setattr(life, name, value, raising=False)
        if marked:
            self.act("serving", 0, 0, release=life.PUBLISHED)

    def act(self, name, start, end, opened=None, **facts):
        with (self.root / "acts").open("a") as stream:
            for phase, second in (("start", start), ("end", end)):
                stream.write(json.dumps(dict(act=name, phase=phase, at=BEGAN + second, place=second, opened=phase == "end" and opened or None, **facts)) + "\n")

    def arrives(self, second, record, **values):
        event = dict(record, delivery=str(second + 1), arrivedAt=BEGAN + second, place=second) | values
        self.events.append(event)
        return event

    def story(self):
        """Reviewed at 1, passed by a person at 2, told at 3; the update from 10 to 12; the same picture rejected at 20, told at 22."""
        ok = dict(said(1, "OK"), at=at_second(2))
        self.first, self.passed = recorded(), recorded(ok)
        self.taken = recorded(ok, dict(said(2, None, "undo"), at=at_second(20)), reasons=["changed_evidence", "conflicting_decisions"])
        self.records.append(self.passed)
        self.act("decide", 2, 3, decision="r-1", verdict="OK")
        self.act("serving", 10, 12, release=life.RELEASED, opened=at_second(11))
        (self.root / "rejected").write_text(json.dumps([P + "/inspections/new", 1, "part-0.png"]))
        self.act("decide", 20, 21, decision="new-1", verdict="NG")
        self.arrives(1, self.first)
        self.arrives(3, self.passed)
        self.arrives(22, life.named_body(self.taken), noticeRevision=9)
        return self

    def found(self):
        (self.root / "reported").unlink(missing_ok=True)
        return life.against_the_record("p", self.events)


def at_second(second):
    return datetime.fromtimestamp(BEGAN + second, timezone.utc).isoformat()


@pytest.fixture
def journal(tmp_path, monkeypatch):
    return Journal(tmp_path, monkeypatch)


def test_rule_1_a_verdict_is_placed_by_the_listener_and_by_no_word_of_the_notice(journal):
    story = journal.story()
    assert story.found() == set()
    # The same pass at every place: only while the approval stood. Its own words and its own times say nothing.
    for second, right in ((1, False), (2, True), (3, True), (9, True), (13, True), (20, True), (21, False), (23, False), (40, False)):
        for words in ({}, dict(time=at_second(3)), dict(noticeRevision=99)):
            by = life.named_body(story.passed) if second > 11 else story.passed
            journal.events[1] = dict(by, delivery="2", place=second, arrivedAt=BEGAN + 3, **(words if second > 11 or "time" not in words else {}))
            if "noticeRevision" in words and second < 11:
                continue
            assert (story.found() == set()) is right or words.get("time") and "time" not in story.passed, (second, words, story.found())
    journal.events[1] = dict(story.passed, delivery="2")   # no place and no time: it is not excused
    assert story.found()


def test_rule_1_a_new_approval_opens_the_way_again(journal):
    story = journal.story()
    again = recorded(*story.taken["overrideHistory"], dict(said(3, "OK"), at=at_second(30)))
    (journal.root / "inspected").write_text(json.dumps([again]))
    event = journal.arrives(31, life.named_body(again), noticeRevision=10)
    assert story.found()   # nobody approved it again
    (journal.root / "acts").write_text("")
    journal.act("serving", 0, 0, release=life.PUBLISHED)
    journal.act("serving", 10, 12, release=life.RELEASED, opened=at_second(11))
    for second, verdict in ((2, "OK"), (20, None), (30, "OK")):
        journal.act("decide", second, second + 1, decision="r-1", verdict=verdict)
    assert story.found() == set()
    event.update(place=29)
    assert story.found()


def test_rule_1_the_listener_gives_the_order(journal, monkeypatch):
    story = journal.story()
    for number, event in enumerate(journal.events):
        event["place"] = number
    assert not [one for one in life.the_order_holds(journal.events, True)]
    for change in (lambda events: events.pop(0), lambda events: events.reverse(), lambda events: events[1].pop("place"), lambda events: events[1].update(place=True)):
        events = deepcopy(journal.events)
        change(events)
        assert [*life.the_order_holds(events, True)] == ["the listener lost the order of arrival"]
    assert not [*life.the_order_holds(journal.events, False)]
    for history in ([], [dict(said(1, "NG"), at=at_second(2))], [dict(said(1, "OK"), at=at_second(9))]):   # another act, or another time
        monkeypatch.setattr(life, "published", lambda path, history=history: dict(items=[dict(story.passed, overrideHistory=history)]))
        assert [*life.the_order_holds(journal.events, False)] == ["the record of photo 1 does not have the decisions of the journey"]


def test_rule_1_the_listener_counts_what_arrives(tmp_path, monkeypatch):
    """The program itself, without its certificate: the place goes on after a start, and a sender cannot name one."""
    import http.client
    import threading
    servers = []

    class Plain(life.HTTPServer):
        def __init__(self, address, handler):
            super().__init__(("127.0.0.1", 0), handler)
            servers.append(self)
    monkeypatch.setattr(life, "HTTPServer", Plain)
    monkeypatch.setattr(life.ssl, "SSLContext", lambda kind: SimpleNamespace(load_cert_chain=lambda *files: None, wrap_socket=lambda plain, server_side: plain))
    for start in (0, 2):
        thread = threading.Thread(target=life.listen, args=(tmp_path, "127.0.0.1"), daemon=True)
        thread.start()
        while len(servers) <= start // 2:
            time.sleep(.01)
        for number in (start, start + 1):
            body = json.dumps(dict(place=70, arrivedAt=1., delivery="9")).encode()
            link = http.client.HTTPConnection("127.0.0.1", servers[-1].server_port, timeout=10)
            link.request("POST", "/", body, {"X-Modu-Delivery-Id": str(number)})
            assert link.getresponse().status == 204
            link.close()
        servers[-1].shutdown()
        thread.join(10)
        servers[-1].server_close()
    received = [json.loads(line) for line in (tmp_path / "received").read_text().splitlines()]
    assert [(one["place"], one["delivery"]) for one in received] == [(n, str(n)) for n in range(4)] and all(one["arrivedAt"] > 1 for one in received)


def test_rule_2_a_receipt_has_a_proven_sender(journal):
    journal.act("serving", 10, 14, release=life.RELEASED, opened=at_second(12))
    journal.act("serving", 20, 24, release=life.PUBLISHED)
    journal.act("serving", 30, 34, release=life.RELEASED, opened=at_second(32))
    journal.act("serving", 40, 42, release=life.NOBODY)
    journal.act("serving", 50, 52, release=life.RELEASED)
    returned = dict(attempts=[[22, at_second(22), 1, 204, None, "drift_alert"]])
    old, new = life.PUBLISHED, life.RELEASED
    for second, due in ((5, old), (10, old), (11, old), (13, new), (15, new), (19, new), (22, None), (25, old), (31, old), (33, new), (35, new), (41, new), (45, None), (51, new), (60, new)):
        assert life.sender(dict(place=second, arrivedAt=BEGAN + second, delivery="22")) == due, second
    assert life.sender(dict(place=22, arrivedAt=BEGAN + 22, delivery="22"), returned) == old   # the ledger of the server that came back has it
    assert life.sender(dict(place=22, arrivedAt=BEGAN + 22, delivery="23"), returned) is None
    assert life.sender(dict(arrivedAt="soon")) is None


def test_rule_2_nothing_is_excused_by_an_unknown_sender(monkeypatch):
    monkeypatch.setattr(life, "root", None, raising=False)
    monkeypatch.setattr(life, "step", "compare", raising=False)
    gate = dict(type="field_gate_opened", gate=dict(reviewAllNormal=False, verified=True), message="이전 기준")
    cases = ((PASS_, PASS_, (True, False, False)), (gate, gate, (True, False, False)), (gate, life.as_it_leaves(gate), (False, True, False)),
             (text(overrideHistory=[said(1, "NG")]), text(overrideHistory=[said(1, "NG")]), (True, False, False)),
             (REJECT, REJECT, (True, True, True)))
    for kept, sent, due in cases:
        made = [[*attempt()[:-1], kept.get("type", "decision")]]
        for opened, right in zip(("2026-12-30T02:00:00+00:00", "2026-12-30T00:30:00+00:00", None), due):
            now = queue(waiting=[], attempts=made, opened=opened, **filed(n1=kept))
            assert (life.receipts_match(with_first(kept), now, [dict(sent, delivery="1", arrivedAt=BEGAN)], 0) == set()) is right, (sent, opened)


def test_rule_3_everything_inspected_is_held_against_a_list(journal, monkeypatch):
    story = journal.story()
    refused = recorded(dict(said(1, "NG"), at=at_second(20)), decisionId="new-1", runId="new")
    waits = recorded(decisionId="new-2", runId="new", rowId=2, name="part-1.png")
    since = [story.taken, refused, waits]
    told = [journal.arrives(second, life.named_body(row), noticeRevision=second) for second, row in ((18, dict(refused, **{
        key: recorded()[key] for key in ("verdict", "humanVerdict", "reasons", "overrideHistory")})), (19, waits), (23, refused))]
    journal.events.sort(key=lambda event: event["place"])
    monkeypatch.setattr(life, "notices_in", lambda source: queue(waiting=[]))
    monkeypatch.setattr(life, "get", lambda path: dict(items=since) if path.endswith("/decisions") else dict(items=[dict(id=1), dict(id=2)]))
    monkeypatch.setattr(life, "journeyed", lambda: "p")
    monkeypatch.setenv("MV_DATA", str(journal.root))
    events = deepcopy(journal.events)

    def left(change=lambda: None, step="continue"):
        journal.errors.clear()
        journal.events[:] = deepcopy(events)
        (journal.root / "reported").unlink(missing_ok=True)
        monkeypatch.setattr(life, "step", step)
        change()
        life.reconcile(P)
        return [*journal.errors]

    assert left() == []
    for step in ("continue", "return"):   # one photo, another, one that is in no list, the last word missing, a later one that says less
        for change in (lambda: journal.events[-1].update(verdict="합격"), lambda: journal.events[3].update(verdict="합격"), lambda: journal.events[3].update(photoHash="2"),
                       lambda: journal.events.append(dict(told[1], decisionId="new-9", place=30)), lambda: journal.events.pop(-1), lambda: journal.events.pop(3),
                       lambda: journal.events.append(dict(journal.events[2], place=31)), lambda: since.append(dict(waits, decisionId="new-3"))):
            assert left(change, step), step
            del since[3:]


def test_rule_4_a_correction_is_a_decision_that_takes_the_pass_back(journal):
    story = journal.story()

    def left(change=lambda events: None):
        journal.errors.clear()
        events, kept = deepcopy(journal.events), journal.events[:]
        change(events)
        journal.events[:] = events
        (journal.root / "reported").unlink(missing_ok=True)
        life.taken_back_told(P)
        journal.errors += life.stream(journal.events)
        journal.events[:] = kept
        return [*journal.errors]

    assert story and left() == []
    history = journal.events[2]["overrideHistory"]
    for change in (dict(type="field_pass_miss"), dict(type="drift_alert"), dict(verdict="불합격"), dict(humanVerdict="OK"), dict(humanVerdict="NG"), dict(reasons=["conflicting_decisions"]),
                   dict(reasons=["changed_evidence"]), dict(reasons=[]), dict(overrideHistory=history[:1]), dict(overrideHistory=[]), dict(overrideHistory=None),
                   dict(overrideHistory=[history[0], dict(history[1], decision="OK")]),
                   dict(overrideHistory=[history[0], dict(history[1], previous="NG")]), dict(overrideHistory=[history[0], {key: value for key, value in history[1].items() if key != "previous"}]), dict(overrideHistory=[history[0], dict(history[1], event="decision")]),
                   dict(decisionId="r-2"), dict(place=19), dict(noticeRevision=None), dict(delivery="2")):
        assert left(lambda events: events[2].update(change)), change
    for gone in (0, 1, 2):   # the first review, the pass, the correction
        assert left(lambda events: events.pop(gone)), gone
    assert left(lambda events: events.insert(1, events.pop(0))) and left(lambda events: events.append(dict(events[1], place=30)))


def test_rule_4_the_published_server_tells_every_state(journal):
    story, idle = journal.story(), queue(waiting=[])
    assert not [*life.every_state_told(idle, journal.events)]
    for change in (lambda events: events.pop(0), lambda events: events.pop(1), lambda events: events.insert(0, events[1]), lambda events: events.insert(0, events.pop(1)),
                   lambda events: events[0].update(place=30)):
        events = deepcopy(journal.events)
        change(events)
        assert [*life.every_state_told(idle, events)] and story
        assert not [*life.every_state_told(queue(waiting=[[9, "decision", 0, "r-1"]]), events)]   # its own decision still waits
        for other in ([9, "drift_alert", 0, None], [9, "decision", 0, "r-2"], [9, "field_pass_miss", 0, "r-1"]):
            assert [*life.every_state_told(queue(waiting=[other], failed=[[8, "drift_alert"]]), events)], other


def test_rule_5_no_number_comes_from_the_card_alone(monkeypatch):
    url = "/api/v2" + M + "/routing-forecast"
    photos = [dict(split="test", label="양품" if i % 2 else "불량") for i in range(20)]
    matrix = dict(labels=["불량", "양품"], cells=[[10, 0], [1, 9]])
    charts = {M + "/evaluation-charts": dict(preview=dict(normalLabels=["양품"]))}
    for facts, brought, confusion, right in (
            (dict(missed=0, defects=10), photos, matrix, True), (dict(missed=0), photos, matrix, True), (dict(missed=0, defects=10), [], matrix, True),
            (dict(missed=0, defects=10), photos, None, False), ({}, photos, matrix, False), ({}, photos, None, False), ({}, [], None, False), (dict(missed=0), [], None, False), (dict(missed=0, defects=10), photos[:18], None, False),
            (dict(missed=0, defects=10), [dict(one, split="val") for one in photos], None, False), (dict(missed=0, defects=10), [dict(one, label=None) for one in photos], None, False)):
        monkeypatch.setattr(life, "published", {M + "/results": dict(split="test", evaluationFacts=facts, confusion=confusion), P + "/photos": dict(items=brought), **charts}.get)
        assert life.usable(told_use(), {}, ({},), url) is right, (facts, len(brought), confusion)


def test_rule_6_an_exception_is_as_narrow_as_its_cause(monkeypatch):
    """The pair, the kind of a value, and the row that joins; the summary and the beginning of a history stand in cases of their own."""
    estimate, restore = life.PROJECT + "/training/estimate", life.SERVER + "/disk-usage"
    monkeypatch.setattr(life, "step", "compare", raising=False)
    old = dict(basis=dict(samples=[1]), estimatedSeconds=12)
    allowed = life.expected(estimate)
    assert not [*life.beyond(estimate, old, dict(basis=None, estimatedSeconds=None), allowed)] and not [*life.beyond(estimate, old, dict(old, estimatedSeconds=13), allowed)]
    for new in (dict(old, basis=None), dict(old, estimatedSeconds=None)):
        assert "does" not in "".join(found := [*life.beyond(estimate, old, new, allowed)]) and any("go together" in one for one in found)
    for step, was, new, right in (("restore-1", "2026-12-29T01:00:00Z", None, True), ("compare", "2026-12-29T01:00:00Z", None, False),
                                  ("restore-1", "2026-12-29T01:00:00Z", "2026-12-30T01:00:00Z", True), ("restore-1", "2026-12-29T01:00:00Z", "2026-12-30", False),
                                  ("compare", None, "2026-12-30T01:00:00Z", True), ("compare", None, "soon", False), ("compare", None, "2026-12-30T01:00:00", False), ("compare", None, 5, False)):
        monkeypatch.setattr(life, "step", step)
        found = [*life.beyond(restore, dict(backup=dict(finishedAt=was)), dict(backup=dict(finishedAt=new)), life.expected(restore))]
        assert (found == []) is right, (step, was, new, found)
    assert len({life.kind_of(one) for one in ("a", "2026-12-30", "2026-12-30T01:00:00Z", "a" * 64, 1, True, [], {}, None)}) == 9


def test_rule_6_a_summary_speaks_of_what_was_queued_before_it():
    summary = dict(type="passes_changed", change="c", ended=1, standing=0)
    for covering, waiting, right in ((3, 2, True), (1, 2, False), (2, 2, False)):
        backup = queue(last=3, waiting=[[waiting, "decision", 0, "a"]], texts=[[waiting, text(verdict="합격")]])
        for now, proof in ((queue(last=3, waiting=[[covering, "passes_changed", 0, None]], texts=[[covering, summary]], summaries=[summary], covered=[["c", "a", "재검"]]), []),
                           (queue(last=3, waiting=[], covered=[["c", "a", "재검"]]), [dict(summary, delivery=str(covering), arrivedAt=1.)])):
            assert bool(life.notices_follow(backup, now, proof) & {"a waiting notice is lost", "a waiting notice changed"}) is not right, (covering, waiting)


def test_rule_6_the_beginning_of_a_history_is_whole(journal):
    ok, undone = (dict(said(n, decision, event), at=at_second(n)) for n, decision, event in ((1, "OK", "decision"), (2, None, "undo")))
    record = recorded(ok, undone)
    journal.records.append(record)
    beginning = recorded(ok)
    event = journal.arrives(1, beginning)
    assert journal.found() == set()
    for key in ("pid", "revision", "event", "decision", "actor", "at"):
        for value in ("x", life.ABSENT):
            changed = {one: old for one, old in ok.items() if one != key} | ({} if value is life.ABSENT else {key: value})
            event.update(overrideHistory=[changed])
            assert journal.found(), (key, value)
    event.update(overrideHistory=[ok], reasons=["low_confidence"])   # a person decided, and the reason says that nobody did
    assert journal.found()


# ---------- the two warnings about a pass that was taken back (the fifth hosted life)

def test_the_warning_of_a_correction_stands_until_the_receiver_has_it(journal, monkeypatch):
    """Both of its places, before and after the notice, and with another text than that of the product."""
    story, url = journal.story(), "/api/v2" + P + "/operations-status"
    sentence, rule = life.warning("correctionWarning"), life.ADDED[life.PROJECT + "/operations-status"][".correctionWarning"]
    monkeypatch.setattr(life, "step", "compare")

    def says(records, events):
        journal.records[:], journal.events[:] = records, events
        return [rule(value, life.ABSENT, {}, url) for value in (None, sentence, "a sentence", "")]

    first, passed_, taken = story.events
    none, due = [True, False, False, False], [False, True, False, False]
    assert says([story.passed], [first, passed_]) == none and says([story.first], [first]) == none
    assert says([story.taken], [first, passed_]) == due and says([story.taken], [first, passed_, taken]) == none
    assert says([story.taken], [first]) == none                              # it was never told of the pass
    assert says([story.taken], [dict(passed_, type="field_pass_miss")]) == none
    assert says([story.taken], [dict(passed_, decisionId="r-2")]) == none
    monkeypatch.setattr(life, "step", "restore-1")                            # what was told since is not in the backup
    assert says([story.passed], [first, passed_, taken]) == none and says([story.taken], [first, passed_, taken]) == due
    assert [rule(value, life.ABSENT, {}, url.replace(P, "/projects/other")) for value in (None, sentence)] == [True, False]
    row = {}
    for arrived, settled, absent, there in ((False, False, False, True), (True, False, True, True), (True, True, True, False)):
        assert (life.warned_until_told(row, settled, arrived) == {}) is absent
        assert (life.warned_until_told(dict(correctionWarning=sentence), settled, arrived) == dict(correctionWarning=sentence)) is there
        assert life.warned_until_told(dict(correctionWarning="a sentence"), settled, arrived) != dict(correctionWarning="a sentence")


@pytest.mark.parametrize("folder, photo, due", [
    ("합격", 2, True), ("합격", 1, False), ("재검", 2, False), ("불합격", 2, False), (None, 2, False)])
def test_the_warning_of_a_copy_stands_while_the_file_lies_in_the_pass_folder(journal, monkeypatch, folder, photo, due):
    rows = [dict(id=1, name="a.png", decision="OK", verdict="REVIEW", needsReview=False), dict(id=2, name="b.png", decision=None, verdict="REVIEW", needsReview=True)]
    monkeypatch.setattr(life, "published", lambda path: dict(items=rows))
    if folder:
        file = journal.root / "line/out/copy" / folder / f"{photo}-{rows[photo - 1]['name']}"
        file.parent.mkdir(parents=True)
        file.write_bytes(b"x")
    rule, url = life.ADDED[life.PROJECT + "/operations-status"][".passCopyWarning"], "/api/v2" + P + "/operations-status"
    assert [rule(value, life.ABSENT, {}, url) for value in (None, life.warning("passCopyWarning"), "a sentence")] == [not due, due, False]


@pytest.mark.parametrize("key", ["correctionWarning", "passCopyWarning"])
def test_no_warning_stays_when_the_receiver_has_every_correction(key):
    clean = dict(status=dict(correctionWarning=None, passCopyWarning=None), runs={R: dict(view={}, page=dict(items=[{}, {}]))})
    assert not [*life.no_warning_left(P, clean, [R])]
    for path, one in ((P + "/operations-status", clean["status"]), (R, clean["runs"][R]["view"]), ("photos", clean["runs"][R]["page"]["items"][1])):
        one[key] = life.warning(key)
        found = [*life.no_warning_left(P, clean, [R])]
        one.pop(key)
        assert len(found) == 1 and key in found[0], path


def test_a_backup_is_told_by_each_release_with_its_own_fields(monkeypatch):
    row = new_rows(monkeypatch, life.SERVER + "/backups", ("history",))[0]
    earlier_form = {key: value for key, value in row.items() if key not in life.LATER_BACKUP}
    for step, whole, short in (("compare", True, False), ("return", False, True)):
        monkeypatch.setattr(life, "step", step, raising=False)
        assert [life.joins(life.SERVER + "/backups", ("history",), one, {}) for one in (row, earlier_form)] == [whole, short]
        for key, value in dict(result="failed", durationSeconds=60., archive="../a.tar.gz", photos=0, error="x", finishedAt="soon", startedAt="2999-01-01T00:00:00+00:00").items():
            assert not life.joins(life.SERVER + "/backups", ("history",), dict(row if whole else earlier_form, **{key: value}), {}), key


# ---------- the seventh round (section 15): the model of the receiver, and what is asked of its state

def runs_of_a_server(journal):
    """Published from 0, this release from 10, the return from 40, this release again from 50, two restores at 60 and 70."""
    for second, release in ((10, life.RELEASED), (40, life.PUBLISHED), (50, life.RELEASED), (60, life.NOBODY), (70, life.NOBODY), (75, life.RELEASED)):
        journal.act("serving", second, second + 1, release=release, opened=at_second(second))


def test_the_model_receiver_drops_repeats_and_follows_the_largest_revision(journal):
    runs_of_a_server(journal)
    ok, ng = said(1, "OK"), said(1, "NG")
    waits, passed, refused = (life.named_body(recorded(*history)) for history in ((), (ok,), (ng,)))

    def read(*steps):
        events = [dict(one, place=second, arrivedAt=BEGAN + second, delivery=str(number), **({} if revision is None else dict(noticeRevision=revision)), **more)
                  for second, number, revision, one, more in ((*step, {})[:5] for step in steps)]
        follows, wrong = life.receiver(events)
        return follows.get("r-1", {}).get("place"), len(wrong)

    (journal.root / "before.notices").write_text(json.dumps(queue(waiting=[[1, "decision", 0, "r-1"]], texts=[[1, passed]])))
    for steps, due in (
            ([(1, 1, None, waits), (2, 2, None, passed)], (2, 0)),                          # the published server, in order
            ([(12, 1, 5, waits), (13, 2, 6, refused)], (13, 0)),
            ([(12, 1, 5, waits), (13, 2, 6, waits)], (13, 0)),                              # the same said again
            ([(12, 1, 5, waits), (13, 2, 5, waits)], (12, 0)),
            ([(12, 1, 5, waits), (13, 2, 5, refused)], (12, 1)), ([(12, 1, 5, waits), (13, 2, 4, refused)], (12, 1)),
            ([(12, 1, 5, waits), (13, 2, None, refused)], (12, 1)), ([(12, 1, 5, waits), (13, 2, True, refused)], (12, 1)),
            ([(12, 1, 5, waits), (13, 2, "6", refused)], (12, 1)), ([(12, 1, None, waits)], (None, 1)),   # nothing orders it, so it is left
            ([(12, 1, None, refused), (13, 2, 5, waits)], (13, 1)),
            ([(1, 1, None, waits), (12, 2, None, refused)], (1, 1)),
            ([(12, 1, 5, refused), (42, 2, None, waits)], (12, 1)),                          # the returned server knows no revision
            ([(12, 1, 5, waits), (13, 1, 5, waits)], (12, 1)),                               # the receiver had taken it
            ([(12, 1, 5, waits, dict(answered=False)), (13, 1, 5, waits)], (12, 0)), ([(12, 1, 5, waits, dict(answered=False)), (13, 1, 5, waits), (14, 1, 5, waits)], (12, 1)),
            ([(12, 1, 5, waits), (13, 1, 6, refused)], (12, 1)), ([(12, 1, 5, waits), (13, 1, 5, dict(waits, score=1))], (12, 1)),
            ([(12, 1, 5, waits), (42, 1, 5, waits)], (12, 1)), ([(12, 1, 5, waits), (52, 1, 5, waits)], (12, 1)),   # taken, and sent by another run
            ([(12, 1, 5, waits, dict(answered=False)), (42, 1, 5, waits)], (12, 0)),
            ([(12, 1, 5, passed), (76, 1, 5, dict(passed, modelDisplayName="other", overrideHistory=[]))], (12, 0)),   # what the guide says of a restore
            ([(12, 1, 5, passed), (76, 1, 5, dict(passed, photoHash="2"))], (12, 1)), ([(12, 1, 5, passed), (76, 1, 6, passed)], (12, 1)),
            ([(12, 1, 5, passed), (76, 1, 5, refused)], (12, 1)), ([(12, 1, 5, refused), (76, 1, 5, refused)], (12, 1)),
            ([(12, 1, 5, passed), (13, 1, 5, dict(passed, modelDisplayName="other"))], (12, 1))):
        assert read(*steps) == due, (steps, read(*steps))
    events = [dict(waits, project=project, delivery="1", place=12, arrivedAt=BEGAN + 12, noticeRevision=5, score=n, decisionId=f"{project}-1") for n, project in enumerate("pq")]
    assert life.receiver(events)[1] == []   # a number counts in its project
    alert = dict(type="drift_alert", decisionId="r-1", project="p", delivery="1", place=12, arrivedAt=BEGAN + 12)
    assert life.receiver([alert]) == ({}, [])


def test_the_objections_of_the_stream_are_told_once(journal, monkeypatch):
    journal.story()
    assert life.stream(journal.events) == set()
    journal.events[-1].update(delivery="2")
    line, = life.stream(journal.events)
    assert line.startswith("a delivery number arrived again with another body: first at continue, photo 1, verdict ") and "part-0" not in line
    monkeypatch.setattr(life, "step", "return")
    assert life.stream(journal.events) == set()


def test_a_list_belongs_to_the_data_that_had_the_inspection(journal):
    runs_of_a_server(journal)
    assert [life.data_of(dict(place=second)) for second in (1, 12, 39, 41, 52, 61, 71, 90)] == [0, 0, 0, 1, 1, 2, 3, 3]
    for second, inside in ((5, {-1, 0, 1, 2, 3}), (20, {0}), (55, {1}), (80, {3})):
        assert {data for data in range(-1, 4) if life.stands(dict(at=BEGAN + second), data)} == inside, second
    refused = recorded(dict(said(1, "NG"), at=at_second(20)), decisionId="new-1", runId="new")
    (journal.root / "rejected").write_text(json.dumps([P + "/inspections/new", 1, "part-0.png"]))
    journal.act("decide", 20, 21, decision="new-1", verdict="NG")
    (journal.root / "inspected").write_text(json.dumps([refused]))
    waits = recorded(decisionId="new-1", runId="new")
    for second, record, right in ((15, waits, True), (22, refused, True), (42, refused, False), (76, waits, False), (76, refused, False)):
        journal.events[:] = []
        journal.arrives(second, life.named_body(record), noticeRevision=second)
        assert (journal.found() == set()) is right, second
    (journal.root / "inspected-3").write_text(json.dumps([waits]))
    assert journal.found() and life.lists() == [(0, [refused]), (3, [waits])]
    journal.events[0].update(life.named_body(waits))
    assert journal.found() == set()   # the list of these data has it


def test_a_pass_is_taken_back_only_on_the_data_that_had_the_reject(journal):
    story = journal.story()
    journal.act("serving", 40, 41, release=life.PUBLISHED)
    journal.act("serving", 50, 51, release=life.RELEASED, opened=at_second(50))
    for second, right in ((22, True), (39, True), (52, False)):   # the list of these data does not have it, so the published history has to
        journal.events[-1].update(place=second, arrivedAt=BEGAN + second)
        assert (story.found() == set()) is right, second


def test_the_receiver_ends_with_the_last_word_of_every_record(journal):
    story, one = journal.story(), queue(waiting=[], address=True)
    (journal.root / "inspected").write_text(json.dumps([story.taken]))
    assert life.last_word(journal.events, one) == set()
    kept = deepcopy(journal.events)
    for change in (lambda events: events.pop(), lambda events: events.clear(), lambda events: events[-1].update(verdict="합격"), lambda events: events[-1].pop("verdict"),
                   lambda events: events[-1].update(noticeRevision=None), lambda events: events[-1].update(overrideHistory=[]),
                   lambda events: events.append(dict(life.named_body(story.passed), noticeRevision=10, delivery="50", place=70, arrivedAt=BEGAN + 70))):
        journal.events[:] = deepcopy(kept)
        change(journal.events)
        assert life.last_word(journal.events, one), change
        assert not life.last_word(journal.events, dict(one, waiting=[[9, "decision", 0, "r-1"]]))
        for other in ([9, "decision", 0, "r-2"], [9, "drift_alert", 0, None], [9, "field_pass_miss", 0, "r-1"]):
            assert life.last_word(journal.events, dict(one, waiting=[other])), other
        assert life.last_word(journal.events, dict(one, address=False, waiting=[[9, "decision", 0, "r-1"]]))
    (journal.root / "inspected").unlink()
    journal.events[:] = kept[:1]
    assert life.last_word(journal.events, one)   # the published record alone: its pass was not told


def test_a_state_that_was_not_told_has_a_supersession_of_its_own(journal):
    journal.act("serving", 10, 12, release=life.RELEASED, opened=at_second(11))
    rows = [recorded(said(1, "NG"), decisionId=name, rowId=n) for n, name in enumerate(("new-1", "new-2"), 1)]
    sent = [dict(life.named_body(row), delivery=str(number)) for number, row in ((14, recorded(decisionId="new-1")), (15, recorded(decisionId="new-2")), (18, rows[0]), (20, rows[1]))]

    def left(events, *replaced):
        attempts = [[number, "2026-12-30T01:00:01Z", 1, None, life.SUPERSEDED, "decision"] for number in replaced]
        return [*life.every_state_told(queue(waiting=[], attempts=attempts), events, rows)]

    assert left(sent) == []
    assert left(sent[1:]) and left(sent[1:], 19) and left(sent[1:], 14) == []
    assert left(sent[2:], 14) and left(sent[2:], 14, 15) == [] and left(sent[2:], 14, 19) == []   # one attempt stands for one state
    assert left(sent[:2] + sent[3:], 17)   # the last word is never replaced

    def used(*numbers, **more):
        attempts = [[number, "", 1, None, life.SUPERSEDED, "decision"] for number in numbers]
        return [*life.every_state_told(queue(**dict(dict(waiting=[], last=20, attempts=attempts), **more)), sent, rows)]

    assert used(16, 17, 19) == [] == used(16, 19, waiting=[[17, "drift_alert", 0, None]]) == used(16, 19, failed=[[17, "drift_alert"]])
    assert used(16, 19) and used(16, 17, 19, last=21)   # a number that nothing accounts for, whoever's it was
    assert not [*life.every_state_told(queue(waiting=[[9, "decision", 0, "new-1"]]), sent[1:], rows)]


def test_a_decision_of_the_journey_is_in_the_list_of_its_server(journal):
    story = journal.story()
    refused = recorded(dict(said(1, "NG"), at=at_second(20)), decisionId="new-1", runId="new")
    assert [*life.decisions_kept(0, [story.taken, refused])] == [] == [*life.decisions_kept(-1, [story.passed])]
    for rows in ([story.taken, recorded(decisionId="new-1")], [story.passed, refused], [refused], [story.taken],
                 [story.taken, dict(refused, overrideHistory=[dict(said(1, "NG"), at=at_second(30))])], [story.taken, refused, recorded(said(1, "OK"), decisionId="new-2")]):
        assert [*life.decisions_kept(0, rows)], rows


def test_a_body_is_whole_and_nothing_arrives_before_it_was_saved(journal):
    policy = dict(reviewThreshold=.8)
    story = journal.story()
    for record in (story.first, story.passed):
        record.update(policy=policy)
    for event in journal.events:
        event.update(policy=policy)
    assert journal.found() == set()
    for n in range(3):
        for field in ("policy", "verdict", "reasons", "photoHash", "humanVerdict", "modelVerdict"):
            kept = journal.events[n].pop(field)
            assert journal.found(), (n, field)
            journal.events[n][field] = kept
    for n, second, right in ((1, 1.9, False), (1, 2., True), (2, 19., False), (2, 20.5, True)):
        kept = journal.events[n]["arrivedAt"]
        journal.events[n]["arrivedAt"] = BEGAN + second
        assert (journal.found() == set()) is right, (n, second)
        journal.events[n]["arrivedAt"] = kept
    journal.events[0].update(carriedDecision=dict(reviewedAt=at_second(5)))
    story.passed.update(carriedDecision=dict(reviewedAt=at_second(5)))
    journal.events[1].update(carriedDecision=dict(reviewedAt=at_second(5)))
    assert any("before the decision" in one for one in journal.found())


@pytest.mark.parametrize("wrong", [None, "never again", "another number", "another body", "pass lost", "reject lost", "no revision", "review after"])
def test_the_last_batch_goes_through_the_same_rules(journal, monkeypatch, wrong):
    """``inspect_last`` against a small server: two photos, a pass and a reject, and no answer to the reject once."""
    runs_of_a_server(journal)
    (journal.root / "line").mkdir()
    (journal.root / "inspected").write_text("[]")
    clock, rows, tries = [80], {}, []
    first = [recorded(decisionId=f"z-{n}", rowId=n, name=f"last-{n - 1}.png", runId="z") for n in (1, 2)]

    def tell(record, number, **more):
        clock[0] += 1
        event = dict(life.named_body(record), delivery=str(number), noticeRevision=clock[0] * 10, place=len(journal.events), arrivedAt=BEGAN + clock[0]) | more
        journal.events.append({key: value for key, value in event.items() if key != "noticeRevision" or value is not None})
        tries.insert(0, [number, at_second(clock[0]), 1 + sum(row[0] == number for row in tries), None if more.get("answered") is False else 204, "timeout" if more.get("answered") is False else None, "decision"])

    def v2(method, path, json=None, **_):
        if path.endswith("/folder"):
            for n, one in enumerate(first, 1):
                rows[n] = one
                tell(one, 100 + n)
            return dict(id="z")
        if path.endswith("/decision"):
            n, verdict = int(path.split("/")[-2]), json["decision"]
            clock[0] += 1
            rows[n] = recorded(dict(said(1, verdict), at=at_second(clock[0])), **{key: first[n - 1][key] for key in ("decisionId", "rowId", "name", "runId")})
            if verdict == "OK" and wrong != "pass lost":
                tell(rows[n], 103)
            if verdict == "NG":
                assert (journal.root / "silent").exists()
                (journal.root / "silent").unlink()
                revision = None if wrong == "no revision" else 9000
                if wrong != "reject lost":
                    tell(rows[n], 104, answered=False, noticeRevision=revision)
                if wrong not in ("never again", "reject lost"):
                    tell(rows[n] if wrong != "another body" else dict(rows[n], score=3), 105 if wrong == "another number" else 104, noticeRevision=revision)
                if wrong == "review after":
                    tell(first[1], 106 if wrong == "another number" else 105, noticeRevision=9001)
            return dict(decision=verdict)
        return {}

    @contextlib.contextmanager
    def acting(name, **facts):
        with (journal.root / "acts").open("a") as stream:
            for phase in ("start", "end"):
                stream.write(json.dumps(dict(act=name, phase=phase, at=BEGAN + clock[0], place=len(journal.events), **facts)) + "\n")
                if phase == "start":
                    yield

    answers = {"/models": lambda: dict(activeModelId="m"), "/inspections/z": lambda: dict(total=2, processed=2, reviewCount=0, counts=dict(NG=1, OK=1)), "/decisions": lambda: dict(items=[*rows.values()]), "/photos": lambda: dict(items=[
        dict(id=n, decisionRevision=0, verdict="REVIEW", decision=row["humanVerdict"], needsReview=row["humanVerdict"] is None) for n, row in rows.items()])}
    for name, value in dict(api=SimpleNamespace(v2=v2, wait=lambda *_, **__: dict(policyRevision=1)), acting=acting, photo=lambda *_: (b"x",), journeyed=lambda: "p",
                            get=lambda path: next((make() for end, make in answers.items() if path.endswith(end)), {}),
                            notices_in=lambda source: queue(waiting=[], last=max([100, *(row[0] for row in tries)]), attempts=deepcopy(tries))).items():
        monkeypatch.setattr(life, name, value, raising=False)
    monkeypatch.setenv("MV_DATA", str(journal.root))
    (journal.root / "acts").write_text("".join(json.dumps(dict(json.loads(line), place=0)) + "\n" for line in (journal.root / "acts").read_text().splitlines()))
    lines = []
    monkeypatch.setattr(life, "result", lines.append)
    life.inspect_last()
    assert (journal.errors == []) is (wrong is None), journal.errors
    if wrong is None:   # what a reader of the log needs of the notice that got no answer
        unheard, = [line for line in lines if "the notice without an answer" in line]
        body = life.digest(life.told_of(journal.events[-1]))[:16]
        assert unheard.count(f"verdict 불합격 revision 9000 body {body}") == 2 and "delivery 104" in unheard and "last-1" not in unheard
        assert lines[-1] == "inspected after the reinstall=2 receipts=5 delivery numbers=4 without an answer=1"
        life.every_photo("last")
        assert journal.errors == []


def test_the_silence_belongs_to_the_reject_of_the_last_batch(journal, monkeypatch):
    """The receiver that does not answer the pass, and hears it again, says nothing of the reject."""
    runs_of_a_server(journal)
    (journal.root / "line").mkdir()
    rows = {n: recorded(dict(said(1, verdict), at=at_second(80 + n)), decisionId=f"z-{n}", rowId=n, runId="z") for n, verdict in ((1, "OK"), (2, "NG"))}
    sample = queue(waiting=[], last=9, attempts=[])
    for name, value in dict(api=SimpleNamespace(v2=lambda *_, **__: dict(id="z"), wait=lambda *_, **__: {}), photo=lambda *_: (b"x",), decide=lambda *_: None, settled=lambda: (sample, []),
                            get=lambda path: dict(activeModelId="m", items=[dict(id=1), dict(id=2)]), notices_follow=lambda *_: set(), receipts_match=lambda *_: set()).items():
        monkeypatch.setattr(life, name, value, raising=False)
    for silent, right in ((2, True), (1, False)):
        sent = [dict(life.named_body(rows[n]), delivery=str(n), answered=answered) for n in (1, 2) for answered in ((False, True) if n == silent else (True,))]
        monkeypatch.setattr(life, "reconcile", lambda *_, sent=sent: (sample, sent))
        journal.errors.clear()
        for used in ("last", "last-out"):
            if (journal.root / "line" / used).exists():
                import shutil
                shutil.rmtree(journal.root / "line" / used)
        life.inspect_last()
        assert (journal.errors == []) is right, (silent, journal.errors)


def test_a_pass_comes_again_with_other_words_only_where_it_waited(journal):
    """The one exception to a delivery number: the backup shows that the pass waited, and the product's own rule lets it go."""
    runs_of_a_server(journal)
    passed = life.named_body(recorded(said(1, "OK")))
    later = dict(passed, modelDisplayName="other", overrideHistory=[])
    alone = dict(said(1, "OK"), at=at_second(1))

    def wrong(held, again=later):
        file = journal.root / "before.notices"
        file.unlink(missing_ok=True)
        if held is not None:
            file.write_text(json.dumps(held))
        events = [dict(one, place=second, arrivedAt=BEGAN + second, delivery="1", noticeRevision=5) for second, one in ((12, passed), (76, again))]
        return len(life.receiver(events)[1])

    waited = queue(waiting=[[1, "decision", 0, "r-1"]], texts=[[1, passed]])
    assert alone and wrong(waited) == 0
    for held in (None, queue(waiting=[]), queue(waiting=[], texts=[[1, passed]]), queue(waiting=[[2, "decision", 0, "r-1"]], texts=[[2, passed]]),
                 queue(waiting=[[1, "decision", 0, "r-1"]], texts=[[1, dict(passed, photoHash="2")]]),
                 queue(waiting=[[1, "decision", 0, "r-1"]], texts=[[1, dict(passed, verdict="불합격")]]), queue(waiting=[], others=dict(q=waited))):
        assert wrong(held) == 1, held
    assert wrong(waited, dict(later, score=9)) == 1


ROWS = [dict(id=1, decision="NG", verdict="REVIEW", needsReview=False), dict(id=2, decision=None, verdict="REVIEW", needsReview=True), dict(id=3, decision="OK", verdict="REVIEW", needsReview=False),
        dict(id=4, decision=None, verdict="NG", needsReview=False), dict(id=5, decision=None, verdict="OK", needsReview=True)]
LIST = [dict(decisionId=f"n-{n}", verdict=verdict) for n, verdict in enumerate(("불합격", "재검", "합격", "불합격", "재검"), 1)]
VIEW = dict(total=5, processed=5, reviewCount=2, counts=dict(NG=2, OK=1, REVIEW=2))


def test_every_photo_has_one_verdict_and_every_count_a_photo(tmp_path, monkeypatch):
    def left(view=VIEW, rows=ROWS, listed=LIST, whole=True):
        return life.verdicts_agree(P + "/inspections/n", view, rows, listed, whole)

    assert left() == set() == left(dict(VIEW, counts=dict(VIEW["counts"], other=0))) == left(listed=[*LIST, dict(decisionId="m-1", verdict="합격")])
    for n, word in enumerate(("재검", "합격", "재검", "합격", "합격")):   # each verdict that another source says
        assert left(listed=[dict(one, verdict=word) if i == n else one for i, one in enumerate(LIST)]), n
    for counts in (dict(NG=1, OK=1, REVIEW=2), dict(NG=2, OK=2, REVIEW=1), dict(NG=2, OK=1, REVIEW=2, other=1), dict(NG=2, REVIEW=2), {}):
        assert left(dict(VIEW, counts=counts)), counts
    for key in ("total", "processed", "reviewCount"):
        assert left(dict(VIEW, **{key: 1})), key
    assert left(listed=[*LIST, dict(decisionId="n-6", verdict="재검")])   # the inspection counts five, and the list decides on a sixth
    assert left(listed=LIST[1:]) and left(rows=ROWS[1:]) and left(rows=ROWS[1:], whole=False)
    for key in VIEW:   # an answer without its words is no agreement
        assert left({one: value for one, value in VIEW.items() if one != key}), key
    assert left(rows=[dict(id=n) for n in range(1, 6)])

    (tmp_path / "base").write_text(P)
    (tmp_path / "copy").write_text(json.dumps([P + "/inspections/n", "x"]))
    errors, answers = [], {P + "/operations-status": {}, P + "/decisions": dict(items=LIST), P + "/inspections/n": {}, P + "/inspections/n/photos": dict(items=ROWS)}
    monkeypatch.setattr(life, "root", tmp_path, raising=False)
    monkeypatch.setattr(life, "get", answers.get)
    monkeypatch.setattr(life, "fail", errors.append)
    monkeypatch.setattr(life, "result", lambda line: None)
    monkeypatch.setattr(life, "rests", lambda *_: set())   # the ground of each verdict: test_life_last_sample_2026_12_31.py
    life.every_photo("copy")
    assert errors
    errors.clear()
    answers[P + "/inspections/n"] = VIEW
    life.every_photo("copy")
    assert not errors


def test_one_sample_is_taken_when_nothing_moves(tmp_path, monkeypatch):
    """The queue is read before the receipts and after them, and a sample counts only where the two readings agree."""
    still, moving = queue(waiting=[], last=3), queue(waiting=[], last=2)
    readings, errors, arrived = iter([queue(waiting=[[3, "decision", 0, "a"]]), moving, moving, still, still, still]), [], []

    def receipts():
        arrived.append(len(arrived))
        return list(arrived)

    monkeypatch.setenv("MV_DATA", str(tmp_path))
    monkeypatch.setattr(life, "notices_in", lambda source: next(readings))
    monkeypatch.setattr(life, "notices", receipts)
    monkeypatch.setattr(life, "fail", errors.append)
    monkeypatch.setattr(life.time, "sleep", lambda seconds: None)
    assert life.settled() == (still, [0, 1, 2]) and not errors
    monkeypatch.setattr(life, "notices_in", lambda source: queue(waiting=[[3, "decision", 0, "a"]]))
    life.settled()
    assert errors


def test_each_cell_of_a_card_has_a_source_of_its_own(monkeypatch):
    url, normal = "/api/v2" + M + "/routing-forecast", {M + "/evaluation-charts": dict(preview=dict(normalLabels=["양품"]))}
    from backend.api.v2 import model_use

    def mistakes(good, bad):
        return [dict(truth=truth, prediction=name, confidence=sure) for truth, name, found in (("양품", "불량", good), ("불량", "양품", bad)) for sure in found]

    def right(wrong, policy=None, cells=((9, 1), (2, 8)), **counts):
        result = dict(split="test", total=20, evaluationFacts=dict(missed=0, defects=10), confusion=dict(labels=["불량", "양품"], cells=[*map(list, cells)]), mistakes=wrong,
                      **({} if policy is None else dict(validationPolicy=policy)))
        monkeypatch.setattr(life, "published", {M + "/results": result, **normal}.get)
        card = model_use.answer(dict(total=20, good=10, defects=10) | counts, split="test")
        return life.usable(card, {}, ({},), url)

    line = dict(effectiveThreshold=.8, effectiveDefectThreshold=.6, reason=None, counts={})
    seen = mistakes((.7, .5), (.75,))   # one good photo is rejected, one waits, and the defect that was called good waits
    exact = dict(rejected=1, reviewGood=1, review=2, missed=0)
    assert right(seen, line, **exact) and right(seen, line, **dict(exact, reviewGood=3, review=6))   # a right call can wait as well
    for change in (dict(rejected=0), dict(rejected=2, reviewGood=0, review=1), dict(rejected=0, reviewGood=2, review=3), dict(missed=1, review=1), dict(review=1), dict(reviewGood=0, review=1)):
        assert not right(seen, line, **dict(exact, **change)), change
    assert right(mistakes((.7, .5), (.85,)), line, **dict(exact, missed=1, review=1)) and not right(mistakes((.7, .5), (.85,)), line, **exact)
    assert right(seen, **dict(exact, rejected=2, reviewGood=0, review=1))         # no line is known: what the calls leave open
    assert not right(mistakes((1., .5), (.75,)), **dict(exact, rejected=0))       # as sure as can be reaches every line
    assert right([], **exact) and not right([], **dict(exact, rejected=3, reviewGood=0))   # no list of mistakes: the calls alone
    assert not right(seen, **dict(exact, missed=2, review=1))


def test_the_card_has_the_counts_of_the_results(tmp_path):
    base = "/api/v2" + P + "/models"
    urls = [base, base + "/m/results", base + "/m/routing-forecast"]
    counts = dict(total=20, good=10, defects=10, missed=0, rejected=1, review=2, reviewGood=1, reviewDefect=1)

    def left(card, forecast, policy, status=200):
        for i, (code, body) in enumerate(((200, dict(items=[dict(id="m", modelUse=card)])), (status, dict(validationPolicy=policy)), (200, dict(modelUse=forecast)))):
            (tmp_path / f"{i}.status").write_text(str(code))
            (tmp_path / str(i)).write_text(json.dumps(body))
        return [*life.cards_agree(tmp_path, urls)]

    card = told_use()
    assert left(card, card, dict(testCounts=counts)) == [] == left(None, None, {}) == left(told_use(review=None), None, {})
    assert left(card, card, dict(testCounts=dict(counts, reviewGood=2, review=3))) and left(card, card, dict(counts=counts)) and left(card, card, dict(testCounts=counts), 422)
    other = told_use(rejected=0)
    assert len(left(other, card, dict(testCounts=counts))) == 1 == len(left(card, other, dict(testCounts=counts)))
    assert left(told_use("val"), told_use("val"), dict(counts=counts)) == []


def test_the_sources_of_a_validation_card_have_the_same_photos(monkeypatch):
    """The recount by the policy is one of the sources, and not the last word over the others."""
    labels, url = ["양품", "불량"] * 10, "/api/v2" + M + "/routing-forecast"
    counts = life.product("verdict").validation_counts([(name, name, .9) for name in labels], ["양품"], .6, .6)
    chart = dict(normalLabels=["양품"], currentDefectThreshold=.6, photos=[dict(defective=name == "불량", predicted=name, score=.9) for name in labels])
    card = told_use("val", review=0, rejected=0, reviewGood=0)
    for total, brought, right in ((20, 20, True), (21, 20, False), (20, 19, False)):
        result = dict(split="val", total=total, validationPolicy=dict(reason=None, effectiveThreshold=.6, counts=counts), evaluationFacts=dict(split="val", missed=0))
        monkeypatch.setattr(life, "published", {M + "/results": result, M + "/evaluation-charts": dict(preview=chart),
                                                P + "/photos": dict(items=[dict(split="val", label=name) for name in labels[:brought]])}.get)
        assert life.usable(card, {}, ({},), url) is right, (total, brought)


def test_the_listener_is_silent_once_and_only_for_a_decision(tmp_path, monkeypatch):
    import http.client
    import threading
    made = []

    class Plain(life.HTTPServer):
        def __init__(self, address, handler):
            super().__init__(("127.0.0.1", 0), handler)
            made.append(self)
    monkeypatch.setattr(life, "HTTPServer", Plain)
    monkeypatch.setattr(life.ssl, "SSLContext", lambda kind: SimpleNamespace(load_cert_chain=lambda *files: None, wrap_socket=lambda plain, server_side: plain))
    thread = threading.Thread(target=life.listen, args=(tmp_path, "127.0.0.1"), daemon=True)
    thread.start()
    while not made:
        time.sleep(.01)
    (tmp_path / "silent").touch()
    heard = []
    for body in (dict(type="drift_alert"), dict(decisionId="a"), dict(decisionId="a")):
        link = http.client.HTTPConnection("127.0.0.1", made[0].server_port, timeout=10)
        try:
            link.request("POST", "/", json.dumps(body).encode(), {"X-Modu-Delivery-Id": "7"})
            heard.append(link.getresponse().status)
        except (http.client.HTTPException, ConnectionError):
            heard.append(None)
        link.close()
    made[0].shutdown()
    thread.join(10)
    made[0].server_close()
    assert heard == [204, None, 204] and not (tmp_path / "silent").exists()
    assert [json.loads(line).get("answered") for line in (tmp_path / "received").read_text().splitlines()] == [True, False, True]


def test_the_numbers_of_one_evaluation_agree(monkeypatch):
    url, normal = "/api/v2" + M + "/routing-forecast", {M + "/evaluation-charts": dict(preview=dict(normalLabels=["양품"]))}
    photos = [dict(split="test", label="양품" if i % 2 else "불량") for i in range(20)]
    matrix = dict(labels=["불량", "양품"], cells=[[10, 0], [1, 9]])
    fewer = dict(labels=["불량", "양품"], cells=[[9, 0], [1, 9]])
    for facts, confusion, listed, right in (
            (dict(missed=0, defects=10, total=20), matrix, 10, True), (dict(missed=0, defects=9), matrix, None, False), (dict(missed=0, defects=10, total=21), matrix, None, False),
            (dict(missed=0, defects=10), fewer, None, False), (dict(missed=0, defects=10), matrix, 9, False), (dict(missed=0), matrix, 10, True), (dict(missed=0), matrix, 11, False),
            (dict(missed=0), matrix, dict(total=20, good=10), True), (dict(missed=0), matrix, dict(total=21), False), (dict(missed=0), matrix, dict(good=9), False)):
        was = {} if listed is None else dict(metrics=dict(test=listed if isinstance(listed, dict) else dict(defects=listed)))
        monkeypatch.setattr(life, "published", {M + "/results": dict(split="test", evaluationFacts=facts, confusion=confusion), P + "/photos": dict(items=photos), **normal}.get)
        assert life.usable(told_use(), was, ({},), url) is right, (facts, confusion, listed)


def test_a_warning_is_asked_for_without_its_key(monkeypatch):
    status = life.PROJECT + "/operations-status"
    monkeypatch.setattr(life, "step", "compare", raising=False)
    for due in (True, False):
        monkeypatch.setitem(life.ADDED, status, {"." + key: lambda value, *_, due=due: bool(value) is due for key in life.WARNINGS})
        for right in ({}, dict(correctionWarning="x"), dict.fromkeys(life.WARNINGS, "x"), dict.fromkeys(life.WARNINGS)):
            missing = {place for place in life.unnamed(status, "/api/v2" + P + "/operations-status", {}, right)}
            assert (missing == set()) is all(bool(right.get(key)) is due for key in life.WARNINGS), (due, right)
